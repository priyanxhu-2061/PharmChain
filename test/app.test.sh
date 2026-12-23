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

fingerprint() { sha256sum "$1" | cut -d' ' -f1; }

for file in secrets/token-private.pem secrets/token-public.pem; do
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
done
echo "ok: four healthy gateways, no published port, locked down"

# Looks through the whole container, as the gateway's own user, for private keys it can read,
# and prints the SHA-256 of each one. It searches by content, so a renamed copy is found too.
find_keys='
const fs = require("fs"), crypto = require("crypto");
const isKey = text => /^-----BEGIN [A-Z ]*PRIVATE KEY-----/m.test(text.slice(0, 200));
function walk(dir) {
    let entries = [];
    try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const entry of entries) {
        const path = `${dir === "/" ? "" : dir}/${entry.name}`;
        if (["/proc", "/sys", "/dev"].includes(path)) continue;
        if (entry.isDirectory()) walk(path);
        if (!entry.isFile() && !entry.isSymbolicLink()) continue;
        try {
            if (!fs.statSync(path).isFile() || fs.statSync(path).size > 100000) continue;
            const data = fs.readFileSync(path);
            if (isKey(data.toString("latin1"))) console.log(crypto.createHash("sha256").update(data).digest("hex"));
        } catch { /* not readable by this user */ }
    }
}
walk("/");
if (Object.values(process.env).some(isKey)) console.log("a key in the environment");
'
declare -A keys
keys[$(fingerprint secrets/token-private.pem)]=token
for org in "${ORGS[@]}"; do
  key=$(fingerprint "network/organizations/$(org_domain "$org")/users/gateway/msp/keystore/key.pem")
  [[ -z ${keys[$key]-} ]] || fail "two keys are the same file, so this check would prove nothing"
  keys[$key]=$org
done
for org in "${ORGS[@]}"; do
  seen=$(docker exec -i "$(gateway "$org")" node - <<<"$find_keys") || fail "could not search gateway-$org"
  # Exactly its own key: one line, and the right one.
  names=$(for key in $seen; do echo "${keys[$key]-unknown}"; done)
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
