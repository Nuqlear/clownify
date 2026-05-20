"""Highlight detection rules over synthetic ParsedDemo inputs."""

from __future__ import annotations

import polars as pl

from app.analysis.highlights import (
    SIGNIFICANCE_SCORES,
    detect_highlights,
)
from app.analysis.parser import ParsedDemo
from app.analysis.round_meta import RoundMeta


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


def _roster(team_t: list[int], team_ct: list[int]) -> dict[int, str]:
    return {sid: "T" for sid in team_t} | {sid: "CT" for sid in team_ct}


def test_ace_only_for_friend_actor() -> None:
    """5K by friend → ace; 5K by non-friend → no highlight."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                # friend (id=1) gets 5 kills
                {"round_num": 5, "tick": 100, "attacker_steamid": 1, "victim_steamid": 21, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 5, "tick": 110, "attacker_steamid": 1, "victim_steamid": 22, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 5, "tick": 120, "attacker_steamid": 1, "victim_steamid": 23, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 5, "tick": 130, "attacker_steamid": 1, "victim_steamid": 24, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 5, "tick": 140, "attacker_steamid": 1, "victim_steamid": 25, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                # non-friend (id=99) ace in round 6
                {"round_num": 6, "tick": 200, "attacker_steamid": 99, "victim_steamid": 1, "victim_side": "T", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 6, "tick": 210, "attacker_steamid": 99, "victim_steamid": 2, "victim_side": "T", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 6, "tick": 220, "attacker_steamid": 99, "victim_steamid": 3, "victim_side": "T", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 6, "tick": 230, "attacker_steamid": 99, "victim_steamid": 4, "victim_side": "T", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 6, "tick": 240, "attacker_steamid": 99, "victim_steamid": 5, "victim_side": "T", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
            ]
        )
    )

    highlights = detect_highlights(
        parsed,
        rounds=[RoundMeta(round_number=5), RoundMeta(round_number=6)],
        rosters={5: _roster([1], [21, 22, 23, 24, 25]), 6: _roster([1, 2, 3, 4, 5], [99])},
        friend_steam_ids={1, 2, 3, 4, 5},  # 99 is NOT a friend
    )

    aces = [h for h in highlights if h.type == "ace"]
    assert len(aces) == 1
    assert aces[0].player_steam_id == 1
    assert aces[0].significance_score == 100
    assert aces[0].round_number == 5


def test_significance_scores_match_table() -> None:
    """Pin the ranking constants. Changes here are intentional, not accidental."""
    assert SIGNIFICANCE_SCORES["ace"] == 100
    assert SIGNIFICANCE_SCORES["clutch_1v5_won"] == 95
    assert SIGNIFICANCE_SCORES["quadkill"] == 80
    assert SIGNIFICANCE_SCORES["triple"] == 50
    assert SIGNIFICANCE_SCORES["clutch_1v3_won"] == 75
    assert SIGNIFICANCE_SCORES["pistol_round_mvp"] == 25
    assert SIGNIFICANCE_SCORES["double"] == 10


def test_specialty_kills_emit_per_kill_highlights() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                # Knife kill
                {"round_num": 3, "tick": 100, "attacker_steamid": 1, "victim_steamid": 99, "victim_side": "CT", "weapon": "knife", "penetrated": False, "thrusmoke": False},
                # Grenade kill
                {"round_num": 3, "tick": 200, "attacker_steamid": 1, "victim_steamid": 98, "victim_side": "CT", "weapon": "hegrenade", "penetrated": False, "thrusmoke": False},
                # Smoke kill (through_smoke flag)
                {"round_num": 3, "tick": 300, "attacker_steamid": 1, "victim_steamid": 97, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": True},
            ]
        )
    )
    highlights = detect_highlights(
        parsed,
        rounds=[RoundMeta(round_number=3)],
        rosters={3: _roster([1], [97, 98, 99])},
        friend_steam_ids={1},
    )
    types = {h.type for h in highlights}
    assert "knife_kill" in types
    assert "grenade_kill" in types
    assert "smoke_kill" in types


def test_pistol_round_mvp_emits_for_round_1() -> None:
    parsed = ParsedDemo()  # no kills needed for this rule
    rounds = [RoundMeta(round_number=1, mvp_steam_id=1, duration_seconds=90.0)]
    highlights = detect_highlights(parsed, rounds=rounds, rosters={}, friend_steam_ids={1})

    pistol = [h for h in highlights if h.type == "pistol_round_mvp"]
    assert len(pistol) == 1
    assert pistol[0].player_steam_id == 1
    assert pistol[0].significance_score == 25


def test_pistol_round_mvp_skipped_for_non_pistol_round() -> None:
    parsed = ParsedDemo()
    rounds = [RoundMeta(round_number=7, mvp_steam_id=1, duration_seconds=90.0)]
    highlights = detect_highlights(parsed, rounds=rounds, rosters={}, friend_steam_ids={1})
    assert not any(h.type == "pistol_round_mvp" for h in highlights)


def test_util_heavy_round_threshold() -> None:
    parsed = ParsedDemo(
        damages=_damages(
            [
                {"round_num": 4, "tick": 100, "attacker_steamid": 1, "victim_steamid": 21, "weapon": "hegrenade", "dmg_health": 40},
                {"round_num": 4, "tick": 110, "attacker_steamid": 1, "victim_steamid": 22, "weapon": "molotov", "dmg_health": 30},
                # Total util damage by 1 = 70 ≥ 50 threshold → highlight.
                # Plus a gun damage which must NOT count.
                {"round_num": 4, "tick": 120, "attacker_steamid": 1, "victim_steamid": 23, "weapon": "ak47", "dmg_health": 100},
            ]
        )
    )
    highlights = detect_highlights(
        parsed,
        rounds=[RoundMeta(round_number=4)],
        rosters={4: _roster([1], [21, 22, 23])},
        friend_steam_ids={1},
    )
    util_heavy = [h for h in highlights if h.type == "util_heavy_round"]
    assert len(util_heavy) == 1
    assert util_heavy[0].player_steam_id == 1


def test_ninja_defuse_only_when_lone_ct_survives() -> None:
    """4 CTs dead, defuse wins, surviving CT is a friend → ninja defuse."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {"round_num": 8, "tick": 100, "attacker_steamid": 11, "victim_steamid": 21, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 8, "tick": 110, "attacker_steamid": 12, "victim_steamid": 22, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 8, "tick": 120, "attacker_steamid": 13, "victim_steamid": 23, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
                {"round_num": 8, "tick": 130, "attacker_steamid": 14, "victim_steamid": 24, "victim_side": "CT", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
            ]
        )
    )
    rounds = [
        RoundMeta(
            round_number=8,
            win_type="defuse",
            winner_side="CT",
            bomb_plant_tick=200,
            defuse_tick=500,
        )
    ]
    rosters = {8: _roster([11, 12, 13, 14, 15], [21, 22, 23, 24, 25])}
    # CT 25 is the survivor — make it a friend.
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={25})

    ninja = [h for h in highlights if h.type == "ninja_defuse"]
    assert len(ninja) == 1
    assert ninja[0].player_steam_id == 25
    assert ninja[0].significance_score == 70


def test_no_highlights_when_no_friends_match() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {"round_num": 1, "tick": 100, "attacker_steamid": 99, "victim_steamid": 1, "victim_side": "T", "weapon": "ak47", "penetrated": False, "thrusmoke": False},
            ]
        )
    )
    highlights = detect_highlights(
        parsed,
        rounds=[RoundMeta(round_number=1)],
        rosters={1: _roster([1], [99])},
        friend_steam_ids={42},  # 42 isn't in the demo at all
    )
    assert highlights == []
