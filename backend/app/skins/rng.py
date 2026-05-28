"""Server-authoritative, auditable RNG for skin grants and gambling.

A draw is fully reproducible from ``(server_seed, nonce)``: HMAC-SHA256 the
nonce under the seed, take 52 bits as a float in ``[0, 1)``. We publish
``seed_hash = sha256(server_seed)`` up front and store the seed + nonce after,
so a player can later verify a draw wasn't altered (short of full client-seed
provable fairness — design D-OQ5).

One open / upgrade consumes a few consecutive nonces off the same seed:
nonce 0 picks the item, nonce 1 rolls wear, nonce 2 rolls the pattern seed.

Pure functions; no I/O, no DB.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import TypeVar

T = TypeVar("T")

_MAX_PATTERN_SEED = 1000


def new_server_seed() -> str:
    """A fresh 128-bit server seed as 32 hex chars."""
    return secrets.token_hex(16)


def seed_hash(server_seed: str) -> str:
    """The pre-publishable commitment to a server seed."""
    return hashlib.sha256(server_seed.encode("ascii")).hexdigest()


def roll_float(server_seed: str, nonce: int) -> float:
    """Deterministic float in ``[0, 1)`` from ``(server_seed, nonce)``."""
    digest = hmac.new(
        server_seed.encode("ascii"), str(nonce).encode("ascii"), hashlib.sha256
    ).hexdigest()
    return int(digest[:13], 16) / float(1 << 52)


def weighted_pick(items: list[tuple[T, int]], r: float) -> T:
    """Pick one item by relative weight, using ``r`` in ``[0, 1)``.

    ``items`` is ``[(value, weight), ...]`` with positive weights. Stable:
    the same ``r`` always yields the same pick for a given ordered list.
    """
    if not items:
        raise ValueError("weighted_pick needs at least one item")
    total = sum(w for _, w in items)
    if total <= 0:
        raise ValueError("weighted_pick needs a positive total weight")
    threshold = r * total
    acc = 0
    for value, weight in items:
        acc += weight
        if threshold < acc:
            return value
    return items[-1][0]


def roll_wear(min_float: float, max_float: float, r: float) -> float:
    """Wear value in ``[min_float, max_float]`` from ``r`` in ``[0, 1)``."""
    lo, hi = (min_float, max_float) if min_float <= max_float else (max_float, min_float)
    return lo + r * (hi - lo)


def roll_pattern_seed(r: float) -> int:
    """Pattern seed in ``[0, 1000]`` from ``r`` in ``[0, 1)``."""
    return int(r * (_MAX_PATTERN_SEED + 1))
