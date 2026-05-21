"""``StatComputer`` ABC + ``ComputeContext`` + ``StatsAccumulator``.

Parallels ``app.analysis.detectors.base``: every stats computer follows
the same shape (``compute(ctx) -> None`` mutating ``ctx.stats``), and the
shared accumulator eliminates the per-module ``_ensure`` duplication.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Iterator

from app.analysis.core.side import Side
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.round_meta import RoundMeta
from app.analysis.stats.player_stats import PlayerStats

if TYPE_CHECKING:
    from app.analysis.stats.trades import TradeEvent


class StatsAccumulator:
    """Wraps ``dict[int, PlayerStats]`` with a get-or-create accessor."""

    def __init__(self) -> None:
        self._d: dict[int, PlayerStats] = {}

    def get(self, steam_id: int) -> PlayerStats:
        rec = self._d.get(steam_id)
        if rec is None:
            rec = PlayerStats(steam_id=steam_id)
            self._d[steam_id] = rec
        return rec

    def as_dict(self) -> dict[int, PlayerStats]:
        return self._d

    def replace_with(self, mapping: dict[int, PlayerStats]) -> None:
        """Replace the backing dict — used by ``CountingStatsComputer`` which
        returns the full set of new records in one batch."""
        self._d = mapping

    def __iter__(self) -> Iterator[PlayerStats]:
        return iter(self._d.values())


def get_or_create(stats: dict[int, PlayerStats], steam_id: int) -> PlayerStats:
    """``StatsAccumulator.get`` as a free function over a raw dict.

    Used by the per-feature compute helpers that operate on
    ``ctx.stats.as_dict()`` directly (KAST, clutches, trades, utility,
    economy) — they receive the dict, not the accumulator.
    """
    rec = stats.get(steam_id)
    if rec is None:
        rec = PlayerStats(steam_id=steam_id)
        stats[steam_id] = rec
    return rec


class ComputeContext:
    """Shared inputs for every ``StatComputer``.

    Mirrors ``DetectionContext``: built once per match by ``parser_worker``,
    consumed by computers in ``ALL_COMPUTERS`` order. ``trades`` is a
    producer-consumer hand-off — ``TradesComputer`` fills it; ``KastComputer``
    reads it.
    """

    def __init__(
        self,
        *,
        parsed: ParsedDemo,
        rounds: list[RoundMeta],
        rosters: dict[int, dict[int, Side]],
        mvp_per_round: dict[int, int | None],
        opening_killer_per_round: dict[int, int | None],
        opening_victim_per_round: dict[int, int | None],
        round_winner_sides: dict[int, Side | None],
        tickrate: int = 64,
    ) -> None:
        self.parsed = parsed
        self.rounds = rounds
        self.rounds_by_num = {r.round_number: r for r in rounds}
        self.rosters = rosters
        self.mvp_per_round = mvp_per_round
        self.opening_killer_per_round = opening_killer_per_round
        self.opening_victim_per_round = opening_victim_per_round
        self.round_winner_sides = round_winner_sides
        self.tickrate = tickrate
        self.stats = StatsAccumulator()
        self.trades: list[TradeEvent] = []

    @property
    def num_rounds(self) -> int:
        return len(self.rounds)


class StatComputer(ABC):
    """One pass over ``ParsedDemo`` that mutates ``ctx.stats``."""

    name: str

    @abstractmethod
    def compute(self, ctx: ComputeContext) -> None: ...


__all__ = [
    "ComputeContext",
    "StatComputer",
    "StatsAccumulator",
    "get_or_create",
]
