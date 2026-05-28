"""Tests for Category C (lowlight) detectors."""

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


def _flashes(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "attacker_steamid": pl.Int64,
            "flashed_steamid": pl.Int64,
            "blind_duration": pl.Float64,
            "is_teammate": pl.Boolean,
        },
    )


def _shots(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "player_steamid": pl.Int64,
            "weapon": pl.Utf8,
        },
    )


def _ticks(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "steamid": pl.Int64,
            "round_start_equip_value": pl.Int64,
        },
    )


def _roster(team_t: list[int], team_ct: list[int]) -> dict[int, Side]:
    return {sid: Side.T for sid in team_t} | {sid: Side.CT for sid in team_ct}


# ---------------------------------------------------------------- team_kill


def test_team_kill_fires_for_friendly_fire_kill() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2, 3, 4, 5], [21, 22, 23, 24, 25])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1, 2}
    )
    tks = [h for h in highlights if h.type == "team_kill"]
    assert len(tks) == 1
    assert tks[0].player_steam_id == 1
    assert tks[0].polarity == "lowlight"
    assert tks[0].base_score == 40


def test_team_kill_not_fired_for_enemy_kill() -> None:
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
            ]
        )
    )
    rosters = {5: _roster([1, 2, 3, 4, 5], [21, 22, 23, 24, 25])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "team_kill" for h in highlights)


# ----------------------------------------------- self_kill_grenade / fall


def test_self_kill_grenade_fires_for_own_HE_self_frag() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "hegrenade",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    skg = [h for h in highlights if h.type == "self_kill_grenade"]
    assert len(skg) == 1
    assert skg[0].player_steam_id == 1


def test_self_kill_fall_fires_for_world_weapon() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "world",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    skf = [h for h in highlights if h.type == "self_kill_fall"]
    assert len(skf) == 1
    assert skf[0].player_steam_id == 1
    assert skf[0].base_score == 30


def test_self_kill_fall_not_fired_for_bomb_explosion() -> None:
    """Bomb explosion (attacker=None, weapon='planted_c4') is not a self-frag."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 16,
                    "tick": 100,
                    "attacker_steamid": None,
                    "victim_steamid": 1,
                    "victim_side": "CT",
                    "weapon": "planted_c4",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        )
    )
    rosters = {16: _roster([21, 22], [1, 2])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=16)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type in ("self_kill_fall", "self_kill_grenade") for h in highlights)


# ---------------------------------------------------- self_flash_then_died


def test_self_flash_then_died_emits_when_blind_death_in_window() -> None:
    parsed = ParsedDemo(
        flashes=_flashes(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 1,
                    "blind_duration": 3.0,
                    "is_teammate": False,
                },
            ]
        ),
        kills=_kills(
            [
                # Friend dies 100 ticks (~1.5s) after self-flash.
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 21,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        ),
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    sftd = [h for h in highlights if h.type == "self_flash_then_died"]
    assert len(sftd) == 1
    assert sftd[0].player_steam_id == 1
    assert sftd[0].base_score == 45


def test_self_flash_alone_does_not_emit() -> None:
    """Self-flash without death is intentionally NOT emitted (popflash territory)."""
    parsed = ParsedDemo(
        flashes=_flashes(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 1,
                    "blind_duration": 3.0,
                    "is_teammate": False,
                },
            ]
        ),
        kills=_kills([]),
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "self_flash_then_died" for h in highlights)


# --------------------------------------------------------- team_flash_long


def test_team_flash_long_fires_for_3s_teammate_flash() -> None:
    parsed = ParsedDemo(
        flashes=_flashes(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 2,
                    "blind_duration": 3.5,
                    "is_teammate": True,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    tfl = [h for h in highlights if h.type == "team_flash_long"]
    assert len(tfl) == 1
    assert tfl[0].player_steam_id == 1


def test_team_flash_short_does_not_emit() -> None:
    parsed = ParsedDemo(
        flashes=_flashes(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 2,
                    "blind_duration": 1.0,
                    "is_teammate": True,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "team_flash_long" for h in highlights)


# ---------------------------------------------------------- team_damage_high


def test_team_damage_high_fires_above_80() -> None:
    parsed = ParsedDemo(
        damages=_damages(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "weapon": "ak47",
                    "dmg_health": 50,
                },
                {
                    "round_num": 5,
                    "tick": 110,
                    "attacker_steamid": 1,
                    "victim_steamid": 3,
                    "weapon": "ak47",
                    "dmg_health": 40,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2, 3], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    tdh = [h for h in highlights if h.type == "team_damage_high"]
    assert len(tdh) == 1
    assert tdh[0].player_steam_id == 1


def test_team_damage_high_not_double_counted_with_team_kill() -> None:
    """When the team damage leads to a team_kill, only the team_kill emits."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "victim_side": "T",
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
                    "victim_steamid": 2,
                    "weapon": "ak47",
                    "dmg_health": 100,
                },
            ]
        ),
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1, 2}
    )
    assert any(h.type == "team_kill" for h in highlights)
    assert not any(h.type == "team_damage_high" for h in highlights)


