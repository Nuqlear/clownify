"""Onboarding payload validation.

Tests live here (rather than next to the schema) so failed validations show
up in the same test run as the rest of the auth flow.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.credentials import CredentialsPayload


def test_auth_code_uppercases_share_code_preserves_case() -> None:
    """Auth codes are uppercase-only; share codes are case-sensitive."""
    p = CredentialsPayload(
        auth_code="abcd-efghi-jklm",
        latest_share_code="CSGO-AaBbC-DdEeF-GhHjK-MmNoP-QqRrS",
    )
    assert p.auth_code == "ABCD-EFGHI-JKLM"
    # Case preserved exactly as user pasted it.
    assert p.latest_share_code == "CSGO-AaBbC-DdEeF-GhHjK-MmNoP-QqRrS"


def test_rejects_auth_code_without_hyphens() -> None:
    with pytest.raises(ValidationError):
        CredentialsPayload(
            auth_code="ABCDEFGHIJKLM",
            latest_share_code="CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
        )


def test_rejects_share_code_with_wrong_prefix() -> None:
    with pytest.raises(ValidationError):
        CredentialsPayload(
            auth_code="ABCD-EFGHI-JKLM",
            latest_share_code="NOPE-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
        )


def test_rejects_share_code_with_wrong_group_count() -> None:
    with pytest.raises(ValidationError):
        CredentialsPayload(
            auth_code="ABCD-EFGHI-JKLM",
            latest_share_code="CSGO-AAAAA-BBBBB-CCCCC-DDDDD",
        )
