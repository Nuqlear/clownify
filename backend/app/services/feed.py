"""Polymorphic feed orchestrator (design D12).

The feed is the union of per-type item streams, interleaved by
``occurred_at`` and paginated via keyset cursor on
``(occurred_at DESC, id)``.

This module:

* Builds the per-type item lists (``_premier_feed_items``,
  ``_inhouse_feed_items``).
* Merges them, applies the ``source`` filter (``all`` / ``premier`` /
  ``inhouse``), takes the page, and constructs the keyset cursor.

The premier helper retains the existing 3-round-trips shape (one query
for matches; one for friend rows across the page; one for highlights).
The inhouse helper follows the same fan-out.

Friend filter (AND semantics): when ``friend_ids`` is non-empty, only
items where *every* friend appears in the roster are returned. For
premier this is ``match_players``; for inhouse it's the combined
``team_a_player_ids`` ∪ ``team_b_player_ids``.
"""

from __future__ import annotations

import base64
import json
from collections import defaultdict
from datetime import datetime
from typing import Iterable, Literal

from sqlalchemy import Select, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.highlight import HighlightCandidate
from app.models.inhouse_lobby import InhouseLobby, InhouseLobbyStatus
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.match_status import AnalysisStatus
from app.models.player import Player
from app.models.stats import MatchPlayerStats
from app.schemas.feed import (
    FeedFriendRow,
    FeedHighlightTeaser,
    FeedItem,
    FeedResponse,
    InhouseMatchPayload,
    InhouseMatchPlayer,
    PremierMatchPayload,
)
from app.services import inhouse_service
from app.services.match_votes import resolve_awards_for_matches


DEFAULT_LIMIT = 25
DEFAULT_WINDOW_DAYS = 30


SourceFilter = Literal["all", "premier", "inhouse"]


# ===========================================================================
# Cursor encoding
# ===========================================================================
# The cursor is opaque to the caller — a base64-URL JSON object with the
# (occurred_at, id) of the last item on the previous page. Keeps us free
# to evolve the shape later without breaking clients that just round-trip
# the string.


def _encode_cursor(occurred_at: datetime, item_id: str) -> str:
    body = json.dumps({"ts": occurred_at.isoformat(), "id": item_id})
    return base64.urlsafe_b64encode(body.encode("utf-8")).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str | None) -> tuple[datetime, str] | None:
    if not cursor:
        return None
    pad = "=" * (-len(cursor) % 4)
    try:
        body = base64.urlsafe_b64decode((cursor + pad).encode("ascii")).decode("utf-8")
        d = json.loads(body)
        ts = datetime.fromisoformat(d["ts"])
        return ts, str(d["id"])
    except (ValueError, KeyError, json.JSONDecodeError):
        return None


# ===========================================================================
# Public entry point
# ===========================================================================


async def get_feed(
    db: AsyncSession,
    *,
    friend_ids: list[int],
    cursor: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = DEFAULT_LIMIT,
    source: SourceFilter = "all",
    season_id: int | None = None,
) -> FeedResponse:
    """Fetch one page of feed items, merged across all enabled types.

    ``season_id`` constrains the inhouse half of the page. Premier rows
    are unaffected — Premier matches don't belong to a season.
    """
    cur = _decode_cursor(cursor)
    cur_ts = cur[0] if cur else None
    cur_id = cur[1] if cur else None

    # Per-type fetch. We pull ``limit`` from each so the merge has enough
    # headroom even if the per-type ordering happens to interleave
    # densely. For a 10-friend league this is small and fine.
    items: list[FeedItem] = []
    if source in ("all", "premier"):
        items.extend(
            await _premier_feed_items(
                db,
                friend_ids=friend_ids,
                cursor_ts=cur_ts,
                cursor_id=cur_id,
                since=since,
                until=until,
                limit=limit,
            )
        )
    if source in ("all", "inhouse"):
        items.extend(
            await _inhouse_feed_items(
                db,
                friend_ids=friend_ids,
                cursor_ts=cur_ts,
                cursor_id=cur_id,
                since=since,
                until=until,
                limit=limit,
                season_id=season_id,
            )
        )

    # Merge: newest-first by (occurred_at, id), then take the page.
    items.sort(key=lambda i: (i.occurred_at, i.id), reverse=True)
    page = items[:limit]
    next_cursor: str | None = None
    if len(page) == limit:
        last = page[-1]
        next_cursor = _encode_cursor(last.occurred_at, last.id)

    return FeedResponse(items=page, next_cursor=next_cursor)


