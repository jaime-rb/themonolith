"""The Brain contract: how anyone reads and writes knowledge.

Agents never touch `factory-brain/` or a project's `brain/` directory directly.
They ask this interface, which is where the scope rules live. A contract rather
than a class means the filesystem provider can be swapped for Postgres without
changing a caller.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

FACTORY_SCOPE = "factory"
PROJECT_SCOPE = "project"
AGENT_SCOPE = "agent"
SCOPES = (FACTORY_SCOPE, PROJECT_SCOPE, AGENT_SCOPE)


@dataclass(frozen=True)
class BrainEntry:
    """One piece of knowledge, with where it came from.

    Provenance is not optional. An entry that cannot say where it came from is
    indistinguishable from a guess, and promoting a guess into shared knowledge
    is the failure mode this whole layer is meant to prevent.
    """

    id: str
    scope: str
    type: str
    content: str
    source: str
    status: str = "validated"
    project_id: str | None = None
    agent_id: str | None = None
    path: str | None = None
    tags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "scope": self.scope,
            "type": self.type,
            "content": self.content,
            "source": self.source,
            "status": self.status,
            "project_id": self.project_id,
            "agent_id": self.agent_id,
            "path": self.path,
            "tags": list(self.tags),
        }


@runtime_checkable
class BrainProvider(Protocol):
    async def search(
        self,
        query: str,
        *,
        scope: str,
        project_id: str | None = None,
        agent_id: str | None = None,
        type: str | None = None,
    ) -> list[BrainEntry]:
        """Entries in a scope matching the query, never from another project."""
        ...

    async def read(self, entry_id: str) -> BrainEntry | None:
        ...

    async def propose(self, entry: BrainEntry) -> str:
        """Record an entry as pending; returns its id."""
        ...

    async def update(self, entry_id: str, entry: BrainEntry) -> None:
        ...
