// @ts-check
// Email verification and password reset (UI_SPEC 10.10): banner, Resend, #/verify-email, #/reset-password.
// A mail-link token lives only in a closure here (the app already stripped it from the address); nothing is
// sent until the person presses a button.
import { h, replace } from '../dom.js';
import { S, fmt } from '../lib/strings.js';
import { formatCountdown, formatLocal } from '../lib/format.js';
import { copyFor } from '../lib/errors.js';
import { banner } from '../components/banner.js';
import { forgotSubmit, lockout, newPasswordProblem, passwordField, renderForgotForm } from './signin.js';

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

/** The unverified banner (warn, `role=status`, not an alert). @param {{isSession:boolean, email:string|null, resend:any}} o */
export function mailBanner({ isSession, email, resend }) {
  const text = fmt(M.banner, { email: email ?? '' });
  return banner({ tone: 'warn', iconName: 'clock', role: 'status', body: isSession ? text : text + ' ' + M.bannerKey, actions: isSession ? [resendControl({ ...resend, email })] : [] });
}

/** Account page line under the email (10.10.5). @param {any} a @param {any} resend null for a key sign-in */
export function emailStateLine(a, resend) {
  if (!a.hasEmailFields) return null;
  if (a.emailVerifiedAt !== null) return h('p', { class: 'muted' }, fmt(M.confirmedOn, { date: formatLocal(a.emailVerifiedAt, { dateOnly: true }) }));
  if (!a.emailRequired) return h('p', { class: 'muted' }, M.notRequired);
  return h('div', {}, h('p', { class: 'warn-text strong' }, M.notConfirmed), resend ? resendControl({ ...resend, email: a.email }) : h('p', { class: 'muted' }, M.bannerKey));
}

const link = (/** @type {string} */ label, /** @type {string} */ href) => h('a', { class: 'btn', href }, label);
const title = (/** @type {string} */ t) => h('h1', { tabindex: -1 }, t);

