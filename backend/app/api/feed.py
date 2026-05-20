"""Feed read endpoint.

  GET /api/feed?friends=<csv>&before=<iso8601>&limit=<int>
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas.feed import FeedResponse
from app.services.feed import DEFAULT_LIMIT, get_feed

router = APIRouter(prefix="/api/feed", tags=["feed"])


def _parse_friend_ids(raw: str | None) -> list[int]:
    """Parse a comma-separated SteamID64 list.

    Empty / missing → []. Whitespace-tolerant. Each token must parse as a
    base-10 integer; bad input raises 400.
    """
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
    friends: str | None = Query(default=None, description="Comma-separated SteamID64s; AND semantics"),
    before: datetime | None = Query(default=None, description="Cursor: matches older than this timestamp"),
    since: datetime | None = Query(default=None, description="ISO timestamp; matches with played_at >= since"),
    until: datetime | None = Query(default=None, description="ISO timestamp; matches with played_at < until"),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=100),
    db: AsyncSession = Depends(get_session),
) -> FeedResponse:
    """Paginated reverse-chronological feed of matches."""
    friend_ids = _parse_friend_ids(friends)
    return await get_feed(
        db,
        friend_ids=friend_ids,
        before=before,
        since=since,
        until=until,
        limit=limit,
    )
