"""add the language dimension and the Norwegian levels

Revision ID: f3a7c1e90b42
Revises: b5d92e7a4c31
Create Date: 2026-11-14 01:45:00.000000

The app is gaining a second language. A level is now "one CEFR band of one
language", identified by a global key: English keeps the bare band (``B1``) and
any new language is prefixed (``no:B1``). English is deliberately left
unprefixed so this migration is **purely additive**: no existing row, primary
key or foreign key is touched, so a learner's history cannot be damaged by a
primary-key rewrite.

What this migration does:

1. Creates the ``languages`` table and records ``en`` and ``no``.
2. Adds ``levels.language`` (existing rows backfill to ``en``).
3. Adds ``users.preferred_language`` (existing profiles backfill to ``en``).
4. Inserts the five Norskprøven levels (A1, A2, B1, B2, C1).

On the declared column types: the models widen ``level_code`` from
``String(2)`` to ``String(16)`` so a prefixed key fits. SQLite ignores the
length of ``VARCHAR`` and stores the same value either way, so the migration
does **not** rebuild those tables — a table copy to change a cosmetic length
would put real attempt history at risk for no behavioural gain. A fresh
database created from the models gets the wider declared type; a migrated one
keeps ``VARCHAR(2)``, which behaves identically.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'f3a7c1e90b42'
down_revision: Union[str, None] = 'b5d92e7a4c31'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


LANGUAGES = (
    {"code": "en", "name": "English", "exam_family": "Cambridge English", "sort_order": 1},
    {"code": "no", "name": "Norsk", "exam_family": "Norskprøven", "sort_order": 2},
)

NORWEGIAN_LEVELS = (
    {"code": "no:A1", "name": "A1", "exam_name": "Norskprøven", "sort_order": 6},
    {"code": "no:A2", "name": "A2", "exam_name": "Norskprøven", "sort_order": 7},
    {"code": "no:B1", "name": "B1", "exam_name": "Norskprøven", "sort_order": 8},
    {"code": "no:B2", "name": "B2", "exam_name": "Norskprøven", "sort_order": 9},
    {"code": "no:C1", "name": "C1", "exam_name": "Norskprøven", "sort_order": 10},
)


def upgrade() -> None:
    op.create_table(
        'languages',
        sa.Column('code', sa.String(length=8), nullable=False),
        sa.Column('name', sa.String(length=40), nullable=False),
        sa.Column('exam_family', sa.String(length=80), nullable=False),
        sa.Column('sort_order', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('code'),
    )

    languages_table = sa.table(
        'languages',
        sa.column('code', sa.String),
        sa.column('name', sa.String),
        sa.column('exam_family', sa.String),
        sa.column('sort_order', sa.Integer),
        sa.column('created_at', sa.DateTime(timezone=True)),
        sa.column('updated_at', sa.DateTime(timezone=True)),
    )
    now = datetime.now(timezone.utc)
    op.bulk_insert(
        languages_table,
        [
            {**language, "created_at": now, "updated_at": now}
            for language in LANGUAGES
        ],
    )

    # Existing levels belong to English; the default makes that explicit.
    op.add_column(
        'levels',
        sa.Column('language', sa.String(length=8), nullable=False, server_default='en'),
    )
    op.create_index('ix_levels_language', 'levels', ['language'])

    levels_table = sa.table(
        'levels',
        sa.column('code', sa.String),
        sa.column('language', sa.String),
        sa.column('name', sa.String),
        sa.column('exam_name', sa.String),
        sa.column('sort_order', sa.Integer),
        sa.column('created_at', sa.DateTime(timezone=True)),
        sa.column('updated_at', sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        levels_table,
        [
            {
                **level,
                "language": "no",
                # The timestamp mixin is Python-side; bulk_insert bypasses it.
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
            for level in NORWEGIAN_LEVELS
        ],
        multiinsert=False,
    )

    # Existing profiles study English; the default covers the row, and the
    # explicit update documents the intent.
    op.add_column(
        'users',
        sa.Column('preferred_language', sa.String(length=8), nullable=False, server_default='en'),
    )
    op.execute("UPDATE users SET preferred_language = 'en' WHERE preferred_language IS NULL")


def downgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.drop_column('preferred_language')

    connection = op.get_bind()
    connection.execute(sa.text("DELETE FROM levels WHERE code LIKE 'NO:%'"))

    op.drop_index('ix_levels_language', table_name='levels')
    with op.batch_alter_table('levels') as batch:
        batch.drop_column('language')

    op.drop_table('languages')
