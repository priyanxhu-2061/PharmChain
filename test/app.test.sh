#!/usr/bin/env bash
# Checks the running application. Run it after "bash app.sh up" and "bash app.sh seed".
# Nothing is skipped: every check below either passes or stops the script with FAIL.
# It leaves behind three deactivated users, one medicine and its batches, one rejected recall,
# and suspends the distributor for a moment (it is approved again).
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network/orgs.sh

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

for tool in curl openssl python3 script; do
  command -v "$tool" >/dev/null || fail "$tool is missing"
done

# absent GREP_ARGS... : grep looked, and found nothing. "! grep" would also pass when grep
# itself fails.
absent() {
  local status=0
  grep "$@" || status=$?
  [[ $status == 1 ]]
}

# service NAME : the ID of that container of the application, running or not.
service() {
  docker ps -aq --filter label=com.docker.compose.project=medishield-app \
    --filter "label=com.docker.compose.service=$1"
}
# gateway ORG : the ID of that organisation's gateway container.
gateway() { service "gateway-$1"; }

# Passwords and tokens used here are kept in files that only this user can read.
umask 077
tmp=$(mktemp -d)
# The one temporary container, and what to put back even when a check fails.
client="medishield-app-test-$$"
stopped_gateway=""
edited_medicine=""
# The distributor's ID while it may be suspended, and a row made PENDING on purpose.
suspended=""
pending_row=""
test_users=()
brand="API test brand"

sql() { docker exec -i "$(service db)" psql -U medishield -d medishield -qtAX -v ON_ERROR_STOP=1 -c "$1"; }

restore_brand() {
  sql "UPDATE medicines SET brand_name = '$brand' WHERE id = '$edited_medicine'" >/dev/null &&
    edited_medicine=""
}

# Approves the distributor again after a failed check. A change left PENDING within 5 minutes
# of another can never be settled by reconcile, so this run's own such rows are removed: those
# whose audit entry, saved in the same database transaction, names this run's regulator.
approve_again() {
  call reg POST "/organisations/$suspended/approve" >/dev/null || true
  [[ $(status_of DistributorMSP) == APPROVED ]] ||
    { echo "FAIL: the distributor is not approved again: approve it as the regulator" >&2; return 1; }
  sql "DELETE FROM blockchain_transactions t USING audit_logs a, users u
    WHERE t.status = 'PENDING' AND t.entity_id = '$suspended'
      AND a.entity_id = t.entity_id AND a.created_at = t.created_at
      AND u.id = a.user_id AND u.email = '$reg_email'
    RETURNING 'removed the unsettled test transaction ' || t.id" >&2
}

# Through the application's own code. Test users cannot be deleted: the audit log names them.
deactivate_users='
import sys
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.db import get_engine
from app.models import User
from app.seed import audit
with Session(get_engine()) as session:
    for user in session.scalars(select(User).where(User.email.in_(sys.argv[1:]))):
        user.is_active = False
        audit(session, "user", user.id)
    session.commit()
'

