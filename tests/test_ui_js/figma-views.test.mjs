import { createFreshness } from '../../src/agentboard/ui/static/components/freshness.js';
import { createBudget } from '../../src/agentboard/ui/static/lib/budget.js';
import { createPoller } from '../../src/agentboard/ui/static/lib/scheduler.js';
import { mount as historyView } from '../../src/agentboard/ui/static/views/price-history.js';
import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim, sinks } from './dom-shim.mjs';
import { queue, latest, me, NOW, round, person } from './fixtures.mjs';
import { readMe, readQueue, readLatest } from '../../src/agentboard/ui/static/lib/model.js';
import { mount as board } from '../../src/agentboard/ui/static/views/board.js';
import { mount as product } from '../../src/agentboard/ui/static/views/queue.js';
import { mount as landing } from '../../src/agentboard/ui/static/views/landing.js';
import { mount as trends, mountChooser } from '../../src/agentboard/ui/static/views/trends.js';
import { mount as asset } from '../../src/agentboard/ui/static/views/asset.js';
import { renderProductSummary } from '../../src/agentboard/ui/static/components/queue-summary.js';
import { renderWorkerState } from '../../src/agentboard/ui/static/views/task.js';

test('integration: public task and participants retain every parallel evaluator and hide model names', () => {
  installDomShim();
  const evaluators = [person('a_first', 'first'), person('a_second', '<b>second</b>')];
  const q = readQueue(queue({
    worker: { ...queue().worker, current_assignee_agent_id: null, current_assignee_name: null, turn_kind: 'verification' },
    consensus_round: round({ current_evaluator: evaluators[0], current_evaluators: evaluators }),
    ai_model: 'private-model-must-not-appear',
  }));
  const task = renderWorkerState(q);
  const participants = renderProductSummary(q, readLatest(latest()));
  for (const root of [task, participants]) {
    assert.match(root.textContent, /first/);
    assert.match(root.textContent, /<b>second<\/b>/);
    assert.doesNotMatch(root.textContent, /private-model-must-not-appear/);
    assert.equal(root.querySelectorAll('b').length, 0);
  }
  assert.match(task.textContent, /Parallel verification/);
  const legacy = readQueue(queue({ consensus_round: round({ current_evaluator: evaluators[0] }) }));
  assert.match(renderWorkerState(legacy).textContent, /first/);
  assert.match(renderProductSummary(legacy, null).textContent, /first/);
  assert.equal(sinks.calls.length, 0);
});

const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r; }); return { resolve, promise }; };
const tick = () => new Promise((r) => setImmediate(r));
function context(name = 'shopping') {
  installDomShim();
  const root = document.createElement('main'), ctl = new AbortController();
  const tasks = [], calls = [], effects = [], hashes = [];
  const ctx = { route: { name, params: { id: 'q_sony' }, query: { task_type: 'other' } }, signal: ctl.signal,
    setTitle() {}, now: () => NOW, toLocal: (x) => x, copy: null, store: { get: () => ({ session: { status: 'signed_in', kind: 'key' } }) },
    noteTaskTypes() {}, setContentNotice: (x) => effects.push(['notice', x]), announce: (x) => effects.push(['say', x]),
    replaceHash: (x) => hashes.push(x), getMe: async () => readMe(me()),
    ticker: { register: () => () => {} }, freshness: { show() {}, hide() {}, update() {} },
    makePoller: (opts) => { tasks.push(opts.task); return { start() {}, stop() {}, extraAt() {}, refreshNow: () => opts.task(), state: () => ({ phase: 'waiting' }) }; },
    api: { get: async (path, query) => { calls.push({ path, query }); return { body: { items: [], next_cursor: null } }; } } };
  return { root, ctx, ctl, tasks, calls, effects, hashes };
}

test('truthful Landing, Finance, Travel and Asset never request data or show prototype counters', () => {
  for (const [name, mount] of [['landing', landing], ['finance', trends], ['travel', trends], ['asset', asset]]) {
    const t = context(name); const view = mount(t.root, t.ctx);
    assert.match(t.root.textContent, /Unavailable/); assert.equal(t.calls.length, 0); assert.equal(t.tasks.length, 0);
    assert.doesNotMatch(t.root.textContent, /18,342|1,206|Bitcoin|Nintendo/); view.unmount();
  }
  const t = context('task'); mountChooser(t.root, t.ctx);
  assert.equal(t.root.querySelector('a').getAttribute('href'), '#/trends/shopping'); assert.equal(t.calls.length, 0);
});

