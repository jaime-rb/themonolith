"""Error bank queries."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.learning.progress import as_utc
from app.models import AnswerKey, Attempt, ErrorRecord, Exercise, ExerciseItem, Topic


def list_errors(
    db: Session,
    user_id: int,
    *,
    level: str | None = None,
    category: str | None = None,
    resolved: bool | None = None,
    limit: int = 100,
) -> list[dict[str, object]]:
    stmt = (
        select(ErrorRecord, Attempt, ExerciseItem, Exercise, Topic, AnswerKey)
        .join(Attempt, ErrorRecord.attempt_id == Attempt.id)
        .join(ExerciseItem, Attempt.item_id == ExerciseItem.id)
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .outerjoin(Topic, ErrorRecord.topic_id == Topic.id)
        .outerjoin(AnswerKey, AnswerKey.item_id == ExerciseItem.id)
        .where(ErrorRecord.user_id == user_id)
        .order_by(ErrorRecord.created_at.desc())
        .limit(limit)
    )
    if level:
        stmt = stmt.where(Exercise.level_code == level)
    if category:
        stmt = stmt.where(ErrorRecord.category == category)
    if resolved is not None:
        stmt = stmt.where(ErrorRecord.resolved == resolved)

    results = []
    for error, attempt, item, exercise, topic, key in db.execute(stmt).all():
        created_at: datetime = as_utc(error.created_at)  # type: ignore[assignment]
        results.append(
            {
                "id": error.id,
                "attempt_id": attempt.id,
                "exercise_id": exercise.id,
                "exercise_title": exercise.title,
                "level": exercise.level_code,
                "skill": exercise.skill,
                "item_id": item.id,
                "item_prompt": item.prompt,
                "user_answer": attempt.answer,
                "correct_answer": (key.accepted_answers or [""])[0] if key else "",
                "explanation": key.explanation if key else "",
                "topic_id": error.topic_id,
                "topic_name": topic.name if topic else None,
                "category": error.category,
                "description": error.description,
                "resolved": error.resolved,
                "created_at": created_at.isoformat() if created_at else None,
            }
        )
    return results


def resolve_error(db: Session, user_id: int, error_id: int) -> bool:
    error = db.get(ErrorRecord, error_id)
    if error is None or error.user_id != user_id:
        return False
    error.resolved = True
    db.commit()
    return True
