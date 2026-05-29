#!/usr/bin/env bash
# cs2-server runtime entry.
#
# Replaces the base joedwards32/cs2 entry script because the plugin
# install has to happen between SteamCMD (which downloads cs2 into
# $STEAMAPPDIR at runtime) and srcds start. The base entry has no
# pre-start hook, so we replicate its SteamCMD logic + add our plugin
# patch on top.
#
# Required env (injected by Kubernetes from the clownify-env Secret):
#   STEAM_GSLT        — Game Server Login Token (sv_setsteamaccount)
#   CS2_RCON_PASSWORD — RCON password matched by the api Pod's RCON client
#
# Optional (defaults match the base image):
#   CS2_PORT          — UDP game port (default 27015)
#   CS2_MAXPLAYERS    — total connection slots (default 11 = 10 humans + 1
#                       SourceTV bot). SourceTV registers as a client and
#                       consumes a slot; sizing this at 10 makes the 10th
#                       human player hit "server full". `sv_visiblemaxplayers`
#                       is pinned to 10 below so the browser still reports
#                       a 10-player lobby.
#   CS2_STARTMAP      — boot map; matchzy overrides on loadmatch (default de_inferno)

set -euo pipefail

: "${CS2_RCON_PASSWORD:?cs2-server: CS2_RCON_PASSWORD env var is required}"
: "${STEAM_GSLT:?cs2-server: STEAM_GSLT (Valve GSLT) is required}"

# Base-image env (defaulted to match its defaults).
STEAMAPPID="${STEAMAPPID:-730}"
STEAMAPPDIR="${STEAMAPPDIR:-/home/steam/cs2-dedicated}"
STEAMCMDDIR="${STEAMCMDDIR:-/home/steam/steamcmd}"
STEAMAPPVALIDATE="${STEAMAPPVALIDATE:-0}"

CS2_PORT="${CS2_PORT:-27015}"
CS2_MAXPLAYERS="${CS2_MAXPLAYERS:-11}"
CS2_STARTMAP="${CS2_STARTMAP:-de_inferno}"

CSGO_DIR="${STEAMAPPDIR}/game/csgo"

# --- Step 1: SteamCMD update ---------------------------------------------
# SteamCMD is unreliable in two ways this loop must defend against; the
# naive `while [[ $? -ne 0 ]]` retry the base image ships defends against
# neither, and actually makes recovery IMPOSSIBLE:
#
#   1. Its EXIT CODE lies. The "Error! App '730' state is 0x6 after update
#      job" failure does not reliably propagate as non-zero — and when it
#      DOES, `set -e` aborts the whole script before the retry runs, so the
#      Pod just crash-loops the identical failing attempt forever. (This is
#      why restarting a wedged cs2-server never recovers it.) So we gate on
#      the "Success! App '730'" OUTPUT line, never on $?, and keep the
#      steamcmd call out of `set -e`'s reach by invoking it via `if`.
#
#   2. It WEDGES. A partially-applied update leaves appmanifest_730.acf in
#      StateFlags=6 ("reconfiguring") with BytesToDownload=0; every plain
#      re-run — and even `app_update ... validate` — instantly re-fails on
#      the same do-nothing reconfigure while that manifest is present. The
#      manifest has to be DELETED so SteamCMD re-derives state from the
#      on-disk files (then `validate` refetches the delta). And if even that
#      can't finish — because the delta to download is larger than the free
#      space left beside the existing ~64GB tree — the only fix is to free
#      the tree FIRST and reinstall. That is exactly the "delete the PVC and
#      reinstall from scratch" dance, automated here as the last resort.
#
# Attempts escalate cheap→destructive so a transient SteamPipe CDN flake
# (attempt 2) never needlessly nukes a healthy 64GB install.
mkdir -p "${STEAMAPPDIR}"

DEFAULT_VALIDATE=""
[[ "${STEAMAPPVALIDATE}" == "1" ]] && DEFAULT_VALIDATE="validate"

steamcmd_update() {
    # $1: extra app_update args (e.g. "validate"). Streams to the Pod log
    # AND to a file we grep — the success line is the only trustworthy
    # signal. `|| true` keeps the tee pipeline from tripping `set -e`; the
    # function's return is grep's verdict.
    bash "${STEAMCMDDIR}/steamcmd.sh" \
        +force_install_dir "${STEAMAPPDIR}" \
        +@bClientTryRequestManifestWithoutCode 1 \
        +login anonymous \
        +app_update "${STEAMAPPID}" $1 \
        +quit 2>&1 | tee /tmp/steamcmd.log || true
    grep -q "Success! App '${STEAMAPPID}'" /tmp/steamcmd.log
}

