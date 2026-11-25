"""The provisioner: turn a template into a registered project.

The order matters, and each step exists because skipping it caused a real
failure mode:

1. **Validate the id** before touching the filesystem — an id becomes a path.
2. **Resolve and validate the template** before writing anything, so a broken
   template fails before a half-project exists on disk.
3. **Render into a temporary directory**, then move it into place. A render that
   dies halfway leaves the destination untouched instead of a project that
   looks created but is not.
4. **Register last.** If the registry write fails, the rendered directory is
   removed, so the factory never advertises a project that cannot be opened —
   the "orphan" case the specification calls out.
5. **Verify** by reading the generated manifest back and validating it, which
   catches a template whose Jinja variables produced invalid YAML.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from factory.core.config import FactorySettings
from factory.core.exceptions import (
    FactoryError,
    ProjectAlreadyExists,
    TemplateNotFound,
)
from factory.core.identifiers import validate_project_id
from factory.core.registry import ProjectRegistry, entry_from_manifest
from factory.provisioner.renderer import render_tree
from factory.provisioner.validator import ManifestValidator

# Files that describe the template rather than become project content.
_TEMPLATE_METADATA = ("template.yaml",)


@dataclass
class ProvisionReport:
    project_id: str
    project_dir: Path
    template_id: str
    template_version: str
    files: list[str] = field(default_factory=list)
    registered: bool = False
    dry_run: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "project_dir": str(self.project_dir),
            "template": {"id": self.template_id, "version": self.template_version},
            "files": len(self.files),
            "registered": self.registered,
            "dry_run": self.dry_run,
        }


class ProjectProvisioner:
    def __init__(self, settings: FactorySettings) -> None:
        self.settings = settings
        self.validator = ManifestValidator(settings.paths.schemas)
        self.registry = ProjectRegistry(settings.paths.registry)

    # --- public API ------------------------------------------------------

    def create(
        self,
        *,
        project_id: str,
        name: str,
        description: str = "",
        template_id: str | None = None,
        dry_run: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> ProvisionReport:
        project_id = validate_project_id(project_id)
        if len(name.strip()) < 2:
            raise FactoryError("The project name must be at least two characters.")

        template_id = template_id or self.settings.default_template
        template_dir, manifest = self._resolve_template(template_id)
        destination = self.settings.project_dir(project_id)

        if destination.exists():
            raise ProjectAlreadyExists(f"{destination} already exists.")
        if self.registry.get(project_id) is not None:
            raise ProjectAlreadyExists(f"Project {project_id!r} is already registered.")

        context = self._render_context(
            project_id=project_id,
            name=name.strip(),
            description=description.strip(),
            template=manifest,
            extra=extra or {},
        )

        report = ProvisionReport(
            project_id=project_id,
            project_dir=destination,
            template_id=template_id,
            template_version=self._template_version(manifest),
            dry_run=dry_run,
        )

        if dry_run:
            report.files = self._plan(template_dir)
            return report

        destination.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(
            tempfile.mkdtemp(prefix=f".{project_id}-", dir=destination.parent)
        )
        try:
            written = render_tree(template_dir, staging, context, skip=_TEMPLATE_METADATA)
            report.files = [str(path.relative_to(staging)) for path in written]
            # Move into place only once the whole tree rendered.
            staging.rename(destination)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise

        try:
            self._verify(destination)
            entry = entry_from_manifest(
                project_id,
                self._read_manifest(destination),
                f"{self.settings.paths.projects.name}/{project_id}",
            )
            self.registry.add(entry)
            report.registered = True
        except BaseException:
            # Registration is part of creation: a project on disk that the
            # registry does not know is worse than no project.
            shutil.rmtree(destination, ignore_errors=True)
            raise

        return report

    def list_projects(self) -> list[dict[str, Any]]:
        """Registry entries, with on-disk presence so drift is visible."""

        rows: list[dict[str, Any]] = []
        for entry in self.registry:
            directory = self.settings.root / entry.path
            rows.append(
                {
                    "id": entry.id,
                    "path": entry.path,
                    "template": entry.template,
                    "template_version": entry.template_version,
                    "status": entry.status,
                    "created_at": entry.created_at,
                    "present": directory.is_dir(),
                }
            )
        return rows

    # --- internals -------------------------------------------------------

    def _resolve_template(self, template_id: str) -> tuple[Path, dict[str, Any]]:
        # A template id is a single path segment, like a project id.
        if "/" in template_id or "\\" in template_id or template_id.startswith("."):
            raise TemplateNotFound(f"Invalid template id {template_id!r}.")
        template_dir = self.settings.paths.templates / template_id
        manifest_path = template_dir / "template.yaml"
        if not manifest_path.is_file():
            raise TemplateNotFound(f"No template {template_id!r} in {template_dir}.")
        try:
            manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise FactoryError(f"{manifest_path}: {exc}") from exc
        if not isinstance(manifest.get("template"), dict):
            raise FactoryError(f"{manifest_path}: missing 'template' mapping.")
        return template_dir, manifest

    @staticmethod
    def _template_version(manifest: dict[str, Any]) -> str:
        return str((manifest.get("template") or {}).get("version") or "")

    def _render_context(
        self,
        *,
        project_id: str,
        name: str,
        description: str,
        template: dict[str, Any],
        extra: dict[str, Any],
    ) -> dict[str, Any]:
        template_meta = template.get("template") or {}
        context: dict[str, Any] = {
            "PROJECT_ID": project_id,
            "PROJECT_NAME": name,
            "PROJECT_DESCRIPTION": description,
            "PROJECT_STATUS": self.settings.default_project_status,
            "CREATED_AT": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "TEMPLATE_ID": str(template_meta.get("id") or ""),
            "TEMPLATE_VERSION": str(template_meta.get("version") or ""),
            "RUNTIME_ADAPTER": self.settings.runtime.adapter,
        }
        # Template values are exposed as-is, so a template can read its own
        # technology block without the provisioner knowing its keys.
        context["template"] = template
        context.update(extra)
        return context

    def _plan(self, template_dir: Path) -> list[str]:
        return [
            path.relative_to(template_dir).as_posix()
            for path in sorted(template_dir.rglob("*"))
            if path.is_file()
            and path.relative_to(template_dir).as_posix() not in _TEMPLATE_METADATA
        ]

    @staticmethod
    def _read_manifest(destination: Path) -> dict[str, Any]:
        path = destination / ".factory" / "project.yaml"
        if not path.is_file():
            raise FactoryError(f"{path} was not generated; the template is incomplete.")
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    def _verify(self, destination: Path) -> None:
        """Read the generated manifest back and validate it.

        This is the step that catches a template whose variables produced
        invalid YAML or a manifest that no longer matches the schema.
        """

        manifest_path = destination / ".factory" / "project.yaml"
        document = self.validator.validate_yaml_file("project", manifest_path)
        project = document
        if project.get("id") != destination.name:
            raise FactoryError(
                f"{manifest_path}: project id {project.get('id')!r} does not match "
                f"the directory name {destination.name!r}."
            )
