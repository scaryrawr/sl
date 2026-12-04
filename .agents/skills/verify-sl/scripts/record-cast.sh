#!/usr/bin/env bash
# Record one sl CLI run into an asciinema cast for frame/invariant analysis.
#
# Usage: record-cast.sh <scenario> [--term cols:rows]
# Scenarios: d51 | d51-accident | c51 | logo | fly
#
# run.sl pipes fixtures/cars.txt into the binary, so car labels always come
# from the fixture (deterministic) instead of the current directory listing.
# Prints the created evidence directory (contains run.sl, sl.cast) on stdout.
# Evidence defaults to <skill>/evidence and falls back to the repo's
# git-ignored target/verify-evidence when the skill tree is read-only; set
# SL_VERIFY_EVIDENCE to override.
set -euo pipefail
scenario="${1:?usage: record-cast.sh <scenario> [--term cols:rows]}"
shift || true
term="80x24"
while [ $# -gt 0 ]; do
  case "$1" in
    --term) term="$2"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
case "$scenario" in
  d51) flags="" ;;
  d51-accident) flags="--accident" ;;
  c51) flags="--c51" ;;
  logo) flags="--logo" ;;
  fly) flags="--fly" ;;
  *) echo "unknown scenario: $scenario" >&2; exit 2 ;;
esac
command -v asciinema >/dev/null || { echo "missing tool: asciinema (see SKILL.md Launch)" >&2; exit 1; }
skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="$(cd "$skill_dir/../../.." && pwd)"
binary="$repo_root/target/release/sl"
if [ ! -x "$binary" ]; then
  echo "building sl (release)..." >&2
  (cd "$repo_root" && cargo build --release --manifest-path apps/sl/Cargo.toml >&2)
fi
evidence_root="${SL_VERIFY_EVIDENCE:-$skill_dir/evidence}"
evidence_dir="$evidence_root/$(date +%Y%m%d-%H%M%S)-$scenario"
if ! mkdir -p "$evidence_dir" 2>/dev/null && [ -z "${SL_VERIFY_EVIDENCE:-}" ]; then
  # Agent sandboxes sometimes mount the skill tree read-only; fall back to the
  # repo's git-ignored target/ directory instead of failing the run.
  evidence_dir="$repo_root/target/verify-evidence/$(date +%Y%m%d-%H%M%S)-$scenario"
  mkdir -p "$evidence_dir" 2>/dev/null || {
    echo "cannot create evidence directory; set SL_VERIFY_EVIDENCE to a writable path" >&2
    exit 1
  }
  echo "note: $skill_dir/evidence is not writable; using $repo_root/target/verify-evidence" >&2
fi
if [ ! -d "$evidence_dir" ]; then
  echo "cannot create evidence directory $evidence_dir; set SL_VERIFY_EVIDENCE to a writable path" >&2
  exit 1
fi
printf '#!/bin/sh\ncat "%s" | "%s" %s\n' "$skill_dir/fixtures/cars.txt" "$binary" "$flags" > "$evidence_dir/run.sl"
chmod +x "$evidence_dir/run.sl"
asciinema rec -q --headless --output-format asciicast-v2 --window-size "$term" --idle-time-limit 0.05 --overwrite \
  -c "$evidence_dir/run.sl" "$evidence_dir/sl.cast"
# A cast can look successful while sl died instantly: in sandboxes that block
# terminal control, sl exits with PermissionDenied after ~0.5s. Fail loudly on
# a non-zero recorded exit code instead of handing back a bad recording.
if ! python3 - "$evidence_dir/sl.cast" <<'GUARD_EOF'
import json
import sys

path = sys.argv[1]
code = 0
bad_exit = None
tail = []
with open(path) as f:
    f.readline()
    for line in f:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if len(ev) >= 3 and ev[1] == "o":
            tail.append(ev[2])
        elif len(ev) >= 3 and ev[1] == "x":
            try:
                code = int(ev[2])
            except (TypeError, ValueError):
                bad_exit = ev[2]
if code != 0 or bad_exit is not None:
    out = "".join(tail)
    if bad_exit is not None:
        print(f"record-cast: recorded exit event has a non-numeric value {bad_exit!r}",
              file=sys.stderr)
    else:
        print(f"record-cast: recorded command exited with {code}", file=sys.stderr)
    print(f"output tail: {out[-240:]}", file=sys.stderr)
    if "PermissionDenied" in out or "Operation not permitted" in out:
        print("hint: the sandbox is blocking sl's terminal control; rerun outside the sandbox",
              file=sys.stderr)
    sys.exit(1)
GUARD_EOF
then
  exit 1
fi
echo "$evidence_dir"
