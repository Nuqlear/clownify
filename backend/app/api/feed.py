"""Feed read endpoint.

  GET /api/feed?friends=<csv>&cursor=<opaque>&since=<iso>&until=<iso>
                &limit=<int>&source=<all|premier|inhouse>

Returns a polymorphic, cursor-paginated stream of typed items merged
across Premier and Inhouse sources (design D12).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas.feed import FeedResponse
from app.services.feed import DEFAULT_LIMIT, get_feed

router = APIRouter(prefix="/api/feed", tags=["feed"])


SourceLiteral = Literal["all", "premier", "inhouse"]


def _parse_friend_ids(raw: str | None) -> list[int]:
    """Parse a comma-separated SteamID64 list (whitespace-tolerant)."""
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


@router.get("", response_model=FeedResponse)
async def feed(
    friends: str | None = Query(
        default=None, description="Comma-separated SteamID64s; AND semantics"
    ),
    cursor: str | None = Query(default=None, description="Opaque keyset cursor from previous page"),
    since: datetime | None = Query(
        default=None, description="ISO timestamp; items with occurred_at >= since"
    ),
    until: datetime | None = Query(
        default=None, description="ISO timestamp; items with occurred_at < until"
    ),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=100),
    source: SourceLiteral = Query(default="all"),
    season_id: int | None = Query(
        default=None, description="Restrict inhouse rows to one season; premier rows unaffected"
    ),
    db: AsyncSession = Depends(get_session),
) -> FeedResponse:
    """Paginated reverse-chronological feed of typed items."""
    friend_ids = _parse_friend_ids(friends)
    return await get_feed(
        db,
        friend_ids=friend_ids,
        cursor=cursor,
        since=since,
        until=until,
        limit=limit,
        source=source,
        season_id=season_id,
    )
