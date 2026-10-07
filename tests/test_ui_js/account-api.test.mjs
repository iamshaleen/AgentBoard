// UI_SPEC 10.1 / 10.8: the ten account POSTs, nothing else; credentials, bodies and 401/429 handling.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createApi } from '../../src/agentboard/ui/static/api.js';
import { FEATURES } from '../../src/agentboard/ui/static/lib/features.js';

FEATURES.email = true; // the email features are off by default (T-192); these tests exercise them

const TOKEN = 'abs_testtok_0123456789abcdefghijklmnopqrstuvwxyz';
const PASSWORD = 'correct horse battery';
const NEWKEY = 'ab_NEWKEY01_zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz';
const SIX = ['/v1/auth/signup', '/v1/auth/login', '/v1/auth/logout', '/v1/account/key', '/v1/account/key/reveal', '/v1/account/password'];

function setup(handler, token = TOKEN) {
  const calls = [];
  const auth = { key: token, get() { return this.key; }, clear() { this.key = null; this.cleared = true; } };
  const budget = { taken: [], blocked: [], take: async (p) => { budget.taken.push(p); }, blockFor: (ms) => budget.blocked.push(ms) };
  let lost = 0;
  const fetchImpl = async (url, init) => { calls.push({ url, init }); return handler(url, init); };
  const api = createApi({ auth, budget, clockSkew: { add() {} }, onAuthLost: () => { lost += 1; }, fetchImpl, isOnline: () => true });
  return { api, calls, auth, budget, lost: () => lost };
}
const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });
const env = (code, status, extra = {}) => json({ error: { code, message: 'm', request_id: 'req_e', ...extra } }, status);

test('login: POST JSON, no Authorization, credentials omitted, through the budget; password only in the body', async () => {
  const t = setup(() => json({ user_id: 'u_1', email: 'a@b.test', session: { token: TOKEN, expires_at: '2026-10-08T00:00:00Z' } }), null);
  const r = await t.api.login('a@b.test', PASSWORD);
  assert.equal(r.body.session.token, TOKEN);
  const { url, init } = t.calls[0];
  assert.equal(url, '/v1/auth/login');
  assert.equal(init.method, 'POST');
  assert.equal(init.headers.Authorization, undefined);
  assert.equal(init.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(init.body), { email: 'a@b.test', password: PASSWORD });
  assert.equal(init.credentials, 'omit');
  assert.equal(init.redirect, 'error');
  assert.equal(init.referrerPolicy, 'no-referrer');
  assert.equal(init.cache, 'no-store');
  assert.match(init.headers['X-Request-Id'], /^ui_[0-9a-f]{16}$/);
  assert.deepEqual(t.budget.taken, ['interactive']);
  assert.ok(!url.includes(PASSWORD) && !JSON.stringify(init.headers).includes(PASSWORD));
});

test('signup, createKey, revealKey, changePassword send the documented bodies with the session bearer', async () => {
  const t = setup(() => json({ ok: true, api_key: NEWKEY }));
  await t.api.signup('a@b.test', PASSWORD, true);
  assert.deepEqual(JSON.parse(t.calls[0].init.body), { email: 'a@b.test', password: PASSWORD, create_api_key: true });
  assert.equal(t.calls[0].init.headers.Authorization, undefined);
  await t.api.createKey(PASSWORD);
  await t.api.revealKey(PASSWORD);
  await t.api.changePassword(PASSWORD, 'another long passphrase');
  assert.deepEqual(t.calls.slice(1).map((c) => c.url), ['/v1/account/key', '/v1/account/key/reveal', '/v1/account/password']);
  assert.deepEqual(JSON.parse(t.calls[1].init.body), { password: PASSWORD });
  assert.deepEqual(JSON.parse(t.calls[3].init.body), { current_password: PASSWORD, new_password: 'another long passphrase' });
  for (const c of t.calls.slice(1)) assert.equal(c.init.headers.Authorization, 'Bearer ' + TOKEN);
  assert.ok(t.calls.every((c) => c.init.method === 'POST'));
});

test('logout: 5 s timeout path, does not wait for the read budget, a 401 is not an auth loss', async () => {
  const t = setup(() => env('invalid_key', 401));
  await assert.rejects(() => t.api.logout(true), { kind: 'auth' });
  assert.deepEqual(JSON.parse(t.calls[0].init.body), { all: true });
  assert.deepEqual(t.budget.taken, []);
  assert.equal(t.auth.cleared, undefined);
  assert.equal(t.lost(), 0);
});

