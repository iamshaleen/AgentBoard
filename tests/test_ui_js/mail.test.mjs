// UI_SPEC 10.10 (T-155): unverified banner and Resend, #/verify-email, forgot password, #/reset-password,
// Account page state, copy, and the DOM side of B-MAIL-1..5 (no secret in the DOM, nothing sent on load).
import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim, allElements, sinks } from './dom-shim.mjs';
import { account } from './fixtures.mjs';

installDomShim();
const model = await import('../../src/agentboard/ui/static/lib/model.js');
const { S } = await import('../../src/agentboard/ui/static/lib/strings.js');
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
  const log = { dropped: 0, ended: 0, refreshed: 0, titles: [], calls: [] };
  const ctx = {
    setTitle: (t) => log.titles.push(t), signal: new AbortController().signal, now: () => 1000, ticker,
    store: { get: () => ({ session: { status: signedIn ? 'signed_in' : 'signed_out', kind: 'session', email: 'a@b.test' } }) },
    mailToken: () => token, dropMailToken: () => { log.dropped += 1; token = null; },
    refreshVerification: async () => { log.refreshed += 1; return refreshResult; },
    api: {
      verifyEmail: async (t) => { log.calls.push(['verify', t]); return { body: { ok: true } }; },
      confirmPasswordReset: async (t, p, r) => { log.calls.push(['reset', t, p, r]); return { body: { ok: true, api_key_cleared: false } }; },
      requestPasswordReset: async (e) => { log.calls.push(['request', e]); return { body: { ok: true } }; },
      resendVerification: async () => { log.calls.push(['resend']); return { body: { ok: true } }; },
      ...api,
    },
  };
  return { ctx, log, ticker };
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
    verifyLead: 'Confirm the email address of your AgentBoard account. Only do this if you created the account yourself.',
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
test('verify view: nothing is sent on load; Confirm sends the token once; 200 drops it and offers Sign in (signed out)', async () => {
  const { ctx, log } = viewCtx({ token: VTOK });
  const c = globalThis.document.createElement('main');
  const v = mail.mountVerify(c, ctx);
  assert.deepEqual(log.calls, []);
  assert.equal(by(c, 'h1')[0].textContent, 'Confirm your email');
  assert.ok(c.textContent.includes(M.verifyLead));
  assert.ok(anchor(c, 'Cancel'));
  assert.equal(v.focusTarget, button(c, 'Confirm email'));
  await submit(by(c, 'form')[0]);
  await tick();
  assert.deepEqual(log.calls, [['verify', VTOK]]);
  assert.equal(log.dropped, 1);
  assert.equal(by(c, 'h1')[0].textContent, 'Email confirmed');
  assert.ok(c.textContent.includes('The email address is confirmed. Sign in to continue.'));
  assert.ok(anchor(c, 'Sign in'));
  assert.equal(log.refreshed, 0);
  assertNoSecret(c, VTOK);
});

test('verify view signed in: refreshes the account (banner goes) and offers Go to the board', async () => {
  const { ctx, log } = viewCtx({ token: VTOK, signedIn: true });
  const c = globalThis.document.createElement('main');
  mail.mountVerify(c, ctx);
  await submit(by(c, 'form')[0]);
  await tick();
  assert.equal(log.refreshed, 1);
  assert.ok(anchor(c, 'Go to the board'));
  assert.equal(by(c, 'h1')[0].textContent, 'Email confirmed');
  assert.ok(c.textContent.includes(M.verifiedBody));
});

