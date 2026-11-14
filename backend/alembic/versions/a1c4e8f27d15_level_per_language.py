"""remember the level chosen in each language

Revision ID: a1c4e8f27d15
Revises: f3a7c1e90b42
Create Date: 2026-11-14 02:10:00.000000

A profile has one ``preferred_level``, but a level belongs to a language. With
two languages, choosing B1 in Norwegian overwrote the C1 the learner had picked
in English, so switching back lost the choice. The profile now remembers one band
per language.

Existing rows are backfilled from the current level, so nobody loses the band
they are on: an English profile keeps its level under "en", and the (rare)
Norwegian profile is mapped under "no".
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'a1c4e8f27d15'
down_revision: Union[str, None] = 'f3a7c1e90b42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('level_by_language', sa.JSON(), nullable=False, server_default='{}'),
    )

    # Backfill: the current preferred_level belongs to the current language. The
    # JSON is written with SQLite's json_object so the migration needs no ORM.
    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            UPDATE users
               SET level_by_language = json_object(
                       preferred_language,
                       preferred_level
                   )
             WHERE preferred_level IS NOT NULL
               AND (level_by_language IS NULL OR level_by_language = '{}')
            """
        )
    )


def downgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.drop_column('level_by_language')
