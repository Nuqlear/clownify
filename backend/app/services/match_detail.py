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

from collections.abc import Iterable, Sequence
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.analysis.side import is_round_flipped
from app.analysis.weapons import (
    FIRE_GRENADE_SLUGS,
    is_fire_grenade,
    is_he_grenade,
)
from app.models.event import Damage, Flash, Grenade, Inferno, Kill, Smoke
from app.models.highlight import HighlightCandidate
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.round import Round
from app.models.stats import MatchPlayerStats
from app.models.tick import TickSnapshot
from app.schemas.match import (
    DuelRow,
    GrenadeRead,
    HighlightRead,
    KillRead,
    MatchDetail,
    MatchPlayerStatsRead,
    RoundDamageRow,
    RoundRead,
    TickFrame,
    TickPlayerSnapshot,
    TickRangeBombEvent,
    TickRangeDamageEvent,
    TickRangeFlashEvent,
    TickRangeGrenade,
    TickRangeInferno,
    TickRangeKill,
    TickRangeRead,
    TickRangeRoundInfo,
    TickRangeSmoke,
    TickSnapshotRead,
)

# Weapons whose damage events surface in the replay event log. Bullets /
# rifle damage are skipped (the kill rows already cover them); we only
# want grenade impact damage here. HE + fire-grenade slugs + the bare
# ``flashbang`` slug for flash damage (rare but happens on point-blank
# detonations).
_GRENADE_DAMAGE_WEAPONS: frozenset[str] = frozenset({"hegrenade", "flashbang"}) | FIRE_GRENADE_SLUGS


def _opt_str(value: int | None) -> str | None:
    return None if value is None else str(value)


async def get_match_detail(db: AsyncSession, match_id: int) -> MatchDetail | None:
    """Return the full match payload, or None if the match doesn't exist."""
    match = await db.get(Match, match_id)
    if match is None:
        return None

    # Pull damages + flashes once and pass them into the kill / grenade /
    # round-damage / duel builders — they all need them for attribution.
    damages = (
        (await db.execute(select(Damage).where(Damage.match_id == match_id)))
        .scalars()
        .all()
    )
    flashes = (
        (await db.execute(select(Flash).where(Flash.match_id == match_id)))
        .scalars()
        .all()
    )

    players = await _player_rows(db, match_id)
    rounds = await _rounds(db, match_id)
    kills = await _kills(db, match_id, damages)
    grenades = await _grenades(db, match_id, damages, flashes)
    highlights = await _highlights(db, match)
    round_damages = _round_damage_rollup(damages, kills)
    duels = _duel_rollup(damages, kills, flashes)

    return MatchDetail(
        match_id=str(match.steam_match_id),
        map=match.map,
        played_at=match.played_at,
        duration_seconds=match.duration_seconds,
        final_score_t=match.final_score_t,
        final_score_ct=match.final_score_ct,
        download_status=match.download_status,
        analysis_status=match.analysis_status,
        players=players,
        rounds=rounds,
        kills=kills,
        grenades=grenades,
        highlights=highlights,
        round_damages=round_damages,
        duels=duels,
    )


async def _player_rows(db: AsyncSession, match_id: int) -> list[MatchPlayerStatsRead]:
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
    rows = (await db.execute(stmt)).all()
    return [_player_row_to_schema(mp, player, stats) for mp, player, stats in rows]


