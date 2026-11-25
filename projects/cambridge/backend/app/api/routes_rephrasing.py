"""Rephrasing endpoints: the structure catalogue and its exercises."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_optional_profile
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


class MixedRephrasingRequest(BaseModel):
    level: str
    item_count: int = Field(default=service.ITEMS_PER_EXERCISE, ge=2, le=service.MAX_ITEMS)
    category: str | None = None
    q: str | None = Field(default=None, max_length=100)


@router.get("/catalogue")
def catalogue(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    """Every structure, grouped by level and category, with counts."""

    return service.catalogue(db)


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


@router.post("/mixed")
def generate_mixed(
    payload: MixedRephrasingRequest,
    profile: User | None = Depends(get_optional_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Write one exercise whose items each test a different structure.

    This is what \"practise now\" asks for: six items of one transformation stop
    testing anything after the first, because the learner has already worked out
    the pattern. The structures are the ones most in need of practice for this
    profile, so the variety is still the variety that matters.
    """

    try:
        exercise = service.generate_mixed_exercise(
            db,
            get_settings(),
            level=_level(payload.level),
            category=payload.category,
            query=payload.q,
            user_id=profile.id if profile else None,
            item_count=payload.item_count,
        )
    except service.RephrasingError as exc:
        raise _fail(exc) from exc
    return serialize_exercise(exercise)
