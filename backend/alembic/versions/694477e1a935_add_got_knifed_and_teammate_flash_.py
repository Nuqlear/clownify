"""add_got_knifed_and_teammate_flash_duration

Adds two per-match-player lowlight stats:
  * got_knifed                  — times the player was a knife-kill victim
  * teammate_flash_duration_sec — blind duration dealt to teammates

Both nullable (older rows stay NULL → the API renders "—" / "unclaimed"
until those matches are re-parsed).

Hand-written: alembic autogenerate produced a wall of spurious ops (it
wanted to drop the runtime ``tick_snapshots_pN`` partition tables and the
standalone inhouse partial unique indexes, neither of which lives in model
metadata — see the CLAUDE.md autogen gotcha). Only the two column adds are
real.

Revision ID: 694477e1a935
Revises: e9c3a82f1b5d
Create Date: 2026-05-24 12:13:51.288881+00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "694477e1a935"
down_revision: Union[str, None] = "e9c3a82f1b5d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("match_player_stats", sa.Column("got_knifed", sa.Integer(), nullable=True))
    op.add_column(
        "match_player_stats",
        sa.Column("teammate_flash_duration_sec", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("match_player_stats", "teammate_flash_duration_sec")
    op.drop_column("match_player_stats", "got_knifed")
