"""1vN clutch detection.

For each round we walk the kill sequence; the first moment one side has
exactly one player alive and the opposing side still has ≥1 player alive
is the canonical "clutch attempt" for that round. The lone survivor's
team winning the round = clutch won.

Subsequent kills within the same round don't produce additional clutch
events (e.g. a 1v3 → kills two enemies → ends as 1v1; we still count it
as a 1v3, not a 1v1, because the entrance condition was 1v3).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.analysis.parser import ParsedDemo
from app.analysis.round_meta import RoundMeta
from app.analysis.stats import PlayerStats


def compute_clutches(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
    *,
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
) -> None:
    """Walk each round's kill sequence and credit 1vN attempts/wins."""
    if parsed.kills is None:
        return

    kills_by_round: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in parsed.kills.iter_rows(named=True):
        round_num = _int(row.get("round_num"))
        if round_num is None:
            continue
        victim = _int(row.get("victim_steamid"))
        tick = _int(row.get("tick"))
        if victim is None or tick is None:
            continue
        kills_by_round[round_num].append(
            {"tick": tick, "victim": victim, "victim_side": _normalise_side(row.get("victim_side"))}
        )

    rounds_by_num = {r.round_number: r for r in rounds}

    for round_num, kills in kills_by_round.items():
        round_meta = rounds_by_num.get(round_num)
        roster = rosters.get(round_num, {})
        if not roster:
            continue

        t_alive: set[int] = {sid for sid, side in roster.items() if side == "T"}
        ct_alive: set[int] = {sid for sid, side in roster.items() if side == "CT"}

        kills.sort(key=lambda k: k["tick"])
        for k in kills:
            victim_id: int = int(k["victim"])  # narrow from Optional for set ops
            side = k["victim_side"] or roster.get(victim_id)
            if side == "T":
                t_alive.discard(victim_id)
            elif side == "CT":
                ct_alive.discard(victim_id)

            t_count, ct_count = len(t_alive), len(ct_alive)

            clutcher: int | None = None
            opponents: int = 0
            clutcher_side: str | None = None

            if t_count == 1 and ct_count >= 1:
                clutcher = next(iter(t_alive))
                opponents = ct_count
                clutcher_side = "T"
            elif ct_count == 1 and t_count >= 1:
                clutcher = next(iter(ct_alive))
                opponents = t_count
                clutcher_side = "CT"

            if clutcher is None or not (1 <= opponents <= 5):
                continue

            rec = _ensure(stats, clutcher)
            _bump_attempt(rec, opponents)
            if round_meta is not None and round_meta.winner_side == clutcher_side:
                _bump_win(rec, opponents)
            # One clutch attempt per round.
            break


def _bump_attempt(rec: PlayerStats, n: int) -> None:
    if n == 1:
        rec.clutch_1v1_att += 1
    elif n == 2:
        rec.clutch_1v2_att += 1
    elif n == 3:
        rec.clutch_1v3_att += 1
    elif n == 4:
        rec.clutch_1v4_att += 1
    elif n == 5:
        rec.clutch_1v5_att += 1


def _bump_win(rec: PlayerStats, n: int) -> None:
    if n == 1:
        rec.clutch_1v1_won += 1
    elif n == 2:
        rec.clutch_1v2_won += 1
    elif n == 3:
        rec.clutch_1v3_won += 1
    elif n == 4:
        rec.clutch_1v4_won += 1
    elif n == 5:
        rec.clutch_1v5_won += 1


def _ensure(stats: dict[int, PlayerStats], steam_id: int) -> PlayerStats:
    if steam_id not in stats:
        stats[steam_id] = PlayerStats(steam_id=steam_id)
    return stats[steam_id]


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _normalise_side(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).upper()
    if s in ("T", "TERRORIST", "TERRORISTS"):
        return "T"
    if s in ("CT", "COUNTER-TERRORIST", "COUNTERTERRORIST", "COUNTER_TERRORIST"):
        return "CT"
    return None


__all__ = ["compute_clutches"]
