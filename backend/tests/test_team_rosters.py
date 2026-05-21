"""Starting-side derivation: tick-based (not kill/damage based)."""

from __future__ import annotations

import polars as pl

from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.rosters import starting_sides


def _ticks(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "steamid": pl.Int64,
            "side": pl.Utf8,
        },
    )


def test_starting_sides_picks_up_player_with_no_combat_events() -> None:
    """Bug fix: a player who survived round 1 untouched still gets a side.

    The old worker derived side_start from the kill/damage roster, which
    misses anyone who neither killed nor took damage in round 1. The tick
    table has every active player at every tick, so the new helper sees
    them.
    """
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 1, "tick": 100, "steamid": 1, "side": "CT"},
                {"round_num": 1, "tick": 100, "steamid": 2, "side": "CT"},
                {"round_num": 1, "tick": 100, "steamid": 3, "side": "T"},
            ]
        ),
    )
    sides = starting_sides(parsed)
    assert sides == {1: "CT", 2: "CT", 3: "T"}


def test_starting_sides_uses_pre_halftime_only() -> None:
    """A player only ticked post-halftime is intentionally skipped.

    side_start means "side before the halftime flip" — post-halftime
    samples are flipped relative to that. Excluding rather than
    mis-attributing is the safer call.
    """
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 1, "tick": 100, "steamid": 1, "side": "T"},
                # Post-halftime sample for a different player.
                {"round_num": 13, "tick": 9999, "steamid": 2, "side": "CT"},
            ]
        ),
    )
    assert starting_sides(parsed) == {1: "T"}


def test_starting_sides_takes_earliest_observation() -> None:
    """First-half ticks are sampled by earliest tick, so the side returned
    is the player's true starting side even if later ticks were sorted in
    awpy's output in a different order."""
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                # Out-of-order to verify sort: round 1 sample comes second.
                {"round_num": 2, "tick": 5000, "steamid": 1, "side": "T"},
                {"round_num": 1, "tick": 100, "steamid": 1, "side": "T"},
            ]
        ),
    )
    assert starting_sides(parsed) == {1: "T"}


def test_starting_sides_handles_terrorist_aliases() -> None:
    """awpy sometimes emits TERRORIST / COUNTER-TERRORIST instead of T / CT."""
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 1, "tick": 100, "steamid": 1, "side": "TERRORIST"},
                {"round_num": 1, "tick": 100, "steamid": 2, "side": "COUNTER-TERRORIST"},
            ]
        ),
    )
    assert starting_sides(parsed) == {1: "T", 2: "CT"}


def test_starting_sides_no_ticks_returns_empty() -> None:
    """Graceful degradation when the demo lacks a ticks table."""
    parsed = ParsedDemo(ticks=None)
    assert starting_sides(parsed) == {}
