"""Sign-in / sign-out endpoints.

Flow:
  GET  /api/auth/steam/login        → 302 to Steam OpenID
  GET  /api/auth/steam/callback     → verify, create session, redirect to UI
  POST /api/auth/logout             → invalidate session, clear cookie
"""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import is_bootstrap_admin, player_is_admin
from app.auth.session import (
    COOKIE_NAME,
    clear_session_cookie,
    create_session,
    delete_session,
    set_session_cookie,
)
from app.auth.steam_openid import build_login_url, verify_callback
from app.db import get_session
from app.models.credentials import PlayerCredentials
from app.services.players import ensure_player
from app.settings import get_settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/steam/login")
async def steam_login() -> RedirectResponse:
    """Kick off the Steam OpenID sign-in flow."""
    settings = get_settings()
    return_to = f"{settings.app_base_url.rstrip('/')}/api/auth/steam/callback"
    url = build_login_url(return_to=return_to, realm=settings.app_base_url)
    return RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/steam/callback")
async def steam_callback(
    request: Request, db: AsyncSession = Depends(get_session)
) -> RedirectResponse:
    """Steam bounces back here with openid.* params; verify, then session+redirect."""
    settings = get_settings()
    query = dict(request.query_params)
    steam_id = await verify_callback(query)
    if steam_id is None:
        params = urlencode({"error": "openid_invalid"})
        return RedirectResponse(f"{settings.app_base_url}/?{params}", status_code=303)

    # The break-glass bootstrap admin is self-healed on every login: it's
    # always promoted to friend + admin so the env var alone can recover
    # access even if the DB admin flag was cleared.
    is_bootstrap = is_bootstrap_admin(steam_id)
    player = await ensure_player(
        db,
        steam_id,
        is_friend=True if is_bootstrap else None,
        is_admin=True if is_bootstrap else None,
    )

    if not player.is_friend:
        # Not on the allow-list (and not admin) — surface the error + SteamID on
        # the feed via AuthErrorBanner so the user can ask the admin to add it.
        params = urlencode({"error": "not_allowed", "steam_id": str(steam_id)})
        return RedirectResponse(f"{settings.app_base_url}/?{params}", status_code=303)

    # Issue a session.
    user_agent = request.headers.get("user-agent")
    sess = await create_session(db, steam_id=steam_id, user_agent=user_agent)

    # Admins skip onboarding. Friends who haven't pasted credentials yet land
    # on /onboarding; everyone else lands on the feed.
    target = "/"
    if not player_is_admin(player):
        creds = await db.get(PlayerCredentials, steam_id)
        if creds is None or not creds.is_active:
            target = "/onboarding"

    response = RedirectResponse(f"{settings.app_base_url}{target}", status_code=303)
    set_session_cookie(response, sess.session_id)
    return response


@router.post("/logout")
async def logout(request: Request, db: AsyncSession = Depends(get_session)) -> JSONResponse:
    """Invalidate the current session and clear the cookie."""
    session_id = request.cookies.get(COOKIE_NAME)
    if session_id:
        await delete_session(db, session_id)
    response = JSONResponse({"status": "ok"})
    clear_session_cookie(response)
    return response
