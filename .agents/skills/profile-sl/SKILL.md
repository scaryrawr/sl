---
name: profile-sl
description:
  'Analyze sl runtime performance and find evidence-backed improvements on the CLI/TUI, Blood renderer, Blood WASM
  bridge, and Preact demo. Use when investigating a slow train animation, CPU or frame-time regressions, flamegraphs,
  samply profiles, browser long tasks, benchmark comparisons, or optimization work.'
---

# Profile sl

Profile the shipped behavior before proposing an optimization. Separate **finding the limiter** from **proving a
speedup**: flamegraphs, samply, Chrome traces, and code inspection locate a candidate hot path; repeated, fixed
measurements without a sampling profiler decide whether a change wins.

Always run from the repository root. Evidence defaults to `.agents/skills/profile-sl/evidence/` (git-ignored); the
helper falls back to the git-ignored `target/profile-evidence/` when the skill tree is read-only.

## Pick the workload

Choose the smallest workload that contains the suspected cost, then repeat on the user-facing surface that contains the
whole path.

| Surface              | What it exercises                                                                                   | Primary metric                                                                   | Guard                                            |
| -------------------- | --------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- | ------------------------------------------------ |
| Blood renderer       | one `Train::render` call on a D51, C51, or logo train into a deterministic in-memory `RenderTarget` | render calls/second or CPU time per fixed number of frames                       | same emitted draw operations and complete output |
| CLI                  | optimized `target/release/sl` in a fixed 80x24 PTY                                                  | CPU time per complete traversal; output correctness                              | invoke `verify-sl` for the matching scenario     |
| WASM/native boundary | the TypeScript adapter converts labels once; rendering crosses the Blood C ABI boundary             | browser callback cost and allocation/GC behavior                                 | same frames and labels                           |
| Web demo             | production-built `/sl/embed.html` under normal browser time                                         | animation callback p50/p95, frame interval p50/p95, and long-task count/duration | `verify-sl` plus no page errors                  |

Piped stdin labels beat `--files`: `cars_receiver` checks `!stdin.is_terminal()` first, so when stdin is a pipe or
`/dev/null`, lines become car labels and `--files` is a no-op. `profile-cli.sh` and `samply-pty.py` always redirect
stdin, so their workloads never see a terminal stdin: pass `--stdin` with the six-label fixture in
`.agents/skills/verify-sl/fixtures/cars.txt` for passenger-car formatting or bridge cost, and omit `--stdin` (stdin is
`/dev/null`, so no lines arrive) for the deterministic empty-car run. Only an interactive TTY run needs `--files`. For
the core renderer, hold train type, option flags, screen size, `x`, and car count constant. Do not benchmark smoke
across unrelated initial states: reset each `Train` and advance it through the same sequence on both sides.

## Start with a measurement card

Write these before changing code:

- **Claim:** the end-user sentence to prove, including metric and workload.
- **Baseline/candidate:** exact Git refs and build commands.
- **Workload:** scenario, terminal/browser dimensions, input, sample duration, and runs.
- **Metric and guard:** one primary number plus correctness, output-size, or memory cost.
- **Keep bar:** an effect larger than the unchanged A/A variation on p50 **and** p95. Pre-register it; do not choose it
  after seeing results.
- **Leash:** one suspected limiter and one change at a time. Stop if the instrument cannot confirm that the work
  happened or the effect stays inside the noise floor.

Record the host from `uname -srm`, load from `uptime`, and available cores (`sysctl -n hw.logicalcpu` on macOS or
`nproc` on Linux; sandboxes can make `sysctl` fail with EPERM, where `system_profiler SPHardwareDataType` is the macOS
fallback). Do not stop unrelated processes. If load is changing, report it and interleave baseline/candidate runs rather
than treating a single low-noise sample as representative.

## Build

Profile optimized code with debug symbols available, never a debug binary:

