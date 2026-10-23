// Real app.js in a fresh Node process. Only browser services and network responses are fixtures.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { installDomShim, sinks, allElements } from './dom-shim.mjs';
import { queue, status, latest, me, account, NOW } from './fixtures.mjs';
import { S } from '../../src/agentboard/ui/static/lib/strings.js';
import { FEATURES } from '../../src/agentboard/ui/static/lib/features.js';
const scenario = process.argv[2];
FEATURES.email = scenario === 'mail-on' || scenario.includes('mail-adopt');
const doc = installDomShim();
const el = (tag, id, parent = doc.body) => { const n = doc.createElement(tag); n.setAttribute('id', id); parent.appendChild(n); return n; };
el('header', 'site-header'); el('div', 'mail-banner-slot');
const main = el('main', 'main'); el('div', 'notice-slot', main); el('div', 'freshness-slot', main);
const view = el('div', 'view', main); el('footer', 'site-footer'); el('div', 'live');
const events = new Map();
globalThis.addEventListener = (name, fn) => { if (!events.has(name)) events.set(name, []); events.get(name).push(fn); };
const emit = (name, args = {}) => (events.get(name) ?? []).forEach((fn) => fn({ type: name, ...args }));
Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { onLine: true, clipboard: { writeText: async () => {} } } });
const storage = new Map();
if (scenario.includes('restore')) storage.set('agentboard.console.key', scenario.endsWith('session') ? 'abs_synthetic_RESTORE_012345678901234567890' : 'ab_synthetic_RESTORE_012345678901234567890');
globalThis.sessionStorage = { getItem: (k) => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)), removeItem: (k) => storage.delete(k) };
let hash = scenario.includes('mail-adopt') ? '#/verify-email?token=abv_synthetic_012345678901234567890' : scenario === 't243-public' || scenario === 't243-root-login' || scenario.includes('restore') ? '#/' : scenario === 't243-legacy' ? '#/?Q=%20sony%20&token=SECRET&unknown=1' : scenario.startsWith('mail') ? '#/verify-email?token=abv_synthetic_012345678901234567890' : '#/product/q_sony';
const historyEntries = [hash]; let index = 0;
globalThis.location = { get hash() { return hash; }, set hash(h) { hash = h; historyEntries.splice(++index); historyEntries.push(h); emit('hashchange'); } };
globalThis.history = { replaceState(_a, _b, h) { hash = h; historyEntries[index] = h; },
  back() { if (index > 0) { hash = historyEntries[--index]; emit('hashchange'); } },
  forward() { if (index + 1 < historyEntries.length) { hash = historyEntries[++index]; emit('hashchange'); } } };
let now = NOW; Date.now = () => now;
const timers = new Map(); let timerId = 0;
globalThis.setTimeout = (fn, ms) => { const id = ++timerId; timers.set(id, { fn, ms, at: now + ms }); return id; };
globalThis.clearTimeout = (id) => timers.delete(id);
const intervals = new Map();
globalThis.setInterval = (fn, ms) => { const id = ++timerId; intervals.set(id, { fn, ms, at: now + ms }); return id; };
globalThis.clearInterval = (id) => intervals.delete(id);
const settle = async () => { for (let i = 0; i < 16; i++) await new Promise((r) => setImmediate(r)); };
async function advance(ms) {
  const end = now + ms;
  for (let guard = 0; guard < 10000; guard++) {
    const due = [...timers.entries()].map(([id, t]) => ({ id, t, repeat: false }))
      .concat([...intervals.entries()].map(([id, t]) => ({ id, t, repeat: true })))
      .filter(({ t }) => t.at <= end).sort((a, b) => a.t.at - b.t.at)[0];
    if (!due) { now = end; await settle(); return; }
    now = due.t.at;
    if (due.repeat) due.t.at += due.t.ms; else timers.delete(due.id);
    due.t.fn(); await settle();
  }
  throw new Error('timer loop');
}
const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r; }); return { resolve, promise }; };
const membership = deferred(), body = deferred();
let unauthorized = false, membershipPending = scenario.startsWith('late-membership'), bodyPending = scenario === 'late-body';
const calls = [], bearers = [];
const heldAuth = deferred(); let authHeld = false;
const postHeld = /t243-(stale|same)-(login|signup)/.test(scenario);
const verificationHeld = /t243-(key-verify|session-verify|signup-verify|restore|mail-adopt)/.test(scenario);
let holdNextVerification = verificationHeld && !scenario.endsWith('current') && !scenario.includes('restore-expired');
let logoutHeld = false; const heldLogout = deferred();
const sessionMe = () => ({ ...me(), agent_id: null, user_id: 'u_test', email: 'test@example.test', agents: [] });
const authBody = { session: { token: 'abs_synthetic_OLD_012345678901234567890' }, api_key: { api_key: 'ab_synthetic_STALE_CREATED_012345678901234567890' } };

