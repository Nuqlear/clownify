"""Tests for the remaining Category B detector (`clean_round`).

The MVP-attribution detectors (closer / streak_breaker / round_winning_kill /
lead_flip_round / match_point_save) were dropped — see design.md trim notes.
What remains is `clean_round` which uses per-friend kills + damage data, not
MVP.
"""

from __future__ import annotations

import polars as pl

from app.analysis.core.side import Side
from app.analysis.highlights import detect_highlights
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.round_meta import RoundMeta


def _kills(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "attacker_steamid": pl.Int64,
            "victim_steamid": pl.Int64,
            "victim_side": pl.Utf8,
            "weapon": pl.Utf8,
            "penetrated": pl.Boolean,
            "thrusmoke": pl.Boolean,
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


def _roster(team_t: list[int], team_ct: list[int]) -> dict[int, Side]:
    return {sid: Side.T for sid in team_t} | {sid: Side.CT for sid in team_ct}


def test_clean_round_fires_for_three_kills_no_damage() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 300,
                    "attacker_steamid": 1,
                    "victim_steamid": 23,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        ),
        damages=_damages(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "weapon": "ak47",
                    "dmg_health": 100,
                },
            ]
        ),
    )
    rounds = [RoundMeta(round_number=5, winner_side=Side.T)]
    rosters = {5: _roster([1, 2, 3, 4, 5], [21, 22, 23, 24, 25])}
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={1})
    clean = [h for h in highlights if h.type == "clean_round"]
    assert len(clean) == 1
    assert clean[0].player_steam_id == 1


def test_clean_round_disqualified_by_damage_taken() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 300,
                    "attacker_steamid": 1,
                    "victim_steamid": 23,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        ),
        damages=_damages(
            [
                {
                    "round_num": 5,
                    "tick": 150,
                    "attacker_steamid": 24,
                    "victim_steamid": 1,
                    "weapon": "ak47",
                    "dmg_health": 35,
                },
            ]
        ),
    )
    rounds = [RoundMeta(round_number=5, winner_side=Side.T)]
    rosters = {5: _roster([1, 2, 3, 4, 5], [21, 22, 23, 24, 25])}
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={1})
    assert not any(h.type == "clean_round" for h in highlights)


def test_clean_round_disqualified_by_friend_dying() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 300,
                    "attacker_steamid": 1,
                    "victim_steamid": 23,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 400,
                    "attacker_steamid": 24,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        )
    )
    rounds = [RoundMeta(round_number=5, winner_side=Side.T)]
    rosters = {5: _roster([1, 2, 3, 4, 5], [21, 22, 23, 24, 25])}
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={1})
    assert not any(h.type == "clean_round" for h in highlights)
