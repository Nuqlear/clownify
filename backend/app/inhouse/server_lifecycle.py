"""On-demand cs2-server scaling via the Kubernetes API.

The **only** module that talks to the k8s API. We use the official
``kubernetes`` Python client with in-cluster config (the api Pod's
ServiceAccount token mounted at
``/var/run/secrets/kubernetes.io/serviceaccount``).

RBAC: the api ServiceAccount is bound to the ``cs2-server-scaler`` Role
(see ``dev/k8s/cs2-server.yaml``) granting ``patch deployments/scale``
and ``get/list/watch deployments,pods`` in the ``clownify`` namespace.

API surface:

* ``start_and_wait_healthy(timeout)`` — patch the Deployment to
  ``replicas: 1``, wait for ``status.ready_replicas`` ≥ 1, then poll
  RCON until the matchzy plugin replies to ``status``.
* ``stop()`` — patch to ``replicas: 0``. Idempotent.
* ``status()`` — best-effort string label of the current cs2-server
  state for the lobby-detail Pod-state badge.

Idempotency: both ``start_and_wait_healthy`` and ``stop`` are safe to
call against an already-at-target state (the k8s patch is a no-op when
the spec already matches).
"""

from __future__ import annotations

import logging
import socket
import time
from dataclasses import dataclass
from typing import Callable, Literal, Mapping, Protocol

from app.inhouse.rcon import RconClient, RconError

log = logging.getLogger(__name__)


PodStatus = Literal["absent", "scaling", "pending", "running", "terminating"]


class LaunchAborted(Exception):
    """An in-flight launch was aborted externally before the Pod was healthy.

    ``start_and_wait_healthy`` polls a ``should_abort`` predicate on every
    wait iteration; the worker wires it to "the lobby is no longer
    in_progress" (i.e. an admin cancelled it mid-launch and scaled the
    Deployment back to 0, so the Pod will never become Ready). Distinct
    from ``TimeoutError`` so the worker can let go cleanly instead of
    grinding the full ``cs2_start_timeout_seconds`` and then requeueing —
    see ``app.workers.inhouse_worker.process_launch``.
    """


class _CoreV1Like(Protocol):
    def list_namespaced_pod(self, namespace: str, label_selector: str | None = ...) -> object: ...


class _AppsV1Like(Protocol):
    def read_namespaced_deployment(self, name: str, namespace: str) -> object: ...
    def patch_namespaced_deployment_scale(
        self, name: str, namespace: str, body: Mapping[str, object]
    ) -> object: ...


