"""Local profiles.

Profiles identify a learner on this device. They are deliberately **not**
authentication: there is no password, no email and no recovery flow. Their only
purpose is to keep each learner's history, progress and statistics isolated.
"""

from __future__ import annotations

from datetime import datetime

from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False, default="Local learner")
    avatar_color: Mapped[str] = mapped_column(String(20), nullable=False, default="#0f5f5a")

    # Level of practice the learner prefers, independent from the exam target.
    # Both are bound to one language: "B1" is English, "no:B1" is Norwegian.
    preferred_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # The language the profile is studying. Cambridge English by default, so
    # every existing profile keeps working untouched.
    preferred_language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    # The band this profile last chose *in each language*, e.g.
    # ``{"en": "C1", "no": "NO:B1"}``. One ``preferred_level`` cannot hold both:
    # choosing B1 in Norwegian must not overwrite the C1 the learner had picked
    # in English, and switching back has to restore it.
    level_by_language: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    target_exam: Mapped[str | None] = mapped_column(String(80), nullable=True)

    # Appearance, per profile. Two learners on one device can want different
    # themes; it is their preference, not the machine's.
    # "light" | "dark" | "system"
    theme: Mapped[str] = mapped_column(String(10), nullable=False, default="system")
    # Accent colour name; see ACCENTS in the client.
    accent: Mapped[str] = mapped_column(String(20), nullable=False, default="teal")

    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
