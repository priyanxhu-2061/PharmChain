#!/usr/bin/env bash
# Checks the running application. Run it after "bash app.sh up" and "bash app.sh seed".
# Nothing is skipped: every check below either passes or stops the script with FAIL.
# It replaces the API container three times. It leaves behind four deactivated users and one medicine
# with four batches, ten units, their shipments, sales and buyers' checks, four closed cases that
# settle the alerts of these checks, one rejected and one approved recall.
# It opens port 5174 to the network for about half a minute, and closes it again. For that time the
# three phone-* files in secrets/ are others, for an address of Docker's. Yours are then put back, so a
# phone that trusts your authority still does.
# It suspends the distributor for a moment (it is approved again).
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network/orgs.sh

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

for tool in curl flock openssl python3 script; do
  command -v "$tool" >/dev/null || fail "$tool is missing"
done

# absent GREP_ARGS... : grep looked, and found nothing. "! grep" would also pass when grep
# itself fails.
absent() {
  local status=0
  grep "$@" || status=$?
  [[ $status == 1 ]]
}

# readable FILE : its pieces of at least 12 characters that a person can read, one on each line.
readable() { LC_ALL=C grep -aoE '[ -~]{12,}' "$1"; }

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
# Set while this script has removed the API container.
api_removed=""
# Set while the way in for phones may be open.
phone_open=""
# Where the user's own files for phones are kept while this script has others in their place.
phone_kept=""
# Set when that copy is still in $tmp, and is the only one.
keep_tmp=""
edited_medicine=""
# The distributor's ID while it may be suspended.
suspended=""
# Set at the very end. The exit status does not say it: after a signal it can be 0.
passed=""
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
  local i
  # After an interruption the API may still be sending the suspension. It is done, one way or the
  # other, within the 120 seconds that it waits for a gateway. Until then an approval could come
  # first, and the row removed below could be of a change that is still to happen.
  for ((i = 0; i < 130; i++)); do
    [[ $(sql "SELECT count(*) FROM blockchain_transactions
      WHERE status = 'PENDING' AND entity_id = '$suspended' AND created_at > now() - interval '130 seconds'") != 0 ]] || break
    sleep 1
  done
  call reg POST "/organisations/$suspended/approve" >/dev/null || true
  [[ $(status_of DistributorMSP) == APPROVED ]] ||
    { echo "FAIL: the distributor is not approved again: approve it as the regulator" >&2; return 1; }
  sql "DELETE FROM blockchain_transactions t USING audit_logs a, users u
    WHERE t.status = 'PENDING' AND t.entity_id = '$suspended'
      AND a.entity_id = t.entity_id AND a.created_at = t.created_at
      AND u.id = a.user_id AND u.email = '$reg_email'
    RETURNING 'removed the unsettled test transaction ' || t.id" >&2
}

# Says what is left PENDING, whichever step made it, and settles nothing. The API, or a process in
# its container, may still be sending after an interruption. Only the five minutes that reconcile
# waits make it safe to say that a write is not on the ledger.
report_pending() {
  local count
  # A write that is on its way is usually settled in a moment.
  sleep 3
  count=$(sql "SELECT count(*) FROM blockchain_transactions t
    WHERE t.status = 'PENDING' AND (EXISTS (
      SELECT 1 FROM audit_logs a JOIN users u ON u.id = a.user_id
      WHERE a.entity_id = t.entity_id AND u.email LIKE 'apitest-%-$run@medishield.example')
      OR (t.function_name = 'RedeemUnit' AND EXISTS (
      SELECT 1 FROM medicine_units m JOIN medicine_batches b ON b.id = m.batch_id
      WHERE m.unit_code = t.entity_id AND b.batch_no LIKE '%-$run')))") ||
    count="an unknown number of"
  [[ $count == 0 ]] ||
    echo "$count writes of this run are still PENDING: wait five minutes, then run: bash app.sh reconcile" >&2
}

keep_phone_files() {
  local file
  mkdir "$tmp/phone-kept"
  for file in secrets/phone-ca.pem secrets/phone-cert.pem secrets/phone-private.pem; do
    [[ ! -e $file ]] || cp -p "$file" "$tmp/phone-kept/"
  done
  phone_kept="$tmp/phone-kept"
}
# Exactly the files that were there, or none. If that fails, the copy stays, because it is the only
# one; otherwise none is left. Not to be interrupted.
restore_phone_files() {
  local name names=(phone-ca.pem phone-cert.pem phone-private.pem) status=0
  trap '' INT TERM HUP
  # All three are ready before the first is replaced.
  for name in "${names[@]}"; do
    [[ ! -e $phone_kept/$name ]] || cp -p "$phone_kept/$name" "secrets/$name.tmp" || status=1
  done
  if [[ $status == 0 ]]; then
    for name in "${names[@]}"; do
      if [[ -e $phone_kept/$name ]]; then
        mv "secrets/$name.tmp" "secrets/$name" || status=1
      else
        rm -f "secrets/$name" || status=1
      fi
    done
  fi
  for name in "${names[@]}"; do
    rm -f "secrets/$name.tmp"
  done
  if [[ $status == 0 ]]; then
    rm -rf "${phone_kept:?}"
  else
    # Out of the folder that the clean-up deletes, or that folder stays.
    if mv "$phone_kept" "$tmp-phone-files"; then
      phone_kept="$tmp-phone-files"
    else
      keep_tmp=yes
    fi
    echo "FAIL: your files for phones are not back in secrets/. They are in $phone_kept: move them there by hand" >&2
  fi
  phone_kept=""
  trap - INT TERM HUP
  return "$status"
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
  # First, before anything that takes long. A server that still runs keeps the files it has.
  [[ -z $phone_kept ]] || restore_phone_files || status=1
  docker rm -f "$client" >/dev/null 2>&1 || true
  # After the line above: the placeholder holds the address and would otherwise stay.
  if [[ -n $api_removed || -n $phone_open ]]; then
    echo "this script removed the API container or opened port 5174: starting the application again" >&2
    if bash app.sh up --no-build >"$tmp/restore.log" 2>&1; then
      echo "the application is as it was before" >&2
    else
      tail -30 "$tmp/restore.log" >&2
      echo "FAIL: the API may not run, or port 5174 may be open. Run: bash app.sh up --no-build" >&2
      status=1
    fi
  fi
  if [[ -n $stopped_gateway ]]; then
    docker start "$stopped_gateway" >/dev/null || echo "FAIL: start the gateway by hand" >&2
  fi
  [[ -z $edited_medicine ]] || restore_brand || echo "FAIL: restore medicines.brand_name by hand" >&2
  [[ -z $suspended ]] || approve_again || status=1
  # Needs no settled writes: reconcile asks the ledger as itself, never as a user.
  if ((${#test_users[@]})); then
    docker exec -i "$(service api)" python -c "$deactivate_users" "${test_users[@]}" ||
      { echo "FAIL: the test users are still active: ${test_users[*]}" >&2; status=1; }
  fi
  if [[ -z $passed ]]; then
    [[ $status != 0 ]] || status=1
    [[ -z ${run-} ]] || report_pending
  fi
  if [[ -z $keep_tmp ]]; then
    rm -rf "$tmp"
  else
    find "$tmp" -mindepth 1 -maxdepth 1 ! -name phone-kept -exec rm -rf {} +
  fi
  exit "$status"
}
trap cleanup EXIT

# The last answer of the API. Checks that run at the same time have a file each.
body="$tmp/body"
# together COMMAND... : runs these at the same time (each is split at its spaces). All have ended
# when it returns, so nothing runs on during the clean-up.
together() {
  local i job jobs=() failed=0
  for ((i = 1; i <= $#; i++)); do
    (
      body="$tmp/body-$i"
      ${!i}
    ) &
    jobs+=($!)
  done
  for job in "${jobs[@]}"; do
    wait "$job" || failed=1
  done
  [[ $failed == 0 ]] || fail "one of these went wrong (see above): $*"
}

# inspect ORG TEMPLATE
inspect() { docker inspect -f "$2" "$(gateway "$1")"; }

for file in secrets/token-private.pem secrets/token-public.pem secrets/db-password \
  secrets/db-app-password secrets/pepper secrets/label-private.pem secrets/label-public.pem \
  secrets/web-private.pem secrets/web-cert.pem; do
  [[ -f $file ]] || fail "$file is missing: run app.sh up"
  [[ $(stat -c %a "$file") == 600 ]] || fail "$file must have mode 600"
  git check-ignore -q "$file" || fail "Git does not ignore $file"
done

[[ -z $(service web-phone) ]] || fail "port 5174 is open to phones: run app.sh up without --phone first"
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

  # Exactly its organisation's three files and the token's public key, all read-only. The
  # manufacturer's has the label key too.
  dir="$PWD/network/organizations/$(org_domain "$org")"
  expected=$(printf '%s\n' \
    "$dir/msp/tlscacerts/ca.crt /run/medishield/tls-ca.crt false" \
    "$dir/users/gateway/msp/signcerts/cert.pem /run/medishield/cert.pem false" \
    "$dir/users/gateway/msp/keystore/key.pem /run/medishield/key.pem false" \
    "$PWD/secrets/token-public.pem /run/medishield/token-public.pem false")
  [[ $org != manufacturer ]] ||
    expected+=$'\n'"$PWD/secrets/label-private.pem /run/medishield/label-private.pem false"
  expected=$(sort <<<"$expected")
  # Source, place in the container, and whether it can be written.
  actual=$(inspect "$org" '{{range .Mounts}}{{println .Source .Destination .RW}}{{end}}' | sed '/^$/d' | sort)
  [[ $actual == "$expected" ]] || fail "gateway-$org has the wrong mounts:
$actual"
done

# Of every container of both projects, running or not, which ones get the two files.
for project in medishield medishield-app; do
  docker ps -aq --filter "label=com.docker.compose.project=$project"
done >"$tmp/containers"
mapfile -t containers <"$tmp/containers"
docker inspect -f '{{$name := .Name}}{{range .Mounts}}{{println $name .Source}}{{end}}' "${containers[@]}" >"$tmp/mounts"
# mounted FILE : the containers that get this file of secrets/.
mounted() { sed -n "s|^/\([^ ]*\) $PWD/secrets/$1\$|\1|p" "$tmp/mounts"; }
[[ $(mounted label-private.pem) == medishield-app-gateway-manufacturer-1 ]] ||
  fail "these containers get the label key: $(mounted label-private.pem)"
[[ $(mounted pepper) == medishield-app-api-1 ]] || fail "these containers get the pepper: $(mounted pepper)"
[[ $(mounted web-private.pem) == medishield-app-web-1 ]] ||
  fail "these containers get the web server's key: $(mounted web-private.pem)"
absent -E " ($PWD|$PWD/secrets)/?\$" "$tmp/mounts" || fail "a container gets the whole folder of secrets"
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
  grep -hv '^-----' secrets/token-private.pem secrets/label-private.pem secrets/web-private.pem
} >"$tmp/file-secrets"
absent -q '^$' "$tmp/file-secrets" || fail "an empty line among the secrets would match everything"
mapfile -t containers < <(docker ps -aq --filter label=com.docker.compose.project=medishield-app)
docker inspect "${containers[@]}" >"$tmp/inspect"
absent -qF -f "$tmp/file-secrets" "$tmp/inspect" ||
  fail "docker inspect shows a database password, the pepper or a private key"
echo "ok: docker inspect shows no database password, no pepper and no private key"

# All secrets of the installation: also the passwords of the certificate authorities and the enrolment
# secrets (network/.env), the key for phones, and the keys of peers, orderer, administrators and
# gateways. Of a key each line is searched for. Written to files that only this user can read.
# Stops if a kind is missing, because the search would pass without it.
list_secrets() {
  local org place file wanted=(token label web)
  grep -rlE -e '-----BEGIN [A-Z ]*PRIVATE KEY-----' secrets network/organizations >"$tmp/key-files" ||
    fail "found no private key"
  {
    cat "$tmp/file-secrets"
    xargs -d '\n' grep -hv '^-----' <"$tmp/key-files"
    sed -n 's/^[A-Z_]*=//p' network/.env
  } >"$tmp/all-secrets"
  absent -qE '^.{0,15}$' "$tmp/all-secrets" || fail "a line among the secrets is so short that it proves nothing"
  [[ $(sed -n 's/^[A-Z_]*=//p' network/.env | wc -l) == 19 ]] || fail "network/.env does not hold its 19 secrets"
  for file in secrets/db-password secrets/db-app-password secrets/pepper; do
    grep -qxF -f "$file" "$tmp/all-secrets" || fail "the list of secrets lacks $file"
  done
  # There only after "up --phone".
  [[ ! -e secrets/phone-private.pem ]] || wanted+=(phone)
  for file in "${wanted[@]}"; do
    grep -qxF "secrets/$file-private.pem" "$tmp/key-files" || fail "the list of secrets lacks secrets/$file-private.pem"
  done
  for org in "${ORGS[@]}" orderer; do
    if [[ $org == orderer ]]; then
      wanted=(orderer/msp/keystore/ orderer/tls/ users/Admin/msp/keystore/ ca-admin/msp/keystore/)
    else
      wanted=(peer/msp/keystore/ peer/tls/ users/Admin/msp/keystore/ users/gateway/msp/keystore/ ca-admin/msp/keystore/)
    fi
    for place in "${wanted[@]}"; do
      grep -qF "network/organizations/$(org_domain "$org")/$place" "$tmp/key-files" ||
        fail "the list of secrets lacks a key of $org in $place"
    done
  done
}
list_secrets
# holds_no_secret FILE : none is in it. A copy with one more line, the last of the secrets, shows that
# the search would find it.
holds_no_secret() {
  LC_ALL=C absent -qaF -f "$tmp/all-secrets" "$1" || return 1
  { cat "$1" && echo && tail -n 1 "$tmp/all-secrets"; } >"$tmp/planted"
  LC_ALL=C grep -qaF -f "$tmp/all-secrets" "$tmp/planted" || fail "the search for secrets proves nothing"
  rm "$tmp/planted"
}

# Every change of every commit that this copy of the project has, merges and files that Git calls
# binary included.
git log --all --patch -m --text >"$tmp/history" || fail "could not read the commits: this needs a copy made with Git"
grep -qF 'compose.yaml' "$tmp/history" || fail "the commits read do not even hold compose.yaml"
holds_no_secret "$tmp/history" || fail "a secret of this installation is in a commit"
rm "$tmp/history"
echo "ok: no commit holds a password of the database or a certificate authority, an enrolment secret, the pepper or a private key of this installation"

# Looks through every file the gateway's user can read, and the environment, for PEM private
# keys, and prints a SHA-256 of each one's contents and where it is. The same for the pepper, whose
# SHA-256 is the argument. So a renamed copy is found too, also inside a larger file. Not found: a key that is encrypted, compressed or not in PEM form (such as DER),
# one in a file this user cannot read, and anything under /proc, /sys and /dev (so memory too).
find_keys='
const fs = require("fs"), crypto = require("crypto");
// A header alone is not a key: libraries name it in their code. "\\n" is a line end inside JSON.
const pem = /-----BEGIN [A-Z ]*PRIVATE KEY-----((?:[A-Za-z0-9+\/=\s]|\\[rn]){40,})-----END [A-Z ]*PRIVATE KEY-----/g;
const sha256 = text => crypto.createHash("sha256").update(text).digest("hex");
function report(text, place) {
    for (const [found] of text.matchAll(/(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])/g)) {
        if (sha256(found) === process.argv[2]) console.log(process.argv[2], place);
    }
    for (const [, body] of text.matchAll(pem)) {
        console.log(sha256(body.replace(/\\[rn]|\s/g, "")), place);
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
keys[$(key_hash secrets/label-private.pem)]=label
keys[$(key_hash secrets/web-private.pem)]=web
pepper_hash=$(tr -d '[:space:]' <secrets/pepper | sha256sum | cut -d' ' -f1)
keys[$pepper_hash]=pepper
for org in "${ORGS[@]}"; do
  key=$(key_hash "network/organizations/$(org_domain "$org")/users/gateway/msp/keystore/key.pem")
  [[ -z ${keys[$key]-} ]] || fail "two keys are the same, so this check would prove nothing"
  keys[$key]=$org
done
# key_names : turns the lines "hash place" of a search into the names of the keys, sorted.
# Passed over: a key found in the GnuTLS library file that is none of ours. The library
# carries public self-test keys. So another, unknown key hidden in that file would be missed;
# one of our own keys would still be reported.
key_names() {
  local key place
  while read -r key place; do
    [[ -z ${keys[$key]-} && $place == /usr/lib/*/libgnutls.so* ]] && continue
    echo "${keys[$key]-unknown}"
  done | sort
}
for org in "${ORGS[@]}"; do
  seen=$(docker exec -i "$(gateway "$org")" node - "$pepper_hash" <<<"$find_keys") || fail "could not search gateway-$org"
  [[ -n $seen ]] || fail "the key search found no private key in gateway-$org, not even its own"
  # Exactly its own key, and for the manufacturer the label key.
  expected=$org
  [[ $org != manufacturer ]] || expected=$'label\nmanufacturer'
  names=$(key_names <<<"$seen")
  [[ $names == "$expected" ]] ||
    fail "gateway-$org can read these: ${names//$'\n'/, } (expected only ${expected//$'\n'/, })"
done
echo "ok: each gateway can read only its own organisation's key, the manufacturer's also the label key"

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
[[ $(docker network inspect -f '{{range .Containers}}{{println .Name}}{{end}}' medishield-web | sed '/^$/d' | sort) == \
  $'medishield-app-api-1\nmedishield-app-web-1' ]] || fail "medishield-web does not hold exactly api and web"
expected=$(printf '%s\n' \
  "$PWD/secrets/token-private.pem /run/medishield/token-private.pem false" \
  "$PWD/secrets/db-app-password /run/medishield/db-password false" \
  "$PWD/secrets/pepper /run/medishield/pepper false" | sort)
actual=$(docker inspect -f '{{range .Mounts}}{{println .Source .Destination .RW}}{{end}}' "$api" | sed '/^$/d' | sort)
[[ $actual == "$expected" ]] || fail "api has the wrong mounts:
$actual"

# curl, never through a web proxy. The certificate is that of the web server, or CA before it.
request() { curl --noproxy '*' --cacert "${CA:-secrets/web-cert.pem}" -sS --max-time 150 "$@"; }
API=http://127.0.0.1:8000/api/v1
[[ $(request -o /dev/null -w '%{http_code}' "$API/health") == 200 ]] || fail "the API does not answer on 127.0.0.1:8000"
# An address of this computer that is not 127.0.0.1.
other=$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' medishield-web)
! request -o /dev/null --max-time 5 "http://$other:8000/api/v1/health" 2>/dev/null ||
  fail "the API answers on $other too, not only on 127.0.0.1"
echo "ok: a healthy, locked-down API with three files, published on 127.0.0.1:8000 only"

# The same search as in the gateways, in Python.
find_keys_python='
import hashlib, os, re, sys
sha256 = lambda text: hashlib.sha256(text.encode("latin1", "replace")).hexdigest()
pem = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----((?:[A-Za-z0-9+/=\s]|\\[rn]){40,})-----END [A-Z ]*PRIVATE KEY-----")
def report(text, place):
    for body in pem.findall(text):
        print(sha256(re.sub(r"\\[rn]|\s", "", body)), place)
    for found in re.findall(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text):
        if sha256(found) == sys.argv[1]:
            print(sys.argv[1], place)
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
seen=$(docker exec -i "$api" python - "$pepper_hash" <<<"$find_keys_python") || fail "could not search api"
[[ -n $seen ]] || fail "the key search found no private key in api, not even the token key"
names=$(key_names <<<"$seen")
[[ $names == $'pepper\ntoken' ]] || fail "api can read these: ${names//$'\n'/, } (expected only pepper, token)"
docker exec "$api" python -c '
import importlib.util, os, sys
found = [name for name in ("pytest", "ruff", "httpx2") if importlib.util.find_spec(name)]
found += [path for path in ("/app/tests", "/app/.venv/bin/pytest", "/app/.env") if os.path.exists(path)]
sys.exit(f"in the image: {found}" if found else 0)' || fail "the image holds tests or development packages"
echo "ok: the API holds the token key and the pepper, no Fabric key and no label key, and no tests or development packages"

# Nothing from the API reaches a peer, by name or by address.
connect='
import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), 5).close()
except OSError:
    sys.exit(3)
'
# unreachable HOST PORT
unreachable() {
  local status=0
  docker exec "$api" python -c "$connect" "$1" "$2" || status=$?
  [[ $status == 3 ]] || fail "api can open a connection to $1:$2 (or the check broke: $status)"
}
targets=()
for org in "${ORGS[@]}"; do
  name="peer0.$(org_domain "$org")"
  port=$(org_peer_port "$org")
  address=$(docker inspect -f '{{(index .NetworkSettings.Networks "medishield").IPAddress}}' "$name")
  # That the address is right: the gateway reaches it.
  docker exec "$(gateway "$org")" node -e "
    require('net').connect($port, '$address').on('connect', () => process.exit(0)).on('error', () => process.exit(1))" ||
    fail "gateway-$org cannot reach $address:$port"
  targets+=("unreachable $name $port" "unreachable $address $port")
done
# Nor to the world outside: no connection by address, and no outside name is looked up.
# The two settings first, because on a computer without a network the tries below pass anyway.
[[ $(docker network inspect -f '{{index .Options "com.docker.network.bridge.enable_ip_masquerade"}}' medishield-web) == false ]] ||
  fail "medishield-web translates addresses, so connections from the API would leave this computer"
[[ $(docker inspect -f '{{json .HostConfig.Dns}}' "$api") == '["127.0.0.1"]' ]] ||
  fail "api does not have the DNS setting that stops outside lookups"
# Each waits up to 5 seconds for nothing, so all at once.
together "${targets[@]}" "unreachable 1.1.1.1 443" "unreachable example.com 443"
docker exec "$api" python -c '
import socket, sys
try:
    socket.getaddrinfo("pypi.org", 443)
except socket.gaierror:
    sys.exit(0)
sys.exit(1)' || fail "api can look up outside names"
echo "ok: the API reaches no peer and nothing outside"

# The web server: the page and the API on one address, over HTTPS.
web=$(service web)
[[ -n $web ]] || fail "web is not running: run app.sh up"
[[ $(docker inspect -f '{{.State.Health.Status}}' "$web") == healthy ]] || fail "web is not healthy"
[[ $(docker inspect -f '{{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}}' "$web") == \
  "$(id -u):$(id -g) true [ALL] [no-new-privileges:true]" ]] || fail "web is not locked down"
[[ $(docker inspect -f '{{json .HostConfig.PortBindings}}' "$web") == \
  '{"8443/tcp":[{"HostIp":"127.0.0.1","HostPort":"5173"}]}' ]] || fail "web is not published on 127.0.0.1:5173 only"
[[ $(docker inspect -f '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}' "$web") == "medishield-web " ]] ||
  fail "web is on the wrong networks"
expected=$(printf '%s\n' \
  "$PWD/secrets/web-cert.pem /run/medishield/web-cert.pem false" \
  "$PWD/secrets/web-private.pem /run/medishield/web-private.pem false" | sort)
actual=$(docker inspect -f '{{range .Mounts}}{{println .Source .Destination .RW}}{{end}}' "$web" | sed '/^$/d' | sort)
[[ $actual == "$expected" ]] || fail "web has the wrong mounts:
$actual"
# The image has no program that could search, so every file it can read comes here and is
# searched by the program used for the API.
seen=$(docker exec "$web" sh -c 'find / \( -path /proc -o -path /sys -o -path /dev \) -prune -o -type f -exec cat {} + 2>/dev/null; env' |
  python3 -c 'import hashlib, re, sys
text = sys.stdin.buffer.read().decode("latin1")
sha256 = lambda value: hashlib.sha256(value.encode("latin1")).hexdigest()
for body in re.findall(r"-----BEGIN [A-Z ]*PRIVATE KEY-----((?:[A-Za-z0-9+/=\s]){40,})-----END [A-Z ]*PRIVATE KEY-----", text):
    print(sha256(re.sub(r"\s", "", body)), "a-file")
for found in set(re.findall(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text)):
    if sha256(found) == sys.argv[1]:
        print(sys.argv[1], "a-file")' "$pepper_hash") || fail "could not search web"
[[ -n $seen ]] || fail "the key search found no private key in web, not even its own"
names=$(key_names <<<"$seen")
[[ $names == web ]] || fail "web can read these: ${names//$'\n'/, } (expected only web)"
echo "ok: a healthy, locked-down web server with its own key only, published on 127.0.0.1:5173 only"

# The certificate: what it is for, and for how long.
cert=secrets/web-cert.pem
# One line for each extension, "name|value", in any order.
extensions=$(openssl x509 -in "$cert" -noout -ext basicConstraints,keyUsage,extendedKeyUsage,subjectAltName |
  sed 's/^ *//; s/ *$//' | paste -d'|' - - | sort)
[[ $extensions == "X509v3 Basic Constraints: critical|CA:FALSE
X509v3 Extended Key Usage:|TLS Web Server Authentication
X509v3 Key Usage: critical|Digital Signature
X509v3 Subject Alternative Name:|DNS:localhost, IP Address:127.0.0.1" ]] || fail "the certificate has other extensions:
$extensions"
grep -q 'ASN1 OID: prime256v1' <<<"$(openssl x509 -in "$cert" -noout -text)" || fail "the certificate's key is not P-256"
openssl verify -CAfile "$cert" "$cert" >/dev/null || fail "the certificate is not self-signed"
[[ $(openssl x509 -in "$cert" -noout -pubkey) == "$(openssl pkey -in secrets/web-private.pem -pubout)" ]] ||
  fail "the certificate does not belong to the key"
not_before=$(openssl x509 -in "$cert" -noout -startdate | cut -d= -f2)
not_after=$(openssl x509 -in "$cert" -noout -enddate | cut -d= -f2)
(($(date -d "$not_after" +%s) - $(date -d "$not_before" +%s) == 397 * 86400)) || fail "the certificate is not valid for 397 days"
openssl x509 -in "$cert" -noout -checkend $((30 * 86400)) >/dev/null || fail "the certificate has under 30 days left"
# tls VERSION : whether the server agrees to this version. The level lets the client offer old ones.
tls() { openssl s_client -connect 127.0.0.1:5173 "-$1" -cipher 'DEFAULT:@SECLEVEL=0' </dev/null >/dev/null 2>&1; }
for version in tls1_2 tls1_3; do
  tls "$version" || fail "$version does not work"
done
! tls tls1_1 || fail "the web server takes TLS 1.1"
echo "ok: a P-256 certificate for localhost and 127.0.0.1 that is no CA, and TLS 1.2 and 1.3 only"

WEB=https://localhost:5173
year="public, max-age=31536000, immutable"
# answer STATUS CACHE URL [CURL_ARGS...] : the answer of the web server has this status, and each
# of these headers exactly once. CAMERA=(self) before it: for the page that may use the camera.
policy="default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
answer() {
  local wanted="$1" cache="$2" url="$3" camera="${CAMERA-()}" status line
  shift 3
  status=$(request -D "$tmp/headers" -o "$body" -w '%{http_code}' "$@" "$url") || fail "no answer from $url"
  [[ $status == "$wanted" ]] || fail "$url: $status instead of $wanted"
  for line in "Server: nginx" "Cache-Control: $cache" \
    "Content-Security-Policy: $policy" \
    "X-Content-Type-Options: nosniff" "Referrer-Policy: no-referrer" \
    "Permissions-Policy: camera=$camera, microphone=(), geolocation=()"; do
    [[ $(grep -ic "^${line%%:*}:" "$tmp/headers") == 1 && $(tr -d '\r' <"$tmp/headers" | grep -icxF "$line") == 1 ]] ||
      fail "$url ($status) does not have the header once: $line
$(<"$tmp/headers")"
  done
}
answer 200 no-store "$WEB/"
grep -q '<div id="root">' "$body" || fail "the page is not at /"
cp "$body" "$tmp/index"
for path in /batches /batches/1234 /index.html /no-such-page /verify/other /verifying; do
  answer 200 no-store "$WEB$path"
  cmp -s "$body" "$tmp/index" || fail "$path does not give the page"
done
answer 200 no-store https://127.0.0.1:5173/
# The buyer's page is another one, and the only one that may use the camera.
for path in /verify /verify/ '/verify?from=label'; do
  CAMERA="(self)" answer 200 no-store "$WEB$path"
  grep -q 'this browser cannot check packs' "$body" || fail "$path does not give the page of the buyer"
done
cp "$body" "$tmp/verify"
script_path=$(grep -om1 '/assets/index-[^"]*\.js' "$tmp/index")
mapfile -t files < <(cat "$tmp/index" "$tmp/verify" | grep -o '/assets/[^"]*' | sort -u)
grep -q '\.css$' <<<"$(printf '%s\n' "${files[@]}")" || fail "the pages name no style sheet"
for path in "${files[@]}"; do
  answer 200 "$year" "$WEB$path"
  case "$path" in
    *.js) grep -qi '^content-type: application/javascript' "$tmp/headers" || fail "$path has the wrong type" ;;
    *.css) grep -qi '^content-type: text/css' "$tmp/headers" || fail "$path has the wrong type" ;;
    *) fail "the pages load something unexpected: $path" ;;
  esac
done
answer 404 no-store "$WEB/assets/none.js"
# What lets the page of the buyer open without a connection. Each file once with its type.
offline_files=(/verify-sw.js:application/javascript /manifest.webmanifest:application/manifest+json
  /icon-192.png:image/png /icon-512.png:image/png)
# has_type TYPE PATH : the last answer names this type, once.
has_type() {
  [[ $(grep -ic '^content-type:' "$tmp/headers") == 1 && $(tr -d '\r' <"$tmp/headers") == *[Cc]ontent-[Tt]ype:\ "$1"* ]] ||
    fail "$2 has the wrong type: $(grep -i '^content-type:' "$tmp/headers")"
}
for file in "${offline_files[@]}"; do
  answer 200 no-store "$WEB${file%%:*}"
  has_type "${file#*:}" "${file%%:*}"
  cp "$body" "$tmp/offline-$(basename "${file%%:*}")"
done
# The service worker names the scripts and styles of its page, and no file that only the staff pages have.
for path in $(grep -o '/assets/[^"]*' "$tmp/verify" | sort -u); do
  grep -qF "\"$path\"" "$tmp/offline-verify-sw.js" || fail "the service worker does not keep $path"
done
absent -qF "$script_path" "$tmp/offline-verify-sw.js" || fail "the service worker keeps a file of the staff pages"
# compressed URL [CURL_ARGS...] : how often the answer says that it is compressed, for a client that
# takes that.
compressed() {
  request -o /dev/null -D "$tmp/headers" -H 'Accept-Encoding: gzip' "$@" || fail "no answer from $1"
  tr -d '\r' <"$tmp/headers" | grep -icxF 'content-encoding: gzip' || true
}
for path in / /verify "${files[@]}"; do
  [[ $(compressed "$WEB$path") == 1 ]] || fail "$path is not compressed"
done
# A range is ignored: nginx's own answer to one it cannot give would carry every header twice,
# and on a built file the year.
answer 200 "$year" "$WEB$script_path" -H 'Range: bytes=99999999-'
answer 200 no-store "$WEB/api/v1/health"
[[ $(<"$body") == '{"status":"ok"}' ]] || fail "the health of the API does not come through"
answer 401 no-store "$WEB/api/v1/auth/me"
answer 404 no-store "$WEB/api/v1/nothing"
# "%3F" is a question mark in the path, not the start of a query. Decoded on the way, it would be one.
answer 404 no-store "$WEB/api/v1/health%3F"
# redirect STATUS PATH LOCATION : a redirect keeps the browser on this address and on HTTPS.
redirect() {
  answer "$1" no-store "$WEB$2"
  [[ $(grep -ic '^location:' "$tmp/headers") == 1 && $(tr -d '\r' <"$tmp/headers" | grep -icxF "location: $3") == 1 ]] ||
    fail "$2 redirects elsewhere: $(grep -i '^location:' "$tmp/headers")"
}
# The web server's own, and the API's, which knows only that it was called over HTTP.
redirect 301 /api /api/
redirect 307 /api/v1/auth/me/ "$WEB/api/v1/auth/me"
head -c $((1024 * 1024)) /dev/zero | tr '\0' x >"$tmp/large"
# 1 MB goes to the API, which finds it is not a login; one byte more stops at the web server.
answer 400 no-store "$WEB/api/v1/auth/login" -H 'Content-Type: application/json' --data-binary "@$tmp/large"
[[ $(<"$body") == *'"code":"INVALID_INPUT"'* ]] || fail "1 MB did not reach the API"
printf x >>"$tmp/large"
answer 413 no-store "$WEB/api/v1/auth/login" -H 'Content-Type: application/json' --data-binary "@$tmp/large"
answer 400 no-store http://127.0.0.1:5173/
! request -o /dev/null --max-time 5 -k "https://$other:5173/" 2>/dev/null || fail "web answers on $other too"
echo "ok: the page, deep links, assets and the API over HTTPS, with every header; above 1 MB gives 413"

# The web server reaches the API, and not the database, a gateway, a peer or anything outside.
web_connects() { docker exec "$web" nc -z -w 5 "$1" "$2" </dev/null 2>/dev/null; }
web_unreachable() {
  local status=0
  web_connects "$1" "$2" || status=$?
  [[ $status == 1 ]] || fail "web can open a connection to $1:$2 (or the check broke: $status)"
}
web_connects api 8000 || fail "web cannot open a connection to api:8000, so this check would prove nothing"
# address_of CONTAINER NETWORK
address_of() { docker inspect -f "{{(index .NetworkSettings.Networks \"$2\").IPAddress}}" "$1"; }
web_targets=("web_unreachable db 5432" "web_unreachable $(address_of "$db" medishield-app) 5432"
  "web_unreachable 1.1.1.1 443")
for org in "${ORGS[@]}"; do
  web_targets+=("web_unreachable gateway-$org 3000" "web_unreachable $(address_of "$(gateway "$org")" medishield-app) 3000"
    "web_unreachable $(address_of "peer0.$(org_domain "$org")" medishield) $(org_peer_port "$org")")
done
together "${web_targets[@]}"
[[ $(docker inspect -f '{{json .HostConfig.Dns}}' "$web") == '["127.0.0.1"]' ]] ||
  fail "web does not have the DNS setting that stops outside lookups"
echo "ok: the web server reaches the API, and no database, gateway, peer or anything outside"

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
        "DELETE FROM suspicious_activities",
        "UPDATE suspicious_activities SET rule_code = rule_code",
        "DELETE FROM investigations",
        "UPDATE investigations SET opened_by = opened_by",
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
echo "ok: its database role creates, alters and drops nothing, only adds to and reads audit_logs, and removes no alert or case"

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
grep -q "The label key is already on the ledger" "$tmp/up.log" || fail "a second up did not find the label key on the ledger"
[[ $(tail -n 1 "$tmp/up.log") == *https://localhost:5173 ]] || fail "up does not end with the address of the page"
[[ $(service web) == "$web" ]] || fail "a second up replaced the web server"
api=$(service api)
db=$(service db)
echo "ok: a second up leaves every password and key file unchanged"

# Two at once could each make a label key, and the ledger takes only one.
flock -n app.sh true || fail "something still holds the lock of up after it has ended"
refused=0
said=$(flock app.sh bash app.sh up --no-build 2>&1) || refused=$?
[[ $refused != 0 && $said == *"Another \"app.sh up\" is running"* ]] || fail "a second up at the same time did not refuse: $said"
echo "ok: up refuses while another one is running, and lets go of its lock"

# Without internet the images cannot be built. A stand-in for docker refuses every build, and
# can report one image as missing, or refuse the migration; the real images are not touched.
mkdir "$tmp/bin"
cat >"$tmp/bin/docker" <<'EOF'
#!/usr/bin/env bash
[[ " $* " != *" build "* ]] || { echo "the stand-in refuses to build" >&2; exit 1; }
[[ -z ${NO_MIGRATE-} || " $* " != *" migrate "* ]] || { echo "the stand-in refuses to migrate" >&2; exit 1; }
[[ -z ${NO_LABEL_KEY-} || " $* " != *" app.label_key "* ]] || { echo "the stand-in refuses the label key" >&2; exit 1; }
[[ -z ${NO_LIST-} || " $* " != *" ps "* ]] || { echo "the stand-in lists no containers" >&2; exit 1; }
[[ -z ${MISSING_IMAGE-} || "$*" != "image inspect $MISSING_IMAGE" ]] || exit 1
exec "$REAL_DOCKER" "$@"
EOF
chmod 700 "$tmp/bin/docker"
real_docker=$(command -v docker)
# offline_up [OPTIONS...] : MISSING_IMAGE=NAME before it reports that image as missing.
offline_up() {
  REAL_DOCKER="$real_docker" MISSING_IMAGE="${MISSING_IMAGE-}" PATH="$tmp/bin:$PATH" bash app.sh up --no-build "$@"
}
# The public half of the label key is removed first: up derives it from the private one again.
hashes_before=$(sha256sum secrets/*)
rm secrets/label-public.pem
offline_up >"$tmp/up.log" 2>&1 || { tail -30 "$tmp/up.log" >&2; fail "up --no-build failed"; }
[[ $(sha256sum secrets/*) == "$hashes_before" ]] || fail "up --no-build changed a file, or made another label-public.pem"
[[ $(stat -c %a secrets/label-public.pem) == 600 ]] || fail "the new label-public.pem does not have mode 600"
[[ $(service api) == "$api" && $(service db) == "$db" ]] || fail "up --no-build replaced a container"
for image in medishield-api:1.0.0 medishield-gateway:1.0.0 medishield-web:1.0.0 postgres:17-alpine; do
  refused=0
  said=$(MISSING_IMAGE="$image" offline_up 2>&1) || refused=$?
  [[ $refused != 0 && $said == *"The image $image is missing"* ]] ||
    fail "up --no-build without $image did not say so: $said"
done
for options in --nobuild --phone "--phone 10.0.0.1 --phone 10.0.0.2"; do
  refused=0
  # shellcheck disable=SC2086
  bash app.sh up $options >/dev/null 2>&1 || refused=$?
  [[ $refused == 2 ]] || fail "up $options did not show the usage (status $refused)"
done
echo "ok: up --no-build starts without building, derives a lost public key again, and names a missing image"

# Only a private IPv4 address is taken for phones, and any other stops up before it does anything.
containers_before=$(docker ps -aq --no-trunc | sort)
for address in 8.8.8.8 172.15.0.1 172.32.0.1 192.169.0.1 127.0.0.1 169.254.1.1 0.0.0.0 192.168.1 192.168.1.1.1 \
  192.168.1.256 192.168.01.20 012.0.0.1 0x0a.0.0.1 -10.0.0.1 10.0.0.1/24 10.0.0.1:5174 fd00::1 localhost \
  my-computer.local "" " 10.0.0.1" $'10.0.0.1\n' '10.0.0.1,DNS:example.com' --no-build; do
  refused=0
  said=$(offline_up --phone "$address" 2>&1) || refused=$?
  [[ $refused == 1 && $said == *"is not a private IPv4 address"* ]] ||
    fail "up --phone \"$address\" was not refused (status $refused): $said"
done
[[ $(sha256sum secrets/*) == "$hashes_before" ]] || fail "up with a wrong address made or changed a file"
[[ $(docker ps -aq --no-trunc | sort) == "$containers_before" ]] || fail "up with a wrong address changed a container"
echo "ok: up --phone refuses public, malformed and missing addresses and names, and changes nothing"

refused=0
said=$(NO_LIST=1 offline_up 2>&1) || refused=$?
[[ $refused == 1 && $said == *"port 5174"*"could not be closed"* ]] ||
  fail "up went on although it could not see whether port 5174 is open (status $refused): $said"
echo "ok: up stops when it cannot tell whether port 5174 is open"

# A file that is lost must stop up before a new one is made. In a copy of the project, so that the
# real files stay where they are. Should up go on all the same, the stand-in ends it before any
# container is replaced.
copy="$tmp/project"
mkdir "$copy"
cp app.sh compose.yaml "$copy"
ln -s "$PWD/network" "$copy/network"
for missing in db-password pepper label-private.pem; do
  rm -rf "$copy/secrets"
  cp -rp secrets "$copy/secrets"
  rm "$copy/secrets/$missing"
  before=$(cd "$copy/secrets" && sha256sum ./*)
  refused=0
  said=$(REAL_DOCKER="$real_docker" NO_MIGRATE=1 PATH="$tmp/bin:$PATH" bash "$copy/app.sh" up --no-build 2>&1) || refused=$?
  [[ $refused != 0 && $said == *"secrets/$missing is missing"*"Restore the file"* ]] ||
    fail "up without secrets/$missing did not ask for the file: $said"
  [[ $(cd "$copy/secrets" && sha256sum ./*) == "$before" ]] || fail "up without $missing made or changed a file"
done
rm -rf "$copy"
[[ $(service api) == "$api" && $(service db) == "$db" ]] || fail "up with a lost file replaced a container"
echo "ok: up stops and names the file when the pepper, the label key or the database password is lost"

# The web server's certificate is the one pair that up replaces: when it runs out, when a file is
# lost and when the two do not belong together. Again in a copy, stopped before any container.
# self_signed DAYS : a certificate of the copy's key that is valid for this long.
self_signed() {
  openssl req -x509 -new -key "$copy/secrets/web-private.pem" -subj /CN=localhost -days "$1" -out "$copy/secrets/web-cert.pem"
}
# copy_up [OPTIONS...] : what up does to the copy's files.
copy_up() {
  REAL_DOCKER="$real_docker" NO_MIGRATE=1 PATH="$tmp/bin:$PATH" bash "$copy/app.sh" up "$@" --no-build >"$tmp/up.log" 2>&1 || true
  grep -q "the stand-in refuses to migrate" "$tmp/up.log" || { tail -30 "$tmp/up.log" >&2; fail "up in the copy stopped early"; }
}
other_secrets() { (cd "$copy/secrets" && find . -type f ! -name 'web-*' -exec sha256sum {} + | sort); }
web_pair() { (cd "$copy/secrets" && sha256sum web-private.pem web-cert.pem); }
mkdir "$copy"
cp app.sh compose.yaml "$copy"
ln -s "$PWD/network" "$copy/network"
cp -Rp secrets "$copy/secrets"
before=$(other_secrets)
for change in "self_signed 29" "rm $copy/secrets/web-private.pem" "rm $copy/secrets/web-cert.pem" \
  "openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out $copy/secrets/web-private.pem" \
  "cp /dev/null $copy/secrets/web-cert.pem"; do
  $change
  broken=$(cd "$copy/secrets" && sha256sum web-* 2>/dev/null || true)
  copy_up
  [[ $(web_pair) != "$broken" ]] || fail "up kept the certificate after: $change"
  openssl x509 -in "$copy/secrets/web-cert.pem" -noout -checkend $((396 * 86400)) >/dev/null ||
    fail "up made no new certificate after: $change"
  [[ $(openssl x509 -in "$copy/secrets/web-cert.pem" -noout -pubkey) == \
    "$(openssl pkey -in "$copy/secrets/web-private.pem" -pubout)" ]] || fail "the new pair does not match after: $change"
  [[ $(stat -c %a "$copy/secrets/web-private.pem" "$copy/secrets/web-cert.pem") == $'600\n600' ]] ||
    fail "the new pair does not have mode 600"
  [[ $(other_secrets) == "$before" ]] || fail "up changed another secret after: $change"
done
# With more than 30 days left, it stays.
self_signed 31
kept=$(web_pair)
copy_up
[[ $(web_pair) == "$kept" ]] || fail "up replaced a certificate with more than 30 days left"
rm -rf "$copy"
[[ $(service api) == "$api" && $(service db) == "$db" && $(service web) == "$web" ]] ||
  fail "up in the copy replaced a container"
echo "ok: up replaces the web certificate when it runs out, is lost or does not match, and nothing else"

# The certificate for phones, also in a copy. Its authority's key must be left nowhere: every
# temporary file would go to $tmp/scratch.
mkdir "$copy" "$tmp/scratch"
cp app.sh compose.yaml "$copy"
ln -s "$PWD/network" "$copy/network"
cp -Rp secrets "$copy/secrets"
rm -f "$copy"/secrets/phone-*
not_phone() { (cd "$copy/secrets" && find . -type f ! -name 'phone-*' -exec sha256sum {} + | sort); }
phone_files() { (cd "$copy/secrets" && sha256sum phone-ca.pem phone-cert.pem phone-private.pem 2>&1) || true; }
before=$(not_phone)
# extensions_of FILE : one line for each extension, "name|value", in any order.
extensions_of() {
  openssl x509 -in "$1" -noout -ext basicConstraints,keyUsage,extendedKeyUsage,subjectAltName |
    sed 's/^ *//; s/ *$//' | paste -d'|' - - | sort
}
# days FILE : for how many days this certificate is valid.
days() {
  local from to
  from=$(openssl x509 -in "$1" -noout -startdate | cut -d= -f2)
  to=$(openssl x509 -in "$1" -noout -enddate | cut -d= -f2)
  echo $((($(date -d "$to" +%s) - $(date -d "$from" +%s)) / 86400))
}
# good_phone_files FOLDER ADDRESS : the three belong together and are what a phone asks for.
good_phone_files() {
  local ca="$1/phone-ca.pem" cert="$1/phone-cert.pem" key="$1/phone-private.pem"
  [[ $(stat -c %a "$ca" "$cert" "$key") == $'600\n600\n600' ]] || fail "the files for phones do not have mode 600"
  openssl verify -x509_strict -purpose sslserver -verify_ip "$2" -CAfile "$ca" "$cert" >/dev/null ||
    fail "the certificate for phones is not accepted with its authority for $2"
  [[ $(openssl x509 -in "$cert" -noout -pubkey) == "$(openssl pkey -in "$key" -pubout)" ]] ||
    fail "the certificate for phones does not belong to its key"
  [[ $(extensions_of "$ca") == "X509v3 Basic Constraints: critical|CA:TRUE, pathlen:0
X509v3 Key Usage: critical|Certificate Sign" ]] || fail "the authority has other extensions: $(extensions_of "$ca")"
  [[ $(extensions_of "$cert") == "X509v3 Basic Constraints: critical|CA:FALSE
X509v3 Extended Key Usage:|TLS Web Server Authentication
X509v3 Key Usage: critical|Digital Signature
X509v3 Subject Alternative Name:|IP Address:$2" ]] || fail "the certificate for phones has other extensions: $(extensions_of "$cert")"
  [[ $(openssl x509 -in "$ca" -noout -subject) == *MediShield*demonstration* ]] ||
    fail "the name of the authority does not say what it is"
  [[ $(days "$cert") == 397 && $(days "$ca") == 398 ]] || fail "the certificates for phones have another lifetime"
}
# The order of the two options does not matter.
TMPDIR="$tmp/scratch" copy_up --phone 10.0.0.1
absent -q 'may be open' "$tmp/up.log" || fail "up says that port 5174 may be open before it was"
good_phone_files "$copy/secrets" 10.0.0.1
kept=$(phone_files)
REAL_DOCKER="$real_docker" NO_MIGRATE=1 PATH="$tmp/bin:$PATH" bash "$copy/app.sh" up --no-build --phone 10.0.0.1 >"$tmp/up.log" 2>&1 || true
grep -q "the stand-in refuses to migrate" "$tmp/up.log" || fail "up --no-build --phone stopped early"
[[ $(phone_files) == "$kept" ]] || fail "up made a new certificate for the same address"
copy_up
[[ $(phone_files) == "$kept" ]] || fail "up without --phone changed the certificate for phones"
# No private key but the ones known, and no file left over.
[[ -z $(ls -A "$tmp/scratch") ]] || fail "up left temporary files: $(ls -A "$tmp/scratch")"
[[ $(cd "$copy/secrets" && grep -l 'PRIVATE KEY' ./* | sort | tr '\n' ' ') == \
  "./label-private.pem ./phone-private.pem ./token-private.pem ./web-private.pem " ]] || fail "secrets/ holds another private key"
[[ $(openssl x509 -in "$copy/secrets/phone-ca.pem" -noout -pubkey) != "$(openssl pkey -in "$copy/secrets/phone-private.pem" -pubout)" ]] ||
  fail "the key of the authority is the one that was kept"
# signed DAYS : another pair of authority and certificate for the copy's key, valid for this long.
signed() {
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout "$tmp/ca-key" -subj /CN=test -days 400 \
    -out "$copy/secrets/phone-ca.pem" 2>/dev/null
  openssl req -x509 -new -key "$copy/secrets/phone-private.pem" -CA "$copy/secrets/phone-ca.pem" -CAkey "$tmp/ca-key" \
    -subj /CN=test -days "$1" -addext subjectAltName=IP:10.0.0.1 -addext basicConstraints=critical,CA:FALSE \
    -out "$copy/secrets/phone-cert.pem"
}
for change in "signed 29" "rm $copy/secrets/phone-ca.pem" "rm $copy/secrets/phone-cert.pem" "rm $copy/secrets/phone-private.pem" \
  "openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out $copy/secrets/phone-private.pem" \
  "cp $copy/secrets/web-cert.pem $copy/secrets/phone-ca.pem" "cp /dev/null $copy/secrets/phone-cert.pem"; do
  $change
  broken=$(phone_files)
  copy_up --phone 10.0.0.1
  [[ $(phone_files) != "$broken" ]] || fail "up kept the certificate for phones after: $change"
  good_phone_files "$copy/secrets" 10.0.0.1
done
signed 31
kept=$(phone_files)
copy_up --phone 10.0.0.1
[[ $(phone_files) == "$kept" ]] || fail "up replaced a certificate for phones with more than 30 days left"
# 10.0.0.1 is the beginning of this one.
copy_up --phone 10.0.0.10
[[ $(phone_files) != "$kept" ]] || fail "up kept the certificate for phones when the address changed"
good_phone_files "$copy/secrets" 10.0.0.10
for address in 172.16.0.1 172.31.255.254 192.168.1.20; do
  copy_up --phone "$address"
  good_phone_files "$copy/secrets" "$address"
done
[[ $(not_phone) == "$before" ]] || fail "up --phone changed another file in secrets/"
rm -rf "$copy"
[[ $(service api) == "$api" && $(service web) == "$web" && -z $(service web-phone) ]] || fail "up --phone in the copy replaced a container"
echo "ok: up --phone makes a certificate for the address, again when it must, and keeps no key of the authority"

# down and clean must also take the container for phones. Read from the command: a stand-in for
# docker writes it down and removes nothing.
mkdir "$tmp/recorder"
cat >"$tmp/recorder/docker" <<'EOF'
#!/usr/bin/env bash
echo "$*" >>"$RECORD"
EOF
chmod 700 "$tmp/recorder/docker"
RECORD="$tmp/down" PATH="$tmp/recorder:$PATH" bash app.sh down
grep -q -- '--profile phone.* down' "$tmp/down" || fail "down leaves the container for phones: $(<"$tmp/down")"
printf 'yes\n' | RECORD="$tmp/clean" PATH="$tmp/recorder:$PATH" script -qec "bash app.sh clean" /dev/null >/dev/null
grep -q -- '--profile phone.* down --volumes' "$tmp/clean" || fail "clean leaves the container for phones: $(<"$tmp/clean")"
echo "ok: down and clean also remove the container for phones"

refused=0
said=$(bash app.sh clean </dev/null 2>&1) || refused=$?
[[ $refused != 0 && $said == *terminal* ]] || fail "clean without a terminal did not refuse: $said"
refused=0
said=$(printf 'no\n' | script -qec "bash app.sh clean" /dev/null) || refused=$?
[[ $refused != 0 && $said == *"Nothing was deleted."* ]] || fail "clean did not stop at the answer no"
[[ $(service api) == "$api" && $(service db) == "$db" ]] || fail "clean removed containers without yes"
docker volume inspect medishield-app_db-data >/dev/null 2>&1 || fail "clean removed the database without yes"
echo "ok: clean refuses without a terminal and without yes"

# A new API container can have another address. A container takes the old one here, to be sure of it.
answer 200 no-store "$WEB/api/v1/health"
old_address=$(address_of "$api" medishield-web)
api_removed=yes
docker rm -f "$api" >/dev/null
# With no API, the error page is the web server's own, and has the headers too. After 6 s the old
# address is forgotten, so this is 502 (no such name) and not 504 (nothing answers there).
sleep 6
answer 502 no-store "$WEB/api/v1/health"
docker run -d --name "$client" --network medishield-web --ip "$old_address" --user "$(id -u):$(id -g)" --read-only --cap-drop ALL \
  "$(inspect manufacturer '{{.Config.Image}}')" node -e 'setTimeout(() => {}, 600000)' >/dev/null
bash app.sh up --no-build >"$tmp/up.log" 2>&1 || { tail -30 "$tmp/up.log" >&2; fail "up did not replace the API"; }
api_removed=""
docker rm -f "$client" >/dev/null
api=$(service api)
[[ $(address_of "$api" medishield-web) != "$old_address" ]] ||
  fail "the new API has the old address, so this check proves nothing"
[[ $(service web) == "$web" ]] || fail "replacing the API replaced the web server too"
answer 200 no-store "$WEB/api/v1/health"
echo "ok: after the API container is replaced, the web server finds the new one"

# Four users of this run, in the organisations that seed made, made by the application's code, with random passwords.
run=$(openssl rand -hex 4)
mfr_email="apitest-mfr-$run@medishield.example"
reg_email="apitest-reg-$run@medishield.example"
reg_password=$(openssl rand -hex 16)
pha_email="apitest-pha-$run@medishield.example"
mfr_password=$(openssl rand -hex 16)
pha_password=$(openssl rand -hex 16)
dst_email="apitest-dst-$run@medishield.example"
dst_password=$(openssl rand -hex 16)
# Noted before they are made, so that an interruption cannot leave an active admin behind.
test_users=("$mfr_email" "$pha_email" "$reg_email" "$dst_email")
printf '%s\n' "$mfr_password" "$pha_password" "$reg_password" "$dst_password" | docker exec -i "$api" python -c '
import sys
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core import security
from app.core.db import get_engine
from app.models import Organisation, User
from app.seed import audit
passwords = sys.stdin.read().split()
users = [("ManufacturerMSP", sys.argv[1], True), ("PharmacyMSP", sys.argv[2], False),
         ("RegulatorMSP", sys.argv[3], False), ("DistributorMSP", sys.argv[4], False)]
with Session(get_engine()) as session:
    for (msp_id, email, is_admin), password in zip(users, passwords, strict=True):
        organisation = session.scalar(select(Organisation.id).where(Organisation.msp_id == msp_id))
        user = User(organisation_id=organisation, email=email, is_admin=is_admin,
                    password_hash=security.hash_password(password))
        session.add(user)
        session.flush()
        audit(session, "user", user.id)
    session.commit()
' "${test_users[@]}" || fail "could not make the test users"

# field NAME : that field of the last answer. "unitCodes.0" is the first of a list.
field() {
  python3 -c 'import json, sys
value = json.load(open(sys.argv[1]))
for name in sys.argv[2].split("."):
    value = value[int(name)] if isinstance(value, list) else value[name]
print(value)' "$body" "$1"
}
# problem : the code and message of the last answer, and nothing else of it: it may hold labels.
problem() {
  python3 -c 'import json, sys
answer = json.load(open(sys.argv[1]))
print(*(answer.get(name) for name in ("code", "message")) if isinstance(answer, dict) else "a list")' \
    "$body" 2>/dev/null || echo "no JSON"
}

# log_in WHO EMAIL PASSWORD : the cookie is Secure and this is plain HTTP on 127.0.0.1, so
# curl would not send it back. It is read from Set-Cookie and sent as a header from a file.
log_in() {
  local status cookie csrf
  printf '{"email":"%s","password":"%s"}' "$2" "$3" >"$tmp/login.json"
  status=$(request -D "$tmp/headers" -o "$body" -w '%{http_code}' \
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

# call WHO METHOD PATH [BODY] : prints the status; the answer is left in $body.
call() {
  local args=(-o "$body" -w '%{http_code}' -X "$2" -H "@$tmp/$1.headers")
  [[ $2 != POST ]] || args+=(-H "Idempotency-Key: $(</proc/sys/kernel/random/uuid)")
  [[ -z ${4-} ]] || args+=(-H 'Content-Type: application/json' --data "$4")
  request "${args[@]}" "$API$3"
}
# expect STATUS WHAT ARGS... : "call ARGS" must give STATUS.
expect() {
  local wanted="$1" what="$2" status
  shift 2
  status=$(call "$@")
  [[ $status == "$wanted" ]] || fail "$what: $status instead of $wanted ($(problem))"
}
# refuse CODE WHAT ARGS... : "call ARGS" must give 409 with this code.
refuse() {
  local wanted="$1" what="$2" code
  shift
  expect 409 "$@"
  code=$(field code)
  [[ $code == "$wanted" ]] || fail "$what gave $code instead of $wanted"
}

log_in mfr "$mfr_email" "$mfr_password"
log_in pha "$pha_email" "$pha_password"
log_in reg "$reg_email" "$reg_password"
log_in dst "$dst_email" "$dst_password"
# The same through the web server: log_in checks the three flags of the cookie.
API="$WEB/api/v1" log_in web "$mfr_email" "$mfr_password"
API="$WEB/api/v1" expect 200 "reading medicines through the web server" web GET /medicines
[[ $(compressed "$WEB/api/v1/medicines" -H "@$tmp/web.headers") == 0 ]] || fail "an answer of the API is compressed"
API="$WEB/api/v1" expect 400 "a query that must arrive" web GET "/medicines?limit=0"
API="$WEB/api/v1" expect 204 "logging out through the web server" web POST /auth/logout
# Its log holds the method, the path and the status, and no query.
docker logs "$web" >"$tmp/web-log" 2>&1
grep -qF 'GET /api/v1/medicines 400' "$tmp/web-log" || fail "the web server's log does not hold the request"
absent -qF 'limit=0' "$tmp/web-log" || fail "the web server logs queries"
echo "ok: login through port 5173 sets the Secure, HttpOnly, SameSite=Strict cookie, and requests arrive whole"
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

# The key that the ledger holds for the manufacturer, read with the Fabric tools and not through
# our own services.
ledger_key() {
  (use_org regulator && query '{"function":"OrganisationContract:GetOrganisation","Args":["ManufacturerMSP"]}') |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["labelPublicKey"].strip())'
}
label_key=$(ledger_key) || fail "could not read the manufacturer's record on the ledger"
[[ $label_key == "$(<secrets/label-public.pem)" ]] || fail "the ledger does not hold the key of secrets/label-public.pem"
# The command that up runs, with another key in place of the gateway's.
refused=0
said=$(openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 | openssl pkey -pubout |
  docker exec -i "$api" python -c '
import sys
from app import label_key
from app.services.gateway import GatewayClient
other = sys.stdin.read()
GatewayClient.label_key = lambda *_: other
sys.exit(label_key.main())') || refused=$?
[[ $refused == 3 && $said == *"secrets/label-private.pem"* ]] || fail "another label key gave status $refused: $said"
[[ $(ledger_key) == "$label_key" ]] || fail "the label key on the ledger was replaced"
echo "ok: the ledger holds the label key of this installation, and another one is refused"

# make_units BATCH COUNT FILE : registers units, keeps the answer in this file, and adds the
# scratch codes, as printed and as typed, to what the logs are searched for at the end.
make_units() {
  expect 201 "registering $2 units" mfr POST "/batches/$1/units" "{\"count\":$2}"
  cp "$body" "$3"
  python3 -c 'import json, sys
for label in json.load(open(sys.argv[1]))["labels"]:
    print("code", label["scratchCode"])
    print("code", label["scratchCode"].replace("-", ""))' "$3" >>"$tmp/session-secrets"
}
units_of_a() { make_units "$batch" 5 "$tmp/units-a"; }
# A batch of its own for the recall, which can never be undone.
units_of_r() {
  expect 201 "registering the batch to recall" mfr POST /batches "$(batch_body R)"
  field id >"$tmp/batch-r"
  make_units "$(<"$tmp/batch-r")" 3 "$tmp/units-r"
}
together units_of_a units_of_r
batch_r=$(<"$tmp/batch-r")
unit_codes() { python3 -c 'import json, sys; print(*json.load(open(sys.argv[1]))["unitCodes"], sep="\n")' "$1"; }
mapfile -t a < <(unit_codes "$tmp/units-a")
mapfile -t r < <(unit_codes "$tmp/units-r")
[[ ${#a[@]} == 5 && ${#r[@]} == 3 ]] || fail "the wrong number of units was made"

# Only the texts of the QR codes go in, not the scratch codes. The gateway of the regulator lends
# its Node.js; it has no part in signing. "ieee-p1363" is the r||s form that browsers verify.
python3 -c 'import json, sys
answer = json.load(open(sys.argv[1]))
print(json.dumps({"key": sys.argv[2], "batchNo": sys.argv[3], "code": sys.argv[4],
                  "labels": [[label["unitCode"], label["qrText"]] for label in answer["labels"]]}))' \
  "$tmp/units-a" "$label_key" "A-$run" "APITEST-$run" >"$tmp/qr.json"
docker exec -i "$(gateway regulator)" node -e '
const { verify } = require("crypto");
const { key, batchNo, code, labels } = JSON.parse(require("fs").readFileSync(0, "utf8"));
const check = (good, what) => { if (!good) { console.error(what); process.exit(1); } };
check(labels.length === 5, "not five labels");
for (const [unit, text] of labels) {
    const [address, signed] = text.split("#");
    check(address.startsWith("https://"), "the address is not https");
    const [payload, signature] = signed.split(".").map(part => Buffer.from(part, "base64url"));
    const valid = (data, mark) => verify("sha256", data, { key, dsaEncoding: "ieee-p1363" }, mark);
    const wanted = { b: batchNo, e: "2028-01-01", m: code, o: "ManufacturerMSP", u: unit, v: 1 };
    check(payload.toString() === JSON.stringify(wanted), "the payload is not that of the unit");
    check(signature.length === 64 && valid(payload, signature), "a genuine label does not verify");
    check(!valid(Buffer.from(JSON.stringify({ ...wanted, e: "2029-01-01" })), signature), "a changed expiry verifies");
    signature[40] ^= 1;
    check(!valid(payload, signature), "a changed signature verifies");
}' <"$tmp/qr.json" || fail "the QR texts are wrong"
echo "ok: units get labels that verify with the key read from the ledger, and changed ones do not"

# shipment_to MSP UNIT... : the body of a request to ship.
shipment_to() {
  local to="$1" list
  shift
  list=$(printf ',"%s"' "$@")
  echo "{\"toMsp\":\"$to\",\"unitCodes\":[${list#,}]}"
}
# Three packs of batch A and one of R go from the manufacturer to the pharmacy, and one is sold.
# Each step notes what the ledger's history must show: transaction, owner, status, shipment.
packs_travel() {
  local id
  expect 201 "shipping to the distributor" mfr POST /shipments "$(shipment_to DistributorMSP "${a[@]:0:3}" "${r[0]}")"
  id=$(field id)
  echo "$(field txId) ManufacturerMSP IN_TRANSIT $id"
  expect 200 "accepting as the distributor" dst POST "/shipments/$id/accept"
  echo "$(field txId) DistributorMSP AT_DISTRIBUTOR None"
  expect 201 "shipping to the pharmacy" dst POST /shipments "$(shipment_to PharmacyMSP "${a[@]:0:3}" "${r[0]}")"
  id=$(field id)
  echo "$(field txId) DistributorMSP IN_TRANSIT $id"
  expect 200 "accepting as the pharmacy" pha POST "/shipments/$id/accept"
  echo "$(field txId) PharmacyMSP AT_PHARMACY None"
  expect 201 "selling a pack" pha POST /sales "{\"unitCode\":\"${a[0]}\"}"
  echo "$(field txId) PharmacyMSP SOLD None"
} >"$tmp/path"
packs_return() {
  expect 201 "shipping two packs" mfr POST /shipments "$(shipment_to DistributorMSP "${a[@]:3:2}")"
  expect 200 "rejecting them" dst POST "/shipments/$(field id)/reject" '{"reason":"test: wrong packs"}'
  [[ $(field status) == REJECTED ]] || fail "the rejected shipment is $(field status)"
}
# This one stays on its way until the recall is in force.
pack_on_its_way() {
  expect 201 "shipping a pack of the batch to recall" mfr POST /shipments "$(shipment_to DistributorMSP "${r[1]}")"
  field id >"$tmp/open-shipment"
}
together packs_travel packs_return pack_on_its_way
open_shipment=$(<"$tmp/open-shipment")

# check_stock BATCH LINE... : exactly these units: code, owner, status, pending, recalled.
check_stock() {
  local seen expected
  expect 200 "listing the units of a batch" reg GET "/units?batch_id=$1&limit=100"
  shift
  seen=$(python3 -c 'import json, sys
for unit in json.load(open(sys.argv[1])):
    print(*(unit[name] for name in ("unitCode", "ownerMsp", "status", "pending", "recalled")))' "$body" | sort)
  expected=$(printf '%s\n' "$@" | sort)
  [[ $seen == "$expected" ]] || fail "the stock list shows
$seen
instead of
$expected"
}
check_stock "$batch" \
  "${a[0]} PharmacyMSP SOLD False False" \
  "${a[1]} PharmacyMSP AT_PHARMACY False False" \
  "${a[2]} PharmacyMSP AT_PHARMACY False False" \
  "${a[3]} ManufacturerMSP REGISTERED False False" \
  "${a[4]} ManufacturerMSP REGISTERED False False"
expect 200 "the history of the sold pack" pha GET "/units/${a[0]}/history"
seen=$(python3 -c 'import json, sys
answer = json.load(open(sys.argv[1]))
print("recordMatches", answer["recordMatches"])
for entry in answer["entries"]:
    print(*(entry[name] for name in ("txId", "ownerMsp", "status", "shipmentId")))' "$body")
registered=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["txId"])' "$tmp/units-a")
expected="recordMatches True
$registered ManufacturerMSP REGISTERED None
$(<"$tmp/path")"
[[ $seen == "$expected" ]] || fail "the history of the sold pack is
$seen
instead of
$expected"
echo "ok: a pack goes from the manufacturer over the distributor to the pharmacy and is sold, and the ledger's history shows each step"
refuse ALREADY_SOLD "selling it again" pha POST /sales "{\"unitCode\":\"${a[0]}\"}"
echo "ok: a second sale gives ALREADY_SOLD, and rejected packs are the manufacturer's again"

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
expect 200 "the history of a pack after the edit" pha GET "/units/${a[0]}/history"
[[ $(field recordMatches) == False ]] || fail "after the edit, recordMatches is $(field recordMatches)"
restore_brand || fail "could not restore brand_name"
[[ $(hashes) == "$data_hash $data_hash $data_hash" ]] || fail "brand_name was not restored"
expect 200 "the history of a pack after the edit was undone" pha GET "/units/${a[0]}/history"
[[ $(field recordMatches) == True ]] || fail "with the edit undone, recordMatches is $(field recordMatches)"
echo "ok: an edit made directly in PostgreSQL gives recordMatches false (and was undone)"

answer=$(docker exec -i "$api" python -c "$gateway_token"'
import httpx
response = httpx.post("http://gateway-regulator:3000/operations/GetOrganisation", trust_env=False, timeout=30,
    json={"mspId": "ManufacturerMSP"}, headers={"Authorization": "Bearer " + token})
print(response.status_code, response.json().get("code"))')
[[ $answer == "403 WRONG_ORGANISATION" ]] || fail "the manufacturer's token at the regulator's gateway gave $answer"
echo "ok: the manufacturer's token gives WRONG_ORGANISATION at the regulator's gateway"

# Writes whose answer is lost, made by the application's own code with a gateway client that throws
# each answer away. So the rows and locks are those of a real lost answer. Each kind once after
# it was sent, and once instead of sending it. Prints: kind, transaction row, entity, and what
# reconcile must find.
docker exec -i "$api" python - "$mfr_email" "$pha_email" "$medicine" "$run" "$batch" "$batch_r" "${a[@]:1:4}" \
  >"$tmp/lost" <<'EOF' || fail "could not make the unsettled writes"
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.models import User
from app.schemas.catalogue import BatchCreate
from app.schemas.recalls import RecallCreate
from app.schemas.sales import SaleCreate
from app.schemas.shipments import ShipmentCreate
from app.services import catalogue, ledger, recalls, sales, shipments, units
from app.services.gateway import CommitUnknown, GatewayClient
from app.services.users import find_account, signed_in

maker_email, seller_email, medicine, run, batch, batch_r, *packs = sys.argv[1:]
sold, unsold, shipped, unshipped = packs
with Session(get_engine()) as session:
    maker, seller = [
        signed_in(find_account(session, User.email == email), "")
        for email in (maker_email, seller_email)
    ]


class LostAnswers(GatewayClient):
    def __init__(self, sent):
        super().__init__()
        self.sent = sent

    def call(self, *request):
        if self.sent:
            super().call(*request)
        raise CommitUnknown


def new_batch(session, gateway, key, number):
    dates = {"manufactureDate": "2026-01-01", "expiryDate": "2028-01-01"}
    new = BatchCreate.model_validate({"medicineId": medicine, "batchNo": f"{number}-{run}", **dates})
    catalogue.create_batch(session, gateway, maker, key, new)


def new_units(session, gateway, key, batch):
    units.register_units(session, gateway, maker, key, uuid.UUID(batch), 1)


def new_shipment(session, gateway, key, pack):
    new = ShipmentCreate.model_validate({"toMsp": "DistributorMSP", "unitCodes": [pack]})
    shipments.create_shipment(session, gateway, maker, key, new)


def new_sale(session, gateway, key, pack):
    sales.record_sale(session, gateway, seller, key, SaleCreate.model_validate({"unitCode": pack}))


def new_recall(session, gateway, key, batch):
    new = RecallCreate.model_validate({"batchId": batch, "reason": "test: an approved recall"})
    recalls.request_recall(session, gateway, maker, key, new)


def write(kind, make, actor, about, sent):
    key = uuid.uuid4()
    with Session(get_engine()) as session:
        make(session, LostAnswers(sent), key, about)
        row = ledger.by_key(session, ledger.stored_key(actor, key))
        assert row.status == "PENDING", f"{kind} is {row.status}"
        return f"{kind}-{sent} {row.id} {row.entity_id} {'COMMITTED' if sent else 'FAILED'}"


writes = [
    ("batch", new_batch, maker, "C", True), ("batch", new_batch, maker, "D", False),
    ("units", new_units, maker, batch, True), ("units", new_units, maker, batch, False),
    ("shipment", new_shipment, maker, shipped, True), ("shipment", new_shipment, maker, unshipped, False),
    ("sale", new_sale, seller, sold, True), ("sale", new_sale, seller, unsold, False),
    ("recall", new_recall, maker, batch_r, True), ("recall", new_recall, maker, batch, False),
]
with ThreadPoolExecutor(len(writes)) as pool:
    for line in pool.map(lambda each: write(*each), writes):
        print(line)
EOF
# Each line is printed once its write has returned. docker can report success after an interruption
# while the writes go on inside, and then nothing may be made old enough for reconcile.
[[ $(wc -l <"$tmp/lost") == 10 ]] || fail "not every unsettled write has returned"
# lost_entity KIND : the ID of what that write is about.
lost_entity() { sed -n "s/^$1 [^ ]* \([^ ]*\) .*/\1/p" "$tmp/lost"; }
unit_g=$(sql "SELECT unit_code FROM medicine_units WHERE group_id = '$(lost_entity units-True)'")
unit_h=$(sql "SELECT unit_code FROM medicine_units WHERE group_id = '$(lost_entity units-False)'")
# On the ledger or not, nothing is shown as done, and nothing can be done with these packs yet.
check_stock "$batch" \
  "${a[0]} PharmacyMSP SOLD False False" \
  "${a[1]} PharmacyMSP AT_PHARMACY True False" \
  "${a[2]} PharmacyMSP AT_PHARMACY True False" \
  "${a[3]} ManufacturerMSP REGISTERED True False" \
  "${a[4]} ManufacturerMSP REGISTERED True False" \
  "$unit_g ManufacturerMSP REGISTERED True False" \
  "$unit_h ManufacturerMSP REGISTERED True False"
refuse CHANGE_PENDING "selling a pack whose sale is not settled" pha POST /sales "{\"unitCode\":\"${a[1]}\"}"

# Made old enough for reconcile. Safe here only: every one of these writes has returned. The audit
# entry of each, saved in the same database transaction, names a user of this run.
aged=$(sql "UPDATE blockchain_transactions t SET created_at = now() - interval '6 minutes'
  FROM audit_logs a, users u
  WHERE t.status = 'PENDING' AND a.entity_id = t.entity_id AND a.created_at = t.created_at
    AND u.id = a.user_id AND u.email LIKE 'apitest-%-$run@medishield.example'
  RETURNING t.id")
[[ $(wc -l <<<"$aged") == 10 ]] || fail "not ten writes were waiting for reconcile"
said=$(bash app.sh reconcile) || fail "reconcile left something unsettled:
$said"
while read -r kind row entity outcome; do
  grep -qE "^transaction $row \([a-z_]+ $entity\): $outcome\$" <<<"$said" ||
    fail "reconcile did not find $kind to be $outcome: $said"
done <"$tmp/lost"
# What was sent has its effect now, and what was not sent is gone.
check_stock "$batch" \
  "${a[0]} PharmacyMSP SOLD False False" \
  "${a[1]} PharmacyMSP SOLD False False" \
  "${a[2]} PharmacyMSP AT_PHARMACY False False" \
  "${a[3]} ManufacturerMSP IN_TRANSIT False False" \
  "${a[4]} ManufacturerMSP REGISTERED False False" \
  "$unit_g ManufacturerMSP REGISTERED False False"
expect 200 "the sales" pha GET "/sales?limit=2"
[[ $(field 0.unitCode) == "${a[1]}" && $(field 1.unitCode) == "${a[0]}" ]] || fail "the sales are not the two that were made"
expect 200 "the shipment that was settled" dst GET "/shipments/$(lost_entity shipment-True)"
expect 404 "the shipment that was never sent" mfr GET "/shipments/$(lost_entity shipment-False)"
expect 200 "the batch that was settled" mfr GET "/batches/$(lost_entity batch-True)"
[[ $(field status) == COMMITTED ]] || fail "the settled batch is $(field status)"
expect 404 "the batch that was never sent" mfr GET "/batches/$(lost_entity batch-False)"
expect 404 "the recall that was never sent" reg GET "/recalls/$(lost_entity recall-False)"
echo "ok: app.sh reconcile settles lost batches, units, shipments, sales and recall requests, sent or not, and leaves nothing unsettled"

# The recall whose request was just settled is approved.
recall=$(lost_entity recall-True)
expect 200 "the batch with the settled request" mfr GET "/batches/$batch_r"
[[ $(field recallStatus) == REQUESTED ]] || fail "the batch says $(field recallStatus), not REQUESTED"
expect 404 "a distributor reading a recall that is only requested" dst GET "/recalls/$recall"
expect 200 "approving the recall" reg POST "/recalls/$recall/approve"
[[ $(field status) == APPROVED ]] || fail "the recall is $(field status)"
expect 200 "a distributor reading the approved recall" dst GET "/recalls/$recall"
refuse RECALLED "accepting a recalled pack" dst POST "/shipments/$open_shipment/accept"
refuse RECALLED "shipping a recalled pack" mfr POST /shipments "$(shipment_to DistributorMSP "${r[2]}")"
refuse RECALLED "selling a recalled pack" pha POST /sales "{\"unitCode\":\"${r[0]}\"}"
refuse RECALLED "registering units of a recalled batch" mfr POST "/batches/$batch_r/units" '{"count":1}'
reject_recalled() {
  expect 200 "rejecting a recalled pack" dst POST "/shipments/$open_shipment/reject" '{"reason":"test: recalled"}'
}
# Also leaves no shipment of this run open.
cancel_open() {
  expect 200 "cancelling a shipment" mfr POST "/shipments/$(lost_entity shipment-True)/cancel" '{"reason":"test: not needed"}'
  [[ $(field status) == CANCELLED ]] || fail "the cancelled shipment is $(field status)"
}
together reject_recalled cancel_open
check_stock "$batch_r" \
  "${r[0]} PharmacyMSP AT_PHARMACY False True" \
  "${r[1]} ManufacturerMSP REGISTERED False True" \
  "${r[2]} ManufacturerMSP REGISTERED False True"
expect 200 "the units after the cancellation" mfr GET "/units?batch_id=$batch&status=IN_TRANSIT"
[[ $(<"$body") == "[]" ]] || fail "a pack of the cancelled shipment is still on its way"
echo "ok: a recalled pack is not accepted, shipped or sold, but can be rejected; a shipment is cancelled"

# Buyers check packs through the web server, without signing in. The codes and the secrets of two
# devices stay in files, and the logs and the database are searched for them at the end.
for device in one two; do
  openssl rand 32 | base64 | tr '+/' '-_' | tr -d '=\n' >"$tmp/device-$device"
  printf 'device %s\n' "$(<"$tmp/device-$device")" >>"$tmp/session-secrets"
done
# buyer PATH FILE UNIT DEVICE [wrong] : checks this pack, whose label is in FILE. Prints the status
# and the result. "wrong" changes the last character of the code.
buyer() {
  local status result
  python3 -c 'import json, sys
path, labels, unit, device, mode = sys.argv[1:6]
label = next(each for each in json.load(open(labels))["labels"] if each["unitCode"] == unit)
asked = {"label": label["qrText"].split("#")[1], "device": open(device).read()}
if path == "redeem":
    code = label["scratchCode"]
    if mode == "wrong":
        code = code[:-1] + ("3" if code[-1] == "2" else "2")
        with open(sys.argv[6], "a") as secrets:
            print("wrong-code", code, file=secrets)
    asked["code"] = code
print(json.dumps(asked))' "$1" "$2" "$3" "$tmp/device-$4" "${5-right}" "$tmp/session-secrets" >"$body.asked"
  status=$(request -o "$body" -w '%{http_code}' -H 'Content-Type: application/json' \
    -H "Idempotency-Key: $(</proc/sys/kernel/random/uuid)" --data "@$body.asked" "$WEB/api/v1/verify/$1") ||
    fail "no answer to a buyer's check"
  result=$(field result 2>/dev/null) || fail "a buyer's check gave $status ($(problem))"
  echo "$status $result"
}
# told WANTED WHAT ARGS... : "buyer ARGS" must print WANTED.
told() {
  local wanted="$1" what="$2" seen
  shift 2
  seen=$(buyer "$@")
  [[ $seen == "$wanted" ]] || fail "$what gave $seen instead of $wanted"
}
# uses UNIT : how many writes used the code of this pack, and what became of them.
uses() {
  sql "SELECT count(*), min(status), max(status) FROM blockchain_transactions
    WHERE function_name = 'RedeemUnit' AND entity_id = '$1'"
}
# used_once UNIT : the ledger's history of this pack ends with its one use, and we sent one write.
used_once() {
  [[ $(uses "$1") == "1|COMMITTED|COMMITTED" ]] || fail "the writes for one pack are: $(uses "$1")"
  expect 200 "the history of a used pack" reg GET "/units/$1/history"
  python3 -c 'import json, sys
answer = json.load(open(sys.argv[1]))
states = [entry["status"] for entry in answer["entries"]]
sys.exit(not (answer["recordMatches"] and states[-1] == "REDEEMED" and states.count("REDEEMED") == 1))' "$body" ||
    fail "the ledger does not show exactly one use of the pack"
}
told "200 READY" "the label of a sold pack" scan "$tmp/units-a" "${a[0]}" one
[[ $(field pack.batchNo) == "A-$run" ]] || fail "the label shows another batch"
told "200 WRONG_CODE" "a wrong code" redeem "$tmp/units-a" "${a[0]}" one wrong
[[ $(uses "${a[0]}") == "0||" ]] || fail "a wrong code was sent to the ledger"
told "200 PASSED" "the right code" redeem "$tmp/units-a" "${a[0]}" one
[[ $(field firstUsedAt) == None && $(field reference) != None ]] || fail "the pass has a time of first use, or no reference"
told "200 ALREADY_CHECKED" "the same code from the same device" redeem "$tmp/units-a" "${a[0]}" one
[[ $(field firstUsedAt) != None ]] || fail "the second check does not say when the first was"
told "200 ALREADY_USED" "the same code from another device" redeem "$tmp/units-a" "${a[0]}" two
[[ $(field firstUsedAt) != None ]] || fail "the other device is not told when the code was used"
used_once "${a[0]}"
told "200 NO_SALE" "the code of a pack that is not sold" redeem "$tmp/units-a" "${a[2]}" one
[[ $(uses "${a[2]}") == "0||" ]] || fail "the code of a pack that is not sold was sent to the ledger"
told "200 RECALLED" "the code of a recalled pack" redeem "$tmp/units-r" "${r[0]}" one
[[ $(uses "${r[0]}") == "0||" ]] || fail "the code of a recalled pack was sent to the ledger"
echo "ok: through the web server, a scratch code passes once, and a second device is told that it was used"

# What a phone keeps for a check without a connection. No session, and no cookie comes back.
answer 200 no-store "$WEB/api/v1/verify/offline-bundle"
absent -qi '^set-cookie:' "$tmp/headers" || fail "the list for phones sets a cookie"
python3 -c 'import json, sys
bundle = json.load(open(sys.argv[1]))
recalled = [each["batchNo"] for each in bundle["recalledBatches"]]
keys = {each["mspId"]: each["labelPublicKey"] for each in bundle["manufacturers"]}
sys.exit(not (keys["ManufacturerMSP"].strip() == open("secrets/label-public.pem").read().strip()
    and recalled.count(sys.argv[2]) == 1 and sys.argv[3] not in recalled))' "$body" "R-$run" "A-$run" ||
  fail "the list for phones does not hold the key of the manufacturer, or the wrong recalled batches"
echo "ok: the list for phones holds the label key of the manufacturer and the recalled batch, and no other batch of this run"

# Both devices at the same moment, with the other sold pack.
at_once() { buyer redeem "$tmp/units-a" "${a[1]}" "$1" >"$tmp/at-once-$1"; }
together "at_once one" "at_once two"
seen=$(sort "$tmp/at-once-one" "$tmp/at-once-two")
[[ $seen == $'200 PASSED\n202 WAITING' || $seen == $'200 ALREADY_USED\n200 PASSED' ]] ||
  fail "two devices at the same moment were told: $seen"
used_once "${a[1]}"
docker logs "$web" >"$tmp/web-log" 2>&1
grep -qF 'POST /api/v1/verify/redeem 200' "$tmp/web-log" || fail "the web server's log does not hold the checks"
echo "ok: two devices at the same moment make one use on the ledger, and only one passes"

# What the regulator is told of these checks, through the web server. Every answer is kept, to search
# them all for a device at the end.
reviewed() { API="$WEB/api/v1" "$@"; cat "$body" >>"$tmp/review"; }
# listed UNIT : the rules for which the regulator's list holds this pack, or nothing.
listed() {
  local offset status
  for ((offset = 0; ; offset += 100)); do
    status=0
    reviewed expect 200 "the list of alerts" reg GET "/alerts?limit=100&offset=$offset"
    python3 -c 'import json, sys
packs = json.load(open(sys.argv[1]))
print(*(" ".join(pack["rules"]) for pack in packs if pack["unitCode"] == sys.argv[2]), sep="\n", end="")
sys.exit(3 if len(packs) == 100 else 0)' "$body" "$1" || status=$?
    [[ $status == 3 ]] || return "$status"
  done
}
# evidence RULE NAME : that number of an open alert of the pack just read.
evidence() {
  python3 -c 'import json, sys
print(next((each["evidence"][sys.argv[3]] for each in json.load(open(sys.argv[1]))["openAlerts"] if each["rule"] == sys.argv[2]), None))' \
    "$body" "$1" "$2"
}
reviewed expect 200 "the checks of a used pack" reg GET "/alerts/${a[0]}"
[[ $(evidence R1 already_used) == 1 ]] || fail "the use by a second device raised no alert"
[[ $(field checks.0.result) == ALREADY_USED && $(field checks.0.device) == "Device B" && $(field checks.1.device) == "Device A" ]] ||
  fail "the pack does not show the two devices as Device A and Device B"
reference=$(field checks.0.reference)
rules=$(listed "${a[0]}")
[[ " $rules " == *" R1 "* ]] || fail "the list of alerts does not hold the pack that was used twice"
# As a buyer reads it out.
reviewed expect 200 "a check by its reference" reg GET "/checks/$(sed 's/./\L&/g; s/^..../&-/' <<<"$reference")"
[[ $(field unitCode) == "${a[0]}" && $(field result) == ALREADY_USED ]] || fail "the reference leads to another check"
reviewed expect 200 "the checks of a pack that was not sold" reg GET "/alerts/${a[2]}"
[[ $(evidence R2 no_sale) == 1 ]] || fail "a code without a sale raised no alert"
echo "ok: a second device and a missing sale raise alerts, and a reference leads to its check"

reviewed expect 201 "opening a case" reg POST /investigations "{\"unitCode\":\"${a[0]}\"}"
case_id=$(field id)
API="$WEB/api/v1" refuse CASE_OPEN "opening a second case" reg POST /investigations "{\"unitCode\":\"${a[0]}\"}"
closing='{"decision":"INCONCLUSIVE","notes":"test: case notes '$run'"}'
# Only the regulator, for each path and with a case that exists.
for path in "GET /alerts" "GET /alerts/${a[0]}" "GET /checks/$reference" "GET /investigations" \
  "POST /investigations {\"unitCode\":\"${a[2]}\"}" "POST /investigations/$case_id/close $closing"; do
  read -r method path sent <<<"$path"
  for who in mfr dst pha; do
    API="$WEB/api/v1" expect 403 "$method $path as $who" "$who" "$method" "$path" "$sent"
    [[ $(field code) == FORBIDDEN ]] || fail "$method $path refused $who with $(field code)"
  done
  answer 401 no-store "$WEB/api/v1$path" -X "$method"
done
[[ $(sql "SELECT count(*) FROM investigations i JOIN medicine_units m ON m.id = i.unit_id WHERE m.unit_code IN ('${a[0]}', '${a[2]}')") == 1 ]] ||
  fail "a refused request opened a case"
echo "ok: alerts, checks and cases are for the regulator only"

# Two closings at the same moment, with different decisions: one of them counts.
close_with() {
  API="$WEB/api/v1" call reg POST "/investigations/$case_id/close" "${closing/INCONCLUSIVE/$1}" >"$tmp/close-$1"
  cp "$body" "$tmp/closed-$1"
}
together "close_with INCONCLUSIVE" "close_with NO_COPY_FOUND"
for decision in INCONCLUSIVE NO_COPY_FOUND; do
  if [[ $(<"$tmp/close-$decision") == 200 ]]; then
    [[ -z ${decided-} ]] || fail "both closings were accepted"
    decided=$decision
  else
    [[ $(<"$tmp/close-$decision") == 409 ]] && grep -q '"code":"CASE_CLOSED"' "$tmp/closed-$decision" ||
      fail "the second closing gave $(<"$tmp/close-$decision")"
  fi
done
[[ -n ${decided-} ]] || fail "no closing was accepted"
API="$WEB/api/v1" refuse CASE_CLOSED "closing a closed case" reg POST "/investigations/$case_id/close" "$closing"
reviewed expect 200 "the pack after its case" reg GET "/alerts/${a[0]}"
[[ $(field openAlerts) == "[]" && $(field settledAlerts.0.caseId) == "$case_id" ]] || fail "the case did not settle the alerts"
[[ $(field cases.0.status) == CLOSED && $(field cases.0.decision) == "$decided" ]] || fail "the case does not hold the first decision"
rules=$(listed "${a[0]}")
[[ -z $rules ]] || fail "the list still holds a pack whose case is closed"
reviewed expect 200 "the closed cases" reg GET "/investigations?status=CLOSED&limit=100"
grep -qF "$case_id" "$body" || fail "the closed case is not in the list of cases"
[[ $(sql "SELECT string_agg(l.action, ' ' ORDER BY l.created_at) FROM audit_logs l JOIN users u ON u.id = l.user_id
  WHERE l.entity_id = '$case_id' AND u.email = '$reg_email'") == "case.open case.close" ]] || fail "the audit log does not hold the case once"
# Counted anew: this is one use, not two.
told "200 ALREADY_USED" "the same code after the case" redeem "$tmp/units-a" "${a[0]}" two
rules=$(listed "${a[0]}")
[[ " $rules " == *" R1 "* ]] || fail "a use after the case did not list the pack again"
reviewed expect 200 "the pack after another use" reg GET "/alerts/${a[0]}"
[[ $(evidence R1 already_used) == 1 ]] || fail "the counts did not start again after the case"
echo "ok: a case is closed once and settles the alerts, and a later use raises a new one"

# No answer above holds a device, by its secret or by the hash that the database keeps.
sql "SELECT DISTINCT 'device-hash ' || r.device_hash FROM scan_records r JOIN medicine_units m ON m.id = r.unit_id
  WHERE m.unit_code IN ('${a[0]}', '${a[1]}', '${a[2]}')" >"$tmp/device-hashes"
[[ $(grep -cE '^device-hash [0-9a-f]{64}$' "$tmp/device-hashes") == 2 ]] || fail "the database does not hold the hashes of the two devices"
cat "$tmp/device-hashes" >>"$tmp/session-secrets"
printf 'case-notes %s\n' "case notes $run" >>"$tmp/session-secrets"
grep -qF '"Device B"' "$tmp/review" || fail "the answers kept do not even name the devices"
absent -qiF -f <(sed -n 's/^device\(-hash\)\? //p' "$tmp/session-secrets") "$tmp/review" || fail "an answer for the regulator holds a device"
echo "ok: no answer for the regulator holds a device's secret or its hash"

# Phones. The address is one that this computer has on a network of Docker's.
web_hash=$(sha256sum secrets/web-cert.pem secrets/web-private.pem)
keep_phone_files
kept_before=$(cd secrets && stat -c '%n %y %a' phone-* 2>/dev/null; sha256sum phone-* 2>/dev/null) || true
phone_open=yes
refused=0
said=$(REAL_DOCKER="$real_docker" PATH="$tmp/bin:$PATH" bash app.sh up --phone "$other" 2>&1) || refused=$?
[[ $refused == 1 && $said == *"bash app.sh up --no-build --phone $other"* ]] ||
  fail "without a build, up --phone names a command that closes the port (status $refused): $said"
# Now with a failure at the very end, when the port is open already.
refused=0
said=$(NO_LABEL_KEY=1 offline_up --phone "$other" 2>&1) || refused=$?
[[ $refused == 1 && -n $(service web-phone) && $said == *"Port 5174 may be open"*"bash app.sh up" ]] ||
  fail "a late failure of up --phone does not say how to close the port (status $refused): $said"
bash app.sh up --no-build --phone "$other" >"$tmp/up.log" 2>&1 || { tail -30 "$tmp/up.log" >&2; fail "up --phone failed"; }
api=$(service api)
phone=$(service web-phone)
[[ -n $phone && $(docker inspect -f '{{.State.Health.Status}}' "$phone") == healthy ]] || fail "web-phone is not healthy"
[[ $(service web) == "$web" ]] || fail "up --phone replaced the web server"
good_phone_files secrets "$other"
for file in secrets/phone-ca.pem secrets/phone-cert.pem secrets/phone-private.pem; do
  git check-ignore -q "$file" || fail "Git does not ignore $file"
done
fingerprint=$(openssl x509 -in secrets/phone-ca.pem -noout -fingerprint -sha256 | cut -d= -f2)
for line in "https://$other:5174/verify" "https://$other:5174/medishield-ca.crt" "$fingerprint" https://localhost:5173; do
  grep -qF "$line" "$tmp/up.log" || fail "up --phone does not say: $line"
done
[[ $(docker inspect -f '{{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}} {{json .HostConfig.Dns}}' "$phone") == \
  "$(id -u):$(id -g) true [ALL] [no-new-privileges:true] [\"127.0.0.1\"]" ]] || fail "web-phone is not locked down"
# So that a slow client cannot hold up the closing of the port.
[[ $(docker inspect -f '{{.Config.StopTimeout}}' "$phone") == 10 ]] || fail "web-phone may take longer than 10 s to stop"
[[ $(docker inspect -f '{{json .HostConfig.PortBindings}}' "$phone") == \
  '{"8443/tcp":[{"HostIp":"0.0.0.0","HostPort":"5174"}]}' ]] || fail "web-phone is not published on 0.0.0.0:5174 only"
[[ $(docker inspect -f '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}' "$phone") == "medishield-web " ]] ||
  fail "web-phone is on the wrong networks"
expected=$(printf '%s\n' "$PWD/secrets/phone-ca.pem /run/medishield/phone-ca.pem false" \
  "$PWD/secrets/phone-cert.pem /run/medishield/phone-cert.pem false" \
  "$PWD/secrets/phone-private.pem /run/medishield/phone-private.pem false")
actual=$(docker inspect -f '{{range .Mounts}}{{println .Source .Destination .RW}}{{end}}' "$phone" | sed '/^$/d' | sort)
[[ $actual == "$expected" ]] || fail "web-phone has the wrong mounts:
$actual"
# The other checks look for this key too, from here on.
grep -v '^-----' secrets/phone-private.pem >>"$tmp/file-secrets"
docker inspect "$phone" "$api" >"$tmp/inspect"
absent -qF -f "$tmp/file-secrets" "$tmp/inspect" || fail "docker inspect shows a private key or a password"
echo "ok: up --phone starts a locked-down server on port 5174 with its own certificate, and says what to compare"

# on_phone COMMAND... : with the address and the authority of phones.
on_phone() {
  local WEB="https://$other:5174" CA=secrets/phone-ca.pem
  "$@"
}
# phone_answer STATUS CACHE PATH [CURL_ARGS...] : as "answer", on port 5174.
phone_answer() { on_phone answer "$1" "$2" "https://$other:5174$3" "${@:4}"; }
for path in /verify /verify/ '/verify?from=label'; do
  CAMERA="(self)" phone_answer 200 no-store "$path"
  cmp -s "$body" "$tmp/verify" || fail "$path on port 5174 does not give the page of the buyer"
done
mapfile -t files < <(grep -o '/assets/[^"]*' "$tmp/verify" | sort -u)
for path in "${files[@]}"; do
  phone_answer 200 "$year" "$path"
done
for file in "${offline_files[@]}"; do
  phone_answer 200 no-store "${file%%:*}"
  has_type "${file#*:}" "${file%%:*}"
  cmp -s "$body" "$tmp/offline-$(basename "${file%%:*}")" || fail "${file%%:*} on port 5174 is another file"
done
phone_answer 200 no-store /api/v1/verify/offline-bundle
# Everything else is missing, the files of the staff pages too. Some paths are written so that a
# careless server would take them for the check.
for path in / /index.html /verify.html /verify/other /batches /assets/ /assets/none.js "$script_path" /icon-1.png /verify-sw.js/ /api /api/ \
  /api/v1/health /api/v1/auth/login /api/v1/medicines /api/v1/verify /api/v1/verifying /openapi.json \
  /api/v1/verify/../auth/login /api/v1/verify/%2e%2e/auth/login /api/v1/verify/..%2fauth/login \
  /api/v1/auth/login/../../verify/scan /api//v1/auth/login //api/v1/auth/login /medishield-ca.crt/; do
  phone_answer 404 no-store "$path" --path-as-is
done
phone_answer 404 no-store /api/v1/auth/login -H 'Content-Type: application/json' --data '{}'
phone_answer 404 no-store /
[[ $(<"$body") != *"<"* ]] || fail "/ on port 5174 gives a page"
phone_answer 200 no-store /medishield-ca.crt
cmp -s "$body" secrets/phone-ca.pem || fail "port 5174 does not give the certificate of the authority"
[[ $(tr -d '\r' <"$tmp/headers" | grep -i '^content-type:') == [Cc]ontent-[Tt]ype:\ application/x-x509-ca-cert ]] ||
  fail "phones would not offer to install the authority: $(grep -i '^content-type:' "$tmp/headers")"
# From another container, by the address and the port that a phone uses.
docker run --rm -i --name "$client" --network medishield --user "$(id -u):$(id -g)" --read-only --cap-drop ALL \
  -v "$PWD/secrets/phone-ca.pem:/ca.pem:ro" -e NODE_EXTRA_CA_CERTS=/ca.pem \
  "$(inspect manufacturer '{{.Config.Image}}')" node - "https://$other:5174" <<'EOF' || fail "another machine does not reach port 5174, or reaches too much"
(async () => {
    const status = async path => (await fetch(process.argv[2] + path, { signal: AbortSignal.timeout(10000) })).status;
    const seen = [await status('/verify'), await status('/'), await status('/api/v1/auth/me')];
    process.exit(String(seen) === '200,404,404' ? 0 : (console.error(seen), 1));
})().catch(error => { console.error(error.message, error.cause?.message); process.exit(1); });
EOF
# A label made now opens the phone's address. The earlier ones still work.
make_units "$batch" 1 "$tmp/units-phone"
python3 -c 'import json, sys
label, = json.load(open(sys.argv[1]))["labels"]
sys.exit(not label["qrText"].startswith(sys.argv[2] + "#"))' "$tmp/units-phone" "https://$other:5174/verify" ||
  fail "a new label does not open the address for phones"
new_unit=$(unit_codes "$tmp/units-phone")
on_phone told "200 READY" "a new label" scan "$tmp/units-phone" "$new_unit" one
on_phone told "200 NO_SALE" "the code of a new pack" redeem "$tmp/units-phone" "$new_unit" one
on_phone told "200 ALREADY_CHECKED" "an earlier label" redeem "$tmp/units-a" "${a[0]}" one
echo "ok: port 5174 gives the check of a pack, its files and the authority, and nothing else; new labels open it"

# The limits, in both servers. 40 checks one after the other are faster than 5 a second. The first 21
# or so reach the API, which misses their contents; a few less if a check was made just before.
# The others are stopped before it.
burst() {
  local line
  request -X POST -D - -o "$tmp/burst-#1" "$WEB/api/v1/verify/scan?[1-40]" | tr -d '\r' >"$tmp/burst"
  passed_on=$(grep -c '^HTTP/1.1 400' "$tmp/burst" || true)
  stopped=$(grep -c '^HTTP/1.1 429' "$tmp/burst" || true)
  ((passed_on >= 15 && stopped >= 1 && passed_on + stopped == 40)) ||
    fail "$WEB passed on $passed_on of 40 checks and stopped $stopped"
  # Every header once in every answer: 40 times the name, and 40 times the right line.
  for line in "Cache-Control: no-store" "Content-Security-Policy: $policy" "X-Content-Type-Options: nosniff" \
    "Referrer-Policy: no-referrer" "Content-Type: application/json"; do
    [[ $(grep -ic "^${line%%:*}:" "$tmp/burst") == 40 && $(grep -icxF "$line" "$tmp/burst") == 40 ]] ||
      fail "not every answer of $WEB has the header once: $line"
  done
}
# too_many FILE : the body that the page of the buyer understands.
too_many() {
  python3 -c 'import json, sys
answer = json.load(open(sys.argv[1]))
sys.exit(not (answer["code"] == "TOO_MANY_REQUESTS" and answer["message"] and len(answer) == 2))' "$1" ||
    fail "429 does not say TOO_MANY_REQUESTS"
}
for where in "" on_phone; do
  $where burst
  too_many "$tmp/burst-$(grep '^HTTP/1.1' "$tmp/burst" | grep -n 429 | tail -n 1 | cut -d: -f1)"
  # The staff share the address of the computer, but not the limit.
  for ((i = 0; i < 30; i++)); do
    [[ $(request -o /dev/null -w '%{http_code}' "$WEB/api/v1/health") == 200 ]] || fail "the limit on checks stops the staff too"
  done
done
expect 200 "the staff's own requests" mfr GET /medicines
# Requests whose bodies do not come stay open: 19 on each server, and one more after a line of input.
hold='
import socket, ssl, sys
# The checks above have looked at the certificates.
context = ssl._create_unverified_context()
held = []
def hold(address):
    host, port = address.split(":")
    connection = context.wrap_socket(socket.create_connection((host, int(port)), 10))
    connection.sendall(b"POST /api/v1/verify/scan HTTP/1.1\r\nHost: test\r\nContent-Length: 9\r\n\r\n")
    held.append(connection)
for address in sys.argv[1:] * 19:
    hold(address)
print("ready", flush=True)
sys.stdin.readline()
for address in sys.argv[1:]:
    hold(address)
print("ready", flush=True)
sys.stdin.readline()
'
# Until the limit by the second has room again: 20 checks at 5 a second.
sleep 5
coproc HOLD { python3 -c "$hold" 127.0.0.1:5173 "$other:5174"; }
hold_pid=$HOLD_PID
exec {hold_in}>&"${HOLD[1]}" {hold_out}<&"${HOLD[0]}"
read -rt 30 -u "$hold_out" line || fail "could not hold 19 checks open"
sleep 5
answer 400 no-store "$WEB/api/v1/verify/scan" -X POST
phone_answer 400 no-store /api/v1/verify/scan -X POST
echo >&"$hold_in"
read -rt 30 -u "$hold_out" line || fail "could not hold 20 checks open"
sleep 1
answer 429 no-store "$WEB/api/v1/verify/scan" -X POST
too_many "$body"
phone_answer 429 no-store /api/v1/verify/scan -X POST
too_many "$body"
answer 200 no-store "$WEB/api/v1/health"
echo >&"$hold_in"
wait "$hold_pid" || fail "the held checks went wrong"
exec {hold_in}>&- {hold_out}<&-
sleep 1
answer 400 no-store "$WEB/api/v1/verify/scan" -X POST
phone_answer 400 no-store /api/v1/verify/scan -X POST
echo "ok: both servers stop some of 40 checks sent one after another, and one more while 20 are open, with 429, and let the staff work"

# With no API, neither server writes the address of a buyer down. Two containers of their own, on a
# network where nothing is called "api"; the log line of another path shows that the search works.
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout "$tmp/alone-key.pem" -out "$tmp/alone-cert.pem" \
  -days 1 -subj /CN=test 2>/dev/null
# alone CONFIG [DOCKER_ARGS...] : starts one, and sets $alone to its address.
alone() {
  local config="$1" i
  shift
  docker run -d --name "$client" --network medishield --dns 127.0.0.1 --user "$(id -u):$(id -g)" --read-only --cap-drop ALL \
    --tmpfs /tmp -v "$tmp/alone-cert.pem:/run/medishield/${config%:*}-cert.pem:ro" \
    -v "$tmp/alone-key.pem:/run/medishield/${config%:*}-private.pem:ro" "$@" \
    medishield-web:1.0.0 nginx -c "/etc/nginx/${config#*:}" -e stderr -g "daemon off;" >/dev/null
  alone="https://$(address_of "$client" medishield):8443"
  for ((i = 0; ; i++)); do
    ! request -k -o /dev/null "$alone/verify" 2>/dev/null || break
    ((i < 10)) || fail "the server of $config does not start"
    sleep 1
  done
}
for config in web:nginx.conf phone:nginx-phone.conf; do
  alone "$config"
  status=$(request -k -o /dev/null -w '%{http_code}' -X POST "$alone/api/v1/verify/scan")
  docker logs "$client" >"$tmp/alone-log" 2>&1
  [[ $status == 502 ]] && grep -qF 'POST /api/v1/verify/scan 502' "$tmp/alone-log" ||
    fail "$config without an API gave $status, or did not log it"
  absent -qE 'client:|could not be resolved' "$tmp/alone-log" || fail "$config logs the address of a buyer when the API fails"
  if [[ $config == web:* ]]; then
    request -k -o /dev/null "$alone/api/v1/health"
    docker logs "$client" 2>&1 | grep -q 'could not be resolved.*client:' || fail "the search for addresses proves nothing"
  fi
  docker rm -f "$client" >/dev/null
done
echo "ok: when the API fails, the log of a check has no address"

# A caller who hangs up counts until the API is done. The same containers, now with something called
# "api" that takes a check and never answers. After 20 callers who gave up, one more is one too many.
for config in web:nginx.conf phone:nginx-phone.conf; do
  alone "$config" --network-alias api
  docker exec -d "$client" nc -lk -p 8000 -e sleep 60
  for ((i = 0; i < 20; i++)); do
    status=0
    request -k -o /dev/null --max-time 0.5 -X POST "$alone/api/v1/verify/scan" 2>/dev/null || status=$?
    [[ $status == 28 ]] || fail "$config: a check that nobody answers ended with $status, not by its time"
  done
  status=$(request -k -o /dev/null --max-time 5 -w '%{http_code}' -X POST "$alone/api/v1/verify/scan" 2>/dev/null) || true
  [[ $status == 429 ]] || fail "$config forgets the callers who hang up, and the API still works for them: $status"
  docker rm -f "$client" >/dev/null
done
echo "ok: in both servers, a caller who hangs up counts until the API is done"

docker logs "$phone" >"$tmp/phone-log" 2>&1
grep -qF 'POST /api/v1/verify/redeem 200' "$tmp/phone-log" || fail "the log of web-phone does not hold the checks"
grep -qF 'POST /api/v1/verify/scan 429' "$tmp/phone-log" || fail "the log of web-phone does not hold the refused checks"
absent -qF "$other" "$tmp/phone-log" || fail "the log of web-phone names the address of a buyer"
kept=$(sha256sum secrets/*)
bash app.sh up --no-build >"$tmp/up.log" 2>&1 || { tail -30 "$tmp/up.log" >&2; fail "up without --phone failed"; }
phone_open=""
api=$(service api)
[[ -z $(service web-phone) ]] || fail "up without --phone left the container for phones"
! request -o /dev/null --max-time 5 -k "https://$other:5174/verify" 2>/dev/null || fail "port 5174 is still open"
[[ $(service web) == "$web" && $(service db) == "$db" ]] || fail "up without --phone replaced another container"
docker inspect -f '{{json .Config.Env}}' "$api" | grep -qF '"VERIFY_URL=https://localhost:5173/verify"' ||
  fail "labels do not open the address on this computer again"
[[ $(sha256sum secrets/*) == "$kept" ]] || fail "up without --phone changed a file in secrets/"
[[ $(sha256sum secrets/web-cert.pem secrets/web-private.pem) == "$web_hash" ]] || fail "the web server's own certificate has changed"
restore_phone_files || fail "the files for phones are not as they were"
[[ $(cd secrets && stat -c '%n %y %a' phone-* 2>/dev/null; sha256sum phone-* 2>/dev/null || true) == "$kept_before" ]] ||
  fail "the files for phones are not those from before"
echo "ok: a plain up closes port 5174 again"

expect 403 "a pharmacy user registering a batch" pha POST /batches "$(batch_body P)"
[[ $(field code) == FORBIDDEN ]] || fail "a pharmacy user was refused with $(field code)"
echo "ok: a pharmacy user registering a batch gets 403"

# organisation MSP NAME : that field of the organisation in the list just read.
organisation() {
  python3 -c 'import json, sys
print(next(o[sys.argv[3]] for o in json.load(open(sys.argv[1])) if o["mspId"] == sys.argv[2]))' \
    "$body" "$1" "$2"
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

# So that no pack of this run stays in the regulator's list.
for code in "${a[0]}" "${a[2]}" "$new_unit"; do
  expect 201 "opening a case for a listed pack" reg POST /investigations "{\"unitCode\":\"$code\"}"
  expect 200 "closing it" reg POST "/investigations/$(field id)/close" "$closing"
done
[[ $(sql "SELECT count(*) FROM suspicious_activities s JOIN medicine_units m ON m.id = s.unit_id JOIN medicine_batches b ON b.id = m.batch_id
  WHERE b.batch_no LIKE '%$run%' AND s.investigation_id IS NULL AND s.rule_code <> 'SCORE'") == 0 ]] || fail "this run leaves a pack in the list of alerts"
echo "ok: the alerts of this run are settled"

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

# For the database and the ledger, also the passwords of this run's users.
printf '%s\n' "$mfr_password" "$pha_password" "$reg_password" "$dst_password" "$wrong_password" >>"$tmp/all-secrets"
# Everything in the database, as text. Written to a file that only this user can read.
docker exec "$db" pg_dump -U medishield medishield >"$tmp/dump" || fail "could not read the database"
grep -qF "A-$run" "$tmp/dump" || fail "the copy of the database does not even hold this run's batch"
absent -qiF -f <(sed -n 's/^code //p' "$tmp/session-secrets") "$tmp/dump" || fail "a scratch code is in the database"
absent -qiF -f <(sed -n 's/^\(wrong-code\|device\) //p' "$tmp/session-secrets") "$tmp/dump" ||
  fail "a wrong code or a device secret is in the database"
holds_no_secret "$tmp/dump" || fail "a key, a password or the pepper is in the database"
echo "ok: the database holds no scratch code, no device secret, no pepper, no password in plain text and no key"

# The blocks as the regulator's peer keeps them. What a transaction says is in them as plain text.
docker exec "peer0.$(org_domain regulator)" sh -c \
  "cat /var/hyperledger/production/ledgersData/chains/chains/$CHANNEL/blockfile_*" >"$tmp/blocks" ||
  fail "could not read the blocks of the ledger"
grep -qaF "${a[0]}" "$tmp/blocks" || fail "the blocks read do not even hold a pack of this run"
absent -qaiF -f <(sed -n 's/^\(code\|wrong-code\|device\|device-hash\) //p' "$tmp/session-secrets") "$tmp/blocks" ||
  fail "a scratch code, or a device's secret or hash, is on the ledger"
holds_no_secret "$tmp/blocks" || fail "a secret of this installation is on the ledger"
# Reasons and notes that this run typed in, and any email address.
absent -qaF -e "test request" -e "test rejection" -e "test: " -e "case notes" "$tmp/blocks" ||
  fail "a reason or a note is on the ledger as plain text"
# Addresses only in readable text: signatures and hashes are random bytes, which can look like a short one.
readable "$tmp/blocks" >"$tmp/text"
grep -qF "${a[0]}" "$tmp/text" || fail "the readable text of the blocks does not even hold a pack of this run"
LC_ALL=C absent -qE '[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[a-z]{2,})+' "$tmp/text" || fail "an email address is on the ledger"
rm "$tmp/blocks" "$tmp/text"
echo "ok: the blocks of the ledger hold no password, enrolment secret, pepper or private key of the installation, no email address, and no scratch code, device or typed reason of this run"

# Last, so that the logs hold everything done above. Every container of both projects.
{
  sed 's/^/file /' "$tmp/file-secrets"
  printf 'password %s\n' "$mfr_password" "$pha_password" "$reg_password" "$dst_password" "$wrong_password"
  cat "$tmp/session-secrets"
} >"$tmp/secrets"
# Four from the temporary client and six logins; nine labels, each code in its two forms.
[[ $(grep -c '^token ' "$tmp/secrets") == 10 ]] || fail "not every token is in the list to search for"
[[ $(grep -c '^code ' "$tmp/secrets") == 18 ]] || fail "not every scratch code is in the list to search for"
[[ $(grep -c '^device ' "$tmp/secrets") == 2 && $(grep -c '^device-hash ' "$tmp/secrets") == 2 && $(grep -c '^wrong-code ' "$tmp/secrets") == 1 ]] ||
  fail "a device secret or the wrong code is not in the list to search for"
for project in medishield medishield-app; do
  docker ps -aq --filter "label=com.docker.compose.project=$project"
done >"$tmp/containers"
# The container for phones is gone by now, so its log was saved before.
cp "$tmp/phone-log" "$tmp/logs"
while read -r container; do
  docker logs "$container" >>"$tmp/logs" 2>&1 || fail "could not read the logs of $container"
done <"$tmp/containers"
# That the search looks in the right place.
grep -q 'POST /api/v1/auth/login' "$tmp/logs" || fail "the logs gathered do not even hold the logins"
grep -q 'POST /api/v1/verify/redeem' "$tmp/logs" || fail "the logs gathered do not hold the buyers' checks"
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
echo "ok: the logs of $(wc -l <"$tmp/containers") containers hold no password, no key, no pepper, no scratch code, no device's secret or hash, no notes of a case and no token"

passed=yes
echo "PASS: ${#ORGS[@]} gateways, one organisation each, and the complete system behind them"
