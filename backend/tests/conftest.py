"""Shared pytest fixtures for the whole test tree.

Unit tests under ``tests/`` are pure-compute and do NOT require postgres.
The DB-setup fixture lives in ``tests/integration/conftest.py`` so only
the integration suite touches the database.

The ``DATABASE_URL`` rewrite at the top of this module still runs before
any ``app.*`` import so SQLAlchemy's engine in ``app.db`` is built
against the test URL — that protects the dev database when an
integration test does run.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Database isolation
# ---------------------------------------------------------------------------
# Force every test (when one does touch the DB) to talk to a separate
# database (default: ``clownify_test``) so ``pytest`` never trashes the
# dev database the running compose stack uses.
import os

_DEV_DEFAULT = "postgresql+psycopg://clownify:clownify@postgres:5432/clownify"
_TEST_DB_NAME = os.environ.get("TEST_DB_NAME", "clownify_test")
_runtime_url = os.environ.get("DATABASE_URL") or _DEV_DEFAULT
if not _runtime_url.rstrip("/").endswith(f"/{_TEST_DB_NAME}"):
    _base, _sep, _ = _runtime_url.rpartition("/")
    os.environ["DATABASE_URL"] = f"{_base}/{_TEST_DB_NAME}"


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
