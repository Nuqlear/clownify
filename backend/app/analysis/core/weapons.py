"""Weapon classification.

awpy emits raw CS2 weapon slugs (``"awp"``, ``"hegrenade"``, ``"molotov"``,
``"bayonet"``, ``""``/``"world"`` for fall damage, etc.). ``classify_weapon``
maps them to a ``WeaponKind`` enum; the ``is_X`` predicates wrap it for
readability at call sites.

Raw slug frozensets are exposed too, for code that needs exact-match
semantics (e.g. ``weapon == "awp"`` for AWP-only detectors).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class WeaponKind(StrEnum):
    KNIFE = "knife"
    PISTOL = "pistol"
    SHOTGUN = "shotgun"
    SMG = "smg"
    RIFLE = "rifle"
    AWP = "awp"
    SSG = "ssg"
    LMG = "lmg"
    GRENADE_HE = "he"
    GRENADE_FIRE = "fire"
    GRENADE_FLASH = "flash"
    GRENADE_SMOKE = "smoke"
    GRENADE_DECOY = "decoy"
    BOMB = "c4"
    WORLD = "world"
    OTHER = "other"


# These are the *exact* CS2 weapon slugs awpy emits. ``classify_weapon``
# lowercases first, so all keys here must be lowercase.

PISTOL_WEAPONS: frozenset[str] = frozenset(
    {
        "usp_silencer",
        "hkp2000",
        "glock",
        "p250",
        "fiveseven",
        "tec9",
        "cz75a",
        "deagle",
        "revolver",
        "elite",
    }
)

SHOTGUN_WEAPONS: frozenset[str] = frozenset({"mag7", "sawedoff", "nova", "xm1014"})

SMG_WEAPONS: frozenset[str] = frozenset(
    {"mac10", "mp9", "mp7", "mp5sd", "ump45", "p90", "bizon"}
)

LMG_WEAPONS: frozenset[str] = frozenset({"m249", "negev"})

RIFLE_WEAPONS: frozenset[str] = frozenset(
    {"ak47", "m4a4", "m4a1", "m4a1_silencer", "famas", "galilar", "sg556", "aug"}
)

# Fire grenades include the ``"inferno"`` victim weapon awpy puts on kill
# rows when the fire effect is the proximate cause of death.
FIRE_GRENADE_SLUGS: frozenset[str] = frozenset(
    {"molotov", "incgrenade", "incendiary", "inferno"}
)

GRENADE_SLUGS: frozenset[str] = frozenset(
    {
        "hegrenade",
        "he",
        "flashbang",
        "smokegrenade",
        "smoke",
        "decoy",
    }
    | FIRE_GRENADE_SLUGS
)

# Both ``""`` and ``"world"`` appear in awpy depending on demoparser2
# version; ``trigger_hurt`` shows up on fall damage.
WORLD_SLUGS: frozenset[str] = frozenset({"", "world", "worldspawn", "trigger_hurt"})


def classify_weapon(name: Any) -> WeaponKind:
    """Map a raw awpy weapon string to a ``WeaponKind``.

    Returns ``WeaponKind.OTHER`` for unknown slugs (better than raising —
    detector code can then skip them).
    """
    if name is None:
        return WeaponKind.OTHER
    w = str(name).lower()

    if w in WORLD_SLUGS:
        return WeaponKind.WORLD
    # Knife skins all contain "knife" (``knife_butterfly``, ``knife_karambit``);
    # bayonet is the one exception.
    if "knife" in w or w == "bayonet":
        return WeaponKind.KNIFE
    if w == "awp":
        return WeaponKind.AWP
    if w in ("ssg08", "scout"):
        return WeaponKind.SSG
    if w in PISTOL_WEAPONS:
        return WeaponKind.PISTOL
    if w in SHOTGUN_WEAPONS:
        return WeaponKind.SHOTGUN
    if w in SMG_WEAPONS:
        return WeaponKind.SMG
    if w in LMG_WEAPONS:
        return WeaponKind.LMG
    if w in RIFLE_WEAPONS:
        return WeaponKind.RIFLE
    if w in FIRE_GRENADE_SLUGS:
        return WeaponKind.GRENADE_FIRE
    if w in ("hegrenade", "he"):
        return WeaponKind.GRENADE_HE
    if w == "flashbang":
        return WeaponKind.GRENADE_FLASH
    if w in ("smokegrenade", "smoke"):
        return WeaponKind.GRENADE_SMOKE
    if w == "decoy":
        return WeaponKind.GRENADE_DECOY
    if w in ("c4", "planted_c4"):
        return WeaponKind.BOMB
    return WeaponKind.OTHER


def is_knife(name: Any) -> bool:
    return classify_weapon(name) is WeaponKind.KNIFE


def is_pistol(name: Any) -> bool:
    return classify_weapon(name) is WeaponKind.PISTOL


def is_shotgun(name: Any) -> bool:
    return classify_weapon(name) is WeaponKind.SHOTGUN


def is_awp(name: Any) -> bool:
    return classify_weapon(name) is WeaponKind.AWP


def is_world(name: Any) -> bool:
    return classify_weapon(name) is WeaponKind.WORLD


def is_fire_grenade(name: Any) -> bool:
    return classify_weapon(name) is WeaponKind.GRENADE_FIRE


def is_he_grenade(name: Any) -> bool:
    return classify_weapon(name) is WeaponKind.GRENADE_HE


def is_grenade(name: Any) -> bool:
    """True for any thrown utility — HE, fire, flash, smoke, decoy."""
    return classify_weapon(name) in (
        WeaponKind.GRENADE_HE,
        WeaponKind.GRENADE_FIRE,
        WeaponKind.GRENADE_FLASH,
        WeaponKind.GRENADE_SMOKE,
        WeaponKind.GRENADE_DECOY,
    )


def is_explosive_or_fire(name: Any) -> bool:
    """HE or fire — the two grenade kinds that deal damage."""
    return classify_weapon(name) in (WeaponKind.GRENADE_HE, WeaponKind.GRENADE_FIRE)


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
