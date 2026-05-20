"""Fernet-based encryption for sensitive per-friend credentials.

Premier auth codes and the latest share codes never live in the DB in
cleartext. The encryption key is derived deterministically from `SECRET_KEY`
in the environment; rotating the key requires re-encrypting existing rows.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.settings import get_settings


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    key = get_settings().secret_key
    # Fernet expects 32 url-safe-base64-encoded bytes; we trust SECRET_KEY to be that.
    return Fernet(key.encode("ascii"))


def encrypt(plaintext: str) -> str:
    """Return a Fernet ciphertext (URL-safe base64) of the given plaintext."""
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt(ciphertext: str) -> str:
    """Return the plaintext of a Fernet ciphertext.

    Raises `InvalidToken` if the ciphertext is malformed, tampered with, or
    was produced with a different key (e.g. after `SECRET_KEY` rotation
    without re-encryption).
    """
    return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")


__all__ = ["encrypt", "decrypt", "InvalidToken"]