cleanup() {
  local status=$?
  trap - EXIT
  docker rm -f "$client" >/dev/null 2>&1 || true
  if [[ -n $stopped_gateway ]]; then
    docker start "$stopped_gateway" >/dev/null || echo "FAIL: start the gateway by hand" >&2
  fi
  [[ -z $edited_medicine ]] || restore_brand || echo "FAIL: restore medicines.brand_name by hand" >&2
  [[ -z $suspended ]] || approve_again || status=1
  [[ -z $pending_row ]] ||
    sql "UPDATE blockchain_transactions SET status = 'COMMITTED' WHERE id = '$pending_row' AND status = 'PENDING'" ||
    echo "FAIL: set transaction $pending_row to COMMITTED by hand" >&2
  if ((${#test_users[@]})); then
    docker exec -i "$(service api)" python -c "$deactivate_users" "${test_users[@]}" ||
      { echo "FAIL: the test users are still active: ${test_users[*]}" >&2; status=1; }
  fi
  rm -rf "$tmp"
  exit "$status"
}
trap cleanup EXIT

# inspect ORG TEMPLATE
inspect() { docker inspect -f "$2" "$(gateway "$1")"; }

for file in secrets/token-private.pem secrets/token-public.pem secrets/db-password \
  secrets/db-app-password secrets/pepper; do
  [[ -f $file ]] || fail "$file is missing: run app.sh up"
  [[ $(stat -c %a "$file") == 600 ]] || fail "$file must have mode 600"
  git check-ignore -q "$file" || fail "Git does not ignore $file"
done

[[ $(docker network inspect -f '{{.Internal}}' medishield-app) == true ]] ||
  fail "the network medishield-app is missing or not internal"

for org in "${ORGS[@]}"; do
  [[ -n $(gateway "$org") ]] || fail "gateway-$org is not running: run app.sh up"
  [[ $(inspect "$org" '{{.State.Health.Status}}') == healthy ]] || fail "gateway-$org is not healthy"
  [[ $(inspect "$org" '{{len .HostConfig.PortBindings}}') == 0 ]] || fail "gateway-$org publishes a port"
  [[ $(inspect "$org" '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}') == "medishield medishield-app " ]] ||
    fail "gateway-$org is on the wrong networks"
  [[ $(inspect "$org" '{{.Config.User}}') == "$(id -u):$(id -g)" ]] || fail "gateway-$org runs as another user"
  [[ $(inspect "$org" '{{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}}') == \
    "true [ALL] [no-new-privileges:true]" ]] || fail "gateway-$org is not locked down"

  # Exactly its organisation's three files and the token's public key, all read-only.
  dir="$PWD/network/organizations/$(org_domain "$org")"
  expected=$(printf '%s\n' \
    "$dir/msp/tlscacerts/ca.crt /run/medishield/tls-ca.crt false" \
    "$dir/users/gateway/msp/signcerts/cert.pem /run/medishield/cert.pem false" \
    "$dir/users/gateway/msp/keystore/key.pem /run/medishield/key.pem false" \
    "$PWD/secrets/token-public.pem /run/medishield/token-public.pem false" | sort)
  # Source, place in the container, and whether it can be written.
  actual=$(inspect "$org" '{{range .Mounts}}{{println .Source .Destination .RW}}{{end}}' | sed '/^$/d' | sort)
  [[ $actual == "$expected" ]] || fail "gateway-$org has the wrong mounts:
$actual"
done
echo "ok: four healthy gateways, no published port, locked down, only their own files mounted"

db=$(service db)
[[ -n $db ]] || fail "db is not running: run app.sh up"
[[ $(docker inspect -f '{{.State.Health.Status}}' "$db") == healthy ]] || fail "db is not healthy"
[[ $(docker inspect -f '{{len .HostConfig.PortBindings}}' "$db") == 0 ]] || fail "db publishes a port"
[[ $(docker inspect -f '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}' "$db") == "medishield-app " ]] ||
  fail "db is on the wrong networks"
[[ $(docker inspect -f '{{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}}' "$db") == \
  "postgres true [ALL] [no-new-privileges:true]" ]] || fail "db is not locked down"
# Over the network, as the API will come, and with the password of the file.
docker exec -i "$db" sh -c 'PGPASSWORD=$(cat) psql -h db -U medishield -d medishield -qtAc "SELECT 1"' \
  <secrets/db-password >/dev/null || fail "db does not take the password in secrets/db-password"
docker exec -i "$db" sh -c 'PGPASSWORD=$(cat) psql -h db -U medishield_app -d medishield -qtAc "SELECT 1"' \
  <secrets/db-app-password >/dev/null || fail "db does not take the password in secrets/db-app-password"
echo "ok: a healthy database on medishield-app only, locked down, with the generated passwords"

# "docker inspect" shows environment, command and labels to everyone who may use Docker.
# The search takes its pattern from a file, so that no secret is in a process list.
{
  cat secrets/db-password secrets/db-app-password secrets/pepper
  grep -v '^-----' secrets/token-private.pem
} >"$tmp/file-secrets"
absent -q '^$' "$tmp/file-secrets" || fail "an empty line among the secrets would match everything"
mapfile -t containers < <(docker ps -aq --filter label=com.docker.compose.project=medishield-app)
docker inspect "${containers[@]}" >"$tmp/inspect"
absent -qF -f "$tmp/file-secrets" "$tmp/inspect" ||
  fail "docker inspect shows a database password, the pepper or the token key"
echo "ok: docker inspect shows no database password, no pepper and no token key"

# Looks through every file the gateway's user can read, and the environment, for PEM private
# keys, and prints a SHA-256 of each one's contents and where it is. So a renamed copy is found too, also inside
# a larger file. Not found: a key that is encrypted, compressed or not in PEM form (such as DER),
# one in a file this user cannot read, and anything under /proc, /sys and /dev (so memory too).
find_keys='
const fs = require("fs"), crypto = require("crypto");
// A header alone is not a key: libraries name it in their code. "\\n" is a line end inside JSON.
const pem = /-----BEGIN [A-Z ]*PRIVATE KEY-----((?:[A-Za-z0-9+\/=\s]|\\[rn]){40,})-----END [A-Z ]*PRIVATE KEY-----/g;
function report(text, place) {
    for (const [, body] of text.matchAll(pem)) {
        console.log(crypto.createHash("sha256").update(body.replace(/\\[rn]|\s/g, "")).digest("hex"), place);
    }
}
function walk(dir) {
    let entries = [];
    try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const entry of entries) {
        const path = `${dir === "/" ? "" : dir}/${entry.name}`;
        if (["/proc", "/sys", "/dev"].includes(path)) continue;
        if (entry.isDirectory()) walk(path);
        if (!entry.isFile() && !entry.isSymbolicLink()) continue;
        try {
            if (fs.statSync(path).isFile()) report(fs.readFileSync(path, "latin1"), path);
        } catch { /* not readable by this user */ }
    }
}
walk("/");
Object.values(process.env).forEach(value => report(value, "environment"));
'
# The same SHA-256, of a key file on this computer.
key_hash() { grep -v '^-----' "$1" | tr -d '[:space:]' | sha256sum | cut -d' ' -f1; }
declare -A keys
keys[$(key_hash secrets/token-private.pem)]=token
for org in "${ORGS[@]}"; do
  key=$(key_hash "network/organizations/$(org_domain "$org")/users/gateway/msp/keystore/key.pem")
  [[ -z ${keys[$key]-} ]] || fail "two keys are the same, so this check would prove nothing"
  keys[$key]=$org
done
# key_names : turns the lines "hash place" of a search into the names of the keys.
# Passed over: a key found in the GnuTLS library file that is none of our five. The library
# carries public self-test keys. So another, unknown key hidden in that file would be missed;
# one of our own keys would still be reported.
key_names() {
  local key place
  while read -r key place; do
    [[ -z ${keys[$key]-} && $place == /usr/lib/*/libgnutls.so* ]] && continue
    echo "${keys[$key]-unknown}"
  done
}
for org in "${ORGS[@]}"; do
  seen=$(docker exec -i "$(gateway "$org")" node - <<<"$find_keys") || fail "could not search gateway-$org"
  [[ -n $seen ]] || fail "the key search found no private key in gateway-$org, not even its own"
  # Exactly its own key: one line, and the right one.
  names=$(key_names <<<"$seen")
  [[ $names == "$org" ]] || fail "gateway-$org can read these keys: ${names//$'\n'/, } (expected only $org)"
done
echo "ok: each gateway can read only its own organisation's key, and not the token key"

# A temporary container on medishield-app, where the API will be. It alone gets the token
# private key, and signs gateway tokens inside, so that no token is ever shown.
calls='
const { readFileSync } = require("fs");
const { randomUUID } = require("crypto");
const { SignJWT, importPKCS8 } = require("jose");
const orgs = process.argv.slice(2);
const msp = org => `${org[0].toUpperCase()}${org.slice(1)}MSP`;
(async () => {
    const key = await importPKCS8(readFileSync("/key.pem", "utf8"), "ES256");
    let failures = 0;
    const tokenFor = (org, audience) => new SignJWT({ org: msp(org), role: "admin" })
        .setProtectedHeader({ alg: "ES256" }).setIssuer("medishield-api").setAudience(audience)
        .setSubject(randomUUID()).setJti(randomUUID()).setIssuedAt().setExpirationTime("2m").sign(key);
    // A session token, as a browser holds it, is for the API only.
    const session = await tokenFor(orgs[0], "medishield");
    const refused = await fetch(`http://gateway-${orgs[0]}:3000/operations/GetOrganisation`, {
        method: "POST",
        headers: { authorization: `Bearer ${session}`, "content-type": "application/json" },
        body: JSON.stringify({ mspId: msp(orgs[0]) }),
        signal: AbortSignal.timeout(20000),
    });
    if (refused.status !== 401) {
        failures++;
        console.error(`a session token at gateway-${orgs[0]}: ${refused.status}`);
    }
    for (const caller of orgs) {
        const token = await tokenFor(caller, "medishield-gateway");
        // To the file of secrets that the logs are searched for at the end, not to the screen.
        console.log(`token ${token}`);
        for (const target of orgs) {
            const response = await fetch(`http://gateway-${target}:3000/operations/GetOrganisation`, {
                method: "POST",
                headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
                body: JSON.stringify({ mspId: msp(caller) }),
                signal: AbortSignal.timeout(20000),
            });
            const body = await response.json();
            const good = caller === target
                ? response.status === 200 && body.result?.mspId === msp(caller)
                : response.status === 403 && body.code === "WRONG_ORGANISATION";
            if (!good) {
                failures++;
                console.error(`${msp(caller)} at gateway-${target}: ${response.status} ${body.code ?? ""}`);
            }
        }
    }
    process.exit(failures ? 1 : 0);
})().catch(error => { console.error(error.message); process.exit(1); });
'
image=$(inspect manufacturer '{{.Config.Image}}')
docker run --rm -i --name "$client" --network medishield-app --user "$(id -u):$(id -g)" \
  --read-only --cap-drop ALL \
  -v "$PWD/secrets/token-private.pem:/key.pem:ro" \
  "$image" node - "${ORGS[@]}" <<<"$calls" >"$tmp/session-secrets" || fail "the gateway calls went wrong"
echo "ok: a session token is refused; each gateway token works at its own gateway only"

# The API container.
api=$(service api)
[[ -n $api ]] || fail "api is not running: run app.sh up"
[[ $(docker inspect -f '{{.State.Health.Status}}' "$api") == healthy ]] || fail "api is not healthy"
[[ $(docker inspect -f '{{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}}' "$api") == \
  "$(id -u):$(id -g) true [ALL] [no-new-privileges:true]" ]] || fail "api is not locked down"
[[ $(docker inspect -f '{{json .HostConfig.PortBindings}}' "$api") == \
  '{"8000/tcp":[{"HostIp":"127.0.0.1","HostPort":"8000"}]}' ]] || fail "api is not published on 127.0.0.1:8000 only"
[[ $(docker inspect -f '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}' "$api") == \
  "medishield-app medishield-web " ]] || fail "api is on the wrong networks"
[[ $(docker network inspect -f '{{range .Containers}}{{.Name}} {{end}}' medishield-web) == \
  "$(docker inspect -f '{{slice .Name 1}}' "$api") " ]] || fail "something else is on medishield-web"
expected=$(printf '%s\n' \
  "$PWD/secrets/token-private.pem /run/medishield/token-private.pem false" \
  "$PWD/secrets/db-app-password /run/medishield/db-password false" \
  "$PWD/secrets/pepper /run/medishield/pepper false" | sort)
actual=$(docker inspect -f '{{range .Mounts}}{{println .Source .Destination .RW}}{{end}}' "$api" | sed '/^$/d' | sort)
[[ $actual == "$expected" ]] || fail "api has the wrong mounts:
$actual"

# curl, never through a web proxy.
request() { curl --noproxy '*' -sS --max-time 150 "$@"; }
API=http://127.0.0.1:8000/api/v1
[[ $(request -o /dev/null -w '%{http_code}' "$API/health") == 200 ]] || fail "the API does not answer on 127.0.0.1:8000"
# An address of this computer that is not 127.0.0.1.
other=$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' medishield-web)
! request -o /dev/null --max-time 5 "http://$other:8000/api/v1/health" 2>/dev/null ||
  fail "the API answers on $other too, not only on 127.0.0.1"
echo "ok: a healthy, locked-down API with three files, published on 127.0.0.1:8000 only"

# The same search as in the gateways, in Python.
find_keys_python='
import hashlib, os, re
pem = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----((?:[A-Za-z0-9+/=\s]|\\[rn]){40,})-----END [A-Z ]*PRIVATE KEY-----")
def report(text, place):
    for body in pem.findall(text):
        print(hashlib.sha256(re.sub(r"\\[rn]|\s", "", body).encode()).hexdigest(), place)
for folder, folders, files in os.walk("/"):
    folders[:] = [name for name in folders if os.path.join(folder, name) not in ("/proc", "/sys", "/dev")]
    for name in files:
        path = os.path.join(folder, name)
        try:
            if os.path.isfile(path):
                with open(path, "rb") as file:
                    report(file.read().decode("latin1"), path)
        except OSError:
            pass  # not readable by this user
for value in os.environ.values():
    report(value, "environment")
'
seen=$(docker exec -i "$api" python - <<<"$find_keys_python") || fail "could not search api"
[[ -n $seen ]] || fail "the key search found no private key in api, not even the token key"
names=$(key_names <<<"$seen")
[[ $names == token ]] || fail "api can read these keys: ${names//$'\n'/, } (expected only token)"
docker exec "$api" python -c '
import importlib.util, os, sys
found = [name for name in ("pytest", "ruff", "httpx2") if importlib.util.find_spec(name)]
found += [path for path in ("/app/tests", "/app/.venv/bin/pytest", "/app/.env") if os.path.exists(path)]
sys.exit(f"in the image: {found}" if found else 0)' || fail "the image holds tests or development packages"
echo "ok: the API holds the token key and no Fabric key, and no tests or development packages"

# Nothing from the API reaches a peer, by name or by address.
connect='
import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), 5).close()
except OSError:
    sys.exit(3)
'
for org in "${ORGS[@]}"; do
  name="peer0.$(org_domain "$org")"
  port=$(org_peer_port "$org")
  address=$(docker inspect -f '{{(index .NetworkSettings.Networks "medishield").IPAddress}}' "$name")
  # That the address is right: the gateway reaches it.
  docker exec "$(gateway "$org")" node -e "
    require('net').connect($port, '$address').on('connect', () => process.exit(0)).on('error', () => process.exit(1))" ||
    fail "gateway-$org cannot reach $address:$port"
  for target in "$name" "$address"; do
    status=0
    docker exec "$api" python -c "$connect" "$target" "$port" || status=$?
    [[ $status == 3 ]] || fail "api can open a connection to $target:$port (or the check broke: $status)"
  done
done
# Nor to the world outside: no connection by address, and no outside name is looked up.
# The two settings first, because on a computer without a network the tries below pass anyway.
[[ $(docker network inspect -f '{{index .Options "com.docker.network.bridge.enable_ip_masquerade"}}' medishield-web) == false ]] ||
  fail "medishield-web translates addresses, so connections from the API would leave this computer"
[[ $(docker inspect -f '{{json .HostConfig.Dns}}' "$api") == '["127.0.0.1"]' ]] ||
  fail "api does not have the DNS setting that stops outside lookups"
status=0
docker exec "$api" python -c "$connect" 1.1.1.1 443 || status=$?
[[ $status == 3 ]] || fail "api can open a connection to the outside (1.1.1.1:443), status $status"
status=0
docker exec "$api" python -c "$connect" example.com 443 || status=$?
[[ $status == 3 ]] || fail "api can reach example.com, status $status"
docker exec "$api" python -c '
import socket, sys
try:
    socket.getaddrinfo("pypi.org", 443)
except socket.gaierror:
    sys.exit(0)
sys.exit(1)' || fail "api can look up outside names"
echo "ok: the API reaches no peer and nothing outside"

# The API, seed and reconcile run in this container, with this database role.
docker exec -i "$api" python - <<'EOF' || fail "the database role of the API has too much power"
import sys

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.db import get_engine

wrong = []
with get_engine().connect() as connection:
    role = connection.execute(text(
        "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
        "FROM pg_roles WHERE rolname = current_user"
    )).one()
    if role[0] != "medishield_app" or any(role[1:]):
        wrong.append(f"the role is {tuple(role)}")
    connection.execute(text("SELECT count(*) FROM audit_logs"))
    for statement in [
        "CREATE TABLE made_by_the_api (x int)",
        "CREATE TEMPORARY TABLE made_by_the_api (x int)",
        "CREATE SCHEMA made_by_the_api",
        "CREATE ROLE made_by_the_api",
        "ALTER TABLE users ADD COLUMN x int",
        "DROP TABLE audit_logs",
        "UPDATE audit_logs SET action = action",
        "DELETE FROM audit_logs",
        "TRUNCATE audit_logs",
    ]:
        # A savepoint for each, and nothing is kept, even if one is allowed.
        savepoint = connection.begin_nested()
        try:
            connection.execute(text(statement))
            wrong.append(f"allowed: {statement}")
        except ProgrammingError as error:
            if error.orig.sqlstate != "42501":  # "insufficient privilege"
                wrong.append(f"{statement}: {error.orig.sqlstate}")
        savepoint.rollback()
    connection.rollback()
if wrong:
    sys.exit("\n".join(wrong))
EOF
echo "ok: its database role creates, alters and drops nothing, and only adds to and reads audit_logs"

[[ $(sql "SELECT count(*) FROM organisations WHERE msp_id IN ('RegulatorMSP','ManufacturerMSP','DistributorMSP','PharmacyMSP')") == 4 ]] ||
  fail "the four organisations are missing: run app.sh seed first"
snapshot() {
  sql "SELECT (SELECT count(*) FROM organisations), (SELECT count(*) FROM users),
    (SELECT count(*) FROM audit_logs), (SELECT md5(string_agg(password_hash, ',' ORDER BY id)) FROM users)"
}
before=$(snapshot)
said=$(bash app.sh seed) || fail "seed failed on a database that is seeded already"
[[ $said == *"Nothing was changed."* ]] || fail "a second seed did not say that nothing changed"
[[ $(snapshot) == "$before" ]] || fail "a second seed changed the database"
echo "ok: seed run again changes nothing"

# Contents and time of change of every secret file. Hashes only, never printed.
secret_files() { sha256sum secrets/* && stat -c '%n %y %a' secrets/*; }
before=$(secret_files)
bash app.sh up >"$tmp/up.log" 2>&1 || { tail -30 "$tmp/up.log" >&2; fail "a second up failed"; }
[[ $(secret_files) == "$before" ]] || fail "a second up changed a password or key file"
api=$(service api)
db=$(service db)
echo "ok: a second up leaves every password and key file unchanged"

# Without internet the images cannot be built. A stand-in for docker refuses every build, and
# can report one image as missing; the real images are not touched.
mkdir "$tmp/bin"
cat >"$tmp/bin/docker" <<'EOF'
#!/usr/bin/env bash
[[ " $* " != *" build "* ]] || { echo "the stand-in refuses to build" >&2; exit 1; }
[[ -z ${MISSING_IMAGE-} || "$*" != "image inspect $MISSING_IMAGE" ]] || exit 1
exec "$REAL_DOCKER" "$@"
EOF
chmod 700 "$tmp/bin/docker"
real_docker=$(command -v docker)
# offline_up [MISSING_IMAGE]
offline_up() {
  REAL_DOCKER="$real_docker" MISSING_IMAGE="${1-}" PATH="$tmp/bin:$PATH" bash app.sh up --no-build
}
offline_up >"$tmp/up.log" 2>&1 || { tail -30 "$tmp/up.log" >&2; fail "up --no-build failed"; }
[[ $(secret_files) == "$before" ]] || fail "up --no-build changed a password or key file"
[[ $(service api) == "$api" && $(service db) == "$db" ]] || fail "up --no-build replaced a container"
for image in medishield-api:1.0.0 medishield-gateway:1.0.0 postgres:17-alpine; do
  refused=0
  said=$(offline_up "$image" 2>&1) || refused=$?
  [[ $refused != 0 && $said == *"The image $image is missing"* ]] ||
    fail "up --no-build without $image did not say so: $said"
done
refused=0
bash app.sh up --nobuild >/dev/null 2>&1 || refused=$?
[[ $refused == 2 ]] || fail "up with an unknown option did not show the usage (status $refused)"
echo "ok: up --no-build starts without building, and names a missing image"

refused=0
said=$(bash app.sh clean </dev/null 2>&1) || refused=$?
[[ $refused != 0 && $said == *terminal* ]] || fail "clean without a terminal did not refuse: $said"
refused=0
said=$(printf 'no\n' | script -qec "bash app.sh clean" /dev/null) || refused=$?
[[ $refused != 0 && $said == *"Nothing was deleted."* ]] || fail "clean did not stop at the answer no"
[[ $(service api) == "$api" && $(service db) == "$db" ]] || fail "clean removed containers without yes"
docker volume inspect medishield-app_db-data >/dev/null 2>&1 || fail "clean removed the database without yes"
echo "ok: clean refuses without a terminal and without yes"

# Two users of this run, made by the application's code, with random passwords.
run=$(openssl rand -hex 4)
mfr_email="apitest-mfr-$run@medishield.example"
reg_email="apitest-reg-$run@medishield.example"
reg_password=$(openssl rand -hex 16)
pha_email="apitest-pha-$run@medishield.example"
mfr_password=$(openssl rand -hex 16)
pha_password=$(openssl rand -hex 16)
# Noted before they are made, so that an interruption cannot leave an active admin behind.
test_users=("$mfr_email" "$pha_email" "$reg_email")
printf '%s\n' "$mfr_password" "$pha_password" "$reg_password" | docker exec -i "$api" python -c '
import sys
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core import security
from app.core.db import get_engine
from app.models import Organisation, User
from app.seed import audit
passwords = sys.stdin.read().split()
users = [("ManufacturerMSP", sys.argv[1], True), ("PharmacyMSP", sys.argv[2], False),
         ("RegulatorMSP", sys.argv[3], False)]
with Session(get_engine()) as session:
    for (msp_id, email, is_admin), password in zip(users, passwords, strict=True):
        organisation = session.scalar(select(Organisation.id).where(Organisation.msp_id == msp_id))
        user = User(organisation_id=organisation, email=email, is_admin=is_admin,
                    password_hash=security.hash_password(password))
        session.add(user)
        session.flush()
        audit(session, "user", user.id)
    session.commit()
' "$mfr_email" "$pha_email" "$reg_email" || fail "could not make the test users"

# field NAME : that field of the last answer.
field() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$tmp/body" "$1"; }

# log_in WHO EMAIL PASSWORD : the cookie is Secure and this is plain HTTP on 127.0.0.1, so
# curl would not send it back. It is read from Set-Cookie and sent as a header from a file.
log_in() {
  local status cookie csrf
  printf '{"email":"%s","password":"%s"}' "$2" "$3" >"$tmp/login.json"
  status=$(request -D "$tmp/headers" -o "$tmp/body" -w '%{http_code}' \
    -H 'Content-Type: application/json' --data "@$tmp/login.json" "$API/auth/login")
  [[ $status == 200 ]] || fail "$1 cannot log in: $status"
  cookie=$(grep -i '^set-cookie: medishield_session=' "$tmp/headers") || fail "no session cookie"
  for flag in HttpOnly Secure SameSite=strict; do
    grep -qi "; $flag" <<<"$cookie" || fail "the session cookie is not $flag"
  done
  sed -n 's/^[^=]*=\([^;]*\);.*/\1/p' <<<"$cookie" >"$tmp/$1.token"
  csrf=$(field csrfToken)
  printf 'Cookie: medishield_session=%s\nX-CSRF-Token: %s\n' "$(<"$tmp/$1.token")" "$csrf" >"$tmp/$1.headers"
  # Added to, never replaced: a second login must not drop the first token from the search.
  printf 'token %s\ncsrf %s\n' "$(<"$tmp/$1.token")" "$csrf" >>"$tmp/session-secrets"
}

# call WHO METHOD PATH [BODY] : prints the status; the answer is left in $tmp/body.
call() {
  local args=(-o "$tmp/body" -w '%{http_code}' -X "$2" -H "@$tmp/$1.headers")
  [[ $2 != POST ]] || args+=(-H "Idempotency-Key: $(</proc/sys/kernel/random/uuid)")
  [[ -z ${4-} ]] || args+=(-H 'Content-Type: application/json' --data "$4")
  request "${args[@]}" "$API$3"
}
# expect STATUS WHAT ARGS... : "call ARGS" must give STATUS.
expect() {
  local wanted="$1" what="$2" status
  shift 2
  status=$(call "$@")
  [[ $status == "$wanted" ]] || fail "$what: $status instead of $wanted $(head -c 300 "$tmp/body")"
}

log_in mfr "$mfr_email" "$mfr_password"
log_in pha "$pha_email" "$pha_password"
log_in reg "$reg_email" "$reg_password"
expect 201 "creating a medicine" mfr POST /medicines \
  "{\"code\":\"APITEST-$run\",\"brandName\":\"$brand\",\"genericName\":\"paracetamol\",\"strength\":\"500 mg\",\"dosageForm\":\"tablet\"}"
medicine=$(field id)
batch_body() {
  echo "{\"medicineId\":\"$medicine\",\"batchNo\":\"$1-$run\",\"manufactureDate\":\"2026-01-01\",\"expiryDate\":\"2028-01-01\"}"
}
expect 201 "registering a batch" mfr POST /batches "$(batch_body A)"
batch=$(field id)
data_hash=$(field dataHash)
[[ $(field status) == COMMITTED && $(field txId) != None ]] || fail "the batch is not committed"
echo "ok: a manufacturer admin logs in, creates a medicine and registers a batch"

# A recall is requested and rejected, which leaves the batch as it was. None is approved.
expect 201 "requesting a recall" mfr POST /recalls "{\"batchId\":\"$batch\",\"reason\":\"test request\"}"
recall=$(field id)
[[ $(field status) == OPEN && $(field txId) != None ]] || fail "the recall request is not committed"
expect 200 "the batch with a recall requested" mfr GET "/batches/$batch"
[[ $(field recallStatus) == REQUESTED ]] || fail "the batch says $(field recallStatus), not REQUESTED"
expect 403 "a manufacturer rejecting a recall" mfr POST "/recalls/$recall/reject" '{"reason":"no"}'
expect 200 "rejecting the recall" reg POST "/recalls/$recall/reject" '{"reason":"test rejection"}'
[[ $(field status) == REJECTED && $(field txId) != None ]] || fail "the rejection is not committed"
expect 200 "the batch after the rejection" mfr GET "/batches/$batch"
[[ $(field recallStatus) == NONE ]] || fail "the batch says $(field recallStatus), not NONE"
echo "ok: a recall is requested and rejected on the ledger"

# No gateway has a label key yet, so the real one refuses to sign, and nothing may be left.
unit_rows() {
  sql "SELECT (SELECT count(*) FROM unit_groups), (SELECT count(*) FROM medicine_units),
    (SELECT count(*) FROM scratch_verifiers), (SELECT count(*) FROM blockchain_transactions),
    (SELECT count(*) FROM audit_logs)"
}
before=$(unit_rows)
expect 409 "registering units without a label key" mfr POST "/batches/$batch/units" '{"count":2}'
[[ $(field code) == NO_LABEL_KEY ]] || fail "it gave $(field code)"
[[ $(unit_rows) == "$before" ]] || fail "units without labels left something in the database"
echo "ok: without a label key no units are registered and nothing is recorded"

# The two checks below ask a gateway from inside the API's container, with a gateway token made
# there for the manufacturer, as the API makes one for each call. It is never shown.
gateway_token='
from app.core.security import create_gateway_token
token = create_gateway_token("app-test", "ManufacturerMSP", "MANUFACTURER")
'

# hashes : the hash on the ledger, the one stored, and the one of the row as it is now.
hashes() {
  docker exec -i "$api" python -c "$gateway_token"'
import sys, uuid
from sqlalchemy.orm import Session
from app.core.db import get_engine
from app.core.hashing import batch_hash
from app.models import Medicine, MedicineBatch
from app.services.gateway import GatewayClient
result = GatewayClient().call("ManufacturerMSP", token, "GetBatch", {"batchId": sys.argv[1]}).result
with Session(get_engine()) as session:
    batch = session.get(MedicineBatch, uuid.UUID(sys.argv[1]))
    medicine = session.get(Medicine, batch.medicine_id)
    print(result["dataHash"], batch.data_hash, batch_hash(batch, medicine, "ManufacturerMSP"))
' "$batch"
}
[[ $(hashes) == "$data_hash $data_hash $data_hash" ]] || fail "the ledger and the database disagree"
echo "ok: GetBatch on the ledger gives the same hash as the database"

edited_medicine=$medicine
sql "UPDATE medicines SET brand_name = brand_name || ' (edited)' WHERE id = '$medicine'"
read -r on_ledger stored recalculated <<<"$(hashes)"
[[ $on_ledger == "$data_hash" && $stored == "$data_hash" && $recalculated =~ ^[0-9a-f]{64}$ && $recalculated != "$on_ledger" ]] ||
  fail "an edited brand_name was not noticed"
restore_brand || fail "could not restore brand_name"
[[ $(hashes) == "$data_hash $data_hash $data_hash" ]] || fail "brand_name was not restored"
echo "ok: an edit made directly in PostgreSQL no longer matches the ledger (and was undone)"

answer=$(docker exec -i "$api" python -c "$gateway_token"'
import httpx
response = httpx.post("http://gateway-regulator:3000/operations/GetOrganisation", trust_env=False, timeout=30,
    json={"mspId": "ManufacturerMSP"}, headers={"Authorization": "Bearer " + token})
print(response.status_code, response.json().get("code"))')
[[ $answer == "403 WRONG_ORGANISATION" ]] || fail "the manufacturer's token at the regulator's gateway gave $answer"
echo "ok: the manufacturer's token gives WRONG_ORGANISATION at the regulator's gateway"

expect 403 "a pharmacy user registering a batch" pha POST /batches "$(batch_body P)"
[[ $(field code) == FORBIDDEN ]] || fail "a pharmacy user was refused with $(field code)"
echo "ok: a pharmacy user registering a batch gets 403"

# organisation MSP NAME : that field of the organisation in the list just read.
organisation() {
  python3 -c 'import json, sys
print(next(o[sys.argv[3]] for o in json.load(open(sys.argv[1])) if o["mspId"] == sys.argv[2]))' \
    "$tmp/body" "$1" "$2"
}
# status_of MSP : the status on the ledger now, as the regulator's gateway reads it.
status_of() {
  expect 200 "listing organisations" reg GET "/organisations?limit=100"
  organisation "$1" ledgerStatus
}
[[ $(status_of DistributorMSP) == APPROVED ]] || fail "the distributor is not approved to begin with"
distributor=$(organisation DistributorMSP id)
suspended=$distributor
expect 200 "suspending the distributor" reg POST "/organisations/$distributor/suspend"
[[ $(field status) == COMMITTED ]] || fail "the suspension is not committed"
[[ $(status_of DistributorMSP) == SUSPENDED ]] || fail "the ledger does not show the distributor suspended"
expect 200 "approving the distributor again" reg POST "/organisations/$distributor/approve"
[[ $(field status) == COMMITTED ]] || fail "the approval is not committed"
[[ $(status_of DistributorMSP) == APPROVED ]] || fail "the ledger does not show the distributor approved"
suspended=""
echo "ok: the regulator suspends and re-approves the distributor, and the ledger shows each"

stopped_gateway=$(gateway manufacturer)
docker stop "$stopped_gateway" >/dev/null
expect 503 "a batch with the manufacturer's gateway stopped" mfr POST /batches "$(batch_body B)"
[[ $(field code) == LEDGER_UNAVAILABLE ]] || fail "it gave $(field code)"
log_in mfr "$mfr_email" "$mfr_password"
expect 200 "reading medicines with the gateway stopped" mfr GET /medicines
docker start "$stopped_gateway" >/dev/null
for ((i = 0; ; i++)); do
  [[ $(docker inspect -f '{{.State.Health.Status}}' "$stopped_gateway") != healthy ]] || break
  ((i < 60)) || fail "gateway-manufacturer did not become healthy again"
  sleep 1
done
stopped_gateway=""
expect 201 "the refused batch number, after the gateway is back" mfr POST /batches "$(batch_body B)"
echo "ok: with a gateway stopped a batch gives 503, login and reading work, and it recovers"

# Five wrong passwords, then even a new X-Forwarded-For does not help.
wrong_password=$(openssl rand -hex 16)
printf '{"email":"nobody-%s@medishield.example","password":"%s"}' "$run" "$wrong_password" >"$tmp/login.json"
for i in 1 2 3 4 5 6; do
  status=$(request -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' \
    -H "X-Forwarded-For: 203.0.113.$i" --data "@$tmp/login.json" "$API/auth/login")
  if ((i < 6)); then wanted=401; else wanted=429; fi
  [[ $status == "$wanted" ]] || fail "wrong login $i with a forged X-Forwarded-For: $status instead of $wanted"
done
echo "ok: X-Forwarded-For does not get around the limit on failed logins"

# The row of the first batch, made to look as if its outcome had never been learned.
pending_row=$(sql "UPDATE blockchain_transactions SET status = 'PENDING',
  created_at = now() - interval '6 minutes' WHERE entity_id = '$batch' RETURNING id")
[[ -n $pending_row ]] || fail "the first batch has no transaction row"
said=$(bash app.sh reconcile) || fail "reconcile left something unsettled:
$said"
grep -qF "transaction $pending_row (medicine_batch $batch): COMMITTED" <<<"$said" ||
  fail "reconcile did not settle the pending batch: $said"
[[ $(sql "SELECT status FROM blockchain_transactions WHERE id = '$pending_row'") == COMMITTED ]] ||
  fail "the reconciled row is not COMMITTED"
pending_row=""
echo "ok: app.sh reconcile settles a pending batch found on the ledger, and leaves nothing unsettled"

# Last, so that the logs hold everything done above. Every container of both projects.
{
  sed 's/^/file /' "$tmp/file-secrets"
  printf 'password %s\n' "$mfr_password" "$pha_password" "$reg_password" "$wrong_password"
  cat "$tmp/session-secrets"
} >"$tmp/secrets"
# Four from the temporary client and four logins.
[[ $(grep -c '^token ' "$tmp/secrets") == 8 ]] || fail "not every token is in the list to search for"
for project in medishield medishield-app; do
  docker ps -aq --filter "label=com.docker.compose.project=$project"
done >"$tmp/containers"
: >"$tmp/logs"
while read -r container; do
  docker logs "$container" >>"$tmp/logs" 2>&1 || fail "could not read the logs of $container"
done <"$tmp/containers"
# That the search looks in the right place.
grep -q 'POST /api/v1/auth/login' "$tmp/logs" || fail "the logs gathered do not even hold the logins"
while read -r kind value; do
  [[ -n $value ]] || fail "an empty $kind would match everything"
  absent -qF -f <(printf '%s\n' "$value") "$tmp/logs" || fail "a secret ($kind) is in the logs"
done <"$tmp/secrets"
# And any other token, such as one that reconcile signs: two JSON parts are enough, so that one
# cut short is found too.
absent -qE 'eyJ[A-Za-z0-9_-]+\.eyJ' "$tmp/logs" || fail "a token is in the logs"
# The first passwords are not known here, so their line as app.sh seed prints it is searched.
absent -qE 'admin@[a-z]+\.medishield\.example +[A-Za-z0-9_-]{24}' "$tmp/logs" ||
  fail "a password printed by seed is in the logs"
echo "ok: the logs of $(wc -l <"$tmp/containers") containers hold no password and no token"

echo "PASS: ${#ORGS[@]} gateways, one organisation each, and the complete system behind them"
