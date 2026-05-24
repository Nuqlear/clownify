"""Synergy page — pair chemistry across the friend group.

Where ``services.records`` ranks individual players, this ranks *pairs*.
Two flavours of metric:

* **Symmetric** (``{A, B}``) — win rate and matches together. Built from
  ``match_players`` via the same-team self-join (same ``side_start`` ⇒ same
  team across the halftime/OT swap chain, see ``_sqlx.same_team_alias_join``).
  One grouped query feeds best win rate, worst win rate and most-played
  together; we derive all three in Python (cheaper than three HAVING passes
  on a friend-group-sized set, same trick as ``records._streak_section``).

* **Directional** (``A ➜ B``) — A did something to/for B. Friendly fire
  (team flashes, blind seconds, team damage, team kills) and refrag-style
  help (kill assists). Each is a grouped query over the relevant event
  table, keyed by the (actor, target) pair, with a same-team check via two
  ``match_players`` aliases. Friendly-fire metrics assume friendly fire is
  enabled on the server; team flashes always exist regardless.

Every section honours the same filter axes as records/leaderboard: date
window, map multiselect, match-type pill, inhouse season, friend subset.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Sequence

from sqlalchemy import (
    BigInteger,
    Boolean,
    ColumnElement,
    Float,
    case,
    cast,
    column,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.event import Damage, Flash, Kill
from app.models.inhouse_lobby import InhouseLobby
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.schemas.synergy import (
    SynergyHolder,
    SynergyPlayer,
    SynergyRecord,
    SynergyResponse,
    SynergySection,
)
from app.services._sqlx import (
    inhouse_season_filter,
    inhouse_season_join_needed,
    losses_sum_expr,
    match_type_filter,
    match_window_filter,
    normalise_map_filter,
    wins_sum_expr,
)

# How many pairs to surface per record, and the floor on matches-together
# before a pair is trustworthy enough to rank. Every metric is a *rate*
# (win %, or per-match counts) so a pair that simply played more games
# can't climb the board on volume alone — the floor guards small samples.
SYNERGY_TOP_N = 5
MIN_MATCHES_TOGETHER = 3

# Predicate factory: scope a query to a friend subset on both players of the
# pair. Returns [] when no subset is requested.
FriendScope = Callable[[Any, Any], list[ColumnElement[bool]]]

# matches-together count per unordered pair, the denominator for every rate.
PairCount = dict[frozenset[int], int]


def _matches(n: int) -> str:
    return "1 match" if n == 1 else f"{n} matches"


def _matches_together_map(rows: Sequence[Any]) -> PairCount:
    """Build {frozenset(a, b): matches_together} from the win-rate rows.

    Both directions of a directional metric (A→B, B→A) divide by the same
    games-as-teammates count, so the rate is symmetric in its denominator.
    """
    return {frozenset({int(r.a_id), int(r.b_id)}): int(r.matches or 0) for r in rows}


def _player(row: Any, prefix: str) -> SynergyPlayer:
    return SynergyPlayer(
        steam_id=str(getattr(row, f"{prefix}_id")),
        display_name=getattr(row, f"{prefix}_name"),
        alias=getattr(row, f"{prefix}_alias"),
        avatar_url=getattr(row, f"{prefix}_avatar"),
    )


# --------------------------------------------------------------- symmetric


def _winrate_section_records(
    rows: Sequence[Any],
) -> tuple[SynergyRecord, SynergyRecord]:
    """Derive best/worst win-rate records from one grouped pull.

    Each row carries matches/wins/losses for an unordered pair. Both records
    gate on :data:`MIN_MATCHES_FOR_WINRATE` and on having a decided result.
    """

    def _holder(rank: int, row: Any, value: float, display: str, detail: str) -> SynergyHolder:
        return SynergyHolder(
            rank=rank,
            player_a=_player(row, "a"),
            player_b=_player(row, "b"),
            value=value,
            value_display=display,
            detail=detail,
        )

    # win-rate pool: enough shared matches + a decided record
    rated: list[tuple[float, int, int, int, Any]] = []
    for r in rows:
        wins = int(r.wins or 0)
        losses = int(r.losses or 0)
        decided = wins + losses
        matches = int(r.matches or 0)
        if matches >= MIN_MATCHES_TOGETHER and decided > 0:
            rated.append((wins / decided * 100.0, matches, wins, losses, r))

    def _winrate_holders(pool: list[tuple[float, int, int, int, Any]]) -> list[SynergyHolder]:
        return [
            _holder(
                i + 1,
                r,
                pct,
                f"{pct:.0f}%",
                f"{_matches(matches)} · {wins}-{losses}",
            )
            for i, (pct, matches, wins, losses, r) in enumerate(pool[:SYNERGY_TOP_N])
        ]

    best_pool = sorted(rated, key=lambda t: t[0], reverse=True)
    worst_pool = sorted(rated, key=lambda t: t[0])

    best = SynergyRecord(
        key="best_win_rate",
        label="Best win rate together",
        unit="%",
        direction="max",
        holders=_winrate_holders(best_pool),
    )
    worst = SynergyRecord(
        key="worst_win_rate",
        label="Worst win rate together",
        unit="%",
        direction="min",
        holders=_winrate_holders(worst_pool),
    )
    return best, worst


async def _winrate_rows(
    db: AsyncSession,
    *,
    match_conditions: list[ColumnElement[bool]],
    friend_scope: FriendScope,
    join_inhouse: bool,
) -> Sequence[Any]:
    """One row per unordered friend pair: matches/wins/losses together."""
    me = MatchPlayer.__table__.alias("me_mp")
    other = MatchPlayer.__table__.alias("other_mp")
    pa = aliased(Player)
    pb = aliased(Player)

    # win_expr rebuilt against the aliased me.team_score (same shape as
    # _sqlx.win_expr / player_profile._player_synergy).
    win = case(
        (
            (Match.final_score_t.is_(None))
            | (Match.final_score_ct.is_(None))
            | (me.c.team_score.is_(None)),
            None,
        ),
        (me.c.team_score * 2 > Match.final_score_t + Match.final_score_ct, 1),
        (me.c.team_score * 2 < Match.final_score_t + Match.final_score_ct, 0),
        else_=None,
    )

    stmt = (
        select(
            me.c.steam_id.label("a_id"),
            other.c.steam_id.label("b_id"),
            pa.display_name.label("a_name"),
            pa.alias.label("a_alias"),
            pa.avatar_url.label("a_avatar"),
            pb.display_name.label("b_name"),
            pb.alias.label("b_alias"),
            pb.avatar_url.label("b_avatar"),
            func.count(func.distinct(Match.steam_match_id)).label("matches"),
            wins_sum_expr(win).label("wins"),
            losses_sum_expr(win).label("losses"),
        )
        .select_from(me)
        .join(Match, Match.steam_match_id == me.c.match_id)
        .join(
            other,
            (other.c.match_id == me.c.match_id)
            & (other.c.side_start == me.c.side_start)
            & (other.c.steam_id > me.c.steam_id),  # unordered: one row per {A,B}
        )
        .join(pa, pa.steam_id == me.c.steam_id)
        .join(pb, pb.steam_id == other.c.steam_id)
    )
    if join_inhouse:
        stmt = stmt.outerjoin(InhouseLobby, InhouseLobby.match_id == Match.steam_match_id)
    stmt = stmt.where(
        pa.is_friend.is_(True),
        pb.is_friend.is_(True),
        *match_conditions,
        *friend_scope(pa, pb),
    ).group_by(
        me.c.steam_id,
        other.c.steam_id,
        pa.display_name,
        pa.alias,
        pa.avatar_url,
        pb.display_name,
        pb.alias,
        pb.avatar_url,
    )
    return (await db.execute(stmt)).all()


# --------------------------------------------------------------- directional


async def _directional_event_record(
    db: AsyncSession,
    *,
    key: str,
    label: str,
    unit: str,
    actor_col: Any,
    target_col: Any,
    match_id_col: Any,
    value_expr: ColumnElement[Any],
    rate_display: Callable[[float], str],
    detail: Callable[[float, int], str | None],
    matches_together: PairCount,
    match_conditions: list[ColumnElement[bool]],
    friend_scope: FriendScope,
    join_inhouse: bool,
    extra: Sequence[ColumnElement[bool]] = (),
) -> SynergyRecord:
    """Rank (actor ➜ target) friend pairs by a *per-match rate* over an event
    table: ``SUM/COUNT(value_expr)`` divided by the pair's games-as-teammates.

    A same-team check (two ``match_players`` aliases sharing ``side_start``)
    keeps friendly fire / refrag pairings to genuine teammates. Pairs below
    :data:`MIN_MATCHES_TOGETHER` are dropped so a one-game fluke can't top the
    board. ``value_expr`` is COUNT(*) for tallies or SUM(col) for magnitudes.
    """
    pa = aliased(Player)
    pb = aliased(Player)
    mp_a = MatchPlayer.__table__.alias("mp_a")
    mp_b = MatchPlayer.__table__.alias("mp_b")

    stmt = (
        select(
            actor_col.label("a_id"),
            target_col.label("b_id"),
            pa.display_name.label("a_name"),
            pa.alias.label("a_alias"),
            pa.avatar_url.label("a_avatar"),
            pb.display_name.label("b_name"),
            pb.alias.label("b_alias"),
            pb.avatar_url.label("b_avatar"),
            value_expr.label("value"),
        )
        .join(Match, Match.steam_match_id == match_id_col)
        .join(mp_a, (mp_a.c.match_id == match_id_col) & (mp_a.c.steam_id == actor_col))
        .join(mp_b, (mp_b.c.match_id == match_id_col) & (mp_b.c.steam_id == target_col))
        .join(pa, pa.steam_id == actor_col)
        .join(pb, pb.steam_id == target_col)
    )
    if join_inhouse:
        stmt = stmt.outerjoin(InhouseLobby, InhouseLobby.match_id == Match.steam_match_id)
    stmt = stmt.where(
        mp_a.c.side_start == mp_b.c.side_start,  # genuine teammates
        actor_col.isnot(None),
        target_col.isnot(None),
        actor_col != target_col,
        pa.is_friend.is_(True),
        pb.is_friend.is_(True),
        *match_conditions,
        *friend_scope(pa, pb),
        *extra,
    ).group_by(
        actor_col,
        target_col,
        pa.display_name,
        pa.alias,
        pa.avatar_url,
        pb.display_name,
        pb.alias,
        pb.avatar_url,
    )
    rows = (await db.execute(stmt)).all()
    holders = _rank_by_rate(
        rows,
        total_fn=lambda r: float(r.value or 0),
        matches_together=matches_together,
        rate_display=rate_display,
        detail=detail,
    )
    return SynergyRecord(
        key=key, label=label, unit=unit, direction="max", directional=True, holders=holders
    )


def _rank_by_rate(
    rows: Sequence[Any],
    *,
    total_fn: Callable[[Any], float],
    matches_together: PairCount,
    rate_display: Callable[[float], str],
    detail: Callable[[float, int], str | None],
) -> list[SynergyHolder]:
    """Turn raw per-pair totals into per-match rates, gate small samples, rank.

    Each row needs ``a_id``/``b_id`` (+ the name columns); ``total_fn`` reads
    its raw magnitude. The denominator is the pair's matches-together, NOT the
    matches in which the event happened — so "rarely, but every game" beats
    "a burst in one of many games".
    """
    ranked: list[tuple[float, float, int, Any]] = []
    for r in rows:
        total = total_fn(r)
        if total <= 0:
            continue
        m = matches_together.get(frozenset({int(r.a_id), int(r.b_id)}), 0)
        if m < MIN_MATCHES_TOGETHER:
            continue
        ranked.append((total / m, total, m, r))
    ranked.sort(key=lambda t: t[0], reverse=True)
    return [
        SynergyHolder(
            rank=i + 1,
            player_a=_player(r, "a"),
            player_b=_player(r, "b"),
            value=rate,
            value_display=rate_display(rate),
            detail=detail(total, m),
        )
        for i, (rate, total, m, r) in enumerate(ranked[:SYNERGY_TOP_N])
    ]


async def _flash_records(
    db: AsyncSession,
    *,
    matches_together: PairCount,
    match_conditions: list[ColumnElement[bool]],
    friend_scope: FriendScope,
    join_inhouse: bool,
) -> tuple[SynergyRecord, SynergyRecord]:
    """Team flashes per match + teammate blind-time per match, both from one
    grouped pull keyed by (thrower ➜ blinded teammate).

    ``flashes.affected_players`` is a JSONB array of
    ``{steam_id, is_teammate, blind_duration_seconds}``; we unnest it and keep
    teammate rows only. Both records are per-match rates over the pair's
    games-together (see :func:`_rank_by_rate`).
    """
    pa = aliased(Player)
    pb = aliased(Player)
    ap = func.jsonb_array_elements(Flash.affected_players).table_valued(
        column("value", JSONB), joins_implicitly=True
    )
    blinds = (
        select(
            Flash.match_id.label("match_id"),
            Flash.thrower_steam_id.label("thrower"),
            cast(ap.c.value["steam_id"].astext, BigInteger).label("blinded"),
            cast(ap.c.value["is_teammate"].astext, Boolean).label("is_teammate"),
            cast(ap.c.value["blind_duration_seconds"].astext, Float).label("blind"),
        )
        .select_from(Flash)
        .where(Flash.affected_players.isnot(None), Flash.thrower_steam_id.isnot(None))
        .subquery("flash_blinds")
    )

    stmt = (
        select(
            blinds.c.thrower.label("a_id"),
            blinds.c.blinded.label("b_id"),
            pa.display_name.label("a_name"),
            pa.alias.label("a_alias"),
            pa.avatar_url.label("a_avatar"),
            pb.display_name.label("b_name"),
            pb.alias.label("b_alias"),
            pb.avatar_url.label("b_avatar"),
            func.count().label("flashes"),
            func.sum(blinds.c.blind).label("blind_seconds"),
            func.count(func.distinct(blinds.c.match_id)).label("matches"),
        )
        .select_from(blinds)
        .join(Match, Match.steam_match_id == blinds.c.match_id)
        .join(pa, pa.steam_id == blinds.c.thrower)
        .join(pb, pb.steam_id == blinds.c.blinded)
    )
    if join_inhouse:
        stmt = stmt.outerjoin(InhouseLobby, InhouseLobby.match_id == Match.steam_match_id)
    stmt = stmt.where(
        blinds.c.is_teammate.is_(True),
        blinds.c.thrower != blinds.c.blinded,
        pa.is_friend.is_(True),
        pb.is_friend.is_(True),
        *match_conditions,
        *friend_scope(pa, pb),
    ).group_by(
        blinds.c.thrower,
        blinds.c.blinded,
        pa.display_name,
        pa.alias,
        pa.avatar_url,
        pb.display_name,
        pb.alias,
        pb.avatar_url,
    )
    rows = (await db.execute(stmt)).all()

    count_holders = _rank_by_rate(
        rows,
        total_fn=lambda r: float(int(r.flashes or 0)),
        matches_together=matches_together,
        rate_display=lambda rate: f"{rate:.1f}/match",
        detail=lambda total, m: f"{int(total)} flashes in {_matches(m)}",
    )
    blind_holders = _rank_by_rate(
        rows,
        total_fn=lambda r: float(r.blind_seconds or 0),
        matches_together=matches_together,
        rate_display=lambda rate: f"{rate:.1f}s/match",
        detail=lambda total, m: f"{total:.0f}s over {_matches(m)}",
    )

    team_flashes = SynergyRecord(
        key="most_team_flashes",
        label="Teammate flashes",
        unit="/match",
        direction="max",
        directional=True,
        holders=count_holders,
    )
    blind_time = SynergyRecord(
        key="most_teammate_blind_time",
        label="Teammate blind time",
        unit="/match",
        direction="max",
        directional=True,
        holders=blind_holders,
    )
    return team_flashes, blind_time


# --------------------------------------------------------------- orchestrator


async def get_synergy(
    db: AsyncSession,
    *,
    since: datetime | None,
    until: datetime | None,
    map_filter: list[str] | str | None,
    match_type: str | None = None,
    season_id: int | None = None,
    friend_ids: list[int] | None = None,
) -> SynergyResponse:
    match_conditions: list[ColumnElement[bool]] = []
    match_conditions.extend(match_window_filter(since, until))
    match_conditions.extend(match_type_filter(match_type))
    accepted_maps = normalise_map_filter(map_filter)
    if accepted_maps:
        match_conditions.append(func.lower(Match.map).in_(accepted_maps))
    # inhouse-season scoping reuses the records/leaderboard helpers; the join
    # is conditional so premier-only scopes skip the LEFT JOIN entirely.
    match_conditions.extend(inhouse_season_filter(season_id, match_type))
    join_inhouse = inhouse_season_join_needed(season_id, match_type)

    def friend_scope(pa: Any, pb: Any) -> list[ColumnElement[bool]]:
        if friend_ids:
            return [pa.steam_id.in_(friend_ids), pb.steam_id.in_(friend_ids)]
        return []

    # --- symmetric: win rate + matches together ---
    wr_rows = await _winrate_rows(
        db, match_conditions=match_conditions, friend_scope=friend_scope, join_inhouse=join_inhouse
    )
    best_wr, worst_wr = _winrate_section_records(wr_rows)
    # Games-as-teammates per pair — the denominator for every per-match rate.
    matches_together = _matches_together_map(wr_rows)

    # --- directional good: kill assists for a teammate ---
    assists = await _directional_event_record(
        db,
        key="most_assists",
        label="Assists for a teammate",
        unit="/match",
        actor_col=Kill.assister_steam_id,
        target_col=Kill.killer_steam_id,
        match_id_col=Kill.match_id,
        value_expr=func.count(),
        rate_display=lambda rate: f"{rate:.1f}/match",
        detail=lambda total, m: f"{int(total)} in {_matches(m)}",
        matches_together=matches_together,
        match_conditions=match_conditions,
        friend_scope=friend_scope,
        join_inhouse=join_inhouse,
    )

    # --- directional bad: friendly fire ---
    team_flashes, blind_time = await _flash_records(
        db,
        matches_together=matches_together,
        match_conditions=match_conditions,
        friend_scope=friend_scope,
        join_inhouse=join_inhouse,
    )
    team_damage = await _directional_event_record(
        db,
        key="most_team_damage",
        label="Team damage",
        unit="/match",
        actor_col=Damage.attacker_steam_id,
        target_col=Damage.victim_steam_id,
        match_id_col=Damage.match_id,
        value_expr=func.sum(Damage.damage),
        rate_display=lambda rate: f"{rate:.0f}/match",
        detail=lambda total, m: f"{int(total)} dmg over {_matches(m)}",
        matches_together=matches_together,
        match_conditions=match_conditions,
        friend_scope=friend_scope,
        join_inhouse=join_inhouse,
    )
    teamkills = await _directional_event_record(
        db,
        key="most_teamkills",
        label="Team kills",
        unit="/match",
        actor_col=Kill.killer_steam_id,
        target_col=Kill.victim_steam_id,
        match_id_col=Kill.match_id,
        value_expr=func.count(),
        rate_display=lambda rate: f"{rate:.2f}/match",
        detail=lambda total, m: f"{int(total)} in {_matches(m)}",
        matches_together=matches_together,
        match_conditions=match_conditions,
        friend_scope=friend_scope,
        join_inhouse=join_inhouse,
    )

    duos = SynergySection(
        key="duos",
        label="Duos That Click",
        records=[r for r in (best_wr, assists) if r.holders],
    )
    friendly_fire = SynergySection(
        key="friendly_fire",
        label="Friendly Fire",
        records=[
            r for r in (team_flashes, blind_time, team_damage, teamkills, worst_wr) if r.holders
        ],
    )
    sections = [s for s in (duos, friendly_fire) if s.records]

    echoed_maps: list[str] | None
    if isinstance(map_filter, str):
        echoed_maps = [map_filter]
    elif map_filter:
        echoed_maps = list(map_filter)
    else:
        echoed_maps = None

    return SynergyResponse(
        since=since,
        until=until,
        maps=echoed_maps,
        match_type=match_type,
        season_id=season_id,
        sections=sections,
    )


__all__ = ["get_synergy"]
