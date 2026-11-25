"""Choosing a Brain provider from factory configuration.

Filesystem is the only provider that ships active. The Postgres provider is
declared so a deployment can opt in, but importing it must not require the
`database` extra: a checkout without psycopg still runs the factory.
"""

from __future__ import annotations

from factory.brain.providers.filesystem import FilesystemBrainProvider
from factory.core.config import FactorySettings
from factory.core.exceptions import FactoryError


def create_brain(settings: FactorySettings) -> FilesystemBrainProvider:
    provider = str(settings.memory.get("knowledge_provider") or "filesystem").lower()
    if provider != "filesystem":
        raise FactoryError(
            f"Knowledge provider {provider!r} is not available yet. The factory "
            "ships the filesystem Brain; set memory.knowledge_provider: filesystem "
            "in factory.yaml."
        )
    return FilesystemBrainProvider(
        factory_brain=settings.paths.brain,
        projects_root=settings.paths.projects,
    )
