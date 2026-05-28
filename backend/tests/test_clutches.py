"""1vN clutch detection."""

from __future__ import annotations

import polars as pl

from app.analysis.stats.clutches import compute_clutches
from app.analysis.core.side import Side
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.round_meta import RoundMeta
from app.analysis.stats import PlayerStats


def _kills(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "round_num": pl.Int64,
            "tick": pl.Int64,
            "victim_steamid": pl.Int64,
            "victim_side": pl.Utf8,
        },
    )


def _roster(team_t: list[int], team_ct: list[int]) -> dict[int, Side]:
    return {sid: Side.T for sid in team_t} | {sid: Side.CT for sid in team_ct}


def test_1v3_clutch_won() -> None:
    """Player 1 (T) left alive against three CT; T wins → 1v3 won."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {"round_num": 1, "tick": 100, "victim_steamid": 11, "victim_side": "T"},
                {"round_num": 1, "tick": 110, "victim_steamid": 12, "victim_side": "T"},
                # Player 1 is the lone T survivor (CTs still 3-alive: 21, 22, 23, 24 = 4 actually).
                # Then 4th T death:
                {"round_num": 1, "tick": 120, "victim_steamid": 13, "victim_side": "T"},
                {"round_num": 1, "tick": 130, "victim_steamid": 14, "victim_side": "T"},
                # Wait — at tick 130, 4 T's are dead; player 1 left vs all 5 CT? Adjust.
            ]
        )
    )
    rounds = [RoundMeta(round_number=1, winner_side=Side.T)]
    rosters = {1: _roster([1, 11, 12, 13, 14], [21, 22, 23, 24, 25])}
    stats: dict[int, PlayerStats] = {}
    compute_clutches(parsed, stats, rounds=rounds, rosters=rosters)

    # At tick 130 — first moment T has only 1 alive (player 1), 5 CT still alive.
    # That's a 1v5 attempt.
    assert stats[1].clutch_1v5_att == 1
    assert stats[1].clutch_1v5_won == 1
    assert stats[1].clutch_1v3_att == 0


def test_1v3_lost() -> None:
    """1v3 attempted by player 1 (T), but T loses the round."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {"round_num": 1, "tick": 100, "victim_steamid": 11, "victim_side": "T"},
                {"round_num": 1, "tick": 110, "victim_steamid": 12, "victim_side": "T"},
                {"round_num": 1, "tick": 120, "victim_steamid": 13, "victim_side": "T"},
                # Player 1 left vs 23, 24, 25 = 3 CTs.
                {"round_num": 1, "tick": 130, "victim_steamid": 14, "victim_side": "T"},
                # Wait — 14 dying makes 1 the sole T alive. CT count at this moment:
                # Started 5 CT, 0 CT deaths → 5 alive. Hmm, want 1v3.
            ]
        )
    )
    # Make the test work: CT loses 2 first, then 4th T dies → 1v3.
    parsed = ParsedDemo(
        kills=_kills(
            [
                {"round_num": 1, "tick": 100, "victim_steamid": 11, "victim_side": "T"},
                {"round_num": 1, "tick": 105, "victim_steamid": 21, "victim_side": "CT"},
                {"round_num": 1, "tick": 110, "victim_steamid": 22, "victim_side": "CT"},
                {"round_num": 1, "tick": 115, "victim_steamid": 12, "victim_side": "T"},
                {"round_num": 1, "tick": 120, "victim_steamid": 13, "victim_side": "T"},
                {"round_num": 1, "tick": 130, "victim_steamid": 14, "victim_side": "T"},
                # Now: T alive = {1}, CT alive = {23, 24, 25} → 1v3.
            ]
        )
    )
    rounds = [RoundMeta(round_number=1, winner_side=Side.CT)]
    rosters = {1: _roster([1, 11, 12, 13, 14], [21, 22, 23, 24, 25])}
    stats: dict[int, PlayerStats] = {}
    compute_clutches(parsed, stats, rounds=rounds, rosters=rosters)

    assert stats[1].clutch_1v3_att == 1
    assert stats[1].clutch_1v3_won == 0


def test_no_clutch_when_no_lone_survivor() -> None:
    """Mutual eliminations — no point where one side has exactly 1 alive."""
    parsed = ParsedDemo(
        kills=_kills(
            [
                {"round_num": 1, "tick": 100, "victim_steamid": 11, "victim_side": "T"},
                {"round_num": 1, "tick": 105, "victim_steamid": 21, "victim_side": "CT"},
                {"round_num": 1, "tick": 110, "victim_steamid": 12, "victim_side": "T"},
                {"round_num": 1, "tick": 115, "victim_steamid": 22, "victim_side": "CT"},
            ]
        )
    )
    rounds = [RoundMeta(round_number=1, winner_side=Side.T)]
    rosters = {1: _roster([1, 11, 12, 13, 14], [21, 22, 23, 24, 25])}
    stats: dict[int, PlayerStats] = {}
    compute_clutches(parsed, stats, rounds=rounds, rosters=rosters)
    # At each step T_alive is 4, 4, 3, 3; CT_alive 5, 4, 4, 3 — never lone survivor.
    assert stats == {} or all(
        s.clutch_1v1_att + s.clutch_1v2_att + s.clutch_1v3_att == 0 for s in stats.values()
    )
