import test from 'node:test';
import assert from 'node:assert/strict';
import { createStore, createTtlCache } from '../../src/agentboard/ui/static/lib/store.js';

test('set merges, notifies, skips equal values, unsubscribes', () => {
  const s = createStore({ a: 1, b: 2 });
  let n = 0;
  const off = s.subscribe(() => { n += 1; });
  s.set({ a: 1 });
  assert.equal(n, 0);
  s.set({ a: 2 });
  assert.deepEqual(s.get(), { a: 2, b: 2 });
  s.set((st) => ({ b: st.b + 1 }));
  assert.equal(n, 2);
  off();
  s.set({ a: 9 });
  assert.equal(n, 2);
});

test('ttl cache expires with a fake clock', () => {
  let t = 0;
  const c = createTtlCache({ ttlMs: 1000, now: () => t });
  c.set('me', 1);
  t = 999;
  assert.equal(c.get('me'), 1);
  t = 1000;
  assert.equal(c.get('me'), undefined);
  c.set('x', 2);
  c.clear();
  assert.equal(c.get('x'), undefined);
});
