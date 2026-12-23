#!/usr/bin/env bash
# Runs the MediShield network: network.sh up|deploy|down|clean|status
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/orgs.sh"

# The names network/.env holds: a password for each CA, and a separate secret for each
# identity it registers, so that one secret cannot be used to enrol as another.
secret_names() {
  local org
  for org in "${ORGS[@]}"; do
    echo "${org^^}_"{CA_PASSWORD,PEER_SECRET,ADMIN_SECRET,GATEWAY_SECRET}
  done
  echo ORDERER_{CA_PASSWORD,ORDERER_SECRET,ADMIN_SECRET}
}

# Makes the random values once.
create_passwords() {
  local name env="$NETWORK_DIR/.env"
  if [[ -f $env ]]; then
    for name in $(secret_names); do
      grep -q "^$name=" "$env" && continue
      echo "This network was created by an older version of the project (network/.env has no $name)." >&2
      echo "Run: network.sh clean, then network.sh up. This erases the ledger." >&2
      exit 1
    done
    return 0
  fi
  # Only this user may read the file.
  (
    umask 077
    for name in $(secret_names); do
      echo "$name=$(openssl rand -hex 16)"
    done >"$env.tmp"
  )
  mv "$env.tmp" "$env"
}

# Copy the CA's public certificate out of its container, then check it answers.
# "docker cp" makes the copy belong to you, although the CA runs as root.
ca_ready() {
  local org="$1" dir
  dir="$NETWORK_DIR/organizations/$(org_domain "$org")"
  docker cp "ca.$(org_domain "$org"):/etc/hyperledger/fabric-ca-server/ca-cert.pem" "$dir/ca-cert.pem" &&
    fabric-ca-client getcainfo -u "https://localhost:$(org_ca_port "$org")" \
      --tls.certfiles "$dir/ca-cert.pem" -H "$dir/ca-client"
}

up() {
  local org
  [[ -x "$NETWORK_DIR/bin/peer" ]] || { echo "Run network/install.sh first." >&2; exit 1; }
  docker info >/dev/null 2>&1 || { echo "Docker is not reachable. Is it running?" >&2; exit 1; }
  create_passwords

  compose up -d ca.regulator ca.manufacturer ca.distributor ca.pharmacy ca.orderer
  for org in "${ORGS[@]}" orderer; do
    # Made now, so that Docker never creates these folders as root.
    mkdir -p "$NETWORK_DIR/organizations/$(org_domain "$org")"
    retry ca_ready "$org"
  done
  bash "$NETWORK_DIR/scripts/identities.sh"

  local block="$NETWORK_DIR/channel-artifacts/$CHANNEL.block"
  if [[ ! -f $block ]]; then
    FABRIC_CFG_PATH="$NETWORK_DIR/configtx" configtxgen \
      -profile ChannelUsingRaft -channelID "$CHANNEL" -outputBlock "$block.tmp"
    # Moved into place only when complete: a half-written block would be used by every later "up".
    mv "$block.tmp" "$block"
  fi

  # After a deploy, this also starts the chaincode containers again.
  compose up -d
  bash "$NETWORK_DIR/scripts/channel.sh"
  # "up" must return only when a transaction can succeed.
  echo "Waiting for the orderer to elect its leader..."
  retry orderer_has_leader
  # A client's peer picks the endorsers, so it must know the other organisations' peers.
  # After a restart that can take half a minute.
  echo "Waiting for the peers to find each other..."
  for org in "${ORGS[@]}"; do
    retry sees_all_orgs "$org"
  done
  if deployed; then
    echo "Waiting for the contract..."
    wait_for_contract
  fi
  if [[ -f $DEPLOYED ]] && ! deployed; then
    echo "The contract image is missing. Run: network.sh deploy"
  fi
  status
}

down() {
  # Stop, do not remove: the Fabric images also create unnamed volumes, and new
  # containers would leave the old ones behind on every restart.
  compose --profile chaincode stop
}

clean() {
  local answer
  echo "This deletes every ledger, key, certificate and password of the network."
  read -r -p "Type medishield to continue: " answer || true
  [[ $answer == medishield ]] || { echo "Nothing was deleted."; exit 1; }
  compose --profile chaincode down --volumes --remove-orphans
  rm -rf "${NETWORK_DIR:?}/organizations" "${NETWORK_DIR:?}/channel-artifacts"
  rm -f "${NETWORK_DIR:?}/.env" "${DEPLOYED:?}"
}

status() {
  local org info
  compose ps --all --format 'table {{.Name}}\t{{.Status}}'
  for org in "${ORGS[@]}"; do
    if [[ -d "$NETWORK_DIR/organizations/$(org_domain "$org")/users" ]] &&
      use_org "$org" && info=$(peer channel getinfo -c "$CHANNEL" 2>/dev/null); then
      echo "$org: $CHANNEL height $(sed -n 's/.*"height":\([0-9]*\).*/\1/p' <<<"$info")"
    else
      echo "$org: not reachable"
    fi
  done
}

case "${1-}" in
  up | down | clean | status) "$1" ;;
  deploy) bash "$NETWORK_DIR/scripts/deploy.sh" ;;
  *) echo "usage: network.sh up|deploy|down|clean|status" >&2; exit 2 ;;
esac
