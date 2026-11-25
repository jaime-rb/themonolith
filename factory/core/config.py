"""Factory configuration, loaded from `factory.yaml`.

The configuration is read once and passed explicitly. Nothing in the package
reads the file at import time: a test can build a settings object for a
temporary directory without touching the repository.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from factory.core.exceptions import FactoryError

DEFAULT_CONFIG_NAME = "factory.yaml"


@dataclass(frozen=True)
class Paths:
    projects: Path
    templates: Path
    brain: Path
    schemas: Path
    registry: Path


@dataclass(frozen=True)
class Runtime:
    adapter: str = "mock"


@dataclass(frozen=True)
class Governance:
    require_project_validation: bool = True
    allow_direct_factory_writes: bool = False
    require_learning_approval: bool = True


@dataclass(frozen=True)
class FactorySettings:
    """Everything the factory needs to know about where it lives."""

    root: Path
    id: str
    name: str
    version: str
    paths: Paths
    default_template: str = "fullstack"
    default_project_status: str = "initializing"
    runtime: Runtime = field(default_factory=Runtime)
    governance: Governance = field(default_factory=Governance)
    memory: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_root(cls, root: Path, config_name: str = DEFAULT_CONFIG_NAME) -> "FactorySettings":
        root = root.resolve()
        path = root / config_name
        if not path.is_file():
            raise FactoryError(
                f"No {config_name} in {root}. Run the CLI from the factory root, "
                "or point FACTORY_ROOT at it."
            )
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise FactoryError(f"{path} is not valid YAML: {exc}") from exc

        factory = raw.get("factory") or {}
        paths = raw.get("paths") or {}
        defaults = raw.get("defaults") or {}
        runtime = raw.get("runtime") or {}
        governance = raw.get("governance") or {}

        def resolve(key: str, fallback: str) -> Path:
            return root / str(paths.get(key) or fallback)

        return cls(
            root=root,
            id=str(factory.get("id") or "ai-factory"),
            name=str(factory.get("name") or "AI Software Factory"),
            version=str(factory.get("version") or "0.1.0"),
            paths=Paths(
                projects=resolve("projects", "projects"),
                templates=resolve("templates", "project-templates"),
                brain=resolve("brain", "factory-brain"),
                schemas=resolve("schemas", "schemas"),
                registry=resolve("registry", "registry.yaml"),
            ),
            default_template=str(defaults.get("template") or "fullstack"),
            default_project_status=str(defaults.get("project_status") or "initializing"),
            runtime=Runtime(adapter=str(runtime.get("adapter") or "mock")),
            governance=Governance(
                require_project_validation=bool(
                    governance.get("require_project_validation", True)
                ),
                allow_direct_factory_writes=bool(
                    governance.get("allow_direct_factory_writes", False)
                ),
                require_learning_approval=bool(
                    governance.get("require_learning_approval", True)
                ),
            ),
            memory=dict(raw.get("memory") or {}),
        )

    def project_dir(self, project_id: str) -> Path:
        return self.paths.projects / project_id
