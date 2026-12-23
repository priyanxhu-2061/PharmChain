#!/usr/bin/env bash
# Puts the contract on the network. Run it as "network.sh deploy".
# Safe to run again: unchanged code changes nothing, changed code gets the next sequence.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/../orgs.sh"
root="$NETWORK_DIR/.."
# Show the Fabric tools' warnings and errors, not their progress messages.
export FABRIC_LOGGING_SPEC="${FABRIC_LOGGING_SPEC:-warn}"

# field NAME : read one field of the JSON on standard input.
field() {
  node -pe 'JSON.parse(require("fs").readFileSync(0))[process.argv[1]]' "$1"
}

command -v npm >/dev/null || { echo "Node.js 22 and npm are needed to build the contract." >&2; exit 1; }
for org in "${ORGS[@]}"; do
  { use_org "$org" && peer channel getinfo -c "$CHANNEL" >/dev/null 2>&1; } ||
    { echo "The $org peer is not ready. Run: network.sh up" >&2; exit 1; }
done

bash "$root/chaincode/package.sh"
version=$(<"$root/chaincode/build/version")

# The Fabric package holds only where each peer finds the service. "{{.peername}}" is
# filled in by each peer from its CHAINCODE_AS_A_SERVICE_BUILDER_CONFIG.
# The address includes the version. During an upgrade the old definition then points at a
# name that no longer exists, and calls fail at once. With one address for all versions,
# a peer reached the new container while waiting for the old one, and froze its ledger
# for the five minutes of its start-up timeout.
# The package ID is a hash of this file, so times, owners and modes are fixed:
# the same code must give the same ID.
pack() {
  tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner --mode=644 -cf - "$@" | gzip -n
}
work="$root/chaincode/build/package"
rm -rf "${work:?}"
mkdir -p "$work"
(
  cd "$work"
  echo '{"address":"{{.peername}}-medishield-'"$version"':9999","dial_timeout":"10s","tls_required":false}' >connection.json
  echo "{\"type\":\"ccaas\",\"label\":\"${CHAINCODE}_$version\"}" >metadata.json
  pack connection.json >code.tar.gz
  pack code.tar.gz metadata.json >package.tar.gz
)
use_org regulator
package_id=$(peer lifecycle chaincode calculatepackageid "$work/package.tar.gz")

for org in "${ORGS[@]}"; do
  use_org "$org"
  installed=$(peer lifecycle chaincode queryinstalled -O json)
  [[ $installed == *"$package_id"* ]] || peer lifecycle chaincode install "$work/package.tar.gz"
done

# No build attestations: they record the time, so an unchanged contract would get a
# new image each run.
BUILDX_NO_DEFAULT_ATTESTATIONS=1 docker build -q -t "medishield-chaincode:$version" \
  -f "$root/chaincode/Dockerfile" "$root/chaincode/build/image" >/dev/null
printf 'CHAINCODE_ID=%s\nCHAINCODE_VERSION=%s\n' "$package_id" "$version" >"$DEPLOYED"
# Compose replaces a container only if its image or package ID changed.
services=()
for org in "${ORGS[@]}"; do services+=("$org-$CHAINCODE"); done
compose up -d "${services[@]}"
for service in "${services[@]}"; do
  retry docker exec "$service" nc -z 127.0.0.1 9999
done

# A new sequence is needed only if the channel's definition has another version.
use_org regulator
sequence=1
committed_version=""
if out=$(peer lifecycle chaincode querycommitted -C "$CHANNEL" -n "$CHAINCODE" -O json 2>&1); then
  committed_version=$(field version <<<"$out")
  sequence=$(field sequence <<<"$out")
  [[ $committed_version == "$version" ]] || sequence=$((sequence + 1))
elif [[ $out != *"is not defined"* ]]; then
  echo "$out" >&2
  exit 1
fi

# Every organisation approves this exact package, unless it already has.
for org in "${ORGS[@]}"; do
  use_org "$org"
  approved=$(peer lifecycle chaincode queryapproved -C "$CHANNEL" -n "$CHAINCODE" \
    --sequence "$sequence" -O json 2>/dev/null) || approved=""
  [[ $approved == *"$package_id"* ]] ||
    peer lifecycle chaincode approveformyorg -o "localhost:$ORDERER_PORT" --tls --cafile "$ORDERER_CA" \
      -C "$CHANNEL" -n "$CHAINCODE" -v "$version" --package-id "$package_id" --sequence "$sequence"
done

if [[ $committed_version != "$version" ]]; then
  peer_args "${ORGS[@]}"
  use_org regulator
  peer lifecycle chaincode commit -o "localhost:$ORDERER_PORT" --tls --cafile "$ORDERER_CA" \
    -C "$CHANNEL" -n "$CHAINCODE" -v "$version" --sequence "$sequence" "${PEERS[@]}"
fi

# org_status MSPID : the organisation's status on the ledger, or "NONE".
org_status() {
  local out
  use_org regulator
  if out=$(query "{\"function\":\"OrganisationContract:GetOrganisation\",\"Args\":[\"$1\"]}" 2>&1); then
    field status <<<"$out"
  elif [[ $out == *"NOT_FOUND: "* ]]; then
    echo NONE
  else
    echo "$out" >&2
    return 1
  fi
}

# The first records on the ledger. No label keys yet: they are optional.
current=$(org_status RegulatorMSP)
if [[ $current == NONE ]]; then
  use_org regulator
  invoke '{"function":"OrganisationContract:InitLedger","Args":[""]}' "${ORGS[@]}"
fi
for org in "${ORGS[@]}"; do
  [[ $org == regulator ]] && continue
  msp=$(org_msp "$org")
  current=$(org_status "$msp")
  if [[ $current == NONE ]]; then
    use_org "$org"
    invoke "{\"function\":\"OrganisationContract:RegisterOrganisation\",\"Args\":[\"${org^^}\",\"\"]}" "${ORGS[@]}"
    current=PENDING
  fi
  # A suspended organisation stays suspended: that was the regulator's decision.
  if [[ $current == PENDING ]]; then
    use_org regulator
    invoke "{\"function\":\"OrganisationContract:ApproveOrganisation\",\"Args\":[\"$msp\"]}" "${ORGS[@]}"
  fi
done

echo "Deployed $CHAINCODE version $version, sequence $sequence."
