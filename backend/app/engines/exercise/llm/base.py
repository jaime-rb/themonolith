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
    # A guide block can be studied and practised even when the exercise
    # catalogue has no matching topic. These three fields are how that focus
    # reaches the provider: the provider builds its prompt from the request
    # alone, so anything not here never reaches the model.
    block_label: str | None = None
    focus: list[str] = field(default_factory=list)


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


class JsonCompletionProvider(Protocol):
    """Optional capability: ask the model for a JSON object from any prompt.

    Exercise generation is not the only place a model is useful; listening
    items written from a user's transcript need the same transport with a
    different prompt. Keeping it as a separate protocol means a provider can
    support one capability without pretending to support the other.
    """

    name: str
    model: str

    def complete_json(self, prompt: str, *, system: str | None = None) -> dict[str, Any]:
        """Return the parsed JSON object the model produced."""


class TextCompletionProvider(Protocol):
    """Optional capability: ask the model for free-form text.

    A grammar explanation is prose, not a data structure. Requesting it as JSON
    means the model escapes newlines and markdown syntax inside a string, which
    it does badly at length. This capability exists so explanations can be asked
    for as plain text.
    """

    name: str
    model: str

    def complete_text(self, prompt: str, *, system: str | None = None) -> str:
        """Return the model's answer as raw text."""


class ExerciseGenerationUnavailable(Exception):
    """Raised when no provider or no content can satisfy the request."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}
