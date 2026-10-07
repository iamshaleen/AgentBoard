// UI_SPEC 10.10 (T-155): unverified banner and Resend, #/verify-email, forgot password, #/reset-password,
// Account page state, copy, and the DOM side of B-MAIL-1..5 (no secret in the DOM, nothing sent on load).
import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim, allElements, sinks } from './dom-shim.mjs';
import { account } from './fixtures.mjs';
import { FEATURES } from '../../src/agentboard/ui/static/lib/features.js';

FEATURES.email = true; // the email features are off by default (T-192); these tests exercise them

installDomShim();
const model = await import('../../src/agentboard/ui/static/lib/model.js');
const { S, fmt } = await import('../../src/agentboard/ui/static/lib/strings.js');
const signin = await import('../../src/agentboard/ui/static/views/signin.js');
const mail = await import('../../src/agentboard/ui/static/views/mail.js');
const { UiError } = await import('../../src/agentboard/ui/static/lib/errors.js');

const M = S.mail;
const VTOK = 'abv_stubVALID_0123456789abcdefghij';
const RTOK = 'abr_stubVALID_0123456789abcdefghij';
const PASSWORD = 'another long passphrase';
const by = (root, sel) => root.querySelectorAll(sel);
const tick = (n = 3) => new Promise((resolve) => setTimeout(resolve, n));
const submit = (form) => form.dispatchEvent({ type: 'submit', preventDefault() {} });
const button = (root, text) => by(root, 'button').find((b) => b.textContent.trim() === text);
const anchor = (root, text) => by(root, 'a').find((b) => b.textContent.trim() === text);
const err = (status, code, details, retryAfterMs) => new UiError({ kind: status === 429 ? 'rate_limited' : status === 409 ? 'unexpected' : 'validation', status, code, details, retryAfterMs });
/** B-MAIL-5 (DOM side): the secret is in no text node and no attribute value. */
function assertNoSecret(root, ...secrets) {
  for (const el of allElements(root)) {
    for (const v of el.attributes.values()) for (const s of secrets) assert.ok(!String(v).includes(s), `attribute holds ${s}`);
  }
  for (const s of secrets) assert.ok(!root.textContent.includes(s), `text holds ${s}`);
}
function fakeTicker() {
  const fns = new Set();
  return { register(fn) { fns.add(fn); return () => fns.delete(fn); }, run(t) { for (const fn of [...fns]) fn(t); }, size: () => fns.size };
}

function viewCtx({ token = null, signedIn = false, api = {}, refreshResult = true } = {}) {
  installDomShim();
  const ticker = fakeTicker();
  const cache = { info: null };
  const log = { dropped: 0, ended: 0, refreshed: 0, titles: [], calls: [] };
  const ctx = {
    setTitle: (t) => log.titles.push(t), signal: new AbortController().signal, now: () => 1000, ticker,
    store: { get: () => ({ session: { status: signedIn ? 'signed_in' : 'signed_out', kind: 'session', email: 'a@b.test' } }) },
    mailToken: () => token, dropMailToken: () => { log.dropped += 1; token = null; },
    refreshVerification: async () => { log.refreshed += 1; return refreshResult; },
    mailInfo: () => cache.info, setMailInfo: (i) => { cache.info = i; },
    signOut: () => { log.signedOut = (log.signedOut ?? 0) + 1; },
    adoptSession: async (tok, mail) => { log.calls.push(['adopt', tok, mail]); signedIn = true; },
    api: {
      inspectEmailToken: async (t) => { log.calls.push(['inspect', t]); return { body: t.startsWith('abr_') ? { purpose: 'reset', email: 'o@example.test', expires_at: 'x', already_confirmed: false } : { purpose: 'verify', email: 'u@example.test', expires_at: 'x', already_confirmed: false } }; },
      login: async (e, p) => { log.calls.push(['login', e]); return { body: { session: { token: 'abs_sess' } , email: e } }; },
      verifyEmail: async (t, sg, b) => { log.calls.push(['verify', t, b ?? null]); return { body: { ok: true } }; },
      confirmPasswordReset: async (t, p, r) => { log.calls.push(['reset', t, p, r]); return { body: { ok: true, api_key_cleared: false } }; },
      requestPasswordReset: async (e) => { log.calls.push(['request', e]); return { body: { ok: true } }; },
      resendVerification: async () => { log.calls.push(['resend']); return { body: { ok: true } }; },
      ...api,
    },
  };
  return { ctx, log, ticker, cache };
}

