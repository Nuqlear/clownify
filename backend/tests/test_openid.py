"""Steam OpenID URL building + callback verification."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.auth import steam_openid


def test_build_login_url_has_required_params() -> None:
    url = steam_openid.build_login_url(
        return_to="http://localhost:5173/api/auth/steam/callback",
        realm="http://localhost:5173",
    )

    parsed = urlparse(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "steamcommunity.com"
    assert parsed.path == "/openid/login"

    qs = parse_qs(parsed.query)
    assert qs["openid.ns"] == ["http://specs.openid.net/auth/2.0"]
    assert qs["openid.mode"] == ["checkid_setup"]
    assert qs["openid.return_to"] == ["http://localhost:5173/api/auth/steam/callback"]
    assert qs["openid.realm"] == ["http://localhost:5173"]
    assert qs["openid.identity"] == ["http://specs.openid.net/auth/2.0/identifier_select"]
    assert qs["openid.claimed_id"] == ["http://specs.openid.net/auth/2.0/identifier_select"]


@pytest.mark.asyncio
async def test_verify_callback_happy_path() -> None:
    """When Steam returns is_valid:true, we extract the SteamID."""

    def handler(req: httpx.Request) -> httpx.Response:
        # Steam's check_authentication body is a key:value newline list.
        return httpx.Response(200, text="ns:http://specs.openid.net/auth/2.0\nis_valid:true\n")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        steam_id = await steam_openid.verify_callback(
            {
                "openid.claimed_id": "https://steamcommunity.com/openid/id/76561198000000001",
                "openid.mode": "id_res",
                "openid.sig": "ignored-by-the-mock",
            },
            http_client=client,
        )

    assert steam_id == 76561198000000001


@pytest.mark.asyncio
async def test_verify_callback_rejects_invalid_signature() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="is_valid:false\n")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        steam_id = await steam_openid.verify_callback(
            {
                "openid.claimed_id": "https://steamcommunity.com/openid/id/76561198000000001",
                "openid.mode": "id_res",
            },
            http_client=client,
        )

    assert steam_id is None


@pytest.mark.asyncio
async def test_verify_callback_rejects_bogus_claimed_id() -> None:
    """A claimed_id that doesn't match the Steam URL pattern is rejected outright.

    The check happens before any HTTP call, so no mock is needed.
    """
    steam_id = await steam_openid.verify_callback({"openid.claimed_id": "not a steam url"})
    assert steam_id is None
