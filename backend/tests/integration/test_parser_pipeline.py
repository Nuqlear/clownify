"""End-to-end parser-worker pipeline test.

Exercises the *real* `process_match` codepath against the *real* Postgres
schema, but with `parse_demo` monkey-patched to return a hand-built
``ParsedDemo`` so we don't need a real `.dem` file to run.

What this proves:
  • Worker pipeline runs: parse → trades → KAST → clutches → utility
    → economy → highlights → persist → mark_complete.
  • Idempotent re-parse: same fake demo, run twice, end-state row counts
    don't drift (no duplicate match_player_stats rows, no orphan events).
  • Friend filtering on highlights: only friends-marked players' highlights
    are persisted.

Complementary to the unit tests in tests/test_*.py — those isolate the
formulas; this asserts the wires all hook up.
"""

from __future__ import annotations

from datetime import datetime, timezone

import polars as pl
import pytest
from sqlalchemy import func, select

from app.analysis.parser import ParsedDemo
from app.db import async_session_maker
from app.models.event import Damage, Kill
from app.models.highlight import HighlightCandidate
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.round import Round
from app.models.stats import MatchPlayerStats
from app.workers import parser_worker
from tests.integration.conftest import TEST_MATCH_ID_BASE


def _fake_parsed_demo() -> ParsedDemo:
    """A synthetic demo: 3 rounds, 2 friends + 3 non-friends, plausible events."""
    # Friend SteamIDs: 1, 2. Non-friends: 3, 21, 22.
    kills = pl.DataFrame(
        [
            # Round 1 — friend 1 gets a 3K (a triple).
            {"round_num": 1, "tick": 100, "attacker_steamid": 1, "victim_steamid": 21, "victim_side": "CT", "weapon": "ak47", "headshot": True, "penetrated": False, "thrusmoke": False, "noscope": False, "assister_steamid": None, "flash_assister_steamid": None},
            {"round_num": 1, "tick": 110, "attacker_steamid": 1, "victim_steamid": 22, "victim_side": "CT", "weapon": "ak47", "headshot": False, "penetrated": False, "thrusmoke": False, "noscope": False, "assister_steamid": None, "flash_assister_steamid": None},
            {"round_num": 1, "tick": 120, "attacker_steamid": 1, "victim_steamid": 3,  "victim_side": "CT", "weapon": "ak47", "headshot": False, "penetrated": False, "thrusmoke": False, "noscope": False, "assister_steamid": 2, "flash_assister_steamid": None},
            # Round 2 — friend 2 dies to non-friend 21.
            {"round_num": 2, "tick": 200, "attacker_steamid": 21, "victim_steamid": 2, "victim_side": "T", "weapon": "awp", "headshot": True, "penetrated": False, "thrusmoke": False, "noscope": False, "assister_steamid": None, "flash_assister_steamid": None},
            # Round 3 — non-friend 22 wallbangs friend 1.
            {"round_num": 3, "tick": 300, "attacker_steamid": 22, "victim_steamid": 1, "victim_side": "T", "weapon": "ak47", "headshot": False, "penetrated": True, "thrusmoke": False, "noscope": False, "assister_steamid": None, "flash_assister_steamid": None},
        ],
        schema_overrides={"assister_steamid": pl.Int64, "flash_assister_steamid": pl.Int64},
    )

    damages = pl.DataFrame(
        [
            {"round_num": 1, "tick": 100, "attacker_steamid": 1,  "victim_steamid": 21, "weapon": "ak47", "dmg_health": 100, "attacker_side": "T"},
            {"round_num": 1, "tick": 110, "attacker_steamid": 1,  "victim_steamid": 22, "weapon": "ak47", "dmg_health": 100, "attacker_side": "T"},
            {"round_num": 1, "tick": 120, "attacker_steamid": 1,  "victim_steamid": 3,  "weapon": "ak47", "dmg_health":  85, "attacker_side": "T"},
            {"round_num": 2, "tick": 200, "attacker_steamid": 21, "victim_steamid": 2,  "weapon": "awp",  "dmg_health": 100, "attacker_side": "CT"},
            {"round_num": 3, "tick": 300, "attacker_steamid": 22, "victim_steamid": 1,  "weapon": "ak47", "dmg_health":  90, "attacker_side": "CT"},
        ]
    )

    rounds = pl.DataFrame(
        [
            {"round_num": 1, "winner": "T",  "round_end_reason": "elim", "start_tick":   10, "end_tick":  200, "tickrate": 64},
            {"round_num": 2, "winner": "CT", "round_end_reason": "elim", "start_tick":  300, "end_tick":  500, "tickrate": 64},
            {"round_num": 3, "winner": "CT", "round_end_reason": "elim", "start_tick":  600, "end_tick":  800, "tickrate": 64},
        ]
    )

    grenades = pl.DataFrame(
        [
            {"round_num": 1, "tick":  50, "thrower_steamid": 1, "grenade_type": "smoke"},
            {"round_num": 1, "tick":  80, "thrower_steamid": 2, "grenade_type": "hegrenade"},
        ]
    )

    return ParsedDemo(kills=kills, damages=damages, rounds=rounds, grenades=grenades)