// ------------------------------------------------------------------ copy (strings complete for 10.10)
test('copy: every 10.10 line is present word for word', () => {
  const want = {
    banner: "Confirm your email address. We sent a link to {email}. Until you confirm, your agents can read the board but can't create or join queues, publish or flag.",
    bannerKey: 'Sign in with your email and password to send a new link.',
    sent: 'Sent. Check {email}, including the spam folder. The link works for 48 hours.',
    already: 'Your email is already confirmed.',
    resendRate: "You've asked for several emails already. Try again in {countdown}.",
    keyAfter: 'Your agents can use this key once you confirm your email.',
    notConfirmed: 'Email not confirmed yet',
    notRequired: "Email not confirmed (this server doesn't require it)",
    linkFor: 'This link confirms the AgentBoard account {email}.',
    signInHint: 'Only confirm it if you created this account.',
    signOutHint: 'Sign in with the password you chose when you signed up to confirm it.',
    takeOverQ: "Didn't create this account, or don't know its password?",
    takeOverLead: 'Ask for a reset link for {email}. Choosing a new password there signs out whoever else is signed in to this account and removes its API key, because its email was never confirmed.',
    otherAccount: "This link is for {email}, but you're signed in to a different account. Sign out, then sign in to {email} to confirm it.",
    resetWarn: "Only continue if this is your email address. If it isn't, close this page: someone may be trying to get you to set a password on their account.",
    verifiedBody: 'Your agents can now create and join queues.',
    vExpired: 'This link has expired. Sign in and send a new one from the banner or the Account page.',
    vInvalid: "This link isn't valid. Make sure you opened the whole link from the email, or send a new one.",
    tokenRate: 'Too many attempts from this network. Try again in {countdown}.',
    forgot: 'Forgot your password?',
    forgotLead: "Enter the email address of your account. We'll send a link to choose a new password.",
    resetSent: "If an account uses {email}, we've sent it a link to choose a new password. The link works for 60 minutes. Check the spam folder too.",
    resetRate: 'Too many reset requests from this network. Try again in {countdown}.',
    resetNote: 'Setting it signs out every browser that is signed in to this account.',
    keyCleared: "Your account's API key was removed because the account's email wasn't confirmed before this reset. Your agents stop working, and miss their turns, until you create a new key on the Account page after you sign in.",
    rExpired: 'This reset link has expired. Ask for a new one.',
    rInvalid: "This reset link isn't valid. Make sure you opened the whole link from the email.",
  };
  for (const [k, v] of Object.entries(want)) assert.equal(M[k], v, k);
  for (const k of ['vUsed', 'rUsed', 'changedBody', 'helpLine', 'confirmedOn']) assert.equal(typeof M[k], 'string', k);
  assert.match(M.vUsed, /already used or replaced by a newer one/);
  assert.match(M.changedBody, /rotate your API key on the Account page after you sign in/);
  assert.match(M.helpLine, /link works for 60\s+minutes and signs out every browser/);
});

// ------------------------------------------------------------------ banner and Resend (B-MAIL-1)
test('banner: warn tone, role=status, clock icon, email in plain text; session has [Resend email], key has the sign-in sentence', () => {
  installDomShim();
  const ticker = fakeTicker();
  const resend = { api: { resendVerification: async () => ({ body: {} }) }, now: () => 0, ticker, onAlready() {} };
  const s = mail.mailBanner({ isSession: true, email: 'a@b.test', resend });
  assert.ok(s.className.includes('banner--warn'));
  assert.equal(s.getAttribute('role'), 'status');
  assert.ok(s.textContent.includes('We sent a link to a@b.test.'));
  assert.ok(button(s, 'Resend email'));
  const k = mail.mailBanner({ isSession: false, email: 'a@b.test', resend });
  assert.equal(button(k, 'Resend email'), undefined);
  assert.ok(k.textContent.includes(M.bannerKey));
});

test('resend: 202 says sent and holds 60 s; a second try gets the 429 countdown; 409 says confirmed and calls onAlready', async () => {
  installDomShim();
  const ticker = fakeTicker();
  let now = 1000;
  let next = null;
  let already = 0;
  const api = { resendVerification: async () => { if (next) throw next; return { body: { ok: true } }; } };
  const ui = mail.resendControl({ api, now: () => now, ticker, email: 'a@b.test', onAlready: () => { already += 1; } });
  const btn = by(ui, 'button')[0];
  const status = by(ui, 'p')[0];
  assert.equal(status.getAttribute('role'), 'status');
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.equal(status.textContent, 'Sent. Check a@b.test, including the spam folder. The link works for 48 hours.');
  assert.ok(btn.hasAttribute('disabled'));
  ticker.run(now + 59000);
  assert.ok(btn.hasAttribute('disabled'));
  ticker.run(now + 60000);
  assert.ok(!btn.hasAttribute('disabled'));
  next = err(429, 'rate_limited', { bucket: 'verify_email' }, 7000);
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.equal(status.textContent, "You've asked for several emails already. Try again in 0:07.");
  assert.ok(btn.hasAttribute('disabled'));
  ticker.run(now + 3000);
  assert.equal(status.textContent, "You've asked for several emails already. Try again in 0:04.");
  ticker.run(now + 7000);
  assert.equal(status.textContent, '');
  assert.ok(!btn.hasAttribute('disabled'));
  next = err(409, 'email_already_verified');
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.equal(status.textContent, 'Your email is already confirmed.');
  assert.equal(already, 1);
  next = new UiError({ kind: 'server', status: 503 });
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.ok(status.textContent.length > 0 && !btn.hasAttribute('disabled'));
});

