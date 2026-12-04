#!/usr/bin/env bash
# Record a symbolized native CLI profile for diagnosis, not timed comparison.
#
# usage: profile-cli.sh d51|d51-accident|c51|logo|fly [--engine samply|flamegraph]
#
# Engines:
#   samply     CPU-sample the binary directly under a PTY (default on macOS).
#              samply only samples its direct child, so the target runs under
#              scripts/samply-pty.py instead of inside `asciinema rec`, which
#              would profile the recorder instead of sl. Symbolizes with
#              analyze-samply.py and writes flamegraph.svg + summary.
#   flamegraph flamegraph-rs (perf on Linux; xctrace elsewhere). On macOS the
#              xctrace export has been observed to fail collapsing with
#              "Unpaired tag: frame"; prefer samply there. The direct-child
#              rule is samply-specific: perf and xctrace follow the whole fork
#              tree, so driving sl behind `asciinema rec` stays correct here.
#
# The evidence directory defaults to <skill>/evidence (git-ignored) and falls
# back to <repo>/target/profile-evidence when the skill tree is read-only. Set
# SL_PROFILE_EVIDENCE to redirect it.
set -euo pipefail

scenario="${1:?usage: profile-cli.sh d51|d51-accident|c51|logo|fly [--engine samply|flamegraph]}"
shift || true
engine="auto"
while [ $# -gt 0 ]; do
  case "$1" in
    --engine) engine="${2:?--engine needs samply|flamegraph}"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="$(cd "$skill_dir/../../.." && pwd)"
fixture="$repo_root/.agents/skills/verify-sl/fixtures/cars.txt"
binary="$repo_root/target/release/sl"

case "$(uname -s)" in
  Darwin) default_engine="samply" ;;
  *) default_engine="flamegraph" ;;
esac
[ "$engine" = "auto" ] && engine="$default_engine"

case "$scenario" in
  d51) flags="" ;;
  d51-accident) flags="--accident" ;;
  c51) flags="--c51" ;;
  logo) flags="--logo" ;;
  fly) flags="--fly" ;;
  *)
    echo "usage: profile-cli.sh d51|d51-accident|c51|logo|fly [--engine samply|flamegraph]" >&2
    exit 2
    ;;
esac
case "$engine" in
  samply|flamegraph) ;;
  *) echo "unknown engine: $engine (want samply|flamegraph)" >&2; exit 2 ;;
esac

command -v cargo >/dev/null || {
  echo "missing tool: cargo (run scripts/doctor.sh cli)" >&2
  exit 1
}
if [ "$engine" = "samply" ]; then
  command -v samply >/dev/null || { echo "missing tool: samply (run scripts/doctor.sh cli)" >&2; exit 1; }
  command -v python3 >/dev/null || { echo "missing tool: python3" >&2; exit 1; }
else
  for tool in asciinema flamegraph; do
    command -v "$tool" >/dev/null || {
      echo "missing tool: $tool (run scripts/doctor.sh cli; do not infer a profile)" >&2
      exit 1
    }
  done
fi

(
  cd "$repo_root"
  CARGO_PROFILE_RELEASE_DEBUG=true cargo build --release --manifest-path apps/sl/Cargo.toml
)

stamp="$(date +%Y%m%d-%H%M%S)"
evidence_root="${SL_PROFILE_EVIDENCE:-$skill_dir/evidence}"
evidence="$evidence_root/${stamp}-cli-${scenario}"
if ! mkdir -p "$evidence" 2>/dev/null && [ -z "${SL_PROFILE_EVIDENCE:-}" ]; then
  # Agent sandboxes sometimes mount the skill tree read-only; fall back to the
  # repo's git-ignored target/ directory instead of failing the run.
  evidence_root="$repo_root/target/profile-evidence"
  evidence="$evidence_root/${stamp}-cli-${scenario}"
  mkdir -p "$evidence" 2>/dev/null || {
    echo "cannot create evidence directory; set SL_PROFILE_EVIDENCE to a writable path" >&2
    exit 1
  }
  echo "note: $skill_dir/evidence is not writable; using $evidence_root" >&2
fi
if [ ! -d "$evidence" ]; then
  echo "cannot create evidence directory $evidence; set SL_PROFILE_EVIDENCE to a writable path" >&2
  exit 1
fi
run="$evidence/run.sh"
graph="$evidence/flamegraph.svg"
notes="$(git -C "$repo_root" rev-parse --short HEAD) cli:$scenario"

if [ "$engine" = "samply" ]; then
  # shellcheck disable=SC2086
  printf '%s\n' \
    "python3 $skill_dir/scripts/samply-pty.py --output-dir $evidence --profile $evidence/samply-profile.json --stdin $fixture -- $binary $flags" \
    "python3 $skill_dir/scripts/analyze-samply.py --profile $evidence/samply-profile.json --binary $binary --svg --running-svg --title \"sl $notes\"" \
    > "$evidence/command.txt"
  # shellcheck disable=SC2086
  python3 "$skill_dir/scripts/samply-pty.py" \
    --output-dir "$evidence" \
    --profile "$evidence/samply-profile.json" \
    --stdin "$fixture" \
    -- "$binary" $flags
  # shellcheck disable=SC2086
  python3 "$skill_dir/scripts/analyze-samply.py" \
    --profile "$evidence/samply-profile.json" \
    --binary "$binary" \
    --svg \
    --running-svg \
    --title "sl $notes" \
    | tee "$evidence/summary.txt"
else
  cast="$evidence/sl.cast"
  # Resolve the absolute path: xctrace/perf launchers may not inherit this
  # shell's PATH, and a bare "asciinema" then fails with "Path not found".
  asciinema_bin="$(command -v asciinema)"
  # shellcheck disable=SC2086
  printf '#!/usr/bin/env bash\ncat %q | %q %s\n' "$fixture" "$binary" "$flags" > "$run"
  chmod +x "$run"
  printf '%s\n' \
    "flamegraph --deterministic --notes \"$notes\" -o \"$graph\" -- $asciinema_bin rec -q --headless --output-format asciicast-v2 --window-size 80x24 --idle-time-limit 0.05 --overwrite -c \"$run\" \"$cast\"" \
    > "$evidence/command.txt"
  flamegraph \
    --deterministic \
    --notes "$notes" \
    -o "$graph" \
    -- \
    "$asciinema_bin" \
    rec \
    -q \
    --headless \
    --output-format asciicast-v2 \
    --window-size 80x24 \
    --idle-time-limit 0.05 \
    --overwrite \
    -c "$run" \
    "$cast" || {
      echo "flamegraph recording failed (on macOS the xctrace export often dies with" >&2
      echo "'Unpaired tag: frame' during collapsing); retry with --engine samply" >&2
      exit 1
    }
fi

echo "$evidence"
