"""Inhouse league HTTP surface.

Bundles every inhouse-related endpoint into one router file for
discoverability (mirrors how ``admin.py`` co-locates admin routes).

Endpoint families:

* ``/api/admin/inhouse/seasons`` — start / close / list seasons (admin).
* ``/api/admin/inhouse/lobbies`` — preview, create, cancel (admin).
* ``/api/inhouse/lobbies``       — public read views (connect string
                                   gated to admin || selected player).
* ``/api/inhouse/seasons``       — public read-only list.
* ``/api/inhouse/maps``          — current map pool.
* ``/api/inhouse/status``        — runnable flag + active season + pod
                                   state + in-flight lobby id.
* ``/api/inhouse/lobbies/{id}/matchzy-config`` — matchzy config fetch
                                   (HMAC-token-protected).
* ``/api/inhouse/webhooks/match-event``, ``/demo`` — matchzy webhooks
                                   (static-token via X-Matchzy-Auth).
* ``/api/players/{steam_id}/rating-history`` — per-player rating
                                   history line chart data.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import (
    get_current_steam_id,
    player_is_admin,
    require_admin,
)
from app.db import get_session
from app.inhouse import config_token, veto, webhook_auth
from app.inhouse.matchzy_config import build_matchzy_config
from app.inhouse.server_lifecycle import (
    PodStatus,
    ServerLifecycle,
    build_default as build_lifecycle,
)
from app.models.inhouse_lobby import (
    InhouseLobby,
    InhouseLobbyLaunchStatus,
    InhouseLobbySelectionMode,
    InhouseLobbySelectionStatus,
    InhouseLobbyStatus,
)
from app.models.inhouse_lobby_map_vote import InhouseLobbyMapVote
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
from app.models.player import Player
from app.schemas.inhouse import (
    BannedMapRef,
    CastVoteRequest,
    ConnectOption,
    CreateLobbyRequest,
    CreateSeasonRequest,
    ForceMapRequest,
    InhouseStatusResponse,
    LastRosterResponse,
    LobbyDetail,
    LobbyListItem,
    LobbyListResponse,
    LobbyPlayerRef,
    MapPoolResponse,
    MapVoteTally,
    PreviewResponse,
    RatingHistoryItem,
    RatingHistoryResponse,
    SeasonListResponse,
    SeasonResponse,
    SelectionState,
)
from app.services import inhouse_season_service, inhouse_service
from app.services.skins_service import loadout_for_players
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


# Pre-match player-stat lookups (ratings_by_id, premier_ranks_by_id,
# inhouse_player_stats_by_id) live in app.services.inhouse_service so the
# feed builder can use them too. Call sites below reference the public names.


def _to_player_refs(
    ids: list[int],
    players: dict[int, Player],
    ratings: dict[int, int],
    default_rating: int,
    premier_ranks: dict[int, int],
    inhouse_stats: dict[int, tuple[int, float | None]],
    rating_deltas: dict[int, int] | None = None,
) -> list[LobbyPlayerRef]:
    out: list[LobbyPlayerRef] = []
    deltas = rating_deltas or {}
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
                rating_delta=deltas.get(sid),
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


def _best_effort_lifecycle() -> ServerLifecycle | None:
    """Lifecycle client for the ``server_status`` field only; None if unavailable."""
    try:
        return build_lifecycle()
    except Exception:
        return None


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
        row = await inhouse_season_service.start_season(db, created_by_steam_id=admin.steam_id)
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
            algorithm=payload.balance_algorithm,
            weight_elo=settings.inhouse_balance_weight_elo,
            weight_hltv=settings.inhouse_balance_weight_hltv,
        )
    except inhouse_service.LobbyError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    return PreviewResponse(
        team_a_player_ids=[str(s) for s in preview.team_a_player_ids],
        team_b_player_ids=[str(s) for s in preview.team_b_player_ids],
        team_a_avg_rating=preview.team_a_avg_rating,
        team_b_avg_rating=preview.team_b_avg_rating,
    )


@router.get(
    "/api/admin/inhouse/lobbies/last-roster",
    response_model=LastRosterResponse,
)
async def admin_last_lobby_roster(
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> LastRosterResponse:
    """Roster of the most recent lobby, to prefill the create form.

    Admin-gated to match the create form's access. Returns ``[]`` when no
    lobby exists yet.
    """
    ids = await inhouse_service.get_last_lobby_roster(db)
    return LastRosterResponse(player_steam_ids=[str(s) for s in ids])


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
            selection_mode=payload.selection_mode,
            created_by_steam_id=admin.steam_id,
            map_pool=settings.inhouse_map_pool,
            default_rating=settings.inhouse_elo_base_rating,
            algorithm=payload.balance_algorithm,
            weight_elo=settings.inhouse_balance_weight_elo,
            weight_hltv=settings.inhouse_balance_weight_hltv,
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


@router.post(
    "/api/admin/inhouse/lobbies/{lobby_id}/selection/resolve",
    response_model=LobbyDetail,
)
async def admin_force_resolve_selection(
    lobby_id: int,
    admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> LobbyDetail:
    """Force-end the current veto/vote step, resolving with votes cast so far."""
    settings = get_settings()
    try:
        lobby = await inhouse_service.force_resolve_step(
            db,
            lobby_id=lobby_id,
            map_pool=settings.inhouse_map_pool,
            default_rating=settings.inhouse_elo_base_rating,
        )
    except inhouse_service.SelectionError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    except inhouse_service.LobbyError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    return await _build_lobby_detail(
        db,
        lobby,
        viewer_steam_id=admin.steam_id,
        is_admin=True,
        lifecycle=_best_effort_lifecycle(),
    )


@router.post(
    "/api/admin/inhouse/lobbies/{lobby_id}/selection/force-map",
    response_model=LobbyDetail,
)
async def admin_force_map(
    lobby_id: int,
    payload: ForceMapRequest,
    admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> LobbyDetail:
    """Override the selection and lock in a specific map (cancels the vote)."""
    settings = get_settings()
    try:
        lobby = await inhouse_service.force_map(
            db,
            lobby_id=lobby_id,
            map_name=payload.map,
            map_pool=settings.inhouse_map_pool,
        )
    except inhouse_service.SelectionError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    except inhouse_service.LobbyError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    return await _build_lobby_detail(
        db,
        lobby,
        viewer_steam_id=admin.steam_id,
        is_admin=True,
        lifecycle=_best_effort_lifecycle(),
    )


@router.delete(
    "/api/admin/inhouse/lobbies/{lobby_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def admin_delete_lobby(
    lobby_id: int,
    _admin: Player = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Hard-delete a terminal-status lobby (cancelled or complete).

    Pending/live lobbies must be cancelled first — a 409 is returned so
    the UI can prompt the admin to hit cancel before delete. If the lobby
    produced a parsed match, its rating impact is reverted and the match
    is deleted too; a 409 is returned when a player has a later inhouse
    rating event (delete the newer matches first).
    """
    try:
        await inhouse_service.delete(db, lobby_id=lobby_id)
    except (
        inhouse_service.LobbyNotTerminalError,
        inhouse_service.LobbyHasLaterRatingError,
    ) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    except inhouse_service.LobbyError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
    is_admin = False
    if viewer_steam_id is not None:
        viewer = await db.get(Player, viewer_steam_id)
        is_admin = viewer is not None and player_is_admin(viewer)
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


