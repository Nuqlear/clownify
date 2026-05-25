"""Pre-match entity for an inhouse league lobby.

Holds the draft (selected players, both teams), the matchzy match id and
server password, and lifecycle state. Linked 1:1 to ``matches`` once the
demo arrives (``match_id`` set + matches.match_type = "inhouse").

Single-concurrency invariant ("at most one inhouse lobby in flight") is
enforced by a partial unique index defined in the migration:

    CREATE UNIQUE INDEX inhouse_one_active_lobby
    ON inhouse_lobbies ((true))
    WHERE status IN ('pending', 'live');

Status transitions:

    pending ──series_start──▶ live ──series_end──▶ complete
       │                       │
       └────── cancel ─────────┴──▶ cancelled
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class InhouseLobbyStatus(StrEnum):
    PENDING = "pending"
    LIVE = "live"
    COMPLETE = "complete"
    CANCELLED = "cancelled"


class InhouseLobbyLaunchStatus(StrEnum):
    """Background-launch state for an inhouse lobby.

    The api route only inserts the row + ``launch_status='queued'`` and
    returns; the ``inhouse-worker`` Deployment drains the queue via a
    lease-based claim. ``in_progress`` rows whose ``launch_claimed_at``
    is older than the lease TTL are reclaimable by a fresh worker so a
    crashed launch resumes automatically.
    """

    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"


class InhouseLobbySelectionMode(StrEnum):
    """How the lobby's map is chosen.

    ``direct`` — admin picks the map at creation (the original flow).
    ``veto``   — team-alternating web bans (lower-avg-rating team first,
                 5 votes or admin force-end per step, last map standing).
    ``vote``   — all ten rostered players vote a map to play.
    """

    DIRECT = "direct"
    VETO = "veto"
    VOTE = "vote"


class InhouseLobbySelectionStatus(StrEnum):
    """Web map-selection state.

    ``direct`` lobbies are ``complete`` from the start. ``veto`` / ``vote``
    lobbies start ``in_progress`` and only flip to ``complete`` once a map
    is finalised — the worker claim query gates on this so a lobby never
    launches mid-vote (the matchzy config reads ``map`` which is NULL until
    selection finalises).
    """

    IN_PROGRESS = "in_progress"
    COMPLETE = "complete"


class InhouseLobby(Base):
    __tablename__ = "inhouse_lobbies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    season_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("inhouse_seasons.id", ondelete="RESTRICT"), nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(16), default=InhouseLobbyStatus.PENDING.value, nullable=False
    )
    # Nullable: ``veto`` / ``vote`` lobbies have no map until the web
    # selection finalises. ``direct`` lobbies set it at creation. Always
    # non-null by the time the launch worker claims the row (it gates on
    # ``selection_status='complete'``).
    map: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # ----- web map-selection state (veto / vote) -----
    # See InhouseLobbySelectionMode / InhouseLobbySelectionStatus. Defaults
    # keep the ``direct`` flow untouched: mode=direct, status=complete.
    selection_mode: Mapped[str] = mapped_column(
        String(16), default=InhouseLobbySelectionMode.DIRECT.value, nullable=False
    )
    selection_status: Mapped[str] = mapped_column(
        String(16), default=InhouseLobbySelectionStatus.COMPLETE.value, nullable=False
    )
    # Ordered list of banned maps (veto only); each entry is appended as a
    # ban step resolves. Remaining pool = map_pool − this. Empty for
    # direct / vote.
    veto_banned_maps: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), default=list, nullable=False
    )
    # Which team takes the first veto ban ('team_a' | 'team_b'), decided at
    # creation (lower average rating first, seeded coin-flip on tie). NULL
    # for direct / vote.
    veto_first_ban_team: Mapped[str | None] = mapped_column(String(8), nullable=True)

    # Team identity is positional (A on the left, B on the right). The
    # matchzy config + UI synthesize labels like "Team A"/"Team B" from
    # these arrays — no per-lobby naming is exposed.
    team_a_player_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), nullable=False)
    team_b_player_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), nullable=False)

    created_by_steam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("players.steam_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # The two gate columns for AND-of-both scale-down: whichever event
    # arrives second triggers the cs2-server scale-to-0 (see design D15).
    series_end_received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    demo_uploaded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Set when the demo upload lands; links this lobby to the parsed match row.
    match_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("matches.steam_match_id", ondelete="SET NULL"),
        nullable=True,
    )

    # matchzy-assigned id (UNIQUE so duplicate webhook posts can be detected).
    matchzy_matchid: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    # ----- background-launch state (drained by inhouse-worker) -----
    # See InhouseLobbyLaunchStatus + the lease-and-reclaim docstring on
    # ``app.workers.inhouse_worker``. ``launch_status`` defaults to
    # ``queued`` so a fresh INSERT immediately becomes claimable.
    launch_status: Mapped[str] = mapped_column(
        String(16), default=InhouseLobbyLaunchStatus.QUEUED.value, nullable=False
    )
    # Lease timestamp. The worker refreshes this periodically while a
    # claim is active; a claim is reclaimable once now() - claimed_at
    # exceeds the lease TTL (see settings.inhouse_launch_lease_ttl_seconds).
    launch_claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Bumped atomically on every claim. The claim query excludes rows at
    # the attempt cap so dead-lettered launches stop being retried.
    launch_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Last failure reason; surfaced in LobbyDetail so the admin can see
    # why a launch died without grepping worker logs.
    launch_error: Mapped[str | None] = mapped_column(Text, nullable=True)
