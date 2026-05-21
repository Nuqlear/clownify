"""Aggregate-stat queries: players list, player profile, leaderboard.

These three surfaces all need "compute aggregates over a player's matches
in a time window". We share the time-window resolver and a join template;
each surface adds its specific projection on top.

Win semantics: a player won a match if their `match_players.team_score >
opponent_score`, where `opponent_score = final_score_t + final_score_ct -
team_score`. Ties are possible (Premier overtime can end 15-15). Matches
without scores yet (parse pending) are excluded from the win/loss tally.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.badges import BadgeInput, compute_badges
from app.models.event import Kill
from app.models.highlight import HighlightCandidate
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.round import Round
from app.models.stats import MatchPlayerStats
from app.settings import get_settings
from app.schemas.players import (
    LeaderboardMetric,
    LeaderboardResponse,
    LeaderboardRow,
    MapBreakdownRow,
    PlayerKeyStats,
    PlayerProfile,
    PlayerSummary,
    RecentHighlightRow,
    RecentMatchRow,
    RecentMatchTeammate,
    SynergyRow,
    TrendPoint,
)


RECENT_MATCHES_LIMIT = 10
RECENT_HIGHLIGHTS_LIMIT = 20
TREND_POINTS_LIMIT = 50
SYNERGY_LIMIT = 10


def _win_expr() -> ColumnElement[int | None]:
    """SQL expression: 1 if the player's row represents a win, 0 if loss, NULL if unknown.

    Scores can be NULL for unparsed/incomplete matches; we return NULL in
    those cases so callers can decide whether to count them.
    """
    total = Match.final_score_t + Match.final_score_ct
    return case(
        (
            (Match.final_score_t.is_(None)) | (Match.final_score_ct.is_(None)) | (MatchPlayer.team_score.is_(None)),
            None,
        ),
        (MatchPlayer.team_score * 2 > total, 1),
        (MatchPlayer.team_score * 2 < total, 0),
        else_=None,  # tie → NULL: explicitly not a win
    )


# ---------- Players list ----------


async def get_players_summary_list(db: AsyncSession) -> list[PlayerSummary]:
    """Per-friend summary card for `/api/players`. Always 'all-time' window."""
    win_expr = _win_expr()
    matches_count = func.count(func.distinct(Match.steam_match_id))
    wins_sum = func.sum(case((win_expr == 1, 1), else_=0))
    losses_sum = func.sum(case((win_expr == 0, 1), else_=0))

    stmt = (
        select(
            Player.steam_id,
            Player.display_name,
            Player.alias,
            Player.avatar_url,
            matches_count.label("matches_played"),
            wins_sum.label("wins"),
            losses_sum.label("losses"),
            func.avg(MatchPlayerStats.rating_hltv).label("rating_hltv"),
            func.avg(MatchPlayerStats.adr).label("adr"),
            func.avg(MatchPlayerStats.kast_percent).label("kast_percent"),
            func.avg(MatchPlayerStats.headshot_percent).label("headshot_percent"),
        )
        .select_from(Player)
        .outerjoin(MatchPlayer, MatchPlayer.steam_id == Player.steam_id)
        .outerjoin(Match, Match.steam_match_id == MatchPlayer.match_id)
        .outerjoin(
            MatchPlayerStats,
            (MatchPlayerStats.match_id == MatchPlayer.match_id)
            & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
        )
        .where(Player.is_friend.is_(True))
        .group_by(Player.steam_id)
        .order_by(Player.display_name.nulls_last(), Player.steam_id)
    )
    rows = (await db.execute(stmt)).all()
    out: list[PlayerSummary] = []
    for r in rows:
        wins = r.wins or 0
        decided = (r.wins or 0) + (r.losses or 0)
        out.append(
            PlayerSummary(
                steam_id=str(r.steam_id),
                display_name=r.display_name,
                alias=r.alias,
                avatar_url=r.avatar_url,
                matches_played=int(r.matches_played or 0),
                win_percent=(wins / decided * 100.0) if decided else None,
                rating_hltv=r.rating_hltv,
                adr=r.adr,
                kast_percent=r.kast_percent,
                headshot_percent=r.headshot_percent,
            )
        )
    return out


# ---------- Player profile ----------


async def get_player_profile(
    db: AsyncSession,
    steam_id: int,
    *,
    since: datetime | None,
    until: datetime | None,
) -> PlayerProfile | None:
    """Build the full profile payload for one friend within a date range.

    Either bound may be None (= open-ended on that side). Returns None if
    the SteamID isn't a registered friend (the spec calls for 404 in
    that case).
    """
    player = await db.get(Player, steam_id)
    if player is None or not player.is_friend:
        return None

    # Date filter applies only to the aggregate-style sections (key_stats,
    # map_breakdown, synergy). Trend, recent matches, and recent highlights
    # are always all-time so the "recent" panels stay populated. Badges window
    # the player's last N matches (Settings.badge_match_window) — current form,
    # not a career epitaph — independent of the profile date filter.
    key_stats = await _player_key_stats(db, steam_id, since, until)
    trend = await _player_trend(db, steam_id)
    map_breakdown = await _player_map_breakdown(db, steam_id, since, until)
    recent_matches = await _player_recent_matches(db, steam_id)
    recent_highlights = await _player_recent_highlights(db, steam_id)
    synergy = await _player_synergy(db, steam_id, since, until)
    badges = await _player_badges(db, steam_id)

    return PlayerProfile(
        steam_id=str(player.steam_id),
        display_name=player.display_name,
        alias=player.alias,
        avatar_url=player.avatar_url,
        vac_status=player.vac_status,
        since=since,
        until=until,
        key_stats=key_stats,
        trend=trend,
        map_breakdown=map_breakdown,
        recent_matches=recent_matches,
        recent_highlights=recent_highlights,
        synergy=synergy,
        badges=badges,
    )


def _player_match_filter(
    steam_id: int,
    since: datetime | None,
    until: datetime | None,
) -> list[ColumnElement[bool]]:
    """Base WHERE: this player's match_players rows within the date range.

    `since` is inclusive (>=), `until` is exclusive (<). Either may be
    None for open-ended on that side.
    """
    conditions: list[ColumnElement[bool]] = [MatchPlayer.steam_id == steam_id]
    if since is not None:
        conditions.append(Match.played_at >= since)
    if until is not None:
        conditions.append(Match.played_at < until)
    return conditions


async def _player_key_stats(
    db: AsyncSession,
    steam_id: int,
    since: datetime | None,
    until: datetime | None,
) -> PlayerKeyStats:
    win_expr = _win_expr()
    stmt = (
        select(
            func.count(func.distinct(Match.steam_match_id)).label("matches_played"),
            func.sum(case((win_expr == 1, 1), else_=0)).label("wins"),
            func.sum(case((win_expr == 0, 1), else_=0)).label("losses"),
            func.sum(
                case(
                    (
                        (Match.final_score_t.isnot(None))
                        & (Match.final_score_ct.isnot(None))
                        & (MatchPlayer.team_score.isnot(None))
                        & (MatchPlayer.team_score * 2 == Match.final_score_t + Match.final_score_ct),
                        1,
                    ),
                    else_=0,
                )
            ).label("ties"),
            func.avg(MatchPlayerStats.rating_hltv).label("rating_hltv"),
            func.avg(MatchPlayerStats.adr).label("adr"),
            func.avg(MatchPlayerStats.kd_ratio).label("kd_ratio"),
            func.avg(MatchPlayerStats.kast_percent).label("kast_percent"),
            func.avg(MatchPlayerStats.headshot_percent).label("headshot_percent"),
            func.sum(
                MatchPlayerStats.clutch_1v1_won
                + MatchPlayerStats.clutch_1v2_won
                + MatchPlayerStats.clutch_1v3_won
                + MatchPlayerStats.clutch_1v4_won
                + MatchPlayerStats.clutch_1v5_won
            ).label("clutches_won"),
            func.sum(
                MatchPlayerStats.multi_3k + MatchPlayerStats.multi_4k + MatchPlayerStats.multi_5k
            ).label("multi_kill_rounds"),
            func.sum(MatchPlayerStats.opening_duel_attempts).label("opening_duel_attempts"),
            func.sum(MatchPlayerStats.opening_duel_wins).label("opening_duel_wins"),
        )
        .select_from(MatchPlayer)
        .join(Match, Match.steam_match_id == MatchPlayer.match_id)
        .outerjoin(
            MatchPlayerStats,
            (MatchPlayerStats.match_id == MatchPlayer.match_id)
            & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
        )
        .where(*_player_match_filter(steam_id, since, until))
    )
    row = (await db.execute(stmt)).one()
    wins = int(row.wins or 0)
    losses = int(row.losses or 0)
    ties = int(row.ties or 0)
    decided = wins + losses
    opening_attempts = int(row.opening_duel_attempts or 0)
    opening_wins = int(row.opening_duel_wins or 0)
    return PlayerKeyStats(
        matches_played=int(row.matches_played or 0),
        wins=wins,
        losses=losses,
        ties=ties,
        win_percent=(wins / decided * 100.0) if decided else None,
        rating_hltv=row.rating_hltv,
        adr=row.adr,
        kd_ratio=row.kd_ratio,
        kast_percent=row.kast_percent,
        headshot_percent=row.headshot_percent,
        clutches_won=int(row.clutches_won or 0),
        multi_kill_rounds=int(row.multi_kill_rounds or 0),
        opening_duel_win_percent=(opening_wins / opening_attempts * 100.0) if opening_attempts else None,
    )


async def _player_trend(
    db: AsyncSession,
    steam_id: int,
) -> list[TrendPoint]:
    stmt = (
        select(
            Match.steam_match_id,
            Match.played_at,
            Match.map,
            MatchPlayerStats.rating_hltv,
            MatchPlayerStats.adr,
            MatchPlayerStats.kd_ratio,
        )
        .select_from(MatchPlayer)
        .join(Match, Match.steam_match_id == MatchPlayer.match_id)
        .outerjoin(
            MatchPlayerStats,
            (MatchPlayerStats.match_id == MatchPlayer.match_id)
            & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
        )
        .where(MatchPlayer.steam_id == steam_id)
        .order_by(Match.played_at.desc())
        .limit(TREND_POINTS_LIMIT)
    )
    rows = (await db.execute(stmt)).all()
    # Trend chart reads left-to-right oldest-first.
    return [
        TrendPoint(
            match_id=str(r.steam_match_id),
            played_at=r.played_at,
            map=r.map,
            rating_hltv=r.rating_hltv,
            adr=r.adr,
            kd_ratio=r.kd_ratio,
        )
        for r in reversed(rows)
    ]


async def _player_map_breakdown(
    db: AsyncSession,
    steam_id: int,
    since: datetime | None,
    until: datetime | None,
) -> list[MapBreakdownRow]:
    win_expr = _win_expr()
    stmt = (
        select(
            Match.map,
            func.count(func.distinct(Match.steam_match_id)).label("matches_played"),
            func.sum(case((win_expr == 1, 1), else_=0)).label("wins"),
            func.sum(case((win_expr == 0, 1), else_=0)).label("losses"),
            func.avg(MatchPlayerStats.rating_hltv).label("rating_hltv"),
            func.avg(MatchPlayerStats.adr).label("adr"),
            func.avg(MatchPlayerStats.kd_ratio).label("kd_ratio"),
            func.avg(MatchPlayerStats.kast_percent).label("kast_percent"),
        )
        .select_from(MatchPlayer)
        .join(Match, Match.steam_match_id == MatchPlayer.match_id)
        .outerjoin(
            MatchPlayerStats,
            (MatchPlayerStats.match_id == MatchPlayer.match_id)
            & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
        )
        .where(*_player_match_filter(steam_id, since, until))
        .group_by(Match.map)
        .order_by(desc("matches_played"))
    )
    rows = (await db.execute(stmt)).all()
    out: list[MapBreakdownRow] = []
    for r in rows:
        wins = int(r.wins or 0)
        decided = wins + int(r.losses or 0)
        out.append(
            MapBreakdownRow(
                map=r.map,
                matches_played=int(r.matches_played or 0),
                win_percent=(wins / decided * 100.0) if decided else None,
                rating_hltv=r.rating_hltv,
                adr=r.adr,
                kd_ratio=r.kd_ratio,
                kast_percent=r.kast_percent,
            )
        )
    return out


async def _player_recent_matches(
    db: AsyncSession,
    steam_id: int,
) -> list[RecentMatchRow]:
    stmt = (
        select(
            Match.steam_match_id,
            Match.map,
            Match.match_type,
            Match.played_at,
            Match.final_score_t,
            Match.final_score_ct,
            MatchPlayer.side_start,
            MatchPlayer.team_score,
            MatchPlayerStats.kills,
            MatchPlayerStats.deaths,
            MatchPlayerStats.assists,
            MatchPlayerStats.adr,
            MatchPlayerStats.rating_hltv,
        )
        .select_from(MatchPlayer)
        .join(Match, Match.steam_match_id == MatchPlayer.match_id)
        .outerjoin(
            MatchPlayerStats,
            (MatchPlayerStats.match_id == MatchPlayer.match_id)
            & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
        )
        .where(MatchPlayer.steam_id == steam_id)
        .order_by(Match.played_at.desc())
        .limit(RECENT_MATCHES_LIMIT)
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return []

    # Same-team registered friends per match (excluding the profile player).
    # Same `side_start` ⇒ same team across the side swap at halftime.
    me_mp = MatchPlayer.__table__.alias("me_mp")
    other_mp = MatchPlayer.__table__.alias("other_mp")
    match_ids = [r.steam_match_id for r in rows]
    friends_stmt = (
        select(
            me_mp.c.match_id,
            Player.steam_id,
            Player.display_name,
            Player.alias,
            Player.avatar_url,
        )
        .select_from(me_mp)
        .join(
            other_mp,
            (other_mp.c.match_id == me_mp.c.match_id)
            & (other_mp.c.side_start == me_mp.c.side_start),
        )
        .join(Player, Player.steam_id == other_mp.c.steam_id)
        .where(
            me_mp.c.steam_id == steam_id,
            other_mp.c.steam_id != steam_id,
            Player.is_friend.is_(True),
            me_mp.c.match_id.in_(match_ids),
        )
        .order_by(Player.display_name.nulls_last(), Player.steam_id)
    )
    friends_by_match: dict[int, list[RecentMatchTeammate]] = {}
    for fr in (await db.execute(friends_stmt)).all():
        friends_by_match.setdefault(fr.match_id, []).append(
            RecentMatchTeammate(
                steam_id=str(fr.steam_id),
                display_name=fr.display_name,
                alias=fr.alias,
                avatar_url=fr.avatar_url,
            )
        )

    out: list[RecentMatchRow] = []
    for r in rows:
        opp = None
        won: bool | None = None
        if r.final_score_t is not None and r.final_score_ct is not None and r.team_score is not None:
            opp = (r.final_score_t + r.final_score_ct) - r.team_score
            if r.team_score > opp:
                won = True
            elif r.team_score < opp:
                won = False
            else:
                won = None  # tie
        out.append(
            RecentMatchRow(
                match_id=str(r.steam_match_id),
                map=r.map,
                match_type=r.match_type,
                played_at=r.played_at,
                side_start=r.side_start,
                team_score=r.team_score,
                opponent_score=opp,
                won=won,
                kills=r.kills,
                deaths=r.deaths,
                assists=r.assists,
                adr=r.adr,
                rating_hltv=r.rating_hltv,
                friends=friends_by_match.get(r.steam_match_id, []),
            )
        )
    return out


async def _player_recent_highlights(
    db: AsyncSession,
    steam_id: int,
) -> list[RecentHighlightRow]:
    stmt = (
        select(
            HighlightCandidate,
            Match.map,
            Match.played_at,
        )
        .join(Match, Match.steam_match_id == HighlightCandidate.match_id)
        .where(HighlightCandidate.player_steam_id == steam_id)
        .order_by(Match.played_at.desc(), HighlightCandidate.significance_score.desc())
        .limit(RECENT_HIGHLIGHTS_LIMIT)
    )
    rows = (await db.execute(stmt)).all()
    return [
        RecentHighlightRow(
            id=h.id,
            match_id=str(h.match_id),
            map=map_,
            played_at=played_at,
            round_number=h.round_number,
            type=h.type,
            tick_start=h.tick_start,
            tick_end=h.tick_end,
            description=h.description,
            polarity=h.polarity,
            significance_score=h.significance_score,
            # See note in feed.py: steam:// deep link disabled post-S3 migration.
            steam_deep_link=None,
        )
        for h, map_, played_at in rows
    ]


async def _player_badges(
    db: AsyncSession,
    steam_id: int,
) -> list[str]:
    """Aggregate this player's stats + highlight counts over their most recent
    matches (Settings.badge_match_window) and run the badge classifier.
    Returns the set of badge keys the player qualifies for."""
    settings = get_settings()

    # Window the player's last N matches by played_at desc — badges describe
    # current form, so they ignore the profile's date filter but cap on count.
    recent_ids_stmt = (
        select(MatchPlayerStats.match_id)
        .join(Match, Match.steam_match_id == MatchPlayerStats.match_id)
        .where(MatchPlayerStats.steam_id == steam_id)
        .order_by(Match.played_at.desc())
        .limit(settings.badge_match_window)
    )
    recent_match_ids = [r[0] for r in (await db.execute(recent_ids_stmt)).all()]
    if not recent_match_ids:
        return []

    stat_conditions: list[ColumnElement[bool]] = [
        MatchPlayerStats.steam_id == steam_id,
        MatchPlayerStats.match_id.in_(recent_match_ids),
    ]

    stat_stmt = (
        select(
            func.count(func.distinct(MatchPlayerStats.match_id)).label("matches"),
            func.coalesce(func.sum(MatchPlayerStats.kills), 0).label("kills"),
            func.coalesce(func.sum(MatchPlayerStats.deaths), 0).label("deaths"),
            func.coalesce(
                func.sum(
                    MatchPlayerStats.kills
                    * (func.coalesce(MatchPlayerStats.headshot_percent, 0) / 100.0)
                ),
                0,
            ).label("hs_kills"),
            func.coalesce(func.sum(MatchPlayerStats.util_damage_total), 0).label("util_damage"),
            func.coalesce(func.sum(MatchPlayerStats.flashes_thrown), 0).label("flashes_thrown"),
            func.coalesce(func.sum(MatchPlayerStats.enemies_flashed), 0).label("enemies_flashed"),
            func.coalesce(func.sum(MatchPlayerStats.teammates_flashed), 0).label("teammates_flashed"),
            func.coalesce(func.sum(MatchPlayerStats.he_thrown), 0).label("he_thrown"),
            func.coalesce(func.sum(MatchPlayerStats.smokes_thrown), 0).label("smokes_thrown"),
            func.coalesce(func.sum(MatchPlayerStats.molotovs_thrown), 0).label("molotovs_thrown"),
            func.coalesce(func.sum(MatchPlayerStats.knife_kills), 0).label("knife_kills"),
            func.coalesce(func.sum(MatchPlayerStats.opening_kills), 0).label("opening_kills"),
            func.coalesce(func.sum(MatchPlayerStats.trade_kills), 0).label("trade_kills"),
            func.coalesce(func.sum(MatchPlayerStats.equipment_value_spent), 0).label("equip_spent"),
            # v2 additions
            func.coalesce(func.sum(MatchPlayerStats.damage_dealt), 0).label("damage_dealt"),
            func.coalesce(func.sum(MatchPlayerStats.smoke_kills), 0).label("smoke_kills"),
            func.coalesce(func.sum(MatchPlayerStats.kd_pistol_k), 0).label("pistol_kills"),
            (
                func.coalesce(func.sum(MatchPlayerStats.clutch_1v1_won), 0)
                + func.coalesce(func.sum(MatchPlayerStats.clutch_1v2_won), 0)
                + func.coalesce(func.sum(MatchPlayerStats.clutch_1v3_won), 0)
                + func.coalesce(func.sum(MatchPlayerStats.clutch_1v4_won), 0)
                + func.coalesce(func.sum(MatchPlayerStats.clutch_1v5_won), 0)
            ).label("clutches_won"),
            func.coalesce(func.sum(MatchPlayerStats.seconds_alive), 0).label("seconds_alive"),
            func.coalesce(
                func.sum(MatchPlayerStats.weapons_dropped_to_teammates), 0,
            ).label("weapons_dropped"),
            func.coalesce(
                func.sum(MatchPlayerStats.defuse_kits_purchased), 0,
            ).label("kits_purchased"),
        )
        .where(*stat_conditions)
    )
    row = (await db.execute(stat_stmt)).one()

    matches: int = row.matches or 0
    if matches == 0:
        return []

    # 2. Rounds played: count distinct (match_id, round_number) pairs across
    # the windowed matches. Used by The Investor's per-round equipment average.
    rounds_stmt = (
        select(func.count(func.distinct(func.concat(Round.match_id, ":", Round.round_number))))
        .join(MatchPlayerStats, MatchPlayerStats.match_id == Round.match_id)
        .where(*stat_conditions)
    )
    rounds_played = int((await db.execute(rounds_stmt)).scalar_one() or 0)

    # 3. Per-weapon kill counts — for Sniper / Shotgun Goblin.
    weapon_stmt = (
        select(Kill.weapon, func.count())
        .where(
            Kill.killer_steam_id == steam_id,
            Kill.killer_steam_id != Kill.victim_steam_id,
            Kill.match_id.in_(recent_match_ids),
        )
        .group_by(Kill.weapon)
    )
    weapon_kills: dict[str, int] = {
        (w or "").lower(): int(c) for w, c in (await db.execute(weapon_stmt)).all()
    }
    awp_kills = weapon_kills.get("awp", 0)
    shotgun_kills = sum(weapon_kills.get(s, 0) for s in ("mag7", "sawedoff", "nova", "xm1014"))

    # 4. Bomb plant + defuse counts attributed to this player + the matching
    #    denominators (T rounds played, plant-eligible rounds, etc.).
    bomb_stmt = (
        select(
            func.count(case((Round.bomb_plant_steam_id == steam_id, 1))).label("plants"),
            func.count(case((Round.bomb_defuse_steam_id == steam_id, 1))).label("defuses"),
            func.count(case((Round.bomb_plant_tick.isnot(None), 1))).label("rounds_with_plant"),
            func.count(
                case(((Round.win_type == "defuse") & (Round.winner_side == "CT"), 1))
            ).label("ct_rounds_with_defuse"),
        )
        .join(MatchPlayer, (MatchPlayer.match_id == Round.match_id) & (MatchPlayer.steam_id == steam_id))
        .where(Round.match_id.in_(recent_match_ids))
    )
    brow = (await db.execute(bomb_stmt)).one()
    total_plants = int(brow.plants or 0)
    total_defuses = int(brow.defuses or 0)
    rounds_with_plant = int(brow.rounds_with_plant or 0)
    ct_rounds_with_defuse = int(brow.ct_rounds_with_defuse or 0)

    # 5. T / CT round counts via match_player side_start (sides flip at
    #    halftime, but for the purposes of "did this player play CT this
    #    match" the side_start is enough — half their rounds are on the
    #    starting side, the other half on the opposite).
    side_stmt = (
        select(MatchPlayer.side_start, func.count(func.distinct(Round.round_number)))
        .join(Round, Round.match_id == MatchPlayer.match_id)
        .where(
            MatchPlayer.steam_id == steam_id,
            MatchPlayer.match_id.in_(recent_match_ids),
        )
        .group_by(MatchPlayer.side_start)
    )
    # Roughly: half the rounds in each match are played on side_start, the
    # other half on the opposite side after halftime. We approximate by
    # halving the total rounds per match — this slightly over- or under-counts
    # in matches that didn't reach halftime, but it's good enough for badge
    # thresholding given the noise inherent in the per-friend totals.
    side_rounds: dict[str | None, int] = {
        s: int(c) for s, c in (await db.execute(side_stmt)).all()
    }
    total_rounds_per_match = sum(side_rounds.values())
    t_rounds = total_rounds_per_match // 2
    ct_rounds = total_rounds_per_match - t_rounds  # remainder rounds (if any) go CT

    # 6. Highlight counts grouped by type — for the lowlight-driven badges.
    hl_stmt = (
        select(HighlightCandidate.type, func.count())
        .where(
            HighlightCandidate.player_steam_id == steam_id,
            HighlightCandidate.match_id.in_(recent_match_ids),
        )
        .group_by(HighlightCandidate.type)
    )
    hl_counts: dict[str, int] = {t: int(c) for t, c in (await db.execute(hl_stmt)).all()}

    self_lowlight_count = sum(
        hl_counts.get(t, 0)
        for t in (
            "self_kill_grenade",
            "self_kill_fall",
            "self_flash_then_died",
            "nade_in_hand_at_death",
        )
    )

    inp = BadgeInput(
        matches=matches,
        rounds_played=rounds_played,
        total_kills=int(row.kills or 0),
        total_deaths=int(row.deaths or 0),
        total_headshot_kills=int(round(float(row.hs_kills or 0))),
        total_util_damage=int(row.util_damage or 0),
        total_flashes_thrown=int(row.flashes_thrown or 0),
        total_enemies_flashed=int(row.enemies_flashed or 0),
        total_teammates_flashed=int(row.teammates_flashed or 0),
        total_he_thrown=int(row.he_thrown or 0),
        total_smokes_thrown=int(row.smokes_thrown or 0),
        total_molotovs_thrown=int(row.molotovs_thrown or 0),
        total_knife_kills=int(row.knife_kills or 0),
        total_opening_kills=int(row.opening_kills or 0),
        total_trade_kills=int(row.trade_kills or 0),
        equipment_value_spent=int(row.equip_spent or 0),
        zero_damage_rounds=hl_counts.get("zero_damage_round", 0),
        team_kill_count=hl_counts.get("team_kill", 0),
        team_damage_high_count=hl_counts.get("team_damage_high", 0),
        team_flash_long_count=hl_counts.get("team_flash_long", 0),
        self_lowlight_count=self_lowlight_count,
        # v2 additions
        total_damage_dealt=int(row.damage_dealt or 0),
        total_smoke_kills=int(row.smoke_kills or 0),
        total_pistol_round_kills=int(row.pistol_kills or 0),
        total_clutches_won=int(row.clutches_won or 0),
        awp_kills=awp_kills,
        shotgun_kills=shotgun_kills,
        total_seconds_alive=int(row.seconds_alive or 0),
        total_weapons_dropped_to_teammates=int(row.weapons_dropped or 0),
        total_defuse_kits_purchased=int(row.kits_purchased or 0),
        total_plants=total_plants,
        total_defuses=total_defuses,
        t_rounds=t_rounds,
        ct_rounds=ct_rounds,
        rounds_with_plant=rounds_with_plant,
        ct_rounds_with_defuse=ct_rounds_with_defuse,
    )
    return [b.value for b in compute_badges(inp, min_matches=settings.badge_min_matches)]


async def _player_synergy(
    db: AsyncSession,
    steam_id: int,
    since: datetime | None,
    until: datetime | None,
) -> list[SynergyRow]:
    """For every other friend, count matches-together and wins-together.

    Same-team membership = same `match_players.side_start`. Side swaps at
    halftime don't affect this — both players still started on the same
    side and their `team_score` reflects the same team's final score.
    """
    me_mp = MatchPlayer.__table__.alias("me_mp")
    other_mp = MatchPlayer.__table__.alias("other_mp")
    win_expr = case(
        (
            (Match.final_score_t.is_(None)) | (Match.final_score_ct.is_(None)) | (me_mp.c.team_score.is_(None)),
            None,
        ),
        (me_mp.c.team_score * 2 > Match.final_score_t + Match.final_score_ct, 1),
        (me_mp.c.team_score * 2 < Match.final_score_t + Match.final_score_ct, 0),
        else_=None,
    )

    conditions: list[ColumnElement[bool]] = [
        me_mp.c.steam_id == steam_id,
        other_mp.c.steam_id != steam_id,
        other_mp.c.side_start == me_mp.c.side_start,
        Player.is_friend.is_(True),
    ]
    if since is not None:
        conditions.append(Match.played_at >= since)
    if until is not None:
        conditions.append(Match.played_at < until)

    stmt = (
        select(
            Player.steam_id,
            Player.display_name,
            Player.alias,
            Player.avatar_url,
            func.count(func.distinct(Match.steam_match_id)).label("matches_together"),
            func.sum(case((win_expr == 1, 1), else_=0)).label("wins_together"),
            func.sum(case((win_expr == 0, 1), else_=0)).label("losses_together"),
        )
        .select_from(me_mp)
        .join(Match, Match.steam_match_id == me_mp.c.match_id)
        .join(other_mp, other_mp.c.match_id == me_mp.c.match_id)
        .join(Player, Player.steam_id == other_mp.c.steam_id)
        .where(*conditions)
        .group_by(Player.steam_id, Player.display_name, Player.alias, Player.avatar_url)
        .order_by(desc("matches_together"))
        .limit(SYNERGY_LIMIT)
    )
    rows = (await db.execute(stmt)).all()
    out: list[SynergyRow] = []
    for r in rows:
        wins = int(r.wins_together or 0)
        decided = wins + int(r.losses_together or 0)
        out.append(
            SynergyRow(
                teammate_steam_id=str(r.steam_id),
                teammate_display_name=r.display_name,
                teammate_alias=r.alias,
                teammate_avatar_url=r.avatar_url,
                matches_together=int(r.matches_together or 0),
                wins_together=wins,
                win_percent_together=(wins / decided * 100.0) if decided else None,
            )
        )
    return out


# ---------- Leaderboard ----------


def _leaderboard_metric_expr(metric: LeaderboardMetric) -> ColumnElement[Any]:
    """SQL aggregate matching the requested metric.

    Most metrics are AVGs over `MatchPlayerStats`. A handful are derived
    (win_percent, util_damage_per_round, opening_duel_win_percent,
    first_kill_percent, survival_percent). Those return composite
    expressions that the caller plugs into the SELECT clause directly.
    """
    win_expr = _win_expr()
    if metric == "rating_hltv":
        return func.avg(MatchPlayerStats.rating_hltv)
    if metric == "kd_ratio":
        return func.avg(MatchPlayerStats.kd_ratio)
    if metric == "adr":
        return func.avg(MatchPlayerStats.adr)
    if metric == "kast_percent":
        return func.avg(MatchPlayerStats.kast_percent)
    if metric == "headshot_percent":
        return func.avg(MatchPlayerStats.headshot_percent)
    if metric == "win_percent":
        wins = func.sum(case((win_expr == 1, 1), else_=0))
        losses = func.sum(case((win_expr == 0, 1), else_=0))
        decided = wins + losses
        return case((decided > 0, wins * 100.0 / decided), else_=None)
    if metric == "util_damage_per_round":
        # ADR equivalent for utility damage. Approximate denominator: sum of
        # round_count per match. We don't store rounds-played-by-player, so
        # we approximate with sum of (final_score_t + final_score_ct) over
        # the player's matches.
        rounds = func.sum(Match.final_score_t + Match.final_score_ct)
        util = func.sum(MatchPlayerStats.util_damage_total)
        return case((rounds > 0, util * 1.0 / rounds), else_=None)
    if metric == "clutches_won":
        return func.sum(
            MatchPlayerStats.clutch_1v1_won
            + MatchPlayerStats.clutch_1v2_won
            + MatchPlayerStats.clutch_1v3_won
            + MatchPlayerStats.clutch_1v4_won
            + MatchPlayerStats.clutch_1v5_won
        )
    if metric == "multi_kill_rounds":
        return func.sum(
            MatchPlayerStats.multi_3k + MatchPlayerStats.multi_4k + MatchPlayerStats.multi_5k
        )
    if metric == "opening_duel_win_percent":
        attempts = func.sum(MatchPlayerStats.opening_duel_attempts)
        wins = func.sum(MatchPlayerStats.opening_duel_wins)
        return case((attempts > 0, wins * 100.0 / attempts), else_=None)
    if metric == "first_kill_percent":
        # Equivalent to opening-kill / opening-duel-attempts.
        attempts = func.sum(MatchPlayerStats.opening_duel_attempts)
        kills = func.sum(MatchPlayerStats.opening_kills)
        return case((attempts > 0, kills * 100.0 / attempts), else_=None)
    if metric == "survival_percent":
        # KAST has a survival component but it's not separable. As a
        # proxy: 1 - (deaths / rounds_played). rounds_played approximated
        # by final_score_t + final_score_ct summed.
        rounds = func.sum(Match.final_score_t + Match.final_score_ct)
        deaths = func.sum(MatchPlayerStats.deaths)
        return case((rounds > 0, (1.0 - deaths * 1.0 / rounds) * 100.0), else_=None)
    raise ValueError(f"unknown leaderboard metric {metric!r}")


async def get_leaderboard(
    db: AsyncSession,
    *,
    metric: LeaderboardMetric,
    since: datetime | None,
    until: datetime | None,
    map_filter: list[str] | str | None,
    min_matches: int,
    friend_ids: list[int] | None = None,
) -> LeaderboardResponse:
    metric_expr = _leaderboard_metric_expr(metric)
    win_expr = _win_expr()

    conditions: list[ColumnElement[bool]] = [Player.is_friend.is_(True)]
    if since is not None:
        conditions.append(Match.played_at >= since)
    if until is not None:
        conditions.append(Match.played_at < until)
    if map_filter:
        # awpy stores map_name with the 'de_' prefix; the UI sends bare slugs.
        # Accept either form, case-insensitively, and a single string or a
        # list (for multi-select filters).
        slugs = [map_filter] if isinstance(map_filter, str) else list(map_filter)
        accepted: list[str] = []
        for s in slugs:
            if not s:
                continue
            norm = s.lower().removeprefix("de_")
            accepted.append(norm)
            accepted.append(f"de_{norm}")
        if accepted:
            conditions.append(func.lower(Match.map).in_(accepted))
    if friend_ids:
        conditions.append(Player.steam_id.in_(friend_ids))

    # Strip stat expressions reused by the unified Players page. Wins/decided
    # are window-scoped just like the metric.
    wins_sum = func.sum(case((win_expr == 1, 1), else_=0))
    losses_sum = func.sum(case((win_expr == 0, 1), else_=0))
    win_pct_expr = case(
        ((wins_sum + losses_sum) > 0, wins_sum * 100.0 / (wins_sum + losses_sum)),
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
            func.avg(MatchPlayerStats.kd_ratio).label("kd_ratio"),
            func.avg(MatchPlayerStats.adr).label("adr"),
            func.avg(MatchPlayerStats.kast_percent).label("kast_percent"),
            func.avg(MatchPlayerStats.headshot_percent).label("headshot_percent"),
            win_pct_expr.label("win_percent"),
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
        .where(*conditions)
        .group_by(Player.steam_id)
        .having(func.count(func.distinct(Match.steam_match_id)) >= min_matches)
        .order_by(desc("metric_value").nulls_last())
    )
    rows = (await db.execute(stmt)).all()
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
            win_percent=float(r.win_percent) if r.win_percent is not None else None,
            last_match_played_at=r.last_match_played_at,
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


__all__ = [
    "get_players_summary_list",
    "get_player_profile",
    "get_leaderboard",
]
