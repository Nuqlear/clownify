"""Admin-panel endpoints.

  GET   /api/admin/players                     — list every registered player
  POST  /api/admin/players                     — add by SteamID64 or profile URL
  PATCH /api/admin/players/:steam_id           — set alias, mark/unmark friend
  GET   /api/admin/config                      — current match-fetch interval
  PATCH /api/admin/config                      — change match-fetch interval

All routes require the admin role.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_admin
from app.auth.session import delete_sessions_for_player
from app.auth.steam_api import resolve_steam_id
from app.db import get_session
from app.ingest import backfill as backfill_service
from app.models.credentials import PlayerCredentials
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.poll_log import PollLog
from app.schemas.admin import (
    AddPlayerRequest,
    AdminPlayerRead,
    AdminStatus,
    ConfigPatchRequest,
    ConfigRead,
    FriendPollSummary,
    PatchPlayerRequest,
)
from app.schemas.backfill import BackfillRequest, BackfillStatus
from app.services.config import get_match_fetch_interval, set_match_fetch_interval
from app.services.players import ensure_player

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/players", response_model=list[AdminPlayerRead])
async def list_players(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> list[AdminPlayerRead]:
    """Every player ever encountered, friend or not, with per-friend onboarding/status."""
    # We want one row per player; LEFT JOIN credentials so non-friends still appear.
    # Plus a per-player "last match played at" via a correlated subquery.
    last_match_subq = (
        select(func.max(Match.played_at))
        .join(MatchPlayer, MatchPlayer.match_id == Match.steam_match_id)
        .where(MatchPlayer.steam_id == Player.steam_id)
        .correlate(Player)
        .scalar_subquery()
    )

    stmt = (
        select(
            Player,
            PlayerCredentials.is_active,
            PlayerCredentials.onboarded_at,
            last_match_subq.label("last_match_played_at"),
        )
        .outerjoin(PlayerCredentials, PlayerCredentials.steam_id == Player.steam_id)
        .order_by(desc(Player.is_friend), desc(Player.last_seen_at))
    )
    rows = (await db.execute(stmt)).all()

    return [
        AdminPlayerRead(
            steam_id=str(player.steam_id),
            display_name=player.display_name,
            avatar_url=player.avatar_url,
            alias=player.alias,
            is_friend=player.is_friend,
            is_active=bool(is_active),
            onboarded_at=onboarded_at,
            last_seen_at=player.last_seen_at,
            last_match_played_at=last_match,
        )
        for player, is_active, onboarded_at, last_match in rows
    ]


@router.post("/players", response_model=AdminPlayerRead, status_code=status.HTTP_201_CREATED)
async def add_player(
    payload: AddPlayerRequest,
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> AdminPlayerRead:
    """Mark a SteamID (or profile URL) as a friend."""
    try:
        steam_id = await resolve_steam_id(payload.steam_id_or_url)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e

    player = await ensure_player(db, steam_id, is_friend=True)

    if payload.alias is not None:
        player.alias = payload.alias.strip() or None
        await db.commit()
        await db.refresh(player)

    creds = await db.get(PlayerCredentials, steam_id)
    return AdminPlayerRead(
        steam_id=str(player.steam_id),
        display_name=player.display_name,
        avatar_url=player.avatar_url,
        alias=player.alias,
        is_friend=player.is_friend,
        is_active=bool(creds and creds.is_active),
        onboarded_at=creds.onboarded_at if creds else None,
        last_seen_at=player.last_seen_at,
    )


@router.patch("/players/{steam_id}", response_model=AdminPlayerRead)
async def patch_player(
    steam_id: int,
    payload: PatchPlayerRequest,
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> AdminPlayerRead:
    """Edit alias and/or toggle is_friend."""
    player = await db.get(Player, steam_id)
    if player is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="player not found")

    if payload.alias is not None:
        player.alias = payload.alias.strip() or None

    if payload.is_friend is not None:
        was_friend = player.is_friend
        player.is_friend = payload.is_friend
        # If we're un-marking, kill all their active sessions so access is
        # removed immediately rather than at next request.
        if was_friend and not payload.is_friend:
            await delete_sessions_for_player(db, steam_id)

    await db.commit()
    await db.refresh(player)

    creds = await db.get(PlayerCredentials, steam_id)
    return AdminPlayerRead(
        steam_id=str(player.steam_id),
        display_name=player.display_name,
        avatar_url=player.avatar_url,
        alias=player.alias,
        is_friend=player.is_friend,
        is_active=bool(creds and creds.is_active),
        onboarded_at=creds.onboarded_at if creds else None,
        last_seen_at=player.last_seen_at,
    )


@router.get("/config", response_model=ConfigRead)
async def get_config(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> ConfigRead:
    return ConfigRead(match_fetch_interval_seconds=await get_match_fetch_interval(db))


@router.patch("/config", response_model=ConfigRead)
async def patch_config(
    payload: ConfigPatchRequest,
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> ConfigRead:
    if payload.match_fetch_interval_seconds is not None:
        await set_match_fetch_interval(db, payload.match_fetch_interval_seconds)
    return ConfigRead(match_fetch_interval_seconds=await get_match_fetch_interval(db))


@router.get("/status", response_model=AdminStatus)
async def admin_status(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> AdminStatus:
    """Ingest-loop health snapshot for the admin panel."""
    from datetime import timedelta

    interval = await get_match_fetch_interval(db)

    # Per-friend most-recent poll. DISTINCT ON is Postgres-specific and beats
    # window functions for clarity at this scale.
    latest_log_subq = (
        select(
            PollLog.steam_id,
            func.max(PollLog.tick_at).label("max_tick"),
        )
        .group_by(PollLog.steam_id)
        .subquery()
    )

    stmt = (
        select(
            Player.steam_id,
            Player.display_name,
            Player.alias,
            PollLog.tick_at,
            PollLog.status,
            PollLog.error_message,
            PollLog.new_matches_count,
        )
        .select_from(Player)
        .outerjoin(latest_log_subq, latest_log_subq.c.steam_id == Player.steam_id)
        .outerjoin(
            PollLog,
            (PollLog.steam_id == latest_log_subq.c.steam_id)
            & (PollLog.tick_at == latest_log_subq.c.max_tick),
        )
        .where(Player.is_friend.is_(True))
        .order_by(Player.display_name.nulls_last(), Player.steam_id)
    )
    rows = (await db.execute(stmt)).all()

    friends = [
        FriendPollSummary(
            steam_id=str(r.steam_id),
            display_name=r.display_name,
            alias=r.alias,
            last_tick_at=r.tick_at,
            last_status=r.status,
            last_error_message=r.error_message,
            last_new_matches_count=r.new_matches_count,
        )
        for r in rows
    ]

    last_poll_at = max((f.last_tick_at for f in friends if f.last_tick_at), default=None)
    next_eta = (last_poll_at + timedelta(seconds=interval)) if last_poll_at else None

    return AdminStatus(
        last_poll_at=last_poll_at,
        next_poll_eta=next_eta,
        match_fetch_interval_seconds=interval,
        friends=friends,
    )


@router.post("/backfill", response_model=BackfillStatus, status_code=status.HTTP_202_ACCEPTED)
async def trigger_backfill(
    payload: BackfillRequest,
    _admin: Player = Depends(require_admin),
) -> BackfillStatus:
    """Spawn a backfill job for the selected friends and day-window.

    Backfill walks each friend's share-code chain forward from their
    current `latest_share_code` via the Steam Web API and resolves demo
    URLs through the gc-bridge sidecar. The job runs asynchronously; poll
    `GET /api/admin/backfill/:id` for status.
    """
    job = await backfill_service.start_backfill(friends=payload.friends, days=payload.days)
    return BackfillStatus(**job.status())


@router.get("/backfill/{job_id}", response_model=BackfillStatus)
async def get_backfill_status(
    job_id: str,
    _admin: Player = Depends(require_admin),
) -> BackfillStatus:
    job = backfill_service.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found")
    return BackfillStatus(**job.status())


@router.get("/backfill", response_model=list[BackfillStatus])
async def list_backfill_jobs(_admin: Player = Depends(require_admin)) -> list[BackfillStatus]:
    return [BackfillStatus(**j.status()) for j in backfill_service.list_jobs()]


@router.post("/matches/{match_id}/reparse", status_code=status.HTTP_202_ACCEPTED)
async def reparse_match(
    match_id: int,
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Queue one match for re-parsing.

    Sets ``analysis_status='pending'``; the parser-worker picks it up via
    its SKIP-LOCKED claim on the next tick. Idempotent — the persist layer
    deletes prior events/stats/highlights for the match before inserting.
    """
    match = await db.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="match not found")
    if match.download_status != "complete":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"cannot re-parse: download_status is {match.download_status!r}",
        )
    match.analysis_status = "pending"
    match.error_message = None
    await db.commit()
    return {"status": "queued", "match_id": str(match_id)}


@router.post("/reparse-all", status_code=status.HTTP_202_ACCEPTED)
async def reparse_all_matches(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Queue EVERY downloaded match for re-parse.

    Useful after a stats-formula change: bulk-flip the queue, the
    parser-worker drains it at its own pace.
    """
    stmt = (
        update(Match)
        .where(Match.download_status == "complete")
        .values(analysis_status="pending", error_message=None)
    )
    result = await db.execute(stmt)
    await db.commit()
    return {"status": "queued", "matches_queued": result.rowcount}


@router.post("/reparse/cancel", status_code=status.HTTP_202_ACCEPTED)
async def cancel_pending_reparses(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Cancel all currently-queued reparse jobs.

    Matches in ``analysis_status='pending'`` are moved to
    ``analysis_status='cancelled'`` so the parser-worker stops claiming
    them. Matches already in ``'running'`` finish on their own — the
    parser doesn't support graceful mid-parse cancellation (awpy is sync).
    """
    stmt = (
        update(Match).where(Match.analysis_status == "pending").values(analysis_status="cancelled")
    )
    result = await db.execute(stmt)
    await db.commit()
    return {"status": "ok", "cancelled": result.rowcount}
