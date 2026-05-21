"""Persist a parsed demo's events + stats + highlights to Postgres.

One ``persist_match`` call writes EVERYTHING for one match in a single
transaction. Idempotent: a re-parse deletes prior rows for that match
before inserting fresh ones.

Each event-table insert maps awpy's Polars column names → our DB column
names. The mappings are defensive (``row.get(...)`` with fallbacks) to
absorb awpy schema drift.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.highlights import HighlightCandidateDetected
from app.auth.steam_api import SteamAPIError, get_player_bans, get_player_summaries
from app.analysis.parser import ParsedDemo
from app.analysis.round_meta import RoundMeta
from app.analysis.stats import PlayerStats, adr
from app.models.event import Damage, Flash, Footstep, Grenade, Inferno, Kill, Shot, Smoke
from app.models.highlight import HighlightCandidate
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.round import Round
from app.models.stats import MatchPlayerStats
from app.models.tick import TickSnapshot

log = logging.getLogger(__name__)

# Downsample tick snapshots to 8 Hz at 64-tick (every 8th tick).
TICK_STRIDE = 8


async def persist_match(
    db: AsyncSession,
    *,
    match_id: int,
    parsed: ParsedDemo,
    rounds_meta: list[RoundMeta],
    counting_stats: dict[int, PlayerStats],
    num_rounds: int,
    highlights: list[HighlightCandidateDetected] | None = None,
    side_per_player: dict[int, str] | None = None,
) -> None:
    """Idempotently persist all parsed data for one match.

    Caller is responsible for marking ``analysis_status`` after this returns
    (so a crash inside this function leaves the row in the prior state with
    its FK relationships intact).
    """
    await _delete_prior(db, match_id)
    # Backfill columns the GC didn't give us at ingest time. The CS2 GC no
    # longer surfaces the map name in match-info responses (roundstatsall[0].
    # map is now null), nor halftime scores or the match duration; we derive
    # everything we need from the parsed rounds here.
    map_name = parsed.header.get("map_name") if parsed.header else None
    final_score_t = sum(1 for r in rounds_meta if r.winner_side == "T")
    final_score_ct = sum(1 for r in rounds_meta if r.winner_side == "CT")
    duration = sum((r.duration_seconds or 0) for r in rounds_meta) or None
    match_row = await db.get(Match, match_id)
    if match_row is not None:
        if isinstance(map_name, str) and map_name and (
            match_row.map == "unknown" or not match_row.map
        ):
            match_row.map = map_name[:32]
        match_row.final_score_t = final_score_t
        match_row.final_score_ct = final_score_ct
        if duration is not None:
            match_row.duration_seconds = int(duration)
    await _ensure_player_rows(db, list(counting_stats.keys()))
    await _insert_rounds(db, match_id, rounds_meta)
    await _insert_match_players(
        db, match_id, counting_stats, side_per_player or {}, rounds_meta,
    )
    await _insert_kills(db, match_id, parsed.kills)
    await _insert_damages(db, match_id, parsed.damages)
    await _insert_grenades(db, match_id, parsed.grenades)
    await _insert_smokes(db, match_id, parsed.smokes)
    await _insert_infernos(db, match_id, parsed.infernos)
    await _insert_flashes(db, match_id, parsed.flashes)
    await _insert_shots(db, match_id, parsed.shots)
    await _insert_footsteps(db, match_id, parsed.footsteps)
    await _insert_tick_snapshots(db, match_id, parsed.ticks)
    await _insert_player_stats(db, match_id, counting_stats, num_rounds)
    await _insert_highlights(db, match_id, highlights or [])
    await db.commit()


async def _insert_highlights(
    db: AsyncSession, match_id: int, highlights: list[HighlightCandidateDetected]
) -> None:
    if not highlights:
        return
    rows = [
        {
            "match_id": match_id,
            "round_number": h.round_number,
            "type": h.type,
            "player_steam_id": h.player_steam_id,
            "tick_start": h.tick_start,
            "tick_end": h.tick_end,
            "description": h.description,
            "polarity": h.polarity,
            "base_score": h.base_score,
            "context_multiplier": h.context_multiplier,
            "significance_score": round(h.base_score * h.context_multiplier),
        }
        for h in highlights
    ]
    await db.execute(insert(HighlightCandidate), rows)


async def _delete_prior(db: AsyncSession, match_id: int) -> None:
    """Drop every row that belongs to this match across all event/stats tables.

    Match-level FK ON DELETE CASCADE would also work, but doing it explicitly
    keeps the surface visible: it's clear from the code what re-parse touches.
    """
    for model in (
        HighlightCandidate,
        MatchPlayerStats,
        TickSnapshot,
        Footstep,
        Shot,
        Flash,
        Inferno,
        Smoke,
        Grenade,
        Damage,
        Kill,
        Round,
        MatchPlayer,
    ):
        await db.execute(delete(model).where(model.match_id == match_id))


async def _ensure_player_rows(db: AsyncSession, steam_ids: list[int]) -> None:
    """Insert player rows for newly-seen SteamIDs and backfill their profiles.

    The parser sees ~10 SteamIDs per match. Most will already be in the
    `players` table from a previous match; the rest are inserted with bare
    SteamID values via ON CONFLICT DO NOTHING, then we fetch their Steam
    Web API summary + ban data in one bulk call so the UI has display
    names and avatars even for non-friends who appear in a match.

    Steam API failures are swallowed — profile data will be refreshed the
    next time the row is touched.
    """
    if not steam_ids:
        return
    stmt = pg_insert(Player).values([{"steam_id": sid} for sid in steam_ids])
    stmt = stmt.on_conflict_do_nothing(index_elements=[Player.steam_id])
    await db.execute(stmt)
    await db.flush()

    # Find rows that still lack a cached profile and refresh them in one batch.
    stale_stmt = select(Player).where(
        Player.steam_id.in_(steam_ids),
        Player.last_summary_refresh.is_(None),
    )
    stale_rows = (await db.execute(stale_stmt)).scalars().all()
    if not stale_rows:
        return

    stale_ids = [int(r.steam_id) for r in stale_rows]
    try:
        summaries = await get_player_summaries(stale_ids)
        bans = await get_player_bans(stale_ids)
    except (SteamAPIError, httpx.HTTPError):
        return

    now = datetime.now(timezone.utc)
    for row in stale_rows:
        summary = summaries.get(int(row.steam_id))
        if summary is not None:
            row.display_name = summary.get("personaname")
            row.avatar_url = summary.get("avatarfull") or summary.get("avatarmedium")
        ban = bans.get(int(row.steam_id))
        if ban is not None:
            if ban.get("VACBanned"):
                row.vac_status = f"VAC ({ban.get('NumberOfVACBans', 1)})"
            elif ban.get("NumberOfGameBans"):
                row.vac_status = f"Game-banned ({ban['NumberOfGameBans']})"
            else:
                row.vac_status = "clean"
        row.last_summary_refresh = now


async def _insert_rounds(db: AsyncSession, match_id: int, rounds: list[RoundMeta]) -> None:
    if not rounds:
        return
    rows = [
        {
            "match_id": match_id,
            "round_number": r.round_number,
            "outcome": r.outcome,
            "win_type": r.win_type,
            "winner_side": r.winner_side,
            "duration_seconds": r.duration_seconds,
            "start_tick": r.start_tick,
            "end_tick": r.end_tick,
            "opening_kill_steam_id": r.opening_kill_steam_id,
            "round_winning_kill_steam_id": r.round_winning_kill_steam_id,
            "mvp_steam_id": r.mvp_steam_id,
            "bomb_plant_tick": r.bomb_plant_tick,
            "bomb_plant_position": r.bomb_plant_position,
            "bomb_plant_steam_id": r.bomb_plant_steam_id,
            "defuse_tick": r.defuse_tick,
            "defuse_time_remaining_seconds": r.defuse_time_remaining_seconds,
            "bomb_defuse_steam_id": r.bomb_defuse_steam_id,
            "damage_t": r.damage_t,
            "damage_ct": r.damage_ct,
            "equipment_value_t": r.equipment_value_t,
            "equipment_value_ct": r.equipment_value_ct,
            "util_used_t": r.util_used_t,
            "util_used_ct": r.util_used_ct,
            "t_score_before": r.t_score_before,
            "ct_score_before": r.ct_score_before,
        }
        for r in rounds
    ]
    await db.execute(insert(Round), rows)


async def _insert_match_players(
    db: AsyncSession,
    match_id: int,
    stats: dict[int, PlayerStats],
    side_per_player: dict[int, str],
    rounds: list[RoundMeta],
) -> None:
    """Populate the (match_id, steam_id) join rows so per-player UIs have hits.

    Also computes each player's team-identity score by walking the rounds
    list with the standard MR12 halftime + OT side-swap logic (matches the
    frontend `lib/teams.js::computeTeamScores`). Players that started on T
    get the same team_score; same for CT. Players with no recorded
    side_start get None (best effort).
    """
    if not stats:
        return
    team_t_score, team_ct_score = _compute_team_identity_scores(rounds)
    rows = [
        {
            "match_id": match_id,
            "steam_id": steam_id,
            "side_start": side_per_player.get(steam_id),
            "team_score": _team_score_for_side(
                side_per_player.get(steam_id), team_t_score, team_ct_score,
            ),
        }
        for steam_id in stats
    ]
    await db.execute(insert(MatchPlayer), rows)


def _compute_team_identity_scores(rounds: list[RoundMeta]) -> tuple[int, int]:
    """Walk rounds with MR12 halftime + OT swap logic; return (team_t, team_ct).

    CS2 Premier swaps sides after round 12, then every 3 OT rounds.
    The "team T" identity = the squad that started on T. After halftime
    they're on CT; a CT-side round win counts for team T.
    """
    team_t = 0
    team_ct = 0
    for r in rounds:
        if r.winner_side not in ("T", "CT"):
            continue
        flipped = _team_t_is_on_ct_at(r.round_number)
        team_t_won = r.winner_side == ("CT" if flipped else "T")
        if team_t_won:
            team_t += 1
        else:
            team_ct += 1
    return team_t, team_ct


def _team_t_is_on_ct_at(round_number: int) -> bool:
    """Side-swap predicate for MR12 + OT. R1-12 first half; R13-24 second
    half; OT halves are 3 rounds each starting at R25."""
    halftime_after = 12
    ot_half_length = 3
    if round_number <= halftime_after:
        return False
    if round_number <= halftime_after * 2:
        return True
    ot_round = round_number - halftime_after * 2  # 1, 2, 3, …
    ot_half = (ot_round + ot_half_length - 1) // ot_half_length  # ceil-div
    return ot_half % 2 == 0


def _team_score_for_side(
    side_start: str | None,
    team_t_score: int,
    team_ct_score: int,
) -> int | None:
    if side_start == "T":
        return team_t_score
    if side_start == "CT":
        return team_ct_score
    return None


async def _insert_kills(db: AsyncSession, match_id: int, df: Any) -> None:
    if df is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        rows.append(
            {
                "match_id": match_id,
                "round_number": _int(r.get("round_num")) or 0,
                "tick": _int(r.get("tick")) or 0,
                "killer_steam_id": _int(r.get("attacker_steamid")),
                "victim_steam_id": _int(r.get("victim_steamid")) or 0,
                "assister_steam_id": _int(r.get("assister_steamid")),
                "flash_assister_steam_id": _int(r.get("flash_assister_steamid")),
                "weapon": _str(r.get("weapon")),
                "headshot": bool(r.get("headshot")),
                "wallbang": bool(r.get("penetrated") or r.get("is_wallbang")),
                "through_smoke": bool(r.get("thrusmoke") or r.get("through_smoke")),
                "no_scope": bool(r.get("noscope") or r.get("is_no_scope")),
                "distance": _float(r.get("distance")),
                "killer_position": _xyz(r, prefix="attacker_"),
                "victim_position": _xyz(r, prefix="victim_"),
            }
        )
    if rows:
        await db.execute(insert(Kill), rows)


async def _insert_damages(db: AsyncSession, match_id: int, df: Any) -> None:
    if df is None:
        return
    # awpy exposes two damage columns:
    #   dmg_health      — raw weapon damage, NOT clamped to remaining HP. An
    #                     AWP headshot on a 100-HP target reports ~451 here.
    #   dmg_health_real — actual HP removed, clamped to remaining HP. Sums
    #                     across a round are bounded by 100 per (attacker,
    #                     victim), which is what the per-round damage rollup
    #                     and per-kill total expect.
    # Older awpy versions only had dmg_health, so we fall back to it.
    dmg_col = _pick(df, "dmg_health_real", "dmg_health", "damage", "hp_damage")
    armor_col = _pick(df, "dmg_armor", "armor_damage")
    if dmg_col is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        rows.append(
            {
                "match_id": match_id,
                "round_number": _int(r.get("round_num")) or 0,
                "tick": _int(r.get("tick")) or 0,
                "attacker_steam_id": _int(r.get("attacker_steamid")),
                "victim_steam_id": _int(r.get("victim_steamid")) or 0,
                "weapon": _str(r.get("weapon")),
                "damage": _int(r.get(dmg_col)) or 0,
                "armor_damage": _int(r.get(armor_col)) if armor_col else 0,
                "hitgroup": _str(r.get("hitgroup")),
            }
        )
    if rows:
        await db.execute(insert(Damage), rows)


async def _insert_grenades(db: AsyncSession, match_id: int, df: Any) -> None:
    """Persist one row per grenade throw — with full trajectory.

    The dataframe is deduped + normalised by ``parser._normalise_grenades``,
    which attaches a ``trajectory`` column (list of structs) and ``land_x/y/z``
    per row. We serialise both into JSONB columns on the grenades table so
    the frontend Nades tab can render the in-flight path + landing point
    without re-parsing the demo.
    """
    if df is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        throw_pos = _xyz_from(r.get("X"), r.get("Y"), r.get("Z"))
        land_pos = _xyz_from(r.get("land_x"), r.get("land_y"), r.get("land_z"))
        trajectory = _serialise_trajectory(r.get("trajectory"))
        rows.append(
            {
                "match_id": match_id,
                "round_number": _int(r.get("round_num")) or 0,
                "tick_throw": _int(r.get("tick")) or 0,
                "thrower_steam_id": _int(r.get("thrower_steamid")) or 0,
                "grenade_type": str(r.get("grenade_type") or "unknown")[:32],
                "throw_position": throw_pos,
                "throw_velocity": None,
                "trajectory": trajectory,
                "land_position": land_pos,
            }
        )
    if rows:
        await db.execute(insert(Grenade), rows)


def _xyz_from(x: Any, y: Any, z: Any) -> dict[str, float] | None:
    if x is None or y is None or z is None:
        return None
    try:
        return {"x": float(x), "y": float(y), "z": float(z)}
    except (TypeError, ValueError):
        return None


def _serialise_trajectory(raw: Any) -> list[dict[str, float]] | None:
    """Convert the polars list-of-structs trajectory into plain JSON.

    Each entry becomes ``{"tick": int, "x": float, "y": float, "z": float}``;
    rows with missing positions are dropped (defensively).
    """
    if raw is None:
        return None
    out: list[dict[str, float]] = []
    try:
        for p in raw:
            if p is None:
                continue
            tick = p.get("tick") if isinstance(p, dict) else getattr(p, "tick", None)
            x = p.get("X") if isinstance(p, dict) else getattr(p, "X", None)
            y = p.get("Y") if isinstance(p, dict) else getattr(p, "Y", None)
            z = p.get("Z") if isinstance(p, dict) else getattr(p, "Z", None)
            if tick is None or x is None or y is None or z is None:
                continue
            out.append({"tick": int(tick), "x": float(x), "y": float(y), "z": float(z)})
    except TypeError:
        return None
    return out or None


async def _insert_smokes(db: AsyncSession, match_id: int, df: Any) -> None:
    if df is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        rows.append(
            {
                "match_id": match_id,
                "round_number": _int(r.get("round_num")) or 0,
                "grenade_id": None,
                "thrower_steam_id": _int(r.get("thrower_steamid")),
                "tick_deployed": _int(r.get("start_tick") or r.get("tick")),
                "tick_expired": _int(r.get("end_tick")),
                "center": _xyz(r, prefix="x", flat=True),
            }
        )
    if rows:
        await db.execute(insert(Smoke), rows)


async def _insert_infernos(db: AsyncSession, match_id: int, df: Any) -> None:
    if df is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        rows.append(
            {
                "match_id": match_id,
                "round_number": _int(r.get("round_num")) or 0,
                "grenade_id": None,
                "thrower_steam_id": _int(r.get("thrower_steamid")),
                "tick_started": _int(r.get("start_tick") or r.get("tick")),
                "tick_ended": _int(r.get("end_tick")),
                "area": None,
            }
        )
    if rows:
        await db.execute(insert(Inferno), rows)


async def _insert_flashes(db: AsyncSession, match_id: int, df: Any) -> None:
    if df is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        rows.append(
            {
                "match_id": match_id,
                "round_number": _int(r.get("round_num")) or 0,
                "grenade_id": None,
                "thrower_steam_id": _int(r.get("attacker_steamid") or r.get("thrower_steamid")),
                "tick_detonated": _int(r.get("tick")),
                "affected_players": [
                    {
                        "steam_id": _int(r.get("flashed_steamid") or r.get("victim_steamid")),
                        "blind_duration_seconds": _float(r.get("blind_duration")),
                        "is_teammate": bool(r.get("is_teammate")),
                    }
                ],
            }
        )
    if rows:
        await db.execute(insert(Flash), rows)


async def _insert_shots(db: AsyncSession, match_id: int, df: Any) -> None:
    if df is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        rows.append(
            {
                "match_id": match_id,
                "round_number": _int(r.get("round_num")) or 0,
                "tick": _int(r.get("tick")) or 0,
                "shooter_steam_id": _int(r.get("player_steamid") or r.get("attacker_steamid")) or 0,
                "weapon": _str(r.get("weapon")),
                "origin": _xyz(r, prefix="player_"),
                "direction": _xyz(r, prefix="view_"),
            }
        )
    if rows:
        await db.execute(insert(Shot), rows)


async def _insert_footsteps(db: AsyncSession, match_id: int, df: Any) -> None:
    if df is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        rows.append(
            {
                "match_id": match_id,
                "round_number": _int(r.get("round_num")) or 0,
                "tick": _int(r.get("tick")) or 0,
                "player_steam_id": _int(r.get("player_steamid")) or 0,
                "position": _xyz(r, prefix="player_"),
            }
        )
    if rows:
        await db.execute(insert(Footstep), rows)


async def _insert_tick_snapshots(db: AsyncSession, match_id: int, df: Any) -> None:
    """Per-player tick positions downsampled to 8 Hz."""
    if df is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        tick = _int(r.get("tick"))
        if tick is None or tick % TICK_STRIDE != 0:
            continue
        steam_id = _int(r.get("steamid") or r.get("player_steamid"))
        if steam_id is None:
            continue
        rows.append(
            {
                "match_id": match_id,
                "tick": tick,
                "steam_id": steam_id,
                "x": _float(r.get("X") or r.get("x")) or 0.0,
                "y": _float(r.get("Y") or r.get("y")) or 0.0,
                "z": _float(r.get("Z") or r.get("z")) or 0.0,
                "yaw": _float(r.get("yaw")) or 0.0,
                "pitch": _float(r.get("pitch")) or 0.0,
                # ``is_alive`` is a demoparser2 boolean. Default to alive
                # if the column is missing (older demos / awpy quirks) so
                # the replay still renders the player.
                "is_alive": bool(r.get("is_alive")) if r.get("is_alive") is not None else True,
            }
        )
    if rows:
        await db.execute(insert(TickSnapshot), rows)


async def _insert_player_stats(
    db: AsyncSession,
    match_id: int,
    stats: dict[int, PlayerStats],
    num_rounds: int,
) -> None:
    if not stats:
        return
    rows = [
        {
            "match_id": match_id,
            "steam_id": rec.steam_id,
            # Counting
            "kills": rec.kills,
            "deaths": rec.deaths,
            "assists": rec.assists,
            "kd_ratio": rec.kd_ratio,
            "adr": adr(rec, num_rounds),
            "headshot_percent": rec.headshot_percent,
            "kast_percent": rec.kast_percent(num_rounds),
            "rating_hltv": rec.hltv_rating(num_rounds),
            "damage_dealt": rec.damage_dealt,
            "damage_taken": rec.damage_taken,
            "mvp_rounds": rec.mvp_rounds,
            # Multi-kills
            "multi_2k": rec.multi_2k,
            "multi_3k": rec.multi_3k,
            "multi_4k": rec.multi_4k,
            "multi_5k": rec.multi_5k,
            # Specialty kills
            "wallbang_kills": rec.wallbang_kills,
            "no_scope_kills": rec.no_scope_kills,
            "knife_kills": rec.knife_kills,
            "smoke_kills": rec.smoke_kills,
            # Openings + trades
            "opening_kills": rec.opening_kills,
            "opening_deaths": rec.opening_deaths,
            "opening_duel_attempts": rec.opening_duel_attempts,
            "opening_duel_wins": rec.opening_duel_wins,
            "trade_kills": rec.trade_kills,
            "trade_deaths": rec.trade_deaths,
            "trade_percent": rec.trade_percent(),
            # Clutches
            "clutch_1v1_att": rec.clutch_1v1_att,
            "clutch_1v1_won": rec.clutch_1v1_won,
            "clutch_1v2_att": rec.clutch_1v2_att,
            "clutch_1v2_won": rec.clutch_1v2_won,
            "clutch_1v3_att": rec.clutch_1v3_att,
            "clutch_1v3_won": rec.clutch_1v3_won,
            "clutch_1v4_att": rec.clutch_1v4_att,
            "clutch_1v4_won": rec.clutch_1v4_won,
            "clutch_1v5_att": rec.clutch_1v5_att,
            "clutch_1v5_won": rec.clutch_1v5_won,
            # Utility
            "flashes_thrown": rec.flashes_thrown,
            "flash_assist_count": rec.flash_assist_count,
            "flash_duration_delivered_sec": rec.flash_duration_delivered_sec,
            "enemies_flashed": rec.enemies_flashed,
            "teammates_flashed": rec.teammates_flashed,
            "self_flashes": rec.self_flashes,
            "smokes_thrown": rec.smokes_thrown,
            "molotovs_thrown": rec.molotovs_thrown,
            "molotov_damage": rec.molotov_damage,
            "he_thrown": rec.he_thrown,
            "he_damage": rec.he_damage,
            "util_damage_total": rec.util_damage_total,
            # Economy (per-buy-state K/D — kd_anti_eco maps to the schema's
            # kd_anti_eco_k/d columns):
            "kd_pistol_k": rec.kd_pistol_k,
            "kd_pistol_d": rec.kd_pistol_d,
            "kd_eco_k": rec.kd_eco_k,
            "kd_eco_d": rec.kd_eco_d,
            "kd_anti_eco_k": rec.kd_anti_eco_k,
            "kd_anti_eco_d": rec.kd_anti_eco_d,
            "kd_force_k": rec.kd_force_k,
            "kd_force_d": rec.kd_force_d,
            "kd_full_k": rec.kd_full_k,
            "kd_full_d": rec.kd_full_d,
            # Equipment / money fields: lazy on us — populated in a later
            # change once we parse per-tick state more precisely.
            "equipment_value_spent": rec.equipment_value_spent,
            "equipment_value_saved": rec.equipment_value_saved,
            "money_received": rec.money_received,
            "money_dropped": rec.money_dropped,
            "saves": rec.saves,
            # v2 badge signals
            "seconds_alive": rec.seconds_alive,
            "weapons_dropped_to_teammates": rec.weapons_dropped_to_teammates,
            "defuse_kits_purchased": rec.defuse_kits_purchased,
            # Per-side counters. None when rosters weren't available; the
            # API surfaces null as "—".
            "t_rounds": rec.t_rounds,
            "ct_rounds": rec.ct_rounds,
            "t_round_wins": rec.t_round_wins,
            "ct_round_wins": rec.ct_round_wins,
            "t_kills": rec.t_kills,
            "ct_kills": rec.ct_kills,
            "t_deaths": rec.t_deaths,
            "ct_deaths": rec.ct_deaths,
            "t_damage_dealt": rec.t_damage_dealt,
            "ct_damage_dealt": rec.ct_damage_dealt,
            "t_opening_kills": rec.t_opening_kills,
            "ct_opening_kills": rec.ct_opening_kills,
            "t_opening_deaths": rec.t_opening_deaths,
            "ct_opening_deaths": rec.ct_opening_deaths,
        }
        for rec in stats.values()
    ]
    await db.execute(insert(MatchPlayerStats), rows)


async def mark_complete(db: AsyncSession, match_id: int) -> None:
    """Flip a match to analysis_status='complete' and record the time."""
    match = await db.get(Match, match_id)
    if match is None:
        return
    match.analysis_status = "complete"
    match.analysis_completed_at = datetime.now(timezone.utc)
    match.error_message = None
    await db.commit()


async def mark_failed(db: AsyncSession, match_id: int, error: str) -> None:
    """Flip a match to analysis_status='failed' with the error message captured."""
    match = await db.get(Match, match_id)
    if match is None:
        return
    match.analysis_status = "failed"
    match.error_message = error[:1024]
    await db.commit()


async def mark_cancelled(
    db: AsyncSession, match_id: int, *, match_type: str | None
) -> None:
    """Terminal state for matches rejected by INGEST_PREMIER_ONLY.

    Both download and analysis statuses flip to 'cancelled' because the demo
    file gets deleted from S3 in the same step — neither artifact survives.
    The refined ``match_type`` (e.g. ``'competitive'``) is recorded so admin
    can still see why the match was dropped.
    """
    match = await db.get(Match, match_id)
    if match is None:
        return
    match.download_status = "cancelled"
    match.analysis_status = "cancelled"
    match.analysis_completed_at = datetime.now(timezone.utc)
    if match_type is not None:
        match.match_type = match_type
    match.error_message = None
    await db.commit()


# ------------------------------------------------------------------ helpers


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _str(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value)
    return s if s else None


def _xyz(row: dict[str, Any], *, prefix: str, flat: bool = False) -> dict[str, float] | None:
    """Pull a 3-vector out of a row using a column-name prefix.

    awpy uses naming like ``attacker_X``, ``attacker_Y``, ``attacker_Z`` for
    positional fields; pass ``prefix="attacker_"``. The ``flat=True`` form
    is for cases like the smoke center where columns are just X/Y/Z.
    """
    if flat:
        x, y, z = row.get("X") or row.get("x"), row.get("Y") or row.get("y"), row.get("Z") or row.get("z")
    else:
        x, y, z = row.get(f"{prefix}X"), row.get(f"{prefix}Y"), row.get(f"{prefix}Z")
        if x is None:
            x, y, z = row.get(f"{prefix}x"), row.get(f"{prefix}y"), row.get(f"{prefix}z")
    if x is None or y is None or z is None:
        return None
    return {"x": float(x), "y": float(y), "z": float(z)}


def _pick(df: Any, *names: str) -> str | None:
    for n in names:
        if n in df.columns:
            return n
    return None


__all__ = ["persist_match", "mark_complete", "mark_failed", "mark_cancelled"]
