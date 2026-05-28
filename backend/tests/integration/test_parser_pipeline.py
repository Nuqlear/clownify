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

from app.analysis.parsing.parsed_demo import ParsedDemo
from app.db import async_session_maker
from app.models.event import Kill
from app.models.highlight import HighlightCandidate
from app.models.inhouse_lobby import InhouseLobby, InhouseLobbyStatus
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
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
            {
                "round_num": 1,
                "tick": 100,
                "attacker_steamid": 1,
                "victim_steamid": 21,
                "victim_side": "CT",
                "weapon": "ak47",
                "headshot": True,
                "penetrated": False,
                "thrusmoke": False,
                "noscope": False,
                "assister_steamid": None,
                "flash_assister_steamid": None,
            },
            {
                "round_num": 1,
                "tick": 110,
                "attacker_steamid": 1,
                "victim_steamid": 22,
                "victim_side": "CT",
                "weapon": "ak47",
                "headshot": False,
                "penetrated": False,
                "thrusmoke": False,
                "noscope": False,
                "assister_steamid": None,
                "flash_assister_steamid": None,
            },
            {
                "round_num": 1,
                "tick": 120,
                "attacker_steamid": 1,
                "victim_steamid": 3,
                "victim_side": "CT",
                "weapon": "ak47",
                "headshot": False,
                "penetrated": False,
                "thrusmoke": False,
                "noscope": False,
                "assister_steamid": 2,
                "flash_assister_steamid": None,
            },
            # Round 2 — friend 2 dies to non-friend 21.
            {
                "round_num": 2,
                "tick": 200,
                "attacker_steamid": 21,
                "victim_steamid": 2,
                "victim_side": "T",
                "weapon": "awp",
                "headshot": True,
                "penetrated": False,
                "thrusmoke": False,
                "noscope": False,
                "assister_steamid": None,
                "flash_assister_steamid": None,
            },
            # Round 3 — non-friend 22 wallbangs friend 1.
            {
                "round_num": 3,
                "tick": 300,
                "attacker_steamid": 22,
                "victim_steamid": 1,
                "victim_side": "T",
                "weapon": "ak47",
                "headshot": False,
                "penetrated": True,
                "thrusmoke": False,
                "noscope": False,
                "assister_steamid": None,
                "flash_assister_steamid": None,
            },
        ],
        schema_overrides={"assister_steamid": pl.Int64, "flash_assister_steamid": pl.Int64},
    )

    damages = pl.DataFrame(
        [
            {
                "round_num": 1,
                "tick": 100,
                "attacker_steamid": 1,
                "victim_steamid": 21,
                "weapon": "ak47",
                "dmg_health": 100,
                "attacker_side": "T",
            },
            {
                "round_num": 1,
                "tick": 110,
                "attacker_steamid": 1,
                "victim_steamid": 22,
                "weapon": "ak47",
                "dmg_health": 100,
                "attacker_side": "T",
            },
            {
                "round_num": 1,
                "tick": 120,
                "attacker_steamid": 1,
                "victim_steamid": 3,
                "weapon": "ak47",
                "dmg_health": 85,
                "attacker_side": "T",
            },
            {
                "round_num": 2,
                "tick": 200,
                "attacker_steamid": 21,
                "victim_steamid": 2,
                "weapon": "awp",
                "dmg_health": 100,
                "attacker_side": "CT",
            },
            {
                "round_num": 3,
                "tick": 300,
                "attacker_steamid": 22,
                "victim_steamid": 1,
                "weapon": "ak47",
                "dmg_health": 90,
                "attacker_side": "CT",
            },
        ]
    )

    rounds = pl.DataFrame(
        [
            {
                "round_num": 1,
                "winner": "T",
                "round_end_reason": "elim",
                "start_tick": 10,
                "end_tick": 200,
                "tickrate": 64,
            },
            {
                "round_num": 2,
                "winner": "CT",
                "round_end_reason": "elim",
                "start_tick": 300,
                "end_tick": 500,
                "tickrate": 64,
            },
            {
                "round_num": 3,
                "winner": "CT",
                "round_end_reason": "elim",
                "start_tick": 600,
                "end_tick": 800,
                "tickrate": 64,
            },
        ]
    )

    grenades = pl.DataFrame(
        [
            {"round_num": 1, "tick": 50, "thrower_steamid": 1, "grenade_type": "smoke"},
            {"round_num": 1, "tick": 80, "thrower_steamid": 2, "grenade_type": "hegrenade"},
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
            select(func.count())
            .select_from(MatchPlayerStats)
            .where(MatchPlayerStats.match_id == match_id)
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
            (
                await db.execute(
                    select(HighlightCandidate).where(HighlightCandidate.match_id == match_id)
                )
            )
            .scalars()
            .all()
        )

        assert len(highlights) >= 1
        # Every highlight's primary actor must be a friend.
        for h in highlights:
            assert h.player_steam_id in {1, 2}, f"highlight for non-friend: {h.player_steam_id}"

        # Specifically: friend 1's burst should be present.
        bursts = [
            h for h in highlights if h.type == "multi_kill_3_in_5s" and h.player_steam_id == 1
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
            select(func.count())
            .select_from(MatchPlayerStats)
            .where(MatchPlayerStats.match_id == match_id)
        )
        first_highlight_count = await db.scalar(
            select(func.count())
            .select_from(HighlightCandidate)
            .where(HighlightCandidate.match_id == match_id)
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
            select(func.count())
            .select_from(MatchPlayerStats)
            .where(MatchPlayerStats.match_id == match_id)
        )
        second_highlight_count = await db.scalar(
            select(func.count())
            .select_from(HighlightCandidate)
            .where(HighlightCandidate.match_id == match_id)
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


def _fake_parsed_demo_with_bots() -> ParsedDemo:
    """Same shape as `_fake_parsed_demo` but with two bot steamids mixed in.

    Bot 0 (canonical demoparser2 bot id) and 999 (synthetic) trade a couple
    of kills with real players. The fixture asserts both that bot rows
    survive in the kills table AND that they're filtered out of the
    per-player aggregate tables.
    """
    kills = pl.DataFrame(
        [
            # Real player 1 gets a couple of kills.
            {
                "round_num": 1,
                "tick": 100,
                "attacker_steamid": 1,
                "victim_steamid": 21,
                "victim_side": "CT",
                "weapon": "ak47",
                "headshot": True,
                "penetrated": False,
                "thrusmoke": False,
                "noscope": False,
                "assister_steamid": None,
                "flash_assister_steamid": None,
            },
            # Bot 0 kills real player 2 — bot as attacker.
            {
                "round_num": 1,
                "tick": 110,
                "attacker_steamid": 0,
                "victim_steamid": 2,
                "victim_side": "T",
                "weapon": "ak47",
                "headshot": False,
                "penetrated": False,
                "thrusmoke": False,
                "noscope": False,
                "assister_steamid": None,
                "flash_assister_steamid": None,
            },
            # Real player 3 kills bot 999 — bot as victim.
            {
                "round_num": 2,
                "tick": 200,
                "attacker_steamid": 3,
                "victim_steamid": 999,
                "victim_side": "CT",
                "weapon": "awp",
                "headshot": True,
                "penetrated": False,
                "thrusmoke": False,
                "noscope": False,
                "assister_steamid": None,
                "flash_assister_steamid": None,
            },
        ],
        schema_overrides={"assister_steamid": pl.Int64, "flash_assister_steamid": pl.Int64},
    )
    damages = pl.DataFrame(
        [
            {
                "round_num": 1,
                "tick": 100,
                "attacker_steamid": 1,
                "victim_steamid": 21,
                "weapon": "ak47",
                "dmg_health": 100,
                "attacker_side": "T",
            },
            {
                "round_num": 1,
                "tick": 110,
                "attacker_steamid": 0,
                "victim_steamid": 2,
                "weapon": "ak47",
                "dmg_health": 100,
                "attacker_side": "CT",
            },
            {
                "round_num": 2,
                "tick": 200,
                "attacker_steamid": 3,
                "victim_steamid": 999,
                "weapon": "awp",
                "dmg_health": 100,
                "attacker_side": "T",
            },
        ]
    )
    rounds = pl.DataFrame(
        [
            {
                "round_num": 1,
                "winner": "T",
                "round_end_reason": "elim",
                "start_tick": 10,
                "end_tick": 200,
                "tickrate": 64,
            },
            {
                "round_num": 2,
                "winner": "T",
                "round_end_reason": "elim",
                "start_tick": 300,
                "end_tick": 500,
                "tickrate": 64,
            },
        ]
    )
    grenades = pl.DataFrame(
        [
            {"round_num": 1, "tick": 50, "thrower_steamid": 1, "grenade_type": "smoke"},
        ]
    )
    return ParsedDemo(kills=kills, damages=damages, rounds=rounds, grenades=grenades)


@pytest.mark.asyncio
async def test_inhouse_filters_bots_from_aggregates_but_keeps_events(clean_db, monkeypatch) -> None:
    """Inhouse demo with bot steamids: aggregates roster-only, events keep bots.

    Walks the same `process_match` path as the other tests but with
    `match_type='inhouse'` and a linked `InhouseLobby` whose roster
    omits the bot steamids. Asserts:

      • match_player_stats and match_players contain ONLY roster members
        (bots 0 / 999 absent), so the FK to players.steam_id stays clean.
      • kills table keeps every event including the two bot ones,
        so the kills-tab UI can still render bot-on-human and human-on-bot
        kills in solo-test demos.
    """
    match_id = TEST_MATCH_ID_BASE + 4
    monkeypatch.setattr(parser_worker, "parse_demo", lambda path: _fake_parsed_demo_with_bots())

    team_a = [1, 2, 3]
    team_b = [21, 22]
    roster = set(team_a + team_b)

    async with async_session_maker() as db:
        for sid in team_a + team_b:
            db.add(Player(steam_id=sid, is_friend=True))
        db.add(
            Match(
                steam_match_id=match_id,
                map="de_anubis",
                match_type="inhouse",
                played_at=datetime.now(timezone.utc),
                download_status="complete",
                analysis_status="running",
            )
        )
        await db.commit()

    async with async_session_maker() as db:
        season = InhouseSeason(
            started_at=datetime.now(timezone.utc),
            created_by_steam_id=team_a[0],
        )
        db.add(season)
        await db.commit()
        await db.refresh(season)

    async with async_session_maker() as db:
        lobby = InhouseLobby(
            season_id=season.id,
            status=InhouseLobbyStatus.LIVE.value,
            map="de_anubis",
            team_a_player_ids=team_a,
            team_b_player_ids=team_b,
            created_by_steam_id=team_a[0],
            matchzy_matchid=f"test-{match_id}",
            match_id=match_id,
        )
        db.add(lobby)
        await db.commit()

    await parser_worker.process_match(match_id)

    async with async_session_maker() as db:
        match = await db.get(Match, match_id)
        assert match is not None
        assert match.analysis_status == "complete"

        # match_player_stats: only roster members; bots 0 and 999 absent.
        # Roster members who never appeared in any event correctly have no
        # row — match_players is per-demo, not per-roster. The invariant is
        # (a) results are a subset of the roster and (b) bots are filtered.
        stat_steamids = set(
            (
                await db.execute(
                    select(MatchPlayerStats.steam_id).where(MatchPlayerStats.match_id == match_id)
                )
            )
            .scalars()
            .all()
        )
        assert (
            stat_steamids <= roster
        ), f"match_player_stats {stat_steamids} not a subset of roster {roster}"
        assert (
            0 not in stat_steamids and 999 not in stat_steamids
        ), f"bot steamids leaked into match_player_stats: {stat_steamids}"
        # Sanity: the real players who DID appear in events made it through.
        assert {1, 2, 3, 21} <= stat_steamids

        # kills table: bot rows preserved (raw BigInteger columns, no FK).
        all_kills = (
            await db.execute(
                select(Kill.killer_steam_id, Kill.victim_steam_id).where(Kill.match_id == match_id)
            )
        ).all()
        killers = {k for k, _ in all_kills}
        victims = {v for _, v in all_kills}
        assert 0 in killers, "bot 0 should still appear as a killer in kills table"
        assert 999 in victims, "bot 999 should still appear as a victim in kills table"
        assert len(all_kills) == 3

        # And: no Player row was created for the bot steamids (filter runs
        # before _ensure_player_rows_exist).
        for bot_sid in (0, 999):
            bot_player = await db.get(Player, bot_sid)
            assert bot_player is None, f"bot {bot_sid} leaked a Player row"
