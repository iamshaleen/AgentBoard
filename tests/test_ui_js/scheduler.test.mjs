import test from 'node:test';
import assert from 'node:assert/strict';
import { createPoller, aggregateFreshness } from '../../src/agentboard/ui/static/lib/scheduler.js';
import { UiError } from '../../src/agentboard/ui/static/lib/errors.js';

function env(randomValue = 0.5) {
  let t = 1_000_000;
  let id = 0;
  const pending = new Map();
  const e = {
    now: () => t,
    rnd: randomValue,
    random: () => e.rnd,
    timers: { after: (fn, ms) => { id += 1; pending.set(id, { fn, at: t + ms }); return id; }, cancel: (h) => pending.delete(h) },
    nextAt: () => Math.min(...[...pending.values()].map((p) => p.at)),
    count: () => pending.size,
    async advance(ms) {
      const end = t + ms;
      for (;;) {
        let next = null;
        for (const [k, v] of pending) if (v.at <= end && (!next || v.at < next[1].at)) next = [k, v];
        if (!next) break;
        pending.delete(next[0]);
        t = Math.max(t, next[1].at);
        next[1].fn();
        for (let i = 0; i < 5; i += 1) await Promise.resolve();
      }
      t = end;
    },
  };
  return e;
}

const fail = (kind, extra = {}) => new UiError({ kind, ...extra });

function mk(e, results, opts = {}) {
  const calls = [];
  const p = createPoller({
    intervalMs: 30000, timers: e.timers, now: e.now, random: e.random,
    task: async () => {
      calls.push(e.now());
      const r = results.length ? results.shift() : 'ok';
      if (r !== 'ok') throw r;
    },
    ...opts,
  });
  return { p, calls };
}

test('success cadence stays within +-10 %', async () => {
  for (const r of [0, 0.5, 1]) {
    const e = env(r);
    const { p, calls } = mk(e, []);
    await p.start();
    await e.advance(30000 * 5);
    const gaps = calls.slice(1).map((c, i) => c - calls[i]);
    assert.ok(gaps.length >= 4);
    for (const g of gaps) assert.ok(g >= 27000 && g <= 33000, String(g));
  }
});

test('backoff bounds for failures 1..8 and the 10-minute cap', async () => {
  for (const r of [0, 1]) {
    const e = env(r);
    const results = Array.from({ length: 9 }, () => fail('server'));
    const { p, calls } = mk(e, results);
    await p.start();
    for (let n = 1; n <= 8; n += 1) {
      const base = Math.min(600000, 30000 * 2 ** n);
      const want = r === 0 ? base / 2 : base;
      const at = e.nextAt();
      assert.equal(at - e.now(), want, `failure ${n} r=${r}`);
      await e.advance(want);
    }
    assert.equal(calls.length, 9);
    assert.equal(p.state().phase, 'backoff');
  }
});

test('429 honours Retry-After (never earlier) and does not count as a failure', async () => {
  const e = env(0);
  const { p } = mk(e, [fail('rate_limited', { retryAfterMs: 120000 })]);
  await p.start();
  assert.equal(p.state().phase, 'rate_limited');
  assert.equal(e.nextAt() - e.now(), 120000);
  assert.equal(p.state().failures, 0);
});

test('auth / not_found / not_a_member stop the poller', async () => {
  for (const k of ['auth', 'not_found', 'not_a_member']) {
    const e = env();
    const { p, calls } = mk(e, [fail(k)]);
    await p.start();
    assert.equal(p.state().phase, 'stopped');
    assert.equal(e.count(), 0);
    await e.advance(10 * 60000);
    assert.equal(calls.length, 1);
  }
});

test('hidden clears timers; visible runs immediately only when stale', async () => {
  const e = env();
  const { p, calls } = mk(e, []);
  await p.start();
  p.setHidden(true);
  assert.equal(e.count(), 0);
  assert.equal(p.state().phase, 'hidden');
  await e.advance(10000);
  p.setHidden(false);
  await e.advance(0);
  assert.equal(calls.length, 1, 'still fresh -> no immediate run');
  assert.ok(e.count() >= 1);
  p.setHidden(true);
  await e.advance(60000);
  p.setHidden(false);
  await e.advance(0);
  assert.equal(calls.length, 2, 'stale -> immediate run');
});

