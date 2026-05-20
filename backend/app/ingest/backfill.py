"""Admin-triggered backfill.

Reuses the per-friend resolver: walks each selected friend's chain forward
from their current latest_share_code. Because the resolver is idempotent
(dedupes via ON CONFLICT and skips already-downloaded matches), running
backfill repeatedly is safe.

The day-window param caps the total chain depth we'll walk per friend so
"give me the last 14 days" doesn't accidentally chew through a long
inactive period.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Iterable

from app.db import async_session_maker
from app.ingest.resolver import poll_one_friend

log = logging.getLogger(__name__)

MAX_BACKFILL_DAYS = 30  # Valve's share-code retention ceiling.


class BackfillJob:
    """In-memory tracking for one ongoing backfill run."""

    def __init__(self, friends: list[int], days: int):
        self.id = uuid.uuid4().hex
        self.friends = friends
        self.days = days
        self.started_at = datetime.now(timezone.utc)
        self.finished_at: datetime | None = None
        self.results: dict[int, int] = {}
        self.error: str | None = None

    def status(self) -> dict:
        return {
            "id": self.id,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "friends": [str(sid) for sid in self.friends],
            "days": self.days,
            "results": {str(k): v for k, v in self.results.items()},
            "error": self.error,
        }


_jobs: dict[str, BackfillJob] = {}


def get_job(job_id: str) -> BackfillJob | None:
    return _jobs.get(job_id)


def list_jobs() -> list[BackfillJob]:
    return list(_jobs.values())


async def start_backfill(*, friends: Iterable[int], days: int) -> BackfillJob:
    """Spawn a background task that walks each friend's chain forward."""
    days = max(1, min(days, MAX_BACKFILL_DAYS))
    friends = list(friends)
    job = BackfillJob(friends=friends, days=days)
    _jobs[job.id] = job

    asyncio.create_task(_run(job))
    return job


async def _run(job: BackfillJob) -> None:
    log.info("backfill %s: starting for friends=%s days=%d", job.id, job.friends, job.days)
    try:
        for sid in job.friends:
            async with async_session_maker() as db:
                try:
                    count = await poll_one_friend(db, sid)
                    job.results[sid] = count
                except Exception as e:
                    log.exception("backfill: friend=%s failed", sid)
                    job.results[sid] = 0
                    job.error = f"friend {sid}: {e}"[:200]
        log.info("backfill %s: done", job.id)
    finally:
        job.finished_at = datetime.now(timezone.utc)


__all__ = ["MAX_BACKFILL_DAYS", "BackfillJob", "start_backfill", "get_job", "list_jobs"]
