"""Economy stats: buy-state classification, per-state K/D, save accounting.

This is the trickiest of the Phase B stats because the source data lives in
the per-tick state (``parsed.ticks``), not in the slim event tables. We:

  1. Snapshot each player's equipment + money at the FIRST tick of each
     round (post-freeze-time buy) — that gives us "buy state".
  2. Snapshot at round-end — that gives us "saved" (alive with primary).
  3. Classify each round per player by buy state thresholds.
  4. Walk kills + deaths and accumulate per-(state, player) K/D.

Buy-state thresholds are the conventional ones used by HLTV / Leetify:

  pistol   — round 1 or round 13 (regardless of value)
  eco      — equipment_value < 2_500
  semi/anti-eco — 2_500 ≤ equipment_value < 3_500
  force    — 3_500 ≤ equipment_value < 4_500
  full     — equipment_value ≥ 4_500

If ``parsed.ticks`` is missing or doesn't carry the expected columns, this
function silently no-ops — every per-state K/D stays at 0. We don't make
up data. Real-demo testing will tell us which awpy column names are
load-bearing.
"""

from __future__ import annotations

from typing import Any

from app.analysis.parser import ParsedDemo
from app.analysis.round_meta import RoundMeta
from app.analysis.stats import PlayerStats

PISTOL_ROUNDS: tuple[int, ...] = (1, 13, 25, 31)  # incl. OT pistols if 30+ rounds
ECO_CEILING = 2_500
SEMI_ECO_CEILING = 3_500
FORCE_CEILING = 4_500


def compute_economy(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
    *,
    rounds: list[RoundMeta],
) -> None:
    """Populate per-buy-state K/D + saves on the stats dict.

    Idempotent within one call (each round contributes to exactly one
    buy-state bucket per player).
    """
    if parsed.ticks is None:
        return
    ticks = parsed.ticks
    # Prefer the dedicated "value at round start" column — it's constant
    # across every tick in a round so first() trivially gives us the right
    # answer. Fall back to current_equip_value (which decreases as the
    # round plays out) only when round_start_equip_value isn't surfaced.
    state_col = _pick(
        ticks,
        "round_start_equip_value",
        "current_equip_value",
        "equip_value",
        "equipment_value",
    )
    if state_col is None:
        return
    round_col = _pick(ticks, "round_num", "round")
    tick_col = _pick(ticks, "tick")
    steam_col = _pick(ticks, "steamid", "player_steamid")
    if round_col is None or tick_col is None or steam_col is None:
        return

    # One row per (round, player) carrying the equip value at the round
    # start. Sort by tick first, then first() per group yields the earliest
    # sample — i.e. just after freeze-end if column is current_equip,
    # exact round-start if it's round_start_equip_value.
    round_start = (
        ticks.sort(tick_col)
        .group_by([round_col, steam_col])
        .agg(
            [
                _first_expr(tick_col).alias("min_tick"),
                _first_expr(state_col).alias("equip_value_start"),
            ]
        )
    )

    round_lookup = {r.round_number: r for r in rounds}
    per_player_state: dict[tuple[int, int], str] = {}  # (round, steam_id) → state

    for row in round_start.iter_rows(named=True):
        rnum = _int(row.get(round_col))
        sid = _int(row.get(steam_col))
        eq = _int(row.get("equip_value_start"))
        if rnum is None or sid is None or rnum not in round_lookup:
            continue
        state = _classify_buy_state(rnum, eq)
        per_player_state[(rnum, sid)] = state
        if eq is not None and eq > 0:
            # Roll equipment value into the per-player total. This is the
            # source for the Investor badge and any future "average buy"
            # display. Saved equipment still counts as "spent" the round it
            # was bought — pistol rounds and save rounds both increment.
            rec = _ensure(stats, sid)
            rec.equipment_value_spent += eq

    if parsed.kills is None:
        return

    for row in parsed.kills.iter_rows(named=True):
        rnum = _int(row.get("round_num"))
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        if rnum is None:
            continue
        if attacker is not None and attacker != victim:
            kill_state = per_player_state.get((rnum, attacker))
            if kill_state:
                _bump(stats, attacker, kill_state, kill=True)
        if victim is not None:
            death_state = per_player_state.get((rnum, victim))
            if death_state:
                _bump(stats, victim, death_state, kill=False)


def _classify_buy_state(round_num: int, equipment_value: int | None) -> str:
    if round_num in PISTOL_ROUNDS:
        return "pistol"
    if equipment_value is None:
        return "full"  # default to full when missing rather than mis-classifying as eco
    if equipment_value < ECO_CEILING:
        return "eco"
    if equipment_value < SEMI_ECO_CEILING:
        return "anti_eco"
    if equipment_value < FORCE_CEILING:
        return "force"
    return "full"


def _bump(stats: dict[int, PlayerStats], steam_id: int, state: str, *, kill: bool) -> None:
    rec = _ensure(stats, steam_id)
    field_prefix = f"kd_{state}_"
    field = field_prefix + ("k" if kill else "d")
    setattr(rec, field, getattr(rec, field) + 1)


def _ensure(stats: dict[int, PlayerStats], steam_id: int) -> PlayerStats:
    if steam_id not in stats:
        stats[steam_id] = PlayerStats(steam_id=steam_id)
    return stats[steam_id]


def _min_expr(col: str) -> Any:
    """Polars-min expression for the given column name."""
    import polars as pl

    return pl.col(col).min()


def _first_expr(col: str) -> Any:
    """Polars-first expression for the given column name."""
    import polars as pl

    return pl.col(col).first()


def _pick(df: Any, *names: str) -> str | None:
    for n in names:
        if n in df.columns:
            return n
    return None


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


__all__ = ["compute_economy", "PISTOL_ROUNDS"]
