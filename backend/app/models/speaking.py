"""Speaking tasks, recordings and their evaluations.

Audio is stored only with explicit consent. Without consent a submission is
analysed and then the recording is not written to disk.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, utcnow


class SpeakingTask(Base, TimestampMixin):
    __tablename__ = "speaking_tasks"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    level_code: Mapped[str] = mapped_column(
        ForeignKey("levels.code"), type_=String(16), nullable=False, index=True
    )
    part: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    task_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    prompts: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    preparation_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    speaking_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    min_words: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    criteria: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    topic_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    version: Mapped[str] = mapped_column(String(20), nullable=False, default="1.0")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)


class SpeakingSubmission(Base):
    __tablename__ = "speaking_submissions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(
        ForeignKey("speaking_tasks.id"), nullable=False, index=True
    )
    level_code: Mapped[str] = mapped_column(String(16), nullable=False)
    part: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    task_type: Mapped[str] = mapped_column(String(30), nullable=False)

    transcript: Mapped[str] = mapped_column(Text, nullable=False, default="")
    transcript_source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="MANUAL"
    )
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    audio_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    audio_mime: Mapped[str | None] = mapped_column(String(80), nullable=True)
    audio_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    audio_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class SpeakingEvaluation(Base):
    __tablename__ = "speaking_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    submission_id: Mapped[str] = mapped_column(
        ForeignKey("speaking_submissions.id", ondelete="CASCADE"), nullable=False, unique=True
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
