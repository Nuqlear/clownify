"""Unit tests for ``app.analysis.side`` — the side enum + side-swap math.

These cover the predicate previously duplicated in two places
(``persistence._team_t_is_on_ct_at`` and ``match_detail._team_t_is_on_ct_at``)
plus the new SQL builders used by player_stats.
"""

from __future__ import annotations

import pytest

from app.analysis.core.side import (
    Side,
    is_round_flipped,
    parse_side,
    player_side_in_round,
)


# ----------------------------------------------------------------- Side enum


def test_side_str_compatibility() -> None:
    """StrEnum should compare equal to the raw string the DB stores."""
    assert Side.T == "T"
    assert Side.CT == "CT"
    assert Side.T.value == "T"


def test_side_opposite() -> None:
    assert Side.T.opposite is Side.CT
    assert Side.CT.opposite is Side.T


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("T", Side.T),
        ("CT", Side.CT),
        ("Terrorist", Side.T),
        ("counter-terrorist", Side.CT),
        ("COUNTER_TERRORIST", Side.CT),
        ("TERRORISTS", Side.T),
        (None, None),
        ("Spectator", None),
        ("", None),
    ],
)
def test_parse_side_normalises_awpy_variants(raw: object, expected: Side | None) -> None:
    assert parse_side(raw) is expected


# ------------------------------------------------------------- is_round_flipped


@pytest.mark.parametrize("round_number", list(range(1, 13)))
def test_regulation_first_half_not_flipped(round_number: int) -> None:
    assert is_round_flipped(round_number) is False


@pytest.mark.parametrize("round_number", list(range(13, 25)))
def test_regulation_second_half_flipped(round_number: int) -> None:
    assert is_round_flipped(round_number) is True


@pytest.mark.parametrize("round_number", [25, 26, 27])
def test_ot_half_one_flipped(round_number: int) -> None:
    """OT half 1 (R25-27): no swap at OT start — sides continue from R24,
    so team-T is still on CT (flipped relative to side_start)."""
    assert is_round_flipped(round_number) is True


@pytest.mark.parametrize("round_number", [28, 29, 30])
def test_ot_half_two_not_flipped(round_number: int) -> None:
    """OT half 2 (R28-30): swap after the first 3 OT rounds — team-T back on T."""
    assert is_round_flipped(round_number) is False


@pytest.mark.parametrize("round_number", [31, 32, 33])
def test_ot_half_three_flipped(round_number: int) -> None:
    """OT half 3 (R31-33): swap again — team-T on CT."""
    assert is_round_flipped(round_number) is True


@pytest.mark.parametrize("round_number", [34, 35, 36])
def test_ot_half_four_not_flipped(round_number: int) -> None:
    """OT half 4 (R34-36): swap again — team-T on T."""
    assert is_round_flipped(round_number) is False


# ------------------------------------------------------ player_side_in_round


def test_player_side_regulation() -> None:
    assert player_side_in_round("T", 1) is Side.T
    assert player_side_in_round("T", 12) is Side.T
    assert player_side_in_round("T", 13) is Side.CT
    assert player_side_in_round("T", 24) is Side.CT
    assert player_side_in_round("CT", 1) is Side.CT
    assert player_side_in_round("CT", 13) is Side.T


def test_player_side_overtime() -> None:
    """OT: no swap at start, then swap every 3 rounds. R24 ends with team-T
    on CT (halftime swap), and R25 continues that — only at R28 do sides
    flip back, and so on alternately."""
    # Player starting on T:
    assert player_side_in_round("T", 25) is Side.CT  # OT half 1 (continues from R24)
    assert player_side_in_round("T", 28) is Side.T   # OT half 2 (swap)
    assert player_side_in_round("T", 31) is Side.CT  # OT half 3 (swap)
    assert player_side_in_round("T", 34) is Side.T   # OT half 4 (swap)
    # And the inverse for a player starting on CT:
    assert player_side_in_round("CT", 25) is Side.T
    assert player_side_in_round("CT", 28) is Side.CT


def test_player_side_passes_through_unknown_side_start() -> None:
    assert player_side_in_round(None, 5) is None
    assert player_side_in_round("Spectator", 5) is None


# -------------------------------------------------- SQL builders (smoke test)


def test_sql_builders_compile() -> None:
    """The SQL helpers must produce something SQLAlchemy can render — full
    semantics are exercised against the DB by the player_stats tests."""
    from typing import Any

    from sqlalchemy import column, select

    from app.analysis.core.side import is_round_flipped_sql, player_side_in_round_sql

    side_col: Any = column("side_start")
    round_col: Any = column("round_number")
    flipped = is_round_flipped_sql(round_col)
    side = player_side_in_round_sql(side_col, round_col)

    stmt = select(flipped, side)
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
    assert "round_number" in compiled
    assert "side_start" in compiled
