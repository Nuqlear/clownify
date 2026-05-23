"""High-level per-friend chain resolution + ingestion side-effects.

Two-step ingest per friend:

  1. Walk the friend's share-code chain via the Steam Web API
     (`web_api.iter_chain`). This is pure HTTP, no GC.
  2. For each newly discovered share code, ask gc-bridge for match info
     (the demo URL, played_at, map type). Pure HTTP from our side.

Then dedupe and insert each row as ``download_status='queued',
analysis_status='pending'``. Demos are downloaded and parsed
asynchronously by parser-worker (which also handles the Premier-vs-
Competitive refinement post-download).

Wingman matches are dropped at the gc-bridge gate when
``ingest_premier_only=True``: no DB row, no download, no parse.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timezone
from typing import Callable, Iterable

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.crypto import decrypt, encrypt
from app.models.credentials import PlayerCredentials
from app.models.match import Match
from app.models.match_status import AnalysisStatus, DownloadStatus
from app.models.poll_log import PollLog
from app.ingest import gc_bridge, web_api
from app.settings import get_settings

log = logging.getLogger(__name__)


async def poll_one_friend(
    db: AsyncSession,
    steam_id: int,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> int:
    """Walk the chain for one friend, log result, return new-match count.

    Two modes, distinguished by ``creds.onboarding_walked``:

    * **First poll** (``False``): every historical share code Steam returns
      gets resolved via gc-bridge and recorded as
      ``download_status='skipped' / analysis_status='skipped'``. The match
      metadata is captured but no demo is fetched — admin promotes
      individual matches to ``queued`` via the parse endpoint when they
      want to backfill. Once the chain exhausts, flip
      ``onboarding_walked=True``.

    * **Steady state** (``True``): every new share code becomes a
      ``download_status='queued'`` row that parser-worker drains
      automatically.

    Wingman matches drop at the gc-bridge gate in both modes when
    ``INGEST_PREMIER_ONLY=True`` — they never get a row.

    Per-step errors land in ``poll_log`` and don't abort the loop.
    """
    creds = await db.get(PlayerCredentials, steam_id)
    if creds is None or not creds.is_active:
        return 0
    if not creds.auth_code_encrypted or not creds.latest_share_code_encrypted:
        return 0

    auth_code = decrypt(creds.auth_code_encrypted)
    last_share_code = decrypt(creds.latest_share_code_encrypted)
    discovery_only = not creds.onboarding_walked

    new_count = 0
    chain_completed = False
    try:
        async for share_code in web_api.iter_chain(
            steam_id=steam_id,
            auth_code=auth_code,
            known_share_code=last_share_code,
            http_client=http_client,
        ):
            try:
                created = await _ingest_one_share_code(
                    db,
                    share_code=share_code,
                    http_client=http_client,
                    discovery_only=discovery_only,
                )
            except Exception as e:
                # Transient ingest failure: leave the cursor at the
                # previous successful code so the next tick retries.
                log.exception("ingest failed for share_code=%s", share_code)
                db.add(
                    PollLog(
                        steam_id=steam_id,
                        status="error",
                        error_message=f"{share_code}: {e}"[:1000],
                    )
                )
                await db.commit()
                break
            if created:
                new_count += 1
            # Advance the cursor as we go so a crash mid-walk doesn't
            # re-resolve already-handled codes on the next tick.
            creds.latest_share_code_encrypted = encrypt(share_code)
            creds.codes_updated_at = datetime.now(timezone.utc)
            await db.commit()
        else:
            # async-for ran to natural exhaustion (Steam returned n/a).
            chain_completed = True
    except Exception as e:
        log.exception("chain walk failed for steam_id=%s", steam_id)
        db.add(PollLog(steam_id=steam_id, status="error", error_message=str(e)[:1000]))
        await db.commit()
        return new_count

    # Flip the onboarding flag only on a complete walk. If iter_chain
    # stopped early (MAX_CHAIN_STEPS, transient HTTP error), leave it
    # False so the next tick resumes discovery from the new cursor.
    if discovery_only and chain_completed:
        creds.onboarding_walked = True
        await db.commit()
        log.info("onboarding discovery complete for steam_id=%s", steam_id)

    db.add(
        PollLog(
            steam_id=steam_id,
            status="ok",
            new_matches_count=new_count,
        )
    )
    await db.commit()
    return new_count


async def _ingest_one_share_code(
    db: AsyncSession,
    *,
    share_code: str,
    http_client: httpx.AsyncClient | None = None,
    discovery_only: bool = False,
) -> bool:
    """Resolve one share code and insert a match row.

    ``discovery_only=False`` (steady state): inserts as
    ``download='queued' / analysis='pending'``; parser-worker drains it.

    ``discovery_only=True`` (onboarding chain walk): inserts as
    ``download='skipped' / analysis='skipped'``. The match is recorded
    (share code + metadata from gc-bridge) but no demo is downloaded.
    Admin promotes individual rows to ``queued`` via the parse endpoint
    when they want to backfill.

    Returns True if a new row was inserted, False if it was a dupe or
    rejected by the wingman gate.
    """
    info = await gc_bridge.get_match_info(share_code, http_client=http_client)
    if info is None:
        log.warning("gc-bridge could not resolve share_code=%s; skipping", share_code)
        return False

    # Wingman gate: if INGEST_PREMIER_ONLY is on, drop wingman matches at
    # the gc-bridge level — they're cheaply detectable (bit 0x002 or ≤4
    # active reservation slots) and we don't want even a tombstone row.
    if get_settings().ingest_premier_only and info.match_type == "wingman":
        log.debug("wingman match share_code=%s skipped at gc-bridge gate", share_code)
        return False

    played_at = (
        datetime.fromtimestamp(info.played_at_unix, tz=timezone.utc)
        if info.played_at_unix
        else datetime.now(timezone.utc)
    )

    if discovery_only:
        download_status = DownloadStatus.SKIPPED.value
        analysis_status = AnalysisStatus.SKIPPED.value
    else:
        download_status = DownloadStatus.QUEUED.value
        analysis_status = AnalysisStatus.PENDING.value

    insert_stmt = (
        pg_insert(Match)
        .values(
            steam_match_id=info.match_id,
            share_code=share_code,
            match_type=info.match_type,
            # The GC doesn't include map_name for non-participant queries; the
            # parser backfills `Match.map` from the demo header (see
            # app/analysis/persistence.py). Use "unknown" as a placeholder.
            map=info.map or "unknown",
            played_at=played_at,
            download_status=download_status,
            analysis_status=analysis_status,
        )
        .on_conflict_do_nothing(index_elements=[Match.steam_match_id])
        .returning(Match.steam_match_id)
    )
    inserted = (await db.execute(insert_stmt)).scalar_one_or_none()
    if inserted is None:
        # Already present from a previous poll or another friend's chain.
        return False
    await db.commit()
    return True


DbSessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


async def poll_all_friends(
    db_factory: DbSessionFactory, steam_ids: Iterable[int]
) -> dict[int, int]:
    """Poll each friend in parallel with per-friend error boundaries.

    Returns {steam_id: new_matches_count}. Per-friend failures appear as 0
    in the result; the error itself lands in `poll_log`.
    """

    async def _one(sid: int) -> tuple[int, int]:
        async with db_factory() as db:
            try:
                count = await poll_one_friend(db, sid)
            except Exception:
                log.exception("poll_one_friend crashed for steam_id=%s", sid)
                count = 0
        return sid, count

    results = await asyncio.gather(*[_one(sid) for sid in steam_ids])
    return dict(results)


__all__ = ["poll_one_friend", "poll_all_friends"]
