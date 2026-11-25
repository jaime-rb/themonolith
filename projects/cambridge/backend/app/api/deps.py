"""Shared request dependencies."""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import REPO_ROOT, get_settings
from app.db import get_db
from app.models import User
from app.services.profile_cookie import ProfileSigner
from app.services.profiles import ProfileNotFound, get_profile

SECRET_FILE = REPO_ROOT / "database" / "session.secret"


@lru_cache
def _secret_from_file() -> str:
    SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    if SECRET_FILE.exists():
        value = SECRET_FILE.read_text(encoding="utf-8").strip()
        if value:
            return value
    value = secrets.token_urlsafe(48)
    SECRET_FILE.write_text(value, encoding="utf-8")
    try:
        SECRET_FILE.chmod(0o600)
    except OSError:
        pass
    return value


@lru_cache
def get_signer() -> ProfileSigner:
    settings = get_settings()
    return ProfileSigner(settings.session_secret or _secret_from_file())


def describe_secret_source() -> str:
    settings = get_settings()
    return "env" if settings.session_secret else str(Path(SECRET_FILE))


def set_profile_cookie(response: Response, user_id: int) -> str:
    settings = get_settings()
    token = get_signer().sign(user_id)
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_max_age_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        path="/",
    )
    return token


def clear_profile_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(key=settings.session_cookie_name, path="/")


def _token_from_request(request: Request) -> str | None:
    settings = get_settings()
    return request.cookies.get(settings.session_cookie_name)


def get_current_profile(
    request: Request, db: Session = Depends(get_db)
) -> User:
    """Resolve the active profile from the signed cookie.

    Every learning endpoint depends on this, so a request can never reach
    another profile's data by supplying a different id.
    """

    settings = get_settings()
    token = _token_from_request(request)
    parsed = get_signer().unsign(
        token, max_age_seconds=settings.session_max_age_days * 86400
    )
    if parsed is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No active profile. Select or create a profile first.",
        )
    try:
        return get_profile(db, parsed.user_id)
    except ProfileNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="The active profile no longer exists. Select a profile.",
        ) from exc


def get_optional_profile(
    request: Request, db: Session = Depends(get_db)
) -> User | None:
    settings = get_settings()
    parsed = get_signer().unsign(
        _token_from_request(request), max_age_seconds=settings.session_max_age_days * 86400
    )
    if parsed is None:
        return None
    user = db.get(User, parsed.user_id)
    if user is None or user.archived_at is not None:
        return None
    return user
