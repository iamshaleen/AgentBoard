// T-122 (gate-g2 A-2, A-3, D-3): live announcements for non-goal changes, the first-load
// rate-limit panel, the memberships heading. The queue view is mounted with a fake context.
import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim, allElements } from './dom-shim.mjs';
import { NOW, queue, status, latest, me, round, person } from './fixtures.mjs';

installDomShim();
const model = await import('../../src/agentboard/ui/static/lib/model.js');
const { S } = await import('../../src/agentboard/ui/static/lib/strings.js');
const { mount, platformAnnouncement } = await import('../../src/agentboard/ui/static/views/queue.js');
const { mount: mountMe } = await import('../../src/agentboard/ui/static/views/me.js');
const { errorBlock, pollerWait } = await import('../../src/agentboard/ui/static/views/board.js');
const { parseError } = await import('../../src/agentboard/ui/static/lib/errors.js');
const { replace } = await import('../../src/agentboard/ui/static/dom.js');

const by = (root, sel) => root.querySelectorAll(sel);
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const rateLimited = () => ({ kind: 'rate_limited', status: 429, retryAfterMs: 60000, code: 'rate_limited', requestId: 'r1' });

function snap(fresh, stale = []) {
  return model.platformSnapshot(fresh.map((p) => model.readStatus(p)), stale.map((p) => model.readStatus(p)));
}

test('platformChanges: first data and unchanged refreshes are silent', () => {
  const a = snap([status()]);
  assert.deepEqual(model.platformChanges(null, a), { newResult: false, disputed: false, stale: false });
  assert.deepEqual(model.platformChanges(a, snap([status()])), { newResult: false, disputed: false, stale: false });
});

test('platformChanges: a new update, a new platform, a dispute and a platform going stale', () => {
  const base = snap([status(), status({ id: 's_92', platform: 'bestbuy' })]);
  assert.equal(model.platformChanges(base, snap([status({ id: 's_99' }), status({ id: 's_92', platform: 'bestbuy' })])).newResult, true);
  assert.equal(model.platformChanges(base, snap([status(), status({ id: 's_92', platform: 'bestbuy' }), status({ id: 's_93', platform: 'target' })])).newResult, true);
  const disputed = model.platformChanges(base, snap([status({ disputed: true }), status({ id: 's_92', platform: 'bestbuy' })]));
  assert.deepEqual(disputed, { newResult: false, disputed: true, stale: false });
  const wentStale = model.platformChanges(base, snap([status()], [status({ id: 's_92', platform: 'bestbuy' })]));
  assert.deepEqual(wentStale, { newResult: false, disputed: false, stale: true });
});

test('platformChanges: an already-stale platform arriving with the history is not news', () => {
  const before = snap([status()]);
  const after = snap([status()], [status({ id: 's_50', platform: 'walmart' })]);
  assert.deepEqual(model.platformChanges(before, after), { newResult: false, disputed: false, stale: false });
});

test('platformAnnouncement joins the changes and never contains agent-written text', () => {
  assert.equal(platformAnnouncement({ newResult: false, disputed: false, stale: false }), '');
  assert.equal(platformAnnouncement({ newResult: true, disputed: false, stale: false }), S.live.newResult);
  assert.equal(platformAnnouncement({ newResult: true, disputed: true, stale: true }), `${S.live.newResult} ${S.live.resultDisputed} ${S.live.platformStale}`);
  for (const text of [S.live.newResult, S.live.resultDisputed, S.live.platformStale]) assert.ok(text.length > 10 && !/[{}<]/.test(text));
});

