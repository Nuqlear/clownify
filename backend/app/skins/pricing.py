"""Wear-aware skin pricing.

A real CS2 skin is priced per wear condition, and we roll a wear float per
owned instance — so an instance's value is the market price of its wear
bucket. ``skin_catalog`` carries a ``wear_prices`` map (bucket → price, baked
from real Steam Community Market data) plus a reference ``price`` (the
Field-Tested / nearest value, used for catalog display and as the upgrade
target's value). ``grant_skin`` snapshots ``player_skin.price`` from the
rolled wear at grant time.

Wear buckets are the standard CS2 ranges.
"""

from __future__ import annotations

# (bucket, upper_bound_exclusive). BS catches everything up to 1.0.
_BUCKETS: list[tuple[str, float]] = [
    ("FN", 0.07),
    ("MW", 0.15),
    ("FT", 0.38),
    ("WW", 0.45),
    ("BS", 1.01),
]


def wear_bucket(wear: float) -> str:
    """The CS2 wear-condition bucket for a wear float (FN/MW/FT/WW/BS)."""
    for bucket, upper in _BUCKETS:
        if wear < upper:
            return bucket
    return "BS"


def bucket_bounds(bucket: str) -> tuple[float, float]:
    """The ``[lo, hi]`` wear-float range for a condition bucket (FN/MW/FT/WW/BS).

    Unknown buckets get the full ``[0.0, 1.0]`` range. Used to roll a granted
    instance's wear *within* a chosen condition (the upgrade float picker)."""
    lo = 0.0
    for name, upper in _BUCKETS:
        if name == bucket:
            return (lo, min(upper, 1.0))
        lo = upper
    return (0.0, 1.0)


def instance_price(wear_prices: dict[str, int] | None, wear: float, reference: int) -> int:
    """Price of an owned instance: the rolled wear bucket's market price, or
    the reference price when that bucket has no listing."""
    if wear_prices:
        priced = wear_prices.get(wear_bucket(wear))
        if priced is not None:
            return int(priced)
    return reference
