#!/usr/bin/env bash
# Runs the MediShield application on top of the Fabric network:
# app.sh up [--no-build]|seed|reconcile|test|down|clean
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$ROOT/network/orgs.sh"
SECRETS="$ROOT/secrets"
# The volume that holds the database (compose.yaml).
VOLUME=medishield-app_db-data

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

# The two database passwords, the owner's and that of the role the API connects as, and the
# pepper that the API makes the verifiers of scratch codes with. An existing one is never replaced.
create_passwords_and_pepper() {
  local name
  # Only this user may read the files.
  (
    umask 077
    mkdir -p "$SECRETS"
    for name in db-password db-app-password pepper; do
      [[ ! -f $SECRETS/$name ]] || continue
      # PostgreSQL takes the owner's password only when it creates the database.
      [[ $name != db-password ]] || ! docker volume inspect "$VOLUME" >/dev/null 2>&1 ||
        fail "The database exists, but $SECRETS/$name is missing. Restore the file."
      openssl rand -hex 32 >"$SECRETS/$name.tmp"
      # Moved into place only when complete.
      mv "$SECRETS/$name.tmp" "$SECRETS/$name"
    done
  )
  [[ -O $SECRETS/db-password && -O $SECRETS/db-app-password && -O $SECRETS/pepper ]] ||
    fail "The files in $SECRETS belong to another user. Run app.sh as that user, without sudo."
}

# Starts the database. On its first start only, PostgreSQL needs the owner's password in its
# environment. "docker inspect" shows that, so the container is then replaced by one without it.
# A first start interrupted after PG_VERSION is written looks complete; only "clean" repairs it.
start_db() {
  if ! app_compose run --rm --no-deps --entrypoint test db -f /var/lib/postgresql/data/PG_VERSION; then
    DB_PASSWORD=$(<"$SECRETS/db-password") app_compose up -d --wait --wait-timeout 120 db || return
  fi
  app_compose up -d --wait --wait-timeout 120 db
}

# Shown from here: compose.yaml needs settings that a plain "docker compose" lacks.
failed() {
  app_compose ps --all >&2 || true
  app_compose logs --tail 30 >&2 || true
  fail "The application did not start. Any containers and their last log lines are above."
}

# Without internet nothing can be built or downloaded, so every image must be there already.
check_images() {
  local image images
  images=$(app_compose config --images | sort -u)
  for image in $images; do
    docker image inspect "$image" >/dev/null 2>&1 ||
      fail "The image $image is missing. With internet, run: bash app.sh up"
  done
}

# up [--no-build]
up() {
  local org files=()
  check_docker
  check_fabric
  create_token_keys
  create_passwords_and_pepper

  # A change in any of these replaces the gateways (see compose.yaml). A private key
  # changes only together with its certificate, so it is not read here.
  for org in "${ORGS[@]}"; do
    mapfile -t -O "${#files[@]}" files < <(identity_files "$org" | grep -v keystore)
  done
  KEYS_HASH=$(cat "${files[@]}" "$SECRETS/token-public.pem" | sha256sum | cut -d' ' -f1)
  # The same for the API. The password and the pepper are 256 random bits each, so their hash
  # gives nothing away.
  API_KEYS_HASH=$(cat "$SECRETS/token-public.pem" "$SECRETS/db-app-password" "$SECRETS/pepper" |
    sha256sum | cut -d' ' -f1)
  export KEYS_HASH API_KEYS_HASH

  if [[ ${1-} == --no-build ]]; then
    check_images
  else
    app_compose build ||
      fail "The images could not be built. Without internet, start the images you have: bash app.sh up --no-build"
  fi
  start_db || failed
  # A container of its own, removed afterwards; its output comes here.
  app_compose run --rm migrate || fail "The database migration failed."
  # Returns only when every health check passes.
  app_compose up -d --wait --wait-timeout 120 || failed
}

# run_in_api MODULE : runs it in the API container. What "exec" prints goes to this terminal
# and, unlike the output of a container, into no log of Docker's.
run_in_api() {
  check_docker
  [[ -n $(app_compose ps --status running --quiet api) ]] ||
    fail "The application is not running. Run: bash app.sh up"
  app_compose exec -T api python -m "$1"
}

seed() { run_in_api app.seed; }

reconcile() { run_in_api app.reconcile; }

# "test" is taken by the shell.
run_tests() {
  check_docker
  command -v uv >/dev/null || fail "uv is missing. See README.md."
  app_compose --profile test up -d --wait --wait-timeout 120 db-test
  cd "$ROOT/backend"
  uv run --locked pytest
}

down() {
  check_docker
  # Removes the containers and the networks of the application. The keys, the database and
  # the Fabric network stay.
  app_compose --profile test --profile tools down --remove-orphans
}

clean() {
  local answer=""
  check_docker
  [[ -t 0 ]] || fail "clean asks before it deletes: run it in a terminal. Nothing was deleted."
  echo "This removes the application containers (with the test database), their networks and the database:"
  echo "every user, medicine, batch and audit entry in it (volume $VOLUME)."
  echo "The Fabric network with its ledger, and the files in secrets/, are kept."
  read -r -p "Type yes to continue: " answer || true
  [[ $answer == yes ]] || fail "Nothing was deleted."
  app_compose --profile test --profile tools down --volumes --remove-orphans
}

usage() {
  echo "usage: app.sh up [--no-build]|seed|reconcile|test|down|clean" >&2
  exit 2
}

case "${1-}" in
  up)
    [[ $# == 1 || ($# == 2 && $2 == --no-build) ]] || usage
    up "${2-}"
    ;;
  seed | reconcile | down | clean) "$1" ;;
  test) run_tests ;;
  *) usage ;;
esac
