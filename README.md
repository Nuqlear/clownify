# clownify

A self-hosted CS2 dashboard for friends. Track Premier matches, replay rounds
on the map, and run a private 5v5 league.

[Quick start](#quick-start) · [Premier matches](#premier-matches) · [Inhouse league](#inhouse-league) · [Development](#development)

## Quick start

Start Docker and install GNU Make. Run `make prereqs` to check for k3d 5.6+,
kubectl 1.28+, Tilt 0.33+, and jq. It prints install hints for missing tools.

```sh
make prereqs
cp -n .env.example .env
```

For admin access, set `ADMIN_STEAMID` in `.env` to [your SteamID64](https://steamid.io/).
You can skip Steam setup if you're just working on the UI or API.

```sh
make up
```

Open [clownify](http://localhost:5173/) to see the feed. It starts empty.
[Tilt](http://localhost:10350/) shows startup progress and logs.

Leave `make up` running. Use `make down` in another terminal to stop the stack
and keep your data.

## Premier matches

One Steam bot handles demo downloads for the group. Each player adds their
own match history codes. clownify checks for new matches every five minutes.

<details>
<summary>Set up the Steam bot and API key</summary>

Fill in these settings in `.env`. See [.env.example](.env.example) for defaults.

| Setting | What to use |
| --- | --- |
| `ADMIN_STEAMID` | [Your SteamID64](https://steamid.io/) for the first admin sign-in |
| `STEAM_WEB_API_KEY` | A [Steam Web API key](https://steamcommunity.com/dev/apikey) |
| `SECRET_KEY` | A Fernet key for encrypting player codes |
| `STEAM_BOT_USERNAME`, `STEAM_BOT_PASSWORD` | Credentials for a dedicated Steam account |
| `STEAM_BOT_SHARED_SECRET` | The bot's base64 Steam Guard shared secret |

Generate `SECRET_KEY` once and keep it with your database. Changing it
makes saved player codes unreadable.

```sh
python3 -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
```

**Use a separate bot account.** The [Steam bridge](gc-bridge/README.md)
keeps the bot online in CS2 to look up demos. Enroll the bot in Steam Guard
with [steamguard-cli](https://github.com/dyc3/steamguard-cli) and save its
shared secret during setup. For an unencrypted account file, replace `BOT_ACCOUNT`
with the bot’s account name and read the value locally with `jq`.

```sh
steamguard setup
jq -r .shared_secret ~/.config/steamguard-cli/maFiles/BOT_ACCOUNT.maFile
```

Run `make up`. If Tilt is already running, [reload the configuration](#development)
for `api`, `ingest-worker`, and `gc-bridge`. Check [bridge health](http://localhost:9001/health)
for `logged_in` and `gc_ready`. Missing bot credentials leave the bridge in
no-login mode, where `/match-info` returns 503.

</details>

<details>
<summary>Add a player or track your own matches</summary>

1. **Admin** — Sign in with Steam, open [Admin](http://localhost:5173/admin),
   enter your friend's SteamID64, and select **add player**.
2. **Player** — Open [CS2 on Steam Support](https://help.steampowered.com/en/wizard/HelpWithGame/?appid=730)
   and select **Manage my authentication codes**. Copy the authentication
   code and last known share code.
3. **Player** — Sign in to your group's clownify instance with Steam and
   paste both codes into `/onboarding`. Select **activate**.

Admins skip onboarding at sign-in. To track your own matches, enter your
codes on the [onboarding page](http://localhost:5173/onboarding).

If a new match is missing after the next poll, double-check capitalization
on `/me`. Share codes are case-sensitive. Check `make logs s=ingest-worker`
for lookup errors and `make logs s=parser-worker` for demo processing errors.

</details>

## Inhouse league

clownify balances ten players into two teams, starts a CS2 server for the
match, and adds the result to the feed. The server shuts down once MatchZy
sends the result and demo.

<details>
<summary>Prepare the CS2 server</summary>

Set `ADMIN_STEAMID` and the following values in `.env`.

| Setting | Value |
| --- | --- |
| `CS2_PUBLIC_HOST` | Hostname or IP players can reach. The app adds the port. |
| `CS2_RCON_PASSWORD` | A long random password for server commands |
| `MATCHZY_WEBHOOK_SECRET` | A random secret for match events and demo uploads |
| `MATCHZY_CONFIG_AUTH_SECRET` | A different random secret for fetching lobby configs |
| `STEAM_GSLT` | A [game server login token](https://steamcommunity.com/dev/managegameservers) for app 730, required even for local testing |

If Tilt is already running, [reload the configuration](#development)
for `api` and `inhouse-worker`. Make sure UDP port 27015 reaches the host.
The [cluster setup script](scripts/cluster-up.sh) maps it automatically.

With Tilt running, run `make inhouse-image` to build the server image
(about 5 GB compressed). Once the build finishes, you can run
`make inhouse-prewarm` to download CS2 ahead of the first match
(about 30 GB). Only prewarm between lobbies. It stops the server when done.

</details>

<details>
<summary>Host a match</summary>

1. Sign in as admin and [start a season](http://localhost:5173/admin/inhouse/seasons).
2. [Create a lobby](http://localhost:5173/admin/inhouse/lobbies/new) with
   ten friends. Choose a map or let players vote or veto maps. Select a
   team balancing method and click **launch**.
3. Have each player open the lobby and copy the connect command into
   the CS2 console once the server is ready.
4. After the match, check the lobby and [feed](http://localhost:5173/)
   for the result. If it's missing, check `make logs s=parser-worker`.

</details>

<details>
<summary>Test solo with bots</summary>

Set `MATCHZY_ADMIN_STEAMIDS` to your SteamID64 before launching a lobby.
This grants in-game admin commands, including `.start`. Use commas for
multiple IDs. Add nine other players through Admin or [seed the roster](#development).

MatchZy removes bots at the start of warmup and again when the match
goes live. **Fill the empty slots twice.**

1. Launch a lobby with yourself on the roster and join your assigned team.
2. During warmup, run `make inhouse-bots` in your terminal. It adds five
   Ts and four CTs by default. If you're on T, run `make inhouse-bots 4 5`.
3. Type `.start` in CS2 chat to skip the ready check. Play the knife round.
4. Wait for freeze time in the first live round. Run the bot command again
   for your current side.
5. Play to the end and check the feed. For a short test, run
   `make inhouse-rcon CMD="mp_maxrounds 2"` once live.

Use a full match to check ratings. Bots appear in kill events, while player
stats cover rostered humans. To check the ready and knife rounds with real
players, put a second player on the opposing team.

</details>

<details>
<summary>Test demo processing without playing</summary>

For a local test lobby, use its `matchzy_matchid` and send these requests
to the [API](backend/app/api/inhouse.py). Include the
`X-Matchzy-Auth` header with the value of `MATCHZY_WEBHOOK_SECRET` on
each request.

1. POST `{"event":"series_start","matchid":"<id>"}` to `/api/inhouse/webhooks/match-event`.
2. POST the same payload with `"event":"series_end"` to that endpoint.
3. POST the raw, uncompressed `.dem` to `/api/inhouse/webhooks/demo` with
   `Content-Type: application/octet-stream` and `MatchZy-MatchId: <id>`.

Watch `make logs s=parser-worker` and check the feed for the parsed match.

</details>

<details>
<summary>Troubleshoot a lobby launch</summary>

- **Launch disabled** — Check the active season, ten-player roster, map
  selection, server settings, and whether another lobby is in progress.
- **Server slow to start** — Follow `make logs s=inhouse-worker`. The first
  launch can take over ten minutes while Steam downloads CS2.
- **Runtime Pending in Tilt** — Normal between lobbies. The server runs
  zero pods while idle. A brief **Runtime Error** can appear during shutdown.
- **Scaling fails** — Check the [server permissions](dev/k8s/cs2-server.yaml).
  The inhouse worker starts the server and the API stops it. Both use the
  `cs2-server-scaler` role in the `clownify` namespace.

See the [server README](cs2-server/README.md) for plugin versions,
debugging commands, and permission checks, or the [league design](openspec/changes/add-inhouse-league/design.md)
for background.

</details>

## Development

`make up` creates the local k3d cluster on first use and starts Tilt.
Run `make help` for the full command list.

<details>
<summary>Common commands and seed data</summary>

| Task | Command |
| --- | --- |
| Follow one service's logs | `make logs s=api` |
| Run backend checks and Steam bridge tests | `make check` |
| Open a Postgres shell | `make db` |
| Load players and wake the import worker | `make seed` |
| Stop the stack and keep local data | `make down` |

Before your first `make seed`, copy [scripts/seed.example.toml](scripts/seed.example.toml)
to `scripts/seed.local.toml` and fill in your codes and friends' SteamIDs.
Use `make seed FLAGS=--no-wake` to skip the immediate import.

</details>

<details>
<summary>Reload code and configuration</summary>

[Tilt](http://localhost:10350/) syncs [frontend](frontend/src) changes
to Vite and [backend](backend/app) changes to the API and workers.
Vite and Uvicorn reload automatically. Edits to the [Steam bridge](gc-bridge)
restart its Node process. For worker changes, restart the affected worker
to load the new Python code.

Tilt reads `.env` into a Kubernetes Secret. After editing it, let Tilt update
the Secret, then restart the affected services so they pick up the new values.
For example, after changing Steam credentials, run

```sh
kubectl --context=k3d-clownify -n clownify rollout restart deploy/api deploy/ingest-worker deploy/gc-bridge
```

Keep host-only overrides in `.env.local`. Tilt ignores that file.

</details>

<details>
<summary>Create and apply database migrations</summary>

1. Run `make migration name=add_team_table` with a descriptive name. Make
   runs Alembic in the API pod and copies the revision to [backend/alembic/versions](backend/alembic/versions).
2. Review the revision. Alembic can miss standalone `Index(...)` definitions and JSONB indexes.
3. Run `make migrate` to apply it. Check the **migrate** job in Tilt for errors.

</details>

<details>
<summary>Inspect, restart, or reset the cluster</summary>

**Inspect pods.** Make targets use the `k3d-clownify` context and leave
your active context alone. Specify it for manual commands too.

```sh
kubectl --context=k3d-clownify -n clownify get pods
```

**DNS errors after a reboot.** If the migration job or workers report
`Temporary failure in name resolution`, run `make cluster-restart`.
It restarts k3d and keeps the persistent volumes.

**Reset the cluster.** Back up anything you need first. `make clean`
asks for confirmation, then deletes the cluster and **all local data**,
including Postgres and archived demos. `make cluster-delete` skips the
prompt. Run `make up` to start fresh.

</details>