/** Confirm-email (`verify`) and choose-a-new-password (`reset`) views. @param {HTMLElement} container @param {any} ctx @param {boolean} verify */
function mountToken(container, ctx, verify) {
  const head = verify ? M.verifyTitle : M.resetTitle;
  ctx.setTitle(head);
  /** @type {string|null} */
  let token = ctx.mailToken();
  const signedIn = () => ctx.store.get().session.status === 'signed_in';
  const bad = verify ? [M.vExpired, M.vUsed, M.vInvalid] : [M.rExpired, M.rUsed, M.rInvalid];
  const sec = h('section', { class: 'view mail' });
  const err = h('p', { class: 'form-error', role: 'alert', tabindex: -1 });
  const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, verify ? M.confirm : M.setPassword);
  const idle = submit.textContent ?? '';
  const np = passwordField('rp-new', 'new-password');
  const cp = passwordField('rp-confirm', 'new-password');
  const revoke = h('input', { id: 'rp-revoke', type: 'checkbox' });
  const drop = () => {
    token = null;
    ctx.dropMailToken();
  };
  const fail = (/** @type {string} */ m) => {
    err.textContent = m;
    err.focus();
  };
  /** A terminal token error: the token is gone; offer the way forward. @param {string} text */
  function end(text) {
    drop();
    let next = signedIn() ? link(M.toAccount, '#/account') : link(S.acct.login, '#/');
    if (!verify) {
      next = h('button', { type: 'button', class: 'btn btn--primary' }, M.askNew);
      next.addEventListener('click', () => {
        const ui = renderForgotForm({ back: link(M.backToLogin, '#/'), now: ctx.now, ticker: ctx.ticker, onSubmit: forgotSubmit(ctx) });
        replace(sec, ui.form);
        ui.email.focus();
      });
    }
    replace(sec, title(head), err, h('div', { class: 'row-actions' }, next));
    fail(text);
  }
  const form = h('form', { novalidate: true, class: 'signin-form' },
    verify ? h('p', {}, M.verifyLead) : [h('label', { for: 'rp-new' }, S.acct.newPassword), np.row, h('p', { class: 'hint' }, S.acct.newPasswordHint),
      h('label', { for: 'rp-confirm' }, S.acct.confirmPassword), cp.row,
      h('label', { class: 'check', for: 'rp-revoke' }, revoke, ' ', M.revokeKey), h('p', { class: 'hint' }, M.revokeHint), h('p', { class: 'muted' }, M.resetNote)],
    h('div', { class: 'row-actions' }, submit, verify ? link(S.acct.cancel, '#/') : null), err);
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (token === null) return;
    const pw = String(np.input.value);
    err.textContent = '';
    const problem = verify ? null : newPasswordProblem(pw) ?? (pw !== String(cp.input.value) ? S.acct.mismatch : null);
    if (problem) return fail(problem);
    submit.textContent = S.acct.working;
    submit.setAttribute('disabled', '');
    /** @type {any} */
    let res = null;
    /** @type {any} */
    let e = null;
    try {
      res = verify ? await ctx.api.verifyEmail(token, ctx.signal) : await ctx.api.confirmPasswordReset(token, pw, revoke.checked === true, ctx.signal);
    } catch (x) {
      e = x;
    } finally {
      np.input.value = '';
      cp.input.value = '';
    }
    if (e === null) {
      const asked = revoke.checked === true;
      drop();
      // one GET /v1/account with whatever this tab holds: a 401 (the reset account's own session) ends it, a 200 keeps it
      const mine = signedIn() ? await ctx.refreshVerification() : null;
      const other = verify && mine === false;
      const cleared = !verify && res.body.api_key_cleared === true;
      const heading = title(verify ? (other ? M.otherTitle : M.verifiedTitle) : M.changedTitle);
      replace(sec, heading, h('p', {}, verify ? (other ? M.otherBody : signedIn() ? M.verifiedBody : M.verifiedOut) : cleared && asked ? M.keyRevoked : M.changedBody),
        cleared && !asked ? h('p', { class: 'warn-text strong' }, M.keyCleared) : null,
        h('div', { class: 'row-actions' }, verify && signedIn() ? link(M.toBoard, '#/') : link(S.acct.login, '#/')));
      heading.focus();
      return;
    }
    if (e.name === 'AbortError') return;
    submit.textContent = idle;
    if (e.code === 'invalid_email_token') {
      const i = ['expired', 'used'].indexOf(e.details && e.details.reason);
      return end(bad[i < 0 ? 2 : i]);
    }
    if (e.kind === 'rate_limited') return lockout({ disableUntil: ctx.now() + (e.retryAfterMs ?? 30000), now: ctx.now, ticker: ctx.ticker }, submit, err, M.tokenRate, idle);
    submit.removeAttribute('disabled');
    if (e.code === 'weak_password') {
      const r = e.details && e.details.reason;
      return fail(r === 'too_long' ? S.acct.tooLong : r === 'equals_email' ? S.acct.equalsEmail : S.acct.tooShort);
    }
    if (verify) submit.textContent = S.app.tryAgain;
    fail(copyFor(e, { countdown: '' }).body);
  });
  if (token === null || !(verify ? /^abv_[A-Za-z0-9_-]{20,}$/ : /^abr_[A-Za-z0-9_-]{20,}$/).test(token)) end(bad[2]);
  else replace(sec, title(head), form);
  replace(container, sec);
  return {
    unmount: drop,
    get focusTarget() {
      return err.textContent ? err : verify ? submit : np.input;
    },
  };
}

/** @param {HTMLElement} container @param {any} ctx */
export const mountVerify = (container, ctx) => mountToken(container, ctx, true);
/** @param {HTMLElement} container @param {any} ctx */
export const mountReset = (container, ctx) => mountToken(container, ctx, false);
