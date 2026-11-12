"""Transcription jobs: uploaded audio waiting to become text.

A job is the queue row *and* the storage record. Keeping them together means an
uploaded recording has a stable identity before any exercise exists, so
transcription (queued work) and question generation (a separate action) can be
triggered independently.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

STATUSES: tuple[str, ...] = ("PENDING", "RUNNING", "READY", "FAILED", "CANCELLED")


class TranscriptionJob(Base, TimestampMixin):
    __tablename__ = "transcription_jobs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # The audio lives in data/audio/listening/ like any other recording, so the
    # playback endpoint and this queue share one storage rule.
    audio_ref: Mapped[str] = mapped_column(String(300), nullable=False)
    original_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    requested_language: Mapped[str | None] = mapped_column(String(10), nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", index=True
    )
    progress: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    model_size: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    device: Mapped[str] = mapped_column(String(20), nullable=False, default="cpu")

    language: Mapped[str | None] = mapped_column(String(10), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    segments: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def is_finished(self) -> bool:
        return self.status in {"READY", "FAILED", "CANCELLED"}
