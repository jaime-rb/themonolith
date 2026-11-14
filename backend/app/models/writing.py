"""Writing tasks, submissions and their evaluations."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, utcnow


class WritingTask(Base, TimestampMixin):
    """A writing task imported from ``writing_tasks.json``."""

    __tablename__ = "writing_tasks"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    level_code: Mapped[str] = mapped_column(
        ForeignKey("levels.code"), type_=String(16), nullable=False, index=True
    )
    part: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    task_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    min_words: Mapped[int] = mapped_column(Integer, nullable=False)
    max_words: Mapped[int] = mapped_column(Integer, nullable=False)
    recommended_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    criteria: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    topic_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    content_checks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    version: Mapped[str] = mapped_column(String(20), nullable=False, default="1.0")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)


class WritingSubmission(Base):
    """A learner's text. Immutable: revisions create a new row."""

    __tablename__ = "writing_submissions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(
        ForeignKey("writing_tasks.id"), nullable=False, index=True
    )
    level_code: Mapped[str] = mapped_column(String(16), nullable=False)
    part: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    task_type: Mapped[str] = mapped_column(String(30), nullable=False)

    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_words: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_words: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    root_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    previous_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    time_spent_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class WritingEvaluation(Base):
    __tablename__ = "writing_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    submission_id: Mapped[str] = mapped_column(
        ForeignKey("writing_submissions.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    overall: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    statistics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="heuristic")
    model: Mapped[str] = mapped_column(String(80), nullable=False, default="rules-v1")
    criteria_version: Mapped[str] = mapped_column(String(20), nullable=False, default="v1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
