"""add the rephrasing structure catalogue

Revision ID: b5d92e7a4c31
Revises: f2b8d41c6a07
Create Date: 2026-11-13 23:10:00.000000

The rephrasing section practises the transformations Cambridge asks for ("Not
only... but also", "Passive with reporting verbs"). The list of structures is
content an operator imports, so it lives in its own table rather than in code.

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b5d92e7a4c31'
down_revision: Union[str, None] = 'f2b8d41c6a07'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'rephrasing_structures',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('level', sa.String(length=2), nullable=False),
        sa.Column('category', sa.String(length=120), nullable=False),
        sa.Column('text', sa.String(length=300), nullable=False),
        sa.Column('text_key', sa.String(length=300), nullable=False),
        sa.Column('source', sa.String(length=120), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('level', 'text_key', name='uq_rephrasing_structure'),
    )
    with op.batch_alter_table('rephrasing_structures', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_rephrasing_structures_level'), ['level'], unique=False)
        batch_op.create_index(batch_op.f('ix_rephrasing_structures_category'), ['category'], unique=False)
        batch_op.create_index(batch_op.f('ix_rephrasing_structures_active'), ['active'], unique=False)
        batch_op.create_index('ix_rephrasing_level_category', ['level', 'category'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('rephrasing_structures', schema=None) as batch_op:
        batch_op.drop_index('ix_rephrasing_level_category')
        batch_op.drop_index(batch_op.f('ix_rephrasing_structures_active'))
        batch_op.drop_index(batch_op.f('ix_rephrasing_structures_category'))
        batch_op.drop_index(batch_op.f('ix_rephrasing_structures_level'))
    op.drop_table('rephrasing_structures')
