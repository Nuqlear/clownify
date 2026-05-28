"""Integration tests for web map selection (veto / vote) against Postgres.

Covers the service orchestration in ``app.services.inhouse_service``:

  * ``create_lobby`` for veto/vote — map NULL, selection in_progress, queued.
  * ``cast_vote`` — eligibility, upsert (vote change), auto-resolve at the
    eligible-voter threshold.
  * ``force_resolve_step`` / ``force_map`` — admin overrides.
  * the launch gate — ``claim_pending_launch`` ignores a lobby until its
    selection finalises, then claims it.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.db import async_session_maker
from app.models.inhouse_lobby import (
    InhouseLobby,
    InhouseLobbyLaunchStatus,
    InhouseLobbySelectionStatus,
)
from app.models.inhouse_lobby_map_vote import InhouseLobbyMapVote
from app.models.inhouse_season import InhouseSeason
from app.models.player import Player
from app.services import inhouse_service


pytestmark = pytest.mark.asyncio

POOL = ["de_mirage", "de_inferno", "de_nuke"]  # 3 maps → 2 veto bans


async def _seed_players_and_season() -> list[int]:
    base = 76561198_000_000_000
    player_ids = [base + i for i in range(10)]
    async with async_session_maker() as db:
        for i, sid in enumerate(player_ids):
            db.add(Player(steam_id=sid, display_name=f"P{i}", is_friend=True))
        await db.commit()
    async with async_session_maker() as db:
        db.add(
            InhouseSeason(started_at=datetime.now(timezone.utc), created_by_steam_id=player_ids[0])
        )
        await db.commit()
    return player_ids


async def _create(player_ids: list[int], mode: str) -> InhouseLobby:
    async with async_session_maker() as db:
        return await inhouse_service.create_lobby(
            db,
            player_ids=player_ids,
            map_name=None,
            selection_mode=mode,
            created_by_steam_id=player_ids[0],
            map_pool=POOL,
            default_rating=1000,
        )


async def _reload(lobby_id: int) -> InhouseLobby:
    async with async_session_maker() as db:
        row = await db.get(InhouseLobby, lobby_id)
        assert row is not None
        return row


async def _cast(lobby_id: int, steam_id: int, map_name: str) -> None:
    async with async_session_maker() as db:
        await inhouse_service.cast_vote(
            db,
            lobby_id=lobby_id,
            player_steam_id=steam_id,
            map_name=map_name,
            map_pool=POOL,
            default_rating=1000,
        )


# ---------------------------------------------------------------------------
# create
# ---------------------------------------------------------------------------


async def test_create_veto_lobby_pending_no_map(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "veto")
    assert lobby.map is None
    assert lobby.selection_mode == "veto"
    assert lobby.selection_status == InhouseLobbySelectionStatus.IN_PROGRESS.value
    assert lobby.launch_status == InhouseLobbyLaunchStatus.QUEUED.value
    assert lobby.veto_first_ban_team in ("team_a", "team_b")
    assert list(lobby.veto_banned_maps) == []


async def test_create_vote_lobby_no_first_ban_team(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "vote")
    assert lobby.map is None
    assert lobby.selection_mode == "vote"
    assert lobby.veto_first_ban_team is None


# ---------------------------------------------------------------------------
# cast_vote
# ---------------------------------------------------------------------------


async def test_vote_change_is_an_upsert(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "vote")
    await _cast(lobby.id, pids[0], "de_mirage")
    await _cast(lobby.id, pids[0], "de_nuke")  # change my mind

    async with async_session_maker() as db:
        rows = (
            (
                await db.execute(
                    select(InhouseLobbyMapVote).where(InhouseLobbyMapVote.lobby_id == lobby.id)
                )
            )
            .scalars()
            .all()
        )
    assert len(rows) == 1
    assert rows[0].map == "de_nuke"


async def test_wrong_team_cannot_vote_in_veto(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "veto")
    row = await _reload(lobby.id)
    other_team = (
        list(row.team_b_player_ids)
        if row.veto_first_ban_team == "team_a"
        else list(row.team_a_player_ids)
    )
    with pytest.raises(inhouse_service.VoteNotEligibleError):
        await _cast(lobby.id, other_team[0], "de_mirage")


async def test_vote_mode_auto_resolves_when_all_ten_voted(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "vote")
    for sid in pids[:-1]:
        await _cast(lobby.id, sid, "de_nuke")
    mid = await _reload(lobby.id)
    assert mid.selection_status == InhouseLobbySelectionStatus.IN_PROGRESS.value  # 9/10
    await _cast(lobby.id, pids[-1], "de_nuke")
    done = await _reload(lobby.id)
    assert done.selection_status == InhouseLobbySelectionStatus.COMPLETE.value
    assert done.map == "de_nuke"


async def test_full_veto_leaves_one_map(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "veto")
    row = await _reload(lobby.id)
    first = list(
        row.team_a_player_ids if row.veto_first_ban_team == "team_a" else row.team_b_player_ids
    )
    second = list(
        row.team_b_player_ids if row.veto_first_ban_team == "team_a" else row.team_a_player_ids
    )

    for sid in first:
        await _cast(lobby.id, sid, "de_mirage")
    after_first = await _reload(lobby.id)
    assert list(after_first.veto_banned_maps) == ["de_mirage"]
    assert after_first.selection_status == InhouseLobbySelectionStatus.IN_PROGRESS.value

    for sid in second:
        await _cast(lobby.id, sid, "de_inferno")
    done = await _reload(lobby.id)
    assert list(done.veto_banned_maps) == ["de_mirage", "de_inferno"]
    assert done.selection_status == InhouseLobbySelectionStatus.COMPLETE.value
    assert done.map == "de_nuke"


async def test_cannot_vote_for_already_banned_map(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "veto")
    row = await _reload(lobby.id)
    first = list(
        row.team_a_player_ids if row.veto_first_ban_team == "team_a" else row.team_b_player_ids
    )
    for sid in first:
        await _cast(lobby.id, sid, "de_mirage")  # bans de_mirage, advances to step 1
    second = list(
        row.team_b_player_ids if row.veto_first_ban_team == "team_a" else row.team_a_player_ids
    )
    with pytest.raises(inhouse_service.SelectionError):
        await _cast(lobby.id, second[0], "de_mirage")  # already banned


# ---------------------------------------------------------------------------
# admin overrides
# ---------------------------------------------------------------------------


async def test_force_resolve_with_partial_votes(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "veto")
    row = await _reload(lobby.id)
    first = list(
        row.team_a_player_ids if row.veto_first_ban_team == "team_a" else row.team_b_player_ids
    )
    await _cast(lobby.id, first[0], "de_nuke")  # only one vote, no auto-resolve

    async with async_session_maker() as db:
        await inhouse_service.force_resolve_step(
            db, lobby_id=lobby.id, map_pool=POOL, default_rating=1000
        )
    done = await _reload(lobby.id)
    assert list(done.veto_banned_maps) == ["de_nuke"]  # resolved with the lone vote


async def test_force_map_finalises_immediately(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "veto")
    async with async_session_maker() as db:
        await inhouse_service.force_map(db, lobby_id=lobby.id, map_name="de_inferno", map_pool=POOL)
    done = await _reload(lobby.id)
    assert done.map == "de_inferno"
    assert done.selection_status == InhouseLobbySelectionStatus.COMPLETE.value


# ---------------------------------------------------------------------------
# launch gate
# ---------------------------------------------------------------------------


async def test_claim_blocked_until_selection_complete(clean_db: None) -> None:
    pids = await _seed_players_and_season()
    lobby = await _create(pids, "vote")

    async with async_session_maker() as db:
        assert (
            await inhouse_service.claim_pending_launch(db, lease_ttl_seconds=300, max_attempts=3)
            is None
        )

    for sid in pids:
        await _cast(lobby.id, sid, "de_nuke")
    done = await _reload(lobby.id)
    assert done.selection_status == InhouseLobbySelectionStatus.COMPLETE.value

    async with async_session_maker() as db:
        claimed = await inhouse_service.claim_pending_launch(
            db, lease_ttl_seconds=300, max_attempts=3
        )
    assert claimed is not None
    assert claimed.id == lobby.id
