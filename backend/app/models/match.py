"""Match metadata + ingest/analysis state."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.match_status import AnalysisStatus, DownloadStatus


class Match(Base):
    __tablename__ = "matches"

    # Steam-issued match ID (uint64 in protocol; fits in BIGINT)
    steam_match_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    # CS share code as seen during ingest. Lets admin re-trigger gc-bridge
    # (for a fresh demo URL) on skipped matches that never got downloaded.
    share_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # premier / competitive / wingman / unknown — whatever gc-bridge reported.
    match_type: Mapped[str | None] = mapped_column(String(16), nullable=True)

    map: Mapped[str] = mapped_column(String(32), nullable=False)
    played_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_score_t: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_score_ct: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Lifecycle status. Allowed values live in ``models.match_status`` as
    # ``DownloadStatus`` / ``AnalysisStatus`` StrEnums; the DB column is a
    # plain ``VARCHAR(16)`` with a ``CHECK`` constraint enforcing the
    # enum membership at write time.
    download_status: Mapped[str] = mapped_column(
        String(16), default=DownloadStatus.PENDING.value, nullable=False
    )
    analysis_status: Mapped[str] = mapped_column(
        String(16), default=AnalysisStatus.PENDING.value, nullable=False
    )
    download_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    # Set when a worker claims the row to download (flips download_status
    # 'queued' → 'downloading'). The zombie sweep uses it as the liveness
    # marker to detect downloads that died mid-flight — a row stuck in
    # 'downloading' with download_started_at older than the threshold is
    # reset to 'queued'.
    download_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Set when a download successfully completes (status flips to 'complete').
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when a worker claims the row to parse (flips analysis_status
    # 'pending' → 'running'). Same liveness role as download_started_at for
    # the parse side of the pipeline.
    analysis_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    analysis_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
