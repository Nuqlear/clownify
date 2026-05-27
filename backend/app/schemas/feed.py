"""Feed response shapes — polymorphic envelope (design D12).

The feed surface is the project's most-hit endpoint — it loads on every
front-door render. Items are now typed so future surfaces (inhouse
matches, ai-analysis cards) can interleave with Premier matches by
``occurred_at`` without each new card type needing its own list endpoint.

Wire shape:

    {
      "items": [
        {
          "id":          "premier_match:7654321",
          "type":        "premier_match",
          "occurred_at": "2026-05-22T14:00:00Z",
          "payload":     {... PremierMatchPayload ...}
        },
        {
          "id":          "inhouse_match:42",
          "type":        "inhouse_match",
          "occurred_at": "2026-05-22T13:00:00Z",
          "payload":     {... InhouseMatchPayload ...}
        }
      ],
      "next_cursor": "MjAyNi0wNS0yMlQxMzowMDowMFp8aW5ob3VzZV9tYXRjaDo0Mg=="
    }

SteamID64s are strings throughout (JS Number can't safely hold 64-bit).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.match_vote import MatchAwards


# ---------- payloads ----------


class FeedFriendRow(BaseModel):
    """One per-friend stat row inside a premier_match payload."""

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

    premier_rank_before: int | None
    premier_rank_after: int | None = None
    premier_rank_delta: int | None = None
    top_highlight_type: str | None


class FeedHighlightTeaser(BaseModel):
    """One highlight surfaced on a feed card."""

    id: int
    round_number: int
    type: str
    player_steam_id: str
    player_display_name: str | None = None
    player_alias: str | None = None
    tick_start: int
    tick_end: int
    description: str | None
    polarity: str
    significance_score: int
    steam_deep_link: str | None


class PremierMatchPayload(BaseModel):
    """Existing premier match card content — kept stable so the new
    frontend PremierMatchCard renders today's UX unchanged."""

    match_id: str
    map: str
    played_at: datetime
    duration_seconds: int | None
    final_score_t: int | None
    final_score_ct: int | None
    team_score_t: int | None
    team_score_ct: int | None

    friends: list[FeedFriendRow]
    highlights: list[FeedHighlightTeaser]
    highlight_count: int


class InhouseMatchPlayer(BaseModel):
    """One roster row inside an inhouse_match payload.

    Pre-match fields (``rating``, ``premier_rating``, ``inhouse_matches_count``,
    ``inhouse_winrate``) populate for every status — they're the roster preview
    used in pending / live cards where post-match stats don't exist yet.
    Post-match fields (``kills``, ``deaths``, ``adr``, ``rating_hltv``,
    ``top_highlight_type``) are null until the demo has been parsed.
    """

    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None
    # Rating the player carried into THIS match (history.rating_before)
    # for complete lobbies; current season IHR for pending/live (the
    # match hasn't moved it yet). The `rating_delta` field below carries
    # the post-match swing for complete lobbies.
    rating: int | None = None
    premier_rating: int | None = None
    inhouse_matches_count: int | None = None
    inhouse_winrate: float | None = None
    # Post-match (filled once the demo is parsed)
    kills: int | None
    deaths: int | None
    adr: float | None
    rating_hltv: float | None
    top_highlight_type: str | None
    # IHR change applied by THIS match — null until rating_service has
    # written the inhouse_rating_history row. Surfaces the +/- delta on
    # the feed/lobby cards so viewers see who climbed or tanked.
    rating_delta: int | None = None


class InhouseMatchPayload(BaseModel):
    """Equal-weight team-vs-team card (design D14)."""

    lobby_id: int
    match_id: str | None
    map: str | None  # null while a veto/vote selection is still in progress
    season_id: int
    status: str  # InhouseLobbyStatus value
    played_at: datetime  # for live/cancelled: created_at; for complete: ended_at/played_at
    team_a: list[InhouseMatchPlayer]
    team_b: list[InhouseMatchPlayer]
    team_a_score: int | None
    team_b_score: int | None
    # Derived clown / mvp winners (each may be null until voting decides them);
    # null entirely for live/pending lobbies with no linked match.
    awards: MatchAwards | None = None
    highlights: list[FeedHighlightTeaser]
    highlight_count: int


# ---------- envelope ----------


FeedItemType = Literal["premier_match", "inhouse_match"]


class FeedItem(BaseModel):
    id: str
    type: FeedItemType
    occurred_at: datetime
    payload: PremierMatchPayload | InhouseMatchPayload


class FeedResponse(BaseModel):
    items: list[FeedItem]
    next_cursor: str | None


# ---------- legacy aliases (kept for any straggler imports) ----------

# The old `FeedCard` shape is now `PremierMatchPayload`. Keeping the name
# bound for one release lets internal call sites that still reference the
# old name continue to type-check, while the wire shape moves to the
# envelope.
FeedCard = PremierMatchPayload


__all__ = [
    "FeedFriendRow",
    "FeedHighlightTeaser",
    "PremierMatchPayload",
    "InhouseMatchPlayer",
    "InhouseMatchPayload",
    "FeedItem",
    "FeedItemType",
    "FeedResponse",
    "FeedCard",  # alias
]
