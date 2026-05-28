"""Earn hooks against real Postgres: win/draw payout, re-parse idempotency,
crown/clown award settlement (freeze + credit), quorum/window gating, and
the auto-settle sweep.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.db import async_session_maker
from app.models.inhouse_award_settlement import InhouseAwardSettlement
from app.models.inhouse_lobby import InhouseLobby, InhouseLobbyStatus
from app.models.inhouse_match_vote import CLOWN, MVP, InhouseMatchVote
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.services.balance_service import get_balance
from app.services.economy_service import (
    credit_balance_for_inhouse_match,
    settle_inhouse_awards,
    sweep_due_award_settlements,
)
from app.services.match_votes import cast_vote
from app.settings import get_settings

pytestmark = pytest.mark.asyncio

_BASE = 76561198_800_000_000
P1, P2, P3, P4 = _BASE + 1, _BASE + 2, _BASE + 3, _BASE + 4


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _prep_env(monkeypatch: pytest.MonkeyPatch, **overrides: str) -> None:
    monkeypatch.setenv("ECONOMY_STARTER_BALANCE", "0")
    for k, v in overrides.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()


def _votes(match_id: int, category: str, voters: list[int], target: int) -> list[InhouseMatchVote]:
    return [
        InhouseMatchVote(
            match_id=match_id, voter_steam_id=v, category=category, target_steam_id=target
        )
        for v in voters
    ]


async def _seed_match(
    *,
    match_id: int,
    matchzy_id: str,
    score_a: int,
    score_b: int,
    played_at: datetime | None = None,
) -> int:
    """A complete inhouse match: 4 players, lobby (A=[P1,P2] B=[P3,P4]),
    match row, and per-player team_score so the winner is derivable.
    Returns the season_id."""
    async with async_session_maker() as db:
        for sid in (P1, P2, P3, P4):
            db.add(Player(steam_id=sid, is_friend=True))
        await db.commit()

    async with async_session_maker() as db:
        season = InhouseSeason(started_at=_now(), created_by_steam_id=P1)
        db.add(season)
        await db.commit()
        await db.refresh(season)
        season_id = season.id

    async with async_session_maker() as db:
        db.add(
            Match(
                steam_match_id=match_id,
                match_type="inhouse",
                map="de_mirage",
                played_at=played_at or _now(),
                download_status="complete",
                analysis_status="complete",
                final_score_t=score_a,
                final_score_ct=score_b,
            )
        )
        await db.commit()

    async with async_session_maker() as db:
        db.add(
            InhouseLobby(
                season_id=season_id,
                status=InhouseLobbyStatus.COMPLETE.value,
                map="de_mirage",
                team_a_player_ids=[P1, P2],
                team_b_player_ids=[P3, P4],
                created_by_steam_id=P1,
                match_id=match_id,
                matchzy_matchid=matchzy_id,
            )
        )
        for sid in (P1, P2):
            db.add(MatchPlayer(match_id=match_id, steam_id=sid, team_score=score_a))
        for sid in (P3, P4):
            db.add(MatchPlayer(match_id=match_id, steam_id=sid, team_score=score_b))
        await db.commit()
    return season_id


async def _balances() -> dict[int, int]:
    async with async_session_maker() as db:
        out = {sid: await get_balance(db, steam_id=sid) for sid in (P1, P2, P3, P4)}
        await db.commit()
        return out


# --------------------------------------------------------------------------
# Win / draw
# --------------------------------------------------------------------------


async def test_win_payout_credits_only_winning_team(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)  # win=100 default
    m = 9_800_000_000_000_001
    await _seed_match(match_id=m, matchzy_id="mz-w1", score_a=13, score_b=8)
    async with async_session_maker() as db:
        assert await credit_balance_for_inhouse_match(db, match_id=m) is True

    balances = await _balances()
    assert balances[P1] == 2000
    assert balances[P2] == 2000
    assert balances[P3] == 0
    assert balances[P4] == 0


async def test_reparse_does_not_double_pay(clean_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _prep_env(monkeypatch)
    m = 9_800_000_000_000_002
    await _seed_match(match_id=m, matchzy_id="mz-w2", score_a=13, score_b=8)
    async with async_session_maker() as db:
        await credit_balance_for_inhouse_match(db, match_id=m)
    async with async_session_maker() as db:
        # Second pass is a no-op (idempotent on the win keys).
        assert await credit_balance_for_inhouse_match(db, match_id=m) is False

    balances = await _balances()
    assert balances[P1] == 2000
    assert balances[P2] == 2000


async def test_draw_pays_everyone(clean_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _prep_env(monkeypatch)  # draw=40 default
    m = 9_800_000_000_000_003
    await _seed_match(match_id=m, matchzy_id="mz-d1", score_a=12, score_b=12)
    async with async_session_maker() as db:
        await credit_balance_for_inhouse_match(db, match_id=m)

    balances = await _balances()
    assert all(balances[sid] == 1000 for sid in (P1, P2, P3, P4))


# --------------------------------------------------------------------------
# Crown / clown settlement
# --------------------------------------------------------------------------


async def test_force_settle_freezes_and_credits_crown_clown(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)  # crown=150, clown=75 default
    m = 9_800_000_000_000_010
    await _seed_match(match_id=m, matchzy_id="mz-a1", score_a=13, score_b=8)
    async with async_session_maker() as db:
        db.add_all(
            [
                *_votes(m, MVP, [P2, P3, P4], P1),  # crown P1
                *_votes(m, CLOWN, [P1, P3, P4], P2),  # clown P2
            ]
        )
        await db.commit()

    async with async_session_maker() as db:
        assert await settle_inhouse_awards(db, match_id=m, force=True) is True

    # Frozen result + payouts.
    async with async_session_maker() as db:
        row = await db.get(InhouseAwardSettlement, m)
        assert row is not None
        assert row.crown_steam_id == P1
        assert row.clown_steam_id == P2

    balances = await _balances()
    assert balances[P1] == 2000  # crown
    assert balances[P2] == 2000  # clown
    assert balances[P3] == 0

    # Re-settle is a no-op (no double credit).
    async with async_session_maker() as db:
        assert await settle_inhouse_awards(db, match_id=m, force=True) is False
    assert (await _balances())[P1] == 2000


async def test_unsettled_match_credits_nobody(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)
    m = 9_800_000_000_000_011
    await _seed_match(match_id=m, matchzy_id="mz-a2", score_a=13, score_b=8)
    async with async_session_maker() as db:
        db.add_all(_votes(m, MVP, [P2, P3, P4], P1))
        await db.commit()
    # No settlement called → crown payout not credited yet.
    assert (await _balances())[P1] == 0


async def test_force_settle_no_quorum_pays_nobody(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Pin the quorum so the test is independent of the deployment's .env.
    _prep_env(
        monkeypatch,
        INHOUSE_AWARD_MIN_TOTAL_VOTES="3",
        INHOUSE_AWARD_MIN_WINNER_VOTES="2",
    )
    m = 9_800_000_000_000_012
    await _seed_match(match_id=m, matchzy_id="mz-a3", score_a=13, score_b=8)
    async with async_session_maker() as db:
        db.add_all(_votes(m, MVP, [P2], P1))  # 1 vote < quorum
        await db.commit()

    async with async_session_maker() as db:
        # Force settles the match (freezes), but with nobody crowned.
        assert await settle_inhouse_awards(db, match_id=m, force=True) is True
        row = await db.get(InhouseAwardSettlement, m)
        assert row is not None
        assert row.crown_steam_id is None
        assert row.clown_steam_id is None

    assert all(v == 0 for v in (await _balances()).values())


async def test_voting_pays_once_per_match(clean_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _prep_env(monkeypatch)  # vote payout 10 default
    m = 9_800_000_000_000_020
    await _seed_match(match_id=m, matchzy_id="mz-v1", score_a=13, score_b=8)

    async with async_session_maker() as db:
        await cast_vote(db, match_id=m, voter_steam_id=P1, category=MVP, target_steam_id=P2)
    assert (await _balances())[P1] == 1000
    # A second vote (other category) by the same player doesn't pay again.
    async with async_session_maker() as db:
        await cast_vote(db, match_id=m, voter_steam_id=P1, category=CLOWN, target_steam_id=P3)
    assert (await _balances())[P1] == 1000
    # A different voter earns their own 10.
    async with async_session_maker() as db:
        await cast_vote(db, match_id=m, voter_steam_id=P2, category=MVP, target_steam_id=P1)
    assert (await _balances())[P2] == 1000


async def test_auto_settle_waits_for_window(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Long window + a just-played match → auto-settle declines.
    _prep_env(monkeypatch, INHOUSE_AWARD_SETTLE_WINDOW_SECONDS="86400")
    m = 9_800_000_000_000_013
    await _seed_match(match_id=m, matchzy_id="mz-a4", score_a=13, score_b=8, played_at=_now())
    async with async_session_maker() as db:
        db.add_all([*_votes(m, MVP, [P2, P3, P4], P1), *_votes(m, CLOWN, [P1, P3, P4], P2)])
        await db.commit()

    async with async_session_maker() as db:
        assert await settle_inhouse_awards(db, match_id=m, force=False) is False
        assert await db.get(InhouseAwardSettlement, m) is None


async def test_sweep_auto_settles_after_window(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Window 0 → an old match with full quorum is swept and credited.
    _prep_env(monkeypatch, INHOUSE_AWARD_SETTLE_WINDOW_SECONDS="0")
    m = 9_800_000_000_000_014
    await _seed_match(
        match_id=m,
        matchzy_id="mz-a5",
        score_a=13,
        score_b=8,
        played_at=_now() - timedelta(hours=1),
    )
    async with async_session_maker() as db:
        db.add_all([*_votes(m, MVP, [P2, P3, P4], P1), *_votes(m, CLOWN, [P1, P3, P4], P2)])
        await db.commit()

    async with async_session_maker() as db:
        assert await sweep_due_award_settlements(db) == 1

    balances = await _balances()
    assert balances[P1] == 2000
    assert balances[P2] == 2000
