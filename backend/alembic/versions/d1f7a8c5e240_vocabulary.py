"""vocabulary entries and review state

Revision ID: d1f7a8c5e240
Revises: c9e2b4d7f103
Create Date: 2026-11-12 19:15:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd1f7a8c5e240'
down_revision: Union[str, None] = 'c9e2b4d7f103'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'vocabulary_entries',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('word_key', sa.String(length=120), nullable=False),
        sa.Column('display', sa.String(length=120), nullable=False),
        sa.Column('part_of_speech', sa.String(length=30), nullable=False),
        sa.Column('guideword', sa.String(length=120), nullable=False),
        sa.Column('cefr_level', sa.String(length=2), nullable=False),
        sa.Column('topic', sa.String(length=120), nullable=True),
        sa.Column('definition', sa.Text(), nullable=True),
        sa.Column('example', sa.Text(), nullable=True),
        sa.Column('source', sa.String(length=120), nullable=False),
        sa.Column('source_ref', sa.String(length=200), nullable=True),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('word_key', 'part_of_speech', 'guideword', name='uq_vocab_sense'),
    )
    with op.batch_alter_table('vocabulary_entries', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_vocabulary_entries_active'), ['active'], unique=False)
        batch_op.create_index(batch_op.f('ix_vocabulary_entries_cefr_level'), ['cefr_level'], unique=False)
        batch_op.create_index(batch_op.f('ix_vocabulary_entries_topic'), ['topic'], unique=False)
        batch_op.create_index(batch_op.f('ix_vocabulary_entries_word_key'), ['word_key'], unique=False)
        batch_op.create_index('ix_vocab_level_pos', ['cefr_level', 'part_of_speech'], unique=False)

    op.create_table(
        'vocabulary_states',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('due_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('interval_days', sa.Float(), nullable=False),
        sa.Column('ease', sa.Float(), nullable=False),
        sa.Column('reps', sa.Integer(), nullable=False),
        sa.Column('lapses', sa.Integer(), nullable=False),
        sa.Column('last_result', sa.Boolean(), nullable=True),
        sa.Column('reviews', sa.Integer(), nullable=False),
        sa.Column('correct', sa.Integer(), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['entry_id'], ['vocabulary_entries.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'entry_id', name='uq_vocab_state'),
    )
    with op.batch_alter_table('vocabulary_states', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_vocabulary_states_due_at'), ['due_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_vocabulary_states_entry_id'), ['entry_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_vocabulary_states_user_id'), ['user_id'], unique=False)
        batch_op.create_index('ix_vocab_state_due', ['user_id', 'due_at'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('vocabulary_states', schema=None) as batch_op:
        batch_op.drop_index('ix_vocab_state_due')
        batch_op.drop_index(batch_op.f('ix_vocabulary_states_user_id'))
        batch_op.drop_index(batch_op.f('ix_vocabulary_states_entry_id'))
        batch_op.drop_index(batch_op.f('ix_vocabulary_states_due_at'))
    op.drop_table('vocabulary_states')

    with op.batch_alter_table('vocabulary_entries', schema=None) as batch_op:
        batch_op.drop_index('ix_vocab_level_pos')
        batch_op.drop_index(batch_op.f('ix_vocabulary_entries_word_key'))
        batch_op.drop_index(batch_op.f('ix_vocabulary_entries_topic'))
        batch_op.drop_index(batch_op.f('ix_vocabulary_entries_cefr_level'))
        batch_op.drop_index(batch_op.f('ix_vocabulary_entries_active'))
    op.drop_table('vocabulary_entries')