updated=0
for attempt in 1 2 3 4; do
    case ${attempt} in
        1) ARGS="${DEFAULT_VALIDATE}" ;;
        2) echo "cs2-server: update attempt failed; plain retry (transient CDN flake?)"
           ARGS="${DEFAULT_VALIDATE}" ;;
        3) echo "cs2-server: still failing; deleting wedged appmanifest + staging, validating"
           rm -f  "${STEAMAPPDIR}/steamapps/appmanifest_${STEAMAPPID}.acf"
           rm -rf "${STEAMAPPDIR}/steamapps/downloading" "${STEAMAPPDIR}/steamapps/temp"
           ARGS="validate" ;;
        4) echo "cs2-server: wedge persists; freeing install tree and reinstalling (last resort)"
           df -h "${STEAMAPPDIR}" | tail -1 || true
           rm -rf "${STEAMAPPDIR}/game" "${STEAMAPPDIR}/steamapps"
           ARGS="validate" ;;
    esac
    if steamcmd_update "${ARGS}"; then updated=1; break; fi
done

if [[ ${updated} -eq 0 ]]; then
    echo "cs2-server: SteamCMD could not produce a clean CS2 install after 4 attempts."
    echo "cs2-server: free space on ${STEAMAPPDIR}:"
    df -h "${STEAMAPPDIR}" | tail -1 || true
    echo "cs2-server: a disk-space failure here means cs2-install-pvc is too small —"
    echo "            an update needs free space ~= the download size ALONGSIDE the"
    echo "            existing tree (or ~= the full install for the last-resort path)."
    exit 1
fi
echo "cs2-server: CS2 install verified (Success! App '${STEAMAPPID}')"

# Match base image's steamclient.so symlink (CS2 server expects this
# at ~/.steam/sdk64/steamclient.so).
mkdir -p ~/.steam/sdk64
ln -sfT "${STEAMCMDDIR}/linux64/steamclient.so" ~/.steam/sdk64/steamclient.so

# --- Step 2: Plugin install (idempotent) ---------------------------------
# All three archives extract starting from `addons/`, so unzip / untar
# them straight into csgo/. Idempotent on second boot because the
# archives just overwrite themselves with identical content — no
# corruption risk.
echo "cs2-server: applying MetaMod + CSS + matchzy plugins"
mkdir -p "${CSGO_DIR}/addons"

tar -xzf /opt/cs2-plugins/metamod.tar.gz -C "${CSGO_DIR}/"
unzip -qo /opt/cs2-plugins/cssharp.zip -d "${CSGO_DIR}/"
unzip -qo /opt/cs2-plugins/matchzy.zip -d "${CSGO_DIR}/"

# clownify-skins: our custom CSS plugin (applies the inhouse lobby's
# equipped skins on spawn). Built into /opt/cs2-plugins/clownify-skins by
# the Dockerfile's dotnet stage; copy it into the CSS plugins dir.
# Idempotent (overwrites identical content on second boot).
SKINS_PLUGIN_DST="${CSGO_DIR}/addons/counterstrikesharp/plugins/ClownifySkins"
if [[ -d /opt/cs2-plugins/clownify-skins ]]; then
    mkdir -p "${SKINS_PLUGIN_DST}"
    cp -rf /opt/cs2-plugins/clownify-skins/. "${SKINS_PLUGIN_DST}/"
    echo "cs2-server: installed clownify-skins plugin"
fi

# CounterStrikeSharp gates custom-skin spoofing behind FollowCS2ServerGuidelines.
# While it's true (the CSS default, shipped in the cssharp.zip), the engine
# IGNORES our fallback paint-kit override and renders the player's REAL Steam
# inventory item instead — i.e. clownify-skins silently no-ops for anyone who
# owns the weapon. Flip it off so the lobby loadout actually applies. This is
# the #1 documented cause of "skins don't show" for WeaponPaints-style plugins.
# core.json is read once at CSS load, so patch it before srcds starts; re-applied
# every boot (after the unzip that ships the default) so it's the last writer.
CORE_JSON="${CSGO_DIR}/addons/counterstrikesharp/configs/core.json"
if [[ -f "${CORE_JSON}" ]]; then
    sed -i -E 's/("FollowCS2ServerGuidelines"[[:space:]]*:[[:space:]]*)true/\1false/' "${CORE_JSON}"
    echo "cs2-server: set FollowCS2ServerGuidelines=false in core.json (enables custom skins)"
else
    echo "cs2-server: WARNING core.json not found at ${CORE_JSON}; skins may be blocked by server guidelines"
fi

