"""Player upsert + cached Steam profile refresh.

A single chokepoint so both:
  * the OpenID callback (sign-in for a known SteamID)
  * the admin "Add Player" flow (mark a new SteamID as friend)
  * the parser (saw this SteamID in a freshly parsed match)

share the same logic for "make sure there's a `players` row, and if its
cached Steam profile is missing or older than the TTL, refresh it."
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.steam_api import SteamAPIError, get_player_bans, get_player_summaries
from app.models.player import Player

# Stale-while-revalidate window for Steam Web API caches.
PROFILE_TTL = timedelta(hours=24)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def ensure_player(
    db: AsyncSession,
    steam_id: int,
    *,
    is_friend: bool | None = None,
    is_admin: bool | None = None,
    refresh: bool = True,
) -> Player:
    """Insert-if-absent the player row and (optionally) refresh Steam profile.

    `is_friend` and `is_admin` are sticky: if you pass `True` and the existing
    row is `False`, we promote it. If you pass `False` we DO NOT demote — admin
    actions explicitly drive demotion in their own code path. `None` leaves the
    flag alone.
    """
    now = _now()

    stmt = (
        pg_insert(Player)
        .values(
            steam_id=steam_id,
            is_friend=False if is_friend is None else is_friend,
            is_admin=False if is_admin is None else is_admin,
            first_seen_at=now,
            last_seen_at=now,
        )
        .on_conflict_do_update(
            index_elements=[Player.steam_id],
            set_={"last_seen_at": now},
        )
        .returning(Player)
    )
    row = (await db.execute(stmt)).scalar_one()

    if is_friend is True and not row.is_friend:
        row.is_friend = True

    if is_admin is True and not row.is_admin:
        row.is_admin = True

    if refresh and _profile_is_stale(row):
        try:
            await refresh_profile(db, row)
        except (SteamAPIError, httpx.HTTPError):
            # Don't fail the parent operation because the Steam API blipped.
            # The caller will eventually retry the next time this row is touched.
            pass

    await db.commit()
    await db.refresh(row)
    return row


async def refresh_profile(db: AsyncSession, row: Player) -> None:
    """Refresh cached Steam profile + ban status for a single player."""
    summaries = await get_player_summaries([row.steam_id])
    summary = summaries.get(row.steam_id)
    if summary is not None:
        row.display_name = summary.get("personaname")
        row.avatar_url = summary.get("avatarfull") or summary.get("avatarmedium")

    bans = await get_player_bans([row.steam_id])
    ban = bans.get(row.steam_id)
    if ban is not None:
        if ban.get("VACBanned"):
            row.vac_status = f"VAC ({ban.get('NumberOfVACBans', 1)})"
        elif ban.get("NumberOfGameBans"):
            row.vac_status = f"Game-banned ({ban['NumberOfGameBans']})"
        else:
            row.vac_status = "clean"

    row.last_summary_refresh = _now()


def _profile_is_stale(row: Player) -> bool:
    if row.last_summary_refresh is None:
        return True
    return (_now() - row.last_summary_refresh) > PROFILE_TTL


__all__ = ["ensure_player", "refresh_profile", "PROFILE_TTL"]
