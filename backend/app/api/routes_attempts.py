from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.api.serializers import serialize_attempt
from app.constants import LEVEL_CODES
from app.db import get_db
from app.models import AnswerKey, Attempt, Exercise, ExerciseItem, User
from app.schemas.attempt import SubmitAttemptRequest
from app.services.attempts import AttemptError, ExerciseNotFound, submit_attempts

router = APIRouter(prefix="/attempts", tags=["attempts"])


@router.post("")
def submit(
    payload: SubmitAttemptRequest,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    answers: dict[str, str] = {}
    for item in payload.answers:
        if item.item_id in answers:
            raise HTTPException(status_code=422, detail=f"Duplicate answer for item '{item.item_id}'")
        answers[item.item_id] = item.answer

    try:
        return submit_attempts(
            db,
            user_id=profile.id,
            exercise_id=payload.exercise_id,
            answers=answers,
            session_id=payload.session_id,
        )
    except ExerciseNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AttemptError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("")
def list_attempts(
    level: str | None = Query(default=None),
    topic_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    if level:
        level = level.upper()
        if level not in LEVEL_CODES:
            raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")

    stmt = (
        select(Attempt, Exercise, ExerciseItem)
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .join(ExerciseItem, Attempt.item_id == ExerciseItem.id)
        .where(Attempt.user_id == profile.id)
        .order_by(Attempt.created_at.desc())
        .limit(500)
    )
    if level:
        stmt = stmt.where(Exercise.level_code == level)

    rows = db.execute(stmt).all()
    if topic_id:
        rows = [row for row in rows if topic_id in (row[0].topic_ids or [])]
    return [serialize_attempt(attempt, exercise, item) for attempt, exercise, item in rows[:limit]]


@router.get("/{attempt_id}")
def get_attempt(
    attempt_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    row = db.execute(
        select(Attempt, Exercise, ExerciseItem)
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .join(ExerciseItem, Attempt.item_id == ExerciseItem.id)
        .where(Attempt.id == attempt_id, Attempt.user_id == profile.id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    attempt, exercise, item = row
    key = db.scalar(select(AnswerKey).where(AnswerKey.item_id == item.id))
    data = serialize_attempt(attempt, exercise, item)
    data.update(
        {
            "explanation": key.explanation if key else "",
            "correct_answers": list(key.accepted_answers or []) if key else [],
            "options": list(item.options or []),
            "criteria_version": attempt.criteria_version,
        }
    )
    return data