@pytest.mark.asyncio
async def test_full_pipeline_writes_expected_rows(clean_db, monkeypatch) -> None:
    """Run the worker pipeline end-to-end; verify match_player_stats, kills,
    damages, and highlights all land in the DB."""
    match_id = TEST_MATCH_ID_BASE + 1
    monkeypatch.setattr(parser_worker, "parse_demo", lambda path: _fake_parsed_demo())

    # Mark friends 1 and 2 as allow-listed.
    async with async_session_maker() as db:
        db.add_all(
            [
                Player(steam_id=1, is_friend=True),
                Player(steam_id=2, is_friend=True),
            ]
        )
        db.add(
            Match(
                steam_match_id=match_id,
                map="de_mirage",
                played_at=datetime.now(timezone.utc),
                download_status="complete",
                analysis_status="running",

            )
        )
        await db.commit()

    # Run the actual worker function on this match.
    await parser_worker.process_match(match_id)

    # Assert: match completed, rows present.
    async with async_session_maker() as db:
        match = await db.get(Match, match_id)
        assert match is not None
        assert match.analysis_status == "complete"
        assert match.analysis_completed_at is not None

        # Per-player stats exist for everyone who appeared in the demo.
        player_stat_count = await db.scalar(
            select(func.count()).select_from(MatchPlayerStats).where(MatchPlayerStats.match_id == match_id)
        )
        assert player_stat_count == 5  # 1, 2, 3, 21, 22

        # Friend 1 got 3 kills, 1 death — should match.
        stats_1 = await db.scalar(
            select(MatchPlayerStats).where(
                MatchPlayerStats.match_id == match_id,
                MatchPlayerStats.steam_id == 1,
            )
        )
        assert stats_1 is not None
        assert stats_1.kills == 3
        assert stats_1.deaths == 1
        assert stats_1.multi_3k == 1

        # Kills table row count matches synthetic input.
        kill_count = await db.scalar(
            select(func.count()).select_from(Kill).where(Kill.match_id == match_id)
        )
        assert kill_count == 5

        # Rounds persisted.
        round_count = await db.scalar(
            select(func.count()).select_from(Round).where(Round.match_id == match_id)
        )
        assert round_count == 3

        # Highlights: friend 1's 3 kills in round 1 are all within 20 ticks
        # (~0.3s), so the burst detector emits a `multi_kill_3_in_5s`. (The
        # old `triple` type was dropped per rework-highlight-catalog —
        # round-spread triples no longer surface.) Friend 2 has no notable
        # event in this fixture.
        highlights = (
            await db.execute(
                select(HighlightCandidate).where(HighlightCandidate.match_id == match_id)
            )
        ).scalars().all()

        assert len(highlights) >= 1
        # Every highlight's primary actor must be a friend.
        for h in highlights:
            assert h.player_steam_id in {1, 2}, f"highlight for non-friend: {h.player_steam_id}"

        # Specifically: friend 1's burst should be present.
        bursts = [
            h for h in highlights
            if h.type == "multi_kill_3_in_5s" and h.player_steam_id == 1
        ]
        assert len(bursts) == 1
        assert bursts[0].round_number == 1
        assert bursts[0].polarity == "positive"
        assert bursts[0].base_score == 30
        # significance_score = round(base_score * context_multiplier). With
        # round 1, t/ct_before = 0/0, no round-ender flag: context = 1.0625.
        # significance = round(30 * 1.0625) = 32.
        assert bursts[0].significance_score == 32


