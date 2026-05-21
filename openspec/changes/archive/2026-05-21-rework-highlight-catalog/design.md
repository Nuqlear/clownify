## Context

The current highlight detection (`backend/app/analysis/highlights.py`) was specced under `bootstrap-clownify` as a flat list of ~18 esports-style "shoutcaster" events with hand-picked integer significance scores. Real-world use on a 5-friend Premier squad surfaces three structural problems: scores rank by rarity not interestingness; "common" highlights (doubles, triples, 1v1 clutches) dilute the feed; and the funny stuff friends actually share — self-fragging with own nades, getting knifed, dropping the bomb mid-rotation — isn't detected at all.

This change reworks the catalog around the friend-group use case while preserving the underlying detection pipeline (Phase C of `parser_worker.parse_match`, friend-filter on primary actors, per-match transactional replace).

## Goals / Non-Goals

**Goals:**

- Promote moments that are *interesting*, not just *rare*. A meaningful 1v2 in OT should outrank a routine 1v3 in a stomp.
- Surface comedic lowlights (self-frags, whiffs, fumbles) alongside skill highlights, with visibly distinct rendering.
- Keep the change additive at the schema level — existing rows backfill cleanly with no data loss.
- Preserve the existing detection pipeline shape (one phase, single transaction, friend-filter on primary actor).

**Non-Goals:**

- Data-driven empirical-rarity scoring (replacing the hand-tuned base table with `-log(observed_frequency)`). Tabling until the dataset is large enough that empirical frequency stops being noise.
- Per-user lowlight-visibility preferences. Lowlights are on for everyone for now; if anyone objects we add a toggle later.
- Video highlight rendering. Out of scope for this change as it was for bootstrap-clownify.
- Replacing 2D replay infrastructure or deep-link generation.

## Decisions

### D1. Layered scoring: `base × match_weight × play_weight`

`match_weight` is round-scope ("does this round matter to the match?"); `play_weight` is event-scope ("does this specific event matter to the round?"). Both compose multiplicatively.

The current scheme is a flat integer per type. The new scheme separates *what kind of moment* it is (`base`) from *how much that moment mattered* (`context_multiplier`).

```
significance_score = base_score * play_weight * match_weight
```

- `base_score`: per-type integer, kept in code (smaller spread than today — see D3).
- `play_weight`: 1.0 default; 1.5 if the kill ended the round; 2.0 if it ended a pistol / round-13 / round-25 / OT round; 1.2 if it broke a 2+ round losing streak for the actor's team. Computed once per round from `RoundMeta`.
- `match_weight`: `1.0 + max(0, 1.5 - |score_diff| / 4) * (round_number / 24)`, capped at 3.0. Late rounds + close score → up to ~2.5× without the cap.

Both multipliers are persisted alongside the final score so the feed can re-rank without re-detection.

**Why multiplicative not additive:**
- Multiplicative composes the way taste works: a knife kill (`base=25`) in OT 12-12 (`stakes ≈ 2.1`) lands at 53, comparable to a meaningful 1v2 (25 × 1.5 × 2.1 ≈ 79) but lower — feels right. Additive would either inflate the floor or compress the ceiling.
- Multiplicative also handles the natural "boring moment" cap: if both multipliers are 1.0, score equals base — no penalty, just no bonus.

**Alternatives considered:**
- Flat integer + re-tuning (rejected — same problem, just rearranged digits).
- Single combined formula keyed off (type, round, score) lookup (rejected — opaque, hard to debug).
- Empirical rarity: `base = -log(P(type))` from observed corpus (rejected for v1 — dataset too small; deferred).

### D2. `clutch_is_meaningful` gate for 1v2/1v3/1v4

Most "clutches" in Premier aren't actually pressure situations. The clutcher's opponents have 30 HP and bad angles, the AWPer cleans up. Surfacing all of them dilutes the feed.

Gate:

