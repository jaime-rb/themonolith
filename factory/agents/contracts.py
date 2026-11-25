"""The common agent contract.

Every runtime speaks this dialect, whatever framework runs underneath. That is
the whole point: a workflow names an agent and an action, and the adapter is the
only code that knows whether that becomes a LangGraph node, a CrewAI task or a
function call.

The contract is deliberately small. A task says what to do and what it already
knows; a result says what happened and what it produced. Anything a specific
framework needs can live in `context` until it earns a field.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class AgentTask(BaseModel):
    """One unit of work handed to one agent."""

    task_id: str
    project_id: str
    agent_id: str
    instruction: str
    # Free-form inputs: the workflow's outputs so far, the project's config, a
    # file path. Typed per adapter if it wants to be, opaque here.
    context: dict[str, Any] = Field(default_factory=dict)


class AgentResult(BaseModel):
    """What came back, success or failure.

    A failed task is a *result*, not an exception: a workflow needs to decide
    whether to retry, skip or stop, and that decision is easier when the failure
    carries the same shape as success.
    """

    task_id: str
    status: str = "ok"
    output: dict[str, Any] = Field(default_factory=dict)
    artifacts: list[str] = Field(default_factory=list)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == "ok" and self.error is None


@runtime_checkable
class AgentAdapter(Protocol):
    """What a runtime must implement to be usable by the factory."""

    name: str

    async def execute(self, task: AgentTask) -> AgentResult:
        """Run one task and return its result without raising for agent errors."""
        ...

    async def health_check(self) -> bool:
        """True when the runtime is ready to accept tasks."""
        ...
