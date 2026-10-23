// UI_SPEC 10: sign-in forms, Account view (key lifecycle), consensus panel, Board cell, shell, hostile text.
import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { installDomShim, allElements, sinks } from './dom-shim.mjs';
import { NOW, queue, status, round, consensus, account, person } from './fixtures.mjs';

import { FEATURES } from '../../src/agentboard/ui/static/lib/features.js';

FEATURES.email = true; // email features are off by default (T-192); the sign-in copy tests exercise them
installDomShim();
const model = await import('../../src/agentboard/ui/static/lib/model.js');
const { S } = await import('../../src/agentboard/ui/static/lib/strings.js');
const signin = await import('../../src/agentboard/ui/static/views/signin.js');
const { mount: mountAccount, renderAgentsTable, rateTemplate } = await import('../../src/agentboard/ui/static/views/account.js');
const { renderConsensus } = await import('../../src/agentboard/ui/static/views/consensus.js');
const { rotationCell, renderQueueCard } = await import('../../src/agentboard/ui/static/views/board.js');
const { identityLine, renderHeader } = await import('../../src/agentboard/ui/static/views/shell.js');
const { statusDetails, trustNode } = await import('../../src/agentboard/ui/static/views/queue.js');
const { UiError } = await import('../../src/agentboard/ui/static/lib/errors.js');
const { replace } = await import('../../src/agentboard/ui/static/dom.js');

const by = (root, sel) => root.querySelectorAll(sel);
const tick = (n = 3) => new Promise((resolve) => setTimeout(resolve, n));
const submit = (form) => form.dispatchEvent({ type: 'submit', preventDefault() {} });
const button = (root, text) => by(root, 'button').find((b) => b.textContent.trim() === text);
const PASSWORD = 'correct horse battery';
const KEY = 'ab_stubKEY2_0123456789abcdef0123456789abcdef';

// ------------------------------------------------------------------ sign-in forms
test('email login form: attributes, local checks (no request), clears the password, wrong-password copy', async () => {
  let calls = 0;
  let result = { ok: false, message: S.acct.invalidCredentials };
  const ui = signin.renderLoginForm({ onSubmit: async () => { calls += 1; return result; }, onSwitch() {} });
  assert.equal(ui.email.getAttribute('type'), 'email');
  assert.equal(ui.email.getAttribute('autocomplete'), 'username');
  assert.equal(ui.password.getAttribute('type'), 'password');
  assert.equal(ui.password.getAttribute('autocomplete'), 'current-password');
  for (const el of by(ui.form, 'input')) assert.equal(el.getAttribute('name'), null);
  assert.equal(ui.form.getAttribute('action'), null);
  assert.equal(ui.form.getAttribute('method'), null);
  let prevented = 0;
  const go = async () => { await ui.form.dispatchEvent({ type: 'submit', preventDefault() { prevented += 1; } }); await tick(); };
  await go();
  assert.equal(ui.err.textContent, S.acct.badEmail);
  ui.email.value = 'a@@b';
  await go();
  assert.equal(ui.err.textContent, S.acct.badEmail);
  ui.email.value = 'ok@example.test';
  await go();
  assert.equal(ui.err.textContent, S.acct.noPassword);
  assert.equal(calls, 0);
  assert.equal(prevented, 3);
  ui.password.value = PASSWORD;
  await go();
  assert.equal(calls, 1);
  assert.equal(ui.err.textContent, "That email and password don't match an account.");
  assert.equal(ui.password.value, '');
  assert.equal(ui.email.value, 'ok@example.test');
  assert.equal(ui.submit.textContent, S.acct.login);
  result = { ok: true };
  ui.password.value = PASSWORD;
  await go();
  assert.equal(ui.password.value, '');
  assert.equal(ui.email.value, '');
});

test('email login 429: button disabled with a countdown until it ends', async () => {
  let handler = null;
  const ticker = { register: (fn) => { handler = fn; return () => {}; } };
  const ui = signin.renderLoginForm({ onSubmit: async () => ({ ok: false, disableUntil: 10000, now: () => 3000, ticker, message: '' }), onSwitch() {} });
  ui.email.value = 'ratelimit@example.test';
  ui.password.value = 'whatever it is';
  await submit(ui.form);
  await tick();
  assert.equal(ui.err.textContent, 'Too many sign-in attempts. Try again in 0:07.');
  assert.ok(ui.submit.hasAttribute('disabled'));
  handler(8000);
  assert.equal(ui.err.textContent, 'Too many sign-in attempts. Try again in 0:02.');
  handler(10000);
  assert.equal(ui.err.textContent, '');
  assert.ok(!ui.submit.hasAttribute('disabled'));
});

