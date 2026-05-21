# match-analysis Specification

## Purpose
TBD - created by archiving change bootstrap-clownify. Update Purpose after archive.
## Requirements
### Requirement: Demo parsing with awpy

The match-analysis service SHALL parse every successfully ingested demo using `awpy` and persist the parsed event surface to Postgres. Parsing SHALL be idempotent: re-parsing a demo SHALL replace the previously stored events, stats, and highlight candidates for that match in a single transaction.

#### Scenario: New demo enters the parse queue
- **WHEN** the match-ingest service marks a match as `download_status = "complete"`
- **THEN** the analysis service picks it up within a configurable poll interval (default 30 seconds), parses it, and on success marks the match `analysis_status = "complete"` with `analysis_completed_at` set

#### Scenario: Idempotent re-parse
- **WHEN** an admin triggers re-parse of a match that has already been analyzed
- **THEN** all `kills`, `damages`, `grenades`, `smokes`, `infernos`, `flashes`, `shots`, `footsteps`, `rounds`, `tick_snapshots`, per-player stats, and highlight candidates for that match are deleted and re-created in a single transaction

### Requirement: Persistence of the full event surface

For each parsed match, the service SHALL persist all of the following event tables, each row linked to its parent match: `kills`, `damages`, `grenades` (with throw position and trajectory), `smokes` (with center and lifetime), `infernos` (molotov/incendiary spread areas), `flashes` (with affected players and durations), `shots`, `footsteps`, `rounds`, and `tick_snapshots` (player positions and view angles downsampled to 8 Hz).

#### Scenario: Grenade trajectory persistence
- **WHEN** a match containing thrown grenades is parsed
- **THEN** every grenade has a `grenades` row with thrower SteamID, type, throw tick, throw position, velocity vector, and a trajectory array of (tick, x, y, z) points until the grenade settles, detonates, or expires

#### Scenario: Tick snapshot downsampling
- **WHEN** a match recorded at 64 tickrate is parsed
- **THEN** `tick_snapshots` contains one row per player per every 8th tick, capturing (x, y, z) position and (yaw, pitch) view angles

### Requirement: Per-player per-match stats catalog

For every player in every parsed match, the service SHALL compute and persist the full 🟢 + 🟡 stats catalog. The catalog SHALL include: kills, deaths, assists, K/D ratio, ADR, headshot percentage, HLTV rating 2.1, KAST percent, damage dealt, damage taken, MVP rounds, multi-kill counts (2K/3K/4K/5K), wallbang kills, no-scope kills, knife kills, smoke kills, flashes thrown, smokes thrown, molotovs thrown, HE grenades thrown, flash duration delivered, enemies flashed, teammates flashed, self-flashes, HE damage, molotov damage, total utility damage, flash assists, smoke effectiveness percent, opening kills, opening deaths, opening duel win percent, trade kills, trade deaths, trade percent, clutches attempted and won for 1v1 through 1v5, equipment value spent, equipment value saved, money received from teammates, money dropped to teammates, saves, per-buy-state K/D for pistol/eco/anti-eco/force/full rounds, and the per-side counters: `t_rounds`, `ct_rounds`, `t_round_wins`, `ct_round_wins`, `t_kills`, `ct_kills`, `t_deaths`, `ct_deaths`, `t_damage_dealt`, `ct_damage_dealt`, `t_opening_kills`, `ct_opening_kills`, `t_opening_deaths`, `ct_opening_deaths`. The per-side counters SHALL attribute each round to the side the player was actually on for that round, accounting for the halftime side flip; the round count SHALL include only rounds in which the player was alive at round start.

#### Scenario: Stat row per player per match
- **WHEN** a match with 10 distinct players is parsed
- **THEN** `match_player_stats` contains exactly 10 rows for that match, one per SteamID, each populated with every field in the catalog

#### Scenario: Friend and non-friend stats both stored
- **WHEN** a parsed match has 3 registered friends and 7 non-friends
- **THEN** stats rows are written for all 10 players regardless of `is_friend` status

#### Scenario: Per-side counters honor halftime flip
- **WHEN** a player starts the match on T-side, plays all 24 rounds of a 13–11 match (12 rounds T-side, 12 rounds CT-side after the halftime flip), scores 8 of their kills as T and 7 as CT, and dies 5 times as T and 6 times as CT
- **THEN** the `match_player_stats` row records `t_rounds = 12`, `ct_rounds = 12`, `t_kills = 8`, `ct_kills = 7`, `t_deaths = 5`, `ct_deaths = 6`

#### Scenario: Per-side round wins
- **WHEN** the player's team wins 9 of the 12 T-side rounds and 4 of the 12 CT-side rounds
- **THEN** the row records `t_round_wins = 9` and `ct_round_wins = 4`

#### Scenario: Per-side counters null on legacy rows
- **WHEN** a match parsed before this change is read without being re-parsed
- **THEN** the per-side counter columns are SQL `NULL`, not `0`, so downstream aggregations can distinguish "no data" from "zero"

#### Scenario: Per-side opening duels attributed to the side at the time
- **WHEN** the player wins 2 opening duels as T (rounds 3 and 8) and loses 1 opening duel as CT (round 18)
- **THEN** the row records `t_opening_kills = 2`, `t_opening_deaths = 0`, `ct_opening_kills = 0`, `ct_opening_deaths = 1`

### Requirement: Per-round metadata

For every parsed match, the service SHALL persist a `rounds` table including round number, outcome (T win / CT win), win type (bomb / time / elimination / defuse), round duration, opening kill SteamID, round-winning kill SteamID, MVP SteamID, bomb plant tick and (x, y, z) location if planted, bomb defuse tick and time remaining if defused, damage totals per team, equipment value per team, and utility used per team.

#### Scenario: Win type attribution
- **WHEN** a round ends with the bomb exploding
- **THEN** the `rounds` row records `win_type = "bomb"` and `winner_side = "T"`

#### Scenario: Defuse with time remaining
- **WHEN** a round ends by CT defusing the bomb with 2.34 seconds remaining
- **THEN** the `rounds` row records `win_type = "defuse"`, `defuse_tick`, and `defuse_time_remaining_seconds = 2.34`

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

### Requirement: Player profile caching

For every player encountered in a parsed demo (friend or not), the service SHALL upsert a `players` row with SteamID, last-seen timestamp, and cached display name, avatar URL, and VAC ban status fetched from the Steam Web API `GetPlayerSummaries` and `GetPlayerBans` endpoints. Cached values SHALL be refreshed lazily on access if older than 24 hours.

#### Scenario: First sighting of a new player
- **WHEN** parsing surfaces a SteamID not previously seen in `players`
- **THEN** the service inserts a new `players` row, immediately fetches Steam Web API summary and ban status, and stores the result with `last_summary_refresh = now()`

#### Scenario: Stale cache refresh on read
- **WHEN** a UI endpoint reads a `players` row whose `last_summary_refresh` is older than 24 hours
- **THEN** the service triggers an asynchronous refresh and serves the stale value to the caller without blocking

### Requirement: Admin-triggered re-parse

The admin SHALL be able to trigger re-parse of any individual match or all matches via an admin endpoint. Re-parse SHALL use the archived demo file (not refetch from Valve). Re-parse SHALL be cancellable and SHALL surface progress via match-level `analysis_status` values: `pending`, `running`, `complete`, `failed`, `cancelled`.

#### Scenario: Bulk re-parse cancelled mid-run
- **WHEN** the admin triggers re-parse of all matches and then issues a cancel
- **THEN** any match still in `pending` is reset to its prior status and any match currently `running` completes its current step before stopping, with its status set to `cancelled`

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

