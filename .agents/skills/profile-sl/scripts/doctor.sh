#!/usr/bin/env bash
# Check whether a native or web profiling surface is ready to drive.
set -u

surface="${1:-all}"
skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="$(cd "$skill_dir/../../.." && pwd)"
fail=0

report() {
  if [ "$2" = "ok" ]; then
    echo "OK   $1"
  else
    echo "FAIL $1"
    fail=1
  fi
}

case "$surface" in
  cli|web|all) ;;
  *)
    echo "usage: doctor.sh cli|web|all" >&2
    exit 2
    ;;
esac

if [ "$surface" = "cli" ] || [ "$surface" = "all" ]; then
  command -v cargo >/dev/null && report "cargo installed" ok || report "cargo missing" fail
  command -v python3 >/dev/null && report "python3 installed" ok \
    || report "python3 missing -> required by samply-pty.py and analyze-samply.py" fail
  if [ "$(uname -s)" = "Darwin" ]; then
    # macOS default engine is samply; the xctrace/flamegraph export path has
    # been observed to fail collapsing ("Unpaired tag: frame").
    command -v samply >/dev/null && report "samply installed (macOS default engine)" ok \
      || report "samply missing -> brew install samply (macOS default profiling engine)" fail
    command -v atos >/dev/null && report "atos installed (profile symbolication)" ok \
      || report "atos missing -> install Xcode command line tools" fail
    command -v flamegraph >/dev/null && \
      report "flamegraph installed (opt-in --engine flamegraph; xctrace collapse is unreliable on macOS)" ok
  else
    command -v flamegraph >/dev/null && report "flamegraph installed" ok \
      || report "flamegraph missing -> cargo install flamegraph (Linux default engine)" fail
    command -v samply >/dev/null && report "samply installed" ok
  fi
  # "samply installed" does not mean "samply can sample". Two distinct failures
  # matter: (1) the probe binary is system-signed -- macOS refuses
  # DYLD_INSERT_LIBRARIES into /bin/sh and system python, so samply dies with
  # "Could not obtain the root task"; the probe must be a locally compiled
  # busy loop; (2) agent sandboxes that restrict process control make macOS
  # task sampling fail with "Unknown(1100)" (and `sample` says "try running
  # with sudo"). Probe with a compiled busy loop so both surface here instead
  # of mid-capture, and classify the failure from samply's stderr.
  if command -v samply >/dev/null; then
    probe_dir="$(mktemp -d "${TMPDIR:-/tmp}/samply-doctor.XXXXXX")"
    probe_cmd=""
    if command -v cc >/dev/null &&
      printf '%s\n' 'int main(void){volatile long i=0;for(long n=0;n<80000000;n++)i+=n;return i==42;}' \
        > "$probe_dir/busy.c" &&
      cc -O0 -o "$probe_dir/busy" "$probe_dir/busy.c" >/dev/null 2>&1; then
      probe_cmd="$probe_dir/busy"
    fi
    if [ -z "$probe_cmd" ]; then
      report "cannot build samply probe -> install C/C++ toolchain (cc); samply needs a locally compiled probe binary" fail
    elif ! samply record --save-only --rate 100 --duration 1 -o "$probe_dir/probe.json" -- \
        "$probe_cmd" >/dev/null 2>"$probe_dir/samply.err"; then
      if grep -qiE 'root task|signed|DYLD' "$probe_dir/samply.err" 2>/dev/null; then
        report "samply rejected the probe binary as system-signed -> rerun with a local compiler available; this is not a sandbox block" fail
      else
        report "samply cannot sample here -> sampling blocked (in an agent sandbox, rerun doctor and the profiling commands outside it)" fail
      fi
    elif python3 -c 'import gzip, json, sys
p = sys.argv[1]
opener = gzip.open if p.endswith(".gz") else open
with opener(p, "rt") as f:
    d = json.load(f)
samples = (d["threads"][0].get("samples") or {}) if d.get("threads") else {}
sys.exit(0 if samples.get("length", 0) > 0 else 1)' "$probe_dir/probe.json" >/dev/null 2>&1; then
      report "samply can sample processes in this environment" ok
    else
      report "samply ran but captured no samples -> inspect the probe output; this is not necessarily a block" fail
    fi
    [ -n "$probe_dir" ] && rm -rf "$probe_dir"
  fi

  command -v asciinema >/dev/null && report "asciinema installed" ok \
    || report "asciinema missing -> install it for the flamegraph engine and verify-sl recordings" fail
  if [ -x "$repo_root/target/release/sl" ]; then
    if version=$("$repo_root/target/release/sl" -V 2>/dev/null); then
      report "release sl is executable ($version)" ok
    else
      report "release sl fails to run -> rebuild it" fail
    fi
  else
    report "release sl missing -> CARGO_PROFILE_RELEASE_DEBUG=true cargo build --release --manifest-path apps/sl/Cargo.toml" fail
  fi
fi

if [ "$surface" = "web" ] || [ "$surface" = "all" ]; then
  command -v bun >/dev/null && report "bun installed" ok || report "bun missing" fail
  [ -d "$repo_root/apps/page/lib" ] && report "page production build present" ok \
    || report "page build missing -> bun run build:page" fail
  [ -d "$repo_root/libraries/websl-blood/pkg" ] && report "websl-blood package present" ok \
    || report "websl-blood package missing -> bun run build:websl" fail
  if (cd "$repo_root/apps/page" && bun -e 'await import("playwright")' >/dev/null 2>&1); then
    report "Playwright package present" ok
  else
    report "Playwright package missing -> bun install" fail
  fi
fi

exit "$fail"
