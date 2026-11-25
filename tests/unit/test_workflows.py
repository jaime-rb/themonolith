"""Workflows: validation, ordering and a full run against the mock runtime."""

from __future__ import annotations

import asyncio

import pytest

from factory.agents.adapters.mock import MockAdapter
from factory.workflows.contracts import (
    Workflow,
    WorkflowStep,
    topological_order,
    validate_workflow,
)
from factory.workflows.engine import WorkflowEngine


def _workflow(steps: list[WorkflowStep]) -> Workflow:
    return Workflow(id="dev", name="Development", steps=steps)


def test_a_sound_workflow_has_no_problems() -> None:
    workflow = _workflow(
        [
            WorkflowStep(id="a", agent="architect", action="analyze"),
            WorkflowStep(id="b", agent="developer", action="implement", depends_on=["a"]),
        ]
    )

    assert validate_workflow(workflow) == []


def test_a_dependency_on_a_missing_step_is_reported() -> None:
    workflow = _workflow(
        [WorkflowStep(id="a", agent="x", action="do", depends_on=["ghost"])]
    )

    assert any("ghost" in problem for problem in validate_workflow(workflow))


def test_a_cycle_is_reported() -> None:
    workflow = _workflow(
        [
            WorkflowStep(id="a", agent="x", action="do", depends_on=["b"]),
            WorkflowStep(id="b", agent="x", action="do", depends_on=["a"]),
        ]
    )

    assert any("cycle" in problem.lower() for problem in validate_workflow(workflow))


def test_duplicate_step_ids_are_reported() -> None:
    workflow = _workflow(
        [
            WorkflowStep(id="a", agent="x", action="one"),
            WorkflowStep(id="a", agent="y", action="two"),
        ]
    )

    assert any("unique" in problem for problem in validate_workflow(workflow))


def test_order_respects_dependencies_and_manifest_order() -> None:
    workflow = _workflow(
        [
            WorkflowStep(id="b", agent="x", action="two", depends_on=["a"]),
            WorkflowStep(id="a", agent="x", action="one"),
            WorkflowStep(id="c", agent="x", action="three"),
        ]
    )

    assert [step.id for step in topological_order(workflow)] == ["a", "c", "b"]


def test_a_run_executes_every_step_and_collects_outputs() -> None:
    workflow = _workflow(
        [
            WorkflowStep(id="analyze", agent="architect", action="analyze", outputs=["spec"]),
            WorkflowStep(
                id="implement",
                agent="developer",
                action="implement",
                depends_on=["analyze"],
                outputs=["code"],
            ),
        ]
    )

    run = asyncio.run(WorkflowEngine(MockAdapter()).run(workflow, project_id="demo"))

    assert run.status == "ok"
    assert set(run.outputs) == {"spec", "code"}
    assert [result.ok for result in run.results.values()] == [True, True]


def test_a_failed_step_stops_the_run_and_is_reported() -> None:
    workflow = _workflow(
        [
            WorkflowStep(id="bad", agent="x", action="   "),
            WorkflowStep(id="after", agent="x", action="never", depends_on=["bad"]),
        ]
    )

    run = asyncio.run(WorkflowEngine(MockAdapter()).run(workflow, project_id="demo"))

    assert run.status == "error"
    assert "bad" in (run.error or "")
    assert "after" not in run.results


def test_an_invalid_workflow_is_refused_before_running() -> None:
    workflow = _workflow(
        [WorkflowStep(id="a", agent="x", action="do", depends_on=["ghost"])]
    )

    with pytest.raises(ValueError, match="ghost"):
        asyncio.run(WorkflowEngine(MockAdapter()).run(workflow, project_id="demo"))
