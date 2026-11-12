"""Provider factory. New providers plug in here without changing the engine."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.engines.exercise.llm.base import (
    ExerciseGenerationUnavailable,
    GeneratedExercise,
    GenerationRequest,
    LLMProvider,
)
from app.engines.exercise.llm.stub import StubLLMProvider, bank_coverage, bank_index, load_bank

__all__ = [
    "ExerciseGenerationUnavailable",
    "GeneratedExercise",
    "GenerationRequest",
    "LLMProvider",
    "StubLLMProvider",
    "bank_coverage",
    "bank_index",
    "load_bank",
    "get_provider",
]


def get_provider(settings: Settings, examples_dir: Path | None = None) -> LLMProvider:
    provider = (settings.llm_provider or "stub").lower()
    if provider == "stub":
        return StubLLMProvider(examples_dir or settings.examples_dir, settings.llm_model)
    raise ExerciseGenerationUnavailable(
        f"LLM provider '{provider}' is not configured. Add an adapter in engines/exercise/llm/.",
        details={"configured_provider": provider},
    )
