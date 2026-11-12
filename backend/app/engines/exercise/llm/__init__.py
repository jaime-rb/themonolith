"""Provider factory. New providers plug in here without changing the engine."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.constants import DEEPSEEK_PROVIDER_ALIASES, STUB_PROVIDERS
from app.engines.exercise.llm.base import (
    ExerciseGenerationUnavailable,
    GeneratedExercise,
    GenerationRequest,
    LLMProvider,
)
from app.engines.exercise.llm.deepseek import DEFAULT_MODEL as DEEPSEEK_MODEL
from app.engines.exercise.llm.deepseek import DeepSeekProvider, parse_json_object
from app.engines.exercise.llm.stub import StubLLMProvider, bank_coverage, bank_index, load_bank

__all__ = [
    "DeepSeekProvider",
    "ExerciseGenerationUnavailable",
    "GeneratedExercise",
    "GenerationRequest",
    "LLMProvider",
    "StubLLMProvider",
    "bank_coverage",
    "bank_index",
    "is_stub_provider",
    "load_bank",
    "get_provider",
    "parse_json_object",
    "resolve_model_name",
]


def is_stub_provider(provider: str | None) -> bool:
    """True when the configured name resolves to the offline curated bank."""

    return (provider or "stub").lower().strip() in STUB_PROVIDERS


def _resolve_model(provider: str, configured: str | None) -> str:
    """Prefer a pinned alias, then an explicit deepseek model, then the default."""

    pinned = DEEPSEEK_PROVIDER_ALIASES.get(provider)
    if pinned:
        return pinned
    if configured and configured.startswith("deepseek"):
        return configured
    return DEEPSEEK_MODEL


def resolve_model_name(provider: str | None, configured: str | None) -> str:
    """Return the model that will actually be used, without building a provider."""

    name = (provider or "stub").lower().strip()
    if is_stub_provider(name):
        return configured or "curated-stub-v1"
    if name == "deepseek" or name in DEEPSEEK_PROVIDER_ALIASES:
        return _resolve_model(name, configured)
    return configured or ""


def get_provider(settings: Settings, examples_dir: Path | None = None) -> LLMProvider:
    provider = (settings.llm_provider or "stub").lower().strip()
    if is_stub_provider(provider):
        return StubLLMProvider(examples_dir or settings.examples_dir, settings.llm_model)
    if provider == "deepseek" or provider in DEEPSEEK_PROVIDER_ALIASES:
        return DeepSeekProvider(
            api_key=settings.llm_api_key,
            model=_resolve_model(provider, settings.llm_model),
            base_url=settings.llm_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
        )
    raise ExerciseGenerationUnavailable(
        f"LLM provider '{provider}' is not configured. "
        "Use 'stub' or 'deepseek', or add an adapter in engines/exercise/llm/.",
        details={"configured_provider": provider},
    )
