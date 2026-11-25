"""The registry: atomic writes, no silent overwrites."""

from __future__ import annotations

from pathlib import Path

import pytest

from factory.core.exceptions import ProjectAlreadyExists
from factory.core.registry import ProjectRegistry, RegistryEntry


def _entry(project_id: str = "alpha") -> RegistryEntry:
    return RegistryEntry(
        id=project_id,
        path=f"projects/{project_id}",
        template="fullstack",
        template_version="1.0.0",
        status="initializing",
        created_at="2026-01-01T00:00:00Z",
    )


def test_an_empty_registry_reads_as_no_projects(tmp_path: Path) -> None:
    registry = ProjectRegistry(tmp_path / "registry.yaml")

    assert registry.load() == {}
    assert list(registry) == []


def test_entries_round_trip(tmp_path: Path) -> None:
    registry = ProjectRegistry(tmp_path / "registry.yaml")
    registry.add(_entry("alpha"))
    registry.add(_entry("beta"))

    reread = ProjectRegistry(tmp_path / "registry.yaml").load()

    assert sorted(reread) == ["alpha", "beta"]
    assert reread["alpha"].template_version == "1.0.0"


def test_adding_an_existing_project_is_refused(tmp_path: Path) -> None:
    """Overwriting would let a regenerated project lose its own record."""

    registry = ProjectRegistry(tmp_path / "registry.yaml")
    registry.add(_entry("alpha"))

    with pytest.raises(ProjectAlreadyExists):
        registry.add(_entry("alpha"))


def test_writing_leaves_no_temporary_files(tmp_path: Path) -> None:
    registry = ProjectRegistry(tmp_path / "registry.yaml")
    registry.add(_entry("alpha"))

    leftovers = [path for path in tmp_path.iterdir() if path.name.startswith(".")]

    assert leftovers == []


def test_remove_is_idempotent(tmp_path: Path) -> None:
    registry = ProjectRegistry(tmp_path / "registry.yaml")
    registry.add(_entry("alpha"))
    registry.remove("alpha")
    registry.remove("alpha")

    assert registry.load() == {}
