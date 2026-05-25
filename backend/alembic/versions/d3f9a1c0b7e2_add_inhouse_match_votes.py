"""add inhouse match clown / mvp votes

New table ``inhouse_match_votes`` — post-match, participants of an inhouse
match nominate one other participant as the match's "clown" and one as its
"mvp". One row per vote; one current vote per voter per category, so a vote
change is an idempotent upsert.

* ``match_id``        bigint FK matches(steam_match_id) ON DELETE CASCADE
* ``voter_steam_id``  bigint FK players(steam_id)       ON DELETE CASCADE
* ``category``        text not null, CHECK IN ('clown','mvp')
* ``target_steam_id`` bigint FK players(steam_id)       ON DELETE CASCADE

UNIQUE(match_id, voter_steam_id, category) makes a re-vote an idempotent
``ON CONFLICT DO UPDATE``. The awarded clown / mvp is derived from these
rows (most votes, >=3 required, ties broken by voters' inhouse rating) —
never stored.

Revision ID: d3f9a1c0b7e2
Revises: c7e1a4b9d250
Create Date: 2026-05-25 00:00:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d3f9a1c0b7e2"
down_revision: Union[str, None] = "c7e1a4b9d250"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "inhouse_match_votes",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("match_id", sa.BigInteger(), nullable=False),
        sa.Column("voter_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("category", sa.String(length=8), nullable=False),
        sa.Column("target_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["match_id"], ["matches.steam_match_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["voter_steam_id"], ["players.steam_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["target_steam_id"], ["players.steam_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "match_id",
            "voter_steam_id",
            "category",
            name="uq_inhouse_match_votes_match_voter_category",
        ),
        sa.CheckConstraint(
            "category IN ('clown', 'mvp')",
            name="ck_inhouse_match_votes_category",
        ),
    )
    op.create_index(
        "ix_inhouse_match_votes_match_id",
        "inhouse_match_votes",
        ["match_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_inhouse_match_votes_match_id", table_name="inhouse_match_votes")
    op.drop_table("inhouse_match_votes")
