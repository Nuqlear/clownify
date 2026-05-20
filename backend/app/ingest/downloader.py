"""Demo file downloader.

Downloads ``.dem.bz2`` from Valve's CDN and uploads both the compressed
archive and the decompressed demo into the S3 demo bucket. Pure I/O — no
Steam, no GC — so this layer is straightforward to unit-test with httpx
+ moto mocks.

Idempotency: if the compressed object already exists in S3, the Valve
download is skipped; if the decompressed object already exists, the
bz2 step is skipped. So re-running ``download_demo`` for an already-archived
match is essentially a HEAD-only no-op.
"""

from __future__ import annotations

import asyncio
import bz2
import logging

import httpx

from app.settings import get_settings
from app.storage import (
    compressed_key,
    decompressed_key,
    ensure_bucket,
    object_exists,
    s3_client,
)

log = logging.getLogger(__name__)


class DownloadError(RuntimeError):
    """Raised on a non-recoverable demo download failure."""


async def download_demo(
    *,
    steam_match_id: int,
    demo_url: str,
    http_client: httpx.AsyncClient | None = None,
) -> None:
    """Fetch a demo from Valve, decompress, and persist both forms to S3."""
    bucket = get_settings().s3_bucket
    c_key = compressed_key(steam_match_id)
    d_key = decompressed_key(steam_match_id)

    async with s3_client() as s3:
        await ensure_bucket(s3, bucket)

        compressed_bytes: bytes | None = None

        if not await object_exists(s3, bucket, c_key):
            log.info("downloading demo for match=%s", steam_match_id)
            if http_client is not None:
                compressed_bytes = await _fetch(http_client, demo_url)
            else:
                async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
                    compressed_bytes = await _fetch(client, demo_url)
            await s3.put_object(Bucket=bucket, Key=c_key, Body=compressed_bytes)  # type: ignore[attr-defined]
        else:
            log.debug("compressed demo already in S3 for match=%s; skipping fetch", steam_match_id)

        if not await object_exists(s3, bucket, d_key):
            if compressed_bytes is None:
                obj = await s3.get_object(Bucket=bucket, Key=c_key)  # type: ignore[attr-defined]
                compressed_bytes = await obj["Body"].read()
            decompressed = await asyncio.to_thread(bz2.decompress, compressed_bytes)
            await s3.put_object(Bucket=bucket, Key=d_key, Body=decompressed)  # type: ignore[attr-defined]
        else:
            log.debug(
                "decompressed demo already in S3 for match=%s; skipping decompress",
                steam_match_id,
            )


async def _fetch(client: httpx.AsyncClient, url: str) -> bytes:
    response = await client.get(url)
    if response.status_code != 200:
        raise DownloadError(f"GET {url} → HTTP {response.status_code}")
    body = response.content
    if not body or len(body) < 1024:
        # Demos are at least tens of KB even for the shortest matches.
        raise DownloadError(f"GET {url} returned suspiciously small body ({len(body)} bytes)")
    return body


__all__ = ["DownloadError", "download_demo"]
