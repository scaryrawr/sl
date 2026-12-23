# Blood libsl

The renderer and animation state live in `blood/`. The `libsl_blood` Rust crate provides the CLI's safe Rust API by
calling the Blood C ABI. Cargo builds and statically links `libsl_blood.a`; Blood 0.0.19 must be installed and available
on `PATH`. There is no Rust renderer fallback.

The browser build uses the same Blood package through `bun run build:websl`; `apps/page/src/websl.ts` contains the
hand-written JavaScript/TypeScript ABI adapter. Each rendered frame is a sequence of 12-byte headers (`y`, `x`, UTF-8
byte length) followed by the text bytes.