# clownify-skins gamedata: install the glove-attribute native signature into
# the CSS gamedata dir. CSS merges every *.json there at load; without it the
# plugin's GameData.GetSignature throws and gloves are skipped (weapons still
# paint — the plugin resolves this native fail-soft). Re-applied every boot.
GAMEDATA_DST="${CSGO_DIR}/addons/counterstrikesharp/gamedata"
if [[ -f /opt/cs2-plugins/clownify_skins.gamedata.json ]]; then
    mkdir -p "${GAMEDATA_DST}"
    cp -f /opt/cs2-plugins/clownify_skins.gamedata.json "${GAMEDATA_DST}/clownify_skins.json"
    echo "cs2-server: installed clownify-skins gamedata (glove attribute signature)"
fi

# matchzy's `warmup.cfg` and `live.cfg` evict the SourceTV (GOTV) bot
# two ways, and we have to neutralise both:
#
#   1. `bot_kick` (no arg) kicks every bot client — and CS2 registers
#      SourceTV as a bot client. → strip the line.
#   2. `bot_quota 0` drops the quota below the current bot count. CS2's
#      quota enumerator includes the SourceTV slot, so the engine evicts
#      it on the next tick. → replace with team-targeted kicks
#      (`bot_kick T;bot_kick CT`) so AI bots still get cleared but
#      SourceTV stays (its team is `Unassigned`, not T/CT).
#
# Without both patches, matchzy re-execs these cfgs at the knife→live
# transition, SourceTV is kicked and immediately re-spawns in
# `STEAM_ID_PENDING`, then matchzy's `tv_record` (DemoManagement.cs:51,
# no readiness gate, no retry) silently fails — `MatchZy/<name>.dem` is
# never written, and the MatchEnd upload errors with `File not found`.
for CFG in "${CSGO_DIR}/cfg/MatchZy/warmup.cfg" "${CSGO_DIR}/cfg/MatchZy/live.cfg"; do
    if [[ -f "${CFG}" ]]; then
        sed -i \
            -e '/^bot_kick[[:space:]]*$/d' \
            -e 's/^bot_quota[[:space:]]\+0[[:space:]]*$/bot_kick T;bot_kick CT/' \
            "${CFG}"
        echo "cs2-server: patched ${CFG} (SourceTV preservation)"
    fi
done

# Voice policy: alive players hear BOTH teams; the dead reach only their own
# team, never the enemy. The only convar that needs flipping is
# `sv_talk_enemy_living` (1) — `sv_talk_enemy_dead 0` and `sv_deadtalk 1`
# already match our policy in the stock/matchzy cfgs.
#
# Why patch the cfg files instead of the matchzy per-match `cvars` block:
# Valve's stock `gamemode_competitive.cfg` hard-sets `sv_talk_enemy_living 0`,
# and the engine re-execs it on EVERY map load. matchzy's loadmatch changes
# the map, so the sequence is: matchzy applies the `cvars` block (would set 1)
# → map loads → gamemode_competitive.cfg resets it to 0 → warmup + knife run
# at 0. matchzy only re-asserts the cvars block ~1s after live.cfg at the LIVE
# transition, so the per-match cvars approach silently fails for the entire
# warmup/knife window. Patching the convar at its source in the two files that
# set it — the stock gamemode config (boot/warmup/knife) and matchzy's
# live.cfg (LIVE) — makes it the last writer in every phase.
for CFG in "${CSGO_DIR}/cfg/gamemode_competitive.cfg" "${CSGO_DIR}/cfg/MatchZy/live.cfg"; do
    if [[ -f "${CFG}" ]]; then
        sed -i -e 's/^sv_talk_enemy_living[[:space:]].*/sv_talk_enemy_living 1/' "${CFG}"
        echo "cs2-server: patched ${CFG} (alive all-talk: sv_talk_enemy_living 1)"
    fi
done

# Server access control is identity-based, NOT password-based. matchzy
# does not use sv_password — once a match config is loaded,
# EventPlayerConnectFullHandler kicks any SteamID not in the roster
# (team1/team2 of the loadmatch config). But BEFORE loadmatch — the idle
# window between Pod-ready and the api's `matchzy_loadmatch_url` RCON,
# plus the post-match teardown gap and any launch that never pushes a
# config — the roster check is dormant and anyone who knows host:27015
# can join. `matchzy_kick_when_no_match_loaded 1` closes that window:
# matchzy then kicks/blocks all clients whenever no match is loaded, so
# the per-lobby roster is the *only* way onto the server.
#
# Home is `cfg/MatchZy/config.cfg`: matchzy execs `execifexists
# MatchZy/config.cfg` in MatchZy.cs::Load — i.e. AFTER its FakeConVar is
# registered. server.cfg / a `+`-arg run before the plugin loads, so the
# convar wouldn't exist yet and the command would no-op. We make our
# line the last writer: drop any prior occurrence (matchzy ships a
# default), then append. Re-applied every boot (runs after the unzip).
MATCHZY_CONFIG="${CSGO_DIR}/cfg/MatchZy/config.cfg"
mkdir -p "${CSGO_DIR}/cfg/MatchZy"
touch "${MATCHZY_CONFIG}"
sed -i '/^matchzy_kick_when_no_match_loaded[[:space:]]/d' "${MATCHZY_CONFIG}"
echo "matchzy_kick_when_no_match_loaded 1" >> "${MATCHZY_CONFIG}"
echo "cs2-server: pinned matchzy_kick_when_no_match_loaded 1 in ${MATCHZY_CONFIG}"

