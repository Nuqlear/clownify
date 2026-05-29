"""Catalog of skins, seeded from real CS2 paint-kit data.

One row per ``(weapon_defindex, paint_kit_id)`` — exactly the pair a
server-side CounterStrikeSharp plugin needs to render a skin. ``tier`` is
our internal ladder (1 = lowest) derived from CS2 ``rarity`` at seed time;
gambling drop tables and upgrade targeting key off ``tier``.

Wear and pattern seed are NOT catalog-level — they're rolled per owned
instance (see ``player_skin``). The catalog is the immutable definition;
``player_skin`` is the mutable ownership.
"""

from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, Float, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SkinCatalog(Base):
    __tablename__ = "skin_catalog"
    __table_args__ = (
        UniqueConstraint(
            "weapon_defindex",
            "paint_kit_id",
            name="uq_skin_catalog_weapon_paintkit",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # CS2 item definition index (e.g. 7 = AK-47) and paint kit id — the two
    # values the in-match plugin applies. Knives / gloves are modeled as
    # weapon defindexes too.
    weapon_defindex: Mapped[int] = mapped_column(Integer, nullable=False)
    weapon_name: Mapped[str] = mapped_column(String(64), nullable=False)
    paint_kit_id: Mapped[int] = mapped_column(Integer, nullable=False)

    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    # Raw CS2 rarity slug (e.g. "covert", "classified", "mil-spec").
    rarity: Mapped[str] = mapped_column(String(32), nullable=False)
    # Internal tier ladder (1 = lowest). Drop tables use this.
    tier: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    # Reference price (currency) = the Field-Tested / nearest real market
    # value. Used for catalog display and as the upgrade *target's* value.
    # Owned instances snapshot a wear-specific price (see player_skin.price).
    price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # Per-wear market prices, {bucket: price} (e.g. {"FN": 1800, "FT": 42}),
    # baked from real Steam Community Market data. Empty when the skin has no
    # listings (grant then falls back to the reference price).
    wear_prices: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict, nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # Valid skin-condition (wear) range for this paint kit — a granted
    # instance rolls its wear within [min_float, max_float] (e.g. a Redline
    # can't be Factory New). Defaults span the full range.
    min_float: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_float: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    # CS2 "legacy model" flag: this skin was authored for the old CS:GO weapon
    # model, which lives on weapon bodygroup body,1. The in-match plugin must
    # switch the weapon to that bodygroup for legacy skins — otherwise the paint
    # kit UV-maps onto the new-model geometry and renders in the wrong places
    # (misplaced / partial paint). New-model skins stay on body,0.
    legacy_model: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
