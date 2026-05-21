"""Unit tests for app.analysis.parser.read_match_type.

We stub demoparser2's DemoParser so the test doesn't need a real .dem file.
The goal is to lock down the int → string mapping and the empty/missing
branches that decide whether the parser-worker proceeds or cancels.
"""

from __future__ import annotations

import sys
import types

import pandas as pd
import pytest

from app.analysis.parsing import premier as parser


RANK_TYPE_COL = "CCSPlayerController.m_iCompetitiveRankType"


class _FakeDemoParser:
    """Minimal stand-in for demoparser2.DemoParser used by read_match_type."""

    def __init__(self, df: pd.DataFrame, *, raise_on_init: bool = False) -> None:
        if raise_on_init:
            raise RuntimeError("synthetic init failure")
        self._df = df

    def parse_ticks(self, fields, ticks=None):  # noqa: D401 - test stub
        return self._df


def _install_fake(monkeypatch: pytest.MonkeyPatch, df: pd.DataFrame, **kw) -> None:
    """Replace ``demoparser2.DemoParser`` with our fake for one test."""
    fake_module = types.ModuleType("demoparser2")
    fake_module.DemoParser = lambda path: _FakeDemoParser(df, **kw)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "demoparser2", fake_module)


def test_rank_type_11_returns_premier(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame({RANK_TYPE_COL: [11, 11, 11, 11, 11, 11, 11, 11, 11, 11]})
    _install_fake(monkeypatch, df)
    assert parser.read_match_type("/fake/demo.dem") == "premier"


def test_rank_type_12_returns_competitive(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame({RANK_TYPE_COL: [12] * 10})
    _install_fake(monkeypatch, df)
    assert parser.read_match_type("/fake/demo.dem") == "competitive"


def test_rank_type_7_returns_wingman(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame({RANK_TYPE_COL: [7] * 4})
    _install_fake(monkeypatch, df)
    assert parser.read_match_type("/fake/demo.dem") == "wingman"


def test_mode_wins_over_outliers(monkeypatch: pytest.MonkeyPatch) -> None:
    # One private-profile player shows rank_type=0; the other nine are Premier.
    df = pd.DataFrame({RANK_TYPE_COL: [11, 11, 11, 11, 11, 11, 11, 11, 11, 0]})
    _install_fake(monkeypatch, df)
    assert parser.read_match_type("/fake/demo.dem") == "premier"


def test_unknown_rank_type_returns_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame({RANK_TYPE_COL: [99] * 10})
    _install_fake(monkeypatch, df)
    assert parser.read_match_type("/fake/demo.dem") == "unknown"


def test_missing_column_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame({"tick": [1024]})  # column not present at all
    _install_fake(monkeypatch, df)
    assert parser.read_match_type("/fake/demo.dem") is None


def test_empty_df_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame()
    _install_fake(monkeypatch, df)
    assert parser.read_match_type("/fake/demo.dem") is None


def test_all_null_values_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame({RANK_TYPE_COL: [None, None, None]})
    _install_fake(monkeypatch, df)
    assert parser.read_match_type("/fake/demo.dem") is None


def test_parser_init_failure_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake(monkeypatch, pd.DataFrame(), raise_on_init=True)
    assert parser.read_match_type("/fake/demo.dem") is None
