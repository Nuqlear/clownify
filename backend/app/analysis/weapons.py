"""DEPRECATED — re-export shim. Import from ``app.analysis.core.weapons`` instead.
Removed in commit 11.
"""

from __future__ import annotations

from app.analysis.core.weapons import (
    FIRE_GRENADE_SLUGS,
    GRENADE_SLUGS,
    LMG_WEAPONS,
    PISTOL_WEAPONS,
    RIFLE_WEAPONS,
    SHOTGUN_WEAPONS,
    SMG_WEAPONS,
    WORLD_SLUGS,
    WeaponKind,
    classify_weapon,
    is_awp,
    is_explosive_or_fire,
    is_fire_grenade,
    is_grenade,
    is_he_grenade,
    is_knife,
    is_pistol,
    is_shotgun,
    is_world,
)

__all__ = [
    "FIRE_GRENADE_SLUGS",
    "GRENADE_SLUGS",
    "LMG_WEAPONS",
    "PISTOL_WEAPONS",
    "RIFLE_WEAPONS",
    "SHOTGUN_WEAPONS",
    "SMG_WEAPONS",
    "WORLD_SLUGS",
    "WeaponKind",
    "classify_weapon",
    "is_awp",
    "is_explosive_or_fire",
    "is_fire_grenade",
    "is_grenade",
    "is_he_grenade",
    "is_knife",
    "is_pistol",
    "is_shotgun",
    "is_world",
]
