"""Steady-state ingest poll loop.

Single async task started by the FastAPI lifespan. Every tick it reads the
current poll interval from the `config` table (so admin changes take effect
on the next tick without a restart), enumerates active friends, and polls
them concurrently via the resolver.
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


async def run_poll_loop(*, stop_event: asyncio.Event) -> None:
    """Loop forever (until stop_event), polling every match_fetch_interval_seconds."""
    log.info("ingest poll loop starting")
    while not stop_event.is_set():
        interval = await _read_interval()
        try:
            await _tick()
        except Exception:
            log.exception("ingest tick raised; continuing")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            return
        except asyncio.TimeoutError:
            continue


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
