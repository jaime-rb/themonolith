"""create the lessons table

Revision ID: c2f5a91be830
Revises: a1c4e8f27d15
Create Date: 2026-11-14 02:40:00.000000

A lesson is the theory a task assumes. It is content, like the syllabus: an
operator imports it, and the app ships a seed for both languages. This migration
only creates the table; rows arrive through the importer.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c2f5a91be830'
down_revision: Union[str, None] = 'a1c4e8f27d15'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'lessons',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('level_code', sa.String(length=16), nullable=False),
        sa.Column('language', sa.String(length=8), nullable=False),
        sa.Column('slug', sa.String(length=120), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('summary', sa.Text(), nullable=False),
        sa.Column('topic_id', sa.String(length=80), nullable=True),
        sa.Column('task_type', sa.String(length=40), nullable=False),
        sa.Column('difficulty', sa.Integer(), nullable=False),
        sa.Column('estimated_minutes', sa.Integer(), nullable=False),
        sa.Column('sections', sa.JSON(), nullable=False),
        sa.Column('source', sa.String(length=120), nullable=False),
        sa.Column('version', sa.String(length=20), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        # One lesson per (level, slug): the slug identifies the lesson inside a
        # level, so importing the same file twice updates rather than duplicates.
        sa.UniqueConstraint('level_code', 'slug', name='uq_lesson_level_slug'),
    )
    op.create_index('ix_lessons_level_code', 'lessons', ['level_code'])
    op.create_index('ix_lessons_language', 'lessons', ['language'])
    op.create_index('ix_lessons_topic_id', 'lessons', ['topic_id'])
    op.create_index('ix_lessons_active', 'lessons', ['active'])
    op.create_index('ix_lessons_level_topic', 'lessons', ['level_code', 'topic_id'])
    op.create_index('ix_lessons_language_slug', 'lessons', ['language', 'slug'])


def downgrade() -> None:
    op.drop_index('ix_lessons_language_slug', table_name='lessons')
    op.drop_index('ix_lessons_level_topic', table_name='lessons')
    op.drop_index('ix_lessons_active', table_name='lessons')
    op.drop_index('ix_lessons_topic_id', table_name='lessons')
    op.drop_index('ix_lessons_language', table_name='lessons')
    op.drop_index('ix_lessons_level_code', table_name='lessons')
    op.drop_table('lessons')
