## MODIFIED Requirements

### Requirement: Highlight candidate detection

The service SHALL run a set of detection rules against every parsed match to populate `highlight_candidates`. Detection SHALL emit candidates whose primary actor is a registered friend. For inverse lowlights where the friend is the *victim* of an opponent's action (`got_knifed` and `eco_victim`), the friend-filter SHALL be applied to `victim_steamid` instead of `attacker_steamid`. Each candidate SHALL include `match_id`, `round_number`, `type`, `player_steam_id`, `tick_start`, `tick_end`, `description`, `polarity`, `base_score`, `context_multiplier`, and `significance_score`.

Candidate types SHALL include the following groups:

**Positive — always emit:** `ace`, `clutch_1v5_won`, `multi_kill_3_in_5s`, `multi_kill_4_in_5s`, `multi_kill_5_in_5s`, `knife_kill`, `grenade_kill`, `smoke_kill`, `wallbang_multi`, `awp_multi_frag`, `awp_collat`, `ninja_defuse`, `util_heavy_round`, `pistol_round_mvp`, `triple_flash_assist`.

**Positive — gated by `clutch_is_meaningful`:** `clutch_1v2_won`, `clutch_1v3_won`, `clutch_1v4_won`.

**Positive — stakes-driven:** `round_winning_kill`, `lead_flip_round`, `streak_breaker`, `match_point_save`, `closer`, `clean_round`.

**Lowlight:** `team_kill`, `self_kill_grenade`, `self_kill_fall`, `self_flash_then_died`, `team_flash_long`, `team_damage_high`, `got_knifed`, `nade_in_hand_at_death`, `zero_damage_round`, `whiffed_awp`, `eco_victim`.

**Neutral:** `knife_fight`, `last_second_defuse`.

The `clutch_is_meaningful` gate SHALL hold when at least one of the following is true:

1. `round_number > 24` (overtime);
2. `clutcher_round_start_equip < 2000` AND average opponent `round_start_equip > 3500` (eco/half-buy vs full-buy);
3. `round_number >= 12` AND `|t_score_before - ct_score_before| <= 2` (late + close).

When the data required by a detector is not available in the parsed demo (e.g., per-tick `active_weapon` for `nade_in_hand_at_death`), the detector SHALL be skipped silently rather than emit an incomplete row.

#### Scenario: Ace by a registered friend
- **WHEN** a round contains 5 kills attributed to a single registered friend
- **THEN** a `highlight_candidates` row is created with `type = "ace"`, `polarity = "positive"`, the friend as `player_steam_id`, `base_score = 100`, and a non-null `context_multiplier`

#### Scenario: Ace by a non-friend
- **WHEN** a round contains 5 kills attributed to a non-friend player
- **THEN** no `highlight_candidates` row is created for that round

#### Scenario: Meaningful 1v3 clutch in OT
- **WHEN** a registered friend wins a 1v3 clutch in round 25 (first OT round)
- **THEN** a `clutch_1v3_won` row is created with `polarity = "positive"`

#### Scenario: Routine 1v3 clutch in a stomp
- **WHEN** a registered friend wins a 1v3 clutch in round 6 of a match scored 5-1, with the clutcher on full buy and opponents on eco
- **THEN** no `clutch_1v3_won` row is created; the clutch aggregate counter on `match_player_stats` is still incremented

#### Scenario: Late-and-close 1v2 clutch
- **WHEN** a registered friend wins a 1v2 clutch in round 18 of a match scored 9-8
- **THEN** a `clutch_1v2_won` row is created

#### Scenario: 12-2 closeout 1v3
- **WHEN** a registered friend wins a 1v3 clutch in round 15 of a match scored 12-2 (their side at match point)
- **THEN** no `clutch_1v3_won` row is created (gap is 10; the late-and-close gate requires gap ≤ 2; eco/buy gate does not apply on a 12-side stomp)

#### Scenario: Burst multi-kill tiering
- **WHEN** a friend records 4 kills inside a 320-tick window in one round
- **THEN** a `multi_kill_4_in_5s` row is created (and not `multi_kill_3_in_5s` for the same burst)

#### Scenario: Burst overlap with ace
- **WHEN** a friend records all 5 of their round kills inside a 320-tick window
- **THEN** both `ace` and `multi_kill_5_in_5s` rows are created — the catalog does not deduplicate across overlapping types

#### Scenario: Friend self-frags with own HE
- **WHEN** a registered friend's kill event has `attacker_steamid == victim_steamid` and weapon `hegrenade`
- **THEN** a `self_kill_grenade` row is created with `polarity = "lowlight"`

#### Scenario: Friend gets knifed by a non-friend
- **WHEN** a non-friend records a knife kill against a registered friend
- **THEN** a `got_knifed` row is created with the friend as `player_steam_id` and `polarity = "lowlight"`

#### Scenario: Friend gets pistol-fragged while loaded
- **WHEN** a registered friend with `round_start_equip_value >= 3500` is killed by an attacker whose `round_start_equip_value < 1500` using a pistol weapon
- **THEN** an `eco_victim` row is created with the friend as `player_steam_id` (victim) and `polarity = "lowlight"`

