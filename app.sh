#!/usr/bin/env bash
# Runs the MediShield application on top of the Fabric network:
# app.sh up [--no-build] [--phone ADDRESS]|seed|reconcile|test|test-ml|test-ui|train|evaluate|measure|evidence|down|clean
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

# private_address TEXT : whether this is one private IPv4 address (10/8, 172.16/12 or 192.168/16) in
# its usual form. A leading zero is refused, because some programs then read the number as octal.
private_address() {
  local part='(0|[1-9][0-9]{0,2})' number
  [[ $1 =~ ^$part\.$part\.$part\.$part$ ]] || return 1
  for number in "${BASH_REMATCH[@]:1}"; do
    ((number <= 255)) || return 1
  done
  [[ $1 == 10.* || $1 == 192.168.* || ($1 == 172.* && ${BASH_REMATCH[2]} -ge 16 && ${BASH_REMATCH[2]} -le 31) ]]
}

# phone_certificate_fits ADDRESS : the three files for phones are there, belong together, are for this
# address and have at least 30 days left.
phone_certificate_fits() {
  local ca="$SECRETS/phone-ca.pem" cert="$SECRETS/phone-cert.pem" key="$SECRETS/phone-private.pem"
  [[ -f $ca && -f $cert && -f $key ]] &&
    openssl x509 -in "$cert" -noout -checkend $((30 * 86400)) >/dev/null 2>&1 &&
    openssl verify -purpose sslserver -verify_ip "$1" -CAfile "$ca" "$cert" >/dev/null 2>&1 &&
    [[ $(openssl x509 -in "$cert" -noout -pubkey) == "$(openssl pkey -in "$key" -pubout 2>/dev/null)" ]]
}

