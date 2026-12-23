#!/usr/bin/env bash
# Tests and builds the contract, and stages what goes into its image in build/image.
# Writes the code's version to build/version. Called by network/scripts/deploy.sh.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
connection=${1:?usage: package.sh CONNECTION_TEMPLATE}
bash ../network/scripts/check-node.sh

npm ci --no-audit --no-fund
npm test

# Old output is removed, so that a deleted source file cannot stay in the image.
rm -rf dist build/image
npm run build
mkdir -p build/image
cp -r dist package.json package-lock.json build/image/
# Production dependencies only, installed here because Docker downloads nothing.
(cd build/image && npm ci --omit=dev --no-audit --no-fund)

# With chaincode as a service, the Fabric package holds only an address. The code's
# hash is therefore the version, so that approving a version means approving this code.
# The version names the code an organisation approved; Fabric does not check what the
# container really runs.
# It covers our compiled files, the exact dependency versions, in a fixed order, and the
# template of the address file.
{
  (cd build/image && find dist package-lock.json -type f | LC_ALL=C sort | xargs sha256sum)
  echo "$connection"
} | sha256sum | cut -c1-12 >build/version
echo "Contract version $(cat build/version)"
