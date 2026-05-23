"""Shared SQL expression helpers for the player-stats / leaderboard /
players-list service modules.

These three modules used to live in one 1700-line ``player_stats.py``
with the same SQL expression patterns hand-rebuilt 4+ times: wins/losses
counters off the ``case((win_expr == 1, 1), else_=0)`` template, the
``clutch_1v1_won + ... + clutch_1v5_won`` sum, the same-team alias join,
and the awpy ``de_`` map-prefix normalisation. Centralised here so the
service modules can stay focused on shape rather than column plumbing.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, case, func, or_

from app.models.inhouse_lobby import InhouseLobby
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.stats import MatchPlayerStats


def win_expr() -> ColumnElement[int | None]:
    """SQL expression: 1 if the player's row represents a win, 0 if loss,
    NULL if unknown (missing scores or tie).

    Scores can be NULL for unparsed matches; we return NULL there so
    callers can decide whether to count them. Ties also resolve to NULL
    so they don't inflate wins or losses.
    """
    total = Match.final_score_t + Match.final_score_ct
    return case(
        (
            (Match.final_score_t.is_(None))
            | (Match.final_score_ct.is_(None))
            | (MatchPlayer.team_score.is_(None)),
            None,
        ),
        (MatchPlayer.team_score * 2 > total, 1),
        (MatchPlayer.team_score * 2 < total, 0),
        else_=None,
    )


def wins_sum_expr(expr: ColumnElement[int | None] | None = None) -> ColumnElement[Any]:
    """``SUM(CASE WHEN win_expr = 1 THEN 1 ELSE 0 END)`` for wins."""
    e = expr if expr is not None else win_expr()
    return func.sum(case((e == 1, 1), else_=0))


def losses_sum_expr(expr: ColumnElement[int | None] | None = None) -> ColumnElement[Any]:
    """``SUM(CASE WHEN win_expr = 0 THEN 1 ELSE 0 END)``."""
    e = expr if expr is not None else win_expr()
    return func.sum(case((e == 0, 1), else_=0))


def win_pct_expr(
    wins: ColumnElement[Any] | None = None,
    losses: ColumnElement[Any] | None = None,
) -> ColumnElement[Any]:
    """``wins * 100.0 / decided`` (NULL when decided is 0).

    Both arguments default to ``wins_sum_expr()``/``losses_sum_expr()``,
    so the common call is just ``win_pct_expr()``.
    """
    w = wins if wins is not None else wins_sum_expr()
    decided = w + (losses if losses is not None else losses_sum_expr())
    return case((decided > 0, w * 100.0 / decided), else_=None)


# Clutch / multi-kill aggregates -------------------------------------------

_CLUTCH_WON_COLS = (
    MatchPlayerStats.clutch_1v1_won,
    MatchPlayerStats.clutch_1v2_won,
    MatchPlayerStats.clutch_1v3_won,
    MatchPlayerStats.clutch_1v4_won,
    MatchPlayerStats.clutch_1v5_won,
)


def clutches_won_sum() -> ColumnElement[Any]:
    """``SUM(clutch_1v1_won + ... + clutch_1v5_won)``."""
    expr: Any = _CLUTCH_WON_COLS[0]
    for c in _CLUTCH_WON_COLS[1:]:
        expr = expr + c
    return func.sum(expr)


_CLUTCH_ATT_COLS = (
    MatchPlayerStats.clutch_1v1_att,
    MatchPlayerStats.clutch_1v2_att,
    MatchPlayerStats.clutch_1v3_att,
    MatchPlayerStats.clutch_1v4_att,
    MatchPlayerStats.clutch_1v5_att,
)


def clutches_att_sum() -> ColumnElement[Any]:
    """``SUM(clutch_1v1_att + ... + clutch_1v5_att)`` — total clutch attempts."""
    expr: Any = _CLUTCH_ATT_COLS[0]
    for c in _CLUTCH_ATT_COLS[1:]:
        expr = expr + c
    return func.sum(expr)


def multi_kill_rounds_sum() -> ColumnElement[Any]:
    """``SUM(multi_3k + multi_4k + multi_5k)`` — 3K+ rounds."""
    return func.sum(
        MatchPlayerStats.multi_3k
        + MatchPlayerStats.multi_4k
        + MatchPlayerStats.multi_5k
    )


def kd_ratio_pooled() -> ColumnElement[Any]:
    """Pooled (round-weighted) K/D across the window.

    ``SUM(kills) * 1.0 / SUM(deaths)``, NULL when SUM(deaths) is 0. Pooled
    rather than ``AVG(kd_ratio)`` so the aggregate has a clean verbal
    meaning ("X kills per Y deaths") and so per-side splits and the overall
    number agree arithmetically — ``AVG`` of per-match ratios is biased
    upward by the asymmetry of the ratio function.
    """
    deaths = func.sum(MatchPlayerStats.deaths)
    kills = func.sum(MatchPlayerStats.kills)
    return case((deaths > 0, kills * 1.0 / deaths), else_=None)


# Time-window filters ------------------------------------------------------


def match_window_filter(
    since: datetime | None, until: datetime | None
) -> list[ColumnElement[bool]]:
    """``[Match.played_at >= since, Match.played_at < until]``, omitting
    open-ended bounds.

    ``since`` is inclusive (``>=``); ``until`` is exclusive (``<``). The
    convention matches how the API surfaces the date filter — a window
    of ``[d1, d2)`` makes back-to-back days non-overlapping.
    """
    conditions: list[ColumnElement[bool]] = []
    if since is not None:
        conditions.append(Match.played_at >= since)
    if until is not None:
        conditions.append(Match.played_at < until)
    return conditions


def player_match_filter(
    steam_id: int,
    since: datetime | None,
    until: datetime | None,
) -> list[ColumnElement[bool]]:
    """Base WHERE for queries scoped to one player's matches inside a window."""
    return [MatchPlayer.steam_id == steam_id, *match_window_filter(since, until)]


