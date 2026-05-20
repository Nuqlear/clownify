"""Thin async client for the Steam Web API.

Used for:

* `GetPlayerSummaries` — display name + avatar for any SteamID.
* `GetPlayerBans` — VAC ban status (for the csdm-style ban tracker panel).
* `ResolveVanityURL` — turn `https://steamcommunity.com/id/foo` into a SteamID
  when the admin adds a friend by profile URL instead of raw ID.

All calls use the admin's `STEAM_WEB_API_KEY`. Rate limits at our scale are
not a concern (a few thousand calls/day max).
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any

import httpx

from app.settings import get_settings

_VANITY_RE = re.compile(r"^https?://steamcommunity\.com/id/([^/?#]+)/?")
_PROFILE_ID_RE = re.compile(r"^https?://steamcommunity\.com/profiles/(\d{17})/?")


class SteamAPIError(RuntimeError):
    """Raised when a Steam Web API call returns an unexpected response."""


async def get_player_summaries(
    steam_ids: list[int], *, http_client: httpx.AsyncClient | None = None
) -> dict[int, dict[str, Any]]:
    """Return {steam_id -> summary dict} for the given SteamIDs.

    Up to 100 IDs per call (Valve's limit). Missing IDs simply don't appear
    in the result.
    """
    if not steam_ids:
        return {}

    api_key = get_settings().steam_web_api_key
    url = "https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v0002/"
    params = {"key": api_key, "steamids": ",".join(str(i) for i in steam_ids)}

    data = await _get_json(url, params, http_client)
    players = data.get("response", {}).get("players", [])
    return {int(p["steamid"]): p for p in players}


async def get_player_bans(
    steam_ids: list[int], *, http_client: httpx.AsyncClient | None = None
) -> dict[int, dict[str, Any]]:
    """Return {steam_id -> ban dict} for the given SteamIDs.

    Used to populate the cached `players.vac_status` field.
    """
    if not steam_ids:
        return {}

    api_key = get_settings().steam_web_api_key
    url = "https://api.steampowered.com/ISteamUser/GetPlayerBans/v1/"
    params = {"key": api_key, "steamids": ",".join(str(i) for i in steam_ids)}

    data = await _get_json(url, params, http_client)
    players = data.get("players", [])
    return {int(p["SteamId"]): p for p in players}


async def resolve_steam_id(
    steam_id_or_url: str, *, http_client: httpx.AsyncClient | None = None
) -> int:
    """Resolve a SteamID64 from raw input.

    Accepts:
      - a bare SteamID64 string ("76561198000000000")
      - a profile URL ("https://steamcommunity.com/profiles/76561.../")
      - a vanity URL ("https://steamcommunity.com/id/yourname/")

    Raises `ValueError` if it can't parse the input or vanity lookup fails.
    """
    stripped = steam_id_or_url.strip()

    # Bare SteamID64?
    if stripped.isdigit() and len(stripped) == 17:
        return int(stripped)

    # /profiles/<id>/?
    m = _PROFILE_ID_RE.match(stripped)
    if m:
        return int(m.group(1))

    # /id/<vanity>/?
    m = _VANITY_RE.match(stripped)
    if m:
        vanity = urllib.parse.unquote(m.group(1))
        return await _resolve_vanity(vanity, http_client)

    # Bare vanity name (admin types just "yourname")
    if re.match(r"^[A-Za-z0-9_-]+$", stripped):
        return await _resolve_vanity(stripped, http_client)

    raise ValueError(f"could not parse {steam_id_or_url!r} as a SteamID or profile URL")


async def _resolve_vanity(vanity: str, http_client: httpx.AsyncClient | None) -> int:
    api_key = get_settings().steam_web_api_key
    url = "https://api.steampowered.com/ISteamUser/ResolveVanityURL/v0001/"
    data = await _get_json(url, {"key": api_key, "vanityurl": vanity}, http_client)
    body = data.get("response", {})
    if body.get("success") == 1 and "steamid" in body:
        return int(body["steamid"])
    raise ValueError(f"vanity URL {vanity!r} did not resolve to a SteamID")


async def _get_json(
    url: str, params: dict[str, str], http_client: httpx.AsyncClient | None
) -> dict[str, Any]:
    if http_client is not None:
        resp = await http_client.get(url, params=params)
    else:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, params=params)

    if resp.status_code != 200:
        raise SteamAPIError(f"Steam API {url} returned HTTP {resp.status_code}: {resp.text[:200]}")
    return resp.json()


__all__ = [
    "SteamAPIError",
    "get_player_summaries",
    "get_player_bans",
    "resolve_steam_id",
]
