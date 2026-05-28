"""DB orchestration for inhouse clown / mvp match voting.

Thin layer over the pure resolver in ``app.inhouse.awards``: load the votes
for a match, load the voters' current inhouse ratings (for the tie-break),
and either resolve the awards or assemble the full voting-state response.

Voting is inhouse-only and restricted to match *participants* (no
spectators, no self-votes); those rules are enforced here in
:func:`cast_vote`. The router owns match existence + inhouse checks.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.inhouse import awards
from app.models.inhouse_match_vote import CATEGORIES, CLOWN, MVP, InhouseMatchVote
from app.models.match_player import MatchPlayer
from app.models.player_inhouse_rating import PlayerInhouseRating
from app.schemas.match_vote import (
    MatchAwards,
    MatchVotesRead,
    MyVotes,
    VoteTallyEntry,
)
from app.services.balance_service import credit
from app.settings import get_settings


def _award_settings() -> tuple[int, int, int]:
    """``(default_rating, min_total_votes, min_winner_votes)`` from settings."""
    s = get_settings()
    return (
        s.inhouse_elo_base_rating,
        s.inhouse_award_min_total_votes,
        s.inhouse_award_min_winner_votes,
    )


class VoteError(Exception):
    """Base for vote-eligibility failures (mapped to HTTP 4xx in the router)."""


class NotParticipantError(VoteError):
    """The voter didn't play in this match."""


