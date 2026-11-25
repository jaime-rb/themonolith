from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LevelOut(BaseModel):
    code: str
    name: str
    exam_name: str
    # "en" or "no"; the client groups the level picker by this.
    language: str = "en"
    sort_order: int
    topics_count: int = 0


class TopicSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str
    category: str
    difficulty: int
    levels: list[str]
    subtopics: list[str]
    tags: list[str]
    exercise_types: list[str]
    # When this profile last answered something on the topic, or None if it has
    # never been practised. The practice list sorts and labels by it.
    last_practised_at: datetime | None = None
    # True when a lesson explains this topic at the requested level. The list
    # tags these "Lesson" and the rest "Extra", so the learner knows whether
    # there is theory to read before practising.
    has_lesson: bool = False


class TopicRelationOut(BaseModel):
    topic_id: str
    name: str
    relation_type: str


class TopicDetail(TopicSummary):
    level_requirements: dict[str, list[str]]
    prerequisites: list[str]
    examples: list[Any]
    version: str
    exercise_count: int = 0
    progress: dict[str, Any] | None = None
    related_topics: list[TopicRelationOut] = Field(default_factory=list)


class ImportReportOut(BaseModel):
    topics_created: int
    topics_updated: int
    topics_deactivated: int
    relations: int
    exam_types: int
    objectives: int
    warnings: list[dict[str, str]] = Field(default_factory=list)
    errors: list[dict[str, str]] = Field(default_factory=list)
