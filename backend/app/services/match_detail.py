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

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import Grenade, Kill
from app.models.highlight import HighlightCandidate
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.round import Round
from app.models.stats import MatchPlayerStats
from app.models.tick import TickSnapshot
from app.schemas.match import (
    GrenadeRead,
    HighlightRead,
    KillRead,
    MatchDetail,
    MatchPlayerStatsRead,
    RoundRead,
    TickPlayerSnapshot,
    TickSnapshotRead,
)
from app.services.highlights import build_play_demo_uri


def _opt_str(value: int | None) -> str | None:
    return None if value is None else str(value)


async def get_match_detail(db: AsyncSession, match_id: int) -> MatchDetail | None:
    """Return the full match payload, or None if the match doesn't exist."""
    match = await db.get(Match, match_id)
    if match is None:
        return None

    players = await _player_rows(db, match_id)
    rounds = await _rounds(db, match_id)
    kills = await _kills(db, match_id)
    grenades = await _grenades(db, match_id)
    highlights = await _highlights(db, match, match.demo_path)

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


async def _kills(db: AsyncSession, match_id: int) -> list[KillRead]:
    rows = (
        (await db.execute(
            select(Kill).where(Kill.match_id == match_id).order_by(Kill.round_number, Kill.tick)
        ))
        .scalars()
        .all()
    )
    return [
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
        )
        for k in rows
    ]


async def _grenades(db: AsyncSession, match_id: int) -> list[GrenadeRead]:
    rows = (
        (await db.execute(
            select(Grenade)
            .where(Grenade.match_id == match_id)
            .order_by(Grenade.round_number, Grenade.tick_throw)
        ))
        .scalars()
        .all()
    )
    return [
        GrenadeRead(
            id=g.id,
            round_number=g.round_number,
            tick_throw=g.tick_throw,
            thrower_steam_id=str(g.thrower_steam_id),
            grenade_type=g.grenade_type,
            throw_position=g.throw_position,
            throw_velocity=g.throw_velocity,
            trajectory=g.trajectory,
            land_position=g.land_position,
        )
        for g in rows
    ]


async def _highlights(
    db: AsyncSession,
    match: Match,
    demo_path: str | None,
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
            significance_score=h.significance_score,
            steam_deep_link=(
                build_play_demo_uri(demo_path, h.tick_start) if demo_path else None
            ),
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
            )
            for r in rows
        ],
    )


__all__ = ["get_match_detail", "get_tick_snapshot"]
