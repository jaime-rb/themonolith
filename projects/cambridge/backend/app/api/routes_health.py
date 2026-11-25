from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import __version__
from app.config import get_settings
from app.db import get_db
from app.engines.exercise.llm import resolve_model_name
from app.models import Attempt, Exercise, Topic

router = APIRouter(tags=["health"])


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, object]:
    settings = get_settings()
    counts = {
        "topics": db.scalar(select(func.count(Topic.id))) or 0,
        "exercises": db.scalar(select(func.count(Exercise.id))) or 0,
        "attempts": db.scalar(select(func.count(Attempt.id))) or 0,
    }
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": __version__,
        "environment": settings.environment,
        "network_exposed": settings.is_network_exposed,
        "host": settings.host,
        "port": settings.port,
        "llm_provider": settings.llm_provider,
        "llm_model": resolve_model_name(settings.llm_provider, settings.llm_model),
        "llm_ready": settings.llm_ready,
        "transcription": {
            "enabled": settings.transcription_enabled,
            "worker": settings.transcription_worker,
            "engine": "faster-whisper",
            "model_size": settings.whisper_model_size,
            "device": settings.whisper_device,
        },
        "counts": counts,
    }
