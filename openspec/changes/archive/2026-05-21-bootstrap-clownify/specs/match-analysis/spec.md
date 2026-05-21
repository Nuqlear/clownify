## ADDED Requirements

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

For every player in every parsed match, the service SHALL compute and persist the full 🟢 + 🟡 stats catalog. The catalog SHALL include: kills, deaths, assists, K/D ratio, ADR, headshot percentage, HLTV rating 2.1, KAST percent, damage dealt, damage taken, MVP rounds, multi-kill counts (2K/3K/4K/5K), wallbang kills, no-scope kills, knife kills, smoke kills, flashes thrown, smokes thrown, molotovs thrown, HE grenades thrown, flash duration delivered, enemies flashed, teammates flashed, self-flashes, HE damage, molotov damage, total utility damage, flash assists, smoke effectiveness percent, opening kills, opening deaths, opening duel win percent, trade kills, trade deaths, trade percent, clutches attempted and won for 1v1 through 1v5, equipment value spent, equipment value saved, money received from teammates, money dropped to teammates, saves, and per-buy-state K/D for pistol/eco/anti-eco/force/full rounds.

#### Scenario: Stat row per player per match
- **WHEN** a match with 10 distinct players is parsed
- **THEN** `match_player_stats` contains exactly 10 rows for that match, one per SteamID, each populated with every field in the catalog

#### Scenario: Friend and non-friend stats both stored
- **WHEN** a parsed match has 3 registered friends and 7 non-friends
- **THEN** stats rows are written for all 10 players regardless of `is_friend` status

### Requirement: Per-round metadata

For every parsed match, the service SHALL persist a `rounds` table including round number, outcome (T win / CT win), win type (bomb / time / elimination / defuse), round duration, opening kill SteamID, round-winning kill SteamID, MVP SteamID, bomb plant tick and (x, y, z) location if planted, bomb defuse tick and time remaining if defused, damage totals per team, equipment value per team, and utility used per team.

#### Scenario: Win type attribution
- **WHEN** a round ends with the bomb exploding
- **THEN** the `rounds` row records `win_type = "bomb"` and `winner_side = "T"`

#### Scenario: Defuse with time remaining
- **WHEN** a round ends by CT defusing the bomb with 2.34 seconds remaining
- **THEN** the `rounds` row records `win_type = "defuse"`, `defuse_tick`, and `defuse_time_remaining_seconds = 2.34`

### Requirement: Highlight candidate detection

The service SHALL run a set of detection rules against every parsed match to populate `highlight_candidates`. Detection SHALL only emit candidates whose primary actor (e.g., the killer for a multi-kill, the survivor for a clutch) is a registered friend. Each candidate SHALL include match_id, round, type, player_steam_id, tick_start, tick_end, description, and significance_score. Candidate types SHALL include at minimum: ace, quadkill, triple, double, 1v1 clutch won, 1v2 clutch won, 1v3 clutch won, 1v4 clutch won, 1v5 clutch won, multi-kill within 5 seconds, knife kill, grenade kill, wallbang multi-kill, smoke kill, AWP multi-frag, ninja defuse, pistol round MVP, and util-heavy round (50+ damage from grenades by one friend).

#### Scenario: Ace by a registered friend
- **WHEN** a round contains 5 kills attributed to a single registered friend
- **THEN** a `highlight_candidates` row is created with `type = "ace"`, the friend as `player_steam_id`, `significance_score = 100`, and tick range covering the first to last kill

#### Scenario: Ace by a non-friend
- **WHEN** a round contains 5 kills attributed to a non-friend player
- **THEN** no `highlight_candidates` row is created for that round

#### Scenario: Overlapping highlight types
- **WHEN** a friend gets a 5K that is also a knife-and-AWP combo round
- **THEN** the service emits a separate `highlight_candidates` row for each matching type (ace, plus knife multi-kill, plus AWP multi-frag) so the UI can present multiple framings

### Requirement: Significance scoring for highlights

Each highlight type SHALL have a deterministic significance score so the feed can rank teaser highlights consistently. Scores SHALL approximate: ace = 100, 1v5 clutch = 95, 1v4 clutch = 90, quadkill = 80, 1v3 clutch = 75, ninja defuse = 70, triple = 50, 1v2 clutch = 45, AWP multi-frag = 40, wallbang multi-kill = 35, util-heavy round = 30, pistol round MVP = 25, double = 15.

#### Scenario: Feed ranks highest-significance moments first
- **WHEN** the feed renders a match with an ace, a 1v3 clutch, and two doubles by registered friends
- **THEN** the card teaser shows the ace and the 1v3 clutch (top 2 by score) and a "+N more" link for the rest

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
