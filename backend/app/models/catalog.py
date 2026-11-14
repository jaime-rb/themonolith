"""Catalogue tables: levels, exams, topics and topic relations."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Language(Base, TimestampMixin):
    """A language the trainer teaches.

    Two are defined: Cambridge English and Norwegian (Norskprøven). The row is
    mostly descriptive — what matters is that ``Level.language`` points at it, so
    a level can never be ambiguous between "B1 English" and "B1 Norwegian".
    """

    __tablename__ = "languages"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    exam_family: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Level(Base, TimestampMixin):
    """One CEFR band of one language.

    ``code`` is the global key: English keeps the bare band (``B1``) and any
    other language is prefixed (``no:B1``). ``language`` is stored explicitly as
    well so the database can be queried by it without parsing the code.
    """

    __tablename__ = "levels"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en", index=True)
    name: Mapped[str] = mapped_column(String(20), nullable=False)
    exam_name: Mapped[str] = mapped_column(String(80), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    exam_types: Mapped[list["ExamType"]] = relationship(back_populates="level")


class ExamType(Base, TimestampMixin):
    __tablename__ = "exam_types"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    level_code: Mapped[str] = mapped_column(
        ForeignKey("levels.code"), type_=String(16), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False, default="1.0")

    # Full exam structure: skills, parts, timing, task types and instructions.
    structure: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    level: Mapped[Level] = relationship(back_populates="exam_types")


class Topic(Base, TimestampMixin):
    __tablename__ = "topics"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)

    difficulty: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    level_requirements: Mapped[dict[str, list[str]]] = mapped_column(JSON, nullable=False, default=dict)
    levels: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    subtopics: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    exercise_types: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    prerequisites: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    examples: Mapped[list[Any]] = mapped_column(JSON, nullable=False, default=list)

    version: Mapped[str] = mapped_column(String(20), nullable=False, default="1.0")
    source: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)


class TopicRelation(Base):
    __tablename__ = "topic_relations"
    __table_args__ = (UniqueConstraint("topic_id", "related_topic_id", "relation_type"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topics.id"), nullable=False, index=True)
    related_topic_id: Mapped[str] = mapped_column(ForeignKey("topics.id"), nullable=False, index=True)
    relation_type: Mapped[str] = mapped_column(String(30), nullable=False, default="prerequisite")

    topic: Mapped[Topic] = relationship(foreign_keys=[topic_id])
    related_topic: Mapped[Topic] = relationship(foreign_keys=[related_topic_id])


class LearningObjective(Base, TimestampMixin):
    """A level objective imported from ``learning_objectives.json``.

    Objectives give exercises a stable pedagogical target beyond the topic
    list, and let the analytics and recommendations group performance the way
    the syllabus defines it.
    """

    __tablename__ = "learning_objectives"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    level_code: Mapped[str] = mapped_column(
        ForeignKey("levels.code"), type_=String(16), nullable=False, index=True
    )
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    skill: Mapped[str] = mapped_column(String(30), nullable=False, default="USE_OF_ENGLISH")
    topic_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    success_criteria: Mapped[str] = mapped_column(Text, nullable=False, default="")
    version: Mapped[str] = mapped_column(String(20), nullable=False, default="1.0")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
