"""Shared fixtures: a throwaway factory in a temporary directory.

Every test builds its own factory instead of using the repository. That keeps
the suite honest about what the code creates and stops a test run from writing
into `projects/`.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from factory.core.config import FactorySettings

REPO_ROOT = Path(__file__).resolve().parents[2]

# The parts of the real repository the tests need: the schemas and the template.
SCHEMAS = REPO_ROOT / "schemas"
TEMPLATE = REPO_ROOT / "project-templates" / "fullstack"


@pytest.fixture
def factory_root(tmp_path: Path) -> Path:
    """A minimal, valid factory on disk."""

    root = tmp_path / "factory"
    for name in ("schemas", "projects", "factory-brain", "project-templates"):
        (root / name).mkdir(parents=True)
    (root / "factory-brain" / "foundation").mkdir(parents=True)

    # Schemas are the real ones: a test that passes against a fake schema would
    # not prove the project validates.
    for schema in SCHEMAS.glob("*.json"):
        shutil.copyfile(schema, root / "schemas" / schema.name)

    shutil.copytree(TEMPLATE, root / "project-templates" / "fullstack")

    for name in (
        "constitution.md",
        "engineering-principles.md",
        "architecture-principles.md",
    ):
        (root / "factory-brain" / "foundation" / name).write_text(
            f"# {name}\n", encoding="utf-8"
        )

    (root / "factory.yaml").write_text(
        yaml.safe_dump(
            {
                "factory": {"id": "test-factory", "name": "Test", "version": "0.1.0"},
                "paths": {
                    "projects": "projects",
                    "templates": "project-templates",
                    "brain": "factory-brain",
                    "schemas": "schemas",
                    "registry": "registry.yaml",
                },
                "defaults": {"template": "fullstack", "project_status": "initializing"},
                "runtime": {"adapter": "mock"},
                "memory": {"knowledge_provider": "filesystem"},
                "governance": {
                    "require_project_validation": True,
                    "allow_direct_factory_writes": False,
                    "require_learning_approval": True,
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (root / "registry.yaml").write_text(
        "registry_version: 1\nprojects: {}\n", encoding="utf-8"
    )
    return root


@pytest.fixture
def settings(factory_root: Path) -> FactorySettings:
    return FactorySettings.from_root(factory_root)
