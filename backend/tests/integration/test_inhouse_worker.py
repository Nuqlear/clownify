"""Integration tests for ``app.workers.inhouse_worker.process_launch``.

Stubs the cs2-server / RCON dependencies so the test runs without a
live cluster, but uses the real Postgres so the DB lifecycle (claim →
in_progress → done/failed/requeued) is exercised end-to-end.

What this covers (and why)
--------------------------

  * ``process_launch`` happy path → ``launch_status='done'``,
    ``lifecycle.start_and_wait_healthy`` + ``_push_match_config``
    fired in order. Confirms the asyncio.to_thread bridging.
  * ``process_launch`` failure under cap → ``launch_status='queued'``,
    error captured, ``lifecycle.stop`` NOT fired (the row is still
    retryable; teardown would race the next attempt).
  * ``process_launch`` failure at cap → ``launch_status='failed'``,
    ``lifecycle.stop`` fired (best-effort teardown of any orphaned
    half-scaled Pod).
  * ``build_lifecycle`` raising → no lifecycle call, row marked
    failed/requeued depending on the cap.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

import pytest

from app.db import async_session_maker
from app.inhouse.server_lifecycle import LaunchAborted
from app.models.inhouse_lobby import (
    InhouseLobby,
    InhouseLobbyLaunchStatus,
    InhouseLobbyStatus,
)
from app.models.inhouse_season import InhouseSeason
from app.models.player import Player
from app.services import inhouse_service
from app.settings import get_settings
from app.workers import inhouse_worker


pytestmark = pytest.mark.asyncio


class _FakeLifecycle:
    """Records calls so the test can assert the worker's ordering."""

    def __init__(self, *, fail_start: bool = False, abort_start: bool = False) -> None:
        self.starts: int = 0
        self.stops: int = 0
        self.fail_start = fail_start
        self.abort_start = abort_start
        self.captured_should_abort: Callable[[], bool] | None = None

    def start_and_wait_healthy(
        self, *, timeout: int, should_abort: Callable[[], bool] | None = None
    ) -> None:
        self.starts += 1
        self.captured_should_abort = should_abort
        if self.abort_start:
            raise LaunchAborted("simulated mid-launch abort")
        if self.fail_start:
            raise RuntimeError(f"simulated start failure (timeout={timeout})")

    def stop(self) -> None:
        self.stops += 1


async def _seed() -> tuple[InhouseSeason, list[int]]:
    base = 76561198_000_000_000
    player_ids = [base + i for i in range(10)]
    async with async_session_maker() as db:
        for i, sid in enumerate(player_ids):
            db.add(Player(steam_id=sid, display_name=f"P{i}", is_friend=True))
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


async def _create_and_claim(player_ids: list[int]) -> InhouseLobby:
    """Insert a lobby and immediately claim it (so process_launch's input
    looks like what claim_one would have produced)."""
    async with async_session_maker() as db:
        await inhouse_service.create_lobby(
            db,
            player_ids=player_ids,
            map_name="de_mirage",
            created_by_steam_id=player_ids[0],
            map_pool=["de_mirage"],
            default_rating=1000,
        )
    async with async_session_maker() as db:
        claimed = await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
    assert claimed is not None
    return claimed


async def test_process_launch_happy_path(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, player_ids = await _seed()
    claimed = await _create_and_claim(player_ids)

    fake = _FakeLifecycle()
    push_calls: list[int] = []
    monkeypatch.setattr(inhouse_worker, "build_lifecycle", lambda: fake)
    monkeypatch.setattr(
        inhouse_worker,
        "_push_match_config",
        lambda lobby, settings: push_calls.append(lobby.id),
    )

    await inhouse_worker.process_launch(claimed, get_settings())

    assert fake.starts == 1
    assert fake.stops == 0
    assert push_calls == [claimed.id]

    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, claimed.id)
        assert row is not None
        assert row.launch_status == InhouseLobbyLaunchStatus.DONE.value
        assert row.launch_error is None


async def test_process_launch_failure_under_cap_requeues(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, player_ids = await _seed()
    claimed = await _create_and_claim(player_ids)

    fake = _FakeLifecycle(fail_start=True)
    monkeypatch.setattr(inhouse_worker, "build_lifecycle", lambda: fake)

    await inhouse_worker.process_launch(claimed, get_settings())

    assert fake.starts == 1
    # Under the attempt cap → no teardown; the next attempt will retry
    # against (possibly) the same in-flight Pod which is fine because
    # start_and_wait_healthy is idempotent.
    assert fake.stops == 0

    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, claimed.id)
        assert row is not None
        assert row.launch_status == InhouseLobbyLaunchStatus.QUEUED.value
        assert row.launch_error is not None
        assert "simulated start failure" in row.launch_error


