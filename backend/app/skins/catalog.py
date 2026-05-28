"""Map a CS2 rarity to our internal tier ladder.

Guns climb by rarity (Consumer=1 … Covert=6). Knives, gloves, and the lone
Contraband item are the prestige pool — always the top tier — regardless of
their raw rarity slug (a knife's ``rarity_ancient_weapon`` would otherwise
land at 6 next to a Covert rifle). Tiering lives here (pure, testable) rather
than baked into the dataset so the ladder is code, not data.
"""

from __future__ import annotations

MAX_TIER = 7

# Raw CS2 rarity slug → base tier. The ``_weapon`` and bare forms both appear
# in the dataset (bare = gloves).
_TIER_BY_RARITY: dict[str, int] = {
    "rarity_common_weapon": 1,
    "rarity_common": 1,
    "rarity_uncommon_weapon": 2,
    "rarity_uncommon": 2,
    "rarity_rare_weapon": 3,
    "rarity_rare": 3,
    "rarity_mythical_weapon": 4,
    "rarity_mythical": 4,
    "rarity_legendary_weapon": 5,
    "rarity_legendary": 5,
    "rarity_ancient_weapon": 6,
    "rarity_ancient": 6,
    "rarity_contraband_weapon": MAX_TIER,
    "rarity_contraband": MAX_TIER,
}

# Categories whose items are always top-tier prizes.
_PRESTIGE_CATEGORIES = frozenset({"Knives", "Gloves"})


def tier_for(rarity_id: str, category: str) -> int:
    """Internal tier (1..MAX_TIER) for a catalog entry."""
    if category in _PRESTIGE_CATEGORIES:
        return MAX_TIER
    return _TIER_BY_RARITY.get(rarity_id, 1)
