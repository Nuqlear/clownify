"""Server-side session storage backing the HTTP-only cookie.

The cookie's only contents are an opaque session-id string. The
authoritative session state lives in the `sessions` table; logout deletes the
row and expired sessions are removed lazily on read.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Response
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.session import Session as SessionRow


COOKIE_NAME = "clownify_session"
DEFAULT_TTL = timedelta(days=30)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def create_session(
    db: AsyncSession,
    *,
    steam_id: int,
    user_agent: str | None,
    ttl: timedelta = DEFAULT_TTL,
) -> SessionRow:
    """Persist a new session row and return it.

    Caller is responsible for setting the cookie on the outgoing response
    via `set_session_cookie`.
    """
    session_id = secrets.token_urlsafe(32)
    now = _now()
    row = SessionRow(
        session_id=session_id,
        steam_id=steam_id,
        created_at=now,
        expires_at=now + ttl,
        user_agent=user_agent,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def lookup_session(db: AsyncSession, session_id: str) -> SessionRow | None:
    """Return the active session for this id, or None if missing/expired.

    Expired rows are deleted lazily so the table doesn't bloat.
    """
    row = await db.get(SessionRow, session_id)
    if row is None:
        return None
    if row.expires_at <= _now():
        await db.delete(row)
        await db.commit()
        return None
    return row


async def delete_session(db: AsyncSession, session_id: str) -> None:
    """Invalidate a session (logout)."""
    await db.execute(delete(SessionRow).where(SessionRow.session_id == session_id))
    await db.commit()


async def delete_sessions_for_player(db: AsyncSession, steam_id: int) -> None:
    """Invalidate every session for this SteamID.

    Used when admin un-marks a friend — strip their access immediately.
    """
    await db.execute(delete(SessionRow).where(SessionRow.steam_id == steam_id))
    await db.commit()


def set_session_cookie(
    response: Response, session_id: str, *, ttl: timedelta = DEFAULT_TTL
) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=session_id,
        max_age=int(ttl.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=False,  # dev only; flip to True under HTTPS in prod
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, path="/")


__all__ = [
    "COOKIE_NAME",
    "DEFAULT_TTL",
    "create_session",
    "lookup_session",
    "delete_session",
    "delete_sessions_for_player",
    "set_session_cookie",
    "clear_session_cookie",
]
