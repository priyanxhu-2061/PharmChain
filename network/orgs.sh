#!/usr/bin/env bash
# The one list of organisations, MSP IDs, domains and ports.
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