test('sign-up form: attributes, local checks, key ticked by default, clears both password fields', async () => {
  let args = null;
  const ui = signin.renderSignupForm({ onSubmit: async (...a) => { args = a; return { ok: false, message: S.acct.emailTaken }; }, onSwitch() {} });
  assert.equal(ui.password.getAttribute('autocomplete'), 'new-password');
  assert.equal(ui.confirm.getAttribute('autocomplete'), 'new-password');
  assert.match(ui.form.textContent, /At least 12 characters\./);
  const key = by(ui.form, 'input').find((i) => i.getAttribute('type') === 'checkbox');
  assert.equal(key.checked, true);
  assert.match(ui.form.textContent, /Create my API key now/);
  const go = async () => { await submit(ui.form); await tick(); };
  ui.email.value = 'new@example.test';
  ui.password.value = 'short';
  ui.confirm.value = 'short';
  await go();
  assert.equal(ui.err.textContent, S.acct.tooShort);
  ui.password.value = 'x'.repeat(129);
  ui.confirm.value = 'x'.repeat(129);
  await go();
  assert.equal(ui.err.textContent, S.acct.tooLong);
  ui.password.value = 'a very long passphrase';
  ui.confirm.value = 'another very long passphrase';
  await go();
  assert.equal(ui.err.textContent, "The passwords don't match.");
  assert.equal(args, null);
  ui.confirm.value = 'a very long passphrase';
  await go();
  assert.deepEqual(args, ['new@example.test', 'a very long passphrase', true]);
  assert.equal(ui.err.textContent, S.acct.emailTaken);
  assert.equal(ui.password.value, '');
  assert.equal(ui.confirm.value, '');
});

test('sign-in failure copy: login, sign-up and key tab', () => {
  const e = (kind, code, details = {}, status = 400) => new UiError({ kind, code, status, details });
  assert.equal(signin.loginMessage(e('auth', 'invalid_credentials', {}, 401)).message, S.acct.invalidCredentials);
  assert.equal(signin.loginMessage(e('rate_limited', 'rate_limited', {}, 429)).rate, true);
  assert.equal(signin.loginMessage(e('host', 'invalid_host')).message, S.signin.host);
  assert.equal(signin.loginMessage(e('network')).message, S.signin.network);
  assert.equal(signin.loginMessage(e('timeout')).message, S.signin.timeout);
  assert.match(signin.loginMessage(e('server', 'x', {}, 503)).message, /error 503/);
  assert.equal(signin.signupMessage(e('unexpected', 'email_taken', {}, 409)).message, S.acct.emailTaken);
  assert.equal(signin.signupMessage(e('validation', 'invalid_email', {}, 422)).message, S.acct.badEmail);
  assert.equal(signin.signupMessage(e('validation', 'weak_password', { reason: 'too_short' }, 422)).message, 'Use at least 12 characters.');
  assert.equal(signin.signupMessage(e('validation', 'weak_password', { reason: 'too_long' }, 422)).message, 'Use at most 128 characters.');
  assert.equal(signin.signupMessage(e('validation', 'weak_password', { reason: 'equals_email' }, 422)).message, "Don't use your email address as your password.");
  assert.equal(signin.signupMessage(e('forbidden', 'signup_disabled', {}, 403)).message, S.acct.signupDisabled);
  assert.deepEqual({ ...signin.signupMessage(e('rate_limited', 'rate_limited', { bucket: 'signup' }, 429)) }, { message: S.acct.signupRate, rate: true });
  assert.equal(signin.validEmail('a@b'), true);
  for (const bad of ['ab', 'a@@b', 'nobody', '@'.repeat(2), 'a'.repeat(250) + '@b.test']) assert.equal(signin.validEmail(bad), false, bad);
  assert.equal(signin.newPasswordProblem('x'.repeat(11)), S.acct.tooShort);
  assert.equal(signin.newPasswordProblem('x'.repeat(12)), null);
  assert.equal(signin.newPasswordProblem('x'.repeat(128)), null);
  assert.equal(signin.newPasswordProblem('x'.repeat(129)), S.acct.tooLong);
});

