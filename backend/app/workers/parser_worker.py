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
import os
import signal
import tempfile
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.settings import get_settings
from app.storage import decompressed_key, s3_client

from dataclasses import replace as dataclass_replace

from app.analysis.alive_time import compute_alive_time
from app.analysis.clutches import compute_clutches
from app.analysis.drops import compute_drops
from app.analysis.economy import compute_economy
from app.analysis.purchases import compute_purchases
from app.analysis.highlights import HighlightCandidateDetected, detect_highlights
from app.analysis.kast import compute_kast
from app.analysis.parser import parse_demo
from app.analysis.persistence import mark_complete, mark_failed, persist_match
from app.analysis.round_meta import RoundMeta, compute_round_meta
from app.analysis.stats import compute_counting_stats
from app.analysis.parser import enrich_flashes
from app.analysis.team_rosters import build_team_rosters
from app.analysis.weights import (
    STREAK_BREAKER_THRESHOLD,
    match_weight,
    play_weight,
    team_losing_streak,
)
from app.analysis.trades import compute_trades
from app.analysis.utility import compute_utility
from app.db import async_session_maker
from app.models.match import Match
from app.models.player import Player

log = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 10  # How often we poll when no work is queued.
ZOMBIE_SWEEP_INTERVAL_SECONDS = 5 * 60  # 5 min between periodic zombie sweeps.
STALE_RUNNING_THRESHOLD_MINUTES = 15


