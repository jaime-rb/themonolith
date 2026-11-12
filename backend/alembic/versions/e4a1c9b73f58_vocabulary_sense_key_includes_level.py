"""require the CEFR level in the vocabulary sense key

Revision ID: e4a1c9b73f58
Revises: d1f7a8c5e240
Create Date: 2026-11-12 22:05:00.000000

The original key (word, part of speech, guideword) merged real senses: the EVP
lists "at least" at A2, B1 and B2 as three different entries, and "a bit" at A2
and B2. With the level in the key, every sense survives.

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op


revision: str = 'e4a1c9b73f58'
down_revision: Union[str, None] = 'd1f7a8c5e240'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('vocabulary_entries', schema=None) as batch_op:
        batch_op.drop_constraint('uq_vocab_sense', type_='unique')
        batch_op.create_unique_constraint(
            'uq_vocab_sense_level',
            ['word_key', 'part_of_speech', 'guideword', 'cefr_level'],
        )


def downgrade() -> None:
    # Collapsing the key again can only succeed if no duplicates exist, so the
    # extra rows are removed first, keeping the lowest level of each sense.
    op.execute(
        """
        DELETE FROM vocabulary_entries
        WHERE id NOT IN (
            SELECT MIN(id) FROM vocabulary_entries
            GROUP BY word_key, part_of_speech, guideword
        )
        """
    )
    with op.batch_alter_table('vocabulary_entries', schema=None) as batch_op:
        batch_op.drop_constraint('uq_vocab_sense_level', type_='unique')
        batch_op.create_unique_constraint(
            'uq_vocab_sense', ['word_key', 'part_of_speech', 'guideword']
        )