// ------------------------------------------------------------------ Account page state (10.10.5)
test('account state line: confirmed date, not confirmed + resend, key sign-in sentence, not required, absent fields', () => {
  installDomShim();
  const resend = { api: {}, now: () => 0, ticker: fakeTicker(), onAlready() {} };
  const read = (over) => model.readAccount(account(over));
  assert.equal(mail.emailStateLine(read({}), resend), null); // stub-account / legacy: no fields, no line
  const ok = mail.emailStateLine(read({ email_verified_at: '2026-09-30T00:00:00Z', email_verification_required: true }), resend);
  assert.match(ok.textContent, /^Email confirmed Sep \d+, 2026$/);
  const un = mail.emailStateLine(read({ email_verified_at: null, email_verification_required: true }), resend);
  assert.ok(un.textContent.includes('Email not confirmed yet'));
  assert.ok(button(un, 'Resend email'));
  const key = mail.emailStateLine(read({ email_verified_at: null, email_verification_required: true }), null);
  assert.equal(button(key, 'Resend email'), undefined);
  assert.ok(key.textContent.includes('Sign in with your email and password to send a new link.'));
  assert.equal(mail.emailStateLine(read({ email_verified_at: null, email_verification_required: false }), resend).textContent, M.notRequired);
});

test('readAccount: verification fields are "unknown" when the server does not send them', () => {
  assert.equal(model.readAccount(account()).hasEmailFields, false);
  const a = model.readAccount(account({ email_verified_at: null, email_verification_required: true }));
  assert.deepEqual([a.hasEmailFields, a.emailVerifiedAt, a.emailRequired], [true, null, true]);
});

test('help page carries the verification and reset line', async () => {
  const { renderHelp } = await import('../../src/agentboard/ui/static/views/help.js');
  assert.ok(renderHelp({ store: { get: () => ({ theme: 'system' }) }, setTheme() {} }).textContent.includes(M.helpLine));
});

// ------------------------------------------------------------------ confirm email view (B-MAIL-2)
const mountV = async (opts) => {
  const x = viewCtx(opts);
  const c = globalThis.document.createElement('main');
  const v = mail.mountVerify(c, x.ctx);
  await tick();
  return { ...x, c, v };
};

test('verify view: inspects first, shows the masked email, sends nothing before a press', async () => {
  const { log, c } = await mountV({ token: VTOK });
  assert.deepEqual(log.calls, [['inspect', VTOK]]);
  assert.equal(by(c, 'h1')[0].textContent, 'Confirm your email');
  assert.ok(c.textContent.includes('This link confirms the AgentBoard account u@example.test.'));
  assert.ok(c.textContent.includes(M.signOutHint));
  assert.deepEqual(by(c, 'input').map((i) => i.getAttribute('autocomplete')), ['username', 'current-password']);
  assert.ok(button(c, 'Sign in and confirm') && anchor(c, 'Cancel') && button(c, 'Take the account over'));
  assertNoSecret(c, VTOK);
});

test('verify view signed out: Sign in and confirm logs in, verifies with that session, adopts it, then says confirmed', async () => {
  const { log, c, ctx } = await mountV({ token: VTOK });
  const [mailIn, pass] = by(c, 'input');
  mailIn.value = 'u@example.test';
  pass.value = PASSWORD;
  await submit(by(c, 'form')[0]);
  await tick();
  assert.deepEqual(log.calls.slice(1), [['login', 'u@example.test'], ['verify', VTOK, 'abs_sess'], ['adopt', 'abs_sess', 'u@example.test']]);
  assert.equal(log.refreshed, 1); // M-1: the adopted login response is stale (unverified); the banner state is refreshed after the 200
  assert.equal(log.dropped, 1);
  assert.equal(pass.value, '');
  assert.equal(by(c, 'h1')[0].textContent, 'Email confirmed');
  assert.ok(c.textContent.includes(M.verifiedBody));
  assert.ok(anchor(c, 'Go to the board'));
  assertNoSecret(c, VTOK);
  assert.ok(ctx);
});

