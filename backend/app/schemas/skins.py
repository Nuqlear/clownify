"""Request/response shapes for the skin economy (balance, catalog,
inventory, gambling).

SteamIDs and match IDs are uint64 and exceed JS's safe integer range, so
they're serialized as strings — same convention as ``schemas/players.py``.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class BalanceLedgerEntry(BaseModel):
    """One row of a player's currency history."""

    id: int
    amount: int
    reason: str
    match_id: str | None
    created_at: datetime


class BalanceView(BaseModel):
    """A player's current balance plus a keyset page of ledger entries."""

    steam_id: str
    balance: int
    entries: list[BalanceLedgerEntry]
    # Pass as ?before= to fetch the next (older) page; null when exhausted.
    next_cursor: int | None


class EconomyRules(BaseModel):
    """The configured earn amounts (cents), surfaced so the UI can explain
    how a player's balance grows without hardcoding the numbers."""

    enabled: bool
    starter_balance: int
    win_payout: int
    draw_payout: int
    crown_payout: int
    clown_payout: int
    vote_payout: int
    # 1.0 = sell for full market price; lower makes selling a value sink.
    sell_ratio: float


# --- catalog + inventory ---


class CatalogEntry(BaseModel):
    """One skin definition (weapon × paint kit). ``price`` is the reference
    (Field-Tested) market value; ``wear_prices`` maps each available condition
    bucket (FN/MW/FT/WW/BS) to its market price (drives the upgrade float
    picker), empty when the skin has no per-wear listings."""

    id: int
    weapon_defindex: int
    weapon_name: str
    paint_kit_id: int
    display_name: str
    rarity: str
    tier: int
    price: int
    wear_prices: dict[str, int]
    image_url: str | None


class InventorySkin(BaseModel):
    """One owned skin instance with its catalog details + equipped flag.
    ``price`` is this instance's wear-specific value."""

    id: int
    catalog: CatalogEntry
    wear: float
    seed: int
    price: int
    stattrak: bool
    acquired_via: str
    equipped: bool


class InventoryView(BaseModel):
    steam_id: str
    skins: list[InventorySkin]


class EquipRequest(BaseModel):
    player_skin_id: int


class UnequipRequest(BaseModel):
    weapon_defindex: int


# --- gambling ---


class CaseItemOut(BaseModel):
    catalog: CatalogEntry
    weight: int


class CaseOut(BaseModel):
    key: str
    name: str
    price: int
    image_url: str | None
    items: list[CaseItemOut]


class CaseOpenResponse(BaseModel):
    skin: InventorySkin
    cost: int
    balance: int


class UpgradeRequest(BaseModel):
    stake_player_skin_id: int
    target_catalog_id: int
    # Optional target condition (FN/MW/FT/WW/BS). A better float costs more and
    # lowers the success chance; omitted = reference (FT) price + free roll.
    target_wear: str | None = None


class UpgradeOddsOut(BaseModel):
    stake_price: int
    target_price: int
    multiplier: float
    probability: float


class UpgradeResponse(BaseModel):
    succeeded: bool
    probability: float
    roll: float
    balance: int
    granted: InventorySkin | None


class SellRequest(BaseModel):
    player_skin_id: int


class SellResponse(BaseModel):
    sold: bool
    credited: int
    balance: int


class SellAllRequest(BaseModel):
    # The exact instances to sell — the client sends the currently-filtered
    # inventory so 'sell all' respects the active filter. Unowned / already-sold
    # ids are skipped server-side.
    player_skin_ids: list[int]


class SellAllResponse(BaseModel):
    sold: int
    credited: int
    balance: int


class SwapRequest(BaseModel):
    stake_player_skin_id: int
    target_catalog_id: int
    # Optional target condition (FN/MW/FT/WW/BS). Drives the target's value and
    # thus the refunded difference; omitted = reference (FT) price + free roll.
    target_wear: str | None = None


class SwapResponse(BaseModel):
    swapped: bool
    # stake price − target price, returned to the player's balance.
    credited: int
    balance: int
    granted: InventorySkin
