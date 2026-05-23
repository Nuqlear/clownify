"""Players read endpoints.

  GET /api/players                — friend summary cards (always all-time)
  GET /api/players/:steam_id      — full profile (404 if not is_friend)

Time window for the profile is expressed as an open `?since=&until=`
date range. Both bounds are optional and inclusive/exclusive
respectively (>= since, < until). Omitting both = all time.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas.players import PlayerProfile, PlayerSummary
from app.services.player_profile import get_player_profile
from app.services.players_list import get_players_summary_list

router = APIRouter(prefix="/api/players", tags=["players"])


@router.get("", response_model=list[PlayerSummary])
async def list_players(db: AsyncSession = Depends(get_session)) -> list[PlayerSummary]:
    return await get_players_summary_list(db)


@router.get("/{steam_id}", response_model=PlayerProfile)
async def player_profile(
    steam_id: int,
    since: datetime | None = Query(
        default=None, description="ISO timestamp; matches with played_at >= since"
    ),
    until: datetime | None = Query(
        default=None, description="ISO timestamp; matches with played_at < until"
    ),
    match_type: str | None = Query(
        default=None, description="all|premier|competitive|wingman|inhouse; defaults to all"
    ),
    season_id: int | None = Query(
        default=None, description="Restrict inhouse rows to one season; premier rows unaffected"
    ),
    db: AsyncSession = Depends(get_session),
) -> PlayerProfile:
    profile = await get_player_profile(
        db,
        steam_id,
        since=since,
        until=until,
        match_type=match_type,
        season_id=season_id,
    )
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="player not found")
    return profile
