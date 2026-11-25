"""record where a vocabulary definition came from

Revision ID: a7c3d0f18b92
Revises: e4a1c9b73f58
Create Date: 2026-11-12 22:40:00.000000

Imported word lists often carry no definition, and a review card whose meaning
is empty cannot be learned from. Definitions can be written on demand by the
configured model, so the row has to say which definitions were written by a
model rather than taken from a dictionary.

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'a7c3d0f18b92'
down_revision: Union[str, None] = 'e4a1c9b73f58'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('vocabulary_entries', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('definition_source', sa.String(length=120), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table('vocabulary_entries', schema=None) as batch_op:
        batch_op.drop_column('definition_source')
