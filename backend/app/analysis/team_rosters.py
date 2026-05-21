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

from app.analysis._awpy import pick_col, to_int
from app.analysis.parser import ParsedDemo
from app.analysis.side import HALFTIME_AFTER_ROUND, parse_side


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
                round_num = to_int(row.get("round_num"))
                steam_id = to_int(row.get(col_steam))
                side = parse_side(row.get(col_side))
                if round_num is None or steam_id is None or side is None:
                    continue
                rosters[round_num].setdefault(steam_id, side.value)

    return dict(rosters)


def starting_sides(parsed: ParsedDemo) -> dict[int, str]:
    """Return ``{steam_id: "T" | "CT"}`` for each player's starting side.

    Reads from ``parsed.ticks`` (which carries an entry for every active
    player at every tick) so any player on the server pre-halftime gets a
    side — including those who survived the early rounds without dealing
    or taking damage. The kill-event roster misses them.

    Filters to round ≤ 12 because sides flip at halftime; the earliest
    observed side per steamid in the first half is the player's
    ``side_start`` by definition. Players who only appear post-halftime
    (rare: mid-match substitutes) are intentionally excluded — we have no
    pre-flip ground truth for them.
    """
    ticks = parsed.ticks
    if ticks is None:
        return {}

    side_col = pick_col(ticks, "side", "team_name")
    steam_col = pick_col(ticks, "steamid", "player_steamid")
    round_col = pick_col(ticks, "round_num", "round")
    tick_col = pick_col(ticks, "tick")
    if side_col is None or steam_col is None or round_col is None or tick_col is None:
        return {}

    import polars as pl

    first_half = (
        ticks.filter(pl.col(round_col) <= HALFTIME_AFTER_ROUND)
        .sort(tick_col)
        .unique(subset=[steam_col], keep="first")
        .select([steam_col, side_col])
    )

    result: dict[int, str] = {}
    for row in first_half.iter_rows(named=True):
        sid = to_int(row.get(steam_col))
        side = parse_side(row.get(side_col))
        if sid is None or side is None:
            continue
        result[sid] = side.value
    return result


__all__ = ["build_team_rosters", "starting_sides"]
