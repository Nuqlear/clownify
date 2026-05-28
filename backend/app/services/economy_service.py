"""Earn orchestration: credit balances from inhouse results.

Two earn sources, both idempotent (the heavy lifting is in
``balance_service`` — these just decide who gets paid and how much):

* **Win / draw** — credited right after the post-parse ELO update in
  ``parser_worker``. The winning team is derived from the same
  team-identity scores rating uses (``rating_service._team_identity_scores``).
  Keyed ``match:{match_id}:{steam_id}:{win|draw}``.

* **Crown / clown** — credited once, at *settlement*. Awards are derived
  live from votes (``app.inhouse.awards``) and can flip as votes arrive, so
  paying eagerly would chase a moving target. ``settle_inhouse_awards``
  freezes a match's awards into ``inhouse_award_settlement`` and credits
  keyed ``award:{match_id}:{crown|clown}``. Auto-settlement waits until both
  categories reach quorum AND ``INHOUSE_AWARD_SETTLE_WINDOW_SECONDS`` has
  elapsed since the match; an admin can force-settle earlier. The "crown"
  is the ``mvp`` vote category (the positive award).

Every function owns its commit and never raises into the parse/launch
loops — callers wrap them in log-and-continue.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import exists, not_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inhouse_award_settlement import InhouseAwardSettlement
from app.models.inhouse_lobby import InhouseLobby
from app.models.match import Match
from app.services.balance_service import credit
from app.services.match_votes import match_season_id, resolve_match_awards
from app.services.rating_service import _team_identity_scores
from app.settings import get_settings

log = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def credit_balance_for_inhouse_match(db: AsyncSession, *, match_id: int) -> bool:
    """Credit the win (or draw) payout for a parsed inhouse match.

    Idempotent per ``(match_id, steam_id, reason)``. Returns ``True`` if any
    credit was applied this call. No-op (returns ``False``) when the economy
    is disabled, the match has no linked lobby, or the winner can't be
    determined. Commits.
    """
    s = get_settings()
    if not s.economy_enabled:
        return False

    lobby = (
        await db.execute(select(InhouseLobby).where(InhouseLobby.match_id == match_id))
    ).scalar_one_or_none()
    if lobby is None:
        return False

    match = await db.get(Match, match_id)
    if match is None or match.final_score_t is None or match.final_score_ct is None:
        return False

    team_a = list(lobby.team_a_player_ids)
    team_b = list(lobby.team_b_player_ids)
    scores = await _team_identity_scores(
        db,
        match_id=match_id,
        team_a_ids=team_a,
        team_b_ids=team_b,
        total_rounds=match.final_score_t + match.final_score_ct,
    )
    if scores is None:
        return False
    score_a, score_b = scores

    now = _now()
    applied = False
    if score_a == score_b:
        if s.economy_draw_payout > 0:
            for sid in team_a + team_b:
                applied |= await credit(
                    db,
                    steam_id=sid,
                    amount=s.economy_draw_payout,
                    reason="draw",
                    match_id=match_id,
                    ref_type="match",
                    ref_id=match_id,
                    idempotency_key=f"match:{match_id}:{sid}:draw",
                    now=now,
                )
    elif s.economy_win_payout > 0:
        winners = team_a if score_a > score_b else team_b
        for sid in winners:
            applied |= await credit(
                db,
                steam_id=sid,
                amount=s.economy_win_payout,
                reason="win",
                match_id=match_id,
                ref_type="match",
                ref_id=match_id,
                idempotency_key=f"match:{match_id}:{sid}:win",
                now=now,
            )

    await db.commit()
    return applied


async def settle_inhouse_awards(db: AsyncSession, *, match_id: int, force: bool = False) -> bool:
    """Freeze + credit a match's crown/clown awards exactly once.

    Returns ``True`` if the match was settled this call, ``False`` if it was
    already settled or isn't eligible yet. ``force=True`` (admin) bypasses the
    quorum + window gates and settles whatever the awards currently resolve
    to (possibly nobody). Commits.
    """
    s = get_settings()
    now = _now()

    if (await db.get(InhouseAwardSettlement, match_id)) is not None:
        return False
    match = await db.get(Match, match_id)
    if match is None:
        return False

    season_id = await match_season_id(db, match_id)
    awards = await resolve_match_awards(db, match_id, season_id)
    crown = int(awards.mvp_steam_id) if awards.mvp_steam_id is not None else None
    clown = int(awards.clown_steam_id) if awards.clown_steam_id is not None else None

    if not force:
        window = timedelta(seconds=s.inhouse_award_settle_window_seconds)
        if match.played_at + window > now:
            return False
        # Auto-settle only once both categories have crowned someone.
        if crown is None or clown is None:
            return False

    # Freeze first; the idempotent insert is the race guard. If another caller
    # beat us to it, bail out before crediting.
    ins = await db.execute(
        pg_insert(InhouseAwardSettlement)
        .values(match_id=match_id, settled_at=now, crown_steam_id=crown, clown_steam_id=clown)
        .on_conflict_do_nothing(index_elements=[InhouseAwardSettlement.match_id])
        .returning(InhouseAwardSettlement.match_id)
    )
    if ins.scalar_one_or_none() is None:
        await db.rollback()
        return False

    if s.economy_enabled:
        if crown is not None and s.economy_crown_payout > 0:
            await credit(
                db,
                steam_id=crown,
                amount=s.economy_crown_payout,
                reason="crown",
                match_id=match_id,
                ref_type="award",
                ref_id=match_id,
                idempotency_key=f"award:{match_id}:crown",
                now=now,
            )
        if clown is not None and s.economy_clown_payout > 0:
            await credit(
                db,
                steam_id=clown,
                amount=s.economy_clown_payout,
                reason="clown",
                match_id=match_id,
                ref_type="award",
                ref_id=match_id,
                idempotency_key=f"award:{match_id}:clown",
                now=now,
            )

    await db.commit()
    log.info(
        "inhouse awards settled: match=%s crown=%s clown=%s (force=%s)",
        match_id,
        crown,
        clown,
        force,
    )
    return True


async def sweep_due_award_settlements(db: AsyncSession, *, limit: int = 50) -> int:
    """Auto-settle inhouse matches whose settle window has elapsed.

    Candidate = ``match_type='inhouse'`` matches older than the settle window
    with no settlement row yet. Each candidate runs through
    ``settle_inhouse_awards`` (which re-checks quorum); returns the count
    actually settled. Cheap enough to run on the inhouse-worker's idle tick.
    """
    s = get_settings()
    cutoff = _now() - timedelta(seconds=s.inhouse_award_settle_window_seconds)
    stmt = (
        select(Match.steam_match_id)
        .where(
            Match.match_type == "inhouse",
            Match.played_at <= cutoff,
            not_(exists().where(InhouseAwardSettlement.match_id == Match.steam_match_id)),
        )
        .limit(limit)
    )
    candidate_ids = [int(mid) for (mid,) in (await db.execute(stmt)).all()]

    settled = 0
    for match_id in candidate_ids:
        if await settle_inhouse_awards(db, match_id=match_id, force=False):
            settled += 1
    return settled


__all__ = [
    "credit_balance_for_inhouse_match",
    "settle_inhouse_awards",
    "sweep_due_award_settlements",
]