@router.post("/api/inhouse/lobbies/{lobby_id}/vote", response_model=LobbyDetail)
async def cast_map_vote(
    lobby_id: int,
    payload: CastVoteRequest,
    db: AsyncSession = Depends(get_session),
    viewer_steam_id: int | None = Depends(get_current_steam_id),
) -> LobbyDetail:
    """Cast / change a rostered player's vote in the lobby's veto / vote.

    Eligibility is enforced in the service (vote → all ten, veto → only the
    team whose turn it is); a non-eligible caller gets 403. The whole lobby
    detail (with the updated selection state) is returned so the UI repaints
    immediately without waiting for the next poll.
    """
    if viewer_steam_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not signed in")
    settings = get_settings()
    try:
        lobby = await inhouse_service.cast_vote(
            db,
            lobby_id=lobby_id,
            player_steam_id=viewer_steam_id,
            map_name=payload.map,
            map_pool=settings.inhouse_map_pool,
            default_rating=settings.inhouse_elo_base_rating,
        )
    except inhouse_service.VoteNotEligibleError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e)) from e
    except inhouse_service.SelectionError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e
    except inhouse_service.LobbyError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e

    viewer = await db.get(Player, viewer_steam_id)
    is_admin = viewer is not None and player_is_admin(viewer)
    return await _build_lobby_detail(
        db,
        lobby,
        viewer_steam_id=viewer_steam_id,
        is_admin=is_admin,
        lifecycle=_best_effort_lifecycle(),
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

    # Defence in depth: the launch worker only claims (and only then pushes
    # this URL) once selection_status='complete', so map is set by now. Guard
    # anyway so a leaked token can never render a config with maplist:[null].
    if lobby.selection_status != InhouseLobbySelectionStatus.COMPLETE.value or lobby.map is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="map selection not finalised",
        )

    all_ids = list(lobby.team_a_player_ids) + list(lobby.team_b_player_ids)
    players = await _players_by_id(db, all_ids)
    names = {sid: (p.display_name or str(sid)) for sid, p in players.items()}
    api_base = settings.api_internal_base_url.rstrip("/")
    event_url = f"{api_base}/api/inhouse/webhooks/match-event"
    demo_url = f"{api_base}/api/inhouse/webhooks/demo"

    cfg = build_matchzy_config(
        matchzy_matchid=lobby.matchzy_matchid,
        map_name=lobby.map,
        team_a_player_ids=list(lobby.team_a_player_ids),
        team_b_player_ids=list(lobby.team_b_player_ids),
        player_display_names=names,
        event_webhook_url=event_url,
        demo_webhook_url=demo_url,
        webhook_secret=settings.matchzy_webhook_secret,
        webhook_auth_header=webhook_auth.AUTH_HEADER,
    )
    return JSONResponse(content=cfg)


