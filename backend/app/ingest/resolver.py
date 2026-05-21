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
    """Walk the chain for one friend and queue every new match for download.

    Returns the number of new rows inserted. Per-step errors are recorded
    into ``poll_log`` and do not abort the rest of the loop. Wingman
    matches (when ``ingest_premier_only=True``) are silently skipped at
    the gc-bridge gate without producing a DB row.
    """
    creds = await db.get(PlayerCredentials, steam_id)
    if creds is None or not creds.is_active:
        return 0
    if not creds.auth_code_encrypted or not creds.latest_share_code_encrypted:
        return 0

    auth_code = decrypt(creds.auth_code_encrypted)
    last_share_code = decrypt(creds.latest_share_code_encrypted)

    # Walk the chain and ingest each code as it comes back. Every match
    # queues identically — downloads happen asynchronously in parser-worker,
    # so onboarding (potentially 30+ codes) returns in seconds.
    new_count = 0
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
                )
            except Exception as e:
                # Transient ingest failure: leave the cursor at the previous
                # successful code so the next tick retries from there.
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
            # re-run already-handled codes on the next tick.
            creds.latest_share_code_encrypted = encrypt(share_code)
            creds.codes_updated_at = datetime.now(timezone.utc)
            await db.commit()
    except Exception as e:
        log.exception("chain walk failed for steam_id=%s", steam_id)
        db.add(PollLog(steam_id=steam_id, status="error", error_message=str(e)[:1000]))
        await db.commit()
        return new_count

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
) -> bool:
    """Resolve one share code and insert a queued match row.

    No download here — parser-worker drains the ``download_status='queued'``
    queue asynchronously. Returns True if a new row was inserted, False if
    it was a dupe or was rejected by the wingman gate.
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
            download_status="queued",
            analysis_status="pending",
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