class InvalidTargetError(VoteError):
    """The vote target is the voter themselves, or didn't play in this match."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def match_season_id(db: AsyncSession, match_id: int) -> int | None:
    """The inhouse season this match was played in, via its linked lobby.

    ``None`` for matches with no inhouse lobby (the rating tie-break then
    falls back to ``default_rating`` for every voter).
    """
    from app.models.inhouse_lobby import InhouseLobby

    row = (
        await db.execute(select(InhouseLobby.season_id).where(InhouseLobby.match_id == match_id))
    ).first()
    return int(row[0]) if row is not None else None


async def _participant_ids(db: AsyncSession, match_id: int) -> set[int]:
    rows = (
        (await db.execute(select(MatchPlayer.steam_id).where(MatchPlayer.match_id == match_id)))
        .scalars()
        .all()
    )
    return {int(s) for s in rows}


async def _load_votes(db: AsyncSession, match_id: int) -> list[InhouseMatchVote]:
    return list(
        (await db.execute(select(InhouseMatchVote).where(InhouseMatchVote.match_id == match_id)))
        .scalars()
        .all()
    )


async def _voter_ratings(
    db: AsyncSession, season_id: int | None, voter_ids: set[int]
) -> dict[int, int]:
    """Current inhouse rating for each voter in the match's season.

    Voters with no rating row (or any voter when the season is unknown) fall
    through to the resolver's ``default_rating``.
    """
    if season_id is None or not voter_ids:
        return {}
    rows = (
        await db.execute(
            select(PlayerInhouseRating.player_steam_id, PlayerInhouseRating.rating).where(
                PlayerInhouseRating.season_id == season_id,
                PlayerInhouseRating.player_steam_id.in_(voter_ids),
            )
        )
    ).all()
    return {int(sid): int(rating) for sid, rating in rows}


def _group_votes(
    votes: list[InhouseMatchVote],
) -> tuple[dict[str, list[tuple[int, int]]], set[int]]:
    """Bucket votes by category and collect the set of voter steam_ids."""
    by_category: dict[str, list[tuple[int, int]]] = {c: [] for c in CATEGORIES}
    voter_ids: set[int] = set()
    for v in votes:
        by_category.setdefault(v.category, []).append((v.voter_steam_id, v.target_steam_id))
        voter_ids.add(int(v.voter_steam_id))
    return by_category, voter_ids


async def resolve_match_awards(
    db: AsyncSession,
    match_id: int,
    season_id: int | None,
) -> MatchAwards:
    """Derive the clown / mvp winners for one match (either may be null)."""
    default_rating, min_total, min_winner = _award_settings()
    votes = await _load_votes(db, match_id)
    by_category, voter_ids = _group_votes(votes)
    ratings = await _voter_ratings(db, season_id, voter_ids)
    resolved = awards.resolve_awards(
        by_category,
        ratings,
        default_rating=default_rating,
        min_total_votes=min_total,
        min_winner_votes=min_winner,
    )
    clown = resolved.get(CLOWN)
    mvp = resolved.get(MVP)
    return MatchAwards(
        clown_steam_id=str(clown) if clown is not None else None,
        mvp_steam_id=str(mvp) if mvp is not None else None,
    )


async def resolve_awards_for_matches(
    db: AsyncSession,
    match_seasons: dict[int, int | None],
) -> dict[int, MatchAwards]:
    """Batch-resolve clown / mvp awards for many matches at once.

    ``match_seasons`` maps each match_id to the inhouse season it was played
    in (``None`` falls the rating tie-break back to ``default_rating`` for
    every voter). Returns a :class:`MatchAwards` per input match_id (each
    field null when that category is undecided; an all-null award for matches
    with no votes). Two queries regardless of match count, so it's safe to
    call from the feed / records hot paths instead of looping
    :func:`resolve_match_awards`.
    """
    if not match_seasons:
        return {}
    default_rating, min_total, min_winner = _award_settings()
    match_ids = list(match_seasons.keys())

    all_votes = (
        (await db.execute(select(InhouseMatchVote).where(InhouseMatchVote.match_id.in_(match_ids))))
        .scalars()
        .all()
    )
    votes_by_match: dict[int, list[InhouseMatchVote]] = defaultdict(list)
    for v in all_votes:
        votes_by_match[int(v.match_id)].append(v)

    # Voter ratings, loaded once per distinct season present (for the tie-break).
    voters_by_season: dict[int, set[int]] = defaultdict(set)
    for mid, votes in votes_by_match.items():
        season = match_seasons.get(mid)
        if season is None:
            continue
        for v in votes:
            voters_by_season[season].add(int(v.voter_steam_id))
    ratings_by_season: dict[int, dict[int, int]] = {}
    for season, voter_ids in voters_by_season.items():
        if not voter_ids:
            continue
        rows = (
            await db.execute(
                select(PlayerInhouseRating.player_steam_id, PlayerInhouseRating.rating).where(
                    PlayerInhouseRating.season_id == season,
                    PlayerInhouseRating.player_steam_id.in_(voter_ids),
                )
            )
        ).all()
        ratings_by_season[season] = {int(sid): int(r) for sid, r in rows}

    out: dict[int, MatchAwards] = {}
    for mid in match_ids:
        by_category, _ = _group_votes(votes_by_match.get(mid, []))
        season = match_seasons.get(mid)
        ratings = ratings_by_season.get(season, {}) if season is not None else {}
        resolved = awards.resolve_awards(
            by_category,
            ratings,
            default_rating=default_rating,
            min_total_votes=min_total,
            min_winner_votes=min_winner,
        )
        clown = resolved.get(CLOWN)
        mvp = resolved.get(MVP)
        out[mid] = MatchAwards(
            clown_steam_id=str(clown) if clown is not None else None,
            mvp_steam_id=str(mvp) if mvp is not None else None,
        )
    return out


def _tallies(votes_for_category: list[tuple[int, int]]) -> list[VoteTallyEntry]:
    voters_by_target: dict[int, list[int]] = {}
    for voter, target in votes_for_category:
        voters_by_target.setdefault(target, []).append(voter)
    entries = [
        VoteTallyEntry(
            target_steam_id=str(target),
            count=len(voters),
            voter_steam_ids=[str(v) for v in sorted(voters)],
        )
        for target, voters in voters_by_target.items()
    ]
    # Most votes first; stable secondary sort on target id keeps the order
    # deterministic across reloads.
    entries.sort(key=lambda e: (-e.count, e.target_steam_id))
    return entries


async def get_match_votes(
    db: AsyncSession,
    match_id: int,
    season_id: int | None,
    *,
    viewer_steam_id: int | None,
    viewer_is_friend: bool,
) -> MatchVotesRead:
    """Assemble the full voting state for one inhouse match."""
    default_rating, min_total, min_winner = _award_settings()
    votes = await _load_votes(db, match_id)
    by_category, voter_ids = _group_votes(votes)
    ratings = await _voter_ratings(db, season_id, voter_ids)
    resolved = awards.resolve_awards(
        by_category,
        ratings,
        default_rating=default_rating,
        min_total_votes=min_total,
        min_winner_votes=min_winner,
    )
    clown = resolved.get(CLOWN)
    mvp = resolved.get(MVP)

    participants = await _participant_ids(db, match_id)
    can_vote = viewer_steam_id is not None and viewer_is_friend and viewer_steam_id in participants

    my_clown: int | None = None
    my_mvp: int | None = None
    if viewer_steam_id is not None:
        for v in votes:
            if int(v.voter_steam_id) != viewer_steam_id:
                continue
            if v.category == CLOWN:
                my_clown = int(v.target_steam_id)
            elif v.category == MVP:
                my_mvp = int(v.target_steam_id)

    return MatchVotesRead(
        match_id=str(match_id),
        min_total_votes=min_total,
        min_winner_votes=min_winner,
        clown=_tallies(by_category.get(CLOWN, [])),
        mvp=_tallies(by_category.get(MVP, [])),
        awards=MatchAwards(
            clown_steam_id=str(clown) if clown is not None else None,
            mvp_steam_id=str(mvp) if mvp is not None else None,
        ),
        can_vote=can_vote,
        my_votes=MyVotes(
            clown_steam_id=str(my_clown) if my_clown is not None else None,
            mvp_steam_id=str(my_mvp) if my_mvp is not None else None,
        ),
    )


async def cast_vote(
    db: AsyncSession,
    *,
    match_id: int,
    voter_steam_id: int,
    category: str,
    target_steam_id: int | None,
) -> None:
    """Cast, change, or clear (``target_steam_id=None``) the voter's vote.

    Raises :class:`NotParticipantError` / :class:`InvalidTargetError` on an
    ineligible voter or target. Commits on success.
    """
    participants = await _participant_ids(db, match_id)
    if voter_steam_id not in participants:
        raise NotParticipantError("only players who played in this match can vote")

    if target_steam_id is None:
        await db.execute(
            delete(InhouseMatchVote).where(
                InhouseMatchVote.match_id == match_id,
                InhouseMatchVote.voter_steam_id == voter_steam_id,
                InhouseMatchVote.category == category,
            )
        )
        await db.commit()
        return

    if target_steam_id == voter_steam_id:
        raise InvalidTargetError("you cannot vote for yourself")
    if target_steam_id not in participants:
        raise InvalidTargetError("that player did not play in this match")

    now = _now()
    await db.execute(
        pg_insert(InhouseMatchVote)
        .values(
            match_id=match_id,
            voter_steam_id=voter_steam_id,
            category=category,
            target_steam_id=target_steam_id,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            constraint="uq_inhouse_match_votes_match_voter_category",
            set_={"target_steam_id": target_steam_id, "updated_at": now},
        )
    )
    # Reward voting — once per match per voter (idempotent), regardless of which
    # category they vote first. Same transaction so a credit failure rolls back
    # the vote too (the voter is a known participant, so it won't).
    s = get_settings()
    if s.economy_enabled and s.economy_vote_payout > 0:
        await credit(
            db,
            steam_id=voter_steam_id,
            amount=s.economy_vote_payout,
            reason="vote",
            match_id=match_id,
            ref_type="vote",
            ref_id=match_id,
            idempotency_key=f"vote:{match_id}:{voter_steam_id}",
            now=now,
        )
    await db.commit()
