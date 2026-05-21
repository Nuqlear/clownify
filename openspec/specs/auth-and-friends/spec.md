# auth-and-friends Specification

## Purpose
TBD - created by archiving change bootstrap-clownify. Update Purpose after archive.
## Requirements
### Requirement: Steam OpenID 2.0 sign-in

The system SHALL authenticate users via Steam OpenID 2.0. The login flow SHALL redirect the user to `https://steamcommunity.com/openid/login`, accept the verified return, and validate the OpenID response signature against Steam's discovery endpoint before establishing a session.

#### Scenario: Successful Steam sign-in
- **WHEN** a user completes the Steam OpenID flow and the response signature validates
- **THEN** the system extracts the verified SteamID64 from the response and proceeds to authorization

#### Scenario: Signature validation failure
- **WHEN** an OpenID return arrives with an invalid signature or replayed nonce
- **THEN** the system rejects the login with HTTP 401 and does not create a session

### Requirement: SteamID allow-list authorization scoped to authenticated endpoints

After a successful Steam sign-in, the system SHALL check whether the verified SteamID is associated with a `players` row where `is_friend = true`. Only allow-listed SteamIDs SHALL be granted access to authenticated endpoints (friend onboarding, per-friend credential editing, and the admin panel). The SteamID matching the `ADMIN_STEAMID` environment variable SHALL additionally be granted the admin role on every login. Public read-only endpoints (feed, match detail, profiles, leaderboard) SHALL be accessible regardless of sign-in or allow-list status.

#### Scenario: Non-friend Steam account attempts sign-in
- **WHEN** a Steam account whose SteamID is not in `players` or is in `players` with `is_friend = false` completes sign-in
- **THEN** the system displays an "Ask the admin to add you" landing page and does not create an authenticated session

#### Scenario: Friend signs in
- **WHEN** a SteamID in the allow-list (`is_friend = true`) completes sign-in
- **THEN** the system creates a session and the user role is `player` (or `admin` if SteamID matches `ADMIN_STEAMID`)

#### Scenario: Admin SteamID detection
- **WHEN** a SteamID equal to `ADMIN_STEAMID` completes sign-in
- **THEN** the system creates a session with the admin role and the row is auto-promoted to `is_friend = true` if not already

#### Scenario: Anonymous request to a public read endpoint
- **WHEN** an anonymous (no-session) request hits a public read endpoint such as `/api/feed` or `/api/match/:id`
- **THEN** the system serves the response without redirecting or prompting for sign-in

#### Scenario: Anonymous request to an authenticated endpoint
- **WHEN** an anonymous request hits `/api/admin/*`, `/api/me/*`, or `/api/onboarding`
- **THEN** the system returns HTTP 401 and the frontend redirects the user to `/login`

### Requirement: Friend self-serve onboarding

A first-time friend sign-in SHALL be detected by the absence of valid credentials in `player_credentials` for that SteamID. The system SHALL present a single-screen onboarding form that collects the friend's Premier auth code and a starting share code, validate both client- and server-side, and on success activate the friend (set `is_active = true`) so the ingestion service starts polling them.

#### Scenario: First sign-in onboarding
- **WHEN** an allow-listed friend signs in for the first time
- **THEN** the system redirects them to `/onboarding` showing fields for `auth_code` and `latest_share_code`

#### Scenario: Successful onboarding
- **WHEN** a friend submits a syntactically valid auth code and share code
- **THEN** the system encrypts both via Fernet, writes them to `player_credentials`, sets `is_active = true`, and redirects to the feed

#### Scenario: Invalid format submitted
- **WHEN** a friend submits an auth code or share code that does not match the expected format
- **THEN** the system rejects the submission with a per-field error message and does not write to `player_credentials`

### Requirement: Fernet-encrypted credential storage

The system SHALL encrypt `player_credentials.auth_code` and `player_credentials.latest_share_code` at rest using `cryptography.fernet`. The Fernet key SHALL be derived from the `SECRET_KEY` environment variable. The decryption SHALL happen only inside the match-ingest service process at the moment of use.

#### Scenario: Direct DB inspection of credentials
- **WHEN** an operator queries `SELECT auth_code FROM player_credentials` directly
- **THEN** the returned value is opaque Fernet ciphertext, not the cleartext auth code

#### Scenario: Missing SECRET_KEY at startup
- **WHEN** the system starts without `SECRET_KEY` set
- **THEN** the system fails to start with a clear error message identifying the missing variable

### Requirement: Server-side session cookies

The system SHALL issue HTTP-only, SameSite=Lax session cookies after a successful login. Each session SHALL be backed by a `sessions` row with `(session_id, steam_id, created_at, expires_at)` and SHALL be invalidated on logout.

#### Scenario: Logout invalidates session
- **WHEN** a logged-in user issues a logout request
- **THEN** the corresponding `sessions` row is deleted and the cookie is cleared

#### Scenario: Expired session
- **WHEN** a request arrives with a session cookie whose `expires_at` is in the past
- **THEN** the request is treated as unauthenticated and the row is removed lazily

### Requirement: Admin player management

The admin role SHALL be able to add, edit, and unmark friends through an admin API. Adding a friend SHALL accept either a raw SteamID64 or a Steam profile URL; profile URLs SHALL be resolved to SteamID64 via the Steam Web API. Unmarking SHALL set `is_friend = false` without deleting the row or any historical data.

#### Scenario: Add by profile URL
- **WHEN** the admin submits `https://steamcommunity.com/id/somevanity/` to the add-player endpoint
- **THEN** the system resolves the vanity URL to a SteamID64 via the Steam Web API and inserts or updates the `players` row with `is_friend = true`

#### Scenario: Unmark a friend
- **WHEN** the admin unmarks a friend
- **THEN** `players.is_friend` becomes `false`, the friend can no longer sign in, the ingestion service stops polling them on the next tick, and all their historical stats and highlights remain queryable

### Requirement: Optional friend alias

Each friend SHALL have an optional `alias` field, settable by the admin. When set, the alias SHALL be preferred over the Steam display name everywhere in the UI. When absent, the cached Steam `display_name` SHALL be used.

#### Scenario: Alias set
- **WHEN** the admin sets alias "Adam" for a friend whose Steam name is "ÄkSh4d0w_777"
- **THEN** all feed cards, leaderboards, profiles, and match views show "Adam"

#### Scenario: Alias cleared
- **WHEN** the admin clears the alias
- **THEN** the UI falls back to the cached Steam display name

### Requirement: Friend can edit only their own credentials

A friend with the `player` role SHALL be able to view and update only their own `player_credentials`. The admin role SHALL be able to view (but not see decrypted) and reset any friend's credentials.

#### Scenario: Friend updates own auth code
- **WHEN** a friend posts a new auth code to `/me/credentials`
- **THEN** the system overwrites their own row and acknowledges success

#### Scenario: Friend attempts to update another friend's credentials
- **WHEN** a friend posts to an endpoint targeting another friend's credentials
- **THEN** the system returns HTTP 403

