import test from 'node:test';
import assert from 'node:assert/strict';
import { crashNumber, orders, repair, toShares, worst } from '../app/crash/crash-engine.js';

const P = [{ t: 'A', value: 600, held: 6, price: 100, r: { y20: [1, 0.5, 0.2] } }, { t: 'B', value: 400, held: 4, price: 100, r: { y20: [1, 0.7, 0.9] } }];

test('the worst day is the whole account together, not each holding at its own low', () => {
  assert.deepEqual(worst(P, 'y20'), { loss: 520, day: 2, days: 3 });
});
test('both repairs land inside the limit on every day', () => {
  for (const mode of ['fewest', 'even']) for (const limit of [0, 50, 200, 519]) {
    const s = repair(P, 'y20', limit, mode);
    const after = P.map((p) => ({ ...p, value: p.value - (s[p.t] || 0) }));
    assert.ok(worst(after, 'y20').loss <= limit + 0.02, `${mode} ${limit}`);
  }
});
test('inside the limit, nothing is sold', () => assert.deepEqual(orders(P, 'y20', 520, 'fewest').orders, []));
test('shares round up and stop at what is held', () => {
  assert.equal(toShares(101, 6, 100), 2); assert.equal(toShares(9999, 6, 100), 6); assert.equal(toShares(33.35, 2.5, 100), 0.334);
});
test('a crash covering under half the account is not its crash number', () => {
  assert.equal(crashNumber([{ t: 'N', value: 900, r: {} }, P[1]]), null);
});