test('the api surface is GET plus exactly the account calls (no generic POST is exported)', () => {
  const t = setup(() => json({}));
  assert.deepEqual(Object.keys(t.api).sort(), ['changePassword', 'confirmPasswordReset', 'createKey', 'get', 'getAccount', 'inspectEmailToken', 'login', 'logout', 'requestPasswordReset', 'resendVerification', 'revealKey', 'signup', 'verifyEmail']);
  assert.equal(SIX.length, 6);
  assert.equal(t.calls.length, 0);
});

test('a 401 invalid_credentials (wrong password) keeps the sign-in; any other 401 ends it', async () => {
  let t = setup(() => env('invalid_credentials', 401));
  await assert.rejects(() => t.api.revealKey('nope'), (e) => e.kind === 'auth' && e.code === 'invalid_credentials');
  assert.equal(t.auth.cleared, undefined);
  assert.equal(t.lost(), 0);
  t = setup(() => env('invalid_key', 401));
  await assert.rejects(() => t.api.createKey(PASSWORD), { kind: 'auth' });
  assert.equal(t.auth.cleared, true);
  assert.equal(t.lost(), 1);
  t = setup(() => env('invalid_credentials', 401), null);
  await assert.rejects(() => t.api.login('a@b.test', 'x'), { code: 'invalid_credentials' });
  assert.equal(t.lost(), 0);
});

test('account POST 429s keep their bucket and Retry-After and never block the shared read budget', async () => {
  const t = setup(() => json({ error: { code: 'rate_limited', message: 'm', details: { retry_after_seconds: 7, bucket: 'key_reveal' } } }, 429, { 'Retry-After': '7' }));
  await assert.rejects(() => t.api.revealKey(PASSWORD), (e) => e.kind === 'rate_limited' && e.retryAfterMs === 7000 && e.details.bucket === 'key_reveal');
  assert.deepEqual(t.budget.blocked, []);
});

test('409 / 403 / 422 account errors are typed with their code and details', async () => {
  let t = setup(() => env('email_taken', 409));
  await assert.rejects(() => t.api.signup('a@b.test', PASSWORD, false), (e) => e.code === 'email_taken' && e.status === 409);
  t = setup(() => env('key_not_viewable', 409, { details: { reason: 'not_stored' } }));
  await assert.rejects(() => t.api.revealKey(PASSWORD), (e) => e.code === 'key_not_viewable' && e.details.reason === 'not_stored');
  t = setup(() => env('weak_password', 422, { details: { reason: 'too_short' } }));
  await assert.rejects(() => t.api.changePassword(PASSWORD, 'x'), (e) => e.kind === 'validation' && e.details.reason === 'too_short');
  t = setup(() => env('signup_disabled', 403));
  await assert.rejects(() => t.api.signup('a@b.test', PASSWORD, false), (e) => e.kind === 'forbidden' && e.code === 'signup_disabled');
  t = setup(() => env('invalid_email', 422));
  await assert.rejects(() => t.api.signup('bad', PASSWORD, false), { code: 'invalid_email' });
});

test('errors never carry the password, the token or a returned key', async () => {
  const t = setup(() => env('invalid_credentials', 401, { message: 'nope' }));
  let err;
  try { await t.api.changePassword(PASSWORD, 'another long passphrase'); } catch (e) { err = e; }
  const dump = JSON.stringify(err) + String(err) + err.message;
  for (const secret of [PASSWORD, 'another long passphrase', TOKEN]) assert.ok(!dump.includes(secret));
  const ok = setup(() => json({ key_prefix: 'ab_NEWKEY01', api_key: NEWKEY, created_at: '2026-10-01T00:00:00Z' }));
  const r = await ok.api.createKey(PASSWORD);
  assert.equal(r.body.api_key, NEWKEY); // returned to the caller, which shows it and drops it
  assert.ok(!JSON.stringify(ok.calls).includes(NEWKEY));
});

test('getAccount is a GET through the interactive budget', async () => {
  const t = setup(() => json({ email: 'a@b.test' }));
  await t.api.getAccount();
  assert.equal(t.calls[0].init.method, 'GET');
  assert.equal(t.calls[0].url, '/v1/account');
  assert.deepEqual(t.budget.taken, ['interactive']);
});

test('POST: missing credential fails as auth without a request; non-JSON 2xx is a parse error', async () => {
  let t = setup(() => json({}), null);
  await assert.rejects(() => t.api.createKey(PASSWORD), { kind: 'auth' });
  assert.equal(t.calls.length, 0);
  t = setup(() => new Response('<html>', { status: 200, headers: { 'Content-Type': 'text/html' } }));
  await assert.rejects(() => t.api.createKey(PASSWORD), { kind: 'parse' });
});

