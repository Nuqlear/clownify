"""Admin-panel request and response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class AddPlayerRequest(BaseModel):
    """Admin → POST /api/admin/players."""

    steam_id_or_url: str = Field(..., min_length=1, max_length=256)
    alias: str | None = Field(default=None, max_length=64)


class PatchPlayerRequest(BaseModel):
    """Admin → PATCH /api/admin/players/:steam_id."""

    alias: str | None = Field(default=None, max_length=64)
    is_friend: bool | None = None
    is_admin: bool | None = None


class SetBalanceRequest(BaseModel):
    """Admin → POST /api/admin/players/:steam_id/balance."""

    balance: int = Field(..., ge=0)


class SetBalanceResponse(BaseModel):
    steam_id: str
    balance: int


class AdminPlayerRead(BaseModel):
    """Admin's view of one registered player (richer than the public profile)."""

    steam_id: str
    display_name: str | None
    avatar_url: str | None
    alias: str | None
    is_friend: bool
    is_admin: bool
    is_active: bool
    onboarded_at: datetime | None
    last_seen_at: datetime
    last_match_played_at: datetime | None = None


class AdminPlayerPage(BaseModel):
    """Paginated player listing."""

    total: int
    limit: int
    offset: int
    items: list[AdminPlayerRead]


class ConfigRead(BaseModel):
    match_fetch_interval_seconds: int


class ConfigPatchRequest(BaseModel):
    match_fetch_interval_seconds: int | None = Field(default=None, ge=30, le=3600)


class FriendPollSummary(BaseModel):
    """Last steady-state poll attempt for one friend."""

    steam_id: str
    display_name: str | None
    alias: str | None
    last_tick_at: datetime | None
    last_status: str | None  # "ok" / "error"
    last_error_message: str | None
    last_new_matches_count: int | None


class AdminStatus(BaseModel):
    """Overview of the ingest loop's recent activity."""

    last_poll_at: datetime | None  # most recent poll across all friends
    next_poll_eta: datetime | None  # last_poll_at + match_fetch_interval_seconds
    match_fetch_interval_seconds: int
    friends: list[FriendPollSummary]


class AdminMatchFriend(BaseModel):
    """A registered friend who played in a given match (admin view)."""

    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None


class AdminMatchRead(BaseModel):
    """One row in the admin match list."""

    match_id: str
    share_code: str | None
    match_type: str | None
    map: str
    played_at: datetime
    duration_seconds: int | None
    final_score_t: int | None
    final_score_ct: int | None
    download_status: str
    analysis_status: str
    error_message: str | None
    friends: list[AdminMatchFriend]


class AdminMatchPage(BaseModel):
    """Paginated match listing for the admin dashboard."""

    total: int
    limit: int
    offset: int
    items: list[AdminMatchRead]


__all__ = [
    "AddPlayerRequest",
    "AdminMatchFriend",
    "AdminMatchPage",
    "AdminMatchRead",
    "AdminPlayerPage",
    "AdminPlayerRead",
    "AdminStatus",
    "ConfigPatchRequest",
    "ConfigRead",
    "FriendPollSummary",
    "PatchPlayerRequest",
]
