"""Demo file downloader.

Downloads ``.dem.bz2`` from Valve's CDN and uploads both the compressed
archive and the decompressed demo into the S3 demo bucket. Pure I/O — no
Steam, no GC — so this layer is straightforward to unit-test with httpx
+ moto mocks.

Idempotency: if the compressed object already exists in S3, the Valve
download is skipped; if the decompressed object already exists, the
bz2 step is skipped. So re-running ``download_demo`` for an already-archived
match is essentially a HEAD-only no-op.

Streaming: HTTP body → compressed tempfile → S3 multipart, then bz2
chunk-decompress → decompressed tempfile → S3 multipart. Peak RAM is the
chunk buffer (~64 KB), not the full demo. Demos are 30-80 MB compressed
/ 150-300 MB decompressed, so the difference compounds with three
parser-worker replicas.
"""

from __future__ import annotations

import asyncio
import bz2
import logging
import os
import tempfile
from typing import Awaitable, Callable

import httpx

from app.settings import get_settings
from app.storage import (
    compressed_key,
    decompressed_key,
    object_exists,
    s3_client,
)

log = logging.getLogger(__name__)


_HTTP_CHUNK_BYTES = 64 * 1024
_BZ2_CHUNK_BYTES = 256 * 1024


class DownloadError(RuntimeError):
    """Raised on a non-recoverable demo download failure."""


async def download_demo(
    *,
    steam_match_id: int,
    demo_url: str,
    http_client: httpx.AsyncClient | None = None,
    on_fetch_attempt: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Fetch a demo from Valve, decompress, and persist both forms to S3.

    ``on_fetch_attempt`` fires once, immediately before the Valve HTTP
    request, so callers can record the attempt (e.g. bump a counter) even
    if the fetch later raises. It is NOT invoked when both S3 objects
    already exist (idempotent no-op path).
    """
    bucket = get_settings().s3_bucket
    c_key = compressed_key(steam_match_id)
    d_key = decompressed_key(steam_match_id)

    async with s3_client() as s3:
        # Bucket is provisioned by the deploy-side bootstrap (the
        # SeaweedFS "Adding a consumer" recipe creates it). Don't try
        # to create it at runtime: in prod the SeaweedFS identity only
        # has bucket-scoped Read/Write/List/Tagging (no Admin), so
        # create_bucket would 403. The check is also redundant — the
        # bucket exists for the lifetime of the deployment.

        # Path of the compressed tempfile if we still have it on disk after
        # the fetch step — saves a round-trip when we go on to decompress.
        local_compressed: str | None = None
        try:
            if not await object_exists(s3, bucket, c_key):
                log.info("downloading demo for match=%s", steam_match_id)
                if on_fetch_attempt is not None:
                    await on_fetch_attempt()
                local_compressed = _mktemp(steam_match_id, ".dem.bz2")
                if http_client is not None:
                    await _stream_fetch(http_client, demo_url, local_compressed)
                else:
                    async with httpx.AsyncClient(
                        timeout=60.0, follow_redirects=True
                    ) as client:
                        await _stream_fetch(client, demo_url, local_compressed)
                with open(local_compressed, "rb") as src:
                    await s3.upload_fileobj(src, bucket, c_key)  # type: ignore[attr-defined]
            else:
                log.debug(
                    "compressed demo already in S3 for match=%s; skipping fetch",
                    steam_match_id,
                )

            if not await object_exists(s3, bucket, d_key):
                if local_compressed is None:
                    # Compressed already in S3 from a previous run; pull it down
                    # to a tempfile so we can stream-decompress without holding
                    # the whole archive in RAM.
                    local_compressed = _mktemp(steam_match_id, ".dem.bz2")
                    with open(local_compressed, "wb") as dst:
                        await s3.download_fileobj(  # type: ignore[attr-defined]
                            bucket, c_key, dst
                        )

                decompressed_tmp = _mktemp(steam_match_id, ".dem")
                try:
                    # bz2 decompression is CPU-bound; offload so the event
                    # loop stays responsive.
                    decompressed_bytes = await asyncio.to_thread(
                        _bz2_stream_decompress, local_compressed, decompressed_tmp
                    )
                    if decompressed_bytes < 1024:
                        raise DownloadError(
                            f"decompressed demo for match={steam_match_id} "
                            f"is suspiciously small ({decompressed_bytes} bytes)"
                        )
                    with open(decompressed_tmp, "rb") as src:
                        await s3.upload_fileobj(src, bucket, d_key)  # type: ignore[attr-defined]
                finally:
                    _unlink_quiet(decompressed_tmp)
            else:
                log.debug(
                    "decompressed demo already in S3 for match=%s; skipping decompress",
                    steam_match_id,
                )
        finally:
            if local_compressed is not None:
                _unlink_quiet(local_compressed)


async def _stream_fetch(
    client: httpx.AsyncClient, url: str, dst_path: str
) -> None:
    """Stream a GET response body to ``dst_path``.

    Raises ``DownloadError`` on non-200 status or suspiciously small
    bodies (<1 KB; demos are at least tens of KB even for the shortest
    matches).
    """
    total = 0
    async with client.stream("GET", url) as response:
        if response.status_code != 200:
            raise DownloadError(f"GET {url} → HTTP {response.status_code}")
        with open(dst_path, "wb") as dst:
            async for chunk in response.aiter_bytes(_HTTP_CHUNK_BYTES):
                dst.write(chunk)
                total += len(chunk)
    if total < 1024:
        raise DownloadError(
            f"GET {url} returned suspiciously small body ({total} bytes)"
        )


def _bz2_stream_decompress(src_path: str, dst_path: str) -> int:
    """Stream-decompress a bz2 file chunk-by-chunk. Returns decompressed bytes."""
    decomp = bz2.BZ2Decompressor()
    total = 0
    with open(src_path, "rb") as src, open(dst_path, "wb") as dst:
        while True:
            chunk = src.read(_BZ2_CHUNK_BYTES)
            if not chunk:
                break
            decompressed = decomp.decompress(chunk)
            if decompressed:
                dst.write(decompressed)
                total += len(decompressed)
    return total


def _mktemp(steam_match_id: int, suffix: str) -> str:
    fd, path = tempfile.mkstemp(
        suffix=suffix, prefix=f"clownify-dl-{steam_match_id}-"
    )
    os.close(fd)
    return path


def _unlink_quiet(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


__all__ = ["DownloadError", "download_demo"]
