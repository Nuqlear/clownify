"""Post-parse ELO update for inhouse matches.

Called from parser-worker once a match with ``match_type = "inhouse"``
finishes its parse step. The function is async because parser-worker is
async; it owns its own DB session (passed in by the caller).

Idempotency contract (design D9): the ``inhouse_rating_history`` table
has ``UNIQUE(match_id, player_steam_id)``. We check existence first
and bail out if any history row already exists for ``match_id`` —
re-parses, parser retries, and accidental duplicate enqueues all
no-op.

Season scoping (design D14): the season we credit is read from
``inhouse_lobbies.season_id`` for the lobby linked to this match, NOT
from the currently-active season. A lobby that started in season X
but parsed after X closed still rates against X.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.inhouse.rating import TeamResult, compute_deltas
from app.models.inhouse_lobby import InhouseLobby
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player_inhouse_rating import PlayerInhouseRating

log = logging.getLogger(__name__)


class RatingApplyError(Exception):
    """Raised when rating application can't proceed (e.g. missing lobby link)."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def apply_inhouse_rating(
    db: AsyncSession,
    *,
    match_id: int,
    k_factor: int,
    base_rating: int,
) -> bool:
    """Run one rating-update pass for an inhouse match.

    Returns ``True`` if rating rows were written this call, ``False`` if
    the function was a no-op (idempotent re-run or no linked lobby).
    Raises ``RatingApplyError`` on cases the caller likely wants to log.
    """
    # 1. Locate the linked inhouse_lobbies row. parser-worker only calls
    #    this for matches with match_type='inhouse', but be defensive.
    stmt = select(InhouseLobby).where(InhouseLobby.match_id == match_id)
    lobby = (await db.execute(stmt)).scalar_one_or_none()
    if lobby is None:
        raise RatingApplyError(f"no inhouse_lobbies row linked to match {match_id}")

    # 2. Idempotency — if any history row already exists for this match,
    #    bail out cleanly. UNIQUE(match_id, player_steam_id) would
    #    reject the INSERT anyway, but checking up front avoids the
    #    spurious IntegrityError noise in the logs.
    existing = await db.execute(
        select(InhouseRatingHistory.id).where(InhouseRatingHistory.match_id == match_id).limit(1)
    )
    if existing.scalar_one_or_none() is not None:
        log.info("inhouse rating for match=%s already applied; skipping", match_id)
        return False

    # 3. Load match + final scores. final_score_t/_ct are SIDE totals
    #    (T-side total + CT-side total summed across the side swap).
    #    Team-A's identity score is on match_players.team_score for any
    #    team-A player; same for team-B.
    match = await db.get(Match, match_id)
    if match is None or match.final_score_t is None or match.final_score_ct is None:
        raise RatingApplyError(f"match {match_id} not present or has no final score")

    team_a_ids = list(lobby.team_a_player_ids)
    team_b_ids = list(lobby.team_b_player_ids)

    team_scores = await _team_identity_scores(
        db,
        match_id=match_id,
        team_a_ids=team_a_ids,
        team_b_ids=team_b_ids,
        total_rounds=match.final_score_t + match.final_score_ct,
    )
    if team_scores is None:
        raise RatingApplyError(f"could not determine team-identity scores for match {match_id}")
    score_a, score_b = team_scores

    # 4. Pre-match ratings, defaulted for any player without a row yet
    #    (first match of the season).
    ratings_before = await _load_ratings(
        db,
        season_id=lobby.season_id,
        player_ids=team_a_ids + team_b_ids,
        base_rating=base_rating,
    )

    team_a = TeamResult(
        player_ratings={sid: ratings_before[sid] for sid in team_a_ids},
        score=score_a,
    )
    team_b = TeamResult(
        player_ratings={sid: ratings_before[sid] for sid in team_b_ids},
        score=score_b,
    )

    # 5. Compute the deltas (pure function).
    deltas = compute_deltas(team_a, team_b, k_factor=k_factor)

    # 6. Persist: ten history rows + ten upserts in one transaction.
    now = _now()
    history_rows = [
        InhouseRatingHistory(
            season_id=lobby.season_id,
            player_steam_id=sid,
            match_id=match_id,
            rating_before=ratings_before[sid],
            rating_after=ratings_before[sid] + delta,
            delta=delta,
            created_at=now,
        )
        for sid, delta in deltas.items()
    ]
    db.add_all(history_rows)

    for sid, delta in deltas.items():
        await _upsert_player_rating(
            db,
            season_id=lobby.season_id,
            player_steam_id=sid,
            new_rating=ratings_before[sid] + delta,
            now=now,
        )

    await db.commit()
    log.info(
        "inhouse rating applied: match=%s season=%s players=%d score=%d-%d",
        match_id,
        lobby.season_id,
        len(deltas),
        score_a,
        score_b,
    )
    return True