/** Mount the queue view against scripted responses; `refresh()` runs one poll of the main task. */
function harness(script) {
  installDomShim();
  const container = globalThis.document.createElement('main');
  const announced = [];
  const shown = { freshness: 0 };
  let task = null;
  const responses = { queue: script.queue, latest: script.latest, history: script.history ?? (() => ({ items: [], next_cursor: null, content_notice: 'n' })) };
  const ctx = {
    route: { name: 'queue', params: { id: 'q_sony' }, query: {} },
    store: { get: () => ({ session: { agentId: 'a_0b7d9c2e4f11' } }) },
    signal: new AbortController().signal,
    now: script.now ?? (() => NOW),
    toLocal: (ms) => ms,
    copy: null,
    ticker: script.ticker ?? { register: () => () => {} },
    freshness: { show: () => { shown.freshness += 1; }, hide: () => {} },
    setTitle: () => {},
    setContentNotice: () => {},
    announce: (text) => announced.push(text),
    getMe: () => Promise.resolve(model.readMe(me())),
    makePoller: ({ task: t }) => {
      task ??= t;
      return { start() {}, stop() {}, refreshNow() {}, extraAt() {}, state: () => (script.pollerState ? script.pollerState() : { phase: 'waiting' }) };
    },
    api: {
      get: async (path) => {
        const which = path.endsWith('/status/latest') ? 'latest' : path.endsWith('/status') ? 'history' : path.includes('/webhook') ? 'hooks' : 'queue';
        if (which === 'hooks') return { body: { items: [], next_cursor: null } };
        const r = responses[which]();
        if (r instanceof Error || (r && r.kind)) throw r;
        return { body: r };
      },
    },
  };
  const view = mount(container, ctx);
  return {
    container, announced, view, responses,
    async refresh() {
      try { await task(); } catch { /* the poller records failures; the view has already rendered them */ }
      await tick();
    },
  };
}

test('D-3: a first-load 429 shows the slow-down message once and no skeletons under the panel', async () => {
  const t = harness({ queue: rateLimited, latest: rateLimited });
  await t.refresh();
  const grid = by(t.container, '.queue-grid')[0];
  assert.ok(grid.hasAttribute('hidden'), 'the empty queue grid is hidden under the error panel');
  const skeletons = allElements(t.container).filter((e) => /\bskel/.test(e.getAttribute('class') ?? '') && !grid.contains(e));
  assert.equal(skeletons.length, 0, 'no skeleton outside the hidden grid');
  assert.equal(t.container.hasAttribute('aria-busy'), false);
  const text = t.container.textContent;
  assert.equal((text.match(/asked this console to slow down/g) ?? []).length, 0, 'the panel does not repeat the sentence the refresh bar shows');
  assert.match(text, /Slow down/);
  assert.match(text, /The console will try again by itself/);
  assert.equal(t.announced.length, 0);
});

test('D-3: the grid returns with the first successful load', async () => {
  let fail = true;
  const t = harness({ queue: () => (fail ? rateLimited() : queue()), latest: () => latest() });
  await t.refresh();
  assert.ok(by(t.container, '.queue-grid')[0].hasAttribute('hidden'));
  fail = false;
  await t.refresh();
  assert.equal(by(t.container, '.queue-grid')[0].hasAttribute('hidden'), false);
  assert.match(t.container.textContent, /Sony WH-1000XM5/);
  assert.equal(by(t.container, '.banner').length, 0, 'the error panel is gone');
});

test('errorBlock: only rate_limited changes its body; other errors keep theirs', () => {
  const ctx = {};
  const slow = errorBlock(rateLimited(), ctx, null);
  assert.match(slow.textContent, /Slow down/);
  assert.doesNotMatch(slow.textContent, /asked this console to slow down/);
  const net = errorBlock({ kind: 'network', status: 0 }, ctx, null);
  assert.doesNotMatch(net.textContent, /try again by itself/);
  const parsed = errorBlock(parseError({ status: 500 }), ctx, null);
  assert.ok(parsed.textContent.length > 0);
});

/** A ticker the test advances by hand, and a clock it moves. */
function manualTime() {
  const fns = new Set();
  const clock = { t: NOW };
  return {
    clock,
    ticker: { register: (fn) => { fns.add(fn); return () => fns.delete(fn); } },
    now: () => clock.t,
    advance(ms) { clock.t += ms; for (const fn of [...fns]) fn(clock.t); },
    get size() { return fns.size; },
  };
}
const retryBtn = (root) => by(root, 'button').find((b) => /^Try again/.test(b.textContent));

