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
    clutches_attempted: int  # sum of 1v1..1v5 clutch attempts
    multi_kill_rounds: int  # 3K + 4K + 5K
    opening_duel_win_percent: float | None
    util_damage_per_round: float | None
    enemies_flashed_per_round: float | None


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
    headshot_percent: float | None
    util_damage_per_round: float | None
    enemies_flashed_per_round: float | None
    opening_duel_attempts: int | None
    opening_duel_wins: int | None
    # Per-side win rates require the per-side counters added in change
    # `expand-player-profile-stats`. Null for maps where every match was
    # parsed before that change.
    t_win_percent: float | None
    ct_win_percent: float | None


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
    # Premier CS Rating the player had entering / leaving this match (null
    # for non-Premier matches and for any match parsed before rating
    # extraction landed). ``premier_rank_after`` is the predicted post-match
    # value resolved against the player's actual win/loss/tie outcome — see
    # ``app.analysis.persistence.premier.resolve_premier_rating``.
    premier_rank_before: int | None
    premier_rank_after: int | None = None
    premier_rank_delta: int | None = None
    # Inhouse rating snapshot for this row (null for non-inhouse matches and
    # for any inhouse match whose rating_service step hasn't written history).
    inhouse_rating_before: int | None = None
    inhouse_rating_after: int | None = None
    inhouse_rating_delta: int | None = None
    # Registered friends who were on the player's team. Excludes the profile
    # player themselves. Empty when the player solo-queued.
    friends: list[RecentMatchTeammate] = []


class TopHighlightRow(BaseModel):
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


class HighlightTallyRow(BaseModel):
    type: str
    label: str | None
    polarity: str
    count: int


class HighlightTally(BaseModel):
    positive: list[HighlightTallyRow]  # includes neutral
    lowlight: list[HighlightTallyRow]
    positive_total: int
    lowlight_total: int
    polarity_ratio: float | None  # positive_total / lowlight_total; None when lowlight_total == 0


class PersonalBestRow(BaseModel):
    key: str  # stable identifier — "most_kills", "highest_adr", "longest_kill", …
    label: str  # human-readable
    value: float | int | None  # raw value for sorting / fallback display
    value_display: str  # pre-formatted ("220.4 ADR", "32 kills", "47.2m AWP", …)
    weapon: str | None = None  # set for longest_kill so the UI can render the weapon icon
    match_id: str | None
    played_at: datetime | None
    map: str | None


class PersonalBests(BaseModel):
    rows: list[PersonalBestRow]


class SideStat(BaseModel):
    matches: int  # matches where this side had any rounds played
    rounds: int
    win_percent: float | None
    rating_hltv: float | None
    adr: float | None
    kd_ratio: float | None
    opening_kills: int
    kills: int
    deaths: int


class SideSplit(BaseModel):
    t: SideStat
    ct: SideStat


class ClutchBucketRow(BaseModel):
    bucket: str  # "1v1" .. "1v5"
    won: int
    attempted: int
    win_percent: float | None


class EntryTradeClutch(BaseModel):
    opening_kills: int
    opening_deaths: int
    opening_duel_attempts: int
    opening_duel_wins: int
    opening_duel_win_percent: float | None
    entry_to_round_win_percent: float | None
    trade_kills: int
    trade_deaths: int
    trade_converter_percent: float | None
    got_traded_percent: float | None
    clutch_grid: list[ClutchBucketRow]


class TopWeaponRow(BaseModel):
    weapon: str
    kills: int
    hs_percent: float | None
    avg_damage: float | None


class HitGroupRow(BaseModel):
    group: str  # "head" | "chest" | "stomach" | "arms" | "legs"
    damage: int
    percent: float | None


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

    # The player's current Premier CS Rating — taken from the most recent
    # Premier match's predicted post-match value. Null when the player has
    # never had a Premier match parsed with rating extraction.
    premier_rank_current: int | None

    key_stats: PlayerKeyStats
    side_split: SideSplit | None  # null when no parsed match in the window has per-side data
    personal_bests: PersonalBests
    entry_trade_clutch: EntryTradeClutch
    top_weapons: list[TopWeaponRow]
    hit_groups: list[HitGroupRow]
    highlight_tally: HighlightTally
    trend: list[TrendPoint]
    map_breakdown: list[MapBreakdownRow]
    recent_matches: list[RecentMatchRow]
    top_highlights: list[TopHighlightRow]  # positive + neutral, sorted by significance desc
    top_lowlights: list[TopHighlightRow]  # lowlight only, sorted by significance desc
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
    opening_duel_win_percent: float | None = None
    util_damage_per_round: float | None = None
    enemies_flashed_per_round: float | None = None
    # Raw clutch counts — the UI renders "won/attempted" rather than a
    # single ratio, so we expose both. Sort by win-rate client-side.
    clutches_won: int | None = None
    clutches_attempted: int | None = None
    win_percent: float | None = None
    last_match_played_at: datetime | None = None
    # Latest known Premier CS Rating — same value as PlayerProfile.premier_rank_current.
    # Lives outside the date window: we always show "current", not "current
    # within the selected window."
    premier_rank_current: int | None = None
    # Current inhouse rating for the requested season (or active season when
    # ?season_id is omitted). Null when the player has no rating row in the
    # chosen season, or when no inhouse season exists.
    inhouse_rating_current: int | None = None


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
    "TopHighlightRow",
    "HighlightTally",
    "HighlightTallyRow",
    "PersonalBests",
    "PersonalBestRow",
    "SideStat",
    "SideSplit",
    "ClutchBucketRow",
    "EntryTradeClutch",
    "TopWeaponRow",
    "HitGroupRow",
    "SynergyRow",
    "PlayerProfile",
    "LeaderboardMetric",
    "LeaderboardRow",
    "LeaderboardResponse",
]