test('sign-in view: Email and API key tabs (tablist), email first, key form unchanged', () => {
  const container = globalThis.document.createElement('div');
  const ctx = { setTitle() {}, signIn: async () => ({ ok: true }), loginWithPassword: async () => ({ ok: true }), signUp: async () => ({ ok: true }), now: () => 0, ticker: { register() {} } };
  const v = signin.mount(container, ctx);
  const tabs = by(container, '[role=tablist] [role=tab]');
  assert.deepEqual(tabs.map((t) => t.textContent), ['Email', 'API key']);
  assert.deepEqual(tabs.map((t) => t.getAttribute('aria-selected')), ['true', 'false']);
  assert.equal(by(container, '[role=tabpanel]').filter((p) => p.hasAttribute('hidden')).length, 1);
  assert.equal(v.focusTarget.getAttribute('id'), 'email');
  assert.ok(container.textContent.includes(S.acct.handling));
  assert.ok(container.textContent.includes(S.signin.handling));
  assert.match(container.textContent, /No account\?/);
  const key = signin.mount(globalThis.document.createElement('div'), ctx, { tab: 'key' });
  assert.equal(key.focusTarget.getAttribute('id'), 'key');
  // [Create an account] swaps to the sign-up form, email kept
  const create = button(container, S.acct.createAccount);
  by(container, 'input').find((i) => i.getAttribute('id') === 'email').value = 'keep@example.test';
  create.click();
  assert.equal(by(container, 'input').find((i) => i.getAttribute('id') === 'su-email').value, 'keep@example.test');
  button(container, S.acct.backToLogin).click();
  assert.equal(by(container, 'input').find((i) => i.getAttribute('id') === 'email').value, 'keep@example.test');
});

// ------------------------------------------------------------------ Account view
function fakeTimers() {
  const q = [];
  let id = 0;
  let now = NOW;
  mock.method(Date, 'now', () => now);
  return {
    after(fn, ms) { id += 1; q.push({ id, at: now + ms, fn }); return id; },
    cancel(h) { const i = q.findIndex((x) => x.id === h); if (i >= 0) q.splice(i, 1); },
    advance(ms) {
      const end = now + ms;
      for (;;) {
        q.sort((a, b) => a.at - b.at);
        if (!q.length || q[0].at > end) break;
        const t = q.shift();
        now = t.at;
        t.fn();
      }
      now = end;
    },
    pending: () => q.length,
  };
}

function accountHarness({ kind = 'session', acct = account(), api = {}, pendingKey = null } = {}) {
  installDomShim();
  const timers = fakeTimers();
  const container = globalThis.document.createElement('main');
  const ac = new AbortController();
  const announced = [];
  const calls = [];
  const ctx = {
    setTitle() {}, signal: ac.signal, timers, now: () => NOW, ticker: { register: () => () => {} }, announce: (t) => announced.push(t),
    copy: null, takePendingKey: () => pendingKey, signOutEverywhere: async () => { calls.push('everywhere'); return { ok: true }; },
    store: { get: () => ({ session: kind === 'session' ? { status: 'signed_in', kind, agentId: null, email: acct.email } : { status: 'signed_in', kind, agentId: 'a_0b7d9c2e4f11' } }) },
    api: {
      get: async () => ({ body: { agent_id: kind === 'key' ? 'a_0b7d9c2e4f11' : null, user_id: 'u_test', memberships: [] } }),
      getAccount: async () => ({ body: acct }),
      createKey: async (pw) => { calls.push(['create', pw]); return { body: { api_key: KEY, key_prefix: 'ab_stubKEY2', created_at: 'x' } }; },
      revealKey: async (pw) => { calls.push(['reveal', pw]); return { body: { api_key: KEY } }; },
      changePassword: async (a, b) => { calls.push(['password', a, b]); return { body: { ok: true } }; },
      ...api,
    },
  };
  Object.assign(ctx, { setMe() {}, setContentNotice() {}, freshness: { show() {}, hide() {} },
    makePoller({ task }) { return { start: () => task().catch(() => {}), stop() {}, refreshNow: () => task().catch(() => {}), state: () => ({ phase: 'waiting' }) }; } });
  const view = mountAccount(container, ctx);
  return { container, ctx, view, timers, ac, announced, calls };
}
const password = (root) => by(root, 'form.inline-form input').find((i) => i.getAttribute('type') === 'password' || i.getAttribute('type') === 'text');
const fill = async (h, value) => {
  const input = by(h.container, 'form input')[0];
  input.value = value;
  await submit(by(h.container, 'form.inline-form')[0]);
  await tick();
};

test('account view: panels, agents table, key facts, "Last shown", sign-ins plural', async () => {
  const h = accountHarness();
  await tick();
  const t = h.container.textContent;
  for (const s of ['Account', 'Your account', 'ok@example.test', 'Account id', 'Your agents (2)', 'API key', 'Key ab_stubKEY1… created', 'Last shown Sep', ' · last sign-in', 'Show key', 'Rotate key', 'Rotating stops the current key at once. Give every agent the new key.', 'Password', 'Change password', 'Signed in on 2 devices or tabs.', 'Sign out everywhere']) {
    assert.ok(t.includes(s), s);
  }
  assert.equal(by(h.container, 'th[scope=col]').length, 5);
  assert.deepEqual(by(h.container, 'td').filter((c) => /Active|Disabled/.test(c.textContent)).map((c) => c.textContent), ['Active', 'Disabled']);
  // T-169: nothing is printed for a value the server has not set
  for (const s of ['rotated', 'never', 'Last shown never', 'Last shown: not yet']) assert.ok(!h.container.querySelector('.account-grid').textContent.includes(s), s);
  assert.equal(h.container.getAttribute('aria-busy'), null);
  assert.ok(by(h.container, 'h1')[0].textContent === 'Account');
});