async def sweep_stale_running(db: AsyncSession) -> int:
    """Reset zombie 'running' matches back to 'pending'.

    A match goes zombie when the worker that claimed it dies (restart, OOM,
    SIGKILL) before flipping the status to 'complete' / 'failed'. The
    ``SELECT ... FOR UPDATE SKIP LOCKED`` claim query won't touch 'running'
    rows, so without this sweep the match is invisible to subsequent
    workers and never re-parsed.

    Returns the count of rows reset so the caller can log it. Tolerant of
    rows with no ``analysis_started_at`` (legacy data pre-migration).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=STALE_RUNNING_THRESHOLD_MINUTES)
    stmt = (
        update(Match)
        .where(
            Match.analysis_status == "running",
            (Match.analysis_started_at.is_(None)) | (Match.analysis_started_at < cutoff),
        )
        .values(analysis_status="pending", analysis_started_at=None)
    )
    result = await db.execute(stmt)
    await db.commit()
    return result.rowcount or 0


async def claim_one_match(db: AsyncSession) -> int | None:
    """Atomically claim a single pending match.

    Returns ``steam_match_id`` on success, or None when no rows are queued.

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
        )
        .order_by(Match.played_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return None

    row.analysis_status = "running"
    row.analysis_started_at = datetime.now(timezone.utc)
    await db.commit()
    return row.steam_match_id


async def _stage_demo(match_id: int) -> str:
    """Pull ``<match_id>.dem`` from S3 into a tempfile and return its path."""
    bucket = get_settings().s3_bucket
    key = decompressed_key(match_id)
    fd, path = tempfile.mkstemp(suffix=".dem", prefix=f"clownify-{match_id}-")
    os.close(fd)
    async with s3_client() as s3:
        obj = await s3.get_object(Bucket=bucket, Key=key)  # type: ignore[attr-defined]
        async with obj["Body"] as stream:
            data = await stream.read()
    with open(path, "wb") as f:
        f.write(data)
    return path


async def process_match(match_id: int) -> None:
    """Parse + persist one match. Bumps analysis_status accordingly."""
    log.info("parser: starting match=%s", match_id)
    demo_path: str | None = None
    try:
        demo_path = await _stage_demo(match_id)
    except Exception as e:
        log.exception("parser: fetch from S3 failed for match=%s", match_id)
        async with async_session_maker() as db:
            await mark_failed(db, match_id, f"fetch failed: {e}")
        return

    try:
        # awpy is sync; offload to a thread so the event loop can still
        # poll for shutdown signals while parsing.
        parsed = await asyncio.to_thread(parse_demo, demo_path)
    except Exception as e:
        log.exception("parser: parse failed for match=%s", match_id)
        async with async_session_maker() as db:
            await mark_failed(db, match_id, f"parse failed: {e}")
        return
    finally:
        if demo_path is not None:
            try:
                os.unlink(demo_path)
            except OSError:
                pass

    try:
        rounds = compute_round_meta(parsed)
        num_rounds = len(rounds)
        rosters = build_team_rosters(parsed)
        # demoparser2's player_blind event has neither round_num nor
        # is_teammate. Backfill both now that we have rounds + rosters, so
        # both stat computation and flash persistence see correct values.
        parsed.flashes = enrich_flashes(parsed.flashes, parsed.rounds, rosters)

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
        # v2 badge signals: alive time, weapon drops, defuse-kit purchases.
        # All three silently no-op when their source data isn't available.
        compute_alive_time(parsed, stats)
        compute_purchases(parsed, stats)
        compute_drops(parsed, stats)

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

        # Layer context weights: each detected highlight gets a
        # context_multiplier = match_weight * play_weight, which the
        # persistence layer multiplies with base_score to write
        # significance_score. See app/analysis/weights.py.
        highlights = _apply_context_weights(highlights, rounds)

        # Player sides come from the first-round roster (before any halftime
        # swap). The MatchDetail UI uses side_start to label win/loss for each
        # friend's perspective.
        side_per_player: dict[int, str] = {}
        if rosters:
            first_round = min(rosters.keys())
            side_per_player = dict(rosters[first_round])

        async with async_session_maker() as db:
            await persist_match(
                db,
                match_id=match_id,
                parsed=parsed,
                rounds_meta=rounds,
                counting_stats=stats,
                num_rounds=num_rounds,
                highlights=highlights,
                side_per_player=side_per_player,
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


def _apply_context_weights(
    highlights: list[HighlightCandidateDetected],
    rounds: list[RoundMeta],
) -> list[HighlightCandidateDetected]:
    """Layer match_weight * play_weight onto each detected highlight.

    Returns a new list (HighlightCandidateDetected is frozen). Detectors only
    know their own event-shape; this function knows the per-round and
    per-match context, so it can compute the multiplier without each detector
    needing to import weights.py.
    """
    rounds_by_num = {r.round_number: r for r in rounds}
    weighted: list[HighlightCandidateDetected] = []
    for h in highlights:
        round_meta = rounds_by_num.get(h.round_number)
        if round_meta is None:
            weighted.append(h)
            continue
        m_w = match_weight(
            round_number=round_meta.round_number,
            t_score_before=round_meta.t_score_before,
            ct_score_before=round_meta.ct_score_before,
        )
        actor_streak_broken = False
        if h.actor_side in ("T", "CT"):
            streak = team_losing_streak(
                rounds, h.actor_side, up_to_round=round_meta.round_number
            )
            actor_streak_broken = streak >= STREAK_BREAKER_THRESHOLD
        p_w = play_weight(
            round_meta,
            is_round_ender=h.is_round_ender,
            actor_streak_broken=actor_streak_broken,
        )
        weighted.append(dataclass_replace(h, context_multiplier=m_w * p_w))
    return weighted


async def main() -> None:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop_event.set)

    log.info("parser-worker starting (poll interval %ds)", POLL_INTERVAL_SECONDS)

    # Startup sweep: reset any 'running' rows from previous workers that
    # died before completing. Without this, a `docker compose restart` (or
    # OOM, host reboot) leaves the in-progress match stuck forever — the
    # claim query only sees 'pending' rows.
    try:
        async with async_session_maker() as db:
            reset = await sweep_stale_running(db)
            if reset:
                log.warning("parser-worker: reset %d zombie 'running' match(es) on startup", reset)
    except Exception:
        log.exception("parser-worker: startup zombie sweep raised")

    last_sweep = asyncio.get_event_loop().time()
    while not stop_event.is_set():
        # Periodic zombie sweep — catches matches stuck in 'running' by a
        # still-alive worker (e.g. awpy hung on a corrupt demo) AND zombies
        # from a sibling replica that died.
        now = asyncio.get_event_loop().time()
        if now - last_sweep >= ZOMBIE_SWEEP_INTERVAL_SECONDS:
            try:
                async with async_session_maker() as db:
                    reset = await sweep_stale_running(db)
                    if reset:
                        log.warning("parser-worker: reset %d zombie 'running' match(es)", reset)
            except Exception:
                log.exception("parser-worker: periodic zombie sweep raised")
            last_sweep = now

        match_id: int | None = None
        try:
            async with async_session_maker() as db:
                match_id = await claim_one_match(db)
        except Exception:
            log.exception("parser-worker: claim raised; sleeping before retry")
            await _sleep_or_stop(stop_event, POLL_INTERVAL_SECONDS)
            continue

        if match_id is None:
            await _sleep_or_stop(stop_event, POLL_INTERVAL_SECONDS)
            continue

        await process_match(match_id)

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
