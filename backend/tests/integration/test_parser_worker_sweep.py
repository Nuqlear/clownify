"""Regression tests for parser-worker's zombie sweep.

The sweep has to distinguish "this download is mid-flight" from "this row
is stuck because the worker died." It uses ``download_started_at`` /
``analysis_started_at`` (set at claim time) as the liveness marker, not
the completion timestamps. An earlier version of the sweep used
``downloaded_at`` for the download leg, which is only populated when the
download finishes — so every active download looked stale and got
reset, leading to double-claims and ``rounds_pkey`` constraint violations
when two parser-worker replicas tried to persist the same match.

These tests pin that behavior in place so we don't regress.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.db import async_session_maker
from app.models.match import Match
from app.workers.parser_worker import (
    STALE_DOWNLOADING_THRESHOLD_MINUTES,
    STALE_RUNNING_THRESHOLD_MINUTES,
    sweep_stale_running,
)
from tests.integration.conftest import TEST_MATCH_ID_BASE


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _insert(
    match_id: int,
    *,
    download_status: str,
    analysis_status: str,
    download_started_at: datetime | None = None,
    analysis_started_at: datetime | None = None,
) -> None:
    async with async_session_maker() as db:
        db.add(
            Match(
                steam_match_id=match_id,
                share_code="CSGO-sweep-test",
                map="unknown",
                played_at=_now(),
                download_status=download_status,
                analysis_status=analysis_status,
                download_started_at=download_started_at,
                analysis_started_at=analysis_started_at,
            )
        )
        await db.commit()


async def _get(match_id: int) -> Match:
    async with async_session_maker() as db:
        return (
            await db.execute(select(Match).where(Match.steam_match_id == match_id))
        ).scalar_one()


@pytest.mark.asyncio
async def test_sweep_does_not_touch_fresh_in_flight_download(clean_db) -> None:
    """An actively-running download (just claimed) must survive the sweep."""
    mid = TEST_MATCH_ID_BASE + 9001
    await _insert(
        mid,
        download_status="downloading",
        analysis_status="pending",
        download_started_at=_now(),  # claimed a moment ago
    )
    async with async_session_maker() as db:
        reset = await sweep_stale_running(db)
    assert reset == 0
    row = await _get(mid)
    assert row.download_status == "downloading"
    assert row.download_started_at is not None


@pytest.mark.asyncio
async def test_sweep_resets_stale_download(clean_db) -> None:
    """A download whose ``download_started_at`` is past the threshold IS stale."""
    mid = TEST_MATCH_ID_BASE + 9002
    stale = _now() - timedelta(minutes=STALE_DOWNLOADING_THRESHOLD_MINUTES + 1)
    await _insert(
        mid,
        download_status="downloading",
        analysis_status="pending",
        download_started_at=stale,
    )
    async with async_session_maker() as db:
        reset = await sweep_stale_running(db)
    assert reset == 1
    row = await _get(mid)
    assert row.download_status == "queued"
    assert row.download_started_at is None


@pytest.mark.asyncio
async def test_sweep_resets_download_with_null_started_at(clean_db) -> None:
    """A 'downloading' row with NULL started_at is also a zombie (claim never
    recorded a timestamp — likely from a worker that crashed between flipping
    status and committing the timestamp). Sweep should still recover it."""
    mid = TEST_MATCH_ID_BASE + 9003
    await _insert(
        mid,
        download_status="downloading",
        analysis_status="pending",
        download_started_at=None,
    )
    async with async_session_maker() as db:
        reset = await sweep_stale_running(db)
    assert reset == 1
    row = await _get(mid)
    assert row.download_status == "queued"


@pytest.mark.asyncio
async def test_sweep_does_not_touch_fresh_running_parse(clean_db) -> None:
    """Parallel guarantee for the parse side."""
    mid = TEST_MATCH_ID_BASE + 9004
    await _insert(
        mid,
        download_status="complete",
        analysis_status="running",
        analysis_started_at=_now(),
    )
    async with async_session_maker() as db:
        reset = await sweep_stale_running(db)
    assert reset == 0
    row = await _get(mid)
    assert row.analysis_status == "running"


@pytest.mark.asyncio
async def test_sweep_resets_stale_running_parse(clean_db) -> None:
    """And the parse side resets when truly stale."""
    mid = TEST_MATCH_ID_BASE + 9005
    stale = _now() - timedelta(minutes=STALE_RUNNING_THRESHOLD_MINUTES + 1)
    await _insert(
        mid,
        download_status="complete",
        analysis_status="running",
        analysis_started_at=stale,
    )
    async with async_session_maker() as db:
        reset = await sweep_stale_running(db)
    assert reset == 1
    row = await _get(mid)
    assert row.analysis_status == "pending"
    assert row.analysis_started_at is None
