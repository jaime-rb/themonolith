"""The repository itself is a valid factory.

These tests guard the thing that is easiest to break by editing a file: the
repository's own configuration, manifests and templates.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from factory.core.config import FactorySettings
from factory.core.exceptions import InvalidManifest
from factory.provisioner.validator import ManifestValidator
from factory.validate import validate_factory

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def repo_settings() -> FactorySettings:
    return FactorySettings.from_root(REPO_ROOT)


def test_the_repository_validates(repo_settings: FactorySettings) -> None:
    report = validate_factory(repo_settings)

    failures = [check for check in report["checks"] if not check["ok"]]
    assert report["ok"], failures


def test_cambridge_is_registered_and_present(repo_settings: FactorySettings) -> None:
    rows = {row["id"]: row for row in _list(repo_settings)}

    assert "cambridge" in rows
    assert rows["cambridge"]["present"], "the project directory must exist"
    assert rows["cambridge"]["status"] == "active"


def _list(settings: FactorySettings) -> list[dict[str, object]]:
    from factory.provisioner.provisioner import ProjectProvisioner

    return ProjectProvisioner(settings).list_projects()


def test_the_fullstack_template_is_versioned(repo_settings: FactorySettings) -> None:
    manifest = yaml.safe_load(
        (repo_settings.paths.templates / "fullstack" / "template.yaml").read_text()
    )

    assert manifest["template"]["id"] == "fullstack"
    assert manifest["template"]["version"]


def test_every_template_workflow_is_sound(repo_settings: FactorySettings) -> None:
    from factory.workflows.contracts import Workflow, validate_workflow

    workflows = list((repo_settings.paths.templates / "fullstack" / "workflows").glob("*.yaml"))
    assert workflows, "the template must ship workflows"

    for path in workflows:
        document = yaml.safe_load(path.read_text())["workflow"]
        problems = validate_workflow(Workflow(**document))
        assert problems == [], f"{path.name}: {problems}"


def test_a_manifest_missing_the_root_key_is_rejected(
    repo_settings: FactorySettings,
) -> None:
    validator = ManifestValidator(repo_settings.paths.schemas)

    with pytest.raises(InvalidManifest, match="deploy"):
        validator.validate_yaml_file(
            "deploy", repo_settings.paths.registry, root_key="deploy"
        )


def test_the_cambridge_deploy_manifest_declares_a_script(
    repo_settings: FactorySettings,
) -> None:
    document = yaml.safe_load(
        (repo_settings.project_dir("cambridge") / ".factory" / "deploy.yaml").read_text()
    )["deploy"]

    assert document["mechanism"] == "script"
    script = repo_settings.project_dir("cambridge") / document["script"]
    assert script.is_file()
