"""transcription jobs queue

Revision ID: b7c41f0a92d8
Revises: a3d5e91c47b2
Create Date: 2026-11-12 17:20:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7c41f0a92d8'
down_revision: Union[str, None] = 'a3d5e91c47b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'transcription_jobs',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('audio_ref', sa.String(length=300), nullable=False),
        sa.Column('original_name', sa.String(length=200), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('requested_language', sa.String(length=10), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('progress', sa.Float(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('model_size', sa.String(length=30), nullable=False),
        sa.Column('device', sa.String(length=20), nullable=False),
        sa.Column('language', sa.String(length=10), nullable=True),
        sa.Column('duration_seconds', sa.Float(), nullable=True),
        sa.Column('transcript', sa.Text(), nullable=True),
        sa.Column('segments', sa.JSON(), nullable=False),
        sa.Column('edited', sa.Boolean(), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('transcription_jobs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_transcription_jobs_user_id'), ['user_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_transcription_jobs_status'), ['status'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('transcription_jobs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_transcription_jobs_status'))
        batch_op.drop_index(batch_op.f('ix_transcription_jobs_user_id'))
    op.drop_table('transcription_jobs')
