"""Statistics endpoints (plan §20).

All endpoints resolve the profile from the signed cookie. The client never
supplies a user id.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.constants import EXERCISE_TYPES, LEVEL_CODES, SKILLS
from app.db import get_db
from app.engines.analytics.periods import PeriodError
from app.engines.analytics.service import (
    StatsFilters,
    build_by_exercise_type,
    build_by_skill,
    build_by_topic,
    build_compare,
    build_error_stats,
    build_evolution,
    build_overview,
    build_retention,
    parse_period,
)
from app.models import User

router = APIRouter(prefix="/stats", tags=["statistics"])


def _filters(profile: User, params: StatsQuery) -> StatsFilters:
    if params.level and params.level.upper() not in LEVEL_CODES:
        raise HTTPException(status_code=400, detail=f"Unknown level '{params.level}'")
    if params.exercise_type and params.exercise_type.upper() not in EXERCISE_TYPES:
        raise HTTPException(
            status_code=400, detail=f"Unknown exercise type '{params.exercise_type}'"
        )
    if params.skill and params.skill.upper() not in SKILLS:
        raise HTTPException(status_code=400, detail=f"Unknown skill '{params.skill}'")
    try:
        period = parse_period(params.date_from, params.date_to, params.granularity)
    except PeriodError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return StatsFilters(
        profile.id,
        period,
        level=params.level,
        exercise_type=params.exercise_type,
        skill=params.skill,
        difficulty=params.difficulty,
    )


class StatsQuery:
    """Shared filters for every statistics endpoint."""

    def __init__(
        self,
        date_from: str | None = Query(default=None, alias="from", description="YYYY-MM-DD"),
        date_to: str | None = Query(default=None, alias="to", description="YYYY-MM-DD"),
        granularity: str | None = Query(default=None, description="day | week | month"),
        level: str | None = Query(default=None),
        exercise_type: str | None = Query(default=None),
        skill: str | None = Query(default=None),
        difficulty: int | None = Query(default=None, ge=1, le=5),
    ) -> None:
        self.date_from = date_from
        self.date_to = date_to
        self.granularity = granularity
        self.level = level
        self.exercise_type = exercise_type
        self.skill = skill
        self.difficulty = difficulty


@router.get("/overview")
def overview(
    params: StatsQuery = Depends(),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    filters = _filters(profile, params)
    return build_overview(db, filters)


@router.get("/by-exercise-type")
def by_exercise_type(
    params: StatsQuery = Depends(),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    filters = _filters(profile, params)
    return build_by_exercise_type(db, filters)


@router.get("/by-skill")
def by_skill(
    params: StatsQuery = Depends(),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    filters = _filters(profile, params)
    return build_by_skill(db, filters)


@router.get("/by-topic")
def by_topic(
    params: StatsQuery = Depends(),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    filters = _filters(profile, params)
    return build_by_topic(db, filters)


@router.get("/evolution")
def evolution(
    params: StatsQuery = Depends(),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    filters = _filters(profile, params)
    return build_evolution(db, filters)


@router.get("/errors")
def errors(
    params: StatsQuery = Depends(),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    filters = _filters(profile, params)
    return build_error_stats(db, filters)


@router.get("/retention")
def retention(
    params: StatsQuery = Depends(),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    filters = _filters(profile, params)
    return build_retention(db, filters)


@router.get("/compare")
def compare(
    params: StatsQuery = Depends(),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    filters = _filters(profile, params)
    return build_compare(db, filters)
