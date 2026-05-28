"""Gambling: open a case, or upgrade a skin. Server-authoritative + audited.

Both flows are one atomic transaction: create the audit row (its id anchors
the balance debit's idempotency key), debit the cost, run the server-side
draw off a fresh seed, grant/consume skins, and commit. An
``InsufficientFundsError`` from the debit rolls the whole thing back (audit
row included), so a failed open/upgrade leaves no trace and no charge.

RNG is reproducible from the stored ``(server_seed, nonce)`` (see
``app.skins.rng``): a case open uses nonce 0 to pick the skin and 1/2 to roll
wear/seed; an upgrade uses nonce 0 for the success roll and 1/2 for the
granted skin.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case_open import CaseOpen
from app.models.player_loadout import PlayerLoadout
from app.models.player_skin import PlayerSkin
from app.models.skin_case import SkinCase, SkinCaseItem
from app.models.skin_catalog import SkinCatalog
from app.models.skin_upgrade_attempt import SkinUpgradeAttempt
from app.services.balance_service import debit, get_balance
from app.services.skins_service import (
    CatalogEntryNotFoundError,
    SkinNotOwnedError,
    grant_skin,
)
from app.skins.rng import new_server_seed, roll_float, seed_hash, weighted_pick
from app.skins.upgrade import upgrade_success_probability
from app.settings import get_settings


class GamblingError(Exception):
    """Base for gambling failures (mapped to 4xx)."""


class CaseNotFoundError(GamblingError):
    """No case with that key."""


class EmptyCaseError(GamblingError):
    """The case has no drop table."""


class InvalidUpgradeError(GamblingError):
    """The target isn't worth more than the staked skin."""


@dataclass
class CaseOpenResult:
    skin: PlayerSkin
    catalog: SkinCatalog
    cost: int
    balance: int


@dataclass
class UpgradeResult:
    succeeded: bool
    probability: float
    roll: float
    fee: int
    balance: int
    granted_skin: PlayerSkin | None
    granted_catalog: SkinCatalog | None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _resolve_target_price(target: SkinCatalog, target_wear: str | None) -> tuple[int, str | None]:
    """Target value + the wear bucket actually used.

    With a ``target_wear`` the player picked a specific condition: its market
    price drives the odds and the granted instance is rolled into that bucket.
    A better float costs more → longer odds. Falls back to the reference (FT)
    price + a free roll when no/unknown bucket is given."""
    if target_wear and target.wear_prices and target_wear in target.wear_prices:
        return int(target.wear_prices[target_wear]), target_wear
    return target.price, None


async def list_cases(
    db: AsyncSession,
) -> list[tuple[SkinCase, list[tuple[SkinCatalog, int]]]]:
    """All cases (cheapest first) with their drop tables (catalog + weight)."""
    cases = (await db.execute(select(SkinCase).order_by(SkinCase.price))).scalars().all()
    rows = (
        await db.execute(
            select(SkinCaseItem.case_id, SkinCatalog, SkinCaseItem.weight).join(
                SkinCatalog, SkinCaseItem.catalog_id == SkinCatalog.id
            )
        )
    ).all()
    by_case: dict[int, list[tuple[SkinCatalog, int]]] = defaultdict(list)
    for case_id, cat, weight in rows:
        by_case[int(case_id)].append((cat, int(weight)))
    return [(c, by_case.get(c.id, [])) for c in cases]


async def open_case(db: AsyncSession, *, steam_id: int, case_key: str) -> CaseOpenResult:
    """Open one case for a player. Raises ``InsufficientFundsError`` if they
    can't afford it; ``CaseNotFoundError`` / ``EmptyCaseError`` otherwise."""
    case = (await db.execute(select(SkinCase).where(SkinCase.key == case_key))).scalar_one_or_none()
    if case is None:
        raise CaseNotFoundError(f"no case {case_key!r}")
    items = (
        await db.execute(
            select(SkinCaseItem.catalog_id, SkinCaseItem.weight).where(
                SkinCaseItem.case_id == case.id
            )
        )
    ).all()
    if not items:
        raise EmptyCaseError(f"case {case_key!r} has no items")

    now = _now()
    server_seed = new_server_seed()
    audit = CaseOpen(
        player_steam_id=steam_id,
        case_id=case.id,
        cost=case.price,
        server_seed=server_seed,
        nonce=0,
        seed_hash=seed_hash(server_seed),
        created_at=now,
    )
    db.add(audit)
    await db.flush()  # audit.id anchors the debit's idempotency key

    if case.price > 0:
        await debit(
            db,
            steam_id=steam_id,
            amount=case.price,
            reason="case_open",
            idempotency_key=f"case_open:{audit.id}",
            ref_type="case_open",
            ref_id=audit.id,
            now=now,
        )

    weighted = [(int(cid), int(w)) for cid, w in items]
    catalog_id = weighted_pick(weighted, roll_float(server_seed, 0))
    skin = await grant_skin(
        db,
        steam_id=steam_id,
        catalog_id=catalog_id,
        acquired_via="case",
        server_seed=server_seed,
        nonce=1,
        now=now,
    )
    audit.granted_player_skin_id = skin.id
    cat = await db.get(SkinCatalog, catalog_id)
    assert cat is not None  # grant_skin already validated it
    balance = await get_balance(db, steam_id=steam_id)
    await db.commit()
    return CaseOpenResult(skin=skin, catalog=cat, cost=case.price, balance=balance)


