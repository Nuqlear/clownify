"""Synergy read-API integration tests against the real Postgres.

Seeds a pair (A + B) that plays four matches together — enough to clear the
win-rate floor — plus a handful of pair-interaction events in one match: a
team flash, friendly-fire damage, a team kill, and a kill assist. Then drives
``/api/synergy`` over the in-process ASGI transport and asserts each pair
record resolves to the right (directional) duo with the right value.

Shares the `clean_db` truncate fixture from conftest.py.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import async_session_maker
from app.main import app
from app.models.event import Damage, Flash, Kill
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from tests.integration.conftest import TEST_MATCH_ID_BASE

FRIEND_A = 76561190000000001
FRIEND_B = 76561190000000002
FRIEND_C = 76561190000000003
OPPONENT = 76561190000000099

# A + B play four matches together: three wins (13-9) and one loss (9-13).
WIN_SCORES = (13, 9)
LOSS_SCORES = (9, 13)


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def seeded(clean_db) -> AsyncIterator[None]:
    now = datetime.now(timezone.utc)
    async with async_session_maker() as db:
        db.add_all(
            [
                Player(steam_id=FRIEND_A, display_name="Adam", alias="adam", is_friend=True),
                Player(steam_id=FRIEND_B, display_name="Bobo", alias="bobo", is_friend=True),
                Player(steam_id=FRIEND_C, display_name="Carl", is_friend=True),
                Player(steam_id=OPPONENT, display_name="Stranger", is_friend=False),
            ]
        )
        await db.commit()

        # Four matches, A + B on T, OPPONENT on CT. Indices 0-2 win, 3 loses.
        for i in range(4):
            mid = TEST_MATCH_ID_BASE + 201 + i
            t_score, ct_score = WIN_SCORES if i < 3 else LOSS_SCORES
            db.add(
                Match(
                    steam_match_id=mid,
                    map="de_mirage",
                    played_at=now - timedelta(days=i + 1),
                    duration_seconds=2000,
                    final_score_t=t_score,
                    final_score_ct=ct_score,
                    match_type="premier",
                    download_status="complete",
                    analysis_status="complete",
                )
            )
            await db.commit()
            db.add_all(
                [
                    MatchPlayer(
                        match_id=mid, steam_id=FRIEND_A, side_start="T", team_score=t_score
                    ),
                    MatchPlayer(
                        match_id=mid, steam_id=FRIEND_B, side_start="T", team_score=t_score
                    ),
                    MatchPlayer(
                        match_id=mid, steam_id=OPPONENT, side_start="CT", team_score=ct_score
                    ),
                ]
            )
            await db.commit()

        # Pair-interaction events live in the first match only.
        m1 = TEST_MATCH_ID_BASE + 201

        # A flashes B (teammate, 2.5s) and an enemy (must NOT count).
        db.add(
            Flash(
                match_id=m1,
                round_number=1,
                thrower_steam_id=FRIEND_A,
                tick_detonated=100,
                affected_players=[
                    {"steam_id": FRIEND_B, "is_teammate": True, "blind_duration_seconds": 2.5},
                    {"steam_id": OPPONENT, "is_teammate": False, "blind_duration_seconds": 1.0},
                ],
            )
        )
        # Friendly fire A→B (30); enemy damage A→OPP (50) must NOT count.
        db.add_all(
            [
                Damage(
                    match_id=m1,
                    round_number=1,
                    tick=110,
                    attacker_steam_id=FRIEND_A,
                    victim_steam_id=FRIEND_B,
                    weapon="ak47",
                    damage=30,
                ),
                Damage(
                    match_id=m1,
                    round_number=1,
                    tick=111,
                    attacker_steam_id=FRIEND_A,
                    victim_steam_id=OPPONENT,
                    weapon="ak47",
                    damage=50,
                ),
            ]
        )
        db.add_all(
            [
                # Team kill: A kills B.
                Kill(
                    match_id=m1,
                    round_number=2,
                    tick=200,
                    killer_steam_id=FRIEND_A,
                    victim_steam_id=FRIEND_B,
                    weapon="hegrenade",
                ),
                # A assists B's kill on the opponent.
                Kill(
                    match_id=m1,
                    round_number=3,
                    tick=300,
                    killer_steam_id=FRIEND_B,
                    victim_steam_id=OPPONENT,
                    assister_steam_id=FRIEND_A,
                    weapon="m4a1",
                ),
            ]
        )
        await db.commit()

    yield


def _record(data: dict[str, Any], key: str) -> dict[str, Any] | None:
    for section in data["sections"]:
        for rec in section["records"]:
            if rec["key"] == key:
                return rec
    return None


@pytest.mark.asyncio
async def test_synergy_sections_present(seeded, client) -> None:
    resp = await client.get("/api/synergy")
    assert resp.status_code == 200
    data = resp.json()
    keys = {s["key"] for s in data["sections"]}
    assert {"duos", "friendly_fire"} <= keys


@pytest.mark.asyncio
async def test_synergy_win_rate(seeded, client) -> None:
    data = (await client.get("/api/synergy")).json()

    best = _record(data, "best_win_rate")
    assert best is not None
    assert best["directional"] is False
    top = best["holders"][0]
    pair = {top["player_a"]["steam_id"], top["player_b"]["steam_id"]}
    assert pair == {str(FRIEND_A), str(FRIEND_B)}
    assert top["value"] == pytest.approx(75.0)  # 3 wins / 4
    assert "4 matches · 3-1" in top["detail"]


@pytest.mark.asyncio
async def test_synergy_friendly_fire_directional(seeded, client) -> None:
    data = (await client.get("/api/synergy")).json()

    # Every directional metric is a per-match rate over the pair's 4 games.
    flashes = _record(data, "most_team_flashes")
    assert flashes is not None
    assert flashes["directional"] is True
    h = flashes["holders"][0]
    # Directional: A flashed B (actor → target), not the other way round.
    assert h["player_a"]["steam_id"] == str(FRIEND_A)
    assert h["player_b"]["steam_id"] == str(FRIEND_B)
    assert h["value"] == pytest.approx(0.25)  # 1 team flash / 4 matches; enemy flash excluded
    assert "1 flashes in 4 matches" in h["detail"]

    blind = _record(data, "most_teammate_blind_time")
    assert blind is not None
    assert blind["holders"][0]["value"] == pytest.approx(2.5 / 4)  # 2.5s / 4 matches

    dmg = _record(data, "most_team_damage")
    assert dmg is not None
    h = dmg["holders"][0]
    assert h["player_a"]["steam_id"] == str(FRIEND_A)
    assert h["player_b"]["steam_id"] == str(FRIEND_B)
    assert h["value"] == pytest.approx(30.0 / 4)  # 30 dmg / 4 matches; enemy damage excluded

    tks = _record(data, "most_teamkills")
    assert tks is not None
    assert tks["holders"][0]["value"] == pytest.approx(1.0 / 4)


@pytest.mark.asyncio
async def test_synergy_assists_directional(seeded, client) -> None:
    data = (await client.get("/api/synergy")).json()
    assists = _record(data, "most_assists")
    assert assists is not None
    assert assists["directional"] is True
    h = assists["holders"][0]
    # A assisted B's kill → actor A, target B.
    assert h["player_a"]["steam_id"] == str(FRIEND_A)
    assert h["player_b"]["steam_id"] == str(FRIEND_B)
    assert h["value"] == pytest.approx(1.0 / 4)  # 1 assist / 4 matches together


@pytest.mark.asyncio
async def test_synergy_excludes_non_friends(seeded, client) -> None:
    """No record may surface a pair involving the non-friend opponent."""
    data = (await client.get("/api/synergy")).json()
    for section in data["sections"]:
        for rec in section["records"]:
            for h in rec["holders"]:
                ids = {h["player_a"]["steam_id"], h["player_b"]["steam_id"]}
                assert str(OPPONENT) not in ids


@pytest.mark.asyncio
async def test_synergy_friends_filter_needs_both(seeded, client) -> None:
    """A friend subset constrains *both* sides of the pair; a single id can't
    form a pair, so the page comes back empty."""
    resp = await client.get(f"/api/synergy?friends={FRIEND_A}")
    assert resp.status_code == 200
    assert resp.json()["sections"] == []


@pytest.mark.asyncio
async def test_synergy_match_type_filter_echoed(seeded, client) -> None:
    resp = await client.get("/api/synergy?match_type=premier")
    assert resp.status_code == 200
    data = resp.json()
    assert data["match_type"] == "premier"
    # All seeded matches are premier, so the pair still resolves.
    best = _record(data, "best_win_rate")
    assert best is not None
    assert best["holders"][0]["value"] == pytest.approx(75.0)
