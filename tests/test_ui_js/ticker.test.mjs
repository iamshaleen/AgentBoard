import test from 'node:test';
import assert from 'node:assert/strict';
import { createTicker } from '../../src/agentboard/ui/static/lib/ticker.js';

test('runs only while something is registered and active; abort unregisters', () => {
  let started = 0, cancelled = 0, cb = null;
  const t = createTicker({ every: (fn) => { started += 1; cb = fn; return 1; }, cancelEvery: () => { cancelled += 1; }, now: () => 42 });
  assert.equal(t.running, false);
  const seen = [];
  const ac = new AbortController();
  t.register((n) => seen.push(n), ac.signal);
  assert.equal(started, 1);
  cb();
  assert.deepEqual(seen, [42]);
  t.setActive(false);
  assert.equal(cancelled, 1);
  t.setActive(true);
  assert.equal(started, 2);
  ac.abort();
  assert.equal(cancelled, 2);
  assert.equal(t.size, 0);
});
