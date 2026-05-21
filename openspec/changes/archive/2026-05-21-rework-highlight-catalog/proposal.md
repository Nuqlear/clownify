## Why

The current `highlight_candidates` catalog detects ~18 "shoutcaster" events (aces, multi-kills, 1vN clutches, ninja defuses, util-heavy rounds, knife/grenade/smoke kills) and ranks them by a hand-picked `significance_score`. For a 5-friend Premier squad this surfaces three real problems:

1. **Significance models rarity, not interestingness.** A 1v2 clutch in round 4 of a 3-0 stomp scores identically to one in round 24 of a 12-12 tied OT-bound game. Match closeness, round-deciding timing, and lead swing are not in the score.
2. **Common "highlights" aren't highlights.** Every match produces several doubles, triples, 1v1 clutches, and quadkills. They aren't surprising — and surfacing them dilutes the genuinely shareable moments.
3. **Lowlights and comedy aren't modeled at all.** What friends actually clip and share is "you bounced an HE off the wall and killed yourself" or "you got knifed." None of those are detected today; the system is shaped like an esports highlight reel, not a friend group's clip dump.

This change reshapes the catalog around what's actually share-worthy in a private 5-stack.

## What Changes

- **Compress the existing skill catalog**: drop `clutch_1v1_won`, `double`, `triple`, `quadkill` from the detector output. The aggregate counts still live in `match_player_stats`; they're just not promoted to `highlight_candidates` rows.
- **Gate the remaining 1vN clutches** (1v2/1v3/1v4) behind `clutch_is_meaningful` — only emit when at least one of these holds: round in overtime; clutcher was on eco/half-buy vs full-buy opponents; late regulation (round ≥ 12) with a close score (gap ≤ 2). `1v5` and `ace` always emit.
- **Split the 5-second multi-kill** into three explicit tiers: `multi_kill_3_in_5s`, `multi_kill_4_in_5s`, `multi_kill_5_in_5s`. The burst shape is what's interesting; tiering lets the UI render appropriately.
- **Layer significance scoring** as `significance = base * play_weight * match_weight` instead of a flat integer. Same play in a 12-12 OT round scores ~2× the same play in round 4 of a stomp.
- **Add `polarity` column** to `highlight_candidates` (`positive` | `lowlight` | `neutral`), plus persist `base_score` and `context_multiplier` alongside the final `significance_score` so re-ranking is possible without re-detection.
- **Add Category B "round/match drama" detectors**: `round_winning_kill`, `lead_flip_round`, `streak_breaker`, `match_point_save`, `closer`, `clean_round` (`pistol_round_mvp` already exists, kept).
- **Add Category C lowlight detectors**: `team_kill`, `self_kill_grenade`, `self_kill_fall`, `self_flash_then_died`, `team_flash_long`, `team_damage_high`, `got_knifed`, `nade_in_hand_at_death`, `zero_damage_round`, `whiffed_awp`, `eco_victim`.
- **Add `awp_collat`** (Category D): two AWP kills with the same attacker within 4 ticks, at least one row with `penetrated=true` — i.e. one-bullet double.
- **Add Category E "neutral" detectors**: `knife_fight`, `last_second_defuse`, `triple_flash_assist`.
- **Friend filter unchanged for primary actors** of both positive highlights and lowlights — we only log lowlights about *our* people, not strangers fumbling in the same match.
- **Frontend updates**: extend `prettyHighlightType` mapping for all new types; render lowlights with a distinct visual (clown/red accent vs the current accent-colored bar); split Match Detail Highlights tab so lowlights are visible without crowding the positive list.
- **Deferred (drop if data not yet extracted)**: `nade_in_hand_at_death` depends on per-tick `active_weapon`. Implement only if the data is cheap to add; skip otherwise without blocking the change.

## Capabilities

### Modified Capabilities
- `match-analysis`: highlight catalog rule set is expanded (lowlights + drama), gated (clutches), retuned (compressed score table), and refactored (multiplicative context-weight layer). The `highlight_candidates` schema gains `polarity`, `base_score`, `context_multiplier`.
- `web-ui`: `HighlightRead` / `FeedHighlightTeaser` schemas gain `polarity`; `prettyHighlightType` mapping extended; lowlights render distinctly in feed cards and Match Detail Highlights tab.

### New Capabilities

_None — this change reshapes an existing capability._

## Impact

- **Schema**: one Alembic migration to add `highlight_candidates.polarity` (string, enum-checked), `highlight_candidates.base_score` (int), `highlight_candidates.context_multiplier` (numeric/float). Existing rows backfill: polarity inferred from type, base_score = old significance_score, context_multiplier = 1.0.
- **Re-parse**: bootstrap-clownify already supports admin-triggered re-parse; running it match-by-match against the new detectors is the recommended path to repopulate highlights with the new catalog. No data loss because per-match analysis already runs in a single replace-all transaction.
- **Frontend**: feed cards and the Highlights tab need light visual updates to handle lowlights; no new routes or API endpoints.
- **No worker hot-reload**: parser-worker must be restarted (`docker compose restart parser-worker`) before the new detectors take effect — standard for any change under `app/analysis/`.
- **Tests**: extend `tests/test_highlights.py` with one case per new detector; the real-demo integration test (`tests/integration/test_parser_real_demo.py`) gains assertions on at least one lowlight type that appears in the fixture demo.
- **Out of scope**: data-driven empirical-rarity scoring (replace the hand-tuned `base` table with `-log(observed_frequency)`); video highlight rendering; per-user lowlight-visibility preferences; UI redesign of the feed beyond the lowlight rendering touch.
