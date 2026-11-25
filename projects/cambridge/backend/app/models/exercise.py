"""Exercises, their items and answer keys."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Exercise(Base, TimestampMixin):
    __tablename__ = "exercises"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    level_code: Mapped[str] = mapped_column(
        ForeignKey("levels.code"), type_=String(16), nullable=False, index=True
    )
    skill: Mapped[str] = mapped_column(String(30), nullable=False, default="USE_OF_ENGLISH")
    exam_type_id: Mapped[str | None] = mapped_column(
        ForeignKey("exam_types.id"), nullable=True, index=True
    )
    part: Mapped[int | None] = mapped_column(Integer, nullable=True)
    exercise_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)

    title: Mapped[str] = mapped_column(String(180), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False, default=2)

    topic_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    # Practice started from a lesson is tagged with its block, e.g.
    # "en:B1:present-continuous". That tag is what lets the lesson list say when
    # a block was last practised, including blocks the topic catalogue has no
    # equivalent for.
    guide_block: Mapped[str | None] = mapped_column(
        String(160), nullable=True, index=True
    )
    objective_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    # --- Listening -------------------------------------------------------
    # Transcript and playback settings live on the exercise because a listening
    # task is an exercise with skill=LISTENING. The transcript is never sent to
    # the client before the attempt is submitted.
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_ref: Mapped[str | None] = mapped_column(String(300), nullable=True)
    audio_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="SYNTHESISED")
    play_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    voice_hint: Mapped[str | None] = mapped_column(String(20), nullable=True)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="VALIDATED", index=True)
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="CURATED")
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="stub")
    model: Mapped[str] = mapped_column(String(80), nullable=False, default="curated-stub-v1")
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False, default="v1")
    validator_version: Mapped[str] = mapped_column(String(20), nullable=False, default="v1")
    generation_meta: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    validation: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    items: Mapped[list["ExerciseItem"]] = relationship(
        back_populates="exercise",
        cascade="all, delete-orphan",
        order_by="ExerciseItem.position",
        lazy="selectin",
    )


class ExerciseItem(Base):
    __tablename__ = "exercise_items"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    exercise_id: Mapped[str] = mapped_column(
        ForeignKey("exercises.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    item_type: Mapped[str] = mapped_column(String(40), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    max_score: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, nullable=False, default=dict)

    exercise: Mapped[Exercise] = relationship(back_populates="items")
    answer_key: Mapped["AnswerKey | None"] = relationship(
        back_populates="item", cascade="all, delete-orphan", uselist=False, lazy="selectin"
    )


class AnswerKey(Base):
    __tablename__ = "answer_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    item_id: Mapped[str] = mapped_column(
        ForeignKey("exercise_items.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    accepted_answers: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    rule: Mapped[str] = mapped_column(String(30), nullable=False, default="NORMALIZED")
    score: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    criteria_version: Mapped[str] = mapped_column(String(20), nullable=False, default="v1")

    item: Mapped[ExerciseItem] = relationship(back_populates="answer_key")
