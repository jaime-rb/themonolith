"""Writing submission lifecycle: evaluate, store versions, compare."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.writing.evaluator import count_words, evaluate_writing
from app.models import WritingEvaluation, WritingSubmission, WritingTask

MIN_WORDS_TO_SUBMIT = 10
MAX_TEXT_LENGTH = 20000


class WritingError(Exception):
    """Base class for writing errors."""


class WritingTaskNotFound(WritingError):
    pass


class WritingSubmissionNotFound(WritingError):
    pass


class InvalidWritingSubmission(WritingError):
    pass


def _task_payload(task: WritingTask) -> dict[str, Any]:
    return {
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
        "content_checks": list(task.content_checks or []),
    }


def list_tasks(db: Session, level: str, *, part: int | None = None) -> list[WritingTask]:
    stmt = (
        select(WritingTask)
        .where(WritingTask.level_code == level, WritingTask.active.is_(True))
        .order_by(WritingTask.part, WritingTask.title)
    )
    if part is not None:
        stmt = stmt.where(WritingTask.part == part)
    return list(db.scalars(stmt).all())


def submit(
    db: Session,
    *,
    user_id: int,
    task_id: str,
    text: str,
    previous_id: str | None = None,
    time_spent_seconds: int | None = None,
) -> tuple[WritingSubmission, WritingEvaluation]:
    task = db.get(WritingTask, task_id)
    if task is None or not task.active:
        raise WritingTaskNotFound(f"Writing task '{task_id}' not found")

    cleaned = (text or "").strip()
    if len(cleaned) > MAX_TEXT_LENGTH:
        raise InvalidWritingSubmission(f"Texts longer than {MAX_TEXT_LENGTH} characters are not supported.")
    word_count = count_words(cleaned)
    if word_count < MIN_WORDS_TO_SUBMIT:
        raise InvalidWritingSubmission(
            f"Write at least {MIN_WORDS_TO_SUBMIT} words before submitting."
        )

    version = 1
    root_id: str | None = None
    previous: WritingSubmission | None = None
    if previous_id:
        previous = db.get(WritingSubmission, previous_id)
        if previous is None or previous.user_id != user_id:
            raise WritingSubmissionNotFound(f"Submission '{previous_id}' not found")
        if previous.task_id != task.id:
            raise InvalidWritingSubmission("A revision must belong to the same task.")
        version = previous.version + 1
        root_id = previous.root_id or previous.id

    evaluation = evaluate_writing(text=cleaned, task=_task_payload(task), level=task.level_code)

    submission = WritingSubmission(
        id=uuid.uuid4().hex,
        user_id=user_id,
        task_id=task.id,
        level_code=task.level_code,
        part=task.part,
        task_type=task.task_type,
        instructions=task.instructions,
        text=cleaned,
        word_count=word_count,
        min_words=task.min_words,
        max_words=task.max_words,
        version=version,
        root_id=root_id,
        previous_id=previous.id if previous else None,
        time_spent_seconds=time_spent_seconds,
    )
    db.add(submission)
    db.flush()

    record = WritingEvaluation(
        submission_id=submission.id,
        criteria=[item.as_dict() for item in evaluation.criteria],
        overall=evaluation.overall,
        statistics=evaluation.statistics,
        provider=evaluation.provider,
        model=evaluation.model,
        criteria_version=evaluation.criteria_version,
    )
    db.add(record)
    db.commit()
    return submission, record


def list_submissions(
    db: Session,
    user_id: int,
    *,
    level: str | None = None,
    task_id: str | None = None,
    limit: int = 50,
) -> list[tuple[WritingSubmission, WritingEvaluation | None]]:
    stmt = (
        select(WritingSubmission, WritingEvaluation)
        .outerjoin(WritingEvaluation, WritingEvaluation.submission_id == WritingSubmission.id)
        .where(WritingSubmission.user_id == user_id)
        .order_by(WritingSubmission.created_at.desc())
        .limit(limit)
    )
    if level:
        stmt = stmt.where(WritingSubmission.level_code == level)
    if task_id:
        stmt = stmt.where(WritingSubmission.task_id == task_id)
    return [(submission, evaluation) for submission, evaluation in db.execute(stmt).all()]


def get_submission(
    db: Session, user_id: int, submission_id: str
) -> tuple[WritingSubmission, WritingEvaluation | None]:
    submission = db.get(WritingSubmission, submission_id)
    if submission is None or submission.user_id != user_id:
        raise WritingSubmissionNotFound(f"Submission '{submission_id}' not found")
    evaluation = db.scalar(
        select(WritingEvaluation).where(WritingEvaluation.submission_id == submission.id)
    )
    return submission, evaluation


def compare(
    db: Session, user_id: int, submission_id: str
) -> dict[str, Any]:
    """Compare a submission with the previous version of the same task."""

    submission, evaluation = get_submission(db, user_id, submission_id)
    if submission.previous_id is None:
        return {"current": submission.id, "previous": None, "changes": []}

    previous, previous_evaluation = get_submission(db, user_id, submission.previous_id)
    if evaluation is None or previous_evaluation is None:
        return {"current": submission.id, "previous": previous.id, "changes": []}

    current_bands = {
        item["criterion"]: item["band"] for item in (evaluation.criteria or [])
    }
    previous_bands = {
        item["criterion"]: item["band"] for item in (previous_evaluation.criteria or [])
    }
    changes = [
        {
            "criterion": criterion,
            "previous": previous_bands.get(criterion),
            "current": current_bands.get(criterion),
            "delta": round(current_bands.get(criterion, 0) - previous_bands.get(criterion, 0), 2),
        }
        for criterion in current_bands
    ]

    return {
        "current": submission.id,
        "previous": previous.id,
        "word_count": {
            "previous": previous.word_count,
            "current": submission.word_count,
            "delta": submission.word_count - previous.word_count,
        },
        "overall": {
            "previous": float((previous_evaluation.overall or {}).get("band", 0)),
            "current": float((evaluation.overall or {}).get("band", 0)),
        },
        "changes": changes,
    }


def writing_stats(db: Session, user_id: int, level: str) -> dict[str, Any]:
    rows = db.execute(
        select(WritingSubmission, WritingEvaluation)
        .join(WritingEvaluation, WritingEvaluation.submission_id == WritingSubmission.id)
        .where(WritingSubmission.user_id == user_id, WritingSubmission.level_code == level)
        .order_by(WritingSubmission.created_at)
    ).all()

    if not rows:
        return {
            "level": level,
            "submissions": 0,
            "revisions": 0,
            "words": 0,
            "average_words": 0.0,
            "criteria": [],
            "trend": "insufficient_data",
        }

    sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    for _submission, evaluation in rows:
        for item in evaluation.criteria or []:
            criterion = str(item.get("criterion"))
            sums[criterion] = sums.get(criterion, 0.0) + float(item.get("band", 0))
            counts[criterion] = counts.get(criterion, 0) + 1

    first_band = float((rows[0][1].overall or {}).get("band", 0))
    last_band = float((rows[-1][1].overall or {}).get("band", 0))
    delta = last_band - first_band
    if len(rows) < 2:
        trend = "insufficient_data"
    elif delta >= 0.3:
        trend = "improving"
    elif delta <= -0.3:
        trend = "declining"
    else:
        trend = "stable"

    total_words = sum(submission.word_count for submission, _ in rows)
    return {
        "level": level,
        "submissions": len(rows),
        "revisions": sum(1 for submission, _ in rows if submission.version > 1),
        "words": total_words,
        "average_words": round(total_words / len(rows), 1),
        "first_band": round(first_band, 2),
        "latest_band": round(last_band, 2),
        "delta": round(delta, 2),
        "trend": trend,
        "criteria": [
            {
                "criterion": criterion,
                "average_band": round(sums[criterion] / counts[criterion], 2),
                "samples": counts[criterion],
            }
            for criterion in sorted(sums)
        ],
    }


def writing_insights(db: Session, user_id: int, level: str) -> dict[str, Any]:
    """Aggregate recurring flagged features across evaluated submissions."""

    rows = list(
        db.execute(
            select(WritingEvaluation)
            .join(WritingSubmission, WritingSubmission.id == WritingEvaluation.submission_id)
            .where(WritingSubmission.user_id == user_id, WritingSubmission.level_code == level)
            .order_by(WritingSubmission.created_at.desc())
            .limit(50)
        ).scalars()
    )

    spelling: dict[str, int] = {}
    informal: dict[str, int] = {}
    contractions: dict[str, int] = {}
    repeated: dict[str, int] = {}
    for evaluation in rows:
        statistics = evaluation.statistics or {}
        for key, bucket in (
            ("suspected_spelling", spelling),
            ("informal_markers", informal),
            ("contractions", contractions),
            ("repeated_words", repeated),
        ):
            for item in statistics.get(key, []) or []:
                bucket[str(item)] = bucket.get(str(item), 0) + 1

    def top(bucket: dict[str, int], limit: int = 8) -> list[dict[str, Any]]:
        return [
            {"value": value, "count": count}
            for value, count in sorted(bucket.items(), key=lambda pair: pair[1], reverse=True)[:limit]
        ]

    return {
        "level": level,
        "evaluated": len(rows),
        "recurring": [
            {"category": "SPELLING", "items": top(spelling)},
            {"category": "REGISTER", "items": top(informal)},
            {"category": "CONTRACTIONS", "items": top(contractions)},
            {"category": "REPETITION", "items": top(repeated)},
        ],
        "disclaimer": "Derived from the automated checks, not from human marking.",
    }
