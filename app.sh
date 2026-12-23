#!/usr/bin/env bash
# Runs the MediShield application on top of the Fabric network: app.sh up|down
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$ROOT/network/orgs.sh"
SECRETS="$ROOT/secrets"

# compose.yaml runs the containers as this user, who owns the key files.
APP_UID=$(id -u)
APP_GID=$(id -g)
export APP_UID APP_GID

fail() {
  echo "$*" >&2
  exit 1
}

app_compose() { docker compose -f "$ROOT/compose.yaml" "$@"; }

running() { [[ $(docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null) == true ]]; }

check_docker() {
  docker info >/dev/null 2>&1 || fail "Docker is not reachable. Is it running?"
  docker compose version >/dev/null 2>&1 || fail "\"docker compose\" is missing. Install the Compose plugin."
}

# The files of one organisation that its gateway reads.
identity_files() {
  local dir
  dir="$NETWORK_DIR/organizations/$(org_domain "$1")"
  echo "$dir/msp/tlscacerts/ca.crt"
  echo "$dir/users/gateway/msp/signcerts/cert.pem"
  echo "$dir/users/gateway/msp/keystore/key.pem"
}

check_fabric() {
  local org name file names
  # The orderer's container is named like its domain.
  names=("$(org_domain orderer)")
  for org in "${ORGS[@]}"; do
    names+=("peer0.$(org_domain "$org")")
  done
  for name in "${names[@]}"; do
    running "$name" || fail "The Fabric network is not running ($name). Run: bash network/network.sh up"
  done
  deployed || fail "The contract is not deployed. Run: bash network/network.sh deploy"
  for org in "${ORGS[@]}"; do
    running "$org-$CHAINCODE" ||
      fail "The contract is not running ($org-$CHAINCODE). Run: bash network/network.sh up"
    while read -r file; do
      [[ -f $file ]] || fail "Missing $file. Run: bash network/network.sh up"
      # Another user's file could not be read inside the container, not even as root.
      [[ -O $file ]] || fail "$file belongs to another user. Run app.sh as that user, without sudo."
    done < <(identity_files "$org")
  done
}

# The key pair for user tokens: the API signs with the private key, the gateways check
# with the public one. An existing key is never replaced.
create_token_keys() {
  local private="$SECRETS/token-private.pem" public="$SECRETS/token-public.pem"
  command -v openssl >/dev/null || fail "openssl is missing. Run: sudo apt install openssl"
  # Only this user may read the files.
  (
    umask 077
    mkdir -p "$SECRETS"
    if [[ ! -f $private ]]; then
      [[ ! -f $public ]] || fail "$public has no private key. Delete it, then run up again."
      openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$private.tmp"
      # Moved into place only when complete.
      mv "$private.tmp" "$private"
    fi
    if [[ ! -f $public ]]; then
      openssl pkey -in "$private" -pubout -out "$public.tmp"
      mv "$public.tmp" "$public"
    fi
  )
  [[ -O $private && -O $public ]] ||
    fail "The files in $SECRETS belong to another user. Run app.sh as that user, without sudo."
}

# The database password. PostgreSQL takes it only when it first creates the database, so
# an existing one is never replaced.
create_db_password() {
  local file="$SECRETS/db-password"
  # Only this user may read the file.
  (
    umask 077
    mkdir -p "$SECRETS"
    if [[ ! -f $file ]]; then
      ! docker volume inspect medishield-app_db-data >/dev/null 2>&1 ||
        fail "The database exists, but $file is missing. Restore the file."
      openssl rand -hex 32 >"$file.tmp"
      # Moved into place only when complete.
      mv "$file.tmp" "$file"
    fi
  )
  [[ -O $file ]] || fail "$file belongs to another user. Run app.sh as that user, without sudo."
  # compose.yaml hands it to the database.
  DB_PASSWORD=$(<"$file")
  export DB_PASSWORD
}

up() {
  local org files=()
  check_docker
  check_fabric
  create_token_keys
  create_db_password

  # A change in any of these replaces the gateways (see compose.yaml). A private key
  # changes only together with its certificate, so it is not read here.
  for org in "${ORGS[@]}"; do
    mapfile -t -O "${#files[@]}" files < <(identity_files "$org" | grep -v keystore)
  done
  KEYS_HASH=$(cat "${files[@]}" "$SECRETS/token-public.pem" | sha256sum | cut -d' ' -f1)
  export KEYS_HASH

  # Returns only when every health check passes.
  if ! app_compose up -d --build --wait --wait-timeout 120; then
    # Shown from here: compose.yaml needs settings that a plain "docker compose" lacks.
    app_compose ps --all >&2 || true
    app_compose logs --tail 30 >&2 || true
    fail "The application did not start. Any containers and their last log lines are above."
  fi
}

down() {
  check_docker
  # Removes the containers and medishield-app. The keys, the database and the Fabric
  # network stay.
  app_compose down
}

case "${1-}" in
  up | down) "$1" ;;
  *) echo "usage: app.sh up|down" >&2; exit 2 ;;
esac