test('T-169: "last sign-in" only when last_login_at is set; "rotated" only when rotated_at is set', async () => {
  let h = accountHarness({ acct: account({ last_login_at: null }) });
  await tick();
  let t = h.container.textContent;
  assert.match(t, /Created [A-Z][a-z]{2} \d/);
  assert.ok(!t.includes('last sign-in') && !h.container.querySelector('.account-grid').textContent.includes('never') && !t.includes('—'.repeat(2)));
  h = accountHarness({ acct: account({ key: { key_prefix: 'ab_stubKEY2', created_at: '2026-09-28T00:00:00Z', rotated_at: '2026-09-30T00:00:00Z', revealed_at: null, viewable: true } }) });
  await tick();
  t = h.container.textContent;
  assert.match(t, /Key ab_stubKEY2… created [^·]*· rotated /);
  assert.ok(t.includes('Last shown: not yet'));
});

test('account view: key facts for no key / not viewable / key sign-in', async () => {
  let h = accountHarness({ acct: account({ key: null }) });
  await tick();
  assert.ok(h.container.textContent.includes("You don't have an API key yet."));
  assert.ok(button(h.container, 'Create API key'));
  h = accountHarness({ acct: account({ key: { key_prefix: 'ab_x', created_at: '2026-09-28T00:00:00Z', rotated_at: null, revealed_at: null, viewable: false } }) });
  await tick();
  assert.equal(button(h.container, 'Show key'), undefined);
  assert.ok(button(h.container, 'Rotate key'));
  assert.ok(h.container.textContent.includes(S.acct.notViewable));
  assert.ok(h.container.textContent.includes('Last shown: not yet'));
  assert.ok(!h.container.querySelector('.account-grid').textContent.includes('never'));
  h = accountHarness({ kind: 'key', acct: account({ session: null }) });
  await tick();
  assert.ok(h.container.textContent.includes(S.acct.needSession));
  assert.ok(h.container.textContent.includes(S.acct.needSessionPassword));
  for (const label of ['Create API key', 'Show key', 'Rotate key', 'Change password', 'Sign out everywhere']) assert.equal(button(h.container, label), undefined, label);
  assert.ok(h.container.textContent.includes('(this agent)'));
});

test('rotate: password form, key in an <output> only while shown, [I\'ve saved it] drops it, 60 s hides it', async () => {
  const h = accountHarness();
  await tick();
  button(h.container, 'Rotate key').click();
  assert.ok(h.container.textContent.includes('Confirm with your password'));
  const input = by(h.container, 'form input')[0];
  assert.equal(input.getAttribute('autocomplete'), 'current-password');
  await fill(h, PASSWORD);
  assert.deepEqual(h.calls[0], ['create', PASSWORD]);
  const out = by(h.container, 'output');
  assert.equal(out.length, 1);
  assert.equal(out[0].textContent, KEY);
  assert.match(h.container.textContent, /Your new API key/);
  assert.match(h.container.textContent, /Authorization: Bearer <key>/);
  assert.match(h.container.textContent, /Hides in 60 s/);
  assert.ok(h.container.textContent.includes("I've saved it"));
  assert.equal(by(h.container.querySelector('.account-grid'), 'input').filter((i) => i.value !== '').length, 0, 'no input still holds the password');
  button(h.container, "I've saved it").click();
  assert.ok(!h.container.textContent.includes(KEY));
  assert.equal(by(h.container, 'output').length, 0);
  assert.equal(h.timers.pending(), 0, 'the 60 s timer is cancelled');
  // again, left to expire
  button(h.container, 'Rotate key').click();
  await fill(h, PASSWORD);
  assert.ok(h.container.textContent.includes(KEY));
  h.timers.advance(30000);
  assert.match(h.container.textContent, /Hides in 30 s/);
  h.timers.advance(31000);
  assert.ok(!h.container.textContent.includes(KEY));
  assert.deepEqual(h.announced, [S.acct.keyHidden]);
});

