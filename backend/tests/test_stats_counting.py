"""Counting stats over a synthetic awpy-shaped ParsedDemo.

We don't depend on awpy itself here — we build polars DataFrames by hand
with the column names awpy produces and feed them through our stats code.
This lets us verify the aggregation logic without a real `.dem` fixture.
"""

from __future__ import annotations

import polars as pl

from app.analysis.parser import ParsedDemo
from app.analysis.stats import adr, compute_counting_stats


def _kills(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "attacker_steamid": pl.Int64,
            "victim_steamid": pl.Int64,
            "assister_steamid": pl.Int64,
            "weapon": pl.Utf8,
            "headshot": pl.Boolean,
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
            "dmg_health": pl.Int64,
        },
    )


def test_basic_kills_deaths_assists() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                # round 1: A kills B (with C assist, headshot), then A kills D
                {"round_num": 1, "tick": 100, "attacker_steamid": 1, "victim_steamid": 2, "assister_steamid": 3, "weapon": "ak47", "headshot": True},
                {"round_num": 1, "tick": 200, "attacker_steamid": 1, "victim_steamid": 4, "assister_steamid": None, "weapon": "ak47", "headshot": False},
                # round 2: D kills A
                {"round_num": 2, "tick": 300, "attacker_steamid": 4, "victim_steamid": 1, "assister_steamid": None, "weapon": "awp", "headshot": True},
            ]
        )
    )

    stats = compute_counting_stats(
        parsed,
        num_rounds=2,
        mvp_steam_ids_per_round={},
        opening_killer_per_round={},
        opening_victim_per_round={},
    )

    a = stats[1]
    assert a.kills == 2
    assert a.deaths == 1
    assert a.assists == 0
    assert a.headshot_kills == 1
    assert a.headshot_percent == 50.0
    assert a.kd_ratio == 2.0

    b = stats[2]
    assert b.kills == 0
    assert b.deaths == 1
    assert b.assists == 0

    c = stats[3]
    assert c.assists == 1
    assert c.kills == 0


def test_multi_kill_counters() -> None:
    """Player 1 gets a 3K in round 1; player 2 gets a 2K in round 1."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {"round_num": 1, "tick": 100, "attacker_steamid": 1, "victim_steamid": 5, "assister_steamid": None, "weapon": "ak47", "headshot": False},
                {"round_num": 1, "tick": 110, "attacker_steamid": 1, "victim_steamid": 6, "assister_steamid": None, "weapon": "ak47", "headshot": False},
                {"round_num": 1, "tick": 120, "attacker_steamid": 1, "victim_steamid": 7, "assister_steamid": None, "weapon": "ak47", "headshot": False},
                {"round_num": 1, "tick": 130, "attacker_steamid": 2, "victim_steamid": 8, "assister_steamid": None, "weapon": "m4a1", "headshot": False},
                {"round_num": 1, "tick": 140, "attacker_steamid": 2, "victim_steamid": 9, "assister_steamid": None, "weapon": "m4a1", "headshot": False},
            ]
        )
    )
    stats = compute_counting_stats(
        parsed,
        num_rounds=1,
        mvp_steam_ids_per_round={},
        opening_killer_per_round={},
        opening_victim_per_round={},
    )
    assert stats[1].multi_3k == 1
    assert stats[1].multi_2k == 0  # the 3K doesn't also count as 2K
    assert stats[2].multi_2k == 1
    assert stats[2].multi_3k == 0


def test_damage_and_adr() -> None:
    parsed = ParsedDemo(
        damages=_damages(
            [
                {"round_num": 1, "tick": 100, "attacker_steamid": 1, "victim_steamid": 2, "dmg_health": 80},
                {"round_num": 1, "tick": 110, "attacker_steamid": 1, "victim_steamid": 3, "dmg_health": 100},
                {"round_num": 2, "tick": 200, "attacker_steamid": 1, "victim_steamid": 4, "dmg_health": 40},
            ]
        )
    )
    stats = compute_counting_stats(
        parsed,
        num_rounds=4,
        mvp_steam_ids_per_round={},
        opening_killer_per_round={},
        opening_victim_per_round={},
    )
    rec = stats[1]
    assert rec.damage_dealt == 220
    # 220 dmg over 4 rounds = 55.0 ADR
    assert adr(rec, num_rounds=4) == 55.0


def test_mvp_and_opening_counters() -> None:
    parsed = ParsedDemo()  # no events; just counter aggregation paths
    stats = compute_counting_stats(
        parsed,
        num_rounds=4,
        mvp_steam_ids_per_round={1: 7, 2: 7, 3: 9, 4: None},
        opening_killer_per_round={1: 11, 2: 12, 3: None, 4: 11},
        opening_victim_per_round={1: 21, 2: 22, 3: None, 4: 23},
    )
    assert stats[7].mvp_rounds == 2
    assert stats[9].mvp_rounds == 1
    assert stats[11].opening_kills == 2
    assert stats[12].opening_kills == 1
    assert stats[21].opening_deaths == 1
    assert stats[23].opening_deaths == 1


def test_self_kills_and_friendly_assists_ignored() -> None:
    """Suicide kills (attacker == victim) shouldn't count as a kill."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {"round_num": 1, "tick": 100, "attacker_steamid": 1, "victim_steamid": 1, "assister_steamid": 1, "weapon": "hegrenade", "headshot": False},
                {"round_num": 1, "tick": 110, "attacker_steamid": 2, "victim_steamid": 3, "assister_steamid": 2, "weapon": "ak47", "headshot": False},
            ]
        )
    )
    stats = compute_counting_stats(
        parsed,
        num_rounds=1,
        mvp_steam_ids_per_round={},
        opening_killer_per_round={},
        opening_victim_per_round={},
    )
    # Player 1 self-kill: no kill credit, just a death.
    assert stats[1].kills == 0
    assert stats[1].deaths == 1
    # Player 2 killed player 3, but should not get assist credit for own kill.
    assert stats[2].kills == 1
    assert stats[2].assists == 0
