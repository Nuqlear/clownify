"""HTTP-level tests for the veto / vote endpoints + create-request validation."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.auth.dependencies import get_current_steam_id, require_admin
from app.db import async_session_maker
from app.main import app
from app.models.inhouse_season import InhouseSeason
from app.models.player import Player
from app.services import inhouse_service
from tests.integration.conftest import TEST_MATCH_ID_BASE

pytestmark = pytest.mark.asyncio

POOL = ["de_mirage", "de_inferno", "de_nuke"]
ACTING_ADMIN_ID = TEST_MATCH_ID_BASE + 1


@pytest_asyncio.fixture
async def client(clean_db: None) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def _seed() -> list[int]:
    base = 76561198_000_000_000
    pids = [base + i for i in range(10)]
    async with async_session_maker() as db:
        for i, sid in enumerate(pids):
            db.add(Player(steam_id=sid, display_name=f"P{i}", is_friend=True))
        await db.commit()
    async with async_session_maker() as db:
        db.add(InhouseSeason(started_at=datetime.now(timezone.utc), created_by_steam_id=pids[0]))
        await db.commit()
    return pids


async def _make_veto_lobby() -> tuple[int, list[int], list[int]]:
    pids = await _seed()
    async with async_session_maker() as db:
        lobby = await inhouse_service.create_lobby(
            db,
            player_ids=pids,
            map_name=None,
            selection_mode="veto",
            created_by_steam_id=pids[0],
            map_pool=POOL,
            default_rating=1000,
        )
        first = lobby.veto_first_ban_team
        team_a = list(lobby.team_a_player_ids)
        team_b = list(lobby.team_b_player_ids)
        lid = lobby.id
    current = team_a if first == "team_a" else team_b
    other = team_b if first == "team_a" else team_a
    return lid, current, other


async def test_vote_records_for_eligible_player(client: AsyncClient) -> None:
    lid, current, _other = await _make_veto_lobby()
    app.dependency_overrides[get_current_steam_id] = lambda: current[0]
    try:
        r = await client.post(f"/api/inhouse/lobbies/{lid}/vote", json={"map": "de_mirage"})
    finally:
        app.dependency_overrides.pop(get_current_steam_id, None)
    assert r.status_code == 200
    sel = r.json()["selection"]
    assert sel["mode"] == "veto"
    tally = {t["map"]: t["count"] for t in sel["votes"]}
    assert tally.get("de_mirage") == 1


async def test_vote_rejected_for_wrong_team(client: AsyncClient) -> None:
    lid, _current, other = await _make_veto_lobby()
    app.dependency_overrides[get_current_steam_id] = lambda: other[0]
    try:
        r = await client.post(f"/api/inhouse/lobbies/{lid}/vote", json={"map": "de_mirage"})
    finally:
        app.dependency_overrides.pop(get_current_steam_id, None)
    assert r.status_code == 403


async def test_vote_requires_sign_in(client: AsyncClient) -> None:
    lid, _current, _other = await _make_veto_lobby()
    r = await client.post(f"/api/inhouse/lobbies/{lid}/vote", json={"map": "de_mirage"})
    assert r.status_code == 401


async def test_admin_force_map(client: AsyncClient) -> None:
    lid, _current, _other = await _make_veto_lobby()
    admin = Player(steam_id=ACTING_ADMIN_ID, is_friend=True, is_admin=True)
    app.dependency_overrides[require_admin] = lambda: admin
    try:
        r = await client.post(
            f"/api/admin/inhouse/lobbies/{lid}/selection/force-map", json={"map": "de_nuke"}
        )
    finally:
        app.dependency_overrides.pop(require_admin, None)
    assert r.status_code == 200
    body = r.json()
    assert body["map"] == "de_nuke"
    assert body["selection"]["status"] == "complete"


async def test_admin_force_resolve(client: AsyncClient) -> None:
    lid, current, _other = await _make_veto_lobby()
    # one vote, then admin force-ends the step
    app.dependency_overrides[get_current_steam_id] = lambda: current[0]
    try:
        await client.post(f"/api/inhouse/lobbies/{lid}/vote", json={"map": "de_mirage"})
    finally:
        app.dependency_overrides.pop(get_current_steam_id, None)
    admin = Player(steam_id=ACTING_ADMIN_ID, is_friend=True, is_admin=True)
    app.dependency_overrides[require_admin] = lambda: admin
    try:
        r = await client.post(f"/api/admin/inhouse/lobbies/{lid}/selection/resolve")
    finally:
        app.dependency_overrides.pop(require_admin, None)
    assert r.status_code == 200
    banned = [b["map"] for b in r.json()["selection"]["banned_maps"]]
    assert banned == ["de_mirage"]


async def test_create_validator_rejects_direct_without_map(client: AsyncClient) -> None:
    admin = Player(steam_id=ACTING_ADMIN_ID, is_friend=True, is_admin=True)
    app.dependency_overrides[require_admin] = lambda: admin
    try:
        r = await client.post(
            "/api/admin/inhouse/lobbies",
            json={
                "player_steam_ids": [str(76561198_000_000_000 + i) for i in range(10)],
                "selection_mode": "direct",
            },
        )
    finally:
        app.dependency_overrides.pop(require_admin, None)
    assert r.status_code == 422
