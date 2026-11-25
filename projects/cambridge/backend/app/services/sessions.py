"""Study session lifecycle."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import LEVEL_CODES, PRACTICE_MODES
from app.models import StudySession


class SessionError(Exception):
    pass


def create_session(
    db: Session,
    user_id: int,
    *,
    mode: str = "TOPIC",
    level: str | None = None,
    target_exam: str | None = None,
    meta: dict[str, Any] | None = None,
) -> StudySession:
    mode = (mode or "TOPIC").upper()
    if mode not in PRACTICE_MODES:
        raise SessionError(f"Unknown practice mode '{mode}'")
    if level:
        level = level.upper()
        if level not in LEVEL_CODES:
            raise SessionError(f"Unknown level '{level}'")
    session = StudySession(
        id=uuid.uuid4().hex,
        user_id=user_id,
        mode=mode,
        level_code=level,
        target_exam=target_exam,
        meta=meta or {},
    )
    db.add(session)
    db.commit()
    return session


def finish_session(db: Session, user_id: int, session_id: str) -> StudySession | None:
    session = db.get(StudySession, session_id)
    if session is None or session.user_id != user_id:
        return None
    session.finished_at = datetime.now(timezone.utc)
    db.commit()
    return session


def list_sessions(db: Session, user_id: int, *, limit: int = 20) -> list[StudySession]:
    return list(
        db.scalars(
            select(StudySession)
            .where(StudySession.user_id == user_id)
            .order_by(StudySession.started_at.desc())
            .limit(limit)
        ).all()
    )
