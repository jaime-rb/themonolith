"""Brain isolation: the boundary the whole design rests on."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from factory.brain.contracts import BrainEntry
from factory.brain.providers.filesystem import FilesystemBrainProvider
from factory.core.exceptions import FactoryError


def _provider(root: Path) -> FilesystemBrainProvider:
    return FilesystemBrainProvider(
        factory_brain=root / "factory-brain",
        projects_root=root / "projects",
    )


def _seed(root: Path) -> None:
    shared = root / "factory-brain" / "standards"
    shared.mkdir(parents=True, exist_ok=True)
    (shared / "testing.md").write_text("# Testing standard\n\nAlways test the seam.\n")

    for project_id, text in (("alpha", "Alpha knows about invoices."), ("beta", "Beta knows about parcels.")):
        folder = root / "projects" / project_id / "brain" / "knowledge"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "domain.md").write_text(f"# Domain\n\n{text}\n")


def test_a_project_reads_its_own_brain(tmp_path: Path) -> None:
    _seed(tmp_path)

    entries = asyncio.run(
        _provider(tmp_path).search("invoices", scope="project", project_id="alpha")
    )

    assert len(entries) == 1
    assert "invoices" in entries[0].content


def test_a_project_cannot_read_another_projects_brain(tmp_path: Path) -> None:
    """Isolation is enforced by the provider, not by a caller remembering to filter."""

    _seed(tmp_path)

    entries = asyncio.run(
        _provider(tmp_path).search("invoices", scope="project", project_id="beta")
    )

    assert entries == [], "beta must not see alpha's knowledge"


def test_a_project_scoped_read_without_a_project_is_refused(tmp_path: Path) -> None:
    """The dangerous default is the one that falls back to a shared folder."""

    _seed(tmp_path)

    with pytest.raises(FactoryError, match="needs the project id"):
        asyncio.run(_provider(tmp_path).search("invoices", scope="project"))


def test_every_project_can_read_the_factory_brain(tmp_path: Path) -> None:
    _seed(tmp_path)

    for project_id in ("alpha", "beta"):
        entries = asyncio.run(
            _provider(tmp_path).search("standard", scope="factory", project_id=project_id)
        )
        assert len(entries) == 1, project_id


def test_the_factory_brain_ignores_project_ids(tmp_path: Path) -> None:
    _seed(tmp_path)

    without = asyncio.run(_provider(tmp_path).search("standard", scope="factory"))
    with_id = asyncio.run(
        _provider(tmp_path).search("standard", scope="factory", project_id="alpha")
    )

    assert len(without) == len(with_id) == 1


def test_readmes_describe_folders_and_are_not_knowledge(tmp_path: Path) -> None:
    folder = tmp_path / "projects" / "alpha" / "brain" / "knowledge"
    folder.mkdir(parents=True)
    (folder / "README.md").write_text("# Knowledge\n\nWhat belongs here.\n")
    (folder / "real.md").write_text("# Real\n\nActual knowledge.\n")

    entries = asyncio.run(
        _provider(tmp_path).search("", scope="project", project_id="alpha")
    )

    assert [entry.path.split("/")[-1] for entry in entries] == ["real.md"]


def test_proposals_are_written_outside_the_readable_sections(tmp_path: Path) -> None:
    """A proposal must not become knowledge by being written."""

    provider = _provider(tmp_path)
    entry = BrainEntry(
        id="project:idea-1",
        scope="project",
        type="learning",
        content="A learning worth reviewing.",
        source="agent:qa",
        status="pending",
        project_id="alpha",
    )

    asyncio.run(provider.propose(entry))
    visible = asyncio.run(
        provider.search("learning worth", scope="project", project_id="alpha")
    )

    assert visible == []
    assert (tmp_path / "projects" / "alpha" / "brain" / "proposals").is_dir()


def test_factory_proposals_must_be_pending(tmp_path: Path) -> None:
    provider = _provider(tmp_path)
    entry = BrainEntry(
        id="factory:rule-1",
        scope="factory",
        type="knowledge",
        content="A rule.",
        source="agent:architect",
        status="validated",
    )

    with pytest.raises(FactoryError, match="pending"):
        asyncio.run(provider.propose(entry))
