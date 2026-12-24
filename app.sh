#!/usr/bin/env bash
# Runs the MediShield application on top of the Fabric network:
# app.sh up [--no-build]|seed|reconcile|test|test-ui|down|clean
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

# create_key_pair NAME : secrets/NAME-private.pem and NAME-public.pem, a P-256 pair. What exists
# is never replaced. A missing public key is derived again from the private one.
create_key_pair() {
  local private="$SECRETS/$1-private.pem" public="$SECRETS/$1-public.pem"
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
  [[ $(openssl pkey -in "$private" -pubout) == "$(<"$public")" ]] ||
    fail "$public does not belong to $private. Restore the original private key, or, if it is the original, delete the public one and run up again."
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
      openssl rand -hex 32 >"$SECRETS/$name.tmp"
      # Moved into place only when complete.
      mv "$SECRETS/$name.tmp" "$SECRETS/$name"
    done
  )
  [[ -O $SECRETS/db-password && -O $SECRETS/db-app-password && -O $SECRETS/pepper ]] ||
    fail "The files in $SECRETS belong to another user. Run app.sh as that user, without sudo."
}

# secrets/web-private.pem and web-cert.pem: the web server's key and self-signed certificate. The
# one pair that is replaced: nothing but the browser's trust depends on it. A new one is made when
# one of the two is missing, when they do not belong together, or when under 30 days remain.
create_web_certificate() {
  local key="$SECRETS/web-private.pem" cert="$SECRETS/web-cert.pem"
  [[ ( ! -e $key || -O $key ) && ( ! -e $cert || -O $cert ) ]] ||
    fail "The files in $SECRETS belong to another user. Run app.sh as that user, without sudo."
  if [[ -f $key && -f $cert ]] &&
    openssl x509 -in "$cert" -noout -checkend $((30 * 86400)) >/dev/null 2>&1 &&
    [[ $(openssl x509 -in "$cert" -noout -pubkey) == "$(openssl pkey -in "$key" -pubout 2>/dev/null)" ]]; then
    return
  fi
  # Only this user may read the files.
  (
    umask 077
    mkdir -p "$SECRETS"
    # A leftover file would keep its old mode.
    rm -f "$key.tmp" "$cert.tmp"
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout "$key.tmp" -out "$cert.tmp" \
      -days 397 -subj /CN=localhost -addext subjectAltName=DNS:localhost,IP:127.0.0.1 \
      -addext basicConstraints=critical,CA:FALSE -addext keyUsage=critical,digitalSignature \
      -addext extendedKeyUsage=serverAuth
    # Moved into place only when complete. Should this stop between the two, they do not belong
    # together, and the next "up" makes both again.
    mv "$key.tmp" "$key"
    mv "$cert.tmp" "$cert"
  )
}

# Stops when a file is lost that a new one cannot stand in for. Runs before any file is made, so
# that nothing has changed when the original comes back.
check_lost_files() {
  if docker volume inspect "$VOLUME" >/dev/null 2>&1; then
    # PostgreSQL takes the owner's password only when it creates the database.
    [[ -f $SECRETS/db-password ]] ||
      fail "The database exists, but $SECRETS/db-password is missing. Restore the file."
    [[ -f $SECRETS/pepper ]] || check_lost_pepper
  fi
  [[ -f $SECRETS/label-private.pem ]] || check_lost_label_key
}

# Only the database knows whether the lost pepper was ever used, so it is started here.
check_lost_pepper() {
  local query="SELECT to_regclass('pepper_versions') IS NOT NULL" used
  local psql=(app_compose exec -T db psql -U medishield -d medishield -qtAX -v ON_ERROR_STOP=1 -c)
  start_db || failed
  used=$("${psql[@]}" "$query") || fail "$SECRETS/pepper is missing, and the database could not be asked about it."
  # Without the table, the database is older than the pepper.
  [[ $used == t ]] || return 0
  # Every verifier of a scratch code names a row of this table.
  used=$("${psql[@]}" "SELECT count(*) FROM pepper_versions") ||
    fail "$SECRETS/pepper is missing, and the database could not be asked about it."
  [[ $used == 0 ]] ||
    fail "$SECRETS/pepper is missing, but this database was used with it. Restore the file: with another one, no scratch code already printed could be checked."
}

