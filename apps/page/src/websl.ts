/**
 * TypeScript bridge for the Blood-compiled SL renderer.
 *
 * The Blood module uses a small C ABI rather than wasm-bindgen. This module
 * owns the JavaScript side of that ABI and preserves the Display/Train API used
 * by the terminal component.
 */
import wasm from '../../../libraries/websl-blood/pkg/websl_bg.wasm' with { type: 'file' };

export type TrainStyle = 'd51' | 'c51' | 'logo';

type WasmSource = string | URL | ArrayBuffer | WebAssembly.Module;

type WasmImport = WasmSource | Promise<WasmSource>;

type BloodExports = {
  memory: WebAssembly.Memory;
  sl_train_new: (style: number, flags: number) => bigint;
  sl_train_free: (handle: bigint) => void;
  sl_train_reset: (handle: bigint) => number;
  sl_train_render: (
    handle: bigint,
    x: number,
    columns: number,
    lines: number,
    namesPointer: number,
    namesLength: number
  ) => bigint;
  sl_train_copy: (handle: bigint, outputPointer: number, outputLength: number) => bigint;
  blood_alloc: (length: number, alignment: number) => number;
  blood_free: (pointer: number, length: number) => void;
  __wasm_call_ctors?: () => void;
};

const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8', { fatal: true });
const OFFSCREEN = -4;

async function resolveSource(importValue: WasmImport): Promise<WasmSource> {
  return await importValue;
}

async function instantiate(source: WasmSource): Promise<{
  instance: WebAssembly.Instance;
  module: WebAssembly.Module;
}> {
  if (source instanceof WebAssembly.Module) {
    const instance = await WebAssembly.instantiate(source, {});

    return { instance, module: source };
  }

  let input: ArrayBuffer;

  if (source instanceof ArrayBuffer) {
    input = source;
  } else if (globalThis.Bun) {
    // Bun's file import is a local path; browsers receive a fetchable URL.
    input = await Bun.file(source).arrayBuffer();
  } else {
    const response = await fetch(source);

    if (!response.ok) throw new Error(`Failed to fetch Blood WASM: ${response.status}`);
    input = await response.arrayBuffer();
  }

  const result = await WebAssembly.instantiate(input, {});

  return { instance: result.instance, module: result.module };
}

const { instance, module } = await instantiate(await resolveSource(wasm));

if (WebAssembly.Module.imports(module).length !== 0) {
  throw new Error('Blood WASM module has unexpected host imports');
}

// SAFETY: The Blood build exports this exact C ABI, and instantiate() rejects
// modules with host imports before this boundary is used.
const e = instance.exports as BloodExports;

e['__wasm_call_ctors']?.();

function guard<T>(callback: () => T): T {
  try {
    return callback();
  } catch (error) {
    if (error instanceof WebAssembly.RuntimeError) {
      throw new Error(`Blood WASM trap: ${error.message}`, { cause: error });
    }

    throw error;
  }
}

function alloc(length: number): number {
  if (!Number.isSafeInteger(length) || length < 0 || length > 0x7fffffff) {
    throw new RangeError(`Invalid Blood allocation size: ${length}`);
  }

  if (length === 0) return 0;
  const pointer = e.blood_alloc(length, 16) >>> 0;

  if (pointer === 0) throw new Error(`Blood allocation failed for ${length} bytes`);

  if (pointer + length > e.memory.buffer.byteLength) {
    throw new RangeError('Blood allocation is outside WASM memory');
  }

  return pointer;
}

function withInput<T>(bytes: Uint8Array, callback: (pointer: number, length: number) => T): T {
  if (bytes.length === 0) return callback(0, 0);
  const pointer = alloc(bytes.length);

  try {
    new Uint8Array(e.memory.buffer, pointer, bytes.length).set(bytes);

    return callback(pointer, bytes.length);
  } finally {
    e.blood_free(pointer, bytes.length);
  }
}

function withOutput<T>(length: number, callback: (pointer: number) => T): T {
  if (length === 0) return callback(0);
  const pointer = alloc(length);

  try {
    return callback(pointer);
  } finally {
    e.blood_free(pointer, length);
  }
}

