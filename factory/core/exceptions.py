"""Errors the factory raises on purpose.

They exist so the CLI can tell a user mistake (a bad id, a project that already
exists) from a bug. Anything else propagates as-is: silently turning an internal
failure into a friendly message would hide real defects.
"""

from __future__ import annotations


class FactoryError(Exception):
    """Base class: a failure the operator can act on."""


class InvalidProjectId(FactoryError):
    """The project id does not match the naming rules."""


class ProjectAlreadyExists(FactoryError):
    """A project with that id is already on disk or in the registry."""


class ProjectNotFound(FactoryError):
    """No project matches the id."""


class TemplateNotFound(FactoryError):
    """No template directory matches the id."""


class InvalidManifest(FactoryError):
    """A YAML/JSON manifest does not satisfy its schema."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = path
        self.message = message


class RegistryError(FactoryError):
    """The registry could not be read or written safely."""
