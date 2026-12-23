#!/usr/bin/env bash
# The list of organisations, MSP IDs, domains and ports that the scripts and tests use.
# network/compose.yaml, the compose.yaml in the project root, configtx/configtx.yaml and the table
# in README.md repeat ports and domains, so change those too. (The contract has its own list of MSP IDs, in chaincode/src/model.ts.)
# Source this file; do not run it.
#
# Identities are written by scripts/identities.sh:
#   organizations/<domain>/users/Admin/msp     runs "peer" commands
#   organizations/<domain>/users/gateway/msp   used by applications
# Each gateway identity has two files at fixed paths:
#   certificate: organizations/<domain>/users/gateway/msp/signcerts/cert.pem
#   private key: organizations/<domain>/users/gateway/msp/keystore/key.pem
# A client connects to localhost:<peer port> and trusts
#   organizations/<domain>/msp/tlscacerts/ca.crt

# The four organisations that run a peer. "orderer" is handled separately.
ORGS=(regulator manufacturer distributor pharmacy)
CHANNEL=medichannel
CHAINCODE=medishield
NETWORK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Put the downloaded Fabric tools first, so that "peer" means our version.
export PATH="$NETWORK_DIR/bin:$PATH"

ORDERER_PORT=7050
ORDERER_ADMIN_PORT=7053

org_msp() { echo "${1^}MSP"; }
org_domain() { echo "$1.medishield.example"; }

org_peer_port() {
  case "$1" in
    regulator) echo 7051 ;;
    manufacturer) echo 8051 ;;
    distributor) echo 9051 ;;
    pharmacy) echo 10051 ;;
    *) echo "no peer for organisation: $1" >&2; return 1 ;;
  esac
}

org_ca_port() {
  case "$1" in
    regulator) echo 7054 ;;
    manufacturer) echo 8054 ;;
    distributor) echo 9054 ;;
    pharmacy) echo 10054 ;;
    orderer) echo 11054 ;;
    *) echo "no CA for organisation: $1" >&2; return 1 ;;
  esac
}

# Written by scripts/deploy.sh: the package ID and version of the deployed contract.
DEPLOYED="$NETWORK_DIR/chaincode.env"

# True once a contract has been deployed and its image is still on this computer.
# A Docker clean-up can remove the image; "up" must work then too, so that "deploy" can rebuild it.
deployed() {
  [[ -f $DEPLOYED ]] &&
    docker image inspect "medishield-chaincode:$(sed -n 's/^CHAINCODE_VERSION=//p' "$DEPLOYED")" >/dev/null 2>&1
}

# The contract containers accept connections. Peers can call them only after this.
wait_for_contract() {
  local org
  for org in "${ORGS[@]}"; do
    retry docker exec "$org-$CHAINCODE" nc -z 127.0.0.1 9999
  done
}

# docker compose for this network. Once deployed, the chaincode containers are part
# of it, so that up, down, clean and status include them.
compose() {
  local args=(-f "$NETWORK_DIR/compose.yaml")
  if deployed; then
    args+=(--env-file "$NETWORK_DIR/.env" --env-file "$DEPLOYED" --profile chaincode)
  fi
  docker compose "${args[@]}" "$@"
}

# peer_args ORG... : set PEERS to the flags that send a "peer" command to these peers.
peer_args() {
  local org
  PEERS=()
  for org in "$@"; do
    PEERS+=(--peerAddresses "localhost:$(org_peer_port "$org")"
      --tlsRootCertFiles "$NETWORK_DIR/organizations/$(org_domain "$org")/msp/tlscacerts/ca.crt")
  done
}

# invoke JSON ORG... : submit a contract call as the organisation chosen with use_org,
# ask the peers of the named organisations to endorse it, and wait for the commit.
invoke() {
  local call="$1"
  shift
  peer_args "$@"
  peer chaincode invoke -o "localhost:$ORDERER_PORT" --tls --cafile "$ORDERER_CA" \
    -C "$CHANNEL" -n "$CHAINCODE" -c "$call" --waitForEvent "${PEERS[@]}"
}

# query JSON : ask the current organisation's peer, without writing anything.
query() {
  peer chaincode query -C "$CHANNEL" -n "$CHAINCODE" -c "$1"
}

# sees_all_orgs ORG : does ORG's peer know of a peer in every organisation? Clients need
# this, because their peer picks the endorsers. Run it in a subshell or through retry,
# as it changes which organisation "peer" commands use.
sees_all_orgs() {
  local msp peers org
  use_org "$1" || return 1
  msp=$CORE_PEER_MSPCONFIGPATH
  peers=$(discover --peerTLSCA "$CORE_PEER_TLS_ROOTCERT_FILE" \
    --userCert "$msp/signcerts/cert.pem" --userKey "$msp/keystore/key.pem" \
    --MSP "$CORE_PEER_LOCALMSPID" peers --channel "$CHANNEL" --server "$CORE_PEER_ADDRESS") || return 1
  for org in "${ORGS[@]}"; do
    [[ $peers == *"\"$(org_msp "$org")\""* ]] || return 1
  done
}

# Does the orderer have a Raft leader? Until it has elected one, a few seconds after each
# start, it refuses transactions ("no Raft leader") and refuses to hand out blocks. So
# asking it for the newest block tells us.
orderer_has_leader() {
  use_org regulator || return 1
  peer channel fetch newest /dev/null -c "$CHANNEL" -o "localhost:$ORDERER_PORT" --tls --cafile "$ORDERER_CA"
}

# retry COMMAND... : try once a second for a minute, while containers start up.
retry() {
  local out
  for _ in {1..60}; do
    out=$("$@" 2>&1) && return 0
    sleep 1
  done
  echo "$out" >&2
  echo "gave up after a minute: $*" >&2
  return 1
}

# The TLS root certificate that proves we are talking to the real orderer.
ORDERER_CA="$NETWORK_DIR/organizations/$(org_domain orderer)/msp/tlscacerts/ca.crt"

# Make the "peer" command act as the Admin of one organisation.
use_org() {
  local port dir
  port=$(org_peer_port "$1") || return 1
  dir="$NETWORK_DIR/organizations/$(org_domain "$1")"
  export FABRIC_CFG_PATH="$NETWORK_DIR/config"
  export CORE_PEER_TLS_ENABLED=true
  CORE_PEER_LOCALMSPID=$(org_msp "$1")
  export CORE_PEER_LOCALMSPID
  export CORE_PEER_MSPCONFIGPATH="$dir/users/Admin/msp"
  export CORE_PEER_TLS_ROOTCERT_FILE="$dir/msp/tlscacerts/ca.crt"
  export CORE_PEER_ADDRESS="localhost:$port"
}
