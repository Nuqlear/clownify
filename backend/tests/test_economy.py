"""Economy: buy-state classification + per-state K/D."""

from __future__ import annotations

import polars as pl

from app.analysis.stats.economy import compute_economy
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.round_meta import RoundMeta
from app.analysis.stats import PlayerStats


def _ticks(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "steamid": pl.Int64,
            "current_equip_value": pl.Int64,
        },
    )


def _kills(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "attacker_steamid": pl.Int64,
            "victim_steamid": pl.Int64,
        },
    )


def test_buy_state_classification_pistol_round() -> None:
    """Round 1 is always pistol regardless of equipment value."""
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 1, "tick": 100, "steamid": 1, "current_equip_value": 800},
                {"round_num": 1, "tick": 200, "steamid": 1, "current_equip_value": 1200},
            ]
        ),
        kills=_kills(
            [
                {"round_num": 1, "tick": 150, "attacker_steamid": 1, "victim_steamid": 2},
            ]
        ),
    )
    rounds = [RoundMeta(round_number=1)]
    stats: dict[int, PlayerStats] = {}
    compute_economy(parsed, stats, rounds=rounds)

    # Round 1 is pistol → kill goes into kd_pistol_k.
    assert stats[1].kd_pistol_k == 1
    assert stats[1].kd_eco_k == 0
    assert stats[1].kd_full_k == 0


def test_buy_state_classification_full_buy_in_round_5() -> None:
    """Equipment value > 4500 in a non-pistol round → full buy."""
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 5, "tick": 1000, "steamid": 1, "current_equip_value": 5200},
            ]
        ),
        kills=_kills(
            [
                {"round_num": 5, "tick": 1100, "attacker_steamid": 1, "victim_steamid": 2},
            ]
        ),
    )
    rounds = [RoundMeta(round_number=5)]
    stats: dict[int, PlayerStats] = {}
    compute_economy(parsed, stats, rounds=rounds)

    assert stats[1].kd_full_k == 1
    assert stats[1].kd_pistol_k == 0
    assert stats[1].kd_eco_k == 0


def test_buy_state_classification_eco() -> None:
    """Equipment value < 2500 in a non-pistol round → eco."""
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                {"round_num": 7, "tick": 1000, "steamid": 1, "current_equip_value": 1200},
            ]
        ),
        kills=_kills(
            [
                {"round_num": 7, "tick": 1100, "attacker_steamid": 1, "victim_steamid": 2},
                # 1 also dies later that round
                {"round_num": 7, "tick": 1200, "attacker_steamid": 3, "victim_steamid": 1},
            ]
        ),
    )
    rounds = [RoundMeta(round_number=7)]
    stats: dict[int, PlayerStats] = {}
    compute_economy(parsed, stats, rounds=rounds)

    # Both 1's kill AND 1's death classify into eco for player 1.
    assert stats[1].kd_eco_k == 1
    assert stats[1].kd_eco_d == 1


def test_equipment_value_spent_sums_round_starts() -> None:
    """Each round's starting equipment value is summed into the player total."""
    parsed = ParsedDemo(
        ticks=_ticks(
            [
                # Round 1 — pistol round, 800
                {"round_num": 1, "tick": 100, "steamid": 1, "current_equip_value": 800},
                # Round 2 — eco, 1200
                {"round_num": 2, "tick": 1000, "steamid": 1, "current_equip_value": 1200},
                # Round 5 — full buy, 5200
                {"round_num": 5, "tick": 4000, "steamid": 1, "current_equip_value": 5200},
            ]
        ),
        kills=_kills([]),
    )
    rounds = [RoundMeta(round_number=1), RoundMeta(round_number=2), RoundMeta(round_number=5)]
    stats: dict[int, PlayerStats] = {}
    compute_economy(parsed, stats, rounds=rounds)

    assert stats[1].equipment_value_spent == 800 + 1200 + 5200


def test_no_ticks_data_means_no_economy_stats() -> None:
    """Without ticks DF, we don't fabricate per-buy-state K/D — leave at 0."""
    parsed = ParsedDemo(
        kills=_kills([{"round_num": 7, "tick": 100, "attacker_steamid": 1, "victim_steamid": 2}])
    )
    rounds = [RoundMeta(round_number=7)]
    stats: dict[int, PlayerStats] = {}
    compute_economy(parsed, stats, rounds=rounds)

    # No equipment data → no per-state K/D.
    assert stats == {} or all(
        s.kd_eco_k + s.kd_pistol_k + s.kd_force_k + s.kd_full_k + s.kd_anti_eco_k == 0
        for s in stats.values()
    )