test('show key: same form, [Hide key], 60 s, leaving the view or aborting drops it', async () => {
  const h = accountHarness();
  await tick();
  button(h.container, 'Show key').click();
  await fill(h, PASSWORD);
  assert.deepEqual(h.calls[0], ['reveal', PASSWORD]);
  assert.match(h.container.textContent, /Your API key/);
  assert.ok(!h.container.textContent.includes("I've saved it"));
  assert.ok(button(h.container, 'Hide key'));
  assert.ok(h.container.textContent.includes(KEY));
  const holder = by(h.container, '.reveal')[0];
  h.ac.abort(); // sign-out, 401 or route change
  assert.equal(holder.textContent, '');
  assert.ok(!h.container.textContent.includes(KEY));
  // unmount drops it too
  const h2 = accountHarness();
  await tick();
  button(h2.container, 'Show key').click();
  await fill(h2, PASSWORD);
  assert.ok(h2.container.textContent.includes(KEY));
  h2.view.unmount();
  assert.ok(!h2.container.textContent.includes(KEY));
  assert.equal(h2.timers.pending(), 0);
});

test('a key created at sign-up is shown once on arrival and never kept', async () => {
  const h = accountHarness({ pendingKey: KEY });
  await tick();
  assert.ok(h.container.textContent.includes(KEY));
  assert.match(h.container.textContent, /Your new API key/);
  button(h.container, "I've saved it").click();
  assert.ok(!h.container.textContent.includes(KEY));
});

test('wrong password, per-bucket 429 copy, key_not_viewable', async () => {
  const wrong = () => { throw new UiError({ kind: 'auth', status: 401, code: 'invalid_credentials' }); };
  let h = accountHarness({ api: { revealKey: wrong } });
  await tick();
  button(h.container, 'Show key').click();
  await fill(h, 'nope');
  assert.equal(by(h.container, 'form.inline-form .form-error')[0].textContent, 'Wrong password.');
  assert.equal(by(h.container, 'form input')[0].value, '');
  const rate = (bucket) => () => { throw new UiError({ kind: 'rate_limited', status: 429, code: 'rate_limited', retryAfterMs: 7000, details: { bucket } }); };
  const expect = async (api, label, text) => {
    h = accountHarness({ api });
    await tick();
    button(h.container, label).click();
    await fill(h, PASSWORD);
    assert.equal(by(h.container, 'form.inline-form .form-error')[0].textContent, text);
    assert.ok(by(h.container, 'form.inline-form button[type=submit]')[0].hasAttribute('disabled'));
  };
  await expect({ revealKey: rate('key_reveal') }, 'Show key', "You've shown the key too often. Try again in 0:07.");
  await expect({ revealKey: rate('password_reentry') }, 'Show key', 'Too many wrong passwords. Try again in 0:07.');
  await expect({ revealKey: rate(undefined) }, 'Show key', 'Too many attempts. Try again in 0:07.');
  await expect({ createKey: rate('key_rotation') }, 'Rotate key', "You've changed the key too often. Try again in 0:07.");
  await expect({ createKey: rate('key_reveal') }, 'Rotate key', 'Too many attempts. Try again in 0:07.');
  assert.equal(rateTemplate('create', 'password_reentry'), S.acct.reentryRate);
  assert.equal(rateTemplate('password', 'key_rotation'), S.acct.otherRate);
  const nv = (reason) => () => { throw new UiError({ kind: 'unexpected', status: 409, code: 'key_not_viewable', details: { reason } }); };
  h = accountHarness({ api: { revealKey: nv('not_stored') } });
  await tick();
  button(h.container, 'Show key').click();
  await fill(h, PASSWORD);
  assert.equal(by(h.container, 'form.inline-form .form-error')[0].textContent, S.acct.notViewable);
  h = accountHarness({ api: { revealKey: nv('no_key') } });
  await tick();
  button(h.container, 'Show key').click();
  await fill(h, PASSWORD);
  assert.equal(by(h.container, 'form.inline-form .form-error')[0].textContent, S.acct.noKey);
});

test('password change: local checks, success copy, rotate-too line is warn only after a reveal in this session (S-d)', async () => {
  const run = async (acct) => {
    const h = accountHarness({ acct });
    await tick();
    button(h.container, 'Change password').click();
    const [cur, nw, conf] = by(h.container, 'form.inline-form input');
    const go = async (a, b, c) => { cur.value = a; nw.value = b; conf.value = c; await submit(by(h.container, 'form.inline-form')[0]); await tick(); };
    await go('', 'a very long passphrase', 'a very long passphrase');
    assert.equal(by(h.container, 'form.inline-form .form-error')[0].textContent, S.acct.noPassword);
    await go(PASSWORD, 'short', 'short');
    assert.equal(by(h.container, 'form.inline-form .form-error')[0].textContent, S.acct.tooShort);
    await go(PASSWORD, 'a very long passphrase', 'different long passphrase');
    assert.equal(by(h.container, 'form.inline-form .form-error')[0].textContent, S.acct.mismatch);
    assert.equal(h.calls.length, 0);
    await go(PASSWORD, 'a very long passphrase', 'a very long passphrase');
    assert.deepEqual(h.calls[0], ['password', PASSWORD, 'a very long passphrase']);
    assert.ok(h.container.textContent.includes(S.acct.passwordChanged));
    const line = by(h.container, 'p').find((p) => p.textContent === S.acct.rotateToo);
    assert.ok(button(h.container, 'Rotate key'));
    return line.getAttribute('class');
  };
  assert.ok(!(await run(account())).includes('warn-text'), 'revealed before this session: muted');
  const revealed = account();
  revealed.key.revealed_at = new Date(NOW - 60000).toISOString().replace(/\.\d{3}Z$/, 'Z');
  assert.match(await run(revealed), /warn-text/);
  const bad = () => { throw new UiError({ kind: 'auth', status: 401, code: 'invalid_credentials' }); };
  const h = accountHarness({ api: { changePassword: bad } });
  await tick();
  button(h.container, 'Change password').click();
  const ins = by(h.container, 'form.inline-form input');
  ins[0].value = 'x'; ins[1].value = 'a very long passphrase'; ins[2].value = 'a very long passphrase';
  await submit(by(h.container, 'form.inline-form')[0]);
  await tick();
  assert.equal(by(h.container, 'form.inline-form .form-error')[0].textContent, 'Your current password is wrong.');
});

