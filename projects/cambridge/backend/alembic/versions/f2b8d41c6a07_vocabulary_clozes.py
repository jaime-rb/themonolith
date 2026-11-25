"""add fill-the-gap exercises for vocabulary

Revision ID: f2b8d41c6a07
Revises: a7c3d0f18b92
Create Date: 2026-11-13 00:20:00.000000

The word review could only ask "do you know this?", which a learner can answer by
feel. A gap in a sentence cannot be bluffed, so the sentence, its answer and its
three wrong options are stored per word and reused.

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'f2b8d41c6a07'
down_revision: Union[str, None] = 'a7c3d0f18b92'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'vocabulary_clozes',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('sentence', sa.Text(), nullable=False),
        sa.Column('answer', sa.String(length=120), nullable=False),
        sa.Column('distractors', sa.Text(), nullable=False),
        sa.Column('source', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['entry_id'], ['vocabulary_entries.id'], ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('entry_id', name='uq_vocab_cloze_entry'),
    )
    with op.batch_alter_table('vocabulary_clozes', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_vocabulary_clozes_entry_id'), ['entry_id'], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table('vocabulary_clozes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_vocabulary_clozes_entry_id'))
    op.drop_table('vocabulary_clozes')
