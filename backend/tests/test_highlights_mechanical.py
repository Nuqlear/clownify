"""Tests for the mechanical / flash-shape detectors added with the
MVP-attribution trim: noscope_kill, multi_blind, got_burned_to_death."""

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
            "noscope": pl.Boolean,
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


def _roster(team_t: list[int], team_ct: list[int]) -> dict[int, Side]:
    return {sid: Side.T for sid in team_t} | {sid: Side.CT for sid in team_ct}


# ---------------------------------------------------------------- noscope_kill


def test_noscope_kill_fires_when_flag_is_set() -> None:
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
                    "noscope": True,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    ns = [h for h in highlights if h.type == "noscope_kill"]
    assert len(ns) == 1
    assert ns[0].player_steam_id == 1
    assert ns[0].base_score == 30


def test_noscope_kill_not_emitted_when_flag_is_false() -> None:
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
                    "noscope": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "noscope_kill" for h in highlights)


# ----------------------------------------------------------------- multi_blind


def test_multi_blind_fires_for_two_enemies_blinded() -> None:
    """One flash, two enemy victims with ≥1s blind each → multi_blind."""
    parsed = ParsedDemo(
        flashes=_flashes(
            [
                # Same attacker, same tick = same flash. Two enemies blinded.
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 21,
                    "blind_duration": 2.5,
                    "is_teammate": False,
                },
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 22,
                    "blind_duration": 1.8,
                    "is_teammate": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    mb = [h for h in highlights if h.type == "multi_blind"]
    assert len(mb) == 1
    assert mb[0].player_steam_id == 1
    assert "2 enemies" in (mb[0].description or "")


def test_multi_blind_not_fired_when_one_blind_was_too_short() -> None:
    """Second victim blinded only 0.4s — doesn't meet the 1.0s gate."""
    parsed = ParsedDemo(
        flashes=_flashes(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 21,
                    "blind_duration": 2.5,
                    "is_teammate": False,
                },
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 22,
                    "blind_duration": 0.4,
                    "is_teammate": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "multi_blind" for h in highlights)


def test_multi_blind_excludes_teammates() -> None:
    """One enemy + one teammate blinded by the same flash → only the enemy counts.

    A flash that blinds 1 enemy + 1 teammate is NOT a multi_blind (only one
    enemy blinded). The teammate blind shows up separately if it's long
    enough (team_flash_long, with its own ≥3s gate).
    """
    parsed = ParsedDemo(
        flashes=_flashes(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 21,
                    "blind_duration": 2.5,
                    "is_teammate": False,
                },
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 2,
                    "blind_duration": 2.0,
                    "is_teammate": True,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22, 23])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "multi_blind" for h in highlights)


def test_multi_blind_three_enemies_one_row_with_count() -> None:
    parsed = ParsedDemo(
        flashes=_flashes(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 21,
                    "blind_duration": 2.5,
                    "is_teammate": False,
                },
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 22,
                    "blind_duration": 2.0,
                    "is_teammate": False,
                },
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "flashed_steamid": 23,
                    "blind_duration": 1.3,
                    "is_teammate": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22, 23, 24])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    mb = [h for h in highlights if h.type == "multi_blind"]
    assert len(mb) == 1
    assert "3 enemies" in (mb[0].description or "")


# ----------------------------------------------------- got_burned_to_death


def test_got_burned_to_death_fires_for_enemy_molotov_kill() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 21,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "molotov",
                    "penetrated": False,
                    "thrusmoke": False,
                    "noscope": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    gb = [h for h in highlights if h.type == "got_burned_to_death"]
    assert len(gb) == 1
    assert gb[0].player_steam_id == 1
    assert gb[0].polarity == "lowlight"


def test_got_burned_to_death_inferno_variant() -> None:
    """The fire weapon comes in as ``inferno`` or ``incgrenade`` depending
    on awpy version — both should trigger."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 21,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "inferno",
                    "penetrated": False,
                    "thrusmoke": False,
                    "noscope": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert any(h.type == "got_burned_to_death" for h in highlights)


def test_got_burned_to_death_skips_self_frag() -> None:
    """Self-molly kill is `self_kill_grenade`, not got_burned_to_death."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "molotov",
                    "penetrated": False,
                    "thrusmoke": False,
                    "noscope": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1}
    )
    assert not any(h.type == "got_burned_to_death" for h in highlights)
    assert any(h.type == "self_kill_grenade" for h in highlights)


def test_got_burned_to_death_skips_teammate_molly() -> None:
    """Teammate molly is team_kill, not got_burned_to_death."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 5,
                    "tick": 100,
                    "attacker_steamid": 2,
                    "victim_steamid": 1,
                    "victim_side": "T",
                    "weapon": "molotov",
                    "penetrated": False,
                    "thrusmoke": False,
                    "noscope": False,
                },
            ]
        )
    )
    rosters = {5: _roster([1, 2], [21, 22])}
    highlights = detect_highlights(
        parsed, rounds=[RoundMeta(round_number=5)], rosters=rosters, friend_steam_ids={1, 2}
    )
    assert not any(h.type == "got_burned_to_death" for h in highlights)
    assert any(h.type == "team_kill" for h in highlights)
