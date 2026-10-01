import test from 'node:test';
import assert from 'node:assert/strict';
import { createClockSkew } from '../../src/agentboard/ui/static/lib/clock.js';

const d = (ms) => new Date(ms).toUTCString();

test('no samples -> 0; single sample; median of 5', () => {
  const c = createClockSkew();
  assert.equal(c.offset(), 0);
  const base = Date.UTC(2026, 8, 29, 12, 0, 0);
  // server is 10 s ahead of the client; header truncated to seconds
  for (const skew of [10000, 10000, 10000, 60000, 10000]) c.add({ date: d(base + skew), sentAt: base - 500, receivedAt: base + 500 });
  assert.ok(Math.abs(c.offset() - 10500) < 1, String(c.offset()));
});

test('keeps only the last 5 and ignores outliers > 24 h and bad dates', () => {
  const c = createClockSkew();
  const base = Date.UTC(2026, 8, 29, 12, 0, 0);
  assert.equal(c.add({ date: d(base + 3 * 86400000), sentAt: base, receivedAt: base }), false);
  assert.equal(c.add({ date: 'nonsense', sentAt: base, receivedAt: base }), false);
  assert.equal(c.add({ date: null, sentAt: base, receivedAt: base }), false);
  for (let i = 0; i < 5; i += 1) c.add({ date: d(base), sentAt: base, receivedAt: base });
  for (let i = 0; i < 5; i += 1) c.add({ date: d(base + 5000), sentAt: base, receivedAt: base });
  assert.ok(Math.abs(c.offset() - 5500) < 1);
});
