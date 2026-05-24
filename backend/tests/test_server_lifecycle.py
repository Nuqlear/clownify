"""Unit tests for ``app.inhouse.server_lifecycle.ServerLifecycle``.

Pure-compute: the kubernetes client + RCON socket are stubbed, so these
don't need a cluster or the DB. They pin the abort/timeout semantics of
``start_and_wait_healthy`` — the wait loop that the inhouse-worker blocks
on while a lobby launches.
"""

from __future__ import annotations

from typing import Any, Mapping

import pytest

from app.inhouse.server_lifecycle import LaunchAborted, ServerLifecycle


class _FakeApps:
    """Apps/v1 stub whose Deployment never reports a Ready replica."""

    def __init__(self) -> None:
        self.scale_patches: list[Mapping[str, object]] = []

    def read_namespaced_deployment(self, name: str, namespace: str) -> dict[str, Any]:
        return {"spec": {"replicas": 1}, "status": {"ready_replicas": 0}}

    def patch_namespaced_deployment_scale(
        self, name: str, namespace: str, body: Mapping[str, object]
    ) -> object:
        self.scale_patches.append(body)
        return None


class _FakeCore:
    def list_namespaced_pod(self, namespace: str, label_selector: str | None = None) -> Any:
        return {"items": []}


def _build(apps: _FakeApps) -> ServerLifecycle:
    return ServerLifecycle(
        namespace="clownify",
        deployment_name="cs2-server",
        rcon_host="cs2-server-rcon",
        rcon_port=27015,
        rcon_password="pw",
        apps_v1=apps,
        core_v1=_FakeCore(),
        sleep=lambda _seconds: None,  # no real waiting
    )


def test_start_and_wait_healthy_aborts_when_predicate_trips() -> None:
    """An abort predicate that goes true unblocks the wait with LaunchAborted.

    This is the prod fix: an admin cancel scales the Deployment to 0
    (so ready_replicas never reaches 1) — without the abort check the
    worker would grind the full timeout; with it, the cancel is observed
    on the next poll iteration.
    """
    apps = _FakeApps()
    lc = _build(apps)

    calls = {"n": 0}

    def should_abort() -> bool:
        # False on the first check (so we get past the scale patch and into
        # the loop), True thereafter.
        calls["n"] += 1
        return calls["n"] > 1

    with pytest.raises(LaunchAborted):
        # Generous timeout: the abort, not the deadline, must be what fires.
        lc.start_and_wait_healthy(timeout=1800, should_abort=should_abort)

    # We still requested scale-up before bailing.
    assert apps.scale_patches == [{"spec": {"replicas": 1}}]


def test_start_and_wait_healthy_times_out_without_abort() -> None:
    """No abort predicate + never-ready Deployment → TimeoutError, not a hang.

    Confirms the abort check is additive and doesn't disturb the existing
    deadline path.
    """
    lc = _build(_FakeApps())
    with pytest.raises(TimeoutError):
        lc.start_and_wait_healthy(timeout=0)
