"""Match-detail response shapes.

Match detail is one fat response: header + all 10 players' stats + all rounds
+ all kills + all grenades + all highlights. We deliberately exclude damages,
shots, and footsteps from the default payload — those are bulky (1k–10k rows)
and no front-end tab needs them. Re-parse or a separate endpoint can surface
them later.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class MatchPlayerStatsRead(BaseModel):
    """One player's full stat row for one match (the 🟢 + 🟡 catalog)."""

    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None
    is_friend: bool
    side_start: str | None
    team_score: int | None
    premier_rank_before: int | None
    premier_rank_after: int | None

    # Counting
    kills: int | None
    deaths: int | None
    assists: int | None
    kd_ratio: float | None
    adr: float | None
    headshot_percent: float | None
    kast_percent: float | None
    rating_hltv: float | None
    damage_dealt: int | None
    damage_taken: int | None
    mvp_rounds: int | None

    # Multi-kills
    multi_2k: int | None
    multi_3k: int | None
    multi_4k: int | None
    multi_5k: int | None

    # Specialty
    wallbang_kills: int | None
    no_scope_kills: int | None
    knife_kills: int | None
    smoke_kills: int | None

    # Openings & trades
    opening_kills: int | None
    opening_deaths: int | None
    opening_duel_attempts: int | None
    opening_duel_wins: int | None
    trade_kills: int | None
    trade_deaths: int | None
    trade_percent: float | None

    # Clutches (attempted / won)
    clutch_1v1_att: int | None
    clutch_1v1_won: int | None
    clutch_1v2_att: int | None
    clutch_1v2_won: int | None
    clutch_1v3_att: int | None
    clutch_1v3_won: int | None
    clutch_1v4_att: int | None
    clutch_1v4_won: int | None
    clutch_1v5_att: int | None
    clutch_1v5_won: int | None

    # Utility
    flashes_thrown: int | None
    flash_assist_count: int | None
    flash_duration_delivered_sec: float | None
    enemies_flashed: int | None
    teammates_flashed: int | None
    self_flashes: int | None
    smokes_thrown: int | None
    smoke_effectiveness_percent: float | None
    molotovs_thrown: int | None
    molotov_damage: int | None
    he_thrown: int | None
    he_damage: int | None
    util_damage_total: int | None

    # Economy
    equipment_value_spent: int | None
    equipment_value_saved: int | None
    money_received: int | None
    money_dropped: int | None
    saves: int | None

    kd_pistol_k: int | None
    kd_pistol_d: int | None
    kd_eco_k: int | None
    kd_eco_d: int | None
    kd_anti_eco_k: int | None
    kd_anti_eco_d: int | None
    kd_force_k: int | None
    kd_force_d: int | None
    kd_full_k: int | None
    kd_full_d: int | None


class RoundRead(BaseModel):
    round_number: int
    outcome: str | None
    win_type: str | None
    winner_side: str | None
    duration_seconds: float | None
    opening_kill_steam_id: str | None
    round_winning_kill_steam_id: str | None
    mvp_steam_id: str | None
    bomb_plant_tick: int | None
    bomb_plant_position: dict[str, Any] | None
    defuse_tick: int | None
    defuse_time_remaining_seconds: float | None
    damage_t: int | None
    damage_ct: int | None
    equipment_value_t: int | None
    equipment_value_ct: int | None
    util_used_t: int | None
    util_used_ct: int | None


class KillRead(BaseModel):
    id: int
    round_number: int
    tick: int
    killer_steam_id: str | None
    victim_steam_id: str
    assister_steam_id: str | None
    flash_assister_steam_id: str | None
    weapon: str | None
    headshot: bool
    wallbang: bool
    through_smoke: bool
    no_scope: bool
    distance: float | None
    killer_position: dict[str, Any] | None
    victim_position: dict[str, Any] | None


class GrenadeRead(BaseModel):
    id: int
    round_number: int
    tick_throw: int
    thrower_steam_id: str
    grenade_type: str
    throw_position: dict[str, Any] | None
    throw_velocity: dict[str, Any] | None
    trajectory: list[dict[str, Any]] | None
    land_position: dict[str, Any] | None


class HighlightRead(BaseModel):
    id: int
    round_number: int
    type: str
    player_steam_id: str
    tick_start: int
    tick_end: int
    description: str | None
    significance_score: int
    steam_deep_link: str | None


class MatchDetail(BaseModel):
    """Full match payload."""

    match_id: str
    map: str
    played_at: datetime
    duration_seconds: int | None
    final_score_t: int | None
    final_score_ct: int | None
    download_status: str
    analysis_status: str

    players: list[MatchPlayerStatsRead]
    rounds: list[RoundRead]
    kills: list[KillRead]
    grenades: list[GrenadeRead]
    highlights: list[HighlightRead]


class TickPlayerSnapshot(BaseModel):
    steam_id: str
    x: float
    y: float
    z: float
    yaw: float
    pitch: float


class TickSnapshotRead(BaseModel):
    match_id: str
    tick: int
    requested_tick: int  # original ?tick=… for clients that need it
    players: list[TickPlayerSnapshot]


__all__ = [
    "MatchPlayerStatsRead",
    "RoundRead",
    "KillRead",
    "GrenadeRead",
    "HighlightRead",
    "MatchDetail",
    "TickPlayerSnapshot",
    "TickSnapshotRead",
]