# Match-type filter -------------------------------------------------------


def match_type_filter(match_type: str | None) -> list[ColumnElement[bool]]:
    """Return the WHERE list scoping queries to a single match_type, or [] for "all".

    ``match_type=None`` and ``match_type="all"`` both mean "no filter".
    The accepted values mirror the strings in ``matches.match_type``:
    ``premier`` / ``competitive`` / ``wingman`` / ``inhouse``.
    """
    if not match_type or match_type == "all":
        return []
    return [Match.match_type == match_type]


# Inhouse season filter ----------------------------------------------------


def inhouse_season_join_needed(season_id: int | None, match_type: str | None) -> bool:
    """Should the caller LEFT JOIN ``inhouse_lobbies`` for the season filter?

    No when there's nothing to filter (``season_id`` is None) or the
    scope can't include inhouse rows (``match_type='premier'``).
    """
    if season_id is None:
        return False
    if match_type == "premier":
        return False
    return True


def inhouse_season_filter(
    season_id: int | None, match_type: str | None
) -> list[ColumnElement[bool]]:
    """WHERE conditions constraining inhouse-typed matches to a single season.

    Callers must have already joined ``InhouseLobby`` via
    ``Match.steam_match_id == InhouseLobby.match_id`` (see
    :func:`inhouse_season_join_needed`).

    * ``season_id=None`` → ``[]`` (no constraint).
    * ``match_type='premier'`` → ``[]`` (premier rows have no lobby join).
    * ``match_type='inhouse'`` → strict equality on ``season_id``.
    * ``match_type='all'`` or ``None`` → leave non-inhouse rows alone, only
      constrain rows that actually came from an inhouse lobby. We compare
      against ``Match.match_type`` rather than ``InhouseLobby.match_id IS
      NOT NULL`` so the OR short-circuits cleanly on the primary table.
    """
    if season_id is None or match_type == "premier":
        return []
    if match_type == "inhouse":
        return [InhouseLobby.season_id == season_id]
    return [or_(Match.match_type != "inhouse", InhouseLobby.season_id == season_id)]


# Map filter ---------------------------------------------------------------


def normalise_map_filter(map_filter: list[str] | str | None) -> list[str] | None:
    """Accept either ``"mirage"`` or ``"de_mirage"``, single or list; return
    every accepted spelling lowercased + with both ``de_``-prefixed and
    bare forms so the caller can do ``func.lower(Match.map).in_(...)``.

    Returns ``None`` when the filter resolves to nothing (caller should
    skip applying the filter).
    """
    if not map_filter:
        return None
    slugs = [map_filter] if isinstance(map_filter, str) else list(map_filter)
    accepted: list[str] = []
    for s in slugs:
        if not s:
            continue
        norm = s.lower().removeprefix("de_")
        accepted.append(norm)
        accepted.append(f"de_{norm}")
    return accepted or None


# Same-team alias join helper ---------------------------------------------


def same_team_alias_join(
    *, me_steam_id: int
) -> tuple[Any, Any]:
    """Build the (me, other) ``match_players`` aliases used to find which
    teammates a friend played alongside.

    Same starting side ⇒ same team across the halftime + OT side-swap
    chain (their ``team_score`` always corresponds to the same team).
    Callers join via ``other_mp.c.match_id == me_mp.c.match_id`` and
    ``other_mp.c.side_start == me_mp.c.side_start``.
    """
    me = MatchPlayer.__table__.alias(f"me_mp_{me_steam_id}")
    other = MatchPlayer.__table__.alias(f"other_mp_{me_steam_id}")
    return me, other


# Generic small helpers ---------------------------------------------------


def percent(numerator: int, denominator: int) -> float | None:
    """``numerator / denominator * 100``, or None when denominator is 0."""
    if not denominator:
        return None
    return numerator / denominator * 100.0


__all__ = [
    "clutches_att_sum",
    "clutches_won_sum",
    "inhouse_season_filter",
    "inhouse_season_join_needed",
    "kd_ratio_pooled",
    "losses_sum_expr",
    "match_type_filter",
    "match_window_filter",
    "multi_kill_rounds_sum",
    "normalise_map_filter",
    "percent",
    "player_match_filter",
    "same_team_alias_join",
    "win_expr",
    "win_pct_expr",
    "wins_sum_expr",
]
