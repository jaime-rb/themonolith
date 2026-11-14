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
from app.models import Topic, User, VocabularyCloze
from app.services import vocabulary as vocabulary_service
from app.services.rephrasing import pick_structures

MIN_STEPS = 2
MAX_STEPS = 10
DEFAULT_STEPS = 5

# Rephrasing enters the plan as its own kind of step. One every four steps keeps
# a session varied without turning it into a Use of English part 4 drill; two is
# the ceiling because the planner cannot know how many structures were imported.
REPHRASING_EVERY = 4
MAX_REPHRASING_STEPS = 2
# A session always keeps at least this many ordinary topic steps. Without the
# floor, a short session could be all extras and no grammar practice.
MIN_TOPIC_STEPS = 2


class AdaptiveSessionError(Exception):
    pass


@dataclass
class PlanStep:
    position: int
    topic_id: str | None
    topic_name: str
    category: str
    exercise_type: str
    reason: str
    mastery: float
    attempts: int
    # "topic" asks the client for a normal exercise on `topic_id`; "rephrasing"
    # asks for a key word transformation of `structure_id`; "vocabulary" asks for
    # one word review on `entry_id`. Three different endpoints, so the plan has
    # to say which one.
    kind: str = "topic"
    structure_id: int | None = None
    entry_id: int | None = None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _rephrasing_steps(
    db: Session, user_id: int, level: str, *, count: int
) -> list[PlanStep]:
    """Rephrasing structures for this session, chosen like the Practise button."""

    picks = pick_structures(db, level=level, user_id=user_id, count=count)
    return [
        PlanStep(
            position=0,
            topic_id=None,
            topic_name=str(row["text"]),
            category=str(row["category"]),
            exercise_type="KEY_WORD_TRANSFORMATION",
            # A structure already practised once is a review, and one that was
            # never touched is new content. The reason is what the learner sees.
            reason="new" if row["last_practised_at"] is None else "review_due",
            mastery=0.0,
            attempts=0,
            kind="rephrasing",
            structure_id=int(row["id"]),
        )
        for row in picks
    ]


def _interleave(topic_steps: list[PlanStep], extras: list[PlanStep]) -> list[PlanStep]:
    """Spread the extra steps through the session, then renumber.

    Appending them at the end would mean a learner who stops early never reaches
    one, and putting them all together would read as a separate exercise rather
    than part of the same session.
    """
    combined = list(topic_steps)
    for index, step in enumerate(extras):
        slot = round((index + 1) * len(combined) / (len(extras) + 1))
        combined.insert(min(slot, len(combined)), step)
    for position, step in enumerate(combined, start=1):
        step.position = position
    return combined


def _vocabulary_step(db: Session, user_id: int, level: str) -> PlanStep | None:
    """One word review for this session, or None when nothing is due or new.

    The word is chosen with the review screen's own rule (overdue first, then new
    ones at random), so the session and the vocabulary screen never disagree.

    The step is a gap exercise when a sentence has already been written for that
    word, and a plain "do you know it?" card otherwise. Writing a sentence costs
    a model call, and doing that while planning a session would make the plan
    slow and could fail for a reason that has nothing to do with the session.
    """

    user = db.get(User, user_id)
    if user is None:
        return None
    try:
        session = vocabulary_service.due_words(db, user, levels=[level], limit=1)
    except vocabulary_service.VocabularyError:
        return None
    cards = session.get("cards") or []
    if not cards:
        return None

    card = cards[0]
    entry_id = int(card["id"])
    has_cloze = (
        db.scalar(select(VocabularyCloze.id).where(VocabularyCloze.entry_id == entry_id))
        is not None
    )
    return PlanStep(
        position=0,
        topic_id=None,
        # Naming the word here would hand over the answer of a gap exercise, and
        # the plan is on screen before the step is opened. It is revealed once
        # the card is graded, like the rephrasing structures.
        topic_name="Repaso de vocabulario",
        category="Vocabulario",
        exercise_type="CLOZE" if has_cloze else "FLASHCARD",
        reason="review_due" if card.get("status") == "learning" else "new",
        mastery=0.0,
        attempts=int(card.get("reviews") or 0),
        kind="vocabulary",
        entry_id=entry_id,
    )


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
    include_rephrasing: bool = False,
    include_vocabulary: bool = False,
    now: datetime | None = None,
) -> list[PlanStep]:
    """Return up to ``size`` steps, ordered by learning priority.

    ``bank_index`` maps topic id to the curated exercises that cover it. It is
    used to choose a generatable format and to avoid presenting the same
    exercise twice in one session. Pass ``None`` when a real provider can
    generate any format.

    ``include_rephrasing`` adds key word transformation steps from the imported
    structure catalogue. It is off for the offline bank, which cannot write
    them; the caller decides because only it knows the provider.

    ``include_vocabulary`` adds one word review from the imported list. It works
    with any provider, because a card needs no model at all.

    The plan may be shorter than ``size`` when the available content would
    otherwise repeat.
    """

    if not MIN_STEPS <= size <= MAX_STEPS:
        raise AdaptiveSessionError(f"Session size must be between {MIN_STEPS} and {MAX_STEPS}.")

    # Reserve the extra slots first and size the topic part around them, so a
    # level with no imported structures or words still fills the whole session
    # with topics instead of leaving holes. The floor keeps a short session from
    # turning into nothing but extras.
    budget = max(0, size - MIN_TOPIC_STEPS)
    extras: list[PlanStep] = []

    if include_vocabulary and budget > 0:
        vocabulary_step = _vocabulary_step(db, user_id, level)
        if vocabulary_step is not None:
            extras.append(vocabulary_step)
            budget -= 1

    if include_rephrasing and budget > 0:
        wanted = min(
            MAX_REPHRASING_STEPS,
            max(1, round(size / REPHRASING_EVERY)),
            budget,
        )
        if wanted > 0:
            extras.extend(_rephrasing_steps(db, user_id, level, count=wanted))

    topic_target = size - len(extras)

    available_topic_ids = set(bank_index.keys()) if bank_index is not None else None
    recommendations = recommend_topics(
        db,
        user_id,
        level,
        limit=max(topic_target, 1) * 3,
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
        if len(selected) >= topic_target:
            break
        add(
            recommendation.topic_id,
            recommendation.reason,
            recommendation.mastery,
            recommendation.attempts,
        )

    if len(selected) < topic_target:
        # Fill the remaining slots with other practicable topics, easiest
        # first, so a new learner still gets a coherent session.
        topics = db.scalars(
            select(Topic).where(Topic.active.is_(True)).order_by(Topic.difficulty, Topic.name)
        ).all()
        for topic in topics:
            if len(selected) >= topic_target:
                break
            if level not in (topic.levels or []):
                continue
            if bank_index is not None and topic.id not in bank_index:
                continue
            add(topic.id, "new", 0.0, 0)

    if extras:
        return _interleave(selected, extras)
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
