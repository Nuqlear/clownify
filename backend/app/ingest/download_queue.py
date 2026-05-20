"""On-demand demo-download queue.

Admin actions can flip a match's ``download_status`` from ``skipped`` (or
``failed``) to ``requested``. This loop, owned by the ingest-worker
process, claims one such match at a time and runs the full Valve →
SeaweedFS download path against it, mirroring the steady-state ingest
flow.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import async_session_maker
from app.ingest import gc_bridge
from app.ingest.downloader import DownloadError, download_demo
from app.models.match import Match

log = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 10


async def _claim_one(db: AsyncSession) -> int | None:
    """Atomically claim one match in ``download_status='requested'``."""
    stmt = (
        select(Match)
        .where(Match.download_status == "requested")
        .order_by(Match.played_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return None
    # Flip to a transient "downloading" state so concurrent claims don't
    # race and so admin UI can show progress.
    row.download_status = "downloading"
    await db.commit()
    return row.steam_match_id


async def _process_one(match_id: int) -> None:
    """Run gc-bridge → Valve → SeaweedFS for one match."""
    async with async_session_maker() as db:
        match = await db.get(Match, match_id)
        if match is None:
            return
        share_code = match.share_code

    if not share_code:
        await _mark_failed(match_id, "match row has no share_code; cannot fetch demo URL")
        return

    try:
        info = await gc_bridge.get_match_info(share_code)
    except Exception as e:
        await _mark_failed(match_id, f"gc-bridge: {e}")
        return
    if info is None or not info.demo_url:
        await _mark_failed(match_id, "gc-bridge returned no demo URL")
        return

    try:
        await download_demo(steam_match_id=match_id, demo_url=info.demo_url)
    except DownloadError as e:
        await _mark_failed(match_id, str(e))
        return

    async with async_session_maker() as db:
        row = await db.get(Match, match_id)
        if row is None:
            return
        row.download_status = "complete"
        row.downloaded_at = datetime.now(timezone.utc)
        row.error_message = None
        await db.commit()
    log.info("download_queue: match=%s downloaded via on-demand path", match_id)


async def _mark_failed(match_id: int, reason: str) -> None:
    async with async_session_maker() as db:
        row = await db.get(Match, match_id)
        if row is None:
            return
        row.download_status = "failed"
        row.error_message = reason[:1024]
        await db.commit()
    log.warning("download_queue: match=%s failed: %s", match_id, reason)


async def run_download_queue_loop(*, stop_event: asyncio.Event) -> None:
    """Loop forever (until stop_event), pulling one requested match per tick."""
    log.info("download-queue loop starting (poll interval %ds)", POLL_INTERVAL_SECONDS)
    while not stop_event.is_set():
        match_id: int | None = None
        try:
            async with async_session_maker() as db:
                match_id = await _claim_one(db)
        except Exception:
            log.exception("download_queue: claim raised; sleeping before retry")
            await _sleep_or_stop(stop_event, POLL_INTERVAL_SECONDS)
            continue

        if match_id is None:
            await _sleep_or_stop(stop_event, POLL_INTERVAL_SECONDS)
            continue

        try:
            await _process_one(match_id)
        except Exception:
            log.exception("download_queue: process raised for match=%s", match_id)
            await _mark_failed(match_id, "internal error during download")


async def _sleep_or_stop(stop_event: asyncio.Event, seconds: int) -> None:
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        pass


__all__ = ["run_download_queue_loop"]
