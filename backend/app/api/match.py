"""Match detail + tick-snapshot endpoints.

  GET /api/match/:id            full per-match payload
  GET /api/match/:id/tick/:tick closest-tick game-state snapshot
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas.match import MatchDetail, TickRangeRead, TickSnapshotRead
from app.services.match_detail import (
    get_match_detail,
    get_tick_range,
    get_tick_snapshot,
)

router = APIRouter(prefix="/api/match", tags=["match"])


@router.get("/{match_id}", response_model=MatchDetail)
async def match_detail(
    match_id: int,
    db: AsyncSession = Depends(get_session),
) -> MatchDetail:
    detail = await get_match_detail(db, match_id)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="match not found")
    return detail


@router.get("/{match_id}/tick/{tick}", response_model=TickSnapshotRead)
async def match_tick(
    match_id: int,
    tick: int,
    db: AsyncSession = Depends(get_session),
) -> TickSnapshotRead:
    snap = await get_tick_snapshot(db, match_id, tick)
    if snap is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="match not found")
    return snap


@router.get("/{match_id}/ticks", response_model=TickRangeRead)
async def match_tick_range(
    match_id: int,
    start: int = Query(..., description="inclusive start tick"),
    end: int = Query(..., description="inclusive end tick"),
    db: AsyncSession = Depends(get_session),
) -> TickRangeRead:
    rng = await get_tick_range(db, match_id, start, end)
    if rng is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="match not found")
    return rng
