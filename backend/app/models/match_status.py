"""Lifecycle status enums for the ``matches`` row.

Both columns are ``VARCHAR(16)`` in Postgres and a ``StrEnum`` here. The
StrEnum's value compares equal to the raw string, so existing SQL writes
(`Match.download_status = "queued"`) keep working — but new code should
use the enum member for type-checked usage at every call site.

A DB-level ``CHECK`` constraint enforces the allowed values from the
Alembic migration that introduced these enums; see
``alembic/versions/*_status_check_constraints.py``.

State transitions (informal):

* ``DownloadStatus``::

    queued ──claim──▶ downloading ──ok──▶ complete
       ▲                  │
       │                  └──fail──▶ failed
       │
    skipped ─admin (promote)→ queued
    cancelled (rejected by INGEST_PREMIER_ONLY filter; terminal)
    pending (initial default — rows in this state shouldn't appear in
             practice; the ingest path always promotes new rows
             immediately to either ``skipped`` or ``queued``)

* ``AnalysisStatus``::

    pending ──claim──▶ running ──ok──▶ complete
       ▲                 │
       │                 └──fail──▶ failed
       │
    skipped ─admin (promote)→ pending
    cancelled (terminal — match rejected by Premier filter)
"""

from __future__ import annotations

from enum import StrEnum


class DownloadStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    COMPLETE = "complete"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class AnalysisStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETE = "complete"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


# Sets used by the admin promote-to-parse flow (when a download row in
# any of these terminal/non-active states should be flipped back to
# ``queued`` to re-attempt the full pipeline).
REQUEUEABLE_DOWNLOAD_STATES: frozenset[DownloadStatus] = frozenset(
    {
        DownloadStatus.SKIPPED,
        DownloadStatus.CANCELLED,
        DownloadStatus.FAILED,
    }
)


__all__ = [
    "AnalysisStatus",
    "DownloadStatus",
    "REQUEUEABLE_DOWNLOAD_STATES",
]
