"""Friend leaderboard.

One row per registered friend, ranked by a user-selected metric across
the requested window + map filter. Behind the scenes:

* The metric → SQL expression mapping is a Strategy registry (``_METRICS``)
  keyed by ``LeaderboardMetric`` enum value. Adding a new metric is one
  function + one registry entry; no central switch.
* Aggregates and filters that appear in multiple metrics live in
  ``services._sqlx`` (win_expr, win_pct_expr, clutches_won_sum, etc.).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from sqlalchemy import ColumnElement, case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.player_inhouse_rating import PlayerInhouseRating
from app.models.stats import MatchPlayerStats
from app.schemas.players import (
    LeaderboardMetric,
    LeaderboardResponse,
    LeaderboardRow,
)
from app.models.inhouse_lobby import InhouseLobby
from app.services.inhouse_season_service import get_active_season
from app.services._sqlx import (
    clutches_att_sum,
    clutches_won_sum,
    inhouse_season_filter,
    inhouse_season_join_needed,
    kd_ratio_pooled,
    losses_sum_expr,
    match_type_filter,
    match_window_filter,
    multi_kill_rounds_sum,
    normalise_map_filter,
    win_expr,
    win_pct_expr,
    wins_sum_expr,
)


# ----------------------------------------------------------------- registry


# Each metric is a callable returning the SQL expression for that metric.
# Closures over the column / win_expr so call sites don't need to rebuild
# them.
MetricBuilder = Callable[[], ColumnElement[Any]]


def _rounds_played_sum() -> ColumnElement[Any]:
    """Per-player rounds total — approximated by SUM(final_score_t + final_score_ct)
    across the player's matches in the window. We don't store rounds-played-
    by-player on the leaderboard side; this is the cheapest stand-in."""
    return func.sum(Match.final_score_t + Match.final_score_ct)


def _util_damage_per_round() -> ColumnElement[Any]:
    rounds = _rounds_played_sum()
    util = func.sum(MatchPlayerStats.util_damage_total)
    return case((rounds > 0, util * 1.0 / rounds), else_=None)


def _opening_duel_win_percent() -> ColumnElement[Any]:
    attempts = func.sum(MatchPlayerStats.opening_duel_attempts)
    wins = func.sum(MatchPlayerStats.opening_duel_wins)
    return case((attempts > 0, wins * 100.0 / attempts), else_=None)


def _first_kill_percent() -> ColumnElement[Any]:
    """opening-kill / opening-duel-attempts."""
    attempts = func.sum(MatchPlayerStats.opening_duel_attempts)
    kills = func.sum(MatchPlayerStats.opening_kills)
    return case((attempts > 0, kills * 100.0 / attempts), else_=None)


def _survival_percent() -> ColumnElement[Any]:
    """Proxy KAST survival: ``1 - deaths/rounds_played``. Approximated
    because KAST's K/A/S/T components aren't separately stored."""
    rounds = _rounds_played_sum()
    deaths = func.sum(MatchPlayerStats.deaths)
    return case((rounds > 0, (1.0 - deaths * 1.0 / rounds) * 100.0), else_=None)


_METRICS: dict[LeaderboardMetric, MetricBuilder] = {
    "rating_hltv":              lambda: func.avg(MatchPlayerStats.rating_hltv),
    "kd_ratio":                 kd_ratio_pooled,
    "adr":                      lambda: func.avg(MatchPlayerStats.adr),
    "kast_percent":             lambda: func.avg(MatchPlayerStats.kast_percent),
    "headshot_percent":         lambda: func.avg(MatchPlayerStats.headshot_percent),
    "win_percent":              lambda: win_pct_expr(),
    "util_damage_per_round":    _util_damage_per_round,
    "clutches_won":             clutches_won_sum,
    "multi_kill_rounds":        multi_kill_rounds_sum,
    "opening_duel_win_percent": _opening_duel_win_percent,
    "first_kill_percent":       _first_kill_percent,
    "survival_percent":         _survival_percent,
}


def _leaderboard_metric_expr(metric: LeaderboardMetric) -> ColumnElement[Any]:
    builder = _METRICS.get(metric)
    if builder is None:
        raise ValueError(f"unknown leaderboard metric {metric!r}")
    return builder()


# ----------------------------------------------------------------- query


async def get_leaderboard(
    db: AsyncSession,
    *,
    metric: LeaderboardMetric,
    since: datetime | None,
    until: datetime | None,
    map_filter: list[str] | str | None,
    min_matches: int,
    friend_ids: list[int] | None = None,
    match_type: str | None = None,
    season_id: int | None = None,
) -> LeaderboardResponse:
    metric_expr = _leaderboard_metric_expr(metric)
    win = win_expr()

    conditions: list[ColumnElement[bool]] = [Player.is_friend.is_(True)]
    conditions.extend(match_window_filter(since, until))
    conditions.extend(match_type_filter(match_type))
    conditions.extend(inhouse_season_filter(season_id, match_type))
    accepted_maps = normalise_map_filter(map_filter)
    if accepted_maps:
        conditions.append(func.lower(Match.map).in_(accepted_maps))
    if friend_ids:
        conditions.append(Player.steam_id.in_(friend_ids))

    # enemies_flashed_per_round shares the same SUM/rounds shape used by
    # _util_damage_per_round above. Inlined here because no other call site
    # needs it.
    rounds_total = _rounds_played_sum()
    enemies_flashed_per_round = case(
        (rounds_total > 0, func.sum(MatchPlayerStats.enemies_flashed) * 1.0 / rounds_total),
        else_=None,
    )
    stmt = (
        select(
            Player.steam_id,
            Player.display_name,
            Player.alias,
            Player.avatar_url,
            func.count(func.distinct(Match.steam_match_id)).label("matches_played"),
            metric_expr.label("metric_value"),
            func.avg(MatchPlayerStats.rating_hltv).label("rating_hltv"),
            kd_ratio_pooled().label("kd_ratio"),
            func.avg(MatchPlayerStats.adr).label("adr"),
            func.avg(MatchPlayerStats.kast_percent).label("kast_percent"),
            func.avg(MatchPlayerStats.headshot_percent).label("headshot_percent"),
            _opening_duel_win_percent().label("opening_duel_win_percent"),
            _util_damage_per_round().label("util_damage_per_round"),
            enemies_flashed_per_round.label("enemies_flashed_per_round"),
            clutches_won_sum().label("clutches_won"),
            clutches_att_sum().label("clutches_attempted"),
            win_pct_expr(wins_sum_expr(win), losses_sum_expr(win)).label("win_percent"),
            func.max(Match.played_at).label("last_match_played_at"),
        )
        .select_from(Player)
        .outerjoin(MatchPlayer, MatchPlayer.steam_id == Player.steam_id)
        .outerjoin(Match, Match.steam_match_id == MatchPlayer.match_id)
        .outerjoin(
            MatchPlayerStats,
            (MatchPlayerStats.match_id == MatchPlayer.match_id)
            & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
        )
    )
    if inhouse_season_join_needed(season_id, match_type):
        stmt = stmt.outerjoin(
            InhouseLobby, InhouseLobby.match_id == Match.steam_match_id
        )
    stmt = (
        stmt.where(*conditions)
        .group_by(Player.steam_id)
        .having(func.count(func.distinct(Match.steam_match_id)) >= min_matches)
        .order_by(desc("metric_value").nulls_last())
    )
    rows = (await db.execute(stmt)).all()
    steam_ids = [int(r.steam_id) for r in rows]
    premier_ranks = await _premier_ranks_current(db, steam_ids)
    inhouse_ratings = await _inhouse_ratings_current(db, steam_ids, season_id)
    leaderboard_rows = [
        LeaderboardRow(
            rank=i + 1,
            steam_id=str(r.steam_id),
            display_name=r.display_name,
            alias=r.alias,
            avatar_url=r.avatar_url,
            matches_played=int(r.matches_played or 0),
            metric_value=float(r.metric_value) if r.metric_value is not None else None,
            rating_hltv=float(r.rating_hltv) if r.rating_hltv is not None else None,
            kd_ratio=float(r.kd_ratio) if r.kd_ratio is not None else None,
            adr=float(r.adr) if r.adr is not None else None,
            kast_percent=float(r.kast_percent) if r.kast_percent is not None else None,
            headshot_percent=float(r.headshot_percent) if r.headshot_percent is not None else None,
            opening_duel_win_percent=float(r.opening_duel_win_percent) if r.opening_duel_win_percent is not None else None,
            util_damage_per_round=float(r.util_damage_per_round) if r.util_damage_per_round is not None else None,
            enemies_flashed_per_round=float(r.enemies_flashed_per_round) if r.enemies_flashed_per_round is not None else None,
            clutches_won=int(r.clutches_won) if r.clutches_won is not None else None,
            clutches_attempted=int(r.clutches_attempted) if r.clutches_attempted is not None else None,
            win_percent=float(r.win_percent) if r.win_percent is not None else None,
            last_match_played_at=r.last_match_played_at,
            premier_rank_current=premier_ranks.get(int(r.steam_id)),
            inhouse_rating_current=inhouse_ratings.get(int(r.steam_id)),
        )
        for i, r in enumerate(rows)
    ]
    if isinstance(map_filter, str):
        echoed_maps: list[str] | None = [map_filter]
    elif map_filter:
        echoed_maps = list(map_filter)
    else:
        echoed_maps = None
    return LeaderboardResponse(
        metric=metric,
        since=since,
        until=until,
        maps=echoed_maps,
        min_matches=min_matches,
        friends=[str(s) for s in friend_ids] if friend_ids else None,
        rows=leaderboard_rows,
    )


async def _premier_ranks_current(
    db: AsyncSession,
    steam_ids: list[int],
) -> dict[int, int]:
    """Latest known Premier CS Rating per player across all their Premier matches.

    Lives outside the leaderboard's window/map filters — "current rating"
    is by definition all-time-latest. One PG ``DISTINCT ON`` does the
    per-player tail in a single round-trip; cheaper than a correlated
    subquery per row.
    """
    if not steam_ids:
        return {}
    stmt = (
        select(MatchPlayer.steam_id, MatchPlayer.premier_rank_after)
        .select_from(MatchPlayer)
        .join(Match, Match.steam_match_id == MatchPlayer.match_id)
        .where(MatchPlayer.steam_id.in_(steam_ids))
        .where(MatchPlayer.premier_rank_after.isnot(None))
        .where(Match.match_type == "premier")
        .order_by(MatchPlayer.steam_id, Match.played_at.desc())
        .distinct(MatchPlayer.steam_id)
    )
    out: dict[int, int] = {}
    for row in (await db.execute(stmt)).all():
        out[int(row.steam_id)] = int(row.premier_rank_after)
    return out


async def _inhouse_ratings_current(
    db: AsyncSession,
    steam_ids: list[int],
    season_id: int | None,
) -> dict[int, int]:
    """Current inhouse rating per player for ``season_id`` (or the active season).

    Returns ``{}`` when there are no inhouse seasons, when no season can be
    resolved, or when no rating rows exist for the requested players. The
    season fallback mirrors the topbar default — the players page passes a
    season_id explicitly when one is selected; we fill in the active season
    when it isn't.
    """
    if not steam_ids:
        return {}
    resolved_season_id = season_id
    if resolved_season_id is None:
        active = await get_active_season(db)
        if active is None:
            return {}
        resolved_season_id = active.id
    stmt = select(
        PlayerInhouseRating.player_steam_id, PlayerInhouseRating.rating
    ).where(
        PlayerInhouseRating.season_id == resolved_season_id,
        PlayerInhouseRating.player_steam_id.in_(steam_ids),
    )
    return {int(r.player_steam_id): int(r.rating) for r in (await db.execute(stmt)).all()}


__all__ = ["get_leaderboard"]
