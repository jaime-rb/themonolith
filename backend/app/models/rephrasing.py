"""Grammar structures that Cambridge asks learners to rephrase.

This is a catalogue, not content: each row is one transformation the exam expects
("Not only... but also", "Passive with reporting verbs"), and the exercise itself
is generated when a learner practises it. Keeping the list in the database means
an operator can import their own without touching code, the same way word lists
work.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class RephrasingStructure(Base, TimestampMixin):
    """One transformation pattern at one level."""

    __tablename__ = "rephrasing_structures"
    __table_args__ = (
        # The same pattern legitimately appears at two levels as two entries:
        # inversion is C1 and C2 work, and a learner picking C1 should not be
        # served the C2 wording. The level is part of the identity.
        UniqueConstraint("level", "text_key", name="uq_rephrasing_structure"),
        Index("ix_rephrasing_level_category", "level", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    level: Mapped[str] = mapped_column(String(2), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    # As the learner reads it, with the original spelling and punctuation.
    text: Mapped[str] = mapped_column(String(300), nullable=False)
    # Lowercased and whitespace-collapsed, for de-duplication only.
    text_key: Mapped[str] = mapped_column(String(300), nullable=False)
    # Where the list came from, so an operator can find the file later.
    source: Mapped[str] = mapped_column(String(120), nullable=False, default="manual")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
