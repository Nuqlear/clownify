"""HTTP client for the gc-bridge Node sidecar.

The gc-bridge service does the dirty work of speaking the Steam Game
Coordinator protocol — login as the throwaway bot, launch CS2 game
presence, then exchange GC messages to convert share codes into demo URLs.

Our Python side only talks to it over HTTP. If the gc-bridge service is
restarted or relogins, the Python side is unaffected.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from app.settings import get_settings

log = logging.getLogger(__name__)


class GCBridgeError(RuntimeError):
    """Any non-recoverable failure talking to gc-bridge."""


@dataclass
class MatchInfo:
    match_id: int
    share_code: str
    demo_url: str | None
    played_at_unix: int | None
    map: str | None
    # gc-bridge values: "wingman" | "unknown" | None (ranked 5v5). The parser
    # refines None → "premier" / "competitive" by reading the demo's
    # CCSPlayerController.m_iCompetitiveRankType after download.
    match_type: str | None


async def get_match_info(
    share_code: str,
    *,
    http_client: httpx.AsyncClient | None = None,
    timeout: float = 60.0,
) -> MatchInfo | None:
    """Ask gc-bridge for full match info for a share code.

    Returns None if gc-bridge returns 404 (share code not resolvable, e.g.
    expired); raises GCBridgeError for any other failure.
    """
    url = get_settings().gc_bridge_url.rstrip("/") + "/match-info"
    payload = {"share_code": share_code}

    async def _do(client: httpx.AsyncClient) -> MatchInfo | None:
        resp = await client.post(url, json=payload, timeout=timeout)
        if resp.status_code == 404:
            log.warning("gc-bridge 404 for share_code=%s", share_code)
            return None
        if resp.status_code == 503:
            raise GCBridgeError("gc-bridge reports GC not ready")
        if resp.status_code != 200:
            raise GCBridgeError(f"gc-bridge HTTP {resp.status_code}: {resp.text[:200]}")
        body = resp.json()
        return MatchInfo(
            match_id=int(body["match_id"]),
            share_code=share_code,
            demo_url=body.get("demo_url"),
            played_at_unix=body.get("played_at_unix"),
            map=body.get("map"),
            match_type=body.get("match_type"),
        )

    if http_client is not None:
        return await _do(http_client)
    async with httpx.AsyncClient() as client:
        return await _do(client)


async def health() -> dict:
    """Snapshot of gc-bridge's health for the admin status panel."""
    url = get_settings().gc_bridge_url.rstrip("/") + "/health"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url)
            if resp.status_code == 200:
                return resp.json()
            return {"status": "unhealthy", "http_code": resp.status_code}
    except httpx.HTTPError as e:
        return {"status": "unreachable", "error": str(e)}


__all__ = ["GCBridgeError", "MatchInfo", "get_match_info", "health"]
