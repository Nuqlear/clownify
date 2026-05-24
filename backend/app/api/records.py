"""Records read endpoint.

  GET /api/records?since=&until=&map=&match_type=&season_id=&friends=

Same filter axes as ``/api/leaderboard`` (date window, map multiselect,
match-type pill, inhouse season, friend subset) — the records page reuses
the topbar pills and the leaderboard-style date picker. Unlike the
leaderboard there is no ``metric`` param: the response carries every
record section at once for a single-scroll page.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas.records import RecordsResponse
from app.services.records import get_records

router = APIRouter(prefix="/api/records", tags=["records"])


def _parse_friend_ids(raw: str | None) -> list[int]:
    """Parse a comma-separated SteamID64 list (same shape as /api/leaderboard)."""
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


@router.get("", response_model=RecordsResponse)
async def records(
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
    match_type: str | None = Query(
        default=None, description="all|premier|competitive|wingman|inhouse; defaults to all"
    ),
    season_id: int | None = Query(
        default=None, description="Restrict inhouse rows to one season; premier rows unaffected"
    ),
    friends: str | None = Query(
        default=None, description="Comma-separated SteamID64s; restrict records to this subset"
    ),
    db: AsyncSession = Depends(get_session),
) -> RecordsResponse:
    friend_ids = _parse_friend_ids(friends)
    map_filter: list[str] | None = None
    if map:
        slugs = [s.strip() for s in map.split(",") if s.strip()]
        map_filter = slugs or None
    return await get_records(
        db,
        since=since,
        until=until,
        map_filter=map_filter,
        match_type=match_type,
        season_id=season_id,
        friend_ids=friend_ids or None,
    )
