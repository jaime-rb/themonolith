from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import serialize_exercise
from app.config import get_settings
from app.constants import LEVEL_CODES
from app.db import get_db
from app.engines.exercise.generator import ExerciseGenerator, ExerciseValidationError, InvalidGenerationRequest
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable
from app.models import Exercise
from app.schemas.exercise import ExerciseOut, GenerateExerciseRequest

router = APIRouter(prefix="/exercises", tags=["exercises"])


@router.post("/generate", response_model=ExerciseOut)
def generate_exercise(
    payload: GenerateExerciseRequest, db: Session = Depends(get_db)
) -> dict[str, object]:
    level = payload.level.upper()
    if level not in LEVEL_CODES:
        raise HTTPException(status_code=400, detail=f"Unknown level '{payload.level}'")

    # Provider construction can fail too (missing key, unknown provider), so it
    # belongs inside the try block to report a 503 instead of a 500.
    try:
        generator = ExerciseGenerator(db, get_settings())
        exercise = generator.generate(
            level=level,
            topic_id=payload.topic_id,
            exercise_type=payload.exercise_type,
            difficulty=payload.difficulty,
            part=payload.part,
        )
    except InvalidGenerationRequest as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ExerciseGenerationUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail={"message": str(exc), **exc.details},
        ) from exc
    except ExerciseValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "message": str(exc),
                "exercise_id": exc.exercise_id,
                "issues": exc.issues,
            },
        ) from exc

    return serialize_exercise(exercise)


@router.get("", response_model=list[ExerciseOut])
def list_exercises(
    level: str | None = Query(default=None),
    topic_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    if level:
        level = level.upper()
        if level not in LEVEL_CODES:
            raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")
    stmt = (
        select(Exercise)
        .where(Exercise.status == "VALIDATED")
        .order_by(Exercise.created_at.desc())
        .limit(200)
    )
    if level:
        stmt = stmt.where(Exercise.level_code == level)
    exercises = db.scalars(stmt).all()
    if topic_id:
        exercises = [exercise for exercise in exercises if topic_id in (exercise.topic_ids or [])]
    return [serialize_exercise(exercise) for exercise in exercises[:limit]]


@router.get("/{exercise_id}", response_model=ExerciseOut)
def get_exercise(exercise_id: str, db: Session = Depends(get_db)) -> dict[str, object]:
    exercise = db.get(Exercise, exercise_id)
    if exercise is None or exercise.status not in {"VALIDATED", "PUBLISHED"}:
        raise HTTPException(status_code=404, detail="Exercise not found")
    return serialize_exercise(exercise)
