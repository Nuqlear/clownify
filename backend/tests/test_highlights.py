"""Highlight detection rules over synthetic ParsedDemo inputs."""

from __future__ import annotations

import polars as pl

from app.analysis.core.side import Side
from app.analysis.core.values import RoundWinType
from app.analysis.highlights import (
    BASE_SCORES,
    detect_highlights,
)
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


def test_ace_only_for_friend_actor() -> None:
    """5K by friend → ace; 5K by non-friend → no highlight."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                # friend (id=1) gets 5 kills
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
                    "tick": 110,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 120,
                    "attacker_steamid": 1,
                    "victim_steamid": 23,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 130,
                    "attacker_steamid": 1,
                    "victim_steamid": 24,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 140,
                    "attacker_steamid": 1,
                    "victim_steamid": 25,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                # non-friend (id=99) ace in round 6
                {
                    "round_num": 6,
                    "tick": 200,
                    "attacker_steamid": 99,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 6,
                    "tick": 210,
                    "attacker_steamid": 99,
                    "victim_steamid": 2,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 6,
                    "tick": 220,
                    "attacker_steamid": 99,
                    "victim_steamid": 3,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 6,
                    "tick": 230,
                    "attacker_steamid": 99,
                    "victim_steamid": 4,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 6,
                    "tick": 240,
                    "attacker_steamid": 99,
                    "victim_steamid": 5,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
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
    assert aces[0].base_score == 100
    assert aces[0].polarity == "positive"
    assert aces[0].round_number == 5


def test_ace_excludes_team_kills() -> None:
    """4 enemies + 1 teammate kill ≠ ace. Premier friendly-fire is reduced
    but still possible (utility, knife), so the detector must filter.
    """
    parsed = ParsedDemo(
        kills=_kills(
            [
                # friend (id=1) on T side: 4 CT kills + 1 teammate kill (id=2)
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
                    "tick": 110,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 120,
                    "attacker_steamid": 1,
                    "victim_steamid": 23,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 130,
                    "attacker_steamid": 1,
                    "victim_steamid": 24,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                # teammate kill — should NOT count toward the 5
                {
                    "round_num": 5,
                    "tick": 140,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "victim_side": "T",
                    "weapon": "hegrenade",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        )
    )

    highlights = detect_highlights(
        parsed,
        rounds=[RoundMeta(round_number=5)],
        rosters={5: _roster([1, 2], [21, 22, 23, 24])},
        friend_steam_ids={1, 2},
    )

    assert not any(h.type == "ace" for h in highlights)
    # Multi-kill burst should also stop at 4, not 5.
    bursts = [h for h in highlights if h.type.startswith("multi_kill_")]
    assert all(h.type != "multi_kill_5_in_5s" for h in bursts)


def test_base_scores_pinned_to_catalog() -> None:
    """Pin the new catalog's base scores. Changes here are intentional."""
    assert BASE_SCORES["ace"] == 100
    assert BASE_SCORES["clutch_1v5_won"] == 95
    assert BASE_SCORES["clutch_1v3_won"] == 55
    assert BASE_SCORES["clutch_1v2_won"] == 25
    assert BASE_SCORES["multi_kill_3_in_5s"] == 30
    assert BASE_SCORES["multi_kill_4_in_5s"] == 70
    assert BASE_SCORES["multi_kill_5_in_5s"] == 120
    assert BASE_SCORES["pistol_round_mvp"] == 30
    assert BASE_SCORES["clutch_defuse"] == 60
    # Dropped types should not be in BASE_SCORES.
    assert "clutch_1v1_won" not in BASE_SCORES
    assert "double" not in BASE_SCORES
    assert "triple" not in BASE_SCORES
    assert "quadkill" not in BASE_SCORES


