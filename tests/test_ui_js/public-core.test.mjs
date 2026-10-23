import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim, sinks } from './dom-shim.mjs';
import { mount as landing } from '../../src/agentboard/ui/static/views/landing.js';
import { mount as trends } from '../../src/agentboard/ui/static/views/trends.js';
import { mount as about } from '../../src/agentboard/ui/static/views/about.js';
import { renderHeader } from '../../src/agentboard/ui/static/views/shell.js';
import { FEATURES } from '../../src/agentboard/ui/static/lib/features.js';
import { S } from '../../src/agentboard/ui/static/lib/strings.js';

function fixture(name, status = 'signed_out') {
  installDomShim(); const titles = [];
  const root = document.createElement('main');
  const forbidden = () => { throw new Error('public data request or poller'); };
  return { root, titles, ctx: { route: { name }, signal: new AbortController().signal,
    setTitle: (s) => titles.push(s), store: { get: () => ({ session: { status } }) },
    api: new Proxy({}, { get: () => forbidden }), makePoller: forbidden, freshness: { show: forbidden },
    ticker: { register: () => () => {} }, now: () => 0 } };
}
for (const status of ['signed_out', 'verifying']) {
  test('T243 public Trends no private loaders: ' + status, () => {
    for (const name of ['trends', 'shopping', 'finance', 'travel']) {
      const t = fixture(name, status); const v = trends(t.root, t.ctx);
      assert.equal(t.root.querySelectorAll('h1').length, 1);
      assert.match(t.root.textContent, /Unavailable/); assert.match(t.root.textContent, /Sign in to view queues/);
      assert.equal(t.root.querySelector('a').getAttribute('href'), '#/');
      assert.equal(t.root.querySelectorAll('.category-tabs a').length, 4);
      assert.ok(t.root.querySelectorAll('a').some((a) => a.getAttribute('href') === '#/board'));
      assert.doesNotMatch(t.root.textContent, /0 loaded|Sony|Most tracked among loaded/); v.unmount();
    }
    assert.equal(sinks.calls.length, 0);
  });
}
test('T243 embedded auth owns no title/h1 and forwards prefill, messages, features and keyboard tabs', () => {
  for (const email of [false, true]) {
    FEATURES.email = email;
    const t = fixture('landing');
    const v = landing(t.root, t.ctx, { email: 'keep@example.test', message: 'Saved credential expired', messageRole: 'alert', tab: 'email' });
    assert.deepEqual(t.titles, ['Landing']); assert.equal(t.root.querySelectorAll('h1').length, 1);
    assert.equal(v.focusTarget, undefined);
    assert.equal(t.root.querySelector('[id="email"]').value, 'keep@example.test');
    assert.match(t.root.textContent, /Saved credential expired/);
    assert.equal(t.root.querySelectorAll('[data-fk="forgot"]').length, email ? 1 : 0);
    const tabs = t.root.querySelectorAll('[role="tab"]');
    tabs[0].dispatchEvent({ type: 'keydown', key: 'ArrowRight', preventDefault() {} });
    assert.equal(tabs[1].getAttribute('aria-selected'), 'true'); assert.equal(document.activeElement, tabs[1]);
    v.unmount();
  }
  const t = fixture('landing', 'signed_in'); landing(t.root, t.ctx);
  assert.equal(t.root.querySelectorAll('form').length, 0);
  assert.ok(t.root.querySelectorAll('a').some((a) => a.getAttribute('href') === '#/account'));
});
test('T243 About is static and public navigation offers one Account across aliases and credential kinds', () => {
  const t = fixture('about'); about(t.root, t.ctx); assert.deepEqual(t.titles, ['About Us']);
  assert.equal(t.root.querySelectorAll('h1').length, 1);
  for (const status of ['signed_out', 'verifying', 'signed_in']) for (const kind of ['key', 'session']) for (const name of ['me', 'account', 'shopping']) {
    const slot = document.createElement('header');
    renderHeader({ slot, footer: document.createElement('footer'), session: { status, kind }, route: { name }, theme: 'system', onSignOut() {}, onTheme() {} });
    const links = slot.querySelectorAll('nav a');
    assert.deepEqual(links.map((a) => a.textContent), status === 'signed_in' ? ['Landing', 'Trends', 'Find', 'Board', 'Account', 'Help', 'About Us'] : ['Landing', 'Trends', 'Help', 'About Us']);
    const accounts = links.filter((a) => a.textContent === 'Account');
    assert.equal(accounts.length, status === 'signed_in' ? 1 : 0);
    if (accounts.length && name !== 'shopping') assert.equal(accounts[0].getAttribute('aria-current'), 'page');
    assert.equal(links[0].getAttribute('href'), '#/');
    if (name === 'shopping') assert.equal(links[1].getAttribute('aria-current'), 'page');
  }
});
test('T243 cancelled login/signup/key outcomes skip stale error, focus and key delivery', async () => {
  for (const kind of ['login', 'signup', 'key']) {
    const t = fixture('landing'); let release; const result = new Promise((r) => { release = r; });
    t.ctx.signIn = t.ctx.loginWithPassword = t.ctx.signUp = () => result;
    landing(t.root, t.ctx);
    let field;
    if (kind === 'key') { t.root.querySelector('[id="tab-key"]').click(); field = t.root.querySelector('[id="key"]'); field.value = 'ab_synthetic_012345678901234567890'; }
    else {
      if (kind === 'signup') t.root.querySelectorAll('button').find((b) => b.textContent === S.acct.createAccount).click();
      field = t.root.querySelector(kind === 'login' ? '[id="email"]' : '[id="su-email"]'); field.value = 'ok@example.test';
      t.root.querySelector(kind === 'login' ? '[id="password"]' : '[id="su-password"]').value = 'Synthetic-password-123';
      if (kind === 'signup') t.root.querySelector('[id="su-confirm"]').value = 'Synthetic-password-123';
    }
    let form = field; while (form.localName !== 'form') form = form.parentNode;
    form.dispatchEvent({ type: 'submit', preventDefault() {} });
    const before = t.root.textContent, focus = document.activeElement;
    release({ ok: false, cancelled: true }); await new Promise((r) => setImmediate(r));
    assert.equal(t.root.textContent, before); assert.equal(document.activeElement, focus);
    assert.equal(t.root.querySelectorAll('output').length, 0);
    for (const pw of t.root.querySelectorAll('input[autocomplete="current-password"]')) assert.equal(pw.value, '');
  }
});
