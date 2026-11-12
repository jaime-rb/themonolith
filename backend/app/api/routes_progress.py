from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.api.serializers import serialize_progress
from app.config import get_settings
from app.constants import CATEGORIES, LEVEL_CODES
from app.db import get_db
from app.engines.exercise.llm import is_stub_provider
from app.engines.exercise.llm.stub import bank_coverage
from app.engines.learning.dashboard import build_dashboard
from app.engines.learning.errors import list_errors, resolve_error
from app.engines.learning.recommender import recommend_topics
from app.models import Topic, TopicProgress, User

router = APIRouter(tags=["progress"])


def _available_topic_ids(level: str) -> set[str] | None:
    settings = get_settings()
    if not is_stub_provider(settings.llm_provider):
        return None
    return set(bank_coverage(settings.examples_dir, level).keys())


def _default_level(profile: User, level: str | None) -> str:
    if level:
        level = level.upper()
        if level not in LEVEL_CODES:
            raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")
        return level
    if profile.preferred_level in LEVEL_CODES:
        return str(profile.preferred_level)
    return "B1"


def _mastery_label(mastery: float) -> str:
    if mastery >= 0.8:
        return "strong"
    if mastery >= 0.55:
        return "developing"
    return "needs_work"


@router.get("/progress/summary")
def progress_summary(
    level: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    resolved_level = _default_level(profile, level)
    return build_dashboard(
        db,
        profile.id,
        resolved_level,
        available_topic_ids=_available_topic_ids(resolved_level),
    )


@router.get("/progress/topics")
def topic_progress(
    level: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    resolved_level = _default_level(profile, level)
    topics = {topic.id: topic for topic in db.scalars(select(Topic)).all()}
    rows = db.scalars(
        select(TopicProgress).where(TopicProgress.user_id == profile.id)
    ).all()
    rows = [row for row in rows if row.topic_id in topics and resolved_level in (topics[row.topic_id].levels or [])]
    results = []
    for row in sorted(rows, key=lambda item: item.mastery):
        topic = topics[row.topic_id]
        data = serialize_progress(row)
        data.update(
            {
                "name": topic.name,
                "category": topic.category,
                "mastery_label": _mastery_label(row.mastery),
            }
        )
        results.append(data)
    return results


@router.get("/progress/recommendations")
def recommendations(
    level: str | None = Query(default=None),
    limit: int = Query(default=3, ge=1, le=10),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    resolved_level = _default_level(profile, level)
    return [
        item.as_dict()
        for item in recommend_topics(
            db,
            profile.id,
            resolved_level,
            limit=limit,
            available_topic_ids=_available_topic_ids(resolved_level),
        )
    ]


@router.get("/errors")
def error_bank(
    level: str | None = Query(default=None),
    category: str | None = Query(default=None),
    resolved: bool | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    if level:
        level = level.upper()
        if level not in LEVEL_CODES:
            raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")
    if category and category not in CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Unknown category '{category}'")
    return list_errors(
        db, profile.id, level=level, category=category, resolved=resolved, limit=limit
    )


@router.post("/errors/{error_id}/resolve")
def resolve(
    error_id: int,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    if not resolve_error(db, profile.id, error_id):
        raise HTTPException(status_code=404, detail="Error not found")
    return {"id": error_id, "resolved": True}
