"""Adaptive session planning.

A session is a short, ordered list of practice steps chosen from the learner's
own evidence: due reviews first, then weak topics, then new content. The plan
is stored with the session so a refresh can resume exactly where the learner
stopped, and so the eventual results can be attributed to the reason each step
was chosen.

The planner never generates exercises itself: the client asks the Exercise
Engine for each step. That keeps generation, validation and correction in one
place and lets a step fail without invalidating the whole session.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.learning.recommender import recommend_topics
from app.models import Topic

MIN_STEPS = 2
MAX_STEPS = 10
DEFAULT_STEPS = 5


class AdaptiveSessionError(Exception):
    pass


@dataclass
class PlanStep:
    position: int
    topic_id: str
    topic_name: str
    category: str
    exercise_type: str
    reason: str
    mastery: float
    attempts: int

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _pick_exercise_type(topic: Topic, bank_index: dict[str, list[dict[str, str]]] | None) -> str:
    """Prefer the format the current provider can actually generate."""

    if bank_index is not None:
        entries = bank_index.get(topic.id, [])
        if entries:
            return entries[0]["exercise_type"]
    compatible = list(dict.fromkeys(topic.exercise_types or ["MULTIPLE_CHOICE"]))
    return compatible[0]


def _unused_bank_entry(
    topic_id: str, bank_index: dict[str, list[dict[str, str]]] | None, used_ids: set[str]
) -> dict[str, str] | None:
    """Return a bank exercise for the topic not yet used in this session."""

    if bank_index is None:
        return None
    for entry in bank_index.get(topic_id, []):
        if entry["id"] not in used_ids:
            return entry
    return None


def build_plan(
    db: Session,
    user_id: int,
    level: str,
    *,
    size: int = DEFAULT_STEPS,
    bank_index: dict[str, list[dict[str, str]]] | None = None,
    now: datetime | None = None,
) -> list[PlanStep]:
    """Return up to ``size`` steps, ordered by learning priority.

    ``bank_index`` maps topic id to the curated exercises that cover it. It is
    used to choose a generatable format and to avoid presenting the same
    exercise twice in one session. Pass ``None`` when a real provider can
    generate any format.

    The plan may be shorter than ``size`` when the available content would
    otherwise repeat.
    """

    if not MIN_STEPS <= size <= MAX_STEPS:
        raise AdaptiveSessionError(f"Session size must be between {MIN_STEPS} and {MAX_STEPS}.")

    available_topic_ids = set(bank_index.keys()) if bank_index is not None else None
    recommendations = recommend_topics(
        db,
        user_id,
        level,
        limit=max(size, 1) * 3,
        now=now,
        available_topic_ids=available_topic_ids,
    )

    selected: list[PlanStep] = []
    used_topics: set[str] = set()
    used_exercises: set[str] = set()

    def add(topic_id: str, reason: str, mastery: float, attempts: int) -> bool:
        topic = db.get(Topic, topic_id)
        if topic is None or topic_id in used_topics:
            return False
        if bank_index is not None:
            entry = _unused_bank_entry(topic_id, bank_index, used_exercises)
            if entry is None:
                return False
            used_exercises.add(entry["id"])
        selected.append(
            PlanStep(
                position=len(selected) + 1,
                topic_id=topic.id,
                topic_name=topic.name,
                category=topic.category,
                exercise_type=_pick_exercise_type(topic, bank_index),
                reason=reason,
                mastery=round(mastery, 3),
                attempts=attempts,
            )
        )
        used_topics.add(topic_id)
        return True

    for recommendation in recommendations:
        if len(selected) >= size:
            break
        add(
            recommendation.topic_id,
            recommendation.reason,
            recommendation.mastery,
            recommendation.attempts,
        )

    if len(selected) < size:
        # Fill the remaining slots with other practicable topics, easiest
        # first, so a new learner still gets a coherent session.
        topics = db.scalars(
            select(Topic).where(Topic.active.is_(True)).order_by(Topic.difficulty, Topic.name)
        ).all()
        for topic in topics:
            if len(selected) >= size:
                break
            if level not in (topic.levels or []):
                continue
            if bank_index is not None and topic.id not in bank_index:
                continue
            add(topic.id, "new", 0.0, 0)

    return selected


def plan_summary(steps: list[PlanStep]) -> dict[str, object]:
    reasons: dict[str, int] = {}
    for step in steps:
        reasons[step.reason] = reasons.get(step.reason, 0) + 1
    return {
        "size": len(steps),
        "reasons": reasons,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
