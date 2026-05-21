# match-ingest Specification

## Purpose
TBD - created by archiving change bootstrap-clownify. Update Purpose after archive.
## Requirements
### Requirement: Dedicated throwaway Steam bot account

The match-ingest service SHALL connect to Steam only as a dedicated throwaway account, never as the admin's or any friend's primary Steam account. Credentials for the bot account SHALL be supplied via environment variables and SHALL NOT be reusable across the rest of the system.

#### Scenario: Configuration missing bot credentials
- **WHEN** the service starts without `STEAM_BOT_USERNAME`, `STEAM_BOT_PASSWORD`, or `STEAM_BOT_SHARED_SECRET` set
- **THEN** the service fails to start with an error message identifying the missing variable

#### Scenario: Bot login on startup
- **WHEN** the service starts with valid bot credentials
- **THEN** the bot logs into Steam, generates a current TOTP from `STEAM_BOT_SHARED_SECRET`, and presents game presence as app 730 (CS2) without invoking the CS2 binary

### Requirement: Configurable polling interval for friend match history

The service SHALL poll each registered friend's Premier match history on a configurable interval. The default interval SHALL be 5 minutes. The admin SHALL be able to change the interval at runtime through the admin panel without restarting the service.

#### Scenario: Default interval
- **WHEN** the service starts and no `MATCH_FETCH_INTERVAL_SECONDS` override is set
- **THEN** the polling loop ticks every 300 seconds

#### Scenario: Admin updates interval through API
- **WHEN** an admin posts a new interval to the config endpoint
- **THEN** the next polling tick uses the new interval and the change is persisted to the config table

### Requirement: Share-code chain resolution per friend

For each registered friend that has an active auth code and at least one known share code, the service SHALL request the Game Coordinator for any newer matches and follow the share-code chain to discover all subsequent matches until the chain ends. The latest discovered share code SHALL be persisted to `player_credentials.latest_share_code` after a successful poll.

#### Scenario: New match available
- **WHEN** the poll fires for a friend whose latest known share code resolves to a "next" share code via the GC
- **THEN** the new match's metadata, demo URL, and share code are captured and `latest_share_code` is updated

#### Scenario: No new matches
- **WHEN** the poll fires and the GC returns no chain continuation for the friend's latest share code
- **THEN** the service records the successful poll and leaves `latest_share_code` unchanged

### Requirement: Demo download, decompression, and archival

Every newly discovered demo SHALL be downloaded from the Valve CDN, decompressed from `.dem.bz2` to `.dem`, and stored in the demo archive keyed by Steam match ID. The compressed `.dem.bz2` SHALL also be retained for re-parsing in future changes.

#### Scenario: Successful download
- **WHEN** a new demo URL is captured from the GC
- **THEN** the service downloads the `.dem.bz2`, writes both compressed and decompressed copies to the demo archive, and creates a `matches` row with `download_status = "complete"`

#### Scenario: Download failure
- **WHEN** the demo URL returns an error or the downloaded file fails integrity checks
- **THEN** the service records `download_status = "failed"`, logs the error, and schedules a retry on the next poll up to 3 attempts before giving up

### Requirement: Match deduplication by Steam match ID

The service SHALL deduplicate matches by Steam match ID. A match polled independently by multiple registered friends SHALL result in exactly one `matches` row and exactly one archived demo file.

#### Scenario: 5-stack match polled by multiple friends
- **WHEN** five registered friends each poll a match they all played in
- **THEN** exactly one `matches` row exists, exactly one demo is archived, and the match's `match_players` table contains rows for all five friends

### Requirement: Admin-triggered backfill

The admin SHALL be able to trigger a one-shot backfill of the last K days of Premier match history for a selected subset of registered friends. The backfill SHALL run independently of the steady-state polling loop and SHALL NOT alter the steady-state `latest_share_code` if it would skip a chain forward incorrectly.

#### Scenario: Backfill last 30 days for selected friends
- **WHEN** the admin requests a 30-day backfill for friends A and B
- **THEN** the service walks each friend's share-code chain backwards as far as available up to the 30-day Valve window, downloads each discovered demo, and ingests them in chronological order

#### Scenario: Backfill respects Valve's 30-day share-code window
- **WHEN** the admin requests a backfill window longer than 30 days
- **THEN** the service caps the effective window at 30 days and surfaces a warning explaining Valve's share-code expiry policy

### Requirement: Game-mode filtering to Premier only

The service SHALL ingest only Premier-mode matches. Casual, deathmatch, wingman, and any other CS2 game modes returned by the GC SHALL be ignored at the ingest layer.

#### Scenario: Non-Premier match in chain
- **WHEN** a share-code chain returns a non-Premier match
- **THEN** the service skips it without creating a `matches` row and continues walking the chain

### Requirement: Failure isolation between friends

A failure to poll one friend SHALL NOT prevent polling of other friends in the same tick. Each per-friend operation SHALL run with its own error boundary and its failures logged independently.

#### Scenario: One friend's poll raises an exception
- **WHEN** polling friend A raises any exception
- **THEN** the service logs the error against friend A, marks friend A's `last_poll_status = "error"`, and proceeds to poll friends B, C, D normally on the same tick

