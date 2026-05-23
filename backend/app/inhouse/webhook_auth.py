"""HMAC-SHA256 verification for matchzy → backend webhooks.

Design D5. Canonical string:

    f"{timestamp}.{raw_request_body_bytes}"

Headers:

    X-Matchzy-Signature: sha256=<hex digest>
    X-Matchzy-Timestamp: <unix seconds>

Reject conditions:

* Either header missing / malformed.
* Timestamp older than ``MAX_AGE_SECONDS`` (replay protection).
* Computed HMAC ≠ header value (constant-time compare).

Note: matchzy upstream may not emit these exact headers natively. The
cs2-server image ships a small adapter (or matchzy is configured per
its docs) to produce this contract — see ``cs2-server/README.md``.
"""

from __future__ import annotations

import hashlib
import hmac
import time

MAX_AGE_SECONDS = 300
SIGNATURE_HEADER = "X-Matchzy-Signature"
TIMESTAMP_HEADER = "X-Matchzy-Timestamp"


class WebhookAuthError(Exception):
    """Raised when webhook auth fails. The FastAPI handler maps this to 401."""


def verify(
    *,
    body: bytes,
    signature_header: str | None,
    timestamp_header: str | None,
    secret: str,
    now_unix: int | None = None,
    max_age_seconds: int = MAX_AGE_SECONDS,
) -> None:
    """Raise ``WebhookAuthError`` on any auth failure, otherwise return None.

    ``now_unix`` is parameterised for tests; production should pass
    ``None`` so the function reads ``time.time()`` directly.
    """
    if not secret:
        raise WebhookAuthError("webhook secret is not configured")
    if not signature_header or not timestamp_header:
        raise WebhookAuthError("missing signature or timestamp header")

    try:
        ts = int(timestamp_header)
    except ValueError as e:
        raise WebhookAuthError("malformed timestamp header") from e

    now = now_unix if now_unix is not None else int(time.time())
    if abs(now - ts) > max_age_seconds:
        raise WebhookAuthError("timestamp outside allowed window")

    if not signature_header.startswith("sha256="):
        raise WebhookAuthError("malformed signature header")
    provided_hex = signature_header[len("sha256=") :].strip()
    if not provided_hex:
        raise WebhookAuthError("empty signature")

    canonical = f"{ts}.".encode("utf-8") + body
    expected = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, provided_hex):
        raise WebhookAuthError("signature mismatch")


__all__ = [
    "WebhookAuthError",
    "verify",
    "SIGNATURE_HEADER",
    "TIMESTAMP_HEADER",
    "MAX_AGE_SECONDS",
]