async def _team_identity_scores(
    db: AsyncSession,
    *,
    match_id: int,
    team_a_ids: list[int],
    team_b_ids: list[int],
    total_rounds: int,
) -> tuple[int, int] | None:
    """Return (team_a_score, team_b_score) read off match_players.team_score.

    Every player on a team carries the same ``team_score`` value (the
    in-game scoreboard total). MAX guards against a single rogue NULL.

    When one team has zero match_players rows — solo-test demos, full
    no-shows — derive that side from ``total_rounds`` using the
    round-accounting invariant ``team_a + team_b == total_rounds``,
    which holds across halftime swap because every round adds to
    exactly one team's identity total.
    """
    stmt = select(MatchPlayer.steam_id, MatchPlayer.team_score).where(
        MatchPlayer.match_id == match_id
    )
    by_player: dict[int, int] = {}
    for sid, score in (await db.execute(stmt)).all():
        if score is not None:
            by_player[int(sid)] = int(score)

    a_scores = [by_player[s] for s in team_a_ids if s in by_player]
    b_scores = [by_player[s] for s in team_b_ids if s in by_player]
    if not a_scores and not b_scores:
        return None
    if not a_scores:
        b = max(b_scores)
        return max(0, total_rounds - b), b
    if not b_scores:
        a = max(a_scores)
        return a, max(0, total_rounds - a)
    return max(a_scores), max(b_scores)


async def _load_ratings(
    db: AsyncSession,
    *,
    season_id: int,
    player_ids: list[int],
    base_rating: int,
) -> dict[int, int]:
    stmt = select(PlayerInhouseRating).where(
        PlayerInhouseRating.season_id == season_id,
        PlayerInhouseRating.player_steam_id.in_(player_ids),
    )
    rows = (await db.execute(stmt)).scalars().all()
    out: dict[int, int] = {r.player_steam_id: r.rating for r in rows}
    for sid in player_ids:
        out.setdefault(sid, base_rating)
    return out


async def _upsert_player_rating(
    db: AsyncSession,
    *,
    season_id: int,
    player_steam_id: int,
    new_rating: int,
    now: datetime,
) -> None:
    stmt = (
        pg_insert(PlayerInhouseRating)
        .values(
            season_id=season_id,
            player_steam_id=player_steam_id,
            rating=new_rating,
            games_played=1,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[
                PlayerInhouseRating.season_id,
                PlayerInhouseRating.player_steam_id,
            ],
            set_={
                "rating": new_rating,
                "games_played": PlayerInhouseRating.games_played + 1,
                "updated_at": now,
            },
        )
    )
    await db.execute(stmt)


async def players_with_later_inhouse_events(db: AsyncSession, *, match_id: int) -> list[int]:
    """Return steam_ids that have a newer rating event than this match's.

    Used as the safety gate for ``revert_inhouse_rating``: reverting an
    older match's deltas would clobber subsequent rating updates that
    were computed against post-this-match state. Empty list = this match
    is the latest rating event for every player it touched.

    Ordering uses ``inhouse_rating_history.id`` (BIGSERIAL) rather than
    ``created_at`` so two history rows with the same wall-clock timestamp
    still order deterministically.
    """
    later = aliased(InhouseRatingHistory)
    stmt = (
        select(InhouseRatingHistory.player_steam_id)
        .select_from(InhouseRatingHistory)
        .join(
            later,
            (later.player_steam_id == InhouseRatingHistory.player_steam_id)
            & (later.id > InhouseRatingHistory.id),
        )
        .where(InhouseRatingHistory.match_id == match_id)
        .distinct()
    )
    return [int(sid) for (sid,) in (await db.execute(stmt)).all()]


async def revert_inhouse_rating(db: AsyncSession, *, match_id: int) -> int:
    """Undo the rating impact of an inhouse match on ``player_inhouse_rating``.

    Resets each affected player's current rating to ``rating_before`` from
    their history row for this match and decrements ``games_played`` by 1.
    Does NOT delete the history rows — the caller's ``db.delete(match)``
    cascade does (``inhouse_rating_history.match_id`` is ON DELETE CASCADE).
    Does NOT commit.

    Caller MUST verify ``players_with_later_inhouse_events(match_id)`` is
    empty first — otherwise this clobbers later rating events with stale
    pre-match values. Returns the number of player rows touched.
    """
    history_rows = (
        (
            await db.execute(
                select(InhouseRatingHistory).where(InhouseRatingHistory.match_id == match_id)
            )
        )
        .scalars()
        .all()
    )
    now = _now()
    for row in history_rows:
        await db.execute(
            update(PlayerInhouseRating)
            .where(
                PlayerInhouseRating.season_id == row.season_id,
                PlayerInhouseRating.player_steam_id == row.player_steam_id,
            )
            .values(
                rating=row.rating_before,
                games_played=PlayerInhouseRating.games_played - 1,
                updated_at=now,
            )
        )
    return len(history_rows)


__all__ = [
    "apply_inhouse_rating",
    "players_with_later_inhouse_events",
    "revert_inhouse_rating",
    "RatingApplyError",
]