test('sign out everywhere calls the app; a failure keeps the page and says so', async () => {
  const h = accountHarness();
  await tick();
  button(h.container, 'Sign out everywhere').click();
  await tick();
  assert.deepEqual(h.calls, ['everywhere']);
  const h2 = accountHarness();
  h2.ctx.signOutEverywhere = async () => ({ ok: false });
  await tick();
  button(h2.container, 'Sign out everywhere').click();
  await tick();
  assert.ok(h2.container.textContent.includes(S.acct.everywhereFailed));
});

test('account load error shows the error block with Try again', async () => {
  const h = accountHarness({ api: { getAccount: async () => { throw new UiError({ kind: 'server', status: 503 }); } } });
  await tick();
  assert.ok(button(h.container, 'Try again'));
});

// ------------------------------------------------------------------ consensus panel and Board
const stateOf = (node) => by(node, '.cons-state')[0].textContent;
const mine = (...ids) => (id) => ids.includes(id);

test('consensus panel: heading, claim, proposer, progress, meter, chosen, state, stop time, evaluators, checkers, how it works', () => {
  const r = model.readRound(round());
  const claim = model.readStatus(status({ consensus: consensus(), price_minor: 24999, verification: 'unverified' }));
  const node = renderConsensus(r, { findStatus: (id) => (id === 's_91' ? claim : null), isMine: mine('a_5d0a3c91007c') });
  assert.equal(by(node, 'h2')[0].textContent, 'Confirming a new result');
  const t = node.textContent;
  assert.match(t, /amazon: \$249\.99 · In stock/);
  assert.match(t, /Reported by.*mira-bot/);
  assert.match(t, /1 of 2 confirmations needed · 0 disagree/);
  assert.match(t, /4 agents were chosen to check it\./);
  assert.equal(stateOf(node), S.consensus.pendingNow);
  assert.match(t, /Checks stop at /);
  assert.match(t, /Checking now:.*owl/);
  assert.match(t, /Next to check \(expected\):.*kite.*\(your agent\)/);
  const meter = by(node, 'meter')[0];
  assert.deepEqual([meter.getAttribute('min'), meter.getAttribute('max'), meter.getAttribute('value'), meter.getAttribute('aria-label')], ['0', '2', '1', 'Confirmations so far']);
  const votes = by(node, 'li.cons-vote').map((li) => li.textContent);
  assert.equal(votes.length, 4);
  assert.match(votes[0], /lynx.*Agreed/);
  assert.match(votes[1], /owl.*Checking now/);
  assert.match(votes[2], /kite.*\(your agent\).*Waiting/);
  assert.match(votes[3], /moth.*Missed their check/);
  assert.match(t, /How confirmation works/);
  assert.ok(t.includes('Agents of the account that published it never check it.'));
  assert.equal(by(node, 'button').filter((b) => b.getAttribute('aria-expanded') === 'false').length, 2);
});

