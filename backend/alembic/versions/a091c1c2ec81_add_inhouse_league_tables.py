"""add_inhouse_league_tables

Adds four tables backing the inhouse league:

* ``inhouse_seasons`` — single-active-row semantics via partial unique index.
* ``inhouse_lobbies`` — pre-match draft + lifecycle row; one-in-flight via
  partial unique index on ``status IN ('pending','live')``.
* ``player_inhouse_rating`` — composite PK ``(season_id, player_steam_id)``.
* ``inhouse_rating_history`` — per-match per-player delta, UNIQUE on
  ``(match_id, player_steam_id)`` for idempotent rating writes.

``matches.match_type`` is a freeform VARCHAR(16) column (not a Postgres
enum type), so no DDL change is needed to add ``inhouse`` as a valid
value — the inhouse pipeline simply writes the string. The existing
parser path is unchanged for Valve-ingested demos.

Revision ID: a091c1c2ec81
Revises: 4588b50148ed
Create Date: 2026-05-22 18:00:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "a091c1c2ec81"
down_revision: Union[str, None] = "4588b50148ed"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "inhouse_seasons",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_steam_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["created_by_steam_id"], ["players.steam_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    # At most one open season at a time.
    op.create_index(
        "inhouse_one_active_season",
        "inhouse_seasons",
        [sa.text("(true)")],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )

    op.create_table(
        "inhouse_lobbies",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("season_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("map", sa.String(length=32), nullable=False),
        sa.Column("team_a_player_ids", postgresql.ARRAY(sa.BigInteger()), nullable=False),
        sa.Column("team_b_player_ids", postgresql.ARRAY(sa.BigInteger()), nullable=False),
        sa.Column("created_by_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("series_end_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("demo_uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("match_id", sa.BigInteger(), nullable=True),
        sa.Column("matchzy_matchid", sa.String(length=64), nullable=False),
        sa.Column("server_password", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["season_id"], ["inhouse_seasons.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_steam_id"], ["players.steam_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["match_id"], ["matches.steam_match_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("matchzy_matchid", name="uq_inhouse_lobbies_matchzy_matchid"),
    )
    op.create_check_constraint(
        "ck_inhouse_lobbies_status_allowed",
        "inhouse_lobbies",
        "status IN ('pending', 'live', 'complete', 'cancelled')",
    )
    # Single-concurrency invariant: at most one inhouse lobby in flight.
    op.create_index(
        "inhouse_one_active_lobby",
        "inhouse_lobbies",
        [sa.text("(true)")],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'live')"),
    )
    op.create_index(
        "ix_inhouse_lobbies_season_id",
        "inhouse_lobbies",
        ["season_id"],
        unique=False,
    )
    op.create_index(
        "ix_inhouse_lobbies_match_id",
        "inhouse_lobbies",
        ["match_id"],
        unique=False,
    )

    op.create_table(
        "player_inhouse_rating",
        sa.Column("season_id", sa.Integer(), nullable=False),
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("games_played", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["season_id"], ["inhouse_seasons.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["player_steam_id"], ["players.steam_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("season_id", "player_steam_id"),
    )

    op.create_table(
        "inhouse_rating_history",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("season_id", sa.Integer(), nullable=False),
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("match_id", sa.BigInteger(), nullable=False),
        sa.Column("rating_before", sa.Integer(), nullable=False),
        sa.Column("rating_after", sa.Integer(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["season_id"], ["inhouse_seasons.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["player_steam_id"], ["players.steam_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["match_id"], ["matches.steam_match_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "match_id",
            "player_steam_id",
            name="uq_inhouse_rating_history_match_player",
        ),
    )
    op.create_index(
        "ix_inhouse_rating_history_player_season",
        "inhouse_rating_history",
        ["player_steam_id", "season_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_inhouse_rating_history_player_season",
        table_name="inhouse_rating_history",
    )
    op.drop_table("inhouse_rating_history")

    op.drop_table("player_inhouse_rating")

    op.drop_index("ix_inhouse_lobbies_match_id", table_name="inhouse_lobbies")
    op.drop_index("ix_inhouse_lobbies_season_id", table_name="inhouse_lobbies")
    op.drop_index(
        "inhouse_one_active_lobby",
        table_name="inhouse_lobbies",
        postgresql_where=sa.text("status IN ('pending', 'live')"),
    )
    op.drop_constraint(
        "ck_inhouse_lobbies_status_allowed",
        "inhouse_lobbies",
        type_="check",
    )
    op.drop_table("inhouse_lobbies")

    op.drop_index(
        "inhouse_one_active_season",
        table_name="inhouse_seasons",
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.drop_table("inhouse_seasons")