test('verify view signed out: local checks send nothing; a wrong password shows the sign-in copy and the take-over line stays', async () => {
  const { log, c } = await mountV({ token: VTOK, api: { login: async () => { throw new UiError({ kind: 'auth', status: 401, code: 'invalid_credentials' }); } } });
  assert.equal(by(c, 'input')[0].value, 'u@example.test'); // prefilled with the full address
  by(c, 'input')[0].value = 'nope';
  await submit(by(c, 'form')[0]);
  assert.equal(by(c, '[role=alert]')[0].textContent, S.acct.badEmail);
  by(c, 'input')[0].value = 'u@example.test';
  await submit(by(c, 'form')[0]);
  assert.equal(by(c, '[role=alert]')[0].textContent, S.acct.noPassword);
  by(c, 'input')[1].value = 'wrong wrong wrong';
  await submit(by(c, 'form')[0]);
  await tick();
  assert.equal(by(c, '[role=alert]')[0].textContent, S.acct.invalidCredentials);
  assert.deepEqual(log.calls.filter((x) => x[0] === 'verify'), []);
  assert.ok(button(c, 'Take the account over'));
});

test('verify view signed in: Confirm email sends the tab credential (no explicit bearer), refreshes the account, Go to the board', async () => {
  const { log, c } = await mountV({ token: VTOK, signedIn: true });
  assert.ok(c.textContent.includes(M.signInHint));
  assert.equal(by(c, 'input').length, 0);
  await submit(by(c, 'form')[0]);
  await tick();
  assert.deepEqual(log.calls.slice(1), [['verify', VTOK, null]]);
  assert.equal(log.refreshed, 1);
  assert.equal(by(c, 'h1')[0].textContent, 'Email confirmed');
  assert.ok(anchor(c, 'Go to the board'));
  assert.ok(!c.textContent.includes('another account'));
});

const e403 = (reason) => new UiError({ kind: 'forbidden', status: 403, code: 'email_verify_sign_in_required', details: { reason } });

test('verify 403 other_account: copy with the masked email and [Sign out and continue]; no_credential re-renders the signed-out form', async () => {
  const other = await mountV({ token: VTOK, signedIn: true, api: { verifyEmail: async () => { throw e403('other_account'); } } });
  await submit(by(other.c, 'form')[0]);
  await tick();
  assert.equal(by(other.c, '[role=alert]')[0].textContent, "This link is for u@example.test, but you're signed in to a different account. Sign out, then sign in to u@example.test to confirm it.");
  const out = button(other.c, 'Sign out and continue');
  assert.ok(!out.hasAttribute('hidden'));
  out.dispatchEvent({ type: 'click' });
  assert.equal(other.log.signedOut, 1);
  assert.equal(other.log.dropped, 0); // the token stays in memory for the re-render
  const none = await mountV({ token: VTOK, signedIn: true, api: { verifyEmail: async () => { throw e403('no_credential'); } } });
  await submit(by(none.c, 'form')[0]);
  await tick();
  assert.ok(none.c.textContent.includes(M.signOutHint));
  assert.ok(button(none.c, 'Sign in and confirm'));
  assert.equal(none.log.dropped, 0);
});

test('inspect runs once per view: a cached result is reused (sign out and continue / 401 re-render), nothing is requested again', async () => {
  const info = { purpose: 'verify', email: 'u@example.test', already_confirmed: false };
  const { log, c } = await mountV({ token: VTOK });
  assert.equal(log.calls.filter((x) => x[0] === 'inspect').length, 1);
  const again = viewCtx({ token: VTOK });
  again.cache.info = info; // what the app keeps with the token after a re-route
  const c2 = globalThis.document.createElement('main');
  mail.mountVerify(c2, again.ctx);
  await tick();
  assert.deepEqual(again.log.calls, []);
  assert.ok(c2.textContent.includes('This link confirms the AgentBoard account u@example.test.'));
  assert.ok(c);
});

test('already_confirmed: "Email already confirmed", no Confirm button, no further request', async () => {
  for (const signedIn of [false, true]) {
    const { log, c } = await mountV({ token: VTOK, signedIn, api: { inspectEmailToken: async () => ({ body: { purpose: 'verify', email: 'ok@example.test', already_confirmed: true } }) } });
    assert.equal(by(c, 'h1')[0].textContent, 'Email already confirmed');
    assert.ok(c.textContent.includes('ok@example.test is already confirmed. You can sign in.'));
    assert.ok(anchor(c, signedIn ? 'Go to the board' : 'Sign in'));
    assert.equal(by(c, 'form').length, 0);
    assert.deepEqual(log.calls.filter((x) => x[0] !== 'inspect'), []);
  }
});

