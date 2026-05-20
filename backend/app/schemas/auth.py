"""Pydantic schemas for auth / session / current-user responses."""

from __future__ import annotations

from pydantic import BaseModel


class CurrentUser(BaseModel):
    """The shape returned by /api/me for both player and admin roles."""

    steam_id: str  # transported as string so JS doesn't lose precision on the 17-digit int
    display_name: str | None
    avatar_url: str | None
    is_admin: bool
    is_friend: bool
    is_onboarded: bool
    alias: str | None
    has_auth_code: bool
    has_latest_share_code: bool


__all__ = ["CurrentUser"]
