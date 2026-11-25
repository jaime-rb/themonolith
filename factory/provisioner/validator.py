"""Manifest validation against the JSON Schemas in `schemas/`.

The schemas are the interoperability contract, so validation reads them from
disk rather than restating the rules in Python. That way a schema change is the
only place a rule changes, and there is one version of the truth.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from factory.core.exceptions import InvalidManifest

_SCHEMA_FILES = {
    "project": "project.schema.json",
    "agent": "agent.schema.json",
    "workflow": "workflow.schema.json",
    "memory": "memory.schema.json",
    "deploy": "deploy.schema.json",
}


class ManifestValidator:
    """Loads the schemas once and validates documents against them."""

    def __init__(self, schemas_dir: Path) -> None:
        self.schemas_dir = schemas_dir
        self._validators: dict[str, Draft202012Validator] = {}

    def _validator(self, kind: str) -> Draft202012Validator:
        cached = self._validators.get(kind)
        if cached is not None:
            return cached

        filename = _SCHEMA_FILES.get(kind)
        if filename is None:
            raise InvalidManifest(kind, f"No schema is registered for {kind!r}.")
        path = self.schemas_dir / filename
        if not path.is_file():
            raise InvalidManifest(str(path), "Schema file is missing.")
        try:
            schema = json.loads(path.read_text(encoding="utf-8"))
            validator = Draft202012Validator(schema)
        except (json.JSONDecodeError, SchemaError) as exc:
            raise InvalidManifest(str(path), f"Schema is not valid: {exc}") from exc

        self._validators[kind] = validator
        return validator

    def validate(self, kind: str, document: Any, *, source: str = "") -> None:
        errors = sorted(
            self._validator(kind).iter_errors(document),
            key=lambda error: list(error.absolute_path),
        )
        if not errors:
            return
        summaries = []
        for error in errors[:5]:
            location = "/".join(str(part) for part in error.absolute_path) or "(root)"
            summaries.append(f"{location}: {error.message}")
        extra = "" if len(errors) <= 5 else f" (+{len(errors) - 5} more)"
        raise InvalidManifest(source or kind, "; ".join(summaries) + extra)

    def validate_yaml_file(
        self, kind: str, path: Path, *, root_key: str | None = None
    ) -> Any:
        """Read a YAML file, validate it, and return the parsed document.

        `root_key` unwraps a document that carries its entity under a heading,
        which is how `deploy.yaml` is written (`deploy: {...}`). Project manifests
        are flat, so they need no unwrapping.
        """

        if not path.is_file():
            raise InvalidManifest(str(path), "File is missing.")
        try:
            document = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise InvalidManifest(str(path), f"Not valid YAML: {exc}") from exc

        if root_key is not None:
            if not isinstance(document, dict) or root_key not in document:
                raise InvalidManifest(
                    str(path), f"Expected a top-level '{root_key}:' mapping."
                )
            document = document[root_key]

        self.validate(kind, document, source=str(path))
        return document
