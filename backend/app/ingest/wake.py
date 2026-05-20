"""Cross-process wake signal for the ingest poll loop.

The ingest worker normally sleeps for ``MATCH_FETCH_INTERVAL_SECONDS``
between ticks. An admin can short-circuit that wait via the "poll now"
button, which boils down to a Postgres ``NOTIFY`` on the channel below.
The worker holds a long-lived psycopg connection ``LISTEN``-ing for it
and sets a local asyncio Event the poll loop races against its sleep.
"""

from __future__ import annotations

import asyncio
import logging

import psycopg
from sqlalchemy import text

from app.db import async_session_maker
from app.settings import get_settings

log = logging.getLogger(__name__)

NOTIFY_CHANNEL = "clownify_ingest_wake"


async def signal_wake() -> None:
    """Send a NOTIFY so a listening ingest worker wakes immediately."""
    async with async_session_maker() as db:
        await db.execute(text(f"NOTIFY {NOTIFY_CHANNEL}"))
        await db.commit()


async def listen_for_wake(
    wake_event: asyncio.Event,
    stop_event: asyncio.Event,
) -> None:
    """Long-running task: LISTEN on the channel, set wake_event on NOTIFY.

    Reconnects with a small backoff on transient errors. Returns cleanly
    when ``stop_event`` is set.
    """
    raw_url = _raw_psycopg_url(get_settings().database_url)
    while not stop_event.is_set():
        try:
            async with await psycopg.AsyncConnection.connect(
                raw_url, autocommit=True
            ) as conn:
                await conn.execute(f"LISTEN {NOTIFY_CHANNEL}")
                log.info("wake listener attached to %s", NOTIFY_CHANNEL)
                # Race the notify stream against stop_event so we exit
                # promptly on shutdown rather than blocking on conn.notifies().
                consumer = asyncio.create_task(_drain_notifies(conn, wake_event))
                stopper = asyncio.create_task(stop_event.wait())
                _, pending = await asyncio.wait(
                    [consumer, stopper], return_when=asyncio.FIRST_COMPLETED
                )
                for t in pending:
                    t.cancel()
                if stop_event.is_set():
                    return
        except (psycopg.OperationalError, OSError) as e:
            log.warning("wake listener disconnected: %s; reconnecting in 5s", e)
        except Exception:
            log.exception("wake listener crashed; reconnecting in 5s")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=5)
            return
        except asyncio.TimeoutError:
            continue


async def _drain_notifies(
    conn: psycopg.AsyncConnection, wake_event: asyncio.Event
) -> None:
    async for notify in conn.notifies():
        log.info("wake signal received (pid=%s)", notify.pid)
        wake_event.set()


def _raw_psycopg_url(sqlalchemy_url: str) -> str:
    """Strip the SQLAlchemy dialect prefix so psycopg accepts the URL directly."""
    if sqlalchemy_url.startswith("postgresql+psycopg://"):
        return "postgresql://" + sqlalchemy_url[len("postgresql+psycopg://") :]
    if sqlalchemy_url.startswith("postgresql+asyncpg://"):
        return "postgresql://" + sqlalchemy_url[len("postgresql+asyncpg://") :]
    return sqlalchemy_url


__all__ = ["NOTIFY_CHANNEL", "signal_wake", "listen_for_wake"]
