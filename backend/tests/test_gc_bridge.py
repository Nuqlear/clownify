"""HTTP client to the gc-bridge sidecar."""

from __future__ import annotations

import httpx
import pytest

from app.ingest import gc_bridge


@pytest.mark.asyncio
async def test_get_match_info_happy_path() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.method == "POST"
        assert req.url.path == "/match-info"
        return httpx.Response(
            200,
            json={
                "match_id": "12345",
                "share_code": "CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
                "demo_url": "https://cdn.example.com/demo.dem.bz2",
                "played_at_unix": 1716120000,
                "map": "de_mirage",
                # gc-bridge returns null for ranked-5v5; parser refines later
                "match_type": None,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        info = await gc_bridge.get_match_info(
            "CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE", http_client=client
        )

    assert info is not None
    assert info.match_id == 12345
    assert info.demo_url == "https://cdn.example.com/demo.dem.bz2"
    assert info.played_at_unix == 1716120000
    assert info.map == "de_mirage"
    assert info.match_type is None


@pytest.mark.asyncio
async def test_get_match_info_returns_none_on_404() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "no match"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        info = await gc_bridge.get_match_info(
            "CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE", http_client=client
        )
    assert info is None


@pytest.mark.asyncio
async def test_get_match_info_raises_on_503() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "gc not ready"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(gc_bridge.GCBridgeError, match="not ready"):
            await gc_bridge.get_match_info(
                "CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE", http_client=client
            )


@pytest.mark.asyncio
async def test_match_type_wingman_is_passed_through() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "match_id": "1",
                "share_code": "CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
                "demo_url": None,
                "played_at_unix": None,
                "map": "de_inferno",
                "match_type": "wingman",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        info = await gc_bridge.get_match_info(
            "CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE", http_client=client
        )
    assert info is not None
    assert info.match_type == "wingman"
