"""Per-match per-player computed stats.

This table holds the full 🟢 + 🟡 catalog. One row per (match, player). All
fields nullable to make incremental parser improvements safe — older matches
with missing metrics return NULL rather than zero, which the API can render as
"—" instead of pretending the metric was 0.
"""

from __future__ import annotations

from sqlalchemy import BigInteger, Float, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class MatchPlayerStats(Base):
    __tablename__ = "match_player_stats"

    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), primary_key=True
    )
    steam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("players.steam_id", ondelete="CASCADE"), primary_key=True
    )

    # Counting stats
    kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assists: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    adr: Mapped[float | None] = mapped_column(Float, nullable=True)
    headshot_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    kast_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    rating_hltv: Mapped[float | None] = mapped_column(Float, nullable=True)
    damage_dealt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    damage_taken: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mvp_rounds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Multi-kills
    multi_2k: Mapped[int | None] = mapped_column(Integer, nullable=True)
    multi_3k: Mapped[int | None] = mapped_column(Integer, nullable=True)
    multi_4k: Mapped[int | None] = mapped_column(Integer, nullable=True)
    multi_5k: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Specialty kills
    wallbang_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    no_scope_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    knife_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    got_knifed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    smoke_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Openings & trades
    opening_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opening_deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opening_duel_attempts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opening_duel_wins: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trade_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trade_deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trade_percent: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Clutches (attempted / won)
    clutch_1v1_att: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clutch_1v1_won: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clutch_1v2_att: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clutch_1v2_won: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clutch_1v3_att: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clutch_1v3_won: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clutch_1v4_att: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clutch_1v4_won: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clutch_1v5_att: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clutch_1v5_won: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Utility usage
    flashes_thrown: Mapped[int | None] = mapped_column(Integer, nullable=True)
    flash_assist_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    flash_duration_delivered_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    teammate_flash_duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    enemies_flashed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    teammates_flashed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    self_flashes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    smokes_thrown: Mapped[int | None] = mapped_column(Integer, nullable=True)
    smoke_effectiveness_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    molotovs_thrown: Mapped[int | None] = mapped_column(Integer, nullable=True)
    molotov_damage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    he_thrown: Mapped[int | None] = mapped_column(Integer, nullable=True)
    he_damage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    util_damage_total: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Economy
    equipment_value_spent: Mapped[int | None] = mapped_column(Integer, nullable=True)
    equipment_value_saved: Mapped[int | None] = mapped_column(Integer, nullable=True)
    money_received: Mapped[int | None] = mapped_column(Integer, nullable=True)
    money_dropped: Mapped[int | None] = mapped_column(Integer, nullable=True)
    saves: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # v2 badge signals
    seconds_alive: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    weapons_dropped_to_teammates: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    defuse_kits_purchased: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    # Per-side counters. NULL on rows parsed before this column set existed;
    # the profile API renders "—" rather than 0 for nulls so we can tell
    # "no data" apart from "actually zero." Side is attributed per round
    # accounting for the halftime flip (rounds 1–12 use side_start, 13+ flip).
    t_rounds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ct_rounds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    t_round_wins: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ct_round_wins: Mapped[int | None] = mapped_column(Integer, nullable=True)
    t_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ct_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    t_deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ct_deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    t_damage_dealt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ct_damage_dealt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    t_opening_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ct_opening_kills: Mapped[int | None] = mapped_column(Integer, nullable=True)
    t_opening_deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ct_opening_deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Per-buy-state K/D (kills, deaths) — one pair per state
    kd_pistol_k: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_pistol_d: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_eco_k: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_eco_d: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_anti_eco_k: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_anti_eco_d: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_force_k: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_force_d: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_full_k: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kd_full_d: Mapped[int | None] = mapped_column(Integer, nullable=True)
