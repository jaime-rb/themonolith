"""Timed mock exams.

A mock exam is a snapshot: the parts and exercises are fixed when it starts, so
editing the catalogue later cannot change what a learner already sat. Answers are
stored separately from the generated report, which makes "partial progress" a
first-class state rather than a special case.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

STATUSES: tuple[str, ...] = ("IN_PROGRESS", "SUBMITTED", "EXPIRED")


class MockExam(Base, TimestampMixin):
    __tablename__ = "mock_exams"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    level_code: Mapped[str] = mapped_column(
        ForeignKey("levels.code"), type_=String(16), nullable=False, index=True
    )
    # The paper section this mock covers: USE_OF_ENGLISH, LISTENING, WRITING…
    skill: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="IN_PROGRESS", index=True
    )

    # Timing is computed from the official section duration, scaled to the
    # coverage this build can produce.
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    official_duration_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # [{part, name, exercise_id, item_count, task_type, skipped_reason}]
    plan: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    answers: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)

    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    max_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    scale_score: Mapped[int | None] = mapped_column(Integer, nullable=True)

    report: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    graded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
