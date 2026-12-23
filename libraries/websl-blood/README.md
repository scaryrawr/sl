# Blood web bindings

`pkg/websl_bg.wasm` is generated from `libraries/libsl-blood/blood`, the same Blood renderer used by the Rust
compatibility wrapper. Build it from the repo root with `bun run build:websl`.

The hand-written TypeScript adapter is `apps/page/src/websl.ts`; it preserves the `Display` and `Train` API used by the
demo. There is no legacy Rust browser fallback.
