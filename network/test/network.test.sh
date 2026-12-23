#!/usr/bin/env bash
# Checks the running network. Run it after "network.sh up" and "network.sh deploy".
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
source network/orgs.sh

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

for org in "${ORGS[@]}"; do
  use_org "$org"
  peer channel getinfo -c medichannel | grep -q '"height"' || fail "$org has not joined"
done

# An application needs three organisations to endorse, so peers must find each other.
for org in "${ORGS[@]}"; do
  retry sees_all_orgs "$org" || fail "the $org peer cannot see all organisations"
done

# Keys and passwords must never be something Git would commit.
files=$(git status --porcelain --untracked-files=all)
if grep -E 'keystore|\.env|_sk' <<<"$files"; then
  fail "Git can see secret files"
fi

# Three of the four organisations must endorse a change.
deployed || fail "no contract: run network.sh deploy first"

# register_batch ID ORG... : the manufacturer registers a batch, endorsed by the named peers.
register_batch() {
  local id="$1"
  shift
  use_org manufacturer
  invoke "{\"function\":\"MedicineContract:RegisterMedicineBatch\",\"Args\":[\"$id\",\"$(printf 'a%.0s' {1..64})\",\"2099-12-31\"]}" "$@"
}

# The manufacturer's client talks to its own peer, so two other peers are stopped.
# They are started again even if a check fails.
trap 'compose start peer.pharmacy peer.distributor >/dev/null 2>&1' EXIT
suffix=$(openssl rand -hex 8)

compose stop peer.pharmacy >/dev/null 2>&1
out=$(register_batch "one-down-$suffix" regulator manufacturer distributor 2>&1) ||
  fail "a registration failed with one peer stopped: $out"

compose stop peer.distributor >/dev/null 2>&1
if out=$(register_batch "two-down-$suffix" regulator manufacturer 2>&1); then
  fail "a registration succeeded with two peers stopped"
fi
[[ $out == *ENDORSEMENT_POLICY_FAILURE* ]] || fail "it failed for another reason: $out"

compose start peer.pharmacy peer.distributor >/dev/null 2>&1
trap - EXIT
for org in "${ORGS[@]}"; do
  retry sees_all_orgs "$org" || fail "the $org peer did not recover"
done
# The refused batch was not written, so its ID is still free.
out=$(register_batch "two-down-$suffix" "${ORGS[@]}" 2>&1) ||
  fail "a registration failed after the peers came back: $out"

# Restarting must keep the ledger (Review Focus 5).
block_hash() {
  use_org regulator
  peer channel getinfo -c medichannel | sed -n 's/.*"currentBlockHash":"\([^"]*\)".*/\1/p'
}
# A wiped ledger would rebuild the same first block, so the hash alone cannot
# show a loss. Marker files survive only if the ledger volumes survive.
markers=(
  "peer0.$(org_domain regulator):/var/hyperledger/production/restart-marker"
  "$(org_domain orderer):/var/hyperledger/production/orderer/restart-marker"
)
for marker in "${markers[@]}"; do
  docker exec "${marker%%:*}" touch "${marker#*:}"
done
before=$(block_hash)
[[ -n $before ]] || fail "could not read the block hash"

echo "Restarting the network..."
bash network/network.sh down >/dev/null 2>&1
if block_hash >/dev/null 2>&1; then fail "down did not stop the peers"; fi
[[ -z $(docker ps -q --filter 'name=-medishield$') ]] || fail "down did not stop the chaincode"
bash network/network.sh up >/dev/null 2>&1 || fail "up after down"
bash network/network.sh up >/dev/null 2>&1 || fail "second up"

# "up" returns only when the network is usable, so nothing below waits or retries.
for org in "${ORGS[@]}"; do
  (sees_all_orgs "$org") || fail "after up, the $org peer cannot see all organisations"
done
[[ $(block_hash) == "$before" ]] || fail "the ledger changed after a restart"
for marker in "${markers[@]}"; do
  docker exec "${marker%%:*}" test -f "${marker#*:}" || fail "${marker%%:*} lost its data"
  docker exec "${marker%%:*}" rm "${marker#*:}"
done

# The contract answers on every peer again, and accepts a change.
for org in "${ORGS[@]}"; do
  use_org "$org"
  query '{"function":"OrganisationContract:GetOrganisation","Args":["RegulatorMSP"]}' >/dev/null ||
    fail "the $org chaincode did not come back"
done
out=$(register_batch "after-up-$suffix" "${ORGS[@]}" 2>&1) || fail "a registration failed after up: $out"

echo "PASS: ${#ORGS[@]} peers on medichannel, three of four must endorse"
