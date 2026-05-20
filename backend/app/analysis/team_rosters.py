"""Per-round team rosters derived from kill events.

Clutch detection and flash team-mate attribution both need to know which
SteamIDs were on which side at each point in a match. awpy puts an
``attacker_side`` and ``victim_side`` column on each kill row; we reconstruct
per-round rosters from the union of those values.

If awpy ever omits side columns (the schema has drifted), the rosters
silently come back empty — downstream code treats unknown affiliation as
"don't count" rather than mis-attributing.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.analysis.parser import ParsedDemo


def build_team_rosters(parsed: ParsedDemo) -> dict[int, dict[int, str]]:
    """Return ``{round_number: {steam_id: "T" | "CT"}}`` from kills + damages.

    Sides flip at halftime, so the same SteamID can appear on opposite
    sides in different rounds; that's why this is per-round, not match-wide.
    """
    rosters: dict[int, dict[int, str]] = defaultdict(dict)

    for df_name in ("kills", "damages"):
        df = getattr(parsed, df_name, None)
        if df is None:
            continue
        for col_steam, col_side in (
            ("attacker_steamid", "attacker_side"),
            ("victim_steamid", "victim_side"),
        ):
            if col_steam not in df.columns or col_side not in df.columns:
                continue
            for row in df.iter_rows(named=True):
                round_num = _int(row.get("round_num"))
                steam_id = _int(row.get(col_steam))
                side = _normalise_side(row.get(col_side))
                if round_num is None or steam_id is None or side is None:
                    continue
                rosters[round_num].setdefault(steam_id, side)

    return dict(rosters)


def _normalise_side(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).upper()
    if s in ("T", "TERRORIST", "TERRORISTS"):
        return "T"
    if s in ("CT", "COUNTER-TERRORIST", "COUNTERTERRORIST", "COUNTER_TERRORIST"):
        return "CT"
    return None


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


__all__ = ["build_team_rosters"]
