"""Lifetime skin-inventory records (``total_skins`` / ``total_skins_value``).

Skins are inventory state, not match-derived, so these records:

* rank friends by count of *active* (un-consumed) owned skins and by the
  summed cents snapshot of those skins;
* exclude non-friends and consumed skins;
* appear only in the unfiltered global view (any date/map/season/match-type
  narrowing drops them, since inventory has no such dimension).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.db import async_session_maker
from app.models.player import Player
from app.models.player_skin import PlayerSkin
from app.models.skin_catalog import SkinCatalog
from app.services.records import get_records

pytestmark = pytest.mark.asyncio

_BASE = 76561198_600_000_000
P1, P2, P3 = _BASE + 1, _BASE + 2, _BASE + 3
NON_FRIEND = _BASE + 9


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _seed() -> int:
    """Seed players + a catalog row + owned skins.

    * P1 (friend): 3 active skins → 50000 + 30000 + 20000 = 100000 cents.
    * P2 (friend): 1 active (40000) + 1 consumed (99999999, must be ignored).
    * P3 (friend): no skins → never ranks.
    * NON_FRIEND: 1 active skin → must be excluded entirely.

    Returns the catalog id every owned skin references.
    """
    async with async_session_maker() as db:
        db.add_all(
            [
                Player(steam_id=P1, is_friend=True),
                Player(steam_id=P2, is_friend=True),
                Player(steam_id=P3, is_friend=True),
                Player(steam_id=NON_FRIEND, is_friend=False),
            ]
        )
        cat = SkinCatalog(
            weapon_defindex=7,
            weapon_name="weapon_ak47",
            paint_kit_id=44,
            display_name="AK-47 | Test",
            rarity="covert",
            tier=6,
            price=1000,
            wear_prices={},
        )
        db.add(cat)
        await db.commit()
        await db.refresh(cat)
        catalog_id = cat.id

    def _skin(owner: int, price: int, consumed: bool = False) -> PlayerSkin:
        return PlayerSkin(
            player_steam_id=owner,
            catalog_id=catalog_id,
            wear=0.1,
            seed=1,
            price=price,
            acquired_via="case",
            consumed_at=_now() if consumed else None,
        )

    async with async_session_maker() as db:
        db.add_all(
            [
                _skin(P1, 50000),
                _skin(P1, 30000),
                _skin(P1, 20000),
                _skin(P2, 40000),
                _skin(P2, 99999999, consumed=True),
                _skin(NON_FRIEND, 99999999),
            ]
        )
        await db.commit()

    return catalog_id


def _section(resp, key):
    return next((s for s in resp.sections if s.key == key), None)


def _record(section, key):
    return next((r for r in section.records if r.key == key), None)


async def test_lifetime_skin_totals(clean_db) -> None:
    await _seed()
    async with async_session_maker() as db:
        resp = await get_records(
            db,
            since=None,
            until=None,
            map_filter=None,
            match_type=None,
            season_id=None,
            friend_ids=None,
        )

    lifetime = _section(resp, "lifetime_totals")
    assert lifetime is not None

    count = _record(lifetime, "total_skins")
    assert count is not None
    # P1 owns 3, P2 owns 1 active (the consumed one ignored). NON_FRIEND + P3
    # never appear (not a friend / no skins).
    assert [(h.steam_id, h.value) for h in count.holders] == [(str(P1), 3.0), (str(P2), 1.0)]
    assert count.holders[0].value_display == "3 skins"

    value = _record(lifetime, "total_skins_value")
    assert value is not None
    assert value.unit == "coins"
    # Cents summed then rendered as dollars; consumed skin excluded from P2.
    assert [(h.steam_id, h.value) for h in value.holders] == [(str(P1), 1000.0), (str(P2), 400.0)]
    assert value.holders[0].value_display == "1,000.00"


async def test_skin_totals_all_time_under_filters(clean_db) -> None:
    await _seed()
    async with async_session_maker() as db:
        resp = await get_records(
            db,
            since=datetime(2020, 1, 1, tzinfo=timezone.utc),
            until=None,
            map_filter=["de_mirage"],
            match_type="inhouse",
            season_id=999,
            friend_ids=None,
        )
    lifetime = _section(resp, "lifetime_totals")
    assert lifetime is not None
    # Inventory has no date/map/season/match-type dimension, so the skins
    # records stay all-time regardless of how the rest of the page is filtered.
    count = _record(lifetime, "total_skins")
    assert count is not None
    assert [(h.steam_id, h.value) for h in count.holders] == [(str(P1), 3.0), (str(P2), 1.0)]
    assert _record(lifetime, "total_skins_value") is not None


async def test_skin_totals_friend_filtered(clean_db) -> None:
    await _seed()
    async with async_session_maker() as db:
        resp = await get_records(
            db,
            since=None,
            until=None,
            map_filter=None,
            match_type=None,
            season_id=None,
            friend_ids=[P2],
        )
    lifetime = _section(resp, "lifetime_totals")
    assert lifetime is not None
    count = _record(lifetime, "total_skins")
    assert count is not None
    # The friend filter narrows *who* ranks — only P2 remains.
    assert [h.steam_id for h in count.holders] == [str(P2)]
