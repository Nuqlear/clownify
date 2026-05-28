"""Admin-panel endpoints.

  GET   /api/admin/players                     — list every registered player
  POST  /api/admin/players                     — add by SteamID64 or profile URL
  PATCH /api/admin/players/:steam_id           — set alias, toggle friend / admin
  GET   /api/admin/config                      — current match-fetch interval
  PATCH /api/admin/config                      — change match-fetch interval

All routes require the admin role.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
import sqlalchemy as sa
from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import player_is_admin, require_admin
from app.auth.session import delete_sessions_for_player
from app.auth.steam_api import resolve_steam_id
from app.db import get_session
from app.ingest.wake import signal_wake
from app.models.credentials import PlayerCredentials
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.match_status import (
    AnalysisStatus,
    DownloadStatus,
    REQUEUEABLE_DOWNLOAD_STATES,
)
from app.models.player import Player
from app.models.poll_log import PollLog
from app.schemas.admin import (
    AddPlayerRequest,
    AdminMatchFriend,
    AdminMatchPage,
    AdminMatchRead,
    AdminPlayerPage,
    AdminPlayerRead,
    AdminStatus,
    ConfigPatchRequest,
    ConfigRead,
    FriendPollSummary,
    PatchPlayerRequest,
    SetBalanceRequest,
    SetBalanceResponse,
)
from app.services import inhouse_service
from app.services.balance_service import set_balance
from app.services.config import get_match_fetch_interval, set_match_fetch_interval
from app.services.economy_service import settle_inhouse_awards
from app.services.players import ensure_player

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/players", response_model=AdminPlayerPage)
async def list_players(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
    q: str | None = None,
    is_friend: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AdminPlayerPage:
    """Paginated list of every player ever seen, with an optional substring search.

    ``q`` matches case-insensitively against display_name, alias, or steam_id.
    ``is_friend`` filters to friends-only or guests-only when set.
    """
    last_match_subq = (
        select(func.max(Match.played_at))
        .join(MatchPlayer, MatchPlayer.match_id == Match.steam_match_id)
        .where(MatchPlayer.steam_id == Player.steam_id)
        .correlate(Player)
        .scalar_subquery()
    )

    base = select(
        Player,
        PlayerCredentials.is_active,
        PlayerCredentials.onboarded_at,
        last_match_subq.label("last_match_played_at"),
    ).outerjoin(PlayerCredentials, PlayerCredentials.steam_id == Player.steam_id)
    if q:
        pattern = f"%{q.strip()}%"
        base = base.where(
            (Player.display_name.ilike(pattern))
            | (Player.alias.ilike(pattern))
            | (func.cast(Player.steam_id, sa.String).ilike(pattern))
        )
    if is_friend is not None:
        base = base.where(Player.is_friend.is_(is_friend))

    # Count uses the SAME filter set; clone before pagination + ordering.
    total = await db.scalar(select(func.count()).select_from(base.subquery()))

    page_stmt = (
        base.order_by(desc(Player.is_friend), desc(Player.last_seen_at)).limit(limit).offset(offset)
    )
    rows = (await db.execute(page_stmt)).all()

    return AdminPlayerPage(
        total=int(total or 0),
        limit=limit,
        offset=offset,
        items=[
            AdminPlayerRead(
                steam_id=str(player.steam_id),
                display_name=player.display_name,
                avatar_url=player.avatar_url,
                alias=player.alias,
                is_friend=player.is_friend,
                is_admin=player_is_admin(player),
                is_active=bool(is_active),
                onboarded_at=onboarded_at,
                last_seen_at=player.last_seen_at,
                last_match_played_at=last_match,
            )
            for player, is_active, onboarded_at, last_match in rows
        ],
    )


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
        is_admin=player_is_admin(player),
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
    """Edit alias and/or toggle is_friend / is_admin.

    The admin and friend flags are kept consistent (admin ⊆ friend):
    granting admin implies friend; dropping friend also drops admin. A
    last-admin guard refuses to remove the final remaining admin so the
    deployment can't be left without one through the UI.
    """
    player = await db.get(Player, steam_id)
    if player is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="player not found")

    if payload.alias is not None:
        player.alias = payload.alias.strip() or None

    was_friend = player.is_friend
    new_is_friend = player.is_friend if payload.is_friend is None else payload.is_friend
    new_is_admin = player.is_admin if payload.is_admin is None else payload.is_admin
    # Keep admin ⊆ friend. Explicitly un-friending strips admin (removing
    # access wins); otherwise granting or keeping admin implies friend.
    if payload.is_friend is False:
        new_is_admin = False
    elif new_is_admin:
        new_is_friend = True

    # Last-admin guard: refuse to demote the only remaining admin.
    if player.is_admin and not new_is_admin:
        other_admins = await db.scalar(
            select(func.count())
            .select_from(Player)
            .where(Player.is_admin.is_(True), Player.steam_id != steam_id)
        )
        if not other_admins:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="cannot remove the last admin",
            )

    player.is_friend = new_is_friend
    player.is_admin = new_is_admin
    # If we're un-marking the friend flag, kill all their active sessions so
    # access is removed immediately rather than at next request.
    if was_friend and not new_is_friend:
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
        is_admin=player_is_admin(player),
        is_active=bool(creds and creds.is_active),
        onboarded_at=creds.onboarded_at if creds else None,
        last_seen_at=player.last_seen_at,
    )


@router.post("/players/{steam_id}/balance", response_model=SetBalanceResponse)
async def set_player_balance(
    steam_id: int,
    payload: SetBalanceRequest,
    admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> SetBalanceResponse:
    """Admin override of a player's virtual-currency balance.

    Records the difference as an ``admin`` ledger entry (audit trail intact).
    """
    target = await db.get(Player, steam_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="player not found")
    new_balance = await set_balance(
        db, steam_id=steam_id, target=payload.balance, actor_steam_id=admin.steam_id
    )
    return SetBalanceResponse(steam_id=str(steam_id), balance=new_balance)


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


@router.get("/matches", response_model=AdminMatchPage)
async def list_matches(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
    download_status: DownloadStatus | None = None,
    analysis_status: AnalysisStatus | None = None,
    match_type: str | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AdminMatchPage:
    """Paginated match list for the admin dashboard.

    ``q`` substring-matches against the steam_match_id (cast to text).
    FastAPI validates the status query params against the enum membership,
    rejecting unknown values at the router layer. ``match_type`` filters
    by exact string match against ``matches.match_type`` (``all`` or
    omitted = no filter).
    """
    base = select(Match)
    if download_status:
        base = base.where(Match.download_status == download_status.value)
    if analysis_status:
        base = base.where(Match.analysis_status == analysis_status.value)
    if match_type and match_type != "all":
        base = base.where(Match.match_type == match_type)
    if q:
        pattern = f"%{q.strip()}%"
        base = base.where(func.cast(Match.steam_match_id, sa.String).ilike(pattern))

    total = await db.scalar(select(func.count()).select_from(base.subquery()))

    page_stmt = base.order_by(Match.played_at.desc()).limit(limit).offset(offset)
    rows = (await db.execute(page_stmt)).scalars().all()

    # Registered friends in each match — answers "which of our users does this
    # match belong to?" in the admin table. Cheap: one extra query per page,
    # bounded by `limit` matches.
    friends_by_match: dict[int, list[AdminMatchFriend]] = {}
    if rows:
        match_ids = [m.steam_match_id for m in rows]
        friends_stmt = (
            select(
                MatchPlayer.match_id,
                Player.steam_id,
                Player.display_name,
                Player.alias,
                Player.avatar_url,
            )
            .join(Player, Player.steam_id == MatchPlayer.steam_id)
            .where(MatchPlayer.match_id.in_(match_ids))
            .where(Player.is_friend.is_(True))
            .order_by(Player.display_name.nulls_last(), Player.steam_id)
        )
        for r in (await db.execute(friends_stmt)).all():
            friends_by_match.setdefault(r.match_id, []).append(
                AdminMatchFriend(
                    steam_id=str(r.steam_id),
                    display_name=r.display_name,
                    alias=r.alias,
                    avatar_url=r.avatar_url,
                )
            )

    return AdminMatchPage(
        total=int(total or 0),
        limit=limit,
        offset=offset,
        items=[
            AdminMatchRead(
                match_id=str(m.steam_match_id),
                share_code=m.share_code,
                match_type=m.match_type,
                map=m.map,
                played_at=m.played_at,
                duration_seconds=m.duration_seconds,
                final_score_t=m.final_score_t,
                final_score_ct=m.final_score_ct,
                download_status=m.download_status,
                analysis_status=m.analysis_status,
                error_message=m.error_message,
                friends=friends_by_match.get(m.steam_match_id, []),
            )
            for m in rows
        ],
    )


@router.post("/matches/{match_id}/parse", status_code=status.HTTP_202_ACCEPTED)
async def trigger_parse(
    match_id: int,
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Trigger parse for one match (downloading first if needed).

    - ``download_status='complete'`` → flip ``analysis_status='pending'``;
      parser-worker picks it up.
    - ``download_status in {'skipped', 'cancelled', 'failed'}`` → flip
      ``download_status='queued'``. parser-worker re-resolves the demo URL
      via gc-bridge, downloads, then parses. ``'skipped'`` covers the
      onboarding-discovered backfill case; ``'cancelled'`` is rejected-
      by-Premier-filter; ``'failed'`` is a real error retry.
    - any other state is a no-op with 400.
    """
    match = await db.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="match not found")

    if match.download_status == DownloadStatus.COMPLETE:
        match.analysis_status = AnalysisStatus.PENDING
        match.error_message = None
        await db.commit()
        return {"status": "queued_for_parse", "match_id": str(match_id)}

    if match.download_status in REQUEUEABLE_DOWNLOAD_STATES:
        if not match.share_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="cannot download: match row has no share_code",
            )
        match.download_status = DownloadStatus.QUEUED
        match.download_started_at = None
        match.analysis_status = AnalysisStatus.PENDING
        match.error_message = None
        await db.commit()
        return {"status": "queued_for_download_then_parse", "match_id": str(match_id)}

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"cannot trigger parse: download_status={match.download_status!r}, "
            f"analysis_status={match.analysis_status!r}"
        ),
    )


