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

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# download REPO VERSION FILE FOLDER... : unpack those folders of a release here.
download() {
  local url="https://github.com/hyperledger/$1/releases/download/v$2/$3"
  echo "Downloading $url"
  curl --fail --location --silent --show-error --retry 3 -o "$tmp/$3" "$url"
  tar -xzf "$tmp/$3" "${@:4}"
}

# has_version COMMAND VERSION : is that exact tool already installed?
has_version() {
  [[ -x "bin/$1" ]] && "bin/$1" version 2>/dev/null | grep -qF "Version: v$2"
}

has_version peer "$FABRIC_VERSION" && [[ -f config/core.yaml ]] ||
  download fabric "$FABRIC_VERSION" "hyperledger-fabric-linux-$arch-$FABRIC_VERSION.tar.gz" bin config
has_version fabric-ca-client "$CA_VERSION" ||
  download fabric-ca "$CA_VERSION" "hyperledger-fabric-ca-linux-$arch-$CA_VERSION.tar.gz" bin

for image in "fabric-peer:$FABRIC_VERSION" "fabric-orderer:$FABRIC_VERSION" "fabric-ca:$CA_VERSION"; do
  docker image inspect "hyperledger/$image" >/dev/null 2>&1 || docker pull "hyperledger/$image"
done
# The base image of the contract. Only its minor version is pinned.
docker image inspect hyperledger/fabric-nodeenv:2.5 >/dev/null 2>&1 || docker pull hyperledger/fabric-nodeenv:2.5

echo "Fabric $FABRIC_VERSION and Fabric CA $CA_VERSION are ready."
