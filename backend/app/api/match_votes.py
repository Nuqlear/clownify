"""Inhouse clown / mvp match-voting endpoints.

GET  /api/match/:id/votes   full voting state (tallies + derived awards)
POST /api/match/:id/vote    cast / change / clear the caller's vote

Voting is inhouse-only and restricted to match participants (no spectators,
no self-votes). The awarded clown / mvp is derived from the votes — see
``app.inhouse.awards`` — so it recomputes live as votes change.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_player, require_friend
from app.db import get_session
from app.models.match import Match
from app.models.player import Player
from app.schemas.match_vote import CastMatchVoteRequest, MatchVotesRead
from app.services import match_votes

router = APIRouter(prefix="/api/match", tags=["match-votes"])


async def _require_inhouse_match(db: AsyncSession, match_id: int) -> Match:
    match = await db.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="match not found")
    if match.match_type != "inhouse":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="voting is only available for inhouse matches",
        )
    return match


def _parse_target(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="invalid target_steam_id"
        ) from e


@router.get("/{match_id}/votes", response_model=MatchVotesRead)
async def get_votes(
    match_id: int,
    db: AsyncSession = Depends(get_session),
    viewer: Player | None = Depends(get_current_player),
) -> MatchVotesRead:
    await _require_inhouse_match(db, match_id)
    season_id = await match_votes.match_season_id(db, match_id)
    return await match_votes.get_match_votes(
        db,
        match_id,
        season_id,
        viewer_steam_id=int(viewer.steam_id) if viewer is not None else None,
        viewer_is_friend=bool(viewer is not None and viewer.is_friend),
    )


@router.post("/{match_id}/vote", response_model=MatchVotesRead)
async def cast_vote(
    match_id: int,
    payload: CastMatchVoteRequest,
    db: AsyncSession = Depends(get_session),
    player: Player = Depends(require_friend),
) -> MatchVotesRead:
    """Cast / change / clear the caller's vote, returning the updated state.

    ``target_steam_id=None`` retracts the caller's vote in that category.
    Non-participant voters get 403; an invalid target (self, or someone who
    didn't play) gets 400.
    """
    await _require_inhouse_match(db, match_id)
    target = _parse_target(payload.target_steam_id)
    try:
        await match_votes.cast_vote(
            db,
            match_id=match_id,
            voter_steam_id=int(player.steam_id),
            category=payload.category,
            target_steam_id=target,
        )
    except match_votes.NotParticipantError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e)) from e
    except match_votes.InvalidTargetError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e

    season_id = await match_votes.match_season_id(db, match_id)
    return await match_votes.get_match_votes(
        db,
        match_id,
        season_id,
        viewer_steam_id=int(player.steam_id),
        viewer_is_friend=True,
    )
