"""KAST round counting."""

from __future__ import annotations

import polars as pl

from app.analysis.core.side import Side
from app.analysis.stats.kast import compute_kast
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.stats import PlayerStats
from app.analysis.stats.trades import TradeEvent


def _kills(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "attacker_steamid": pl.Int64,
            "victim_steamid": pl.Int64,
            "assister_steamid": pl.Int64,
        },
    )


def test_kill_in_round_counts_as_kasted() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "assister_steamid": None,
                },
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    rosters = {1: {1: Side.T, 2: Side.CT, 3: Side.T, 4: Side.CT}}
    compute_kast(parsed, stats, rosters=rosters, trades=[])

    # 1 killed → K → KASTed.
    assert stats[1].kast_rounds == 1
    # 2 died, no kill/assist, not traded → NOT KASTed.
    assert stats.get(2, PlayerStats(steam_id=2)).kast_rounds == 0
    # 3 and 4 survived (never appeared as victims) → KASTed.
    assert stats[3].kast_rounds == 1
    assert stats[4].kast_rounds == 1


def test_assist_counts_as_kasted() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "assister_steamid": 3,
                },
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    rosters = {1: {1: Side.T, 2: Side.CT, 3: Side.T}}
    compute_kast(parsed, stats, rosters=rosters, trades=[])

    assert stats[3].kast_rounds == 1  # Got an assist on player 2.


def test_traded_death_counts_as_kasted() -> None:
    """Player who died counts as KASTed if a teammate traded them."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 99,
                    "victim_steamid": 2,
                    "assister_steamid": None,
                },
                {
                    "round_num": 1,
                    "tick": 150,
                    "attacker_steamid": 3,
                    "victim_steamid": 99,
                    "assister_steamid": None,
                },
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    rosters = {1: {2: Side.T, 3: Side.T, 99: Side.CT}}
    trades = [
        TradeEvent(
            round_num=1,
            victim=2,
            victim_death_tick=100,
            original_killer=99,
            trader=3,
            trade_tick=150,
        )
    ]
    compute_kast(parsed, stats, rosters=rosters, trades=trades)

    # Player 2: died, no K/A, but traded → counts as KASTed.
    assert stats[2].kast_rounds == 1


def test_multiple_rounds_accumulate() -> None:
    parsed = ParsedDemo(
        kills=_kills(
            [
                {
                    "round_num": 1,
                    "tick": 100,
                    "attacker_steamid": 1,
                    "victim_steamid": 2,
                    "assister_steamid": None,
                },
                {
                    "round_num": 2,
                    "tick": 200,
                    "attacker_steamid": 1,
                    "victim_steamid": 3,
                    "assister_steamid": None,
                },
            ]
        )
    )
    stats: dict[int, PlayerStats] = {}
    rosters = {1: {1: Side.T, 2: Side.CT}, 2: {1: Side.T, 3: Side.CT}}
    compute_kast(parsed, stats, rosters=rosters, trades=[])

    assert stats[1].kast_rounds == 2


def test_hltv_rating_formula_smoke() -> None:
    """Plug obvious numbers into the rating formula and sanity-check the output."""
    rec = PlayerStats(steam_id=1, kills=20, deaths=15, assists=4, damage_dealt=1700)
    rec.kast_rounds = 18
    # 24 rounds played; KAST 75%, KPR 0.833, DPR 0.625, APR 0.167, ADR 70.83
    rating = rec.hltv_rating(24)
    assert rating is not None
    # Plug into formula by hand:
    # impact = 2.13*0.833 + 0.42*0.167 - 0.41 = 1.434
    # rating = 0.0073*75 + 0.3591*0.833 - 0.5329*0.625 + 0.2372*1.434 + 0.0032*70.83 + 0.1587
    #        ≈ 0.5475 + 0.299 - 0.333 + 0.340 + 0.227 + 0.159 ≈ 1.24
    assert 1.0 <= rating <= 1.5


def test_hltv_rating_clamped_at_zero() -> None:
    """The flashed.gg linear regression extrapolates below zero for tail
    performances. We clamp at 0 to match HLTV.org's own display behaviour."""
    rec = PlayerStats(steam_id=1, kills=1, deaths=18, assists=1, damage_dealt=80)
    rec.kast_rounds = 5
    rating = rec.hltv_rating(24)
    # Raw formula value is ≈ -0.135 for these inputs; clamp pulls it to 0.
    assert rating == 0.0
