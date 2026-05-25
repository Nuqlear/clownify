"""Request / response shapes for inhouse clown / mvp match voting.

The awarded clown / mvp is derived from the votes (most votes, gated by a
per-game quorum + a winner-count floor, ties broken by voters' inhouse
rating) — see ``app.inhouse.awards.resolve_awards``. Steam IDs are
stringified on the wire
to dodge JS 53-bit integer truncation, matching the rest of the match API.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

VoteCategory = Literal["clown", "mvp"]


class CastMatchVoteRequest(BaseModel):
    """Cast, change, or clear the caller's vote in one category.

    ``target_steam_id=None`` retracts the caller's current vote in that
    category (the toggle-off path).
    """

    category: VoteCategory
    target_steam_id: str | None = None


class VoteTallyEntry(BaseModel):
    """How many votes one target got in one category, plus who cast them."""

    target_steam_id: str
    count: int
    voter_steam_ids: list[str]


class MatchAwards(BaseModel):
    """The derived winners. Either may be null (below the vote floor / no votes)."""

    clown_steam_id: str | None = None
    mvp_steam_id: str | None = None


class MyVotes(BaseModel):
    """The signed-in caller's current vote in each category (null = none)."""

    clown_steam_id: str | None = None
    mvp_steam_id: str | None = None


class MatchVotesRead(BaseModel):
    """Full voting state for one inhouse match."""

    match_id: str
    # Quorum: total votes that must be cast in a category before anyone is
    # crowned. ``min_winner_votes`` additionally floors the leader's own count
    # (so a 1-1-1 split crowns nobody). Both default to settings; set to 1 to
    # disable the gating.
    min_total_votes: int
    min_winner_votes: int
    # Per-category tallies, sorted by count desc.
    clown: list[VoteTallyEntry]
    mvp: list[VoteTallyEntry]
    awards: MatchAwards
    # Caller-specific fields. ``can_vote`` is true only for a signed-in friend
    # who played in this match; ``my_votes`` reflects their current picks.
    can_vote: bool
    my_votes: MyVotes
