"""Count item_purchase events per player.

Currently powers the ``No Kit`` badge — sums defuse-kit purchases per
player. Counts of other items can be added here when future badges need
them.
"""

from __future__ import annotations

from collections import defaultdict

from app.analysis.core.coerce import to_int
from app.analysis.core.pick import pick_col
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.stats.player_stats import PlayerStats
from app.analysis.stats.base import ComputeContext, StatComputer

# Defuser substring match. demoparser2's `item_purchase` event uses
# human-readable names ("Defuse Kit"); other code paths might surface
# slugs ("item_defuser" / "defuser"). "defuse" (not "defuser") catches
# all forms — and no other CS2 item name contains the substring.
DEFUSER_SUBSTRING = "defuse"


def compute_purchases(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
) -> None:
    """Populate ``PlayerStats.defuse_kits_purchased`` from item_purchase events.

    Silent no-op when the event isn't surfaced (older demos / parser gaps).
    """
    if parsed.item_purchases is None:
        return
    purchases = parsed.item_purchases
    user_col = pick_col(purchases, "user_steamid", "steamid", "player_steamid")
    item_col = pick_col(purchases, "item", "weapon", "item_name")
    if user_col is None or item_col is None:
        return

    kit_counts: dict[int, int] = defaultdict(int)
    for row in purchases.iter_rows(named=True):
        item = row.get(item_col)
        if item is None:
            continue
        if DEFUSER_SUBSTRING not in str(item).lower():
            continue
        sid = to_int(row.get(user_col))
        if sid is None:
            continue
        kit_counts[sid] += 1

    for sid, count in kit_counts.items():
        rec = stats.get(sid)
        if rec is None:
            rec = PlayerStats(steam_id=sid)
            stats[sid] = rec
        rec.defuse_kits_purchased += count


__all__ = ["DEFUSER_SUBSTRING", "PurchasesComputer", "compute_purchases"]


class PurchasesComputer(StatComputer):
    name = "purchases"

    def compute(self, ctx: ComputeContext) -> None:
        compute_purchases(ctx.parsed, ctx.stats.as_dict())
