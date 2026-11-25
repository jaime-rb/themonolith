"""Provisioning: create, refuse, and never leave an orphan."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from factory.core.config import FactorySettings
from factory.core.exceptions import (
    InvalidManifest,
    ProjectAlreadyExists,
    TemplateNotFound,
)
from factory.provisioner.provisioner import ProjectProvisioner


def _provisioner(settings: FactorySettings) -> ProjectProvisioner:
    return ProjectProvisioner(settings)


def test_two_projects_come_from_the_same_template(settings: FactorySettings) -> None:
    provisioner = _provisioner(settings)

    first = provisioner.create(project_id="demo-one", name="Demo One")
    second = provisioner.create(project_id="demo-two", name="Demo Two")

    assert first.registered and second.registered
    manifest_one = yaml.safe_load(
        (settings.project_dir("demo-one") / ".factory" / "project.yaml").read_text()
    )
    manifest_two = yaml.safe_load(
        (settings.project_dir("demo-two") / ".factory" / "project.yaml").read_text()
    )
    # Same template, different identity: the template is a source, not a copy.
    assert manifest_one["id"] == "demo-one"
    assert manifest_two["id"] == "demo-two"
    assert manifest_one["template"] == manifest_two["template"]


def test_the_template_manifest_is_not_copied_into_the_project(
    settings: FactorySettings,
) -> None:
    """`template.yaml` describes the template; it is not project content."""

    _provisioner(settings).create(project_id="demo-one", name="Demo One")

    assert not (settings.project_dir("demo-one") / "template.yaml").exists()
    assert (settings.project_dir("demo-one") / ".factory" / "project.yaml").is_file()


def test_the_project_brain_and_team_are_generated(settings: FactorySettings) -> None:
    _provisioner(settings).create(project_id="demo-one", name="Demo One")
    project = settings.project_dir("demo-one")

    for folder in ("context", "knowledge", "decisions", "learnings"):
        assert (project / "brain" / folder).is_dir(), folder
    team = yaml.safe_load((project / "agents" / "team.yaml").read_text())
    assert team["team"]["id"] == "default-fullstack"


def test_creating_a_project_twice_is_refused(settings: FactorySettings) -> None:
    provisioner = _provisioner(settings)
    provisioner.create(project_id="demo-one", name="Demo One")

    with pytest.raises(ProjectAlreadyExists):
        provisioner.create(project_id="demo-one", name="Demo One")


def test_a_dry_run_writes_nothing(settings: FactorySettings) -> None:
    report = _provisioner(settings).create(
        project_id="demo-one", name="Demo One", dry_run=True
    )

    assert report.files, "a dry run still reports what it would write"
    assert not settings.project_dir("demo-one").exists()
    assert ProjectProvisioner(settings).list_projects() == []


def test_an_unknown_template_is_reported(settings: FactorySettings) -> None:
    with pytest.raises(TemplateNotFound):
        _provisioner(settings).create(
            project_id="demo-one", name="Demo One", template_id="nope"
        )


def test_a_broken_generated_manifest_leaves_nothing_behind(
    settings: FactorySettings,
) -> None:
    """Verification runs before registration, and failure undoes both.

    A template whose variables produce an invalid manifest must not leave a
    directory the registry does not know about.
    """

    manifest = (
        settings.paths.templates / "fullstack" / ".factory" / "project.yaml"
    )
    manifest.write_text("id: not-a-valid-id\n", encoding="utf-8")

    with pytest.raises(InvalidManifest):
        _provisioner(settings).create(project_id="demo-one", name="Demo One")

    assert not settings.project_dir("demo-one").exists()
    assert ProjectProvisioner(settings).list_projects() == []


def test_a_registry_failure_removes_the_rendered_project(
    settings: FactorySettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    provisioner = _provisioner(settings)

    def boom(*_: object, **__: object) -> None:
        raise RuntimeError("registry is read-only")

    monkeypatch.setattr(provisioner.registry, "add", boom)

    with pytest.raises(RuntimeError):
        provisioner.create(project_id="demo-one", name="Demo One")

    assert not settings.project_dir("demo-one").exists()


def test_the_registry_lists_a_created_project(settings: FactorySettings) -> None:
    _provisioner(settings).create(project_id="demo-one", name="Demo One")

    rows = ProjectProvisioner(settings).list_projects()

    assert [row["id"] for row in rows] == ["demo-one"]
    assert rows[0]["present"] is True
    assert rows[0]["status"] == "initializing"


def test_a_deleted_project_is_reported_as_missing(settings: FactorySettings) -> None:
    """The registry is an index: it must show drift, not hide it."""

    _provisioner(settings).create(project_id="demo-one", name="Demo One")
    shutil.rmtree(settings.project_dir("demo-one"))

    rows = ProjectProvisioner(settings).list_projects()

    assert rows[0]["present"] is False
