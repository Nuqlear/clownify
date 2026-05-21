"""Resolver behavior: chain walks insert queued matches, wingman is gated."""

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


def _fake_get_match_info(monkeypatch: pytest.MonkeyPatch, *, match_type: str | None = None) -> None:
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
async def test_ingest_one_share_code_queues_match(
    clean_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Steady-state ingest (discovery_only=False) → queued/pending."""
    _fake_get_match_info(monkeypatch, match_type=None)

    async with async_session_maker() as db:
        created = await _ingest_one_share_code(db, share_code=SHARE)
    assert created is True

    async with async_session_maker() as db:
        m = (
            await db.execute(select(Match).where(Match.steam_match_id == MATCH_ID))
        ).scalar_one()
        assert m.download_status == "queued"
        assert m.analysis_status == "pending"
        assert m.share_code == SHARE
        assert m.match_type is None


@pytest.mark.asyncio
async def test_ingest_one_share_code_discovery_only_inserts_skipped(
    clean_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Onboarding chain walk (discovery_only=True) → skipped/skipped.

    Metadata (share_code, match_type) is captured but no download triggers.
    The row is parked until admin promotes it to 'queued' via /parse.
    """
    _fake_get_match_info(monkeypatch, match_type=None)

    async with async_session_maker() as db:
        created = await _ingest_one_share_code(
            db, share_code=SHARE, discovery_only=True
        )
    assert created is True

    async with async_session_maker() as db:
        m = (
            await db.execute(select(Match).where(Match.steam_match_id == MATCH_ID))
        ).scalar_one()
        assert m.download_status == "skipped"
        assert m.analysis_status == "skipped"
        assert m.share_code == SHARE


@pytest.mark.asyncio
async def test_ingest_wingman_skipped_at_gate(
    clean_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With ingest_premier_only=True, wingman matches drop at the gc-bridge gate."""
    _fake_get_match_info(monkeypatch, match_type="wingman")
    from app.settings import get_settings

    monkeypatch.setattr(get_settings(), "ingest_premier_only", True, raising=False)

    async with async_session_maker() as db:
        created = await _ingest_one_share_code(db, share_code=SHARE)
    assert created is False

    async with async_session_maker() as db:
        m = (
            await db.execute(select(Match).where(Match.steam_match_id == MATCH_ID))
        ).scalar_one_or_none()
        assert m is None


@pytest.mark.asyncio
async def test_ingest_wingman_inserted_when_filter_off(
    clean_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With ingest_premier_only=False, wingman matches do get queued."""
    _fake_get_match_info(monkeypatch, match_type="wingman")
    from app.settings import get_settings

    monkeypatch.setattr(get_settings(), "ingest_premier_only", False, raising=False)

    async with async_session_maker() as db:
        created = await _ingest_one_share_code(db, share_code=SHARE)
    assert created is True

    async with async_session_maker() as db:
        m = (
            await db.execute(select(Match).where(Match.steam_match_id == MATCH_ID))
        ).scalar_one()
        assert m.match_type == "wingman"
        assert m.download_status == "queued"