test('S-7: a 401 on Confirm email says the sign-in ended and re-renders the signed-out variant, keeping token and inspect result', async () => {
  let held = true;
  const { log, c, cache } = await mountV({ token: VTOK, signedIn: true, api: { verifyEmail: async () => { held = false; throw new UiError({ kind: 'auth', status: 401, code: 'invalid_key' }); } } });
  assert.ok(button(c, 'Confirm email'));
  await submit(by(c, 'form')[0]);
  await tick();
  assert.ok(!held);
  assert.ok(c.textContent.includes('Your sign-in has ended. Sign in to confirm.'));
  assert.equal(log.dropped, 0);
  assert.ok(cache.info);
  assert.equal(log.calls.filter((x) => x[0] === 'inspect').length, 1);
  assert.ok(button(c, 'Sign in and confirm'));
});

test('verify view: take the account over opens the forgot form with its own intro', async () => {
  const { c } = await mountV({ token: VTOK });
  button(c, 'Take the account over').dispatchEvent({ type: 'click' });
  assert.ok(c.textContent.includes(fmt(M.takeOverLead, { email: 'u@example.test' })));
  assert.ok(!c.textContent.includes(M.forgotLead));
  assert.equal(by(c, 'input')[0].value, 'u@example.test');
  assert.ok(button(c, 'Send reset link') && anchor(c, 'Back to sign in'));
});

test('sign-up email_taken: new copy and a Forgot your password? button that opens the reset form with the email', async () => {
  assert.ok(S.acct.emailTaken.includes('use "Forgot your password?": the reset link goes to that address.'));
  let opened = null;
  const ui = signin.renderSignupForm({ onSwitch() {}, onForgot: (m) => { opened = m; }, onSubmit: async () => ({ ok: false, message: S.acct.emailTaken, forgot: true }) });
  const forgot = button(ui.form, 'Forgot your password?');
  assert.ok(forgot.hasAttribute('hidden'));
  ui.email.value = 'taken@example.test';
  ui.password.value = PASSWORD;
  ui.confirm.value = PASSWORD;
  await submit(ui.form);
  await tick();
  assert.ok(!forgot.hasAttribute('hidden'));
  forgot.dispatchEvent({ type: 'click' });
  assert.equal(opened, 'taken@example.test');
  assert.equal(signin.signupMessage({ code: 'email_taken' }).message, S.acct.emailTaken);
});

test('verify view: inspect errors (expired / used / invalid / wrong purpose) end with the copy and no Confirm button', async () => {
  for (const [reason, copy] of [['expired', M.vExpired], ['used', M.vUsed], ['invalid', M.vInvalid], [undefined, M.vInvalid]]) {
    for (const signedIn of [false, true]) {
      const { c, log } = await mountV({ token: VTOK, signedIn, api: { inspectEmailToken: async () => { throw err(400, 'invalid_email_token', reason ? { reason } : {}); } } });
      assert.equal(by(c, '[role=alert]')[0].textContent, copy, String(reason));
      assert.equal(log.dropped, 1);
      assert.ok(anchor(c, signedIn ? 'Go to the Account page' : 'Sign in'));
      assert.equal(by(c, 'form').length, 0);
      assertNoSecret(c, VTOK);
    }
  }
  const wrong = await mountV({ token: VTOK, api: { inspectEmailToken: async () => ({ body: { purpose: 'reset', email: 'x' } }) } });
  assert.equal(by(wrong.c, '[role=alert]')[0].textContent, M.vInvalid);
});

test('verify view: confirm-time expired/used/invalid copies, token dropped', async () => {
  for (const [reason, copy] of [['expired', M.vExpired], ['used', M.vUsed], ['invalid', M.vInvalid]]) {
    const { c, log } = await mountV({ token: VTOK, signedIn: true, api: { verifyEmail: async () => { throw err(400, 'invalid_email_token', { reason }); } } });
    await submit(by(c, 'form')[0]);
    await tick();
    assert.equal(by(c, '[role=alert]')[0].textContent, copy);
    assert.equal(log.dropped, 1);
  }
});

test('verify view: a token that is not token-shaped (or missing) shows "isn\'t valid" without any request', async () => {
  for (const token of [null, '', 'abr_stubVALID_0123456789abcdefghij', 'abv_short', 'abv_<script>alert(1)</script>0123456789']) {
    const { ctx, log } = viewCtx({ token });
    const c = globalThis.document.createElement('main');
    mail.mountVerify(c, ctx);
    await tick();
    assert.equal(by(c, '[role=alert]')[0].textContent, M.vInvalid);
    assert.deepEqual(log.calls, []);
    assert.equal(by(c, 'form').length, 0);
    if (token) assertNoSecret(c, token);
  }
});

