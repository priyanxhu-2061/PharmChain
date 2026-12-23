#!/usr/bin/env bash
# Checks the running application. Run it after "bash app.sh up".
# Nothing is skipped: every check below either passes or stops the script with FAIL.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network/orgs.sh

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

# The one temporary container, removed even when a check fails.
client="medishield-app-test-$$"
trap 'docker rm -f "$client" >/dev/null 2>&1 || true' EXIT

# gateway ORG : the ID of that organisation's gateway container.
gateway() {
  docker ps -q --filter label=com.docker.compose.project=medishield-app \
    --filter "label=com.docker.compose.service=gateway-$1"
}

# inspect ORG TEMPLATE
inspect() { docker inspect -f "$2" "$(gateway "$1")"; }

for file in secrets/token-private.pem secrets/token-public.pem secrets/db-password; do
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

db=$(docker ps -q --filter label=com.docker.compose.project=medishield-app \
  --filter label=com.docker.compose.service=db)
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
echo "ok: a healthy database on medishield-app only, locked down, with the generated password"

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
for org in "${ORGS[@]}"; do
  seen=$(docker exec -i "$(gateway "$org")" node - <<<"$find_keys") || fail "could not search gateway-$org"
  # Exactly its own key: one line, and the right one.
  # The image's GnuTLS library holds public self-test keys. Only those are passed over: one of
  # our keys would be reported there too.
  names=$(while read -r key place; do
    [[ -z ${keys[$key]-} && $place == /usr/lib/*/libgnutls.so* ]] && continue
    echo "${keys[$key]-unknown}"
  done <<<"$seen")
  [[ $names == "$org" ]] || fail "gateway-$org can read these keys: ${names//$'\n'/, } (expected only $org)"
done
echo "ok: each gateway can read only its own organisation's key, and not the token key"

# A temporary container on medishield-app, where the API will be. It alone gets the token
# private key, and signs the tokens inside, so that no token is ever shown.
calls='
const { readFileSync } = require("fs");
const { randomUUID } = require("crypto");
const { SignJWT, importPKCS8 } = require("jose");
const orgs = process.argv.slice(2);
const msp = org => `${org[0].toUpperCase()}${org.slice(1)}MSP`;
(async () => {
    const key = await importPKCS8(readFileSync("/key.pem", "utf8"), "ES256");
    let failures = 0;
    for (const caller of orgs) {
        const token = await new SignJWT({ org: msp(caller), role: "admin", admin: true, csrf: randomUUID() })
            .setProtectedHeader({ alg: "ES256" }).setIssuer("medishield-api").setAudience("medishield")
            .setSubject(randomUUID()).setJti(randomUUID()).setIssuedAt().setExpirationTime("5m").sign(key);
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
  "$image" node - "${ORGS[@]}" <<<"$calls" || fail "the gateway calls went wrong"
echo "ok: each token works at its own gateway and gives WRONG_ORGANISATION at the other three"

echo "PASS: ${#ORGS[@]} gateways, one organisation each"
