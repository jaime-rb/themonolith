"""Transcription queue.

The queue is a table, not an in-memory list: a job survives a restart, a second
worker can pick it up, and the learner can see why something failed. Claiming is
optimistic — pick the oldest pending row, then update it `WHERE status='PENDING'`
and require one affected row — which is safe with SQLite and needs no extra
infrastructure.

Transcription and question generation are deliberately separate actions: this
module only produces text. `services/custom_listening.py` turns text into
questions when the learner asks for it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.engines.knowledge.audio_files import AUDIO_EXTENSIONS, audio_directory
from app.models import TranscriptionJob, User
from app.services.whisper_engine import (
    TranscriptionUnavailable,
    WhisperEngine,
    get_engine,
)

MAX_AUDIO_BYTES = 100 * 1024 * 1024
MIN_TRANSCRIPT_WORDS = 80
MAX_TRANSCRIPT_CHARS = 20000
SUPPORTED_LANGUAGES = ("en", "es", "fr", "de", "it", "pt")


class TranscriptionError(Exception):
    """The request cannot be accepted."""

    def __init__(self, message: str, *, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


def _now() -> datetime:
    return datetime.now(UTC)


def save_audio(data: bytes, filename: str | None) -> tuple[str, str]:
    """Store an upload and return (reference, original name)."""

    if not data:
        raise TranscriptionError("The uploaded file is empty.", code="empty_upload")
    if len(data) > MAX_AUDIO_BYTES:
        raise TranscriptionError(
            f"The audio file is larger than {MAX_AUDIO_BYTES // (1024 * 1024)} MB.",
            code="audio_too_large",
        )
    original = Path(filename or "audio").name
    suffix = Path(original).suffix.lower()
    if suffix not in AUDIO_EXTENSIONS:
        raise TranscriptionError(
            "Unsupported audio format. Allowed: " + ", ".join(AUDIO_EXTENSIONS),
            code="unsupported_audio",
        )
    directory = audio_directory()
    directory.mkdir(parents=True, exist_ok=True)
    reference = f"transcript-{uuid.uuid4().hex}{suffix}"
    (directory / reference).write_bytes(data)
    return reference, original


def enqueue(
    db: Session,
    user: User,
    *,
    data: bytes,
    filename: str | None,
    language: str | None = None,
    settings: Settings | None = None,
) -> TranscriptionJob:
    settings = settings or get_settings()
    if not settings.transcription_enabled:
        raise TranscriptionError(
            "Transcription is disabled on this installation "
            "(CAMBRIDGE_TRANSCRIPTION_ENABLED=false).",
            code="transcription_disabled",
        )
    if language:
        language = language.lower().strip()
        if language not in SUPPORTED_LANGUAGES:
            raise TranscriptionError(
                "Unsupported language. Allowed: " + ", ".join(SUPPORTED_LANGUAGES),
                code="unsupported_language",
            )

    reference, original = save_audio(data, filename)
    job = TranscriptionJob(
        id=uuid.uuid4().hex,
        user_id=user.id,
        audio_ref=reference,
        original_name=original,
        size_bytes=len(data),
        requested_language=language,
        status="PENDING",
        progress=0.0,
        model_size=settings.whisper_model_size,
        device=settings.whisper_device,
        segments=[],
    )
    db.add(job)
    db.commit()
    return job


def claim_next(db: Session) -> TranscriptionJob | None:
    """Atomically take the oldest pending job, or return None."""

    while True:
        candidate = db.scalar(
            select(TranscriptionJob.id)
            .where(TranscriptionJob.status == "PENDING")
            .order_by(TranscriptionJob.created_at)
            .limit(1)
        )
        if candidate is None:
            return None
        claimed = db.execute(
            update(TranscriptionJob)
            .where(
                TranscriptionJob.id == candidate,
                TranscriptionJob.status == "PENDING",
            )
            .values(
                status="RUNNING",
                started_at=_now(),
                progress=0.0,
                attempts=TranscriptionJob.attempts + 1,
                error=None,
            )
        )
        db.commit()
        if claimed.rowcount == 1:
            return db.get(TranscriptionJob, candidate)
        # Another worker won the race; look for the next one.
        db.rollback()


def mark_ready(
    db: Session,
    job: TranscriptionJob,
    *,
    transcript: str,
    language: str | None,
    duration_seconds: float | None,
    segments: list[dict[str, Any]],
) -> TranscriptionJob:
    job.status = "READY"
    job.progress = 1.0
    job.transcript = transcript
    job.language = language
    job.duration_seconds = duration_seconds
    job.segments = segments
    job.error = None
    job.finished_at = _now()
    db.commit()
    return job


def mark_failed(db: Session, job: TranscriptionJob, message: str) -> TranscriptionJob:
    job.status = "FAILED"
    job.error = message
    job.finished_at = _now()
    db.commit()
    return job


def run_job(
    db: Session,
    job: TranscriptionJob,
    *,
    engine: WhisperEngine | None = None,
    settings: Settings | None = None,
) -> TranscriptionJob:
    """Transcribe one claimed job. Never raises: failures are stored."""

    settings = settings or get_settings()
    engine = engine or get_engine()
    path = audio_directory() / job.audio_ref

    def on_progress(value: float) -> None:
        job.progress = value
        db.commit()

    try:
        result = engine.transcribe(
            path, language=job.requested_language, on_progress=on_progress
        )
    except TranscriptionUnavailable as exc:
        return mark_failed(db, job, str(exc))
    except Exception as exc:  # defensive: a worker must not die on one file
        return mark_failed(db, job, f"Unexpected error while transcribing: {exc}")

    return mark_ready(
        db,
        job,
        transcript=result.text,
        language=result.language,
        duration_seconds=result.duration_seconds,
        segments=[segment.as_dict() for segment in result.segments],
    )


def process_one(
    db: Session,
    *,
    engine: WhisperEngine | None = None,
    settings: Settings | None = None,
) -> TranscriptionJob | None:
    job = claim_next(db)
    if job is None:
        return None
    return run_job(db, job, engine=engine, settings=settings)


def retry(db: Session, user_id: int, job_id: str) -> TranscriptionJob:
    job = get_job(db, user_id, job_id)
    if job.status not in {"FAILED", "CANCELLED"}:
        raise TranscriptionError(
            "Only a failed transcription can be retried.", code="not_retryable"
        )
    job.status = "PENDING"
    job.error = None
    job.progress = 0.0
    job.started_at = None
    job.finished_at = None
    db.commit()
    return job


def requeue_stale(db: Session) -> int:
    """Return jobs abandoned by a crashed worker to the queue."""

    stale = db.execute(
        update(TranscriptionJob)
        .where(TranscriptionJob.status == "RUNNING")
        .values(status="PENDING", started_at=None, progress=0.0)
    )
    db.commit()
    return int(stale.rowcount or 0)


def get_job(db: Session, user_id: int, job_id: str) -> TranscriptionJob:
    job = db.get(TranscriptionJob, job_id)
    if job is None or job.user_id != user_id:
        raise TranscriptionError("Transcription job not found.", code="not_found")
    return job


def list_jobs(db: Session, user_id: int, limit: int = 20) -> list[TranscriptionJob]:
    return list(
        db.scalars(
            select(TranscriptionJob)
            .where(TranscriptionJob.user_id == user_id)
            .order_by(TranscriptionJob.created_at.desc())
            .limit(limit)
        ).all()
    )


def update_transcript(db: Session, user_id: int, job_id: str, transcript: str) -> TranscriptionJob:
    job = get_job(db, user_id, job_id)
    if job.status != "READY":
        raise TranscriptionError(
            "The transcript can only be edited once transcription finished.",
            code="not_ready",
        )
    text = (transcript or "").strip()
    if len(text) > MAX_TRANSCRIPT_CHARS:
        raise TranscriptionError(
            f"The transcript is longer than {MAX_TRANSCRIPT_CHARS} characters.",
            code="transcript_too_long",
        )
    job.transcript = text
    job.edited = True
    db.commit()
    return job


def delete_job(db: Session, user_id: int, job_id: str) -> None:
    job = get_job(db, user_id, job_id)
    audio_ref = job.audio_ref
    db.delete(job)
    db.commit()
    if audio_ref:
        try:
            (audio_directory() / audio_ref).unlink(missing_ok=True)
        except OSError:
            pass


def count_pending(db: Session, user_id: int | None = None) -> int:
    stmt = select(func.count(TranscriptionJob.id)).where(
        TranscriptionJob.status.in_(["PENDING", "RUNNING"])
    )
    if user_id is not None:
        stmt = stmt.where(TranscriptionJob.user_id == user_id)
    return int(db.scalar(stmt) or 0)


def word_count(text: str | None) -> int:
    return len([word for word in (text or "").split() if word.strip()])


def serialize(job: TranscriptionJob) -> dict[str, Any]:
    """Client view. The transcript is included: it is the point of the job."""

    transcript = job.transcript
    return {
        "id": job.id,
        "status": job.status,
        "progress": job.progress,
        "attempts": job.attempts,
        "audio_ref": job.audio_ref,
        "original_name": job.original_name,
        "size_bytes": job.size_bytes,
        "language": job.language,
        "requested_language": job.requested_language,
        "duration_seconds": job.duration_seconds,
        "model_size": job.model_size,
        "device": job.device,
        "transcript": transcript,
        "word_count": word_count(transcript),
        "segments": job.segments or [],
        "edited": job.edited,
        "error": job.error,
        "ready_for_generation": job.status == "READY"
        and word_count(transcript) >= MIN_TRANSCRIPT_WORDS,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }


ProgressCallback = Callable[[float], None]