#### Scenario: AWP collateral (one-bullet double)
- **WHEN** a registered friend has two `weapon = "awp"` kills with the same attacker, both within 4 ticks of each other, and at least one row has `penetrated = true`
- **THEN** an `awp_collat` row is created with `polarity = "positive"` and `base_score = 60`

#### Scenario: Detector requires unavailable data
- **WHEN** the parsed demo does not expose per-tick `active_weapon` and the `nade_in_hand_at_death` detector runs
- **THEN** the detector emits no rows and the rest of the catalog still detects normally

### Requirement: Significance scoring for highlights

Each highlight SHALL be scored using a layered formula:

```
significance_score = round(base_score * play_weight * match_weight)
```

`base_score` SHALL be a per-type integer published in the analysis module. `play_weight` and `match_weight` SHALL be floats computed at detection time and persisted on the `highlight_candidates` row alongside `base_score` so the feed can re-rank without re-detection.

`play_weight` SHALL be:
- 1.0 by default;
- 1.5 if the kill ended the round;
- 2.0 if it ended a pistol round (round 1, 13, 25, 31, or any OT pistol);
- 1.2 multiplied with any of the above if the kill broke a 2+ round losing streak for the actor's team.

`match_weight` SHALL be:

```
match_weight = min(3.0, 1.0 + max(0, 1.5 - abs(t_score_before - ct_score_before) / 4) * (round_number / 24))
```

Late rounds in close games produce a multiplier approaching 3.0; round-1 events with any score gap produce ~1.0.

#### Scenario: Feed ranks by composed score
- **WHEN** the feed renders a match containing an `ace` (base 100, play_weight 1.0, match_weight 1.5, score 150), a `round_winning_kill` (base 25, play_weight 1.5, match_weight 2.1, score ≈ 79), and a `self_kill_grenade` (base 40, play_weight 1.0, match_weight 1.5, score 60)
- **THEN** the card teaser shows the ace and the round-winning kill (top 2 by `significance_score`) and a "+N more" link for the rest

#### Scenario: Same play scored differently by context
- **WHEN** a 1v2 clutch wins round 18 of a 9-9 game (match_weight ≈ 2.1) and an identical 1v2 wins round 4 of a 3-0 stomp (match_weight ≈ 1.1, fails the `clutch_is_meaningful` gate)
- **THEN** the OT one emits `clutch_1v2_won` and `round_winning_kill` at high score; the stomp one emits `round_winning_kill` only at low score

#### Scenario: match_weight cap
- **WHEN** a kill occurs in OT round 31 of a tied 15-15 game
- **THEN** the persisted `match_weight` value is capped at 3.0

## ADDED Requirements

### Requirement: Highlight polarity and rendering metadata

Every row in `highlight_candidates` SHALL include a `polarity` field with one of three values: `positive`, `lowlight`, `neutral`. Polarity SHALL be set by the detector at emission time. The frontend uses polarity to render lowlights and neutrals with a visually distinct treatment from positive highlights. Existing rows from the prior catalog SHALL be backfilled with `polarity = "positive"` because every prior highlight type was positive.

#### Scenario: Backfilled rows are positive
- **WHEN** the migration runs on a database with existing `highlight_candidates` rows
- **THEN** every existing row has `polarity = "positive"`, `base_score = significance_score` (the pre-migration column value), and `context_multiplier = 1.0`

#### Scenario: New lowlight emission
- **WHEN** the detector emits a `team_kill` event
- **THEN** the row has `polarity = "lowlight"` regardless of base_score or stakes multiplier values

#### Scenario: Neutral knife fight
- **WHEN** two friends exchange knife hits within 4 seconds and one survives
- **THEN** a `knife_fight` row is created with `polarity = "neutral"` for both participants

### Requirement: Round-level and match-level stakes computation

For every parsed match, the service SHALL compute and persist running pre-round scores (`t_score_before`, `ct_score_before`) on every `rounds` row, plus a per-actor "losing streak length" so detectors can read those values without re-walking the round history. Stakes computations downstream of these values SHALL be deterministic given the same round outcomes.

#### Scenario: Score-before persistence
- **WHEN** a match's rounds are parsed
- **THEN** every `rounds` row carries the cumulative T-side and CT-side score going into that round, with round 1 carrying `t_score_before = ct_score_before = 0`

#### Scenario: Losing streak detection
- **WHEN** team T lost rounds 5, 6, and 7 and won round 8
- **THEN** the `round_winning_kill` row for round 8's last kill records `play_weight = 1.5 * 1.2 = 1.8` (round-ending × streak-breaker)

### Requirement: Dropped detector types are not re-emitted on re-parse

The detector module SHALL no longer emit `clutch_1v1_won`, `double`, `triple`, or `quadkill` rows. Old rows of these types persist in the table until their parent match is re-parsed; on re-parse, the per-match replace-all transaction removes them.

#### Scenario: Re-parse removes dropped types
- **WHEN** a match previously analyzed under the old catalog is re-parsed under the new catalog
- **THEN** no `highlight_candidates` row of type `clutch_1v1_won`, `double`, `triple`, or `quadkill` exists for that match after the re-parse transaction commits

#### Scenario: Old rows still queryable until re-parse
- **WHEN** a match has not been re-parsed since the catalog change
- **THEN** existing `clutch_1v1_won` / `double` / `triple` / `quadkill` rows remain visible in the feed and Match Detail Highlights tab, with their original `significance_score` preserved
