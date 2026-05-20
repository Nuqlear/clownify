"""High-level per-friend chain resolution + ingestion side-effects.

Two-step ingest per friend:

  1. Walk the friend's share-code chain via the Steam Web API
     (`web_api.iter_chain`). This is pure HTTP, no GC.
  2. For each newly discovered share code, ask gc-bridge for match info
     (the demo URL, played_at, map, match type). Pure HTTP from our side.

Then dedupe, download demos, and persist rows so the analysis worker
(chunk 5) picks them up.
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
from app.ingest.downloader import DownloadError, download_demo

log = logging.getLogger(__name__)

MAX_DOWNLOAD_ATTEMPTS = 3


async def poll_one_friend(
    db: AsyncSession,
    steam_id: int,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> int:
    """Walk the chain for one friend, ingest any new Premier matches, log result.

    Returns the number of new matches successfully archived (download +
    matches row create). Per-step errors are recorded into `poll_log` with
    a descriptive message and do not abort the rest of the loop.
    """
    creds = await db.get(PlayerCredentials, steam_id)
    if creds is None or not creds.is_active:
        return 0
    if not creds.auth_code_encrypted or not creds.latest_share_code_encrypted:
        return 0

    auth_code = decrypt(creds.auth_code_encrypted)
    last_share_code = decrypt(creds.latest_share_code_encrypted)

    discovered: list[str] = []
    try:
        async for code in web_api.iter_chain(
            steam_id=steam_id,
            auth_code=auth_code,
            known_share_code=last_share_code,
            http_client=http_client,
        ):
            discovered.append(code)
    except Exception as e:
        log.exception("chain walk failed for steam_id=%s", steam_id)
        db.add(PollLog(steam_id=steam_id, status="error", error_message=str(e)[:1000]))
        await db.commit()
        return 0

    new_count = 0
    for share_code in discovered:
        try:
            created = await _ingest_one_share_code(
                db, share_code=share_code, http_client=http_client
            )
            if created:
                new_count += 1
        except Exception as e:
            log.exception("ingest failed for share_code=%s", share_code)
            db.add(
                PollLog(
                    steam_id=steam_id,
                    status="error",
                    error_message=f"{share_code}: {e}"[:1000],
                )
            )
            await db.commit()

    if discovered:
        creds.latest_share_code_encrypted = encrypt(discovered[-1])
        creds.codes_updated_at = datetime.now(timezone.utc)
        await db.commit()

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
    """Resolve one share code to a match, download the demo, persist. Idempotent."""
    info = await gc_bridge.get_match_info(share_code, http_client=http_client)
    if info is None:
        log.warning("gc-bridge could not resolve share_code=%s; skipping", share_code)
        return False
    if not info.is_premier:
        log.debug(
            "skipping non-premier match share_code=%s match_type=%s",
            share_code,
            info.match_type,
        )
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
            map=info.map or "unknown",
            played_at=played_at,
            download_status="pending",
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

    if not info.demo_url:
        await _mark_failed(db, info.match_id, "gc-bridge returned no demo URL")
        return False

    match_row = await db.get(Match, info.match_id)
    if match_row is None:
        return False

    last_err: str | None = None
    for attempt in range(1, MAX_DOWNLOAD_ATTEMPTS + 1):
        try:
            compressed, decompressed = await download_demo(
                steam_match_id=info.match_id,
                demo_url=info.demo_url,
                http_client=http_client,
            )
            match_row.demo_path = str(decompressed)
            match_row.demo_path_compressed = str(compressed)
            match_row.download_status = "complete"
            match_row.downloaded_at = datetime.now(timezone.utc)
            match_row.download_attempts = attempt
            await db.commit()
            return True
        except DownloadError as e:
            last_err = str(e)
            log.warning(
                "download attempt %s/%s failed for match=%s: %s",
                attempt,
                MAX_DOWNLOAD_ATTEMPTS,
                info.match_id,
                e,
            )

    match_row.download_status = "failed"
    match_row.download_attempts = MAX_DOWNLOAD_ATTEMPTS
    match_row.error_message = last_err
    await db.commit()
    return False


async def _mark_failed(db: AsyncSession, match_id: int, reason: str) -> None:
    row = await db.get(Match, match_id)
    if row is None:
        return
    row.download_status = "failed"
    row.error_message = reason
    await db.commit()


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


__all__ = ["poll_one_friend", "poll_all_friends", "MAX_DOWNLOAD_ATTEMPTS"]
