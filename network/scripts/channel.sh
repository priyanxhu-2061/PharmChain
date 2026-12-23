#!/usr/bin/env bash
# Creates the channel and joins the orderer and the four peers to it.
# Called by network.sh; skips whatever has already joined.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/../orgs.sh"

block="$NETWORK_DIR/channel-artifacts/$CHANNEL.block"
orderer_tls="$NETWORK_DIR/organizations/$(org_domain orderer)/orderer/tls"

# The orderer's admin port only accepts clients that show a TLS certificate.
osn() {
  osnadmin channel "$@" --channelID "$CHANNEL" -o "localhost:$ORDERER_ADMIN_PORT" \
    --ca-file "$ORDERER_CA" \
    --client-cert "$orderer_tls/server.crt" --client-key "$orderer_tls/server.key"
}

# osnadmin exits with 0 even when refused, so check the HTTP status it prints.
join_orderer() {
  local out
  out=$(osn list)
  [[ $out == *"Status: 200"* ]] && return 0
  out=$(osn join --config-block "$block")
  echo "$out"
  [[ $out == *"Status: 201"* ]]
}

join_peer() {
  local joined
  joined=$(peer channel list) || return 1
  grep -qx "$CHANNEL" <<<"$joined" || peer channel join -b "$block"
}

retry join_orderer
for org in "${ORGS[@]}"; do
  use_org "$org"
  retry join_peer
done
