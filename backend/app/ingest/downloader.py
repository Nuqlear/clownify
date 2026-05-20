"""Demo file downloader.

Downloads `.dem.bz2` from Valve's CDN, decompresses to `.dem`, and stores
both copies under `DEMO_ARCHIVE_PATH/<match_id>.{dem.bz2,dem}`. Pure I/O —
no Steam, no GC — so this layer is straightforward to unit-test with httpx
mocks.
"""

from __future__ import annotations

import asyncio
import bz2
import logging
from pathlib import Path

import httpx

from app.settings import get_settings

log = logging.getLogger(__name__)


class DownloadError(RuntimeError):
    """Raised on a non-recoverable demo download failure."""


async def download_demo(
    *,
    steam_match_id: int,
    demo_url: str,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[Path, Path]:
    """Download a demo from Valve, decompress, and return both paths.

    Returns ``(path_compressed, path_decompressed)``. If the compressed file
    already exists on disk, the download is skipped and only decompression
    runs (idempotent).
    """
    archive_root = Path(get_settings().demo_archive_path)
    archive_root.mkdir(parents=True, exist_ok=True)

    path_compressed = archive_root / f"{steam_match_id}.dem.bz2"
    path_decompressed = archive_root / f"{steam_match_id}.dem"

    if not path_compressed.exists():
        log.info("downloading demo for match=%s", steam_match_id)
        if http_client is not None:
            data = await _fetch(http_client, demo_url)
        else:
            async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
                data = await _fetch(client, demo_url)
        path_compressed.write_bytes(data)
    else:
        log.debug("compressed demo already present for match=%s; skipping download", steam_match_id)

    if not path_decompressed.exists():
        await asyncio.to_thread(_decompress, path_compressed, path_decompressed)

    return path_compressed, path_decompressed


async def _fetch(client: httpx.AsyncClient, url: str) -> bytes:
    response = await client.get(url)
    if response.status_code != 200:
        raise DownloadError(f"GET {url} → HTTP {response.status_code}")
    body = response.content
    if not body or len(body) < 1024:
        # Demos are at least tens of KB even for the shortest matches.
        raise DownloadError(f"GET {url} returned suspiciously small body ({len(body)} bytes)")
    return body


def _decompress(src: Path, dst: Path) -> None:
    with bz2.open(src, "rb") as zf, open(dst, "wb") as out:
        # Stream in modest chunks rather than slurping the whole demo into RAM.
        while True:
            chunk = zf.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)


__all__ = ["DownloadError", "download_demo"]
