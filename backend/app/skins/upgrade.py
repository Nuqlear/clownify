"""Pure skin-upgrade odds, based on the price difference.

Success probability is the value ratio, optionally taxed by a house edge:

    p = clamp( (stake_price / target_price) / house_edge, 0, max_probability )

Upgrading toward a more expensive skin (``target_price > stake_price``) gives
``p < 1`` — the bigger the jump, the longer the odds. ``house_edge = 1.0`` is a
fair gamble (``p ≈ 1 / multiplier``); ``> 1`` tilts toward the house. There is
no separate fee — the staked skin is the wager.
"""

from __future__ import annotations


def upgrade_success_probability(
    stake_price: int,
    target_price: int,
    *,
    house_edge: float,
    max_probability: float,
) -> float:
    """Clamped success probability for staking a ``stake_price`` skin toward a
    ``target_price`` one."""
    if target_price <= 0 or house_edge <= 0:
        return 0.0
    raw = (stake_price / target_price) / house_edge
    return max(0.0, min(max_probability, raw))