@router.post("/matches/{match_id}/settle-awards")
async def settle_awards(
    match_id: int,
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Force-settle a match's crown/clown awards now, skipping the wait window.

    Freezes the currently-resolved awards into ``inhouse_award_settlement``
    and credits the crown/clown payouts. Idempotent: ``settled=false`` means
    it was already settled. Normally settlement happens automatically once the
    window elapses (inhouse-worker sweep); this is the manual override.
    """
    match = await db.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="match not found")
    if match.match_type != "inhouse":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="not an inhouse match")
    settled = await settle_inhouse_awards(db, match_id=match_id, force=True)
    return {"settled": settled, "match_id": str(match_id)}


@router.delete("/matches/{match_id}")
async def delete_match(
    match_id: int,
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Cascade-delete a match and every related event/stat row.

    For inhouse matches: the rating impact is reverted on
    ``player_inhouse_rating`` and the linked ``inhouse_lobbies`` row is
    deleted alongside the match, but only when this is the latest rating
    event for every affected player. If any player has a newer inhouse
    match in their history, deletion is refused (409) — reverting would
    replace post-this-match rating values with stale pre-this-match ones.
    Premier matches have no rating impact and delete unconditionally.

    Match + lobby teardown is shared with the lobby-delete path
    (``inhouse_service.teardown_inhouse_match``) so either end tears the
    inhouse unit down identically. Cascade handles
    ``inhouse_rating_history`` (ON DELETE CASCADE) and every per-match
    event/stat table. Does NOT delete the demo objects from S3 — those
    live independently and can be GC'd separately if needed.
    """
    match = await db.get(Match, match_id)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="match not found")
    reverted_players = 0
    if match.match_type == "inhouse":
        try:
            reverted_players = await inhouse_service.teardown_inhouse_match(
                db, match_id=match_id, match=match
            )
        except inhouse_service.LobbyHasLaterRatingError as e:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    else:
        await db.delete(match)
    await db.commit()
    return {
        "status": "deleted",
        "match_id": str(match_id),
        "reverted_player_ratings": reverted_players,
    }


