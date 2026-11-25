"""The mock adapter: a runtime that proves the plumbing.

It answers deterministically and records what it was asked, so a workflow test
can assert the order, the inputs and the outputs without a model, a network or a
key. When a real adapter is added, the workflow tests keep running against the
mock and only the adapter's own tests change.

It is also the reference for what an adapter must do: never raise for an agent
failure (return a result with `error` set), and keep `health_check` honest.
"""

from __future__ import annotations

from factory.agents.adapters.base import BaseAdapter
from factory.agents.contracts import AgentResult, AgentTask


class MockAdapter(BaseAdapter):
    """Echoes the task back with a deterministic, inspectable payload."""

    name = "mock"

    async def health_check(self) -> bool:
        return True

    async def execute(self, task: AgentTask) -> AgentResult:
        self.record(task)
        if not task.instruction.strip():
            # An empty instruction is a caller bug, and the workflow should see
            # a failed step rather than an agent that "succeeded" doing nothing.
            return AgentResult(
                task_id=task.task_id,
                status="error",
                error="Empty instruction.",
            )
        return AgentResult(
            task_id=task.task_id,
            status="ok",
            output={
                "agent_id": task.agent_id,
                "project_id": task.project_id,
                "instruction": task.instruction,
                "adapter": self.name,
                # Echoing the context makes a workflow test able to assert that
                # outputs from earlier steps actually reached this one.
                "context_keys": sorted(task.context),
            },
        )
