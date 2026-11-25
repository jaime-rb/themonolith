"""`factory validate`: one command that answers "is this repo coherent?".

It checks the things that silently rot: a schema that no longer parses, a
registry entry pointing at a folder that was deleted, a project manifest that
drifted from its schema, a template missing its manifest. Each check returns a
line, so the output is a report rather than a first failure.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from factory.core.config import FactorySettings
from factory.core.registry import ProjectRegistry
from factory.provisioner.validator import ManifestValidator

_SCHEMAS = (
    "project.schema.json",
    "agent.schema.json",
    "workflow.schema.json",
    "memory.schema.json",
    "deploy.schema.json",
)


def _check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": ok, "detail": detail}


def validate_factory(settings: FactorySettings) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    validator = ManifestValidator(settings.paths.schemas)

    # 1. Every schema parses and is a valid Draft 2020-12 schema.
    for filename in _SCHEMAS:
        path = settings.paths.schemas / filename
        try:
            validator._validator(kind_for(filename))
            checks.append(_check(f"schema:{filename}", True, "valid"))
        except Exception as exc:  # noqa: BLE001 - the report wants the message
            checks.append(_check(f"schema:{filename}", False, str(exc)))

    # 2. The factory Brain exists and has its foundation documents.
    foundation = settings.paths.brain / "foundation"
    required = ("constitution.md", "engineering-principles.md", "architecture-principles.md")
    missing = [name for name in required if not (foundation / name).is_file()]
    checks.append(
        _check(
            "factory-brain",
            not missing,
            "foundation documents present"
            if not missing
            else f"missing: {', '.join(missing)}",
        )
    )

    # 3. Every template has a manifest.
    templates = []
    if settings.paths.templates.is_dir():
        templates = [
            path for path in settings.paths.templates.iterdir() if path.is_dir()
        ]
    bad_templates = [
        path.name for path in templates if not (path / "template.yaml").is_file()
    ]
    checks.append(
        _check(
            "templates",
            not bad_templates,
            f"{len(templates)} template(s)"
            if not bad_templates
            else f"missing template.yaml in: {', '.join(bad_templates)}",
        )
    )

    # 4. Every registry entry exists and its manifest validates.
    registry = ProjectRegistry(settings.paths.registry)
    try:
        entries = registry.load()
        registry_ok = True
        registry_detail = f"{len(entries)} project(s)"
    except Exception as exc:  # noqa: BLE001
        entries = {}
        registry_ok = False
        registry_detail = str(exc)
    checks.append(_check("registry", registry_ok, registry_detail))

    for project_id, entry in sorted(entries.items()):
        directory = settings.root / entry.path
        if not directory.is_dir():
            checks.append(
                _check(f"project:{project_id}", False, f"missing directory {entry.path}")
            )
            continue
        manifest = directory / ".factory" / "project.yaml"
        try:
            validator.validate_yaml_file("project", manifest)
            checks.append(_check(f"project:{project_id}", True, "manifest valid"))
        except Exception as exc:  # noqa: BLE001
            checks.append(_check(f"project:{project_id}", False, str(exc)))

        deploy_manifest = directory / ".factory" / "deploy.yaml"
        if deploy_manifest.is_file():
            try:
                validator.validate_yaml_file("deploy", deploy_manifest)
                checks.append(
                    _check(f"deploy:{project_id}", True, "deploy manifest valid")
                )
            except Exception as exc:  # noqa: BLE001
                checks.append(_check(f"deploy:{project_id}", False, str(exc)))

    ok = all(check["ok"] for check in checks)
    return {"ok": ok, "checks": checks}


def kind_for(filename: str) -> str:
    """Schema filename to validator kind, e.g. `project.schema.json` -> project."""

    return Path(filename).name.split(".", 1)[0]


def load_project_manifest(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
