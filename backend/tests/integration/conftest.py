"""Shared fixtures for integration tests that hit the real Postgres."""

from __future__ import annotations

import os
from pathlib import Path
from typing import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import delete

from app.db import async_session_maker
from app.models.balance_ledger import BalanceLedger
from app.models.case_open import CaseOpen
from app.models.config import ConfigEntry
from app.models.credentials import PlayerCredentials
from app.models.event import Damage, Flash, Footstep, Grenade, Inferno, Kill, Shot, Smoke
from app.models.highlight import HighlightCandidate
from app.models.inhouse_award_settlement import InhouseAwardSettlement
from app.models.inhouse_lobby import InhouseLobby
from app.models.inhouse_lobby_map_vote import InhouseLobbyMapVote
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.player_balance import PlayerBalance
from app.models.player_inhouse_rating import PlayerInhouseRating
from app.models.player_loadout import PlayerLoadout
from app.models.player_skin import PlayerSkin
from app.models.poll_log import PollLog
from app.models.round import Round
from app.models.session import Session as SessionModel
from app.models.skin_case import SkinCase, SkinCaseItem
from app.models.skin_catalog import SkinCatalog
from app.models.skin_upgrade_attempt import SkinUpgradeAttempt
from app.models.stats import MatchPlayerStats
from app.models.tick import TickSnapshot


# Match IDs assigned to integration tests. They live in a high range so they
# can't collide with real Steam-issued match IDs.
TEST_MATCH_ID_BASE = 9_900_000_000_000_000


@pytest.fixture(scope="session", autouse=True)
def _prepare_test_db() -> None:
    """Create the test database if missing and run Alembic to head.

    Scoped to the ``integration/`` subtree so unit tests never trigger a
    postgres connection. Runs once per pytest session; we keep the schema
    around between runs so only new migrations apply.
    """
    import psycopg
    from alembic import command
    from alembic.config import Config

    async_url = os.environ["DATABASE_URL"]
    sync_url = async_url.replace("postgresql+psycopg://", "postgresql://")
    admin_url, _, db_name = sync_url.rpartition("/")
    admin_url = f"{admin_url}/postgres"

    with psycopg.connect(admin_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
            if cur.fetchone() is None:
                # quoted ident — safe because db_name comes from env, not user input
                cur.execute(f'CREATE DATABASE "{db_name}"')

    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    cfg = Config(str(alembic_ini))
    command.upgrade(cfg, "head")


@pytest_asyncio.fixture
async def clean_db() -> AsyncIterator[None]:
    """Wipe every match/player/event row before AND after the test.

    Integration tests share one postgres instance; this fixture keeps them
    isolated by truncating in a deterministic order that respects FK
    constraints (events / stats / highlights first, then matches and
    players).
    """
    await _truncate_everything()
    yield
    await _truncate_everything()


async def _truncate_everything() -> None:
    async with async_session_maker() as db:
        # Order matters: dependent tables first.
        for model in (
            HighlightCandidate,
            MatchPlayerStats,
            TickSnapshot,
            Footstep,
            Shot,
            Flash,
            Inferno,
            Smoke,
            Grenade,
            Damage,
            Kill,
            Round,
            MatchPlayer,
            InhouseRatingHistory,
            InhouseLobbyMapVote,
            InhouseLobby,
            PlayerInhouseRating,
            InhouseSeason,
            # Skin economy: dependents before the catalog/cases they reference,
            # and before matches/players.
            PlayerLoadout,
            CaseOpen,
            SkinUpgradeAttempt,
            PlayerSkin,
            SkinCaseItem,
            SkinCase,
            SkinCatalog,
            BalanceLedger,
            PlayerBalance,
            InhouseAwardSettlement,
            Match,
            SessionModel,
            PollLog,
            PlayerCredentials,
            Player,
            ConfigEntry,
        ):
            await db.execute(delete(model))
        await db.commit()


@pytest.fixture(autouse=True)
def _stub_stage_demo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Bypass S3 in integration tests.

    `parser_worker._stage_demo` normally streams the demo from S3 to a
    tempfile. Most tests monkey-patch `parse_demo` to skip the file read
    entirely, so any empty path works. The real-demo test overrides this
    fixture to return the actual fixture path.
    """
    from app.workers import parser_worker

    fake = tmp_path / "fake.dem"
    fake.write_bytes(b"")

    async def _fake_stage(match_id: int) -> str:
        return str(fake)

    monkeypatch.setattr(parser_worker, "_stage_demo", _fake_stage)


@pytest.fixture
def fixture_demo_path() -> Path:
    """Path to a real CS2 demo for end-to-end parsing tests.

    Returns the path if it exists; otherwise the test that depends on this
    fixture is skipped. To set up a fixture:

        # Drop any small CS2 .dem file here:
        backend/tests/fixtures/sample.dem

    A README in backend/tests/fixtures/ explains where to get one.
    """
    path = Path(__file__).parent.parent / "fixtures" / "sample.dem"
    if not path.exists():
        pytest.skip(
            f"No fixture demo at {path}. Drop a CS2 .dem file there to "
            "run the full real-demo integration test. See "
            "backend/tests/fixtures/README.md."
        )
    return path
