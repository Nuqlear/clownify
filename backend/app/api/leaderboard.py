"""Leaderboard read endpoint.

  GET /api/leaderboard?metric=&since=&until=&map=&min_matches=

Date range is an open `?since=&until=` ISO-timestamp window. Both
bounds are optional; omitting both ranks across all-time data.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from fastapi import HTTPException, status

from app.db import get_session
from app.schemas.players import LeaderboardMetric, LeaderboardResponse
from app.services.leaderboard import get_leaderboard

router = APIRouter(prefix="/api/leaderboard", tags=["leaderboard"])


def _parse_friend_ids(raw: str | None) -> list[int]:
    """Parse a comma-separated SteamID64 list (same shape as /api/feed)."""
    if not raw:
        return []
    out: list[int] = []
    for tok in raw.split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            out.append(int(tok))
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"invalid friend id {tok!r}",
            ) from e
    return out


@router.get("", response_model=LeaderboardResponse)
async def leaderboard(
    metric: LeaderboardMetric = Query(default="rating_hltv"),
    since: datetime | None = Query(
        default=None, description="ISO timestamp; matches with played_at >= since"
    ),
    until: datetime | None = Query(
        default=None, description="ISO timestamp; matches with played_at < until"
    ),
    map: str | None = Query(
        default=None,
        alias="map",
        description="Single slug or comma-separated slugs; with or without 'de_' prefix",
    ),
    min_matches: int = Query(default=1, ge=0, le=1000),
    friends: str | None = Query(
        default=None, description="Comma-separated SteamID64s; restrict ranking to this subset"
    ),
    match_type: str | None = Query(
        default=None, description="all|premier|competitive|wingman|inhouse; defaults to all"
    ),
    season_id: int | None = Query(
        default=None, description="Restrict inhouse rows to one season; premier rows unaffected"
    ),
    db: AsyncSession = Depends(get_session),
) -> LeaderboardResponse:
    friend_ids = _parse_friend_ids(friends)
    map_filter: list[str] | None = None
    if map:
        slugs = [s.strip() for s in map.split(",") if s.strip()]
        map_filter = slugs or None
    return await get_leaderboard(
        db,
        metric=metric,
        since=since,
        until=until,
        map_filter=map_filter,
        min_matches=min_matches,
        friend_ids=friend_ids or None,
        match_type=match_type,
        season_id=season_id,
    )
