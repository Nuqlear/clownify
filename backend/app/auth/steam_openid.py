"""Steam OpenID 2.0 sign-in.

We hand-roll the protocol because the Steam-side surface is small (one IdP,
stateless, signed responses) and the popular Python OpenID libraries pull in
machinery we don't need (session stores, discovery caching, OpenID 1.x).

Two functions:

* `build_login_url(return_to, realm)` — produces the URL we redirect the user
  to. Steam authenticates them and bounces them back to `return_to` with a
  bunch of `openid.*` query params.

* `verify_callback(query_params)` — re-POSTs those params back to Steam with
  `openid.mode=check_authentication`. If Steam responds with
  `is_valid:true`, we know the response was genuinely signed by Steam and we
  can trust the `openid.claimed_id` SteamID URL.
"""

from __future__ import annotations

import re
import urllib.parse

import httpx

STEAM_OPENID_ENDPOINT = "https://steamcommunity.com/openid/login"
STEAM_OPENID_NS = "http://specs.openid.net/auth/2.0"
STEAM_OPENID_IDENTIFIER = "http://specs.openid.net/auth/2.0/identifier_select"

# SteamID64s are 17-digit decimal integers like 76561198000000000.
_CLAIMED_ID_RE = re.compile(r"^https?://steamcommunity\.com/openid/id/(\d{17})$")


def build_login_url(return_to: str, realm: str) -> str:
    """Compute the URL to redirect a sign-in attempt to.

    `return_to` is where Steam will bounce the user back after sign-in.
    `realm` is the base URL of our app (Steam validates that `return_to`
    falls within `realm`).
    """
    params = {
        "openid.ns": STEAM_OPENID_NS,
        "openid.mode": "checkid_setup",
        "openid.return_to": return_to,
        "openid.realm": realm,
        "openid.identity": STEAM_OPENID_IDENTIFIER,
        "openid.claimed_id": STEAM_OPENID_IDENTIFIER,
    }
    return f"{STEAM_OPENID_ENDPOINT}?{urllib.parse.urlencode(params)}"


async def verify_callback(
    query_params: dict[str, str],
    *,
    http_client: httpx.AsyncClient | None = None,
) -> int | None:
    """Verify an OpenID return and return SteamID64 if valid, else None.

    `query_params` is the raw set of `openid.*` parameters Steam attached to
    its redirect to our callback. We re-POST them to Steam with
    `openid.mode=check_authentication` and trust the result only if Steam
    responds with a body containing `is_valid:true`.
    """
    claimed_id = query_params.get("openid.claimed_id", "")
    match = _CLAIMED_ID_RE.match(claimed_id)
    if not match:
        return None

    # Steam's check_authentication is an exact replay of the original params
    # with only `openid.mode` swapped. Anything else and it returns invalid.
    verify_params = dict(query_params)
    verify_params["openid.mode"] = "check_authentication"

    if http_client is not None:
        resp = await http_client.post(STEAM_OPENID_ENDPOINT, data=verify_params)
    else:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(STEAM_OPENID_ENDPOINT, data=verify_params)

    if "is_valid:true" not in resp.text:
        return None

    return int(match.group(1))


__all__ = ["build_login_url", "verify_callback", "STEAM_OPENID_ENDPOINT"]
