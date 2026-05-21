"""Utility metrics: throws, util damage, flash effects."""

from __future__ import annotations

import polars as pl

from app.analysis.core.side import Side
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.stats import PlayerStats
from app.analysis.stats.utility import compute_utility


def _grenades(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "thrower_steamid": pl.Int64,
            "grenade_type": pl.Utf8,
        },
    )


def _damages(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "attacker_steamid": pl.Int64,
            "victim_steamid": pl.Int64,
            "weapon": pl.Utf8,
            "dmg_health": pl.Int64,
        },
    )


def _flashes(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "attacker_steamid": pl.Int64,
            "flashed_steamid": pl.Int64,
            "blind_duration": pl.Float64,
        },
    )


def test_throws_by_type() -> None:
    parsed = ParsedDemo(
        grenades=_grenades(
            [
                {"round_num": 1, "tick": 100, "thrower_steamid": 1, "grenade_type": "smoke"},
                {"round_num": 1, "tick": 110, "thrower_steamid": 1, "grenade_type": "hegrenade"},
                {"round_num": 1, "tick": 120, "thrower_steamid": 1, "grenade_type": "molotov"},
                {"round_num": 1, "tick": 130, "thrower_steamid": 1, "grenade_type": "flashbang"},
                {"round_num": 1, "tick": 140, "thrower_steamid": 1, "grenade_type": "decoy"},
                {"round_num": 1, "tick": 150, "thrower_steamid": 2, "grenade_type": "smoke"},
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    compute_utility(parsed, stats, rosters={})

    assert stats[1].smokes_thrown == 1
    assert stats[1].molotovs_thrown == 1
    assert stats[1].flashes_thrown == 1
    assert stats[1].he_thrown == 1
    assert stats[1].decoys_thrown == 1
    assert stats[2].smokes_thrown == 1


def test_util_damage_accumulates() -> None:
    parsed = ParsedDemo(
        damages=_damages(
            [
                {"round_num": 1, "tick": 100, "attacker_steamid": 1, "victim_steamid": 9, "weapon": "hegrenade", "dmg_health": 40},
                {"round_num": 1, "tick": 110, "attacker_steamid": 1, "victim_steamid": 9, "weapon": "molotov", "dmg_health": 30},
                {"round_num": 1, "tick": 120, "attacker_steamid": 1, "victim_steamid": 8, "weapon": "ak47", "dmg_health": 70},
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    compute_utility(parsed, stats, rosters={})

    assert stats[1].he_damage == 40
    assert stats[1].molotov_damage == 30
    assert stats[1].util_damage_total == 70  # gun damage NOT counted


def test_flash_splits_enemies_vs_teammates_via_roster() -> None:
    parsed = ParsedDemo(
        flashes=_flashes(
            [
                # 1 flashes teammate 2.
                {"round_num": 1, "tick": 100, "attacker_steamid": 1, "flashed_steamid": 2, "blind_duration": 1.5},
                # 1 flashes enemy 99.
                {"round_num": 1, "tick": 110, "attacker_steamid": 1, "flashed_steamid": 99, "blind_duration": 2.0},
                # 1 self-flashes.
                {"round_num": 1, "tick": 120, "attacker_steamid": 1, "flashed_steamid": 1, "blind_duration": 0.5},
            ]
        )
    )
    rosters = {1: {1: Side.T, 2: Side.T, 99: Side.CT}}
    stats: dict[int, PlayerStats] = {}
    compute_utility(parsed, stats, rosters=rosters)

    assert stats[1].teammates_flashed == 1
    assert stats[1].enemies_flashed == 1
    assert stats[1].self_flashes == 1
    assert stats[1].flash_duration_delivered_sec == 4.0  # 1.5+2.0+0.5
