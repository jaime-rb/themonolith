from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api import user_id
from app.api.serializers import serialize_session
from app.db import get_db
from app.schemas.session import CreateSessionRequest
from app.services.sessions import SessionError, create_session, finish_session, list_sessions

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("")
def start_session(
    payload: CreateSessionRequest, db: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        session = create_session(
            db,
            user_id(),
            mode=payload.mode,
            level=payload.level,
            target_exam=payload.target_exam,
            meta=payload.meta,
        )
    except SessionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return serialize_session(session)


@router.get("")
def get_sessions(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    return [serialize_session(session) for session in list_sessions(db, user_id())]


@router.post("/{session_id}/finish")
def finish(session_id: str, db: Session = Depends(get_db)) -> dict[str, object]:
    session = finish_session(db, user_id(), session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return serialize_session(session)
