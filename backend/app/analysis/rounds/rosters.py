"""Per-round team rosters derived from the tick table.

Clutch detection and flash team-mate attribution both need to know which
SteamIDs were on which side at each point in a match.

We read the roster from ``parsed.ticks``: every connected player is
sampled at every tick with their side, so a player who survived a round
without killing, dying, or trading damage is still counted. The older
kill/damage-event roster missed those silent survivors, which inflated
lone-survivor counts — e.g. a 2v3 where one team-mate quietly held an
angle was mis-detected as a 1v3 clutch.

awpy carries the correct side per row per round, so halftime side flips
need no special handling — each round's samples already reflect that
round's side. Kill/damage rows are still folded in as a fallback for any
``(round, player)`` the tick table didn't cover (or when ``ticks`` is
absent entirely); unknown affiliation is dropped rather than guessed.
"""

from __future__ import annotations

from collections import defaultdict

from app.analysis.core.awpy import AwpyColumn, AwpyFrame
from app.analysis.core.coerce import to_int
from app.analysis.core.pick import pick_col
from app.analysis.core.side import HALFTIME_AFTER_ROUND, Side, parse_side
from app.analysis.parsing.parsed_demo import ParsedDemo


def build_team_rosters(parsed: ParsedDemo) -> dict[int, dict[int, Side]]:
    """Return ``{round_number: {steam_id: Side}}``.

    Primary source is the tick table (includes silent survivors); kill /
    damage participants are overlaid as a fallback. Sides flip at
    halftime, so the same SteamID can appear on opposite sides in
    different rounds — this is per-round, not match-wide.
    """
    rosters = _rosters_from_ticks(parsed)
    _overlay_event_rosters(parsed, rosters)
    return dict(rosters)


def _rosters_from_ticks(parsed: ParsedDemo) -> dict[int, dict[int, Side]]:
    """Per-round rosters from ``parsed.ticks`` — one entry per player who
    was sampled on a recognised side in that round."""
    rosters: dict[int, dict[int, Side]] = defaultdict(dict)
    ticks = parsed.ticks
    if ticks is None:
        return rosters

    side_col = pick_col(ticks, "side", "team_name")
    steam_col = pick_col(ticks, AwpyColumn.STEAMID.value, AwpyColumn.PLAYER_STEAMID.value)
    round_col = pick_col(ticks, AwpyColumn.ROUND_NUM.value, "round")
    tick_col = pick_col(ticks, AwpyColumn.TICK.value)
    if side_col is None or steam_col is None or round_col is None or tick_col is None:
        return rosters

    # Side is constant within a round; sample each (round, player) at the
    # earliest tick so any transient is ignored.
    per_round = (
        ticks.select([round_col, tick_col, steam_col, side_col])
        .sort(tick_col)
        .unique(subset=[round_col, steam_col], keep="first")
    )
    for row in per_round.iter_rows(named=True):
        round_num = to_int(row.get(round_col))
        steam_id = to_int(row.get(steam_col))
        side = parse_side(row.get(side_col))
        if round_num is None or steam_id is None or side is None:
            continue
        rosters[round_num].setdefault(steam_id, side)

    return rosters


def _overlay_event_rosters(parsed: ParsedDemo, rosters: dict[int, dict[int, Side]]) -> None:
    """Fold kill / damage participants into ``rosters`` via ``setdefault``
    so the tick-derived side wins, but rounds/players the tick table
    missed (or a demo with no ticks at all) still get a roster."""
    for df_name in (AwpyFrame.KILLS.value, AwpyFrame.DAMAGES.value):
        df = getattr(parsed, df_name, None)
        if df is None:
            continue
        for col_steam, col_side in (
            (AwpyColumn.ATTACKER_STEAMID.value, AwpyColumn.ATTACKER_SIDE.value),
            (AwpyColumn.VICTIM_STEAMID.value, AwpyColumn.VICTIM_SIDE.value),
        ):
            if col_steam not in df.columns or col_side not in df.columns:
                continue
            for row in df.iter_rows(named=True):
                round_num = to_int(row.get(AwpyColumn.ROUND_NUM.value))
                steam_id = to_int(row.get(col_steam))
                side = parse_side(row.get(col_side))
                if round_num is None or steam_id is None or side is None:
                    continue
                rosters[round_num].setdefault(steam_id, side)


def starting_sides(parsed: ParsedDemo) -> dict[int, str]:
    """Return ``{steam_id: "T" | "CT"}`` for each player's starting side.

    Reads from ``parsed.ticks`` so any player on the server pre-halftime
    gets a side — including those who survived early rounds without
    dealing or taking damage. The kill-event roster misses them.

    Filters to round ≤ 12 because sides flip at halftime; the earliest
    observed side per steamid in the first half is the player's
    ``side_start`` by definition. Players who only appear post-halftime
    (rare: mid-match substitutes) are excluded.
    """
    ticks = parsed.ticks
    if ticks is None:
        return {}

    side_col = pick_col(ticks, "side", "team_name")
    steam_col = pick_col(ticks, AwpyColumn.STEAMID.value, AwpyColumn.PLAYER_STEAMID.value)
    round_col = pick_col(ticks, AwpyColumn.ROUND_NUM.value, "round")
    tick_col = pick_col(ticks, AwpyColumn.TICK.value)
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
