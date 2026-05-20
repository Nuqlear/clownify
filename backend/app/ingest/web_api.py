"""Steam Web API client for the share-code chain walk.

This is the half of ingest that does NOT need the Game Coordinator. Given
a friend's `(steam_id, auth_code, known_share_code)`, the `GetNextMatchSharingCode`
endpoint returns the next share code in the user's match history — or the
string ``"n/a"`` when the chain ends.

We use the admin's `STEAM_WEB_API_KEY` (the same one we use for
`GetPlayerSummaries`); no Steam login is required for this call.

Reference: cs-demo-downloader (claabs/cs-demo-downloader) which uses this
same approach in production.
"""

from __future__ import annotations

import logging
from typing import AsyncIterator

import httpx

from app.settings import get_settings

log = logging.getLogger(__name__)

ENDPOINT = "https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1"

# Valve doesn't publish a rate limit for this endpoint, but cs-demo-downloader
# in production paces at 1 request / 1500 ms. We do the same.
MIN_DELAY_BETWEEN_REQUESTS_SECONDS = 1.5

# Per-friend per-tick safety cap: if a chain genuinely has more than this
# many matches, something is very wrong and we'd rather bail than loop forever.
MAX_CHAIN_STEPS = 100


class WebAPIError(RuntimeError):
    """Raised when the Steam Web API returns an unexpected response."""


async def get_next_share_code(
    *,
    steam_id: int,
    auth_code: str,
    known_share_code: str,
    http_client: httpx.AsyncClient | None = None,
) -> str | None:
    """Return the next share code after `known_share_code`, or None if chain end.

    A response of ``"n/a"`` (the literal string Valve returns) is mapped to
    ``None`` for caller convenience. Valve uses HTTP 202 (not 200) when the
    chain has caught up — same body shape, just signalling "no new content
    yet" — so any 2xx with a well-formed body is accepted. Any non-2xx
    response or missing field raises `WebAPIError`.
    """
    params = {
        "key": get_settings().steam_web_api_key,
        "steamid": str(steam_id),
        "steamidkey": auth_code,
        "knowncode": known_share_code,
    }

    if http_client is not None:
        resp = await http_client.get(ENDPOINT, params=params)
    else:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(ENDPOINT, params=params)

    if resp.status_code == 412:
        # Valve returns 412 on bad auth-code-key. Most useful failure mode
        # to flag distinctly so the admin can see "this friend's auth code
        # was rejected, ask them to regenerate."
        raise WebAPIError(
            f"steamidkey rejected by Valve for steam_id={steam_id} "
            "(probably an invalid or revoked auth code)"
        )
    if not 200 <= resp.status_code < 300:
        raise WebAPIError(f"HTTP {resp.status_code} from Valve: {resp.text[:200]}")

    body = resp.json()
    result = body.get("result", {})
    nextcode = result.get("nextcode")
    if nextcode is None:
        raise WebAPIError(f"unexpected Valve response shape: {body}")
    if nextcode == "n/a":
        return None
    return nextcode


async def iter_chain(
    *,
    steam_id: int,
    auth_code: str,
    known_share_code: str,
    http_client: httpx.AsyncClient | None = None,
) -> AsyncIterator[str]:
    """Yield every share code newer than `known_share_code`, in order.

    Stops when Valve returns ``n/a``. Throws `WebAPIError` on auth-code
    rejection or unexpected responses; the caller wraps that in poll_log.
    """
    import asyncio

    current = known_share_code
    for _ in range(MAX_CHAIN_STEPS):
        next_code = await get_next_share_code(
            steam_id=steam_id,
            auth_code=auth_code,
            known_share_code=current,
            http_client=http_client,
        )
        if next_code is None:
            return
        yield next_code
        current = next_code
        await asyncio.sleep(MIN_DELAY_BETWEEN_REQUESTS_SECONDS)
    log.warning(
        "iter_chain hit MAX_CHAIN_STEPS=%s for steam_id=%s; bailing out",
        MAX_CHAIN_STEPS,
        steam_id,
    )


__all__ = ["WebAPIError", "get_next_share_code", "iter_chain", "MAX_CHAIN_STEPS"]
