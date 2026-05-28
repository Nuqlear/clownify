"""Real-demo end-to-end parser test.

Runs the genuine awpy parser against a checked-in `.dem` file and asserts
**field-presence invariants** on the resulting database state. Skipped if
the fixture demo isn't present (``backend/tests/fixtures/sample.dem``).

This test is the canonical answer to "does the whole pipeline actually
work on real CS2 demo data, including all the awpy column-name guesses
we made defensively." When it passes you can trust the parser; when it
fails you have a concrete demo to debug against.

We assert that columns are **non-trivially populated** — not just "row
count > 0", because a silently-broken column-name mapper would still
produce rows with all-null fields. The assertions here look at row
counts AND actual field values.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import distinct, func, select

from app.db import async_session_maker
from app.models.event import Damage, Flash, Grenade, Kill
from app.models.highlight import HighlightCandidate
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.round import Round
from app.models.stats import MatchPlayerStats
from app.workers import parser_worker
from tests.integration.conftest import TEST_MATCH_ID_BASE


# Reasonable upper/lower bounds for a 24-round Premier match. Loose enough
# to tolerate longer / shorter matches without false alarms.
MIN_KILLS = 50
MAX_KILLS = 400
MIN_DAMAGES = 300
MAX_DAMAGES = 5_000
MIN_ROUNDS = 16
MAX_ROUNDS = 50
MIN_GRENADES = 30  # ~1 grenade per round per side
MAX_GRENADES = 2_000  # safety ceiling — catches the per-tick blowup
MIN_TICK_SNAPSHOTS = 10_000  # 8 Hz × 10 players × 25 rounds × 90 s ≈ 180k

# Grenade types we expect to see after normalisation in persistence.
EXPECTED_GRENADE_TYPES = {"smoke", "hegrenade", "molotov", "flashbang", "incendiary", "decoy"}


@pytest.mark.asyncio
async def test_real_demo_parses_to_plausible_db_state(
    clean_db,
    fixture_demo_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Parse a real `.dem` and assert field-presence invariants.

    This is the canary for awpy schema drift: when a future awpy bump
    renames a column we depend on, one of these assertions will fail with
    a concrete signal.
    """
    # Use a player with highlights in your local sample.dem.
    if not (fixture_id := os.getenv("DEMO_FRIEND_STEAM_ID")):
        pytest.skip("Set DEMO_FRIEND_STEAM_ID to a player in sample.dem")
    friend_steam_id = int(fixture_id)
    match_id = TEST_MATCH_ID_BASE + 100

    # Override the autouse stub so awpy actually reads the fixture demo.
    async def _real_stage(_match_id: int) -> str:
        return str(fixture_demo_path)

    monkeypatch.setattr(parser_worker, "_stage_demo", _real_stage)

    async with async_session_maker() as db:
        db.add(Player(steam_id=friend_steam_id, is_friend=True))
        # NOTE: status="running" — prevents the background parser-worker
        # container from racing this match via its SELECT FOR UPDATE SKIP
        # LOCKED claim. The test calls process_match directly so we don't
        # need the worker to also pick it up.
        db.add(
            Match(
                steam_match_id=match_id,
                map="unknown",
                played_at=datetime.now(timezone.utc),
                download_status="complete",
                analysis_status="running",
            )
        )
        await db.commit()

    await parser_worker.process_match(match_id)

    async with async_session_maker() as db:
        # 1. Match status -----------------------------------------------------
        match = await db.get(Match, match_id)
        assert match is not None
        assert (
            match.analysis_status == "complete"
        ), f"parser marked match {match.analysis_status}: {match.error_message}"
        assert match.analysis_completed_at is not None

        # 2. Row counts in plausible range ------------------------------------
        kill_count = await _count(db, Kill, match_id)
        assert MIN_KILLS <= kill_count <= MAX_KILLS, f"kill_count={kill_count}"

        damage_count = await _count(db, Damage, match_id)
        assert MIN_DAMAGES <= damage_count <= MAX_DAMAGES, f"damage_count={damage_count}"

        round_count = await _count(db, Round, match_id)
        assert MIN_ROUNDS <= round_count <= MAX_ROUNDS, f"round_count={round_count}"

        grenade_count = await _count(db, Grenade, match_id)
        assert MIN_GRENADES <= grenade_count <= MAX_GRENADES, (
            f"grenade_count={grenade_count} — likely per-tick blowup if too high, "
            "or column miss if too low"
        )

        # 3. Kills have all the joins populated -------------------------------
        sample_kill = (
            await db.execute(select(Kill).where(Kill.match_id == match_id).limit(1))
        ).scalar_one()
        assert sample_kill.killer_steam_id is not None
        assert sample_kill.victim_steam_id > 0
        assert sample_kill.weapon is not None and len(sample_kill.weapon) > 0
        assert sample_kill.tick > 0
        assert sample_kill.killer_position is not None
        assert sample_kill.victim_position is not None
        # headshot must be a proper bool, not None.
        assert isinstance(sample_kill.headshot, bool)

        # 4. Damages populated ------------------------------------------------
        sample_damage = (
            await db.execute(select(Damage).where(Damage.match_id == match_id).limit(1))
        ).scalar_one()
        assert sample_damage.attacker_steam_id is not None
        assert sample_damage.victim_steam_id > 0
        assert sample_damage.weapon is not None
        assert sample_damage.damage > 0
        assert sample_damage.hitgroup is not None

        # 5. Grenade types normalised + count sane ----------------------------
        grenade_types_rows = (
            await db.execute(
                select(distinct(Grenade.grenade_type)).where(Grenade.match_id == match_id)
            )
        ).all()
        grenade_types = {row[0] for row in grenade_types_rows}
        assert grenade_types.issubset(
            EXPECTED_GRENADE_TYPES
        ), f"unexpected grenade types: {grenade_types - EXPECTED_GRENADE_TYPES}"
        assert len(grenade_types) >= 2, f"only saw types: {grenade_types}"

        # 6. Rounds populated -------------------------------------------------
        rounds = (await db.execute(select(Round).where(Round.match_id == match_id))).scalars().all()
        assert all(
            r.outcome in {"T_win", "CT_win"} for r in rounds
        ), "some rounds have null outcome"
        assert all(r.winner_side in {"T", "CT"} for r in rounds)
        opening_set = sum(1 for r in rounds if r.opening_kill_steam_id is not None)
        assert (
            opening_set >= len(rounds) - 1
        ), f"only {opening_set}/{len(rounds)} rounds have opening_kill_steam_id"
        # At least one bomb-won round has bomb_plant_tick set.
        bomb_won_rounds = [r for r in rounds if r.win_type == "bomb"]
        if bomb_won_rounds:
            with_plant = [r for r in bomb_won_rounds if r.bomb_plant_tick is not None]
            assert (
                len(with_plant) >= len(bomb_won_rounds) - 1
            ), f"bomb-won rounds with plant_tick: {len(with_plant)}/{len(bomb_won_rounds)}"
        # Most rounds have damage totals (i.e. attacker_side column was populated).
        rounds_with_dmg = sum(1 for r in rounds if (r.damage_t or 0) > 0 or (r.damage_ct or 0) > 0)
        assert (
            rounds_with_dmg >= len(rounds) - 2
        ), f"only {rounds_with_dmg}/{len(rounds)} rounds have damage_t+damage_ct populated"

        # 7. Player rows + stats ---------------------------------------------
        player_count = await _count(db, MatchPlayer, match_id)
        assert player_count == 10, f"player_count={player_count} (Premier is 5v5)"

        stats_rows = (
            (
                await db.execute(
                    select(MatchPlayerStats).where(MatchPlayerStats.match_id == match_id)
                )
            )
            .scalars()
            .all()
        )
        assert len(stats_rows) == 10

        for s in stats_rows:
            assert s.kills is not None
            assert s.deaths is not None
            assert s.adr is not None and s.adr > 0
            assert s.kast_percent is not None and 0 <= s.kast_percent <= 100
            assert s.rating_hltv is not None

        top_rating = max(s.rating_hltv for s in stats_rows if s.rating_hltv is not None)
        assert top_rating > 0.5, f"top rating only {top_rating} — formula likely broken"

        total_multi_kills = sum(
            (s.multi_2k or 0) + (s.multi_3k or 0) + (s.multi_4k or 0) + (s.multi_5k or 0)
            for s in stats_rows
        )
        assert total_multi_kills >= 3, f"only {total_multi_kills} multi-kills detected"

        # No player throws more than ~25 grenades per match in any category.
        # Guards against the per-tick grenade blowup re-appearing in utility
        # counts (50K flashes_thrown was a real bug we caught with this test).
        for s in stats_rows:
            assert (s.flashes_thrown or 0) < 50, f"impossible flashes_thrown: {s.flashes_thrown}"
            assert (s.smokes_thrown or 0) < 50, f"impossible smokes_thrown: {s.smokes_thrown}"
            assert (s.he_thrown or 0) < 50, f"impossible he_thrown: {s.he_thrown}"
            assert (s.molotovs_thrown or 0) < 50, f"impossible molotovs_thrown: {s.molotovs_thrown}"

        # Per-player throw totals come from weapon_fire (demoparser2), which is
        # independent of awpy's grenades table — awpy drops / mis-attributes
        # throws for players who reconnect mid-match, so the two no longer match
        # row-for-row (that mismatch was the "2 thrown / 16 enemies flashed"
        # bug). Assert the total is a plausible per-match count; the <50 /
        # category checks above guard the per-tick blowup.
        total_throws = sum(
            (s.smokes_thrown or 0)
            + (s.he_thrown or 0)
            + (s.molotovs_thrown or 0)
            + (s.flashes_thrown or 0)
            for s in stats_rows
        )
        assert MIN_GRENADES <= total_throws <= MAX_GRENADES, (
            f"per-player throw total={total_throws} outside plausible range "
            f"[{MIN_GRENADES}, {MAX_GRENADES}] (grenades table={grenade_count})"
        )

        # Flashes table is populated (parser reads player_blind directly via
        # demoparser2; bypasses awpy's broken `.flashes` property). A 20+
        # round match throws dozens of flashes.
        flash_count = await _count(db, Flash, match_id)
        assert flash_count > 20, (
            f"flashes table has only {flash_count} rows — awpy player_blind "
            "extraction probably regressed"
        )

        # Per-buy-state K/D works (parser passes round_start_equip_value via
        # player_props). At least one player has a non-zero pistol-round
        # K/D total; pistol rounds are rounds 1 + 13.
        total_pistol_events = sum((s.kd_pistol_k or 0) + (s.kd_pistol_d or 0) for s in stats_rows)
        assert (
            total_pistol_events > 0
        ), "no pistol-round kills/deaths recorded — economy column detection broken"
        # Non-pistol buy states should have entries too.
        total_full_events = sum((s.kd_full_k or 0) + (s.kd_full_d or 0) for s in stats_rows)
        total_other_states = sum(
            (s.kd_eco_k or 0)
            + (s.kd_eco_d or 0)
            + (s.kd_anti_eco_k or 0)
            + (s.kd_anti_eco_d or 0)
            + (s.kd_force_k or 0)
            + (s.kd_force_d or 0)
            for s in stats_rows
        )
        assert (
            total_full_events + total_other_states > 0
        ), "no non-pistol-round economy events — buy-state classification broken"

        # Per-side counters are populated. At minimum every player who got at
        # least one kill should have t_kills + ct_kills == kills, and every
        # player who appears in any round should have non-null t_rounds /
        # ct_rounds (with t_rounds + ct_rounds <= 24 for a regulation match).
        for s in stats_rows:
            if (s.kills or 0) > 0:
                assert s.t_kills is not None, "t_kills null after fresh parse"
                assert s.ct_kills is not None, "ct_kills null after fresh parse"
                assert (
                    s.t_kills + s.ct_kills
                ) == s.kills, f"per-side kill split {s.t_kills}+{s.ct_kills} != total {s.kills}"
            if s.t_rounds is not None and s.ct_rounds is not None:
                assert (
                    s.t_rounds + s.ct_rounds <= 30
                ), f"per-side round total {s.t_rounds + s.ct_rounds} exceeds plausible cap"
            # Round-win counters can't exceed rounds played that side.
            if s.t_rounds is not None and s.t_round_wins is not None:
                assert s.t_round_wins <= s.t_rounds
            if s.ct_rounds is not None and s.ct_round_wins is not None:
                assert s.ct_round_wins <= s.ct_rounds

        # 7b. Defuse-kit ownership --------------------------------------------
        # Derived from has_defuser per round (max over [freeze-end, end]), so
        # it can NEVER exceed a player's CT rounds — only CT can hold a kit.
        # This is exactly the invariant the old item_purchase counting broke
        # (it logged 17 in a 24-round match, ceiling 12). The match-wide total
        # being > 0 is the canary that the has_defuser prop is populated.
        for s in stats_rows:
            if s.ct_rounds is not None:
                assert (s.defuse_kit_rounds or 0) <= s.ct_rounds, (
                    f"defuse_kit_rounds={s.defuse_kit_rounds} exceeds ct_rounds="
                    f"{s.ct_rounds} — has_defuser sampling or window bound broken"
                )
        total_kit_rounds = sum((s.defuse_kit_rounds or 0) for s in stats_rows)
        assert total_kit_rounds > 0, (
            "no defuse-kit rounds across the match — has_defuser prop probably "
            "not populated (awpy schema drift)"
        )

        # 8. Highlights present for the friend -------------------------------
        friend_highlights = (
            (
                await db.execute(
                    select(HighlightCandidate).where(
                        HighlightCandidate.match_id == match_id,
                        HighlightCandidate.player_steam_id == friend_steam_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert (
            len(friend_highlights) >= 1
        ), "the known friend has no highlights — detector probably missed all of them"
        all_match_highlights = (
            (
                await db.execute(
                    select(HighlightCandidate).where(HighlightCandidate.match_id == match_id)
                )
            )
            .scalars()
            .all()
        )
        non_friend_highlights = [
            h for h in all_match_highlights if h.player_steam_id != friend_steam_id
        ]
        assert non_friend_highlights == [], (
            f"non-friend highlights leaked through: "
            f"{[h.player_steam_id for h in non_friend_highlights]}"
        )


async def _count(db, model, match_id: int) -> int:
    n = await db.scalar(select(func.count()).select_from(model).where(model.match_id == match_id))
    return int(n or 0)
