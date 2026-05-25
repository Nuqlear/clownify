"""Admin player management: grant/revoke admin + admin⊆friend + last-admin guard.

PATCH /api/admin/players/{steam_id} now toggles the DB-backed admin role in
addition to alias + friend. The endpoint keeps admin a strict subset of friend
and refuses to demote the only remaining admin.
"""

from __future__ import annotations

from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.auth.dependencies import require_admin
from app.db import async_session_maker
from app.main import app
from app.models.player import Player
from tests.integration.conftest import TEST_MATCH_ID_BASE

# The acting admin for these requests — short-circuited via dependency override,
# so it doesn't need a DB row and doesn't count toward the last-admin guard.
ACTING_ADMIN_ID = TEST_MATCH_ID_BASE + 1


@pytest_asyncio.fixture
async def client_with_admin(clean_db) -> AsyncIterator[AsyncClient]:
    """Yield an HTTP client where the admin dependency is short-circuited."""
    admin = Player(steam_id=ACTING_ADMIN_ID, is_friend=True, is_admin=True)
    app.dependency_overrides[require_admin] = lambda: admin
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        app.dependency_overrides.pop(require_admin, None)


async def _add_player(steam_id: int, *, is_friend: bool = False, is_admin: bool = False) -> None:
    async with async_session_maker() as db:
        db.add(Player(steam_id=steam_id, is_friend=is_friend, is_admin=is_admin))
        await db.commit()


async def _get_player(steam_id: int) -> Player | None:
    async with async_session_maker() as db:
        return await db.get(Player, steam_id)


@pytest.mark.asyncio
async def test_grant_admin_promotes_to_friend(client_with_admin: AsyncClient) -> None:
    sid = TEST_MATCH_ID_BASE + 1001
    await _add_player(sid, is_friend=False, is_admin=False)

    resp = await client_with_admin.patch(f"/api/admin/players/{sid}", json={"is_admin": True})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_admin"] is True
    assert body["is_friend"] is True  # admin implies friend

    row = await _get_player(sid)
    assert row is not None and row.is_admin is True and row.is_friend is True


@pytest.mark.asyncio
async def test_revoke_admin_with_another_admin(client_with_admin: AsyncClient) -> None:
    sid_a = TEST_MATCH_ID_BASE + 1010
    sid_b = TEST_MATCH_ID_BASE + 1011
    await _add_player(sid_a, is_friend=True, is_admin=True)
    await _add_player(sid_b, is_friend=True, is_admin=True)

    resp = await client_with_admin.patch(f"/api/admin/players/{sid_a}", json={"is_admin": False})
    assert resp.status_code == 200
    assert resp.json()["is_admin"] is False

    row = await _get_player(sid_a)
    assert row is not None and row.is_admin is False
    assert row.is_friend is True  # still a friend, just not admin


@pytest.mark.asyncio
async def test_last_admin_cannot_be_demoted(client_with_admin: AsyncClient) -> None:
    sid = TEST_MATCH_ID_BASE + 1020
    await _add_player(sid, is_friend=True, is_admin=True)

    resp = await client_with_admin.patch(f"/api/admin/players/{sid}", json={"is_admin": False})
    assert resp.status_code == 409
    assert "last admin" in resp.json()["detail"]

    row = await _get_player(sid)
    assert row is not None and row.is_admin is True  # unchanged


@pytest.mark.asyncio
async def test_unfriending_an_admin_strips_admin(client_with_admin: AsyncClient) -> None:
    # Two admins so the guard passes; un-friend one and it loses admin too.
    sid_a = TEST_MATCH_ID_BASE + 1030
    sid_b = TEST_MATCH_ID_BASE + 1031
    await _add_player(sid_a, is_friend=True, is_admin=True)
    await _add_player(sid_b, is_friend=True, is_admin=True)

    resp = await client_with_admin.patch(f"/api/admin/players/{sid_a}", json={"is_friend": False})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_friend"] is False
    assert body["is_admin"] is False  # losing friend strips admin

    row = await _get_player(sid_a)
    assert row is not None and row.is_friend is False and row.is_admin is False


@pytest.mark.asyncio
async def test_last_admin_guard_blocks_unfriend_too(client_with_admin: AsyncClient) -> None:
    # Un-friending strips admin, so the only admin can't be un-friended either.
    sid = TEST_MATCH_ID_BASE + 1040
    await _add_player(sid, is_friend=True, is_admin=True)

    resp = await client_with_admin.patch(f"/api/admin/players/{sid}", json={"is_friend": False})
    assert resp.status_code == 409
    assert "last admin" in resp.json()["detail"]

    row = await _get_player(sid)
    assert row is not None and row.is_admin is True and row.is_friend is True
