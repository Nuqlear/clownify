"""Admin-role detection.

Admin is DB-backed (``players.is_admin``); the optional ``ADMIN_STEAMID`` env
var is a break-glass bootstrap admin that is always treated as admin. These
tests pin the string-safe env comparison and the OR semantics of
``player_is_admin`` so a future "smart" change can't sneak in subtle
type-coercion bugs (e.g. int vs string compare).
"""

from __future__ import annotations

import pytest

from app.auth import dependencies
from app.models.player import Player


def _set_bootstrap(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("ADMIN_STEAMID", value)
    from app import settings as settings_module

    settings_module.get_settings.cache_clear()


def test_bootstrap_admin_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_bootstrap(monkeypatch, "76561198000000000")
    assert dependencies.is_bootstrap_admin(76561198000000000) is True


def test_bootstrap_admin_does_not_match(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_bootstrap(monkeypatch, "76561198000000000")
    assert dependencies.is_bootstrap_admin(76561198999999999) is False


def test_bootstrap_admin_is_string_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    """SteamID arrives as an int (from OpenID parsing) and ADMIN_STEAMID is a
    string env var — the check must normalise both sides."""
    _set_bootstrap(monkeypatch, "76561198000000000")
    assert dependencies.is_bootstrap_admin(76561198000000000) is True


def test_bootstrap_admin_empty_env_means_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unset/empty ADMIN_STEAMID means there is no bootstrap admin."""
    _set_bootstrap(monkeypatch, "")
    assert dependencies.is_bootstrap_admin(76561198000000000) is False


def test_player_is_admin_uses_db_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_bootstrap(monkeypatch, "")  # no bootstrap; DB flag is the only signal
    assert dependencies.player_is_admin(Player(steam_id=42, is_admin=True)) is True
    assert dependencies.player_is_admin(Player(steam_id=43, is_admin=False)) is False


def test_player_is_admin_bootstrap_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """A player whose DB flag is False is still admin if it's the bootstrap id."""
    _set_bootstrap(monkeypatch, "76561198000000000")
    p = Player(steam_id=76561198000000000, is_admin=False)
    assert dependencies.player_is_admin(p) is True
