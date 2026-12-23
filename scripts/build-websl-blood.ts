#!/usr/bin/env bun
/** Build the shared Blood renderer as the browser WASM module. */
import { mkdir } from 'node:fs/promises';
import path from 'node:path';

const root = path.resolve(import.meta.dir, '..');
const bloodDir = path.join(root, 'libraries', 'libsl-blood', 'blood');
const output = path.join(root, 'libraries', 'websl-blood', 'pkg', 'websl_bg.wasm');

if (!Bun.which('blood') || !Bun.which('wasm-ld')) {
  console.error('Blood 0.0.19 and wasm-ld are required; install them or enter nix develop.');
  process.exit(1);
}

await mkdir(path.dirname(output), { recursive: true });

const result = Bun.spawnSync(
  ['blood', 'build', 'libsl', '--emit', 'cdylib', '--target', 'wasm32-unknown-unknown', '--release', '-o', output],
  {
    cwd: bloodDir,
    stdout: 'inherit',
    stderr: 'inherit'
  }
);

if (result.exitCode !== 0) {
  process.exit(result.exitCode ?? 1);
}
