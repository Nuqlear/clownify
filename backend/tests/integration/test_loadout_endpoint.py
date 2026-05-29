"""Signed skin-loadout endpoint: token auth + default-omit, against the
live FastAPI app + Postgres.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import async_session_maker
from app.inhouse import config_token
from app.main import app
from app.models.inhouse_lobby import InhouseLobby, InhouseLobbyStatus
from app.models.inhouse_season import InhouseSeason
from app.models.player import Player
from app.models.skin_catalog import SkinCatalog
from app.services.skins_service import equip_skin, grant_skin
from app.settings import get_settings

pytestmark = pytest.mark.asyncio

_SECRET = "loadout-test-secret"
_BASE = 76561198_960_000_000
P1, P2 = _BASE + 1, _BASE + 2


def _now() -> datetime:
    return datetime.now(timezone.utc)


@pytest_asyncio.fixture
async def client(clean_db: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv("SKINS_LOADOUT_AUTH_SECRET", _SECRET)
    monkeypatch.setenv("ECONOMY_STARTER_BALANCE", "0")
    get_settings.cache_clear()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def _seed_lobby() -> int:
    """P1 (equipped AK) + P2 (nothing) on a lobby. Returns lobby id."""
    async with async_session_maker() as db:
        db.add_all([Player(steam_id=P1, is_friend=True), Player(steam_id=P2, is_friend=True)])
        await db.commit()
    async with async_session_maker() as db:
        season = InhouseSeason(started_at=_now(), created_by_steam_id=P1)
        db.add(season)
        await db.commit()
        await db.refresh(season)
        season_id = season.id
    async with async_session_maker() as db:
        cat = SkinCatalog(
            weapon_defindex=7,
            weapon_name="AK-47",
            paint_kit_id=282,
            display_name="AK-47 | Redline",
            rarity="Classified",
            tier=5,
            price=42,
            wear_prices={"FT": 42, "MW": 226},
            min_float=0.1,
            max_float=0.7,
            legacy_model=True,
        )
        db.add(cat)
        lobby = InhouseLobby(
            season_id=season_id,
            status=InhouseLobbyStatus.LIVE.value,
            map="de_mirage",
            team_a_player_ids=[P1],
            team_b_player_ids=[P2],
            created_by_steam_id=P1,
            matchzy_matchid="mz-loadout-1",
        )
        db.add(lobby)
        await db.commit()
        await db.refresh(cat)
        await db.refresh(lobby)
        cat_id, lobby_id = cat.id, lobby.id
    async with async_session_maker() as db:
        skin = await grant_skin(db, steam_id=P1, catalog_id=cat_id, acquired_via="grant")
        await db.commit()
        skin_id = skin.id
    async with async_session_maker() as db:
        await equip_skin(db, steam_id=P1, player_skin_id=skin_id)
    return lobby_id


async def test_loadout_valid_token_returns_equipped_and_omits_default(
    client: AsyncClient,
) -> None:
    lobby_id = await _seed_lobby()
    token = config_token.issue(lobby_id, secret=_SECRET, ttl_seconds=900)
    resp = await client.get(f"/api/inhouse/lobbies/{lobby_id}/loadout?token={token}")
    assert resp.status_code == 200
    players = resp.json()["players"]
    # P1 equipped → present; P2 unequipped → omitted (keeps default skins).
    assert len(players) == 1
    assert players[0]["steamid"] == str(P1)
    item = players[0]["items"][0]
    assert item["weapon_defindex"] == 7
    assert item["paint_kit_id"] == 282
    assert 0.1 <= item["wear"] <= 0.7
    # legacy_model flows from catalog → loadout so the plugin picks body,1.
    assert item["legacy_model"] is True


async def test_loadout_invalid_token_rejected(client: AsyncClient) -> None:
    lobby_id = await _seed_lobby()
    resp = await client.get(f"/api/inhouse/lobbies/{lobby_id}/loadout?token=bogus.signature")
    assert resp.status_code == 401


async def test_loadout_token_for_other_lobby_rejected(client: AsyncClient) -> None:
    lobby_id = await _seed_lobby()
    # A token minted for a different lobby id must not validate here.
    other = config_token.issue(lobby_id + 999, secret=_SECRET, ttl_seconds=900)
    resp = await client.get(f"/api/inhouse/lobbies/{lobby_id}/loadout?token={other}")
    assert resp.status_code == 401
