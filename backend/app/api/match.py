"""Match detail + tick-snapshot endpoints.

  GET /api/match/:id            full per-match payload
  GET /api/match/:id/tick/:tick closest-tick game-state snapshot
  GET /api/match/:id/demo       stream the compressed demo (.dem.bz2)
"""

from __future__ import annotations

from typing import AsyncIterator

from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_friend
from app.db import get_session
from app.models.match import Match
from app.models.match_status import DownloadStatus
from app.models.player import Player
from app.schemas.match import MatchDetail, TickRangeRead, TickSnapshotRead
from app.services.match_detail import (
    get_match_detail,
    get_tick_range,
    get_tick_snapshot,
)
from app.settings import get_settings
from app.storage import compressed_key, decompressed_key, s3_client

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


@router.get("/{match_id}/demo")
async def match_demo_download(
    match_id: int,
    _player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    match = await db.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="match not found")
    if match.download_status != DownloadStatus.COMPLETE.value:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="demo not available")

    bucket = get_settings().s3_bucket

    # Prefer the compressed archive (smaller download); fall back to the
    # decompressed .dem when only that exists (dev seeds, or future
    # backfills that skip the bz2 step).
    candidates = [
        (compressed_key(match.steam_match_id), "application/x-bzip2"),
        (decompressed_key(match.steam_match_id), "application/octet-stream"),
    ]

    async with s3_client() as s3:
        for key, media_type in candidates:
            try:
                head = await s3.head_object(Bucket=bucket, Key=key)  # type: ignore[attr-defined]
                break
            except ClientError as e:
                code = e.response.get("Error", {}).get("Code", "")
                if code in ("404", "NoSuchKey", "NotFound"):
                    continue
                raise
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="demo not available"
            )

    content_length = head["ContentLength"]
    filename = key

    async def body_iter() -> AsyncIterator[bytes]:
        async with s3_client() as s3:
            obj = await s3.get_object(Bucket=bucket, Key=key)  # type: ignore[attr-defined]
            async with obj["Body"] as body:
                async for chunk in body.content.iter_chunked(64 * 1024):
                    yield chunk

    return StreamingResponse(
        body_iter(),
        media_type=media_type,
        headers={
            "Content-Length": str(content_length),
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
