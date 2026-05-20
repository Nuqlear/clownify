"""Parser worker.

Claims one ``matches.analysis_status='pending' AND download_status='complete'``
row at a time via ``SELECT ... FOR UPDATE SKIP LOCKED``, runs the awpy parse
in a worker thread, persists events + stats + (future) highlights, and
marks the match complete. On failure, captures the error message and marks
the match failed.

CPU-bound work runs via ``asyncio.to_thread`` so a parse never starves the
worker's tiny event loop. The worker is single-concurrency on purpose
(awpy is itself sync + CPU-heavy; running multiple parses in one process
just thrashes); horizontal scaling is achieved by running multiple
parser-worker container replicas instead.
"""

from __future__ import annotations

import asyncio
import logging
import signal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.clutches import compute_clutches
from app.analysis.economy import compute_economy
from app.analysis.highlights import detect_highlights
from app.analysis.kast import compute_kast
from app.analysis.parser import parse_demo
from app.analysis.persistence import mark_complete, mark_failed, persist_match
from app.analysis.round_meta import compute_round_meta
from app.analysis.stats import compute_counting_stats
from app.analysis.team_rosters import build_team_rosters
from app.analysis.trades import compute_trades
from app.analysis.utility import compute_utility
from app.db import async_session_maker
from app.models.match import Match
from app.models.player import Player

log = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 10  # How often we poll when no work is queued.


async def claim_one_match(db: AsyncSession) -> tuple[int, str] | None:
    """Atomically claim a single pending match.

    Returns ``(steam_match_id, demo_path)`` on success, or None when no
    rows are queued.

    The row-level lock is held only for the brief window where we flip
    ``analysis_status`` from ``pending`` to ``running``; we commit the
    status change immediately so the actual parse runs outside any lock.
    Other parser-worker replicas use ``SKIP LOCKED`` to grab a different
    match in parallel.
    """
    stmt = (
        select(Match)
        .where(
            Match.analysis_status == "pending",
            Match.download_status == "complete",
            Match.demo_path.is_not(None),
        )
        .order_by(Match.played_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None or row.demo_path is None:
        return None

    row.analysis_status = "running"
    await db.commit()
    return (row.steam_match_id, row.demo_path)


async def process_match(match_id: int, demo_path: str) -> None:
    """Parse + persist one match. Bumps analysis_status accordingly."""
    log.info("parser: starting match=%s path=%s", match_id, demo_path)
    try:
        # awpy is sync; offload to a thread so the event loop can still
        # poll for shutdown signals while parsing.
        parsed = await asyncio.to_thread(parse_demo, demo_path)
    except Exception as e:
        log.exception("parser: parse failed for match=%s", match_id)
        async with async_session_maker() as db:
            await mark_failed(db, match_id, f"parse failed: {e}")
        return

    try:
        rounds = compute_round_meta(parsed)
        num_rounds = len(rounds)
        rosters = build_team_rosters(parsed)

        mvp_per_round = {r.round_number: r.mvp_steam_id for r in rounds if r.mvp_steam_id}
        opening_killer = {r.round_number: r.opening_kill_steam_id for r in rounds}
        opening_victim = {r.round_number: r.opening_death_steam_id for r in rounds}

        stats = compute_counting_stats(
            parsed,
            num_rounds=num_rounds,
            mvp_steam_ids_per_round=mvp_per_round,
            opening_killer_per_round=opening_killer,
            opening_victim_per_round=opening_victim,
        )

        # Phase B pipeline. Order matters: trades must run before KAST so
        # the "T" in K/A/S/T can look up traded deaths.
        trades = compute_trades(parsed, stats)
        compute_kast(parsed, stats, rosters=rosters, trades=trades)
        compute_clutches(parsed, stats, rounds=rounds, rosters=rosters)
        compute_utility(parsed, stats, rosters=rosters)
        compute_economy(parsed, stats, rounds=rounds)

        # Phase C: highlight detection. We need the friend allow-list so the
        # rules only emit candidates for registered friends as primary actor.
        async with async_session_maker() as db:
            friend_ids = await _load_friend_steam_ids(db)
        highlights = detect_highlights(
            parsed,
            rounds=rounds,
            rosters=rosters,
            friend_steam_ids=friend_ids,
        )

        async with async_session_maker() as db:
            await persist_match(
                db,
                match_id=match_id,
                parsed=parsed,
                rounds_meta=rounds,
                counting_stats=stats,
                num_rounds=num_rounds,
                highlights=highlights,
            )
            await mark_complete(db, match_id)
        log.info(
            "parser: match=%s complete (rounds=%d players=%d trades=%d highlights=%d)",
            match_id,
            num_rounds,
            len(stats),
            len(trades),
            len(highlights),
        )
    except Exception as e:
        log.exception("parser: persist failed for match=%s", match_id)
        async with async_session_maker() as db:
            await mark_failed(db, match_id, f"persist failed: {e}")


async def _load_friend_steam_ids(db: AsyncSession) -> set[int]:
    """Read the current friend allow-list from the players table."""
    rows = await db.execute(select(Player.steam_id).where(Player.is_friend.is_(True)))
    return {int(sid) for (sid,) in rows.all()}


async def main() -> None:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop_event.set)

    log.info("parser-worker starting (poll interval %ds)", POLL_INTERVAL_SECONDS)
    while not stop_event.is_set():
        claimed: tuple[int, str] | None = None
        try:
            async with async_session_maker() as db:
                claimed = await claim_one_match(db)
        except Exception:
            log.exception("parser-worker: claim raised; sleeping before retry")
            await _sleep_or_stop(stop_event, POLL_INTERVAL_SECONDS)
            continue

        if claimed is None:
            await _sleep_or_stop(stop_event, POLL_INTERVAL_SECONDS)
            continue

        match_id, demo_path = claimed
        await process_match(match_id, demo_path)

    log.info("parser-worker exiting")


async def _sleep_or_stop(stop_event: asyncio.Event, seconds: int) -> None:
    """asyncio.sleep(seconds) but wakes early on shutdown signal."""
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        pass


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(main())