@router.get("/api/inhouse/lobbies/{lobby_id}/loadout")
async def loadout_fetch(
    lobby_id: int,
    token: str = Query(...),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    """Equipped skins of the lobby's roster, for the in-match clownify-skins
    plugin to apply on spawn.

    Authorized by an HMAC token signed with ``SKINS_LOADOUT_AUTH_SECRET``
    (separate from the matchzy config secret — design D5/D9). Rendered live
    from the DB at fetch time. Players with no equipped skin for a weapon are
    simply omitted, so they keep the default (vanilla) skin.
    """
    settings = get_settings()
    try:
        config_token.verify(lobby_id, token, secret=settings.skins_loadout_auth_secret)
    except config_token.ConfigTokenError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e)) from e

    lobby = await db.get(InhouseLobby, lobby_id)
    if lobby is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lobby not found")

    all_ids = list(lobby.team_a_player_ids) + list(lobby.team_b_player_ids)
    loadouts = await loadout_for_players(db, steam_ids=all_ids)
    players_out = []
    for sid in all_ids:
        items = loadouts.get(sid, [])
        if not items:
            continue  # default-omit: no equipped skins → vanilla
        players_out.append(
            {
                "steamid": str(sid),
                "items": [
                    {
                        "weapon_defindex": cat.weapon_defindex,
                        "paint_kit_id": cat.paint_kit_id,
                        "wear": skin.wear,
                        "seed": skin.seed,
                        "stattrak": skin.stattrak,
                        "legacy_model": cat.legacy_model,
                    }
                    for cat, skin in items
                ],
            }
        )
    return JSONResponse(content={"players": players_out})


# ===========================================================================
# matchzy: event + demo webhooks
# ===========================================================================


def _verify_matchzy_token(request: Request) -> None:
    settings = get_settings()
    try:
        webhook_auth.verify(
            provided_token=request.headers.get(webhook_auth.AUTH_HEADER),
            secret=settings.matchzy_webhook_secret,
        )
    except webhook_auth.WebhookAuthError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e)) from e


@router.post("/api/inhouse/webhooks/match-event")
async def matchzy_event_webhook(
    request: Request,
    db: AsyncSession = Depends(get_session),
) -> PlainTextResponse:
    _verify_matchzy_token(request)
    body = await request.body()

    try:
        payload = json.loads(body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="invalid json",
        ) from e

    event = payload.get("event")
    matchid_raw = payload.get("matchid")
    # matchzy 0.8.15 emits `matchid` as a JSON number when the configured
    # matchid happens to look numeric (it round-trips through a C# long),
    # and as a string otherwise. Normalise to string — the column is
    # VARCHAR(64) and lobby creation stores whatever we configured.
    if isinstance(matchid_raw, (int, str)):
        matchid: str | None = str(matchid_raw)
    else:
        matchid = None
    if not isinstance(event, str) or matchid is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="payload missing event/matchid",
        )

    lifecycle = _get_lifecycle_or_503()
    if event == "series_start":
        await inhouse_service.on_series_start(db, matchzy_matchid=matchid)
    elif event == "series_end":
        await inhouse_service.on_series_end(db, matchzy_matchid=matchid, lifecycle=lifecycle)
    else:
        log.debug("matchzy event %s ignored (matchid=%s)", event, matchid)
    return PlainTextResponse("ok")


