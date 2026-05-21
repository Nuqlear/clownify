"""Per-friend summary card for ``/api/players``.

One row per registered friend with the high-signal aggregates (matches
played, win %, rating, ADR, KAST, HS%). Always all-time — the unified
``/api/players`` page leaves the window filter to the leaderboard /
profile pages.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.stats import MatchPlayerStats
from app.schemas.players import PlayerSummary
from app.services._sqlx import losses_sum_expr, win_expr, wins_sum_expr


async def get_players_summary_list(db: AsyncSession) -> list[PlayerSummary]:
    """Per-friend summary card. Returns all-time aggregates, not windowed."""
    win = win_expr()
    matches_count = func.count(func.distinct(Match.steam_match_id))
    wins_sum = wins_sum_expr(win)
    losses_sum = losses_sum_expr(win)

    stmt = (
        select(
            Player.steam_id,
            Player.display_name,
            Player.alias,
            Player.avatar_url,
            matches_count.label("matches_played"),
            wins_sum.label("wins"),
            losses_sum.label("losses"),
            func.avg(MatchPlayerStats.rating_hltv).label("rating_hltv"),
            func.avg(MatchPlayerStats.adr).label("adr"),
            func.avg(MatchPlayerStats.kast_percent).label("kast_percent"),
            func.avg(MatchPlayerStats.headshot_percent).label("headshot_percent"),
        )
        .select_from(Player)
        .outerjoin(MatchPlayer, MatchPlayer.steam_id == Player.steam_id)
        .outerjoin(Match, Match.steam_match_id == MatchPlayer.match_id)
        .outerjoin(
            MatchPlayerStats,
            (MatchPlayerStats.match_id == MatchPlayer.match_id)
            & (MatchPlayerStats.steam_id == MatchPlayer.steam_id),
        )
        .where(Player.is_friend.is_(True))
        .group_by(Player.steam_id)
        .order_by(Player.display_name.nulls_last(), Player.steam_id)
    )
    rows = (await db.execute(stmt)).all()
    out: list[PlayerSummary] = []
    for r in rows:
        wins = r.wins or 0
        decided = (r.wins or 0) + (r.losses or 0)
        out.append(
            PlayerSummary(
                steam_id=str(r.steam_id),
                display_name=r.display_name,
                alias=r.alias,
                avatar_url=r.avatar_url,
                matches_played=int(r.matches_played or 0),
                win_percent=(wins / decided * 100.0) if decided else None,
                rating_hltv=r.rating_hltv,
                adr=r.adr,
                kast_percent=r.kast_percent,
                headshot_percent=r.headshot_percent,
            )
        )
    return out


__all__ = ["get_players_summary_list"]
