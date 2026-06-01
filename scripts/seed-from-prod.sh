#!/usr/bin/env bash
# Seed the dev DB with the INHOUSE matches (and their demos) from the latest
# production backup.
#
# Expects a pg_dump --format=custom archive named `clownify-<UTC-timestamp>.dump`. We seed dev from the newest
# one, then trim everything but the inhouse matches:
#
#   1. Stream the newest dump out of the backup bucket (download runs inside
#      the api Pod — the only workload with aioboto3 + outbound internet — via
#      scripts/fetch_prod_dump.py, captured to a host temp file).
#   2. Scale api + workers to 0, drop & recreate the dev `clownify` DB, and
#      pg_restore the full dump into it.
#   3. Reduce to inhouse-only: DELETE non-inhouse matches (ON DELETE CASCADE
#      drops their events/stats/ticks), and scrub secret-bearing tables —
#      player_credentials (Fernet-encrypted with prod's SECRET_KEY,
#      undecryptable here), sessions, and poll_log.
#   4. Scale the workloads back up and run `alembic upgrade head`.
#   5. Copy each surviving inhouse match's demo blob from prod's clownify-demos
#      bucket into dev's seaweedfs (scripts/fetch_prod_demos.py). Skip with
#      --no-demos.
#
# Prod S3 read credentials come from .env.local (gitignored); see .env.example
# for the PROD_BACKUP_S3_* (dump) and PROD_DEMOS_S3_* (demos) keys.
#
# Usage:
#   make seed-from-prod                   # prompts before replacing the DB
#   make seed-from-prod FLAGS=--yes       # skip the confirmation
#   make seed-from-prod FLAGS=--no-demos  # DB only, skip the demo back-fill
set -euo pipefail

cd "$(dirname "$0")/.."  # repo root

CONTEXT="k3d-clownify"
NS="clownify"
DB="clownify"
DB_USER="clownify"
# DB consumers we quiesce so DROP DATABASE can proceed and pg_restore doesn't
# contend with live queries for locks.
WORKLOADS=(api ingest-worker parser-worker inhouse-worker)

# HTTP_PROXY breaks kubectl against the local k3d API server (see CLAUDE.md).
unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy 2>/dev/null || true
KUBECTL=(kubectl --context="$CONTEXT" -n "$NS")

ASSUME_YES=0
COPY_DEMOS=1
for arg in "$@"; do
  case "$arg" in
    --yes | -y) ASSUME_YES=1 ;;
    --no-demos) COPY_DEMOS=0 ;;
    *)
      echo "unknown argument: $arg (supported: --yes, --no-demos)" >&2
      exit 2
      ;;
  esac
done

# --- prod S3 read creds ---
# Loaded from .env then .env.local (later wins), mirroring the app's own env
# layering. Prefer .env.local: Tilt renders .env (NOT .env.local) into the
# in-cluster `clownify-env` Secret on every `tilt up`, so creds left in .env
# get copied into the dev cluster — .env.local keeps them host-only.
if [ ! -f .env ] && [ ! -f .env.local ]; then
  echo "error: neither .env nor .env.local found — put the PROD_BACKUP_S3_* /" >&2
  echo "       PROD_DEMOS_S3_* keys in one of them (see .env.example)." >&2
  exit 1
fi
set -a
if [ -f .env ]; then
  # shellcheck disable=SC1091
  . ./.env
fi
if [ -f .env.local ]; then
  # shellcheck disable=SC1091
  . ./.env.local
fi
set +a
# Demos default to the backup endpoint and region.
PROD_S3_ENDPOINT="${PROD_BACKUP_S3_ENDPOINT:?set PROD_BACKUP_S3_ENDPOINT in .env.local}"
PROD_S3_REGION="${PROD_BACKUP_S3_REGION:-us-east-1}"
PROD_BACKUP_S3_ENDPOINT="$PROD_S3_ENDPOINT"
PROD_BACKUP_S3_REGION="$PROD_S3_REGION"
: "${PROD_BACKUP_S3_BUCKET:?set PROD_BACKUP_S3_BUCKET in .env.local}"
: "${PROD_BACKUP_S3_ACCESS_KEY:?set PROD_BACKUP_S3_ACCESS_KEY in .env / .env.local (see .env.example)}"
: "${PROD_BACKUP_S3_SECRET_KEY:?set PROD_BACKUP_S3_SECRET_KEY in .env / .env.local (see .env.example)}"

