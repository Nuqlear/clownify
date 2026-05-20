"""Fernet round-trip + key-rotation behaviour."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet, InvalidToken

from app.auth import crypto


def test_round_trip() -> None:
    ct = crypto.encrypt("ABCD-EFGHI-JKLM")
    assert crypto.decrypt(ct) == "ABCD-EFGHI-JKLM"


def test_ciphertext_is_opaque() -> None:
    ct = crypto.encrypt("ABCD-EFGHI-JKLM")
    assert "ABCD" not in ct
    assert "JKLM" not in ct
    assert ct != "ABCD-EFGHI-JKLM"


def test_decrypt_with_wrong_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    ct = crypto.encrypt("hello")

    # Swap to a different SECRET_KEY and bust the Fernet cache.
    monkeypatch.setenv("SECRET_KEY", Fernet.generate_key().decode("ascii"))
    from app import settings as settings_module

    settings_module.get_settings.cache_clear()
    crypto._fernet.cache_clear()

    with pytest.raises(InvalidToken):
        crypto.decrypt(ct)


def test_two_encrypts_differ() -> None:
    # Fernet uses a random IV so successive ciphertexts of the same plaintext
    # don't match — important so a DB dump doesn't reveal which players share
    # the same code by accident.
    a = crypto.encrypt("ABCD-EFGHI-JKLM")
    b = crypto.encrypt("ABCD-EFGHI-JKLM")
    assert a != b
