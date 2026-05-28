"""Parser worker.

Claims and processes one unit of post-ingest work per iteration:

  • Job ``download`` — pulls a ``download_status='queued'`` row, re-resolves
    the demo URL via gc-bridge, fetches the demo to S3, then flips to
    ``download='complete' / analysis='pending'`` so the parse job picks it
    up on the next iteration.
  • Job ``parse`` — pulls a ``download='complete' AND analysis='pending'``
    row, stages the demo from S3, reads ``m_iCompetitiveRankType`` to
    classify the match, then either runs the full awpy parse (Premier, or
    ``INGEST_PREMIER_ONLY=False``) or cancels and deletes the demo
    (non-Premier with the filter on).

The two job types share one ``SELECT ... FOR UPDATE SKIP LOCKED`` claim,
so the three parser-worker replicas interleave downloads and parses
naturally — there's no separate downloader pool. CPU-heavy work
(``parse_demo``) runs in ``asyncio.to_thread`` to keep the event loop
responsive for shutdown signals; downloads are IO-bound and run on the
loop directly.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.settings import get_settings
from app.storage import decompressed_key, delete_demo, s3_client

from dataclasses import replace as dataclass_replace

from app.analysis.core.side import parse_side
from app.analysis.highlights import HighlightCandidateDetected, detect_highlights
from app.analysis.parsing.awpy_loader import parse_demo
from app.analysis.parsing.flashes import enrich_flashes
from app.analysis.parsing.premier import (
    PremierRatingProbe,
    read_match_type,
    read_premier_ratings,
)
from app.analysis.persistence import (
    mark_cancelled,
    mark_failed,
    persist_match,
    refresh_player_profiles,
)
from app.analysis.rounds.round_meta import RoundMeta, compute_round_meta
from app.analysis.rounds.rosters import build_team_rosters, starting_sides
from app.analysis.stats import ComputeContext, run_all_computers
from app.analysis.highlights.weights import (
    STREAK_BREAKER_THRESHOLD,
    match_weight,
    play_weight,
    team_losing_streak,
)
from app.db import async_session_maker
from app.ingest import gc_bridge
from app.ingest.downloader import DownloadError, download_demo
from app.models.inhouse_lobby import InhouseLobby
from app.models.match import Match
from app.models.match_status import AnalysisStatus, DownloadStatus
from app.models.player import Player
from app.services.economy_service import credit_balance_for_inhouse_match
from app.services.rating_service import apply_inhouse_rating

log = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 10  # How often we poll when no work is queued.
ZOMBIE_SWEEP_INTERVAL_SECONDS = 5 * 60  # 5 min between periodic zombie sweeps.
STALE_RUNNING_THRESHOLD_MINUTES = 15
STALE_DOWNLOADING_THRESHOLD_MINUTES = 15


JobKind = Literal["download", "parse"]


@dataclass
class Claim:
    """A row claimed by ``claim_work``. ``kind`` tells the loop which step to run."""

    match_id: int
    kind: JobKind
    share_code: str | None  # needed by the download path (re-resolve via gc-bridge)


async def sweep_stale_running(db: AsyncSession) -> int:
    """Reset zombie ``running`` and ``downloading`` rows back to claimable states.

    A worker can die mid-claim (restart, OOM, SIGKILL) leaving a row in a
    transient state forever. ``SELECT ... FOR UPDATE SKIP LOCKED`` won't
    touch those rows, so without this sweep they're invisible. We pair
    each transient state with its claim-time liveness marker and its
    prior state:

      * ``analysis_status='running'`` + ``analysis_started_at`` →
        reset to ``'pending'``
      * ``download_status='downloading'`` + ``download_started_at`` →
        reset to ``'queued'``

    Rows are considered stale only if they've been in the transient state
    longer than ``STALE_*_THRESHOLD_MINUTES``. Returns the total count
    reset.
    """
    now = datetime.now(timezone.utc)
    parse_cutoff = now - timedelta(minutes=STALE_RUNNING_THRESHOLD_MINUTES)
    download_cutoff = now - timedelta(minutes=STALE_DOWNLOADING_THRESHOLD_MINUTES)

    reset_parse = await db.execute(
        update(Match)
        .where(
            Match.analysis_status == AnalysisStatus.RUNNING,
            (Match.analysis_started_at.is_(None)) | (Match.analysis_started_at < parse_cutoff),
        )
        .values(analysis_status=AnalysisStatus.PENDING, analysis_started_at=None)
    )
    reset_download = await db.execute(
        update(Match)
        .where(
            Match.download_status == DownloadStatus.DOWNLOADING,
            (Match.download_started_at.is_(None)) | (Match.download_started_at < download_cutoff),
        )
        .values(download_status=DownloadStatus.QUEUED, download_started_at=None)
    )
    await db.commit()
    return (reset_parse.rowcount or 0) + (reset_download.rowcount or 0)


async def claim_work(db: AsyncSession) -> Claim | None:
    """Atomically claim one unit of work, returning the kind to run.

    Prefers parse claims over download claims so completed-but-unparsed
    rows don't pile up while downloads run. Returns ``None`` when neither
    queue has work.
    """
    parse_row = (
        await db.execute(
            select(Match)
            .where(
                Match.analysis_status == AnalysisStatus.PENDING,
                Match.download_status == DownloadStatus.COMPLETE,
            )
            .order_by(Match.played_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
    ).scalar_one_or_none()
    if parse_row is not None:
        parse_row.analysis_status = AnalysisStatus.RUNNING
        parse_row.analysis_started_at = datetime.now(timezone.utc)
        await db.commit()
        return Claim(
            match_id=parse_row.steam_match_id,
            kind="parse",
            share_code=parse_row.share_code,
        )

    download_row = (
        await db.execute(
            select(Match)
            .where(Match.download_status == DownloadStatus.QUEUED)
            .order_by(Match.played_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
    ).scalar_one_or_none()
    if download_row is not None:
        download_row.download_status = DownloadStatus.DOWNLOADING
        download_row.download_started_at = datetime.now(timezone.utc)
        await db.commit()
        return Claim(
            match_id=download_row.steam_match_id,
            kind="download",
            share_code=download_row.share_code,
        )

    return None


async def do_download(match_id: int, share_code: str | None) -> None:
    """Resolve a fresh demo URL via gc-bridge and download to S3.

    On success: flips the row to ``download='complete' / analysis='pending'``
    so the next claim iteration picks it up for parsing.
    On failure: marks ``download='failed'`` with the error message.
    """
    log.info("parser: download starting match=%s", match_id)
    if not share_code:
        await _mark_download_failed(match_id, "match row has no share_code")
        return

    try:
        info = await gc_bridge.get_match_info(share_code)
    except Exception as e:
        await _mark_download_failed(match_id, f"gc-bridge: {e}")
        return
    if info is None or not info.demo_url:
        await _mark_download_failed(match_id, "gc-bridge returned no demo URL")
        return

    async def _bump_attempt() -> None:
        """Increment download_attempts before each actual Valve fetch.

        Fires from inside ``download_demo`` exactly when we're about to hit
        the network (skipped on the S3-cache-hit no-op path). Runs whether
        or not the fetch later succeeds, so the counter reflects real
        attempts and surfaces flaky downloads to the admin UI.
        """
        async with async_session_maker() as db:
            await db.execute(
                update(Match)
                .where(Match.steam_match_id == match_id)
                .values(download_attempts=Match.download_attempts + 1)
            )
            await db.commit()

    try:
        await download_demo(
            steam_match_id=match_id,
            demo_url=info.demo_url,
            on_fetch_attempt=_bump_attempt,
        )
    except DownloadError as e:
        await _mark_download_failed(match_id, str(e))
        return
    except Exception as e:
        # Anything else (httpx transport errors, boto S3 errors, bz2 errors,
        # ...) would otherwise propagate up and leave the row stuck in
        # ``download_status='downloading'`` until the 15-min zombie sweep.
        # Surface the exception type for easier diagnosis.
        log.exception("parser: download raised unexpectedly match=%s", match_id)
        await _mark_download_failed(match_id, f"{type(e).__name__}: {e}")
        return

    async with async_session_maker() as db:
        row = await db.get(Match, match_id)
        if row is None:
            return
        row.download_status = DownloadStatus.COMPLETE
        row.downloaded_at = datetime.now(timezone.utc)
        row.error_message = None
        # Brand-new queued rows are already 'pending', but admin re-downloads
        # of previously cancelled/failed matches need the analysis side reset
        # so parser-worker re-claims them on the next iteration.
        row.analysis_status = AnalysisStatus.PENDING
        row.analysis_started_at = None
        row.analysis_completed_at = None
        await db.commit()
    log.info("parser: download complete match=%s", match_id)


async def _mark_download_failed(match_id: int, reason: str) -> None:
    async with async_session_maker() as db:
        row = await db.get(Match, match_id)
        if row is None:
            return
        row.download_status = DownloadStatus.FAILED
        row.error_message = reason[:1024]
        await db.commit()
    log.warning("parser: download failed match=%s: %s", match_id, reason)


async def _stage_demo(match_id: int) -> str:
    """Pull ``<match_id>.dem`` from S3 into a tempfile and return its path.

    Streams in chunks via ``download_fileobj`` rather than buffering the
    entire decompressed demo (~150-300 MB) in RAM. With three parser-worker
    replicas this previously peaked at ~1 GB transient memory.
    """
    bucket = get_settings().s3_bucket
    key = decompressed_key(match_id)
    fd, path = tempfile.mkstemp(suffix=".dem", prefix=f"clownify-{match_id}-")
    os.close(fd)
    async with s3_client() as s3:
        with open(path, "wb") as f:
            await s3.download_fileobj(bucket, key, f)  # type: ignore[attr-defined]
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

    # Skip the m_iCompetitiveRankType peek for matches already stamped as
    # ``inhouse`` by the matchzy demo-upload webhook — inhouse demos do
    # not have a ranked-mode field, and the inhouse pipeline sets the
    # match_type at upload time. Reading the rank type would just return
    # None and trip the cancellation branch when INGEST_PREMIER_ONLY=True.
    match_type: str | None = None
    async with async_session_maker() as db:
        existing = await db.get(Match, match_id)
        if existing is not None and existing.match_type == "inhouse":
            match_type = "inhouse"

    if match_type != "inhouse":
        # Cheap pre-parse: read CCSPlayerController.m_iCompetitiveRankType from
        # one tick. If INGEST_PREMIER_ONLY is on and the read SUCCEEDED with a
        # non-Premier value, short-circuit before paying for the full awpy parse.
        # If the read returned None (e.g. truncated demo), fall through to the
        # full parse so the real error surfaces as analysis_status='failed'
        # rather than a silent cancellation.
        try:
            match_type = await asyncio.to_thread(read_match_type, demo_path)
        except Exception:
            log.exception("parser: rank-type check raised for match=%s", match_id)
            match_type = None

    settings = get_settings()
    if (
        settings.ingest_premier_only
        and match_type is not None
        and match_type not in ("premier", "inhouse")
    ):
        log.info(
            "parser: match=%s rejected by INGEST_PREMIER_ONLY (match_type=%s); "
            "cancelling and deleting demo",
            match_id,
            match_type,
        )
        if demo_path is not None:
            try:
                os.unlink(demo_path)
            except OSError:
                pass
        try:
            await delete_demo(match_id)
        except Exception:
            log.exception("parser: S3 demo delete failed for match=%s", match_id)
        async with async_session_maker() as db:
            await mark_cancelled(db, match_id, match_type=match_type)
        return

    # Premier (or premier filter off): record the refined match_type before
    # committing to the full parse. If the parse later crashes, the row
    # still carries the truthful match_type for debugging.
    if match_type is not None:
        async with async_session_maker() as db:
            row = await db.get(Match, match_id)
            if row is not None:
                row.match_type = match_type
                await db.commit()

    # Cheap second pre-parse: extract pre-match rating + predicted post-match
    # values for Premier matches. CS2 only broadcasts these during Premier
    # reservations; for competitive/wingman the columns are 0/missing and the
    # function returns {} cleanly. Failure here must NOT fail the match.
    premier_ratings: dict[int, PremierRatingProbe] = {}
    if match_type == "premier":
        try:
            premier_ratings = await asyncio.to_thread(read_premier_ratings, demo_path)
        except Exception:
            log.exception("parser: premier-rating read raised for match=%s", match_id)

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
        rosters = build_team_rosters(parsed)
        # demoparser2's player_blind event has neither round_num nor
        # is_teammate. Backfill both now that we have rounds + rosters, so
        # both stat computation and flash persistence see correct values.
        parsed.flashes = enrich_flashes(parsed.flashes, parsed.rounds, rosters, parsed.grenades)

        ctx = ComputeContext(
            parsed=parsed,
            rounds=rounds,
            rosters=rosters,
            mvp_per_round={r.round_number: r.mvp_steam_id for r in rounds if r.mvp_steam_id},
            opening_killer_per_round={r.round_number: r.opening_kill_steam_id for r in rounds},
            opening_victim_per_round={r.round_number: r.opening_death_steam_id for r in rounds},
            round_winner_sides={r.round_number: r.winner_side for r in rounds},
        )
        stats = run_all_computers(ctx)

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

        # Player sides come from the per-tick player table in the first
        # half — every active player gets a side every tick, so this picks
        # up survivors who never appear in kill/damage events too. The
        # MatchDetail UI uses side_start to label win/loss from each
        # friend's perspective.
        side_per_player = starting_sides(parsed)

        # Inhouse matches scope per-player aggregates to the lobby roster so
        # bot-filled solo-test demos (and any stray spectator that slipped
        # past matchzy) don't poison match_players / match_player_stats with
        # synthetic steamids that have no Player row. Event tables stay
        # untouched — bot kills/damages still render on the kills tab.
        roster: set[int] | None = None
        if match_type == "inhouse":
            async with async_session_maker() as db:
                lobby = (
                    await db.execute(select(InhouseLobby).where(InhouseLobby.match_id == match_id))
                ).scalar_one_or_none()
            if lobby is not None:
                roster = set(lobby.team_a_player_ids) | set(lobby.team_b_player_ids)

        # Single-commit lifecycle: persist + analysis_status flip ride one TX
        # so a crash between them is impossible. persist_match does NOT touch
        # Steam HTTP — it returns the stale SteamID list, which we refresh in
        # a separate session (with advisory-lock self-coordination) AFTER the
        # commit releases parse-time row locks.
        async with async_session_maker() as db:
            stale_player_ids = await persist_match(
                db,
                match_id=match_id,
                parsed=parsed,
                rounds_meta=rounds,
                counting_stats=stats,
                num_rounds=ctx.num_rounds,
                highlights=highlights,
                side_per_player=side_per_player,
                premier_ratings=premier_ratings,
                roster=roster,
            )
            match_row = await db.get(Match, match_id)
            if match_row is not None:
                match_row.analysis_status = AnalysisStatus.COMPLETE
                match_row.analysis_completed_at = datetime.now(timezone.utc)
                match_row.error_message = None
            await db.commit()
        log.info(
            "parser: match=%s complete (rounds=%d players=%d trades=%d highlights=%d)",
            match_id,
            ctx.num_rounds,
            len(stats),
            len(ctx.trades),
            len(highlights),
        )

        # Post-parse rating update for inhouse matches. Runs in a fresh
        # session AFTER the persist commit (so parse output is durable
        # regardless of rating-update outcome) and is idempotent via
        # ``UNIQUE(match_id, player_steam_id)`` on inhouse_rating_history.
        # Failure here is logged-and-continued — never roll back the parse.
        if match_type == "inhouse":
            try:
                settings = get_settings()
                async with async_session_maker() as db:
                    await apply_inhouse_rating(
                        db,
                        match_id=match_id,
                        k_factor=settings.inhouse_elo_k_factor,
                        base_rating=settings.inhouse_elo_base_rating,
                    )
            except Exception:
                log.exception(
                    "parser: inhouse rating update failed for match=%s "
                    "(parse output is committed regardless)",
                    match_id,
                )

            # Skin-economy win/draw payout. Separate try so a rating failure
            # doesn't skip the credit and vice-versa; both are idempotent and
            # log-and-continue (never roll back the parse).
            try:
                async with async_session_maker() as db:
                    await credit_balance_for_inhouse_match(db, match_id=match_id)
            except Exception:
                log.exception(
                    "parser: inhouse balance credit failed for match=%s "
                    "(parse output is committed regardless)",
                    match_id,
                )

        if stale_player_ids:
            try:
                await refresh_player_profiles(stale_player_ids)
            except Exception:
                log.exception("parser: post-commit profile refresh failed for match=%s", match_id)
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
        actor_side = parse_side(h.actor_side)
        if actor_side is not None:
            streak = team_losing_streak(rounds, actor_side, up_to_round=round_meta.round_number)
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

    # Startup sweep: reset any transient-state rows from workers that died
    # before completing. Without this, a `docker compose restart` (or OOM,
    # host reboot) leaves in-progress matches stuck forever — the claim
    # queries skip rows in transient states.
    try:
        async with async_session_maker() as db:
            reset = await sweep_stale_running(db)
            if reset:
                log.warning("parser-worker: reset %d zombie row(s) on startup", reset)
    except Exception:
        log.exception("parser-worker: startup zombie sweep raised")

    last_sweep = asyncio.get_event_loop().time()
    while not stop_event.is_set():
        # Periodic zombie sweep — catches stuck transient-state rows from
        # still-alive workers (hung on a corrupt demo) and sibling-replica
        # crashes.
        now = asyncio.get_event_loop().time()
        if now - last_sweep >= ZOMBIE_SWEEP_INTERVAL_SECONDS:
            try:
                async with async_session_maker() as db:
                    reset = await sweep_stale_running(db)
                    if reset:
                        log.warning("parser-worker: reset %d zombie row(s)", reset)
            except Exception:
                log.exception("parser-worker: periodic zombie sweep raised")
            last_sweep = now

        claim: Claim | None = None
        try:
            async with async_session_maker() as db:
                claim = await claim_work(db)
        except Exception:
            log.exception("parser-worker: claim raised; sleeping before retry")
            await _sleep_or_stop(stop_event, POLL_INTERVAL_SECONDS)
            continue

        if claim is None:
            await _sleep_or_stop(stop_event, POLL_INTERVAL_SECONDS)
            continue

        try:
            if claim.kind == "download":
                await do_download(claim.match_id, claim.share_code)
            else:
                await process_match(claim.match_id)
        except Exception:
            # Both ``do_download`` and ``process_match`` already handle their
            # own DB writes on failure paths; this catches programming
            # errors that escape both. Don't leave the loop wedged.
            log.exception("parser-worker: %s job for match=%s raised", claim.kind, claim.match_id)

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
