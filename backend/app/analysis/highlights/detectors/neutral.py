"""Neutral-polarity detectors. Currently just the knife-fight."""

from __future__ import annotations

from app.analysis.highlights.detectors.base import (
    Detector,
    DetectionContext,
    HighlightCandidateDetected,
)
from app.analysis.highlights.types import HighlightType
from app.analysis.core.weapons import is_knife

# Knife fight: two players each landed a knife hit within this window.
KNIFE_FIGHT_TICK_WINDOW = 4 * 64  # 4 seconds


class KnifeFightDetector(Detector):
    """Two players exchanged knife damage within 4s; one survives, one
    dies. Neutral polarity — the survivor is credited as primary actor.
    """

    key = HighlightType.KNIFE_FIGHT

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        # Per (round, attacker→victim) earliest knife damage tick.
        knife_dmg: dict[tuple[int, int, int], int] = {}
        for d in ctx.iter_damages():
            if not is_knife(d.weapon):
                continue
            if d.attacker is None or d.victim is None or d.attacker == d.victim:
                continue
            dmg_key = (d.round_num, d.attacker, d.victim)
            if dmg_key not in knife_dmg or d.tick < knife_dmg[dmg_key]:
                knife_dmg[dmg_key] = d.tick

        # Knife-kill rows.
        knife_kills: list[tuple[int, int, int, int]] = []
        for k in ctx.iter_kills():
            if not is_knife(k.weapon):
                continue
            if k.attacker is None or k.victim is None:
                continue
            knife_kills.append((k.round_num, k.attacker, k.victim, k.tick))

        out: list[HighlightCandidateDetected] = []
        emitted: set[tuple[int, int]] = set()  # (round, survivor)
        for round_num, attacker, victim, tick in knife_kills:
            # Only fire when at least one participant is a friend.
            if attacker not in ctx.friends and victim not in ctx.friends:
                continue
            victim_dmg_tick = knife_dmg.get((round_num, victim, attacker))
            if victim_dmg_tick is None:
                continue
            if abs(victim_dmg_tick - tick) > KNIFE_FIGHT_TICK_WINDOW:
                continue
            if attacker not in ctx.friends:
                # Survivor isn't a friend; the victim's ``got_knifed``
                # already covers the friend's side.
                continue
            if (round_num, attacker) in emitted:
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.KNIFE_FIGHT,
                    player_steam_id=attacker,
                    round_number=round_num,
                    tick_start=min(victim_dmg_tick, tick),
                    tick_end=max(victim_dmg_tick, tick),
                    description=f"Knife fight won, round {round_num}",
                )
            )
            emitted.add((round_num, attacker))
        return out


__all__ = ["KNIFE_FIGHT_TICK_WINDOW", "KnifeFightDetector"]
