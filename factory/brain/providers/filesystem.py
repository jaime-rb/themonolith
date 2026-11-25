"""Filesystem Brain: Markdown in Git, one directory per scope.

Layout, and the reason for it:

    factory-brain/<section>/<file>.md              shared, read by every project
    projects/<id>/brain/<section>/<file>.md        one project's own knowledge
    projects/<id>/agents/<agent>/<file>.md         one agent's working notes

The provider is where isolation is enforced. A project asking for
`scope="project"` without its own `project_id` gets nothing, and one asking for
another project's id is refused: the boundary does not depend on a caller
remembering to filter.

Reading is deliberately simple — filename and heading match, no embeddings —
because a filesystem Brain is for correctness first. Semantic search is a
different provider with mandatory scope filters, added when it is needed.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from factory.brain.contracts import (
    AGENT_SCOPE,
    FACTORY_SCOPE,
    PROJECT_SCOPE,
    SCOPES,
    BrainEntry,
)
from factory.core.exceptions import FactoryError

_MARKDOWN = "*.md"
_TITLE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
# Sections a scope is allowed to read. Anything else on disk is not knowledge.
_ALLOWED_SECTIONS = {
    "context",
    "knowledge",
    "decisions",
    "learnings",
    "experiences",
    "errors",
    "foundation",
    "standards",
    "governance",
    "agent-catalog",
}


class FilesystemBrainProvider:
    """A Brain backed by Markdown files in the repository."""

    def __init__(self, *, factory_brain: Path, projects_root: Path) -> None:
        self.factory_brain = factory_brain
        self.projects_root = projects_root

    # --- path resolution -------------------------------------------------

    def _project_brain(self, project_id: str | None, agent_id: str | None) -> Path:
        if not project_id:
            raise FactoryError(
                "A project-scoped Brain read needs the project id: knowledge is "
                "isolated per project and must never fall back to a shared folder."
            )
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,49}", project_id):
            raise FactoryError(f"Invalid project id {project_id!r}.")
        base = self.projects_root / project_id
        if agent_id:
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,49}", agent_id):
                raise FactoryError(f"Invalid agent id {agent_id!r}.")
            return base / "agents" / agent_id
        return base / "brain"

    def _entries_under(
        self,
        root: Path,
        *,
        scope: str,
        project_id: str | None,
        agent_id: str | None,
    ) -> list[BrainEntry]:
        if not root.is_dir():
            return []
        entries: list[BrainEntry] = []
        for path in sorted(root.rglob(_MARKDOWN)):
            if path.name.upper() == "README.MD":
                # A README describes the folder, it is not knowledge in it.
                continue
            section = path.parent.name
            if section not in _ALLOWED_SECTIONS:
                continue
            entries.append(
                self._entry_from_file(
                    path,
                    scope=scope,
                    project_id=project_id,
                    agent_id=agent_id,
                    section=section,
                )
            )
        return entries

    def _entry_from_file(
        self,
        path: Path,
        *,
        scope: str,
        project_id: str | None,
        agent_id: str | None,
        section: str,
    ) -> BrainEntry:
        text = path.read_text(encoding="utf-8")
        title_match = _TITLE.search(text)
        title = title_match.group(1).strip() if title_match else path.stem
        digest = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:12]
        return BrainEntry(
            id=f"{scope}:{path.stem}-{digest}",
            scope=scope,
            # The section is the entry's type: `decisions/x.md` is a decision.
            type=section.rstrip("s") or section,
            content=text,
            source=f"{path.relative_to(self.factory_brain.parent)}",
            status="validated",
            project_id=project_id,
            agent_id=agent_id,
            path=str(path),
            tags=[title.lower()] if title else [],
        )

    # --- provider contract ------------------------------------------------

    async def search(
        self,
        query: str,
        *,
        scope: str,
        project_id: str | None = None,
        agent_id: str | None = None,
        type: str | None = None,
    ) -> list[BrainEntry]:
        if scope not in SCOPES:
            raise FactoryError(f"Unknown Brain scope {scope!r}.")

        if scope == FACTORY_SCOPE:
            candidates = self._entries_under(
                self.factory_brain, scope=FACTORY_SCOPE, project_id=None, agent_id=None
            )
        else:
            root = self._project_brain(project_id, agent_id if scope == AGENT_SCOPE else None)
            candidates = self._entries_under(
                root,
                scope=scope,
                project_id=project_id,
                agent_id=agent_id if scope == AGENT_SCOPE else None,
            )

        if type:
            candidates = [entry for entry in candidates if entry.type == type]
        needle = (query or "").strip().lower()
        if not needle:
            return candidates
        return [
            entry
            for entry in candidates
            if needle in entry.content.lower()
            or any(needle in tag for tag in entry.tags)
            or needle in entry.id.lower()
        ]

    async def read(self, entry_id: str) -> BrainEntry | None:
        """Read by id. The id encodes the scope, which is what keeps a project
        from reading another one: the path is rebuilt from the id, and a
        project-scoped id without its project cannot be rebuilt at all.
        """

        scope, _, _slug = entry_id.partition(":")
        if scope == FACTORY_SCOPE:
            entries = self._entries_under(
                self.factory_brain, scope=FACTORY_SCOPE, project_id=None, agent_id=None
            )
        else:
            # A project-scoped id cannot be resolved without the project; the
            # caller must search, which carries the project id explicitly.
            return None
        return next((entry for entry in entries if entry.id == entry_id), None)

    async def propose(self, entry: BrainEntry) -> str:
        """Record a pending entry as Markdown next to the validated ones.

        Proposals go to `proposals/`, a section the search does not read. That
        is what makes approval a deliberate act: nothing reaches the knowledge
        a reader sees until someone moves the file.
        """

        if entry.scope == FACTORY_SCOPE:
            if entry.status != "pending":
                raise FactoryError(
                    "New factory knowledge must be proposed as pending; only "
                    "governance promotes it to validated."
                )
            target_dir = self.factory_brain / "proposals"
        else:
            target_dir = self._project_brain(entry.project_id, entry.agent_id) / "proposals"

        target_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{entry.type}-{entry.id.split(':')[-1]}.md"
        target = target_dir / filename
        target.write_text(self._render(entry), encoding="utf-8")
        return entry.id

    async def update(self, entry_id: str, entry: BrainEntry) -> None:
        if entry.path is None:
            raise FactoryError("Updating an entry needs its path.")
        path = Path(entry.path)
        if not path.is_file():
            raise FactoryError(f"Brain entry {entry_id!r} is no longer on disk.")
        path.write_text(self._render(entry), encoding="utf-8")

    # --- helpers ---------------------------------------------------------

    @staticmethod
    def _render(entry: BrainEntry) -> str:
        front = [
            "---",
            f"id: {entry.id}",
            f"scope: {entry.scope}",
            f"type: {entry.type}",
            f"status: {entry.status}",
            f"source: {entry.source}",
        ]
        if entry.project_id:
            front.append(f"project_id: {entry.project_id}")
        if entry.agent_id:
            front.append(f"agent_id: {entry.agent_id}")
        if entry.tags:
            front.append("tags: [" + ", ".join(entry.tags) + "]")
        front.append("---")
        return "\n".join(front) + "\n\n" + entry.content.strip() + "\n"

    def describe(self) -> dict[str, Any]:
        return {
            "provider": "filesystem",
            "factory_brain": str(self.factory_brain),
            "projects_root": str(self.projects_root),
        }
