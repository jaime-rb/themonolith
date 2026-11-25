"""The project registry: the factory's index of what exists.

The registry is an index, not a source of truth. Each project keeps its own
manifest at `.factory/project.yaml`; this file only records enough to list and
find projects without scanning the whole tree. When the two disagree, the
manifest wins and the registry is repaired — which is why `synchronise` exists.

Writes are atomic (temporary file + `os.replace`) so an interrupted run cannot
leave a half-written index that makes every later command fail to parse.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import yaml

from factory.core.exceptions import ProjectAlreadyExists, RegistryError

REGISTRY_VERSION = 1


@dataclass(frozen=True)
class RegistryEntry:
    id: str
    path: str
    template: str
    template_version: str
    status: str
    created_at: str | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "path": self.path,
            "template": self.template,
            "template_version": self.template_version,
            "status": self.status,
        }
        if self.created_at:
            data["created_at"] = self.created_at
        return data


class ProjectRegistry:
    """Read and write `registry.yaml` next to the factory."""

    def __init__(self, path: Path) -> None:
        self.path = path

    # --- reading ---------------------------------------------------------

    def load(self) -> dict[str, RegistryEntry]:
        if not self.path.exists():
            return {}
        try:
            raw = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise RegistryError(f"{self.path} is not valid YAML: {exc}") from exc

        projects = raw.get("projects") or {}
        if not isinstance(projects, dict):
            raise RegistryError(f"{self.path}: 'projects' must be a mapping.")

        entries: dict[str, RegistryEntry] = {}
        for project_id, value in projects.items():
            if not isinstance(value, dict):
                raise RegistryError(
                    f"{self.path}: project {project_id!r} must be a mapping."
                )
            entries[str(project_id)] = RegistryEntry(
                id=str(project_id),
                path=str(value.get("path") or f"projects/{project_id}"),
                template=str(value.get("template") or ""),
                template_version=str(value.get("template_version") or ""),
                status=str(value.get("status") or ""),
                created_at=value.get("created_at"),
            )
        return entries

    def get(self, project_id: str) -> RegistryEntry | None:
        return self.load().get(project_id)

    def __iter__(self) -> Iterator[RegistryEntry]:
        return iter(sorted(self.load().values(), key=lambda entry: entry.id))

    # --- writing ---------------------------------------------------------

    def add(self, entry: RegistryEntry) -> None:
        """Record a project, refusing to overwrite an existing one.

        Refusing rather than replacing is deliberate: overwriting is how a
        regenerated project silently loses the link to its own history.
        """

        entries = self.load()
        if entry.id in entries:
            raise ProjectAlreadyExists(f"Project {entry.id!r} is already registered.")
        entries[entry.id] = entry
        self._write(entries)

    def remove(self, project_id: str) -> None:
        entries = self.load()
        if entries.pop(project_id, None) is None:
            return
        self._write(entries)

    def _write(self, entries: dict[str, RegistryEntry]) -> None:
        payload = {
            "registry_version": REGISTRY_VERSION,
            "projects": {
                project_id: entries[project_id].as_dict()
                for project_id in sorted(entries)
            },
        }
        text = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
        self._atomic_write(text)

    def _atomic_write(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Same directory as the target, so os.replace stays on one filesystem
        # and is therefore atomic.
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=self.path.parent,
            prefix=".registry-",
            suffix=".tmp",
            delete=False,
        )
        try:
            with handle as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(handle.name, self.path)
        except BaseException:
            Path(handle.name).unlink(missing_ok=True)
            raise


def entry_from_manifest(
    project_id: str, manifest: dict[str, Any], relative_path: str
) -> RegistryEntry:
    """Build a registry entry from a project manifest.

    Kept here, next to the entry shape, so the provisioner and the repair path
    produce identical entries instead of two slightly different dictionaries.
    """

    template = manifest.get("template") or {}
    return RegistryEntry(
        id=project_id,
        path=relative_path,
        template=str(template.get("id") or ""),
        template_version=str(template.get("version") or ""),
        status=str(manifest.get("status") or "initializing"),
        created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