```bash
CARGO_PROFILE_RELEASE_DEBUG=true cargo build --release --manifest-path apps/sl/Cargo.toml
bun install
bun run build:websl
bun run build:page
```

`bun install` is for an existing, dependency-missing checkout; do not change dependency manifests for profiling. Obtain
the required approval if this environment requires network access before running a download.

`CARGO_PROFILE_RELEASE_DEBUG=true` adds symbols without committing a profiling setting. The current workspace emits a
warning that `[profile.release]` in `apps/sl/Cargo.toml` is ignored for non-root packages. The measured baseline
therefore uses Cargo's root workspace release defaults, not that member's `lto = true` setting. Treat moving the profile
to the virtual workspace as a separate, pre-registered optimization; do not tune one side implicitly. Rebuild both sides
from clean or identically configured targets because a stale `target/release/sl` invalidates a comparison.

Run `.agents/skills/profile-sl/scripts/doctor.sh cli` for native tooling or
`.agents/skills/profile-sl/scripts/doctor.sh web` for browser tooling. Missing profiler support is a prerequisite, not a
reason to infer a result. The `cli` check also probes that samply can actually sample processes (a bounded ~1s busy-loop
capture), because "installed" and "able to sample here" are different failures; see the sampling-block note under Native
CPU.

## Find the limiter

Run a profiler on a separate diagnostic run. Do not report timings collected while profiling.

### Native CPU

Capture a deterministic D51 traversal with the skill helper, which picks the engine per platform (`samply` on macOS,
`flamegraph` elsewhere) and can be overridden with `--engine samply|flamegraph`:

```bash
.agents/skills/profile-sl/scripts/profile-cli.sh d51
```

The available cases are `d51`, `d51-accident`, `c51`, `logo`, and `fly`. The evidence directory defaults to
`<skill>/evidence/` (git-ignored). When the skill tree is mounted read-only, as agent sandboxes often do, the helper
falls back to the git-ignored `target/profile-evidence/` and says so; set `SL_PROFILE_EVIDENCE=/writable/path` to
override either default. The helper's last stdout line is the evidence directory it used. The run is diagnostic because
recorder and profiler overhead are inside it.

The macOS/default `samply` engine keeps `command.txt`, `samply-profile.json`, `ptyout.bin` (raw terminal bytes proving
the frames rendered), `collapsed-symbolized.txt`, `flamegraph.svg`, `flamegraph-running.svg` (the pacing-wait branch
removed), and `summary.txt` together. It records the binary under `scripts/samply-pty.py` instead of inside
`asciinema rec`, then symbolizes and summarizes with `scripts/analyze-samply.py`. On Linux the recorder enables samply
presymbolication (it probes for `--presymbolicate` / `--unstable-presymbolicate` per installed version) and the analyzer
reads the resulting `.syms.json` sidecar; without it, Linux captures stay address-only. Do not profile `sl` through
`asciinema rec` directly: samply only samples the process it spawns, so `samply record asciinema rec -c '...'` profiles
the recorder, not `sl`. The `flamegraph` engine (`flamegraph-rs/flamegraph`, `perf` on Linux) keeps `command.txt`,
`run.sl` (the exact command driven), `sl.cast`, and `flamegraph.svg` together; on macOS its `xctrace` export has been
observed to fail collapsing with `Unpaired tag: frame`, so use `--engine samply` there. Linux builds with lld may
require `-C link-arg=-Wl,--no-rosegment` for accurate stacks.

Sampling can be installed yet blocked, and two different failures look similar at a glance:

