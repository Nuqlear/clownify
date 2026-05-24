"""drop inhouse_lobbies.server_password

The inhouse server is access-controlled by SteamID, not by a join
password. matchzy kicks any connecting player whose SteamID isn't in the
loaded match roster (team1/team2), and `matchzy_kick_when_no_match_loaded
1` (pinned in cs2-server/entrypoint.sh) blocks all joins while no match
is loaded. The engine's `sv_password` was never set from this column —
the original spec assumed "matchzy sets sv_password from the config",
which is not a matchzy feature. The column held a generated value that
protected nothing, so we drop it; the lobby connect string is now just
host:port.

Revision ID: f3a9c1d27b85
Revises: f1a2c3d4e5b6
Create Date: 2026-05-25 00:00:00.000000+00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3a9c1d27b85"
down_revision: Union[str, None] = "f1a2c3d4e5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE inhouse_lobbies DROP COLUMN IF EXISTS server_password")


def downgrade() -> None:
    # Recreate as the original NOT NULL column. No password is meaningful
    # to backfill (the value never gated anything), so existing rows get
    # an empty string via a transient server_default that we then drop.
    op.add_column(
        "inhouse_lobbies",
        sa.Column("server_password", sa.String(length=64), nullable=False, server_default=""),
    )
    op.alter_column("inhouse_lobbies", "server_password", server_default=None)