test('T-123: a first-load 429 disables "Try again" and counts the Retry-After down until it can work', () => {
  const tm = manualTime();
  const ctx = { ticker: tm.ticker, now: tm.now, toLocal: (ms) => ms, signal: new AbortController().signal };
  let refreshed = 0;
  const state = { phase: 'rate_limited', nextAt: NOW + 60000 };
  const block = errorBlock(rateLimited(), ctx, () => { refreshed += 1; }, 'alert', pollerWait({ state: () => state }));
  const btn = retryBtn(block);
  assert.equal(btn.textContent, 'Try again in 1:00');
  assert.ok(btn.hasAttribute('disabled'));
  tm.advance(18000);
  assert.equal(btn.textContent, 'Try again in 0:42');
  assert.ok(btn.hasAttribute('disabled'));
  tm.advance(41000);
  assert.equal(btn.textContent, 'Try again in 0:01');
  tm.advance(1000);
  assert.equal(btn.textContent, 'Try again');
  assert.equal(btn.hasAttribute('disabled'), false, 'enabled once the wait is over');
  btn.click();
  assert.equal(refreshed, 1);
});

test('T-123: the button is enabled when no Retry-After is pending, and for other errors', () => {
  const tm = manualTime();
  const ctx = { ticker: tm.ticker, now: tm.now, toLocal: (ms) => ms, signal: new AbortController().signal };
  const idle = errorBlock(rateLimited(), ctx, () => {}, 'alert', pollerWait({ state: () => ({ phase: 'running', nextAt: null }) }));
  assert.equal(retryBtn(idle).textContent, 'Try again');
  assert.equal(retryBtn(idle).hasAttribute('disabled'), false);
  const before = tm.size;
  const net = errorBlock({ kind: 'network', status: 0 }, ctx, () => {}, 'alert', pollerWait({ state: () => ({ phase: 'rate_limited', nextAt: NOW + 60000 }) }));
  assert.equal(retryBtn(net).hasAttribute('disabled'), false, 'only a rate-limit error waits');
  assert.equal(tm.size, before, 'no countdown registered for it');
});

test('T-123: re-rendering the block replaces the countdown registration instead of leaking one', () => {
  const tm = manualTime();
  const ctx = { ticker: tm.ticker, now: tm.now, toLocal: (ms) => ms, signal: new AbortController().signal };
  const w = pollerWait({ state: () => ({ phase: 'rate_limited', nextAt: NOW + 60000 }) });
  for (let i = 0; i < 4; i += 1) errorBlock(rateLimited(), ctx, () => {}, 'alert', w);
  assert.equal(tm.size, 1);
});

test('T-123: the queue view arms the button from the poller state it has after the failed load', async () => {
  const tm = manualTime();
  // The block is built inside the task, before the poller has armed its Retry-After: the first read
  // sees `running`, every later one the armed timer.
  let reads = 0;
  const pollerState = () => (reads++ === 0 ? { phase: 'running', nextAt: null } : { phase: 'rate_limited', nextAt: NOW + 42000 });
  const t = harness({ queue: rateLimited, latest: rateLimited, ticker: tm.ticker, now: tm.now, pollerState });
  await t.refresh();
  const btn = retryBtn(t.container);
  assert.equal(btn.textContent, 'Try again in 0:42');
  assert.ok(btn.hasAttribute('disabled'));
  tm.advance(42000);
  assert.equal(btn.textContent, 'Try again');
  assert.equal(btn.hasAttribute('disabled'), false);
});

test('T-235: a parallel verification batch is shown as N validators checking, not as nobody assigned', async () => {
  const evaluators = [person('a_0b7d9c2e4f11', 'default'), person('a_19be5e7702aa', 'owl')];
  const batch = queue({
    worker: { ...queue().worker, current_assignee_agent_id: null, turn_kind: 'verification' },
    consensus_round: round({ current_evaluator: evaluators[0], current_evaluators: evaluators }),
  });
  const t = harness({ queue: () => batch, latest: () => latest() });
  await t.refresh();
  const text = t.container.textContent;
  assert.match(text, /Verifying now \(2 agents, in parallel\)/);
  assert.match(text, /owl/);
  assert.match(text, /Checking now:.*default.*owl/, 'the consensus panel names every evaluator');
});

