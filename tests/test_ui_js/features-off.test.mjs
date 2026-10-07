// T-192: with FEATURES.email off (the default for the MVP) nothing email-related is rendered or requested.
import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim } from './dom-shim.mjs';
import { account } from './fixtures.mjs';

installDomShim();
const { FEATURES } = await import('../../src/agentboard/ui/static/lib/features.js');
const model = await import('../../src/agentboard/ui/static/lib/model.js');
const { S } = await import('../../src/agentboard/ui/static/lib/strings.js');
const signin = await import('../../src/agentboard/ui/static/views/signin.js');
const mail = await import('../../src/agentboard/ui/static/views/mail.js');
const { createApi } = await import('../../src/agentboard/ui/static/api.js');

const by = (root, sel) => root.querySelectorAll(sel);
const button = (root, text) => by(root, 'button').find((b) => b.textContent.trim() === text);

test('the switch is off by default', () => {
  assert.equal(FEATURES.email, false);
});

test('off: no "Forgot your password?" on the sign-in card; the sign-up 409 copy is plain with no forgot link', async () => {
  const ui = signin.renderLoginForm({ onSubmit: async () => ({ ok: true }), onSwitch() {}, onForgot() {} });
  assert.equal(button(ui.form, 'Forgot your password?'), undefined);
  assert.equal(signin.signupMessage({ code: 'email_taken' }).message, 'An account with this email already exists. Sign in instead.');
  const c = globalThis.document.createElement('main');
  signin.mount(c, { setTitle() {}, now: () => 0, ticker: { register() {} }, signIn: async () => ({ ok: true }), loginWithPassword: async () => ({ ok: true }), signUp: async () => ({ ok: true }) });
  assert.equal(button(c, 'Forgot your password?'), undefined);
  assert.ok(!c.textContent.includes('Reset your password'));
  let forgot = false;
  const su = signin.renderSignupForm({ onSwitch() {}, onForgot() { forgot = true; }, onSubmit: async () => ({ ok: false, message: 'x', forgot: false }) });
  assert.ok(by(su.form, 'button').find((b) => b.textContent === 'Forgot your password?').hasAttribute('hidden'));
  assert.equal(forgot, false);
});

test('off: no banner state, no account verification line, no help line', async () => {
  assert.equal(mail.isUnverified({ email_verified_at: null, email_verification_required: true }), false);
  const a = model.readAccount(account({ email_verified_at: null, email_verification_required: true }));
  assert.equal(mail.emailStateLine(a, { api: {}, now: () => 0, ticker: {}, onAlready() {} }), null);
  const { renderHelp } = await import('../../src/agentboard/ui/static/views/help.js');
  const t = renderHelp({ store: { get: () => ({ theme: 'system' }) }, setTheme() {} }).textContent;
  assert.ok(!t.includes(S.mail.helpLine) && !t.includes('Forgot your password'));
  assert.ok(t.includes(S.help.oneOther));
});

test('off: the five email calls are refused before any request; the six account calls still work', async () => {
  const calls = [];
  const auth = { get: () => 'abs_tok_0123456789abcdefghijklmnopqrstuvwxyz', clear() {} };
  const budget = { take: async () => {}, blockFor() {} };
  const fetchImpl = async (url) => { calls.push(url); return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } }); };
  const api = createApi({ auth, budget, fetchImpl, isOnline: () => true });
  assert.throws(() => api.verifyEmail('abv_x'), /invalid path/);
  assert.throws(() => api.inspectEmailToken('abv_x'), /invalid path/);
  assert.throws(() => api.requestPasswordReset('a@b.test'), /invalid path/);
  assert.throws(() => api.confirmPasswordReset('abr_x', 'p', false), /invalid path/);
  assert.throws(() => api.resendVerification(), /invalid path/);
  assert.deepEqual(calls, []);
  await api.logout(false);
  assert.deepEqual(calls, ['/v1/auth/logout']);
});