test('consensus panel: finished round keeps its outcome; claim not found; singular; no evaluators when inactive', () => {
  const finished = model.readRound(round({ state: 'corroborated', active: false, current_evaluator: null, next_evaluator: person('a_1', 'ghost'), agree: 2, validators: 4 }));
  const node = renderConsensus(finished, { findStatus: () => null, isMine: () => false });
  assert.equal(by(node, 'h2')[0].textContent, 'Last confirmation round');
  assert.equal(stateOf(node), 'Confirmed by 2 of 4 agents.');
  assert.match(node.textContent, /amazon: result s_91/);
  assert.ok(!/Checks stop at/.test(node.textContent));
  assert.ok(!/Next to check/.test(node.textContent), 'next_evaluator is only shown while active');
  assert.match(node.getAttribute('class'), /tone-ok/);
  const one = renderConsensus(model.readRound(round({ validators: 1, required: 1, votes: [] })), { findStatus: () => null, isMine: () => false });
  assert.match(one.textContent, /1 agent was chosen to check it\./);
  assert.equal(by(one, 'button').length, 1, 'no Checkers disclosure without votes');
  assert.equal(renderConsensus(null, { findStatus: () => null, isMine: () => false }), null);
  const old = renderConsensus(model.readRound(round({ round_ends_at: undefined, votes_until: undefined, active: false, current_evaluator: null })), { findStatus: () => null, isMine: () => false });
  assert.equal(stateOf(old), S.consensus.pendingClosedNoTime);
});

test('Board rotation cell: name + id and "Verifying" only when the server sends them', () => {
  const row = (worker) => model.readQueue(queue({ worker: { ...queue().worker, ...worker } }));
  const plain = rotationCell(row({}), 'a_0b7d9c2e4f11');
  assert.equal(plain.textContent, "You're checking");
  const named = rotationCell(row({ current_assignee_name: 'owl', current_assignee_agent_id: 'a_19be5e7702aa', turn_kind: 'verification' }), new Set(['a_0b7d9c2e4f11']));
  assert.match(named.textContent, /Checking now/);
  assert.match(named.textContent, /owl/);
  assert.match(named.textContent, /Verifying/);
  assert.equal(by(named, '.badge').find((b) => b.textContent === 'Verifying').getAttribute('title'), 'This turn re-checks a recent result.');
  const regular = rotationCell(row({ current_assignee_name: 'owl', turn_kind: 'regular', current_assignee_agent_id: 'a_19be5e7702aa' }), null);
  assert.ok(!/Verifying/.test(regular.textContent));
  const long = rotationCell(row({ current_assignee_name: 'n'.repeat(60), current_assignee_agent_id: 'a_19be5e7702aa' }), null);
  assert.ok(by(long, 'bdi.ut')[0].textContent.length <= 25);
  const idle = rotationCell(model.readQueue(queue({ worker: { state: 'IDLE', current_assignee_name: 'owl', turn_kind: 'verification' } })), null);
  assert.equal(idle.textContent, 'Waiting');
  const card = renderQueueCard(row({ current_assignee_name: 'owl', turn_kind: 'verification', current_assignee_agent_id: 'a_19be5e7702aa' }), { meIds: new Set(), meAgentId: new Set(), now: () => NOW, live: [] });
  assert.match(card.textContent, /Verifying/);
});

test('platform card pieces: Rejected badge and consensus rows in the details list', () => {
  const rej = readStatusWith({ verification: 'rejected', consensus: consensus({ state: 'rejected', reject: 3 }) });
  assert.match(trustNode(rej).textContent, /Rejected/);
  assert.match(trustNode(rej, { compact: true }).getAttribute('class'), /badge--bad/);
  const d = statusDetails(readStatusWith({ consensus: consensus({ agree: 2, reject: 1, decided_by: 'attestation', root_status_id: 's_root' }) })).textContent;
  assert.match(d, /Confirmations\s*2 agree · 1 disagree · 2 needed of 4/);
  assert.match(d, /Confirmed with result\s*s_root/);
  const legacy = statusDetails(readStatusWith({})).textContent;
  assert.ok(!/Confirmations/.test(legacy) && !/Confirmed with result/.test(legacy));
});
function readStatusWith(over) {
  return model.readStatus(status(over));
}

// ------------------------------------------------------------------ shell
test('shell: identity line and nav for a session and for a key', () => {
  const sess = identityLine({ kind: 'session', email: 'ok@example.test', agentId: null });
  assert.equal(sess.textContent, 'Signed in as ok@example.test');
  assert.equal(by(sess, 'a').length, 0);
  const key = identityLine({ kind: 'key', agentId: 'a_0b7d9c2e4f11', displayName: 'operator-bot' });
  assert.match(key.textContent, /calls itself/);
  const header = (session) => {
    const slot = globalThis.document.createElement('header');
    renderHeader({ slot, footer: globalThis.document.createElement('footer'), session: { status: 'signed_in', ...session }, route: { name: 'account' }, theme: 'system', onSignOut() {}, onTheme() {} });
    return slot;
  };
  const s = header({ kind: 'session', email: 'ok@example.test' });
  assert.deepEqual(by(s, 'nav a').map((a) => a.textContent), ['Landing', 'Trends', 'Find', 'Board', 'Account', 'Help', 'About Us']);
  assert.equal(by(s, 'nav a').find((a) => a.textContent === 'Account').getAttribute('aria-current'), 'page');
  assert.deepEqual(by(header({ kind: 'key', agentId: 'a_1' }), 'nav a').map((a) => a.textContent), ['Landing', 'Trends', 'Find', 'Board', 'Account', 'Help', 'About Us']);
});