@router.post("/api/inhouse/webhooks/demo")
async def matchzy_demo_webhook(
    request: Request,
    db: AsyncSession = Depends(get_session),
) -> PlainTextResponse:
    """matchzy POSTs the .dem as raw ``application/octet-stream`` bytes.

    matchzy 0.8.15's ``UploadFileAsync`` (Utility.cs:1855-1900) builds a
    ``ByteArrayContent`` from the demo file and attaches metadata via
    custom HTTP headers — NOT multipart. The matchid arrives as
    ``MatchZy-MatchId`` (and a duplicate ``Get5-MatchId`` for the get5
    panel ecosystem). Auth is the static ``X-Matchzy-Auth`` header set
    via the ``matchzy_demo_upload_header_key/_value`` cvars.

    The demo body is stored at the same S3 key the parser-worker reads
    (``decompressed_key(synth_match_id)`` = ``{id}.dem``) so the
    existing claim/parse loop picks it up with no extra plumbing.
    """
    _verify_matchzy_token(request)

    matchid = request.headers.get("MatchZy-MatchId") or request.headers.get("Get5-MatchId")
    if not matchid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="missing MatchZy-MatchId header",
        )

    demo_bytes = await request.body()
    if not demo_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="empty demo body",
        )

    # matches.steam_match_id is bigint; matchzy ids may not fit, so
    # we synthesise one by hashing the matchid string (stable across
    # duplicate webhook deliveries).
    synth_match_id = int.from_bytes(matchid.encode("utf-8"), "big", signed=False) & ((1 << 63) - 1)

    settings = get_settings()
    from app.storage import decompressed_key, s3_client

    async with s3_client() as s3:
        await s3.put_object(  # type: ignore[attr-defined]
            Bucket=settings.s3_bucket,
            Key=decompressed_key(synth_match_id),
            Body=demo_bytes,
        )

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


