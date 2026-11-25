"""a second gap exercise per word, for the hard mode

Revision ID: b4d2f7a91c58
Revises: f8b3d62c1a04
Create Date: 2026-11-24 18:50:00.000000

The word review asked for one fill-the-gap sentence per word, where two of the
three wrong options could be ruled out at a glance. A learner who wanted a real
decision could not get one: answering was often elimination, not knowledge.

Storing a second sentence per word keeps both. The standard sentence stays
exactly as it was, so turning the option on does not overwrite it and turning it
off costs nothing; the unique key grows from `entry_id` to
`(entry_id, difficulty)` to allow both rows to exist.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b4d2f7a91c58"
down_revision: Union[str, None] = "f8b3d62c1a04"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Batch mode: SQLite cannot drop a constraint in place, so the table is
    # rebuilt. Existing rows get "standard", which is what they already are.
    with op.batch_alter_table("vocabulary_clozes", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "difficulty",
                sa.String(length=20),
                nullable=False,
                server_default="standard",
            )
        )
        batch_op.drop_constraint("uq_vocab_cloze_entry", type_="unique")
        batch_op.create_unique_constraint(
            "uq_vocab_cloze_entry_difficulty", ["entry_id", "difficulty"]
        )
        batch_op.create_index(
            batch_op.f("ix_vocabulary_clozes_difficulty"), ["difficulty"], unique=False
        )


def downgrade() -> None:
    # Two rows for one word cannot survive the narrower key. The hard rows are
    # the ones added by this revision, so they are what must go.
    op.execute("DELETE FROM vocabulary_clozes WHERE difficulty != 'standard'")
    with op.batch_alter_table("vocabulary_clozes", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_vocabulary_clozes_difficulty"))
        batch_op.drop_constraint("uq_vocab_cloze_entry_difficulty", type_="unique")
        batch_op.create_unique_constraint("uq_vocab_cloze_entry", ["entry_id"])
        batch_op.drop_column("difficulty")
