"""drop inhouse_lobbies.team_a_name and team_b_name

Team identity in the inhouse league is positional only — "Team A" /
"Team B" labels are synthesized at the render layer rather than stored
per-lobby. The columns were in the initial inhouse migration by
mistake; the model was updated to drop them before any data was
written, but the migration itself wasn't amended in time.

Revision ID: 1c40444261ad
Revises: a091c1c2ec81
Create Date: 2026-05-22 16:30:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "1c40444261ad"
down_revision: Union[str, None] = "a091c1c2ec81"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # IF EXISTS — the original inhouse migration was edited in-session
    # to remove these columns before any test DB applied it, but live
    # dev DBs that ran the pre-edit version still have them. This makes
    # the drop a no-op against the corrected initial state and a real
    # drop against the legacy state.
    op.execute("ALTER TABLE inhouse_lobbies DROP COLUMN IF EXISTS team_a_name")
    op.execute("ALTER TABLE inhouse_lobbies DROP COLUMN IF EXISTS team_b_name")


def downgrade() -> None:
    # Recreate as NOT NULL columns. No reasonable default value exists
    # (the previous schema mistake never had data flow through these
    # columns), so any downgrade requires the caller to also populate
    # the rows before flipping NOT NULL back on.
    op.add_column(
        "inhouse_lobbies",
        sa.Column("team_a_name", sa.String(length=32), nullable=False, server_default="Team A"),
    )
    op.add_column(
        "inhouse_lobbies",
        sa.Column("team_b_name", sa.String(length=32), nullable=False, server_default="Team B"),
    )
    op.alter_column("inhouse_lobbies", "team_a_name", server_default=None)
    op.alter_column("inhouse_lobbies", "team_b_name", server_default=None)