# The ledger takes one label key and never another. The gateways may be down, so its peer is asked.
check_lost_label_key() {
  local said
  said=$(use_org manufacturer &&
    query '{"function":"OrganisationContract:GetOrganisation","Args":["ManufacturerMSP"]}' 2>&1) ||
    fail "$SECRETS/label-private.pem is missing, and the ledger could not be asked about it: $said"
  [[ $said == *'"labelPublicKey":""'* ]] ||
    fail "$SECRETS/label-private.pem is missing, but its public key is on the ledger. Restore the file: the ledger takes no other key, so without it no labels can be made."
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
  # Two at once could each make a label key, and the ledger would keep the one whose file the other
  # has replaced. The lock is on this file and ends with this process.
  command -v flock >/dev/null || fail "flock is missing. Run: sudo apt install util-linux"
  exec 9<"$ROOT/app.sh"
  flock -n 9 || fail "Another \"app.sh up\" is running. Wait until it has ended."
  check_docker
  check_fabric
  command -v openssl >/dev/null || fail "openssl is missing. Run: sudo apt install openssl"
  check_lost_files
  # The API signs user tokens with the private key, and the gateways check them with the public one.
  create_key_pair token
  # The manufacturer's gateway signs labels.
  create_key_pair label
  create_passwords_and_pepper
  create_web_certificate

  # A change in any of these replaces the gateways (see compose.yaml). A private key changes
  # only together with its certificate or its public key, so it is not read here.
  for org in "${ORGS[@]}"; do
    mapfile -t -O "${#files[@]}" files < <(identity_files "$org" | grep -v keystore)
  done
  KEYS_HASH=$(cat "${files[@]}" "$SECRETS/token-public.pem" "$SECRETS/label-public.pem" |
    sha256sum | cut -d' ' -f1)
  # The same for the API. The password and the pepper are 256 random bits each, so their hash
  # gives nothing away.
  API_KEYS_HASH=$(cat "$SECRETS/token-public.pem" "$SECRETS/db-app-password" "$SECRETS/pepper" |
    sha256sum | cut -d' ' -f1)
  # And for the web server.
  WEB_KEYS_HASH=$(sha256sum <"$SECRETS/web-cert.pem" | cut -d' ' -f1)
  export KEYS_HASH API_KEYS_HASH WEB_KEYS_HASH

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
  # Through the manufacturer's gateway, so it must run.
  run_in_api app.label_key ||
    fail "The application is running, but no labels can be made (see the line above)."
  echo "The application is at https://localhost:5173"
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

# Browser tests (frontend/e2e) on the running application, as the admins of the four organisations.
# UI_EMAIL_<ORGANISATION> names another admin than the first one. A password comes from
# UI_PASSWORD_<ORGANISATION> or is asked for. The tests get it in their environment, never on a
# command line.
test_ui() {
  local org email password
  check_docker
  [[ -n $(app_compose ps --status running --quiet web) ]] ||
    fail "The application is not running. Run: bash app.sh up"
  bash "$NETWORK_DIR/scripts/check-node.sh"
  cd "$ROOT/frontend"
  [[ -x node_modules/.bin/playwright ]] || fail "The packages of the pages are missing. Run: (cd frontend && npm ci)"
  # CHROMIUM_PATH: another Chromium than the one that Playwright downloads.
  node -e 'const { chromium } = require("@playwright/test");
    process.exit(require("fs").existsSync(process.env.CHROMIUM_PATH || chromium.executablePath()) ? 0 : 1)' ||
    fail "Chromium is missing. Run: (cd frontend && npx playwright install --with-deps chromium)"
  for org in "${ORGS[@]}"; do
    email="UI_EMAIL_${org^^}" password="UI_PASSWORD_${org^^}"
    export "$email=${!email:-admin@$(org_domain "$org")}"
    if [[ -z ${!password-} ]]; then
      [[ -t 0 ]] || fail "$password is not set, and there is no terminal to ask for it."
      # Ctrl-D ends "read" with an error. The next line then says what is missing.
      IFS= read -rsp "Password of ${!email}: " "$password" || true
      echo >&2
      [[ -n ${!password} ]] || fail "No password was given."
    fi
    export "${password?}"
  done
  # With these set, Playwright would log what is typed.
  unset DEBUG PWDEBUG
  node_modules/.bin/playwright test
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
  echo "usage: app.sh up [--no-build]|seed|reconcile|test|test-ui|down|clean" >&2
  exit 2
}

case "${1-}" in
  up)
    [[ $# == 1 || ($# == 2 && $2 == --no-build) ]] || usage
    up "${2-}"
    ;;
  seed | reconcile | down | clean) "$1" ;;
  test) run_tests ;;
  test-ui)
    [[ $# == 1 ]] || usage
    test_ui
    ;;
  *) usage ;;
esac
