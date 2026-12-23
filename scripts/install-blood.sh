#!/usr/bin/env bash
# Install the pinned Blood toolchain used by the CI native builds.
#
# Usage: scripts/install-blood.sh [install-dir]
#
# The default install dir is $HOME/.local/blood, which the libsl-blood build
# script discovers on its own. Existing installations must match the pinned release.
set -euo pipefail

blood_version=0.0.19
dest="${1:-${BLOOD_INSTALL_DIR:-$HOME/.local/blood}}"
while [[ "$dest" != / && "$dest" == */ ]]; do
  dest="${dest%/}"
done

matches_version() {
  local version
  version="$("$1" --version)" || return 1
  grep -Eq "^blood ${blood_version//./\\.}([[:space:]]|$)" <<< "$version"
}

if [ -e "$dest" ] || [ -L "$dest" ]; then
  if [ -x "$dest/blood" ] && [ -s "$dest/std-store/sysroot.k2" ] &&
    matches_version "$dest/blood"; then
    echo "Blood $blood_version already installed at $dest"
    exit 0
  fi
  echo "Refusing to overwrite an incomplete or different Blood installation at $dest" >&2
  exit 1
fi

case "$(uname -s):$(uname -m)" in
  Linux:x86_64)
    host=linux-x86_64
    checksum=1ed9c1a22f26a5de04901a0cd2ac4e5dc86fc74dc1151231d30cc01f88a1b9c8
    ;;
  Linux:aarch64 | Linux:arm64)
    host=linux-arm64
    checksum=248d179c4d42c238a05ab8508b5de2c9ee32782290532274e8056393e46d1e90
    ;;
  Darwin:arm64)
    host=macos-arm64
    checksum=7cbb55dae59d7224e2d1fb1c6a204a4d360105c258f7a8a0e463637ced922128
    ;;
  *)
    echo "unsupported platform: $(uname -s)/$(uname -m)" >&2
    exit 1
    ;;
esac

base="https://github.com/anomalyco/blood/releases/download/v${blood_version}"
archive="blood-${blood_version}-${host}.tar.gz"
# Stage next to the destination so publishing is a rename on the same filesystem.
mkdir -p "$(dirname "$dest")"
tmp="$(mktemp -d "${dest}.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

fetch() {
  if command -v curl >/dev/null 2>&1; then
    curl --fail --location --show-error --connect-timeout 15 --max-time 180 --retry 2 -o "$2" "$1"
  else
    wget --timeout=30 --tries=2 -O "$2" "$1"
  fi
}

echo "Downloading Blood $blood_version for $host"
fetch "$base/$archive" "$tmp/$archive"
expected="$checksum  $archive"
if command -v sha256sum >/dev/null 2>&1; then
  (cd "$tmp" && echo "$expected" | sha256sum -c -)
else
  (cd "$tmp" && echo "$expected" | shasum -a 256 -c -)
fi

mkdir "$tmp/install"
tar xzf "$tmp/$archive" -C "$tmp/install"
test -s "$tmp/install/std-store/sysroot.k2"
matches_version "$tmp/install/blood"
mv "$tmp/install" "$dest"
echo "Blood installed at $dest"