async def upgrade_skin(
    db: AsyncSession,
    *,
    steam_id: int,
    stake_player_skin_id: int,
    target_catalog_id: int,
    target_wear: str | None = None,
) -> UpgradeResult:
    """Stake an owned skin + a fee to attempt an upgrade to a higher tier.

    ``target_wear`` (FN/MW/FT/WW/BS) optionally pins the target's condition: a
    better float raises the target's value and lengthens the odds, and the
    granted instance is rolled into that condition.

    Raises ``SkinNotOwnedError`` (stake not owned / already consumed),
    ``CatalogEntryNotFoundError`` (bad target), ``InvalidUpgradeError`` (target
    not worth more than the stake), or ``InsufficientFundsError`` (can't afford
    a configured fee).
    """
    s = get_settings()
    stake = await db.get(PlayerSkin, stake_player_skin_id)
    if stake is None or stake.player_steam_id != steam_id or stake.consumed_at is not None:
        raise SkinNotOwnedError(f"player {steam_id} cannot stake skin {stake_player_skin_id}")
    target = await db.get(SkinCatalog, target_catalog_id)
    if target is None:
        raise CatalogEntryNotFoundError(f"no skin_catalog id={target_catalog_id}")
    target_price, wear_bucket = _resolve_target_price(target, target_wear)
    if target_price <= stake.price:
        raise InvalidUpgradeError("upgrade target must be worth more than the stake")

    prob = upgrade_success_probability(
        stake.price,
        target_price,
        house_edge=s.skins_upgrade_house_edge,
        max_probability=s.skins_upgrade_max_probability,
    )
    now = _now()
    server_seed = new_server_seed()
    attempt = SkinUpgradeAttempt(
        player_steam_id=steam_id,
        stake_player_skin_id=stake_player_skin_id,
        target_catalog_id=target_catalog_id,
        fee=s.skins_upgrade_fee,
        success_probability=prob,
        succeeded=False,
        server_seed=server_seed,
        nonce=0,
        seed_hash=seed_hash(server_seed),
        roll=0.0,
        created_at=now,
    )
    db.add(attempt)
    await db.flush()

    if s.skins_upgrade_fee > 0:
        await debit(
            db,
            steam_id=steam_id,
            amount=s.skins_upgrade_fee,
            reason="upgrade_fee",
            idempotency_key=f"upgrade:{attempt.id}",
            ref_type="skin_upgrade_attempt",
            ref_id=attempt.id,
            now=now,
        )

    roll = roll_float(server_seed, 0)
    succeeded = roll < prob
    attempt.roll = roll
    attempt.succeeded = succeeded

    granted: PlayerSkin | None = None
    granted_cat: SkinCatalog | None = None
    if succeeded:
        granted = await grant_skin(
            db,
            steam_id=steam_id,
            catalog_id=target_catalog_id,
            acquired_via="upgrade",
            server_seed=server_seed,
            nonce=1,
            wear_bucket=wear_bucket,
            now=now,
        )
        attempt.granted_player_skin_id = granted.id
        granted_cat = target
        await _consume(db, stake)
    elif s.skins_upgrade_consume_stake_on_failure:
        await _consume(db, stake)

    balance = await get_balance(db, steam_id=steam_id)
    await db.commit()
    return UpgradeResult(
        succeeded=succeeded,
        probability=prob,
        roll=roll,
        fee=s.skins_upgrade_fee,
        balance=balance,
        granted_skin=granted,
        granted_catalog=granted_cat,
    )


async def get_upgrade_odds(
    db: AsyncSession,
    *,
    steam_id: int,
    stake_player_skin_id: int,
    target_catalog_id: int,
    target_wear: str | None = None,
) -> tuple[int, int, float]:
    """Preview an upgrade without mutating anything.

    Returns ``(stake_price, target_price, probability)``. ``target_wear`` pins
    the target's condition (and thus its price/odds). Same validation as
    :func:`upgrade_skin` so the UI and the action agree on eligibility.
    """
    s = get_settings()
    stake = await db.get(PlayerSkin, stake_player_skin_id)
    if stake is None or stake.player_steam_id != steam_id or stake.consumed_at is not None:
        raise SkinNotOwnedError(f"player {steam_id} cannot stake skin {stake_player_skin_id}")
    target = await db.get(SkinCatalog, target_catalog_id)
    if target is None:
        raise CatalogEntryNotFoundError(f"no skin_catalog id={target_catalog_id}")
    target_price, _ = _resolve_target_price(target, target_wear)
    if target_price <= stake.price:
        raise InvalidUpgradeError("upgrade target must be worth more than the stake")
    prob = upgrade_success_probability(
        stake.price,
        target_price,
        house_edge=s.skins_upgrade_house_edge,
        max_probability=s.skins_upgrade_max_probability,
    )
    return stake.price, target_price, prob


async def _consume(db: AsyncSession, skin: PlayerSkin) -> None:
    """Soft-delete a staked skin and clear it from any loadout slot."""
    skin.consumed_at = _now()
    await db.execute(delete(PlayerLoadout).where(PlayerLoadout.player_skin_id == skin.id))


__all__ = [
    "CaseNotFoundError",
    "CaseOpenResult",
    "EmptyCaseError",
    "GamblingError",
    "InvalidUpgradeError",
    "UpgradeResult",
    "get_upgrade_odds",
    "list_cases",
    "open_case",
    "upgrade_skin",
]
