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
from app.models.inhouse_lobby import InhouseLobby, InhouseLobbyStatus
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
from app.models.player import Player
from app.models.player_inhouse_rating import PlayerInhouseRating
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
    download_status: str = "queued",
    analysis_status: str = "pending",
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
    assert row["download_status"] == "queued"
    assert row["analysis_status"] == "pending"
    assert row["share_code"] == "CSGO-aaaaa-bbbbb-ccccc-ddddd-eeeee"
    assert row["match_type"] == "premier"


@pytest.mark.asyncio
async def test_list_matches_status_filter(client_with_admin: AsyncClient) -> None:
    mid_queued = TEST_MATCH_ID_BASE + 210
    mid_complete = TEST_MATCH_ID_BASE + 211
    await _insert_match(mid_queued, download_status="queued", analysis_status="pending")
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
    assert str(mid_queued) not in ids


@pytest.mark.asyncio
async def test_list_matches_shows_every_row_with_no_filter(
    client_with_admin: AsyncClient,
) -> None:
    """The admin endpoint applies no implicit filters — cancelled and queued
    rows alike show up in the default list, and filter chips let the admin
    narrow on demand."""
    mid_cancelled = TEST_MATCH_ID_BASE + 215
    mid_normal = TEST_MATCH_ID_BASE + 216
    await _insert_match(
        mid_cancelled,
        download_status="cancelled",
        analysis_status="cancelled",
        match_type="competitive",
    )
    await _insert_match(mid_normal, download_status="queued", analysis_status="pending")

    resp = await client_with_admin.get("/api/admin/matches")
    assert resp.status_code == 200
    ids = {r["match_id"] for r in resp.json()["items"]}
    assert {str(mid_normal), str(mid_cancelled)}.issubset(ids)

    # Explicit filter narrows.
    resp = await client_with_admin.get("/api/admin/matches?download_status=cancelled")
    ids = {r["match_id"] for r in resp.json()["items"]}
    assert str(mid_cancelled) in ids
    assert str(mid_normal) not in ids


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
async def test_parse_cancelled_match_requeues_download(client_with_admin: AsyncClient) -> None:
    mid = TEST_MATCH_ID_BASE + 220
    await _insert_match(mid, download_status="cancelled", analysis_status="cancelled")
    resp = await client_with_admin.post(f"/api/admin/matches/{mid}/parse")
    assert resp.status_code == 202
    assert resp.json()["status"] == "queued_for_download_then_parse"
    async with async_session_maker() as db:
        m = await db.get(Match, mid)
        assert m is not None
        assert m.download_status == "queued"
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
async def test_parse_rejects_cancelled_with_no_share_code(client_with_admin: AsyncClient) -> None:
    mid = TEST_MATCH_ID_BASE + 240
    await _insert_match(
        mid, download_status="cancelled", analysis_status="cancelled", share_code=None
    )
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


# --- inhouse match delete: removes the lobby + reverts ratings ----------------

_IH_BASE = 76561198_700_000_000
_IH_MATCH = TEST_MATCH_ID_BASE + 300
_IH_LATER_MATCH = TEST_MATCH_ID_BASE + 301


async def _seed_inhouse_match() -> tuple[int, int, int, int]:
    """Seed an inhouse match + a complete linked lobby + rating history
    (+12 / -12) + the resulting player ratings.

    Returns (lobby_id, season_id, p_a, p_b). season_id is threaded back
    rather than assumed — ``clean_db`` truncates with DELETE (no sequence
    reset), so ids carry across tests.
    """
    p_a, p_b = _IH_BASE + 1, _IH_BASE + 2
    async with async_session_maker() as db:
        db.add_all([Player(steam_id=p_a, is_friend=True), Player(steam_id=p_b, is_friend=True)])
        await db.commit()
    async with async_session_maker() as db:
        season = InhouseSeason(started_at=datetime.now(timezone.utc), created_by_steam_id=p_a)
        db.add(season)
        await db.commit()
        await db.refresh(season)
        season_id = season.id
    await _insert_match(
        _IH_MATCH, match_type="inhouse", download_status="complete", analysis_status="complete"
    )
    async with async_session_maker() as db:
        lobby = InhouseLobby(
            season_id=season_id,
            status=InhouseLobbyStatus.COMPLETE.value,
            map="de_mirage",
            team_a_player_ids=[p_a],
            team_b_player_ids=[p_b],
            created_by_steam_id=p_a,
            match_id=_IH_MATCH,
            matchzy_matchid="mz-admin-del",
            server_password="pw",
        )
        db.add(lobby)
        await db.commit()
        await db.refresh(lobby)
        lobby_id = lobby.id
    now = datetime.now(timezone.utc)
    async with async_session_maker() as db:
        db.add_all(
            [
                InhouseRatingHistory(
                    season_id=season_id,
                    player_steam_id=p_a,
                    match_id=_IH_MATCH,
                    rating_before=1000,
                    rating_after=1012,
                    delta=12,
                    created_at=now,
                ),
                InhouseRatingHistory(
                    season_id=season_id,
                    player_steam_id=p_b,
                    match_id=_IH_MATCH,
                    rating_before=1000,
                    rating_after=988,
                    delta=-12,
                    created_at=now,
                ),
                PlayerInhouseRating(
                    season_id=season_id, player_steam_id=p_a, rating=1012, games_played=1
                ),
                PlayerInhouseRating(
                    season_id=season_id, player_steam_id=p_b, rating=988, games_played=1
                ),
            ]
        )
        await db.commit()
    return lobby_id, season_id, p_a, p_b


@pytest.mark.asyncio
async def test_delete_inhouse_match_removes_lobby_and_reverts(
    client_with_admin: AsyncClient,
) -> None:
    lobby_id, season_id, p_a, p_b = await _seed_inhouse_match()
    resp = await client_with_admin.delete(f"/api/admin/matches/{_IH_MATCH}")
    assert resp.status_code == 200
    assert resp.json()["reverted_player_ratings"] == 2
    async with async_session_maker() as db:
        assert await db.get(Match, _IH_MATCH) is None
        # The linked lobby is torn down with the match.
        assert await db.get(InhouseLobby, lobby_id) is None
        ra = await db.get(PlayerInhouseRating, (season_id, p_a))
        rb = await db.get(PlayerInhouseRating, (season_id, p_b))
        assert ra is not None and ra.rating == 1000 and ra.games_played == 0
        assert rb is not None and rb.rating == 1000 and rb.games_played == 0


@pytest.mark.asyncio
async def test_delete_inhouse_match_blocked_by_later_event(
    client_with_admin: AsyncClient,
) -> None:
    lobby_id, season_id, p_a, _ = await _seed_inhouse_match()
    await _insert_match(
        _IH_LATER_MATCH,
        match_type="inhouse",
        share_code=None,
        download_status="complete",
        analysis_status="complete",
    )
    async with async_session_maker() as db:
        db.add(
            InhouseRatingHistory(
                season_id=season_id,
                player_steam_id=p_a,
                match_id=_IH_LATER_MATCH,
                rating_before=1012,
                rating_after=1020,
                delta=8,
                created_at=datetime.now(timezone.utc),
            )
        )
        await db.commit()
    resp = await client_with_admin.delete(f"/api/admin/matches/{_IH_MATCH}")
    assert resp.status_code == 409
    # Nothing torn down.
    async with async_session_maker() as db:
        assert await db.get(Match, _IH_MATCH) is not None
        assert await db.get(InhouseLobby, lobby_id) is not None
