"""CS share-code encode/decode.

A CS Premier/MM share code packs three integers into a printable string:

  * ``match_id``   uint64 — unique match identifier issued by Valve
  * ``outcome_id`` uint64 — opaque id used together with match_id when
                            requesting full match info via the GC
  * ``token``      uint16 — additional token

The encoding is a base-57 string over a fixed alphabet, reversed and big-
endian. The format is well documented in the community (e.g. node-globaloffensive,
csgo-sharecode); this is a clean-room Python port.

We use it for two things:

  * Decoding the friend's "latest share code" so we can hand the GC the
    `(match_id, outcome_id, token)` triple to request the next match in the
    chain.
  * Encoding the GC's response (which comes back as the triple again) into
    a printable share code that we can persist as `latest_share_code` for
    the next poll.
"""

from __future__ import annotations

from dataclasses import dataclass

# The canonical CS share-code alphabet excludes characters that are easily
# confused: uppercase I, lowercase g and l, and digits 0 and 1. Total 57.
# Reference: akiver/csgo-sharecode.
_ALPHABET = "ABCDEFGHJKLMNOPQRSTUVWXYZabcdefhijkmnopqrstuvwxyz23456789"
assert len(_ALPHABET) == 57, f"alphabet length is {len(_ALPHABET)}, expected 57"

_DIGITS = {c: i for i, c in enumerate(_ALPHABET)}


class ShareCodeError(ValueError):
    """Raised when a string isn't a valid share code."""


@dataclass(frozen=True)
class ShareCode:
    match_id: int
    outcome_id: int
    token: int

    def encode(self) -> str:
        """Return the canonical CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX string.

        The alphabet is case-sensitive (mixed upper + lower + digits, 57 chars).
        """
        big = (self.token & 0xFFFF) << 128
        big |= (self.outcome_id & 0xFFFFFFFFFFFFFFFF) << 64
        big |= self.match_id & 0xFFFFFFFFFFFFFFFF

        # The byte-order flip mirrors the LE-pack→BE-bigint convention used
        # by Valve / akiver. Without it our round-trip would still work but
        # we'd never match a real share code.
        raw = big.to_bytes(18, "little")
        big_be = int.from_bytes(raw, "big")

        # base-57 digits, least-significant first
        digits: list[str] = []
        for _ in range(25):
            big_be, rem = divmod(big_be, 57)
            digits.append(_ALPHABET[rem])
        # Share codes are written most-significant-first (left to right), so
        # reverse before grouping.
        digits.reverse()

        joined = "".join(digits)
        groups = [joined[i : i + 5] for i in range(0, 25, 5)]
        return "CSGO-" + "-".join(groups)


def decode(share_code: str) -> ShareCode:
    """Parse a share code into (match_id, outcome_id, token).

    Share codes are case-sensitive — don't normalise case here.
    """
    s = share_code.strip()
    if s.startswith("CSGO-"):
        s = s[5:]
    s = s.replace("-", "")
    if len(s) != 25:
        raise ShareCodeError(f"expected 25 alphabet chars after stripping, got {len(s)}")

    big_be = 0
    for ch in s:
        try:
            big_be = big_be * 57 + _DIGITS[ch]
        except KeyError as e:
            raise ShareCodeError(f"invalid alphabet character {ch!r}") from e

    # Convert big-endian back to little-endian to mirror encode().
    raw = big_be.to_bytes(18, "big")
    big = int.from_bytes(raw, "little")

    match_id = big & 0xFFFFFFFFFFFFFFFF
    outcome_id = (big >> 64) & 0xFFFFFFFFFFFFFFFF
    token = (big >> 128) & 0xFFFF
    return ShareCode(match_id=match_id, outcome_id=outcome_id, token=token)


def encode(match_id: int, outcome_id: int, token: int) -> str:
    return ShareCode(match_id=match_id, outcome_id=outcome_id, token=token).encode()


__all__ = ["ShareCode", "ShareCodeError", "decode", "encode"]