def _player_row_to_schema(
    mp: MatchPlayer,
    player: Player,
    stats: MatchPlayerStats | None,
) -> MatchPlayerStatsRead:
    """Build the wide stat-row schema, gracefully handling missing parse output."""
    s = stats  # alias for readability
    return MatchPlayerStatsRead(
        steam_id=str(player.steam_id),
        display_name=player.display_name,
        alias=player.alias,
        avatar_url=player.avatar_url,
        is_friend=player.is_friend,
        side_start=mp.side_start,
        team_score=mp.team_score,
        premier_rank_before=mp.premier_rank_before,
        premier_rank_after=mp.premier_rank_after,
        kills=s.kills if s else None,
        deaths=s.deaths if s else None,
        assists=s.assists if s else None,
        kd_ratio=s.kd_ratio if s else None,
        adr=s.adr if s else None,
        headshot_percent=s.headshot_percent if s else None,
        kast_percent=s.kast_percent if s else None,
        rating_hltv=s.rating_hltv if s else None,
        damage_dealt=s.damage_dealt if s else None,
        damage_taken=s.damage_taken if s else None,
        mvp_rounds=s.mvp_rounds if s else None,
        multi_2k=s.multi_2k if s else None,
        multi_3k=s.multi_3k if s else None,
        multi_4k=s.multi_4k if s else None,
        multi_5k=s.multi_5k if s else None,
        wallbang_kills=s.wallbang_kills if s else None,
        no_scope_kills=s.no_scope_kills if s else None,
        knife_kills=s.knife_kills if s else None,
        smoke_kills=s.smoke_kills if s else None,
        opening_kills=s.opening_kills if s else None,
        opening_deaths=s.opening_deaths if s else None,
        opening_duel_attempts=s.opening_duel_attempts if s else None,
        opening_duel_wins=s.opening_duel_wins if s else None,
        trade_kills=s.trade_kills if s else None,
        trade_deaths=s.trade_deaths if s else None,
        trade_percent=s.trade_percent if s else None,
        clutch_1v1_att=s.clutch_1v1_att if s else None,
        clutch_1v1_won=s.clutch_1v1_won if s else None,
        clutch_1v2_att=s.clutch_1v2_att if s else None,
        clutch_1v2_won=s.clutch_1v2_won if s else None,
        clutch_1v3_att=s.clutch_1v3_att if s else None,
        clutch_1v3_won=s.clutch_1v3_won if s else None,
        clutch_1v4_att=s.clutch_1v4_att if s else None,
        clutch_1v4_won=s.clutch_1v4_won if s else None,
        clutch_1v5_att=s.clutch_1v5_att if s else None,
        clutch_1v5_won=s.clutch_1v5_won if s else None,
        flashes_thrown=s.flashes_thrown if s else None,
        flash_assist_count=s.flash_assist_count if s else None,
        flash_duration_delivered_sec=s.flash_duration_delivered_sec if s else None,
        enemies_flashed=s.enemies_flashed if s else None,
        teammates_flashed=s.teammates_flashed if s else None,
        self_flashes=s.self_flashes if s else None,
        smokes_thrown=s.smokes_thrown if s else None,
        smoke_effectiveness_percent=s.smoke_effectiveness_percent if s else None,
        molotovs_thrown=s.molotovs_thrown if s else None,
        molotov_damage=s.molotov_damage if s else None,
        he_thrown=s.he_thrown if s else None,
        he_damage=s.he_damage if s else None,
        util_damage_total=s.util_damage_total if s else None,
        equipment_value_spent=s.equipment_value_spent if s else None,
        equipment_value_saved=s.equipment_value_saved if s else None,
        money_received=s.money_received if s else None,
        money_dropped=s.money_dropped if s else None,
        saves=s.saves if s else None,
        kd_pistol_k=s.kd_pistol_k if s else None,
        kd_pistol_d=s.kd_pistol_d if s else None,
        kd_eco_k=s.kd_eco_k if s else None,
        kd_eco_d=s.kd_eco_d if s else None,
        kd_anti_eco_k=s.kd_anti_eco_k if s else None,
        kd_anti_eco_d=s.kd_anti_eco_d if s else None,
        kd_force_k=s.kd_force_k if s else None,
        kd_force_d=s.kd_force_d if s else None,
        kd_full_k=s.kd_full_k if s else None,
        kd_full_d=s.kd_full_d if s else None,
    )


async def _rounds(db: AsyncSession, match_id: int) -> list[RoundRead]:
    rows = (
        (await db.execute(
            select(Round).where(Round.match_id == match_id).order_by(Round.round_number)
        ))
        .scalars()
        .all()
    )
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


async def _kills(
    db: AsyncSession,
    match_id: int,
    damages: Sequence[Damage],
) -> list[KillRead]:
    rows = (
        (await db.execute(
            select(Kill).where(Kill.match_id == match_id).order_by(Kill.round_number, Kill.tick)
        ))
        .scalars()
        .all()
    )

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
        for p in (f.affected_players or []):
            victim_id = p.get("steam_id")
            if victim_id is None or victim_id == f.thrower_steam_id:
                continue
            key = (int(f.thrower_steam_id), int(victim_id))
            flash_counts[key] = flash_counts.get(key, 0) + 1
            blind_secs[key] = blind_secs.get(key, 0.0) + float(p.get("blind_duration_seconds") or 0.0)

    pairs = (
        set(damage_by_pair.keys())
        | set(kill_counts.keys())
        | set(flash_counts.keys())
    )
    duels: list[DuelRow] = []
    for (attacker, victim) in pairs:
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

# Tighter window for flash attribution: flashbangs fuse in ~1.5s and the
# player_blind events fire on the same tick as detonation. Flash rows are
# stored with round_number=0 (demoparser2's event tables don't carry round_num
# — see parser._read_player_blind), so we can't filter by round; the tight
# tick window + thrower match is strong enough.
_FLASH_ATTRIBUTION_WINDOW_TICKS = 3 * 64