```
clutch_is_meaningful =
    round_number > 24                                       # overtime
 OR (clutcher_round_start_equip < 2000
     AND avg(opponents_round_start_equip) > 3500)           # eco/half-buy vs full buy
 OR (round_number >= 12
     AND abs(t_score_before - ct_score_before) <= 2)        # late + close
```

`ace`, `clutch_1v5_won`, and the multi-kill burst tiers are **not** gated — they're always rare enough to be moments on their own.

**Why no explicit "match point" condition:** a naive `own_score == 12 OR opp_score == 12` also fires at 12-2 (stomp closeout). Match-point-that-actually-matters is fully captured by the "late round + close score" clause: 12-11 round 24 has gap 1 and round ≥ 12 → fits; 12-2 round 15 has gap 10 → doesn't.

**Why drop 1v1/double/triple/quad entirely:** every Premier match produces several of each. Aggregate counts already live in `match_player_stats`. When a triple actually matters (e.g. round-ending 3K in OT) it surfaces via `round_winning_kill` and `multi_kill_3_in_5s`, with the right stakes multiplier.

### D3. Multi-kill burst tiering

Today: one `multi_kill_5s` type with score 25 regardless of N.

New: three explicit tiers.

| Type | Base | Trigger |
|---|---|---|
| `multi_kill_3_in_5s` | 30 | 3 kills inside a 320-tick window |
| `multi_kill_4_in_5s` | 70 | 4 kills inside the same window |
| `multi_kill_5_in_5s` | 120 | 5 kills inside the same window (overlaps with `ace`; both fire) |

**Why explicit types vs scaled scores:** the UI shows highlight type labels in feed cards and the Match Detail Highlights tab. "4K in 5s" reads differently from "5K in 5s"; encoding that in `type` keeps the description honest. Storing N inside `description` only would force the frontend to parse strings.

### D4. `polarity` column

New column on `highlight_candidates`: enum `positive` | `lowlight` | `neutral`. Lowlights are stored in the same table with the same query patterns, but render with a distinct visual treatment.

**Why an enum, not a boolean:** the `neutral` bucket (knife fight where both players are friends, last-second defuse) is a real third category — neither boast nor shame. Boolean would force every neutral case into one of two buckets and lose the rendering signal.

**Why same table, not a `lowlights` table:** the pipeline, friend-filter logic, persistence transaction, deep-link generation, and 2D replay all already work on `highlight_candidates`. Splitting the table doubles the per-match write path for no benefit.

### D5. Cause-of-death distinction for grenade lowlights

CS does **not** have a "cook the grenade in your hand" mechanic — the fuse starts when the grenade leaves your hand, not when the throw button is pressed. So all self-fragging with own nades collapses into one detector:

| Type | Mechanism |
|---|---|
| `self_kill_grenade` | HE bounced off close geometry, HE lobbed (RMB) at feet, stood in own molly, etc. — anything where `kill.attacker_steamid == kill.victim_steamid` and weapon ∈ {hegrenade, molotov, inferno, incgrenade}. |
| `nade_in_hand_at_death` | Killed by an enemy weapon while at death tick `active_weapon` is a grenade and the player never threw a grenade this round. Distinct scenario: you died mid-prep. Depends on per-tick `active_weapon` from awpy. |

If `active_weapon` is not in the current ticks extraction, `nade_in_hand_at_death` is silently skipped. Adding it to `parser_props` is a one-line ask for a follow-up if the data lands.

### D6. Friend-filter behavior for lowlights

Friend-filter still applies to the *primary actor*: we log lowlights *about our friends*. We do not log a non-friend dropping the bomb in front of a friend. Inverse highlights (`got_knifed`, `got_ace_victim`) are special-cased: the friend is the *victim*, not the actor, so the friend-filter clause checks `kill.victim_steamid in friend_steam_ids` for those types. All other lowlights use the same `actor in friend_steam_ids` rule as positive highlights.

### D7. Data availability triage

Some detectors depend on data we may not yet extract. Each has a fallback decision:

