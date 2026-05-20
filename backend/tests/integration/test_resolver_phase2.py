"""Resolver behavior: skipped (onboarding) vs pending (steady-state)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.db import async_session_maker
from app.ingest import gc_bridge
from app.ingest.resolver import _ingest_one_share_code
from app.models.match import Match
from tests.integration.conftest import TEST_MATCH_ID_BASE

SHARE = "CSGO-aaaaa-bbbbb-ccccc-ddddd-eeeee"
MATCH_ID = TEST_MATCH_ID_BASE + 500


def _fake_get_match_info(monkeypatch: pytest.MonkeyPatch, *, match_type: str = "premier") -> None:
    """Mock gc_bridge.get_match_info to skip the network round-trip."""

    async def _fake(share_code: str, http_client=None) -> gc_bridge.MatchInfo:
        return gc_bridge.MatchInfo(
            match_id=MATCH_ID,
            share_code=share_code,
            demo_url="https://cdn.example.com/x.dem.bz2",
            played_at_unix=1716120000,
            map="de_mirage",
            match_type=match_type,
        )

    monkeypatch.setattr(gc_bridge, "get_match_info", _fake)


@pytest.mark.asyncio
async def test_ingest_one_share_code_skipped_does_not_download(
    clean_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    """initial_download_status='skipped' inserts a row, no download attempted."""
    _fake_get_match_info(monkeypatch)

    # If anything calls download_demo, fail loudly.
    async def _explode(**_kwargs) -> None:
        raise AssertionError("download_demo must not be called for skipped ingest")

    from app.ingest import resolver

    monkeypatch.setattr(resolver, "download_demo", _explode)

    async with async_session_maker() as db:
        created = await _ingest_one_share_code(
            db,
            share_code=SHARE,
            initial_download_status="skipped",
        )
    assert created is True

    async with async_session_maker() as db:
        m = (await db.execute(select(Match).where(Match.steam_match_id == MATCH_ID))).scalar_one()
        assert m.download_status == "skipped"
        assert m.analysis_status == "skipped"
        assert m.share_code == SHARE
        assert m.match_type == "premier"


@pytest.mark.asyncio
async def test_ingest_one_share_code_pending_runs_download(
    clean_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    """initial_download_status='pending' triggers the download path."""
    _fake_get_match_info(monkeypatch)

    calls: list[int] = []

    async def _record(**kwargs) -> None:
        calls.append(int(kwargs["steam_match_id"]))

    from app.ingest import resolver

    monkeypatch.setattr(resolver, "download_demo", _record)

    async with async_session_maker() as db:
        created = await _ingest_one_share_code(
            db,
            share_code=SHARE,
            initial_download_status="pending",
        )
    assert created is True
    assert calls == [MATCH_ID]

    async with async_session_maker() as db:
        m = (await db.execute(select(Match).where(Match.steam_match_id == MATCH_ID))).scalar_one()
        assert m.download_status == "complete"
        assert m.analysis_status == "pending"


@pytest.mark.asyncio
async def test_ingest_non_premier_skipped_when_filter_on(
    clean_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With ingest_premier_only=True, non-premier matches are skipped silently."""
    _fake_get_match_info(monkeypatch, match_type="competitive")
    # Ensure the setting is True (default), then verify the resolver bails
    # out before any insert.
    from app.settings import get_settings

    monkeypatch.setattr(get_settings(), "ingest_premier_only", True, raising=False)

    async with async_session_maker() as db:
        created = await _ingest_one_share_code(
            db, share_code=SHARE, initial_download_status="skipped"
        )
    assert created is False

    async with async_session_maker() as db:
        m = (
            await db.execute(select(Match).where(Match.steam_match_id == MATCH_ID))
        ).scalar_one_or_none()
        assert m is None
