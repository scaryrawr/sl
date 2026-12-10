import { afterEach, beforeEach, expect, test } from 'bun:test';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const script = join(import.meta.dir, 'ensure-wasm-pack.ts');
const testWithPosixTools = test.skipIf(process.platform === 'win32');
let directory = '';
let bin = '';
let libdir = '';

const writeTool = (name: string, body: string) => {
  writeFileSync(join(bin, name), `#!/bin/sh\nset -eu\n${body}\n`, { mode: 0o755 });
};

const runSetup = (install = false) =>
  Bun.spawnSync([process.execPath, script, ...(install ? ['--install'] : [])], {
    env: {
      PATH: bin,
      TEST_WASM_LIBDIR: libdir,
      TEST_RUSTUP_LOG: join(directory, 'rustup.log')
    },
    stdout: 'pipe',
    stderr: 'pipe'
  });

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), 'sl-wasm-setup-'));
  bin = join(directory, 'bin');
  libdir = join(directory, 'wasm32-unknown-unknown', 'lib');
  mkdirSync(bin);
  mkdirSync(libdir, { recursive: true });

  writeTool('cargo', "printf 'cargo test\\n'");
  writeTool('wasm-pack', "printf 'wasm-pack test\\n'");
  writeTool(
    'rustc',
    `if [ "$1" = "--version" ]; then
  printf 'rustc test\\n'
else
  printf '%s\\n' "$TEST_WASM_LIBDIR"
fi`
  );
});

afterEach(() => {
  rmSync(directory, { recursive: true, force: true });
});

testWithPosixTools('accepts a Nix-provided WASM target without rustup, including in install mode', () => {
  writeFileSync(join(libdir, 'libcore-test.rlib'), '');

  expect(runSetup().exitCode).toBe(0);
  expect(runSetup(true).exitCode).toBe(0);
});

testWithPosixTools('an empty target directory reports the missing target and Nix setup command', () => {
  const result = runSetup();

  expect(result.exitCode).toBe(1);
  expect(result.stderr.toString()).toContain('wasm32-unknown-unknown');
  expect(result.stderr.toString()).toContain('nix develop');
});

testWithPosixTools('install mode gives Nix guidance when a target is missing and rustup is unavailable', () => {
  const result = runSetup(true);

  expect(result.exitCode).toBe(1);
  expect(result.stderr.toString()).toContain('rustup is required');
  expect(result.stderr.toString()).toContain('nix develop');
});

testWithPosixTools('install mode retains rustup target installation for non-Nix environments', () => {
  writeTool('rustup', `printf '%s\\n' "$*" >> "$TEST_RUSTUP_LOG"`);

  expect(runSetup(true).exitCode).toBe(0);
  expect(readFileSync(join(directory, 'rustup.log'), 'utf8')).toBe('--version\ntarget add wasm32-unknown-unknown\n');
});

testWithPosixTools('reports compiler failures instead of attempting a rustup installation', () => {
  writeTool(
    'rustc',
    `if [ "$1" = "--version" ]; then
  printf 'rustc test\\n'
else
  printf 'broken toolchain\\n' >&2
  exit 1
fi`
  );

  const result = runSetup(true);

  expect(result.exitCode).toBe(1);
  expect(result.stderr.toString()).toContain('broken toolchain');
});
