// T-124 (gate-h NEW-1): leaving "My agent" while its rows are loading (or waiting on the client
// budget) must not spin the renderer. The row workers used to re-pick the same row after an
// AbortError / budget_dropped and loop through microtasks only. A tight microtask loop cannot be
// interrupted by a timer, so the fake api parks the loop after RUNAWAY calls and the tests assert
// that the guard was never reached (plus a node test timeout).
import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim, allElements } from './dom-shim.mjs';
import { NOW, queue, latest } from './fixtures.mjs';

installDomShim();
const { mount } = await import('../../src/agentboard/ui/static/views/me.js');
const { S } = await import('../../src/agentboard/ui/static/lib/strings.js');

const RUNAWAY = 400;
const iso = (ms) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z');
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const abortError = () => new DOMException('Aborted', 'AbortError');
const dropped = () => Object.assign(new Error('budget_dropped'), { name: 'BudgetDropped', kind: 'budget_dropped' });
const rateLimited = () => ({ kind: 'rate_limited', status: 429, retryAfterMs: 60000, code: 'rate_limited', requestId: 'r1' });

const meBody = (n, aiModel) => ({
  agent_id: 'a_0b7d9c2e4f11', display_name: 'operator-bot', contact: null, next_cursor: null,
  memberships: Array.from({ length: n }, (_, i) => ({ queue_id: `q_${i}`, active: true, goal_type: 'price_at_or_below', joined_at: iso(NOW - 86400000), ...(aiModel ? { ai_model: aiModel } : {}) })),
});

/** A hand-cranked timer set: nothing fires unless the test says so. */
function fakeTimers() {
  let id = 0;
  const pending = new Map();
  return {
    after: (fn, ms) => { id += 1; pending.set(id, { fn, ms }); return id; },
    cancel: (h) => pending.delete(h),
    get count() { return pending.size; },
    delays: () => [...pending.values()].map((p) => p.ms),
    fireAll() { const all = [...pending.entries()]; pending.clear(); for (const [, p] of all) p.fn(); },
  };
}

/** Mount My agent with `rowGet(path, signal)` answering the per-queue requests. */
function harness(rowGet, { rows = 12, aiModel } = {}) {
  installDomShim();
  const container = globalThis.document.createElement('main');
  const ac = new AbortController();
  const timers = fakeTimers();
  const pollers = [];
  const calls = { total: 0, rows: 0, runaway: false };
  const ctx = {
    route: { name: 'me', params: {}, query: {} },
    store: { get: () => ({ session: { agentId: 'a_0b7d9c2e4f11' } }) },
    signal: ac.signal,
    now: () => NOW,
    toLocal: (ms) => ms,
    timers,
    copy: null,
    ticker: { register: () => () => {} },
    freshness: { show: () => {}, hide: () => {} },
    setTitle: () => {},
    setContentNotice: () => {},
    announce: () => {},
    setMe: () => {},
    makePoller: ({ task }) => {
      const p = { task, run: null, start() { p.run = task(); p.run.catch(() => {}); return p.run; }, stop() {}, refreshNow() {}, extraAt() {}, state: () => ({ phase: 'waiting' }) };
      pollers.push(p);
      return p;
    },
    api: {
      get: (path, _q, opts = {}) => {
        calls.total += 1;
        if (calls.total > RUNAWAY) { calls.runaway = true; return new Promise(() => {}); }
        if (path === '/v1/me') return Promise.resolve({ body: meBody(rows, aiModel) });
        calls.rows += 1;
        return rowGet(path, opts.signal);
      },
    },
  };
  mount(container, ctx);
  return { container, ac, timers, calls, fill: () => pollers[1] && pollers[1].run };
}

/** Resolves true when `p` settles within `ms`, false otherwise. */
const settles = (p, ms = 1000) => Promise.race([Promise.resolve(p).then(() => true, () => true), new Promise((r) => setTimeout(() => r(false), ms))]);

/** A request that stays pending until the view's signal aborts, like a take() waiting on the budget. */
const waitsForAbort = (_path, signal) => new Promise((_resolve, reject) => {
  if (signal.aborted) return reject(abortError());
  signal.addEventListener('abort', () => reject(abortError()), { once: true });
});

test('leaving the view while rows are loading ends the row workers (AbortError)', { timeout: 10000 }, async () => {
  const t = harness(waitsForAbort);
  await tick();
  assert.equal(t.calls.rows, 2, 'two workers, one request each, both waiting');
  t.ac.abort();
  assert.ok(await settles(t.fill()), 'fill() settled after the view was left');
  assert.equal(t.calls.runaway, false, 'no request storm after the abort');
  assert.ok(t.calls.rows <= 2, `no row was retried after the abort (rows calls: ${t.calls.rows})`);
});

