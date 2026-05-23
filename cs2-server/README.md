# cs2-server

The Dockerfile + entrypoint for the on-demand CS2 dedicated server that
backs the inhouse league. Image lifecycle is driven by the api Pod —
the Deployment idles at `replicas: 0` and scales to 1 only when an
admin launches a lobby; the demo upload + the matchzy `series_end`
webhook together drive the scale back to 0 (design D15).

## Pinned plugin stack

The image bakes three plugins on top of the base CS2 dedicated-server
image. **Bump them together** — matchzy's release notes name the
CSS/MetaMod combo it was tested against; that's the right pin to
follow.

| Component | Version | Source |
| --- | --- | --- |
| Base image | `joedwards32/cs2:4.0.1` | <https://hub.docker.com/r/joedwards32/cs2/tags> |
| MetaMod:Source | `2.0.0-git1401` (tarball name) / `2.0.0.1401` (release tag) | <https://www.metamodsource.net/downloads.php?branch=master> |
| CounterStrikeSharp | `v1.0.368` (with bundled .NET runtime) | <https://github.com/roflmuffin/CounterStrikeSharp/releases> |
| matchzy | `0.8.15` | <https://github.com/shobhit-pathak/MatchZy/releases> |

**MetaMod has two version strings that have to stay in sync.** The
release tag (e.g. `2.0.0.1401`) is what appears in the GitHub release
URL; the tarball name version (e.g. `2.0.0-git1401`) is the build
slug. Both are pinned via `METAMOD_RELEASE_TAG` and `METAMOD_VERSION`
ARGs in the Dockerfile. When bumping, copy both verbatim from the
release page header.

Versions are pinned via `ARG` in the Dockerfile. To upgrade matchzy:

```sh
# 1. Read the matchzy release notes for its tested CSS / MetaMod pair.
# 2. Bump the ARGs in cs2-server/Dockerfile.
# 3. Pre-build to validate the install layout still extracts cleanly:
make inhouse-image
# 4. Manually start a lobby in dev (admin → /admin/inhouse/lobbies/new)
#    and verify the matchzy webhook posts to /api/inhouse/webhooks/* with
#    the expected signature headers — Source 2 protocol drift is the
#    most likely upgrade-time surprise.
```

## CS2 gameinfo.gi quirk

Source 2 dropped the VSP autoload path CS:GO used, so MetaMod won't
load unless `csgo/gameinfo.gi` has a `Game csgo/addons/metamod` entry
above the default `Game csgo` line. The Dockerfile patches this via
`sed` during the image build — `if ! grep -q ... gameinfo.gi; then
sed -i ...`. If a base-image upgrade re-templates gameinfo.gi, the
patch needs to land again; the grep guard makes it idempotent.

## Runtime env

The entrypoint expects two env vars (injected from the
`clownify-env` Secret by the manifest):

| Var | Role |
| --- | --- |
| `CS2_RCON_PASSWORD` | RCON shared secret. The api Pod's RCON client uses this when it pushes `matchzy_loadmatch_url` after scale-up. |
| `STEAM_GSLT` | Valve dedicated-server token (generate at <https://steamcommunity.com/dev/managegameservers>). Required for the server to appear on Valve's master list. |

Optional:

| Var | Default | Role |
| --- | --- | --- |
| `CS2_PORT` | `27015` | UDP game port (also RCON port). |
| `CS2_TICKRATE` | `64` | Server tickrate. Premier-style 128 is supported but eats more CPU on the host. |

## Debugging in dev

```sh
# Tail the running server's logs.
HTTP_PROXY= kubectl --context=k3d-clownify -n clownify logs deploy/cs2-server

# Port-forward RCON locally and poke it with an external rcon client.
HTTP_PROXY= kubectl --context=k3d-clownify -n clownify port-forward svc/cs2-server-rcon 27015:27015

# Verify the api ServiceAccount has scale permission.
HTTP_PROXY= kubectl --context=k3d-clownify -n clownify auth can-i patch deployments/scale \
    --as=system:serviceaccount:clownify:clownify-api
# expect: yes

# Verify parser-worker does NOT have it.
HTTP_PROXY= kubectl --context=k3d-clownify -n clownify auth can-i patch deployments/scale \
    --as=system:serviceaccount:clownify:clownify-parser-worker
# expect: no
```

## Image build is opt-in

`tilt up` will NOT build the cs2-server image automatically — the
Tiltfile registers it with `auto_init=False` + `TRIGGER_MODE_MANUAL`
so the heavy build (5GB+ compressed) doesn't happen unless you click
"build" in the Tilt UI or run `make inhouse-image`. The Deployment
still applies (with `replicas: 0`); the image only gets pulled when
the api Pod scales the Deployment for the first lobby.
