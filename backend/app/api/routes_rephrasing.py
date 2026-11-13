"""Rephrasing endpoints: the structure catalogue and its exercises."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.api.serializers import serialize_exercise
from app.config import get_settings
from app.constants import LEVEL_CODES
from app.db import get_db
from app.models import User
from app.services import rephrasing as service

router = APIRouter(prefix="/rephrasing", tags=["rephrasing"])

_STATUS_FOR = {
    "not_found": 404,
    "no_topics": 409,
    "provider_unsupported": 503,
    "provider_error": 502,
    "invalid_generated": 502,
}


def _fail(exc: service.RephrasingError) -> HTTPException:
    return HTTPException(
        status_code=_STATUS_FOR.get(exc.code, 400),
        detail={"message": str(exc), "code": exc.code},
    )


def _level(value: str) -> str:
    level = value.upper()
    if level not in LEVEL_CODES:
        raise HTTPException(status_code=400, detail=f"Unknown level '{value}'")
    return level


class GenerateRephrasingRequest(BaseModel):
    structure_id: int
    item_count: int = Field(default=service.ITEMS_PER_EXERCISE, ge=1, le=service.MAX_ITEMS)


@router.get("/catalogue")
def catalogue(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    """Every structure, grouped by level and category, with counts."""

    return service.catalogue(db)


@router.get("/next")
def next_practice(
    level: str = Query(description="CEFR level, e.g. B2"),
    category: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """One structure to practise right now.

    Never practised first, then the one untouched for longest, with the choice
    random inside each tier so the button does not always serve the same
    structure. The profile matters: only attempts the learner submitted count as
    practice, so a structure they merely generated an exercise for is still due.
    """

    try:
        return service.next_structure(
            db,
            level=_level(level),
            category=category,
            query=q,
            user_id=profile.id,
        )
    except service.RephrasingError as exc:
        raise _fail(exc) from exc


@router.get("/structures")
def structures(
    level: str = Query(description="CEFR level, e.g. B2"),
    category: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=400, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return service.list_structures(
        db, level=_level(level), category=category, query=q, limit=limit
    )


@router.get("/progress")
def progress(
    level: str = Query(description="CEFR level, e.g. B2"),
    db: Session = Depends(get_db),
) -> dict[int, dict[str, int]]:
    """How many exercises exist per structure, keyed by structure id."""

    return service.structure_progress(db, level=_level(level))


@router.post("/generate")
def generate(
    payload: GenerateRephrasingRequest,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Write one key word transformation exercise for a structure.

    The exercise is stored like any other, so it is corrected by the same
    deterministic corrector and its mistakes reach the error bank.
    """

    try:
        exercise = service.generate_exercise(
            db,
            get_settings(),
            structure_id=payload.structure_id,
            item_count=payload.item_count,
        )
    except service.RephrasingError as exc:
        raise _fail(exc) from exc
    return serialize_exercise(exercise)
