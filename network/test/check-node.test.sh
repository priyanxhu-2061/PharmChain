#!/usr/bin/env bash
# Tests scripts/check-node.sh with fake "node" and "npm" programs. Needs no network.
set -euo pipefail

check="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/scripts/check-node.sh"
bash=$(command -v bash)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# fake FOLDER PLATFORM VERSION : a folder whose node reports these, with an npm.
fake() {
  mkdir -p "$tmp/$1"
  printf '#!%s\necho "%s %s"\n' "$bash" "$2" "$3" >"$tmp/$1/node"
  printf '#!%s\n' "$bash" >"$tmp/$1/npm"
  chmod +x "$tmp/$1/node" "$tmp/$1/npm"
  ln -s "$(command -v readlink)" "$tmp/$1/readlink"
}

# expect pass|fail PATH TEXT : run the check with that PATH; TEXT must be in its output.
expect() {
  local out result=pass
  out=$(PATH="$2" "$bash" "$check" 2>&1) || result=fail
  if [[ $result != "$1" || $out != *"$3"* ]]; then
    echo "FAIL: PATH=$2: expected $1 mentioning '$3', got $result: $out" >&2
    exit 1
  fi
}

fake good linux 22.22.0
fake newer linux 24.1.0
fake old linux 22.21.9
fake ancient linux 18.20.0
fake windows win32 22.22.0
mkdir "$tmp/empty" "$tmp/node-only" "$tmp/linked" "$tmp/linked-npm"
ln -s "$tmp/good/node" "$tmp/node-only/node"

expect pass "$tmp/good" ""
expect pass "$tmp/newer" ""
expect fail "$tmp/old" "node 22.21.9 is too old: 22.22 or newer"
expect fail "$tmp/ancient" "nvm install 22"
expect fail "$tmp/windows" "Windows"
expect fail "$tmp/empty" "node was not found"
expect fail "$tmp/node-only:$tmp/empty" "npm was not found"

# A path under /mnt/ is a Windows drive in WSL. "/mnt/.." reaches the temporary folder
# through such a path without writing anything under /mnt.
expect fail "/mnt/..$tmp/good" "/mnt/"
ln -s "$tmp/good/node" "$tmp/linked-npm/node"
ln -s "$tmp/good/readlink" "$tmp/linked-npm/readlink"
expect fail "$tmp/linked-npm:/mnt/..$tmp/good" "npm is at /mnt/"
# A Linux-looking link that leads to /mnt/ is refused too.
ln -s "/mnt/..$tmp/good/node" "$tmp/linked/node"
ln -s "$tmp/good/npm" "$tmp/linked/npm"
printf '#!%s\necho "/mnt/c/nodejs/node"\n' "$bash" >"$tmp/linked/readlink"
chmod +x "$tmp/linked/readlink"
expect fail "$tmp/linked" "/mnt/c/nodejs/node"

echo "PASS: check-node.sh"
