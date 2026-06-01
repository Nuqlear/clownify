"""Inhouse lobby orchestration.

Owns the lifecycle of an ``inhouse_lobbies`` row:

  preview     → balance only, no writes.
  create      → validate + INSERT row in ``status='pending' /
                launch_status='queued'``. Returns immediately. The
                ``inhouse-worker`` drains the launch queue out-of-band
                (see ``app.workers.inhouse_worker``).
  cancel      → admin abandon → unconditionally scale to 0 → row→cancelled.
  webhook events → series_start/series_end/demo_upload (called from the
                   FastAPI webhook routes).

The worker-facing helpers (``claim_pending_launch``, ``heartbeat_launch``,
``mark_launch_done``, ``mark_launch_failed``) live here so the lobby
state machine stays in one file; the worker just stitches them together
with the lifecycle/RCON call.

All ``lifecycle.stop`` calls are idempotent so the AND-of-both
(``series_end_received_at`` + ``demo_uploaded_at``) gate is safe under
duplicate webhook delivery (matchzy retries).
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.inhouse import veto as veto_mod
from app.inhouse.balance import (
    DEFAULT_WEIGHT_ELO,
    DEFAULT_WEIGHT_HLTV,
    balance_teams,
    composite_skill,
)
from app.models.inhouse_lobby import (
    InhouseLobby,
    InhouseLobbyLaunchStatus,
    InhouseLobbySelectionMode,
    InhouseLobbySelectionStatus,
    InhouseLobbyStatus,
)
from app.models.inhouse_lobby_map_vote import InhouseLobbyMapVote
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player_inhouse_rating import PlayerInhouseRating
from app.models.stats import MatchPlayerStats
from app.services import rating_service
from app.services._sqlx import losses_sum_expr, wins_sum_expr
from app.services.inhouse_season_service import get_active_season

log = logging.getLogger(__name__)


class LobbyError(Exception):
    """Caller-facing error (mapped to 4xx in the router)."""


class LobbyLockedError(LobbyError):
    """Another lobby is already in flight (partial unique index conflict)."""


class SelectionError(LobbyError):
    """Map-selection (veto/vote) precondition failed.

    e.g. voting on a ``direct`` lobby, voting after the selection already
    finalised, or voting for a map that's no longer in the pool.
    """


class VoteNotEligibleError(LobbyError):
    """Caller may not vote in the current step (not rostered / wrong team)."""


class LobbyNotTerminalError(LobbyError):
    """Delete attempted on a lobby that is still pending or live."""


class LobbyHasLaterRatingError(LobbyError):
    """Delete blocked: a player in the linked match has a later rating event.

    Reverting this lobby's match would clobber newer rating values; the
    admin must delete the more-recent matches first.
    """


class _LifecycleLike(Protocol):
    def start_and_wait_healthy(self, *, timeout: int) -> None: ...
    def stop(self) -> None: ...


class _RconCmdRunner(Protocol):
    def __call__(self, command: str) -> str: ...


@dataclass
class InhousePreview:
    team_a_player_ids: list[int]
    team_b_player_ids: list[int]
    team_a_avg_rating: float
    team_b_avg_rating: float


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Pre-match player-stat lookups
# ---------------------------------------------------------------------------
#
# These were originally private to ``app/api/inhouse.py`` (the LobbyDetail
# route), but the feed needs the same data for pending/live inhouse cards
# (rosters with pre-match IHR / PR / matches / win%, since post-match stats
# aren't available yet). Public here so both callers share one implementation.


async def ratings_by_id(
    db: AsyncSession, *, season_id: int, steam_ids: list[int]
) -> dict[int, int]:
    """Inhouse rating (IHR) per player for a given season. Missing → caller defaults."""
    if not steam_ids:
        return {}
    rows = (
        (
            await db.execute(
                select(PlayerInhouseRating).where(
                    PlayerInhouseRating.season_id == season_id,
                    PlayerInhouseRating.player_steam_id.in_(steam_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    return {r.player_steam_id: r.rating for r in rows}


async def premier_ranks_by_id(db: AsyncSession, *, steam_ids: list[int]) -> dict[int, int]:
    """Latest known Premier CS Rating per player across all Premier matches.

    One ``DISTINCT ON`` does the per-player tail in a single round-trip.
    """
    if not steam_ids:
        return {}
    stmt = (
        select(MatchPlayer.steam_id, MatchPlayer.premier_rank_after)
        .select_from(MatchPlayer)
        .join(Match, Match.steam_match_id == MatchPlayer.match_id)
        .where(MatchPlayer.steam_id.in_(steam_ids))
        .where(MatchPlayer.premier_rank_after.isnot(None))
        .where(Match.match_type == "premier")
        .order_by(MatchPlayer.steam_id, Match.played_at.desc())
        .distinct(MatchPlayer.steam_id)
    )
    out: dict[int, int] = {}
    for row in (await db.execute(stmt)).all():
        out[int(row.steam_id)] = int(row.premier_rank_after)
    return out


async def inhouse_player_stats_by_id(
    db: AsyncSession, *, steam_ids: list[int]
) -> dict[int, tuple[int, float | None]]:
    """Lifetime inhouse matches count + winrate per player.

    Returns ``{steam_id: (matches_count, winrate_pct_or_None)}``. Players
    with no inhouse history are absent (callers default to ``(0, None)``).
    """
    if not steam_ids:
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
        .where(MatchPlayer.steam_id.in_(steam_ids))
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


async def inhouse_avg_hltv_by_id(db: AsyncSession, *, steam_ids: list[int]) -> dict[int, float]:
    """Average HLTV rating per player across their parsed INHOUSE matches.

    Feeds the composite auto-balancer (``balance_algorithm="composite"``).
    Players with no parsed inhouse stats are absent — the balancer treats a
    missing entry as league-average rather than zero. Premier stats are
    deliberately excluded (design decision: inhouse-only sample).
    """
    if not steam_ids:
        return {}
    stmt = (
        select(
            MatchPlayerStats.steam_id,
            func.avg(MatchPlayerStats.rating_hltv).label("hltv"),
        )
        .select_from(MatchPlayerStats)
        .join(Match, Match.steam_match_id == MatchPlayerStats.match_id)
        .where(MatchPlayerStats.steam_id.in_(steam_ids))
        .where(Match.match_type == "inhouse")
        .where(MatchPlayerStats.rating_hltv.isnot(None))
        .group_by(MatchPlayerStats.steam_id)
    )
    out: dict[int, float] = {}
    for row in (await db.execute(stmt)).all():
        if row.hltv is not None:
            out[int(row.steam_id)] = float(row.hltv)
    return out


async def _load_ratings_for_active_season(
    db: AsyncSession,
    season: InhouseSeason,
    steam_ids: list[int],
) -> dict[int, int]:
    """Return ``{steam_id: rating}`` for any rows present; missing → default."""
    stmt = select(PlayerInhouseRating).where(
        PlayerInhouseRating.season_id == season.id,
        PlayerInhouseRating.player_steam_id.in_(steam_ids),
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {r.player_steam_id: r.rating for r in rows}


# Auto-balance algorithm identifiers (also the values accepted by the
# ``balance_algorithm`` request field). ``elo`` is the original rating-delta
# balancer; ``composite`` blends ELO with inhouse HLTV form (see
# ``app.inhouse.balance.composite_skill``).
BALANCE_ELO = "elo"
BALANCE_COMPOSITE = "composite"


async def _build_score_map(
    db: AsyncSession,
    season: InhouseSeason,
    player_ids: list[int],
    *,
    algorithm: str,
    default_rating: int,
    weight_elo: float,
    weight_hltv: float,
) -> dict[int, float]:
    """The per-player number the balancer minimises the delta of.

    ``elo`` → raw active-season ratings. ``composite`` → ELO blended with
    average inhouse HLTV, mapped back onto the ELO scale. The same map is
    reused for the veto first-ban decision so "lower-rated team bans first"
    stays consistent with whatever metric balanced the teams.
    """
    ratings = await _load_ratings_for_active_season(db, season, player_ids)
    if algorithm == BALANCE_COMPOSITE:
        hltv = await inhouse_avg_hltv_by_id(db, steam_ids=player_ids)
        return composite_skill(
            player_ids,
            {sid: float(v) for sid, v in ratings.items()},
            hltv,
            default_rating=default_rating,
            weight_elo=weight_elo,
            weight_hltv=weight_hltv,
        )
    return {sid: float(v) for sid, v in ratings.items()}


async def preview(
    db: AsyncSession,
    *,
    player_ids: list[int],
    map_name: str | None,
    default_rating: int,
    algorithm: str = BALANCE_ELO,
    weight_elo: float = DEFAULT_WEIGHT_ELO,
    weight_hltv: float = DEFAULT_WEIGHT_HLTV,
) -> InhousePreview:
    """Run the balance algorithm and return the proposed split (no writes).

    ``map_name`` is unused at preview time today; it's part of the
    signature so the route can validate map-pool membership before
    presenting the split. ``algorithm`` selects the balancer (``elo`` vs
    ``composite``); the avg-rating fields reflect whichever metric was
    balanced. Raises ``LobbyError`` if no active season.
    """
    season = await get_active_season(db)
    if season is None:
        raise LobbyError("no active season")
    scores = await _build_score_map(
        db,
        season,
        player_ids,
        algorithm=algorithm,
        default_rating=default_rating,
        weight_elo=weight_elo,
        weight_hltv=weight_hltv,
    )
    team_a, team_b = balance_teams(player_ids, scores, default_rating=default_rating)
    avg_a = sum(scores.get(p, default_rating) for p in team_a) / len(team_a)
    avg_b = sum(scores.get(p, default_rating) for p in team_b) / len(team_b)
    # `map_name` is part of the contract for future map-aware balancing;
    # reference it to silence unused-arg complaints.
    _ = map_name
    return InhousePreview(team_a, team_b, avg_a, avg_b)


async def create_lobby(
    db: AsyncSession,
    *,
    player_ids: list[int],
    map_name: str | None,
    selection_mode: str = InhouseLobbySelectionMode.DIRECT.value,
    created_by_steam_id: int,
    map_pool: list[str],
    default_rating: int,
    algorithm: str = BALANCE_ELO,
    weight_elo: float = DEFAULT_WEIGHT_ELO,
    weight_hltv: float = DEFAULT_WEIGHT_HLTV,
) -> InhouseLobby:
    """Validate inputs and INSERT a fresh lobby row.

    1. Validate (active season, ten distinct players, mode + map).
    2. INSERT ``inhouse_lobbies`` row in ``status='pending' /
       launch_status='queued'`` — relies on the partial unique index
       ``inhouse_one_active_lobby`` to reject a second concurrent
       create with ``IntegrityError`` → raises ``LobbyLockedError``.

    ``selection_mode`` controls the map:

      * ``direct`` — ``map_name`` must be in the pool; the lobby is
        ``selection_status='complete'`` immediately and the worker can
        claim it right away (original flow).
      * ``veto`` / ``vote`` — ``map`` is left NULL and
        ``selection_status='in_progress'``; the worker WON'T claim it
        (``claim_pending_launch`` gates on ``selection_status='complete'``)
        until the web selection finalises the map. For ``veto`` we also
        stamp ``veto_first_ban_team`` (lower-average-rating team first,
        seeded coin-flip on tie).

    Returns immediately. The ``inhouse-worker`` Deployment picks the
    row up via ``claim_pending_launch`` and runs the lifecycle dance
    (scale cs2-server 0→1, wait Ready, RCON matchzy_loadmatch_url)
    out-of-band once selection is complete.
    """
    if selection_mode not in (
        InhouseLobbySelectionMode.DIRECT.value,
        InhouseLobbySelectionMode.VETO.value,
        InhouseLobbySelectionMode.VOTE.value,
    ):
        raise LobbyError(f"unknown selection mode {selection_mode!r}")
    if selection_mode == InhouseLobbySelectionMode.DIRECT.value:
        if map_name is None or map_name not in map_pool:
            raise LobbyError(f"map {map_name!r} not in current pool")
    else:
        if len(map_pool) < 2:
            raise LobbyError("map pool too small for a veto/vote")
        map_name = None  # decided by the web selection, not at creation
    if len(player_ids) != 10 or len(set(player_ids)) != 10:
        raise LobbyError("inhouse lobbies require 10 distinct players")

    season = await get_active_season(db)
    if season is None:
        raise LobbyError("no active season — admin must start one first")

    scores = await _build_score_map(
        db,
        season,
        player_ids,
        algorithm=algorithm,
        default_rating=default_rating,
        weight_elo=weight_elo,
        weight_hltv=weight_hltv,
    )
    team_a, team_b = balance_teams(player_ids, scores, default_rating=default_rating)

    # matchzy 0.8.15 validates the matchid field with `int.TryParse` (Int32),
    # even though MatchConfig.cs stores it as `long` — a value above
    # 2^31-1 (~2.1B) triggers "matchid should be an integer!" and matchzy
    # rejects the whole config, leaving the server on its boot map with no
    # team locks. So the value must be numeric AND fit in Int32. 30 bits
    # (max ~1.07B) leaves headroom under the cap; collision chance at 1k
    # matches is ~5e-4, and the UNIQUE constraint on matchzy_matchid would
    # surface a hit as a retryable IntegrityError rather than silent
    # corruption. Revisit if a future matchzy release widens the parser.
    matchid = secrets.randbits(30)

    if selection_mode == InhouseLobbySelectionMode.DIRECT.value:
        selection_status = InhouseLobbySelectionStatus.COMPLETE.value
        first_ban_team: str | None = None
    else:
        selection_status = InhouseLobbySelectionStatus.IN_PROGRESS.value
        first_ban_team = (
            veto_mod.decide_first_ban_team(
                team_a,
                team_b,
                scores,
                default_rating=default_rating,
                coin_seed=matchid,
            )
            if selection_mode == InhouseLobbySelectionMode.VETO.value
            else None
        )

    row = InhouseLobby(
        season_id=season.id,
        status=InhouseLobbyStatus.PENDING.value,
        map=map_name,
        selection_mode=selection_mode,
        selection_status=selection_status,
        veto_banned_maps=[],
        veto_first_ban_team=first_ban_team,
        team_a_player_ids=team_a,
        team_b_player_ids=team_b,
        created_by_steam_id=created_by_steam_id,
        created_at=_now(),
        matchzy_matchid=str(matchid),
        launch_status=InhouseLobbyLaunchStatus.QUEUED.value,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        # Only the single-concurrency partial unique index is expected
        # to fire on a happy-path retry. Any other constraint violation
        # (schema drift, FK breakage, etc.) shouldn't be masqueraded as
        # "lobby in flight" — let it surface so the operator can act on
        # the actual error.
        if "inhouse_one_active_lobby" in str(e.orig):
            raise LobbyLockedError(
                "another inhouse lobby is already in flight; cancel it first"
            ) from e
        raise
    await db.refresh(row)
    return row


async def get_last_lobby_roster(db: AsyncSession) -> list[int]:
    """SteamIDs of the most recent lobby's 10 players (team_a + team_b).

    Returns ``[]`` when no lobby exists yet. Lobbies are single-concurrency
    (the ``inhouse_one_active_lobby`` partial unique index), so the newest
    row is always the last actual game — a reliable source to prefill the
    create form's roster.
    """
    stmt = select(InhouseLobby).order_by(InhouseLobby.created_at.desc()).limit(1)
    lobby = (await db.execute(stmt)).scalars().first()
    if lobby is None:
        return []
    return [*lobby.team_a_player_ids, *lobby.team_b_player_ids]


# ---------------------------------------------------------------------------
# Web map selection (veto / vote)
# ---------------------------------------------------------------------------
#
# A veto/vote lobby is created ``selection_status='in_progress'`` with
# ``map=NULL`` and ``launch_status='queued'``. The worker can't claim it
# (``claim_pending_launch`` requires ``selection_status='complete'``), so it
# sits until rostered players resolve the map in the browser. When the
# selection finalises we set ``map`` and flip ``selection_status='complete'``
# in the same transaction — the next worker poll then claims it.
#
# Concurrency: every mutating entry point locks the lobby row
# (``SELECT ... FOR UPDATE``) so concurrent final votes can't double-advance
# a veto step. The ``uq_inhouse_lobby_map_votes_lobby_step_player`` index is
# the idempotency net for a single player's repeated/raced casts.


async def _votes_for_step(db: AsyncSession, *, lobby_id: int, step: int) -> list[tuple[int, str]]:
    rows = (
        await db.execute(
            select(InhouseLobbyMapVote.player_steam_id, InhouseLobbyMapVote.map).where(
                InhouseLobbyMapVote.lobby_id == lobby_id,
                InhouseLobbyMapVote.step == step,
            )
        )
    ).all()
    return [(int(r.player_steam_id), r.map) for r in rows]


async def _vote_count_for_step(db: AsyncSession, *, lobby_id: int, step: int) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(InhouseLobbyMapVote)
            .where(
                InhouseLobbyMapVote.lobby_id == lobby_id,
                InhouseLobbyMapVote.step == step,
            )
        )
    ).scalar_one()


def selection_step_and_remaining(lobby: InhouseLobby, map_pool: list[str]) -> tuple[int, list[str]]:
    """Current selection step + the maps still in play for it.

    Veto: step = number of bans so far; remaining = pool − banned. Vote:
    step 0, remaining = the whole pool. Order follows ``map_pool``.
    """
    if lobby.selection_mode == InhouseLobbySelectionMode.VETO.value:
        banned = set(lobby.veto_banned_maps)
        remaining = [m for m in map_pool if m not in banned]
        return len(lobby.veto_banned_maps), remaining
    return 0, list(map_pool)


async def _resolve_selection(
    db: AsyncSession, lobby: InhouseLobby, *, map_pool: list[str], default_rating: int
) -> None:
    """Resolve the current step from votes cast (assumes lobby row locked).

    Vote mode → the winning map becomes ``map`` and selection completes.
    Veto mode → the winning map is appended to ``veto_banned_maps``; if that
    leaves one map, it becomes ``map`` and selection completes, otherwise the
    lobby stays ``in_progress`` for the next (other-team) ban step. Mutates
    the lobby in place; the caller commits.
    """
    step, remaining = selection_step_and_remaining(lobby, map_pool)
    all_ids = list(lobby.team_a_player_ids) + list(lobby.team_b_player_ids)
    ratings = await ratings_by_id(db, season_id=lobby.season_id, steam_ids=all_ids)
    votes = await _votes_for_step(db, lobby_id=lobby.id, step=step)
    winner = veto_mod.resolve_step(remaining, votes, ratings, default_rating=default_rating)

    if lobby.selection_mode == InhouseLobbySelectionMode.VOTE.value:
        lobby.map = winner
        lobby.selection_status = InhouseLobbySelectionStatus.COMPLETE.value
        return

    lobby.veto_banned_maps = [*lobby.veto_banned_maps, winner]
    survivors = [m for m in remaining if m != winner]
    if len(survivors) == 1:
        lobby.map = survivors[0]
        lobby.selection_status = InhouseLobbySelectionStatus.COMPLETE.value


async def _lock_lobby(db: AsyncSession, lobby_id: int) -> InhouseLobby:
    lobby = (
        await db.execute(select(InhouseLobby).where(InhouseLobby.id == lobby_id).with_for_update())
    ).scalar_one_or_none()
    if lobby is None:
        raise LobbyError(f"lobby {lobby_id} not found")
    return lobby


async def cast_vote(
    db: AsyncSession,
    *,
    lobby_id: int,
    player_steam_id: int,
    map_name: str,
    map_pool: list[str],
    default_rating: int,
) -> InhouseLobby:
    """Cast or change a rostered player's vote for the current step.

    Validates the lobby is mid-selection, the map is still in play, and the
    caller is eligible (in ``vote`` everyone, in ``veto`` only the team whose
    turn it is). Upserts the vote, then auto-resolves the step once every
    eligible voter has voted.
    """
    lobby = await _lock_lobby(db, lobby_id)
    if lobby.selection_mode == InhouseLobbySelectionMode.DIRECT.value:
        raise SelectionError("this lobby has no map vote")
    if lobby.selection_status != InhouseLobbySelectionStatus.IN_PROGRESS.value:
        raise SelectionError("map selection already complete")

    step, remaining = selection_step_and_remaining(lobby, map_pool)
    if map_name not in remaining:
        raise SelectionError(f"map {map_name!r} is not available to vote")

    eligible = veto_mod.eligible_voters(
        lobby.selection_mode,
        step=step,
        team_a_ids=list(lobby.team_a_player_ids),
        team_b_ids=list(lobby.team_b_player_ids),
        first_ban_team=lobby.veto_first_ban_team,
    )
    if player_steam_id not in eligible:
        raise VoteNotEligibleError("you are not eligible to vote in this step")

    now = _now()
    await db.execute(
        pg_insert(InhouseLobbyMapVote)
        .values(
            lobby_id=lobby_id,
            step=step,
            player_steam_id=player_steam_id,
            map=map_name,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            constraint="uq_inhouse_lobby_map_votes_lobby_step_player",
            set_={"map": map_name, "updated_at": now},
        )
    )

    voted = await _vote_count_for_step(db, lobby_id=lobby_id, step=step)
    if voted >= len(eligible):
        await _resolve_selection(db, lobby, map_pool=map_pool, default_rating=default_rating)

    await db.commit()
    await db.refresh(lobby)
    return lobby


async def force_resolve_step(
    db: AsyncSession, *, lobby_id: int, map_pool: list[str], default_rating: int
) -> InhouseLobby:
    """Admin force-end the current step, resolving with the votes cast so far.

    Honours the same tally + tiebreak as a natural resolution; with zero
    votes the lex-smallest remaining map is chosen so it never deadlocks.
    """
    lobby = await _lock_lobby(db, lobby_id)
    if lobby.selection_mode == InhouseLobbySelectionMode.DIRECT.value:
        raise SelectionError("this lobby has no map selection")
    if lobby.selection_status != InhouseLobbySelectionStatus.IN_PROGRESS.value:
        raise SelectionError("map selection already complete")
    await _resolve_selection(db, lobby, map_pool=map_pool, default_rating=default_rating)
    await db.commit()
    await db.refresh(lobby)
    return lobby


async def force_map(
    db: AsyncSession, *, lobby_id: int, map_name: str, map_pool: list[str]
) -> InhouseLobby:
    """Admin override: cancel the selection and lock in a specific map.

    Only valid while the selection is in progress (once finalised the lobby
    is launching — the admin should cancel the lobby instead).
    """
    lobby = await _lock_lobby(db, lobby_id)
    if lobby.selection_mode == InhouseLobbySelectionMode.DIRECT.value:
        raise SelectionError("this lobby has no map selection")
    if lobby.selection_status != InhouseLobbySelectionStatus.IN_PROGRESS.value:
        raise SelectionError("map selection already complete")
    if map_name not in map_pool:
        raise SelectionError(f"map {map_name!r} not in current pool")
    lobby.map = map_name
    lobby.selection_status = InhouseLobbySelectionStatus.COMPLETE.value
    await db.commit()
    await db.refresh(lobby)
    return lobby


# ---------------------------------------------------------------------------
# Worker-facing launch helpers
# ---------------------------------------------------------------------------


async def claim_pending_launch(
    db: AsyncSession,
    *,
    lease_ttl_seconds: int,
    max_attempts: int,
) -> InhouseLobby | None:
    """Atomically claim one launchable lobby. Returns ``None`` if none.

    Picks up either:
      * fresh ``launch_status='queued'`` rows, OR
      * ``launch_status='in_progress'`` rows whose ``launch_claimed_at``
        is older than ``lease_ttl_seconds`` (i.e. previous worker died
        before completing or refreshing the lease).

    Excludes rows past ``max_attempts`` so dead-letters stop being
    retried. Also excludes lobbies that have already moved off
    ``status='pending'`` (e.g. admin-cancelled or matchzy already
    flipped to ``live``) — for those we never want to re-execute the
    scale-up dance.

    On claim: flips to ``launch_status='in_progress'``, stamps
    ``launch_claimed_at=now()``, increments ``launch_attempts``.
    ``SELECT ... FOR UPDATE SKIP LOCKED`` keeps two workers from
    racing for the same row (we run one inhouse-worker replica today
    but this keeps the door open).
    """
    now = _now()
    lease_cutoff = now - timedelta(seconds=lease_ttl_seconds)
    stmt = (
        select(InhouseLobby)
        .where(
            InhouseLobby.status == InhouseLobbyStatus.PENDING.value,
            # Never claim a lobby whose map is still being vetoed/voted — the
            # matchzy config reads ``map`` (NULL until selection finalises).
            InhouseLobby.selection_status == InhouseLobbySelectionStatus.COMPLETE.value,
            InhouseLobby.launch_attempts < max_attempts,
            (
                (InhouseLobby.launch_status == InhouseLobbyLaunchStatus.QUEUED.value)
                | (
                    (InhouseLobby.launch_status == InhouseLobbyLaunchStatus.IN_PROGRESS.value)
                    & (
                        InhouseLobby.launch_claimed_at.is_(None)
                        | (InhouseLobby.launch_claimed_at < lease_cutoff)
                    )
                )
            ),
        )
        .order_by(InhouseLobby.created_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return None
    row.launch_status = InhouseLobbyLaunchStatus.IN_PROGRESS.value
    row.launch_claimed_at = now
    row.launch_attempts = row.launch_attempts + 1
    await db.commit()
    await db.refresh(row)
    return row


async def heartbeat_launch(db: AsyncSession, *, lobby_id: int) -> bool:
    """Refresh the claim lease for an in-flight launch.

    Returns ``False`` if the row is no longer ``in_progress`` (e.g.
    admin-cancelled the lobby out from under the worker) so the worker
    can abort early. ``True`` if the lease was bumped.
    """
    result = await db.execute(
        update(InhouseLobby)
        .where(
            InhouseLobby.id == lobby_id,
            InhouseLobby.launch_status == InhouseLobbyLaunchStatus.IN_PROGRESS.value,
        )
        .values(launch_claimed_at=_now())
    )
    await db.commit()
    return (result.rowcount or 0) > 0


async def mark_launch_done(db: AsyncSession, *, lobby_id: int) -> None:
    """Successful launch: row stays ``status='pending'``, launch terminal.

    Guarded on ``launch_status='in_progress'`` so a launch that completes
    in the narrow window *after* an admin cancel (which flipped the row to
    ``failed``) but before the worker's abort check fires can't resurrect
    it to ``done`` and wipe the cancel's ``launch_error``.
    """
    await db.execute(
        update(InhouseLobby)
        .where(
            InhouseLobby.id == lobby_id,
            InhouseLobby.launch_status == InhouseLobbyLaunchStatus.IN_PROGRESS.value,
        )
        .values(
            launch_status=InhouseLobbyLaunchStatus.DONE.value,
            launch_error=None,
            launch_claimed_at=None,
        )
    )
    await db.commit()


async def release_launch_claim(db: AsyncSession, *, lobby_id: int) -> None:
    """Drop the launch lease without changing ``launch_status``.

    Used by the worker's abort path: the lobby was cancelled mid-launch
    (``cancel()`` already set ``status`` + ``launch_status='failed'`` +
    ``launch_error``), so all the worker owes is clearing the stale
    ``launch_claimed_at`` it stamped at claim time.
    """
    await db.execute(
        update(InhouseLobby).where(InhouseLobby.id == lobby_id).values(launch_claimed_at=None)
    )
    await db.commit()


async def mark_launch_failed_or_requeue(
    db: AsyncSession,
    *,
    lobby_id: int,
    error: str,
    max_attempts: int,
) -> InhouseLobbyLaunchStatus:
    """Decide retry vs dead-letter based on ``launch_attempts``.

    Re-reads the row to make the decision atomic with the write. Returns
    the new ``launch_status`` so the worker can decide whether to also
    fire a teardown ``lifecycle.stop()`` (only on terminal ``FAILED``).
    """
    row = await db.get(InhouseLobby, lobby_id)
    if row is None:
        # Row deleted mid-launch (shouldn't happen — lobbies are never
        # hard-deleted) — nothing to update.
        return InhouseLobbyLaunchStatus.FAILED
    if row.status != InhouseLobbyStatus.PENDING.value:
        # Lobby already moved past pending (admin-cancelled, matchzy
        # series_start, etc.) — don't overwrite whatever terminal state
        # was set elsewhere. The worker just lets go.
        row.launch_claimed_at = None
        await db.commit()
        return InhouseLobbyLaunchStatus(row.launch_status)
    if row.launch_attempts >= max_attempts:
        row.launch_status = InhouseLobbyLaunchStatus.FAILED.value
        new_status = InhouseLobbyLaunchStatus.FAILED
    else:
        row.launch_status = InhouseLobbyLaunchStatus.QUEUED.value
        new_status = InhouseLobbyLaunchStatus.QUEUED
    row.launch_error = error[:2048]
    row.launch_claimed_at = None
    await db.commit()
    return new_status


async def cancel(
    db: AsyncSession,
    *,
    lobby_id: int,
    lifecycle: _LifecycleLike,
    rcon_runner: _RconCmdRunner | None = None,
) -> InhouseLobby:
    """Admin abandon. Always tears down the server; the row → cancelled.

    ``rcon_runner`` is optional — if given, we try ``matchzy_abandon``
    first as a courtesy so matchzy logs the cancellation cleanly. Any
    RCON failure is swallowed: the lifecycle stop is what actually
    matters.
    """
    row = await db.get(InhouseLobby, lobby_id)
    if row is None:
        raise LobbyError(f"lobby {lobby_id} not found")
    if row.status in (InhouseLobbyStatus.COMPLETE.value, InhouseLobbyStatus.CANCELLED.value):
        return row  # already terminal

    if rcon_runner is not None:
        try:
            rcon_runner("matchzy_abandon")
        except Exception:  # pragma: no cover — best-effort
            log.debug("matchzy_abandon RCON failed during cancel; continuing")

    try:
        lifecycle.stop()
    except Exception:
        log.exception("lifecycle.stop failed during cancel; row still marked cancelled")

    row.status = InhouseLobbyStatus.CANCELLED.value
    row.ended_at = _now()
    # Force-terminate any in-flight launch worker: the worker's
    # heartbeat checks ``launch_status='in_progress'`` and aborts the
    # loop early when it sees a different value. Without this flip the
    # worker could keep refreshing the lease + push a config to a
    # server that's about to be scaled down.
    if row.launch_status == InhouseLobbyLaunchStatus.IN_PROGRESS.value:
        row.launch_status = InhouseLobbyLaunchStatus.FAILED.value
        if not row.launch_error:
            row.launch_error = "lobby cancelled by admin during launch"
    await db.commit()
    await db.refresh(row)
    return row


async def teardown_inhouse_match(
    db: AsyncSession, *, match_id: int, match: Match | None = None
) -> int:
    """Revert an inhouse match's ELO impact and delete the match + its lobby.

    Shared by both delete paths (match-delete in ``app.api.admin`` and
    lobby-delete below) so an inhouse unit tears down identically whichever
    end the admin pulls: the rating impact is reverted on
    ``player_inhouse_rating``, the linked ``inhouse_lobbies`` row is
    deleted, and the ``Match`` row is dropped (cascading
    ``inhouse_rating_history``).

    Raises ``LobbyHasLaterRatingError`` when any player already has a
    *later* inhouse rating event — reverting would overwrite their newer
    values, so the admin must drop the more-recent matches first. Does NOT
    commit. Returns the number of player ratings reverted.

    ``match`` may be passed when the caller already loaded it (avoids a
    redundant fetch); otherwise it is looked up by ``match_id``.
    """
    later = await rating_service.players_with_later_inhouse_events(db, match_id=match_id)
    if later:
        raise LobbyHasLaterRatingError(
            f"cannot delete: {len(later)} player(s) have a later inhouse "
            "rating event — delete those matches first"
        )
    reverted = await rating_service.revert_inhouse_rating(db, match_id=match_id)
    lobby = (
        await db.execute(select(InhouseLobby).where(InhouseLobby.match_id == match_id))
    ).scalar_one_or_none()
    if lobby is not None:
        await db.delete(lobby)
    if match is None:
        match = await db.get(Match, match_id)
    if match is not None:
        await db.delete(match)
    return reverted


async def delete(db: AsyncSession, *, lobby_id: int) -> None:
    """Hard-delete a lobby row + the parsed match it produced (if any).

    Only allowed for terminal-status lobbies. Pending/live lobbies must be
    cancelled first — deleting one mid-flight would orphan the cs2-server
    Pod and leave the launch worker chasing a row that no longer exists.
    The single-concurrency partial unique index only fires on
    pending/live, so deleting a cancelled/complete row never affects the
    in-flight gate.

    If the lobby produced a parsed match (``match_id`` set), the match is
    torn down with it via ``teardown_inhouse_match`` — ratings reverted,
    match + lobby deleted, guarded by the later-rating-event gate
    (``LobbyHasLaterRatingError``). Without a linked match the lobby row
    deletes outright.
    """
    row = await db.get(InhouseLobby, lobby_id)
    if row is None:
        raise LobbyError(f"lobby {lobby_id} not found")
    if row.status not in (
        InhouseLobbyStatus.CANCELLED.value,
        InhouseLobbyStatus.COMPLETE.value,
    ):
        raise LobbyNotTerminalError("lobby is still in flight — cancel it before deleting")
    if row.match_id is not None:
        await teardown_inhouse_match(db, match_id=row.match_id)
    else:
        await db.execute(sa_delete(InhouseLobby).where(InhouseLobby.id == lobby_id))
    await db.commit()


async def on_series_start(
    db: AsyncSession,
    *,
    matchzy_matchid: str,
) -> InhouseLobby | None:
    """Webhook handler: matchzy reports the series has started.

    Flips ``pending → live`` and stamps ``started_at``. Idempotent (if
    the row's already past ``pending`` we no-op).
    """
    row = await _find_by_matchzy_id(db, matchzy_matchid)
    if row is None:
        log.warning("series_start for unknown matchzy id %s", matchzy_matchid)
        return None
    if row.status == InhouseLobbyStatus.PENDING.value:
        row.status = InhouseLobbyStatus.LIVE.value
        row.started_at = _now()
        await db.commit()
        await db.refresh(row)
    return row


async def on_series_end(
    db: AsyncSession,
    *,
    matchzy_matchid: str,
    lifecycle: _LifecycleLike,
) -> InhouseLobby | None:
    """Webhook handler: matchzy reports the series has finished.

    Flips ``live → complete`` and stamps ``series_end_received_at``.
    If ``demo_uploaded_at`` is already set, the lobby has both events
    in hand — trigger the cs2-server scale-down (design D15).
    """
    row = await _find_by_matchzy_id(db, matchzy_matchid)
    if row is None:
        log.warning("series_end for unknown matchzy id %s", matchzy_matchid)
        return None
    if row.series_end_received_at is not None:
        return row  # duplicate delivery; idempotent
    row.series_end_received_at = _now()
    # Accept pending → complete too so a dropped series_start doesn't
    # strand the lobby. matchzy emits both events; if we only catch the
    # tail end, still flip to complete rather than leave it pending.
    if row.status in (
        InhouseLobbyStatus.LIVE.value,
        InhouseLobbyStatus.PENDING.value,
    ):
        row.status = InhouseLobbyStatus.COMPLETE.value
        row.ended_at = _now()
    should_scale_down = row.demo_uploaded_at is not None
    await db.commit()
    await db.refresh(row)
    if should_scale_down:
        _safe_stop(lifecycle)
    return row


async def on_demo_upload(
    db: AsyncSession,
    *,
    matchzy_matchid: str,
    matches_row_factory: "_MatchesRowFactoryFn",
    lifecycle: _LifecycleLike,
) -> InhouseLobby | None:
    """Webhook handler: matchzy posted the finished demo.

    The HTTP route is responsible for writing the demo bytes to S3 BEFORE
    calling this — ``matches_row_factory`` is a thunk that performs the
    insert (so this function stays pure-DB and the route owns the S3
    handle). The factory returns the ``Match`` row already added but not
    committed; we commit alongside the lobby update for atomicity.

    Triggers scale-down if ``series_end_received_at`` is already set.
    """
    row = await _find_by_matchzy_id(db, matchzy_matchid)
    if row is None:
        log.warning("demo upload for unknown matchzy id %s", matchzy_matchid)
        return None
    if row.demo_uploaded_at is not None:
        return row  # duplicate delivery; idempotent

    match_row = matches_row_factory()
    db.add(match_row)
    await db.flush()
    row.match_id = match_row.steam_match_id
    row.demo_uploaded_at = _now()
    should_scale_down = row.series_end_received_at is not None
    await db.commit()
    await db.refresh(row)
    if should_scale_down:
        _safe_stop(lifecycle)
    return row


async def _find_by_matchzy_id(db: AsyncSession, matchzy_matchid: str) -> InhouseLobby | None:
    stmt = select(InhouseLobby).where(InhouseLobby.matchzy_matchid == matchzy_matchid)
    return (await db.execute(stmt)).scalar_one_or_none()


def _safe_stop(lifecycle: _LifecycleLike) -> None:
    try:
        lifecycle.stop()
    except Exception:
        log.exception("lifecycle.stop failed during scale-down trigger")


class _MatchesRowFactoryFn(Protocol):
    def __call__(self) -> Match: ...


__all__ = [
    "InhousePreview",
    "LobbyError",
    "LobbyLockedError",
    "LobbyNotTerminalError",
    "SelectionError",
    "VoteNotEligibleError",
    "preview",
    "create_lobby",
    "selection_step_and_remaining",
    "cast_vote",
    "force_resolve_step",
    "force_map",
    "cancel",
    "delete",
    "on_series_start",
    "on_series_end",
    "on_demo_upload",
    "claim_pending_launch",
    "heartbeat_launch",
    "mark_launch_done",
    "release_launch_claim",
    "mark_launch_failed_or_requeue",
]