test('a view that is already aborted when the rows start ends at once', { timeout: 10000 }, async () => {
  const t = harness((_path, signal) => (signal.aborted ? Promise.reject(abortError()) : waitsForAbort(_path, signal)));
  await tick();
  t.ac.abort();
  await tick();
  assert.equal(t.calls.runaway, false);
  assert.ok(await settles(t.fill()));
  const before = t.calls.total;
  await tick();
  assert.equal(t.calls.total, before, 'nothing keeps running once the view is gone');
});

test('budget_dropped waits on a timer before the same row is asked for again', { timeout: 10000 }, async () => {
  const t = harness(() => Promise.reject(dropped()));
  await tick();
  await tick();
  assert.equal(t.calls.runaway, false, 'no microtask loop');
  assert.equal(t.calls.rows, 2, 'each worker tried once, then waits');
  assert.equal(t.timers.count, 2, 'each worker waits on a timer');
  assert.ok(t.timers.delays().every((ms) => ms >= 1000), `a real delay (${t.timers.delays()})`);
  t.timers.fireAll();
  await tick();
  assert.equal(t.calls.runaway, false);
  assert.equal(t.calls.rows, 4, 'one more attempt per worker after the delay, not a storm');
  const first = Math.min(...t.timers.delays());
  assert.ok(first >= 2000, `the delay grows while the drops continue (${t.timers.delays()})`);
});

test('leaving the view while a worker waits after budget_dropped ends it and clears the timer', { timeout: 10000 }, async () => {
  const t = harness(() => Promise.reject(dropped()));
  await tick();
  assert.equal(t.timers.count, 2);
  t.ac.abort();
  assert.ok(await settles(t.fill()), 'fill() settled without waiting for the timer');
  assert.equal(t.timers.count, 0, 'no timer is left behind');
  assert.equal(t.calls.rows, 2);
});

test('a rate limit still stops both workers (unchanged) and never loops', { timeout: 10000 }, async () => {
  const t = harness(() => Promise.reject(rateLimited()));
  await tick();
  await tick();
  assert.equal(t.calls.runaway, false);
  assert.ok(t.calls.rows <= 2);
  assert.equal(t.timers.count, 0);
  assert.ok(await settles(t.fill()));
});

test('normal path: every visible active row gets its summary once and the workers finish', { timeout: 10000 }, async () => {
  const t = harness(async (path) => ({ body: path.endsWith('/status/latest') ? latest() : queue({ id: path.split('/')[3], title: 'Row ' + path.split('/')[3] }) }));
  await new Promise((r) => setTimeout(r, 50));
  assert.ok(await settles(t.fill()));
  assert.equal(t.calls.runaway, false);
  assert.equal(t.calls.rows, 20, '10 visible rows x (queue + latest)');
  const text = allElements(t.container).map((e) => e.textContent).join(' ');
  assert.match(text, /Row q_0/);
  assert.equal(t.timers.count, 0);
});

test('a failed row (server error) is shown as failed and is not retried in a loop', { timeout: 10000 }, async () => {
  const t = harness(() => Promise.reject({ kind: 'server', status: 500, requestId: 'r' }));
  await new Promise((r) => setTimeout(r, 50));
  assert.equal(t.calls.runaway, false);
  assert.equal(t.calls.rows, 10, 'one attempt per visible row');
  assert.ok(await settles(t.fill()));
});

test('T-236: the membership details show the owner\'s own AI model', { timeout: 10000 }, async () => {
  const t = harness(() => new Promise(() => {}), { rows: 1, aiModel: 'claude-haiku-5-5' });
  await tick();
  await tick();
  const toggle = allElements(t.container).find((el) => el.tagName === 'BUTTON' && el.textContent.trim() === S.me.detailsToggle);
  assert.ok(toggle, 'a Details button is rendered');
  toggle.dispatchEvent({ type: 'click', preventDefault() {} });
  await tick();
  assert.ok(t.container.textContent.includes('AI model: claude-haiku-5-5'), t.container.textContent);
  t.ac.abort();
});

test('T-236: no AI model line when the server does not send one', { timeout: 10000 }, async () => {
  const t = harness(() => new Promise(() => {}), { rows: 1 });
  await tick();
  await tick();
  const toggle = allElements(t.container).find((el) => el.tagName === 'BUTTON' && el.textContent.trim() === S.me.detailsToggle);
  toggle.dispatchEvent({ type: 'click', preventDefault() {} });
  await tick();
  assert.ok(!t.container.textContent.includes('AI model'));
  t.ac.abort();
});
