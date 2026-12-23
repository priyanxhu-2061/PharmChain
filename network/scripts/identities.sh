#!/usr/bin/env bash
# Creates the keys and certificates of every organisation from its own CA.
# Called by network.sh after the CA containers have started.
# fabric-ca-client runs on this computer, so the files belong to you, not root.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/../orgs.sh"
# Keep our own keys private to this user.
umask 077
source "$NETWORK_DIR/.env"

# ca ARGS... : run fabric-ca-client, showing its output only if it fails.
ca() {
  local out
  out=$(fabric-ca-client "$@" --tls.certfiles "$dir/ca-cert.pem" 2>&1) ||
    { echo "$out" >&2; return 1; }
}

# NodeOUs make the role written in a certificate count: client, peer or admin.
write_msp_config() {
  local msp="$1" role
  rm -rf "${msp:?}/cacerts"
  mkdir -p "$msp/cacerts"
  cp "$dir/ca-cert.pem" "$msp/cacerts/ca.pem"
  {
    echo "NodeOUs:"
    echo "  Enable: true"
    for role in Client Peer Admin Orderer; do
      echo "  ${role}OUIdentifier:"
      echo "    Certificate: cacerts/ca.pem"
      echo "    OrganizationalUnitIdentifier: ${role,,}"
    done
  } >"$msp/config.yaml"
}

# register NAME TYPE SECRET : tell the CA about an identity, once.
register() {
  ca identity list --id "$1" -H "$dir/ca-admin" 2>/dev/null ||
    ca register --id.name "$1" --id.type "$2" --id.secret "$3" -H "$dir/ca-admin"
}

# enroll NAME FOLDER SECRET ARGS... : get a key and certificate for an identity.
enroll() {
  local name="$1" folder="$2" secret="$3"
  shift 3
  ca enroll -u "https://$name:$secret@localhost:$port" -M "$folder" -H "$dir/ca-admin" "$@"
  # A fixed key file name, so that other programs can find it.
  mv "$folder"/keystore/*_sk "$folder/keystore/key.pem"
}

for org in "${ORGS[@]}" orderer; do
  domain=$(org_domain "$org")
  dir="$NETWORK_DIR/organizations/$domain"
  port=$(org_ca_port "$org")
  # ".complete" is written last, so a half-made organisation is made again.
  [[ -f "$dir/.complete" ]] && continue
  echo "Creating identities for $org"

  password_var="${org^^}_CA_PASSWORD"
  # One secret for each identity (see network.sh).
  admin_var="${org^^}_ADMIN_SECRET"
  gateway_var="${org^^}_GATEWAY_SECRET"

  rm -rf "${dir:?}/msp" "${dir:?}/users" "${dir:?}/peer" "${dir:?}/orderer" "${dir:?}/ca-admin"
  ca enroll -u "https://admin:${!password_var}@localhost:$port" -H "$dir/ca-admin"

  # The organisation's public certificates, which go into the channel.
  write_msp_config "$dir/msp"
  mkdir -p "$dir/msp/tlscacerts"
  cp "$dir/ca-cert.pem" "$dir/msp/tlscacerts/ca.crt"

  # The node: a peer, or the orderer.
  if [[ $org == orderer ]]; then
    node=orderer host=$domain
  else
    node=peer host="peer0.$domain"
  fi
  node_var="${org^^}_${node^^}_SECRET"
  register "$host" "$node" "${!node_var}"
  enroll "$host" "$dir/$node/msp" "${!node_var}"
  write_msp_config "$dir/$node/msp"

  # The node's TLS certificate is valid for its container name and localhost.
  tls="$dir/$node/tls"
  enroll "$host" "$tls" "${!node_var}" --enrollment.profile tls --csr.hosts "$host" --csr.hosts localhost
  cp "$tls"/signcerts/*.pem "$tls/server.crt"
  cp "$tls/keystore/key.pem" "$tls/server.key"
  cp "$dir/ca-cert.pem" "$tls/ca.crt"

  # People and applications: the admin, and the client used by the gateway.
  register "admin@$domain" admin "${!admin_var}"
  enroll "admin@$domain" "$dir/users/Admin/msp" "${!admin_var}"
  write_msp_config "$dir/users/Admin/msp"
  if [[ $org != orderer ]]; then
    register "gateway@$domain" client "${!gateway_var}"
    enroll "gateway@$domain" "$dir/users/gateway/msp" "${!gateway_var}"
    write_msp_config "$dir/users/gateway/msp"
  fi

  touch "$dir/.complete"
done
