"""per-profile theme and accent

Revision ID: d4b8e2a9c761
Revises: c2f5a91be830
Create Date: 2026-11-14 03:20:00.000000

Appearance was stored on the device, which meant two learners sharing a laptop
shared a theme. It is a preference of the learner, so it moves onto the profile.

Existing profiles default to "system" and the original accent, which is what they
were most likely showing anyway; nothing has to be migrated by hand.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'd4b8e2a9c761'
down_revision: Union[str, None] = 'c2f5a91be830'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('theme', sa.String(length=10), nullable=False, server_default='system'),
    )
    op.add_column(
        'users',
        sa.Column('accent', sa.String(length=20), nullable=False, server_default='teal'),
    )


def downgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.drop_column('accent')
        batch.drop_column('theme')
