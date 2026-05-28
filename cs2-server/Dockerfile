# cs2-server — joedwards32/cs2 + MetaMod + CounterStrikeSharp + matchzy.
#
# The base image (joedwards32/cs2) installs the CS2 dedicated server via
# SteamCMD at *container startup*, not at image-build time, so the
# `csgo/` directory only exists once the Pod starts. That means plugin
# install can't happen in a Docker layer — it has to run at boot, after
# SteamCMD finishes downloading CS2 but before srcds starts.
#
# This image stages the plugin archives at /opt/cs2-plugins/ at build
# time (fast — just downloads + checksums) and overrides the base
# entrypoint with one that:
#   1. Runs the same SteamCMD update the base image runs.
#   2. Extracts the staged plugin archives into the freshly-installed
#      CS2 tree, idempotently — second-boot is a no-op.
#   3. Patches gameinfo.gi to enable MetaMod (CS2 dropped the
#      VSP autoload path CS:GO had).
#   4. Execs cs2.sh with our matchzy-friendly args.
#
# Compatibility (verified 2026-05-22):
#   MetaMod:Source        2.0.0-git1401   (CS2 master branch snapshot)
#   CounterStrikeSharp    v1.0.368        (with bundled .NET runtime)
#   matchzy               0.8.15

# ---- build stage: compile the clownify-skins CSS plugin to a .NET DLL ----
# Kept in a separate stage so the dotnet SDK (~1GB) never lands in the final
# image — only the published DLL + deps are copied forward.
FROM mcr.microsoft.com/dotnet/sdk:8.0 AS skinbuild
WORKDIR /src
COPY clownify-skins/ ./clownify-skins/
RUN dotnet publish clownify-skins/ClownifySkins.csproj -c Release -o /out


FROM joedwards32/cs2:4.0.1

# Pinned plugin versions. Bump together; matchzy releases are the
# upstream pace-setter so when you bump matchzy, check its release
# notes for the CSS/MetaMod combo it was tested against.
#
# MetaMod's GitHub release tag (METAMOD_RELEASE_TAG, e.g. "2.0.0.1401")
# does NOT match its tarball-name version (METAMOD_VERSION, e.g.
# "2.0.0-git1401"). Both have to be set together. Cross-check at
# https://github.com/alliedmodders/metamod-source/releases.
ARG METAMOD_VERSION=2.0.0-git1401
ARG METAMOD_RELEASE_TAG=2.0.0.1401
ARG CSSHARP_VERSION=1.0.368
ARG MATCHZY_VERSION=0.8.15

USER root

# Override the base image's entrypoint. The base image's CMD is
# ["bash", "entry.sh"] which expects $HOME=/home/steam — our entrypoint
# replicates the SteamCMD install step, applies plugins, then execs the
# CS2 server start.
COPY entrypoint.sh /usr/local/bin/cs2-entrypoint.sh

# joedwards32/cs2 doesn't include curl/unzip by default. We need them
# at build time (download archives) AND at runtime (the entrypoint
# extracts them on every container start), so they stay in the final
# image — purging them would just force a re-install on every Pod
# boot for negligible disk savings.
#
# Single RUN: install tools → stage plugin archives → set perms.
# Layering them separately would force the (slow) downloads to re-run
# whenever the ARGs change but the tooling stays cached.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl unzip ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /opt/cs2-plugins \
    && curl -fsSL -o /opt/cs2-plugins/metamod.tar.gz \
        "https://github.com/alliedmodders/metamod-source/releases/download/${METAMOD_RELEASE_TAG}/mmsource-${METAMOD_VERSION}-linux.tar.gz" \
    && curl -fsSL -o /opt/cs2-plugins/cssharp.zip \
        "https://github.com/roflmuffin/CounterStrikeSharp/releases/download/v${CSSHARP_VERSION}/counterstrikesharp-with-runtime-linux-${CSSHARP_VERSION}.zip" \
    && curl -fsSL -o /opt/cs2-plugins/matchzy.zip \
        "https://github.com/shobhit-pathak/MatchZy/releases/download/${MATCHZY_VERSION}/MatchZy-${MATCHZY_VERSION}.zip" \
    && chown -R steam:steam /opt/cs2-plugins \
    && chmod +x /usr/local/bin/cs2-entrypoint.sh

# Stage the compiled clownify-skins plugin alongside the other archives; the
# entrypoint copies it into the CSS plugins dir on boot (like the others).
COPY --from=skinbuild --chown=steam:steam /out /opt/cs2-plugins/clownify-skins

# clownify-skins gamedata: the byte signature for CAttributeList_SetOrAdd
# AttributeValueByName — the native engine fn that paints gloves (gloves
# aren't weapons, so the fallback-paintkit field dance doesn't reach them).
# CSS loads every *.json in its gamedata dir; the entrypoint drops this one
# in. VERSION-BRITTLE: this signature must be re-verified after CS2 server
# updates (skins on weapons keep working; only gloves break if it drifts).
COPY --chown=steam:steam clownify-skins/gamedata/clownify_skins.json /opt/cs2-plugins/clownify_skins.gamedata.json

USER steam

ENTRYPOINT ["/usr/local/bin/cs2-entrypoint.sh"]
