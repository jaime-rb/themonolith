"""Profile request/response schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.services.profiles import AVATAR_COLORS, MAX_NAME, MIN_NAME


class ProfileOut(BaseModel):
    id: int
    username: str
    display_name: str
    avatar_color: str
    preferred_level: str | None
    # "en" or "no": the language this profile is studying.
    preferred_language: str = "en"
    # Band chosen per language, e.g. {"en": "C1", "no": "NO:B1"}.
    level_by_language: dict[str, str] = {}
    # Appearance, per profile: "light" | "dark" | "system", and an accent name.
    theme: str = "system"
    accent: str = "teal"
    target_exam: str | None
    last_active_at: str | None
    archived_at: str | None
    attempts: int = 0


class ProfileCreate(BaseModel):
    display_name: str = Field(..., min_length=MIN_NAME, max_length=MAX_NAME)
    avatar_color: str | None = None
    preferred_level: str | None = None
    preferred_language: str | None = None
    theme: str | None = None
    accent: str | None = None


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=MIN_NAME, max_length=MAX_NAME)
    avatar_color: str | None = None
    preferred_level: str | None = None
    preferred_language: str | None = None
    theme: str | None = None
    accent: str | None = None
    target_exam: str | None = None
    archived: bool | None = None


class ProfileMe(BaseModel):
    profile: ProfileOut | None


class AvatarPalette(BaseModel):
    colors: list[str]


__all__ = [
    "AVATAR_COLORS",
    "AvatarPalette",
    "ProfileCreate",
    "ProfileMe",
    "ProfileOut",
    "ProfileUpdate",
]
