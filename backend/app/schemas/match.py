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

from app.schemas.match_vote import MatchAwards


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
    # Inhouse rating snapshot — null for non-inhouse matches and for any
    # inhouse match whose rating_service step hasn't written history.
    inhouse_rating_before: int | None = None
    inhouse_rating_after: int | None = None
    inhouse_rating_delta: int | None = None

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
    # Tick bounds of the round — drive the full-round 2D replay window on
    # the Rounds tab. Null on pre-reparse matches that never stored them.
    start_tick: int | None
    end_tick: int | None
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
    # Total damage the killer dealt to the victim in this round (across all
    # damage events leading up to and including the death blow). Set by
    # match_detail enrichment; missing if no damages were recorded.
    damage_dealt: int | None = None


class RoundDamageRow(BaseModel):
    """Per-(round, player) damage rollup — supplies the Rounds detail panel.

    `damage` includes ALL damage the player dealt that round, regardless of
    whether it led to kills. Useful for "soft" round contributions
    (clutch-side opening damage, util damage that softened up rotates, etc.).
    """

    round_number: int
    steam_id: str
    damage: int
    kills: int


class DuelRow(BaseModel):
    """Per-(attacker, victim) summary across the whole match — drives the
    head-to-head tab. Includes kills + total damage + per-weapon kill counts
    (keyed by raw awpy weapon slug, frontend categorises for display),
    plus a small util breakdown: HE / molotov damage and flash effect
    delivered to this specific victim.
    """

    attacker_steam_id: str
    victim_steam_id: str
    kills: int
    damage: int
    weapon_kills: dict[str, int]
    he_damage: int
    molotov_damage: int
    flashes_landed: int  # # of flashbang detonations that blinded this victim
    blind_seconds: float  # total blind time delivered to this victim


class GrenadeFlashedPlayer(BaseModel):
    steam_id: str
    blind_duration_seconds: float
    relation: str  # "enemy" | "team" | "self"


class GrenadeDamageRecipient(BaseModel):
    steam_id: str
    damage: int


class GrenadeRead(BaseModel):
    id: int
    round_number: int
    tick_throw: int
    tick_detonate: int | None
    thrower_steam_id: str
    grenade_type: str
    throw_position: dict[str, Any] | None
    throw_velocity: dict[str, Any] | None
    trajectory: list[dict[str, Any]] | None
    land_position: dict[str, Any] | None

    # Aggregated effect on the round. Computed in match_detail.get_grenades —
    # attributed by attacker + round + tick window. None means "no effect data
    # available" rather than zero. Self-flashes are tracked separately so
    # flashing yourself doesn't inflate `enemies_flashed`.
    damage_dealt: int | None = None
    enemies_flashed: int | None = None
    teammates_flashed: int | None = None
    self_flashed: int | None = None
    flash_duration_total: float | None = None

    # Per-victim breakdown so the UI can name who was hit. `flashed_players`
    # populated for flashbangs, `damage_recipients` for HE/molotov/incendiary.
    flashed_players: list[GrenadeFlashedPlayer] | None = None
    damage_recipients: list[GrenadeDamageRecipient] | None = None


class HighlightRead(BaseModel):
    id: int
    round_number: int
    type: str
    player_steam_id: str
    tick_start: int
    tick_end: int
    description: str | None
    polarity: str  # "positive" | "lowlight" | "neutral"
    base_score: int
    context_multiplier: float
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

    # `match_type` is the raw column value: "premier" / "competitive" /
    # "wingman" / "inhouse" / null. `source` is a coarser bucket used by
    # the frontend match-header dispatch: "premier" for everything
    # Valve-ingested (premier/competitive/wingman) vs "inhouse" for
    # matchzy-originated demos. `inhouse_lobby_id` and `season_id` are
    # set only for source="inhouse" matches.
    match_type: str | None = None
    source: str | None = None
    inhouse_lobby_id: int | None = None
    season_id: int | None = None

    # Derived clown / mvp winners from participant voting. Null for non-inhouse
    # matches; either field inside is null until a category clears the vote
    # floor. Recomputed on every fetch from the live votes.
    awards: MatchAwards | None = None

    players: list[MatchPlayerStatsRead]
    rounds: list[RoundRead]
    kills: list[KillRead]
    grenades: list[GrenadeRead]
    highlights: list[HighlightRead]
    # Per-(round, player) damage rollup. Empty if the parser ran before this
    # field was added (older matches).
    round_damages: list[RoundDamageRow] = []
    # Per-(attacker, victim) duel rollup for the head-to-head tab. Skipped
    # if either player_steam_id is null (world / suicide kills).
    duels: list[DuelRow] = []


class TickPlayerSnapshot(BaseModel):
    steam_id: str
    x: float
    y: float
    z: float
    yaw: float
    pitch: float
    # Populated by the parser starting from ``replay_metadata`` migration.
    # ``None`` for snapshot rows written before then so the replay can
    # fall back to kills-based dead-state inference.
    is_alive: bool | None = None


