#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
# The bind-mounted checkout may be owned by a different host user.
git config --global --add safe.directory "$PWD"
nix profile add .#dev-tools
export PATH="$HOME/.nix-profile/bin:$PATH"
bun install --frozen-lockfile
bun run setup