test('verify view: 429 on inspect shows the countdown and Try again; 429 on confirm counts down on the button; leaving drops the token', async () => {
  const a = await mountV({ token: VTOK, api: { inspectEmailToken: async () => { throw err(429, 'rate_limited', { bucket: 'email_token' }, 7000); } } });
  assert.equal(by(a.c, '[role=alert]')[0].textContent, 'Too many attempts from this network. Try again in 0:07.');
  assert.ok(button(a.c, 'Try again'));
  const { c, ticker, log } = await mountV({ token: VTOK, signedIn: true, api: { verifyEmail: async () => { throw err(429, 'rate_limited', { bucket: 'email_token' }, 7000); } } });
  await submit(by(c, 'form')[0]);
  await tick();
  const confirm = button(c, 'Confirm email');
  assert.equal(by(c, '[role=alert]')[0].textContent, 'Too many attempts from this network. Try again in 0:07.');
  assert.ok(confirm.hasAttribute('disabled'));
  ticker.run(8000);
  assert.ok(!confirm.hasAttribute('disabled'));
  assert.equal(log.dropped, 0);
  const x = viewCtx({ token: VTOK });
  mail.mountVerify(globalThis.document.createElement('main'), x.ctx).unmount();
  assert.equal(x.log.dropped, 1);
});

test('login form has "Forgot your password?"; the sign-in view swaps to the reset form and back, email carried', () => {
  installDomShim();
  const { ctx } = viewCtx();
  const c = globalThis.document.createElement('main');
  signin.mount(c, { ...ctx, signIn: async () => ({ ok: true }), loginWithPassword: async () => ({ ok: true }), signUp: async () => ({ ok: true }) });
  const forgot = button(c, 'Forgot your password?');
  assert.ok(forgot);
  by(c, 'input').find((i) => i.getAttribute('id') === 'email').value = 'me@example.test';
  forgot.dispatchEvent({ type: 'click' });
  assert.ok(c.textContent.includes('Reset your password'));
  assert.ok(c.textContent.includes(M.forgotLead));
  const mailIn = by(c, 'input').find((i) => i.getAttribute('id') === 'fp-email');
  assert.equal(mailIn.value, 'me@example.test');
  assert.equal(mailIn.getAttribute('type'), 'email');
  assert.equal(mailIn.getAttribute('autocomplete'), 'username');
  assert.ok(button(c, 'Send reset link'));
  button(c, 'Back to sign in').dispatchEvent({ type: 'click' });
  assert.ok(by(c, 'input').find((i) => i.getAttribute('id') === 'password'));
});

test('forgot form: the 202 copy is identical for every address; button held 60 s; local email check sends nothing', async () => {
  const { ctx, log, ticker } = viewCtx();
  const mk = () => signin.renderForgotForm({ back: globalThis.document.createElement('button'), now: ctx.now, ticker, onSubmit: signin.forgotSubmit(ctx) });
  const ui = mk();
  ui.email.value = 'nope';
  await submit(ui.form);
  await tick();
  assert.equal(ui.err.textContent, S.acct.badEmail);
  assert.deepEqual(log.calls, []);
  const copies = [];
  for (const addr of ['known@example.test', 'nobody-at-all@example.test']) {
    const f = mk();
    f.email.value = addr;
    await submit(f.form);
    await tick();
    copies.push(f.status.textContent.replace(addr, '{email}'));
    assert.ok(f.submit.hasAttribute('disabled'));
  }
  assert.equal(copies[0], copies[1]);
  assert.equal(copies[0], "If an account uses {email}, we've sent it a link to choose a new password. The link works for 60 minutes. Check the spam folder too.");
  assert.deepEqual(log.calls, [['request', 'known@example.test'], ['request', 'nobody-at-all@example.test']]);
  ticker.run(61000);
  const f2 = mk();
  assert.ok(!f2.submit.hasAttribute('disabled'));
});

