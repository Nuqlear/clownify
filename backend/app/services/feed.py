"""Feed query.

Returns a paginated reverse-chronological list of matches, each carrying
its registered-friend stat rows and a small highlight teaser set. Filter
semantics on the ``friends`` set are AND (a match qualifies only if every
selected friend played in it) per design D13.

Performance shape:
  * One query for the matches page itself.
  * One query for all friend rows across that page.
  * One query for all highlights across that page.
This gives O(3) round-trips regardless of page size — preferable to a
correlated-subquery-per-card layout that would degrade with page size.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Iterable

from sqlalchemy import Select, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.highlight import HighlightCandidate
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.match_status import AnalysisStatus
from app.models.player import Player
from app.models.stats import MatchPlayerStats
from app.schemas.feed import FeedCard, FeedFriendRow, FeedHighlightTeaser, FeedResponse


DEFAULT_LIMIT = 25
DEFAULT_WINDOW_DAYS = 30


def _matches_query(
    *,
    friend_ids: list[int],
    before: datetime | None,
    since: datetime | None,
    until: datetime | None,
    limit: int,
) -> Select:
    """Page of `matches` rows, ordered newest-first, with AND-friend filter.

    Only fully-analysed matches surface in the feed; matches in any earlier
    pipeline state (skipped, pending, running, failed) are an admin concern
    and live in /api/admin/matches.
    """
    stmt = (
        select(Match)
        .where(Match.analysis_status == AnalysisStatus.COMPLETE)
        .order_by(desc(Match.played_at), desc(Match.steam_match_id))
        .limit(limit)
    )
    if before is not None:
        stmt = stmt.where(Match.played_at < before)
    if since is not None:
        stmt = stmt.where(Match.played_at >= since)
    if until is not None:
        stmt = stmt.where(Match.played_at < until)

    if friend_ids:
        # AND semantics: a match qualifies only if it has match_players rows
        # for EVERY selected friend.
        sub = (
            select(MatchPlayer.match_id)
            .where(MatchPlayer.steam_id.in_(friend_ids))
            .group_by(MatchPlayer.match_id)
            .having(func.count(func.distinct(MatchPlayer.steam_id)) == len(friend_ids))
        )
        stmt = stmt.where(Match.steam_match_id.in_(sub))
    return stmt


async def get_feed(
    db: AsyncSession,
    *,
    friend_ids: list[int],
    before: datetime | None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int,
) -> FeedResponse:
    """Fetch one page of feed cards."""
    matches = (
        await db.execute(
            _matches_query(
                friend_ids=friend_ids,
                before=before,
                since=since,
                until=until,
                limit=limit,
            )
        )
    ).scalars().all()
    if not matches:
        return FeedResponse(items=[], next_before=None)

    match_ids = [m.steam_match_id for m in matches]
    by_match_friends = await _friend_rows_for_matches(db, match_ids)
    by_match_highlights, by_match_highlight_total = await _highlights_for_matches(db, match_ids)
    by_match_team_scores = await _team_scores_for_matches(db, match_ids)

    cards: list[FeedCard] = []
    for m in matches:
        friend_rows = by_match_friends.get(m.steam_match_id, [])
        teasers = _build_teasers(m, by_match_highlights.get(m.steam_match_id, []))
        team_t, team_ct = by_match_team_scores.get(m.steam_match_id, (None, None))
        cards.append(
            FeedCard(
                match_id=str(m.steam_match_id),
                map=m.map,
                played_at=m.played_at,
                duration_seconds=m.duration_seconds,
                final_score_t=m.final_score_t,
                final_score_ct=m.final_score_ct,
                team_score_t=team_t,
                team_score_ct=team_ct,
                friends=friend_rows,
                highlights=teasers,
                highlight_count=by_match_highlight_total.get(m.steam_match_id, 0),
            )
        )

    next_before = matches[-1].played_at if len(matches) == limit else None
    return FeedResponse(items=cards, next_before=next_before)


async def _team_scores_for_matches(
    db: AsyncSession,
    match_ids: list[int],
) -> dict[int, tuple[int | None, int | None]]:
    """Return {match_id: (team_t_score, team_ct_score)} from match_players.

    `team_score` is the team-identity score per (match, player) — every
    player on the same starting side has the same value. We take MAX over
    each side so the result survives a single rogue NULL row.
    """
    if not match_ids:
        return {}
    stmt = (
        select(
            MatchPlayer.match_id,
            func.max(MatchPlayer.team_score).filter(MatchPlayer.side_start == "T").label("team_t"),
            func.max(MatchPlayer.team_score).filter(MatchPlayer.side_start == "CT").label("team_ct"),
        )
        .where(MatchPlayer.match_id.in_(match_ids))
        .group_by(MatchPlayer.match_id)
    )
    out: dict[int, tuple[int | None, int | None]] = {}
    for row in (await db.execute(stmt)).all():
        out[row.match_id] = (row.team_t, row.team_ct)
    return out


async def _friend_rows_for_matches(
    db: AsyncSession,
    match_ids: list[int],
) -> dict[int, list[FeedFriendRow]]:
    """Return {match_id: [FeedFriendRow, ...]} for is_friend=True players only.

    Joins match_players → players → match_player_stats and stitches a row
    per (match, friend). Stats may be missing if the match hasn't been
    parsed yet (analysis_status != ``complete``); we emit a row with null
    stats so the UI can still show "Vitaly played here, parse pending."
    """
    stmt = (
        select(
            MatchPlayer.match_id,
            Player.steam_id,
            Player.display_name,
            Player.alias,
            Player.avatar_url,
            MatchPlayer.side_start,
            MatchPlayer.premier_rank_before,
            MatchPlayerStats.kills,
            MatchPlayerStats.deaths,
            MatchPlayerStats.assists,
            MatchPlayerStats.adr,
            MatchPlayerStats.rating_hltv,
            MatchPlayerStats.kast_percent,
        )
        .select_from(MatchPlayer)
        .join(Player, Player.steam_id == MatchPlayer.steam_id)
        .outerjoin(
            MatchPlayerStats,
            (MatchPlayerStats.match_id == MatchPlayer.match_id)
            & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
        )
        .where(MatchPlayer.match_id.in_(match_ids))
        .where(Player.is_friend.is_(True))
    )
    rows = (await db.execute(stmt)).all()

    # Look up each friend's top highlight type per match for the inline badge.
    top_by_friend = await _top_highlight_type_per_friend(db, match_ids)

    out: dict[int, list[FeedFriendRow]] = defaultdict(list)
    for r in rows:
        out[int(r.match_id)].append(
            FeedFriendRow(
                steam_id=str(r.steam_id),
                display_name=r.display_name,
                alias=r.alias,
                avatar_url=r.avatar_url,
                side_start=r.side_start,
                kills=r.kills,
                deaths=r.deaths,
                assists=r.assists,
                adr=r.adr,
                rating_hltv=r.rating_hltv,
                kast_percent=r.kast_percent,
                premier_rank_before=r.premier_rank_before,
                top_highlight_type=top_by_friend.get((int(r.match_id), int(r.steam_id))),
            )
        )
    return out


async def _top_highlight_type_per_friend(
    db: AsyncSession,
    match_ids: list[int],
) -> dict[tuple[int, int], str]:
    """For each (match, friend) return the single highest-significance highlight type.

    Used for the inline "ACE" / "1v3" badge on a feed friend row.
    """
    stmt = (
        select(
            HighlightCandidate.match_id,
            HighlightCandidate.player_steam_id,
            HighlightCandidate.type,
            HighlightCandidate.significance_score,
        )
        .where(HighlightCandidate.match_id.in_(match_ids))
        .order_by(
            HighlightCandidate.match_id,
            HighlightCandidate.player_steam_id,
            desc(HighlightCandidate.significance_score),
        )
    )
    rows = (await db.execute(stmt)).all()

    out: dict[tuple[int, int], str] = {}
    for r in rows:
        key = (int(r.match_id), int(r.player_steam_id))
        if key not in out:  # first row per group is highest-score by ORDER BY
            out[key] = r.type
    return out


async def _highlights_for_matches(
    db: AsyncSession,
    match_ids: list[int],
) -> tuple[dict[int, list[HighlightCandidate]], dict[int, int]]:
    """Return ({match_id: all_highlights_sorted}, {match_id: total_count}).

    We fetch ALL highlights for the page (not just top 2) so we can compute
    the total count without a second query; the caller slices to top 2 for
    the teaser surface.
    """
    stmt = (
        select(HighlightCandidate)
        .where(HighlightCandidate.match_id.in_(match_ids))
        .order_by(HighlightCandidate.match_id, desc(HighlightCandidate.significance_score))
    )
    rows = list((await db.execute(stmt)).scalars().all())

    by_match: dict[int, list[HighlightCandidate]] = defaultdict(list)
    for h in rows:
        by_match[h.match_id].append(h)
    counts = {mid: len(items) for mid, items in by_match.items()}
    return by_match, counts


def _build_teasers(match: Match, highlights: Iterable[HighlightCandidate]) -> list[FeedHighlightTeaser]:
    """Top 2 highlight teasers, with deep-links if a demo is on disk."""
    teasers: list[FeedHighlightTeaser] = []
    for h in list(highlights)[:2]:
        teasers.append(
            FeedHighlightTeaser(
                id=h.id,
                round_number=h.round_number,
                type=h.type,
                player_steam_id=str(h.player_steam_id),
                tick_start=h.tick_start,
                tick_end=h.tick_end,
                description=h.description,
                polarity=h.polarity,
                significance_score=h.significance_score,
                # steam:// deep links need a local .dem path, which we no
                # longer have after the move to S3 storage. Disabled until
                # we add a demo-fetch flow.
                steam_deep_link=None,
            )
        )
    return teasers


__all__ = ["get_feed", "DEFAULT_LIMIT", "DEFAULT_WINDOW_DAYS"]