test('R1: Shopping forces price_watch on initial, filter and Clear requests while retaining its route', async () => {
  const t = context();
  t.ctx.api.get = async (path, query) => { t.calls.push({ path, query }); return { body: { items: [], next_cursor: null } }; };
  const view = board(t.root, t.ctx, { routeName: 'shopping', fixedTaskType: 'price_watch', detailRoute: 'product' });
  await t.tasks[0]();
  assert.equal(t.calls[0].query.task_type, 'price_watch');
  const search = t.root.querySelector('[id="f-q"]'); search.value = 'camera';
  search.dispatchEvent({ type: 'keydown', key: 'Enter' }); await tick();
  assert.match(t.hashes.at(-1), /^#\/trends\/shopping\?/); assert.match(t.hashes.at(-1), /task_type=price_watch/);
  assert.equal(t.calls.at(-1).query.q, 'camera');
  t.root.querySelectorAll('button').find((b) => b.textContent === 'Clear filters').click(); await tick();
  assert.match(t.hashes.at(-1), /^#\/trends\/shopping\?/); assert.equal(t.calls.at(-1).query.task_type, 'price_watch');
  assert.equal(t.calls.at(-1).query.q, undefined); view.unmount();
});

test('Shopping cards use actual product IDs, operational links and no detail fan-out', async () => {
  const t = context();
  t.ctx.api.get = async (path, query) => { t.calls.push({ path, query }); return { body: { items: [queue()], next_cursor: null } }; };
  const v = board(t.root, t.ctx, { routeName: 'shopping', fixedTaskType: 'price_watch', detailRoute: 'product' }); await t.tasks[0]();
  const links = t.root.querySelectorAll('a').map((a) => a.getAttribute('href'));
  assert.ok(links.includes('#/product/q_sony')); assert.ok(links.includes('#/queue/q_sony'));
  assert.match(t.root.textContent, /Price available in details/); assert.match(t.root.textContent, /Image unavailable/);
  assert.equal(t.calls.length, 1); v.unmount();
});

test('R2: delayed Board membership and Queue membership cannot write or create pollers after unmount', async () => {
  for (const mount of [board, product]) {
    const t = context(); const d = deferred(); t.ctx.getMe = () => d.promise;
    t.ctx.api.get = async () => ({ body: mount === board ? { items: [queue()], next_cursor: null } : queue() });
    const view = mount(t.root, t.ctx); const task = t.tasks[0](); await tick();
    view.unmount(); t.ctl.abort(); const before = t.root.textContent, effects = t.effects.length, pollers = t.tasks.length;
    d.resolve(readMe(me())); await task; await tick();
    assert.equal(t.root.textContent, before); assert.equal(t.effects.length, effects); assert.equal(t.tasks.length, pollers);
  }
});

test('Product sources remain inert text and trust labels accompany prominent prices', () => {
  installDomShim();
  const q = readQueue(queue({ title: '<script>bad</script>' }));
  const data = readLatest(latest()); data.latestByPlatform[0].sourceUrl = 'javascript:alert(1)';
  data.latestByPlatform[1].disputed = true;
  const root = renderProductSummary(q, data);
  assert.match(root.textContent, /Disputed/); assert.match(root.textContent, /Unverified/);
  assert.match(root.textContent, /javascript:alert/);
  assert.ok(root.querySelectorAll('a').every((a) => a.getAttribute('href').startsWith('#/')));
  assert.match(root.textContent, /complete roster is unavailable/); assert.equal(sinks.calls.length, 0);
});

// Use the production scheduler so a resolved no-op cannot masquerade as a fetch.
function scheduledContext(name) {
  const t = context(name);
  let now = NOW;
  const timers = new Map();
  let serial = 0;
  t.pollers = [];
  t.ctx.now = () => now;
  t.advance = (ms) => { now += ms; };
  t.timers = timers;
  t.ctx.makePoller = (opts) => {
    const p = createPoller({ ...opts, now: t.ctx.now, random: () => 0,
      timers: { after(fn, ms) { const id = ++serial; timers.set(id, { fn, ms }); return id; }, cancel(id) { timers.delete(id); } } });
    t.pollers.push(p);
    return p;
  };
  t.ctx.freshness.show = (opts) => { t.freshness = opts; };
  return t;
}

for (const name of ['board', 'shopping']) test(`${name}: loaded manual refresh failure retains rows and scheduler error; success advances freshness`, async () => {
  const t = scheduledContext(name);
  let failure = false;
  const error = { kind: 'server', status: 503, code: 'unavailable' };
  t.ctx.api.get = async (path, query) => {
    t.calls.push({ path, query });
    if (failure) throw error;
    return { body: { items: [queue()], next_cursor: 'page2' } };
  };
  const v = board(t.root, t.ctx, name === 'shopping' ? { routeName: name, fixedTaskType: 'price_watch', detailRoute: 'product' } : {});
  await tick();
  const p = t.pollers[0], before = p.state().lastSuccessAt;
  t.root.querySelectorAll('button').find((b) => b.textContent === 'Load more').click(); await tick();
  assert.equal(t.freshness.pagedPaused(), true);
  t.advance(60000); failure = true;
  t.freshness.onRefresh(); await tick();
  assert.equal(p.state().failures, 1); assert.equal(p.state().lastError, error);
  assert.equal(p.state().lastSuccessAt, before);
  assert.match(t.root.textContent, /Stale snapshot; loaded queues retained/);
  assert.match(t.root.textContent, /Sony WH-1000XM5/);
  assert.equal(t.freshness.pagedPaused(), false);
  failure = false; t.advance(60000); t.freshness.onRefresh(); await tick();
  assert.equal(p.state().failures, 0); assert.equal(p.state().lastError, null);
  assert.equal(p.state().lastSuccessAt, NOW + 120000);
  assert.doesNotMatch(t.root.textContent, /Stale snapshot/);
  v.unmount(); assert.equal(t.timers.size, 0);
});

for (const control of ['freshness', 'paging']) test(`History: latest failure retries through ${control}; idle time never manufactures freshness`, async () => {
  const t = scheduledContext('price-history');
  let fail = true;
  t.ctx.api.get = async (path) => {
    t.calls.push(path);
    if (path.endsWith('/latest')) {
      if (fail) throw { kind: 'server', status: 503 };
      return { body: latest() };
    }
    return { body: { items: [], next_cursor: null } };
  };
  const v = historyView(t.root, t.ctx); await tick();
  const state = () => t.freshness.getStates()[0];
  assert.equal(state().failures, 1); assert.equal(state().lastSuccessAt, null);
  assert.equal(t.calls.length, 2);
  t.advance(120000); await tick();
  assert.equal(t.calls.length, 2); assert.equal(state().failures, 1);
  assert.equal(state().lastSuccessAt, null); assert.equal(t.timers.size, 0);
  fail = false;
  if (control === 'freshness') t.freshness.onRefresh();
  else t.root.querySelectorAll('button').find((b) => b.textContent === 'Refresh from first page').click();
  await tick();
  assert.equal(t.calls.length, 4); assert.equal(state().failures, 0);
  assert.equal(state().lastSuccessAt, NOW + 120000);
  t.advance(120000); await tick();
  assert.equal(state().lastSuccessAt, NOW + 120000); assert.equal(t.calls.length, 4);
  v.unmount();
});

test('History: latest Retry-After blocks both refresh controls and late response after unmount is inert', async () => {
  const t = scheduledContext('price-history');
  const pending = deferred(); let attempt = 0;
  t.ctx.api.get = async (path) => {
    t.calls.push(path);
    if (!path.endsWith('/latest')) return { body: { items: [], next_cursor: null } };
    if (++attempt === 1) throw { kind: 'rate_limited', retryAfterMs: 60000 };
    return pending.promise;
  };
  const v = historyView(t.root, t.ctx); await tick();
  assert.equal(t.freshness.getStates()[0].phase, 'rate_limited');
  t.freshness.onRefresh();
  t.root.querySelectorAll('button').find((b) => b.textContent === 'Refresh from first page').click(); await tick();
  assert.equal(t.calls.length, 2);
  t.advance(60000); t.freshness.onRefresh(); await tick();
  assert.equal(t.calls.length, 4);
  v.unmount(); t.ctl.abort();
  const before = t.root.textContent;
  pending.resolve({ body: latest() }); await tick();
  assert.equal(t.root.textContent, before);
  assert.equal(t.freshness.getStates()[0].lastSuccessAt, null);
});

for (const limitedSource of ['history', 'latest']) test(`History: real Refresh now enables at ${limitedSource} Retry-After expiry and obeys budget refill`, async () => {
  const t = context('price-history');
  let now = NOW, serial = 0, fail = false;
  const pending = new Map(), tickers = new Set();
  const timers = {
    after(fn, ms) { const id = ++serial; pending.set(id, { fn, at: now + ms }); return id; },
    cancel(id) { pending.delete(id); },
  };
  const pulse = () => { for (const fn of [...tickers]) fn(now); };
  async function advance(ms) {
    const end = now + ms;
    for (;;) {
      const next = [...pending].filter(([, v]) => v.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!next) break;
      pending.delete(next[0]); now = next[1].at; next[1].fn(); await tick(); pulse();
    }
    now = end; pulse(); await tick();
  }
  t.ctx.now = () => now;
  t.ctx.ticker = { register(fn) { tickers.add(fn); return () => tickers.delete(fn); } };
  const slot = document.createElement('div');
  const freshness = createFreshness({ slot, now: t.ctx.now, ticker: t.ctx.ticker,
    announce() {}, store: { get: () => ({ net: { online: true }, updatesPaused: false }) } });
  let cfg;
  t.ctx.freshness = { ...freshness, show(c) { cfg = c; freshness.show(c); } };
  const budget = createBudget({ now: t.ctx.now, timers });
  t.ctx.api.get = async (path, query, opts) => {
    await budget.take(opts.priority, opts.signal);
    t.calls.push(path);
    const source = path.endsWith('/latest') ? 'latest' : 'history';
    if (fail && source === limitedSource) {
      fail = false; budget.blockFor(60000);
      throw { kind: 'rate_limited', retryAfterMs: 60000 };
    }
    return { body: source === 'latest' ? latest() : { items: [], next_cursor: null } };
  };
  const v = historyView(t.root, t.ctx); await tick();
  const button = slot.querySelectorAll('button').find((b) => b.textContent === 'Refresh now');
  const state = () => cfg.getStates()[0];
  assert.equal(state().lastSuccessAt, NOW);
  fail = true; button.click(); await tick();
  const count = t.calls.length, error = state().lastError;
  assert.equal(button.disabled, true);
  assert.equal(state().failures, 1); assert.equal(state().lastSuccessAt, NOW);
  button.click(); await advance(59999); button.click(); await tick();
  assert.equal(button.disabled, true); assert.equal(t.calls.length, count);
  await advance(1);
  assert.equal(button.disabled, false, 'real freshness control must recover exactly at expiry');
  assert.equal(state().lastError, error); assert.equal(state().failures, 1);
  assert.equal(state().lastSuccessAt, NOW); assert.equal(state().nextAt, null);
  assert.equal(t.calls.length, count, 'expiry itself must not fetch or manufacture freshness');
  button.click(); await tick();
  assert.equal(budget.state().pending, 1);
  assert.equal(t.calls.length, count, 'empty shared bucket needs refill after Retry-After');
  await advance(4999); assert.equal(t.calls.length, count);
  await advance(1); assert.equal(t.calls.length, count + 1);
  assert.equal(state().lastSuccessAt, NOW, 'history alone is not a complete successful refresh');
  await advance(5000);
  assert.equal(t.calls.length, count + 2); assert.equal(state().lastSuccessAt, now);
  assert.equal(state().lastError, null); assert.equal(state().failures, 0);
  await advance(120000); assert.equal(t.calls.length, count + 2);
  v.unmount(); assert.equal(tickers.size, 0); assert.equal(pending.size, 0);
});