def test_specialty_kills_emit_per_kill_highlights() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                # Knife kill
                {
                    "round_num": 3,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 99,
                    "victim_side": "CT",
                    "weapon": "knife",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                # Grenade kill
                {
                    "round_num": 3,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 98,
                    "victim_side": "CT",
                    "weapon": "hegrenade",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                # Smoke kill (through_smoke flag)
                {
                    "round_num": 3,
                    "tick": 300,
                    "attacker_steamid": 1,
                    "victim_steamid": 97,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": True,
                },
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
    assert pistol[0].base_score == 30


def test_pistol_round_mvp_skipped_for_non_pistol_round() -> None:
    parsed = ParsedDemo()
    rounds = [RoundMeta(round_number=7, mvp_steam_id=1, duration_seconds=90.0)]
    highlights = detect_highlights(parsed, rounds=rounds, rosters={}, friend_steam_ids={1})
    assert not any(h.type == "pistol_round_mvp" for h in highlights)


def test_util_heavy_round_threshold() -> None:
    parsed = ParsedDemo(
        damages=_damages(
            [
                {
                    "round_num": 4,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "weapon": "hegrenade",
                    "dmg_health": 40,
                },
                {
                    "round_num": 4,
                    "tick": 110,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "weapon": "molotov",
                    "dmg_health": 30,
                },
                # Total util damage by 1 = 70 ≥ 50 threshold → highlight.
                # Plus a gun damage which must NOT count.
                {
                    "round_num": 4,
                    "tick": 120,
                    "attacker_steamid": 1,
                    "victim_steamid": 23,
                    "weapon": "ak47",
                    "dmg_health": 100,
                },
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


def test_clutch_defuse_only_when_lone_ct_survives() -> None:
    """4 CTs dead, defuse wins, surviving CT is a friend → clutch defuse."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 8,
                    "tick": 100,
                    "attacker_steamid": 11,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 8,
                    "tick": 110,
                    "attacker_steamid": 12,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 8,
                    "tick": 120,
                    "attacker_steamid": 13,
                    "victim_steamid": 23,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 8,
                    "tick": 130,
                    "attacker_steamid": 14,
                    "victim_steamid": 24,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        )
    )
    rounds = [
        RoundMeta(
            round_number=8,
            win_type=RoundWinType.DEFUSE,
            winner_side=Side.CT,
            bomb_plant_tick=200,
            defuse_tick=500,
        )
    ]
    rosters = {8: _roster([11, 12, 13, 14, 15], [21, 22, 23, 24, 25])}
    # CT 25 is the survivor — make it a friend.
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={25})

    clutch = [h for h in highlights if h.type == "clutch_defuse"]
    assert len(clutch) == 1
    assert clutch[0].player_steam_id == 25
    assert clutch[0].base_score == 60


def _three_kills_for_burst(
    round_num: int,
    attacker: int,
    victims_side: str,
    victims: list[int],
    start_tick: int,
    spacing: int,
) -> list[dict[str, object]]:
    return [
        {
            "round_num": round_num,
            "tick": start_tick + i * spacing,
            "attacker_steamid": attacker,
            "victim_steamid": v,
            "victim_side": victims_side,
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        }
        for i, v in enumerate(victims)
    ]


def test_multi_kill_3_in_5s_tier() -> None:
    """3 kills inside 320 ticks → multi_kill_3_in_5s with base 30."""
    parsed = ParsedDemo(
        kills=_kills(
            # 3 kills within ~3 seconds (each spaced 64 ticks = 1s apart)
            _three_kills_for_burst(5, 1, "CT", [21, 22, 23], start_tick=100, spacing=64)
        )
    )
    highlights = detect_highlights(
        parsed,
        rounds=[RoundMeta(round_number=5)],
        rosters={5: _roster([1], [21, 22, 23])},
        friend_steam_ids={1},
    )
    bursts = [h for h in highlights if h.type.startswith("multi_kill_")]
    assert len(bursts) == 1
    assert bursts[0].type == "multi_kill_3_in_5s"
    assert bursts[0].base_score == 30


def test_multi_kill_5_in_5s_overlaps_with_ace() -> None:
    """5 kills inside 5s emits BOTH ace and multi_kill_5_in_5s — by design."""
    parsed = ParsedDemo(
        kills=_kills(
            _three_kills_for_burst(7, 1, "CT", [21, 22, 23, 24, 25], start_tick=100, spacing=50)
        )
    )
    highlights = detect_highlights(
        parsed,
        rounds=[RoundMeta(round_number=7)],
        rosters={7: _roster([1], [21, 22, 23, 24, 25])},
        friend_steam_ids={1},
    )
    types = {h.type for h in highlights}
    assert "ace" in types
    assert "multi_kill_5_in_5s" in types


def test_multi_kill_spread_across_round_does_not_emit() -> None:
    """3 kills spread well outside the 5s window emit no burst highlight."""
    parsed = ParsedDemo(
        kills=_kills(
            # kills at ticks 100, 500, 1000 — no 3-in-5s window.
            _three_kills_for_burst(5, 1, "CT", [21, 22, 23], start_tick=100, spacing=400)
        )
    )
    highlights = detect_highlights(
        parsed,
        rounds=[RoundMeta(round_number=5)],
        rosters={5: _roster([1], [21, 22, 23])},
        friend_steam_ids={1},
    )
    assert not any(h.type.startswith("multi_kill_") for h in highlights)
    # No ace either (only 3 kills) and no triple (dropped from catalog).
    assert not any(h.type == "triple" for h in highlights)
    assert not any(h.type == "ace" for h in highlights)


def _clutch_kills_1v2(round_num: int, clutcher: int) -> list[dict[str, object]]:
    """Kill sequence such that alive counts first reach 1v2 (no prior bigger clutch).

    Order matters: the clutch detector emits the FIRST clutch state it sees and
    moves on. To test 1v2 specifically, we need to reach (1 T alive, 2 CT alive)
    without ever passing through 1v3/1v4/1v5. So we kill CTs in parallel with T
    deaths to keep the multi-vN states like 2v3 / 2v2 (not clutches).
    """
    return [
        # Trade kills bring it down to 2v2 without ever crossing a 1vN state.
        # T side: T2, T3, T4 die. CT side: CT23, CT24, CT25 die. (1 T + 2 CT
        # alive: T1=clutcher, CT21, CT22.)
        {
            "round_num": round_num,
            "tick": 100,
            "attacker_steamid": 21,
            "victim_steamid": 2,
            "victim_side": "T",
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        },
        {
            "round_num": round_num,
            "tick": 110,
            "attacker_steamid": clutcher,
            "victim_steamid": 25,
            "victim_side": "CT",
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        },
        {
            "round_num": round_num,
            "tick": 120,
            "attacker_steamid": 22,
            "victim_steamid": 3,
            "victim_side": "T",
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        },
        {
            "round_num": round_num,
            "tick": 130,
            "attacker_steamid": clutcher,
            "victim_steamid": 24,
            "victim_side": "CT",
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        },
        # At this point: t_alive = {clutcher, 4, 5}, ct_alive = {21, 22, 23}. 3v3.
        {
            "round_num": round_num,
            "tick": 200,
            "attacker_steamid": 23,
            "victim_steamid": 4,
            "victim_side": "T",
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        },
        {
            "round_num": round_num,
            "tick": 210,
            "attacker_steamid": clutcher,
            "victim_steamid": 23,
            "victim_side": "CT",
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        },
        # At this point: t_alive = {clutcher, 5}, ct_alive = {21, 22}. 2v2.
        {
            "round_num": round_num,
            "tick": 250,
            "attacker_steamid": 21,
            "victim_steamid": 5,
            "victim_side": "T",
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        },
        # NOW it's 1v2 (clutcher vs 21, 22). Clutcher wins both.
        {
            "round_num": round_num,
            "tick": 300,
            "attacker_steamid": clutcher,
            "victim_steamid": 22,
            "victim_side": "CT",
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        },
        {
            "round_num": round_num,
            "tick": 310,
            "attacker_steamid": clutcher,
            "victim_steamid": 21,
            "victim_side": "CT",
            "weapon": "ak47",
            "penetrated": False,
            "thrusmoke": False,
        },
    ]


def test_clutch_1v2_emits_when_won() -> None:
    """A friend winning a 1v2 emits a clutch_1v2_won row."""
    parsed = ParsedDemo(kills=_kills(_clutch_kills_1v2(round_num=18, clutcher=1)))
    rounds = [RoundMeta(round_number=18, winner_side=Side.T, t_score_before=9, ct_score_before=9)]
    rosters = {18: _roster([1, 2, 3, 4, 5], [21, 22, 23, 24, 25])}
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={1})
    clutches = [h for h in highlights if h.type == "clutch_1v2_won"]
    assert len(clutches) == 1
    assert clutches[0].player_steam_id == 1
    assert clutches[0].base_score == 25


def test_clutch_1v2_emits_in_early_stomp_round() -> None:
    """Regression: 1v2s emit even in low-stakes rounds — base_score and
    match_weight carry the "how impressive" weight, not a binary gate."""
    parsed = ParsedDemo(kills=_kills(_clutch_kills_1v2(round_num=4, clutcher=1)))
    rounds = [RoundMeta(round_number=4, winner_side=Side.T, t_score_before=0, ct_score_before=3)]
    rosters = {4: _roster([1, 2, 3, 4, 5], [21, 22, 23, 24, 25])}
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={1})
    assert any(h.type == "clutch_1v2_won" for h in highlights)


def test_clutch_1v5_emits() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                # All 4 T teammates die first.
                {
                    "round_num": 4,
                    "tick": 100,
                    "attacker_steamid": 21,
                    "victim_steamid": 2,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 4,
                    "tick": 110,
                    "attacker_steamid": 22,
                    "victim_steamid": 3,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 4,
                    "tick": 120,
                    "attacker_steamid": 23,
                    "victim_steamid": 4,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 4,
                    "tick": 130,
                    "attacker_steamid": 24,
                    "victim_steamid": 5,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                # 1v5: clutcher kills all 5 CTs.
                {
                    "round_num": 4,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 4,
                    "tick": 210,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 4,
                    "tick": 220,
                    "attacker_steamid": 1,
                    "victim_steamid": 23,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 4,
                    "tick": 230,
                    "attacker_steamid": 1,
                    "victim_steamid": 24,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 4,
                    "tick": 240,
                    "attacker_steamid": 1,
                    "victim_steamid": 25,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        )
    )
    rounds = [RoundMeta(round_number=4, winner_side=Side.T, t_score_before=0, ct_score_before=3)]
    rosters = {4: _roster([1, 2, 3, 4, 5], [21, 22, 23, 24, 25])}
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={1})
    assert any(h.type == "clutch_1v5_won" for h in highlights)


def test_no_highlights_when_no_friends_match() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 99,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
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