- **System-signed probe (not a block):** samply siphons the mach task port through `DYLD_INSERT_LIBRARIES`, which macOS
  refuses for system-signed binaries. Probing with `/bin/sh` or system python fails with
  `Could not obtain the root task` and a note about signed executables. The probe target must be locally compiled (`cc`
  output, `cargo install`/Homebrew binaries, and this repo's `target/release/sl` are fine).
- **Sandbox block (real):** agent sandboxes that restrict process control make macOS task sampling fail with
  `Encountered an error during profiling: Unknown(1100)`; the built-in `sample` refuses with "cannot examine process ...
  try running with sudo", and even `nice()` can fail. The profiler's stderr goes to the PTY, so the cause lands at the
  tail of `ptyout.bin` instead of the terminal (`samply-pty.py` prints that tail on failure).

Confirm with a bounded probe against a compiled busy loop before blaming the workload:

```bash
probe_dir="$(mktemp -d)"
printf '%s\n' 'int main(void){volatile long i=0;for(long n=0;n<80000000;n++)i+=n;return i==42;}' > "$probe_dir/busy.c"
cc -O0 -o "$probe_dir/busy" "$probe_dir/busy.c"
samply record --save-only --rate 100 --duration 1 -o "$probe_dir/probe.json" -- "$probe_dir/busy"
rm -rf "$probe_dir"
```

A `root task`/signed failure means the probe binary choice is wrong, not the environment. If a compiled probe fails with
`Unknown(1100)` inside a sandbox, rerun the doctor and the profiling commands outside it; the block is the environment,
not `sl`. Only call profiler support missing when sampling still fails unsandboxed, and never infer a profile either
way. The same sandboxes usually block `sl` itself: the binary exits immediately with
`Error: Io(Os { code: 1, kind: PermissionDenied, ... })` before rendering anything, so every CLI capture path here,
including `verify-sl`'s recordings, must run unsandboxed too.

For an interactive Samply run of another command, record it as the profiler's direct child under the PTY supervisor and
then analyze the profile:

```bash
python3 .agents/skills/profile-sl/scripts/samply-pty.py \
  --output-dir .agents/skills/profile-sl/evidence/manual \
  --profile .agents/skills/profile-sl/evidence/manual/p.json \
  --stdin .agents/skills/verify-sl/fixtures/cars.txt -- target/release/sl
python3 .agents/skills/profile-sl/scripts/analyze-samply.py \
  --profile .agents/skills/profile-sl/evidence/manual/p.json \
  --binary target/release/sl --svg --running-svg
```

`analyze-samply.py` resolves the profiled binary's raw-address frames with `atos` plus a legacy-mangling decoder, falls
back to a samply presymbolication sidecar (`.syms.json`) when one is present, labels every other library's hex frames
`library!0xoffset` so offsets from different libraries cannot alias, and applies each sample row's `weight` — samply
coalesces identical stacks, so the row count is not the sample count. It prints self/total tables for all threads plus a
running-only view that excludes the deliberate `crossterm::event::poll` pacing wait (`--exclude-running` overrides the
substring), writes `collapsed-symbolized.txt`, and renders `flamegraph.svg` with `--svg` (`--running-svg` adds
`flamegraph-running.svg` with the pacing branch removed). `atos` labels an address with the nearest preceding symbol, so
frames between symbols inside the binary can be mislabeled; report those as approximate. Samply samples wall time, so
the pacing wait shows up as its own branch; read hotspots from the running-only view.

Samply stores native offsets relative to their owning library, and the analyzer resolves only the profiled binary's
frames. An earlier version of this skill resolved every hex frame against `sl` and mislabeled system frames; the old
"mislabeled signatures" (`clap_builder::parser::parser` at the root of every stack, a `...::arg_matches` leaf under
`crossterm::event::poll`, `std::sync::mpmc::zero` under `Write::flush`) were that bug, not atos artifacts. In current
D51 profiles the stack root is dyld's entry stub (`dyld!0x...`), the pacing-wait leaf under `poll_impl` is the blocking
poll syscall, and the syscall leaf under `Write::flush`/`bufwriter` is `write` — both as `libsystem_kernel.dylib!0x...`.
Offset values shift between builds and OS versions, so re-verify by parent frame before reusing a signature; attribute a
`library!0x...` leaf by its parent frame (a leaf under `Write::flush` is a terminal write), never as a named function.
The names channel's `try_recv` still shows up as `std::sync::mpmc::list` under `sl::main`.

Interpret the profile against the source:

- `main.rs` spends the remainder of its 40 ms frame budget waiting in `crossterm::event::poll`: since the 2026-12-16
  pacing fix the wait excludes per-frame work (frame period is `max(FRAME_DELAY, work)`; before the fix it was
  `FRAME_DELAY + work`, a defect recorded in
  `.agents/skills/profile-sl/evidence/20261215-221957-cli-d51/pacing-results.md`). Samply samples wall time, so the wait
  still shows up as a large `poll` branch (about 99% of weighted samples in a D51 traversal profile); read hotspots from
  the analyzer's running-only view or exclude the branch. A slow traversal wall clock can therefore be pacing or I/O,
  not excessive renderer CPU. Use CPU time and an off-CPU/timeline view for that question.
- Check capture density before trusting percentages: divide the printed `samples` — the sum of row weights, because
  samply coalesces identical stacks — by the expected run duration (the number of frames times 40 ms, or the command's
  own runtime). A 339-frame D51 run collected 15181 weighted samples against a requested 1000 Hz (~1100 Hz effective);
  its running-only view held only 153 weighted samples, so the running tables are directional. State the effective rate
  in the report and rerun before deciding on anything that needs precision. Counting `CSI ?2026h`
  (BeginSynchronizedUpdate) occurrences in `ptyout.bin` doubles as a frame-count and correctness guard.
- `TerminalRenderer::draw_str` queues cursor movement plus bytes; `stdout.flush()` is the terminal I/O boundary. Do not
  optimize sprite computation while the wide frame is actually flush time.
- The Blood renderer's `add_train` visits every sprite row and every visible car. `print_car` formats labels; `mvaddstr`
  clips Unicode display width; smoke advances separately. Attribute a hot frame to the function and branch, not merely
  to the renderer boundary.
- The train only examines a visible subset of cars, but a large `names` list still determines offscreen geometry and, in
  the web bridge, JavaScript strings are copied in `names_from_array` for every call. Hold car count constant when
  comparing.

For memory or allocation suspicion, inspect frame construction and bridge conversions first, then use a platform
allocator or heap profile only after repeated CPU timings show a relevant limiter.

### Web callback and browser work

Use the real production build at fixed 1280x900 and normal animation time:

```bash
bun .agents/skills/profile-sl/scripts/profile-web.mjs embed --runs 7 --sample-ms 5000
```

This helper wraps the real `requestAnimationFrame` callback before the shipped bundle loads, records callback duration
and interval in the page, observes long tasks, and saves raw per-run JSON. It proves that frames rendered and that the
animation callback ran. Its wrapper overhead is small and identical on both sides, but still report the metric as
instrumented callback cost rather than whole-browser time. It does **not** use the verification skill's pumped clock;
that harness proves frames but intentionally removes timing.

Use Chromium Performance/trace tooling when a wide callback needs finer attribution. Distinguish:

1. Rust/WASM work inside `Train::render` for the selected train style.
2. JavaScript conversion and `Display` callback crossings.
3. `Array.from(row.textContent)`, `textContent` replacement, layout, and paint.
4. The deliberate 60 ms `setTimeout` plus `requestAnimationFrame` pacing.

The web display callback currently mutates each affected row immediately, often from many `draw_str` calls in one frame.
A large `Display`/WASM sample alone does not prove that DOM updates or paint are the limiter. Require trace or callback
evidence before proposing a JS/WASM boundary rewrite.

## Prove a change

1. Run the unchanged code at least twice, and the final timing workload at least five times. Use seven or more for a
   small CLI/browser effect.
2. Warm each workload equally before measured runs. On the web, use the script's warmup outside the reset measurement
   window. Do not profile timed comparison runs.
3. Interleave A, B, A, B when comparing two built binaries or refs. Preserve the same machine, PTY size, viewport,
   terminal labels, screen state, and build flags.
4. Prefer CPU time, instructions, or callback cost for work intentionally paced by sleeps. Wall clock is the correct
   metric only when the claim is about complete user-visible traversal.
5. Use Hyperfine when commands truly terminate:

   ```bash
   hyperfine --warmup 1 --runs 7 --metrics=time_wall_clock,time_cpu,memory_peak_resident \
     --export-json .agents/skills/profile-sl/evidence/results.json '<same deterministic command>'
   ```

   The native helper's recorder cost is not zero. If the recorder becomes the limiter, move the timing to a dedicated
   deterministic `RenderTarget` benchmark and keep the PTY run for the end-to-end guard. For a direct child process
   through a controlling PTY, use:

   ```bash
   uv --version
   uv run --no-project python .agents/skills/profile-sl/scripts/measure-cli.py \
     evidence/baseline-sl evidence/candidate-sl --runs 7 --sl-arg=--files
   ```

   This command alternates binary runs, reports the child process's `wait4` CPU time, fixes the PTY at 80x24, and
   rejects differing PTY output hashes. For memory measurements, use an external launcher that measures the exec'd
   target rather than the forked Python child's inherited RSS.

6. Confirm work and output. A rejected/errored frame, unloaded WASM module, or timeout is not a faster sample. Check
   exit status, callback count, output hash/frame count, and visible train art. Use `verify-sl` after any rendering,
   bridge, or animation-loop candidate:

   ```bash
   uv --version
   uv run --no-project python -m unittest discover \
     -s .agents/skills/verify-sl/scripts -p 'test_*.py'
   cast=$(.agents/skills/verify-sl/scripts/record-cast.sh d51)
   uv run --no-project python .agents/skills/verify-sl/scripts/check-invariants.py \
     "$cast/sl.cast" --scenario d51
   uv run --no-project python .agents/skills/verify-sl/scripts/extract-frames.py \
     "$cast/sl.cast" --golden .agents/skills/verify-sl/goldens/d51.json
   bun .agents/skills/verify-sl/scripts/web-verify.mjs embed
   ```

   Replace `d51` with the matching CLI scenario and golden when the candidate affects C51, logo, accident, fly, or
   another protected rendering path. For an optimization PR touching a user-facing train path, follow `verify-sl`'s
   "Publish proof on the PR" workflow for every affected surface; benchmark and frame-comparison results don't replace a
   playable recording of the full animation in the PR description.

7. Check the end-to-end share. A helper that costs 5% of one complete frame cannot yield a 30% end-to-end improvement.

## Report a finding

Lead with `faster`, `slower`, `no measurable difference`, or `inconclusive`. Include:

- exact claim, workload, optimized build/ref, hardware and host-load note;
- median plus min/max and run count for every measured side;
- limiter and the profiling/trace evidence that identifies it;
- output/work checks and correctness guard;
- end-to-end share and any memory, binary-size, or frame-jank cost;
- evidence paths and rejected hypotheses.

Call the result **inconclusive** if the profiler and timing disagree, a side ran with different build settings, the
wrapper dominates, the work/output was not checked, or the effect is inside the A/A range. A flamegraph alone never
proves an improvement.

## References

- [flamegraph-rs/flamegraph](https://github.com/flamegraph-rs/flamegraph): CPU sampling, platform backends,
  symbol/debug-info guidance.
- `scripts/samply-pty.py`: PTY supervisor that runs a command as the profiler's direct child, because samply cannot see
  grandchildren such as `sl` behind `asciinema rec`.
- `scripts/analyze-samply.py`: macOS symbolication via `atos`, self/total and running-only tables, collapsed stacks, and
  SVG flamegraph rendering.
- [mstange/samply](https://github.com/mstange/samply): local interactive timelines and off-CPU samples; profiles remain
  local unless explicitly uploaded.
- [sharkdp/hyperfine](https://github.com/sharkdp/hyperfine): repeat runs and statistical exports.
