"""Shared pytest fixtures.

This module is imported by pytest *before* any test file, so the
``DATABASE_URL`` rewrite at the top runs before ``app.db`` (and therefore
before SQLAlchemy creates an engine). Tests bound to the dev compose stack
would otherwise share the dev database and clobber it on every run.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Database isolation
# ---------------------------------------------------------------------------
# Force every test to talk to a separate database (default: ``clownify_test``)
# so ``pytest`` never trashes the dev database the running compose stack uses.
# Doing this at module-import time, before any ``app.*`` import below,
# guarantees SQLAlchemy's engine in ``app.db`` is built against the test URL.
import os

_DEV_DEFAULT = "postgresql+psycopg://clownify:clownify@postgres:5432/clownify"
_TEST_DB_NAME = os.environ.get("TEST_DB_NAME", "clownify_test")
_runtime_url = os.environ.get("DATABASE_URL") or _DEV_DEFAULT
if not _runtime_url.rstrip("/").endswith(f"/{_TEST_DB_NAME}"):
    _base, _sep, _ = _runtime_url.rpartition("/")
    os.environ["DATABASE_URL"] = f"{_base}/{_TEST_DB_NAME}"


from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402


# Settings() fails fast on missing required secrets. Some test modules
# import `app.db` (directly or transitively) at module level, which
# instantiates Settings during pytest *collection* — before any fixture
# runs. Seed placeholder values here so collection succeeds; the `_env`
# autouse fixture below then monkeypatches the same keys per-test so
# individual tests can override and the cache is reset cleanly.
os.environ.setdefault("SECRET_KEY", Fernet.generate_key().decode("ascii"))
os.environ.setdefault("ADMIN_STEAMID", "76561198000000000")
os.environ.setdefault("STEAM_WEB_API_KEY", "test-key")
os.environ.setdefault("STEAM_BOT_USERNAME", "test-bot")
os.environ.setdefault("STEAM_BOT_PASSWORD", "test-password")
os.environ.setdefault("STEAM_BOT_SHARED_SECRET", "test-shared-secret")
os.environ.setdefault("APP_BASE_URL", "http://localhost:5173")
os.environ.setdefault("GC_BRIDGE_URL", "http://gc-bridge:9001")


@pytest.fixture(scope="session", autouse=True)
def _prepare_test_db() -> None:
    """Create the test database if missing and run Alembic to head.

    Runs once per pytest session. Dropping is intentionally out of scope:
    we keep the schema around so subsequent runs are fast (only new
    migrations apply).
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

    alembic_ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    cfg = Config(str(alembic_ini))
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide a minimal valid environment for tests.

    The Settings model fails fast on missing env vars; tests that touch it
    inherit these. Individual tests can monkeypatch to override.
    """
    fresh_key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("SECRET_KEY", fresh_key)
    monkeypatch.setenv("ADMIN_STEAMID", "76561198000000000")
    monkeypatch.setenv("STEAM_WEB_API_KEY", "test-key")
    monkeypatch.setenv("STEAM_BOT_USERNAME", "test-bot")
    monkeypatch.setenv("STEAM_BOT_PASSWORD", "test-password")
    monkeypatch.setenv("STEAM_BOT_SHARED_SECRET", "test-shared-secret")
    monkeypatch.setenv("APP_BASE_URL", "http://localhost:5173")
    # Keep DATABASE_URL pointing at the test DB (see top-of-file rewrite) so
    # any cache_clear() pickup uses the same database as the live engine.
    monkeypatch.setenv("DATABASE_URL", os.environ["DATABASE_URL"])
    monkeypatch.setenv("GC_BRIDGE_URL", "http://gc-bridge:9001")

    # Wipe Settings + Fernet lru caches so a fresh env is picked up per test.
    from app import settings as settings_module
    from app.auth import crypto as crypto_module

    settings_module.get_settings.cache_clear()
    crypto_module._fernet.cache_clear()
