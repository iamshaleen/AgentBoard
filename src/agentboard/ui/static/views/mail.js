// @ts-check
import { buildHash } from '../lib/route.js';
// Email verification and password reset (UI_SPEC 10.10): banner, Resend, #/verify-email, #/reset-password.
// A mail-link token lives only in a closure here (the app already stripped it from the address); nothing is
// sent until the person presses a button.
import { h, replace } from '../dom.js';
import { S, fmt } from '../lib/strings.js';
import { formatCountdown, formatLocal } from '../lib/format.js';
import { copyFor } from '../lib/errors.js';
import { banner } from '../components/banner.js';
import { FEATURES } from '../lib/features.js';
import { forgotSubmit, lockout, loginMessage, newPasswordProblem, passwordField, renderForgotForm, validEmail } from './signin.js';

const M = S.mail;

/** `[Resend email]` + its polite status (10.10.1): 202 sent (60 s hold), 409 already confirmed, 429 countdown. @param {{api:any, now:()=>number, ticker:any, email:string|null, onAlready:()=>any}} o */
export function resendControl({ api, now, ticker, email, onAlready }) {
  const btn = h('button', { type: 'button', class: 'btn', 'data-fk': 'resend' }, M.resend);
  const status = h('p', { class: 'small', role: 'status' });
  /** @type {null|(()=>void)} */
  let off = null;
  const hold = (/** @type {number} */ ms, /** @type {string} */ template = '') => {
    const until = now() + ms;
    btn.setAttribute('disabled', '');
    if (off) off();
    off = ticker.register((/** @type {number} */ t) => {
      const left = until - t;
      if (template) status.textContent = left > 0 ? fmt(template, { countdown: formatCountdown(left) }) : '';
      if (left > 0) return;
      btn.removeAttribute('disabled');
      if (off) off();
      off = null;
    });
  };
  btn.addEventListener('click', async () => {
    btn.setAttribute('disabled', '');
    status.textContent = '';
    try {
      await api.resendVerification();
      status.textContent = fmt(M.sent, { email: email ?? '' });
      hold(60000);
    } catch (e) {
      const x = /** @type {any} */ (e);
      if (x.name === 'AbortError' || x.kind === 'auth') return;
      if (x.code === 'mail_unavailable') {
        status.textContent = M.noMailResend;
        btn.setAttribute('hidden', '');
        return;
      }
      if (x.code === 'email_already_verified') {
        status.textContent = M.already;
        onAlready();
      } else if (x.kind === 'rate_limited') {
        const ms = x.retryAfterMs ?? 30000;
        status.textContent = fmt(M.resendRate, { countdown: formatCountdown(ms) });
        hold(ms, M.resendRate);
      } else {
        status.textContent = copyFor(x, { countdown: '' }).body;
        btn.removeAttribute('disabled');
      }
    }
  });
  return h('div', { class: 'resend' }, btn, status);
}

/** Is this login / sign-up / account / me body an unconfirmed account that must confirm (10.10.1)? Never while email features are off. @param {any} b */
export function isUnverified(b) {
  return FEATURES.email && Boolean(b) && b.email_verified_at === null && b.email_verification_required === true;
}

/** The unverified banner (warn, `role=status`, not an alert). @param {{isSession:boolean, email:string|null, resend:any}} o */
export function mailBanner({ isSession, email, resend }) {
  const text = fmt(M.banner, { email: email ?? '' });
  return banner({ tone: 'warn', iconName: 'clock', role: 'status', body: isSession ? text : text + ' ' + M.bannerKey, actions: isSession ? [resendControl({ ...resend, email })] : [] });
}

/** Account page line under the email (10.10.5). @param {any} a @param {any} resend null for a key sign-in */
export function emailStateLine(a, resend) {
  if (!FEATURES.email || !a.hasEmailFields) return null;
  if (a.emailVerifiedAt !== null) return h('p', { class: 'muted' }, fmt(M.confirmedOn, { date: formatLocal(a.emailVerifiedAt, { dateOnly: true }) }));
  if (!a.emailRequired) return h('p', { class: 'muted' }, M.notRequired);
  return h('div', {}, h('p', { class: 'warn-text strong' }, M.notConfirmed), resend ? resendControl({ ...resend, email: a.email }) : h('p', { class: 'muted' }, M.bannerKey));
}

const link = (/** @type {string} */ label, /** @type {string} */ href) => h('a', { class: 'btn', href }, label);
const title = (/** @type {string} */ t) => h('h1', { tabindex: -1 }, t);

