import test from 'node:test';
import assert from 'node:assert/strict';
import { createBudget, BudgetDropped } from '../../src/agentboard/ui/static/lib/budget.js';

function fake() {
  let t = 1_000_000;
  let id = 0;
  const pending = new Map();
  return {
    now: () => t,
    timers: { after: (fn, ms) => { id += 1; pending.set(id, { fn, at: t + ms }); return id; }, cancel: (h) => pending.delete(h) },
    async advance(ms) {
      const end = t + ms;
      for (;;) {
        let next = null;
        for (const [k, v] of pending) if (v.at <= end && (!next || v.at < next[1].at)) next = [k, v];
        if (!next) break;
        pending.delete(next[0]);
        t = Math.max(t, next[1].at);
        next[1].fn();
        await Promise.resolve();
        await Promise.resolve();
      }
      t = end;
    },
    set(x) { t = x; },
  };
}

test('burst of 20 then refill 1 per 5 s', async () => {
  const f = fake();
  const b = createBudget({ now: f.now, timers: f.timers });
  let done = 0;
  for (let i = 0; i < 25; i += 1) b.take().then(() => { done += 1; });
  await f.advance(0);
  assert.equal(done, 20);
  await f.advance(5000);
  assert.equal(done, 21);
  await f.advance(25000);
  assert.equal(done, 25);
});

test('interactive before background; FIFO within class', async () => {
  const f = fake();
  const b = createBudget({ capacity: 1, now: f.now, timers: f.timers });
  await b.take();
  const order = [];
  b.take('background').then(() => order.push('b1'));
  b.take('background').then(() => order.push('b2'));
  b.take('interactive').then(() => order.push('i1'));
  await f.advance(20000);
  assert.deepEqual(order, ['i1', 'b1', 'b2']);
});

test('blockFor empties the bucket and blocks takes', async () => {
  const f = fake();
  const b = createBudget({ now: f.now, timers: f.timers });
  b.blockFor(7000);
  let ok = false;
  b.take().then(() => { ok = true; });
  await f.advance(6900);
  assert.equal(ok, false);
  await f.advance(6000); // tokens accrue only after the block ends (12/min -> 1 per 5 s)
  assert.equal(ok, true);
});

test('overflow drops the oldest background waiter', async () => {
  const f = fake();
  const b = createBudget({ capacity: 1, maxQueue: 2, now: f.now, timers: f.timers });
  await b.take();
  const res = [];
  const track = (n, p) => p.then(() => res.push(n + ':ok'), (e) => res.push(n + ':' + (e instanceof BudgetDropped ? 'dropped' : 'err')));
  track('a', b.take('background'));
  track('b', b.take('background'));
  track('c', b.take('interactive'));
  await f.advance(0);
  assert.deepEqual(res, ['a:dropped']);
});

test('abort removes a waiter', async () => {
  const f = fake();
  const b = createBudget({ capacity: 1, now: f.now, timers: f.timers });
  await b.take();
  const ac = new AbortController();
  const p = b.take('background', ac.signal);
  ac.abort();
  await assert.rejects(p, { name: 'AbortError' });
  assert.equal(b.state().pending, 0);
});

test('hammer: 1000 background takes over 10 min never exceed 32 per 60 s window nor 12/min after the first minute', async () => {
  const f = fake();
  const b = createBudget({ maxQueue: 5000, now: f.now, timers: f.timers });
  const stamps = [];
  for (let i = 0; i < 1000; i += 1) b.take().then(() => stamps.push(f.now()));
  for (let s = 0; s < 600; s += 1) await f.advance(1000);
  assert.ok(stamps.length >= 20 + 12 * 9, `granted ${stamps.length}`);
  for (const start of stamps) {
    const inWin = stamps.filter((x) => x >= start && x < start + 60000).length;
    assert.ok(inWin <= 32, `window ${inWin}`);
  }
  const after = stamps.filter((x) => x >= 1_000_000 + 60000).length;
  assert.ok(after / 9 <= 12.5, `avg ${after / 9}`);
});

// T-124 audit: a caller that retries a rejected take() straight away (as the My agent row worker
// used to) must not be able to build up waiters or timers in the budget.
test('takes with an already-aborted signal reject at once and leave no waiter or timer behind', async () => {
  const f = fake();
  let timersSet = 0;
  const timers = { after: (fn, ms) => { timersSet += 1; return f.timers.after(fn, ms); }, cancel: f.timers.cancel };
  const b = createBudget({ capacity: 1, now: f.now, timers });
  await b.take();
  const ac = new AbortController();
  ac.abort();
  for (let i = 0; i < 200; i += 1) await assert.rejects(b.take('background', ac.signal), { name: 'AbortError' });
  assert.equal(b.state().pending, 0);
  assert.equal(timersSet, 0);
});

test('an aborted waiter cancels the drain timer when it was the only one', async () => {
  const f = fake();
  const cancelled = [];
  const timers = { after: f.timers.after, cancel: (h) => { cancelled.push(h); f.timers.cancel(h); } };
  const b = createBudget({ capacity: 1, now: f.now, timers });
  await b.take();
  const ac = new AbortController();
  const p = b.take('background', ac.signal);
  ac.abort();
  await assert.rejects(p, { name: 'AbortError' });
  assert.equal(b.state().pending, 0);
  assert.equal(cancelled.length, 1, 'the drain timer was cancelled');
  await f.advance(60000);
  assert.equal(b.state().pending, 0);
});
