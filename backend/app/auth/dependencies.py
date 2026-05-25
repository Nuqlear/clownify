"""FastAPI dependencies for auth + role checks.

Three layers:

* `get_current_steam_id` — looks up the session cookie; returns the SteamID
  if valid, or `None` if the caller is anonymous. Public read endpoints
  use this and treat `None` as "not signed in, that's fine."

* `require_friend` — enforces that the caller has a session AND is on the
  friend allow-list. Onboarding, `/me`, and friend-scoped write endpoints
  use this.

* `require_admin` — additionally enforces the admin role. Admin is DB-backed
  (`players.is_admin`); the optional `ADMIN_STEAMID` env var is a break-glass
  bootstrap admin that is always treated as admin regardless of the flag. The
  `/admin` family uses this.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models.player import Player
from app.settings import get_settings
from app.auth.session import COOKIE_NAME, lookup_session


async def get_current_steam_id(
    request: Request,
    db: AsyncSession = Depends(get_session),
) -> int | None:
    """Return the SteamID for the current session, or None if anonymous."""
    session_id = request.cookies.get(COOKIE_NAME)
    if not session_id:
        return None
    row = await lookup_session(db, session_id)
    if row is None:
        return None
    return row.steam_id


async def get_current_player(
    steam_id: int | None = Depends(get_current_steam_id),
    db: AsyncSession = Depends(get_session),
) -> Player | None:
    """Return the Player ORM row for the current user, or None if anonymous."""
    if steam_id is None:
        return None
    return await db.get(Player, steam_id)


async def require_friend(
    player: Player | None = Depends(get_current_player),
) -> Player:
    """Enforce: caller is signed in AND on the friend allow-list."""
    if player is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not signed in")
    if not player.is_friend:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ask the admin to add you",
        )
    return player


async def require_admin(
    player: Player = Depends(require_friend),
) -> Player:
    """Enforce: caller is signed in AND on allow-list AND has the admin role."""
    if not player_is_admin(player):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin only")
    return player


def is_bootstrap_admin(steam_id: int) -> bool:
    """Does this SteamID match the optional break-glass `ADMIN_STEAMID`?

    Empty/unset env means there is no bootstrap admin. The bootstrap admin is
    always treated as admin — even before its `players.is_admin` flag is set —
    so you can never lock yourself out of the DB-backed admin list. The login
    callback self-heals the flag on sign-in.
    """
    configured = get_settings().admin_steamid
    return bool(configured) and str(steam_id) == str(configured)


def player_is_admin(player: Player) -> bool:
    """True if the player is a DB admin OR the break-glass bootstrap admin."""
    return player.is_admin or is_bootstrap_admin(player.steam_id)


__all__ = [
    "get_current_steam_id",
    "get_current_player",
    "require_friend",
    "require_admin",
    "is_bootstrap_admin",
    "player_is_admin",
]
