"""Match-detail aggregator.

Pulls the full per-match payload in a fixed number of round-trips:
  1. matches row
  2. all match_player + player + stats rows
  3. all rounds rows
  4. all kills
  5. all grenades
  6. all highlights

Each query is bounded to the single match, so this scales linearly with
match size, not with corpus size.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterable, Sequence
from typing import Any, TypeVar

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.analysis.core.side import is_round_flipped
from app.db import async_session_maker
from app.analysis.core.weapons import (
    FIRE_GRENADE_SLUGS,
    is_fire_grenade,
    is_he_grenade,
)
from app.models.event import Damage, Flash, Grenade, Inferno, Kill, Smoke
from app.models.highlight import HighlightCandidate
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.round import Round
from app.models.stats import MatchPlayerStats
from app.models.tick import TickSnapshot
from app.schemas.match import (
    DuelRow,
    GrenadeDamageRecipient,
    GrenadeFlashedPlayer,
    GrenadeRead,
    HighlightRead,
    KillRead,
    MatchDetail,
    MatchPlayerStatsRead,
    RoundDamageRow,
    RoundRead,
    TickPlayerSnapshot,
    TickRangeBombEvent,
    TickRangeDamageEvent,
    TickRangeFlashEvent,
    TickRangeGrenade,
    TickRangeInferno,
    TickRangeKill,
    TickRangeRoundInfo,
    TickRangeSmoke,
    TickSnapshotRead,
)
from app.services.match_votes import resolve_match_awards

# Weapons whose damage events surface in the replay event log. Bullets /
# rifle damage are skipped (the kill rows already cover them); we only
# want grenade impact damage here. HE + fire-grenade slugs + the bare
# ``flashbang`` slug for flash damage (rare but happens on point-blank
# detonations).
_GRENADE_DAMAGE_WEAPONS: frozenset[str] = frozenset({"hegrenade", "flashbang"}) | FIRE_GRENADE_SLUGS


def _opt_str(value: int | None) -> str | None:
    return None if value is None else str(value)


async def get_match_detail(db: AsyncSession, match_id: int) -> MatchDetail | None:
    """Return the full match payload, or None if the match doesn't exist.

    I/O is split from CPU work: each ``_fetch_*`` helper runs a single SELECT,
    then the ``_build_*`` helpers assemble the response shape from the fetched
    rows. Queries are sequential — a single session reuses one connection,
    which on this workload is faster than parallel sessions because the
    grenade query (~100ms, TOAST-bound) dominates and connection-pool overhead
    eats most of the would-be savings.
    """
    match = await db.get(Match, match_id)
    if match is None:
        return None

    damages = await _fetch_damages(db, match_id)
    flashes = await _fetch_flashes(db, match_id)
    player_joins = await _fetch_player_joins(db, match_id)
    rounds_orm = await _fetch_rounds(db, match_id)
    kills_orm = await _fetch_kills(db, match_id)
    grenade_rows = await _fetch_grenades(db, match_id)
    highlight_rows = await _fetch_highlights(db, match_id)
    inhouse_lobby_id, season_id = await _fetch_inhouse_link(db, match_id)
    is_inhouse = match.match_type == "inhouse"
    ihr_by_steam_id = await _fetch_inhouse_rating_history(db, match_id) if is_inhouse else {}
    awards = await resolve_match_awards(db, match_id, season_id) if is_inhouse else None

    players = [
        _player_row_to_schema(mp, p, stats, ihr_by_steam_id.get(int(mp.steam_id)))
        for mp, p, stats in player_joins
    ]
    rounds = _build_rounds(rounds_orm)
    kills = _build_kills(kills_orm, damages)
    grenades = _build_grenades(grenade_rows, damages, flashes)
    highlights = _build_highlights(highlight_rows)
    round_damages = _round_damage_rollup(damages, kills)
    duels = _duel_rollup(damages, kills, flashes)

    source = "inhouse" if match.match_type == "inhouse" else "premier"

    return MatchDetail(
        match_id=str(match.steam_match_id),
        map=match.map,
        played_at=match.played_at,
        duration_seconds=match.duration_seconds,
        final_score_t=match.final_score_t,
        final_score_ct=match.final_score_ct,
        download_status=match.download_status,
        analysis_status=match.analysis_status,
        match_type=match.match_type,
        source=source,
        inhouse_lobby_id=inhouse_lobby_id,
        season_id=season_id,
        awards=awards,
        players=players,
        rounds=rounds,
        kills=kills,
        grenades=grenades,
        highlights=highlights,
        round_damages=round_damages,
        duels=duels,
    )


async def _fetch_inhouse_link(db: AsyncSession, match_id: int) -> tuple[int | None, int | None]:
    """For inhouse matches, return ``(lobby_id, season_id)``; ``(None, None)``
    otherwise. One lookup on the inhouse_lobbies row.
    """
    from app.models.inhouse_lobby import InhouseLobby

    stmt = select(InhouseLobby.id, InhouseLobby.season_id).where(InhouseLobby.match_id == match_id)
    row = (await db.execute(stmt)).first()
    if row is None:
        return None, None
    return int(row[0]), int(row[1])


async def _fetch_damages(db: AsyncSession, match_id: int) -> Sequence[Damage]:
    return (await db.execute(select(Damage).where(Damage.match_id == match_id))).scalars().all()


async def _fetch_flashes(db: AsyncSession, match_id: int) -> Sequence[Flash]:
    return (await db.execute(select(Flash).where(Flash.match_id == match_id))).scalars().all()


async def _fetch_player_joins(
    db: AsyncSession, match_id: int
) -> list[tuple[MatchPlayer, Player, MatchPlayerStats | None]]:
    stmt = (
        select(MatchPlayer, Player, MatchPlayerStats)
        .join(Player, Player.steam_id == MatchPlayer.steam_id)
        .outerjoin(
            MatchPlayerStats,
            (MatchPlayerStats.match_id == MatchPlayer.match_id)
            & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
        )
        .where(MatchPlayer.match_id == match_id)
    )
    return [tuple(row) for row in (await db.execute(stmt)).all()]


async def _fetch_inhouse_rating_history(
    db: AsyncSession, match_id: int
) -> dict[int, tuple[int, int, int]]:
    """Return ``{steam_id: (before, after, delta)}`` for this inhouse match.

    Empty when ``rating_service.apply_inhouse_rating`` hasn't written
    history yet (parser-worker restart pending, solo-test pre-fix, etc.).
    """
    stmt = select(
        InhouseRatingHistory.player_steam_id,
        InhouseRatingHistory.rating_before,
        InhouseRatingHistory.rating_after,
        InhouseRatingHistory.delta,
    ).where(InhouseRatingHistory.match_id == match_id)
    return {
        int(sid): (int(before), int(after), int(delta))
        for sid, before, after, delta in (await db.execute(stmt)).all()
    }


def _player_row_to_schema(
    mp: MatchPlayer,
    player: Player,
    stats: MatchPlayerStats | None,
    ihr: tuple[int, int, int] | None = None,
) -> MatchPlayerStatsRead:
    """Build the wide stat-row schema, gracefully handling missing parse output.

    The schema's ~60 fields come from three ORM rows:
      * ``Player`` — display info + ``is_friend``.
      * ``MatchPlayer`` — ``side_start``, ``team_score``, ranks.
      * ``MatchPlayerStats`` — every per-match stat (may be ``None``
        when the match was parsed before a given column existed).

    We collect identity fields explicitly and let Pydantic's
    ``model_validate`` pull the rest off the stats row by attribute
    name. Fields that don't exist on a stats row (or when the row
    itself is missing) fall through to the schema's ``int | None``
    defaults.
    """
    data: dict[str, Any] = {
        "steam_id": str(player.steam_id),
        "display_name": player.display_name,
        "alias": player.alias,
        "avatar_url": player.avatar_url,
        "is_friend": player.is_friend,
        "side_start": mp.side_start,
        "team_score": mp.team_score,
        "premier_rank_before": mp.premier_rank_before,
        "premier_rank_after": mp.premier_rank_after,
        "inhouse_rating_before": ihr[0] if ihr else None,
        "inhouse_rating_after": ihr[1] if ihr else None,
        "inhouse_rating_delta": ihr[2] if ihr else None,
    }
    for field in MatchPlayerStatsRead.model_fields:
        if field in data:
            continue
        data[field] = getattr(stats, field, None) if stats is not None else None
    return MatchPlayerStatsRead.model_validate(data)


async def _fetch_rounds(db: AsyncSession, match_id: int) -> Sequence[Round]:
    return (
        (
            await db.execute(
                select(Round).where(Round.match_id == match_id).order_by(Round.round_number)
            )
        )
        .scalars()
        .all()
    )


def _build_rounds(rows: Sequence[Round]) -> list[RoundRead]:
    return [
        RoundRead(
            round_number=r.round_number,
            outcome=r.outcome,
            win_type=r.win_type,
            winner_side=r.winner_side,
            duration_seconds=r.duration_seconds,
            opening_kill_steam_id=_opt_str(r.opening_kill_steam_id),
            round_winning_kill_steam_id=_opt_str(r.round_winning_kill_steam_id),
            mvp_steam_id=_opt_str(r.mvp_steam_id),
            start_tick=r.start_tick,
            end_tick=r.end_tick,
            bomb_plant_tick=r.bomb_plant_tick,
            bomb_plant_position=r.bomb_plant_position,
            defuse_tick=r.defuse_tick,
            defuse_time_remaining_seconds=r.defuse_time_remaining_seconds,
            damage_t=r.damage_t,
            damage_ct=r.damage_ct,
            equipment_value_t=r.equipment_value_t,
            equipment_value_ct=r.equipment_value_ct,
            util_used_t=r.util_used_t,
            util_used_ct=r.util_used_ct,
        )
        for r in rows
    ]


async def _fetch_kills(db: AsyncSession, match_id: int) -> Sequence[Kill]:
    return (
        (
            await db.execute(
                select(Kill).where(Kill.match_id == match_id).order_by(Kill.round_number, Kill.tick)
            )
        )
        .scalars()
        .all()
    )


def _build_kills(rows: Sequence[Kill], damages: Sequence[Damage]) -> list[KillRead]:
    # Pre-bucket damages by (round, attacker, victim) — for each kill we sum
    # the damage the killer dealt to the victim in that round up to and
    # including the death tick. The damage event tagged with the death tick
    # would by itself give a single hit's damage; summing the whole round
    # gives the realistic "how much hp did the killer take off this victim
    # before securing the kill" figure.
    by_key: dict[tuple[int, int, int], list[Damage]] = {}
    for d in damages:
        if d.attacker_steam_id is None or d.victim_steam_id is None:
            continue
        key = (d.round_number, d.attacker_steam_id, d.victim_steam_id)
        by_key.setdefault(key, []).append(d)

    out: list[KillRead] = []
    for k in rows:
        damage_dealt: int | None = None
        if k.killer_steam_id is not None:
            bucket = by_key.get((k.round_number, k.killer_steam_id, k.victim_steam_id))
            if bucket is not None:
                damage_dealt = sum(d.damage for d in bucket if d.tick <= k.tick)
        out.append(
            KillRead(
                id=k.id,
                round_number=k.round_number,
                tick=k.tick,
                killer_steam_id=_opt_str(k.killer_steam_id),
                victim_steam_id=str(k.victim_steam_id),
                assister_steam_id=_opt_str(k.assister_steam_id),
                flash_assister_steam_id=_opt_str(k.flash_assister_steam_id),
                weapon=k.weapon,
                headshot=k.headshot,
                wallbang=k.wallbang,
                through_smoke=k.through_smoke,
                no_scope=k.no_scope,
                distance=k.distance,
                killer_position=k.killer_position,
                victim_position=k.victim_position,
                damage_dealt=damage_dealt,
            )
        )
    return out


def _round_damage_rollup(
    damages: Sequence[Damage],
    kills: list[KillRead],
) -> list[RoundDamageRow]:
    """Per-(round, attacker) damage + kill rollup.

    Used by the Rounds detail panel to show "X dealt N damage" even when
    the player didn't get a kill themselves (util damage, opening hits that
    got traded, etc.).
    """
    totals: dict[tuple[int, int], int] = {}
    for d in damages:
        if d.attacker_steam_id is None:
            continue
        key = (d.round_number, d.attacker_steam_id)
        totals[key] = totals.get(key, 0) + d.damage

    # Kill counts are keyed by (round, int steam_id) — KillRead.killer_steam_id
    # is stringified on the wire, so we re-parse to int for the join key.
    kill_counts: dict[tuple[int, int], int] = {}
    for k in kills:
        if k.killer_steam_id is None:
            continue
        try:
            kid = int(k.killer_steam_id)
        except (TypeError, ValueError):
            continue
        kkey = (k.round_number, kid)
        kill_counts[kkey] = kill_counts.get(kkey, 0) + 1

    rows: list[RoundDamageRow] = []
    for (round_number, steam_id), dmg in totals.items():
        rows.append(
            RoundDamageRow(
                round_number=round_number,
                steam_id=str(steam_id),
                damage=dmg,
                kills=kill_counts.get((round_number, steam_id), 0),
            )
        )
    rows.sort(key=lambda r: (r.round_number, -r.damage))
    return rows


def _duel_rollup(
    damages: Sequence[Damage],
    kills: list[KillRead],
    flashes: Sequence[Flash],
) -> list[DuelRow]:
    """Per-(attacker, victim) rollup across the whole match.

    Combines total damage from the damages table (HP-clamped — see
    persistence._insert_damages) with kill counts, per-weapon kill
    breakdowns, and a small util breakdown (HE / molotov damage + flashbang
    blind delivered). World/suicide kills (killer_steam_id is None) and
    self-damage are skipped. Output is sorted by (kills desc, damage desc)
    so the heaviest duels surface first on the head-to-head tab.
    """
    damage_by_pair: dict[tuple[int, int], int] = {}
    he_dmg_by_pair: dict[tuple[int, int], int] = {}
    molotov_dmg_by_pair: dict[tuple[int, int], int] = {}
    for d in damages:
        if d.attacker_steam_id is None or d.victim_steam_id is None:
            continue
        if d.attacker_steam_id == d.victim_steam_id:
            continue
        key = (d.attacker_steam_id, d.victim_steam_id)
        damage_by_pair[key] = damage_by_pair.get(key, 0) + d.damage
        if is_he_grenade(d.weapon):
            he_dmg_by_pair[key] = he_dmg_by_pair.get(key, 0) + d.damage
        elif is_fire_grenade(d.weapon):
            molotov_dmg_by_pair[key] = molotov_dmg_by_pair.get(key, 0) + d.damage

    kill_counts: dict[tuple[int, int], int] = {}
    weapon_kills: dict[tuple[int, int], dict[str, int]] = {}
    for k in kills:
        if k.killer_steam_id is None:
            continue
        try:
            killer = int(k.killer_steam_id)
            victim = int(k.victim_steam_id)
        except (TypeError, ValueError):
            continue
        if killer == victim:
            continue
        key = (killer, victim)
        kill_counts[key] = kill_counts.get(key, 0) + 1
        if k.weapon:
            wbucket = weapon_kills.setdefault(key, {})
            wbucket[k.weapon] = wbucket.get(k.weapon, 0) + 1

    # Flashes: each Flash row is a single player_blind event (one affected
    # player per row — see persistence._insert_flashes). Self-flashes
    # (attacker == victim) are skipped.
    flash_counts: dict[tuple[int, int], int] = {}
    blind_secs: dict[tuple[int, int], float] = {}
    for f in flashes:
        if f.thrower_steam_id is None:
            continue
        for p in f.affected_players or []:
            victim_id = p.get("steam_id")
            if victim_id is None or victim_id == f.thrower_steam_id:
                continue
            key = (int(f.thrower_steam_id), int(victim_id))
            flash_counts[key] = flash_counts.get(key, 0) + 1
            blind_secs[key] = blind_secs.get(key, 0.0) + float(
                p.get("blind_duration_seconds") or 0.0
            )

    pairs = set(damage_by_pair.keys()) | set(kill_counts.keys()) | set(flash_counts.keys())
    duels: list[DuelRow] = []
    for attacker, victim in pairs:
        duels.append(
            DuelRow(
                attacker_steam_id=str(attacker),
                victim_steam_id=str(victim),
                kills=kill_counts.get((attacker, victim), 0),
                damage=damage_by_pair.get((attacker, victim), 0),
                weapon_kills=weapon_kills.get((attacker, victim), {}),
                he_damage=he_dmg_by_pair.get((attacker, victim), 0),
                molotov_damage=molotov_dmg_by_pair.get((attacker, victim), 0),
                flashes_landed=flash_counts.get((attacker, victim), 0),
                blind_seconds=blind_secs.get((attacker, victim), 0.0),
            )
        )
    duels.sort(key=lambda d: (-d.kills, -d.damage))
    return duels


# Tick window for attributing damages / flashes back to the throw that
# caused them. Grenades fuse in ~1.5s; smokes/molotovs linger up to 18s.
# Use a generous 20-second window — the (attacker, weapon, round) filter
# is strong enough to keep cross-grenade collisions rare.
_GRENADE_EFFECT_WINDOW_TICKS = 20 * 64

# Which damage-row weapon slugs count toward each grenade type. Keyed by
# the normalised grenade type stored on the ``grenades`` row.
_HE_DAMAGE_SLUGS: frozenset[str] = frozenset({"hegrenade", "he"})
_DAMAGE_WEAPONS_BY_TYPE: dict[str, frozenset[str]] = {
    "hegrenade": _HE_DAMAGE_SLUGS,
    "molotov": FIRE_GRENADE_SLUGS,
    "incendiary": FIRE_GRENADE_SLUGS,
}


# Stored grenade trajectories are one entry per active tick — smokes /
# molotovs can run 1.5k–3k points. Each row's `trajectory` JSONB lives in
# TOAST storage; loading it with the ORM stalls on JSONB deserialization
# (~300ms / match). The query below downsamples in SQL so postgres
# returns ~10 points per grenade, capping the ORM load at well under 100ms.
# The first and last points are always preserved (last is needed by
# _detonation_tick); the step is sized so we land roughly 10 points total.
_GRENADE_DOWNSAMPLE_POINTS = 10

_GRENADE_SELECT_SQL = text(
    """
    SELECT
      id,
      round_number,
      tick_throw,
      thrower_steam_id,
      grenade_type,
      entity_id,
      throw_position,
      throw_velocity,
      land_position,
      CASE
        WHEN trajectory IS NULL OR jsonb_array_length(trajectory) <= :max_pts
          THEN trajectory
        ELSE (
          SELECT jsonb_agg(trajectory -> i ORDER BY i)
          FROM generate_series(
            0,
            jsonb_array_length(trajectory) - 1,
            GREATEST(1, (jsonb_array_length(trajectory) - 1) / (:max_pts - 1))
          ) i
        )
      END AS trajectory
    FROM grenades
    WHERE match_id = :match_id
    ORDER BY round_number, tick_throw
    """
)


async def _fetch_grenades(db: AsyncSession, match_id: int) -> Sequence[Any]:
    return (
        (
            await db.execute(
                _GRENADE_SELECT_SQL,
                {"match_id": match_id, "max_pts": _GRENADE_DOWNSAMPLE_POINTS},
            )
        )
        .mappings()
        .all()
    )


def _build_grenades(
    rows: Sequence[Any],
    damages: Sequence[Damage],
    flashes: Sequence[Flash],
) -> list[GrenadeRead]:
    # Resolve which flashbang each player_blind event belongs to via the
    # ``entity_id`` persisted at parse time (see ``parser.enrich_flashes``).
    # Old matches stored before the Phase 2 reparse have ``entity_id IS NULL``
    # on flashes — those rows stay unattributed and the grenade row simply
    # reports zero flashed players. Re-running the admin reparse on stale
    # matches fills them in.
    grenade_by_entity: dict[tuple[int, int], int] = {
        (g["round_number"], g["entity_id"]): g["id"]
        for g in rows
        if g["grenade_type"] == "flashbang" and g["entity_id"] is not None
    }
    flash_owner: dict[int, int] = {}
    for f in flashes:
        if f.entity_id is None:
            continue
        g_id = grenade_by_entity.get((f.round_number, f.entity_id))
        if g_id is not None:
            flash_owner[f.id] = g_id

    out: list[GrenadeRead] = []
    for g in rows:
        trajectory = g["trajectory"]
        detonate = _detonation_tick(trajectory, g["tick_throw"])
        damage_total: int | None = None
        damage_recipients: list[GrenadeDamageRecipient] | None = None
        grenade_type = g["grenade_type"]
        thrower_steam_id = g["thrower_steam_id"]
        round_number = g["round_number"]
        if grenade_type in _DAMAGE_WEAPONS_BY_TYPE and detonate is not None:
            weapons = _DAMAGE_WEAPONS_BY_TYPE[grenade_type]
            per_victim: dict[int, int] = {}
            for d in damages:
                if (
                    d.round_number == round_number
                    and d.attacker_steam_id == thrower_steam_id
                    and (d.weapon or "").lower() in weapons
                    and abs(d.tick - detonate) <= _GRENADE_EFFECT_WINDOW_TICKS
                ):
                    per_victim[d.victim_steam_id] = per_victim.get(d.victim_steam_id, 0) + d.damage
            damage_total = sum(per_victim.values())
            damage_recipients = [
                GrenadeDamageRecipient(steam_id=str(sid), damage=dmg)
                for sid, dmg in sorted(per_victim.items(), key=lambda kv: kv[1], reverse=True)
            ]

        enemies_flashed: int | None = None
        teammates_flashed: int | None = None
        self_flashed: int | None = None
        blind_total: float | None = None
        flashed_players: list[GrenadeFlashedPlayer] | None = None
        if grenade_type == "flashbang":
            # Aggregate per victim so a player blinded by one detonation is
            # named once, with their total blind time. relation classifies
            # them for the UI: self-flash, teammate, or enemy.
            by_victim: dict[int, dict[str, Any]] = {}
            grenade_id = g["id"]
            for f in flashes:
                if flash_owner.get(f.id) != grenade_id:
                    continue
                for p in f.affected_players or []:
                    duration = float(p.get("blind_duration_seconds") or 0.0)
                    victim_id = p.get("steam_id")
                    if victim_id is None:
                        continue
                    # Self-flash (thrower walked into their own flash). awpy
                    # leaves `is_teammate=false` for self-flashes — without
                    # this guard the thrower would be counted as an enemy.
                    if victim_id == thrower_steam_id:
                        relation = "self"
                    elif p.get("is_teammate"):
                        relation = "team"
                    else:
                        relation = "enemy"
                    entry = by_victim.setdefault(victim_id, {"duration": 0.0, "relation": relation})
                    entry["duration"] += duration

            enemies_flashed = 0
            teammates_flashed = 0
            self_flashed = 0
            blind_total = 0.0
            for entry in by_victim.values():
                blind_total += entry["duration"]
                if entry["relation"] == "self":
                    self_flashed += 1
                elif entry["relation"] == "team":
                    teammates_flashed += 1
                else:
                    enemies_flashed += 1
            flashed_players = [
                GrenadeFlashedPlayer(
                    steam_id=str(sid),
                    blind_duration_seconds=round(entry["duration"], 2),
                    relation=entry["relation"],
                )
                for sid, entry in sorted(
                    by_victim.items(), key=lambda kv: kv[1]["duration"], reverse=True
                )
            ]

        out.append(
            GrenadeRead(
                id=g["id"],
                round_number=round_number,
                tick_throw=g["tick_throw"],
                tick_detonate=detonate,
                thrower_steam_id=str(thrower_steam_id),
                grenade_type=grenade_type,
                throw_position=g["throw_position"],
                throw_velocity=g["throw_velocity"],
                # Already downsampled to ~10 points by the SQL above. We
                # strip ``z`` here (display is 2D top-down) but keep the
                # ``tick`` field so the replay can rough-time the arc.
                trajectory=_strip_z(trajectory),
                land_position=g["land_position"],
                damage_dealt=damage_total,
                self_flashed=self_flashed,
                enemies_flashed=enemies_flashed,
                teammates_flashed=teammates_flashed,
                flash_duration_total=blind_total,
                flashed_players=flashed_players,
                damage_recipients=damage_recipients,
            )
        )
    return out


def _strip_z(traj: Any) -> list[dict[str, float]]:
    """Project the SQL-downsampled trajectory onto {x, y, tick}.

    The frontend renders a 2D top-down view; the ``z`` coordinate is dead
    weight on the wire. ``tick`` is kept when present so the replay can
    rough-time the arc against the playhead.
    """
    if not isinstance(traj, list):
        return []
    out: list[dict[str, float]] = []
    for p in traj:
        if not isinstance(p, dict):
            continue
        x = p.get("x")
        y = p.get("y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            continue
        entry: dict[str, float] = {"x": float(x), "y": float(y)}
        tick = p.get("tick")
        if isinstance(tick, (int, float)):
            entry["tick"] = float(tick)
        out.append(entry)
    return out


def _detonation_tick(traj: Any, tick_throw: int | None) -> int | None:
    """Last tick of the trajectory, or fallback to tick_throw + 1.5s.

    Trajectory carries one entry per active in-flight tick (see
    parser._normalise_grenades). The last entry is the moment the projectile
    stopped being a projectile — i.e. detonation for HE/flash, landing for
    smoke/molotov. The SQL-side downsample preserves the last point.
    """
    if isinstance(traj, list) and traj:
        last = traj[-1]
        if isinstance(last, dict):
            try:
                return int(last["tick"])
            except (KeyError, TypeError, ValueError):
                pass
    if tick_throw is not None:
        return int(tick_throw) + 96  # ~1.5s @ 64 tickrate
    return None


async def _fetch_highlights(db: AsyncSession, match_id: int) -> Sequence[HighlightCandidate]:
    # ``matches.steam_match_id`` is the same int we receive as ``match_id``
    # everywhere else — HighlightCandidate.match_id is keyed on it directly,
    # so we don't need the Match row in hand to issue this fetch.
    return (
        (
            await db.execute(
                select(HighlightCandidate)
                .where(HighlightCandidate.match_id == match_id)
                .order_by(
                    HighlightCandidate.significance_score.desc(),
                    HighlightCandidate.round_number,
                )
            )
        )
        .scalars()
        .all()
    )


def _build_highlights(rows: Sequence[HighlightCandidate]) -> list[HighlightRead]:
    return [
        HighlightRead(
            id=h.id,
            round_number=h.round_number,
            type=h.type,
            player_steam_id=str(h.player_steam_id),
            tick_start=h.tick_start,
            tick_end=h.tick_end,
            description=h.description,
            polarity=h.polarity,
            base_score=h.base_score,
            context_multiplier=h.context_multiplier,
            significance_score=h.significance_score,
            # See feed.py: steam:// deep links disabled post-S3 migration.
            steam_deep_link=None,
        )
        for h in rows
    ]


async def get_tick_snapshot(
    db: AsyncSession,
    match_id: int,
    tick: int,
) -> TickSnapshotRead | None:
    """Closest-tick snapshot at or below the requested tick.

    Tick snapshots are stored at 8 Hz (every 8th tick at 64 tickrate). We
    snap the request down to the nearest stored tick rather than failing,
    so the timeline scrubber stays responsive.
    """
    match = await db.get(Match, match_id)
    if match is None:
        return None

    closest_tick_stmt = (
        select(TickSnapshot.tick)
        .where(TickSnapshot.match_id == match_id)
        .where(TickSnapshot.tick <= tick)
        .order_by(TickSnapshot.tick.desc())
        .limit(1)
    )
    closest_tick = (await db.execute(closest_tick_stmt)).scalar_one_or_none()
    if closest_tick is None:
        return TickSnapshotRead(
            match_id=str(match_id),
            tick=tick,
            requested_tick=tick,
            players=[],
        )

    rows_stmt = select(TickSnapshot).where(
        TickSnapshot.match_id == match_id,
        TickSnapshot.tick == closest_tick,
    )
    rows = (await db.execute(rows_stmt)).scalars().all()
    return TickSnapshotRead(
        match_id=str(match_id),
        tick=int(closest_tick),
        requested_tick=tick,
        players=[
            TickPlayerSnapshot(
                steam_id=str(r.steam_id),
                x=r.x,
                y=r.y,
                z=r.z,
                yaw=r.yaw,
                pitch=r.pitch,
                is_alive=r.is_alive,
            )
            for r in rows
        ],
    )


FRAME_BATCH = 25
"""Frames per NDJSON line in the replay stream.

