"""Vocabulary review endpoints.

Content is whatever was imported with `scripts/import_wordlist.py`; this module
never ships a word list of its own. Progress is per profile like everything else.
"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.config import get_settings
from app.db import get_db
from app.models import User
from app.services import vocabulary as service

router = APIRouter(prefix="/vocabulary", tags=["vocabulary"])

_STATUS_FOR = {
    "not_found": 404,
    "unknown_level": 400,
    "invalid_result": 400,
    "provider_unsupported": 503,
    "provider_error": 502,
}


def _fail(exc: service.VocabularyError) -> HTTPException:
    return HTTPException(
        status_code=_STATUS_FOR.get(exc.code, 400),
        detail={"message": str(exc), "code": exc.code},
    )


class ReviewRequest(BaseModel):
    entry_id: int
    result: str = Field(description="known, forgot or unsure")


@router.get("/session")
def session(
    background: BackgroundTasks,
    level: str | None = Query(default=None),
    limit: int = Query(default=service.MAX_SESSION, ge=1, le=service.MAX_SESSION),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Words due now plus a few new ones.

    The meanings are written after the reply goes out, so the card is already on
    screen while a model works on it. The endpoint stays fast even when a dozen
    definitions have to be written from scratch.
    """

    resolved = (level or profile.preferred_level or "B1").upper()
    try:
        body = service.due_words(db, profile, level=resolved, limit=limit)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc

    missing = [card["id"] for card in body["cards"] if not card["definition"]]  # type: ignore[index]
    if missing:
        background.add_task(service.prefetch_definitions, missing)
    return body


@router.post("/review")
def review(
    payload: ReviewRequest,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return service.review_word(
            db, profile, entry_id=payload.entry_id, result=payload.result
        )
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.post("/{entry_id}/define")
def define(
    entry_id: int,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Write a definition for a word the imported list left blank.

    The result is stored on the entry, so it is paid for once and shared by every
    profile using this database.
    """

    try:
        return service.describe_word(
            db, profile, entry_id=entry_id, settings=get_settings()
        )
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.post("/{entry_id}/dismiss")
def dismiss(
    entry_id: int,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """I already knew this one: skip it without pretending it was a review."""

    try:
        return service.dismiss_word(db, profile, entry_id=entry_id)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.delete("/{entry_id}/state", status_code=200)
def reset(
    entry_id: int,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return service.reset_word(db, profile, entry_id=entry_id)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.get("/words")
def words(
    level: str | None = Query(default=None),
    status: str | None = Query(default=None),
    topic: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    if status and status not in {"new", "learning", "known"}:
        raise HTTPException(status_code=400, detail="status must be new, learning or known")
    return service.list_words(
        db,
        profile,
        level=level.upper() if level else None,
        status=status,
        topic=topic,
        query=q,
        limit=limit,
        offset=offset,
    )


@router.get("/stats")
def stats(
    level: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return service.stats(db, profile, level=level.upper() if level else None)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.get("/topics")
def topics(
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return service.topics(db)
