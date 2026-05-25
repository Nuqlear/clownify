"""add players.is_admin (DB-backed admin role)

Admins move from the single ``ADMIN_STEAMID`` env var to a per-player
``players.is_admin`` flag, so the allow-list can hold multiple admins
managed through the UI. ``ADMIN_STEAMID`` remains an optional break-glass
bootstrap admin (always treated as admin, self-healed to ``is_admin=True``
on login) so you can never lock yourself out.

The data step promotes the env-configured bootstrap admin if a row already
exists; if it doesn't (the admin hasn't signed in yet), the login callback
self-heals the flag on first sign-in.

Revision ID: b2d4f6a8c1e3
Revises: f3a9c1d27b85
Create Date: 2026-05-25 00:00:00.000000+00:00
"""

import os
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2d4f6a8c1e3"
down_revision: Union[str, None] = "f3a9c1d27b85"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add NOT NULL with a transient server_default so existing rows backfill
    # to False, then drop the default to match the ORM (Python-side default
    # only, like is_friend).
    op.add_column(
        "players",
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column("players", "is_admin", server_default=None)

    # Seed the break-glass bootstrap admin if it's both configured and already
    # has a players row. Best-effort: a missing row is fine (self-healed at
    # next login), and a non-numeric env value is ignored.
    admin_steamid = os.environ.get("ADMIN_STEAMID", "").strip()
    if admin_steamid.isdigit():
        op.get_bind().execute(
            sa.text("UPDATE players SET is_admin = true WHERE steam_id = :sid"),
            {"sid": int(admin_steamid)},
        )


def downgrade() -> None:
    op.drop_column("players", "is_admin")