async def _build_selection_state(
    db: AsyncSession,
    lobby: InhouseLobby,
    *,
    viewer_steam_id: int | None,
    map_pool: list[str],
) -> SelectionState | None:
    """Live veto/vote state for the LobbyDetail panel (None for direct)."""
    if lobby.selection_mode == InhouseLobbySelectionMode.DIRECT.value:
        return None

    in_progress = lobby.selection_status == InhouseLobbySelectionStatus.IN_PROGRESS.value
    step, remaining = inhouse_service.selection_step_and_remaining(lobby, map_pool)
    first_ban = lobby.veto_first_ban_team or veto.TEAM_A

    banned = [
        BannedMapRef(map=m, banned_by_team=veto.current_turn_team(first_ban, i))
        for i, m in enumerate(lobby.veto_banned_maps)
    ]

    eligible: set[int] = (
        veto.eligible_voters(
            lobby.selection_mode,
            step=step,
            team_a_ids=list(lobby.team_a_player_ids),
            team_b_ids=list(lobby.team_b_player_ids),
            first_ban_team=lobby.veto_first_ban_team,
        )
        if in_progress
        else set()
    )
    current_team = (
        veto.current_turn_team(first_ban, step)
        if in_progress and lobby.selection_mode == InhouseLobbySelectionMode.VETO.value
        else None
    )

    tallies: list[MapVoteTally] = []
    if in_progress:
        voters_by_map: dict[str, list[str]] = {}
        rows = (
            await db.execute(
                select(InhouseLobbyMapVote.map, InhouseLobbyMapVote.player_steam_id).where(
                    InhouseLobbyMapVote.lobby_id == lobby.id,
                    InhouseLobbyMapVote.step == step,
                )
            )
        ).all()
        for map_name, sid in rows:
            voters_by_map.setdefault(map_name, []).append(str(sid))
        tallies = [
            MapVoteTally(map=m, count=len(v), voter_steam_ids=v)
            for m, v in sorted(voters_by_map.items())
        ]

    viewer_can_vote = bool(
        in_progress and viewer_steam_id is not None and viewer_steam_id in eligible
    )
    return SelectionState(
        mode=lobby.selection_mode,
        status=lobby.selection_status,
        remaining_maps=remaining if in_progress else [],
        banned_maps=banned,
        current_team=current_team,
        current_step=step,
        eligible_steam_ids=[str(s) for s in sorted(eligible)],
        votes=tallies,
        viewer_can_vote=viewer_can_vote,
        chosen_map=lobby.map,
    )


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
    ratings = await inhouse_service.ratings_by_id(db, season_id=lobby.season_id, steam_ids=all_ids)
    premier_ranks = await inhouse_service.premier_ranks_by_id(db, steam_ids=all_ids)
    inhouse_stats = await inhouse_service.inhouse_player_stats_by_id(db, steam_ids=all_ids)

    # Rating deltas + rating-going-in for THIS lobby's match, when
    # present. Empty dicts are fine for pending/live lobbies and for the
    # post-parse window before rating_service has run; the displayed
    # rating then falls back to the player's current season value (which
    # is the right "rating at match time" because the match hasn't moved
    # it yet).
    rating_deltas: dict[int, int] = {}
    ratings_at_match: dict[int, int] = {}
    if lobby.match_id is not None:
        for sid, before, delta in (
            await db.execute(
                select(
                    InhouseRatingHistory.player_steam_id,
                    InhouseRatingHistory.rating_before,
                    InhouseRatingHistory.delta,
                ).where(InhouseRatingHistory.match_id == lobby.match_id)
            )
        ).all():
            rating_deltas[int(sid)] = int(delta)
            ratings_at_match[int(sid)] = int(before)
    # Override the current-rating map with rating-going-in for any player
    # who has a history row. Non-history players (pending/live, or a
    # post-parse pre-rating-write window) keep the current value.
    ratings = {**ratings, **ratings_at_match}

    connect_options: list[ConnectOption] = []
    # Only expose the connect info once the worker has confirmed Pod
    # Ready → RCON up → matchzy `status` answers (launch_status=done) AND
    # the lobby hasn't ended (status not in complete/cancelled, where the
    # server is being torn down). Otherwise the address is unusable and
    # players would copy it and bounce off a non-existent endpoint.
    #
    # NOT auth-gated: matchzy gates access by SteamID roster (see
    # entrypoint.sh matchzy_kick_when_no_match_loaded + the per-lobby
    # roster), so the public address grants nothing on its own — there's
    # no point hiding it from non-selected viewers. One option per
    # configured domain: geo/auto is always offered; ru / global appear
    # only when set. `connect` is the console string; `connect_url` is the
    # steam:// deep link Steam routes to CS2 and auto-connects.
    server_ready = lobby.launch_status == InhouseLobbyLaunchStatus.DONE.value and lobby.status in (
        InhouseLobbyStatus.PENDING.value,
        InhouseLobbyStatus.LIVE.value,
    )
    if server_ready and settings.cs2_public_host:
        # Primary host first (labelled CS2_PUBLIC_HOST_LABEL), then each entry
        # of the comma-separated CS2_PUBLIC_HOSTS_EXTRA. Each entry is
        # `Label=host`; a bare `host` (no `=`) uses the host as its own label.
        # Key == host so the frontend's persisted choice survives across
        # lobbies; dedupe in case an alt repeats the primary.
        default_label = settings.cs2_public_host_label or "auto"
        candidates: list[tuple[str, str]] = [(default_label, settings.cs2_public_host)]
        for entry in settings.cs2_public_hosts_extra.split(","):
            entry = entry.strip()
            if not entry:
                continue
            label, sep, host = entry.partition("=")
            if sep:
                label, host = label.strip(), host.strip()
                label = label or host
            else:
                label = host = entry
            if host:
                candidates.append((label, host))
        seen: set[str] = set()
        for label, host in candidates:
            if host in seen:
                continue
            seen.add(host)
            addr = f"{host}:{settings.cs2_game_port}"
            connect_options.append(
                ConnectOption(
                    key=host,
                    label=label,
                    connect=f"connect {addr}",
                    connect_url=f"steam://connect/{addr}",
                )
            )

    server_status: str = "absent"
    if lifecycle is not None:
        try:
            server_status = lifecycle.status()
        except Exception:
            server_status = "absent"

    selection = await _build_selection_state(
        db, lobby, viewer_steam_id=viewer_steam_id, map_pool=list(settings.inhouse_map_pool)
    )

    return LobbyDetail(
        id=lobby.id,
        season_id=lobby.season_id,
        status=lobby.status,
        map=lobby.map,
        selection=selection,
        team_a=_to_player_refs(
            list(lobby.team_a_player_ids),
            players,
            ratings,
            settings.inhouse_elo_base_rating,
            premier_ranks,
            inhouse_stats,
            rating_deltas,
        ),
        team_b=_to_player_refs(
            list(lobby.team_b_player_ids),
            players,
            ratings,
            settings.inhouse_elo_base_rating,
            premier_ranks,
            inhouse_stats,
            rating_deltas,
        ),
        created_by_steam_id=str(lobby.created_by_steam_id),
        created_at=lobby.created_at,
        started_at=lobby.started_at,
        ended_at=lobby.ended_at,
        matchzy_matchid=lobby.matchzy_matchid,
        match_id=str(lobby.match_id) if lobby.match_id is not None else None,
        connect_options=connect_options,
        server_status=server_status,
        launch_status=lobby.launch_status,
        launch_attempts=lobby.launch_attempts,
        launch_error=lobby.launch_error,
    )


__all__ = ["router"]
