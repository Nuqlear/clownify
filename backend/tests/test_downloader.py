"""Demo downloader: mock the Valve CDN + S3 and verify side effects."""

from __future__ import annotations

import bz2
from typing import AsyncIterator

import aioboto3
import httpx
import pytest
import pytest_asyncio
from moto.server import ThreadedMotoServer

from app.ingest import downloader
from app import storage


@pytest_asyncio.fixture
async def s3(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[object]:
    """Spin up a local moto S3 server, repoint app settings at it, hand back a client."""
    server = ThreadedMotoServer(port=0)
    server.start()
    host, port = server.get_host_and_port()
    endpoint = f"http://{host}:{port}"
    try:
        # Repoint the app at moto and ensure get_settings() reloads.
        monkeypatch.setenv("S3_ENDPOINT_URL", endpoint)
        monkeypatch.setenv("S3_ACCESS_KEY", "test")
        monkeypatch.setenv("S3_SECRET_KEY", "test")
        monkeypatch.setenv("S3_BUCKET", "clownify-demos-test")
        monkeypatch.setenv("S3_REGION", "us-east-1")
        from app import settings as settings_module

        settings_module.get_settings.cache_clear()

        session = aioboto3.Session()
        async with session.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id="test",
            aws_secret_access_key="test",
            region_name="us-east-1",
        ) as client:
            # Prod provisions the bucket out-of-band (downloader no longer
            # creates it at runtime); mirror that in tests.
            await client.create_bucket(Bucket="clownify-demos-test")
            yield client
    finally:
        server.stop()


def _random_compressible(size: int = 4096, seed: int = 42) -> bytes:
    """Return `size` bytes of pseudo-random data.

    Random bytes don't compress, so the resulting `.dem.bz2` is comfortably
    above the downloader's 1 KB sanity-check floor.
    """
    import random as _r

    rng = _r.Random(seed)
    return bytes(rng.randrange(256) for _ in range(size))


@pytest.mark.asyncio
async def test_download_writes_both_objects(s3: object) -> None:
    plaintext = _random_compressible(4096)
    compressed = bz2.compress(plaintext)

    def handler(req: httpx.Request) -> httpx.Response:
        assert str(req.url) == "https://cdn.example.com/match-123.dem.bz2"
        return httpx.Response(200, content=compressed)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await downloader.download_demo(
            steam_match_id=123,
            demo_url="https://cdn.example.com/match-123.dem.bz2",
            http_client=client,
        )

    bucket = "clownify-demos-test"
    cz = await s3.get_object(Bucket=bucket, Key=storage.compressed_key(123))  # type: ignore[attr-defined]
    dz = await s3.get_object(Bucket=bucket, Key=storage.decompressed_key(123))  # type: ignore[attr-defined]
    assert await cz["Body"].read() == compressed
    assert await dz["Body"].read() == plaintext


@pytest.mark.asyncio
async def test_download_idempotent_when_compressed_present(s3: object) -> None:
    """Second download attempt should re-use the on-S3 compressed file."""
    plaintext = _random_compressible(4096, seed=99)
    compressed = bz2.compress(plaintext)
    bucket = "clownify-demos-test"
    await s3.put_object(  # type: ignore[attr-defined]
        Bucket=bucket, Key=storage.compressed_key(999), Body=compressed
    )

    # The mock should NOT be hit because the compressed object already exists.
    call_count = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(200, content=compressed)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await downloader.download_demo(
            steam_match_id=999,
            demo_url="https://cdn.example.com/match-999.dem.bz2",
            http_client=client,
        )
    assert call_count == 0
    dz = await s3.get_object(Bucket=bucket, Key=storage.decompressed_key(999))  # type: ignore[attr-defined]
    assert await dz["Body"].read() == plaintext


@pytest.mark.asyncio
async def test_download_raises_on_http_error(s3: object) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(404, content=b"nope")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(downloader.DownloadError):
            await downloader.download_demo(
                steam_match_id=1,
                demo_url="https://cdn.example.com/missing.dem.bz2",
                http_client=client,
            )


@pytest.mark.asyncio
async def test_download_rejects_tiny_body(s3: object) -> None:
    """Less than ~1 KB is almost certainly Valve serving us an error page."""

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"oops")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(downloader.DownloadError):
            await downloader.download_demo(
                steam_match_id=2,
                demo_url="https://cdn.example.com/tiny.dem.bz2",
                http_client=client,
            )
