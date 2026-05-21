"""Player-list, player-profile, and leaderboard response shapes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class PlayerSummary(BaseModel):
    """Card-sized summary shown on the players list."""

    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None

    matches_played: int
    win_percent: float | None
    rating_hltv: float | None
    adr: float | None
    kast_percent: float | None
    headshot_percent: float | None


class PlayerKeyStats(BaseModel):
    """The headline numbers on a profile page."""

    matches_played: int
    wins: int
    losses: int
    ties: int
    win_percent: float | None
    rating_hltv: float | None
    adr: float | None
    kd_ratio: float | None
    kast_percent: float | None
    headshot_percent: float | None
    clutches_won: int
    multi_kill_rounds: int  # 3K + 4K + 5K
    opening_duel_win_percent: float | None


class TrendPoint(BaseModel):
    match_id: str
    played_at: datetime
    map: str
    rating_hltv: float | None
    adr: float | None
    kd_ratio: float | None


class MapBreakdownRow(BaseModel):
    map: str
    matches_played: int
    win_percent: float | None
    rating_hltv: float | None
    adr: float | None
    kd_ratio: float | None
    kast_percent: float | None


class RecentMatchTeammate(BaseModel):
    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None


class RecentMatchRow(BaseModel):
    match_id: str
    map: str
    match_type: str | None
    played_at: datetime
    side_start: str | None
    team_score: int | None
    opponent_score: int | None
    won: bool | None  # null when score is unknown
    kills: int | None
    deaths: int | None
    assists: int | None
    adr: float | None
    rating_hltv: float | None
    # Registered friends who were on the player's team. Excludes the profile
    # player themselves. Empty when the player solo-queued.
    friends: list[RecentMatchTeammate] = []


class RecentHighlightRow(BaseModel):
    id: int
    match_id: str
    map: str
    played_at: datetime
    round_number: int
    type: str
    tick_start: int
    tick_end: int
    description: str | None
    polarity: str  # "positive" | "lowlight" | "neutral"
    significance_score: int
    steam_deep_link: str | None


class SynergyRow(BaseModel):
    """One row in the synergy panel: stats vs a teammate."""

    teammate_steam_id: str
    teammate_display_name: str | None
    teammate_alias: str | None
    teammate_avatar_url: str | None
    matches_together: int
    wins_together: int
    win_percent_together: float | None


class PlayerProfile(BaseModel):
    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None
    vac_status: str | None
    # Echo the requested window so the UI can label charts. Either bound
    # may be None (= open-ended on that side).
    since: datetime | None
    until: datetime | None

    key_stats: PlayerKeyStats
    trend: list[TrendPoint]
    map_breakdown: list[MapBreakdownRow]
    recent_matches: list[RecentMatchRow]
    recent_highlights: list[RecentHighlightRow]
    synergy: list[SynergyRow]
    # Trait badges derived from aggregate stats — keys correspond to
    # /api/badge-types entries. See app/analysis/badges.py.
    badges: list[str] = []


# --- Leaderboard ---

LeaderboardMetric = Literal[
    "rating_hltv",
    "kd_ratio",
    "adr",
    "kast_percent",
    "headshot_percent",
    "win_percent",
    "util_damage_per_round",
    "clutches_won",
    "multi_kill_rounds",
    "opening_duel_win_percent",
    "first_kill_percent",
    "survival_percent",
]


class LeaderboardRow(BaseModel):
    rank: int
    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None
    matches_played: int
    metric_value: float | None

    # Strip stats (window-scoped) so the unified Players page can render and
    # sort by any of these columns. All nullable: a player may have matches
    # counted but no parsed stats yet.
    rating_hltv: float | None = None
    kd_ratio: float | None = None
    adr: float | None = None
    kast_percent: float | None = None
    headshot_percent: float | None = None
    win_percent: float | None = None
    last_match_played_at: datetime | None = None


class LeaderboardResponse(BaseModel):
    metric: LeaderboardMetric
    since: datetime | None
    until: datetime | None
    maps: list[str] | None  # echoed back map filter (one or more slugs)
    min_matches: int
    friends: list[str] | None  # if set, ranking was restricted to this subset
    rows: list[LeaderboardRow]


__all__ = [
    "PlayerSummary",
    "PlayerKeyStats",
    "TrendPoint",
    "MapBreakdownRow",
    "RecentMatchTeammate",
    "RecentMatchRow",
    "RecentHighlightRow",
    "SynergyRow",
    "PlayerProfile",
    "LeaderboardMetric",
    "LeaderboardRow",
    "LeaderboardResponse",
]