/** Confirm-email (`verify`) and choose-a-new-password (`reset`) views (10.10.2-10.10.4, 10.12.2-10.12.3): the link is inspected first. @param {HTMLElement} container @param {any} ctx @param {boolean} verify */
function mountToken(container, ctx, verify) {
  const head = verify ? M.verifyTitle : M.resetTitle;
  ctx.setTitle(head);
  /** @type {string|null} */
  let token = ctx.mailToken();
  let email = '';
  let note = '';
  let forceOut = false;
  const signedIn = () => ctx.store.get().session.status === 'signed_in';
  const bad = verify ? [M.vExpired, M.vUsed, M.vInvalid] : [M.rExpired, M.rUsed, M.rInvalid];
  const sec = h('section', { class: 'view mail' });
  const err = h('p', { class: 'form-error', role: 'alert', tabindex: -1 });
  const idle = verify ? M.confirm : M.setPassword;
  const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, idle);
  const np = passwordField('rp-new', 'new-password');
  const cp = passwordField('rp-confirm', 'new-password');
  const revoke = h('input', { id: 'rp-revoke', type: 'checkbox' });
  const em = h('input', { id: 'vf-email', class: 'input', type: 'email', autocomplete: 'username', autocapitalize: 'off', spellcheck: 'false', inputmode: 'email', maxlength: 254 });
  const pw = passwordField('vf-pw', 'current-password');
  const outBtn = h('button', { type: 'button', class: 'btn', hidden: true }, M.signOutContinue);
  outBtn.addEventListener('click', () => ctx.signOut());
  const drop = () => {
    token = null;
    ctx.dropMailToken();
  };
  const fail = (/** @type {string} */ m) => {
    err.textContent = m;
    err.focus();
  };
  /** The forgot form, with its own lead for the take-over path. @param {string} [lead] */
  function askNew(lead) {
    const ui = renderForgotForm({ back: link(M.backToLogin, '#/'), now: ctx.now, ticker: ctx.ticker, lead, email, onSubmit: forgotSubmit(ctx) });
    replace(sec, ui.form);
    ui.email.focus();
  }
  /** A terminal token error: the token is gone; offer the way forward. @param {string} text */
  function end(text) {
    drop();
    let next = signedIn() ? link(M.toAccount, '#/account') : link(S.acct.login, '#/');
    if (!verify) {
      next = h('button', { type: 'button', class: 'btn btn--primary' }, M.askNew);
      next.addEventListener('click', () => askNew());
    }
    replace(sec, title(head), err, h('div', { class: 'row-actions' }, next));
    fail(text);
  }
  function show() {
    const out = verify && (forceOut || !signedIn());
    submit.textContent = verify ? (out ? M.signInConfirm : M.confirm) : M.setPassword;
    const takeOver = h('button', { type: 'button', class: 'btn btn--quiet' }, M.takeOver);
    takeOver.addEventListener('click', () => askNew(fmt(M.takeOverLead, { email })));
    em.value = email;
    replace(sec, title(head), h('form', { novalidate: true, class: 'signin-form', 'data-out': out ? '1' : '0' },
      verify ? [h('p', {}, fmt(M.linkFor, { email })), h('p', {}, out ? M.signOutHint : M.signInHint),
        out ? [h('label', { for: 'vf-email' }, S.acct.email), em, h('label', { for: 'vf-pw' }, S.acct.password), pw.row] : null]
        : [h('p', {}, M.resetFor, ' ', h('strong', {}, email), '.'), h('p', { class: 'warn-text', role: 'note' }, M.resetWarn),
          h('label', { for: 'rp-new' }, S.acct.newPassword), np.row, h('p', { class: 'hint' }, S.acct.newPasswordHint),
          h('label', { for: 'rp-confirm' }, S.acct.confirmPassword), cp.row,
          h('label', { class: 'check', for: 'rp-revoke' }, revoke, ' ', M.revokeKey), h('p', { class: 'hint' }, M.revokeHint), h('p', { class: 'muted' }, M.resetNote)],
      h('div', { class: 'row-actions' }, submit, verify ? [outBtn, link(S.acct.cancel, '#/')] : null), err,
      verify ? h('p', { class: 'muted' }, M.takeOverQ, ' ', takeOver) : null, note ? h('p', { class: 'muted', role: 'status' }, note) : null));
    sec.querySelector('form')?.addEventListener('submit', onSubmit);
  }
  async function inspect() {
    replace(sec, title(head), h('p', { class: 'muted', role: 'status' }, S.app.loading));
    try {
      // once per view: the result is kept with the token and reused on every re-render
      const body = ctx.mailInfo() ?? (await ctx.api.inspectEmailToken(token, ctx.signal)).body;
      if (body.purpose !== (verify ? 'verify' : 'reset')) return end(bad[2]);
      ctx.setMailInfo(body);
      email = String(body.email ?? '').slice(0, 254);
      if (verify && body.already_confirmed === true) {
        drop();
        const heading = title(M.alreadyTitle);
        replace(sec, heading, h('p', {}, fmt(M.alreadyBody, { email })), h('div', { class: 'row-actions' }, signedIn() ? link(M.toBoard, buildHash('board')) : link(S.acct.login, '#/')));
        return;
      }
      show();
    } catch (e) {
      const x = /** @type {any} */ (e);
      if (x.name === 'AbortError') return;
      if (x.code === 'invalid_email_token') {
        const i = ['expired', 'used'].indexOf(x.details && x.details.reason);
        return end(bad[i < 0 ? 2 : i]);
      }
      const retry = h('button', { type: 'button', class: 'btn' }, S.app.tryAgain);
      retry.addEventListener('click', inspect);
      replace(sec, title(head), err, h('div', { class: 'row-actions' }, retry));
      fail(x.kind === 'rate_limited' ? fmt(M.tokenRate, { countdown: formatCountdown(x.retryAfterMs ?? 30000) }) : copyFor(x, { countdown: '' }).body);
    }
  }
  /** @param {Event} ev */
  async function onSubmit(ev) {
    ev.preventDefault();
    if (token === null) return;
    const out = verify && (forceOut || !signedIn());
    const pass = String(np.input.value);
    err.textContent = '';
    note = '';
    outBtn.setAttribute('hidden', '');
    const mail = String(em.value).trim();
    const problem = verify ? (out ? (validEmail(mail) ? (String(pw.input.value) === '' ? S.acct.noPassword : null) : S.acct.badEmail) : null)
      : newPasswordProblem(pass) ?? (pass !== String(cp.input.value) ? S.acct.mismatch : null);
    if (problem) return fail(problem);
    submit.textContent = S.acct.working;
    submit.setAttribute('disabled', '');
    /** @type {any} */
    let res = null;
    /** @type {any} */
    let e = null;
    /** @type {any} */
    let login = null;
    const asked = revoke.checked === true;
    try {
      if (out) login = (await ctx.api.login(mail, String(pw.input.value), ctx.signal)).body;
      res = verify ? await ctx.api.verifyEmail(token, ctx.signal, login ? login.session.token : null) : await ctx.api.confirmPasswordReset(token, pass, asked, ctx.signal);
    } catch (x) {
      e = x;
    } finally {
      for (const f of [np, cp, pw]) f.input.value = '';
    }
    if (ctx.signal.aborted) return;
    if (e === null) {
      drop();
      // the adopted login response still says "unverified": the banner state is refreshed after it, on both paths
      if (login) {
        const adopted = await ctx.adoptSession(login.session.token, mail, login);
        if (adopted?.cancelled || ctx.signal.aborted) return;
      }
      // one GET /v1/account with whatever this tab holds: a 401 (the reset account's own session) ends it, a 200 keeps it
      if (verify ? signedIn() : !login && signedIn()) await ctx.refreshVerification();
      if (ctx.signal.aborted) return;
      const cleared = !verify && res.body.api_key_cleared === true;
      const heading = title(verify ? M.verifiedTitle : M.changedTitle);
      replace(sec, heading, h('p', {}, verify ? M.verifiedBody : cleared && asked ? M.keyRevoked : M.changedBody),
        cleared && !asked ? h('p', { class: 'warn-text strong' }, M.keyCleared) : null,
        h('div', { class: 'row-actions' }, verify && signedIn() ? link(M.toBoard, buildHash('board')) : link(S.acct.login, '#/')));
      heading.focus();
      return;
    }
    if (e.name === 'AbortError') return;
    submit.textContent = verify ? (out ? M.signInConfirm : M.confirm) : M.setPassword;
    const idleLabel = submit.textContent ?? '';
    if (e.code === 'invalid_email_token') {
      const i = ['expired', 'used'].indexOf(e.details && e.details.reason);
      return end(bad[i < 0 ? 2 : i]);
    }
    if (verify && e.kind === 'auth' && !out) {
      // a stale held credential (S-7): the app already cleared it without navigating; stay, keep token and inspect result
      forceOut = true;
      note = M.staleSignin;
      return show();
    }
    if (e.code === 'email_verify_sign_in_required') {
      if (e.details && e.details.reason === 'no_credential') {
        forceOut = true;
        return show();
      }
      submit.removeAttribute('disabled');
      if (signedIn() && !login) outBtn.removeAttribute('hidden');
      return fail(fmt(M.otherAccount, { email }));
    }
    if (e.kind === 'rate_limited') {
      const m = login === null && out ? S.acct.loginRate : M.tokenRate;
      return lockout({ disableUntil: ctx.now() + (e.retryAfterMs ?? 30000), now: ctx.now, ticker: ctx.ticker }, submit, err, m, idleLabel);
    }
    submit.removeAttribute('disabled');
    if (e.code === 'weak_password') {
      const r = e.details && e.details.reason;
      return fail(r === 'too_long' ? S.acct.tooLong : r === 'equals_email' ? S.acct.equalsEmail : S.acct.tooShort);
    }
    if (out && login === null) return fail(loginMessage(e).message);
    fail(copyFor(e, { countdown: '' }).body);
  }
  if (token === null || !(verify ? /^abv_[A-Za-z0-9_-]{20,}$/ : /^abr_[A-Za-z0-9_-]{20,}$/).test(token)) end(bad[2]);
  else inspect();
  replace(container, sec);
  return {
    unmount: drop,
    get focusTarget() {
      return err.textContent ? err : sec.querySelector('input') ?? sec.querySelector('h1');
    },
  };
}

/** @param {HTMLElement} container @param {any} ctx */
export const mountVerify = (container, ctx) => mountToken(container, ctx, true);
/** @param {HTMLElement} container @param {any} ctx */
export const mountReset = (container, ctx) => mountToken(container, ctx, false);
