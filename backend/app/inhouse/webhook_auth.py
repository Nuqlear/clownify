"""Static-token verification for matchzy → backend webhooks.

matchzy 0.8.15 does not sign request bodies. The only auth contract it
exposes for outbound webhooks is a single static HTTP header KV pair,
configured via cvars (separate for events vs demo upload):

    matchzy_remote_log_header_key   / matchzy_remote_log_header_value
    matchzy_demo_upload_header_key  / matchzy_demo_upload_header_value

We funnel both event and demo webhooks through the same header name
(``X-Matchzy-Auth``) carrying the shared ``MATCHZY_WEBHOOK_SECRET``;
the matchzy-config endpoint sets the four cvars for the inbound
lobby. The handler does a constant-time compare against the same env
secret. The api Service is cluster-internal only, so a static token
behind a k8s Secret matches what the original HMAC design tried to
achieve.
"""

from __future__ import annotations

import hmac

AUTH_HEADER = "X-Matchzy-Auth"


class WebhookAuthError(Exception):
    """Raised when webhook auth fails. The FastAPI handler maps this to 401."""


def verify(
    *,
    provided_token: str | None,
    secret: str,
) -> None:
    """Raise ``WebhookAuthError`` on any auth failure, otherwise return None.

    ``provided_token`` is the value of the ``X-Matchzy-Auth`` header on
    the inbound request. Both sides must be non-empty; comparison is
    constant-time.
    """
    if not secret:
        raise WebhookAuthError("webhook secret is not configured")
    if not provided_token:
        raise WebhookAuthError("missing auth header")
    if not hmac.compare_digest(provided_token, secret):
        raise WebhookAuthError("token mismatch")


__all__ = [
    "WebhookAuthError",
    "verify",
    "AUTH_HEADER",
]
