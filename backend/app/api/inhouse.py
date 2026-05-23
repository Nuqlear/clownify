"""Inhouse league HTTP surface.

Bundles every inhouse-related endpoint into one router file for
discoverability (mirrors how ``admin.py`` co-locates admin routes).

Endpoint families:

* ``/api/admin/inhouse/seasons`` — start / close / list seasons (admin).
* ``/api/admin/inhouse/lobbies`` — preview, create, cancel (admin).
* ``/api/inhouse/lobbies``       — public read views (server_password
                                   gated to admin || selected player).
* ``/api/inhouse/seasons``       — public read-only list.
* ``/api/inhouse/maps``          — current map pool.
* ``/api/inhouse/status``        — runnable flag + active season + pod
                                   state + in-flight lobby id.
* ``/api/inhouse/lobbies/{id}/matchzy-config`` — matchzy config fetch
                                   (HMAC-token-protected).
* ``/api/inhouse/webhooks/match-event``, ``/demo`` — matchzy webhooks
                                   (HMAC-signed-body-protected).
* ``/api/players/{steam_id}/rating-history`` — per-player rating
                                   history line chart data.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import (
    get_current_steam_id,
    require_admin,
)
from app.db import get_session
from app.inhouse import config_token, webhook_auth
from app.inhouse.matchzy_config import build_matchzy_config
from app.inhouse.server_lifecycle import PodStatus, ServerLifecycle, build_default as build_lifecycle
from app.models.inhouse_lobby import InhouseLobby, InhouseLobbyLaunchStatus, InhouseLobbyStatus
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.player_inhouse_rating import PlayerInhouseRating
from app.schemas.inhouse import (
    CreateLobbyRequest,
    CreateSeasonRequest,
    InhouseStatusResponse,
    LobbyDetail,
    LobbyListItem,
    LobbyListResponse,
    LobbyPlayerRef,
    MapPoolResponse,
    PreviewResponse,
    RatingHistoryItem,
    RatingHistoryResponse,
    SeasonListResponse,
    SeasonResponse,
)
from app.services import inhouse_season_service, inhouse_service
from app.services._sqlx import losses_sum_expr, wins_sum_expr
from app.settings import get_settings

log = logging.getLogger(__name__)

router = APIRouter(tags=["inhouse"])


# ---------- helpers ----------


def _season_to_resp(s: InhouseSeason) -> SeasonResponse:
    return SeasonResponse(
        id=s.id,
        started_at=s.started_at,
        ended_at=s.ended_at,
        created_by_steam_id=str(s.created_by_steam_id),
        is_active=s.ended_at is None,
    )


async def _players_by_id(db: AsyncSession, ids: list[int]) -> dict[int, Player]:
    if not ids:
        return {}
    rows = (await db.execute(select(Player).where(Player.steam_id.in_(ids)))).scalars().all()
    return {p.steam_id: p for p in rows}


async def _ratings_by_id(
    db: AsyncSession, season_id: int, ids: list[int]
) -> dict[int, int]:
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(PlayerInhouseRating).where(
                PlayerInhouseRating.season_id == season_id,
                PlayerInhouseRating.player_steam_id.in_(ids),
            )
        )
    ).scalars().all()
    return {r.player_steam_id: r.rating for r in rows}


async def _premier_ranks_by_id(
    db: AsyncSession, ids: list[int]
) -> dict[int, int]:
    """Latest known Premier CS Rating per player across all Premier matches.

    Mirrors ``leaderboard._premier_ranks_current``: one ``DISTINCT ON`` does
    the per-player tail in a single round-trip.
    """
    if not ids:
        return {}
    stmt = (
        select(MatchPlayer.steam_id, MatchPlayer.premier_rank_after)
        .select_from(MatchPlayer)
        .join(Match, Match.steam_match_id == MatchPlayer.match_id)
        .where(MatchPlayer.steam_id.in_(ids))
        .where(MatchPlayer.premier_rank_after.isnot(None))
        .where(Match.match_type == "premier")
        .order_by(MatchPlayer.steam_id, Match.played_at.desc())
        .distinct(MatchPlayer.steam_id)
    )
    out: dict[int, int] = {}
    for row in (await db.execute(stmt)).all():
        out[int(row.steam_id)] = int(row.premier_rank_after)
    return out


async def _inhouse_stats_by_id(
    db: AsyncSession, ids: list[int]
) -> dict[int, tuple[int, float | None]]:
    """Lifetime inhouse matches count + winrate per player.

    Joins ``match_players`` → ``matches`` filtered to ``match_type='inhouse'``
    so we get the canonical "did this player appear in this inhouse match"
    signal (rather than rating-history, which only fires after rating apply).
    Returns ``{steam_id: (count, winrate_pct_or_None)}``. Players with no
    inhouse matches are absent from the dict (caller defaults to (0, None)).
    """
    if not ids:
        return {}
    stmt = (
        select(
            MatchPlayer.steam_id,
            func.count(func.distinct(MatchPlayer.match_id)).label("matches"),
            wins_sum_expr().label("wins"),
            losses_sum_expr().label("losses"),
        )
        .select_from(MatchPlayer)
        .join(Match, Match.steam_match_id == MatchPlayer.match_id)
        .where(MatchPlayer.steam_id.in_(ids))
        .where(Match.match_type == "inhouse")
        .group_by(MatchPlayer.steam_id)
    )
    out: dict[int, tuple[int, float | None]] = {}
    for row in (await db.execute(stmt)).all():
        matches = int(row.matches)
        wins = int(row.wins or 0)
        losses = int(row.losses or 0)
        decided = wins + losses
        winrate = (wins * 100.0 / decided) if decided > 0 else None
        out[int(row.steam_id)] = (matches, winrate)
    return out


def _to_player_refs(
    ids: list[int],
    players: dict[int, Player],
    ratings: dict[int, int],
    default_rating: int,
    premier_ranks: dict[int, int],
    inhouse_stats: dict[int, tuple[int, float | None]],
) -> list[LobbyPlayerRef]:
    out: list[LobbyPlayerRef] = []
    for sid in ids:
        p = players.get(sid)
        count, winrate = inhouse_stats.get(sid, (0, None))
        out.append(
            LobbyPlayerRef(
                steam_id=str(sid),
                display_name=p.display_name if p else None,
                alias=p.alias if p else None,
                avatar_url=p.avatar_url if p else None,
                rating=ratings.get(sid, default_rating),
                premier_rating=premier_ranks.get(sid),
                inhouse_matches_count=count,
                inhouse_winrate=winrate,
            )
        )
    return out


def _get_lifecycle_or_503() -> ServerLifecycle:
    """Build the lifecycle client. 503 if k8s in-cluster config not loadable."""
    try:
        return build_lifecycle()
    except Exception as e:  # pragma: no cover — in tests we inject directly
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"inhouse lifecycle not available: {e}",
        ) from e


async def _in_flight_lobby(db: AsyncSession) -> InhouseLobby | None:
    stmt = (
        select(InhouseLobby)
        .where(
            InhouseLobby.status.in_(
                [InhouseLobbyStatus.PENDING.value, InhouseLobbyStatus.LIVE.value]
            )
        )
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


# ===========================================================================
# Admin: seasons
# ===========================================================================


@router.get("/api/admin/inhouse/seasons", response_model=SeasonListResponse)
async def admin_list_seasons(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> SeasonListResponse:
    items = await inhouse_season_service.list_seasons(db)
    return SeasonListResponse(items=[_season_to_resp(s) for s in items])


@router.post(
    "/api/admin/inhouse/seasons",
    response_model=SeasonResponse,
    status_code=status.HTTP_201_CREATED,
)
async def admin_start_season(
    _payload: CreateSeasonRequest,
    admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> SeasonResponse:
    try:
        row = await inhouse_season_service.start_season(
            db, created_by_steam_id=admin.steam_id
        )
    except inhouse_season_service.SeasonStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    return _season_to_resp(row)


@router.post(
    "/api/admin/inhouse/seasons/active/close",
    response_model=SeasonResponse,
)
async def admin_close_active_season(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> SeasonResponse:
    try:
        row = await inhouse_season_service.close_active_season(db)
    except inhouse_season_service.SeasonStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    return _season_to_resp(row)


# ===========================================================================
# Admin: lobbies
# ===========================================================================


@router.post(
    "/api/admin/inhouse/lobbies/preview",
    response_model=PreviewResponse,
)
async def admin_lobby_preview(
    payload: CreateLobbyRequest,
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> PreviewResponse:
    settings = get_settings()
    try:
        preview = await inhouse_service.preview(
            db,
            player_ids=[int(s) for s in payload.player_steam_ids],
            map_name=payload.map,
            default_rating=settings.inhouse_elo_base_rating,
        )
    except inhouse_service.LobbyError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    return PreviewResponse(
        team_a_player_ids=[str(s) for s in preview.team_a_player_ids],
        team_b_player_ids=[str(s) for s in preview.team_b_player_ids],
        team_a_avg_rating=preview.team_a_avg_rating,
        team_b_avg_rating=preview.team_b_avg_rating,
    )


@router.post(
    "/api/admin/inhouse/lobbies",
    response_model=LobbyDetail,
    status_code=status.HTTP_201_CREATED,
)
async def admin_create_lobby(
    payload: CreateLobbyRequest,
    admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> LobbyDetail:
    """Validate inputs, INSERT the lobby row, return immediately.

    The scale-up + RCON dance runs in the ``inhouse-worker`` Deployment.
    The lobby row is created with ``launch_status='queued'``; the
    LobbyDetail page polls until ``launch_status`` is terminal.
    """
    settings = get_settings()
    if not settings.is_inhouse_runnable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="inhouse not runnable: missing RCON / matchzy / public-host env",
        )

    try:
        lobby = await inhouse_service.create_lobby(
            db,
            player_ids=[int(s) for s in payload.player_steam_ids],
            map_name=payload.map,
            created_by_steam_id=admin.steam_id,
            map_pool=settings.inhouse_map_pool,
            default_rating=settings.inhouse_elo_base_rating,
        )
    except inhouse_service.LobbyLockedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    except inhouse_service.LobbyError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e

    # The lifecycle client is only used for the server_status field in
    # the response. Best-effort — missing in unit-test envs.
    lifecycle: ServerLifecycle | None
    try:
        lifecycle = build_lifecycle()
    except Exception:
        lifecycle = None

    return await _build_lobby_detail(
        db, lobby, viewer_steam_id=admin.steam_id, is_admin=True, lifecycle=lifecycle
    )


@router.post(
    "/api/admin/inhouse/lobbies/{lobby_id}/cancel",
    response_model=LobbyDetail,
)
async def admin_cancel_lobby(
    lobby_id: int,
    admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> LobbyDetail:
    lifecycle = _get_lifecycle_or_503()
    try:
        lobby = await inhouse_service.cancel(db, lobby_id=lobby_id, lifecycle=lifecycle)
    except inhouse_service.LobbyError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    return await _build_lobby_detail(
        db, lobby, viewer_steam_id=admin.steam_id, is_admin=True, lifecycle=lifecycle
    )


# ===========================================================================
# Public: read views
# ===========================================================================


@router.get("/api/inhouse/seasons", response_model=SeasonListResponse)
async def public_list_seasons(
    db: AsyncSession = Depends(get_session),
) -> SeasonListResponse:
    items = await inhouse_season_service.list_seasons(db)
    return SeasonListResponse(items=[_season_to_resp(s) for s in items])


@router.get("/api/inhouse/maps", response_model=MapPoolResponse)
async def public_map_pool() -> MapPoolResponse:
    return MapPoolResponse(items=list(get_settings().inhouse_map_pool))


@router.get("/api/inhouse/lobbies", response_model=LobbyListResponse)
async def public_list_lobbies(
    db: AsyncSession = Depends(get_session),
    season_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> LobbyListResponse:
    stmt = select(InhouseLobby).order_by(desc(InhouseLobby.created_at)).limit(limit)
    if season_id is not None:
        stmt = stmt.where(InhouseLobby.season_id == season_id)
    rows = (await db.execute(stmt)).scalars().all()
    return LobbyListResponse(
        items=[
            LobbyListItem(
                id=r.id,
                season_id=r.season_id,
                status=r.status,
                map=r.map,
                created_at=r.created_at,
                ended_at=r.ended_at,
                match_id=str(r.match_id) if r.match_id is not None else None,
            )
            for r in rows
        ]
    )


@router.get("/api/inhouse/lobbies/{lobby_id}", response_model=LobbyDetail)
async def public_get_lobby(
    lobby_id: int,
    db: AsyncSession = Depends(get_session),
    viewer_steam_id: int | None = Depends(get_current_steam_id),
) -> LobbyDetail:
    lobby = await db.get(InhouseLobby, lobby_id)
    if lobby is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lobby not found")
    settings = get_settings()
    is_admin = (
        viewer_steam_id is not None and str(viewer_steam_id) == str(settings.admin_steamid)
    )
    lifecycle: ServerLifecycle | None
    try:
        lifecycle = build_lifecycle()
    except Exception:
        lifecycle = None
    return await _build_lobby_detail(
        db,
        lobby,
        viewer_steam_id=viewer_steam_id,
        is_admin=is_admin,
        lifecycle=lifecycle,
    )


@router.get("/api/inhouse/status", response_model=InhouseStatusResponse)
async def inhouse_status(
    db: AsyncSession = Depends(get_session),
) -> InhouseStatusResponse:
    settings = get_settings()
    active = await inhouse_season_service.get_active_season(db)
    in_flight = await _in_flight_lobby(db)
    server_status: PodStatus
    try:
        server_status = build_lifecycle().status()
    except Exception:
        server_status = "absent"
    return InhouseStatusResponse(
        is_inhouse_runnable=settings.is_inhouse_runnable,
        active_season=_season_to_resp(active) if active is not None else None,
        in_flight_lobby_id=in_flight.id if in_flight is not None else None,
        cs2_server_status=server_status,
    )


# ===========================================================================
# matchzy: config-fetch
# ===========================================================================


@router.get("/api/inhouse/lobbies/{lobby_id}/matchzy-config")
async def matchzy_config_fetch(
    lobby_id: int,
    token: str = Query(...),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    settings = get_settings()
    try:
        config_token.verify(lobby_id, token, secret=settings.matchzy_config_auth_secret)
    except config_token.ConfigTokenError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e)) from e

    lobby = await db.get(InhouseLobby, lobby_id)
    if lobby is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lobby not found")

    all_ids = list(lobby.team_a_player_ids) + list(lobby.team_b_player_ids)
    players = await _players_by_id(db, all_ids)
    names = {
        sid: (p.display_name or str(sid)) for sid, p in players.items()
    }
    api_host = f"api.{settings.cs2_namespace}.svc.cluster.local"
    event_url = f"http://{api_host}:8000/api/inhouse/webhooks/match-event"
    demo_url = f"http://{api_host}:8000/api/inhouse/webhooks/demo"

    cfg = build_matchzy_config(
        matchzy_matchid=lobby.matchzy_matchid,
        map_name=lobby.map,
        team_a_player_ids=list(lobby.team_a_player_ids),
        team_b_player_ids=list(lobby.team_b_player_ids),
        player_display_names=names,
        event_webhook_url=event_url,
        demo_webhook_url=demo_url,
    )
    return JSONResponse(content=cfg)


# ===========================================================================
# matchzy: event + demo webhooks
# ===========================================================================


def _verify_matchzy_hmac(request: Request, body: bytes) -> None:
    settings = get_settings()
    try:
        webhook_auth.verify(
            body=body,
            signature_header=request.headers.get(webhook_auth.SIGNATURE_HEADER),
            timestamp_header=request.headers.get(webhook_auth.TIMESTAMP_HEADER),
            secret=settings.matchzy_webhook_secret,
        )
    except webhook_auth.WebhookAuthError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e)) from e


@router.post("/api/inhouse/webhooks/match-event")
async def matchzy_event_webhook(
    request: Request,
    db: AsyncSession = Depends(get_session),
) -> PlainTextResponse:
    body = await request.body()
    _verify_matchzy_hmac(request, body)

    try:
        payload = json.loads(body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="invalid json",
        ) from e

    event = payload.get("event")
    matchid = payload.get("matchid")
    if not isinstance(event, str) or not isinstance(matchid, str):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="payload missing event/matchid",
        )

    lifecycle = _get_lifecycle_or_503()
    if event == "series_start":
        await inhouse_service.on_series_start(db, matchzy_matchid=matchid)
    elif event == "series_end":
        await inhouse_service.on_series_end(
            db, matchzy_matchid=matchid, lifecycle=lifecycle
        )
    else:
        log.debug("matchzy event %s ignored (matchid=%s)", event, matchid)
    return PlainTextResponse("ok")


@router.post("/api/inhouse/webhooks/demo")
async def matchzy_demo_webhook(
    request: Request,
    file: UploadFile,
    db: AsyncSession = Depends(get_session),
) -> PlainTextResponse:
    """matchzy POSTs a multipart body with the finished demo + matchid.

    matchid is delivered as a form field by the upstream plugin. The
    HMAC covers the raw multipart body so the signature includes both
    the matchid and the file bytes. We delegate to ``inhouse_service``
    for the DB write; the S3 write lives here because the route owns
    the upload stream.
    """
    body = await request.body()
    _verify_matchzy_hmac(request, body)

    # Re-read the form to recover the matchid (FastAPI consumes the
    # stream once for the multipart parse; the cached body bytes above
    # don't help — we need the parsed form).
    form = await request.form()
    matchid_raw = form.get("matchid")
    matchid = matchid_raw if isinstance(matchid_raw, str) else None
    if not matchid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="missing matchid form field",
        )
    demo_bytes = await file.read()

    settings = get_settings()
    s3_key = f"demos/inhouse-{matchid}.dem.bz2"
    from app.storage import s3_client

    async with s3_client() as s3:
        await s3.put_object(Bucket=settings.s3_bucket, Key=s3_key, Body=demo_bytes)  # type: ignore[attr-defined]

    # Build a factory that the service uses to insert the matches row.
    # The matches.steam_match_id is uint64; matchzy ids aren't ints, so
    # we synthesise one by hashing the matchid (stable, idempotent
    # across duplicate webhook deliveries).
    synth_match_id = int.from_bytes(matchid.encode("utf-8"), "big", signed=False) & ((1 << 63) - 1)

    def make_match() -> Match:
        return Match(
            steam_match_id=synth_match_id,
            share_code=None,
            match_type="inhouse",
            map="",  # populated by parser-worker; matchzy doesn't pre-share the map header
            played_at=datetime.utcnow(),
            download_status="complete",
            analysis_status="pending",
            download_attempts=0,
            downloaded_at=datetime.utcnow(),
        )

    lifecycle = _get_lifecycle_or_503()
    await inhouse_service.on_demo_upload(
        db,
        matchzy_matchid=matchid,
        matches_row_factory=make_match,
        lifecycle=lifecycle,
    )
    return PlainTextResponse("ok")


# ===========================================================================
# Rating history
# ===========================================================================


@router.get(
    "/api/players/{steam_id}/rating-history",
    response_model=RatingHistoryResponse,
)
async def player_rating_history(
    steam_id: int,
    db: AsyncSession = Depends(get_session),
    season_id: int | None = Query(default=None),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
) -> RatingHistoryResponse:
    if season_id is None:
        active = await inhouse_season_service.get_active_season(db)
        if active is None:
            return RatingHistoryResponse(items=[])
        season_id = active.id

    stmt = (
        select(InhouseRatingHistory, Match.played_at)
        .outerjoin(Match, Match.steam_match_id == InhouseRatingHistory.match_id)
        .where(
            InhouseRatingHistory.player_steam_id == steam_id,
            InhouseRatingHistory.season_id == season_id,
        )
        .order_by(InhouseRatingHistory.created_at)
    )
    if since is not None:
        stmt = stmt.where(InhouseRatingHistory.created_at >= since)
    if until is not None:
        stmt = stmt.where(InhouseRatingHistory.created_at < until)

    items: list[RatingHistoryItem] = []
    for h, played_at in (await db.execute(stmt)).all():
        items.append(
            RatingHistoryItem(
                match_id=str(h.match_id),
                season_id=h.season_id,
                played_at=played_at,
                rating_before=h.rating_before,
                rating_after=h.rating_after,
                delta=h.delta,
            )
        )
    return RatingHistoryResponse(items=items)


# ===========================================================================
# Internal: build lobby detail with gating
# ===========================================================================


async def _build_lobby_detail(
    db: AsyncSession,
    lobby: InhouseLobby,
    *,
    viewer_steam_id: int | None,
    is_admin: bool,
    lifecycle: ServerLifecycle | None,
) -> LobbyDetail:
    settings = get_settings()
    all_ids = list(lobby.team_a_player_ids) + list(lobby.team_b_player_ids)
    players = await _players_by_id(db, all_ids)
    ratings = await _ratings_by_id(db, lobby.season_id, all_ids)
    premier_ranks = await _premier_ranks_by_id(db, all_ids)
    inhouse_stats = await _inhouse_stats_by_id(db, all_ids)

    is_selected = viewer_steam_id is not None and viewer_steam_id in all_ids
    can_see_connect = is_admin or is_selected

    connect: str | None = None
    server_password: str | None = None
    # Only expose the connect string once the worker has confirmed Pod
    # Ready → RCON up → matchzy `status` answers (launch_status=done) AND
    # the lobby hasn't ended (status not in complete/cancelled, where the
    # server is being torn down). Otherwise the string is unusable and
    # players would copy it and bounce off a non-existent endpoint.
    server_ready = (
        lobby.launch_status == InhouseLobbyLaunchStatus.DONE.value
        and lobby.status in (InhouseLobbyStatus.PENDING.value, InhouseLobbyStatus.LIVE.value)
    )
    if can_see_connect and settings.cs2_public_host and server_ready:
        # Source-engine connect strings: connect HOST:PORT;password PASS
        connect = (
            f"connect {settings.cs2_public_host}:{settings.cs2_game_port}"
            f';password "{lobby.server_password}"'
        )
        server_password = lobby.server_password

    server_status: str = "absent"
    if lifecycle is not None:
        try:
            server_status = lifecycle.status()
        except Exception:
            server_status = "absent"

    return LobbyDetail(
        id=lobby.id,
        season_id=lobby.season_id,
        status=lobby.status,
        map=lobby.map,
        team_a=_to_player_refs(
            list(lobby.team_a_player_ids),
            players,
            ratings,
            settings.inhouse_elo_base_rating,
            premier_ranks,
            inhouse_stats,
        ),
        team_b=_to_player_refs(
            list(lobby.team_b_player_ids),
            players,
            ratings,
            settings.inhouse_elo_base_rating,
            premier_ranks,
            inhouse_stats,
        ),
        created_by_steam_id=str(lobby.created_by_steam_id),
        created_at=lobby.created_at,
        started_at=lobby.started_at,
        ended_at=lobby.ended_at,
        matchzy_matchid=lobby.matchzy_matchid,
        match_id=str(lobby.match_id) if lobby.match_id is not None else None,
        connect=connect,
        server_password=server_password,
        server_status=server_status,
        launch_status=lobby.launch_status,
        launch_attempts=lobby.launch_attempts,
        launch_error=lobby.launch_error,
    )


__all__ = ["router"]
