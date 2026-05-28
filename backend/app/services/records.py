"""Records page — single-match peaks, lifetime totals, streaks, inhouse rating
extremes.

Where the leaderboard ranks *averages*, records rank *peaks*. The bulk of
the page is single-match records: for a given stat column, find the
match-player row with the max (or min, for the lowlight wall) value across
the filtered set. These are registry-driven (:data:`HALL_OF_FAME`,
:data:`SIDE_SPLITS`, :data:`LOWLIGHTS`) so adding a record is one
:class:`MatchRecordDef` entry — same Strategy-registry shape as
``services.leaderboard``.

A few sections don't fit the per-match shape and have bespoke queries:

* **Lifetime totals** — ``GROUP BY player`` aggregates (:data:`LIFETIME`).
* **Inhouse rating** — per-match deltas + per-player peak/trough/swing over
  ``inhouse_rating_history``.
* **Streaks** — win/loss runs and play-cadence, computed in Python over each
  friend's match timeline (gaps-and-islands is clearer in Python than SQL
  for a friend-group-sized dataset).

Every section honours the same filter axes as the leaderboard: date window,
map multiselect, match-type pill, and inhouse season.

Perf note: single-match records run one query each (~32 round-trips for a
full page). That's fine at friend-group scale; if it ever bites, the
top_n=1 ``max`` records collapse into one ``UNION ALL`` with a per-record
tag.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from sqlalchemy import ColumnElement, case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inhouse_lobby import InhouseLobby
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.player_skin import PlayerSkin
from app.models.stats import MatchPlayerStats
from app.schemas.records import Record, RecordHolder, RecordSection, RecordsResponse
from app.services._sqlx import (
    clutches_won_sum,
    inhouse_season_filter,
    inhouse_season_join_needed,
    match_type_filter,
    match_window_filter,
    normalise_map_filter,
    win_expr,
    wins_sum_expr,
)
from app.services.match_votes import resolve_awards_for_matches

# --------------------------------------------------------------- formatting


def _format(value: float, unit: str | None, decimals: int) -> str:
    """Render a raw value as a display string per its unit + precision."""
    num = f"{value:.{decimals}f}" if decimals > 0 else f"{int(round(value))}"
    if unit is None:
        return num
    if unit == "%":
        return f"{num}%"
    return f"{num} {unit}"


def _fmt_clutch(value: float) -> str:
    return f"1v{int(value)} clutch"


def _fmt_elo(value: float) -> str:
    return f"{int(value)} elo"


def _fmt_coins(dollars: float) -> str:
    """Currency display — mirrors the frontend ``fmtCoins`` (grouped, 2 dp).

    ``player_skin.price`` is in integer USD cents; the caller divides by 100
    before handing the value here.
    """
    return f"{dollars:,.2f}"


# --------------------------------------------------------------- registries


@dataclass(frozen=True)
class MatchRecordDef:
    """A single-match record: rank match-player rows by ``value``.

    ``min_rounds`` gates rate-based stats (ADR, rating, %) so a 3-round
    abandon can't top the chart. ``extra`` adds a qualifying predicate
    (e.g. a minimum sample of kills behind a headshot %). ``fmt`` overrides
    the unit/decimals formatter for special displays (clutch tier).
    """

    key: str
    label: str
    # SQL expression to rank by — a mapped column (InstrumentedAttribute) or
    # a computed expression (case(...)). Typed Any because SQLAlchemy's mapped
    # columns aren't statically a ColumnElement subtype under the mypy plugin.
    value: Any
    direction: str = "max"  # "max" | "min"
    top_n: int = 1
    unit: str | None = None
    decimals: int = 0
    min_rounds: int = 0
    extra: ColumnElement[bool] | None = None
    fmt: Callable[[float], str] | None = None


_S = MatchPlayerStats

# Greatest clutch tier won in a match: 5 if a 1v5 was won, else 4, … else 0.
_CLUTCH_TIER = case(
    (_S.clutch_1v5_won > 0, 5),
    (_S.clutch_1v4_won > 0, 4),
    (_S.clutch_1v3_won > 0, 3),
    (_S.clutch_1v2_won > 0, 2),
    (_S.clutch_1v1_won > 0, 1),
    else_=0,
)

# Total clutches won in a match across all 1vN buckets (per-row sum, NOT the
# aggregate clutches_won_sum used by the leaderboard).
_CLUTCHES_WON = (
    _S.clutch_1v1_won
    + _S.clutch_1v2_won
    + _S.clutch_1v3_won
    + _S.clutch_1v4_won
    + _S.clutch_1v5_won
)

HALL_OF_FAME: list[MatchRecordDef] = [
    MatchRecordDef("most_kills", "Most kills", _S.kills, unit="kills"),
    MatchRecordDef("most_assists", "Most assists", _S.assists, unit="assists"),
    MatchRecordDef("most_damage", "Most damage", _S.damage_dealt, unit="dmg"),
    MatchRecordDef("highest_adr", "Highest ADR", _S.adr, decimals=1, unit="ADR", min_rounds=10),
    MatchRecordDef(
        "highest_rating", "Highest HLTV rating", _S.rating_hltv, decimals=2, min_rounds=10
    ),
    MatchRecordDef(
        "highest_hs_percent",
        "Highest HS%",
        _S.headshot_percent,
        unit="%",
        min_rounds=10,
        extra=_S.kills >= 10,
    ),
    MatchRecordDef("highest_kast", "Highest KAST", _S.kast_percent, unit="%", min_rounds=10),
    MatchRecordDef(
        "highest_trade_percent", "Highest trade%", _S.trade_percent, unit="%", min_rounds=10
    ),
    MatchRecordDef("most_trade_kills", "Most trade kills", _S.trade_kills, unit="trade kills"),
    MatchRecordDef(
        "most_clutches_won", "Most clutches won", _CLUTCHES_WON, unit="clutches", top_n=3
    ),
    MatchRecordDef("most_aces", "Most aces (5K)", _S.multi_5k, unit="aces", top_n=3),
    MatchRecordDef("most_quad_kills", "Most 4Ks", _S.multi_4k, unit="4Ks", top_n=3),
    MatchRecordDef(
        "highest_clutch",
        "Highest clutch won",
        _CLUTCH_TIER,
        top_n=3,
        extra=(_S.clutch_1v3_won + _S.clutch_1v4_won + _S.clutch_1v5_won) > 0,
        fmt=_fmt_clutch,
    ),
    MatchRecordDef("most_opening_kills", "Most opening kills", _S.opening_kills, unit="entries"),
    MatchRecordDef(
        "most_wallbang_kills", "Most wallbang kills", _S.wallbang_kills, unit="wallbangs"
    ),
    MatchRecordDef(
        "most_no_scope_kills", "Most no-scope kills", _S.no_scope_kills, unit="no-scopes"
    ),
    MatchRecordDef("most_knife_kills", "Most knife kills", _S.knife_kills, unit="knife kills"),
    MatchRecordDef("most_smoke_kills", "Most smoke kills", _S.smoke_kills, unit="smoke kills"),
    MatchRecordDef(
        "most_util_damage", "Most utility damage", _S.util_damage_total, unit="util dmg"
    ),
    MatchRecordDef(
        "most_flash_assists", "Most flash assists", _S.flash_assist_count, unit="assists"
    ),
    MatchRecordDef(
        "most_enemies_flashed", "Most enemies blinded", _S.enemies_flashed, unit="blinds"
    ),
    MatchRecordDef(
        "highest_flash_duration",
        "Most blind time dealt",
        _S.flash_duration_delivered_sec,
        decimals=1,
        unit="s",
    ),
    MatchRecordDef("most_molotov_damage", "Most fire damage", _S.molotov_damage, unit="fire dmg"),
    MatchRecordDef("most_he_damage", "Most HE damage", _S.he_damage, unit="HE dmg"),
    # NOTE: "Best smoke effectiveness" (smoke_effectiveness_percent) and "Most
    # saves" (saves) are intentionally absent — neither column is ever
    # populated by the parser (smoke_effectiveness_percent is always NULL,
    # saves always 0). They'd render as permanently "unclaimed". Re-add once
    # the economy/utility computers actually compute them.
    MatchRecordDef(
        "most_weapons_dropped",
        "Most weapons gifted",
        _S.weapons_dropped_to_teammates,
        unit="drops",
    ),
    MatchRecordDef(
        "most_defuse_kits",
        "Most rounds with a kit",
        _S.defuse_kit_rounds,
        unit="rounds",
    ),
]

SIDE_SPLITS: list[MatchRecordDef] = [
    MatchRecordDef("most_t_side_kills", "Most T-side kills", _S.t_kills, unit="T kills"),
    MatchRecordDef("most_ct_side_kills", "Most CT-side kills", _S.ct_kills, unit="CT kills"),
    MatchRecordDef("best_pistol_round", "Most pistol-round kills", _S.kd_pistol_k, unit="kills"),
    MatchRecordDef("best_eco_buster", "Most anti-eco kills", _S.kd_anti_eco_k, unit="kills"),
]

LOWLIGHTS: list[MatchRecordDef] = [
    MatchRecordDef(
        "worst_adr", "Worst ADR", _S.adr, direction="min", decimals=1, unit="ADR", min_rounds=10
    ),
    MatchRecordDef("most_deaths", "Most deaths", _S.deaths, unit="deaths"),
    MatchRecordDef(
        "most_opening_deaths", "Most opening deaths", _S.opening_deaths, unit="entry deaths"
    ),
    MatchRecordDef("most_got_knifed", "Most times knifed", _S.got_knifed, unit="knifings"),
    MatchRecordDef(
        "most_teammates_flashed",
        "Most teammates blinded",
        _S.teammates_flashed,
        unit="team flashes",
    ),
    MatchRecordDef(
        "most_teammate_blind_time",
        "Most teammate blind time",
        _S.teammate_flash_duration_sec,
        decimals=1,
        unit="s",
    ),
    MatchRecordDef("most_self_flashes", "Most self-flashes", _S.self_flashes, unit="self-flashes"),
    # NOTE: "Hot Potato" (manual bomb drops) and "The Turret" (T footsteps)
    # are NOT here yet — neither is a column on match_player_stats. Footsteps
    # live in the `footsteps` event table and bomb drops in the bomb-events
    # table, so both need an event-aggregation pass (and bomb drops must
    # exclude death-drops). Tracked as a follow-up; see records.py docstring.
]


@dataclass(frozen=True)
class LifetimeRecordDef:
    key: str
    label: str
    value: Any  # an aggregate expression (func.sum(...), wins_sum_expr(), …)
    top_n: int = 5
    unit: str | None = None
    decimals: int = 0
    fmt: Callable[[float], str] | None = None


LIFETIME: list[LifetimeRecordDef] = [
    LifetimeRecordDef(
        "total_matches_played",
        "Most matches played",
        func.count(func.distinct(Match.steam_match_id)),
        unit="matches",
    ),
    LifetimeRecordDef("total_kills", "Most kills", func.sum(_S.kills), unit="kills"),
    LifetimeRecordDef("total_deaths", "Most deaths", func.sum(_S.deaths), unit="deaths"),
    LifetimeRecordDef("total_wins", "Most wins", wins_sum_expr(win_expr()), unit="wins"),
    LifetimeRecordDef("total_aces", "Most aces", func.sum(_S.multi_5k), unit="aces"),
    LifetimeRecordDef(
        "total_clutches_won", "Most clutches won", clutches_won_sum(), unit="clutches"
    ),
    LifetimeRecordDef(
        "total_knife_kills", "Most knife kills", func.sum(_S.knife_kills), unit="knife kills"
    ),
    LifetimeRecordDef(
        "hours_played",
        "Most hours played",
        func.sum(_S.seconds_alive) / 3600.0,
        decimals=1,
        unit="hours",
    ),
]


# --------------------------------------------------------------- query layer


def _holder_from_match_row(rank: int, row: Any, defn: MatchRecordDef) -> RecordHolder:
    value = float(row.value)
    display = defn.fmt(value) if defn.fmt else _format(value, defn.unit, defn.decimals)
    return RecordHolder(
        rank=rank,
        steam_id=str(row.steam_id),
        display_name=row.display_name,
        alias=row.alias,
        avatar_url=row.avatar_url,
        value=value,
        value_display=display,
        match_id=str(row.match_id),
        map=row.map,
        played_at=row.played_at,
    )


async def _run_match_record(
    db: AsyncSession,
    defn: MatchRecordDef,
    base_conditions: list[ColumnElement[bool]],
    join_inhouse: bool,
) -> Record:
    conds: list[ColumnElement[bool]] = [*base_conditions, defn.value.isnot(None)]
    if defn.min_rounds > 0:
        conds.append((Match.final_score_t + Match.final_score_ct) >= defn.min_rounds)
    if defn.extra is not None:
        conds.append(defn.extra)

    order = defn.value.asc() if defn.direction == "min" else defn.value.desc()
    stmt = (
        select(
            defn.value.label("value"),
            Player.steam_id,
            Player.display_name,
            Player.alias,
            Player.avatar_url,
            Match.steam_match_id.label("match_id"),
            Match.map,
            Match.played_at,
        )
        .select_from(MatchPlayerStats)
        .join(Match, Match.steam_match_id == MatchPlayerStats.match_id)
        .join(Player, Player.steam_id == MatchPlayerStats.steam_id)
    )
    if join_inhouse:
        stmt = stmt.outerjoin(InhouseLobby, InhouseLobby.match_id == Match.steam_match_id)
    stmt = stmt.where(*conds).order_by(order).limit(defn.top_n)

    rows = (await db.execute(stmt)).all()
    holders = [_holder_from_match_row(i + 1, r, defn) for i, r in enumerate(rows)]
    return Record(
        key=defn.key, label=defn.label, unit=defn.unit, direction=defn.direction, holders=holders
    )


async def _match_record_section(
    db: AsyncSession,
    section_key: str,
    section_label: str,
    defs: list[MatchRecordDef],
    base_conditions: list[ColumnElement[bool]],
    join_inhouse: bool,
) -> RecordSection:
    records = [await _run_match_record(db, d, base_conditions, join_inhouse) for d in defs]
    records = [r for r in records if r.holders]
    return RecordSection(key=section_key, label=section_label, records=records)


async def _inhouse_award_records(
    db: AsyncSession,
    *,
    since: datetime | None,
    until: datetime | None,
    accepted_maps: list[str] | None,
    season_id: int | None,
    friend_ids: list[int] | None,
) -> list[Record]:
    """Lifetime crown (mvp) / clown counts, derived from inhouse match votes.

    There's no stored award column — a match's clown/mvp recompute live from
    votes — so we resolve every in-scope inhouse match with the same gated
    resolver the match page uses, then tally per winner. Only *decided* awards
    count: a tie or a sub-quorum category contributes nothing. Honours the same
    date/map/season filters as the rest of the page; the friend filter applies
    to the award *winner* (consistent with the SQL lifetime records, which
    filter on the holder, not match composition).
    """
    conds: list[ColumnElement[bool]] = list(match_window_filter(since, until))
    if accepted_maps:
        conds.append(func.lower(Match.map).in_(accepted_maps))
    if season_id is not None:
        conds.append(InhouseLobby.season_id == season_id)

    match_rows = (
        await db.execute(
            select(Match.steam_match_id, InhouseLobby.season_id)
            .select_from(Match)
            .join(InhouseLobby, InhouseLobby.match_id == Match.steam_match_id)
            .where(*conds)
        )
    ).all()
    match_seasons = {int(mid): (int(s) if s is not None else None) for mid, s in match_rows}
    if not match_seasons:
        return []

    awards_by_match = await resolve_awards_for_matches(db, match_seasons)
    crown_counts: Counter[int] = Counter()
    clown_counts: Counter[int] = Counter()
    for aw in awards_by_match.values():
        if aw.mvp_steam_id is not None:
            crown_counts[int(aw.mvp_steam_id)] += 1
        if aw.clown_steam_id is not None:
            clown_counts[int(aw.clown_steam_id)] += 1

    winner_ids = set(crown_counts) | set(clown_counts)
    if not winner_ids:
        return []

    pstmt = select(Player).where(Player.steam_id.in_(winner_ids), Player.is_friend.is_(True))
    if friend_ids:
        pstmt = pstmt.where(Player.steam_id.in_(friend_ids))
    players = {p.steam_id: p for p in (await db.execute(pstmt)).scalars().all()}

    def _record(key: str, label: str, unit: str, counts: Counter[int]) -> Record | None:
        ranked = sorted(
            ((sid, c) for sid, c in counts.items() if sid in players),
            key=lambda t: (-t[1], t[0]),
        )[:5]
        holders = [
            RecordHolder(
                rank=i + 1,
                steam_id=str(sid),
                display_name=players[sid].display_name,
                alias=players[sid].alias,
                avatar_url=players[sid].avatar_url,
                value=float(c),
                value_display=_format(float(c), unit, 0),
            )
            for i, (sid, c) in enumerate(ranked)
        ]
        if not holders:
            return None
        return Record(key=key, label=label, unit=unit, holders=holders)

    out: list[Record] = []
    for rec in (
        _record("most_crowns", "Most crowns", "crowns", crown_counts),
        _record("most_clowns", "Most clowns", "clowns", clown_counts),
    ):
        if rec is not None:
            out.append(rec)
    return out


async def _skins_records(
    db: AsyncSession,
    *,
    friend_ids: list[int] | None,
) -> list[Record]:
    """Lifetime skin-inventory totals: most skins owned + highest inventory value.

    Skins are inventory state, not match-derived — they carry no date / map /
    season / match-type dimension, so these records are all-time regardless of
    those filters. The friend filter still applies: it narrows *who* is ranked,
    which is meaningful here (consistent with the SQL lifetime records, which
    filter on the holder). Only active (un-consumed) skins count; ``price`` is
    the cents snapshot taken at grant time.
    """
    conds: list[ColumnElement[bool]] = [
        Player.is_friend.is_(True),
        PlayerSkin.consumed_at.is_(None),
    ]
    if friend_ids:
        conds.append(Player.steam_id.in_(friend_ids))

    rows = (
        await db.execute(
            select(
                Player.steam_id,
                Player.display_name,
                Player.alias,
                Player.avatar_url,
                func.count(PlayerSkin.id).label("cnt"),
                func.coalesce(func.sum(PlayerSkin.price), 0).label("val"),
            )
            .select_from(Player)
            .join(PlayerSkin, PlayerSkin.player_steam_id == Player.steam_id)
            .where(*conds)
            .group_by(Player.steam_id)
        )
    ).all()
    if not rows:
        return []

    def _record(
        key: str,
        label: str,
        unit: str,
        metric: Callable[[Any], float],
        display: Callable[[float], str],
    ) -> Record | None:
        ranked = sorted(
            (r for r in rows if metric(r) > 0),
            key=lambda r: (-metric(r), int(r.steam_id)),
        )[:5]
        holders = [
            RecordHolder(
                rank=i + 1,
                steam_id=str(r.steam_id),
                display_name=r.display_name,
                alias=r.alias,
                avatar_url=r.avatar_url,
                value=metric(r),
                value_display=display(metric(r)),
            )
            for i, r in enumerate(ranked)
        ]
        return Record(key=key, label=label, unit=unit, holders=holders) if holders else None

    out: list[Record] = []
    for rec in (
        _record(
            "total_skins",
            "Most skins owned",
            "skins",
            lambda r: float(r.cnt),
            lambda v: _format(v, "skins", 0),
        ),
        _record(
            "total_skins_value",
            "Highest inventory value",
            "coins",
            lambda r: float(r.val) / 100.0,
            _fmt_coins,
        ),
    ):
        if rec is not None:
            out.append(rec)
    return out


async def _lifetime_section(
    db: AsyncSession,
    base_conditions: list[ColumnElement[bool]],
    join_inhouse: bool,
    *,
    since: datetime | None,
    until: datetime | None,
    accepted_maps: list[str] | None,
    season_id: int | None,
    friend_ids: list[int] | None,
    match_type: str | None,
) -> RecordSection:
    records: list[Record] = []
    for defn in LIFETIME:
        stmt = (
            select(
                Player.steam_id,
                Player.display_name,
                Player.alias,
                Player.avatar_url,
                defn.value.label("value"),
            )
            .select_from(Player)
            .join(MatchPlayer, MatchPlayer.steam_id == Player.steam_id)
            .join(Match, Match.steam_match_id == MatchPlayer.match_id)
            .outerjoin(
                MatchPlayerStats,
                (MatchPlayerStats.match_id == MatchPlayer.match_id)
                & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
            )
        )
        if join_inhouse:
            stmt = stmt.outerjoin(InhouseLobby, InhouseLobby.match_id == Match.steam_match_id)
        stmt = (
            stmt.where(*base_conditions)
            .group_by(Player.steam_id)
            .having(defn.value > 0)
            .order_by(desc("value"))
            .limit(defn.top_n)
        )
        rows = (await db.execute(stmt)).all()
        holders = [
            RecordHolder(
                rank=i + 1,
                steam_id=str(r.steam_id),
                display_name=r.display_name,
                alias=r.alias,
                avatar_url=r.avatar_url,
                value=float(r.value),
                value_display=(
                    defn.fmt(float(r.value))
                    if defn.fmt
                    else _format(float(r.value), defn.unit, defn.decimals)
                ),
            )
            for i, r in enumerate(rows)
        ]
        if holders:
            records.append(Record(key=defn.key, label=defn.label, unit=defn.unit, holders=holders))

    # Crown / clown counts only make sense when the scope can contain inhouse
    # rows (mirrors the inhouse-elo gating). Premier/competitive/wingman scopes
    # skip the vote query entirely.
    if match_type in (None, "all", "inhouse"):
        records.extend(
            await _inhouse_award_records(
                db,
                since=since,
                until=until,
                accepted_maps=accepted_maps,
                season_id=season_id,
                friend_ids=friend_ids,
            )
        )

    # Skin-inventory totals are all-time current ownership — inventory has no
    # date / map / season / match-type dimension, so they're emitted regardless
    # of those filters (an all-time number is the honest reading of "lifetime
    # total"). The friend filter still narrows *who* is ranked.
    records.extend(await _skins_records(db, friend_ids=friend_ids))
    return RecordSection(key="lifetime_totals", label="Lifetime Totals", records=records)


# --------------------------------------------------------------- inhouse elo


async def _inhouse_section(
    db: AsyncSession,
    *,
    since: datetime | None,
    until: datetime | None,
    accepted_maps: list[str] | None,
    season_id: int | None,
    friend_ids: list[int] | None,
) -> RecordSection:
    """Inhouse rating extremes from ``inhouse_rating_history``.

    Per-player aggregates (highest peak, lowest trough) are computed across
    each player's whole history, so their holders carry no match context.
    """
    conds: list[ColumnElement[bool]] = [Player.is_friend.is_(True)]
    conds.extend(match_window_filter(since, until))
    if accepted_maps:
        conds.append(func.lower(Match.map).in_(accepted_maps))
    if season_id is not None:
        conds.append(InhouseRatingHistory.season_id == season_id)
    if friend_ids:
        conds.append(Player.steam_id.in_(friend_ids))

    records: list[Record] = []

    # --- per-player aggregates (highest peak / lowest trough) ---
    peak = func.max(InhouseRatingHistory.rating_after)
    trough = func.min(InhouseRatingHistory.rating_after)
    for key, label, agg, direction in (
        ("highest_peak_elo", "Highest peak rating", peak, "max"),
        ("lowest_trough_elo", "Lowest rating", trough, "min"),
    ):
        order_col = agg.asc() if direction == "min" else agg.desc()
        stmt2 = (
            select(
                Player.steam_id,
                Player.display_name,
                Player.alias,
                Player.avatar_url,
                agg.label("value"),
            )
            .select_from(InhouseRatingHistory)
            .join(Player, Player.steam_id == InhouseRatingHistory.player_steam_id)
            .join(Match, Match.steam_match_id == InhouseRatingHistory.match_id)
            .where(*conds)
            .group_by(Player.steam_id)
            .order_by(order_col)
            .limit(3)
        )
        agg_rows = (await db.execute(stmt2)).all()
        holders = [
            RecordHolder(
                rank=i + 1,
                steam_id=str(r.steam_id),
                display_name=r.display_name,
                alias=r.alias,
                avatar_url=r.avatar_url,
                value=float(r.value),
                value_display=_fmt_elo(float(r.value)),
            )
            for i, r in enumerate(agg_rows)
        ]
        if holders:
            records.append(
                Record(key=key, label=label, unit="elo", direction=direction, holders=holders)
            )

    return RecordSection(key="inhouse_elo", label="Inhouse Rating", records=records)


# --------------------------------------------------------------- streaks


@dataclass
class _Cadence:
    """Mutable per-player accumulator while walking their match timeline."""

    info: dict[str, Any]
    win_streak: int = 0
    loss_streak: int = 0
    _cur_win: int = 0
    _cur_loss: int = 0
    days: set[Any] = field(default_factory=set)

    def feed(self, win: int | None, played_at: datetime) -> None:
        if win == 1:
            self._cur_win += 1
            self._cur_loss = 0
        elif win == 0:
            self._cur_loss += 1
            self._cur_win = 0
        else:  # tie / unknown breaks both runs
            self._cur_win = 0
            self._cur_loss = 0
        self.win_streak = max(self.win_streak, self._cur_win)
        self.loss_streak = max(self.loss_streak, self._cur_loss)
        self.days.add(played_at.date())

    def matches_per_day_max(self, day_counts: dict[Any, int]) -> int:
        return max(day_counts.values(), default=0)

    def consecutive_days_max(self) -> int:
        if not self.days:
            return 0
        ordered = sorted(self.days)
        best = run = 1
        for prev, cur in zip(ordered, ordered[1:]):
            run = run + 1 if (cur - prev).days == 1 else 1
            best = max(best, run)
        return best


async def _streak_section(
    db: AsyncSession,
    base_conditions: list[ColumnElement[bool]],
    join_inhouse: bool,
) -> RecordSection:
    """Win/loss runs + play-cadence, computed in Python over each friend's
    match timeline ordered by ``played_at``."""
    stmt = (
        select(
            Player.steam_id,
            Player.display_name,
            Player.alias,
            Player.avatar_url,
            Match.played_at,
            win_expr().label("win"),
        )
        .select_from(Player)
        .join(MatchPlayer, MatchPlayer.steam_id == Player.steam_id)
        .join(Match, Match.steam_match_id == MatchPlayer.match_id)
    )
    if join_inhouse:
        stmt = stmt.outerjoin(InhouseLobby, InhouseLobby.match_id == Match.steam_match_id)
    stmt = stmt.where(*base_conditions).order_by(Player.steam_id, Match.played_at)
    rows = (await db.execute(stmt)).all()

    cadences: dict[int, _Cadence] = {}
    day_counts: dict[int, dict[Any, int]] = {}
    for r in rows:
        sid = int(r.steam_id)
        cad = cadences.get(sid)
        if cad is None:
            cad = cadences[sid] = _Cadence(
                info={
                    "steam_id": str(r.steam_id),
                    "display_name": r.display_name,
                    "alias": r.alias,
                    "avatar_url": r.avatar_url,
                }
            )
            day_counts[sid] = {}
        cad.feed(r.win, r.played_at)
        d = r.played_at.date()
        day_counts[sid][d] = day_counts[sid].get(d, 0) + 1

    def _build(key: str, label: str, pick: Callable[[int, _Cadence], int], unit: str) -> Record:
        scored = [(pick(sid, cad), cad) for sid, cad in cadences.items()]
        scored = [(v, cad) for v, cad in scored if v > 0]
        scored.sort(key=lambda t: t[0], reverse=True)
        holders = [
            RecordHolder(
                rank=i + 1,
                steam_id=cad.info["steam_id"],
                display_name=cad.info["display_name"],
                alias=cad.info["alias"],
                avatar_url=cad.info["avatar_url"],
                value=float(v),
                value_display=_format(float(v), unit, 0),
            )
            for i, (v, cad) in enumerate(scored[:3])
        ]
        return Record(key=key, label=label, unit=unit, holders=holders)

    records = [
        _build("longest_win_streak", "Longest win streak", lambda s, c: c.win_streak, "wins"),
        _build("longest_loss_streak", "Longest loss streak", lambda s, c: c.loss_streak, "losses"),
        _build(
            "most_matches_in_a_day",
            "Most matches in a day",
            lambda s, c: c.matches_per_day_max(day_counts[s]),
            "matches",
        ),
        _build(
            "most_consecutive_days",
            "Most consecutive days",
            lambda s, c: c.consecutive_days_max(),
            "days",
        ),
    ]
    records = [r for r in records if r.holders]
    return RecordSection(key="streaks", label="Streaks", records=records)


# --------------------------------------------------------------- orchestrator


async def get_records(
    db: AsyncSession,
    *,
    since: datetime | None,
    until: datetime | None,
    map_filter: list[str] | str | None,
    match_type: str | None = None,
    season_id: int | None = None,
    friend_ids: list[int] | None = None,
) -> RecordsResponse:
    base_conditions: list[ColumnElement[bool]] = [Player.is_friend.is_(True)]
    base_conditions.extend(match_window_filter(since, until))
    base_conditions.extend(match_type_filter(match_type))
    base_conditions.extend(inhouse_season_filter(season_id, match_type))
    accepted_maps = normalise_map_filter(map_filter)
    if accepted_maps:
        base_conditions.append(func.lower(Match.map).in_(accepted_maps))
    if friend_ids:
        base_conditions.append(Player.steam_id.in_(friend_ids))
    join_inhouse = inhouse_season_join_needed(season_id, match_type)

    sections: list[RecordSection] = [
        await _match_record_section(
            db, "hall_of_fame", "Hall of Fame", HALL_OF_FAME, base_conditions, join_inhouse
        ),
        await _match_record_section(
            db, "side_splits", "Side Splits", SIDE_SPLITS, base_conditions, join_inhouse
        ),
        await _match_record_section(
            db, "lowlights", "Lowlight Wall", LOWLIGHTS, base_conditions, join_inhouse
        ),
        await _streak_section(db, base_conditions, join_inhouse),
        await _lifetime_section(
            db,
            base_conditions,
            join_inhouse,
            since=since,
            until=until,
            accepted_maps=accepted_maps,
            season_id=season_id,
            friend_ids=friend_ids,
            match_type=match_type,
        ),
    ]
    # Inhouse rating only makes sense when the scope can contain inhouse rows.
    if match_type in (None, "all", "inhouse"):
        sections.append(
            await _inhouse_section(
                db,
                since=since,
                until=until,
                accepted_maps=accepted_maps,
                season_id=season_id,
                friend_ids=friend_ids,
            )
        )

    sections = [s for s in sections if s.records]

    echoed_maps: list[str] | None
    if isinstance(map_filter, str):
        echoed_maps = [map_filter]
    elif map_filter:
        echoed_maps = list(map_filter)
    else:
        echoed_maps = None

    return RecordsResponse(
        since=since,
        until=until,
        maps=echoed_maps,
        match_type=match_type,
        season_id=season_id,
        sections=sections,
    )


__all__ = ["get_records"]