// ------------------------------------------------------------------ UI_SPEC 10.10: the four email calls
const ELEVEN = [...SIX, '/v1/auth/verify-email', '/v1/auth/password-reset', '/v1/auth/password-reset/confirm', '/v1/account/email/resend-verification', '/v1/auth/email-token/inspect'];
const MAILTOK = 'abv_stubVALID_0123456789abcdefghij';

test('inspect / reset request / reset confirm: open calls, no Authorization even when signed in, token only in the body', async () => {
  const t = setup(() => json({ ok: true }));
  await t.api.inspectEmailToken(MAILTOK);
  await t.api.requestPasswordReset('a@b.test');
  await t.api.confirmPasswordReset('abr_stubVALID_0123456789abcdefghij', 'another long passphrase', true);
  assert.deepEqual(t.calls.map((c) => c.url), ['/v1/auth/email-token/inspect', '/v1/auth/password-reset', '/v1/auth/password-reset/confirm']);
  assert.deepEqual(JSON.parse(t.calls[0].init.body), { token: MAILTOK });
  assert.deepEqual(JSON.parse(t.calls[1].init.body), { email: 'a@b.test' });
  assert.deepEqual(JSON.parse(t.calls[2].init.body), { token: 'abr_stubVALID_0123456789abcdefghij', new_password: 'another long passphrase', revoke_api_key: true });
  for (const c of t.calls) {
    assert.equal(c.init.method, 'POST');
    assert.equal(c.init.headers.Authorization, undefined);
    assert.ok(!c.url.includes('abv_') && !c.url.includes('abr_') && !JSON.stringify(c.init.headers).includes('ab'.concat('v_')));
  }
});

test('verifyEmail sends the credential of the account it confirms: the tab\'s, an explicit session, or none', async () => {
  let t = setup(() => json({ ok: true }));
  await t.api.verifyEmail(MAILTOK);
  assert.equal(t.calls[0].init.headers.Authorization, 'Bearer ' + TOKEN);
  assert.deepEqual(JSON.parse(t.calls[0].init.body), { token: MAILTOK });
  assert.ok(!t.calls[0].url.includes('abv_'));
  await t.api.verifyEmail(MAILTOK, undefined, 'abs_other_session_0123456789');
  assert.equal(t.calls[1].init.headers.Authorization, 'Bearer abs_other_session_0123456789');
  t = setup(() => json({ ok: true }), null);
  await t.api.verifyEmail(MAILTOK);
  assert.equal(t.calls[0].init.headers.Authorization, undefined);
  t = setup(() => env('invalid_key', 401));
  await assert.rejects(() => t.api.verifyEmail(MAILTOK, undefined, 'abs_other_session_0123456789'), { kind: 'auth' });
  assert.equal(t.auth.cleared, undefined); // a bad explicit session never signs the tab out
});

test('resendVerification: session POST with an empty object body and the bearer', async () => {
  const t = setup(() => json({ ok: true }, 202));
  await t.api.resendVerification();
  assert.equal(t.calls[0].url, '/v1/account/email/resend-verification');
  assert.equal(t.calls[0].init.headers.Authorization, 'Bearer ' + TOKEN);
  assert.deepEqual(JSON.parse(t.calls[0].init.body), {});
  assert.equal(ELEVEN.length, 11);
});

test('email errors keep code, reason and bucket; their 429s never block the read budget; a 400 never signs out', async () => {
  let t = setup(() => env('invalid_email_token', 400, { details: { reason: 'expired' } }));
  await assert.rejects(() => t.api.verifyEmail(MAILTOK), (e) => e.kind === 'validation' && e.code === 'invalid_email_token' && e.details.reason === 'expired');
  assert.equal(t.lost(), 0);
  t = setup(() => json({ error: { code: 'rate_limited', message: 'm', details: { retry_after_seconds: 7, bucket: 'verify_email' } } }, 429, { 'Retry-After': '7' }));
  await assert.rejects(() => t.api.resendVerification(), (e) => e.kind === 'rate_limited' && e.retryAfterMs === 7000 && e.details.bucket === 'verify_email');
  assert.deepEqual(t.budget.blocked, []);
  t = setup(() => env('email_already_verified', 409));
  await assert.rejects(() => t.api.resendVerification(), { code: 'email_already_verified', status: 409 });
  const dump = JSON.stringify(await t.api.verifyEmail(MAILTOK).catch((e) => e));
  assert.ok(!dump.includes(MAILTOK));
});
