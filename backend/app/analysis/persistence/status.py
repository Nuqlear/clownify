"""Match lifecycle terminal-state flips called from parser-worker's error path."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.match import Match
from app.models.match_status import AnalysisStatus, DownloadStatus


async def mark_failed(db: AsyncSession, match_id: int, error: str) -> None:
    """Flip a match to ``analysis_status='failed'`` with the error message captured."""
    match = await db.get(Match, match_id)
    if match is None:
        return
    match.analysis_status = AnalysisStatus.FAILED
    match.error_message = error[:1024]
    await db.commit()


async def mark_cancelled(
    db: AsyncSession, match_id: int, *, match_type: str | None
) -> None:
    """Terminal state for matches rejected by ``INGEST_PREMIER_ONLY``.

    Both download and analysis statuses flip to ``'cancelled'`` because the
    demo file gets deleted from S3 in the same step. The refined
    ``match_type`` (e.g. ``'competitive'``) is recorded so admin can still
    see why the match was dropped.
    """
    match = await db.get(Match, match_id)
    if match is None:
        return
    match.download_status = DownloadStatus.CANCELLED
    match.analysis_status = AnalysisStatus.CANCELLED
    match.analysis_completed_at = datetime.now(timezone.utc)
    if match_type is not None:
        match.match_type = match_type
    match.error_message = None
    await db.commit()


__all__ = ["mark_cancelled", "mark_failed"]