if [ "$COPY_DEMOS" -eq 1 ]; then
  : "${PROD_DEMOS_S3_ACCESS_KEY:?set PROD_DEMOS_S3_ACCESS_KEY in .env / .env.local (or pass --no-demos)}"
  : "${PROD_DEMOS_S3_SECRET_KEY:?set PROD_DEMOS_S3_SECRET_KEY in .env / .env.local (or pass --no-demos)}"
  PROD_DEMOS_S3_ENDPOINT="${PROD_DEMOS_S3_ENDPOINT:-$PROD_S3_ENDPOINT}"
  PROD_DEMOS_S3_REGION="${PROD_DEMOS_S3_REGION:-$PROD_S3_REGION}"
  PROD_DEMOS_S3_BUCKET="${PROD_DEMOS_S3_BUCKET:-clownify-demos}"
fi

api_pod() {
  "${KUBECTL[@]}" get pod -l app.kubernetes.io/name=api \
    -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true
}

POD="$(api_pod)"
if [ -z "$POD" ]; then
  echo "error: no running api Pod — start the stack with 'make up' first." >&2
  exit 1
fi

if [ "$ASSUME_YES" -ne 1 ]; then
  echo "This DROPS the dev '$DB' database and reseeds it from the latest prod"
  echo "backup ($PROD_BACKUP_S3_ENDPOINT/$PROD_BACKUP_S3_BUCKET),"
  echo "keeping only the INHOUSE matches. ALL current dev data will be lost."
  printf "Type 'yes' to confirm: "
  read -r CONFIRM
  [ "$CONFIRM" = "yes" ] || {
    echo "aborted"
    exit 1
  }
fi

# Snapshot replica counts so we can restore them (and so we only touch
# workloads that are actually Deployments). Index-parallel to WORKLOADS — an
# indexed array, not associative, so this still runs on macOS's bash 3.2.
REPLICAS=()
for w in "${WORKLOADS[@]}"; do
  REPLICAS+=("$("${KUBECTL[@]}" get deploy "$w" -o jsonpath='{.spec.replicas}' 2>/dev/null || true)")
done

scale_up() {
  local i=0 w n
  for w in "${WORKLOADS[@]}"; do
    n="${REPLICAS[$i]:-}"
    i=$((i + 1))
    [ -n "$n" ] || continue
    "${KUBECTL[@]}" scale deploy "$w" --replicas="$n" >/dev/null 2>&1 || true
  done
}

TMPDUMP="$(mktemp "${TMPDIR:-/tmp}/clownify-prod-dump.XXXXXX")"
SCALED_DOWN=0
on_exit() {
  rc=$?
  if [ "$SCALED_DOWN" -eq 1 ]; then
    echo "==> restoring replica counts after early exit"
    scale_up
  fi
  rm -f "$TMPDUMP"
  exit "$rc"
}
trap on_exit EXIT

echo "==> [1/7] downloading latest prod dump via api Pod ($POD)"
"${KUBECTL[@]}" cp scripts/fetch_prod_dump.py "$NS/$POD:/tmp/fetch_prod_dump.py"
"${KUBECTL[@]}" exec "$POD" -- env \
  PROD_BACKUP_S3_ENDPOINT="$PROD_BACKUP_S3_ENDPOINT" \
  PROD_BACKUP_S3_BUCKET="$PROD_BACKUP_S3_BUCKET" \
  PROD_BACKUP_S3_ACCESS_KEY="$PROD_BACKUP_S3_ACCESS_KEY" \
  PROD_BACKUP_S3_SECRET_KEY="$PROD_BACKUP_S3_SECRET_KEY" \
  PROD_BACKUP_S3_REGION="$PROD_BACKUP_S3_REGION" \
  python /tmp/fetch_prod_dump.py >"$TMPDUMP"
DUMP_BYTES="$(wc -c <"$TMPDUMP")"
if [ "$DUMP_BYTES" -eq 0 ]; then
  echo "error: downloaded dump is empty" >&2
  exit 1
