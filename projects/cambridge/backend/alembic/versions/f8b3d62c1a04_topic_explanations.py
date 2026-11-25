"""cache generated explanations per guide block

Revision ID: f8b3d62c1a04
Revises: e7c1d0a45f29
Create Date: 2026-11-16 11:05:00.000000

The lesson list is now the imported grammar guide, which has far more blocks than
anyone will write by hand. Each block's explanation is generated the first time it
is opened and then reused, so it needs somewhere to live.

The unique key is (language, level_code, topic_key) because that is the tuple the
guide file defines. Keying on a surrogate id would orphan cached text whenever the
guide is re-imported.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'f8b3d62c1a04'
down_revision: Union[str, None] = 'e7c1d0a45f29'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'topic_explanations',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('language', sa.String(length=8), nullable=False),
        sa.Column('level_code', sa.String(length=16), nullable=False),
        sa.Column('topic_key', sa.String(length=160), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('topic_id', sa.String(length=80), nullable=True),
        sa.Column('markdown', sa.Text(), nullable=False, server_default=''),
        sa.Column('provider', sa.String(length=40), nullable=False, server_default=''),
        sa.Column('model', sa.String(length=80), nullable=False, server_default=''),
        sa.Column('prompt_version', sa.String(length=20), nullable=False, server_default='v1'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'language', 'level_code', 'topic_key', name='uq_topic_explanation_key'
        ),
    )
    op.create_index(
        'ix_topic_explanations_language', 'topic_explanations', ['language']
    )
    op.create_index(
        'ix_topic_explanations_level_code', 'topic_explanations', ['level_code']
    )


def downgrade() -> None:
    op.drop_index('ix_topic_explanations_level_code', table_name='topic_explanations')
    op.drop_index('ix_topic_explanations_language', table_name='topic_explanations')
    op.drop_table('topic_explanations')