# Which damage-row weapon slugs count toward each grenade type. Keyed by
# the normalised grenade type stored on the ``grenades`` row.
_HE_DAMAGE_SLUGS: frozenset[str] = frozenset({"hegrenade", "he"})
_DAMAGE_WEAPONS_BY_TYPE: dict[str, frozenset[str]] = {
    "hegrenade":  _HE_DAMAGE_SLUGS,
    "molotov":    FIRE_GRENADE_SLUGS,
    "incendiary": FIRE_GRENADE_SLUGS,
}


async def _grenades(
    db: AsyncSession,
    match_id: int,
    damages: Sequence[Damage],
    flashes: Sequence[Flash],
) -> list[GrenadeRead]:
    rows = (
        (await db.execute(
            select(Grenade)
            .where(Grenade.match_id == match_id)
            .order_by(Grenade.round_number, Grenade.tick_throw)
        ))
        .scalars()
        .all()
    )
    # Pre-resolve which flashbang each player_blind event belongs to. A
    # chain-throw of two flashbangs by the same player within the attribution
    # window would otherwise have both events credited to *both* grenades —
    # the same enemy ends up "flashed" twice and the duration doubles.
    # Assignment rule: each Flash row belongs to the single grenade whose
    # detonation tick is closest, within the window.
    flashbang_grenades = [g for g in rows if g.grenade_type == "flashbang"]
    flash_owner: dict[int, int] = {}
    for f in flashes:
        if f.tick_detonated is None:
            continue
        best_g_id: int | None = None
        best_delta = _FLASH_ATTRIBUTION_WINDOW_TICKS + 1
        for g in flashbang_grenades:
            if f.thrower_steam_id != g.thrower_steam_id:
                continue
            detonate = _detonation_tick(g)
            if detonate is None:
                continue
            delta = abs(f.tick_detonated - detonate)
            if delta < best_delta:
                best_delta = delta
                best_g_id = g.id
        if best_g_id is not None:
            flash_owner[f.id] = best_g_id

    out: list[GrenadeRead] = []
    for g in rows:
        detonate = _detonation_tick(g)
        damage_total: int | None = None
        if g.grenade_type in _DAMAGE_WEAPONS_BY_TYPE and detonate is not None:
            weapons = _DAMAGE_WEAPONS_BY_TYPE[g.grenade_type]
            damage_total = sum(
                d.damage
                for d in damages
                if d.round_number == g.round_number
                and d.attacker_steam_id == g.thrower_steam_id
                and (d.weapon or "").lower() in weapons
                and abs(d.tick - detonate) <= _GRENADE_EFFECT_WINDOW_TICKS
            )

        enemies_flashed: int | None = None
        teammates_flashed: int | None = None
        self_flashed: int | None = None
        blind_total: float | None = None
        if g.grenade_type == "flashbang":
            enemies_flashed = 0
            teammates_flashed = 0
            self_flashed = 0
            blind_total = 0.0
            for f in flashes:
                if flash_owner.get(f.id) != g.id:
                    continue
                for p in (f.affected_players or []):
                    duration = float(p.get("blind_duration_seconds") or 0.0)
                    victim_id = p.get("steam_id")
                    # Self-flash (thrower walked into their own flash). awpy
                    # leaves `is_teammate=false` for self-flashes — without
                    # this guard the thrower would be counted as an enemy.
                    if victim_id is not None and victim_id == g.thrower_steam_id:
                        self_flashed = (self_flashed or 0) + 1
                        blind_total = (blind_total or 0.0) + duration
                        continue
                    blind_total = (blind_total or 0.0) + duration
                    if p.get("is_teammate"):
                        teammates_flashed = (teammates_flashed or 0) + 1
                    else:
                        enemies_flashed = (enemies_flashed or 0) + 1

        out.append(
            GrenadeRead(
                id=g.id,
                round_number=g.round_number,
                tick_throw=g.tick_throw,
                tick_detonate=detonate,
                thrower_steam_id=str(g.thrower_steam_id),
                grenade_type=g.grenade_type,
                throw_position=g.throw_position,
                throw_velocity=g.throw_velocity,
                trajectory=g.trajectory,
                land_position=g.land_position,
                damage_dealt=damage_total,
                self_flashed=self_flashed,
                enemies_flashed=enemies_flashed,
                teammates_flashed=teammates_flashed,
                flash_duration_total=blind_total,
            )
        )
    return out


def _detonation_tick(g: Grenade) -> int | None:
    """Last tick of the trajectory, or fallback to tick_throw + 1.5s.

    Trajectory carries one entry per active in-flight tick (see
    parser._normalise_grenades). The last entry is the moment the projectile
    stopped being a projectile — i.e. detonation for HE/flash, landing for
    smoke/molotov.
    """
    traj = g.trajectory or []
    if traj:
        last = traj[-1]
        try:
            return int(last["tick"])
        except (KeyError, TypeError, ValueError):
            pass
    if g.tick_throw is not None:
        return int(g.tick_throw) + 96  # ~1.5s @ 64 tickrate
    return None


