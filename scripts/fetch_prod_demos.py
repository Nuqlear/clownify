"""Back-fill inhouse-match demo blobs from prod's S3 into dev's seaweedfs.

Runs INSIDE the api Pod, which has aioboto3, DB access, and the dev S3 creds
(via app settings). For every inhouse match in the dev DB it copies
``<steam_match_id>.dem`` — and ``.dem.bz2`` if present — from the prod demos
bucket into the dev demos bucket. Idempotent: objects already in dev are
skipped, so re-runs are cheap, and demos missing from prod are reported (not
fatal).

Source (prod) connection comes from PROD_DEMOS_S3_* env vars; the target
(dev) is the app's own S3 settings via ``app.storage.s3_client``.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile

import aioboto3
from botocore.config import Config
from botocore.exceptions import ClientError
from sqlalchemy import select

from app.db import async_session_maker
from app.models.match import Match
from app.settings import get_settings
from app.storage import (
    compressed_key,
    decompressed_key,
    ensure_bucket,
    object_exists,
    s3_client,
)

_NOT_FOUND = ("404", "NoSuchKey", "NotFound")


def _require(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        sys.exit(f"fetch_prod_demos: missing required env var {name}")
    return val


def _log(msg: str) -> None:
    print(f"fetch_prod_demos: {msg}", file=sys.stderr, flush=True)


async def _inhouse_match_ids() -> list[int]:
    async with async_session_maker() as db:
        rows = await db.execute(
            select(Match.steam_match_id).where(Match.match_type == "inhouse")
        )
        return [int(mid) for mid in rows.scalars().all()]


async def _main() -> None:
    endpoint = _require("PROD_DEMOS_S3_ENDPOINT")
    src_bucket = _require("PROD_DEMOS_S3_BUCKET")
    access_key = _require("PROD_DEMOS_S3_ACCESS_KEY")
    secret_key = _require("PROD_DEMOS_S3_SECRET_KEY")
    region = os.environ.get("PROD_DEMOS_S3_REGION") or "us-east-1"

    dev_bucket = get_settings().s3_bucket
    match_ids = await _inhouse_match_ids()
    _log(f"{len(match_ids)} inhouse match(es) to back-fill demos for")
    if not match_ids:
        return

    copied = 0
    missing_demo = 0
    session = aioboto3.Session()
    async with (
        session.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=Config(
                s3={"addressing_style": "path"},
                connect_timeout=30,
                read_timeout=600,
                retries={"max_attempts": 5, "mode": "standard"},
            ),
        ) as src,
        s3_client() as dst,
    ):
        await ensure_bucket(dst, dev_bucket)
        for mid in match_ids:
            # decompressed_key is the one inhouse demos always have; the bz2
            # is best-effort (premier-style archives, usually absent here).
            present_for_match = False
            for key in (decompressed_key(mid), compressed_key(mid)):
                if await object_exists(dst, dev_bucket, key):
                    present_for_match = True
                    continue
                try:
                    head = await src.head_object(Bucket=src_bucket, Key=key)  # type: ignore[attr-defined]
                except ClientError as e:
                    if e.response.get("Error", {}).get("Code", "") in _NOT_FOUND:
                        continue
                    raise
                fd, path = tempfile.mkstemp(suffix=".dem", prefix=f"clownify-{mid}-")
                os.close(fd)
                try:
                    # Sequential single-stream read from prod (see fetch_prod_dump:
                    # download_fileobj's concurrent ranged GETs trip the gateway's
                    # read timeout). Upload to dev seaweedfs is local + fast.
                    src_obj = await src.get_object(Bucket=src_bucket, Key=key)  # type: ignore[attr-defined]
                    src_body = src_obj["Body"]
                    with open(path, "wb") as f:
                        while True:
                            buf = await src_body.read(1024 * 1024)
                            if not buf:
                                break
                            f.write(buf)
                    with open(path, "rb") as f:
                        await dst.upload_fileobj(f, dev_bucket, key)  # type: ignore[attr-defined]
                finally:
                    os.unlink(path)
                copied += 1
                present_for_match = True
                _log(f"copied {key} ({head['ContentLength'] / 1024 / 1024:.1f} MiB)")
            if not present_for_match:
                missing_demo += 1
                _log(f"WARNING: no demo found in prod for match {mid}")
    _log(f"done: {copied} object(s) copied, {missing_demo} match(es) with no demo in prod")


if __name__ == "__main__":
    asyncio.run(_main())