# --------------------------------------------------------------- got_knifed


def test_got_knifed_fires_when_friend_is_victim_of_knife_kill() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 21,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "knife_t",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    gk = [h for h in highlights if h.type == "got_knifed"]
    assert len(gk) == 1
    assert gk[0].player_steam_id == 1
    assert gk[0].polarity == "lowlight"


# --------------------------------------------------------- zero_damage_round


def test_zero_damage_round_fires_for_quiet_round() -> None:
    """Friend in roster, did 0 damage, alive long enough."""
    # Need at least one kill in the round so the detector can establish the
    # round's tick window. We'll use a kill by a non-friend.
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 21,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 100 + 50 * 64,
                    "attacker_steamid": 21,
                    "victim_steamid": 23,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        ),
        damages=_damages([]),
    )
    rosters = {5: _roster([1, 2], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    zd = [h for h in highlights if h.type == "zero_damage_round" and h.player_steam_id == 1]
    assert len(zd) == 1


def test_zero_damage_round_not_fired_when_friend_dealt_damage() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 21,
                    "victim_steamid": 22,
                    "victim_side": "CT",
                    "weapon": "ak47",
                    "penetrated": False,
                    "thrusmoke": False,
                },
                {
                    "round_num": 5,
                    "tick": 100 + 50 * 64,
                    "attacker_steamid": 21,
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
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 22,
                    "weapon": "ak47",
                    "dmg_health": 30,
                },
            ]
        ),
    )
    rosters = {5: _roster([1, 2], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "zero_damage_round" and h.player_steam_id == 1 for h in highlights)


# --------------------------------------------------------------- whiffed_awp


def test_whiffed_awp_fires_for_three_shots_no_hits() -> None:
    parsed = ParsedDemo(
        shots=_shots(
            [
                {"round_num": 5, "tick": 100, "player_steamid": 1, "weapon": "awp"},
                {"round_num": 5, "tick": 200, "player_steamid": 1, "weapon": "awp"},
                {"round_num": 5, "tick": 300, "player_steamid": 1, "weapon": "awp"},
            ]
        ),
        damages=_damages([]),
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    wh = [h for h in highlights if h.type == "whiffed_awp"]
    assert len(wh) == 1
    assert wh[0].player_steam_id == 1


def test_whiffed_awp_not_fired_when_friend_lands_any_awp_hit() -> None:
    parsed = ParsedDemo(
        shots=_shots(
            [
                {"round_num": 5, "tick": 100, "player_steamid": 1, "weapon": "awp"},
                {"round_num": 5, "tick": 200, "player_steamid": 1, "weapon": "awp"},
                {"round_num": 5, "tick": 300, "player_steamid": 1, "weapon": "awp"},
            ]
        ),
        damages=_damages(
            [
                {
                    "round_num": 5,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 21,
                    "weapon": "awp",
                    "dmg_health": 100,
                },
            ]
        ),
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "whiffed_awp" for h in highlights)


# ---------------------------------------------------------------- eco_victim


def test_eco_victim_fires_for_pistol_kill_on_full_buy_friend() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 21,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "glock",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        ),
        ticks=_ticks(
            [
                {"round_num": 5, "tick": 1, "steamid": 1, "round_start_equip_value": 4500},
                {"round_num": 5, "tick": 1, "steamid": 21, "round_start_equip_value": 800},
            ]
        ),
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    ev = [h for h in highlights if h.type == "eco_victim"]
    assert len(ev) == 1
    assert ev[0].player_steam_id == 1


def test_eco_victim_not_fired_when_killer_was_also_loaded() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 21,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "glock",
                    "penetrated": False,
                    "thrusmoke": False,
                },
            ]
        ),
        ticks=_ticks(
            [
                {"round_num": 5, "tick": 1, "steamid": 1, "round_start_equip_value": 4500},
                {"round_num": 5, "tick": 1, "steamid": 21, "round_start_equip_value": 4500},
            ]
        ),
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "eco_victim" for h in highlights)
