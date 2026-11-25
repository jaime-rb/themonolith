"""Sequential workflow engine.

v0.1.0 runs steps one at a time, in dependency order. That is a deliberate
choice, not a limitation of the design: the contract already carries the graph,
so parallel execution is an engine change with no manifest change.

Every step's result is kept. A workflow that stops on a failed step still
returns what the earlier steps produced, because "it failed at step 3" is only
useful together with what step 1 and 2 said.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from factory.agents.contracts import AgentAdapter, AgentResult, AgentTask
from factory.workflows.contracts import Workflow, topological_order, validate_workflow


@dataclass
class WorkflowRun:
    workflow_id: str
    project_id: str
    status: str = "ok"
    results: dict[str, AgentResult] = field(default_factory=dict)
    # Outputs declared by a step, flattened, so a later step can read them
    # without knowing which step produced them.
    outputs: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "project_id": self.project_id,
            "status": self.status,
            "steps": {
                step_id: result.model_dump() for step_id, result in self.results.items()
            },
            "outputs": self.outputs,
            "error": self.error,
        }


class WorkflowEngine:
    def __init__(self, adapter: AgentAdapter) -> None:
        self.adapter = adapter

    async def run(
        self, workflow: Workflow, *, project_id: str, stop_on_error: bool = True
    ) -> WorkflowRun:
        problems = validate_workflow(workflow)
        if problems:
            raise ValueError("; ".join(problems))

        run = WorkflowRun(workflow_id=workflow.id, project_id=project_id)
        for step in topological_order(workflow):
            task = AgentTask(
                task_id=f"{workflow.id}:{step.id}",
                project_id=project_id,
                agent_id=step.agent,
                instruction=step.action,
                # Everything learned so far, so a step is not blind to the work
                # that made it possible.
                context={"outputs": dict(run.outputs)},
            )
            result = await self.adapter.execute(task)
            run.results[step.id] = result
            if result.ok:
                for name in step.outputs:
                    run.outputs[name] = result.output
            elif stop_on_error:
                run.status = "error"
                run.error = f"Step {step.id!r} failed: {result.error or result.status}"
                return run
        return run
