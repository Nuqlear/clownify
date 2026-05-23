"""Count weapons dropped-to-teammates per player.

Powers the ``Sugar Daddy`` badge. CS doesn't surface a direct "drop X picked
up by Y" event, so we correlate ``item_purchase`` with ``item_pickup``:

  1. **Per-round tracking** — clear the owner map at every round boundary.
     Weapons don't carry across rounds anyway (saved weapons survive eco,
     but as the same player's instance — re-purchase fires a new chain).
  2. **One credit per purchase→pickup chain** — when a player OTHER than
     the purchaser first picks up the item, credit the purchaser ONCE and
     mark the item-slug as "transferred" for the rest of the round.
     Subsequent re-pickups of the same slug don't double-count.
  3. **Self-pickup is a no-op** — picking up your own dropped weapon
     (weapon-switch, kit-buy + re-pickup) fires `item_pickup` with the
     same user; skip those.

Restricted to PRIMARY_WEAPONS (rifles / snipers / SMGs / shotguns / LMGs /
deagle) — pistol/nade/kit/knife/vest pickups are too noisy and dilute the
signal.

The remaining edge case: multiple instances of the same slug in one round
(player A buys an AK, player B picks up an enemy AK off a body). We can't
disambiguate without unique item IDs, but per-round reset keeps the damage
bounded — at most one false credit per slug per round.
"""

from __future__ import annotations

from collections import defaultdict

from app.analysis.core.awpy import (
    PURCHASE_ITEM_VARIANTS,
    PURCHASE_USER_VARIANTS,
    ROUND_END_TICK_VARIANTS,
    ROUND_NUM_VARIANTS,
    ROUND_START_TICK_VARIANTS,
    AwpyColumn,
)
from app.analysis.core.coerce import to_int
from app.analysis.core.pick import pick_col
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.stats.player_stats import PlayerStats
from app.analysis.stats.base import ComputeContext, StatComputer


# Drop-worthy items — see purchases.py for the matching pickup-slug list.
PRIMARY_WEAPONS: frozenset[str] = frozenset(
    {
        # Rifles
        "ak47",
        "m4a1",
        "m4a4",
        "famas",
        "galilar",
        "sg553",
        "aug",
        # Snipers
        "awp",
        "ssg08",
        "scar20",
        "g3sg1",
        # SMGs
        "mp9",
        "mp7",
        "p90",
        "mac10",
        "ump45",
        "bizon",
        "mp5sd",
        # Shotguns
        "mag7",
        "sawedoff",
        "nova",
        "xm1014",
        # LMGs
        "m249",
        "negev",
        # Heavy pistol that AWPers often drop
        "deagle",
    }
)

# Bridge between ``item_purchase`` event's human-readable names and
# ``item_pickup`` event's internal slugs. Pickups always use the
# lowercase slug ("deagle", "m4a1"); purchases use "Desert Eagle",
# "M4A1-S", etc.
_PURCHASE_TO_PICKUP_SLUG: dict[str, str] = {
    "deserteagle": "deagle",
    "m4a1s": "m4a1",  # Pickups don't distinguish silenced vs M4A4
    "uspsilencer": "usp_silencer",
    "fiveseven": "fiveseven",
    "tec9": "tec9",
    "dualberettas": "elite",
    "r8revolver": "revolver",
    "galilar": "galilar",
    "sg553": "sg553",
    "mac10": "mac10",
    "ssg08": "ssg08",
    "mp9": "mp9",
    "mp7": "mp7",
    "p90": "p90",
    "kevlarvest": "vest",
    "kevlarhelmet": "vesthelm",
    "highexplosivegrenade": "hegrenade",
    "incendiarygrenade": "incgrenade",
    "smokegrenade": "smokegrenade",
    "decoygrenade": "decoy",
    "defusekit": "defuser",
}