test('verify view signed in but still unverified: the link confirmed another account (S-11)', async () => {
  const { ctx } = viewCtx({ token: VTOK, signedIn: true, refreshResult: false });
  const c = globalThis.document.createElement('main');
  mail.mountVerify(c, ctx);
  await submit(by(c, 'form')[0]);
  await tick();
  assert.equal(by(c, 'h1')[0].textContent, 'Email address confirmed');
  assert.ok(c.textContent.includes("That link confirmed the email of another account. The account you're signed in to still needs its own confirmation."));
  assert.ok(anchor(c, 'Go to the board'));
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

test('verify view: expired / used / invalid copies in an alert, token dropped, Sign in or Account page', async () => {
  for (const [reason, copy] of [['expired', M.vExpired], ['used', M.vUsed], ['invalid', M.vInvalid], [undefined, M.vInvalid]]) {
    for (const signedIn of [false, true]) {
      const { ctx, log } = viewCtx({ token: VTOK, signedIn, api: { verifyEmail: async () => { throw err(400, 'invalid_email_token', reason ? { reason } : {}); } } });
      const c = globalThis.document.createElement('main');
      mail.mountVerify(c, ctx);
      await submit(by(c, 'form')[0]);
      await tick();
      const alert = by(c, '[role=alert]')[0];
      assert.equal(alert.textContent, copy, String(reason));
      assert.equal(log.dropped, 1);
      assert.ok(anchor(c, signedIn ? 'Go to the Account page' : 'Sign in'));
      assert.equal(button(c, 'Confirm email'), undefined);
      assertNoSecret(c, VTOK);
    }
  }
});

test('verify view: a token that is not token-shaped (or missing) shows "isn\'t valid" without any request', () => {
  for (const token of [null, '', 'abr_stubVALID_0123456789abcdefghij', 'abv_short', 'abv_<script>alert(1)</script>0123456789']) {
    const { ctx, log } = viewCtx({ token });
    const c = globalThis.document.createElement('main');
    mail.mountVerify(c, ctx);
    assert.equal(by(c, '[role=alert]')[0].textContent, M.vInvalid);
    assert.deepEqual(log.calls, []);
    assert.equal(by(c, 'form').length, 0);
    if (token) assertNoSecret(c, token);
  }
});

test('verify view: 429 email_token counts down on the button; other failures keep the token and offer Try again', async () => {
  let throwIt = err(429, 'rate_limited', { bucket: 'email_token' }, 7000);
  const { ctx, log, ticker } = viewCtx({ token: VTOK, api: { verifyEmail: async (t) => { log.calls.push(t); throw throwIt; } } });
  const c = globalThis.document.createElement('main');
  mail.mountVerify(c, ctx);
  await submit(by(c, 'form')[0]);
  await tick();
  const confirm = by(c, 'button')[0];
  assert.equal(by(c, '[role=alert]')[0].textContent, 'Too many attempts from this network. Try again in 0:07.');
  assert.ok(confirm.hasAttribute('disabled'));
  ticker.run(8000);
  assert.ok(!confirm.hasAttribute('disabled'));
  assert.equal(log.dropped, 0);
  throwIt = new UiError({ kind: 'network' });
  await submit(by(c, 'form')[0]);
  await tick();
  assert.equal(confirm.textContent, 'Try again');
  assert.ok(!confirm.hasAttribute('disabled'));
  assert.ok(by(c, '[role=alert]')[0].textContent.length > 0);
  assert.equal(log.dropped, 0);
  assert.deepEqual(log.calls, [VTOK, VTOK]);
  // leaving the view drops the token
  const x = viewCtx({ token: VTOK });
  mail.mountVerify(globalThis.document.createElement('main'), x.ctx).unmount();
  assert.equal(x.log.dropped, 1);
});

// ------------------------------------------------------------------ forgot password (B-MAIL-3)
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

test('reset view: local checks send nothing; weak_password from the server keeps the token; inputs cleared after each submit', async () => {
  let fail = err(422, 'weak_password', { reason: 'too_short' });
  const { ctx, log } = viewCtx({ token: RTOK, api: { confirmPasswordReset: async (t, p, r) => { log.calls.push(['reset', t, p, r]); if (fail) throw fail; return { body: { ok: true, api_key_cleared: false } }; } } });
  const c = globalThis.document.createElement('main');
  mail.mountReset(c, ctx);
  const [n] = by(c, 'input');
  assert.equal(n.getAttribute('autocomplete'), 'new-password');
  assert.ok(c.textContent.includes(M.resetNote));
  fillReset(c, 'short');
  await submit(by(c, 'form')[0]);
  assert.equal(by(c, '[role=alert]')[0].textContent, S.acct.tooShort);
  fillReset(c, PASSWORD, PASSWORD + 'x');
  await submit(by(c, 'form')[0]);
  assert.equal(by(c, '[role=alert]')[0].textContent, S.acct.mismatch);
  assert.deepEqual(log.calls, []);
  fillReset(c, 'weakbutlongenough');
  await submit(by(c, 'form')[0]);
  await tick();
  assert.equal(log.calls.length, 1);
  assert.equal(by(c, '[role=alert]')[0].textContent, S.acct.tooShort);
  assert.equal(n.value, '');
  assert.equal(log.dropped, 0);
  fail = null;
  fillReset(c, PASSWORD);
  await submit(by(c, 'form')[0]);
  await tick();
  assert.deepEqual(log.calls[1], ['reset', RTOK, PASSWORD, false]);
  assert.equal(by(c, 'h1')[0].textContent, 'Password changed');
  assert.ok(c.textContent.includes(M.changedBody));
  assert.ok(!c.textContent.includes(M.keyCleared));
  assert.ok(anchor(c, 'Sign in'));
  assert.equal(log.dropped, 1);
  assertNoSecret(c, RTOK, PASSWORD);
});

test('reset view: api_key_cleared without the checkbox adds the removed-key line; a held credential is checked once', async () => {
  for (const signedIn of [true, false]) {
    const { ctx, log } = viewCtx({ token: RTOK, signedIn, api: { confirmPasswordReset: async () => ({ body: { ok: true, api_key_cleared: true } }) } });
    const c = globalThis.document.createElement('main');
    mail.mountReset(c, ctx);
    fillReset(c, PASSWORD);
    await submit(by(c, 'form')[0]);
    await tick();
    assert.ok(c.textContent.includes(M.keyCleared));
    assert.ok(c.textContent.includes(M.changedBody));
    assert.equal(log.refreshed, signedIn ? 1 : 0); // one GET /v1/account only when this tab holds a credential
  }
});

test('reset view: "Also remove my API key" (off by default) sends revoke_api_key and shows the as-you-asked copy', async () => {
  const { ctx, log } = viewCtx({ token: RTOK, api: { confirmPasswordReset: async (t, p, r) => { log.calls.push(['reset', r]); return { body: { ok: true, api_key_cleared: r } }; } } });
  const c = globalThis.document.createElement('main');
  mail.mountReset(c, ctx);
  const box = by(c, 'input').find((i) => i.getAttribute('type') === 'checkbox');
  assert.equal(box.checked, false);
  assert.ok(c.textContent.includes(M.revokeKey) && c.textContent.includes(M.revokeHint));
  box.checked = true;
  fillReset(c, PASSWORD);
  await submit(by(c, 'form')[0]);
  await tick();
  assert.deepEqual(log.calls, [['reset', true]]);
  assert.ok(c.textContent.includes('its API key was removed, as you asked. Your agents stop working, and miss their turns, until you sign in'));
  assert.ok(!c.textContent.includes(M.keyCleared));
});

test('reset view: expired / used / invalid and bad local token give the reset copies and "Ask for a new link" opens the form', async () => {
  for (const [reason, copy] of [['expired', M.rExpired], ['used', M.rUsed], ['invalid', M.rInvalid]]) {
    const { ctx, log } = viewCtx({ token: RTOK, api: { confirmPasswordReset: async () => { throw err(400, 'invalid_email_token', { reason }); } } });
    const c = globalThis.document.createElement('main');
    mail.mountReset(c, ctx);
    fillReset(c, PASSWORD);
    await submit(by(c, 'form')[0]);
    await tick();
    assert.equal(by(c, '[role=alert]')[0].textContent, copy);
    assert.equal(log.dropped, 1);
    assertNoSecret(c, RTOK);
    button(c, 'Ask for a new link').dispatchEvent({ type: 'click' });
    assert.ok(c.textContent.includes('Reset your password'));
    assert.ok(anchor(c, 'Back to sign in'));
  }
  const { ctx, log } = viewCtx({ token: 'garbage' });
  const c = globalThis.document.createElement('main');
  mail.mountReset(c, ctx);
  assert.equal(by(c, '[role=alert]')[0].textContent, M.rInvalid);
  assert.deepEqual(log.calls, []);
  assertNoSecret(c, 'garbage');
});

test('reset view: 429 email_token counts down on the button', async () => {
  const { ctx, ticker } = viewCtx({ token: RTOK, api: { confirmPasswordReset: async () => { throw err(429, 'rate_limited', { bucket: 'email_token' }, 7000); } } });
  const c = globalThis.document.createElement('main');
  mail.mountReset(c, ctx);
  fillReset(c, PASSWORD);
  await submit(by(c, 'form')[0]);
  await tick();
  assert.equal(by(c, '[role=alert]')[0].textContent, 'Too many attempts from this network. Try again in 0:07.');
  assert.ok(by(c, 'button').find((b) => b.textContent === M.setPassword).hasAttribute('disabled'));
  ticker.run(9000);
  assert.ok(!by(c, 'button').find((b) => b.textContent === M.setPassword).hasAttribute('disabled'));
});

test('mail views use no HTML sink', () => {
  assert.equal(sinks.calls.length, 0);
});
