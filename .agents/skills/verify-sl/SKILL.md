---
name: verify-sl
description:
  'Drive the real sl app and prove its protected behavior - train animations (D51/C51/logo/fly), accident mode (people
  crying for help), and passenger-car labels - on both surfaces: the CLI/TUI binary (asciinema PTY captures with golden
  frames + invariants) and the web demo (Playwright chromium with per-step frame sampling). Use when changing libsl
  sprites/rendering, the websl wasm bridge, the CLI flags, or the demo site, or when asked to verify or regression-test
  that the trains still work.'
---

# Verify sl

One skill drives both surfaces because they render the same three protected things from one source of truth
(`libraries/libsl`):

- **CLI drive** - asciinema PTY capture of `target/release/sl` -> reconstructed terminal grids -> golden frames +
  behavioral invariants.
- **Web drive** - Playwright chromium against the built demo site, with the animation clock seized so every frame is
  deterministic.

Always run from the **repo root** (the harnesses resolve paths relative to the skill directory).

## Launch

There is no long-lived process for the CLI: each drive is its own short PTY run, and the web harness starts and stops
its own server.

```bash
# CLI (one-time): build the binary
cargo build --release --manifest-path apps/sl/Cargo.toml
# Web (one-time), in order:
export PATH="$HOME/.cargo/bin:$PATH"   # required if Homebrew rustc also exists; wasm-pack picks rustc from PATH
bun install
bun run build:websl
bun run build:page
bun run --cwd apps/page playwright:install   # downloads chromium + chromium-headless-shell
```

Machine quirk seen here: `playwright:install` downloads complete but Playwright's own unzip stalls forever on this
machine. The zips survive under `$TMPDIR/playwright-download-*/`; finish manually:

```bash
ditto -x -k "$TMPDIR"/playwright-download-*/playwright-download-chromium-mac15-arm64-1217.zip \
  ~/Library/Caches/ms-playwright/chromium-1217
# same pattern for chromium-headless-shell-1217
```

Ready means: `scripts/doctor.sh` passes, and `scripts/web-verify.mjs embed` renders (a headless-shell error means the
browser binaries are missing/incomplete).

Teardown: CLI runs self-terminate; `web-verify.mjs` kills only the server it started.

## Doctor

```bash
.agents/skills/verify-sl/scripts/doctor.sh
```

Read-only: binary present and `-V`-able, asciinema/python3/bun/uv installed, page + wasm built, chromium complete, and
whether port 4173 is already answered by someone else's server. Run it first whenever a drive misbehaves.

## Drive

### CLI (scenarios: `d51`, `d51-accident`, `c51`, `logo`, `fly`)

```bash
cast=$(.agents/skills/verify-sl/scripts/record-cast.sh d51)          # prints the evidence dir
uv run --no-project python .agents/skills/verify-sl/scripts/check-invariants.py "$cast/sl.cast" --scenario d51
uv run --no-project python .agents/skills/verify-sl/scripts/extract-frames.py "$cast/sl.cast" --golden .agents/skills/verify-sl/goldens/d51.json
```

How it works: `run.sl` pipes `fixtures/cars.txt` into the binary so labels do not depend on the working directory;
asciinema records the PTY. `castgrid.py` reconstructs full screens and snapshots only at the CLI's **synchronized-output
end markers**, never halfway through a redraw. Version-2 goldens own the selected zero-based frame indices: frame `i`
corresponds to train column `cols - 1 - i` (including the final offscreen render attempt). Comparisons reuse those
indices and require the complete animation frame count and final screen to match. Byte totals, redundant writes,
recorder chunking, and timestamps are not golden expectations. Missing markers, partial frames, missing terminal
cleanup, and resizing fail explicitly. Goldens are size-bound: always record at the default `--term 80x24`, or pass the
same `--term` to both record and golden flows.

The input reader remains asynchronous. Repeated captures must agree; if label admission changes, investigate it rather
than updating expectations. Check `uv --version` before Python work. Parser/comparison regression tests use the standard
library:

```bash
uv run --no-project python -m unittest discover -s .agents/skills/verify-sl/scripts -p 'test_*.py'
```

### Web (scenarios: `embed`, `embed-logo`, `embed-accident`, `embed-fly`, `two-trains`, `embed-logo-loop`, `reduced-motion`, `home-form`)

```bash
bun .agents/skills/verify-sl/scripts/web-verify.mjs embed
```

The embedded page is configured purely by URL query params (`trainType`, `accident`, `fly`, `smoke`, `messages` as an
encoded JSON array), so every check drives the real user surface. Determinism: `stepPatch` (installed before the bundle
loads) queues the app's `requestAnimationFrame` callbacks (the 60 ms `setTimeout` that only reschedules is executed
synchronously), so `__slPump(n)` advances exactly n train columns. `reduced-motion` uses the chromium context option
`reducedMotion: "reduce"` to verify the static accessibility fallback. `home-form` exercises the interactive form:
train-type select, messages textarea, checkboxes.

`two-trains` bundles the real `SlTerminal` component twice in one document, sharing one initialized websl module. It
records A alone, then reloads and records A and B advancing together; A's complete frame sequence must match exactly.
Separate iframes cannot prove this because they have separate WASM instances. `two-trains.tsx` changes only Preact's
effect scheduling so setup does not enter the controlled animation queue. `embed-logo-loop` drives the real no-passenger
logo embed through a restart and compares the first 24 frames of both cycles. Sharing particle state makes the isolation
comparison fail; omitting `Train.reset()` on restart makes the logo-cycle comparison fail.

## Evidence