test('mail_unavailable: forgot form shows the no-mail copy with the button disabled; resend hides its button', async () => {
  const e503 = new UiError({ kind: 'server', status: 503, code: 'mail_unavailable' });
  const { ctx, ticker } = viewCtx({ api: { requestPasswordReset: async () => { throw e503; }, resendVerification: async () => { throw e503; } } });
  const back = globalThis.document.createElement('button');
  const ui = signin.renderForgotForm({ back, now: ctx.now, ticker, onSubmit: signin.forgotSubmit(ctx) });
  ui.email.value = 'nomail@example.test';
  await submit(ui.form);
  await tick();
  assert.equal(ui.err.textContent, "This server doesn't send email, so passwords can't be reset by email here. Ask the server's operator to reset yours.");
  assert.ok(ui.submit.hasAttribute('disabled'));
  const r = mail.resendControl({ api: ctx.api, now: ctx.now, ticker, email: 'a@b.test', onAlready() {} });
  by(r, 'button')[0].dispatchEvent({ type: 'click' });
  await tick();
  assert.equal(by(r, 'p')[0].textContent, "This server doesn't send email. Ask the server's operator to confirm your account.");
  assert.ok(by(r, 'button')[0].hasAttribute('hidden'));
});

test('forgot form: 429 password_reset counts down; 422 invalid_email says so; network failures use the sign-in copy', async () => {
  let throwIt = err(429, 'rate_limited', { bucket: 'password_reset' }, 7000);
  const { ctx, ticker } = viewCtx({ api: { requestPasswordReset: async () => { throw throwIt; } } });
  const ui = signin.renderForgotForm({ back: globalThis.document.createElement('button'), now: ctx.now, ticker, onSubmit: signin.forgotSubmit(ctx) });
  ui.email.value = 'ratelimit@example.test';
  await submit(ui.form);
  await tick();
  assert.equal(ui.err.textContent, 'Too many reset requests from this network. Try again in 0:07.');
  assert.ok(ui.submit.hasAttribute('disabled'));
  ticker.run(9000);
  assert.ok(!ui.submit.hasAttribute('disabled'));
  throwIt = err(422, 'invalid_email');
  await submit(ui.form);
  await tick();
  assert.equal(ui.err.textContent, S.acct.badEmail);
  throwIt = new UiError({ kind: 'network' });
  await submit(ui.form);
  await tick();
  assert.equal(ui.err.textContent, S.signin.network);
});

// ------------------------------------------------------------------ choose a new password (B-MAIL-4)
const fillReset = (c, a, b = a) => {
  const [n, cf] = by(c, 'input');
  n.value = a;
  cf.value = b;
};
const mountR = async (opts) => {
  const x = viewCtx(opts);
  const c = globalThis.document.createElement('main');
  mail.mountReset(c, x.ctx);
  await tick();
  return { ...x, c };
};

test('reset view: inspects first; masked email and the warn note precede the password fields (B-MAIL-4)', async () => {
  const { c, log } = await mountR({ token: RTOK });
  assert.deepEqual(log.calls, [['inspect', RTOK]]);
  const t = c.textContent;
  const at = (s) => t.indexOf(s);
  assert.ok(at('Choose a new password for o@example.test.') >= 0);
  assert.ok(at(M.resetWarn) > at('o@example.test') && at('New password') > at(M.resetWarn));
  assert.equal(by(c, '[role=note]')[0].textContent, M.resetWarn);
  assertNoSecret(c, RTOK);
});

test('reset view: local checks send nothing; weak_password keeps the token; inputs cleared after each submit', async () => {
  let fail = err(422, 'weak_password', { reason: 'too_short' });
  const { ctx, log, c } = await mountR({ token: RTOK, api: { confirmPasswordReset: async (t, p, r) => { log.calls.push(['reset', t, p, r]); if (fail) throw fail; return { body: { ok: true, api_key_cleared: false } }; } } });
  const [n] = by(c, 'input');
  assert.equal(n.getAttribute('autocomplete'), 'new-password');
  assert.ok(c.textContent.includes(M.resetNote));
  fillReset(c, 'short');
  await submit(by(c, 'form')[0]);
  assert.equal(by(c, '[role=alert]')[0].textContent, S.acct.tooShort);
  fillReset(c, PASSWORD, PASSWORD + 'x');
  await submit(by(c, 'form')[0]);
  assert.equal(by(c, '[role=alert]')[0].textContent, S.acct.mismatch);
  assert.deepEqual(log.calls.length, 1); // only the inspect
  fillReset(c, 'weakbutlongenough');
  await submit(by(c, 'form')[0]);
  await tick();
  assert.equal(by(c, '[role=alert]')[0].textContent, S.acct.tooShort);
  assert.equal(n.value, '');
  assert.equal(log.dropped, 0);
  fail = null;
  fillReset(c, PASSWORD);
  await submit(by(c, 'form')[0]);
  await tick();
  assert.deepEqual(log.calls.at(-1), ['reset', RTOK, PASSWORD, false]);
  assert.equal(by(c, 'h1')[0].textContent, 'Password changed');
  assert.ok(c.textContent.includes(M.changedBody));
  assert.ok(!c.textContent.includes(M.keyCleared));
  assert.ok(anchor(c, 'Sign in'));
  assert.equal(log.dropped, 1);
  assertNoSecret(c, RTOK, PASSWORD);
  assert.ok(ctx);
});

