"""Ingest worker entry point.

Polls each registered friend's Premier match history via the Steam Web API,
resolves demo URLs through the gc-bridge sidecar, downloads and decompresses
demos, and writes `matches` rows in the `pending` analysis state.

Runs as its own process so it never competes with HTTP traffic served by the
api service.

Run as:
    python -m app.workers.ingest_worker

Exits cleanly on SIGTERM / SIGINT.
"""

from __future__ import annotations

import asyncio
import logging
import signal

from app.ingest.download_queue import run_download_queue_loop
from app.ingest.loop import run_poll_loop
from app.ingest.wake import listen_for_wake
from app.settings import get_settings

log = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    if not settings.is_ingest_runnable:
        log.warning(
            "ingest disabled (INGEST_ENABLED=false or STEAM_WEB_API_KEY missing). "
            "Worker will idle and exit on signal."
        )
        # Park indefinitely so the docker container stays alive (otherwise it
        # would exit and docker-compose would restart it in a tight loop).
        await asyncio.Event().wait()
        return

    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop_event.set)

    log.info("ingest-worker starting; gc-bridge at %s", settings.gc_bridge_url)
    # Three concurrent tasks:
    #  • Steady-state chain walk on a timer.
    #  • Admin-triggered demo download queue (poll-based, 10s cadence).
    #  • Wake listener (Postgres LISTEN/NOTIFY) so the admin "poll now"
    #    button skips the configured interval.
    wake_event = asyncio.Event()
    await asyncio.gather(
        run_poll_loop(stop_event=stop_event, wake_event=wake_event),
        run_download_queue_loop(stop_event=stop_event),
        listen_for_wake(wake_event, stop_event),
    )
    log.info("ingest-worker exiting")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(main())
