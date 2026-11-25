"""Workflow contracts: a process described as data.

A workflow is a list of steps with dependencies, and nothing in it names a
framework. `development.yaml` says the architect designs and then the developer
implements; whether that is one model, three, or a human on either side is the
runtime's business.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class WorkflowStep(BaseModel):
    id: str
    agent: str
    action: str
    depends_on: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)


class WorkflowCompletion(BaseModel):
    require_all_steps: bool = True
    require_review_approval: bool = False
    require_tests_passed: bool = False


class Workflow(BaseModel):
    id: str
    name: str
    description: str = ""
    trigger: str = ""
    steps: list[WorkflowStep]
    completion: WorkflowCompletion = Field(default_factory=WorkflowCompletion)

    def step_ids(self) -> set[str]:
        return {step.id for step in self.steps}


def validate_workflow(workflow: Workflow) -> list[str]:
    """Return the structural problems, empty when the workflow is sound.

    Returning a list rather than raising keeps a validator useful for a report:
    an operator wants all the problems from one manifest, not the first.
    """

    problems: list[str] = []
    ids = [step.id for step in workflow.steps]
    if len(ids) != len(set(ids)):
        problems.append("Step ids must be unique.")

    known = set(ids)
    for step in workflow.steps:
        for dependency in step.depends_on:
            if dependency not in known:
                problems.append(
                    f"Step {step.id!r} depends on {dependency!r}, which is not a step."
                )
            if dependency == step.id:
                problems.append(f"Step {step.id!r} depends on itself.")

    # A cycle would make a sequential engine run forever or a graph engine
    # reject the workflow at start; catching it here names the cycle clearly.
    problems.extend(_cycle_problems(workflow))
    return problems


def _cycle_problems(workflow: Workflow) -> list[str]:
    graph = {step.id: list(step.depends_on) for step in workflow.steps}
    visiting: set[str] = set()
    visited: set[str] = set()
    problems: list[str] = []

    def walk(node: str, trail: list[str]) -> None:
        if node in visited:
            return
        if node in visiting:
            cycle = " -> ".join(trail[trail.index(node):] + [node])
            problems.append(f"Dependency cycle: {cycle}.")
            return
        visiting.add(node)
        for dependency in graph.get(node, []):
            if dependency in graph:
                walk(dependency, trail + [node])
        visiting.discard(node)
        visited.add(node)

    for step_id in graph:
        walk(step_id, [])
    return problems


def topological_order(workflow: Workflow) -> list[WorkflowStep]:
    """Steps ordered so every step comes after its dependencies.

    Ties keep the manifest order, so a workflow without dependencies runs exactly
    as it was written. This is the sequential engine's scheduling rule, and it is
    deterministic, which is what a test can assert.
    """

    remaining = {step.id: step for step in workflow.steps}
    ordered: list[WorkflowStep] = []
    done: set[str] = set()

    while remaining:
        progressed = False
        for step_id in list(remaining):
            step = remaining[step_id]
            if all(dependency in done for dependency in step.depends_on):
                ordered.append(step)
                done.add(step_id)
                del remaining[step_id]
                progressed = True
        if not progressed:
            # Only reachable with a cycle; validate_workflow reports it first.
            raise ValueError("Workflow has a dependency cycle and cannot be ordered.")
    return ordered