function packNames(names: string[]): Uint8Array {
  const encoded = names.map((name) => encoder.encode(name));
  const length = encoded.reduce((total, bytes) => total + 4 + bytes.length, 0);

  if (!Number.isSafeInteger(length)) throw new RangeError('Train labels are too large');
  const packed = new Uint8Array(length);
  const view = new DataView(packed.buffer);
  let at = 0;

  for (const bytes of encoded) {
    view.setUint32(at, bytes.length, true);
    at += 4;
    packed.set(bytes, at);
    at += bytes.length;
  }

  return packed;
}

function styleCode(style: TrainStyle): number {
  switch (style) {
    case 'd51':
      return 0;
    case 'c51':
      return 1;
    case 'logo':
      return 2;
  }

  throw new Error('Unknown train style');
}

function signed64(value: bigint): bigint {
  return BigInt.asIntN(64, value);
}

function unsigned64(value: bigint): bigint {
  return BigInt.asUintN(64, value);
}

/** A display destination used by Train.render. */
export class Display {
  readonly cols: number;
  readonly lines: number;
  private readonly addStr: (y: number, x: number, value: string) => void;
  private freed = false;

  constructor(cols: number, lines: number, addStr: (y: number, x: number, value: string) => void) {
    this.cols = cols;
    this.lines = lines;
    this.addStr = addStr;
  }

  draw(y: number, x: number, value: string): void {
    if (this.freed) throw new Error('Display has been freed');
    this.addStr(y, x, value);
  }

  free(): void {
    this.freed = true;
  }
}

/** An animated train with independent Blood-owned smoke and frame state. */
export class Train {
  private handle: bigint;
  private readonly names: Uint8Array;
  private freed = false;

  constructor(style: TrainStyle, names: string[], accident: boolean, fly: boolean, smoke: boolean) {
    const flags = Number(accident) | (Number(fly) << 1) | (Number(smoke) << 2);
    this.handle = guard(() => unsigned64(e.sl_train_new(styleCode(style), flags)));

    if (this.handle === 0n) throw new Error('Failed to create Blood train');
    this.names = packNames(names);
  }

  render(x: number, display: Display): boolean {
    if (this.freed) throw new Error('Train has been freed');

    return withInput(this.names, (namesPointer, namesLength) => {
      const wireLength = Number(
        guard(() => signed64(e.sl_train_render(this.handle, x, display.cols, display.lines, namesPointer, namesLength)))
      );

      if (wireLength === OFFSCREEN) return false;

      if (wireLength < 0 || !Number.isSafeInteger(wireLength)) {
        throw new Error(`Blood render failed with status ${wireLength}`);
      }

      return withOutput(wireLength, (outputPointer) => {
        const copied = Number(guard(() => signed64(e.sl_train_copy(this.handle, outputPointer, wireLength))));

        if (copied !== wireLength) throw new Error('Blood output copy failed');

        if (wireLength > 0) {
          // Display callbacks may reenter WASM and grow memory, detaching this
          // allocation's buffer. Own the frame bytes before calling user code.
          const frame = new Uint8Array(e.memory.buffer, outputPointer, wireLength).slice();

          this.drawOperations(frame, display);
        }

        return true;
      });
    });
  }

  private drawOperations(bytes: Uint8Array, display: Display): void {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    let at = 0;

    while (at < bytes.length) {
      if (bytes.length - at < 12) throw new Error('Truncated Blood draw header');
      const y = view.getInt32(at, true);
      const column = view.getInt32(at + 4, true);
      const length = view.getUint32(at + 8, true);
      at += 12;

      if (length > bytes.length - at) throw new Error('Truncated Blood draw text');
      display.draw(y, column, decoder.decode(bytes.subarray(at, at + length)));
      at += length;
    }
  }

  reset(): void {
    if (this.freed) throw new Error('Train has been freed');
    const status = guard(() => e.sl_train_reset(this.handle));

    if (status !== 0) throw new Error(`Failed to reset Blood train: ${status}`);
  }

  free(): void {
    if (this.freed) return;
    guard(() => e.sl_train_free(this.handle));
    this.freed = true;
  }
}

/** Kept for API compatibility; Blood traps are reported by guard(). */
export function set_panic_hook(): void {
  // Blood uses WebAssembly.RuntimeError instead of Rust's panic hook.
}
