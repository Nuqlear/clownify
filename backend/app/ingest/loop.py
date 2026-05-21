"""Steady-state ingest poll loop.

Single async task started by the ``ingest-worker`` process (see
``app.workers.ingest_worker``). Every tick it reads the current poll
interval from the ``config`` table (so admin changes take effect on the
next tick without a restart), enumerates active friends, and polls them
concurrently via the resolver.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import async_session_maker
from app.models.credentials import PlayerCredentials
from app.models.player import Player
from app.services.config import get_match_fetch_interval
from app.ingest.resolver import poll_all_friends

log = logging.getLogger(__name__)


async def run_poll_loop(
    *, stop_event: asyncio.Event, wake_event: asyncio.Event | None = None
) -> None:
    """Loop forever (until stop_event), polling every match_fetch_interval_seconds.

    If ``wake_event`` is provided, the wait between ticks also wakes early
    when the event is set (admin "poll now" button via Postgres NOTIFY).
    """
    log.info("ingest poll loop starting")
    while not stop_event.is_set():
        interval = await _read_interval()
        try:
            await _tick()
        except Exception:
            log.exception("ingest tick raised; continuing")
        if not await _wait_or_wake(stop_event, wake_event, interval):
            return


async def _wait_or_wake(
    stop_event: asyncio.Event,
    wake_event: asyncio.Event | None,
    timeout: float,
) -> bool:
    """Wait for the interval, or wake early on shutdown / admin trigger.

    Returns True to continue looping, False to exit.
    """
    waiters: list[asyncio.Task[bool]] = [asyncio.create_task(stop_event.wait())]
    if wake_event is not None:
        waiters.append(asyncio.create_task(wake_event.wait()))
    done, pending = await asyncio.wait(
        waiters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
    )
    for t in pending:
        t.cancel()
    if stop_event.is_set():
        return False
    if wake_event is not None and wake_event.is_set():
        wake_event.clear()
        log.info("ingest poll loop woken by admin trigger")
    return True


async def _tick() -> None:
    async with async_session_maker() as db:
        friends = await _list_active_friends(db)
    if not friends:
        log.debug("ingest tick: no active friends to poll")
        return
    log.info("ingest tick: polling %d friends", len(friends))
    results = await poll_all_friends(async_session_maker, friends)
    for sid, count in results.items():
        if count:
            log.info("friend=%s new_matches=%d", sid, count)


async def _list_active_friends(db: AsyncSession) -> list[int]:
    stmt = (
        select(Player.steam_id)
        .join(PlayerCredentials, PlayerCredentials.steam_id == Player.steam_id)
        .where(Player.is_friend.is_(True), PlayerCredentials.is_active.is_(True))
    )
    rows = await db.execute(stmt)
    return [int(sid) for (sid,) in rows.all()]


async def _read_interval() -> int:
    async with async_session_maker() as db:
        return await get_match_fetch_interval(db)


__all__ = ["run_poll_loop"]
