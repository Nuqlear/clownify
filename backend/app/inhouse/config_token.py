"""Per-lobby HMAC token for the matchzy ``matchzy_loadmatch_url`` fetch.

Design D4. After RCON-ing ``matchzy_loadmatch_url <signed-url>`` against
the cs2-server, matchzy fetches the JSON config from the api Pod over
the cluster network. We sign the request URL with this short-lived
token so a casual misconfiguration or a stray Pod can't pull arbitrary
lobby configs.

Token format (HMAC-SHA256, hex digest):

    payload = f"{lobby_id}.{expires_unix}"
    sig     = hex(HMAC(secret, payload))
    token   = f"{expires_unix}.{sig}"

This keeps the lobby id out of the token body itself — the verifier
takes the lobby id from the URL path, the expiry from the token, and
HMACs the pair. A token issued for lobby 17 won't validate against a
request to ``/inhouse/lobbies/18/matchzy-config``.
"""

from __future__ import annotations

import hashlib
import hmac
import time


class ConfigTokenError(Exception):
    """Raised when token verification fails. Caller maps to 401."""


def _payload(lobby_id: int, expires_unix: int) -> bytes:
    return f"{lobby_id}.{expires_unix}".encode("utf-8")


def issue(
    lobby_id: int,
    *,
    secret: str,
    ttl_seconds: int,
    now_unix: int | None = None,
) -> str:
    """Return a token good for ``ttl_seconds`` from now.

    Raises ``ConfigTokenError`` if ``secret`` is empty.
    """
    if not secret:
        raise ConfigTokenError("config token secret is not configured")
    now = now_unix if now_unix is not None else int(time.time())
    expires = now + ttl_seconds
    sig = hmac.new(secret.encode("utf-8"), _payload(lobby_id, expires), hashlib.sha256).hexdigest()
    return f"{expires}.{sig}"


def verify(
    lobby_id: int,
    token: str,
    *,
    secret: str,
    now_unix: int | None = None,
) -> None:
    """Raise ``ConfigTokenError`` if the token isn't valid for ``lobby_id``."""
    if not secret:
        raise ConfigTokenError("config token secret is not configured")
    if not token or "." not in token:
        raise ConfigTokenError("malformed token")
    exp_str, sig_hex = token.split(".", 1)
    try:
        exp = int(exp_str)
    except ValueError as e:
        raise ConfigTokenError("malformed expiry") from e

    now = now_unix if now_unix is not None else int(time.time())
    if now > exp:
        raise ConfigTokenError("token expired")

    expected = hmac.new(secret.encode("utf-8"), _payload(lobby_id, exp), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig_hex):
        raise ConfigTokenError("signature mismatch")


__all__ = ["ConfigTokenError", "issue", "verify"]
