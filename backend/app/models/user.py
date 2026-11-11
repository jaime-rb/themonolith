"""Users. Sprint 1 runs with a single local user."""

from __future__ import annotations

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False, default="Local learner")

    # Level of practice the learner prefers, independent from the exam target.
    preferred_level: Mapped[str | None] = mapped_column(String(2), nullable=True)
    target_exam: Mapped[str | None] = mapped_column(String(80), nullable=True)
