"""Lifetime crown / clown records + the batched award resolver.

Awards are derived from votes (never stored), so the records page recomputes
them per in-scope inhouse match and tallies per winner. This exercises that
path end-to-end against Postgres:

* ``match_votes.resolve_awards_for_matches`` resolves many matches at once.
* ``records.get_records`` surfaces ``most_crowns`` / ``most_clowns`` in the
  lifetime-totals section, scoped to friends and gated to inhouse scopes.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.db import async_session_maker
from app.models.inhouse_lobby import InhouseLobby, InhouseLobbyStatus
from app.models.inhouse_match_vote import CLOWN, MVP, InhouseMatchVote
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
from app.models.player import Player
from app.services.match_votes import resolve_awards_for_matches
from app.services.records import get_records

pytestmark = pytest.mark.asyncio

_BASE = 76561198_600_000_000
P1, P2, P3, P4 = _BASE + 1, _BASE + 2, _BASE + 3, _BASE + 4
NON_FRIEND = _BASE + 9

_M1 = 9_700_000_000_000_001
_M2 = 9_700_000_000_000_002
_M3 = 9_700_000_000_000_003


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _votes(match_id: int, category: str, voters: list[int], target: int) -> list[InhouseMatchVote]:
    return [
        InhouseMatchVote(
            match_id=match_id, voter_steam_id=v, category=category, target_steam_id=target
        )
        for v in voters
    ]


async def _seed() -> None:
    """Three inhouse matches with votes:

    * M1 → crown P1, clown P2
    * M2 → crown P1, clown P3
    * M3 → crown NON_FRIEND (no clown)

    So friend crowns: P1=2; friend clowns: P2=1, P3=1. NON_FRIEND's crown
    must be filtered out of the friend-scoped records.
    """
    async with async_session_maker() as db:
        db.add_all(
            [
                Player(steam_id=P1, is_friend=True),
                Player(steam_id=P2, is_friend=True),
                Player(steam_id=P3, is_friend=True),
                Player(steam_id=P4, is_friend=True),
                Player(steam_id=NON_FRIEND, is_friend=False),
            ]
        )
        await db.commit()

    async with async_session_maker() as db:
        season = InhouseSeason(started_at=_now(), created_by_steam_id=P1)
        db.add(season)
        await db.commit()
        await db.refresh(season)
        season_id = season.id

    async with async_session_maker() as db:
        for mid in (_M1, _M2, _M3):
            db.add(
                Match(
                    steam_match_id=mid,
                    match_type="inhouse",
                    map="de_mirage",
                    played_at=_now(),
                    download_status="complete",
                    analysis_status="complete",
                    final_score_t=13,
                    final_score_ct=8,
                )
            )
        await db.commit()

    async with async_session_maker() as db:
        for i, mid in enumerate((_M1, _M2, _M3)):
            db.add(
                InhouseLobby(
                    season_id=season_id,
                    status=InhouseLobbyStatus.COMPLETE.value,
                    map="de_mirage",
                    team_a_player_ids=[P1, P2],
                    team_b_player_ids=[P3, P4],
                    created_by_steam_id=P1,
                    match_id=mid,
                    matchzy_matchid=f"mz-award-{i}",
                )
            )
        await db.commit()

    async with async_session_maker() as db:
        db.add_all(
            [
                *_votes(_M1, MVP, [P2, P3, P4], P1),
                *_votes(_M1, CLOWN, [P1, P3, P4], P2),
                *_votes(_M2, MVP, [P2, P3, P4], P1),
                *_votes(_M2, CLOWN, [P1, P2, P4], P3),
                *_votes(_M3, MVP, [P1, P2, P3], NON_FRIEND),
            ]
        )
        await db.commit()


def _section(resp, key):
    return next((s for s in resp.sections if s.key == key), None)


def _record(section, key):
    return next((r for r in section.records if r.key == key), None)


async def test_resolve_awards_for_matches_batched(clean_db) -> None:
    await _seed()
    async with async_session_maker() as db:
        awards = await resolve_awards_for_matches(db, {_M1: 1, _M2: 1, _M3: 1})

    assert awards[_M1].mvp_steam_id == str(P1)
    assert awards[_M1].clown_steam_id == str(P2)
    assert awards[_M2].mvp_steam_id == str(P1)
    assert awards[_M2].clown_steam_id == str(P3)
    assert awards[_M3].mvp_steam_id == str(NON_FRIEND)
    assert awards[_M3].clown_steam_id is None


async def test_resolve_awards_for_matches_empty() -> None:
    async with async_session_maker() as db:
        assert await resolve_awards_for_matches(db, {}) == {}


async def test_lifetime_crowns_and_clowns(clean_db) -> None:
    await _seed()
    async with async_session_maker() as db:
        resp = await get_records(
            db,
            since=None,
            until=None,
            map_filter=None,
            match_type="inhouse",
            season_id=None,
            friend_ids=None,
        )

    lifetime = _section(resp, "lifetime_totals")
    assert lifetime is not None

    crowns = _record(lifetime, "most_crowns")
    assert crowns is not None
    # P1 won both crowns; the non-friend's crown is filtered out.
    assert [h.steam_id for h in crowns.holders] == [str(P1)]
    assert crowns.holders[0].value == 2.0
    assert crowns.holders[0].value_display == "2 crowns"

    clowns = _record(lifetime, "most_clowns")
    assert clowns is not None
    # P2 and P3 each one clown; tie ordered by steam_id ascending.
    assert [(h.steam_id, h.value) for h in clowns.holders] == [(str(P2), 1.0), (str(P3), 1.0)]


async def test_crowns_clowns_absent_for_premier_scope(clean_db) -> None:
    await _seed()
    async with async_session_maker() as db:
        resp = await get_records(
            db,
            since=None,
            until=None,
            map_filter=None,
            match_type="premier",
            season_id=None,
            friend_ids=None,
        )
    lifetime = _section(resp, "lifetime_totals")
    # No inhouse SQL aggregates and the award query is gated off → either the
    # section is dropped entirely or it carries no crown/clown records.
    if lifetime is not None:
        assert _record(lifetime, "most_crowns") is None
        assert _record(lifetime, "most_clowns") is None
