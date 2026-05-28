"""Trade kill detection over a synthetic kill stream."""

from __future__ import annotations

import polars as pl

from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.stats import PlayerStats
from app.analysis.stats.trades import compute_trades


def _kills(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "attacker_steamid": pl.Int64,
            "victim_steamid": pl.Int64,
            "attacker_side": pl.Utf8,
            "victim_side": pl.Utf8,
        },
    )


def test_trade_within_5s_credits_both_sides() -> None:
    """Enemy E kills our teammate T at tick 100; we kill E at tick 200 (≈1.6s @64).
    That's a trade kill for us and a traded death for T."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 99,
                    "victim_steamid": 2,
                    "attacker_side": "CT",
                    "victim_side": "T",
                },
                {
                    "round_num": 1,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 99,
                    "attacker_side": "T",
                    "victim_side": "CT",
                },
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    events = compute_trades(parsed, stats, tickrate=64)

    assert len(events) == 1
    assert events[0].victim == 2
    assert events[0].trader == 1
    assert stats[1].trade_kills == 1
    assert stats[2].trade_deaths == 1
    # The original killer doesn't accrue trade credit on either side.
    assert 99 not in stats or stats[99].trade_kills == 0


def test_trade_outside_window_does_not_count() -> None:
    """Avenge kill at tick 500 (6s @64) is too late to count as a trade."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 99,
                    "victim_steamid": 2,
                    "attacker_side": "CT",
                    "victim_side": "T",
                },
                {
                    "round_num": 1,
                    "tick": 500,
                    "attacker_steamid": 1,
                    "victim_steamid": 99,
                    "attacker_side": "T",
                    "victim_side": "CT",
                },
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    events = compute_trades(parsed, stats, tickrate=64)
    assert events == []
    assert stats == {} or all(s.trade_kills == 0 and s.trade_deaths == 0 for s in stats.values())


def test_trade_only_for_same_team_victim() -> None:
    """If the avenger and original victim were on different sides, NOT a trade
    (the original victim wasn't the avenger's teammate)."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 99,
                    "victim_steamid": 2,
                    "attacker_side": "CT",
                    "victim_side": "T",
                },
                # 1 is also on CT, so killing 99 isn't a "trade" of player 2.
                {
                    "round_num": 1,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 99,
                    "attacker_side": "CT",
                    "victim_side": "CT",
                },
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    events = compute_trades(parsed, stats)
    assert events == []


def test_trade_does_not_cross_round_boundaries() -> None:
    """Kill at tick 100 in round 1, revenge at tick 110 in round 2 (low absolute
    delta but different round) must not count."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 99,
                    "victim_steamid": 2,
                    "attacker_side": "CT",
                    "victim_side": "T",
                },
                {
                    "round_num": 2,
                    "tick": 110,
                    "attacker_steamid": 1,
                    "victim_steamid": 99,
                    "attacker_side": "T",
                    "victim_side": "CT",
                },
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    events = compute_trades(parsed, stats)
    assert events == []
