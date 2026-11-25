"""tag exercises with the lesson block they were generated from

Revision ID: e7c1d0a45f29
Revises: d4b8e2a9c761
Create Date: 2026-11-16 10:40:00.000000

Lessons are now driven by the imported grammar guides, and every block in a
guide is practicable — including the many blocks the exercise catalogue has no
matching topic for. Those exercises are intentionally topic-less, so the topic
progression table cannot say when the block was last practised.

The block tag is stored on the exercise instead: one nullable, indexed column.
Practice that is not started from a lesson leaves it null, and a plain topic
practice keeps using the topic progression it always used.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e7c1d0a45f29'
down_revision: Union[str, None] = 'd4b8e2a9c761'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('exercises') as batch:
        batch.add_column(sa.Column('guide_block', sa.String(length=160), nullable=True))
        batch.create_index('ix_exercises_guide_block', ['guide_block'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('exercises') as batch:
        batch.drop_index('ix_exercises_guide_block')
        batch.drop_column('guide_block')
