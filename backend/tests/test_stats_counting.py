"""Counting stats over a synthetic awpy-shaped ParsedDemo.

We don't depend on awpy itself here — we build polars DataFrames by hand
with the column names awpy produces and feed them through our stats code.
This lets us verify the aggregation logic without a real `.dem` fixture.
"""

from __future__ import annotations

import polars as pl

from app.analysis.core.side import Side
from app.analysis.parsing.parsed_demo import ParsedDemo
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
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "assister_steamid": 3,
                    "weapon": "ak47",
                    "headshot": True,
                },
                {
                    "round_num": 1,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 4,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
                # round 2: D kills A
                {
                    "round_num": 2,
                    "tick": 300,
                    "attacker_steamid": 4,
                    "victim_steamid": 1,
                    "assister_steamid": None,
                    "weapon": "awp",
                    "headshot": True,
                },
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
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 5,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
                {
                    "round_num": 1,
                    "tick": 110,
                    "attacker_steamid": 1,
                    "victim_steamid": 6,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
                {
                    "round_num": 1,
                    "tick": 120,
                    "attacker_steamid": 1,
                    "victim_steamid": 7,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
                {
                    "round_num": 1,
                    "tick": 130,
                    "attacker_steamid": 2,
                    "victim_steamid": 8,
                    "assister_steamid": None,
                    "weapon": "m4a1",
                    "headshot": False,
                },
                {
                    "round_num": 1,
                    "tick": 140,
                    "attacker_steamid": 2,
                    "victim_steamid": 9,
                    "assister_steamid": None,
                    "weapon": "m4a1",
                    "headshot": False,
                },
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


def test_multi_kill_excludes_teammate_kills() -> None:
    """4 enemy kills + 1 teammate kill counts as a 4K, not a 5K."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
                {
                    "round_num": 1,
                    "tick": 110,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
                {
                    "round_num": 1,
                    "tick": 120,
                    "attacker_steamid": 1,
                    "victim_steamid": 23,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
                {
                    "round_num": 1,
                    "tick": 130,
                    "attacker_steamid": 1,
                    "victim_steamid": 24,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
                # teammate frag (player 2 is on T with player 1) — must not lift the tier to 5K
                {
                    "round_num": 1,
                    "tick": 140,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "assister_steamid": None,
                    "weapon": "hegrenade",
                    "headshot": False,
                },
            ]
        )
    )
    stats = compute_counting_stats(
        parsed,
        num_rounds=1,
        mvp_steam_ids_per_round={},
        opening_killer_per_round={},
        opening_victim_per_round={},
        rosters={1: {1: Side.T, 2: Side.T, 21: Side.CT, 22: Side.CT, 23: Side.CT, 24: Side.CT}},
        round_winner_sides={1: Side.T},
    )
    assert stats[1].multi_4k == 1
    assert stats[1].multi_5k == 0


def test_damage_and_adr() -> None:
    parsed = ParsedDemo(
        damages=_damages(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "dmg_health": 80,
                },
                {
                    "round_num": 1,
                    "tick": 110,
                    "attacker_steamid": 1,
                    "victim_steamid": 3,
                    "dmg_health": 100,
                },
                {
                    "round_num": 2,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 4,
                    "dmg_health": 40,
                },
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


def test_per_side_counters_across_halftime() -> None:
    """Player 1 starts T (rounds 1-12), flips to CT (rounds 13+).

    Verifies that kills, deaths, damage, openings, and round counts are
    attributed to the side the player was on for that specific round —
    not the side they started the match on.
    """
    # Round 1 (player 1 = T): kills player 2 (CT). Player 1 takes opening kill.
    # Round 13 (player 1 = CT after halftime flip): killed by player 2 (T).
    # Player 1 takes opening death that round.
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": True,
                },
                {
                    "round_num": 13,
                    "tick": 500,
                    "attacker_steamid": 2,
                    "victim_steamid": 1,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
            ]
        ),
        damages=_damages(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "dmg_health": 100,
                },
                {
                    "round_num": 13,
                    "tick": 500,
                    "attacker_steamid": 2,
                    "victim_steamid": 1,
                    "dmg_health": 100,
                },
            ]
        ),
    )

    # Rosters reflect the halftime side flip. Player 1: T → CT. Player 2: CT → T.
    rosters: dict[int, dict[int, Side]] = {
        1: {1: Side.T, 2: Side.CT},
        13: {1: Side.CT, 2: Side.T},
    }
    round_winner_sides = {1: Side.T, 13: Side.T}

    stats = compute_counting_stats(
        parsed,
        num_rounds=24,
        mvp_steam_ids_per_round={},
        opening_killer_per_round={1: 1, 13: 2},
        opening_victim_per_round={1: 2, 13: 1},
        rosters=rosters,
        round_winner_sides=round_winner_sides,
    )

    p1 = stats[1]
    assert p1.t_kills == 1
    assert p1.ct_kills == 0
    assert p1.t_deaths == 0
    assert p1.ct_deaths == 1
    assert p1.t_damage_dealt == 100
    assert p1.ct_damage_dealt == 0
    assert p1.t_opening_kills == 1
    assert p1.ct_opening_kills == 0
    assert p1.t_opening_deaths == 0
    assert p1.ct_opening_deaths == 1
    # Player 1 was rostered in 2 rounds (1 as T, 1 as CT). Both rounds were T-wins.
    assert p1.t_rounds == 1
    assert p1.ct_rounds == 1
    assert p1.t_round_wins == 1  # round 1: on T, T won
    assert p1.ct_round_wins == 0  # round 13: on CT, T won

    p2 = stats[2]
    assert p2.ct_kills == 0
    assert p2.t_kills == 1  # rd 13: p2 was T-side
    assert p2.t_deaths == 0
    assert p2.ct_deaths == 1  # rd 1: p2 was CT-side
    assert p2.t_round_wins == 1
    assert p2.ct_round_wins == 0


def test_per_side_counters_null_without_rosters() -> None:
    """When rosters/winner_sides are omitted, per-side fields stay None."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "assister_steamid": None,
                    "weapon": "ak47",
                    "headshot": False,
                },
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
    rec = stats[1]
    assert rec.t_kills is None
    assert rec.ct_kills is None
    assert rec.t_rounds is None
    assert rec.t_damage_dealt is None
    assert rec.t_opening_kills is None


def test_self_kills_and_friendly_assists_ignored() -> None:
    """Suicide kills (attacker == victim) shouldn't count as a kill."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 1,
                    "assister_steamid": 1,
                    "weapon": "hegrenade",
                    "headshot": False,
                },
                {
                    "round_num": 1,
                    "tick": 110,
                    "attacker_steamid": 2,
                    "victim_steamid": 3,
                    "assister_steamid": 2,
                    "weapon": "ak47",
                    "headshot": False,
                },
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
