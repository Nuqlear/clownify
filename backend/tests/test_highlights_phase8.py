"""Phase 8 — awp_collat, triple_flash_assist, knife_fight, last_second_defuse."""

from __future__ import annotations

import polars as pl

from app.analysis.core.side import Side
from app.analysis.core.values import RoundWinType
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
            "assistedflash": pl.Boolean,
            "assister_steamid": pl.Int64,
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


# ------------------------------------------------------------------ awp_collat


def test_awp_collat_fires_for_two_awp_kills_within_4_ticks_with_penetration() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "awp",
                    "penetrated": True,
                    "thrusmoke": False,
                    "assistedflash": False,
                    "assister_steamid": None,
                },
                {
                    "round_num": 5,
                    "tick": 102,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "awp",
                    "penetrated": False,
                    "thrusmoke": False,
                    "assistedflash": False,
                    "assister_steamid": None,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    coll = [h for h in highlights if h.type == "awp_collat"]
    assert len(coll) == 1
    assert coll[0].player_steam_id == 1
    assert coll[0].base_score == 60


def test_awp_collat_not_fired_for_awp_kills_far_apart() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "awp",
                    "penetrated": True,
                    "thrusmoke": False,
                    "assistedflash": False,
                    "assister_steamid": None,
                },
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "awp",
                    "penetrated": False,
                    "thrusmoke": False,
                    "assistedflash": False,
                    "assister_steamid": None,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "awp_collat" for h in highlights)


def test_awp_collat_skipped_without_penetration_flag() -> None:
    """Two AWP kills within 4 ticks but neither row has penetrated → skip
    (could be awpy double-event noise)."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "awp",
                    "penetrated": False,
                    "thrusmoke": False,
                    "assistedflash": False,
                    "assister_steamid": None,
                },
                {
                    "round_num": 5,
                    "tick": 102,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "awp",
                    "penetrated": False,
                    "thrusmoke": False,
                    "assistedflash": False,
                    "assister_steamid": None,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "awp_collat" for h in highlights)


# ----------------------------------------------------------- flash_assist_round


def test_flash_assist_round_fires_for_2_flash_assisted_kills() -> None:
    """Threshold dropped from 3 → 2. Two assists is the common shareable shape."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 2,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                    "assistedflash": True,
                    "assister_steamid": 1,
                },
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 2,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                    "assistedflash": True,
                    "assister_steamid": 1,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2, 3], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    far = [h for h in highlights if h.type == "flash_assist_round"]
    assert len(far) == 1
    assert far[0].player_steam_id == 1


def test_flash_assist_round_not_fired_for_one_assist() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 2,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                    "assistedflash": True,
                    "assister_steamid": 1,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "flash_assist_round" for h in highlights)


# ----------------------------------------------------------------- knife_fight


def test_knife_fight_fires_when_both_players_hit_each_other_with_knife() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                # Friend (1) kills enemy (21) with a knife.
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "knife",
                    "penetrated": False,
                    "thrusmoke": False,
                    "assistedflash": False,
                    "assister_steamid": None,
                },
            ]
        ),
        damages=_damages(
            [
                # Mutual knife exchange: both connected hits within 4s.
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "weapon": "knife",
                    "dmg_health": 60,
                },
                {
                    "round_num": 5,
                    "tick": 150,
                    "attacker_steamid": 21,
                    "victim_steamid": 1,
                    "weapon": "knife",
                    "dmg_health": 35,
                },
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "weapon": "knife",
                    "dmg_health": 60,
                },
            ]
        ),
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    kf = [h for h in highlights if h.type == "knife_fight"]
    assert len(kf) == 1
    assert kf[0].player_steam_id == 1  # the survivor (attacker of the kill row)
    assert kf[0].polarity == "neutral"


def test_knife_fight_not_fired_for_one_sided_knife() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "victim_side": "CT",
                    "weapon": "knife",
                    "penetrated": False,
                    "thrusmoke": False,
                    "assistedflash": False,
                    "assister_steamid": None,
                },
            ]
        ),
        damages=_damages(
            [
                # Friend hit them but they never hit back.
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "weapon": "knife",
                    "dmg_health": 100,
                },
            ]
        ),
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    # Plain knife kill (positive), but no knife_fight.
    assert any(h.type == "knife_kill" for h in highlights)
    assert not any(h.type == "knife_fight" for h in highlights)


# ----------------------------------------------------------- last_second_defuse


def test_last_second_defuse_fires_for_under_2s_left() -> None:
    rounds = [
        RoundMeta(
            round_number=8,
            win_type=RoundWinType.DEFUSE,
            winner_side=Side.CT,
            mvp_steam_id=21,
            bomb_plant_tick=1000,
            defuse_tick=3500,
            defuse_time_remaining_seconds=0.8,
        )
    ]
    parsed = ParsedDemo()
    rosters = {8: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={21})
    lsd = [h for h in highlights if h.type == "last_second_defuse"]
    assert len(lsd) == 1
    assert lsd[0].player_steam_id == 21
    assert lsd[0].polarity == "neutral"


def test_last_second_defuse_not_fired_for_easy_defuse() -> None:
    rounds = [
        RoundMeta(
            round_number=8,
            win_type=RoundWinType.DEFUSE,
            winner_side=Side.CT,
            mvp_steam_id=21,
            bomb_plant_tick=1000,
            defuse_tick=2000,
            defuse_time_remaining_seconds=15.0,
        )
    ]
    parsed = ParsedDemo()
    rosters = {8: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(parsed, rounds=rounds, rosters=rosters, friend_steam_ids={21})
    assert not any(h.type == "last_second_defuse" for h in highlights)
