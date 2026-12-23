import { describe, expect, test } from 'bun:test';

import { Display, Train } from '../src/websl';

type Draw = [number, number, string];

function render(train: Train, x: number, cols = 80, lines = 24) {
  const draws: Draw[] = [];

  const display = new Display(cols, lines, (y, column, value) => {
    draws.push([y, column, value]);
  });

  const result = train.render(x, display);
  display.free();

  return { result, draws };
}

describe('Blood websl adapter', () => {
  test('rejects unknown styles from JavaScript callers', () => {
    // Exercise the untyped JS boundary, where callers do not have TrainStyle's
    // compile-time union and WASM would otherwise coerce undefined to style 0.
    expect(() => Reflect.construct(Train, ['unknown', [], false, false, false])).toThrow('Unknown train style');
  });

  test('renders labels and reproduces frames after reset', () => {
    const train = new Train('d51', ['alpha', 'beta'], false, false, true);
    const first = render(train, -20);

    expect(first.result).toBe(true);
    expect(first.draws.length).toBeGreaterThan(0);
    expect(first.draws.some(([, , value]) => value.includes('alpha'))).toBe(true);

    train.reset();
    const second = render(train, -20);
    expect(second.draws).toEqual(first.draws);
    train.free();
  });

  test('keeps independent train state', () => {
    const expectedTrain = new Train('logo', [], false, false, true);
    const actualTrain = new Train('logo', [], false, false, true);
    const other = new Train('logo', [], false, false, true);
    const expected: Draw[][] = [];
    const actual: Draw[][] = [];

    for (const x of [40, 36, 32]) {
      expected.push(render(expectedTrain, x).draws);
    }

    for (const x of [40, 36, 32]) {
      actual.push(render(actualTrain, x).draws);
      render(other, 100);
    }

    expect(actual).toEqual(expected);
    expectedTrain.free();
    actualTrain.free();
    other.free();
  });

  test('reports offscreen trains and frees handles', () => {
    const train = new Train('logo', [], false, false, false);
    expect(render(train, -400).result).toBe(false);
    train.free();
    expect(() => render(train, 0)).toThrow('Train has been freed');
  });

  test('delivers the complete frame when a display callback grows WASM memory', () => {
    const control = new Train('d51', [], false, false, false);
    const expected = render(control, 0).draws;
    const train = new Train('d51', [], false, false, false);
    const draws: Draw[] = [];

    const display = new Display(80, 24, (y, x, text) => {
      draws.push([y, x, text]);

      if (draws.length === 1) {
        // A far-offscreen frame still copies/decodes its labels into WASM but
        // does not format them onto cars. Force growth during the outer frame.
        const other = new Train('logo', ['x'.repeat(32 * 1024 * 1024)], false, false, false);

        try {
          expect(render(other, 200).result).toBe(true);
        } finally {
          other.free();
        }
      }
    });

    try {
      expect(train.render(0, display)).toBe(true);
      expect(draws).toEqual(expected);
    } finally {
      display.free();
      train.free();
      control.free();
    }
  });
});
