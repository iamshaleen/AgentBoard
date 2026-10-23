import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim } from './dom-shim.mjs';
import { account, me, queue, latest, NOW } from './fixtures.mjs';
import { mount } from '../../src/agentboard/ui/static/views/account.js';
import { mount as mountMe } from '../../src/agentboard/ui/static/views/me.js';
import { S } from '../../src/agentboard/ui/static/lib/strings.js';
const settle = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setImmediate(r)); };
const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r; }); return { resolve, promise }; };
const error = { kind: 'server', status: 503, requestId: 'synthetic' };
const button = (root, text) => root.querySelectorAll('button').find((b) => b.textContent === text);
function fixture({ kind = 'session', profile, memberships, key } = {}) {
  installDomShim(); const root = document.createElement('main'), ctl = new AbortController();
  const titles = [], calls = [], pollers = [], effects = [], timers = new Map(); let serial = 0, taken = 0, hidden = 0;
  const membershipBody = () => kind === 'key' ? me() : { ...me(), agent_id: null, user_id: 'u_test', email: 'ok@example.test', agents: [{ agent_id: 'a_0b7d9c2e4f11' }] };
  const ctx = { signal: ctl.signal, setTitle: (s) => titles.push(s), now: () => NOW, toLocal: (x) => x, copy: null,
    store: { get: () => ({ session: { status: 'signed_in', kind, agentId: kind === 'key' ? 'a_0b7d9c2e4f11' : null, agentIds: ['a_0b7d9c2e4f11'] } }) },
    timers: { after(fn) { const id = ++serial; timers.set(id, fn); return id; }, cancel: (id) => timers.delete(id) },
    ticker: { register: () => () => {} }, announce: (s) => effects.push(s), setMe: (v) => effects.push(v), setContentNotice: (v) => effects.push(v),
    freshness: { show() {}, hide() { hidden++; } }, takePendingKey: () => { taken++; return null; },
    api: {
      getAccount: async () => { calls.push('profile'); return profile ? profile() : { body: account() }; },
      revealKey: async () => key ? key() : { body: { api_key: 'ab_synthetic_REVEALED_012345678901234567890' } },
      get: async (path, query) => {
        calls.push(path);
        if (path === '/v1/me') return memberships ? memberships(query) : { body: membershipBody() };
        return { body: path.endsWith('/latest') ? latest() : path.endsWith('/deliveries') ? { items: [] } : queue({ id: path.split('/')[3] }) };
      },
    },
    makePoller({ task, intervalMs }) {
      const p = { intervalMs, started: 0, stopped: 0, error: null,
        async refreshNow() { try { await task(); p.error = null; } catch (e) { p.error = e; } },
        start() { p.started++; return p.refreshNow(); }, stop() { p.stopped++; }, state: () => ({ phase: 'waiting' }) };
      pollers.push(p); return p;
    },
  };
  return { root, ctl, ctx, titles, calls, pollers, effects, timers, taken: () => taken, hidden: () => hidden };
}
for (const kind of ['key', 'session']) {
  test('T243 composed Account preserves profile, memberships and independent refresh: ' + kind, async () => {
    const t = fixture({ kind }); const v = mount(t.root, t.ctx); await settle();
    assert.deepEqual(t.titles, [S.views.account]); assert.equal(t.root.querySelectorAll('h1').length, 1);
    assert.match(t.root.querySelector('.account-memberships').textContent, /Memberships|Queues/);
    assert.match(t.root.textContent, /Sony/); assert.equal(t.taken(), 1);
    assert.equal(t.pollers.length, 2); assert.ok(t.pollers.every((p) => p.intervalMs === 300000));
    assert.equal(t.calls.filter((c) => c === 'profile').length, 1);
    let password, output;
    if (kind === 'session') {
      button(t.root, S.acct.changePassword).click(); password = t.root.querySelector('form input'); password.value = 'unsent-password';
      button(t.root, S.acct.showKey).click(); const form = t.root.querySelectorAll('form.inline-form').find((f) => f.textContent.includes(S.acct.confirmHeading));
      form.querySelector('input').value = 'Synthetic-password-123'; form.dispatchEvent({ type: 'submit', preventDefault() {} }); await settle();
      output = t.root.querySelector('output'); assert.ok(output); assert.equal(password.value, 'unsent-password');
    } else for (const text of [S.acct.showKey, S.acct.changePassword, S.acct.signOutEverywhere]) assert.equal(button(t.root, text), undefined);
    const before = t.calls.filter((c) => c === 'profile').length;
    await t.pollers[0].refreshNow(); await t.pollers[1].refreshNow(); await settle();
    assert.equal(t.calls.filter((c) => c === 'profile').length, before); assert.equal(t.taken(), 1);
    if (password) { assert.equal(password.value, 'unsent-password'); assert.equal(t.root.querySelector('output'), output); }
    // Existing row details/webhook logic is mounted, including its native controls.
    const details = t.root.querySelector('[data-fk="row:q_sony"]'); details.click();
    t.root.querySelector('[data-fk="hook:q_sony"]').click(); await settle();
    assert.ok(t.calls.includes('/v1/queues/q_sony/webhook/deliveries'));
    v.unmount(); assert.ok(t.pollers.every((p) => p.stopped === 1)); assert.equal(t.hidden(), 1); assert.equal(t.timers.size, 0);
  });
}
test('T243 profile and membership errors stay independent and retry without duplicating children', async () => {
  let failProfile = true;
  const t = fixture({ profile: async () => { if (failProfile) throw error; return { body: account() }; } });
  const v = mount(t.root, t.ctx); await settle();
  assert.equal(t.root.querySelector('.account-grid').hidden, true); assert.match(t.root.querySelector('.account-memberships').textContent, /Sony/);
  failProfile = false; button(t.root.querySelector('.account'), 'Try again').click(); await settle();
  assert.equal(t.root.querySelector('.account-grid').hidden, false); assert.equal(t.pollers.length, 2); v.unmount();
  let failMembership = true;
  const u = fixture({ memberships: async () => { if (failMembership) throw error; return { body: me() }; } });
  const w = mount(u.root, u.ctx); await settle();
  assert.ok(button(u.root, S.acct.changePassword)); assert.equal(u.pollers[0].error, error);
  failMembership = false; await u.pollers[0].refreshNow(); await settle();
  assert.match(u.root.querySelector('.account-memberships').textContent, /Sony/); assert.equal(u.calls.filter((c) => c === 'profile').length, 1); w.unmount();
});
test('T243 composed memberships preserve ten-row pages and active/past/all filters', async () => {
  const rows = Array.from({ length: 13 }, (_, i) => ({ queue_id: 'q_' + i, active: i !== 12, goal_type: 'back_in_stock' }));
  const t = fixture({ memberships: async () => ({ body: { ...me(), memberships: rows } }) });
  const v = mount(t.root, t.ctx); await settle();
  const child = t.root.querySelector('.account-memberships');
  assert.equal(child.querySelectorAll('.board-table tbody tr').length, 10);
  child.querySelector('[data-fk="next"]').click(); await settle(); assert.equal(child.querySelectorAll('.board-table tbody tr').length, 2);
  const filters = child.querySelectorAll('input[type=radio]');
  filters[1].dispatchEvent({ type: 'change' }); await settle(); assert.equal(child.querySelectorAll('.board-table tbody tr').length, 1);
  filters[2].dispatchEvent({ type: 'change' }); await settle(); assert.equal(child.querySelectorAll('.board-table tbody tr').length, 10); v.unmount();
});
test('T243 late profile, memberships and reveal after cleanup cannot write, poll or retain a key', async () => {
  const profile = deferred(), memberships = deferred();
  const t = fixture({ profile: () => profile.promise, memberships: () => memberships.promise });
  const v = mount(t.root, t.ctx); v.unmount();
  const text = t.root.textContent, count = t.calls.length, effects = t.effects.length;
  profile.resolve({ body: account() }); memberships.resolve({ body: me() }); await settle();
  assert.equal(t.root.textContent, text); assert.equal(t.calls.length, count); assert.equal(t.effects.length, effects);
  assert.equal(t.pollers[1].started, 0); assert.ok(t.pollers.every((p) => p.stopped === 1));
  const key = deferred(), u = fixture({ key: () => key.promise }); const w = mount(u.root, u.ctx); await settle();
  button(u.root, S.acct.showKey).click(); const form = u.root.querySelector('form'); form.querySelector('input').value = 'Synthetic-password-123';
  form.dispatchEvent({ type: 'submit', preventDefault() {} }); await settle(); w.unmount();
  const before = u.calls.length; key.resolve({ body: { api_key: 'ab_synthetic_MUST_NOT_SHOW' } }); await settle();
  assert.doesNotMatch(u.root.textContent, /MUST_NOT_SHOW/); assert.equal(u.calls.length, before); assert.equal(u.timers.size, 0);
});
test('T243 Me keeps standalone default and embedded title/cleanup contract', async () => {
  for (const embedded of [false, true]) {
    const t = fixture(); const v = mountMe(t.root, t.ctx, { embedded }); await settle();
    assert.equal(t.root.querySelectorAll('h1').length, embedded ? 0 : 1); assert.equal(t.titles.length, embedded ? 0 : 1);
    v.unmount(); assert.ok(t.pollers.every((p) => p.stopped === 1)); assert.equal(t.taken(), 0);
  }
});

for (const aiModel of ['gpt-6.1-sol', undefined, '<img src=x onerror=alert(1)>']) {
  test('integration: composed Account renders nullable AI model as text: ' + String(aiModel), async () => {
    const raw = me();
    raw.memberships[0].ai_model = aiModel;
    const t = fixture({ memberships: async () => ({ body: raw }) });
    const v = mount(t.root, t.ctx); await settle();
    t.root.querySelector('[data-fk="row:q_sony"]').click();
    const child = t.root.querySelector('.account-memberships');
    if (aiModel === undefined) assert.doesNotMatch(child.textContent, /AI model:|undefined/);
    else assert.ok(child.textContent.includes('AI model: ' + aiModel));
    assert.equal(child.querySelectorAll('img').length, 0);
    assert.equal(t.root.querySelectorAll('h1').length, 1);
    t.ctl.abort(); v.unmount();
    assert.ok(t.pollers.every((p) => p.stopped === 1));
    assert.equal(t.timers.size, 0);
  });
}
