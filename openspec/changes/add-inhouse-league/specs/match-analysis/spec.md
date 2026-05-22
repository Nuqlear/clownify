## ADDED Requirements

### Requirement: match_type enum extended to include inhouse

The existing `matches.match_type` enum (today: `premier` | `competitive` | `wingman`) SHALL be extended with one new value: `inhouse`. The column SHALL remain NOT NULL (existing rows already carry one of the three Valve values via the bootstrap-clownify rank-read step). Premier ingest SHALL continue to insert rows with `match_type = "premier"` (or `"competitive"` / `"wingman"`) as read from `m_iCompetitiveRankType`. The inhouse league SHALL insert rows with `match_type = "inhouse"` directly without a rank-read. No separate `source` column is added — the enum value `inhouse` carries that distinction.

#### Scenario: Existing rows unchanged by the migration
- **WHEN** the migration adds the `inhouse` value to the `match_type` enum
- **THEN** existing rows keep their current `match_type` values (`premier` / `competitive` / `wingman`); no row is rewritten

#### Scenario: Inhouse insert sets match_type=inhouse
- **WHEN** the inhouse league receives a demo and inserts a `matches` row
- **THEN** the row has `match_type = "inhouse"`

#### Scenario: Premier ingest is unchanged
- **WHEN** the existing ingest worker inserts a row from a share-code chain
- **THEN** the row has `match_type` set per the GC's mode bitfield (`premier`, `competitive`, or `wingman`) exactly as before

### Requirement: Parse pipeline is match-type-agnostic

The parser-worker `parse` job SHALL claim, stage, and parse demos identically regardless of `matches.match_type`. Per-event tables (`kills`, `damages`, `grenades`, `smokes`, `infernos`, `flashes`, `shots`, `footsteps`, `rounds`, `tick_snapshots`), `match_player_stats`, and `highlight_candidates` SHALL be populated the same way for every match type.

#### Scenario: Inhouse demo parses to the same tables
- **WHEN** an inhouse demo is parsed
- **THEN** the parse run writes rows to every per-event table, `match_player_stats`, and `highlight_candidates` exactly as it would for a Premier demo of the same length and player count

#### Scenario: m_iCompetitiveRankType skip for inhouse
- **WHEN** the parser-worker stages a demo whose `matches.match_type = "inhouse"`
- **THEN** the pre-parse `m_iCompetitiveRankType` peek is skipped (inhouse matches are not subject to `INGEST_PREMIER_ONLY` filtering); the demo proceeds directly to the full parse path

### Requirement: Post-parse season-scoped rating update step

After a successful parse, the parser-worker SHALL run a rating-update step exactly when `matches.match_type = "inhouse"`. The step SHALL look up the `inhouse_lobbies` row linked to the parsed match, derive the season from `inhouse_lobbies.season_id`, compute per-player ELO deltas using the team identity recorded in `inhouse_lobbies.team_a_player_ids` / `team_b_player_ids` and the team-identity scores derived from per-round outcomes, and write the resulting rows into `inhouse_rating_history` scoped to that season. The step SHALL update `player_inhouse_rating` rows keyed by `(season_id, player_steam_id)`. The step SHALL be a no-op for `match_type = "premier"`.

#### Scenario: Rating step runs only for inhouse and writes season-scoped history
- **WHEN** the parser completes a `match_type = "inhouse"` match created in season X
- **THEN** the rating-update step writes ten `inhouse_rating_history` rows all carrying `season_id = X` and updates ten `player_inhouse_rating` rows scoped to `(X, player_steam_id)`; for a `match_type = "premier"` match the step is skipped entirely

#### Scenario: Rating step uses the lobby's season even if a newer season is now active
- **WHEN** the lobby was created in season X, season X was closed, season Y is now active, and the parse completes
- **THEN** the rating step writes history rows with `season_id = X` and updates the season-X rating rows (never the season-Y rows)

#### Scenario: Rating step failure does not roll back parse output
- **WHEN** the post-parse rating-update step raises an exception (e.g., a missing `inhouse_lobbies` link)
- **THEN** the parse output (events, stats, highlights) remains committed, the `matches.analysis_status` stays `complete`, and the rating-update failure is logged for admin retry; the next admin-triggered re-parse SHALL retry the rating step under its idempotency guard