# ===========================================================================
# Premier
# ===========================================================================


def _premier_matches_query(
    *,
    friend_ids: list[int],
    cursor_ts: datetime | None,
    cursor_id: str | None,
    since: datetime | None,
    until: datetime | None,
    limit: int,
) -> Select:
    """Page of `matches` rows, ordered newest-first, with AND-friend filter."""
    # Inhouse matches live in the same ``matches`` table but surface via
    # ``_inhouse_feed_items``; without this filter every parsed inhouse
    # match would emit a duplicate ``premier_match`` item alongside its
    # ``inhouse_match`` one. NULL-safe so legacy rows without a
    # ``match_type`` stamp still appear in the premier feed.
    stmt = (
        select(Match)
        .where(Match.analysis_status == AnalysisStatus.COMPLETE)
        .where(Match.match_type.is_distinct_from("inhouse"))
        .order_by(desc(Match.played_at), desc(Match.steam_match_id))
        .limit(limit)
    )
    if cursor_ts is not None:
        # Strict-after on (played_at, id) — items strictly older than the
        # cursor row, including ties broken by id.
        if cursor_id and cursor_id.startswith("premier_match:"):
            try:
                cursor_match_id = int(cursor_id.removeprefix("premier_match:"))
            except ValueError:
                cursor_match_id = None
            if cursor_match_id is not None:
                stmt = stmt.where(
                    or_(
                        Match.played_at < cursor_ts,
                        (Match.played_at == cursor_ts) & (Match.steam_match_id < cursor_match_id),
                    )
                )
            else:
                stmt = stmt.where(Match.played_at < cursor_ts)
        else:
            # Cursor referred to a non-premier item; just paginate by ts.
            stmt = stmt.where(Match.played_at < cursor_ts)
    if since is not None:
        stmt = stmt.where(Match.played_at >= since)
    if until is not None:
        stmt = stmt.where(Match.played_at < until)

    if friend_ids:
        sub = (
            select(MatchPlayer.match_id)
            .where(MatchPlayer.steam_id.in_(friend_ids))
            .group_by(MatchPlayer.match_id)
            .having(func.count(func.distinct(MatchPlayer.steam_id)) == len(friend_ids))
        )
        stmt = stmt.where(Match.steam_match_id.in_(sub))
    return stmt


