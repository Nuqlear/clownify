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

from sqlalchemy import delete, insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.highlights import HighlightCandidateDetected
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
    await _ensure_player_rows(db, list(counting_stats.keys()))
    await _insert_rounds(db, match_id, rounds_meta)
    await _insert_match_players(db, match_id, counting_stats, side_per_player or {})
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
            "significance_score": h.significance_score,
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
    """Insert minimal players rows for any SteamIDs we haven't seen before.

    The parser sees ~10 SteamIDs per match. Most will already be in the
    `players` table from a previous match; the rest are inserted with bare
    SteamID values via ON CONFLICT DO NOTHING. Steam Web API profile
    refresh happens lazily in ``app.services.players.ensure_player`` when
    those rows are touched by the UI or sign-in.

    Without this step, the foreign-key constraint on `match_players.steam_id`
    would reject the insert.
    """
    if not steam_ids:
        return
    stmt = pg_insert(Player).values([{"steam_id": sid} for sid in steam_ids])
    stmt = stmt.on_conflict_do_nothing(index_elements=[Player.steam_id])
    await db.execute(stmt)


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
            "opening_kill_steam_id": r.opening_kill_steam_id,
            "round_winning_kill_steam_id": r.round_winning_kill_steam_id,
            "mvp_steam_id": r.mvp_steam_id,
            "bomb_plant_tick": r.bomb_plant_tick,
            "bomb_plant_position": r.bomb_plant_position,
            "defuse_tick": r.defuse_tick,
            "defuse_time_remaining_seconds": r.defuse_time_remaining_seconds,
            "damage_t": r.damage_t,
            "damage_ct": r.damage_ct,
            "equipment_value_t": r.equipment_value_t,
            "equipment_value_ct": r.equipment_value_ct,
            "util_used_t": r.util_used_t,
            "util_used_ct": r.util_used_ct,
        }
        for r in rounds
    ]
    await db.execute(insert(Round), rows)


async def _insert_match_players(
    db: AsyncSession,
    match_id: int,
    stats: dict[int, PlayerStats],
    side_per_player: dict[int, str],
) -> None:
    """Populate the (match_id, steam_id) join rows so per-player UIs have hits."""
    if not stats:
        return
    rows = [
        {
            "match_id": match_id,
            "steam_id": steam_id,
            "side_start": side_per_player.get(steam_id),
            "team_score": None,  # populated in Phase B once we extract halftime scores
        }
        for steam_id in stats
    ]
    await db.execute(insert(MatchPlayer), rows)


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
    dmg_col = _pick(df, "dmg_health", "damage", "hp_damage")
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
    """Persist one row per grenade throw.

    The dataframe is already deduped + normalised by
    ``parser._normalise_grenades`` (see that function for the why). We just
    map the columns to the table.
    """
    if df is None:
        return
    rows = []
    for r in df.iter_rows(named=True):
        throw_pos = None
        x, y, z = r.get("X"), r.get("Y"), r.get("Z")
        if x is not None and y is not None and z is not None:
            throw_pos = {"x": float(x), "y": float(y), "z": float(z)}
        rows.append(
            {
                "match_id": match_id,
                "round_number": _int(r.get("round_num")) or 0,
                "tick_throw": _int(r.get("tick")) or 0,
                "thrower_steam_id": _int(r.get("thrower_steamid")) or 0,
                "grenade_type": str(r.get("grenade_type") or "unknown")[:32],
                "throw_position": throw_pos,
                "throw_velocity": None,
                "trajectory": None,
                "land_position": None,
            }
        )
    if rows:
        await db.execute(insert(Grenade), rows)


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
                "yaw": _float(r.get("yaw") or r.get("pitch_yaw") or 0.0) or 0.0,
                "pitch": _float(r.get("pitch") or 0.0) or 0.0,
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


__all__ = ["persist_match", "mark_complete", "mark_failed"]
