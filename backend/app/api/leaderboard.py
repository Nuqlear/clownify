"""Leaderboard read endpoint.

  GET /api/leaderboard?metric=&since=&until=&map=&min_matches=

Date range is an open `?since=&until=` ISO-timestamp window. Both
bounds are optional; omitting both ranks across all-time data.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas.players import LeaderboardMetric, LeaderboardResponse
from app.services.player_stats import get_leaderboard

router = APIRouter(prefix="/api/leaderboard", tags=["leaderboard"])


@router.get("", response_model=LeaderboardResponse)
async def leaderboard(
    metric: LeaderboardMetric = Query(default="rating_hltv"),
    since: datetime | None = Query(default=None, description="ISO timestamp; matches with played_at >= since"),
    until: datetime | None = Query(default=None, description="ISO timestamp; matches with played_at < until"),
    map: str | None = Query(default=None, alias="map"),
    min_matches: int = Query(default=5, ge=0, le=1000),
    db: AsyncSession = Depends(get_session),
) -> LeaderboardResponse:
    return await get_leaderboard(
        db,
        metric=metric,
        since=since,
        until=until,
        map_filter=map,
        min_matches=min_matches,
    )
