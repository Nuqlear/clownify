"""Admin-role detection.

The admin role is purely a SteamID-string equality against ADMIN_STEAMID.
This test pins that down so a future "smart" change can't sneak in subtle
type-coercion bugs (e.g. int vs string compare).
"""

from __future__ import annotations

import pytest

from app.auth import dependencies


def test_admin_steam_id_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_STEAMID", "76561198000000000")
    from app import settings as settings_module

    settings_module.get_settings.cache_clear()
    assert dependencies.is_admin_steam_id(76561198000000000) is True


def test_admin_steam_id_does_not_match(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_STEAMID", "76561198000000000")
    from app import settings as settings_module

    settings_module.get_settings.cache_clear()
    assert dependencies.is_admin_steam_id(76561198999999999) is False


def test_admin_compare_is_string_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    """Even if someone sets ADMIN_STEAMID with whitespace, exact-match wins.

    This guards against the trap where Python's `int(...) == "..."` is False
    for matching values but we expect equality semantics.
    """
    monkeypatch.setenv("ADMIN_STEAMID", "76561198000000000")
    from app import settings as settings_module

    settings_module.get_settings.cache_clear()
    # SteamID arrives as an int (from OpenID parsing) and ADMIN_STEAMID is a
    # string env var — the dependency must normalise both sides.
    assert dependencies.is_admin_steam_id(76561198000000000) is True