# create_phone_certificate ADDRESS : secrets/phone-private.pem and phone-cert.pem, the key and the
# certificate of the server for phones, and phone-ca.pem, the authority that signed it. Phones trust
# an authority, not a single certificate. Its key signs this one certificate and is then gone, so that
# nobody can make another one that a phone would trust. So a new certificate has a new authority.
create_phone_certificate() {
  local ca="$SECRETS/phone-ca.pem" cert="$SECRETS/phone-cert.pem" key="$SECRETS/phone-private.pem" file ca_key
  for file in "$ca" "$cert" "$key"; do
    [[ ! -e $file || -O $file ]] ||
      fail "The files in $SECRETS belong to another user. Run app.sh as that user, without sudo."
  done
  ! phone_certificate_fits "$1" || return 0
  # Only this user may read the files.
  (
    umask 077
    mkdir -p "$SECRETS"
    # A leftover file would keep its old mode.
    rm -f "$ca.tmp" "$cert.tmp" "$key.tmp"
    # The authority's key is never in a file and on no command line: openssl reads it from a pipe.
    ca_key=$(openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256)
    # A name of its own each time, because a phone may still hold an earlier one.
    openssl req -x509 -new -key <(printf '%s\n' "$ca_key") -out "$ca.tmp" -days 398 \
      -subj "/O=MediShield/CN=MediShield demonstration authority $(openssl rand -hex 4)" \
      -addext basicConstraints=critical,CA:TRUE,pathlen:0 -addext keyUsage=critical,keyCertSign
    # 397 days: iPhones take at most 825.
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout "$key.tmp" -out "$cert.tmp" \
      -CA "$ca.tmp" -CAkey <(printf '%s\n' "$ca_key") -days 397 -subj "/CN=$1" \
      -addext "subjectAltName=IP:$1" -addext basicConstraints=critical,CA:FALSE \
      -addext keyUsage=critical,digitalSignature -addext extendedKeyUsage=serverAuth
    # Moved into place only when all are complete. Should this stop in between, they do not belong
    # together, and the next "up --phone" makes all three again.
    mv "$key.tmp" "$key"
    mv "$cert.tmp" "$cert"
    mv "$ca.tmp" "$ca"
  )
  phone_certificate_fits "$1" || fail "The certificate for phones could not be made."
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

# phone_container : the ID of the container for phones, or nothing. Fails if Docker does not say.
phone_container() { app_compose --profile phone ps --all --quiet web-phone; }

close_phone_port() {
  local container
  container=$(phone_container) || return
  [[ -z $container ]] || app_compose --profile phone rm --stop --force web-phone
}

# After an "up --phone" that did not end well. Silent only if there surely is no container for phones.
warn_open_port() {
  local container
  ! container=$(phone_container 2>/dev/null) || [[ -n $container ]] || return 0
  echo "Port 5174 may be open to other computers. To close it, run: bash app.sh up" >&2
}

# print_phone_help ADDRESS
print_phone_help() {
  cat <<EOF
The staff pages stay on this computer: https://localhost:5173
Phones on the same network check packs at: https://$1:5174/verify
To avoid the browser's warning there, install https://$1:5174/medishield-ca.crt on the phone, but
only if its SHA-256 fingerprint is the same as this one. Remove it after the demonstration.
  $(openssl x509 -in "$SECRETS/phone-ca.pem" -noout -fingerprint -sha256 | cut -d= -f2)
Labels made from now on open this address. Labels made earlier name another one: read them with the
scanner of the page.
If the phone does not reach the page: is $1 the address of this computer in that network
(on Windows: ipconfig)? Is the phone in the same network? Does the firewall let port 5174 in?
To close port 5174 again: bash app.sh up
EOF
}

# up [--no-build] [--phone ADDRESS]
up() {
  local org files=() build=yes phone=""
  while (($#)); do
    case "$1" in
      --no-build) build="" ;;
      --phone)
        [[ $# -ge 2 && -z $phone ]] || usage
        phone="$2"
        private_address "$phone" ||
          fail "\"$phone\" is not a private IPv4 address. Give the one that this computer has in the phone's network, such as 192.168.1.20. Nothing was changed."
        shift
        ;;
      *) usage ;;
    esac
    shift
  done
  # Two at once could each make a label key, and the ledger would keep the one whose file the other
  # has replaced. The lock is on this file and ends with this process.
  command -v flock >/dev/null || fail "flock is missing. Run: sudo apt install util-linux"
  exec 9<"$ROOT/app.sh"
  flock -n 9 || fail "Another \"app.sh up\" is running. Wait until it has ended."
  check_docker
  if [[ -n $phone ]]; then
    # Read by compose.yaml: starts web-phone too, and new labels open its address.
    export COMPOSE_PROFILES=phone VERIFY_URL="https://$phone:5174/verify"
    # On every way out before the end, a signal included.
    trap warn_open_port EXIT
  else
    export COMPOSE_PROFILES=""
    # First, so that the port is closed even if something below goes wrong.
    close_phone_port || fail "The way in for phones (port 5174) could not be closed. It may still be open."
  fi
  check_fabric
  command -v openssl >/dev/null || fail "openssl is missing. Run: sudo apt install openssl"
  check_lost_files
  # The API signs user tokens with the private key, and the gateways check them with the public one.
  create_key_pair token
  # The manufacturer's gateway signs labels.
  create_key_pair label
  create_passwords_and_pepper
  create_web_certificate
  [[ -z $phone ]] || create_phone_certificate "$phone"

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
  # And for the one for phones.
  if [[ -n $phone ]]; then
    PHONE_KEYS_HASH=$(cat "$SECRETS/phone-cert.pem" "$SECRETS/phone-ca.pem" | sha256sum | cut -d' ' -f1)
    export PHONE_KEYS_HASH
  fi

  if [[ -z $build ]]; then
    check_images
  else
    app_compose build ||
      fail "The images could not be built. Without internet, start the images you have: bash app.sh up --no-build${phone:+ --phone $phone}"
  fi
  start_db || failed
  # A container of its own, removed afterwards; its output comes here.
  app_compose run --rm migrate || fail "The database migration failed."
  # Returns only when every health check passes.
  app_compose up -d --wait --wait-timeout 120 || failed
  # Through the manufacturer's gateway, so it must run.
  run_in_api app.label_key ||
    fail "The application is running, but no labels can be made (see the line above)."
  if [[ -n $phone ]]; then
    print_phone_help "$phone"
    trap - EXIT
  else
    echo "The application is at https://localhost:5173"
  fi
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

# in_ml COMMAND... : runs it in the project of the simulator and the training. app.detection is read
# from the API's folder, so that both use the same code.
in_ml() {
  command -v uv >/dev/null || fail "uv is missing. See README.md."
  (cd "$ROOT/ml" && PYTHONPATH="$ROOT/backend" uv run --locked "$@")
}

test_ml() {
  in_ml pytest
  in_ml ruff check .
  in_ml ruff format --check .
}

# Writes backend/app/detection/model.json, docs/score-vectors.json and ml/scan-only-model.json again.
train() { in_ml python train.py; }

# evaluate tune|test|tables [--check] : what each part of the detection finds in simulated packs
# (results/detection). There is no option for other seeds.
evaluate() {
  [[ $# == 1 || ($# == 2 && $2 == --check) ]] || usage
  [[ $1 == tune || $1 == test || $1 == tables ]] || usage
  in_ml python evaluate.py "$@"
}

# Whether these options ask for a measurement. With any other, such as --help, --tables or a mistyped
# one, measure.py needs no running system.
is_measurement() {
  while (($#)); do
    case "$1" in
      --short | --name=*) shift ;;
      --name)
        (($# > 1)) || return 1
        shift 2
        ;;
      *) return 1 ;;
    esac
  done
}

# measure [--short] [--name NAME] | --tables [--check] : how fast the running system answers
# (results/performance). It adds packs to the ledger that can never be removed, says how many, and asks
# first. --tables makes the tables from what is stored, without any request.
measure() {
  command -v uv >/dev/null || fail "uv is missing. See README.md."
  if is_measurement "$@"; then
    check_docker
    check_fabric
    [[ -n $(app_compose ps --status running --quiet api) ]] ||
      fail "The application is not running. Run: bash app.sh up"
    # Judging a pack is measured there, never in the real database.
    app_compose --profile test up -d --wait --wait-timeout 120 db-test
  fi
  cd "$ROOT/backend"
  PYTHONPATH="$ROOT/backend" uv run --locked python "$ROOT/test/measure.py" "$@"
}

# Browser tests (frontend/e2e) on the running application, as the admins of the four organisations.
# UI_REPORT is a file for a report, for "evidence".
test_ui() {
  check_browser_tests
  ask_for_passwords
  cd "$ROOT/frontend"
  # With these set, Playwright would log what is typed.
  unset DEBUG PWDEBUG
  node_modules/.bin/playwright test
}

check_browser_tests() {
  check_docker
  [[ -n $(app_compose ps --status running --quiet web) ]] ||
    fail "The application is not running. Run: bash app.sh up"
  bash "$NETWORK_DIR/scripts/check-node.sh"
  [[ -x $ROOT/frontend/node_modules/.bin/playwright ]] || fail "The packages of the pages are missing. Run: (cd frontend && npm ci)"
  # CHROMIUM_PATH: another Chromium than the one that Playwright downloads.
  (cd "$ROOT/frontend" && node -e 'const { chromium } = require("@playwright/test");
    process.exit(require("fs").existsSync(process.env.CHROMIUM_PATH || chromium.executablePath()) ? 0 : 1)') ||
    fail "Chromium is missing. Run: (cd frontend && npx playwright install --with-deps chromium)"
}

# UI_EMAIL_<ORGANISATION> names another admin than the first one. A password comes from
# UI_PASSWORD_<ORGANISATION> or is asked for. The tests get it in their environment, never on a
# command line.
ask_for_passwords() {
  local org email password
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
}

# Runs all tests and links them to the requirements: test/evidence.py, which says what stays behind
# and asks before it starts.
evidence() {
  local folder
  command -v uv >/dev/null || fail "uv is missing. See README.md."
  # With any option it runs no test.
  if (($# == 0)); then
    check_docker
    check_fabric
    check_browser_tests
    for folder in chaincode gateway frontend e2e; do
      [[ -d $ROOT/$folder/node_modules ]] || fail "Packages are missing. Run: (cd $folder && npm ci)"
    done
    ask_for_passwords
  fi
  cd "$ROOT/backend"
  PYTHONPATH="$ROOT/backend" uv run --locked python "$ROOT/test/evidence.py" "$@"
}

down() {
  check_docker
  # Removes the containers and the networks of the application. The keys, the database and
  # the Fabric network stay.
  app_compose --profile test --profile tools --profile phone down --remove-orphans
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
  app_compose --profile test --profile tools --profile phone down --volumes --remove-orphans
}

usage() {
  echo "usage: app.sh up [--no-build] [--phone ADDRESS]|seed|reconcile|test|test-ml|test-ui|train|evaluate|measure|evidence|down|clean" >&2
  echo "  --phone ADDRESS  also opens the check of a pack to phones on the same network. ADDRESS is this" >&2
  echo "                   computer's own there, such as 192.168.1.20. A plain \"up\" closes it again." >&2
  echo "  evaluate tune|test|tables [--check]  measures the detection on simulated packs. See README.md," >&2
  echo "                   \"The evaluation\"." >&2
  echo "  measure [--short] [--name NAME]  measures how fast the running system answers. It adds packs that" >&2
  echo "                   stay on the ledger for ever, and asks first. \"measure --tables [--check]\" makes" >&2
  echo "                   the tables. See README.md, \"Times of the running system\"." >&2
  echo "  evidence         runs all tests and writes which of them show which requirement. It adds data that" >&2
  echo "                   stays on the ledger for ever, and asks first. \"evidence --tables [--check]\" makes" >&2
  echo "                   the tables. See README.md, \"Requirements and their tests\"." >&2
  exit 2
}

case "${1-}" in
  up)
    shift
    up "$@"
    ;;
  seed | reconcile | train | down | clean) "$1" ;;
  evaluate)
    shift
    evaluate "$@"
    ;;
  measure)
    shift
    measure "$@"
    ;;
  evidence)
    shift
    evidence "$@"
    ;;
  test) run_tests ;;
  test-ml) test_ml ;;
  test-ui)
    [[ $# == 1 ]] || usage
    test_ui
    ;;
  *) usage ;;
esac
