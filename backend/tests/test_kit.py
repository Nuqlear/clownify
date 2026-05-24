"""Defuse-kit ownership per round (No Kit badge + record source).

Counts rounds where the player *held* a kit during live play — max
has_defuser over [start_tick (freeze-end), end_tick]. The freeze-end lower
bound is what makes buy→refund churn invisible.
"""

from __future__ import annotations

import polars as pl

from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.round_meta import RoundMeta
from app.analysis.stats import PlayerStats
from app.analysis.stats.kit import compute_kit_ownership


def _ticks(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "steamid": pl.Int64,
            "has_defuser": pl.Boolean,
        },
    )


# Round 1 goes live at tick 100 and ends at 900. Ticks before 100 are freeze.
ROUND_1 = RoundMeta(round_number=1, start_tick=100, end_tick=900)


def test_holds_kit_through_live_round_counts_one() -> None:
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 1, "tick": 150, "steamid": 1, "has_defuser": True},
                {"round_num": 1, "tick": 500, "steamid": 1, "has_defuser": True},
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    compute_kit_ownership(parsed, stats, rounds=[ROUND_1])
    assert stats[1].defuse_kit_rounds == 1


def test_buy_then_refund_during_freeze_not_counted() -> None:
    """Kit held only during freeze (tick < start_tick), refunded before live.

    The whole point of the freeze-end lower bound: the kit reads True at
    tick 50 (freeze) but the player walked into the live round with nothing.
    """
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 1, "tick": 50, "steamid": 1, "has_defuser": True},
                {"round_num": 1, "tick": 150, "steamid": 1, "has_defuser": False},
                {"round_num": 1, "tick": 500, "steamid": 1, "has_defuser": False},
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    compute_kit_ownership(parsed, stats, rounds=[ROUND_1])
    assert stats.get(1, PlayerStats(steam_id=1)).defuse_kit_rounds == 0


def test_bought_a_few_seconds_into_live_round_counted() -> None:
    """Buytime extends past freeze — a kit bought at tick 150 still counts."""
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 1, "tick": 100, "steamid": 1, "has_defuser": False},
                {"round_num": 1, "tick": 150, "steamid": 1, "has_defuser": True},
                {"round_num": 1, "tick": 500, "steamid": 1, "has_defuser": True},
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    compute_kit_ownership(parsed, stats, rounds=[ROUND_1])
    assert stats[1].defuse_kit_rounds == 1


def test_ticks_after_round_end_ignored() -> None:
    """has_defuser True only after end_tick (next round's freeze) → 0."""
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 1, "tick": 500, "steamid": 1, "has_defuser": False},
                {"round_num": 1, "tick": 950, "steamid": 1, "has_defuser": True},
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    compute_kit_ownership(parsed, stats, rounds=[ROUND_1])
    assert stats.get(1, PlayerStats(steam_id=1)).defuse_kit_rounds == 0


def test_counts_distinct_rounds_per_player() -> None:
    rounds = [
        RoundMeta(round_number=1, start_tick=100, end_tick=900),
        RoundMeta(round_number=2, start_tick=1100, end_tick=1900),
        RoundMeta(round_number=3, start_tick=2100, end_tick=2900),
    ]
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                # Player 1: kit in rounds 1 and 3, not 2.
                {"round_num": 1, "tick": 200, "steamid": 1, "has_defuser": True},
                {"round_num": 2, "tick": 1200, "steamid": 1, "has_defuser": False},
                {"round_num": 3, "tick": 2200, "steamid": 1, "has_defuser": True},
                # Player 2: kit in round 2 only.
                {"round_num": 2, "tick": 1200, "steamid": 2, "has_defuser": True},
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    compute_kit_ownership(parsed, stats, rounds=rounds)
    assert stats[1].defuse_kit_rounds == 2
    assert stats[2].defuse_kit_rounds == 1


def test_no_ticks_is_noop() -> None:
    parsed = ParsedDemo()
    stats: dict[int, PlayerStats] = {}
    compute_kit_ownership(parsed, stats, rounds=[ROUND_1])
    assert stats == {}


def test_missing_has_defuser_column_is_noop() -> None:
    """Older demos without the prop must not fabricate counts."""
    ticks = pl.DataFrame(
        [{"round_num": 1, "tick": 150, "steamid": 1}],
        schema={"round_num": pl.Int64, "tick": pl.Int64, "steamid": pl.Int64},
    )
    parsed = ParsedDemo(ticks=ticks)
    stats: dict[int, PlayerStats] = {}
    compute_kit_ownership(parsed, stats, rounds=[ROUND_1])
    assert stats == {}


def test_rounds_without_tick_window_skipped() -> None:
    """A round with no start/end tick (data gap) contributes nothing."""
    parsed = ParsedDemo(
        ticks=_ticks([{"round_num": 1, "tick": 150, "steamid": 1, "has_defuser": True}])
    )
    stats: dict[int, PlayerStats] = {}
    compute_kit_ownership(parsed, stats, rounds=[RoundMeta(round_number=1)])
    assert stats == {}
