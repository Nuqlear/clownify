"""Synergy-page response shapes.

Where records rank *players*, synergy ranks *pairs* — which two friends
win more when teamed up, who refrags for whom, and who keeps blinding /
team-damaging / team-killing a teammate. The wire shape mirrors records
(``sections → records → holders``) so the frontend can render every block
the same way, with one twist: every holder names *two* players.

    SynergyResponse
      └── sections: [SynergySection]
            └── records: [SynergyRecord]
                  └── holders: [SynergyHolder]   # each carries player_a + player_b

A record is either *symmetric* (``{A, B}`` — win rate, matches together) or
*directional* (``A ➜ B`` — A flashed B, A refragged for B). The
``directional`` flag tells the UI which way to render the pair.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class SynergyPlayer(BaseModel):
    steam_id: str
    display_name: str | None
    alias: str | None
    avatar_url: str | None


class SynergyHolder(BaseModel):
    rank: int
    player_a: SynergyPlayer
    player_b: SynergyPlayer

    # Raw ranked value (win %, team flashes, blind seconds, …) for sorting /
    # fallback, plus a pre-formatted string for direct rendering.
    value: float
    value_display: str

    # Optional secondary line ("14 matches · 10-4", "23 flashes"). Null when
    # the value_display already says everything.
    detail: str | None = None


class SynergyRecord(BaseModel):
    key: str  # stable identifier — "best_win_rate", "most_team_flashes", …
    label: str
    unit: str | None = None  # display hint: "%", "s", "dmg", "flashes", …
    # "max" records rank high→low, "min" low→high (worst win rate).
    direction: str = "max"
    # True ⇒ render as "A ➜ B" (A did it to B); False ⇒ "{A, B}" pairing.
    directional: bool = False
    holders: list[SynergyHolder] = []


class SynergySection(BaseModel):
    key: str  # "duos" | "friendly_fire"
    label: str
    records: list[SynergyRecord] = []


class SynergyResponse(BaseModel):
    # Echo the requested filters so the UI can label the page.
    since: datetime | None
    until: datetime | None
    maps: list[str] | None
    match_type: str | None
    season_id: int | None
    sections: list[SynergySection]


__all__ = [
    "SynergyPlayer",
    "SynergyHolder",
    "SynergyRecord",
    "SynergySection",
    "SynergyResponse",
]
