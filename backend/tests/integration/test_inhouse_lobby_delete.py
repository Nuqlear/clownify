"""Lobby delete cascades to the parsed match + reverts inhouse ratings.

``inhouse_service.delete`` is the "delete lobby" path. When the lobby
produced a parsed match it must mirror the match-delete path
(``app.api.admin.delete_match``): revert each player's rating to
``rating_before``, drop the match (cascading ``inhouse_rating_history``),
then drop the lobby — but refuse (``LobbyHasLaterRatingError``) when a
player already has a later inhouse rating event, since reverting would
overwrite newer values.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.db import async_session_maker
from app.models.inhouse_lobby import InhouseLobby, InhouseLobbyStatus
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
from app.models.player import Player
from app.models.player_inhouse_rating import PlayerInhouseRating
from app.services import inhouse_service

pytestmark = pytest.mark.asyncio

_BASE = 76561198_500_000_000
_MATCH = 9_800_000_000_000_001
_LATER_MATCH = 9_800_000_000_000_002


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _seed_scenario() -> tuple[int, int, int]:
    """Seed season + 2 players + an inhouse match + a complete linked lobby
    + rating history (+12 / -12) + the resulting player ratings.

    Returns (lobby_id, p_a, p_b).
    """
    p_a, p_b = _BASE + 1, _BASE + 2
    async with async_session_maker() as db:
        db.add_all([Player(steam_id=p_a, is_friend=True), Player(steam_id=p_b, is_friend=True)])
        await db.commit()
    async with async_session_maker() as db:
        season = InhouseSeason(started_at=_now(), created_by_steam_id=p_a)
        db.add(season)
        await db.commit()
        await db.refresh(season)
        season_id = season.id
    async with async_session_maker() as db:
        db.add(
            Match(
                steam_match_id=_MATCH,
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
        lobby = InhouseLobby(
            season_id=season_id,
            status=InhouseLobbyStatus.COMPLETE.value,
            map="de_mirage",
            team_a_player_ids=[p_a],
            team_b_player_ids=[p_b],
            created_by_steam_id=p_a,
            match_id=_MATCH,
            matchzy_matchid="mz-del-1",
            server_password="pw",
        )
        db.add(lobby)
        await db.commit()
        await db.refresh(lobby)
        lobby_id = lobby.id
    async with async_session_maker() as db:
        db.add_all(
            [
                InhouseRatingHistory(
                    season_id=season_id,
                    player_steam_id=p_a,
                    match_id=_MATCH,
                    rating_before=1000,
                    rating_after=1012,
                    delta=12,
                    created_at=_now(),
                ),
                InhouseRatingHistory(
                    season_id=season_id,
                    player_steam_id=p_b,
                    match_id=_MATCH,
                    rating_before=1000,
                    rating_after=988,
                    delta=-12,
                    created_at=_now(),
                ),
                PlayerInhouseRating(
                    season_id=season_id,
                    player_steam_id=p_a,
                    rating=1012,
                    games_played=1,
                ),
                PlayerInhouseRating(
                    season_id=season_id,
                    player_steam_id=p_b,
                    rating=988,
                    games_played=1,
                ),
            ]
        )
        await db.commit()
    return lobby_id, p_a, p_b


async def _rating(season_id: int, steam_id: int) -> PlayerInhouseRating | None:
    async with async_session_maker() as db:
        return await db.get(PlayerInhouseRating, (season_id, steam_id))


async def test_delete_lobby_cascades_match_and_reverts_rating(clean_db: None) -> None:
    lobby_id, p_a, p_b = await _seed_scenario()
    async with async_session_maker() as db:
        season_id = (await db.get(InhouseLobby, lobby_id)).season_id  # type: ignore[union-attr]

    async with async_session_maker() as db:
        await inhouse_service.delete(db, lobby_id=lobby_id)

    async with async_session_maker() as db:
        assert await db.get(InhouseLobby, lobby_id) is None
        assert await db.get(Match, _MATCH) is None
        # inhouse_rating_history is ON DELETE CASCADE off the match.
        rows = (
            await db.execute(
                InhouseRatingHistory.__table__.select().where(
                    InhouseRatingHistory.match_id == _MATCH
                )
            )
        ).all()
        assert rows == []
    # Ratings reverted to rating_before, games_played decremented.
    ra = await _rating(season_id, p_a)
    rb = await _rating(season_id, p_b)
    assert ra is not None and ra.rating == 1000 and ra.games_played == 0
    assert rb is not None and rb.rating == 1000 and rb.games_played == 0


async def test_delete_lobby_blocked_by_later_rating_event(clean_db: None) -> None:
    lobby_id, p_a, p_b = await _seed_scenario()
    async with async_session_maker() as db:
        season_id = (await db.get(InhouseLobby, lobby_id)).season_id  # type: ignore[union-attr]
        # A later inhouse match for p_a → reverting this lobby would clobber it.
        db.add(
            Match(
                steam_match_id=_LATER_MATCH,
                match_type="inhouse",
                map="de_dust2",
                played_at=_now(),
                download_status="complete",
                analysis_status="complete",
            )
        )
        await db.commit()
        db.add(
            InhouseRatingHistory(
                season_id=season_id,
                player_steam_id=p_a,
                match_id=_LATER_MATCH,
                rating_before=1012,
                rating_after=1020,
                delta=8,
                created_at=_now(),
            )
        )
        await db.commit()

    async with async_session_maker() as db:
        with pytest.raises(inhouse_service.LobbyHasLaterRatingError):
            await inhouse_service.delete(db, lobby_id=lobby_id)

    # Nothing was deleted or reverted.
    async with async_session_maker() as db:
        assert await db.get(InhouseLobby, lobby_id) is not None
        assert await db.get(Match, _MATCH) is not None
    ra = await _rating(season_id, p_a)
    assert ra is not None and ra.rating == 1012 and ra.games_played == 1


async def test_delete_lobby_without_match_deletes_outright(clean_db: None) -> None:
    async with async_session_maker() as db:
        p = _BASE + 9
        db.add(Player(steam_id=p, is_friend=True))
        await db.commit()
    async with async_session_maker() as db:
        season = InhouseSeason(started_at=_now(), created_by_steam_id=p)
        db.add(season)
        await db.commit()
        await db.refresh(season)
        season_id = season.id
    async with async_session_maker() as db:
        lobby = InhouseLobby(
            season_id=season_id,
            status=InhouseLobbyStatus.CANCELLED.value,
            map="de_nuke",
            team_a_player_ids=[p],
            team_b_player_ids=[],
            created_by_steam_id=p,
            match_id=None,
            matchzy_matchid="mz-del-nomatch",
            server_password="pw",
        )
        db.add(lobby)
        await db.commit()
        await db.refresh(lobby)
        lobby_id = lobby.id

    async with async_session_maker() as db:
        await inhouse_service.delete(db, lobby_id=lobby_id)
    async with async_session_maker() as db:
        assert await db.get(InhouseLobby, lobby_id) is None
