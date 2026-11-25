"""Transcription endpoints.

Two responsibilities are kept apart on purpose:

- `POST /transcriptions` queues audio for local faster-whisper and returns a job.
- `POST /transcriptions/{id}/generate` turns a finished transcript into a
  listening task.

Nothing here calls a cloud speech-to-text service, and generation never runs
automatically after transcription: the learner reviews the text first, because
speech recognition errors would otherwise become wrong questions.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.config import get_settings
from app.db import get_db
from app.models import User
from app.services import (
    custom_listening,
    listening as listening_service,
    listening_paper,
    transcription,
)
from app.services.whisper_engine import get_engine

router = APIRouter(prefix="/listening", tags=["listening", "transcription"])

_CLIENT_ERRORS = {
    "empty_upload",
    "audio_too_large",
    "unsupported_audio",
    "unsupported_language",
    "transcription_disabled",
    "not_found",
    "not_ready",
    "not_retryable",
    "transcript_too_long",
    "transcript_too_short",
    "invalid_part",
    "format_not_generatable",
    "theme_too_long",
}


def _status_for(code: str) -> int:
    if code == "not_found":
        return 404
    if code in _CLIENT_ERRORS:
        return 400
    return 503


@router.get("/transcription/info")
def transcription_info(
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """What this installation will use to transcribe. No key, no cloud."""

    settings = get_settings()
    engine = get_engine()
    return {
        **engine.info(),
        "enabled": settings.transcription_enabled,
        "worker": settings.transcription_worker,
        "max_audio_bytes": transcription.MAX_AUDIO_BYTES,
        "min_transcript_words": transcription.MIN_TRANSCRIPT_WORDS,
        "languages": list(transcription.SUPPORTED_LANGUAGES),
        "pending_jobs": transcription.count_pending(db, profile.id),
    }


@router.post("/transcriptions", status_code=201)
def create_transcription(
    audio: UploadFile = File(...),
    language: str | None = Form(None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        job = transcription.enqueue(
            db,
            profile,
            data=audio.file.read(),
            filename=audio.filename,
            language=language,
        )
    except transcription.TranscriptionError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc
    return transcription.serialize(job)


@router.get("/transcriptions")
def list_transcriptions(
    limit: int = Query(default=20, ge=1, le=100),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    jobs = transcription.list_jobs(db, profile.id, limit=limit)
    return [transcription.serialize(job) for job in jobs]


@router.get("/transcriptions/{job_id}")
def get_transcription(
    job_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        job = transcription.get_job(db, profile.id, job_id)
    except transcription.TranscriptionError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc
    return transcription.serialize(job)


@router.patch("/transcriptions/{job_id}")
def edit_transcription(
    job_id: str,
    transcript: str = Form(...),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        job = transcription.update_transcript(db, profile.id, job_id, transcript)
    except transcription.TranscriptionError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc
    return transcription.serialize(job)


@router.post("/transcriptions/{job_id}/retry")
def retry_transcription(
    job_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        job = transcription.retry(db, profile.id, job_id)
    except transcription.TranscriptionError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc
    return transcription.serialize(job)


@router.delete("/transcriptions/{job_id}", status_code=204)
def delete_transcription(
    job_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> None:
    try:
        transcription.delete_job(db, profile.id, job_id)
    except transcription.TranscriptionError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc


@router.post("/transcriptions/{job_id}/generate", status_code=201)
def generate_from_transcription(
    job_id: str,
    level: str = Form(...),
    part: int = Form(...),
    play_limit: int = Form(2),
    title: str | None = Form(None),
    instructions: str | None = Form(None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Separate action: turn a finished transcript into questions."""

    try:
        job = transcription.get_job(db, profile.id, job_id)
    except transcription.TranscriptionError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc

    if job.status != "READY" or not job.transcript:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "The transcription is not ready yet.",
                "code": "not_ready",
                "status": job.status,
            },
        )

    try:
        exercise = custom_listening.generate_task(
            db,
            get_settings(),
            level=level,
            transcript=job.transcript,
            part=part,
            play_limit=play_limit,
            title=title or job.original_name or None,
            instruction=instructions,
            existing_audio_ref=job.audio_ref,
        )
    except custom_listening.CustomListeningError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc

    return listening_service.get_listening(db, profile, exercise.id)


def _paper_payload(summary: dict[str, object], db: Session, profile: User) -> dict[str, object]:
    """Serialise a paper summary with each created task ready for the UI."""

    exercises = summary.pop("exercises", []) or []
    summary["tasks"] = [
        listening_service.get_listening(db, profile, exercise.id) for exercise in exercises
    ]
    return summary


@router.post("/transcriptions/{job_id}/generate-paper", status_code=201)
def generate_paper_from_transcription(
    job_id: str,
    level: str = Form(...),
    parts: str | None = Form(None),
    play_limit: int = Form(2),
    title: str | None = Form(None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Build every part of a paper from one finished transcription.

    `parts` is an optional comma-separated list; without it every part that can
    be generated faithfully is included.
    """

    try:
        job = transcription.get_job(db, profile.id, job_id)
    except transcription.TranscriptionError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc

    if job.status != "READY" or not job.transcript:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "The transcription is not ready yet.",
                "code": "not_ready",
                "status": job.status,
            },
        )

    selected = _parse_parts(parts)
    try:
        summary = listening_paper.generate_paper(
            db,
            get_settings(),
            level=level,
            transcript=job.transcript,
            parts=selected,
            play_limit=play_limit,
            title=title or job.original_name or None,
            existing_audio_ref=job.audio_ref,
        )
    except custom_listening.CustomListeningError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc

    return _paper_payload(summary, db, profile)


def _parse_parts(raw: str | None) -> list[int] | None:
    if not raw or not raw.strip():
        return None
    values: list[int] = []
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            values.append(int(chunk))
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": f"'{chunk}' is not a part number. Use a comma-separated list.",
                    "code": "invalid_part",
                },
            ) from exc
    return values or None


@router.post("/papers/auto", status_code=201)
def generate_auto_paper(
    level: str = Form(...),
    parts: str | None = Form(None),
    theme: str | None = Form(None),
    play_limit: int = Form(2),
    title: str | None = Form(None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Write a complete listening paper from scratch.

    No audio and no transcript are needed: the model writes an original script
    for each part and the questions about it. `theme` optionally steers the
    subject ("urban planning", "a job interview", …).
    """

    selected = _parse_parts(parts)
    try:
        summary = listening_paper.generate_auto_paper(
            db,
            get_settings(),
            level=level,
            parts=selected,
            theme=theme,
            play_limit=play_limit,
            title=title,
        )
    except custom_listening.CustomListeningError as exc:
        raise HTTPException(
            status_code=_status_for(exc.code), detail={"message": str(exc), "code": exc.code}
        ) from exc

    return _paper_payload(summary, db, profile)


@router.get("/papers/parts")
def paper_parts(
    level: str = Query(...),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Which parts of a paper can be generated, and which are left out."""

    level = level.upper()
    generatable, skipped = listening_paper.available_paper_parts(db, level)
    return {
        "level": level,
        "generatable": [spec.as_dict() for spec in generatable],
        "skipped": [outcome.as_dict() for outcome in skipped],
        "total_items": sum(spec.item_count for spec in generatable),
    }
