"""Stream the latest production pg dump from the backup S3 bucket to stdout.

Expects a custom-format pg_dump archive stored as
`clownify-<UTC-timestamp>.dump`. This script picks the newest such object and
streams its bytes to stdout so the caller can pipe it straight into
`pg_restore` (or capture it to a file).

It runs INSIDE the api Pod, which is the only workload with both `aioboto3`
and outbound internet. The dev cluster can't reach prod's in-cluster
SeaweedFS, so this must target the public S3 gateway. Connection config comes
from PROD_BACKUP_S3_* env vars (passed in from the host's `.env.local` by
`scripts/seed-from-prod.sh`).

IMPORTANT: only the dump bytes go to stdout — every log line goes to stderr —
because stdout is the dump stream.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

import aioboto3
from botocore.config import Config


def _require(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        sys.exit(f"fetch_prod_dump: missing required env var {name}")
    return val


def _log(msg: str) -> None:
    print(f"fetch_prod_dump: {msg}", file=sys.stderr, flush=True)


async def _main() -> None:
    endpoint = _require("PROD_BACKUP_S3_ENDPOINT")
    bucket = _require("PROD_BACKUP_S3_BUCKET")
    access_key = _require("PROD_BACKUP_S3_ACCESS_KEY")
    secret_key = _require("PROD_BACKUP_S3_SECRET_KEY")
    region = os.environ.get("PROD_BACKUP_S3_REGION") or "us-east-1"

    session = aioboto3.Session()
    async with session.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=region,
        config=Config(
            # SeaweedFS's gateway is path-style only; the default addressing
            # would try the virtual-host form
            # (bucket name prefixed to the endpoint) and fail DNS resolution.
            s3={"addressing_style": "path"},
            connect_timeout=30,
            # Generous per-read timeout: this is a single sequential stream of
            # a few hundred MiB over the public gateway, and the default 60s
            # is easy to trip on a slow link.
            read_timeout=600,
            retries={"max_attempts": 5, "mode": "standard"},
        ),
    ) as s3:
        _log(f"listing s3://{bucket} via {endpoint}")
        resp = await s3.list_objects_v2(Bucket=bucket)
        # Keys are `clownify-<UTC-ISO-timestamp>.dump`, so a plain
        # lexicographic sort is also chronological — newest is last.
        dumps = sorted(
            (obj for obj in resp.get("Contents", []) if obj["Key"].endswith(".dump")),
            key=lambda obj: obj["Key"],
        )
        if not dumps:
            sys.exit(f"fetch_prod_dump: no *.dump objects found in bucket {bucket}")

        latest = dumps[-1]
        key = latest["Key"]
        size_mib = latest["Size"] / 1024 / 1024
        _log(f"latest dump: {key} ({size_mib:.1f} MiB) — streaming")

        # Read obj["Body"] directly — a single sequential stream, no seeking,
        # straight to stdout. (Don't `async with obj["Body"]`: that unwraps to
        # the raw aiohttp ClientResponse whose read() takes no size. And don't
        # use download_fileobj: its concurrent ranged GETs hammer the gateway
        # and trip the per-part read timeout.)
        obj = await s3.get_object(Bucket=bucket, Key=key)
        body = obj["Body"]
        out = sys.stdout.buffer
        total = 0
        start = time.monotonic()
        last_log = start
        while True:
            chunk = await body.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            total += len(chunk)
            # Throttled progress to stderr (~every 3s) so a live download is
            # visibly distinct from a hang — if this line stops advancing,
            # it's stalled (and read_timeout will eventually fire).
            now = time.monotonic()
            if now - last_log >= 3:
                done = total / 1024 / 1024
                rate = done / (now - start) if now > start else 0
                pct = f"{total / latest['Size'] * 100:.0f}%" if latest["Size"] else "?"
                _log(f"  {done:.0f}/{size_mib:.0f} MiB ({pct}) at {rate:.1f} MiB/s")
                last_log = now
        out.flush()
    _log(f"done: streamed {total / 1024 / 1024:.1f} MiB in {time.monotonic() - start:.0f}s")


if __name__ == "__main__":
    asyncio.run(_main())
