"""S3-compatible object storage for the demo archive.

Demos live in a single bucket as two objects per match:
``<match_id>.dem.bz2`` (the original bz2 archive from Valve) and
``<match_id>.dem`` (the decompressed file the parser feeds to awpy).
Keeping both lets the data lake stay authoritative (re-decompress at any
time) while sparing the parser worker from doing bz2 work on every parse.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

import aioboto3
from botocore.exceptions import ClientError

from app.settings import get_settings


@asynccontextmanager
async def s3_client() -> AsyncIterator[object]:
    """Context-managed aioboto3 S3 client built from app settings."""
    s = get_settings()
    session = aioboto3.Session()
    async with session.client(
        "s3",
        endpoint_url=s.s3_endpoint_url,
        aws_access_key_id=s.s3_access_key,
        aws_secret_access_key=s.s3_secret_key,
        region_name=s.s3_region,
    ) as client:
        yield client


def compressed_key(steam_match_id: int) -> str:
    return f"{steam_match_id}.dem.bz2"


def decompressed_key(steam_match_id: int) -> str:
    return f"{steam_match_id}.dem"


async def object_exists(client: object, bucket: str, key: str) -> bool:
    try:
        await client.head_object(Bucket=bucket, Key=key)  # type: ignore[attr-defined]
        return True
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        if code in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


async def ensure_bucket(client: object, bucket: str) -> None:
    """Create the bucket if it doesn't already exist. Idempotent."""
    try:
        await client.create_bucket(Bucket=bucket)  # type: ignore[attr-defined]
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        if code in ("BucketAlreadyExists", "BucketAlreadyOwnedByYou"):
            return
        raise


async def delete_demo(match_id: int) -> None:
    """Delete both the compressed and decompressed demo objects for a match.

    Idempotent — missing objects are not an error (S3's delete_object is
    already idempotent and we don't bother with HEAD pre-checks).
    """
    bucket = get_settings().s3_bucket
    keys = [compressed_key(match_id), decompressed_key(match_id)]
    async with s3_client() as s3:
        for key in keys:
            await s3.delete_object(Bucket=bucket, Key=key)  # type: ignore[attr-defined]


__all__ = [
    "s3_client",
    "compressed_key",
    "decompressed_key",
    "object_exists",
    "ensure_bucket",
    "delete_demo",
]
