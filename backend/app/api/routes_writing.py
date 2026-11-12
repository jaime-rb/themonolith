"""Writing endpoints.

Evaluation is automated and indicative. The response always carries a
disclaimer so a learner cannot mistake the band for an official mark.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.api.serializers import iso
from app.constants import LEVEL_CODES
from app.db import get_db
from app.models import User, WritingEvaluation, WritingSubmission
from app.schemas.writing import WritingSubmitRequest
from app.services import writing
from app.services.writing import (
    InvalidWritingSubmission,
    WritingError,
    WritingSubmissionNotFound,
    WritingTaskNotFound,
)

router = APIRouter(prefix="/writing", tags=["writing"])


def _level(level: str) -> str:
    value = level.upper()
    if value not in LEVEL_CODES:
        raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")
    return value


def _serialise_submission(
    submission: WritingSubmission, evaluation: WritingEvaluation | None, task_title: str
) -> dict[str, object]:
    return {
        "id": submission.id,
        "task_id": submission.task_id,
        "task_title": task_title,
        "level": submission.level_code,
        "part": submission.part,
        "task_type": submission.task_type,
        "instructions": submission.instructions,
        "text": submission.text,
        "word_count": submission.word_count,
        "min_words": submission.min_words,
        "max_words": submission.max_words,
        "version": submission.version,
        "root_id": submission.root_id,
        "previous_id": submission.previous_id,
        "created_at": iso(submission.created_at),
        "evaluation": (
            {
                "criteria": evaluation.criteria,
                "overall": evaluation.overall,
                "statistics": evaluation.statistics,
                "provider": evaluation.provider,
                "model": evaluation.model,
                "criteria_version": evaluation.criteria_version,
            }
            if evaluation
            else None
        ),
    }


@router.get("/tasks")
def list_tasks(
    level: str | None = Query(default=None),
    part: int | None = Query(default=None, ge=1, le=10),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    resolved = _level(level or profile.preferred_level or "B1")
    tasks = writing.list_tasks(db, resolved, part=part)
    return [
        {
            "id": task.id,
            "level": task.level_code,
            "part": task.part,
            "task_type": task.task_type,
            "title": task.title,
            "instructions": task.instructions,
            "min_words": task.min_words,
            "max_words": task.max_words,
            "recommended_minutes": task.recommended_minutes,
            "criteria": list(task.criteria or []),
            "topics": list(task.topic_ids or []),
        }
        for task in tasks
    ]


@router.post("/submissions", status_code=201)
def submit(
    payload: WritingSubmitRequest,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        submission, evaluation = writing.submit(
            db,
            user_id=profile.id,
            task_id=payload.task_id,
            text=payload.text,
            previous_id=payload.previous_id,
            time_spent_seconds=payload.time_spent_seconds,
        )
    except WritingTaskNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WritingSubmissionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidWritingSubmission as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except WritingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    task = db.get(writing.WritingTask, submission.task_id)
    return _serialise_submission(submission, evaluation, task.title if task else submission.task_id)


@router.get("/submissions")
def list_submissions(
    level: str | None = Query(default=None),
    task_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    resolved = _level(level) if level else None
    rows = writing.list_submissions(
        db, profile.id, level=resolved, task_id=task_id, limit=limit
    )
    titles = {
        task.id: task.title for task in writing.list_tasks(db, resolved or "B1")
    }
    result = []
    for submission, evaluation in rows:
        title = titles.get(submission.task_id)
        if title is None:
            task = db.get(writing.WritingTask, submission.task_id)
            title = task.title if task else submission.task_id
        result.append(_serialise_submission(submission, evaluation, title))
    return result


@router.get("/submissions/{submission_id}")
def get_submission(
    submission_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        submission, evaluation = writing.get_submission(db, profile.id, submission_id)
    except WritingSubmissionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    task = db.get(writing.WritingTask, submission.task_id)
    return _serialise_submission(
        submission, evaluation, task.title if task else submission.task_id
    )


@router.get("/submissions/{submission_id}/comparison")
def comparison(
    submission_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return writing.compare(db, profile.id, submission_id)
    except WritingSubmissionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/stats")
def stats(
    level: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    resolved = _level(level or profile.preferred_level or "B1")
    return writing.writing_stats(db, profile.id, resolved)


@router.get("/insights")
def insights(
    level: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    resolved = _level(level or profile.preferred_level or "B1")
    return writing.writing_insights(db, profile.id, resolved)
