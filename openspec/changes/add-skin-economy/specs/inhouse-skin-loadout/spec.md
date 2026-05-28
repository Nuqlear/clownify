## ADDED Requirements

### Requirement: Signed roster loadout endpoint

The system SHALL expose a backend endpoint that returns the equipped loadouts
of a live lobby's rostered players in a plugin-consumable form, authorized by
an HMAC token signed with a secret dedicated to this endpoint (distinct from
the matchzy config secret).

#### Scenario: Valid token returns roster loadouts

- **WHEN** the loadout endpoint for a lobby is requested with a valid signed
  token
- **THEN** it returns, per rostered SteamID, the equipped skins as weapon
  defindex + paint-kit id + wear + pattern seed + StatTrak flag, rendered live
  from the database at request time

#### Scenario: Missing or invalid token is rejected

- **WHEN** the loadout endpoint is requested without a valid token
- **THEN** the request is rejected (unauthorized) and no loadout data is returned

#### Scenario: Unequipped players fall back to default

- **WHEN** a rostered player has no skin equipped for a weapon
- **THEN** the loadout for that weapon is omitted or marked default so the
  player keeps the vanilla skin

### Requirement: Custom skin plugin applies loadouts in match

The cs2-server image SHALL bundle a custom CounterStrikeSharp plugin that
fetches the lobby loadout from the signed endpoint and applies each rostered
player's equipped skins on spawn, using no MySQL and no external skin service.

#### Scenario: Plugin is bundled in the image

- **WHEN** the cs2-server image is built
- **THEN** the custom skin plugin is installed alongside matchzy / CSS / MetaMod
  and registered at container start

#### Scenario: Skins applied on spawn

- **WHEN** a rostered player spawns in a live inhouse match after the loadout
  has been delivered
- **THEN** that player's equipped skins are applied to their weapons in-game

#### Scenario: Non-rostered or unequipped players unaffected

- **WHEN** a player is not in the roster or has no equipped skins
- **THEN** they spawn with default weapons and the match is otherwise unaffected

### Requirement: Loadout delivery wired into lobby launch

The system SHALL deliver the signed loadout URL to the running cs2-server after
lobby scale-up using the existing RCON delivery path, so the plugin can fetch
it when the match loads.

#### Scenario: Loadout URL pushed after scale-up

- **WHEN** an inhouse lobby goes live and the cs2-server is up
- **THEN** the api Pod sends the signed loadout URL to the server over RCON
  (mirroring the matchzy config delivery)

#### Scenario: Skins are inhouse-server-only

- **WHEN** any match other than an inhouse lobby on the cs2-server is played
- **THEN** no custom skins are applied (skins never appear in Premier or
  official matchmaking)

#### Scenario: Delivery failure degrades gracefully

- **WHEN** the loadout URL cannot be delivered or fetched
- **THEN** the match still proceeds with default skins and the failure is logged
