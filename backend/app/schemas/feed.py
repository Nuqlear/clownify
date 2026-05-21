"""Feed response shapes.

The feed surface is the project's most-hit endpoint — it loads on every
front-door render. The card payload is intentionally denormalised so the
frontend never has to round-trip for "what's the alias of the friend in
this row" etc.

SteamID64s are serialised as strings throughout (JavaScript's Number type
can't safely hold a 64-bit int).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class FeedFriendRow(BaseModel):
    """One row inside a feed card — per-friend stats for that match."""

    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None
    side_start: str | None  # "T"/"CT"

    kills: int | None
    deaths: int | None
    assists: int | None
    adr: float | None
    rating_hltv: float | None
    kast_percent: float | None

    # Premier CS Rating the friend had entering this match (the value the
    # demo broadcasts at start of round 1 — pre-match). Null for non-Premier
    # matches and for any match parsed before rating extraction landed.
    premier_rank_before: int | None

    # Highest-tier highlight type this friend produced in the match, used by
    # the frontend to render an inline badge ("ACE", "1v3", etc.). None when
    # the friend has no recorded highlights for this match.
    top_highlight_type: str | None


class FeedHighlightTeaser(BaseModel):
    """One highlight surfaced on a feed card."""

    id: int
    round_number: int
    type: str
    player_steam_id: str
    tick_start: int
    tick_end: int
    description: str | None
    polarity: str  # "positive" | "lowlight" | "neutral"
    significance_score: int
    steam_deep_link: str | None  # None if the match has no archived demo


class FeedCard(BaseModel):
    """One match card."""

    match_id: str
    map: str
    played_at: datetime
    duration_seconds: int | None
    # Per-side totals (T-side wins, CT-side wins) — mixed across both halves.
    # Kept for compatibility / debugging; UI should prefer team_score_t/_ct.
    final_score_t: int | None
    final_score_ct: int | None
    # Team-identity scores (the "13-7" you see on the in-game scoreboard).
    # Populated from match_players.team_score, which is the team-identity
    # score a player belongs to (see persistence._compute_team_identity_scores).
    # Null if the match hasn't been parsed since team-score persistence
    # landed.
    team_score_t: int | None
    team_score_ct: int | None

    friends: list[FeedFriendRow]
    highlights: list[FeedHighlightTeaser]
    highlight_count: int  # total in DB, not just the surfaced teasers


class FeedResponse(BaseModel):
    items: list[FeedCard]
    next_before: datetime | None  # cursor for the next page; None = end of feed


__all__ = ["FeedResponse", "FeedCard", "FeedFriendRow", "FeedHighlightTeaser"]
