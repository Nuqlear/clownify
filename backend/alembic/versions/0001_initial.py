"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-05-19

Creates every table defined for the bootstrap-clownify change in a single
migration. Subsequent changes will add migrations incrementally.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0001"
down_revision: str | None = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "players",
        sa.Column("steam_id", sa.BigInteger(), primary_key=True),
        sa.Column("display_name", sa.String(64), nullable=True),
        sa.Column("avatar_url", sa.String(512), nullable=True),
        sa.Column("vac_status", sa.String(32), nullable=True),
        sa.Column("last_summary_refresh", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_friend", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("alias", sa.String(64), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "player_credentials",
        sa.Column(
            "steam_id",
            sa.BigInteger(),
            sa.ForeignKey("players.steam_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("auth_code_encrypted", sa.String(512), nullable=True),
        sa.Column("latest_share_code_encrypted", sa.String(512), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("onboarded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("codes_updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "matches",
        sa.Column("steam_match_id", sa.BigInteger(), primary_key=True),
        sa.Column("map", sa.String(32), nullable=False),
        sa.Column("played_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("final_score_t", sa.Integer(), nullable=True),
        sa.Column("final_score_ct", sa.Integer(), nullable=True),
        sa.Column("demo_path", sa.String(512), nullable=True),
        sa.Column("demo_path_compressed", sa.String(512), nullable=True),
        sa.Column("download_status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("analysis_status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("download_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.String(1024), nullable=True),
        sa.Column("downloaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("analysis_completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_matches_played_at", "matches", ["played_at"])

    op.create_table(
        "match_players",
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "steam_id",
            sa.BigInteger(),
            sa.ForeignKey("players.steam_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("side_start", sa.String(4), nullable=True),
        sa.Column("team_score", sa.Integer(), nullable=True),
        sa.Column("premier_rank_before", sa.Integer(), nullable=True),
        sa.Column("premier_rank_after", sa.Integer(), nullable=True),
    )
    op.create_index("ix_match_players_steam", "match_players", ["steam_id"])

    op.create_table(
        "rounds",
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("round_number", sa.Integer(), primary_key=True),
        sa.Column("outcome", sa.String(16), nullable=True),
        sa.Column("win_type", sa.String(16), nullable=True),
        sa.Column("winner_side", sa.String(4), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("opening_kill_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("round_winning_kill_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("mvp_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("bomb_plant_tick", sa.Integer(), nullable=True),
        sa.Column("bomb_plant_position", JSONB(), nullable=True),
        sa.Column("defuse_tick", sa.Integer(), nullable=True),
        sa.Column("defuse_time_remaining_seconds", sa.Float(), nullable=True),
        sa.Column("damage_t", sa.Integer(), nullable=True),
        sa.Column("damage_ct", sa.Integer(), nullable=True),
        sa.Column("equipment_value_t", sa.Integer(), nullable=True),
        sa.Column("equipment_value_ct", sa.Integer(), nullable=True),
        sa.Column("util_used_t", sa.Integer(), nullable=True),
        sa.Column("util_used_ct", sa.Integer(), nullable=True),
    )

    # Event tables
    op.create_table(
        "kills",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("tick", sa.Integer(), nullable=False),
        sa.Column("killer_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("victim_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("assister_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("flash_assister_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("weapon", sa.String(32), nullable=True),
        sa.Column("headshot", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("wallbang", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("through_smoke", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("no_scope", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("distance", sa.Float(), nullable=True),
        sa.Column("killer_position", JSONB(), nullable=True),
        sa.Column("victim_position", JSONB(), nullable=True),
    )
    op.create_index("ix_kills_match_round", "kills", ["match_id", "round_number"])

    op.create_table(
        "damages",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("tick", sa.Integer(), nullable=False),
        sa.Column("attacker_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("victim_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("weapon", sa.String(32), nullable=True),
        sa.Column("damage", sa.Integer(), nullable=False),
        sa.Column("armor_damage", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hitgroup", sa.String(16), nullable=True),
    )
    op.create_index("ix_damages_match_round", "damages", ["match_id", "round_number"])

    op.create_table(
        "grenades",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("tick_throw", sa.Integer(), nullable=False),
        sa.Column("thrower_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("grenade_type", sa.String(16), nullable=False),
        sa.Column("throw_position", JSONB(), nullable=True),
        sa.Column("throw_velocity", JSONB(), nullable=True),
        sa.Column("trajectory", JSONB(), nullable=True),
        sa.Column("land_position", JSONB(), nullable=True),
    )
    op.create_index("ix_grenades_match_round", "grenades", ["match_id", "round_number"])

    op.create_table(
        "smokes",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column(
            "grenade_id",
            sa.BigInteger(),
            sa.ForeignKey("grenades.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("thrower_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("tick_deployed", sa.Integer(), nullable=True),
        sa.Column("tick_expired", sa.Integer(), nullable=True),
        sa.Column("center", JSONB(), nullable=True),
    )
    op.create_index("ix_smokes_match_round", "smokes", ["match_id", "round_number"])

    op.create_table(
        "infernos",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column(
            "grenade_id",
            sa.BigInteger(),
            sa.ForeignKey("grenades.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("thrower_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("tick_started", sa.Integer(), nullable=True),
        sa.Column("tick_ended", sa.Integer(), nullable=True),
        sa.Column("area", JSONB(), nullable=True),
    )
    op.create_index("ix_infernos_match_round", "infernos", ["match_id", "round_number"])

    op.create_table(
        "flashes",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column(
            "grenade_id",
            sa.BigInteger(),
            sa.ForeignKey("grenades.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("thrower_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("tick_detonated", sa.Integer(), nullable=True),
        sa.Column("affected_players", JSONB(), nullable=True),
    )
    op.create_index("ix_flashes_match_round", "flashes", ["match_id", "round_number"])

    op.create_table(
        "shots",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("tick", sa.Integer(), nullable=False),
        sa.Column("shooter_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("weapon", sa.String(32), nullable=True),
        sa.Column("origin", JSONB(), nullable=True),
        sa.Column("direction", JSONB(), nullable=True),
    )
    op.create_index("ix_shots_match_round", "shots", ["match_id", "round_number"])

    op.create_table(
        "footsteps",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("tick", sa.Integer(), nullable=False),
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("position", JSONB(), nullable=True),
    )
    op.create_index("ix_footsteps_match_round", "footsteps", ["match_id", "round_number"])

    op.create_table(
        "tick_snapshots",
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("tick", sa.Integer(), primary_key=True),
        sa.Column("steam_id", sa.BigInteger(), primary_key=True),
        sa.Column("x", sa.Float(), nullable=False),
        sa.Column("y", sa.Float(), nullable=False),
        sa.Column("z", sa.Float(), nullable=False),
        sa.Column("yaw", sa.Float(), nullable=False),
        sa.Column("pitch", sa.Float(), nullable=False),
    )
    op.create_index("ix_tick_snapshots_match_tick", "tick_snapshots", ["match_id", "tick"])
    op.create_index("ix_tick_snapshots_match_steam", "tick_snapshots", ["match_id", "steam_id"])

    op.create_table(
        "match_player_stats",
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "steam_id",
            sa.BigInteger(),
            sa.ForeignKey("players.steam_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        # Counting
        sa.Column("kills", sa.Integer(), nullable=True),
        sa.Column("deaths", sa.Integer(), nullable=True),
        sa.Column("assists", sa.Integer(), nullable=True),
        sa.Column("kd_ratio", sa.Float(), nullable=True),
        sa.Column("adr", sa.Float(), nullable=True),
        sa.Column("headshot_percent", sa.Float(), nullable=True),
        sa.Column("kast_percent", sa.Float(), nullable=True),
        sa.Column("rating_hltv", sa.Float(), nullable=True),
        sa.Column("damage_dealt", sa.Integer(), nullable=True),
        sa.Column("damage_taken", sa.Integer(), nullable=True),
        sa.Column("mvp_rounds", sa.Integer(), nullable=True),
        # Multi-kills
        sa.Column("multi_2k", sa.Integer(), nullable=True),
        sa.Column("multi_3k", sa.Integer(), nullable=True),
        sa.Column("multi_4k", sa.Integer(), nullable=True),
        sa.Column("multi_5k", sa.Integer(), nullable=True),
        # Specialty kills
        sa.Column("wallbang_kills", sa.Integer(), nullable=True),
        sa.Column("no_scope_kills", sa.Integer(), nullable=True),
        sa.Column("knife_kills", sa.Integer(), nullable=True),
        sa.Column("smoke_kills", sa.Integer(), nullable=True),
        # Openings & trades
        sa.Column("opening_kills", sa.Integer(), nullable=True),
        sa.Column("opening_deaths", sa.Integer(), nullable=True),
        sa.Column("opening_duel_attempts", sa.Integer(), nullable=True),
        sa.Column("opening_duel_wins", sa.Integer(), nullable=True),
        sa.Column("trade_kills", sa.Integer(), nullable=True),
        sa.Column("trade_deaths", sa.Integer(), nullable=True),
        sa.Column("trade_percent", sa.Float(), nullable=True),
        # Clutches
        sa.Column("clutch_1v1_att", sa.Integer(), nullable=True),
        sa.Column("clutch_1v1_won", sa.Integer(), nullable=True),
        sa.Column("clutch_1v2_att", sa.Integer(), nullable=True),
        sa.Column("clutch_1v2_won", sa.Integer(), nullable=True),
        sa.Column("clutch_1v3_att", sa.Integer(), nullable=True),
        sa.Column("clutch_1v3_won", sa.Integer(), nullable=True),
        sa.Column("clutch_1v4_att", sa.Integer(), nullable=True),
        sa.Column("clutch_1v4_won", sa.Integer(), nullable=True),
        sa.Column("clutch_1v5_att", sa.Integer(), nullable=True),
        sa.Column("clutch_1v5_won", sa.Integer(), nullable=True),
        # Utility
        sa.Column("flashes_thrown", sa.Integer(), nullable=True),
        sa.Column("flash_assist_count", sa.Integer(), nullable=True),
        sa.Column("flash_duration_delivered_sec", sa.Float(), nullable=True),
        sa.Column("enemies_flashed", sa.Integer(), nullable=True),
        sa.Column("teammates_flashed", sa.Integer(), nullable=True),
        sa.Column("self_flashes", sa.Integer(), nullable=True),
        sa.Column("smokes_thrown", sa.Integer(), nullable=True),
        sa.Column("smoke_effectiveness_percent", sa.Float(), nullable=True),
        sa.Column("molotovs_thrown", sa.Integer(), nullable=True),
        sa.Column("molotov_damage", sa.Integer(), nullable=True),
        sa.Column("he_thrown", sa.Integer(), nullable=True),
        sa.Column("he_damage", sa.Integer(), nullable=True),
        sa.Column("util_damage_total", sa.Integer(), nullable=True),
        # Economy
        sa.Column("equipment_value_spent", sa.Integer(), nullable=True),
        sa.Column("equipment_value_saved", sa.Integer(), nullable=True),
        sa.Column("money_received", sa.Integer(), nullable=True),
        sa.Column("money_dropped", sa.Integer(), nullable=True),
        sa.Column("saves", sa.Integer(), nullable=True),
        # Per-buy-state K/D
        sa.Column("kd_pistol_k", sa.Integer(), nullable=True),
        sa.Column("kd_pistol_d", sa.Integer(), nullable=True),
        sa.Column("kd_eco_k", sa.Integer(), nullable=True),
        sa.Column("kd_eco_d", sa.Integer(), nullable=True),
        sa.Column("kd_anti_eco_k", sa.Integer(), nullable=True),
        sa.Column("kd_anti_eco_d", sa.Integer(), nullable=True),
        sa.Column("kd_force_k", sa.Integer(), nullable=True),
        sa.Column("kd_force_d", sa.Integer(), nullable=True),
        sa.Column("kd_full_k", sa.Integer(), nullable=True),
        sa.Column("kd_full_d", sa.Integer(), nullable=True),
    )

    op.create_table(
        "highlight_candidates",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "match_id",
            sa.BigInteger(),
            sa.ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("tick_start", sa.Integer(), nullable=False),
        sa.Column("tick_end", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(256), nullable=True),
        sa.Column("significance_score", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_highlights_match", "highlight_candidates", ["match_id"])
    op.create_index(
        "ix_highlights_match_score", "highlight_candidates", ["match_id", "significance_score"]
    )
    op.create_index("ix_highlights_player", "highlight_candidates", ["player_steam_id"])

    op.create_table(
        "sessions",
        sa.Column("session_id", sa.String(64), primary_key=True),
        sa.Column(
            "steam_id",
            sa.BigInteger(),
            sa.ForeignKey("players.steam_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_agent", sa.String(512), nullable=True),
    )
    op.create_index("ix_sessions_steam", "sessions", ["steam_id"])

    op.create_table(
        "config",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.String(512), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "poll_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "steam_id",
            sa.BigInteger(),
            sa.ForeignKey("players.steam_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tick_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_message", sa.String(1024), nullable=True),
        sa.Column("new_matches_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_poll_log_steam_tick", "poll_log", ["steam_id", "tick_at"])


def downgrade() -> None:
    op.drop_table("poll_log")
    op.drop_table("config")
    op.drop_table("sessions")
    op.drop_table("highlight_candidates")
    op.drop_table("match_player_stats")
    op.drop_table("tick_snapshots")
    op.drop_table("footsteps")
    op.drop_table("shots")
    op.drop_table("flashes")
    op.drop_table("infernos")
    op.drop_table("smokes")
    op.drop_table("grenades")
    op.drop_table("damages")
    op.drop_table("kills")
    op.drop_table("rounds")
    op.drop_table("match_players")
    op.drop_table("matches")
    op.drop_table("player_credentials")
    op.drop_table("players")
