---
name: code-review
description:
  Review pull requests in the SL repo. Maps changed paths to the right owners, regenerated artifacts, and validation
  commands across the Rust CLI, Blood renderer, Blood WASM output, and the Preact demo site.
---

# SL code review

Start from the diff: list the changed paths, then work through each section that matches. Reference `AGENTS.md` (and
`apps/sl/AGENTS.md` for CLI internals) for the command inventory instead of re-deriving it.

## Blood renderer (`libraries/libsl-blood/blood/`)

- Confirm the change preserves the train animation's spirit; frame/timing changes should be minimal and justified.
- `blood test --all-reaching` exercises the shared renderer; require it green.
- `cargo test` from repo root exercises the Rust wrapper and CLI that link the static Blood library; require it green.

## CLI (`apps/sl/`)

- Respect the `build.rs` `include!("src/cli.rs")` constraint: no `//!` inner docs or `mod` declarations in `src/cli.rs`.
- Flagged flag changes: check backward compatibility and whether `--help`/`-V` still work (`cargo run -- -h`).
- Required companion updates for any clap flag change: regenerated `completions/` (follow the regeneration instructions
  in `AGENTS.md`), `README.md`, `README.ja.md`, and `sl.1.ja` where relevant. Missing regenerated completions leaves the
  vendored artifacts stale, even though Ubuntu and Fedora CI regenerate them before packaging.

## Blood WASM (`libraries/websl-blood/`)

- `pkg/` is generated output; review the Blood renderer and `apps/page/src/websl.ts`, and require the diff to not
  hand-edit `pkg/`.
- Interface changes must be mirrored in `apps/page/src/websl.ts`; a mismatch is a blocker.
- Validation: `bun run test:websl` (needs Blood and `wasm-ld`) and `bun run build`.

## Demo site (`apps/page/`)

- Map changed source to tests: unit tests live beside sources as `*.test.ts` (`bun run test:page`);
  service-worker/offline behavior is covered by `apps/page/playwright/offline.e2e.js` (`bun run test:page:e2e`, chromium
  only).
- TS must pass `bun run lint` (oxlint incl. type-aware + anti-slop plugin rules) and `bun run typecheck`; new ESLint
  config or disable comments are findings.
- Offline/service-worker changes: check that cached embed navigation still works — recent regressions landed here twice
  (cache-version bumps, navigation handling).

## Cross-cutting

- Animation proof: for UI/UX changes, calculations, or optimizations touching a user-facing train path, play the
  recording in the PR description for each affected surface (CLI/TUI, actual web page or embed, or both). Check that it
  shows entry, full crossing, exit, and clear or loop reset. Ask for missing or incomplete recordings; screenshots, test
  results, and benchmarks do not substitute for them. See `verify-sl` for capture and upload.
- Docs: user-visible behavior changes need `README.md` and `README.ja.md` updates.
- Version: `apps/sl/Cargo.toml` is the source of the CLI release version; do not duplicate that release version in other
  manifests.
- Workflows (`.github/workflows/`): changes must keep the supported build legs and the `sl-*` tag release gate intact.
- Lockfiles (`Cargo.lock`, `bun.lock`) should only change with intentional dependency updates.
