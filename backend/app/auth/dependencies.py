"""FastAPI dependencies for auth + role checks.

Three layers:

* `get_current_steam_id` — looks up the session cookie; returns the SteamID
  if valid, or `None` if the caller is anonymous. Public read endpoints
  use this and treat `None` as "not signed in, that's fine."

* `require_friend` — enforces that the caller has a session AND is on the
  friend allow-list. Onboarding, `/me`, and friend-scoped write endpoints
  use this.

* `require_admin` — additionally enforces that the caller's SteamID matches
  the configured `ADMIN_STEAMID`. The `/admin` family uses this.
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
    """Enforce: caller is signed in AND on allow-list AND is the admin."""
    if str(player.steam_id) != str(get_settings().admin_steamid):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin only")
    return player


def is_admin_steam_id(steam_id: int) -> bool:
    """Stateless check: does this SteamID match the configured admin?

    Used in the login callback path where we may not have a Player row yet.
    """
    return str(steam_id) == str(get_settings().admin_steamid)


__all__ = [
    "get_current_steam_id",
    "get_current_player",
    "require_friend",
    "require_admin",
    "is_admin_steam_id",
]
