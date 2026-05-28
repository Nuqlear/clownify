"""Steam Web API chain walker (GetNextMatchSharingCode)."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from app.ingest import web_api


def _mock(handler_fn):
    return httpx.MockTransport(handler_fn)


@pytest.mark.asyncio
async def test_get_next_share_code_returns_next() -> None:
    captured: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured["params"] = parse_qs(req.url.query.decode())
        return httpx.Response(
            200, json={"result": {"nextcode": "CSGO-NEW00-AAAAA-AAAAA-AAAAA-AAAAA"}}
        )

    async with httpx.AsyncClient(transport=_mock(handler)) as client:
        result = await web_api.get_next_share_code(
            steam_id=76561198000000001,
            auth_code="ABCD-EFGHI-JKLM",
            known_share_code="CSGO-OLD00-AAAAA-AAAAA-AAAAA-AAAAA",
            http_client=client,
        )

    assert result == "CSGO-NEW00-AAAAA-AAAAA-AAAAA-AAAAA"
    assert captured["params"]["steamid"] == ["76561198000000001"]
    assert captured["params"]["steamidkey"] == ["ABCD-EFGHI-JKLM"]
    assert captured["params"]["knowncode"] == ["CSGO-OLD00-AAAAA-AAAAA-AAAAA-AAAAA"]


@pytest.mark.asyncio
async def test_get_next_share_code_returns_none_for_n_slash_a() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"result": {"nextcode": "n/a"}})

    async with httpx.AsyncClient(transport=_mock(handler)) as client:
        result = await web_api.get_next_share_code(
            steam_id=1,
            auth_code="X-Y-Z",
            known_share_code="CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
            http_client=client,
        )
    assert result is None


@pytest.mark.asyncio
async def test_get_next_share_code_accepts_202_with_n_slash_a() -> None:
    """Valve returns 202 (not 200) when the chain has caught up — same body."""

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(202, json={"result": {"nextcode": "n/a"}})

    async with httpx.AsyncClient(transport=_mock(handler)) as client:
        result = await web_api.get_next_share_code(
            steam_id=1,
            auth_code="X-Y-Z",
            known_share_code="CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
            http_client=client,
        )
    assert result is None


@pytest.mark.asyncio
async def test_412_maps_to_auth_code_rejected_error() -> None:
    """Valve returns 412 when the steamidkey (auth code) is invalid/revoked."""

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(412, text="invalid steamidkey")

    async with httpx.AsyncClient(transport=_mock(handler)) as client:
        with pytest.raises(web_api.WebAPIError, match="steamidkey rejected"):
            await web_api.get_next_share_code(
                steam_id=1,
                auth_code="bad",
                known_share_code="CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
                http_client=client,
            )


@pytest.mark.asyncio
async def test_iter_chain_yields_then_stops() -> None:
    """Chain walk emits each new share code, stopping at the n/a sentinel."""
    responses = iter(
        [
            {"result": {"nextcode": "CSGO-AAAAA-AAAAA-AAAAA-AAAAA-AAAAA"}},
            {"result": {"nextcode": "CSGO-BBBBB-BBBBB-BBBBB-BBBBB-BBBBB"}},
            {"result": {"nextcode": "n/a"}},
        ]
    )

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=next(responses))

    # Patch out the inter-request sleep so tests don't take 4.5s.
    web_api.MIN_DELAY_BETWEEN_REQUESTS_SECONDS = 0

    async with httpx.AsyncClient(transport=_mock(handler)) as client:
        codes = []
        async for code in web_api.iter_chain(
            steam_id=1,
            auth_code="X-Y-Z",
            known_share_code="CSGO-OLD00-AAAAA-AAAAA-AAAAA-AAAAA",
            http_client=client,
        ):
            codes.append(code)

    assert codes == [
        "CSGO-AAAAA-AAAAA-AAAAA-AAAAA-AAAAA",
        "CSGO-BBBBB-BBBBB-BBBBB-BBBBB-BBBBB",
    ]
