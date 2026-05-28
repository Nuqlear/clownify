## ADDED Requirements

### Requirement: Named cases with weighted drop tables

The system SHALL offer exactly three cases — `djet`, `envy`, and `nuqlear` —
each with a configured price and a drop table of catalog skins with relative
weights. Case prices and drop tables SHALL live in seed/config data, never
hard-coded in request handlers.

#### Scenario: Cases are listable with their contents

- **WHEN** a player requests the list of cases via the API
- **THEN** the response includes the three cases, each with its price and the
  set of possible skins and their tiers

#### Scenario: Drop weights are honored

- **WHEN** a case is opened many times
- **THEN** the distribution of granted skins follows the configured relative
  weights of that case's drop table

### Requirement: Opening a case

The system SHALL, on a case open, atomically charge the case price, draw one
skin from that case's weighted drop table server-side, roll its wear and
pattern seed, grant it to the player's inventory, and record the open in an
audit log — or reject the open if the player cannot afford it.

#### Scenario: Successful case open

- **WHEN** a player with sufficient balance opens a case
- **THEN** the case price is debited, exactly one skin is drawn and added to
  their inventory with a rolled wear and seed, and a case-open audit row is
  written referencing the granted instance and the RNG inputs

#### Scenario: Insufficient balance rejected

- **WHEN** a player with less than the case price opens a case
- **THEN** the open is rejected, no skin is granted, and no debit occurs

#### Scenario: RNG is server-authoritative and auditable

- **WHEN** a case is opened
- **THEN** the drawn skin is determined server-side and the RNG inputs (server
  seed and nonce) are stored so the draw can be audited afterward

#### Scenario: A retried open does not double-charge

- **WHEN** the same case-open request is retried after it already succeeded
- **THEN** the player is charged at most once and granted at most one skin
  (idempotent on the case-open event)

### Requirement: Skin upgrade

The system SHALL let a player stake an owned skin plus a fee to attempt an
upgrade toward a higher-value target skin, with a server-computed success
probability derived from the value ratio and a configured house edge. On
success the player receives the target skin; on failure the staked skin is
consumed per the configured rule.

#### Scenario: Successful upgrade

- **WHEN** a player stakes an owned skin and pays the fee and the upgrade
  succeeds
- **THEN** the staked skin is removed, a new instance of the target skin is
  granted, and the attempt is audit-logged

#### Scenario: Failed upgrade

- **WHEN** an upgrade attempt fails
- **THEN** no target skin is granted, the stake is consumed per the configured
  rule, and the attempt is audit-logged

#### Scenario: Success probability reflects value and house edge

- **WHEN** a player requests the odds for upgrading a given skin to a target
- **THEN** the returned probability is computed from the stake and target
  values and the configured house edge, and is clamped to a valid probability

#### Scenario: Cannot upgrade an unowned or already-staked skin

- **WHEN** a player attempts to upgrade a skin they do not own or that is part
  of another in-flight operation
- **THEN** the attempt is rejected and nothing changes
