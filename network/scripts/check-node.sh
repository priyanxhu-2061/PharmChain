#!/usr/bin/env bash
# Stops with advice unless "node" and "npm" are Linux programs and Node is at least 22.22, which
# the web pages in frontend/ need. The contract, the gateway and e2e/ use the same one.
# In WSL the Windows ones are on the PATH too, under /mnt/, and building with them
# fails in confusing ways. Called by deploy.sh, chaincode/package.sh and "app.sh test-ui".
set -euo pipefail

stop() {
  echo "$*" >&2
  echo "Install Node.js 22 inside Ubuntu, for example with nvm (https://github.com/nvm-sh/nvm):" >&2
  echo "open a new window after installing nvm, run 'nvm install 22', then try again." >&2
  exit 1
}

for program in node npm; do
  path=$(command -v "$program") || stop "$program was not found."
  # A link in a Linux folder can still lead to a Windows drive.
  for found in "$path" "$(readlink -f "$path")"; do
    [[ $found != /mnt/* ]] || stop "$program is at $found: a path under /mnt/ is a Windows installation."
  done
done

read -r platform version <<<"$(node -p 'process.platform + " " + process.versions.node')"
[[ $platform == linux ]] || stop "node is a Windows or other non-Linux build ($platform)."
IFS=. read -r major minor _ <<<"$version"
((major > 22 || (major == 22 && minor >= 22))) || stop "node $version is too old: 22.22 or newer is needed."
