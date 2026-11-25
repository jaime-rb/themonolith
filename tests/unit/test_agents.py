"""The agent contract and the mock runtime."""

from __future__ import annotations

import asyncio

import pytest

from factory.agents.contracts import AgentAdapter, AgentResult, AgentTask
from factory.agents.adapters.mock import MockAdapter
from factory.agents.runtime import available_adapters, create_adapter


def _task(**overrides: object) -> AgentTask:
    values = {
        "task_id": "t-1",
        "project_id": "demo-one",
        "agent_id": "architect",
        "instruction": "analyze_requirement",
    }
    values.update(overrides)
    return AgentTask(**values)  # type: ignore[arg-type]


def test_the_mock_adapter_satisfies_the_protocol() -> None:
    assert isinstance(MockAdapter(), AgentAdapter)


def test_the_mock_adapter_runs_a_task_end_to_end() -> None:
    adapter = MockAdapter()

    result = asyncio.run(adapter.execute(_task(context={"outputs": {"a": 1}})))

    assert isinstance(result, AgentResult)
    assert result.ok
    assert result.output["agent_id"] == "architect"
    # The context reached the agent, which is what a workflow depends on.
    assert result.output["context_keys"] == ["outputs"]
    assert adapter.seen[0].task_id == "t-1"


def test_an_empty_instruction_is_a_failed_result_not_an_exception() -> None:
    result = asyncio.run(MockAdapter().execute(_task(instruction="   ")))

    assert not result.ok
    assert result.error


def test_the_runtime_defaults_to_the_mock() -> None:
    assert create_adapter().name == "mock"
    assert create_adapter("mock").name == "mock"


def test_an_unknown_adapter_lists_what_exists() -> None:
    with pytest.raises(ValueError, match="mock"):
        create_adapter("langgraph")


def test_available_adapters_is_discoverable() -> None:
    assert "mock" in available_adapters()
