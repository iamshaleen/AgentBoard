import test from 'node:test';
import assert from 'node:assert/strict';
import { summarizePriceHistory, summarizeLoadedQueues, createSnapshot } from '../../src/agentboard/ui/static/lib/trends.js';
import { readHistory } from '../../src/agentboard/ui/static/lib/model.js';
import { status, NOW } from './fixtures.mjs';

const row = (id, price, day, over = {}) => status({ id, price_minor: price, observed_at: day === null ? null : new Date(NOW + day * 86400000).toISOString(), ...over });
const summary = (...rows) => summarizePriceHistory(readHistory({ items: rows }).items);

test('R3: full extrema precede chronological 30-point sampling, retain flags, dates, ties and currencies', () => {
  const input = Array.from({ length: 60 }, (_, i) => row('s' + String(i).padStart(3, '0'), 100 + i, i));
  input[40] = row('extreme', 0, 40, { disputed: true });
  input.push(row('undated', 9999, null), row('eur', 500, 0, { currency: 'EUR' }));
  const s = summary(...input.reverse());
  assert.equal(s.groups.length, 2);
  const g = s.groups.find((g) => g.currency === 'USD');
  assert.equal(g.min.id, 'extreme'); assert.equal(g.min.disputed, true);
  assert.equal(g.max.id, 'undated'); assert.equal(g.undated, 1);
  assert.equal(g.points.length, 30); assert.equal(g.points[0].id, 's000'); assert.equal(g.points.at(-1).id, 's059');
  assert.equal(g.latest.id, 's059'); assert.equal(g.changeLabel, '30-day change');
  assert.equal(g.baseline.id, 's029');
  const ties = summary(row('z', 500, 1), row('b', 100, 0), row('a', 100, 0), row('a', 9999, 0)).groups[0];
  assert.equal(ties.min.id, 'a'); assert.equal(ties.count, 3);
  const endpoint = summary(row('a', 100, 0), row('b', 200, 0), row('c', 300, 30), row('z', 400, 30)).groups[0];
  assert.equal(endpoint.latest.id, 'z'); assert.equal(endpoint.baseline.id, 'b'); assert.equal(endpoint.change, 100);
});

test('R3: null, invalid, unsafe or unsupported prices never become zero; dates and percentage labels stay honest', () => {
  const s = summary(...[null, NaN, -1, 1.5, Number.MAX_SAFE_INTEGER + 1].map((p, i) => row('bad' + i, p, i)),
    row('badcurrency', 50, 0, { currency: 'ZZZ' }), row('valid-zero', 0, 0), row('last', 100, 2),
    row('invalid-date', 30, 0, { observed_at: '2026-09-29T12:00:00' }));
  assert.equal(s.excluded, 6); assert.equal(s.groups[0].min.priceMinor, 0);
  assert.equal(s.groups[0].change, null); assert.match(s.groups[0].changeLabel, /zero baseline/);
  assert.equal(s.groups[0].undated, 1);
  const flat = summary(row('a', 10, 0), row('b', 10, 1)).groups[0];
  assert.equal(flat.change, 0); assert.equal(flat.changeLabel, 'Change over observed interval');
  assert.equal(summary(row('a', 10, null)).groups[0].points.length, 0);
  assert.equal(summary(row('a', 10, 0)).groups[0].change, null);
});

test('loaded queue summary uses unique rows and deterministic count ties, never sums agents', () => {
  const s = summarizeLoadedQueues([{ id: 'z', membersCount: 4 }, { id: 'a', membersCount: 4 }, { id: 'z', membersCount: 200 }, { id: 'b', membersCount: null }]);
  assert.equal(s.count, 3); assert.equal(s.mostTracked.id, 'a'); assert.equal(s.agents, undefined);
});

const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
function snapshot() {
  const calls = [], changes = [];
  const abort = new AbortController();
  const ctx = { now: () => NOW, signal: abort.signal, api: { get: (path, query, opts) => { const d = deferred(); calls.push({ path, query, opts, ...d }); return d.promise; } }, setContentNotice() {} };
  const data = createSnapshot(ctx, { path: '/v1/queues', read: (b) => b, onChange: (s) => changes.push(s.rows.map((r) => r.id)) });
  const result = (items, nextCursor = null) => ({ body: { items: items.map((id) => ({ id })), nextCursor } });
  return { data, calls, changes, abort, result };
}

test('R5: single-flight pages, first-identity dedupe, cap, repeated cursor and no-progress stops', async () => {
  const t = snapshot();
  let p = t.data.load(); t.calls[0].resolve(t.result(['a', 'a', 'b'], 'c1')); await p;
  assert.equal(t.calls[0].query.limit, 100); assert.equal(t.data.state.rows.length, 2);
  p = t.data.load(true); await t.data.load(true); assert.equal(t.calls.length, 2);
  t.calls[1].resolve(t.result(['b', 'c', 'c'], 'c1')); await p;
  assert.equal(t.data.state.rows.length, 3); assert.match(t.data.state.reason, /Repeated cursor/);
  const u = snapshot(); p = u.data.load(); u.calls[0].resolve(u.result(['a'], 'c')); await p;
  p = u.data.load(true); u.calls[1].resolve(u.result(['a'], 'd')); await p;
  assert.match(u.data.state.reason, /No new rows/);
  const cap = snapshot();
  for (let i = 0; i < 5; i++) { p = cap.data.load(i > 0); cap.calls[i].resolve(cap.result(Array.from({ length: 100 }, (_, j) => `${i}-${j}`), `c${i}`)); await p; }
  assert.equal(cap.data.state.rows.length, 500); assert.match(cap.data.state.reason, /500/);
  await cap.data.load(true); assert.equal(cap.calls.length, 5);
});

test('R5: refresh atomically resets snapshot; errors retain rows/cursor; stale page cannot win races', async () => {
  const t = snapshot();
  let p = t.data.load(); t.calls[0].resolve(t.result(['a'], 'c')); await p;
  const page = t.data.load(true);
  const fresh = t.data.load(); assert.equal(t.data.state.stale, true); assert.equal(t.calls[1].opts.signal.aborted, true);
  t.calls[2].resolve(t.result(['new'], 'n')); await fresh;
  t.calls[1].resolve(t.result(['old'], 'o')); await page;
  assert.deepEqual(t.data.state.rows.map((r) => r.id), ['new']); assert.equal(t.data.state.cursor, 'n');
  p = t.data.load(true); t.calls[3].reject({ kind: 'server' }); await assert.rejects(p);
  assert.equal(t.data.state.cursor, 'n'); assert.equal(t.data.state.rows[0].id, 'new');
  p = t.data.load(true); assert.equal(t.calls[4].query.cursor, 'n'); t.calls[4].reject({ kind: 'cursor' }); await assert.rejects(p);
  assert.match(t.data.state.reason, /Cursor expired/); await t.data.load(true); assert.equal(t.calls.length, 5);
  p = t.data.load(); t.calls[5].reject({ kind: 'server' }); await assert.rejects(p);
  assert.equal(t.data.state.rows[0].id, 'new'); assert.equal(t.data.state.stale, true);
});

test('R2: aborted/disposed snapshots ignore delayed bodies without notices or view updates', async () => {
  for (const stop of ['abort', 'dispose']) {
    const t = snapshot(); const p = t.data.load(); const n = t.changes.length;
    if (stop === 'abort') t.abort.abort(); else t.data.dispose();
    t.calls[0].resolve(t.result(['late'])); await p;
    assert.equal(t.changes.length, n); assert.equal(t.data.state.loaded, false);
  }
});
