"""Adapter base: the parts every runtime shares.

There is almost nothing here, and that is the point. A base class that knew
about prompts or models would leak one runtime's assumptions into every other.
It holds only what is genuinely common: a name and a record of the tasks it has
been asked to run, which is what makes a mock usable in a workflow test.
"""

from __future__ import annotations

from factory.agents.contracts import AgentResult, AgentTask


class BaseAdapter:
    """Convenience base for adapters that do not need a framework object."""

    name = "base"

    def __init__(self) -> None:
        self.seen: list[AgentTask] = []

    def record(self, task: AgentTask) -> None:
        self.seen.append(task)

    async def health_check(self) -> bool:  # pragma: no cover - overridden
        return True

    async def execute(self, task: AgentTask) -> AgentResult:  # pragma: no cover
        raise NotImplementedError
