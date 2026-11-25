"""Deploying a project with the mechanism its manifest declares.

A project owns its deployment. `factory deploy` does not know how Cambridge ships
to a Raspberry Pi; it reads `.factory/deploy.yaml`, validates it, and runs the
declared mechanism with the declared settings. That is what makes one factory
able to host projects that deploy in completely different ways.

The manifest is also the single source of the defaults: the project's own script
reads the same file, so changing the port is one edit, not two.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import yaml

from factory.core.config import FactorySettings
from factory.core.exceptions import FactoryError, ProjectNotFound
from factory.provisioner.validator import ManifestValidator

MANIFEST = Path(".factory") / "deploy.yaml"


def load_deploy_manifest(settings: FactorySettings, project_id: str) -> dict[str, Any]:
    project_dir = settings.project_dir(project_id)
    if not project_dir.is_dir():
        raise ProjectNotFound(f"No project directory for {project_id!r}.")

    path = project_dir / MANIFEST
    if not path.is_file():
        raise FactoryError(
            f"{path} is missing: a project must declare how it deploys. "
            'Use mechanism: "none" if it does not deploy anywhere.'
        )

    validator = ManifestValidator(settings.paths.schemas)
    document = validator.validate_yaml_file("deploy", path)
    return document["deploy"]


def _script_env(deploy: dict[str, Any]) -> dict[str, str]:
    """Translate the manifest into the variable names a project script reads.

    The mapping lives here, in one place, so the manifest stays declarative and
    the script stays unchanged in spirit: it still reads `DEPLOY_TARGET` and
    friends, it just no longer needs them hard-coded as defaults.
    """

    env: dict[str, str] = {}
    pairs = {
        "target": "DEPLOY_TARGET",
        "remote_dir": "REMOTE_DIR",
        "http_port": "HTTP_PORT",
        "storage_dir": "STORAGE_DIR",
        "env_template": "ENV_TEMPLATE",
    }
    for key, name in pairs.items():
        value = deploy.get(key)
        if value is not None:
            env[name] = str(value)
    if deploy.get("post_deploy"):
        env["POST_DEPLOY"] = ",".join(str(step) for step in deploy["post_deploy"])
    backup = deploy.get("backup") or {}
    if backup:
        env["BACKUP_ENABLED"] = "true" if backup.get("enabled", True) else "false"
        env["BACKUP_KEEP"] = str(backup.get("keep", 10))
    return env


def plan_deployment(settings: FactorySettings, project_id: str) -> dict[str, Any]:
    """The resolved plan, without running anything."""

    deploy = load_deploy_manifest(settings, project_id)
    project_dir = settings.project_dir(project_id)
    mechanism = deploy["mechanism"]

    plan: dict[str, Any] = {
        "project_id": project_id,
        "project_dir": str(project_dir),
        "mechanism": mechanism,
        "settings": {
            key: deploy.get(key)
            for key in (
                "target",
                "remote_dir",
                "http_port",
                "storage_dir",
                "env_template",
                "script",
            )
            if deploy.get(key) is not None
        },
        "post_deploy": list(deploy.get("post_deploy") or []),
    }

    if mechanism == "script":
        script = deploy.get("script")
        if not script:
            raise FactoryError(
                f"{project_id}: mechanism 'script' needs a 'script' path."
            )
        script_path = project_dir / script
        if not script_path.is_file():
            raise FactoryError(f"{project_id}: deploy script not found: {script_path}")
        plan["command"] = [str(script_path)]
        plan["environment"] = _script_env(deploy)
    elif mechanism == "docker-compose":
        plan["command"] = [
            "docker",
            "compose",
            "--project-directory",
            str(project_dir),
            "up",
            "-d",
            "--build",
        ]
        plan["environment"] = _script_env(deploy)
    elif mechanism == "none":
        plan["command"] = []
        plan["environment"] = {}
    else:  # pragma: no cover - the schema already restricts this
        raise FactoryError(f"{project_id}: unknown mechanism {mechanism!r}.")

    return plan


def deploy_project(
    settings: FactorySettings, *, project_id: str, dry_run: bool = False
) -> dict[str, Any]:
    plan = plan_deployment(settings, project_id)

    if plan["mechanism"] == "none":
        plan["summary"] = "nothing to deploy (mechanism: none)"
        return plan

    if dry_run:
        plan["summary"] = "dry run: nothing executed"
        return plan

    command = plan["command"]
    environment = {**os.environ, **plan.get("environment", {})}
    completed = subprocess.run(
        command,
        cwd=plan["project_dir"],
        env=environment,
        check=False,
    )
    if completed.returncode != 0:
        raise FactoryError(
            f"Deployment of {project_id!r} failed with exit code "
            f"{completed.returncode}."
        )
    plan["summary"] = f"{plan['mechanism']} finished"
    return plan
