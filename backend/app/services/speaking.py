"""Speaking submission: store audio with consent, evaluate the transcript."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REPO_ROOT, Settings
from app.engines.speaking.evaluator import count_words, evaluate_speaking
from app.models import SpeakingEvaluation, SpeakingSubmission, SpeakingTask

UPLOAD_ROOT = REPO_ROOT / "data" / "uploads" / "speaking"
MAX_AUDIO_BYTES = 15 * 1024 * 1024
ALLOWED_MIME = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
    "audio/wave": ".wav",
    "audio/mp4": ".m4a",
    "audio/mpeg": ".mp3",
}
MIN_TRANSCRIPT_WORDS = 15


class SpeakingError(Exception):
    pass


class SpeakingTaskNotFound(SpeakingError):
    pass


class SpeakingSubmissionNotFound(SpeakingError):
    pass


class InvalidSpeakingSubmission(SpeakingError):
    pass


def list_tasks(db: Session, level: str, *, part: int | None = None) -> list[SpeakingTask]:
    stmt = (
        select(SpeakingTask)
        .where(SpeakingTask.level_code == level, SpeakingTask.active.is_(True))
        .order_by(SpeakingTask.part, SpeakingTask.title)
    )
    if part is not None:
        stmt = stmt.where(SpeakingTask.part == part)
    return list(db.scalars(stmt).all())


def serialize_task(task: SpeakingTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "level": task.level_code,
        "part": task.part,
        "task_type": task.task_type,
        "title": task.title,
        "instructions": task.instructions,
        "prompts": list(task.prompts or []),
        "preparation_seconds": task.preparation_seconds,
        "speaking_seconds": task.speaking_seconds,
        "min_words": task.min_words,
        "criteria": list(task.criteria or []),
        "topics": list(task.topic_ids or []),
    }


def _storage_path(user_id: int, submission_id: str, suffix: str) -> Path:
    folder = UPLOAD_ROOT / str(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{submission_id}{suffix}"


def submit(
    db: Session,
    *,
    user_id: int,
    task_id: str,
    transcript: str,
    duration_seconds: float,
    transcript_source: str = "MANUAL",
    audio: tuple[bytes, str] | None = None,
    audio_consent: bool = False,
    settings: Settings | None = None,
) -> tuple[SpeakingSubmission, SpeakingEvaluation]:
    task = db.get(SpeakingTask, task_id)
    if task is None or not task.active:
        raise SpeakingTaskNotFound(f"Speaking task '{task_id}' not found")

    cleaned = (transcript or "").strip()
    word_count = count_words(cleaned)
    if word_count < MIN_TRANSCRIPT_WORDS:
        raise InvalidSpeakingSubmission(
            f"The transcript must contain at least {MIN_TRANSCRIPT_WORDS} words so it can be analysed."
        )
    if duration_seconds <= 0:
        raise InvalidSpeakingSubmission("A recording duration is required.")

    audio_path: str | None = None
    audio_mime: str | None = None
    audio_bytes: int | None = None
    submission_id = uuid.uuid4().hex

    if audio is not None:
        payload, mime = audio
        if len(payload) > MAX_AUDIO_BYTES:
            raise InvalidSpeakingSubmission(
                f"Recordings larger than {MAX_AUDIO_BYTES // (1024 * 1024)} MB are not accepted."
            )
        base_mime = mime.split(";")[0].strip().lower()
        suffix = ALLOWED_MIME.get(base_mime)
        if suffix is None:
            raise InvalidSpeakingSubmission(f"Unsupported audio type '{base_mime}'.")
        # The recording is written to disk only when the learner consented.
        # Otherwise the transcript is still analysed and the audio is discarded.
        if audio_consent:
            target = _storage_path(user_id, submission_id, suffix)
            target.write_bytes(payload)
            audio_path = str(target.relative_to(REPO_ROOT))
            audio_mime = base_mime
            audio_bytes = len(payload)

    evaluation = evaluate_speaking(
        transcript=cleaned,
        duration_seconds=duration_seconds,
        task={
            "min_words": task.min_words,
            "speaking_seconds": task.speaking_seconds,
            "criteria": list(task.criteria or []),
        },
        level=task.level_code,
    )

    submission = SpeakingSubmission(
        id=submission_id,
        user_id=user_id,
        task_id=task.id,
        level_code=task.level_code,
        part=task.part,
        task_type=task.task_type,
        transcript=cleaned,
        transcript_source=transcript_source.upper(),
        word_count=word_count,
        duration_seconds=round(duration_seconds, 1),
        audio_path=audio_path,
        audio_mime=audio_mime,
        audio_bytes=audio_bytes,
        audio_consent=audio_consent,
    )
    db.add(submission)
    db.flush()

    record = SpeakingEvaluation(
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
    limit: int = 50,
) -> list[tuple[SpeakingSubmission, SpeakingEvaluation | None]]:
    stmt = (
        select(SpeakingSubmission, SpeakingEvaluation)
        .outerjoin(
            SpeakingEvaluation, SpeakingEvaluation.submission_id == SpeakingSubmission.id
        )
        .where(SpeakingSubmission.user_id == user_id)
        .order_by(SpeakingSubmission.created_at.desc())
        .limit(limit)
    )
    if level:
        stmt = stmt.where(SpeakingSubmission.level_code == level)
    return [(submission, evaluation) for submission, evaluation in db.execute(stmt).all()]


def get_submission(
    db: Session, user_id: int, submission_id: str
) -> tuple[SpeakingSubmission, SpeakingEvaluation | None]:
    submission = db.get(SpeakingSubmission, submission_id)
    if submission is None or submission.user_id != user_id:
        raise SpeakingSubmissionNotFound(f"Submission '{submission_id}' not found")
    evaluation = db.scalar(
        select(SpeakingEvaluation).where(SpeakingEvaluation.submission_id == submission.id)
    )
    return submission, evaluation


def delete_submission(db: Session, user_id: int, submission_id: str) -> None:
    submission, _evaluation = get_submission(db, user_id, submission_id)
    if submission.audio_path:
        target = REPO_ROOT / submission.audio_path
        if target.exists():
            target.unlink()
    db.delete(submission)
    db.commit()


def delete_all_audio(db: Session, user_id: int) -> int:
    """Remove stored recordings for a profile, keeping the evaluations."""

    removed = 0
    submissions = db.scalars(
        select(SpeakingSubmission).where(
            SpeakingSubmission.user_id == user_id, SpeakingSubmission.audio_path.is_not(None)
        )
    ).all()
    for submission in submissions:
        if submission.audio_path:
            target = REPO_ROOT / submission.audio_path
            if target.exists():
                target.unlink()
                removed += 1
        submission.audio_path = None
        submission.audio_mime = None
        submission.audio_bytes = None
    db.commit()

    folder = UPLOAD_ROOT / str(user_id)
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    return removed


def speaking_stats(db: Session, user_id: int, level: str) -> dict[str, Any]:
    rows = db.execute(
        select(SpeakingSubmission, SpeakingEvaluation)
        .join(SpeakingEvaluation, SpeakingEvaluation.submission_id == SpeakingSubmission.id)
        .where(SpeakingSubmission.user_id == user_id, SpeakingSubmission.level_code == level)
        .order_by(SpeakingSubmission.created_at)
    ).all()

    if not rows:
        return {
            "level": level,
            "submissions": 0,
            "recorded": 0,
            "criteria": [],
            "average_wpm": 0.0,
            "trend": "insufficient_data",
        }

    sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    for _submission, evaluation in rows:
        for item in evaluation.criteria or []:
            band = item.get("band")
            if band is None:
                continue
            criterion = str(item.get("criterion"))
            sums[criterion] = sums.get(criterion, 0.0) + float(band)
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

    wpm_values = [
        float((evaluation.statistics or {}).get("words_per_minute", 0))
        for _submission, evaluation in rows
        if (evaluation.statistics or {}).get("words_per_minute")
    ]

    return {
        "level": level,
        "submissions": len(rows),
        "recorded": sum(1 for submission, _ in rows if submission.audio_path),
        "first_band": round(first_band, 2),
        "latest_band": round(last_band, 2),
        "delta": round(delta, 2),
        "trend": trend,
        "average_wpm": round(sum(wpm_values) / len(wpm_values), 1) if wpm_values else 0.0,
        "criteria": [
            {
                "criterion": criterion,
                "average_band": round(sums[criterion] / counts[criterion], 2),
                "samples": counts[criterion],
            }
            for criterion in sorted(sums)
        ],
    }