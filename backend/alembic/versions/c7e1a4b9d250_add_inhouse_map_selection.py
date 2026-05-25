"""add inhouse map selection (veto / vote)

Adds web-based map selection for inhouse lobbies. Beyond the original
``direct`` flow (admin picks a map at creation), a lobby can now run a
``veto`` (team-alternating bans) or ``vote`` (all ten pick a map to play)
in the browser before launch.

Schema changes on ``inhouse_lobbies``:

* ``map`` becomes NULLABLE — veto/vote lobbies have no map until the
  selection finalises. (Existing rows all have a map, so the flip is
  data-safe forward; the downgrade re-imposes NOT NULL and FAILS if any
  in-progress veto/vote row left ``map`` NULL — finalise or delete those
  first.)
* ``selection_mode``  text not null default 'direct'  (direct|veto|vote)
* ``selection_status`` text not null default 'complete' (in_progress|complete)
* ``veto_banned_maps`` text[] not null default '{}'  (ordered ban list)
* ``veto_first_ban_team`` text nullable  ('team_a'|'team_b')

New table ``inhouse_lobby_map_votes`` — one current vote per player per
selection step, UNIQUE(lobby_id, step, player_steam_id) so a vote change
is an idempotent upsert.

Revision ID: c7e1a4b9d250
Revises: b2d4f6a8c1e3
Create Date: 2026-05-25 00:00:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c7e1a4b9d250"
down_revision: Union[str, None] = "b2d4f6a8c1e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "inhouse_lobbies",
        sa.Column(
            "selection_mode",
            sa.String(length=16),
            nullable=False,
            server_default="direct",
        ),
    )
    op.add_column(
        "inhouse_lobbies",
        sa.Column(
            "selection_status",
            sa.String(length=16),
            nullable=False,
            server_default="complete",
        ),
    )
    op.add_column(
        "inhouse_lobbies",
        sa.Column(
            "veto_banned_maps",
            postgresql.ARRAY(sa.String(length=32)),
            nullable=False,
            server_default=sa.text("'{}'::varchar[]"),
        ),
    )
    op.add_column(
        "inhouse_lobbies",
        sa.Column("veto_first_ban_team", sa.String(length=8), nullable=True),
    )
    op.alter_column("inhouse_lobbies", "map", existing_type=sa.String(length=32), nullable=True)
    op.create_check_constraint(
        "ck_inhouse_lobbies_selection_mode_allowed",
        "inhouse_lobbies",
        "selection_mode IN ('direct', 'veto', 'vote')",
    )
    op.create_check_constraint(
        "ck_inhouse_lobbies_selection_status_allowed",
        "inhouse_lobbies",
        "selection_status IN ('in_progress', 'complete')",
    )

    op.create_table(
        "inhouse_lobby_map_votes",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("lobby_id", sa.Integer(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("map", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["lobby_id"], ["inhouse_lobbies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["player_steam_id"], ["players.steam_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "lobby_id",
            "step",
            "player_steam_id",
            name="uq_inhouse_lobby_map_votes_lobby_step_player",
        ),
    )
    op.create_index(
        "ix_inhouse_lobby_map_votes_lobby_step",
        "inhouse_lobby_map_votes",
        ["lobby_id", "step"],
    )


def downgrade() -> None:
    op.drop_index("ix_inhouse_lobby_map_votes_lobby_step", table_name="inhouse_lobby_map_votes")
    op.drop_table("inhouse_lobby_map_votes")
    op.drop_constraint(
        "ck_inhouse_lobbies_selection_status_allowed",
        "inhouse_lobbies",
        type_="check",
    )
    op.drop_constraint(
        "ck_inhouse_lobbies_selection_mode_allowed",
        "inhouse_lobbies",
        type_="check",
    )
    # Re-impose NOT NULL on map. Fails if any in-progress veto/vote row
    # left it NULL — finalise or delete those rows before downgrading.
    op.alter_column("inhouse_lobbies", "map", existing_type=sa.String(length=32), nullable=False)
    op.drop_column("inhouse_lobbies", "veto_first_ban_team")
    op.drop_column("inhouse_lobbies", "veto_banned_maps")
    op.drop_column("inhouse_lobbies", "selection_status")
    op.drop_column("inhouse_lobbies", "selection_mode")
