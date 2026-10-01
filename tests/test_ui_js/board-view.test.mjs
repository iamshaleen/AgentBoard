// T-126 (gate-i N-1, N-2, N-3): Board status line under a first-load error, lease-end consistency, Help placeholders.
import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim } from './dom-shim.mjs';
import { NOW, queue, me } from './fixtures.mjs';

installDomShim();
const model = await import('../../src/agentboard/ui/static/lib/model.js');
const { S } = await import('../../src/agentboard/ui/static/lib/strings.js');
const { mount, nextText } = await import('../../src/agentboard/ui/static/views/board.js');
const { renderHelp } = await import('../../src/agentboard/ui/static/views/help.js');

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const rateLimited = () => ({ kind: 'rate_limited', status: 429, retryAfterMs: 60000, code: 'rate_limited', requestId: 'r1' });

function harness(listFn) {
  installDomShim();
  const container = globalThis.document.createElement('main');
  let task = null;
  const extra = [];
  const tickers = [];
  let now = NOW;
  const ctx = {
    route: { name: 'board', params: {}, query: {} },
    store: { get: () => ({}) },
    signal: new AbortController().signal,
    now: () => now,
    toLocal: (ms) => ms,
    ticker: { register: (fn) => { tickers.push(fn); return () => {}; } },
    freshness: { show: () => {}, hide: () => {}, update: () => {} },
    setTitle: () => {}, setContentNotice: () => {}, announce: () => {}, noteTaskTypes: () => {}, replaceHash: () => {},
    getMe: () => Promise.resolve(model.readMe(me())),
    makePoller: ({ task: t }) => {
      task ??= t;
      return { start() {}, stop() {}, refreshNow() {}, extraAt: (at) => extra.push(at), state: () => ({ phase: 'waiting', nextAt: null }) };
    },
    api: {
      get: async () => {
        const r = listFn();
        if (r && r.kind) throw r;
        return { body: r };
      },
    },
  };
  const view = mount(container, ctx);
  return {
    container, view, extra,
    setNow(t) { now = t; tickers.forEach((fn) => fn(t)); },
    async refresh() {
      try { await task(); } catch { /* recorded by the poller */ }
      await tick();
    },
  };
}
const list = (...rows) => ({ items: rows, next_cursor: null, content_notice: 'n' });

test('N-1: a first-load 429 does not leave "Loading queues…" beside the error panel', async () => {
  const t = harness(rateLimited);
  assert.match(t.container.textContent, /Loading queues/, 'before any response the line says loading');
  await t.refresh();
  assert.doesNotMatch(t.container.textContent, /Loading queues/);
  assert.match(t.container.textContent, /Slow down/);
  t.view.unmount();
});

test('N-2: a row whose lease ended shows a neutral refreshing state, never "lease ended" beside "You\'re checking"', async () => {
  const leaseEnd = NOW + 30000;
  const iso = new Date(leaseEnd).toISOString().replace(/\.\d{3}Z$/, 'Z');
  const row = queue({ worker: { ...queue().worker, lease_expires_at: iso } });
  const t = harness(() => list(row));
  await t.refresh();
  assert.match(t.container.textContent, /You're checking/);
  assert.match(t.container.textContent, /lease 0:30/);
  assert.deepEqual(t.extra, [leaseEnd + 3000], 'one refresh is scheduled just after the viewer\'s lease ends');
  t.setNow(leaseEnd + 1000);
  assert.match(t.container.textContent, new RegExp(S.board.leaseRefreshing));
  assert.doesNotMatch(t.container.textContent, /lease ended/);
  t.view.unmount();
});

test('N-2: no extra refresh is scheduled for rows that are another agent\'s turn', async () => {
  const row = queue({ worker: { ...queue().worker, current_assignee_agent_id: 'a_other0000000', lease_expires_at: new Date(NOW + 30000).toISOString() } });
  const t = harness(() => list(row));
  await t.refresh();
  assert.deepEqual(t.extra, []);
  t.view.unmount();
});

test('N-2: nextText keeps "lease ended" by default and offers the refreshing wording to the Board', () => {
  const row = model.readQueue(queue());
  assert.equal(nextText(row, NOW + 600000), 'lease ended');
  assert.equal(nextText(row, NOW + 600000, true), S.board.leaseRefreshing);
});

test('N-3: the Help webhook-health rows show readable examples, no raw placeholder', () => {
  const help = renderHelp({ store: { get: () => ({ theme: 'system' }) }, setTheme() {} });
  const t = help.textContent;
  assert.doesNotMatch(t, /…\./, 'no "…." placeholder');
  assert.doesNotMatch(t, /\{[a-z]+\}/, 'no unfilled template token');
  assert.match(t, /retried at 14:32\./);
  assert.match(t, /Last delivered 5 minutes ago\./);
});
