"""Admin matches endpoints: GET / POST parse / DELETE."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.auth.dependencies import require_admin
from app.db import async_session_maker
from app.main import app
from app.models.match import Match
from app.models.player import Player
from tests.integration.conftest import TEST_MATCH_ID_BASE

ADMIN_STEAM_ID = TEST_MATCH_ID_BASE + 1  # unique throwaway id


@pytest_asyncio.fixture
async def client_with_admin(clean_db) -> AsyncIterator[AsyncClient]:
    """Yield an HTTP client where the admin dependency is short-circuited."""
    admin = Player(steam_id=ADMIN_STEAM_ID, is_friend=True)
    app.dependency_overrides[require_admin] = lambda: admin
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        app.dependency_overrides.pop(require_admin, None)


async def _insert_match(
    match_id: int,
    *,
    download_status: str = "skipped",
    analysis_status: str = "skipped",
    share_code: str | None = "CSGO-aaaaa-bbbbb-ccccc-ddddd-eeeee",
    match_type: str | None = "premier",
    map_: str = "unknown",
) -> None:
    async with async_session_maker() as db:
        db.add(
            Match(
                steam_match_id=match_id,
                share_code=share_code,
                match_type=match_type,
                map=map_,
                played_at=datetime.now(timezone.utc),
                download_status=download_status,
                analysis_status=analysis_status,
            )
        )
        await db.commit()


@pytest.mark.asyncio
async def test_list_matches_returns_seeded_row(client_with_admin: AsyncClient) -> None:
    mid = TEST_MATCH_ID_BASE + 200
    await _insert_match(mid)
    resp = await client_with_admin.get("/api/admin/matches")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    rows = body["items"]
    assert any(r["match_id"] == str(mid) for r in rows)
    row = next(r for r in rows if r["match_id"] == str(mid))
    assert row["download_status"] == "skipped"
    assert row["analysis_status"] == "skipped"
    assert row["share_code"] == "CSGO-aaaaa-bbbbb-ccccc-ddddd-eeeee"
    assert row["match_type"] == "premier"


@pytest.mark.asyncio
async def test_list_matches_status_filter(client_with_admin: AsyncClient) -> None:
    mid_skipped = TEST_MATCH_ID_BASE + 210
    mid_complete = TEST_MATCH_ID_BASE + 211
    await _insert_match(mid_skipped, download_status="skipped", analysis_status="skipped")
    await _insert_match(
        mid_complete,
        download_status="complete",
        analysis_status="complete",
    )
    resp = await client_with_admin.get("/api/admin/matches?download_status=complete")
    assert resp.status_code == 200
    body = resp.json()
    ids = {r["match_id"] for r in body["items"]}
    assert str(mid_complete) in ids
    assert str(mid_skipped) not in ids


@pytest.mark.asyncio
async def test_list_matches_pagination(client_with_admin: AsyncClient) -> None:
    for i in range(5):
        await _insert_match(TEST_MATCH_ID_BASE + 300 + i)
    resp = await client_with_admin.get("/api/admin/matches?limit=2&offset=0")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 5
    assert body["limit"] == 2
    assert body["offset"] == 0
    assert len(body["items"]) == 2


@pytest.mark.asyncio
async def test_parse_skipped_match_requests_download(client_with_admin: AsyncClient) -> None:
    mid = TEST_MATCH_ID_BASE + 220
    await _insert_match(mid, download_status="skipped", analysis_status="skipped")
    resp = await client_with_admin.post(f"/api/admin/matches/{mid}/parse")
    assert resp.status_code == 202
    assert resp.json()["status"] == "queued_for_download_then_parse"
    async with async_session_maker() as db:
        m = await db.get(Match, mid)
        assert m is not None
        assert m.download_status == "requested"
        assert m.analysis_status == "pending"


@pytest.mark.asyncio
async def test_parse_complete_match_only_queues_reparse(client_with_admin: AsyncClient) -> None:
    mid = TEST_MATCH_ID_BASE + 230
    await _insert_match(mid, download_status="complete", analysis_status="complete")
    resp = await client_with_admin.post(f"/api/admin/matches/{mid}/parse")
    assert resp.status_code == 202
    assert resp.json()["status"] == "queued_for_parse"
    async with async_session_maker() as db:
        m = await db.get(Match, mid)
        assert m is not None
        assert m.download_status == "complete"  # unchanged
        assert m.analysis_status == "pending"


@pytest.mark.asyncio
async def test_parse_rejects_skipped_with_no_share_code(client_with_admin: AsyncClient) -> None:
    mid = TEST_MATCH_ID_BASE + 240
    await _insert_match(mid, download_status="skipped", analysis_status="skipped", share_code=None)
    resp = await client_with_admin.post(f"/api/admin/matches/{mid}/parse")
    assert resp.status_code == 400
    assert "share_code" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_delete_match_cascades(client_with_admin: AsyncClient) -> None:
    mid = TEST_MATCH_ID_BASE + 250
    await _insert_match(mid)
    resp = await client_with_admin.delete(f"/api/admin/matches/{mid}")
    assert resp.status_code == 200
    async with async_session_maker() as db:
        m = await db.get(Match, mid)
        assert m is None


@pytest.mark.asyncio
async def test_delete_match_404(client_with_admin: AsyncClient) -> None:
    resp = await client_with_admin.delete(f"/api/admin/matches/{TEST_MATCH_ID_BASE + 999}")
    assert resp.status_code == 404
