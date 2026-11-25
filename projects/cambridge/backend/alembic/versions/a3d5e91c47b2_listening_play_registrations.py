"""listening play registrations

Revision ID: a3d5e91c47b2
Revises: 0c1feb7f6546
Create Date: 2026-11-12 16:05:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a3d5e91c47b2'
down_revision: Union[str, None] = '0c1feb7f6546'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'listening_plays',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('exercise_id', sa.String(length=40), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['exercise_id'], ['exercises.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('listening_plays', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_listening_plays_exercise_id'), ['exercise_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_listening_plays_user_id'), ['user_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('listening_plays', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_listening_plays_user_id'))
        batch_op.drop_index(batch_op.f('ix_listening_plays_exercise_id'))
    op.drop_table('listening_plays')