| Detector | Required data | Fallback if missing |
|---|---|---|
| `nade_in_hand_at_death` | per-tick `active_weapon` | Skip silently. |
| `eco_victim` | per-player `round_start_equip_value` at attacker side | Already extracted (per CLAUDE.md `awpy 2.x quirks`); proceed. |

All other detectors use data already persisted by `match-analysis` chunk 5.

### D8. Backfill strategy

Existing `highlight_candidates` rows backfill as follows:
- `polarity = 'positive'` for all existing types (the current catalog is all positive).
- `base_score = significance_score` (existing column copied).
- `context_multiplier = 1.0`.

The dropped types (`clutch_1v1_won`, `double`, `triple`, `quadkill`) are not deleted by the migration. Re-parse via the existing admin-triggered re-parse endpoint will remove them per-match (each match's analysis is a replace-all transaction). Operators can re-parse opportunistically; until then the dropped types remain visible in old matches — which is fine, they were correctly detected at the time.

## Risks / Trade-offs

- **Score volatility during re-parse rollout**: scores will shift visibly for re-parsed matches vs not-yet-re-parsed matches. Mitigation: the feed only shows the top 2 highlights per match, and ranking within a single match is stable per-parse, so users see consistent ordering within any given match. Cross-match ranking on player profiles will be temporarily mixed.
- **`match_weight` cap is hand-picked at 3.0**: a round-1 fluke can't dominate, but the exact ceiling is a guess. Plan to tune from real data after a month of re-parsed matches.
- **Lowlight ratio is unknown**: if every match produces 10 lowlights and 2 positive highlights, the feed could feel mean. The detector thresholds (e.g. 50+ team damage for `team_damage_high`, 80+ for the kill-it counterpart; ≥45s alive + 0 damage for `zero_damage_round`) are conservative starting points; expect to tune up after seeing real data.
- **`nade_in_hand_at_death` is the only detector that depends on extracting new awpy data**. If `active_weapon` isn't available, that's one less lowlight type — not blocking. Document the gap in the spec and decide on the data extraction in a follow-up.
- **Inverse highlights are minimized**. `got_knifed` is the only inverse lowlight we keep — being knifed is a singular, visually obvious moment. We deliberately do NOT emit `got_ace_victim` (being one of 5 victims of someone else's ace is just "you got fragged 5 times in a row"), nor inverses for other ace-adjacent events. If the user later asks for more inverse coverage we can add it; the conservative default is to log a friend's own behavior, not other people's at them.
- **Bomb-fumble detectors are deferred entirely.** `failed_defuse_with_kit`, `bomb_drop_open`, and `bomb_carrier_dies_no_plant` were considered and cut. The detection heuristics (proximity-to-bomb proxies for defuse-started, spawn-centroid for dropped-bomb position) are fragile and the resulting "highlights" are more "tough luck" than comedy. Revisit if friends ask for them after seeing the rest of the catalog in production.

## Migration Plan

1. Land the schema migration (add `polarity`, `base_score`, `context_multiplier` to `highlight_candidates`; backfill existing rows per D8).
2. Land the detector changes (drop 4 types, gate 3 types, split 1 type, add ~20 new types, add scoring layer).
3. Restart `parser-worker` (workers don't hot-reload).
4. Run admin-triggered re-parse on a single match end-to-end to sanity-check output shape and polarity values.
5. Trigger bulk re-parse across the existing match corpus opportunistically. Old non-re-parsed matches retain their old highlights and that's fine.

## Open Questions

- Should `clutch_no_damage_taken` be a separate type or a `+1.3×` multiplier on existing clutch types? Plan calls for multiplier; revisit if it makes the score table opaque.
- Tune `match_weight` cap (currently 3.0) once we have real distribution data.
- Are inverse highlights (`got_knifed`, `got_ace_victim`) fun or mean for friends? Ship behind a default-on global toggle; let users disable per-account if it gets old.