@pytest.mark.asyncio
async def test_reparse_is_idempotent(clean_db, monkeypatch) -> None:
    """Run the same match twice; assert row counts are stable."""
    match_id = TEST_MATCH_ID_BASE + 2
    monkeypatch.setattr(parser_worker, "parse_demo", lambda path: _fake_parsed_demo())

    async with async_session_maker() as db:
        db.add(Player(steam_id=1, is_friend=True))
        db.add(Player(steam_id=2, is_friend=True))
        db.add(
            Match(
                steam_match_id=match_id,
                map="de_mirage",
                played_at=datetime.now(timezone.utc),
                download_status="complete",
                analysis_status="running",

            )
        )
        await db.commit()

    # First parse.
    await parser_worker.process_match(match_id)

    async with async_session_maker() as db:
        first_kill_count = await db.scalar(
            select(func.count()).select_from(Kill).where(Kill.match_id == match_id)
        )
        first_stat_count = await db.scalar(
            select(func.count()).select_from(MatchPlayerStats).where(MatchPlayerStats.match_id == match_id)
        )
        first_highlight_count = await db.scalar(
            select(func.count()).select_from(HighlightCandidate).where(HighlightCandidate.match_id == match_id)
        )

        # Reset to pending so process_match runs again.
        match = await db.get(Match, match_id)
        assert match is not None
        # status="running" — see top-of-file note; keeps the worker container
        # from re-claiming this match while the test runs the second parse.
        match.analysis_status = "running"
        await db.commit()

    # Second parse (re-parse).
    await parser_worker.process_match(match_id)

    async with async_session_maker() as db:
        second_kill_count = await db.scalar(
            select(func.count()).select_from(Kill).where(Kill.match_id == match_id)
        )
        second_stat_count = await db.scalar(
            select(func.count()).select_from(MatchPlayerStats).where(MatchPlayerStats.match_id == match_id)
        )
        second_highlight_count = await db.scalar(
            select(func.count()).select_from(HighlightCandidate).where(HighlightCandidate.match_id == match_id)
        )

    assert second_kill_count == first_kill_count
    assert second_stat_count == first_stat_count
    assert second_highlight_count == first_highlight_count


@pytest.mark.asyncio
async def test_pipeline_marks_failed_on_parse_error(clean_db, monkeypatch) -> None:
    """If parse_demo raises, the match flips to analysis_status='failed' with
    the error message captured."""
    match_id = TEST_MATCH_ID_BASE + 3

    def _broken_parse(_path: str) -> ParsedDemo:
        raise RuntimeError("simulated awpy crash")

    monkeypatch.setattr(parser_worker, "parse_demo", _broken_parse)

    async with async_session_maker() as db:
        db.add(
            Match(
                steam_match_id=match_id,
                map="de_mirage",
                played_at=datetime.now(timezone.utc),
                download_status="complete",
                analysis_status="running",

            )
        )
        await db.commit()

    await parser_worker.process_match(match_id)

    async with async_session_maker() as db:
        match = await db.get(Match, match_id)
        assert match is not None
        assert match.analysis_status == "failed"
        assert match.error_message is not None
        assert "simulated awpy crash" in match.error_message
