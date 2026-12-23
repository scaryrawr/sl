import { describe, expect, test } from 'bun:test';

import { Display, Train } from './websl';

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
});
