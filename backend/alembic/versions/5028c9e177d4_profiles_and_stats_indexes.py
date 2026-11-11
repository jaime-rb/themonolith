"""profiles and stats indexes

Revision ID: 5028c9e177d4
Revises: e48b9404dd39
Create Date: 2026-11-12 00:33:00.476207

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '5028c9e177d4'
down_revision: Union[str, None] = 'e48b9404dd39'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add the column as nullable, backfill existing profiles, then enforce NOT NULL.
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('avatar_color', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('last_active_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True))

    op.execute("UPDATE users SET avatar_color = '#0f5f5a' WHERE avatar_color IS NULL")

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.alter_column('avatar_color', existing_type=sa.String(length=20), nullable=False)

    op.create_index('ix_attempts_user_created', 'attempts', ['user_id', 'created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_attempts_user_created', table_name='attempts')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('archived_at')
        batch_op.drop_column('last_active_at')
        batch_op.drop_column('avatar_color')