async def test_process_launch_failure_at_cap_dead_letters_and_tears_down(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, player_ids = await _seed()

    settings = get_settings()

    # Drive the row to attempt cap by burning launch_attempts through
    # the claim helper, then run process_launch once more.
    async with async_session_maker() as db:
        await inhouse_service.create_lobby(
            db,
            player_ids=player_ids,
            map_name="de_mirage",
            created_by_steam_id=player_ids[0],
            map_pool=["de_mirage"],
            default_rating=1000,
        )

    last_claim: InhouseLobby | None = None
    for _ in range(settings.inhouse_launch_max_attempts):
        async with async_session_maker() as db:
            last_claim = await inhouse_service.claim_pending_launch(
                db,
                lease_ttl_seconds=300,
                max_attempts=settings.inhouse_launch_max_attempts,
            )
            assert last_claim is not None
        # Expire the lease so the next claim reclaims (mimics worker
        # crash mid-launch).
        async with async_session_maker() as db:
            row = await db.get(InhouseLobby, last_claim.id)
            assert row is not None
            row.launch_claimed_at = datetime.fromtimestamp(0, tz=timezone.utc)
            await db.commit()

    assert last_claim is not None
    fake = _FakeLifecycle(fail_start=True)
    monkeypatch.setattr(inhouse_worker, "build_lifecycle", lambda: fake)

    # Re-fetch with the current launch_attempts so process_launch sees
    # the row as it would after claim_one.
    async with async_session_maker() as db:
        latest = await db.get(InhouseLobby, last_claim.id)
        assert latest is not None
    await inhouse_worker.process_launch(latest, settings)

    assert fake.starts == 1
    # At cap → terminal failure → best-effort teardown fires.
    assert fake.stops == 1

    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, last_claim.id)
        assert row is not None
        assert row.launch_status == InhouseLobbyLaunchStatus.FAILED.value
        assert row.launch_error is not None


async def test_process_launch_handles_build_lifecycle_failure(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, player_ids = await _seed()
    claimed = await _create_and_claim(player_ids)

    def _raise() -> Any:
        raise RuntimeError("no kube config")

    monkeypatch.setattr(inhouse_worker, "build_lifecycle", _raise)

    await inhouse_worker.process_launch(claimed, get_settings())

    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, claimed.id)
        assert row is not None
        # Under cap → requeued with the build_lifecycle reason captured.
        assert row.launch_status == InhouseLobbyLaunchStatus.QUEUED.value
        assert row.launch_error is not None
        assert "build_lifecycle" in row.launch_error


async def test_process_launch_aborted_does_not_requeue_or_complete(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Admin cancel mid-launch → LaunchAborted → row left terminal, lease dropped.

    Mirrors the prod wedge: the worker is mid health-wait when ``cancel()``
    (in the api pod) flips the lobby to cancelled/failed and scales the
    Deployment to 0. The health-wait's abort check trips and raises
    LaunchAborted. The worker must NOT requeue (not a failure) and NOT
    mark done (the lobby is cancelled) — it just releases the lease so the
    next lobby can be claimed immediately.
    """
    _, player_ids = await _seed()
    claimed = await _create_and_claim(player_ids)

    # Simulate the admin cancel that the abort is reacting to: status +
    # launch_status already flipped, launch_error stamped, lease still set.
    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, claimed.id)
        assert row is not None
        row.status = InhouseLobbyStatus.CANCELLED.value
        row.launch_status = InhouseLobbyLaunchStatus.FAILED.value
        row.launch_error = "lobby cancelled by admin during launch"
        await db.commit()

    fake = _FakeLifecycle(abort_start=True)
    monkeypatch.setattr(inhouse_worker, "build_lifecycle", lambda: fake)

    await inhouse_worker.process_launch(claimed, get_settings())

    assert fake.starts == 1
    # The worker wired the heartbeat's stop-event into the health-wait.
    assert callable(fake.captured_should_abort)
    # Abort is not a failure: no teardown (cancel already scaled down).
    assert fake.stops == 0

    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, claimed.id)
        assert row is not None
        # Left exactly as cancel() set it — NOT resurrected to done, NOT requeued.
        assert row.launch_status == InhouseLobbyLaunchStatus.FAILED.value
        assert row.launch_error == "lobby cancelled by admin during launch"
        # Lease dropped so a future claim query isn't confused by a stale stamp.
        assert row.launch_claimed_at is None


def test_push_match_config_quotes_url(monkeypatch: pytest.MonkeyPatch) -> None:
    # Source console treats // as a comment-to-end-of-line, so an unquoted
    # http:// URL gets truncated to "http:" before matchzy sees it. Pin the
    # quoted shape so we don't regress.
    settings = get_settings().model_copy(
        update={
            "cs2_namespace": "clownify",
            "api_internal_base_url": "http://api.clownify.svc.cluster.local:8000",
            "cs2_rcon_service_host": "cs2-server-rcon.clownify.svc.cluster.local",
            "cs2_rcon_port": 27015,
            "cs2_rcon_password": "irrelevant",
            "matchzy_config_auth_secret": "irrelevant",
            "matchzy_config_auth_ttl_seconds": 900,
        }
    )

    captured: list[str] = []

    class _RecorderRcon:
        def __init__(self, host: str, port: int, password: str) -> None:
            pass

        def __enter__(self) -> "_RecorderRcon":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def exec(self, command: str) -> str:
            captured.append(command)
            return ""

    monkeypatch.setattr(inhouse_worker, "RconClient", _RecorderRcon)
    monkeypatch.setattr(
        inhouse_worker.config_token,
        "issue",
        lambda lobby_id, *, secret, ttl_seconds: "STUBTOKEN",
    )

    lobby = InhouseLobby(id=42)

    inhouse_worker._push_match_config(lobby, settings)

    assert captured == [
        'matchzy_loadmatch_url "http://api.clownify.svc.cluster.local:8000'
        '/api/inhouse/lobbies/42/matchzy-config?token=STUBTOKEN"'
    ]
