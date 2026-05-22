#!/usr/bin/env bash
# Create the local k3d cluster ('clownify') if it doesn't exist.
#
# Idempotent: re-running is a no-op. Pre-maps UDP 27015 on the load
# balancer for the future cs2-server Deployment (add-inhouse-league)
# since k3d cannot add port mappings after creation. Everything else
# is reached via Tilt port-forwards.

set -euo pipefail

CLUSTER_NAME="clownify"

if ! command -v k3d >/dev/null 2>&1; then
  echo "error: k3d is not on PATH. Run scripts/check-dev-prereqs.sh for install hints." >&2
  exit 1
fi
if ! command -v jq >/dev/null 2>&1; then
  echo "error: jq is required to detect whether the cluster already exists." >&2
  exit 1
fi

# k3d cluster list -o json returns [] when no clusters exist. jq -e exits 1
# when no match is found, which is exactly the signal we want.
if k3d cluster list -o json 2>/dev/null \
  | jq -e --arg name "$CLUSTER_NAME" '.[] | select(.name==$name)' >/dev/null; then
  echo "k3d cluster '$CLUSTER_NAME' already exists; skipping create."
  exit 0
fi

echo "Creating k3d cluster '$CLUSTER_NAME'..."
# --kubeconfig-switch-context=false leaves the developer's active kubectl
# context untouched. k3d still merges the new context entry into
# ~/.kube/config (so `kubectl --context=k3d-clownify ...` works ad-hoc),
# but `make cluster` is no longer a footgun that silently retargets every
# other kubectl call in the shell.
k3d cluster create "$CLUSTER_NAME" \
  --registry-create "${CLUSTER_NAME}-registry" \
  --port "27015:27015/udp@loadbalancer" \
  --k3s-arg "--disable=traefik@server:*" \
  --kubeconfig-switch-context=false

echo "Cluster '$CLUSTER_NAME' ready."
