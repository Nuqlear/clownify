"""Records-page response shapes.

The records page is a hall-of-fame complement to the leaderboard: the
leaderboard ranks *averages* ("best ADR across the window"), records
celebrate *single peaks* ("the single highest-ADR match ever recorded")
plus a few cross-match aggregates (lifetime totals, streaks, inhouse
rating extremes).

Wire shape is deliberately flat and presentation-agnostic so the
single-scroll frontend can render every section the same way:

    RecordsResponse
      └── sections: [RecordSection]
            └── records: [Record]
                  └── holders: [RecordHolder]   # 1 for "holder", N for "top-N"

Each :class:`RecordHolder` carries both a raw ``value`` (for any
client-side sorting/tie handling) and a pre-formatted ``value_display``
(matches the convention already used by ``PersonalBestRow``).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class RecordHolder(BaseModel):
    rank: int
    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None

    # Raw ranked value (kills, ADR, elo delta, seconds, …) for sorting /
    # fallback display; pre-formatted string for direct rendering.
    value: float
    value_display: str

    # Match context. Null for aggregate records (lifetime totals, streaks,
    # peak/trough elo) that don't point at a single match.
    match_id: str | None = None
    map: str | None = None
    played_at: datetime | None = None


class Record(BaseModel):
    key: str  # stable identifier — "most_kills", "highest_adr", …
    label: str  # human-readable
    unit: str | None = None  # display hint: "kills", "ADR", "%", "s", "hours", "elo"
    # "max" records rank high→low, "min" records (worst ADR, biggest elo
    # loss) rank low→high. Surfaced so the UI can label "worst" sections.
    direction: str = "max"
    holders: list[RecordHolder] = []


class RecordSection(BaseModel):
    key: str  # "hall_of_fame" | "side_splits" | "lowlights" | "streaks" | ...
    label: str
    records: list[Record] = []


class RecordsResponse(BaseModel):
    # Echo the requested filters so the UI can label the page.
    since: datetime | None
    until: datetime | None
    maps: list[str] | None
    match_type: str | None
    season_id: int | None
    sections: list[RecordSection]


__all__ = [
    "RecordHolder",
    "Record",
    "RecordSection",
    "RecordsResponse",
]