const queueFixture = () => {
  const q = queue();
  if (scenario.startsWith('t243-r1-')) q.worker = { ...q.worker, assigned_at: new Date(now - 60000).toISOString(), lease_expires_at: new Date(now + 600000).toISOString() };
  return q;
};
const response = (data, code = 200) => new Response(JSON.stringify(data), { status: code, headers: { 'Content-Type': 'application/json' } });
globalThis.fetch = async (url, init) => {
  const u = new URL(url, 'http://fixture.test'); calls.push(u.pathname); bearers.push(init.headers.Authorization ?? null);
  if (postHeld && !authHeld && (u.pathname === '/v1/auth/login' || u.pathname === '/v1/auth/signup')) { authHeld = true; return heldAuth.promise; }
  if (unauthorized && u.pathname.startsWith('/v1/queues')) return response({ error: { code: 'invalid_key' } }, 401);
  if (u.pathname === '/v1/auth/login') return response({ session: { token: scenario.endsWith('replacement-session') && calls.filter((p) => p === '/v1/auth/login').length > 1 ? 'abs_synthetic_REPLACEMENT_012345678901234567890' : 'abs_synthetic_012345678901234567890' } });
  if (u.pathname === '/v1/auth/signup') return response({ session: { token: 'abs_synthetic_012345678901234567890' }, api_key: { api_key: 'ab_synthetic_CREATED_012345678901234567890' } });
  if (u.pathname === '/v1/auth/logout') {
    if (scenario.startsWith('t243-signout-everywhere') && JSON.parse(init.body).all && !logoutHeld) { logoutHeld = true; return heldLogout.promise; }
    return response({});
  }
  if (u.pathname === '/v1/account/key/reveal') return new Response(JSON.stringify({ error: { code: 'rate_limited', details: { bucket: 'key_reveal' } } }), { status: 429, headers: { 'Content-Type': 'application/json', 'Retry-After': '7' } });
  if (u.pathname === '/v1/me') {
    if (scenario.includes('restore-expired') && calls.filter((p) => p === '/v1/me').length === 1) return response({ error: { code: 'invalid_key' } }, 401);
    if (u.searchParams.get('limit') === '1' && holdNextVerification) { holdNextVerification = false; authHeld = true; return heldAuth.promise; }
    if (u.searchParams.get('limit') === '100' && membershipPending) return { ok: true, headers: new Headers({ 'Content-Type': 'application/json' }), json: () => membership.promise };
    return response(init.headers.Authorization?.startsWith('Bearer abs_') ? sessionMe() : me());
  }
  if (u.pathname === '/v1/account') return response(account());
  if (u.pathname === '/v1/queues') {
    if (bodyPending) return { ok: true, headers: new Headers({ 'Content-Type': 'application/json' }), json: () => body.promise };
    return response({ items: scenario === 't243-legacy' && u.searchParams.get('q') === 'camera' ? [] : [queueFixture()], next_cursor: null, content_notice: 'T241 loaded queues' });
  }
  if (u.pathname.endsWith('/status/latest')) return response(latest());
  if (u.pathname.endsWith('/status')) return response({ items: [status()], next_cursor: null });
  if (u.pathname.endsWith('/webhook/deliveries')) return response({ items: [], next_cursor: null });
  if (u.pathname.startsWith('/v1/queues/')) return response(queueFixture());
  if (u.pathname.endsWith('/email-token/inspect')) return response(scenario.includes('mail-adopt') ? { purpose: 'verify', email: 'test@example.test', already_confirmed: false } : { purpose: 'verify_email', state: 'expired' });
  return response({});
};
const input = (id, value) => { const n = doc.getElementById(id); assert.ok(n, id); n.value = value; };
const clickText = (text) => { const n = view.querySelectorAll('button').find((b) => b.textContent === text); assert.ok(n, text); n.click(); };
const submit = (id) => { let n = doc.getElementById(id); while (n && n.localName !== 'form') n = n.parentNode; assert.ok(n, 'form ' + id); n.dispatchEvent({ type: 'submit', preventDefault() {} }); };
const navigate = async (h) => { now += 60000; location.hash = h; await settle(); };
let observedTicker = null, observedMakeCtx = null, executedCallbacks = 0;
if (scenario.startsWith('t243-r1-')) {
  // Inspect the actual module closure in memory; no production test export or source mutation.
  const appUrl = new URL('../../src/agentboard/ui/static/app.js', import.meta.url);
  const source = (await readFile(appUrl, 'utf8')).replace(/from '(\.[^']+)'/g, (_m, spec) => `from '${new URL(spec, appUrl).href}'`);
  const module = await import('data:text/javascript;base64,' + Buffer.from(source + '\nexport { ticker, makeCtx };').toString('base64'));
  observedTicker = module.ticker;
  observedMakeCtx = module.makeCtx;
  const register = observedTicker.register;
  observedTicker.register = (fn, ...rest) => register((t) => { executedCallbacks++; fn(t); }, ...rest);
} else await import('../../src/agentboard/ui/static/app.js');
await settle();
assert.doesNotMatch(view.textContent, /Something went wrong/);
if (scenario.startsWith('t243-')) {
  const keyLogin = async () => {
    doc.getElementById('tab-key').click(); input('key', 'ab_synthetic_NEW_012345678901234567890'); submit('key'); await settle();
  };
  const emailLogin = async () => { input('email', 'test@example.test'); input('password', 'Synthetic-password-123'); submit('email'); await settle(); };
  if (scenario.startsWith('t243-r1-')) {
    await keyLogin();
    const route = scenario.endsWith('shopping') ? '#/trends/shopping' : scenario.endsWith('queue') ? '#/queue/q_sony' : '#/board';
    await navigate(route);
    const ticker = observedTicker, baseline = ticker.size, sizes = [baseline];
    let detachedWrites = 0;
    const watched = new WeakSet();
    const watchDetached = (roots) => {
      for (const root of roots) {
        assert.equal(view.contains(root), false, 'replaced subtree really detached');
        for (const node of allElements(root)) {
          if (watched.has(node)) continue;
          watched.add(node);
          let proto = node, desc;
          while (proto && !desc) { desc = Object.getOwnPropertyDescriptor(proto, 'textContent'); proto = Object.getPrototypeOf(proto); }
          Object.defineProperty(node, 'textContent', { get() { return desc.get.call(this); }, set(value) { detachedWrites++; desc.set.call(this, value); } });
          const set = node.setAttribute;
          node.setAttribute = function (...args) { detachedWrites++; return set.apply(this, args); };
        }
      }
    };
    const oldNodes = () => route.startsWith('#/queue') ? [...view.querySelectorAll('progress'), ...view.querySelectorAll('.countdown')]
      : [view.querySelector('.board-table'), view.querySelector('.board-cards')];
    const tick = async () => {
      const before = executedCallbacks, count = ticker.size;
      await advance(1000);
      assert.equal(executedCallbacks - before, count, 'actual executions equal active callbacks, not interval handles');
      assert.equal(detachedWrites, 0, 'detached countdown/progress nodes never tick');
    };
    assert.ok(baseline >= 2);
    if (!route.startsWith('#/queue')) {
      for (let i = 0; i < 4; i++) {
        const nodes = oldNodes(); const sort = doc.getElementById('f-sort'); sort.value = i % 2 ? 'title' : 'next';
        sort.dispatchEvent({ type: 'change' }); await settle(); watchDetached(nodes);
        sizes.push(ticker.size); assert.equal(ticker.size, baseline, JSON.stringify({ route, sizes })); await tick();
      }
    }
    for (let i = 0; i < 4; i++) {
      await advance(61000); // exercise scheduled refresh as well as explicit successful refresh
      sizes.push(ticker.size); assert.equal(ticker.size, baseline, JSON.stringify({ route, sizes }));
      const nodes = oldNodes(), before = calls.length;
      doc.getElementById('freshness-slot').querySelectorAll('button')[0].click(); await settle();
      assert.ok(calls.length > before, 'refresh made real fixture requests'); watchDetached(nodes);
      sizes.push(ticker.size); assert.equal(ticker.size, baseline, JSON.stringify({ route, sizes })); await tick();
    }
    const ctx = observedMakeCtx({ name: 'ticker-ownership-probe' });
    const cancelled = new AbortController(); cancelled.abort();
    ctx.ticker.register(() => assert.fail('already aborted child ticked'), cancelled.signal);
    assert.equal(ticker.size, baseline);
    let ownedTicks = 0;
    const child = new AbortController(); ctx.ticker.register(() => ownedTicks++, child.signal);
    assert.equal(ticker.size, baseline + 1); await tick(); assert.equal(ownedTicks, 1);
    child.abort(); assert.equal(ticker.size, baseline); await tick(); assert.equal(ownedTicks, 1);
    // A live child and a caller with no child signal must both be cleaned up by the route.
    const survivingChild = new AbortController(); ctx.ticker.register(() => ownedTicks++, survivingChild.signal);
    const off = ctx.ticker.register(() => ownedTicks++); assert.equal(ticker.size, baseline + 2);
    off(); off(); assert.equal(ticker.size, baseline + 1); // explicit cleanup is idempotent
    ctx.ticker.register(() => ownedTicks++);
    await navigate('#/about'); assert.equal(survivingChild.signal.aborted, false);
    ctx.ticker.register(() => assert.fail('obsolete route registered new work'), new AbortController().signal);
 assert.equal(ticker.size, 0); const before = executedCallbacks; await advance(5000);
    assert.equal(executedCallbacks, before); assert.equal(detachedWrites, 0);
    assert.equal(ownedTicks, 1); assert.deepEqual(sizes, sizes.map(() => baseline));
  } else if (scenario.startsWith('t243-signout-everywhere-navigation')) {
    input('email', 'test@example.test'); input('password', 'Synthetic-password-123'); doc.getElementById('remember-acct').checked = true;
    submit('email'); await settle(); assert.ok(storage.has('agentboard.console.key'));
    await navigate('#/account'); clickText('Sign out everywhere'); await settle(); assert.equal(logoutHeld, true);
    await navigate(scenario.endsWith('help') ? '#/help' : '#/about'); const at = location.hash;
    heldLogout.resolve(response({})); await settle();
    assert.equal(doc.getElementById('signout'), null, 'successful global logout clears same session after navigation');
    assert.equal(storage.has('agentboard.console.key'), false, 'revoked remembered session cleared');
    assert.equal(location.hash, at); const before = calls.length; await advance(300000); assert.equal(calls.length, before);
  } else if (scenario.includes('restore-expired')) {
    assert.equal(storage.has('agentboard.console.key'), false); assert.equal(location.hash, '#/');
    assert.ok(view.textContent.includes(scenario.endsWith('session') ? S.acct.savedGone : S.signin.savedGone));
    const selected = doc.getElementById(scenario.endsWith('session') ? 'tab-email' : 'tab-key'); assert.equal(selected.getAttribute('aria-selected'), 'true');
    assert.equal(view.querySelectorAll('h1').length, 1); await keyLogin(); assert.ok(doc.getElementById('signout'));
  } else if (scenario === 't243-public') {
    for (const h of ['#/', '#/landing', '#/trends', '#/trends/shopping', '#/trends/finance', '#/trends/travel', '#/help', '#/about', '#/?token=SECRET&unknown=1']) {
      await navigate(h); assert.equal(calls.length, 0, h); assert.ok(view.querySelector('h1'));
    }
    await navigate('#/board'); assert.ok(doc.getElementById('email')); assert.equal(calls.length, 0);
  } else if (scenario === 't243-legacy') {
    assert.equal(location.hash, '#/board?q=sony'); await keyLogin(); assert.equal(location.hash, '#/board?q=sony');
    const f = doc.getElementById('f-q'); assert.equal(f.value, 'sony');
    f.value = 'camera'; f.dispatchEvent({ type: 'keydown', key: 'Enter' }); await settle();
    assert.match(location.hash, /^#\/board\?/); clickText('Clear filters'); await settle(); assert.equal(location.hash, '#/board');
  } else if (scenario === 't243-root-login') {
    await emailLogin(); assert.equal(location.hash, '#/'); assert.equal(view.querySelectorAll('h1').length, 1);
    assert.equal(view.querySelectorAll('form').length, 0); assert.ok(view.querySelectorAll('a').some((a) => a.textContent === 'Account'));
    await navigate('#/trends'); assert.match(view.textContent, /Sony/);
    doc.getElementById('signout').click(); await settle(); assert.match(view.textContent, /Sign in to view queues/); assert.doesNotMatch(view.textContent, /Sony/);
    const count = calls.length; await advance(300000); assert.equal(calls.length, count); assert.equal(intervals.size, 0);
  } else if (scenario.startsWith('t243-ticker-')) {
    await emailLogin(); await navigate(scenario.endsWith('me') ? '#/me' : '#/account');
    assert.match(view.textContent, /Your account/); assert.ok(doc.getElementById('notice-slot').textContent);
    clickText('Show key'); const form = view.querySelector('form.inline-form');
    form.querySelector('input').value = 'Synthetic-password-123'; form.dispatchEvent({ type: 'submit', preventDefault() {} }); await settle();
    const button = form.querySelector('button[type="submit"]'); assert.equal(button.disabled, true); assert.equal(intervals.size, 1);
    // Account's composed membership freshness dispatches the real Pause action.
    assert.equal(doc.getElementById('freshness-slot').querySelector('.freshness').hidden, false);
    const pause = doc.getElementById('freshness-slot').querySelectorAll('button').at(-1); pause.click();
    assert.equal(intervals.size, 1);
    doc.hidden = true; doc.dispatchEvent({ type: 'visibilitychange' }); assert.equal(intervals.size, 0);
    await advance(3000); assert.equal(button.disabled, true);
    emit('offline'); emit('online'); assert.equal(intervals.size, 0);
    doc.hidden = false; doc.dispatchEvent({ type: 'visibilitychange' }); assert.equal(intervals.size, 1);
    emit('offline'); assert.equal(intervals.size, 1); emit('online'); assert.equal(intervals.size, 1);
    const count = calls.length; await advance(8000); assert.equal(button.disabled, false); assert.equal(calls.length, count);
    await navigate('#/about'); assert.equal(intervals.size, 0); await advance(300000); assert.equal(calls.length, count);
  } else if (scenario === 't243-mail-adopt-current') {
    input('vf-email', 'test@example.test'); input('vf-pw', 'Synthetic-password-123'); submit('vf-email'); await settle();
    assert.equal(location.hash, '#/verify-email'); assert.ok(doc.getElementById('signout'));
    assert.equal(view.querySelectorAll('form').length, 0); assert.ok(view.querySelectorAll('a').some((a) => a.getAttribute('href') === '#/board'));
    assert.ok(calls.includes('/v1/account'));
  } else if (scenario === 't243-signout-everywhere' || scenario.endsWith('replacement-session')) {
    await emailLogin(); await navigate('#/account'); clickText('Sign out everywhere'); await settle(); assert.equal(logoutHeld, true);
    await navigate('#/'); doc.getElementById('signout').click(); await settle();
    if (scenario.endsWith('replacement-session')) { doc.getElementById('remember-acct').checked = true; await emailLogin(); } else await keyLogin();
    const before = doc.body.textContent, at = location.hash;
    heldLogout.resolve(response({})); await settle(); assert.equal(doc.body.textContent, before); assert.equal(location.hash, at); assert.ok(doc.getElementById('signout'));
    if (scenario.endsWith('replacement-session')) {
      assert.equal(storage.get('agentboard.console.key'), 'abs_synthetic_REPLACEMENT_012345678901234567890');
      await navigate('#/account'); assert.equal(bearers.at(-1), 'Bearer abs_synthetic_REPLACEMENT_012345678901234567890');
    }
  } else {
    if (!scenario.includes('restore')) {
      if (scenario.includes('mail-adopt')) { input('vf-email', 'test@example.test'); input('vf-pw', 'Synthetic-password-123'); submit('vf-email'); await settle(); }
      else if (scenario.includes('signup')) { clickText('Create an account'); input('su-email', 'test@example.test'); input('su-password', 'Synthetic-password-123'); input('su-confirm', 'Synthetic-password-123'); submit('su-email'); await settle(); }
      else if (scenario.includes('key-verify')) await keyLogin();
      else await emailLogin();
    }
    assert.equal(authHeld, true, 'old attempt reached delayed boundary');
    const oldForm = view.querySelector('form'), oldText = oldForm?.textContent;
    assert.doesNotMatch(doc.body.textContent, /CREATED/);
    if (scenario.includes('same-')) await keyLogin();
    else { await navigate('#/help'); await navigate('#/board'); await keyLogin(); }
    assert.ok(doc.getElementById('signout')); assert.equal(location.hash, scenario.includes('same-') ? '#/product/q_sony' : '#/board');
    if (scenario.endsWith('signout')) { doc.getElementById('signout').click(); await settle(); }
    await advance(1000); // settle the new view's live announcement and countdown before comparing old completion
    const before = doc.body.textContent, at = location.hash, active = doc.activeElement, count = calls.length;
    heldAuth.resolve(scenario.endsWith('failure') ? response({ error: { code: 'invalid_key' } }, 401) : response(postHeld ? authBody : sessionMe()));
    await settle();
    assert.equal(location.hash, at); assert.equal(doc.body.textContent, before); assert.equal(doc.activeElement, active); assert.equal(calls.length, count);
    if (oldForm) assert.equal(oldForm.textContent, oldText);
    assert.doesNotMatch(doc.body.textContent, /CREATED/);
    if (!scenario.endsWith('signout')) {
      assert.ok(doc.getElementById('signout')); await navigate('#/queue/q_sony'); assert.match(view.textContent, /Sony/);
      assert.equal(bearers.at(-1), 'Bearer ab_synthetic_NEW_012345678901234567890');
    } else assert.equal(doc.getElementById('signout'), null);
  }
} else if (scenario.startsWith('mail')) {
  assert.equal(location.hash.includes('token='), false);
  if (scenario === 'mail-off') { assert.equal(location.hash, '#/'); assert.equal(calls.length, 0); }
  else { assert.equal(location.hash, '#/verify-email'); assert.ok(calls.includes('/v1/auth/email-token/inspect')); }
} else if (scenario === 'signup') {
  clickText('Create an account'); input('su-email', 'test@example.test'); input('su-password', 'Synthetic-password-123'); input('su-confirm', 'Synthetic-password-123'); submit('su-email'); await settle();
  assert.equal(location.hash, '#/account'); assert.match(view.textContent, /ab_synthetic_CREATED/);
  await navigate('#/help'); await navigate('#/account'); assert.doesNotMatch(view.textContent, /ab_synthetic_CREATED/);
} else {
  // A real sign-in control enters the original deep link; auth/API/scheduler/mounts execute unchanged.
  assert.match(view.textContent, /Sign in/); doc.getElementById('tab-key').click();
  input('key', 'ab_synthetic_012345678901234567890'); submit('key'); await settle();
  assert.equal(location.hash, '#/product/q_sony'); assert.match(view.textContent, /Sony/);
  if (scenario === 'navigation') {
    for (const [h, expected] of [['#/landing', 'AgentBoard'], ['#/trends', 'Trends'], ['#/trends/shopping', 'Shopping'], ['#/trends/finance', 'Finance'], ['#/asset', 'Asset'], ['#/product/q_sony', 'Sony'], ['#/price-history/q_sony', 'Price history'], ['#/task/q_sony', 'Sony']]) {
      await navigate(h); assert.match(view.textContent, new RegExp(expected)); assert.ok(view.querySelector('h1')); assert.doesNotMatch(view.textContent, /Something went wrong/);
    }
    history.back(); await settle(); assert.equal(location.hash, '#/price-history/q_sony'); assert.match(view.textContent, /Price history/);
    history.forward(); await settle(); assert.equal(location.hash, '#/task/q_sony'); assert.match(view.textContent, /Sony/);
    await navigate('#/product'); assert.match(view.textContent, /Choose a queue/);
    await navigate('#/queue/q_sony'); assert.match(view.textContent, /Rotation/);
  } else if (scenario === 'auth-loss') {
    unauthorized = true; await navigate('#/task/q_sony'); assert.match(view.textContent, /Sign in/);
    const count = calls.length; await settle(); assert.equal(calls.length, count); assert.equal(storage.size, 0);
  } else if (scenario.startsWith('late-membership') || scenario === 'late-body') {
    if (scenario === 'late-body') await navigate('#/trends/shopping');
    if (scenario.endsWith('signout')) doc.getElementById('signout').click(); else await navigate('#/asset');
    await settle();
    const before = doc.body.textContent, count = calls.length;
    membershipPending = false; bodyPending = false; membership.resolve(me()); body.resolve({ items: [queue()], content_notice: 'LATE NOTICE' }); await settle();
    assert.equal(doc.body.textContent, before); assert.equal(calls.length, count); assert.doesNotMatch(doc.body.textContent, /LATE NOTICE/);
  }
}
assert.equal(sinks.calls.length, 0);
console.log(JSON.stringify({ scenario, requests: calls.length, passed: true }));
