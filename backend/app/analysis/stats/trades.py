"""Trade kill detection.

A "trade kill" is when player A kills player B within 5 seconds of B
killing one of A's teammates. The teammate's death counts as a "traded
death" (good — quickly avenged) and A gets a "trade kill" credit.

We compute both at once and emit:

  * mutations on the shared stats dict (trade_kills, trade_deaths)
  * a list of ``TradeEvent`` entries describing which deaths were traded
    — consumed by KAST detection (the "T" in K/A/S/T).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from app.analysis.core.coerce import to_int
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.core.side import parse_side
from app.analysis.stats.player_stats import PlayerStats
from app.analysis.stats.base import ComputeContext, StatComputer
from app.analysis.stats.base import get_or_create

TICKRATE_DEFAULT = 64
TRADE_WINDOW_SECONDS = 5.0


@dataclass(frozen=True)
class TradeEvent:
    """One traded death.

    ``victim`` died at ``victim_death_tick``; ``trader`` revenge-killed
    ``original_killer`` at ``trade_tick``, and ``trade_tick - victim_death_tick``
    is within ``TRADE_WINDOW_SECONDS``.
    """

    round_num: int
    victim: int
    victim_death_tick: int
    original_killer: int
    trader: int
    trade_tick: int


def compute_trades(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
    *,
    tickrate: int = TICKRATE_DEFAULT,
) -> list[TradeEvent]:
    """Detect trades; mutate ``stats`` and return the trade-event list."""
    events: list[TradeEvent] = []
    if parsed.kills is None:
        return events

    window_ticks = int(TRADE_WINDOW_SECONDS * tickrate)

    # Group kills by round so we don't accidentally pair kills across rounds.
    kills_by_round: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in parsed.kills.iter_rows(named=True):
        round_num = to_int(row.get("round_num"))
        attacker = to_int(row.get("attacker_steamid"))
        victim = to_int(row.get("victim_steamid"))
        tick = to_int(row.get("tick"))
        if round_num is None or attacker is None or victim is None or tick is None:
            continue
        if attacker == victim:
            continue
        kills_by_round[round_num].append(
            {
                "tick": tick,
                "attacker": attacker,
                "victim": victim,
                "attacker_side": parse_side(row.get("attacker_side")),
                "victim_side": parse_side(row.get("victim_side")),
            }
        )

    for round_num, kills in kills_by_round.items():
        kills.sort(key=lambda k: k["tick"])
        for i, k2 in enumerate(kills):
            # Look at earlier kills in this round (within the time window)
            # to see if k2 is a trade for any of them.
            for j in range(i - 1, -1, -1):
                k1 = kills[j]
                if k2["tick"] - k1["tick"] > window_ticks:
                    break
                # k1: original_killer kills victim_of_k1.
                # k2: trader kills the original_killer.
                if k1["attacker"] != k2["victim"]:
                    continue
                # Victim of k1 must be on the same side as k2's killer (trader).
                if (
                    k1["victim_side"] is not None
                    and k2["attacker_side"] is not None
                    and k1["victim_side"] != k2["attacker_side"]
                ):
                    continue
                events.append(
                    TradeEvent(
                        round_num=round_num,
                        victim=k1["victim"],
                        victim_death_tick=k1["tick"],
                        original_killer=k1["attacker"],
                        trader=k2["attacker"],
                        trade_tick=k2["tick"],
                    )
                )
                get_or_create(stats, k2["attacker"]).trade_kills += 1
                get_or_create(stats, k1["victim"]).trade_deaths += 1
                break  # one trade credit per kill at most

    return events


__all__ = [
    "TICKRATE_DEFAULT",
    "TRADE_WINDOW_SECONDS",
    "TradeEvent",
    "TradesComputer",
    "compute_trades",
]


class TradesComputer(StatComputer):
    """Detect trade kills (kill within ``TRADE_WINDOW_SECONDS`` of teammate's death).

    Writes the full ``TradeEvent`` list to ``ctx.trades`` for ``KastComputer``
    to consume — KASTComputer's ``T`` (traded death) component reads it.
    """

    name = "trades"

    def compute(self, ctx: ComputeContext) -> None:
        ctx.trades = compute_trades(ctx.parsed, ctx.stats.as_dict(), tickrate=ctx.tickrate)
