"""Writing request/response schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class WritingTaskOut(BaseModel):
    id: str
    level: str
    part: int
    task_type: str
    title: str
    instructions: str
    min_words: int
    max_words: int
    recommended_minutes: int
    criteria: list[str]
    topics: list[str]


class WritingSubmitRequest(BaseModel):
    task_id: str
    text: str = Field(..., min_length=1)
    previous_id: str | None = None
    time_spent_seconds: int | None = Field(default=None, ge=0, le=86400)


class CriterionOut(BaseModel):
    criterion: str
    band: float
    label: str
    comment: str
    evidence: list[str]


class WritingEvaluationOut(BaseModel):
    criteria: list[CriterionOut]
    overall: dict[str, Any]
    statistics: dict[str, Any]
    provider: str
    model: str
    criteria_version: str


class WritingSubmissionOut(BaseModel):
    id: str
    task_id: str
    task_title: str
    level: str
    part: int
    task_type: str
    instructions: str
    text: str
    word_count: int
    min_words: int
    max_words: int
    version: int
    root_id: str | None
    previous_id: str | None
    created_at: str | None
    evaluation: WritingEvaluationOut | None
