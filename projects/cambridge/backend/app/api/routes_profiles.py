"""Profile endpoints.

Creating or selecting a profile issues the signed cookie that every other
endpoint uses to resolve the active learner. There is no password: this is a
local convenience, not authentication.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import clear_profile_cookie, get_optional_profile, set_profile_cookie
from app.db import get_db
from app.models import Attempt, User
from app.schemas.profile import (
    AVATAR_COLORS,
    AvatarPalette,
    ProfileCreate,
    ProfileMe,
    ProfileOut,
    ProfileUpdate,
)
from app.services.profiles import (
    ProfileError,
    ProfileNameInvalid,
    ProfileNotFound,
    archive_profile,
    create_profile,
    delete_profile,
    get_profile,
    list_profiles,
    mark_active,
    rename_profile,
)

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _attempt_counts(db: Session, user_ids: list[int]) -> dict[int, int]:
    if not user_ids:
        return {}
    rows = db.execute(
        select(Attempt.user_id, func.count(Attempt.id))
        .where(Attempt.user_id.in_(user_ids))
        .group_by(Attempt.user_id)
    ).all()
    return {user_id: count for user_id, count in rows}


def serialize_profile(user: User, attempts: int = 0) -> dict[str, object]:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "avatar_color": user.avatar_color,
        "preferred_level": user.preferred_level,
        "preferred_language": user.preferred_language,
        "level_by_language": dict(user.level_by_language or {}),
        "theme": user.theme,
        "accent": user.accent,
        "target_exam": user.target_exam,
        "last_active_at": user.last_active_at.isoformat() if user.last_active_at else None,
        "archived_at": user.archived_at.isoformat() if user.archived_at else None,
        "attempts": attempts,
    }


@router.get("", response_model=list[ProfileOut])
def get_profiles(
    include_archived: bool = Query(default=False), db: Session = Depends(get_db)
) -> list[dict[str, object]]:
    profiles = list_profiles(db, include_archived=include_archived)
    counts = _attempt_counts(db, [profile.id for profile in profiles])
    return [serialize_profile(profile, counts.get(profile.id, 0)) for profile in profiles]


@router.get("/palette", response_model=AvatarPalette)
def get_palette() -> dict[str, list[str]]:
    return {"colors": list(AVATAR_COLORS)}


@router.get("/me", response_model=ProfileMe)
def get_me(
    profile: User | None = Depends(get_optional_profile), db: Session = Depends(get_db)
) -> dict[str, object]:
    if profile is None:
        return {"profile": None}
    count = db.scalar(select(func.count(Attempt.id)).where(Attempt.user_id == profile.id)) or 0
    return {"profile": serialize_profile(profile, count)}


@router.post("", response_model=ProfileOut, status_code=status.HTTP_201_CREATED)
def create(
    payload: ProfileCreate,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        user = create_profile(
            db,
            display_name=payload.display_name,
            avatar_color=payload.avatar_color,
            preferred_level=payload.preferred_level,
            preferred_language=payload.preferred_language,
        )
    except ProfileNameInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    set_profile_cookie(response, user.id)
    return serialize_profile(user)


@router.patch("/{profile_id}", response_model=ProfileOut)
def update(
    profile_id: int,
    payload: ProfileUpdate,
    response: Response,
    active: User | None = Depends(get_optional_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        if payload.archived is not None:
            archive_profile(db, profile_id, archived=payload.archived)
        user = rename_profile(
            db,
            profile_id,
            display_name=payload.display_name,
            avatar_color=payload.avatar_color,
            preferred_level=payload.preferred_level,
            preferred_language=payload.preferred_language,
            theme=payload.theme,
            accent=payload.accent,
            target_exam=payload.target_exam,
        )
    except ProfileNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProfileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if user.archived_at is not None and active is not None and active.id == user.id:
        clear_profile_cookie(response)
    count = db.scalar(select(func.count(Attempt.id)).where(Attempt.user_id == user.id)) or 0
    return serialize_profile(user, count)


@router.post("/{profile_id}/select", response_model=ProfileOut)
def select_profile(
    profile_id: int, response: Response, db: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        user = get_profile(db, profile_id)
    except ProfileNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    user = mark_active(db, user)
    set_profile_cookie(response, user.id)
    count = db.scalar(select(func.count(Attempt.id)).where(Attempt.user_id == user.id)) or 0
    return serialize_profile(user, count)


@router.post("/clear", status_code=status.HTTP_204_NO_CONTENT)
def clear(response: Response) -> Response:
    clear_profile_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(
    profile_id: int, response: Response, db: Session = Depends(get_db)
) -> Response:
    try:
        delete_profile(db, profile_id)
    except ProfileNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProfileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    clear_profile_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