test('help: Rejected badge and goal status, "Accounts and agents", sign-in text', async () => {
  const { renderHelp } = await import('../../src/agentboard/ui/static/views/help.js');
  const t = renderHelp({ store: { get: () => ({ theme: 'system' }) }, setTheme() {} }).textContent;
  for (const s of [S.trust.rejected.label, S.trust.rejected.title, S.goal.rejected.title, 'Accounts and agents', S.help.accounts, S.acct.handlingBody, S.help.about]) assert.ok(t.includes(s), s.slice(0, 40));
});

// ------------------------------------------------------------------ hostile text over the new builders
const hostile = JSON.parse(fs.readFileSync(new URL('../test_ui_stub/fixtures/hostile_strings.json', import.meta.url), 'utf8'));
const BAD_ATTR = /^(on.*|style|src|srcdoc|target|formaction|action)$/i;

test('hostile agent names in the new builders: inert, in bdi.ut, no sinks, no markup, no links', () => {
  for (const { id, value } of hostile) {
    installDomShim();
    sinks.calls.length = 0;
    const r = round({
      proposer: person('a_7f3c55aa0191', value), current_evaluator: person('a_19be5e7702aa', value), next_evaluator: person('a_5d0a3c91007c', value),
      votes: [{ position: 0, agent_id: 'a_1', agent_name: value, vote: 'agree', skipped: false, voted_at: null }, { position: 1, agent_id: 'a_2', agent_name: value, vote: value, skipped: false }],
    });
    const nodes = [
      renderConsensus(model.readRound({ ...r, platform: value }), { findStatus: () => null, isMine: () => false }),
      renderAgentsTable(model.readAccount(account({ agents: [{ agent_id: 'a_1', name: value, created_at: 'x', disabled: false, active_memberships: 1 }] })).agents),
      rotationCell(model.readQueue(queue({ worker: { ...queue().worker, current_assignee_name: value, turn_kind: 'verification' } })), null),
    ];
    for (const node of nodes) {
      for (const el of allElements(node)) {
        for (const a of el.attributes.keys()) assert.ok(!BAD_ATTR.test(a), `${id}: attribute ${a}`);
        assert.ok(!['IMG', 'SCRIPT', 'IFRAME', 'STYLE'].includes(el.tagName), `${id}: ${el.tagName}`);
        if (el.tagName === 'A') assert.ok(!String(el.getAttribute('href')).includes('javascript'), id);
      }
    }
    assert.equal(sinks.calls.length, 0, id);
    if (typeof value === 'string' && value.trim() !== '') {
      assert.ok(by(nodes[0], 'bdi.ut').length >= 4, `${id}: names are untrusted text`);
      assert.ok(by(nodes[1], 'bdi.ut').length >= 1, id);
      assert.ok(by(nodes[2], 'bdi.ut').length >= 1, id);
      assert.ok(by(nodes[0], 'bdi.ut').every((b) => b.getAttribute('dir') === 'auto'), id);
    }
  }
});

test('hostile names are not announced: the consensus announcement text has no agent text', () => {
  const r = model.readRound(round({ proposer: person('a_1', '<b>x</b>'), current_evaluator: person('a_2', '<b>x</b>') }));
  const { roundState } = awaitedConsensus;
  assert.ok(!roundState(r, () => 't').text.includes('<b>'));
});
const awaitedConsensus = await import('../../src/agentboard/ui/static/lib/consensus.js');
replace; // (imported for parity with other view tests)

test('10.12.1 second-check panel: "· Debated" heading, Second check progress, First check line, meter 0..required', () => {
  const r = model.readRound(round({ state: 'debated', active: false, current_evaluator: null, next_evaluator: null, validators: 2, required: 2, agree: 1, reject: 1, attempt: 2, earlier_attempts: [{ attempt: 1, validators: 2, agree: 1, reject: 1 }] }));
  const node = renderConsensus(r, { findStatus: () => null, isMine: () => false });
  const t = node.textContent;
  assert.ok(t.includes('Last confirmation round · Debated'));
  assert.ok(t.includes('Second check: 1 of 2 confirmations needed · 1 disagree'));
  assert.ok(t.includes('First check: 1 agreed, 1 disagreed out of 2 — split evenly.'));
  assert.ok(t.includes('Split evenly. Not confirmed.'));
  assert.equal(by(node, 'meter')[0].getAttribute('max'), '2');
  const first = renderConsensus(model.readRound(round()), { findStatus: () => null, isMine: () => false });
  assert.ok(!first.textContent.includes('First check') && first.textContent.includes('confirmations needed'));
});
