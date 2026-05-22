#!/usr/bin/env bash
# Verify dev-environment prerequisites for the k3d/Tilt local stack.
#
# Checks docker, k3d (>= 5.6), kubectl (>= 1.28), tilt (>= 0.33), jq.
# Prints OS-aware install hints for anything missing or out of date.
# Exits non-zero on the first failure so it can gate Makefile targets.

set -u

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RESET='\033[0m'

failures=0
os="$(uname -s)"

fail() {
  printf "${RED}✗${RESET} %s\n" "$1"
  if [ -n "${2:-}" ]; then
    printf "  ${YELLOW}install hint:${RESET} %s\n" "$2"
  fi
  failures=$((failures + 1))
}

ok() {
  printf "${GREEN}✓${RESET} %s\n" "$1"
}

# version_ge "1.28.4" "1.28" -> 0 (true)
version_ge() {
  # Strip leading "v"
  local a="${1#v}"
  local b="${2#v}"
  # printf-sorted -V style: largest first means $a >= $b iff first line is $a
  [ "$(printf '%s\n%s\n' "$a" "$b" | sort -V | tail -n1)" = "$a" ]
}

hint_docker() {
  case "$os" in
    Linux)  echo "https://docs.docker.com/engine/install/ (or 'sudo apt install docker.io')" ;;
    Darwin) echo "brew install --cask docker" ;;
    *)      echo "https://docs.docker.com/engine/install/" ;;
  esac
}

hint_k3d() {
  case "$os" in
    Linux)  echo "curl -s https://raw.githubusercontent.com/k3d-io/k3d/main/install.sh | bash" ;;
    Darwin) echo "brew install k3d" ;;
    *)      echo "https://k3d.io/#installation" ;;
  esac
}

hint_kubectl() {
  case "$os" in
    Linux)  echo "https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/ (or 'sudo apt install kubectl' via the k8s apt repo)" ;;
    Darwin) echo "brew install kubectl" ;;
    *)      echo "https://kubernetes.io/docs/tasks/tools/" ;;
  esac
}

hint_tilt() {
  case "$os" in
    Linux)  echo "curl -fsSL https://raw.githubusercontent.com/tilt-dev/tilt/master/scripts/install.sh | bash" ;;
    Darwin) echo "brew install tilt-dev/tap/tilt" ;;
    *)      echo "https://docs.tilt.dev/install.html" ;;
  esac
}

hint_jq() {
  case "$os" in
    Linux)  echo "sudo apt install jq" ;;
    Darwin) echo "brew install jq" ;;
    *)      echo "https://stedolan.github.io/jq/download/" ;;
  esac
}

# --- docker ---
if ! command -v docker >/dev/null 2>&1; then
  fail "docker not found" "$(hint_docker)"
else
  ok "docker $(docker --version | awk '{print $3}' | tr -d ',')"
fi

# --- k3d (>= 5.6) ---
if ! command -v k3d >/dev/null 2>&1; then
  fail "k3d not found" "$(hint_k3d)"
else
  k3d_version="$(k3d version 2>/dev/null | awk '/k3d version/ {print $3}' | tr -d 'v')"
  if [ -z "$k3d_version" ]; then
    fail "k3d found but version unreadable (got: $(k3d version 2>&1 | head -n1))" "$(hint_k3d)"
  elif ! version_ge "$k3d_version" "5.6"; then
    fail "k3d $k3d_version is older than required 5.6" "$(hint_k3d)"
  else
    ok "k3d $k3d_version"
  fi
fi

# --- kubectl (>= 1.28) ---
if ! command -v kubectl >/dev/null 2>&1; then
  fail "kubectl not found" "$(hint_kubectl)"
else
  kubectl_version="$(kubectl version --client -o json 2>/dev/null | grep -oE '"gitVersion":"v[0-9.]+"' | head -n1 | sed 's/.*"v\([0-9.]*\)".*/\1/')"
  if [ -z "$kubectl_version" ]; then
    # Fallback to plain --client output
    kubectl_version="$(kubectl version --client 2>/dev/null | grep -oE 'v[0-9.]+' | head -n1 | tr -d 'v')"
  fi
  if [ -z "$kubectl_version" ]; then
    fail "kubectl found but version unreadable" "$(hint_kubectl)"
  elif ! version_ge "$kubectl_version" "1.28"; then
    fail "kubectl $kubectl_version is older than required 1.28" "$(hint_kubectl)"
  else
    ok "kubectl $kubectl_version"
  fi
fi

# --- tilt (>= 0.33) ---
if ! command -v tilt >/dev/null 2>&1; then
  fail "tilt not found" "$(hint_tilt)"
else
  tilt_version="$(tilt version 2>/dev/null | awk '{print $1}' | tr -d 'v')"
  if [ -z "$tilt_version" ]; then
    fail "tilt found but version unreadable" "$(hint_tilt)"
  elif ! version_ge "$tilt_version" "0.33"; then
    fail "tilt $tilt_version is older than required 0.33" "$(hint_tilt)"
  else
    ok "tilt $tilt_version"
  fi
fi

# --- jq ---
if ! command -v jq >/dev/null 2>&1; then
  fail "jq not found (used by scripts/cluster-up.sh)" "$(hint_jq)"
else
  ok "jq $(jq --version | sed 's/jq-//')"
fi

if [ "$failures" -ne 0 ]; then
  printf "\n${RED}%d prerequisite(s) missing or out of date.${RESET}\n" "$failures"
  exit 1
fi

printf "\n${GREEN}All dev prerequisites satisfied.${RESET}\n"
