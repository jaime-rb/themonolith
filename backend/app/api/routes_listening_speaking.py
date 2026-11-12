"""Listening and speaking endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile, get_signer
from app.api.serializers import iso
from app.constants import LEVEL_CODES
from app.db import get_db
from app.engines.knowledge.audio_files import audio_media_type
from app.models import SpeakingEvaluation, SpeakingSubmission, User
from app.services import listening as listening_service
from app.services import listening_audio as playback
from app.services import speaking as speaking_service
from app.services.listening import ListeningError, ListeningNotFound
from app.services.speaking import (
    InvalidSpeakingSubmission,
    SpeakingSubmissionNotFound,
    SpeakingTaskNotFound,
)

router = APIRouter(tags=["listening", "speaking"])


def _level(level: str | None, fallback: str | None) -> str:
    value = (level or fallback or "B1").upper()
    if value not in LEVEL_CODES:
        raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")
    return value


# --------------------------------------------------------------------------
# Listening
# --------------------------------------------------------------------------


@router.get("/listening/tasks")
def listening_tasks(
    level: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return listening_service.list_listening(
        db, profile, _level(level, profile.preferred_level)
    )


@router.get("/listening/tasks/{exercise_id}")
def listening_task(
    exercise_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return listening_service.get_listening(db, profile, exercise_id)
    except ListeningNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/listening/tasks/{exercise_id}/play")
def listening_play(
    exercise_id: str,
    practice: bool = Query(default=False),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Register a play and, for recorded audio, return a playback token."""

    try:
        exercise = listening_service.load_exercise(db, exercise_id)
        return playback.start_play(db, get_signer(), profile, exercise, practice=practice)
    except ListeningNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except playback.ListeningPlaybackError as exc:
        raise HTTPException(
            status_code=409, detail={"message": str(exc), "code": exc.code}
        ) from exc


@router.get("/listening/tasks/{exercise_id}/audio")
def listening_audio(
    exercise_id: str,
    token: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Stream recorded audio. Range requests are supported by FileResponse."""

    try:
        exercise = listening_service.load_exercise(db, exercise_id)
        path = playback.authorised_audio(db, get_signer(), profile, exercise, token)
    except ListeningNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except playback.ListeningPlaybackError as exc:
        raise HTTPException(
            status_code=403, detail={"message": str(exc), "code": exc.code}
        ) from exc

    return FileResponse(
        path,
        media_type=audio_media_type(path),
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'inline; filename="{path.name}"',
        },
    )


@router.get("/listening/tasks/{exercise_id}/transcript")
def listening_transcript(
    exercise_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return listening_service.reveal_transcript(db, profile.id, exercise_id)
    except ListeningNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ListeningError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# --------------------------------------------------------------------------
# Speaking
# --------------------------------------------------------------------------


def _serialise_submission(
    submission: SpeakingSubmission, evaluation: SpeakingEvaluation | None, task_title: str
) -> dict[str, object]:
    return {
        "id": submission.id,
        "task_id": submission.task_id,
        "task_title": task_title,
        "level": submission.level_code,
        "part": submission.part,
        "task_type": submission.task_type,
        "transcript": submission.transcript,
        "transcript_source": submission.transcript_source,
        "word_count": submission.word_count,
        "duration_seconds": submission.duration_seconds,
        "has_audio": submission.audio_path is not None,
        "audio_bytes": submission.audio_bytes,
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


@router.get("/speaking/tasks")
def speaking_tasks(
    level: str | None = Query(default=None),
    part: int | None = Query(default=None, ge=1, le=10),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    resolved = _level(level, profile.preferred_level)
    return [
        speaking_service.serialize_task(task)
        for task in speaking_service.list_tasks(db, resolved, part=part)
    ]


@router.post("/speaking/submissions", status_code=201)
async def submit_speaking(
    task_id: str = Form(...),
    transcript: str = Form(...),
    duration_seconds: float = Form(...),
    transcript_source: str = Form(default="MANUAL"),
    audio_consent: bool = Form(default=False),
    audio: UploadFile | None = File(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    payload: tuple[bytes, str] | None = None
    if audio is not None:
        payload = (await audio.read(), audio.content_type or "application/octet-stream")
    try:
        submission, evaluation = speaking_service.submit(
            db,
            user_id=profile.id,
            task_id=task_id,
            transcript=transcript,
            duration_seconds=duration_seconds,
            transcript_source=transcript_source,
            audio=payload,
            audio_consent=audio_consent,
        )
    except SpeakingTaskNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidSpeakingSubmission as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    task = db.get(speaking_service.SpeakingTask, submission.task_id)
    return _serialise_submission(submission, evaluation, task.title if task else submission.task_id)


@router.get("/speaking/submissions")
def list_speaking_submissions(
    level: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    resolved = _level(level, profile.preferred_level) if level else None
    rows = speaking_service.list_submissions(db, profile.id, level=resolved, limit=limit)
    titles: dict[str, str] = {}
    if resolved:
        titles = {task.id: task.title for task in speaking_service.list_tasks(db, resolved)}
    result = []
    for submission, evaluation in rows:
        title = titles.get(submission.task_id)
        if title is None:
            task = db.get(speaking_service.SpeakingTask, submission.task_id)
            title = task.title if task else submission.task_id
        result.append(_serialise_submission(submission, evaluation, title))
    return result


@router.get("/speaking/submissions/{submission_id}")
def get_speaking_submission(
    submission_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        submission, evaluation = speaking_service.get_submission(db, profile.id, submission_id)
    except SpeakingSubmissionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    task = db.get(speaking_service.SpeakingTask, submission.task_id)
    return _serialise_submission(
        submission, evaluation, task.title if task else submission.task_id
    )


@router.delete("/speaking/submissions/{submission_id}", status_code=204)
def delete_speaking_submission(
    submission_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> None:
    try:
        speaking_service.delete_submission(db, profile.id, submission_id)
    except SpeakingSubmissionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/speaking/audio")
def delete_speaking_audio(
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    removed = speaking_service.delete_all_audio(db, profile.id)
    return {"removed": removed, "evaluations_kept": True}


@router.get("/speaking/stats")
def speaking_stats(
    level: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    resolved = _level(level, profile.preferred_level)
    return speaking_service.speaking_stats(db, profile.id, resolved)