def compute_drops(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
) -> None:
    """Populate ``PlayerStats.weapons_dropped_to_teammates``.

    Silent no-op when either event stream or the rounds window is missing.
    """
    if parsed.item_purchases is None or parsed.item_pickups is None:
        return
    if parsed.rounds is None:
        return

    # Per-round (start, end) tick windows.
    rounds_df = parsed.rounds
    start_col = pick_col(rounds_df, *ROUND_START_TICK_VARIANTS)
    end_col = pick_col(rounds_df, *ROUND_END_TICK_VARIANTS)
    round_col = pick_col(rounds_df, *ROUND_NUM_VARIANTS)
    if start_col is None or end_col is None or round_col is None:
        return

    windows: list[tuple[int, int, int]] = []  # (start, end, round_num)
    for row in rounds_df.iter_rows(named=True):
        rn = to_int(row.get(round_col))
        s = to_int(row.get(start_col))
        e = to_int(row.get(end_col))
        if rn is None or s is None or e is None:
            continue
        windows.append((s, e, rn))
    windows.sort()

    def round_for_tick(tick: int) -> int | None:
        # Linear scan — rounds ≤ 30, called per event; cheap enough.
        for s, e, rn in windows:
            if s <= tick <= e:
                return rn
        return None

    # Collect purchase + pickup events tagged with their round.
    purchases = parsed.item_purchases
    pickups = parsed.item_pickups
    p_user = pick_col(purchases, *PURCHASE_USER_VARIANTS)
    p_item = pick_col(purchases, *PURCHASE_ITEM_VARIANTS)
    p_tick = pick_col(purchases, AwpyColumn.TICK.value)
    u_user = pick_col(pickups, *PURCHASE_USER_VARIANTS)
    u_item = pick_col(pickups, *PURCHASE_ITEM_VARIANTS)
    u_tick = pick_col(pickups, AwpyColumn.TICK.value)
    if None in (p_user, p_item, p_tick, u_user, u_item, u_tick):
        return

    # Group events by (round, slug) for in-order replay.
    # event tuple: (tick, kind, user_steamid)
    events_by_round: dict[int, list[tuple[int, str, int, str]]] = defaultdict(list)
    for row in purchases.iter_rows(named=True):
        t = to_int(row.get(p_tick))
        sid = to_int(row.get(p_user))
        item = row.get(p_item)
        if t is None or sid is None or item is None:
            continue
        slug = _normalise_item(str(item))
        if slug not in PRIMARY_WEAPONS:
            continue
        rn = round_for_tick(t)
        if rn is None:
            continue
        events_by_round[rn].append((t, slug, sid, "purchase"))
    for row in pickups.iter_rows(named=True):
        t = to_int(row.get(u_tick))
        sid = to_int(row.get(u_user))
        item = row.get(u_item)
        if t is None or sid is None or item is None:
            continue
        slug = _normalise_item(str(item))
        if slug not in PRIMARY_WEAPONS:
            continue
        rn = round_for_tick(t)
        if rn is None:
            continue
        events_by_round[rn].append((t, slug, sid, "pickup"))

    credit: dict[int, int] = defaultdict(int)
    for rn, events in events_by_round.items():
        events.sort(key=lambda e: (e[0], 0 if e[3] == "purchase" else 1))
        owner: dict[str, int] = {}  # slug -> current owner
        transferred: set[str] = set()  # slugs already credited this round
        for _tick, slug, sid, kind in events:
            if kind == "purchase":
                # New buy starts a fresh chain. If someone else picks up
                # this weapon later, the buyer gets credit.
                owner[slug] = sid
                transferred.discard(slug)
                continue
            # pickup
            prev = owner.get(slug)
            if prev is None or prev == sid:
                # No known owner OR self-pickup (weapon-switch noise).
                continue
            if slug in transferred:
                # Already credited the original buyer once this round —
                # subsequent hand-offs don't count.
                continue
            credit[prev] += 1
            transferred.add(slug)
            owner[slug] = sid

    for sid, count in credit.items():
        rec = stats.get(sid)
        if rec is None:
            rec = PlayerStats(steam_id=sid)
            stats[sid] = rec
        rec.weapons_dropped_to_teammates += count


def _normalise_item(item: str) -> str:
    """Normalise an item name to its pickup-event slug.

    Steps:
      1. lowercase
      2. drop ``weapon_`` / ``item_`` prefix
      3. drop spaces, dashes, ampersands, dots
      4. apply the explicit purchase→pickup translation table
    """
    s = item.lower()
    for prefix in ("weapon_", "item_"):
        if s.startswith(prefix):
            s = s[len(prefix) :]
    s = s.replace(" ", "").replace("-", "").replace("&", "").replace(".", "")
    return _PURCHASE_TO_PICKUP_SLUG.get(s, s)


__all__ = ["DropsComputer", "compute_drops"]


class DropsComputer(StatComputer):
    name = "drops"

    def compute(self, ctx: ComputeContext) -> None:
        compute_drops(ctx.parsed, ctx.stats.as_dict())
