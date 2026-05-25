"""Integration tests for the inhouse launch claim + lease + retry queue.

Exercises the four worker-facing helpers in ``app.services.inhouse_service``
against the real Postgres (so we get the partial index, FOR UPDATE
SKIP LOCKED, and the launch_attempts cap behaviour for free):

  * ``claim_pending_launch`` — fresh queued + expired-lease reclaim,
    excludes attempt-capped rows, excludes lobbies past pending.
  * ``heartbeat_launch``     — bumps claimed_at, signals abort if the
    row moved off in_progress.
  * ``mark_launch_done``     — flips to done, clears lease + error.
  * ``mark_launch_failed_or_requeue`` — under-cap → queued, at-cap → failed.

These cover the recovery guarantees in
``app/workers/inhouse_worker.py`` end-to-end against the schema; the
in-memory tests in ``test_inhouse_worker.py`` cover the worker's
coordination of these helpers.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.db import async_session_maker
from app.models.inhouse_lobby import (
    InhouseLobby,
    InhouseLobbyLaunchStatus,
    InhouseLobbyStatus,
)
from app.models.inhouse_season import InhouseSeason
from app.models.player import Player
from app.services import inhouse_service


pytestmark = pytest.mark.asyncio


async def _seed_players_and_season() -> tuple[InhouseSeason, list[int]]:
    """Insert ten friend players + an active season. Returns (season, player_ids).

    Players + season commit separately because SQLAlchemy's UoW topo
    sort doesn't reorder cross-table inserts without an explicit
    ``relationship()`` — committing players first guarantees the
    season's FK target exists.
    """
    base = 76561198_000_000_000
    player_ids = [base + i for i in range(10)]
    async with async_session_maker() as db:
        for i, sid in enumerate(player_ids):
            db.add(
                Player(
                    steam_id=sid,
                    display_name=f"P{i}",
                    is_friend=True,
                )
            )
        await db.commit()
    async with async_session_maker() as db:
        season = InhouseSeason(
            started_at=datetime.now(timezone.utc),
            created_by_steam_id=player_ids[0],
        )
        db.add(season)
        await db.commit()
        await db.refresh(season)
    return season, player_ids


async def _create_lobby(player_ids: list[int]) -> InhouseLobby:
    async with async_session_maker() as db:
        return await inhouse_service.create_lobby(
            db,
            player_ids=player_ids,
            map_name="de_mirage",
            created_by_steam_id=player_ids[0],
            map_pool=["de_mirage", "de_inferno"],
            default_rating=1000,
        )


# ---------------------------------------------------------------------------
# create_lobby
# ---------------------------------------------------------------------------


async def test_create_lobby_inserts_queued_row(clean_db: None) -> None:
    _, player_ids = await _seed_players_and_season()
    lobby = await _create_lobby(player_ids)

    assert lobby.status == InhouseLobbyStatus.PENDING.value
    assert lobby.launch_status == InhouseLobbyLaunchStatus.QUEUED.value
    assert lobby.launch_attempts == 0
    assert lobby.launch_claimed_at is None
    assert lobby.launch_error is None


# ---------------------------------------------------------------------------
# get_last_lobby_roster
# ---------------------------------------------------------------------------


async def test_last_roster_empty_when_no_lobby(clean_db: None) -> None:
    async with async_session_maker() as db:
        roster = await inhouse_service.get_last_lobby_roster(db)
    assert roster == []


async def test_last_roster_returns_created_roster(clean_db: None) -> None:
    _, player_ids = await _seed_players_and_season()
    await _create_lobby(player_ids)

    async with async_session_maker() as db:
        roster = await inhouse_service.get_last_lobby_roster(db)

    # team_a + team_b is a balanced split of the ten players — order may
    # differ from the input but the set is exactly the created roster.
    assert len(roster) == 10
    assert set(roster) == set(player_ids)
    assert all(isinstance(sid, int) for sid in roster)


# ---------------------------------------------------------------------------
# claim_pending_launch
# ---------------------------------------------------------------------------


async def test_claim_picks_up_fresh_queued_lobby(clean_db: None) -> None:
    _, player_ids = await _seed_players_and_season()
    created = await _create_lobby(player_ids)

    async with async_session_maker() as db:
        claimed = await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )

    assert claimed is not None
    assert claimed.id == created.id
    assert claimed.launch_status == InhouseLobbyLaunchStatus.IN_PROGRESS.value
    assert claimed.launch_attempts == 1
    assert claimed.launch_claimed_at is not None


async def test_claim_returns_none_when_only_in_progress_with_fresh_lease(
    clean_db: None,
) -> None:
    _, player_ids = await _seed_players_and_season()
    await _create_lobby(player_ids)

    # Claim once → row is in_progress with a current lease.
    async with async_session_maker() as db:
        first = await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
    assert first is not None

    # Second claim with the same lease_ttl should NOT pick it up — the
    # lease is brand new.
    async with async_session_maker() as db:
        second = await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
    assert second is None


async def test_claim_reclaims_in_progress_when_lease_expired(
    clean_db: None,
) -> None:
    _, player_ids = await _seed_players_and_season()
    created = await _create_lobby(player_ids)

    # Claim once, then manually backdate the lease past the TTL.
    async with async_session_maker() as db:
        await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, created.id)
        assert row is not None
        row.launch_claimed_at = datetime.now(timezone.utc) - timedelta(seconds=999)
        await db.commit()

    # A fresh worker should pick it back up and bump attempts to 2.
    async with async_session_maker() as db:
        reclaimed = await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
    assert reclaimed is not None
    assert reclaimed.id == created.id
    assert reclaimed.launch_attempts == 2


async def test_claim_skips_rows_past_attempt_cap(clean_db: None) -> None:
    _, player_ids = await _seed_players_and_season()
    created = await _create_lobby(player_ids)

    # Manually push the row to cap with an expired lease — exactly the
    # state ``mark_launch_failed_or_requeue`` produces after N retries.
    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, created.id)
        assert row is not None
        row.launch_attempts = 3
        row.launch_status = InhouseLobbyLaunchStatus.IN_PROGRESS.value
        row.launch_claimed_at = datetime.now(timezone.utc) - timedelta(seconds=999)
        await db.commit()

    async with async_session_maker() as db:
        claimed = await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
    assert claimed is None


async def test_claim_skips_lobbies_no_longer_pending(clean_db: None) -> None:
    _, player_ids = await _seed_players_and_season()
    created = await _create_lobby(player_ids)

    # Flip status to live (mimics matchzy series_start landing before
    # the worker grabbed the row — should not re-execute the launch).
    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, created.id)
        assert row is not None
        row.status = InhouseLobbyStatus.LIVE.value
        await db.commit()

    async with async_session_maker() as db:
        claimed = await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
    assert claimed is None


# ---------------------------------------------------------------------------
# heartbeat_launch
# ---------------------------------------------------------------------------


async def test_heartbeat_refreshes_lease_while_in_progress(clean_db: None) -> None:
    _, player_ids = await _seed_players_and_season()
    created = await _create_lobby(player_ids)

    async with async_session_maker() as db:
        await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, created.id)
        assert row is not None
        original = row.launch_claimed_at
        # Backdate so we can see the bump.
        row.launch_claimed_at = datetime.now(timezone.utc) - timedelta(seconds=60)
        await db.commit()

    async with async_session_maker() as db:
        still_owned = await inhouse_service.heartbeat_launch(db, lobby_id=created.id)
    assert still_owned is True

    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, created.id)
        assert row is not None
        assert row.launch_claimed_at is not None
        assert original is not None
        # Heartbeat moved the lease forward — strictly newer than the
        # backdated value we wrote above.
        assert row.launch_claimed_at > datetime.now(timezone.utc) - timedelta(seconds=10)


async def test_heartbeat_returns_false_if_status_left_in_progress(
    clean_db: None,
) -> None:
    _, player_ids = await _seed_players_and_season()
    created = await _create_lobby(player_ids)

    # Lobby never claimed — launch_status is still queued.
    async with async_session_maker() as db:
        still_owned = await inhouse_service.heartbeat_launch(db, lobby_id=created.id)
    assert still_owned is False


# ---------------------------------------------------------------------------
# mark_launch_done / mark_launch_failed_or_requeue
# ---------------------------------------------------------------------------


async def test_mark_launch_done_clears_lease(clean_db: None) -> None:
    _, player_ids = await _seed_players_and_season()
    created = await _create_lobby(player_ids)
    async with async_session_maker() as db:
        await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )

    async with async_session_maker() as db:
        await inhouse_service.mark_launch_done(db, lobby_id=created.id)

    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, created.id)
        assert row is not None
        assert row.launch_status == InhouseLobbyLaunchStatus.DONE.value
        assert row.launch_claimed_at is None
        assert row.launch_error is None


async def test_mark_failed_requeues_when_under_cap(clean_db: None) -> None:
    _, player_ids = await _seed_players_and_season()
    created = await _create_lobby(player_ids)
    async with async_session_maker() as db:
        await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )

    async with async_session_maker() as db:
        result = await inhouse_service.mark_launch_failed_or_requeue(
            db, lobby_id=created.id, error="boom", max_attempts=3
        )

    assert result == InhouseLobbyLaunchStatus.QUEUED
    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, created.id)
        assert row is not None
        assert row.launch_status == InhouseLobbyLaunchStatus.QUEUED.value
        assert row.launch_error == "boom"
        assert row.launch_claimed_at is None
        assert row.launch_attempts == 1  # bumped by the prior claim


async def test_mark_failed_dead_letters_at_cap(clean_db: None) -> None:
    _, player_ids = await _seed_players_and_season()
    created = await _create_lobby(player_ids)

    # Burn through the cap (3 claims).
    for _ in range(3):
        async with async_session_maker() as db:
            await inhouse_service.claim_pending_launch(
                db, lease_ttl_seconds=300, max_attempts=3
            )
        # After each claim, expire the lease so the next claim reclaims.
        async with async_session_maker() as db:
            row = await db.get(InhouseLobby, created.id)
            assert row is not None
            row.launch_claimed_at = datetime.now(timezone.utc) - timedelta(seconds=999)
            await db.commit()

    async with async_session_maker() as db:
        result = await inhouse_service.mark_launch_failed_or_requeue(
            db, lobby_id=created.id, error="last attempt", max_attempts=3
        )

    assert result == InhouseLobbyLaunchStatus.FAILED
    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, created.id)
        assert row is not None
        assert row.launch_status == InhouseLobbyLaunchStatus.FAILED.value
        assert row.launch_error == "last attempt"
        # Cap reached — subsequent claims must NOT pick it up.
        claimed = await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
        assert claimed is None