class TickSnapshotRead(BaseModel):
    match_id: str
    tick: int
    requested_tick: int  # original ?tick=… for clients that need it
    players: list[TickPlayerSnapshot]


class TickFrame(BaseModel):
    """One stored tick of all player positions."""

    tick: int
    players: list[TickPlayerSnapshot]


class TickRangeKill(BaseModel):
    """A kill in the replay context. ``in_window`` distinguishes kills the
    replay should render markers for (inside the window) from kills used
    only to hide players who died earlier in the round (outside the
    window, but in a round that intersects it)."""

    tick: int
    killer_steam_id: str | None
    victim_steam_id: str
    weapon: str | None
    headshot: bool
    killer_position: dict[str, float] | None  # {"x","y","z"}
    victim_position: dict[str, float] | None
    in_window: bool = True


class TickRangeGrenade(BaseModel):
    """A grenade throw landing inside the replay window.

    ``trajectory`` is downsampled to ~30 points (each ``{x, y, tick}``) so
    the replay can render the throw arc without shipping the raw 1.5k-point
    awpy trace per smoke/molotov.
    """

    tick_throw: int
    thrower_steam_id: str
    grenade_type: str  # smoke | hegrenade | flashbang | molotov | incendiary | decoy
    throw_position: dict[str, float] | None
    land_position: dict[str, float] | None
    trajectory: list[dict[str, float]] = []


class TickRangeSmoke(BaseModel):
    """Smoke cloud that is, was, or will be active during the window."""

    tick_deployed: int
    tick_expired: int | None
    thrower_steam_id: str | None
    center: dict[str, float] | None


class TickRangeInferno(BaseModel):
    """Molotov / incendiary burn zone active during the window. ``area`` is
    the polygon awpy emits for the fire footprint — list of ``{x, y}``."""

    tick_started: int
    tick_ended: int | None
    thrower_steam_id: str | None
    area: list[dict[str, float]] = []


class TickRangeDamageEvent(BaseModel):
    """Grenade-damage events in the window (HE / molotov / inferno hits)."""

    tick: int
    attacker_steam_id: str | None
    victim_steam_id: str
    weapon: str | None  # hegrenade | molotov | inferno | flashbang (rare)
    damage: int


class TickRangeFlashEvent(BaseModel):
    """Flash detonation in the window with its affected-players payload."""

    tick: int
    thrower_steam_id: str | None
    # Each entry: {"steam_id": "...", "is_teammate": bool, "duration": float}
    affected: list[dict[str, str | float | bool]] = []


class TickRangeBombEvent(BaseModel):
    """Bomb plant / defuse inside the replay window."""

    kind: str  # "plant" | "defuse"
    tick: int
    steam_id: str | None
    position: dict[str, float] | None


class TickRangeRoundInfo(BaseModel):
    """Per-round timing + score context for the replay HUD.

    One entry per round the window touches. Scores are team-identity
    (the squad that started on T vs on CT) so the radar chip lines up
    with the orange/blue side colouring on the canvas.
    """

    round_number: int
    start_tick: int | None
    end_tick: int | None
    bomb_plant_tick: int | None
    defuse_tick: int | None
    winner_side: str | None  # "T" | "CT"
    team_t_score_before: int
    team_ct_score_before: int


class TickRangeRead(BaseModel):
    """Range of tick snapshots — used by the 2D replay for a highlight window.

    The server may downsample frames if the requested span would exceed the
    frame budget. ``stride`` reports the tick stride actually returned (8
    for no downsampling at 8 Hz storage). ``kills`` includes both in-window
    kills (rendered as markers) and out-of-window same-round kills (used
    to hide already-dead players).
    """

    match_id: str
    start_tick: int
    end_tick: int
    stride: int = 8
    frames: list[TickFrame]
    kills: list[TickRangeKill] = []
    grenades: list[TickRangeGrenade] = []
    smokes: list[TickRangeSmoke] = []
    infernos: list[TickRangeInferno] = []
    damages: list[TickRangeDamageEvent] = []
    flashes: list[TickRangeFlashEvent] = []
    bomb_events: list[TickRangeBombEvent] = []
    rounds: list[TickRangeRoundInfo] = []


__all__ = [
    "MatchPlayerStatsRead",
    "RoundRead",
    "RoundDamageRow",
    "DuelRow",
    "KillRead",
    "GrenadeRead",
    "HighlightRead",
    "MatchDetail",
    "TickPlayerSnapshot",
    "TickSnapshotRead",
    "TickFrame",
    "TickRangeKill",
    "TickRangeGrenade",
    "TickRangeSmoke",
    "TickRangeInferno",
    "TickRangeDamageEvent",
    "TickRangeFlashEvent",
    "TickRangeBombEvent",
    "TickRangeRoundInfo",
    "TickRangeRead",
]
