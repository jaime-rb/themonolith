"""Vocabulary entries and per-learner review state.

An entry is shared content (word, part of speech, CEFR level, topic). State is
per learner, so two profiles on the same device learn at their own pace.

The review columns mirror `review_schedule` on purpose: the same scheduler and
the same `next_review` function drive both, so "due tomorrow" means the same
thing whether it refers to a grammar topic or a single word.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

CEFR_LEVELS: tuple[str, ...] = ("A1", "A2", "B1", "B2", "C1", "C2")
STATUSES: tuple[str, ...] = ("new", "learning", "known")

# How hard the gap exercise is asked to be. "standard" rules options out at a
# glance; "hard" makes every option plausible and decides on collocation,
# dependent preposition, register or a subtle difference in meaning.
DIFFICULTIES: tuple[str, ...] = ("standard", "hard")
DEFAULT_DIFFICULTY = "standard"

# The marker a stored sentence uses where the word was removed. Kept as a
# constant because the prompt, the validation and the renderer all have to agree
# on it.
CLOZE_GAP = "___"


class VocabularyEntry(Base, TimestampMixin):
    """One dictionary sense: `abandon` as a B2 verb is not `abandon` as C1."""

    __tablename__ = "vocabulary_entries"
    __table_args__ = (
        # A sense is the surface form plus its part of speech and guideword, and
        # the level is part of the identity: "at least" is listed at A2, B1 and
        # B2 as three different senses. Leaving the level out merged them and
        # lost two of the three.
        UniqueConstraint(
            "word_key", "part_of_speech", "guideword", "cefr_level",
            name="uq_vocab_sense_level",
        ),
        Index("ix_vocab_level_pos", "cefr_level", "part_of_speech"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Lowercased, trimmed surface form used for lookup and de-duplication.
    word_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    # As shown to the learner, preserving case and diacritics.
    display: Mapped[str] = mapped_column(String(120), nullable=False)
    part_of_speech: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    guideword: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    cefr_level: Mapped[str] = mapped_column(String(2), nullable=False, index=True)
    topic: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    example: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Who wrote the definition: NULL/"imported" for a source file, otherwise
    # "ai:<provider>/<model>". A meaning written by a model must be visible as
    # such, because it is not a dictionary entry and can be wrong.
    definition_source: Mapped[str | None] = mapped_column(String(120), nullable=True)

    # Where the row came from. Free text so an operator can record their own
    # licence reference; the app never claims a list it did not import.
    source: Mapped[str] = mapped_column(String(120), nullable=False, default="manual")
    source_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    states: Mapped[list["VocabularyState"]] = relationship(
        back_populates="entry", cascade="all, delete-orphan"
    )


class VocabularyState(Base):
    """Per-learner progress for one entry."""

    __tablename__ = "vocabulary_states"
    __table_args__ = (
        UniqueConstraint("user_id", "entry_id", name="uq_vocab_state"),
        Index("ix_vocab_state_due", "user_id", "due_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("vocabulary_entries.id", ondelete="CASCADE"), nullable=False, index=True
    )

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new")
    due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    interval_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ease: Mapped[float] = mapped_column(Float, nullable=False, default=2.5)
    reps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lapses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_result: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reviews: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    entry: Mapped[VocabularyEntry] = relationship(back_populates="states")


class VocabularyCloze(Base, TimestampMixin):
    """One fill-the-gap sentence for a word at one difficulty, written once.

    Stored per entry rather than per learner: the sentence tests the word, not
    the person, so regenerating it for every profile would pay for the same
    content twice and give two learners two different exercises for one word.

    It is stored per *difficulty* as well, because the two are genuinely
    different exercises: the standard one can be answered by ruling out absurd
    options, the hard one cannot. Keeping them under separate keys means turning
    the option on never overwrites the sentence the learner already has, and
    turning it off costs nothing.
    """

    __tablename__ = "vocabulary_clozes"
    __table_args__ = (
        UniqueConstraint(
            "entry_id", "difficulty", name="uq_vocab_cloze_entry_difficulty"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("vocabulary_entries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # "standard" or "hard"; part of the identity, never rewritten in place.
    difficulty: Mapped[str] = mapped_column(
        String(20), nullable=False, default=DEFAULT_DIFFICULTY, index=True
    )
    # The sentence with CLOZE_GAP where the word was removed.
    sentence: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(String(120), nullable=False)
    # JSON array of exactly three wrong options, as generated.
    distractors: Mapped[str] = mapped_column(Text, nullable=False)
    # "ai:<provider>/<model>", so a generated sentence is never mistaken for
    # corpus material.
    source: Mapped[str] = mapped_column(String(120), nullable=False, default="manual")

    entry: Mapped[VocabularyEntry] = relationship()
