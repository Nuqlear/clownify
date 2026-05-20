"""Demo downloader: mock the Valve CDN and verify the disk side effects."""

from __future__ import annotations

import bz2
from pathlib import Path

import httpx
import pytest

from app.ingest import downloader


@pytest.fixture
def archive_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("DEMO_ARCHIVE_PATH", str(tmp_path))
    from app import settings as settings_module

    settings_module.get_settings.cache_clear()
    return tmp_path


def _random_compressible(size: int = 4096, seed: int = 42) -> bytes:
    """Return `size` bytes of pseudo-random data.

    Random bytes don't compress, so the resulting `.dem.bz2` is comfortably
    above the downloader's 1 KB sanity-check floor.
    """
    import random as _r

    rng = _r.Random(seed)
    return bytes(rng.randrange(256) for _ in range(size))


@pytest.mark.asyncio
async def test_download_writes_both_files(archive_dir: Path) -> None:
    plaintext = _random_compressible(4096)
    compressed = bz2.compress(plaintext)

    def handler(req: httpx.Request) -> httpx.Response:
        assert str(req.url) == "https://cdn.example.com/match-123.dem.bz2"
        return httpx.Response(200, content=compressed)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        path_cz, path_dz = await downloader.download_demo(
            steam_match_id=123,
            demo_url="https://cdn.example.com/match-123.dem.bz2",
            http_client=client,
        )

    assert path_cz == archive_dir / "123.dem.bz2"
    assert path_dz == archive_dir / "123.dem"
    assert path_cz.read_bytes() == compressed
    assert path_dz.read_bytes() == plaintext


@pytest.mark.asyncio
async def test_download_idempotent_when_compressed_present(archive_dir: Path) -> None:
    """Second download attempt should re-use the on-disk compressed file."""
    plaintext = _random_compressible(4096, seed=99)
    compressed = bz2.compress(plaintext)
    (archive_dir / "999.dem.bz2").write_bytes(compressed)

    # The mock should NOT be hit because the compressed file already exists.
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
    assert (archive_dir / "999.dem").read_bytes() == plaintext


@pytest.mark.asyncio
async def test_download_raises_on_http_error(archive_dir: Path) -> None:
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
async def test_download_rejects_tiny_body(archive_dir: Path) -> None:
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
