#!/usr/bin/env bash
# Downloads the pinned Fabric tools and images. Safe to run again.
set -euo pipefail

FABRIC_VERSION=2.5.17
CA_VERSION=1.5.24
cd "$(dirname "${BASH_SOURCE[0]}")"

case "$(uname -m)" in
  x86_64) arch=amd64 ;;
  aarch64 | arm64) arch=arm64 ;;
  *) echo "unsupported processor: $(uname -m)" >&2; exit 1 ;;
esac

# SHA-256 of each release archive, so that a changed or damaged download is never unpacked.
declare -A SHA256=(
  [hyperledger-fabric-linux-amd64-2.5.17.tar.gz]=a02488a6c08992f841f0b100c3654fb71f234a9daff67a3bb476fa3b6d59221c
  [hyperledger-fabric-linux-arm64-2.5.17.tar.gz]=56d56e1942346b49dd8f84e70bf62dbeb43403e5a5d90e9026069686d366ca4d
  [hyperledger-fabric-ca-linux-amd64-1.5.24.tar.gz]=bba5ccef9bbae6895496636688903d0e8f8965f1ef9c337f64e6014bf255f426
  [hyperledger-fabric-ca-linux-arm64-1.5.24.tar.gz]=ce5ae8bf85f5127bf4f357e8486378cf61f11d14e11fe4e287b5964ee95945a8
)

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# download REPO VERSION FILE FOLDER... : unpack those folders of a release here.
download() {
  local url="https://github.com/hyperledger/$1/releases/download/v$2/$3"
  echo "Downloading $url"
  curl --fail --location --silent --show-error --retry 3 -o "$tmp/$3" "$url"
  echo "${SHA256[$3]}  $tmp/$3" | sha256sum --check --status ||
    { echo "Wrong SHA-256 for $3: nothing was unpacked." >&2; exit 1; }
  tar -xzf "$tmp/$3" "${@:4}"
}

# has_version COMMAND VERSION [ARGUMENT] : is that exact tool already installed?
has_version() {
  [[ -x "bin/$1" ]] && "bin/$1" "${3-version}" 2>/dev/null | grep -qF "Version: v$2"
}

# Every program the scripts use. If one is missing, its whole archive is unpacked again.
# "osnadmin" and "discover" cannot report a version, so only their presence is checked.
fabric_installed() {
  has_version peer "$FABRIC_VERSION" && has_version configtxgen "$FABRIC_VERSION" -version &&
    [[ -x bin/osnadmin && -x bin/discover && -f config/core.yaml ]]
}

fabric_installed ||
  download fabric "$FABRIC_VERSION" "hyperledger-fabric-linux-$arch-$FABRIC_VERSION.tar.gz" bin config
has_version fabric-ca-client "$CA_VERSION" ||
  download fabric-ca "$CA_VERSION" "hyperledger-fabric-ca-linux-$arch-$CA_VERSION.tar.gz" bin

for image in "fabric-peer:$FABRIC_VERSION" "fabric-orderer:$FABRIC_VERSION" "fabric-ca:$CA_VERSION"; do
  docker image inspect "hyperledger/$image" >/dev/null 2>&1 || docker pull "hyperledger/$image"
done
# The base image of the contract. Only its minor version is pinned.
docker image inspect hyperledger/fabric-nodeenv:2.5 >/dev/null 2>&1 || docker pull hyperledger/fabric-nodeenv:2.5

echo "Fabric $FABRIC_VERSION and Fabric CA $CA_VERSION are ready."