async def _highlights(
    db: AsyncSession,
    match: Match,
) -> list[HighlightRead]:
    rows = (
        (await db.execute(
            select(HighlightCandidate)
            .where(HighlightCandidate.match_id == match.steam_match_id)
            .order_by(
                HighlightCandidate.significance_score.desc(),
                HighlightCandidate.round_number,
            )
        ))
        .scalars()
        .all()
    )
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


MAX_REPLAY_FRAMES = 240
"""Cap on rendered frames per replay request.

Stored snapshots are 8 Hz (every 8th tick at 64 tickrate); 240 frames is
30 seconds of real time. Longer highlight windows (e.g. ``zero_damage_round``
can span an entire round, ~16k ticks ≈ 250 s) are downsampled by skipping
stored snapshots, never rejected — the replay is meant to give context for
ANY highlight, not just short ones."""


async def get_tick_range(
    db: AsyncSession,
    match_id: int,
    start_tick: int,
    end_tick: int,
) -> TickRangeRead | None:
    """Snapshots + kills within [start_tick, end_tick].

    Snapshots are stored at 8-tick stride (8 Hz at 64 tickrate). For long
    windows we further downsample so the response stays under
    ``MAX_REPLAY_FRAMES``. Kills inside the window come back alongside the
    frames so the replay can render kill markers and hide dead players.
    """
    match = await db.get(Match, match_id)
    if match is None:
        return None
    if end_tick < start_tick:
        start_tick, end_tick = end_tick, start_tick

    # Pull every stored snapshot in the window — the (match_id, tick) index
    # makes this a tight range scan even for the longest highlight (a 250s
    # zero_damage_round is ~2k frames × 10 players ≈ 20k rows). Then
    # downsample by selecting every Nth distinct tick on the Python side so
    # the response stays under MAX_REPLAY_FRAMES regardless of how the
    # stored ticks are anchored.
    stmt = (
        select(TickSnapshot)
        .where(TickSnapshot.match_id == match_id)
        .where(TickSnapshot.tick >= start_tick)
        .where(TickSnapshot.tick <= end_tick)
        .order_by(TickSnapshot.tick, TickSnapshot.steam_id)
    )
    rows = (await db.execute(stmt)).scalars().all()

    frames_by_tick: dict[int, list[TickPlayerSnapshot]] = {}
    for r in rows:
        frames_by_tick.setdefault(int(r.tick), []).append(
            TickPlayerSnapshot(
                steam_id=str(r.steam_id),
                x=r.x,
                y=r.y,
                z=r.z,
                yaw=r.yaw,
                pitch=r.pitch,
                is_alive=r.is_alive,
            )
        )
    sorted_ticks = sorted(frames_by_tick.keys())
    stride_factor = max(1, -(-len(sorted_ticks) // MAX_REPLAY_FRAMES))
    stored_stride = 8
    stride = stored_stride * stride_factor
    kept_ticks = sorted_ticks[::stride_factor]
    frames = [TickFrame(tick=t, players=frames_by_tick[t]) for t in kept_ticks]

    # Which rounds does the window intersect? Pull every round of the
    # match (cheap — ~24 rows, max ~30 with OT) and pick those whose
    # ``[start_tick, end_tick]`` interval overlaps the requested window.
    # The Round table is authoritative for tick bounds — a previous
    # implementation derived rounds from the kills table, which silently
    # missed kill-sparse windows (long zero_damage rounds, slow eco
    # rounds, the round-end window itself).
    all_rounds = (
        await db.execute(
            select(Round)
            .where(Round.match_id == match_id)
            .order_by(Round.round_number)
        )
    ).scalars().all()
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
        await db.execute(select(Kill).where(*kill_filters).order_by(Kill.tick))
    ).scalars().all()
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
        flashes = [
            _build_flash_event(f)
            for f in flash_rows
            if f.tick_detonated is not None
        ]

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
            if rnd.bomb_plant_tick is not None and start_tick <= int(rnd.bomb_plant_tick) <= end_tick:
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

    return TickRangeRead(
        match_id=str(match_id),
        start_tick=start_tick,
        end_tick=end_tick,
        stride=stride,
        frames=frames,
        kills=kills,
        grenades=grenades,
        smokes=smokes,
        infernos=infernos,
        damages=damages,
        flashes=flashes,
        bomb_events=bomb_events,
        rounds=round_infos,
    )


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


__all__ = ["get_match_detail", "get_tick_snapshot", "get_tick_range"]