Everything lands in `.agents/skills/verify-sl/evidence/<timestamp>-<scenario>/` (git-ignored; goldens in `goldens/` ARE
committed). When the skill tree is mounted read-only, as agent sandboxes often do, `record-cast.sh` and `web-verify.mjs`
fall back to the git-ignored `target/verify-evidence/` and print where they wrote; set `SL_VERIFY_EVIDENCE` to override.
Both print the evidence directory they actually used on success:

- CLI: `sl.cast` (full recording), `run.sl` (exact command driven)
- Web: `frames.json` (sampled grids, nbsp normalized to spaces), `terminal-step*.png` screenshots

Proof standards:

- Exercise the real user path: the CLI binary through a PTY (never libsl unit functions), the built site through a
  browser (never wasm setters).
- Capture the motion, not just a screen: CLI goldens compare 12 completed frames at baseline-owned indices across a
  complete run; invariants inspect every completed frame. Web asserts >20 distinct frames.
- Verify the effects, not just the art: car labels must render, scroll right-to-left, and the train must exit and clear
  the screen; accident mode must show `Help!` and non-accident runs must not (`(O)` alone is not an accident marker - it
  is part of the logo sprite).
- No mocks anywhere; wasm and sprites are the shipped ones.

### Publish proof on the PR

For UI/UX changes, calculation changes, and optimizations that touch a user-facing train path, record **one complete
animation on each affected surface** from the verified revision: the real CLI/TUI terminal, the actual web page or
embed, or both if both are affected. Include the train's entrance from the right, its full crossing, its exit on the
left, and the cleared terminal or loop reset. Show the relevant interaction and its visible result when applicable.

Play each recording back to confirm it shows the full pass, then embed it as a **playable video or animated GIF directly
in the PR description** under Verification. Label each recording by surface and scenario. A checklist, log, still
screenshot, local path, or comment-only attachment does not count. Golden comparisons and performance measurements
supplement the recording; they don't replace it.

- CLI: render the verified `sl.cast` with `agg "$cast/sl.cast" "$cast/cli.gif"`.
- Web: capture the affected user journey in the real, built site. For an embed, use
  `bun .agents/skills/verify-sl/scripts/web-record.mjs "$out" accident` (also accepts `d51` or `fly`). Use an existing
  directory under `evidence/` for `$out`. The embed helper samples a fixed window; if it clips the entrance or exit,
  take a longer capture starting before the animation begins. For a home-page change, record the home-page interaction
  directly instead of substituting an embed recording.
- Upload with GitHub CLI 2.99.0 or later: `gh pr edit "$pr" --attach "$recording"`. For MP4, keep the asset URL on its
  own line so GitHub renders a player. Read the description back with `gh pr view "$pr" --json body --jq .body` and
  verify every recording has a GitHub-hosted asset URL there. If capture or upload is blocked, report that proof is
  missing instead of substituting a screenshot.

Do not regenerate goldens to fix verification failures. After an explicitly intended visual change, review differences
at the same frame indices before running `extract-frames.py ... --golden ... --update`; unchanged train/car art must
remain identical. When migrating a legacy byte-offset golden, capture the trusted base with the same synchronized-output
boundaries, create the new-format golden at a fresh path, and compare the candidate against it. Legacy goldens
deliberately cannot be silently overwritten with `--update`. Goldens are tracked files, so they are formatter-checked
(`bun run format:check`); `extract-frames.py` runs `bun fmt` on a golden it writes, and prints that command for you to
run by hand when `bun` is not on PATH.

## Cleanup

- CLI runs and `web-verify.mjs` exit on their own; cleanup is nothing to kill.
- If a killed run strands the verification server: `pkill -f playwright-server.mjs` (only your own; doctor warns when
  4173 was already warm so you don't kill someone else's).
- Cleanup never touches `evidence/` or `goldens/`.

## Gotchas (proven the hard way)

- **Type into the messages textarea with `pressSequentially`, not `fill()`**: with a programmatic fill the labels never
  reached the animation in testing, while real keystrokes worked. After a messages change the running train does not
  redraw with the new labels - toggle a checkbox (fly) to restart the animation so the labels ride the next train in
  (the effect restart preserves the off-screen x position).
- Viewports are large: the embed grid is ~164 columns, so the short logo train needs ~260 pumps and full trains ~320
  before trailing cars appear.
- `Help!` is the accident marker; `(O)` and `\O/` occur inside train art.
- The wasm deprecation warning ("pass a single object instead") in console is noise, not failure.
- `bunx playwright install` hangs during extraction on this machine (see Launch for the ditto workaround); stale
  `~/Library/Caches/ms-playwright/__dirlock` blocks retries - remove it after killing a stuck install.
- **Agent sandboxes can block `sl` itself**: where terminal/process control is restricted, `sl` exits immediately with
  `Error: Io(Os { code: 1, kind: PermissionDenied, message: "Operation not permitted" })` and a recorder "succeeds" with
  a ~0.5s cast. `record-cast.sh` fails on a non-zero recorded exit code and prints the output tail; run CLI drives (and
  profile-sl sampling) outside the sandbox.

## Helpers

All in `scripts/`, invoked as shown above: `doctor.sh`, `record-cast.sh`, `castgrid.py` (library), `extract-frames.py`,
`check-invariants.py`, `web-verify.mjs`. Feature-by-feature journeys live in `features/`.

To regenerate the human-review GIFs committed under `recordings/` (CLI casts via `agg`, live web demo via
`web-record.mjs`), run `scripts/record-gifs.sh` after verification passes. It needs `agg` and `ffmpeg` on PATH; capture
is screenshot-based so Playwright's bundled ffmpeg artifact is not required.
