"""Lessons: the theory a task assumes.

An exercise tests something the learner is expected to have studied. Until now
the app never explained *what*: a generated item on verb-second order assumed
knowledge of verb-second order and offered no way to acquire it. A lesson is that
explanation, attached to the topics it covers, so a topic can be studied before
(or after) it is practised.

Lessons are content, like the syllabus: an operator imports them, and the app
ships a seed for both languages.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Boolean, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Lesson(Base, TimestampMixin):
    """One explanation of one topic at one level.

    A lesson is keyed by ``(level_code, topic_id)`` because the same topic is a
    different lesson at A1 and C1: "relative clauses" for a beginner is *who* and
    *which*; for an advanced learner it is reduction and non-defining clauses.

    ``topic_id`` points at the topic it explains, which is what links a lesson to
    the exercises generated for that topic. It is nullable so a lesson can cover
    an exam technique that no single topic owns ("how Part 4 is marked").
    """

    __tablename__ = "lessons"
    __table_args__ = (
        Index("ix_lessons_level_topic", "level_code", "topic_id"),
        Index("ix_lessons_language_slug", "language", "slug"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # "B1" for English, "NO:B1" for Norwegian: the same key the exercises use, so
    # a lesson is found by the level the learner is practising at.
    level_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    # Denormalised from level_code so a language filter needs no join. Kept in
    # sync by the importer, which derives it from the level key.
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en", index=True)

    # Stable identifier inside a language and level, e.g. "verb-second-word-order".
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # One or two sentences: what the learner will be able to do afterwards.
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # The topic this explains, when it maps to one.
    topic_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    # The skill or exam task the lesson prepares: READING, WRITING, KEY_WORD_
    # TRANSFORMATION… so a lesson can be found from the task, not only the topic.
    task_type: Mapped[str] = mapped_column(String(40), nullable=False, default="GENERAL")
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    # Estimated reading time, shown so the learner knows the cost before opening.
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=5)

    # The lesson body, as an ordered list of blocks rather than one blob of HTML:
    #   {"kind": "paragraph" | "rule" | "examples" | "table" | "warning" | "tip",
    #    ...}
    # Structured blocks keep the renderer in control of typography and let the
    # same content be printed, spoken or exported later.
    sections: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)

    source: Mapped[str] = mapped_column(String(120), nullable=False, default="seed")
    version: Mapped[str] = mapped_column(String(20), nullable=False, default="1.0")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)


class TopicExplanation(Base, TimestampMixin):
    """A generated explanation of one guide block, cached forever.

    The lesson guides are finer-grained than the lesson catalogue: 588 blocks
    against a few hundred hand-written lessons. Writing them by hand is not the
    goal, so each block's explanation is produced on first open and stored, and
    every later open reads the stored copy instead of paying for another model
    call.

    Keyed by ``(language, level_code, topic_key)`` rather than by database id:
    the key is derived from the guide file, so re-importing the guide updates the
    explanation in place instead of orphaning it.
    """

    __tablename__ = "topic_explanations"
    __table_args__ = (
        UniqueConstraint(
            "language", "level_code", "topic_key", name="uq_topic_explanation_key"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    language: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    level_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    # The block's stable slug inside the level, e.g. "present-continuous".
    topic_key: Mapped[str] = mapped_column(String(160), nullable=False)

    # The human title, kept so a cached row is readable without the guide file.
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    # The catalogue topic this block practises, when one exists.
    topic_id: Mapped[str | None] = mapped_column(String(80), nullable=True)

    markdown: Mapped[str] = mapped_column(Text, nullable=False, default="")
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    model: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    # Which prompt produced it. Bumping the prompt version marks old rows stale
    # instead of silently mixing two styles of explanation.
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False, default="v1")