@dataclass
class ServerLifecycle:
    """Encapsulates the cs2-server scale/health protocol.

    Constructed once per call (cheap — the kubernetes client lazy-loads
    config on first use), or once at module level. Either is fine.
    """

    namespace: str
    deployment_name: str
    rcon_host: str
    rcon_port: int
    rcon_password: str
    apps_v1: _AppsV1Like
    core_v1: _CoreV1Like
    sleep: "ServerLifecycle._SleepFn | None" = None

    class _SleepFn(Protocol):
        def __call__(self, seconds: float) -> None: ...

    def _do_sleep(self, seconds: float) -> None:
        if self.sleep is not None:
            self.sleep(seconds)
        else:
            time.sleep(seconds)

    # ---------- public API ----------

    def status(self) -> PodStatus:
        """Best-effort label of the current cs2-server state.

        ``absent`` = Deployment scaled to 0; ``scaling`` = Deployment
        at 1 replica but no Pod yet; ``pending`` = Pod exists, not
        Running yet; ``running`` = Pod is Running; ``terminating`` =
        Pod has a ``deletionTimestamp``.
        """
        dep = self.apps_v1.read_namespaced_deployment(
            name=self.deployment_name, namespace=self.namespace
        )
        desired = _read_int_attr(dep, ("spec", "replicas"), default=0)
        if desired == 0:
            return "absent"
        pods = self._list_pods()
        if not pods:
            return "scaling"
        # If any pod is being deleted, surface that first — admin cancel
        # produces this state for a few seconds.
        for pod in pods:
            if _read_attr(pod, ("metadata", "deletion_timestamp")) is not None:
                return "terminating"
        # Single replica → pick the (only) pod's phase.
        phase = _read_attr(pods[0], ("status", "phase"))
        if phase == "Running":
            return "running"
        return "pending"

    def start_and_wait_healthy(
        self, *, timeout: int, should_abort: Callable[[], bool] | None = None
    ) -> None:
        """Scale to 1 and block until matchzy answers ``status`` over RCON.

        Raises ``TimeoutError`` if the Pod never reports Ready, ``RconError``
        if matchzy doesn't respond before ``timeout`` elapses, or
        ``LaunchAborted`` if ``should_abort()`` returns true on any wait
        iteration. The worker wires ``should_abort`` to "the lobby left
        in_progress" so an admin cancel mid-launch unblocks this wait in
        ≤ one poll cycle instead of grinding the full ``timeout`` against
        a Deployment that cancel just scaled back to 0.
        """
        self._patch_scale(1)

        deadline = time.monotonic() + timeout

        # Phase 1: Deployment.status.ready_replicas ≥ 1
        while True:
            _check_abort(should_abort)
            if time.monotonic() > deadline:
                raise TimeoutError("cs2-server pod did not become Ready in time")
            dep = self.apps_v1.read_namespaced_deployment(
                name=self.deployment_name,
                namespace=self.namespace,
            )
            ready = _read_int_attr(dep, ("status", "ready_replicas"), default=0)
            if ready >= 1:
                break
            self._do_sleep(2.0)

        # Phase 2: RCON port accepts a TCP connection.
        while True:
            _check_abort(should_abort)
            if time.monotonic() > deadline:
                raise TimeoutError("cs2-server RCON did not accept connections in time")
            if self._rcon_port_open():
                break
            self._do_sleep(2.0)

        # Phase 3: ``status`` RCON returns something matchzy-shaped.
        # We don't parse the response — any non-error reply means
        # matchzy is loaded and answering.
        while True:
            _check_abort(should_abort)
            if time.monotonic() > deadline:
                raise RconError("matchzy did not answer RCON status in time")
            try:
                with RconClient(self.rcon_host, self.rcon_port, self.rcon_password) as c:
                    c.exec("status")
                break
            except (RconError, OSError) as e:
                log.debug("cs2-server status RCON not ready yet: %s", e)
                self._do_sleep(2.0)

    def stop(self) -> None:
        """Scale the Deployment to 0. Idempotent — no-op if already at 0."""
        self._patch_scale(0)

    # ---------- internals ----------

    def _patch_scale(self, replicas: int) -> None:
        body = {"spec": {"replicas": replicas}}
        self.apps_v1.patch_namespaced_deployment_scale(
            name=self.deployment_name,
            namespace=self.namespace,
            body=body,
        )

    def _list_pods(self) -> list[object]:
        # The cs2-server Deployment uses the standard
        # ``app.kubernetes.io/name=cs2-server`` selector (see
        # dev/k8s/cs2-server.yaml). Be defensive: if the label-selector
        # call fails, return [] and let status() fall back to "scaling".
        try:
            resp = self.core_v1.list_namespaced_pod(
                namespace=self.namespace,
                label_selector=f"app.kubernetes.io/name={self.deployment_name}",
            )
        except Exception as e:  # pragma: no cover — depends on cluster reachability
            log.warning("cs2-server pod list failed: %s", e)
            return []
        items = _read_attr(resp, ("items",), default=[])
        if not items:
            return []
        if isinstance(items, list):
            return items
        if isinstance(items, tuple):
            return list(items)
        return []

    def _rcon_port_open(self) -> bool:
        try:
            with socket.create_connection((self.rcon_host, self.rcon_port), timeout=2.0):
                return True
        except OSError:
            return False


def build_default() -> ServerLifecycle:
    """Build a ``ServerLifecycle`` using in-cluster config + project settings.

    Imported lazily to keep ``app.settings`` and the kubernetes client
    out of the import path of pure-test modules. The api Pod calls this
    on first inhouse-route hit.
    """
    from kubernetes import client, config

    from app.settings import get_settings

    settings = get_settings()
    # ``load_incluster_config()`` reads
    # /var/run/secrets/kubernetes.io/serviceaccount/{token,ca.crt} +
    # the KUBERNETES_SERVICE_HOST env var. Production-only path; tests
    # construct ``ServerLifecycle`` directly with mocks.
    config.load_incluster_config()
    return ServerLifecycle(
        namespace=settings.cs2_namespace,
        deployment_name=settings.cs2_deployment_name,
        rcon_host=settings.cs2_rcon_service_host,
        rcon_port=settings.cs2_rcon_port,
        rcon_password=settings.cs2_rcon_password,
        apps_v1=client.AppsV1Api(),
        core_v1=client.CoreV1Api(),
    )


def _check_abort(should_abort: Callable[[], bool] | None) -> None:
    """Raise ``LaunchAborted`` if the abort predicate is wired and tripped.

    Called from a worker thread (``asyncio.to_thread``); the predicate is
    typically ``asyncio.Event.is_set`` — a plain bool read that is safe to
    call off the event loop.
    """
    if should_abort is not None and should_abort():
        raise LaunchAborted("launch aborted: lobby no longer in flight")


def _read_attr(obj: object, path: tuple[str, ...], default: object = None) -> object:
    """Read a dotted attribute path from a kubernetes-client model OR dict.

    The kubernetes client returns model objects with snake_case attrs
    (``status.ready_replicas``); tests pass plain dicts. Walk either.
    """
    cur: object = obj
    for part in path:
        if cur is None:
            return default
        if isinstance(cur, dict):
            cur = cur.get(part, None)
        else:
            cur = getattr(cur, part, None)
    return cur if cur is not None else default


def _read_int_attr(obj: object, path: tuple[str, ...], *, default: int) -> int:
    v = _read_attr(obj, path, default=default)
    if isinstance(v, bool):  # bool is an int subclass — exclude.
        return default
    if isinstance(v, int):
        return v
    return default


__all__ = ["ServerLifecycle", "PodStatus", "LaunchAborted", "build_default"]
