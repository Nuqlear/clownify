"""Unit tests for app.analysis.parser.read_premier_ratings.

We stub demoparser2's DemoParser so the test doesn't need a real .dem file.
The goal is to lock down the per-row coercion (0 → None, non-int → None,
NaN → None) and the empty / missing-column / panic branches that decide
whether the parser-worker writes ratings or leaves them NULL.
"""

from __future__ import annotations

import sys
import types

import pandas as pd
import pytest

from app.analysis.parsing import premier as parser


RANK_COL = "CCSPlayerController.m_iCompetitiveRanking"
WIN_COL = "CCSPlayerController.m_iCompetitiveRankingPredicted_Win"
LOSS_COL = "CCSPlayerController.m_iCompetitiveRankingPredicted_Loss"
TIE_COL = "CCSPlayerController.m_iCompetitiveRankingPredicted_Tie"


class _FakeDemoParser:
    def __init__(self, df: pd.DataFrame, *, raise_on_init: bool = False) -> None:
        if raise_on_init:
            raise RuntimeError("synthetic init failure")
        self._df = df

    def parse_ticks(self, fields, ticks=None):  # noqa: D401 - test stub
        return self._df


def _install_fake(monkeypatch: pytest.MonkeyPatch, df: pd.DataFrame, **kw) -> None:
    fake_module = types.ModuleType("demoparser2")
    fake_module.DemoParser = lambda path: _FakeDemoParser(df, **kw)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "demoparser2", fake_module)


def _row(steamid: int, ranking: object, w: object, loss: object, t: object) -> dict:
    return {
        "steamid": steamid,
        RANK_COL: ranking,
        WIN_COL: w,
        LOSS_COL: loss,
        TIE_COL: t,
    }


def test_happy_path_extracts_all_players(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame(
        [
            _row(76561198000000001, 10978, 11461, 10855, 11035),
            _row(76561198000000002, 10356, 10798, 10247, 10414),
        ]
    )
    _install_fake(monkeypatch, df)
    out = parser.read_premier_ratings("/fake/demo.dem")
    assert set(out.keys()) == {76561198000000001, 76561198000000002}
    p1 = out[76561198000000001]
    assert p1.rating_before == 10978
    assert p1.predicted_win == 11461
    assert p1.predicted_loss == 10855
    assert p1.predicted_tie == 11035


def test_zero_values_coerce_to_none(monkeypatch: pytest.MonkeyPatch) -> None:
    # CS2 uses 0 as the "no rating yet" sentinel — we don't want that
    # masquerading as "rated 0" in the DB.
    df = pd.DataFrame([_row(76561198000000001, 0, 0, 0, 0)])
    _install_fake(monkeypatch, df)
    out = parser.read_premier_ratings("/fake/demo.dem")
    # All four fields were 0 → no surviving signal → player not included.
    assert out == {}


def test_partial_zero_keeps_player(monkeypatch: pytest.MonkeyPatch) -> None:
    # Realistic odd case: ranking is set but a predicted column is 0.
    df = pd.DataFrame([_row(76561198000000001, 10978, 0, 10855, 11035)])
    _install_fake(monkeypatch, df)
    out = parser.read_premier_ratings("/fake/demo.dem")
    assert 76561198000000001 in out
    probe = out[76561198000000001]
    assert probe.rating_before == 10978
    assert probe.predicted_win is None
    assert probe.predicted_loss == 10855
    assert probe.predicted_tie == 11035


def test_nan_values_coerce_to_none(monkeypatch: pytest.MonkeyPatch) -> None:
    # Build the frame column-wise with explicit dtypes so the float NaN in
    # the ranking column doesn't promote steamid to float64 (which would
    # silently lose the bottom bits of a 64-bit Steam ID).
    df = pd.DataFrame(
        {
            "steamid": pd.Series([76561198000000001], dtype="int64"),
            RANK_COL: pd.Series([float("nan")], dtype="float64"),
            WIN_COL: pd.Series([11461], dtype="int64"),
            LOSS_COL: pd.Series([10855], dtype="int64"),
            TIE_COL: pd.Series([11035], dtype="int64"),
        }
    )
    _install_fake(monkeypatch, df)
    out = parser.read_premier_ratings("/fake/demo.dem")
    probe = out[76561198000000001]
    assert probe.rating_before is None
    assert probe.predicted_win == 11461


def test_missing_ranking_column_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame({"steamid": [76561198000000001], "tick": [1024]})
    _install_fake(monkeypatch, df)
    assert parser.read_premier_ratings("/fake/demo.dem") == {}


def test_missing_predicted_column_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    # If any of the four cols is absent we'd be making up a fake snapshot —
    # better to return {} so the worker stores NULL than half-populated rows.
    df = pd.DataFrame({"steamid": [1], RANK_COL: [10978], WIN_COL: [11461]})
    _install_fake(monkeypatch, df)
    assert parser.read_premier_ratings("/fake/demo.dem") == {}


def test_missing_steamid_column_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame({RANK_COL: [10978], WIN_COL: [11461], LOSS_COL: [10855], TIE_COL: [11035]})
    _install_fake(monkeypatch, df)
    assert parser.read_premier_ratings("/fake/demo.dem") == {}


def test_empty_df_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake(monkeypatch, pd.DataFrame())
    assert parser.read_premier_ratings("/fake/demo.dem") == {}


def test_parser_init_failure_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake(monkeypatch, pd.DataFrame(), raise_on_init=True)
    assert parser.read_premier_ratings("/fake/demo.dem") == {}


def test_keyboard_interrupt_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    # The except BaseException is intentional so demoparser2 panics get
    # swallowed — but KeyboardInterrupt MUST still propagate.
    fake_module = types.ModuleType("demoparser2")

    def _boom(path):
        raise KeyboardInterrupt()

    fake_module.DemoParser = _boom  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "demoparser2", fake_module)
    with pytest.raises(KeyboardInterrupt):
        parser.read_premier_ratings("/fake/demo.dem")


def test_non_int_steamid_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame(
        [
            {
                "steamid": "not-an-int",
                RANK_COL: 10978,
                WIN_COL: 11461,
                LOSS_COL: 10855,
                TIE_COL: 11035,
            },
            _row(76561198000000002, 10356, 10798, 10247, 10414),
        ]
    )
    _install_fake(monkeypatch, df)
    out = parser.read_premier_ratings("/fake/demo.dem")
    assert list(out.keys()) == [76561198000000002]