@router.post("/ingest/run", status_code=status.HTTP_202_ACCEPTED)
async def trigger_ingest_now(
    _admin: Player = Depends(require_admin),
) -> dict[str, object]:
    """Wake the ingest-worker immediately, bypassing its sleep timer.

    Sends a Postgres NOTIFY on ``clownify_ingest_wake``. The worker holds a
    persistent LISTEN connection and sets an asyncio event the poll loop
    races against its interval timer.
    """
    await signal_wake()
    return {"status": "woken"}


@router.post("/reparse-skipped", status_code=status.HTTP_202_ACCEPTED)
async def reparse_skipped_matches(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Bulk-promote every ``download='skipped'`` row to ``queued``.

    Covers the onboarding-backfill case: when a friend is first added we
    record matches as ``skipped`` without downloading demos. This flips
    all such rows (that still have a ``share_code``) to ``queued`` so
    parser-worker re-resolves the demo URL, downloads, then parses.

    Mirrors the per-row promotion at ``POST /matches/{id}/parse`` but
    in one transaction.
    """
    result = await db.execute(
        update(Match)
        .where(
            Match.download_status == DownloadStatus.SKIPPED,
            Match.share_code.is_not(None),
        )
        .values(
            download_status=DownloadStatus.QUEUED,
            download_started_at=None,
            analysis_status=AnalysisStatus.PENDING,
            error_message=None,
        )
    )
    await db.commit()
    return {"status": "queued", "matches_queued": int(result.rowcount or 0)}
