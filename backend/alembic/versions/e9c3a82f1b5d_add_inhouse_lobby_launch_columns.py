"""add inhouse_lobbies.launch_* columns

Splits the synchronous create-lobby HTTP path into a fast row INSERT and
a background launch executed by the new ``inhouse-worker`` Deployment.
The lifecycle dance (scale cs2-server 0->1, wait Ready, RCON
matchzy_loadmatch_url) was previously running inside the admin POST
request, blocking for tens of seconds on a warm PVC and minutes on a
cold SteamCMD install. Returning the row immediately and letting a
dedicated worker drain the queue makes the request small and bounded.

Columns added to ``inhouse_lobbies``:

* ``launch_status``       text  not null default 'queued'
                          (queued | in_progress | done | failed)
* ``launch_claimed_at``   timestamptz nullable
                          lease timestamp; the worker refreshes this
                          periodically while a claim is in flight so a
                          dead worker's claim expires after lease_ttl
                          and is reclaimable
* ``launch_attempts``     int   not null default 0
                          bumped on every claim; cap stops the claim
                          query from picking up dead-lettered rows
* ``launch_error``        text  nullable
                          last failure reason; surfaced in LobbyDetail
                          so admins can see why a launch died

Plus a partial index on the claim predicate so the worker poll doesn't
sequentially scan the whole table.

Revision ID: e9c3a82f1b5d
Revises: 1c40444261ad
Create Date: 2026-05-23 12:00:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e9c3a82f1b5d"
down_revision: Union[str, None] = "1c40444261ad"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "inhouse_lobbies",
        sa.Column(
            "launch_status",
            sa.String(length=16),
            nullable=False,
            server_default="queued",
        ),
    )
    op.add_column(
        "inhouse_lobbies",
        sa.Column("launch_claimed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "inhouse_lobbies",
        sa.Column(
            "launch_attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "inhouse_lobbies",
        sa.Column("launch_error", sa.Text(), nullable=True),
    )
    op.create_check_constraint(
        "ck_inhouse_lobbies_launch_status_allowed",
        "inhouse_lobbies",
        "launch_status IN ('queued', 'in_progress', 'done', 'failed')",
    )
    # Partial index tuned for the worker's claim predicate: queued rows
    # plus in_progress rows with an expired lease. Excludes done/failed
    # so the index stays small even after thousands of completed lobbies.
    op.create_index(
        "ix_inhouse_lobbies_launch_claimable",
        "inhouse_lobbies",
        ["created_at"],
        postgresql_where=sa.text("launch_status IN ('queued', 'in_progress')"),
    )


def downgrade() -> None:
    op.drop_index("ix_inhouse_lobbies_launch_claimable", table_name="inhouse_lobbies")
    op.drop_constraint(
        "ck_inhouse_lobbies_launch_status_allowed",
        "inhouse_lobbies",
        type_="check",
    )
    op.drop_column("inhouse_lobbies", "launch_error")
    op.drop_column("inhouse_lobbies", "launch_attempts")
    op.drop_column("inhouse_lobbies", "launch_claimed_at")
    op.drop_column("inhouse_lobbies", "launch_status")