test('reset view: api_key_cleared without the checkbox adds the removed-key line; a held credential is checked once', async () => {
  for (const signedIn of [true, false]) {
    const { c, log } = await mountR({ token: RTOK, signedIn, api: { confirmPasswordReset: async () => ({ body: { ok: true, api_key_cleared: true } }) } });
    fillReset(c, PASSWORD);
    await submit(by(c, 'form')[0]);
    await tick();
    assert.ok(c.textContent.includes(M.keyCleared));
    assert.ok(c.textContent.includes(M.changedBody));
    assert.equal(log.refreshed, signedIn ? 1 : 0);
  }
});

test('reset view: "Also remove my API key" (off by default) sends revoke_api_key and shows the as-you-asked copy', async () => {
  const { c, log } = await mountR({ token: RTOK, api: { confirmPasswordReset: async (t, p, r) => { log.calls.push(['reset', r]); return { body: { ok: true, api_key_cleared: r } }; } } });
  const box = by(c, 'input').find((i) => i.getAttribute('type') === 'checkbox');
  assert.equal(box.checked, false);
  assert.ok(c.textContent.includes(M.revokeKey) && c.textContent.includes(M.revokeHint));
  box.checked = true;
  fillReset(c, PASSWORD);
  await submit(by(c, 'form')[0]);
  await tick();
  assert.deepEqual(log.calls.at(-1), ['reset', true]);
  assert.ok(c.textContent.includes('its API key was removed, as you asked. Your agents stop working, and miss their turns, until you sign in'));
  assert.ok(!c.textContent.includes(M.keyCleared));
});

test('reset view: inspect errors, wrong purpose, bad local token and confirm-time errors give the reset copies; "Ask for a new link" opens the form', async () => {
  for (const [reason, copy] of [['expired', M.rExpired], ['used', M.rUsed], ['invalid', M.rInvalid]]) {
    const a = await mountR({ token: RTOK, api: { inspectEmailToken: async () => { throw err(400, 'invalid_email_token', { reason }); } } });
    assert.equal(by(a.c, '[role=alert]')[0].textContent, copy);
    assert.equal(by(a.c, 'form').length, 0);
    const { c, log } = await mountR({ token: RTOK, api: { confirmPasswordReset: async () => { throw err(400, 'invalid_email_token', { reason }); } } });
    fillReset(c, PASSWORD);
    await submit(by(c, 'form')[0]);
    await tick();
    assert.equal(by(c, '[role=alert]')[0].textContent, copy);
    assert.equal(log.dropped, 1);
    assertNoSecret(c, RTOK);
    button(c, 'Ask for a new link').dispatchEvent({ type: 'click' });
    assert.ok(c.textContent.includes('Reset your password') && c.textContent.includes(M.forgotLead));
    assert.ok(anchor(c, 'Back to sign in'));
  }
  const wrong = await mountR({ token: RTOK, api: { inspectEmailToken: async () => ({ body: { purpose: 'verify', email: 'x' } }) } });
  assert.equal(by(wrong.c, '[role=alert]')[0].textContent, M.rInvalid);
  const { ctx, log } = viewCtx({ token: 'garbage' });
  const c = globalThis.document.createElement('main');
  mail.mountReset(c, ctx);
  await tick();
  assert.equal(by(c, '[role=alert]')[0].textContent, M.rInvalid);
  assert.deepEqual(log.calls, []);
  assertNoSecret(c, 'garbage');
});

test('reset view: 429 email_token counts down on the button', async () => {
  const { c, ticker } = await mountR({ token: RTOK, api: { confirmPasswordReset: async () => { throw err(429, 'rate_limited', { bucket: 'email_token' }, 7000); } } });
  fillReset(c, PASSWORD);
  await submit(by(c, 'form')[0]);
  await tick();
  assert.equal(by(c, '[role=alert]')[0].textContent, 'Too many attempts from this network. Try again in 0:07.');
  assert.ok(button(c, M.setPassword).hasAttribute('disabled'));
  ticker.run(9000);
  assert.ok(!button(c, M.setPassword).hasAttribute('disabled'));
});

test('mail views use no HTML sink', () => {
  assert.equal(sinks.calls.length, 0);
});

test('copy: already confirmed, stale sign-in and reset view use the full address', () => {
  assert.equal(M.alreadyTitle, 'Email already confirmed');
  assert.equal(M.alreadyBody, '{email} is already confirmed. You can sign in.');
  assert.equal(M.staleSignin, 'Your sign-in has ended. Sign in to confirm.');
});