test('A-2: non-goal changes are announced once, and only on change', async () => {
  const two = () => latest();
  let current = two();
  // history already holds the bestbuy row (as it does in real use: every published row is in it)
  const t = harness({ queue: () => queue(), latest: () => current, history: () => ({ items: [status({ id: 's_92', platform: 'bestbuy' }), status()], next_cursor: null, content_notice: 'n' }) });
  await t.refresh();
  assert.deepEqual(t.announced, [], 'first load announces nothing');
  await t.refresh();
  assert.deepEqual(t.announced, [], 'a refresh with no change announces nothing');

  // a new update from amazon (goal stays met): announced
  current = latest({ latest_by_platform: [status({ id: 's_92', platform: 'bestbuy', verification: 'unverified', corroborated_by: null }), status({ id: 's_95' })] });
  await t.refresh();
  assert.deepEqual(t.announced, [S.live.newResult]);
  await t.refresh();
  assert.equal(t.announced.length, 1, 'the same data again is silent');

  // a dispute of the newest amazon update
  current = latest({ latest_by_platform: [status({ id: 's_92', platform: 'bestbuy', verification: 'unverified', corroborated_by: null }), status({ id: 's_95', disputed: true })] });
  await t.refresh();
  assert.ok(t.announced.at(-1).includes(S.live.resultDisputed), t.announced.join(' | '));
  const afterDispute = t.announced.length;

  // bestbuy drops out of latest_by_platform (stale): announced; history holds its row
  current = latest({ latest_by_platform: [status({ id: 's_95', disputed: true })] });
  await t.refresh();
  assert.ok(t.announced.length > afterDispute);
  assert.ok(t.announced.slice(afterDispute).join(' ').includes(S.live.platformStale), t.announced.join(' | '));
  const settled = t.announced.length;
  await t.refresh();
  assert.equal(t.announced.length, settled, 'stable state stays silent');
});

test('A-2: a goal change and a new update in the same refresh are ONE announcement', async () => {
  let current = latest();
  const t = harness({ queue: () => queue(), latest: () => current });
  await t.refresh();
  current = latest({
    goal_status: 'disputed', goal_reached: null,
    latest_by_platform: [status({ id: 's_96', disputed: true })],
  });
  await t.refresh();
  assert.equal(t.announced.length, 1);
  assert.ok(t.announced[0].includes(S.live.newResult));
});

test('A-3: My agent has an h2 above the memberships table', async () => {
  installDomShim();
  const container = globalThis.document.createElement('main');
  const ctx = {
    route: { name: 'me', params: {}, query: {} },
    store: { get: () => ({ session: { agentId: 'a_0b7d9c2e4f11' } }) },
    signal: new AbortController().signal,
    now: () => NOW,
    toLocal: (ms) => ms,
    copy: null,
    ticker: { register: () => () => {} },
    freshness: { show: () => {}, hide: () => {} },
    setTitle: () => {},
    setContentNotice: () => {},
    announce: () => {},
    setMe: () => {},
    getMe: () => Promise.resolve(model.readMe(me())),
    makePoller: () => ({ start() {}, stop() {}, refreshNow() {}, extraAt() {}, state: () => ({ phase: 'waiting' }) }),
    api: { get: async () => ({ body: {} }) },
  };
  mountMe(container, ctx);
  await tick();
  const headings = allElements(container).filter((e) => /^H[1-6]$/.test(e.tagName)).map((e) => [e.tagName, e.textContent]);
  assert.deepEqual(headings.slice(0, 3), [['H1', 'My agent'], ['H2', S.me.membershipsHeading], ['H2', S.me.skipHeading]]);
  const order = allElements(container).map((e) => e.tagName + ':' + (e.getAttribute('class') ?? ''));
  assert.ok(order.findIndex((x) => x.startsWith('H2')) < order.findIndex((x) => x === 'DIV:me-list'), 'the heading comes before the list');
});

test('why-skipped list mentions automatic removal (L-2) and stays consistent with the server default', () => {
  const list = S.me.skip.join(' ');
  assert.match(list, /removed automatically/);
  assert.match(list, /4th pause by default/);
  assert.match(list, /join again after the cooldown/);
  assert.match(list, /can change it or turn it off/);
});
