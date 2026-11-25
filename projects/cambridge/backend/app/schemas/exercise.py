from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class GenerateExerciseRequest(BaseModel):
    # A level id, not a bare band: "B1" for English and "NO:B1" for any other
    # language. The 2-character limit predates the language dimension and
    # rejected every Norwegian request before it reached the generator.
    level: str = Field(..., min_length=2, max_length=16)
    topic_id: str | None = None
    exercise_type: str | None = None
    difficulty: int | None = Field(default=None, ge=1, le=5)
    part: int | None = Field(default=None, ge=1, le=10)


class ExerciseItemOut(BaseModel):
    id: str
    position: int
    item_type: str
    prompt: str
    options: list[str]
    max_score: float
    metadata: dict[str, Any]


class ExerciseOut(BaseModel):
    id: str
    level: str
    skill: str
    exam_type_id: str | None
    part: int | None
    exercise_type: str
    title: str
    instructions: str
    context: str | None
    difficulty: int
    topics: list[str]
    objectives: list[str] = Field(default_factory=list)
    status: str
    source: str
    provider: str
    model: str
    item_count: int
    items: list[ExerciseItemOut]
    created_at: str
