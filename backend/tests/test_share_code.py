"""Share-code encode/decode round-trip and edge cases."""

from __future__ import annotations

import pytest

from app.ingest import share_code as sc


def test_round_trip_random_values() -> None:
    # Random-ish but reproducible triples covering the legal value space.
    cases = [
        (0, 0, 0),
        (1, 1, 1),
        (2**63 - 1, 2**63 - 1, 0xFFFF),
        (123456789, 987654321, 42),
        (0xDEADBEEFCAFEBABE, 0xFEEDFACE12345678, 0xABCD),
    ]
    for match_id, outcome_id, token in cases:
        encoded = sc.encode(match_id, outcome_id, token)
        decoded = sc.decode(encoded)
        assert decoded.match_id == match_id
        assert decoded.outcome_id == outcome_id
        assert decoded.token == token


def test_encoded_format() -> None:
    code = sc.encode(1, 2, 3)
    assert code.startswith("CSGO-")
    parts = code[5:].split("-")
    assert len(parts) == 5
    assert all(len(p) == 5 for p in parts)


def test_decode_strips_prefix() -> None:
    """Decode tolerates the bare body without the CSGO- prefix."""
    original = sc.encode(42, 100, 7)
    munged = original[5:]  # strip "CSGO-" only — case must be preserved
    decoded = sc.decode(munged)
    assert decoded.match_id == 42
    assert decoded.outcome_id == 100
    assert decoded.token == 7


def test_csgo_prefix_must_be_uppercase() -> None:
    """The CSGO- prefix isn't part of the alphabet — it must match exactly."""
    encoded = sc.encode(1, 2, 3)
    body = encoded[5:]  # the "AAAAA-BBBBB-..." part
    with pytest.raises(sc.ShareCodeError):
        sc.decode("csgo-" + body)


def test_decode_rejects_wrong_length() -> None:
    with pytest.raises(sc.ShareCodeError):
        sc.decode("CSGO-AAAAA-BBBBB-CCCCC-DDDDD")  # only 4 groups


def test_decode_rejects_invalid_char() -> None:
    with pytest.raises(sc.ShareCodeError):
        sc.decode("CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEE!")