# CSS expects a metaplugins.ini entry pointing at its api.
mkdir -p "${CSGO_DIR}/addons/metamod"
META_PLUGINS="${CSGO_DIR}/addons/metamod/metaplugins.ini"
touch "${META_PLUGINS}"
if ! grep -q "addons/counterstrikesharp/api" "${META_PLUGINS}"; then
    echo "addons/counterstrikesharp/api" >> "${META_PLUGINS}"
fi

# --- Step 2b: matchzy admin list ----------------------------------------
# matchzy 0.8.15 gates `.forceready` / `.start` / `.pause` / `.tac` etc.
# through CounterStrikeSharp's global admin system; the flag is
# `@css/root` (granting every CSS perm including all matchzy ones).
# We generate admins.json from MATCHZY_ADMIN_STEAMIDS (comma-separated
# SteamID64s) so the value comes from .env rather than being baked into
# the image. Idempotent overwrite on every boot — last write wins.
if [[ -n "${MATCHZY_ADMIN_STEAMIDS:-}" ]]; then
    ADMINS_DIR="${CSGO_DIR}/addons/counterstrikesharp/configs"
    ADMINS_JSON="${ADMINS_DIR}/admins.json"
    mkdir -p "${ADMINS_DIR}"
    {
        echo "{"
        first=1
        IFS=',' read -ra IDS <<< "${MATCHZY_ADMIN_STEAMIDS}"
        for sid in "${IDS[@]}"; do
            # Trim surrounding whitespace.
            sid="${sid#"${sid%%[![:space:]]*}"}"
            sid="${sid%"${sid##*[![:space:]]}"}"
            [[ -z "${sid}" ]] && continue
            if [[ ${first} -eq 0 ]]; then echo ","; fi
            printf '    "%s": {"identity": "%s", "immunity": 100, "flags": ["@css/root"]}' "${sid}" "${sid}"
            first=0
        done
        echo
        echo "}"
    } > "${ADMINS_JSON}"
    echo "cs2-server: wrote $(( ${#IDS[@]} )) matchzy admin(s) to ${ADMINS_JSON}"
else
    echo "cs2-server: MATCHZY_ADMIN_STEAMIDS unset; no admins configured (matchzy admin chat commands disabled)"
fi

# --- Step 3: gameinfo.gi patch -------------------------------------------
# CS2/Source 2 dropped the VSP autoload path, so MetaMod won't load
# unless gameinfo.gi has a `Game csgo/addons/metamod` line above the
# default `Game csgo` line. Idempotent via the grep guard.
GAMEINFO="${CSGO_DIR}/gameinfo.gi"
if [[ -f "${GAMEINFO}" ]]; then
    if ! grep -qE 'Game[[:space:]]+csgo/addons/metamod' "${GAMEINFO}"; then
        echo "cs2-server: patching gameinfo.gi for MetaMod"
        # Inserts the metamod Game line right above the default `Game csgo` line.
        sed -i 's|^\([[:space:]]*\)Game[[:space:]]\+csgo[[:space:]]*$|\1Game\tcsgo/addons/metamod\n\1Game\tcsgo|' "${GAMEINFO}"
    fi
else
    echo "cs2-server: WARNING gameinfo.gi missing at ${GAMEINFO} — SteamCMD install may have failed silently"
    exit 1
fi

# --- Step 4: Start srcds --------------------------------------------------
# We DELIBERATELY skip matchzy_loadmatch_* at boot — the api Pod
# pushes the match config via RCON after scale-up. The server boots
# idle on de_inferno (or whatever CS2_STARTMAP), then matchzy
# reconfigures everything when the api RCONs `matchzy_loadmatch_url`.
cd "${STEAMAPPDIR}/game"
echo "cs2-server: starting CS2 dedicated server on UDP ${CS2_PORT}"
exec ./cs2.sh -dedicated \
    -port "${CS2_PORT}" \
    -console \
    -usercon \
    -maxplayers "${CS2_MAXPLAYERS}" \
    +map "${CS2_STARTMAP}" \
    +rcon_password "${CS2_RCON_PASSWORD}" \
    +sv_setsteamaccount "${STEAM_GSLT}" \
    +sv_lan 0 \
    +tv_enable 1 \
    +tv_advertise_watchable 0 \
    +tv_delaymapchange 1
