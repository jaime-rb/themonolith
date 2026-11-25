"""Postgres Brain provider: declared, not active.

Operational memory belongs in PostgreSQL once a workflow needs execution state
that survives a restart. Until then the filesystem Brain is enough, and pulling
psycopg into every install to support a feature nothing uses would be a cost
with no benefit.

This module exists so the provider name in `factory.yaml` is not a lie: it is
importable, and it says clearly what is missing instead of failing in a way that
looks like a bug.
"""

from __future__ import annotations

_EXTRA_HINT = (
    "The PostgreSQL Brain provider needs the optional extra:\n"
    '    pip install -e ".[database]"\n'
    "and a running Postgres with pgvector. Until then, keep "
    "memory.knowledge_provider: filesystem in factory.yaml."
)


class PostgresBrainProvider:
    """Placeholder that points at the next step instead of pretending to work."""

    name = "postgres"

    def __init__(self, *_: object, **__: object) -> None:
        raise NotImplementedError(
            "The PostgreSQL Brain provider is scaffolded but not implemented in "
            "v0.1.0.\n" + _EXTRA_HINT
        )
