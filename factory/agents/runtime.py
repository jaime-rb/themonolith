"""Runtime selection: name in, adapter out.

The mapping is the extension point. Adding LangGraph or CrewAI means adding one
entry and its tests; neither the projects nor the workflows change.
"""

from __future__ import annotations

from factory.agents.adapters.mock import MockAdapter
from factory.agents.contracts import AgentAdapter

# Adapters are constructed lazily so importing this module never performs I/O.
_ADAPTERS: dict[str, type] = {
    "mock": MockAdapter,
}


def available_adapters() -> list[str]:
    return sorted(_ADAPTERS)


def create_adapter(name: str | None = None) -> AgentAdapter:
    """Build an adapter by name, defaulting to the mock."""

    key = (name or "mock").strip().lower()
    adapter_class = _ADAPTERS.get(key)
    if adapter_class is None:
        raise ValueError(
            f"Unsupported runtime adapter: {name!r}. "
            f"Available: {', '.join(available_adapters())}."
        )
    return adapter_class()
