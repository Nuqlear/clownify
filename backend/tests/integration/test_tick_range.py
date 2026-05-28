"""Integration tests for ``GET /api/match/{id}/ticks/stream``.

The replay window is served as NDJSON: a ``meta`` line (events + per-round
HUD context), then ``frames`` lines (every stored 8 Hz snapshot, batched),
then an ``end`` line. These assert the meta payload — including the bug
Codex flagged: round inference used to be kill-driven (``Kill.tick`` in the
window) which silently missed kill-sparse windows. The fix reads round
bounds from the ``Round`` table (``start_tick``/``end_tick``), so even a
window with zero kills inside it picks up the round it intersects.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import async_session_maker
from app.main import app
from app.models.event import Damage, Flash, Grenade, Inferno, Kill, Smoke
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.round import Round
from app.models.tick import TickSnapshot
from tests.integration.conftest import TEST_MATCH_ID_BASE


PLAYER_A = 76561190000000201
PLAYER_B = 76561190000000202


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def seeded_tick_match(clean_db) -> AsyncIterator[int]:
    """One match with round bounds populated + a few event spans.

    Round 1: ticks 0-500. One kill at tick 100, smoke deployed at 50
    (lingers until 450), inferno from 200-400, grenade thrown at 80.
    Round 2: ticks 600-1200. NO kills (the kill-sparse round Codex's
    bug used to miss). One flash detonation at tick 900.
    """
    match_id = TEST_MATCH_ID_BASE + 201
    now = datetime.now(timezone.utc)

    async with async_session_maker() as db:
        db.add_all(
            [
                Player(steam_id=PLAYER_A, display_name="A", is_friend=True),
                Player(steam_id=PLAYER_B, display_name="B", is_friend=False),
            ]
        )
        db.add(
            Match(
                steam_match_id=match_id,
                map="de_mirage",
                played_at=now - timedelta(hours=1),
                duration_seconds=1200,
                final_score_t=1,
                final_score_ct=1,
                download_status="complete",
                analysis_status="complete",
            )
        )
        await db.commit()

        db.add_all(
            [
                MatchPlayer(match_id=match_id, steam_id=PLAYER_A, side_start="T", team_score=1),
                MatchPlayer(match_id=match_id, steam_id=PLAYER_B, side_start="CT", team_score=1),
            ]
        )
        db.add_all(
            [
                Round(
                    match_id=match_id,
                    round_number=1,
                    outcome="T_win",
                    winner_side="T",
                    duration_seconds=85.0,
                    start_tick=0,
                    end_tick=500,
                ),
                Round(
                    match_id=match_id,
                    round_number=2,
                    outcome="CT_win",
                    winner_side="CT",
                    duration_seconds=92.0,
                    start_tick=600,
                    end_tick=1200,
                ),
            ]
        )
        # Round 1 events.
        db.add(
            Kill(
                match_id=match_id,
                round_number=1,
                tick=100,
                killer_steam_id=PLAYER_A,
                victim_steam_id=PLAYER_B,
                weapon="ak47",
            )
        )
        db.add(
            Grenade(
                match_id=match_id,
                round_number=1,
                tick_throw=80,
                thrower_steam_id=PLAYER_A,
                grenade_type="smoke",
                throw_position={"x": 0.0, "y": 0.0, "z": 0.0},
            )
        )
        db.add(
            Smoke(
                match_id=match_id,
                round_number=1,
                thrower_steam_id=PLAYER_A,
                tick_deployed=50,
                tick_expired=450,
                center={"x": 0.0, "y": 0.0, "z": 0.0},
            )
        )
        db.add(
            Inferno(
                match_id=match_id,
                round_number=1,
                thrower_steam_id=PLAYER_A,
                tick_started=200,
                tick_ended=400,
            )
        )
        db.add(
            Damage(
                match_id=match_id,
                round_number=1,
                tick=120,
                attacker_steam_id=PLAYER_A,
                victim_steam_id=PLAYER_B,
                weapon="hegrenade",
                damage=42,
            )
        )
        # Round 2 — flash only, no kills (kill-sparse round).
        db.add(
            Flash(
                match_id=match_id,
                round_number=2,
                thrower_steam_id=PLAYER_A,
                tick_detonated=900,
                affected_players=[
                    {"steam_id": PLAYER_B, "blind_duration_seconds": 1.5, "is_teammate": False},
                ],
            )
        )
        # Snapshots scattered across both rounds so frames come back.
        for tick in (40, 200, 400, 800, 900, 1000):
            db.add(
                TickSnapshot(
                    match_id=match_id,
                    tick=tick,
                    steam_id=PLAYER_A,
                    x=0.0,
                    y=0.0,
                    z=0.0,
                    yaw=0.0,
                    pitch=0.0,
                    is_alive=True,
                )
            )
        await db.commit()

    yield match_id


def _parse_stream(text: str) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any] | None]:
    """Parse the NDJSON replay stream into (meta, frames, end)."""
    meta: dict[str, Any] | None = None
    frames: list[dict[str, Any]] = []
    end: dict[str, Any] | None = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        if msg["type"] == "meta":
            meta = msg
        elif msg["type"] == "frames":
            frames.extend(msg["frames"])
        elif msg["type"] == "end":
            end = msg
    assert meta is not None, "stream must start with a meta line"
    return meta, frames, end


@pytest.mark.asyncio
async def test_tick_stream_404_for_missing_match(client: AsyncClient) -> None:
    resp = await client.get("/api/match/123/ticks/stream", params={"start": 0, "end": 100})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_tick_stream_returns_full_payload(
    seeded_tick_match: int, client: AsyncClient
) -> None:
    """A window inside round 1 returns all the seeded events for that round,
    plus the stored frames and a closing end line."""
    resp = await client.get(
        f"/api/match/{seeded_tick_match}/ticks/stream", params={"start": 0, "end": 500}
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/x-ndjson")
    meta, frames, end = _parse_stream(resp.text)

    assert meta["match_id"] == str(seeded_tick_match)
    assert meta["start_tick"] == 0
    assert meta["end_tick"] == 500
    assert meta["stride"] == 8
    # Round 1 is in the window, round 2 is not.
    round_nums = {r["round_number"] for r in meta["rounds"]}
    assert round_nums == {1}

    # Round 1 events: 1 kill, 1 grenade, 1 smoke, 1 inferno, 1 damage, no flash.
    assert len(meta["kills"]) == 1
    assert len(meta["grenades"]) == 1
    assert len(meta["smokes"]) == 1
    assert len(meta["infernos"]) == 1
    assert len(meta["damages"]) == 1
    assert len(meta["flashes"]) == 0

    # Stored snapshots at ticks 40/200/400 fall in the window → 3 frames,
    # streamed (no decimation), and the end line reports the same count.
    assert [f["tick"] for f in frames] == [40, 200, 400]
    assert end is not None and end["total_frames"] == 3


@pytest.mark.asyncio
async def test_tick_stream_kill_sparse_window(seeded_tick_match: int, client: AsyncClient) -> None:
    """The bug: a window over round 2 (zero kills inside) used to return
    nothing because round inference ran off the kills table. The fix
    reads round bounds from the Round table, so the round-2 flash now
    surfaces."""
    resp = await client.get(
        f"/api/match/{seeded_tick_match}/ticks/stream",
        params={"start": 800, "end": 1000},
    )
    assert resp.status_code == 200
    meta, _, _ = _parse_stream(resp.text)
    round_nums = {r["round_number"] for r in meta["rounds"]}
    assert round_nums == {2}, "kill-sparse round must still be inferred"
    # The flash detonation at tick 900 is inside the window.
    assert len(meta["flashes"]) == 1
    assert meta["flashes"][0]["tick"] == 900


@pytest.mark.asyncio
async def test_tick_stream_span_events_overlap(seeded_tick_match: int, client: AsyncClient) -> None:
    """A window that intersects the smoke's lifetime even partially
    (deployed=50, expired=450, window=400-600) should include the smoke."""
    resp = await client.get(
        f"/api/match/{seeded_tick_match}/ticks/stream",
        params={"start": 400, "end": 600},
    )
    assert resp.status_code == 200
    meta, _, _ = _parse_stream(resp.text)
    # Smoke (50-450) overlaps with 400-600 → 1 row.
    assert len(meta["smokes"]) == 1
    # Inferno (200-400) overlaps at tick 400 → 1 row (boundary inclusive).
    assert len(meta["infernos"]) == 1


@pytest.mark.asyncio
async def test_tick_stream_swaps_inverted_window(
    seeded_tick_match: int, client: AsyncClient
) -> None:
    """If end < start, the service swaps them (so callers don't 500)."""
    resp = await client.get(
        f"/api/match/{seeded_tick_match}/ticks/stream",
        params={"start": 500, "end": 0},
    )
    assert resp.status_code == 200
    meta, _, _ = _parse_stream(resp.text)
    assert meta["start_tick"] == 0
    assert meta["end_tick"] == 500
