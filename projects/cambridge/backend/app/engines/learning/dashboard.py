"""Aggregated view of a learner's activity and progress."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.constants import level_language
from app.engines.learning.progress import as_utc
from app.engines.learning.recommender import recommend_topics
from app.models import (
    Attempt,
    Exercise,
    ReviewSchedule,
    StudySession,
    Topic,
    TopicProgress,
)


def _accuracy(correct: int, total: int) -> float:
    return round(correct / total, 3) if total else 0.0


def build_dashboard(
    db: Session,
    user_id: int,
    level: str,
    *,
    now: datetime | None = None,
    available_topic_ids: set[str] | None = None,
) -> dict[str, object]:
    now = now or datetime.now(timezone.utc)
    language = level_language(level)

    # Everything on this screen is about one language: its KPIs, its activity
    # list, its skills. Without this filter a Norwegian profile showed English
    # attempts in "recent activity", and its accuracy averaged two exams.
    rows = [
        row
        for row in db.execute(
            select(Attempt, Exercise)
            .join(Exercise, Attempt.exercise_id == Exercise.id)
            .where(Attempt.user_id == user_id)
            .order_by(Attempt.created_at.desc())
        ).all()
        if level_language(row[1].level_code) == language
    ]

    totals = {"attempts": len(rows), "correct": 0}
    by_level: dict[str, dict[str, int]] = defaultdict(lambda: {"attempts": 0, "correct": 0})
    by_skill: dict[str, dict[str, int]] = defaultdict(lambda: {"attempts": 0, "correct": 0})
    for attempt, exercise in rows:
        totals["correct"] += int(attempt.is_correct)
        by_level[exercise.level_code]["attempts"] += 1
        by_level[exercise.level_code]["correct"] += int(attempt.is_correct)
        by_skill[exercise.skill]["attempts"] += 1
        by_skill[exercise.skill]["correct"] += int(attempt.is_correct)

    session_stmt = select(func.count(StudySession.id)).where(
        StudySession.user_id == user_id
    )
    # A level key carries its language only when it is not English, so the two
    # branches are written out instead of relying on a LIKE over NULLs.
    if language == "en":
        session_stmt = session_stmt.where(StudySession.level_code.not_like("%:%"))
    else:
        session_stmt = session_stmt.where(
            StudySession.level_code.like(f"{language.upper()}:%")
        )
    sessions = db.scalar(session_stmt) or 0
    exercise_count = len({exercise.id for _, exercise in rows})

    level_topics = {
        topic.id: topic
        for topic in db.scalars(select(Topic).where(Topic.active.is_(True))).all()
        if level in topic.levels
    }
    topic_names = {topic.id: topic.name for topic in db.scalars(select(Topic)).all()}

    progress_rows = db.scalars(
        select(TopicProgress).where(TopicProgress.user_id == user_id)
    ).all()
    level_progress = [row for row in progress_rows if row.topic_id in level_topics]
    weakest = sorted(
        (row for row in level_progress if row.attempts > 0),
        key=lambda row: (row.mastery, -row.attempts),
    )[:5]
    weakest_topics = [
        {
            "topic_id": row.topic_id,
            "name": topic_names.get(row.topic_id, row.topic_id),
            "category": level_topics[row.topic_id].category,
            "mastery": round(row.mastery, 3),
            "accuracy": round(row.accuracy, 3),
            "attempts": row.attempts,
            "streak": row.streak,
            "next_review_at": as_utc(row.next_review_at).isoformat() if row.next_review_at else None,
        }
        for row in weakest
    ]

    due_rows = []
    review_rows = db.scalars(
        select(ReviewSchedule)
        .where(ReviewSchedule.user_id == user_id)
        .order_by(ReviewSchedule.due_at)
    ).all()
    for review in review_rows:
        due_at = as_utc(review.due_at)
        if review.topic_id in level_topics and due_at and due_at <= now:
            due_rows.append(
                {
                    "topic_id": review.topic_id,
                    "name": topic_names.get(review.topic_id, review.topic_id),
                    "due_at": due_at.isoformat(),
                    "interval_days": review.interval_days,
                }
            )

    # One row per activity, not per answer. The list used to repeat an exercise
    # once for every item it had, marked with a tick or a cross, which said
    # nothing about how the exercise went as a whole. Grouping by exercise and
    # reporting correct/total gives the number the learner actually wants.
    activities: list[dict[str, object]] = []
    by_exercise: dict[str, dict[str, object]] = {}
    for attempt, exercise in rows:
        activity = by_exercise.get(exercise.id)
        if activity is None:
            activity = {
                "exercise_id": exercise.id,
                "exercise_title": exercise.title,
                "level": exercise.level_code,
                "skill": exercise.skill,
                "exercise_type": exercise.exercise_type,
                "topics": [
                    topic_names.get(topic_id, topic_id) for topic_id in (exercise.topic_ids or [])
                ],
                "correct": 0,
                "total": 0,
                "created_at": as_utc(attempt.created_at).isoformat()
                if attempt.created_at
                else None,
            }
            by_exercise[exercise.id] = activity
            activities.append(activity)
        activity["total"] = int(activity["total"]) + 1
        activity["correct"] = int(activity["correct"]) + int(attempt.is_correct)

    for activity in activities:
        total = int(activity["total"])
        activity["accuracy"] = _accuracy(int(activity["correct"]), total)

    return {
        "level": level,
        "totals": {
            "attempts": totals["attempts"],
            "correct": totals["correct"],
            "accuracy": _accuracy(totals["correct"], totals["attempts"]),
            "study_sessions": sessions,
            "exercises_practised": exercise_count,
        },
        "by_level": [
            {
                "level": code,
                **counts,
                "accuracy": _accuracy(counts["correct"], counts["attempts"]),
            }
            for code, counts in sorted(by_level.items())
        ],
        "by_skill": [
            {
                "skill": skill,
                **counts,
                "accuracy": _accuracy(counts["correct"], counts["attempts"]),
            }
            for skill, counts in sorted(by_skill.items())
        ],
        "weakest_topics": weakest_topics,
        "due_reviews": due_rows[:5],
        "due_review_count": len(due_rows),
        "recent_activities": activities[:8],
        "recommendations": [
            item.as_dict()
            for item in recommend_topics(
                db,
                user_id,
                level,
                now=now,
                available_topic_ids=available_topic_ids,
            )
        ],
    }