Stored snapshots are 8 Hz (every 8th tick at 64 tickrate). The stream sends
every stored frame — no decimation — batched this many per line to amortise
JSON overhead while keeping the stream progressive."""


async def _build_replay_meta(
    db: AsyncSession,
    match_id: int,
    start_tick: int,
    end_tick: int,
) -> dict[str, Any]:
    """Non-frame replay payload for ``[start_tick, end_tick]``.

    Kills + grenades + smokes + infernos + damages + flashes + bomb events,
    plus per-round HUD context. The position frames themselves are streamed
    separately by ``stream_tick_range``; this is the ``meta`` line that
    precedes them. Callers must have already validated the match exists and
    ordered ``start_tick <= end_tick``.
    """
    # Which rounds does the window intersect? Pull every round of the
    # match (cheap — ~24 rows, max ~30 with OT) and pick those whose
    # ``[start_tick, end_tick]`` interval overlaps the requested window.
    # The Round table is authoritative for tick bounds — a previous
    # implementation derived rounds from the kills table, which silently
    # missed kill-sparse windows (long zero_damage rounds, slow eco
    # rounds, the round-end window itself).
    all_rounds = (
        (
            await db.execute(
                select(Round).where(Round.match_id == match_id).order_by(Round.round_number)
            )
        )
        .scalars()
        .all()
    )
    round_numbers = {
        int(r.round_number)
        for r in all_rounds
        if r.start_tick is not None
        and r.end_tick is not None
        and int(r.start_tick) <= end_tick
        and int(r.end_tick) >= start_tick
    }

    kill_filters = [Kill.match_id == match_id]
    if round_numbers:
        kill_filters.append(Kill.round_number.in_(round_numbers))
    else:
        # Degenerate case (no rounds touched at all): just the window itself.
        kill_filters.append(Kill.tick >= start_tick)
        kill_filters.append(Kill.tick <= end_tick)
    kill_rows = (
        (await db.execute(select(Kill).where(*kill_filters).order_by(Kill.tick))).scalars().all()
    )
    kills = [
        TickRangeKill(
            tick=int(k.tick),
            killer_steam_id=_opt_str(k.killer_steam_id),
            victim_steam_id=str(k.victim_steam_id),
            weapon=k.weapon,
            headshot=bool(k.headshot),
            killer_position=k.killer_position,
            victim_position=k.victim_position,
            in_window=start_tick <= int(k.tick) <= end_tick,
        )
        for k in kill_rows
    ]

    grenades: list[TickRangeGrenade] = []
    smokes: list[TickRangeSmoke] = []
    infernos: list[TickRangeInferno] = []
    damages: list[TickRangeDamageEvent] = []
    flashes: list[TickRangeFlashEvent] = []
    if round_numbers:
        gren_rows = await _fetch_point_events(
            db,
            model=Grenade,
            match_id=match_id,
            round_numbers=round_numbers,
            tick_col=Grenade.tick_throw,
            start_tick=start_tick,
            end_tick=end_tick,
        )
        grenades = [
            TickRangeGrenade(
                tick_throw=int(g.tick_throw),
                thrower_steam_id=str(g.thrower_steam_id),
                grenade_type=g.grenade_type,
                throw_position=g.throw_position,
                land_position=g.land_position,
                trajectory=_downsample_trajectory(g.trajectory),
            )
            for g in gren_rows
        ]

        smoke_rows = await _fetch_span_events(
            db,
            model=Smoke,
            match_id=match_id,
            round_numbers=round_numbers,
            start_col=Smoke.tick_deployed,
            end_col=Smoke.tick_expired,
            start_tick=start_tick,
            end_tick=end_tick,
        )
        smokes = [
            TickRangeSmoke(
                tick_deployed=int(s.tick_deployed),
                tick_expired=int(s.tick_expired) if s.tick_expired is not None else None,
                thrower_steam_id=_opt_str(s.thrower_steam_id),
                center=s.center,
            )
            for s in smoke_rows
            if s.tick_deployed is not None
        ]

        inferno_rows = await _fetch_span_events(
            db,
            model=Inferno,
            match_id=match_id,
            round_numbers=round_numbers,
            start_col=Inferno.tick_started,
            end_col=Inferno.tick_ended,
            start_tick=start_tick,
            end_tick=end_tick,
        )
        infernos = [
            TickRangeInferno(
                tick_started=int(i.tick_started),
                tick_ended=int(i.tick_ended) if i.tick_ended is not None else None,
                thrower_steam_id=_opt_str(i.thrower_steam_id),
                area=i.area if isinstance(i.area, list) else [],
            )
            for i in inferno_rows
            if i.tick_started is not None
        ]

        dmg_rows = await _fetch_point_events(
            db,
            model=Damage,
            match_id=match_id,
            round_numbers=round_numbers,
            tick_col=Damage.tick,
            start_tick=start_tick,
            end_tick=end_tick,
            extra_filters=(Damage.weapon.in_(_GRENADE_DAMAGE_WEAPONS),),
        )
        damages = [
            TickRangeDamageEvent(
                tick=int(d.tick),
                attacker_steam_id=_opt_str(d.attacker_steam_id),
                victim_steam_id=str(d.victim_steam_id),
                weapon=d.weapon,
                damage=int(d.damage or 0),
            )
            for d in dmg_rows
        ]

        flash_rows = await _fetch_point_events(
            db,
            model=Flash,
            match_id=match_id,
            round_numbers=round_numbers,
            tick_col=Flash.tick_detonated,
            start_tick=start_tick,
            end_tick=end_tick,
        )
        flashes = [_build_flash_event(f) for f in flash_rows if f.tick_detonated is not None]

    bomb_events: list[TickRangeBombEvent] = []
    round_infos: list[TickRangeRoundInfo] = []
    if round_numbers:
        # Walk every round (already fetched above) to accumulate the
        # team-identity score going into each touched round. The replay
        # HUD needs the running team-T / team-CT totals, not the per-side
        # totals stored on the row.
        team_t_so_far = 0
        team_ct_so_far = 0
        for rnd in all_rounds:
            if int(rnd.round_number) in round_numbers:
                round_infos.append(
                    TickRangeRoundInfo(
                        round_number=int(rnd.round_number),
                        start_tick=int(rnd.start_tick) if rnd.start_tick is not None else None,
                        end_tick=int(rnd.end_tick) if rnd.end_tick is not None else None,
                        bomb_plant_tick=(
                            int(rnd.bomb_plant_tick) if rnd.bomb_plant_tick is not None else None
                        ),
                        defuse_tick=int(rnd.defuse_tick) if rnd.defuse_tick is not None else None,
                        winner_side=rnd.winner_side,
                        team_t_score_before=team_t_so_far,
                        team_ct_score_before=team_ct_so_far,
                    )
                )
            if rnd.winner_side in ("T", "CT"):
                flipped = is_round_flipped(int(rnd.round_number))
                team_t_won = rnd.winner_side == ("CT" if flipped else "T")
                if team_t_won:
                    team_t_so_far += 1
                else:
                    team_ct_so_far += 1
        round_infos.sort(key=lambda r: r.round_number)

        round_meta = [r for r in all_rounds if int(r.round_number) in round_numbers]
        for rnd in round_meta:
            if (
                rnd.bomb_plant_tick is not None
                and start_tick <= int(rnd.bomb_plant_tick) <= end_tick
            ):
                bomb_events.append(
                    TickRangeBombEvent(
                        kind="plant",
                        tick=int(rnd.bomb_plant_tick),
                        steam_id=_opt_str(rnd.bomb_plant_steam_id),
                        position=rnd.bomb_plant_position,
                    )
                )
            if rnd.defuse_tick is not None and start_tick <= int(rnd.defuse_tick) <= end_tick:
                bomb_events.append(
                    TickRangeBombEvent(
                        kind="defuse",
                        tick=int(rnd.defuse_tick),
                        steam_id=_opt_str(rnd.bomb_defuse_steam_id),
                        # Defusers stand on the bomb, so the plant position
                        # is the best stand-in until the parser captures the
                        # defuser's own coordinates.
                        position=rnd.bomb_plant_position,
                    )
                )
        bomb_events.sort(key=lambda b: b.tick)

    return {
        "type": "meta",
        "match_id": str(match_id),
        "start_tick": start_tick,
        "end_tick": end_tick,
        "stride": 8,
        "kills": [k.model_dump() for k in kills],
        "grenades": [g.model_dump() for g in grenades],
        "smokes": [s.model_dump() for s in smokes],
        "infernos": [i.model_dump() for i in infernos],
        "damages": [d.model_dump() for d in damages],
        "flashes": [f.model_dump() for f in flashes],
        "bomb_events": [b.model_dump() for b in bomb_events],
        "rounds": [r.model_dump() for r in round_infos],
    }


def _ndjson_line(obj: dict[str, Any]) -> str:
    """Serialise one NDJSON record (compact, newline-terminated)."""
    return json.dumps(obj, separators=(",", ":")) + "\n"


async def stream_tick_range(
    match_id: int,
    start_tick: int,
    end_tick: int,
) -> AsyncIterator[str]:
    """Stream a replay window as NDJSON: a ``meta`` line (events + per-round
    HUD context), then ``frames`` lines (every stored 8 Hz snapshot, batched,
    in tick order, no decimation), then a closing ``end`` line.

    Opens its own session: a ``StreamingResponse`` body outlives the
    request-scoped session injected into the route, so we mirror the
    ``/demo`` endpoint and manage our own (see ``match.py``).
    """
    if end_tick < start_tick:
        start_tick, end_tick = end_tick, start_tick

    async with async_session_maker() as db:
        meta = await _build_replay_meta(db, match_id, start_tick, end_tick)
        yield _ndjson_line(meta)

        stmt = (
            select(TickSnapshot)
            .where(TickSnapshot.match_id == match_id)
            .where(TickSnapshot.tick >= start_tick)
            .where(TickSnapshot.tick <= end_tick)
            .order_by(TickSnapshot.tick, TickSnapshot.steam_id)
        )

        total_frames = 0
        batch: list[dict[str, Any]] = []
        cur_tick: int | None = None
        cur_players: list[dict[str, Any]] = []

        # Server-side cursor: rows arrive in (tick, steam_id) order, so all
        # players for a tick are contiguous. Accumulate them into one frame,
        # emit when the tick rolls over, batch frames per NDJSON line.
        result = await db.stream_scalars(stmt)
        async for r in result:
            t = int(r.tick)
            if cur_tick is None:
                cur_tick = t
            elif t != cur_tick:
                batch.append({"tick": cur_tick, "players": cur_players})
                total_frames += 1
                cur_players = []
                cur_tick = t
                if len(batch) >= FRAME_BATCH:
                    yield _ndjson_line({"type": "frames", "frames": batch})
                    batch = []
            cur_players.append(
                {
                    "steam_id": str(r.steam_id),
                    "x": r.x,
                    "y": r.y,
                    "z": r.z,
                    "yaw": r.yaw,
                    "pitch": r.pitch,
                    "is_alive": r.is_alive,
                }
            )

        if cur_tick is not None:
            batch.append({"tick": cur_tick, "players": cur_players})
            total_frames += 1
        if batch:
            yield _ndjson_line({"type": "frames", "frames": batch})

        yield _ndjson_line({"type": "end", "total_frames": total_frames})


def _downsample_trajectory(traj: Any) -> list[dict[str, float]]:
    """Cap a raw awpy trajectory at ~30 points so the replay payload stays
    compact. Each emitted point keeps ``x``, ``y`` and ``tick`` so the
    frontend can rough-time the arc against the replay clock."""
    if not isinstance(traj, list) or len(traj) == 0:
        return []
    MAX_POINTS = 30
    n = len(traj)
    if n <= MAX_POINTS:
        sample = traj
    else:
        step = n / MAX_POINTS
        sample = [traj[min(n - 1, int(i * step))] for i in range(MAX_POINTS)]
        # Always include the last point so the polyline reaches the land
        # spot exactly.
        if sample[-1] is not traj[-1]:
            sample.append(traj[-1])
    out: list[dict[str, float]] = []
    for p in sample:
        if not isinstance(p, dict):
            continue
        x = p.get("x")
        y = p.get("y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            continue
        entry: dict[str, float] = {"x": float(x), "y": float(y)}
        tick = p.get("tick")
        if isinstance(tick, (int, float)):
            entry["tick"] = float(tick)
        out.append(entry)
    return out


def _build_flash_event(flash: Flash) -> TickRangeFlashEvent:
    """Translate a Flash row into the replay payload shape, normalising the
    affected-players JSON keys."""
    raw = flash.affected_players if isinstance(flash.affected_players, list) else []
    affected: list[dict[str, str | float | bool]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        sid = entry.get("steam_id")
        dur = entry.get("blind_duration_seconds") or entry.get("duration") or 0.0
        if sid is None:
            continue
        affected.append(
            {
                "steam_id": str(sid),
                "is_teammate": bool(entry.get("is_teammate", False)),
                "duration": float(dur),
            }
        )
    return TickRangeFlashEvent(
        tick=int(flash.tick_detonated or 0),
        thrower_steam_id=_opt_str(flash.thrower_steam_id),
        affected=affected,
    )


M = TypeVar("M")


async def _fetch_point_events(
    db: AsyncSession,
    *,
    model: type[M],
    match_id: int,
    round_numbers: Iterable[int],
    tick_col: Any,
    start_tick: int,
    end_tick: int,
    extra_filters: tuple[ColumnElement[bool], ...] = (),
) -> list[M]:
    """Pull rows from a per-tick event table that fall inside the window.

    Used for grenades, damages, flashes — every model has a single
    ``tick_col`` whose value must lie in ``[start_tick, end_tick]``.
    ``order_by`` is on ``tick_col`` so callers get chronological order.
    """
    stmt = (
        select(model)
        .where(model.match_id == match_id)  # type: ignore[attr-defined]
        .where(model.round_number.in_(round_numbers))  # type: ignore[attr-defined]
        .where(tick_col >= start_tick)
        .where(tick_col <= end_tick)
    )
    for f in extra_filters:
        stmt = stmt.where(f)
    stmt = stmt.order_by(tick_col)
    return list((await db.execute(stmt)).scalars().all())


async def _fetch_span_events(
    db: AsyncSession,
    *,
    model: type[M],
    match_id: int,
    round_numbers: Iterable[int],
    start_col: Any,
    end_col: Any,
    start_tick: int,
    end_tick: int,
) -> list[M]:
    """Pull rows from a span-event table whose ``[start_col, end_col]``
    interval overlaps the requested window. Used for smokes + infernos
    — ``end_col`` may be NULL (round ended before the effect expired),
    in which case the span counts as ongoing.
    """
    stmt = (
        select(model)
        .where(model.match_id == match_id)  # type: ignore[attr-defined]
        .where(model.round_number.in_(round_numbers))  # type: ignore[attr-defined]
        .where(start_col <= end_tick)
        .where((end_col.is_(None)) | (end_col >= start_tick))
        .order_by(start_col)
    )
    return list((await db.execute(stmt)).scalars().all())


__all__ = ["get_match_detail", "get_tick_snapshot", "stream_tick_range"]
