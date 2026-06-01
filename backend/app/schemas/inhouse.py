"""Request / response shapes for the inhouse league endpoints.

SteamID64s are serialised as strings (consistent with the rest of the
API — JS Number can't safely hold 64-bit ints).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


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
    # How the map is chosen. ``direct`` requires ``map``; ``veto`` / ``vote``
    # resolve it via a web selection after creation (``map`` ignored).
    selection_mode: Literal["direct", "veto", "vote"] = "direct"
    map: str | None = None
    # Auto-balance algorithm. ``elo`` (default) splits on active-season
    # inhouse rating alone; ``composite`` blends rating with average inhouse
    # HLTV form so high-rating/low-impact (and the reverse) players balance
    # by how they actually frag. See ``app.inhouse.balance.composite_skill``.
    balance_algorithm: Literal["elo", "composite"] = "elo"

    @field_validator("player_steam_ids")
    @classmethod
    def _distinct(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("player_steam_ids must contain ten DISTINCT SteamIDs")
        for s in v:
            if not s.isdigit():
                raise ValueError(f"steam id {s!r} is not a base-10 integer")
        return v

    @model_validator(mode="after")
    def _map_matches_mode(self) -> "CreateLobbyRequest":
        if self.selection_mode == "direct":
            if not self.map:
                raise ValueError("map is required when selection_mode is 'direct'")
        else:
            self.map = None  # decided by the veto/vote, not at creation
        return self


class CastVoteRequest(BaseModel):
    """Cast / change a vote in the lobby's web map selection."""

    map: str


class ForceMapRequest(BaseModel):
    """Admin override: cancel the selection and lock in this map."""

    map: str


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


class MapVoteTally(BaseModel):
    """Per-map vote count for the current selection step."""

    map: str
    count: int
    voter_steam_ids: list[str]  # who voted for this map (for avatar rows)


class BannedMapRef(BaseModel):
    """One resolved veto ban, in ban order."""

    map: str
    banned_by_team: str  # 'team_a' | 'team_b'


class SelectionState(BaseModel):
    """Live web map-selection state for veto / vote lobbies.

    ``None`` on a ``direct`` lobby (no selection happens). Drives the
    LobbyDetail veto/vote panel; the frontend polls the lobby endpoint.
    """

    mode: str  # 'veto' | 'vote'
    status: str  # 'in_progress' | 'complete'
    remaining_maps: list[str]  # maps still in play for the current step
    banned_maps: list[BannedMapRef]  # veto bans in order (empty for vote)
    current_team: str | None  # 'team_a' | 'team_b' (veto turn); None for vote
    current_step: int  # 0-based
    eligible_steam_ids: list[str]  # who may vote this step
    votes: list[MapVoteTally]  # tally for the current step
    viewer_can_vote: bool  # the requesting user is eligible + selection open
    chosen_map: str | None  # set once finalised


class LobbyDetail(BaseModel):
    id: int
    season_id: int
    status: str  # InhouseLobbyStatus value
    # Null while a veto/vote selection is in progress; set once finalised.
    map: str | None
    # Web map-selection state (veto/vote). None for direct lobbies.
    selection: SelectionState | None = None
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
    map: str | None  # null while a veto/vote selection is still in progress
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
    "CastVoteRequest",
    "ForceMapRequest",
    "PreviewResponse",
    "LobbyPlayerRef",
    "MapVoteTally",
    "BannedMapRef",
    "SelectionState",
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
