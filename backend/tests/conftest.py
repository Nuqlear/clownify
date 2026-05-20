"""Shared pytest fixtures.

We deliberately keep tests synchronous-friendly where possible — the unit
tests here cover pure logic (OpenID URL building, Fernet round-trip,
admin-role detection) that doesn't need a DB. DB-backed tests live in later
chunks once the parser worker is in place.
"""

from __future__ import annotations

import os

import pytest
from cryptography.fernet import Fernet


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide a minimal valid environment for tests.

    The Settings model fails fast on missing env vars; tests that touch it
    inherit these. Individual tests can monkeypatch to override.
    """
    # Generate a fresh Fernet key per test session so tests are hermetic.
    fresh_key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("SECRET_KEY", fresh_key)
    monkeypatch.setenv("ADMIN_STEAMID", "76561198000000000")
    monkeypatch.setenv("STEAM_WEB_API_KEY", "test-key")
    monkeypatch.setenv("STEAM_BOT_USERNAME", "test-bot")
    monkeypatch.setenv("STEAM_BOT_PASSWORD", "test-password")
    monkeypatch.setenv("STEAM_BOT_SHARED_SECRET", "test-shared-secret")
    monkeypatch.setenv("APP_BASE_URL", "http://localhost:5173")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://test:test@localhost:1/test")
    monkeypatch.setenv("GC_BRIDGE_URL", "http://gc-bridge:9001")

    # Wipe Settings + Fernet lru caches so a fresh env is picked up per test.
    from app import settings as settings_module
    from app.auth import crypto as crypto_module

    settings_module.get_settings.cache_clear()
    crypto_module._fernet.cache_clear()
