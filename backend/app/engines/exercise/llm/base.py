"""Provider-agnostic LLM interface for exercise generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class GenerationRequest:
    level: str
    topic_id: str | None
    topic_name: str | None
    exercise_type: str
    difficulty: int | None = None
    part: int | None = None


@dataclass
class GeneratedExercise:
    payload: dict[str, Any]
    provider: str
    model: str
    meta: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    name: str
    model: str

    def generate_exercise(self, request: GenerationRequest) -> GeneratedExercise:
        """Return a structured exercise payload ready for validation."""


class ExerciseGenerationUnavailable(Exception):
    """Raised when no provider or no content can satisfy the request."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}
