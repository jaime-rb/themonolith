from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.api.serializers import serialize_session
from app.config import get_settings
from app.constants import LEVEL_CODES
from app.db import get_db
from app.engines.exercise.llm import is_stub_provider
from app.engines.exercise.llm.stub import bank_index
from app.models import User
from app.schemas.session import AdaptiveSessionRequest, CreateSessionRequest
from app.services.adaptive import AdaptiveSessionError, build_plan, plan_summary
from app.services.sessions import SessionError, create_session, finish_session, list_sessions

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _bank_index(level: str) -> dict[str, list[dict[str, str]]] | None:
    settings = get_settings()
    if not is_stub_provider(settings.llm_provider):
        return None
    return bank_index(settings.examples_dir, level)


def _resolve_level(profile: User, level: str | None) -> str:
    if level:
        level = level.upper()
        if level not in LEVEL_CODES:
            raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")
        return level
    if profile.preferred_level in LEVEL_CODES:
        return str(profile.preferred_level)
    return "B1"


@router.post("")
def start_session(
    payload: CreateSessionRequest,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        session = create_session(
            db,
            profile.id,
            mode=payload.mode,
            level=payload.level,
            target_exam=payload.target_exam,
            meta=payload.meta,
        )
    except SessionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return serialize_session(session)


@router.post("/adaptive")
def start_adaptive_session(
    payload: AdaptiveSessionRequest,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Create a multi-exercise session with a stored, resumable plan."""

    level = _resolve_level(profile, payload.level)
    index = _bank_index(level)
    try:
        steps = build_plan(
            db,
            profile.id,
            level,
            size=payload.size,
            bank_index=index,
            # The offline bank has no key word transformations, so asking for
            # rephrasing there would produce steps that can never be generated.
            # Vocabulary works everywhere: a card needs no model.
            include_rephrasing=not is_stub_provider(get_settings().llm_provider),
            include_vocabulary=True,
        )
    except AdaptiveSessionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not steps:
        raise HTTPException(
            status_code=503,
            detail="No practicable topics are available for this level with the current provider.",
        )

    session = create_session(
        db,
        profile.id,
        mode="ADAPTIVE",
        level=level,
        target_exam=profile.target_exam,
        meta={"plan": [step.as_dict() for step in steps], "summary": plan_summary(steps)},
    )
    return {**serialize_session(session), "plan": [step.as_dict() for step in steps]}


@router.get("")
def get_sessions(
    profile: User = Depends(get_current_profile), db: Session = Depends(get_db)
) -> list[dict[str, object]]:
    return [serialize_session(session) for session in list_sessions(db, profile.id)]


@router.post("/{session_id}/finish")
def finish(
    session_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    session = finish_session(db, profile.id, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return serialize_session(session)
