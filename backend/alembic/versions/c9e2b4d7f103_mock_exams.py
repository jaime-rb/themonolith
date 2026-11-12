"""mock exams

Revision ID: c9e2b4d7f103
Revises: b7c41f0a92d8
Create Date: 2026-11-12 18:40:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c9e2b4d7f103'
down_revision: Union[str, None] = 'b7c41f0a92d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'mock_exams',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('level_code', sa.String(length=2), nullable=False),
        sa.Column('skill', sa.String(length=30), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('duration_seconds', sa.Integer(), nullable=False),
        sa.Column('official_duration_seconds', sa.Integer(), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('plan', sa.JSON(), nullable=False),
        sa.Column('answers', sa.JSON(), nullable=False),
        sa.Column('score', sa.Float(), nullable=False),
        sa.Column('max_score', sa.Float(), nullable=False),
        sa.Column('percentage', sa.Float(), nullable=False),
        sa.Column('scale_score', sa.Integer(), nullable=True),
        sa.Column('report', sa.JSON(), nullable=False),
        sa.Column('results', sa.JSON(), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('graded', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['level_code'], ['levels.code']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('mock_exams', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_mock_exams_level_code'), ['level_code'], unique=False)
        batch_op.create_index(batch_op.f('ix_mock_exams_skill'), ['skill'], unique=False)
        batch_op.create_index(batch_op.f('ix_mock_exams_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_mock_exams_user_id'), ['user_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('mock_exams', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_mock_exams_user_id'))
        batch_op.drop_index(batch_op.f('ix_mock_exams_status'))
        batch_op.drop_index(batch_op.f('ix_mock_exams_skill'))
        batch_op.drop_index(batch_op.f('ix_mock_exams_level_code'))
    op.drop_table('mock_exams')
