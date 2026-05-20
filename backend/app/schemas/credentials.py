"""Schemas for credential operations (onboarding + self-service edit)."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator


# Premier auth codes look like ABCD-EFGHI-JKLM (4-5-4 uppercase alphanumeric).
# We're permissive on exact charset and let the GC reject malformed codes —
# but we DO require the dash-separated three-group shape so we catch
# obvious typos client-side.
_AUTH_CODE_RE = re.compile(r"^[A-Z0-9]{3,6}-[A-Z0-9]{3,6}-[A-Z0-9]{3,6}$")
# Share codes look like CSGO-AAaaB-BBccD-...-EEEEE (5 groups of 5).
# Alphabet is mixed-case + digits; we just check the structural shape here
# and let the share-code decoder reject any character not in the canonical
# 57-char alphabet at decode time.
_SHARE_CODE_RE = re.compile(r"^CSGO(?:-[A-Za-z0-9]{5}){5}$")


class CredentialsPayload(BaseModel):
    auth_code: str = Field(..., min_length=12, max_length=24)
    latest_share_code: str = Field(..., min_length=30, max_length=40)

    @field_validator("auth_code")
    @classmethod
    def _auth_code_shape(cls, v: str) -> str:
        v = v.strip().upper()
        if not _AUTH_CODE_RE.match(v):
            raise ValueError(
                "auth code must look like ABCD-EFGHI-JKLM "
                "(three uppercase alphanumeric groups separated by hyphens)"
            )
        return v

    @field_validator("latest_share_code")
    @classmethod
    def _share_code_shape(cls, v: str) -> str:
        # Share codes are case-sensitive: the alphabet mixes upper + lower
        # case letters with digits. Do NOT normalise case here.
        v = v.strip()
        if not _SHARE_CODE_RE.match(v):
            raise ValueError(
                "share code must look like CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE "
                "(five groups of five alphabet characters after the CSGO prefix)"
            )
        return v


__all__ = ["CredentialsPayload"]