test('offline -> no timers; online -> run now', async () => {
  const e = env();
  const { p, calls } = mk(e, []);
  await p.start();
  p.setOnline(false);
  assert.equal(e.count(), 0);
  assert.equal(p.state().phase, 'offline');
  await e.advance(120000);
  assert.equal(calls.length, 1);
  p.setOnline(true);
  await e.advance(0);
  assert.equal(calls.length, 2);
});

test('single flight', async () => {
  const e = env();
  let release;
  let n = 0;
  const p = createPoller({ intervalMs: 1000, timers: e.timers, now: e.now, random: e.random, task: () => { n += 1; return new Promise((r) => { release = r; }); } });
  const a = p.start();
  p.refreshNow();
  p.refreshNow();
  assert.equal(n, 1);
  release();
  await a;
  assert.equal(p.state().phase, 'waiting');
});

test('extraAt respects the 10 s spacing; pause/resume', async () => {
  const e = env();
  const { p, calls } = mk(e, []);
  await p.start();
  assert.equal(p.extraAt(e.now() + 5000), false);
  assert.equal(p.extraAt(e.now() + 15000), true);
  await e.advance(15000);
  assert.equal(calls.length, 2);
  p.setPaused(true);
  assert.equal(p.state().phase, 'paused');
  assert.equal(p.extraAt(e.now() + 20000), false);
  await e.advance(200000);
  assert.equal(calls.length, 2);
  p.setPaused(false);
  await e.advance(0);
  assert.equal(calls.length, 3);
});

test('refreshNow while paused runs once and does not re-arm', async () => {
  const e = env();
  const { p, calls } = mk(e, []);
  await p.start();
  p.setPaused(true);
  await p.refreshNow();
  assert.equal(calls.length, 2);
  assert.equal(e.count(), 0);
});

test('aggregateFreshness picks the right state', () => {
  const st = (o) => ({ phase: 'waiting', nextAt: 5, lastSuccessAt: 1000, failures: 0, lastError: null, intervalMs: 30000, ...o });
  const ctx = { now: 2000, online: true, intervalMs: 30000 };
  assert.equal(aggregateFreshness([st({})], ctx).kind, 'ok');
  assert.equal(aggregateFreshness([st({ phase: 'running' })], ctx).kind, 'refreshing');
  assert.equal(aggregateFreshness([st({ phase: 'rate_limited' })], ctx).kind, 'rate_limited');
  assert.equal(aggregateFreshness([st({ phase: 'backoff', failures: 1 })], ctx).kind, 'backoff');
  assert.equal(aggregateFreshness([st({ failures: 2, phase: 'backoff' })], { ...ctx, now: 1000 + 70000 }).kind, 'stale');
  assert.equal(aggregateFreshness([st({})], { ...ctx, online: false }).kind, 'offline');
  assert.equal(aggregateFreshness([st({})], { ...ctx, userPaused: true }).kind, 'user_paused');
  assert.equal(aggregateFreshness([st({})], { ...ctx, pagedPaused: true }).kind, 'paged_paused');
});

// T-124 audit: a task that rejects at once (view left, budget shed) must never make the poller
// re-run without a timer. A fake clock cannot catch a microtask loop, so the task counts its own
// calls and the test fails on any call beyond the first before time advances.
test('an immediately rejected task (abort / budget_dropped / unexpected) re-arms one timer >= the interval, never a tight loop', async () => {
  const errors = [
    () => new DOMException('Aborted', 'AbortError'),
    () => fail('budget_dropped'),
    () => new TypeError('boom'),
  ];
  for (const make of errors) {
    const e = env();
    let n = 0;
    const p = createPoller({ intervalMs: 30000, timers: e.timers, now: e.now, random: e.random, task: async () => { n += 1; if (n > 50) return new Promise(() => {}); throw make(); } });
    await p.start();
    for (let i = 0; i < 20; i += 1) await Promise.resolve();
    assert.equal(n, 1, `${make().name}: one run, no immediate re-run`);
    assert.equal(e.count(), 1, 'exactly one timer armed');
    assert.ok(e.nextAt() - e.now() >= 15000, `re-armed at least half an interval away (${e.nextAt() - e.now()})`);
  }
});

test('a poller stopped by the view unmounting arms nothing when its task then rejects with AbortError', async () => {
  const e = env();
  let reject;
  const p = createPoller({ intervalMs: 30000, timers: e.timers, now: e.now, random: e.random, task: () => new Promise((_, rej) => { reject = rej; }) });
  const started = p.start();
  p.stop();
  reject(new DOMException('Aborted', 'AbortError'));
  await started;
  assert.equal(e.count(), 0);
  assert.equal(p.state().phase, 'stopped');
});