async def _premier_feed_items(
    db: AsyncSession,
    *,
    friend_ids: list[int],
    cursor_ts: datetime | None,
    cursor_id: str | None,
    since: datetime | None,
    until: datetime | None,
    limit: int,
) -> list[FeedItem]:
    matches = (
        (
            await db.execute(
                _premier_matches_query(
                    friend_ids=friend_ids,
                    cursor_ts=cursor_ts,
                    cursor_id=cursor_id,
                    since=since,
                    until=until,
                    limit=limit,
                )
            )
        )
        .scalars()
        .all()
    )
    if not matches:
        return []

    match_ids = [m.steam_match_id for m in matches]
    by_match_friends = await _friend_rows_for_matches(db, match_ids)
    by_match_highlights, by_match_highlight_total = await _highlights_for_matches(db, match_ids)
    by_match_team_scores = await _team_scores_for_matches(db, match_ids)
    highlight_actor_ids = {
        int(h.player_steam_id) for hs in by_match_highlights.values() for h in hs[:2]
    }
    players_by_id: dict[int, Player] = {}
    if highlight_actor_ids:
        for p in (
            (await db.execute(select(Player).where(Player.steam_id.in_(highlight_actor_ids))))
            .scalars()
            .all()
        ):
            players_by_id[p.steam_id] = p

    items: list[FeedItem] = []
    for m in matches:
        friend_rows = by_match_friends.get(m.steam_match_id, [])
        teasers = _build_teasers(by_match_highlights.get(m.steam_match_id, []), players_by_id)
        team_t, team_ct = by_match_team_scores.get(m.steam_match_id, (None, None))
        payload = PremierMatchPayload(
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
        items.append(
            FeedItem(
                id=f"premier_match:{m.steam_match_id}",
                type="premier_match",
                occurred_at=m.played_at,
                payload=payload,
            )
        )
    return items


# ===========================================================================
# Inhouse
# ===========================================================================


async def _inhouse_feed_items(
    db: AsyncSession,
    *,
    friend_ids: list[int],
    cursor_ts: datetime | None,
    cursor_id: str | None,
    since: datetime | None,
    until: datetime | None,
    limit: int,
    season_id: int | None = None,
) -> list[FeedItem]:
    """Inhouse lobbies appear in the feed for every non-cancelled status.

    Cancelled lobbies are not surfaced — they're an admin/error path and
    add noise to the timeline. Cancellations remain visible on the lobby
    detail page and in the admin lobby list.

    Occurred-at semantics:

    * ``complete``  → ``ended_at`` (or linked ``matches.played_at`` if set)
    * ``live``      → ``created_at`` (surfaces immediately on series_start)
    * ``pending``   → ``created_at`` (surfaces immediately on lobby create
                       so friends see the upcoming game while warmup runs)
    * ``cancelled`` → not surfaced
    """
    # Strategy: load the candidate lobbies, then bulk-load player roster
    # details + linked matches + team scores + highlights in batches.
    stmt = (
        select(InhouseLobby, Match.played_at)
        .outerjoin(Match, Match.steam_match_id == InhouseLobby.match_id)
        .where(
            InhouseLobby.status.in_(
                [
                    InhouseLobbyStatus.PENDING.value,
                    InhouseLobbyStatus.LIVE.value,
                    InhouseLobbyStatus.COMPLETE.value,
                ]
            )
        )
        .order_by(desc(InhouseLobby.created_at), desc(InhouseLobby.id))
        .limit(limit)
    )
    if since is not None:
        stmt = stmt.where(InhouseLobby.created_at >= since)
    if until is not None:
        stmt = stmt.where(InhouseLobby.created_at < until)
    if season_id is not None:
        stmt = stmt.where(InhouseLobby.season_id == season_id)

    rows = (await db.execute(stmt)).all()
    if not rows:
        return []

    # Collect every player SteamID across the page so we can do one bulk
    # players + stats lookup.
    all_player_ids: set[int] = set()
    for lobby, _played_at in rows:
        all_player_ids.update(lobby.team_a_player_ids)
        all_player_ids.update(lobby.team_b_player_ids)

    # Player profile lookup (display name, alias, avatar).
    players_by_id: dict[int, Player] = {}
    if all_player_ids:
        for p in (
            (await db.execute(select(Player).where(Player.steam_id.in_(all_player_ids))))
            .scalars()
            .all()
        ):
            players_by_id[p.steam_id] = p

    # Pull per-player stats for any linked match_id (matches that are
    # parsed). Lobbies without match_id render zeros across the row.
    linked_match_ids = [lobby.match_id for lobby, _ in rows if lobby.match_id is not None]
    stats_by_pair: dict[tuple[int, int], MatchPlayerStats] = {}
    if linked_match_ids:
        for s in (
            (
                await db.execute(
                    select(MatchPlayerStats).where(MatchPlayerStats.match_id.in_(linked_match_ids))
                )
            )
            .scalars()
            .all()
        ):
            stats_by_pair[(s.match_id, s.steam_id)] = s

    # Per-match top highlight per player (for inline badge).
    top_by_pair = (
        await _top_highlight_type_per_player(db, linked_match_ids) if linked_match_ids else {}
    )

    # Derived clown / mvp awards per linked match (batched: two queries total).
    # Keyed by match_id; the lobby's own season drives the rating tie-break.
    awards_by_match = await resolve_awards_for_matches(
        db,
        {lobby.match_id: lobby.season_id for lobby, _ in rows if lobby.match_id is not None},
    )

    # Highlights for teasers + count.
    by_match_highlights: dict[int, list[HighlightCandidate]] = {}
    by_match_highlight_total: dict[int, int] = {}
    if linked_match_ids:
        by_match_highlights, by_match_highlight_total = await _highlights_for_matches(
            db, linked_match_ids
        )

    # Inhouse rating deltas + rating-going-in applied to each player by
    # each linked match. Null when the rating step hasn't run
    # (parser_worker writes history rows after the parse-commit; until
    # then ``rating_delta`` stays None and the UI omits the chip, and the
    # displayed ``rating`` falls back to the player's current value).
    rating_deltas_by_pair: dict[tuple[int, int], int] = {}
    rating_before_by_pair: dict[tuple[int, int], int] = {}
    if linked_match_ids:
        for mid, sid, before, delta in (
            await db.execute(
                select(
                    InhouseRatingHistory.match_id,
                    InhouseRatingHistory.player_steam_id,
                    InhouseRatingHistory.rating_before,
                    InhouseRatingHistory.delta,
                ).where(InhouseRatingHistory.match_id.in_(linked_match_ids))
            )
        ).all():
            rating_deltas_by_pair[(int(mid), int(sid))] = int(delta)
            rating_before_by_pair[(int(mid), int(sid))] = int(before)

    # Team scores from match_players for linked matches. We also pull
    # the per-match side totals so we can derive a team's score when
    # zero of its rostered players appear in match_players (solo test,
    # full no-show) — the round-accounting invariant
    # ``team_a_score + team_b_score == final_score_t + final_score_ct``
    # holds across halftime swap because every round adds to exactly one
    # team's identity total.
    team_scores_by_pair: dict[tuple[int, int], int] = {}
    match_totals_by_id: dict[int, int] = {}
    if linked_match_ids:
        for mid, sid, ts in (
            await db.execute(
                select(MatchPlayer.match_id, MatchPlayer.steam_id, MatchPlayer.team_score).where(
                    MatchPlayer.match_id.in_(linked_match_ids)
                )
            )
        ).all():
            if ts is not None:
                team_scores_by_pair[(int(mid), int(sid))] = int(ts)
        for mid, ft, fct in (
            await db.execute(
                select(Match.steam_match_id, Match.final_score_t, Match.final_score_ct).where(
                    Match.steam_match_id.in_(linked_match_ids)
                )
            )
        ).all():
            if ft is not None and fct is not None:
                match_totals_by_id[int(mid)] = int(ft) + int(fct)

    # Pre-match roster preview (IHR / PR / matches / winrate). Always loaded
    # so pending + live cards have rich rosters before the demo lands; the
    # complete card uses the same fields as a fallback when post-match stats
    # haven't been parsed yet. IHR is per-season so we load one map per
    # season-id present in the page, then thread the right one in per lobby.
    all_player_id_list = list(all_player_ids)
    season_ids = {lobby.season_id for lobby, _ in rows}
    ratings_by_season: dict[int, dict[int, int]] = {}
    for sid_ in season_ids:
        ratings_by_season[sid_] = await inhouse_service.ratings_by_id(
            db, season_id=sid_, steam_ids=all_player_id_list
        )
    premier_ranks = await inhouse_service.premier_ranks_by_id(db, steam_ids=all_player_id_list)
    inhouse_stats = await inhouse_service.inhouse_player_stats_by_id(
        db, steam_ids=all_player_id_list
    )

    items: list[FeedItem] = []
    for lobby, played_at in rows:
        occurred_at = _inhouse_occurred_at(lobby, played_at)

        # Friend filter (AND semantics): every selected friend must
        # appear in either roster.
        if friend_ids:
            roster = set(lobby.team_a_player_ids) | set(lobby.team_b_player_ids)
            if not all(f in roster for f in friend_ids):
                continue

        # Cursor — strict-after on (occurred_at, id).
        if cursor_ts is not None:
            if occurred_at > cursor_ts:
                continue
            if occurred_at == cursor_ts and cursor_id is not None:
                if f"inhouse_match:{lobby.id}" >= cursor_id:
                    continue

        match_id_int = lobby.match_id
        season_ratings = ratings_by_season.get(lobby.season_id, {})

        def _to_player(sid: int) -> InhouseMatchPlayer:
            p = players_by_id.get(sid)
            stats = stats_by_pair.get((match_id_int, sid)) if match_id_int is not None else None
            top = top_by_pair.get((match_id_int, sid)) if match_id_int is not None else None
            delta = (
                rating_deltas_by_pair.get((match_id_int, sid)) if match_id_int is not None else None
            )
            # For complete lobbies use the rating the player had GOING INTO
            # this match (history.rating_before). The `rating_delta` chip
            # carries the post-match swing separately. Pending/live lobbies
            # have no history row yet, so the current season rating is the
            # right "rating at match time" — the match hasn't moved it.
            rating_at_match: int | None = (
                rating_before_by_pair.get((match_id_int, sid)) if match_id_int is not None else None
            )
            if rating_at_match is None:
                rating_at_match = season_ratings.get(sid)
            mcount, wrate = inhouse_stats.get(sid, (0, None))
            return InhouseMatchPlayer(
                steam_id=str(sid),
                display_name=p.display_name if p else None,
                alias=p.alias if p else None,
                avatar_url=p.avatar_url if p else None,
                rating=rating_at_match,
                premier_rating=premier_ranks.get(sid),
                inhouse_matches_count=mcount,
                inhouse_winrate=wrate,
                kills=stats.kills if stats else None,
                deaths=stats.deaths if stats else None,
                adr=stats.adr if stats else None,
                rating_hltv=stats.rating_hltv if stats else None,
                top_highlight_type=top,
                rating_delta=delta,
            )

        team_a = [_to_player(sid) for sid in lobby.team_a_player_ids]
        team_b = [_to_player(sid) for sid in lobby.team_b_player_ids]

        team_a_score: int | None = None
        team_b_score: int | None = None
        if match_id_int is not None:
            for sid in lobby.team_a_player_ids:
                score = team_scores_by_pair.get((match_id_int, sid))
                if score is not None:
                    team_a_score = score
                    break
            for sid in lobby.team_b_player_ids:
                score = team_scores_by_pair.get((match_id_int, sid))
                if score is not None:
                    team_b_score = score
                    break
            total = match_totals_by_id.get(match_id_int)
            if total is not None:
                if team_a_score is None and team_b_score is not None:
                    team_a_score = max(0, total - team_b_score)
                elif team_b_score is None and team_a_score is not None:
                    team_b_score = max(0, total - team_a_score)

        teasers = (
            _build_teasers(by_match_highlights.get(match_id_int, []), players_by_id)
            if match_id_int is not None
            else []
        )
        highlight_count = (
            by_match_highlight_total.get(match_id_int, 0) if match_id_int is not None else 0
        )

        payload = InhouseMatchPayload(
            lobby_id=lobby.id,
            match_id=str(match_id_int) if match_id_int is not None else None,
            map=lobby.map,
            season_id=lobby.season_id,
            status=lobby.status,
            played_at=occurred_at,
            team_a=team_a,
            team_b=team_b,
            team_a_score=team_a_score,
            team_b_score=team_b_score,
            awards=awards_by_match.get(match_id_int) if match_id_int is not None else None,
            highlights=teasers,
            highlight_count=highlight_count,
        )
        items.append(
            FeedItem(
                id=f"inhouse_match:{lobby.id}",
                type="inhouse_match",
                occurred_at=occurred_at,
                payload=payload,
            )
        )
    return items


def _inhouse_occurred_at(lobby: InhouseLobby, linked_played_at: datetime | None) -> datetime:
    if lobby.status == InhouseLobbyStatus.COMPLETE.value:
        return linked_played_at or lobby.ended_at or lobby.created_at
    if lobby.status == InhouseLobbyStatus.CANCELLED.value:
        return lobby.ended_at or lobby.created_at
    # live (or any other surfaced status)
    return lobby.created_at


# ===========================================================================
# Helpers (shared between per-type builders)
# ===========================================================================


async def _team_scores_for_matches(
    db: AsyncSession,
    match_ids: list[int],
) -> dict[int, tuple[int | None, int | None]]:
    if not match_ids:
        return {}
    stmt = (
        select(
            MatchPlayer.match_id,
            func.max(MatchPlayer.team_score).filter(MatchPlayer.side_start == "T").label("team_t"),
            func.max(MatchPlayer.team_score)
            .filter(MatchPlayer.side_start == "CT")
            .label("team_ct"),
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
    stmt = (
        select(
            MatchPlayer.match_id,
            Player.steam_id,
            Player.display_name,
            Player.alias,
            Player.avatar_url,
            MatchPlayer.side_start,
            MatchPlayer.premier_rank_before,
            MatchPlayer.premier_rank_after,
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

    top_by_friend = await _top_highlight_type_per_player(db, match_ids)

    out: dict[int, list[FeedFriendRow]] = defaultdict(list)
    for r in rows:
        delta = (
            r.premier_rank_after - r.premier_rank_before
            if r.premier_rank_after is not None and r.premier_rank_before is not None
            else None
        )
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
                premier_rank_after=r.premier_rank_after,
                premier_rank_delta=delta,
                top_highlight_type=top_by_friend.get((int(r.match_id), int(r.steam_id))),
            )
        )
    return out


async def _top_highlight_type_per_player(
    db: AsyncSession,
    match_ids: list[int],
) -> dict[tuple[int, int], str]:
    if not match_ids:
        return {}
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
        if key not in out:
            out[key] = r.type
    return out


async def _highlights_for_matches(
    db: AsyncSession,
    match_ids: list[int],
) -> tuple[dict[int, list[HighlightCandidate]], dict[int, int]]:
    if not match_ids:
        return {}, {}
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


def _build_teasers(
    highlights: Iterable[HighlightCandidate],
    players_by_id: dict[int, Player] | None = None,
) -> list[FeedHighlightTeaser]:
    teasers: list[FeedHighlightTeaser] = []
    lookup = players_by_id or {}
    for h in list(highlights)[:2]:
        p = lookup.get(int(h.player_steam_id))
        teasers.append(
            FeedHighlightTeaser(
                id=h.id,
                round_number=h.round_number,
                type=h.type,
                player_steam_id=str(h.player_steam_id),
                player_display_name=p.display_name if p else None,
                player_alias=p.alias if p else None,
                tick_start=h.tick_start,
                tick_end=h.tick_end,
                description=h.description,
                polarity=h.polarity,
                significance_score=h.significance_score,
                steam_deep_link=None,
            )
        )
    return teasers


__all__ = ["get_feed", "DEFAULT_LIMIT", "DEFAULT_WINDOW_DAYS", "SourceFilter"]
