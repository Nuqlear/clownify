"""Dev seeder: short-circuits the post-`make clean` ritual.

After `make clean && make up`, instead of clicking through Steam OpenID +
/onboarding + the admin panel to mark friends, run:

    make seed                  # uses scripts/seed.local.toml
    make seed CFG=other.toml   # custom path
    make seed FLAGS=--no-wake  # seed without kicking the ingest worker

The script runs INSIDE the api container so it inherits the app's deps,
env (SECRET_KEY, ADMIN_STEAMID, STEAM_WEB_API_KEY, DATABASE_URL), and
encryption key. It:

  1. Upserts your own player_credentials row (Fernet-encrypted auth_code +
     latest_share_code, is_active=True, onboarded_at=now). This is the
     same write the /api/onboarding endpoint does, just from the admin
     side without a session.
  2. For each friend in the config, ensure_player(is_friend=True) and
     applies the alias if provided. Same write the admin "Add Player"
     button does. If the friend entry also carries auth_code +
     latest_share_code, upserts their PlayerCredentials so the ingest
     worker polls them independently (catches matches they played
     without the admin in the lobby).
  3. NOTIFYs clownify_ingest_wake so the ingest-worker picks up
     immediately (skip with --no-wake).

You still have to Steam-OpenID-sign-in once to get a session cookie;
that part requires a browser and a real OpenID round-trip with Valve.
This script automates everything that comes after.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.crypto import encrypt
from app.auth.steam_api import resolve_steam_id
from app.db import async_session_maker
from app.ingest.wake import signal_wake
from app.models.credentials import PlayerCredentials
from app.schemas.credentials import CredentialsPayload
from app.services.players import ensure_player
from app.settings import get_settings


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    p.add_argument(
        "config",
        type=Path,
        help="Path to the TOML seed config (see scripts/seed.example.toml).",
    )
    p.add_argument(
        "--no-wake",
        action="store_true",
        help="Skip the post-seed NOTIFY clownify_ingest_wake.",
    )
    return p.parse_args()


def _load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        sys.exit(f"seed config not found: {path}")
    with path.open("rb") as f:
        return tomllib.load(f)


async def _upsert_credentials(
    db: AsyncSession, steam_id: int, auth_code: str, share_code: str
) -> None:
    now = datetime.now(timezone.utc)
    stmt = (
        pg_insert(PlayerCredentials)
        .values(
            steam_id=steam_id,
            auth_code_encrypted=encrypt(auth_code),
            latest_share_code_encrypted=encrypt(share_code),
            is_active=True,
            onboarded_at=now,
            codes_updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[PlayerCredentials.steam_id],
            set_={
                "auth_code_encrypted": encrypt(auth_code),
                "latest_share_code_encrypted": encrypt(share_code),
                "is_active": True,
                "onboarded_at": now,
                "codes_updated_at": now,
            },
        )
    )
    await db.execute(stmt)


async def _seed_self(my_steam_id: int, auth_code: str, share_code: str) -> None:
    """Equivalent to POST /api/onboarding for the admin."""
    async with async_session_maker() as db:
        await ensure_player(db, my_steam_id, is_friend=True)
        await _upsert_credentials(db, my_steam_id, auth_code, share_code)
        await db.commit()


async def _seed_friend(
    steam_id_or_url: str,
    alias: str | None,
    auth_code: str | None,
    share_code: str | None,
) -> tuple[int, bool]:
    """Equivalent to POST /api/admin/players for one friend.

    Returns (SteamID, credentials_seeded).
    """
    steam_id = await resolve_steam_id(steam_id_or_url)
    seeded_creds = False
    async with async_session_maker() as db:
        player = await ensure_player(db, steam_id, is_friend=True)
        if alias is not None:
            new_alias = alias.strip() or None
            if player.alias != new_alias:
                player.alias = new_alias
        if auth_code is not None and share_code is not None:
            await _upsert_credentials(db, steam_id, auth_code, share_code)
            seeded_creds = True
        await db.commit()
    return steam_id, seeded_creds


async def _main() -> None:
    args = _parse_args()
    cfg = _load_config(args.config)

    # Validate auth/share codes via the same Pydantic schema /api/onboarding uses,
    # so seeding fails loudly on a typo rather than persisting garbage that
    # gc-bridge will reject on the first poll.
    payload = CredentialsPayload(
        auth_code=cfg["auth_code"],
        latest_share_code=cfg["latest_share_code"],
    )

    settings = get_settings()
    my_steam_id = int(cfg.get("my_steam_id") or settings.admin_steamid)

    print(f"seeding admin credentials for steam_id={my_steam_id}...")
    await _seed_self(my_steam_id, payload.auth_code, payload.latest_share_code)
    print("  [ok] player_credentials upserted (is_active=True)")

    friends = cfg.get("friends", [])
    if friends:
        print(f"seeding {len(friends)} friend(s)...")
        for entry in friends:
            ident = entry["id"]
            alias = entry.get("alias")
            raw_auth = entry.get("auth_code")
            raw_share = entry.get("latest_share_code")
            if (raw_auth is None) != (raw_share is None):
                print(f"  [fail] {ident}: auth_code and latest_share_code must be set together")
                continue
            auth_code: str | None = None
            share_code: str | None = None
            if raw_auth is not None and raw_share is not None:
                try:
                    fp = CredentialsPayload(auth_code=raw_auth, latest_share_code=raw_share)
                except ValueError as e:
                    print(f"  [fail] {ident}: invalid codes ({e})")
                    continue
                auth_code, share_code = fp.auth_code, fp.latest_share_code
            try:
                sid, seeded_creds = await _seed_friend(ident, alias, auth_code, share_code)
            except ValueError as e:
                print(f"  [fail] {ident}: {e}")
                continue
            alias_str = f" alias={alias!r}" if alias else ""
            creds_str = " +credentials(is_active=True)" if seeded_creds else ""
            print(f"  [ok] {ident} -> {sid} (is_friend=True){alias_str}{creds_str}")
    else:
        print("no friends listed in config; skipping friend seeding")

    if args.no_wake:
        print("skipping ingest wake (--no-wake)")
    else:
        await signal_wake()
        print("[ok] NOTIFY clownify_ingest_wake sent")


if __name__ == "__main__":
    asyncio.run(_main())
