"""Request / response shapes for the inhouse league endpoints.

SteamID64s are serialised as strings (consistent with the rest of the
API — JS Number can't safely hold 64-bit ints).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


MatchTypeFilter = Literal["all", "premier", "competitive", "wingman", "inhouse"]


# ---------- Seasons ----------


class CreateSeasonRequest(BaseModel):
    """No payload — seasons are identified by ``id`` + ``started_at``."""

    pass


class SeasonResponse(BaseModel):
    id: int
    started_at: datetime
    ended_at: datetime | None
    created_by_steam_id: str
    is_active: bool


class SeasonListResponse(BaseModel):
    items: list[SeasonResponse]


# ---------- Lobbies ----------


class CreateLobbyRequest(BaseModel):
    player_steam_ids: list[str] = Field(min_length=10, max_length=10)
    map: str

    @field_validator("player_steam_ids")
    @classmethod
    def _distinct(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("player_steam_ids must contain ten DISTINCT SteamIDs")
        for s in v:
            if not s.isdigit():
                raise ValueError(f"steam id {s!r} is not a base-10 integer")
        return v


class PreviewResponse(BaseModel):
    """Output of /api/admin/inhouse/lobbies/preview — no DB writes."""

    team_a_player_ids: list[str]
    team_b_player_ids: list[str]
    team_a_avg_rating: float
    team_b_avg_rating: float


class LobbyPlayerRef(BaseModel):
    """Minimal player ref used in lobby/team rosters."""

    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None
    rating: int | None  # current season inhouse rating, defaulted to base if no row
    premier_rating: int | None  # latest Premier rank_after across all Premier matches
    inhouse_matches_count: int  # lifetime count of inhouse matches the player has played
    inhouse_winrate: float | None  # lifetime inhouse winrate (0..100), null if no decided matches
    # IHR delta from THIS lobby's match (null for pending/live or before
    # rating_service has written the history row).
    rating_delta: int | None = None


class ConnectOption(BaseModel):
    """One selectable connect endpoint (region/domain) for the lobby server."""

    key: str  # stable id: "geo" | "ru" | "global"
    label: str  # human label shown in the region select
    connect: str  # console string: `connect host:port`
    connect_url: str  # `steam://connect/host:port` deep link for one-click join


class LobbyDetail(BaseModel):
    id: int
    season_id: int
    status: str  # InhouseLobbyStatus value
    map: str
    team_a: list[LobbyPlayerRef]
    team_b: list[LobbyPlayerRef]
    created_by_steam_id: str
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    matchzy_matchid: str
    match_id: str | None
    # Selectable connect endpoints, one per configured domain (geo/auto
    # default, plus optional ru / global). Empty until the server is ready.
    # NOT auth-gated: access is enforced server-side by matchzy's SteamID
    # roster (see InhouseLobby / entrypoint.sh), so hiding the public
    # address would add no protection. There is no join password.
    connect_options: list[ConnectOption]
    # Pod-state badge: absent / scaling / pending / running / terminating.
    server_status: str
    # Background-launch state driven by inhouse-worker. The frontend
    # polls while launch_status is queued|in_progress and surfaces
    # launch_error on `failed`.
    launch_status: str  # queued | in_progress | done | failed
    launch_attempts: int
    launch_error: str | None


class LobbyListItem(BaseModel):
    id: int
    season_id: int
    status: str
    map: str
    created_at: datetime
    ended_at: datetime | None
    match_id: str | None


class LobbyListResponse(BaseModel):
    items: list[LobbyListItem]


class LastRosterResponse(BaseModel):
    """Roster of the most recent lobby — prefills the create form."""

    player_steam_ids: list[str]  # 10 SteamID64s, or [] if no prior lobby


# ---------- Status ----------


class InhouseStatusResponse(BaseModel):
    """``GET /api/inhouse/status`` — drives the topbar admin-affordance gate."""

    is_inhouse_runnable: bool
    active_season: SeasonResponse | None
    in_flight_lobby_id: int | None
    cs2_server_status: str  # ServerLifecycle.status() output


# ---------- Maps ----------


class MapPoolResponse(BaseModel):
    items: list[str]


# ---------- Webhooks ----------


class MatchzyEventPayload(BaseModel):
    """Common envelope for matchzy event POSTs.

    matchzy's event JSON shape evolves; we only key off ``event``
    (``series_start``, ``series_end``, …) + ``matchid``. Extra keys are
    accepted and ignored so a plugin update doesn't break the receiver.
    """

    event: str
    matchid: str
    payload: dict[str, Any] | None = None


# ---------- Rating history ----------


class RatingHistoryItem(BaseModel):
    match_id: str
    season_id: int
    played_at: datetime | None
    rating_before: int
    rating_after: int
    delta: int


class RatingHistoryResponse(BaseModel):
    items: list[RatingHistoryItem]


__all__ = [
    "MatchTypeFilter",
    "CreateSeasonRequest",
    "SeasonResponse",
    "SeasonListResponse",
    "CreateLobbyRequest",
    "PreviewResponse",
    "LobbyPlayerRef",
    "LobbyDetail",
    "LobbyListItem",
    "LobbyListResponse",
    "LastRosterResponse",
    "InhouseStatusResponse",
    "MapPoolResponse",
    "MatchzyEventPayload",
    "RatingHistoryItem",
    "RatingHistoryResponse",
]