fi
echo "    downloaded $((DUMP_BYTES / 1024 / 1024)) MiB"

echo "==> [2/7] scaling down DB consumers (${WORKLOADS[*]})"
i=0
for w in "${WORKLOADS[@]}"; do
  n="${REPLICAS[$i]:-}"
  i=$((i + 1))
  [ -n "$n" ] || continue
  "${KUBECTL[@]}" scale deploy "$w" --replicas=0 >/dev/null
done
SCALED_DOWN=1
for w in "${WORKLOADS[@]}"; do
  "${KUBECTL[@]}" wait --for=delete pod -l "app.kubernetes.io/name=$w" --timeout=120s >/dev/null 2>&1 || true
done

echo "==> [3/7] dropping & recreating dev '$DB' database"
"${KUBECTL[@]}" exec -i deploy/postgres -- psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 <<SQL
SELECT pg_terminate_backend(pid)
  FROM pg_stat_activity
 WHERE datname = '$DB' AND pid <> pg_backend_pid();
DROP DATABASE IF EXISTS $DB;
CREATE DATABASE $DB OWNER $DB_USER;
SQL

echo "==> [4/7] restoring full dump (pg_restore)"
if ! "${KUBECTL[@]}" exec -i deploy/postgres -- \
  pg_restore -U "$DB_USER" -d "$DB" --no-owner --no-acl <"$TMPDUMP"; then
  echo "    note: pg_restore exited non-zero (often harmless ACL/owner warnings)"
fi

echo "==> [5/7] reducing to inhouse-only matches + scrubbing secrets"
# DELETE cascades to every per-match child table (events, stats, rounds,
# ticks, highlights, votes, rating history) via their ON DELETE CASCADE FKs;
# inhouse_lobbies.match_id is ON DELETE SET NULL so lobbies survive.
"${KUBECTL[@]}" exec -i deploy/postgres -- psql -U "$DB_USER" -d "$DB" -v ON_ERROR_STOP=1 <<SQL
DELETE FROM matches WHERE match_type IS DISTINCT FROM 'inhouse';
TRUNCATE player_credentials, sessions, poll_log;
SQL

echo "==> [6/7] scaling workloads back up"
scale_up
SCALED_DOWN=0

# Bring the restored schema up to the local migration head: a no-op if prod
# was already at head, applies the delta if your branch has newer migrations.
echo "==> waiting for api Pod, then 'alembic upgrade head'"
"${KUBECTL[@]}" rollout status deploy/api --timeout=180s >/dev/null 2>&1 || true
NEWPOD="$(api_pod)"
if [ -n "$NEWPOD" ]; then
  "${KUBECTL[@]}" exec "$NEWPOD" -- alembic upgrade head ||
    echo "    note: alembic upgrade head failed — restored schema may be AHEAD of your local branch"
fi

if [ "$COPY_DEMOS" -eq 1 ] && [ -n "$NEWPOD" ]; then
  echo "==> [7/7] back-filling inhouse demos from prod -> dev seaweedfs"
  "${KUBECTL[@]}" cp scripts/fetch_prod_demos.py "$NS/$NEWPOD:/tmp/fetch_prod_demos.py"
  "${KUBECTL[@]}" exec "$NEWPOD" -- env PYTHONPATH=/app \
    PROD_DEMOS_S3_ENDPOINT="$PROD_DEMOS_S3_ENDPOINT" \
    PROD_DEMOS_S3_BUCKET="$PROD_DEMOS_S3_BUCKET" \
    PROD_DEMOS_S3_ACCESS_KEY="$PROD_DEMOS_S3_ACCESS_KEY" \
    PROD_DEMOS_S3_SECRET_KEY="$PROD_DEMOS_S3_SECRET_KEY" \
    PROD_DEMOS_S3_REGION="$PROD_DEMOS_S3_REGION" \
    python /tmp/fetch_prod_demos.py
else
  echo "==> [7/7] skipping demo back-fill (--no-demos)"
fi

echo
echo "done — dev '$DB' now holds the latest prod INHOUSE matches (credentials + sessions scrubbed)."
echo "Run 'make seed' to add your own dev credentials if you want live ingest."
