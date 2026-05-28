"""Inhouse launch worker.

Drains the ``inhouse_lobbies.launch_status='queued'`` queue, runs the
cs2-server scale-up + RCON ``matchzy_loadmatch_url`` dance, and bumps
the row to ``launch_status='done'``. Pairs with the row INSERT done by
``POST /api/admin/inhouse/lobbies`` — the api never blocks on the
lifecycle dance.

Recovery model
--------------

The launch is **fully idempotent across every intermediate step**:

  * ``kubectl patch scale 1`` is a no-op when already at 1.
  * "wait for ready_replicas ≥ 1" / "wait for RCON port" / "wait for
    matchzy status" are pure waits with no side effects.
  * ``matchzy_loadmatch_url <signed-url>`` is safe to re-push as long
    as matchzy hasn't started the series yet; the config endpoint
    re-renders from current DB state each time.

Combined with a **lease-based claim**: each in-flight launch refreshes
``launch_claimed_at`` periodically. A worker that dies leaves a stale
lease; the same claim query that picks up fresh ``queued`` rows also
picks up ``in_progress`` rows whose lease has expired, and just
re-runs the whole dance. No per-phase "where did the previous worker
die" reconciliation is needed.

The attempt cap (``inhouse_launch_max_attempts``) dead-letters rows
that can't be launched after N tries — the worker flips them to
``launch_status='failed'``, fires a teardown ``lifecycle.stop()``, and
stops trying. The LobbyDetail UI surfaces ``launch_error`` so the
admin can decide whether to cancel and start fresh.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from typing import Callable

from app.db import async_session_maker
from app.inhouse import config_token
from app.inhouse.rcon import RconClient
from app.inhouse.server_lifecycle import (
    LaunchAborted,
    ServerLifecycle,
    build_default as build_lifecycle,
)
from app.models.inhouse_lobby import InhouseLobby, InhouseLobbyLaunchStatus
from app.services import inhouse_service
from app.services.economy_service import sweep_due_award_settlements
from app.settings import Settings, get_settings

log = logging.getLogger(__name__)


async def claim_one(*, lease_ttl_seconds: int, max_attempts: int) -> InhouseLobby | None:
    """Single-shot claim against its own session. Returns the row or None."""
    async with async_session_maker() as db:
        return await inhouse_service.claim_pending_launch(
            db,
            lease_ttl_seconds=lease_ttl_seconds,
            max_attempts=max_attempts,
        )


async def _heartbeat_loop(lobby_id: int, interval_seconds: float, stop: asyncio.Event) -> None:
    """Refresh launch_claimed_at every ``interval_seconds`` until ``stop``.

    Exits early if the row is no longer ``in_progress`` (e.g. admin
    cancelled the lobby) — the launch handler treats that as an
    operator-initiated abort.
    """
    while not stop.is_set():
        try:
            async with async_session_maker() as db:
                still_owned = await inhouse_service.heartbeat_launch(db, lobby_id=lobby_id)
            if not still_owned:
                log.warning(
                    "inhouse-worker: lobby %s no longer in_progress (cancelled?); "
                    "stopping heartbeat",
                    lobby_id,
                )
                stop.set()
                return
        except Exception:
            log.exception("inhouse-worker: heartbeat for lobby %s raised", lobby_id)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass


def _push_match_config(lobby: InhouseLobby, settings: Settings) -> None:
    """RCON ``matchzy_loadmatch_url <signed-url>`` against the live cs2-server.

    The URL points at the in-cluster api Service so matchzy fetches the
    config over the pod network. The HMAC token is signed with the
    lobby id baked in (design D5) so a leak doesn't escalate.
    """
    token = config_token.issue(
        lobby.id,
        secret=settings.matchzy_config_auth_secret,
        ttl_seconds=settings.matchzy_config_auth_ttl_seconds,
    )
    url = (
        f"{settings.api_internal_base_url.rstrip('/')}"
        f"/api/inhouse/lobbies/{lobby.id}/matchzy-config?token={token}"
    )
    with RconClient(
        settings.cs2_rcon_service_host,
        settings.cs2_rcon_port,
        settings.cs2_rcon_password,
    ) as rcon:
        # Quote the URL: Source engine console parses // as a comment-to-end-of-line,
        # which truncates an unquoted http:// URL to just "http:" before matchzy sees it.
        rcon.exec(f'matchzy_loadmatch_url "{url}"')


def _push_skins_loadout(lobby: InhouseLobby, settings: Settings) -> None:
    """RCON the signed skin-loadout URL to the clownify-skins plugin.

    Opt-in + best-effort: if ``SKINS_LOADOUT_AUTH_SECRET`` isn't configured we
    push nothing and players spawn with default skins. A failure here MUST NOT
    fail the match launch — skins are cosmetic — so it's logged and swallowed.
    The token is signed with the skins secret (separate from matchzy's,
    design D5/D9) and bakes in the lobby id.
    """
    if not settings.is_skin_loadout_runnable:
        return
    try:
        token = config_token.issue(
            lobby.id,
            secret=settings.skins_loadout_auth_secret,
            ttl_seconds=settings.skins_loadout_auth_ttl_seconds,
        )
        url = (
            f"{settings.api_internal_base_url.rstrip('/')}"
            f"/api/inhouse/lobbies/{lobby.id}/loadout?token={token}"
        )
        with RconClient(
            settings.cs2_rcon_service_host,
            settings.cs2_rcon_port,
            settings.cs2_rcon_password,
        ) as rcon:
            rcon.exec(f'clownify_skins_url "{url}"')
    except Exception:
        log.exception(
            "inhouse-worker: skins loadout push failed for lobby=%s "
            "(match continues with default skins)",
            lobby.id,
        )


def _run_launch_blocking(
    *,
    lobby: InhouseLobby,
    lifecycle: ServerLifecycle,
    settings: Settings,
    should_abort: "Callable[[], bool] | None" = None,
) -> None:
    """Synchronous launch dance — runs inside ``asyncio.to_thread``.

    Both ``start_and_wait_healthy`` and the RCON client are blocking
    socket / kubernetes-client calls; we keep them off the event loop
    so the heartbeat task can refresh the lease in parallel.

    ``should_abort`` is polled by the health-wait so an admin cancel
    mid-launch raises ``LaunchAborted`` within one poll cycle rather than
    blocking the (single-replica) worker for the full start timeout.
    """
    lifecycle.start_and_wait_healthy(
        timeout=settings.cs2_start_timeout_seconds,
        should_abort=should_abort,
    )
    _push_match_config(lobby, settings)
    _push_skins_loadout(lobby, settings)


async def process_launch(lobby: InhouseLobby, settings: Settings) -> None:
    """Drive one launch end-to-end with heartbeat + retry-or-deadletter.

    ``lobby`` was just claimed (launch_status='in_progress',
    launch_attempts already incremented). On success: flip to ``done``.
    On failure: bump launch_error, requeue if under cap else mark
    ``failed`` + ``lifecycle.stop()`` (teardown attempt is best-effort
    so a wedged k8s API doesn't trap us).
    """
    lobby_id = lobby.id
    log.info(
        "inhouse-worker: starting launch lobby=%s attempt=%s",
        lobby_id,
        lobby.launch_attempts,
    )

    try:
        lifecycle = build_lifecycle()
    except Exception as e:
        log.exception("inhouse-worker: build_lifecycle failed for lobby=%s", lobby_id)
        await _fail_or_requeue(
            lobby_id=lobby_id,
            error=f"build_lifecycle: {type(e).__name__}: {e}",
            settings=settings,
            lifecycle=None,
        )
        return

    stop_heartbeat = asyncio.Event()
    heartbeat_task = asyncio.create_task(
        _heartbeat_loop(
            lobby_id,
            settings.inhouse_launch_heartbeat_interval_seconds,
            stop_heartbeat,
        )
    )

    try:
        await asyncio.to_thread(
            _run_launch_blocking,
            lobby=lobby,
            lifecycle=lifecycle,
            settings=settings,
            should_abort=stop_heartbeat.is_set,
        )
    except LaunchAborted:
        # The heartbeat detected the lobby left in_progress (admin cancel)
        # and set stop_heartbeat; the health-wait saw it and bailed. The
        # lobby is already terminal (cancel set status + launch_status),
        # so don't requeue and don't mark done — just drop the lease and
        # let the loop pick up the next lobby. cancel() already fired the
        # scale-down, so there's nothing to tear down here.
        log.warning(
            "inhouse-worker: launch aborted (lobby cancelled mid-flight) lobby=%s",
            lobby_id,
        )
        stop_heartbeat.set()
        await heartbeat_task
        async with async_session_maker() as db:
            await inhouse_service.release_launch_claim(db, lobby_id=lobby_id)
        return
    except Exception as e:
        log.exception("inhouse-worker: launch failed lobby=%s", lobby_id)
        stop_heartbeat.set()
        await heartbeat_task
        await _fail_or_requeue(
            lobby_id=lobby_id,
            error=f"{type(e).__name__}: {e}",
            settings=settings,
            lifecycle=lifecycle,
        )
        return

    stop_heartbeat.set()
    await heartbeat_task

    async with async_session_maker() as db:
        await inhouse_service.mark_launch_done(db, lobby_id=lobby_id)
    log.info("inhouse-worker: launch complete lobby=%s", lobby_id)


async def _fail_or_requeue(
    *,
    lobby_id: int,
    error: str,
    settings: Settings,
    lifecycle: ServerLifecycle | None,
) -> None:
    """Decide retry vs dead-letter; tear down on terminal failure."""
    async with async_session_maker() as db:
        new_status = await inhouse_service.mark_launch_failed_or_requeue(
            db,
            lobby_id=lobby_id,
            error=error,
            max_attempts=settings.inhouse_launch_max_attempts,
        )
    if new_status == InhouseLobbyLaunchStatus.FAILED:
        log.error("inhouse-worker: lobby=%s dead-lettered: %s", lobby_id, error)
        # Best-effort teardown so a half-scaled cs2-server doesn't linger
        # after a dead-letter. The webhook scale-down path is independent
        # so this is just cleanup.
        if lifecycle is not None:
            try:
                lifecycle.stop()
            except Exception:
                log.exception(
                    "inhouse-worker: post-deadletter lifecycle.stop failed lobby=%s",
                    lobby_id,
                )
    else:
        log.warning(
            "inhouse-worker: lobby=%s requeued after failure (will retry): %s",
            lobby_id,
            error,
        )


async def main() -> None:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop_event.set)

    settings = get_settings()
    log.info(
        "inhouse-worker starting (poll=%ds lease_ttl=%ds heartbeat=%ds max_attempts=%d)",
        settings.inhouse_launch_poll_interval_seconds,
        settings.inhouse_launch_lease_ttl_seconds,
        settings.inhouse_launch_heartbeat_interval_seconds,
        settings.inhouse_launch_max_attempts,
    )

    while not stop_event.is_set():
        try:
            claimed = await claim_one(
                lease_ttl_seconds=settings.inhouse_launch_lease_ttl_seconds,
                max_attempts=settings.inhouse_launch_max_attempts,
            )
        except Exception:
            log.exception("inhouse-worker: claim raised; sleeping before retry")
            await _sleep_or_stop(stop_event, settings.inhouse_launch_poll_interval_seconds)
            continue

        if claimed is None:
            # Idle tick: auto-settle inhouse matches whose award window has
            # elapsed (crediting crown/clown payouts). Cheap and idempotent;
            # log-and-continue so a settlement bug never wedges the launcher.
            try:
                async with async_session_maker() as db:
                    settled = await sweep_due_award_settlements(db)
                if settled:
                    log.info("inhouse-worker: auto-settled %d award(s)", settled)
            except Exception:
                log.exception("inhouse-worker: award settlement sweep raised")
            await _sleep_or_stop(stop_event, settings.inhouse_launch_poll_interval_seconds)
            continue

        try:
            await process_launch(claimed, settings)
        except Exception:
            # process_launch handles its own DB writes on failure; this
            # catches programming errors so the loop doesn't wedge.
            log.exception("inhouse-worker: process_launch raised for lobby=%s", claimed.id)

    log.info("inhouse-worker exiting")


async def _sleep_or_stop(stop_event: asyncio.Event, seconds: float) -> None:
    """asyncio.sleep but wakes early on shutdown signal."""
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        pass


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(main())
