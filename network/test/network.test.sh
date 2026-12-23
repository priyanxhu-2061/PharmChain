#!/usr/bin/env bash
# Checks the running network. Run it after "network.sh up".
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
sees_all_orgs() {
  local msp peers org
  use_org regulator
  msp=$CORE_PEER_MSPCONFIGPATH
  peers=$(discover --peerTLSCA "$CORE_PEER_TLS_ROOTCERT_FILE" \
    --userCert "$msp/signcerts/cert.pem" --userKey "$msp/keystore/key.pem" \
    --MSP "$CORE_PEER_LOCALMSPID" peers --channel "$CHANNEL" --server "$CORE_PEER_ADDRESS") || return 1
  for org in "${ORGS[@]}"; do
    [[ $peers == *"\"$(org_msp "$org")\""* ]] || return 1
  done
}
retry sees_all_orgs || fail "peers cannot see all organisations"

# Keys and passwords must never be something Git would commit.
files=$(git status --porcelain --untracked-files=all)
if grep -E 'keystore|\.env|_sk' <<<"$files"; then
  fail "Git can see secret files"
fi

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
bash network/network.sh up >/dev/null 2>&1 || fail "up after down"
bash network/network.sh up >/dev/null 2>&1 || fail "second up"

retry block_hash || fail "the regulator peer did not come back"
[[ $(block_hash) == "$before" ]] || fail "the ledger changed after a restart"
for marker in "${markers[@]}"; do
  docker exec "${marker%%:*}" test -f "${marker#*:}" || fail "${marker%%:*} lost its data"
  docker exec "${marker%%:*}" rm "${marker#*:}"
done

echo "PASS: ${#ORGS[@]} peers on medichannel"
