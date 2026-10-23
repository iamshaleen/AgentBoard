// @ts-check
// Sign-in gate (UI_SPEC 2.3 and 10.2): an Email tab (login, sign-up) and an API key tab.
import { h, replace } from '../dom.js';
import { S, fmt } from '../lib/strings.js';
import { formatCountdown } from '../lib/format.js';
import { isWrongPassword } from '../lib/errors.js';
import { disclosure } from '../components/disclosure.js';
import { FEATURES } from '../lib/features.js';

const KEY_RE = /^[A-Za-z0-9_-]{20,256}$/;

/** Local email check before any request: trimmed, 3-254 characters, exactly one "@". @param {string} v */
export function validEmail(v) {
  return v.length >= 3 && v.length <= 254 && v.split('@').length === 2;
}

/**
 * Local password check for a NEW password (sign-up, password change): 12-128 characters. Returns the
 * message to show, or null. @param {string} v
 */
export function newPasswordProblem(v) {
  const n = Array.from(v).length;
  return n < 12 ? S.acct.tooShort : n > 128 ? S.acct.tooLong : null;
}

/** Disable `button` and count `res.disableUntil` down into `err`, with `template` ({countdown}). */
export function lockout(res, button, err, template, idleLabel) {
  const tick = (/** @type {number} */ t) => {
    const left = res.disableUntil - t;
    if (left > 0) {
      err.textContent = fmt(template, { countdown: formatCountdown(left) });
      return false;
    }
    err.textContent = '';
    button.textContent = idleLabel;
    button.removeAttribute('disabled');
    return true;
  };
  tick(res.now());
  const off = res.ticker.register((/** @type {number} */ t) => { if (tick(t)) off(); });
  err.focus();
}

/** Build the API key form. Pure builder; `onSubmit(key, remember)` returns a result. */
export function renderSignin({ onSubmit, message, messageRole }) {
  const input = h('input', { id: 'key', class: 'input', type: 'password', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', inputmode: 'text', maxlength: 256, 'aria-describedby': 'key-hint' });
  const show = h('button', { type: 'button', class: 'btn', 'aria-pressed': 'false' }, S.signin.show);
  const remember = h('input', { id: 'remember', type: 'checkbox' });
  const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, S.signin.submit);
  const err = h('p', { class: 'form-error', role: 'alert', tabindex: -1 });
  const status = h('p', { class: 'muted', role: 'status' }, message && messageRole !== 'alert' ? message : '');
  if (message && messageRole === 'alert') err.textContent = message;
  const form = h('form', { novalidate: true, class: 'signin-form' },
    h('label', { for: 'key' }, S.signin.label),
    h('div', { class: 'row' }, input, show),
    h('p', { id: 'key-hint', class: 'hint' }, S.signin.hint),
    h('label', { class: 'check', for: 'remember' }, remember, ' ', S.signin.remember),
    submit, err, status);
  show.addEventListener('click', () => {
    const on = show.getAttribute('aria-pressed') !== 'true';
    show.setAttribute('aria-pressed', String(on));
    show.textContent = on ? S.signin.hide : S.signin.show;
    input.type = on ? 'text' : 'password';
  });
  /** @param {string} m */
  const fail = (m) => {
    err.textContent = m;
    err.focus();
  };
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const key = String(input.value).trim();
    err.textContent = '';
    if (!KEY_RE.test(key)) return fail(S.signin.badFormat);
    submit.textContent = S.signin.checking;
    submit.setAttribute('disabled', '');
    form.setAttribute('aria-busy', 'true');
    let res;
    try {
      res = await onSubmit(key, remember.checked);
    } finally {
      if (!res?.cancelled) form.removeAttribute('aria-busy');
    }
    if (res.cancelled) return;
    if (res.ok) {
      input.value = '';
      return;
    }
    submit.textContent = S.signin.submit;
    if (res.disableUntil) return lockout(res, submit, err, S.signin.tooMany, S.signin.submit);
    submit.removeAttribute('disabled');
    fail(res.message);
  });
  return { form, input, submit, err, status };
}

/** Copy for a failed sign-in / key verification. @param {any} e */
export function signinMessage(e) {
  if (e.kind === 'auth') return S.signin.unauthorized;
  if (e.kind === 'host') return S.signin.host;
  if (e.kind === 'network' || e.kind === 'offline') return S.signin.network;
  if (e.kind === 'timeout') return S.signin.timeout;
  if (e.kind === 'parse') return fmt(S.generic.parse, { request_id: e.requestId ?? '' });
  return fmt(S.signin.server, { status: e.status ?? '', request_id: e.requestId ?? '' });
}

/**
 * Copy for a failed email login. `rate` marks a 429 (the form shows a countdown instead).
 * @param {any} e @returns {{message:string, clearPassword:boolean, rate:boolean}}
 */
export function loginMessage(e) {
  if (isWrongPassword(e)) return { message: S.acct.invalidCredentials, clearPassword: true, rate: false };
  if (e.kind === 'rate_limited') return { message: S.acct.loginRate, clearPassword: false, rate: true };
  return { message: e.kind === 'auth' ? S.acct.invalidCredentials : signinMessage(e), clearPassword: false, rate: false };
}

/**
 * Copy for a failed sign-up (UI_SPEC 10.2 table). @param {any} e
 * @returns {{message:string, rate:boolean}}
 */
export function signupMessage(e) {
  if (e.code === 'email_taken') return { message: FEATURES.email ? S.acct.emailTaken : S.acct.emailTakenPlain, rate: false };
  if (e.code === 'invalid_email') return { message: S.acct.badEmail, rate: false };
  if (e.code === 'weak_password') {
    const reason = e.details && e.details.reason;
    return { message: reason === 'too_long' ? S.acct.tooLong : reason === 'equals_email' ? S.acct.equalsEmail : S.acct.tooShort, rate: false };
  }
  if (e.code === 'signup_disabled') return { message: S.acct.signupDisabled, rate: false };
  if (e.kind === 'rate_limited') return { message: S.acct.signupRate, rate: true };
  return { message: signinMessage(e), rate: false };
}

/** A password input with its Show/Hide toggle. @param {string} id @param {string} autocomplete */
export function passwordField(id, autocomplete) {
  const input = h('input', { id, class: 'input', type: 'password', autocomplete, autocapitalize: 'off', spellcheck: 'false', maxlength: 256 });
  const show = h('button', { type: 'button', class: 'btn', 'aria-pressed': 'false' }, S.signin.show);
  show.addEventListener('click', () => {
    const on = show.getAttribute('aria-pressed') !== 'true';
    show.setAttribute('aria-pressed', String(on));
    show.textContent = on ? S.signin.hide : S.signin.show;
    input.type = on ? 'text' : 'password';
  });
  return { input, show, row: h('div', { class: 'row' }, input, show) };
}

/**
 * Email + password login form. `onSubmit(email, password, remember)` -> `{ok}` or `{ok:false, error, ...}`.
 * @param {{onSubmit:(email:string, password:string, remember:boolean)=>Promise<any>, onSwitch:(email:string)=>void, onForgot?:(email:string)=>void, email?:string, message?:string, messageRole?:string}} o
 */
export function renderLoginForm({ onSubmit, onSwitch, onForgot, email = '', message, messageRole }) {
  const emailIn = h('input', { id: 'email', class: 'input', type: 'email', autocomplete: 'username', autocapitalize: 'off', spellcheck: 'false', inputmode: 'email', maxlength: 254 });
  emailIn.value = email;
  const pw = passwordField('password', 'current-password');
  const remember = h('input', { id: 'remember-acct', type: 'checkbox' });
  const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, S.acct.login);
  const err = h('p', { class: 'form-error', role: 'alert', tabindex: -1 });
  const status = h('p', { class: 'muted', role: 'status' }, message && messageRole !== 'alert' ? message : '');
  if (message && messageRole === 'alert') err.textContent = message;
  const create = h('button', { type: 'button', class: 'btn btn--quiet' }, S.acct.createAccount);
  const forgot = h('button', { type: 'button', class: 'btn btn--quiet', 'data-fk': 'forgot' }, S.mail.forgot);
  forgot.addEventListener('click', () => onForgot && onForgot(emailIn.value.trim()));
  const form = h('form', { novalidate: true, class: 'signin-form' },
    h('label', { for: 'email' }, S.acct.email), emailIn,
    h('label', { for: 'password' }, S.acct.password), pw.row, FEATURES.email ? h('p', {}, forgot) : null,
    h('label', { class: 'check', for: 'remember-acct' }, remember, ' ', S.signin.remember),
    submit, err, status,
    h('p', { class: 'muted' }, S.acct.noAccount, ' ', create));
  create.addEventListener('click', () => onSwitch(emailIn.value.trim()));
  /** @param {string} m */
  const fail = (m) => {
    err.textContent = m;
    err.focus();
  };
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const mail = String(emailIn.value).trim();
    const password = String(pw.input.value);
    err.textContent = '';
    if (!validEmail(mail)) return fail(S.acct.badEmail);
    if (password === '') return fail(S.acct.noPassword);
    submit.textContent = S.acct.loginBusy;
    submit.setAttribute('disabled', '');
    form.setAttribute('aria-busy', 'true');
    let res;
    try {
      res = await onSubmit(mail, password, remember.checked);
    } finally {
      if (!res?.cancelled) form.removeAttribute('aria-busy');
    }
    pw.input.value = '';
    if (res.cancelled) return;
    if (res.ok) {
      emailIn.value = '';
      return;
    }
    submit.textContent = S.acct.login;
    if (res.disableUntil) return lockout(res, submit, err, S.acct.loginRate, S.acct.login);
    submit.removeAttribute('disabled');
    fail(res.message);
  });
  return { form, email: emailIn, password: pw.input, submit, err, status };
}

/**
 * Reset-request form (UI_SPEC 10.10.3). `onSubmit(email)` -> `{ok}` or `{ok:false, message | disableUntil...}`; `back` is
 * the caller's own "Back to sign in" element. The 202 copy is the same for every address.
 * @param {{onSubmit:(email:string)=>Promise<any>, back:any, email?:string, now:()=>number, ticker:any, lead?:string}} o
 */
export function renderForgotForm({ onSubmit, back, email = '', now, ticker, lead = '' }) {
  const M = S.mail;
  const emailIn = h('input', { id: 'fp-email', class: 'input', type: 'email', autocomplete: 'username', autocapitalize: 'off', spellcheck: 'false', inputmode: 'email', maxlength: 254 });
  emailIn.value = email;
  const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, M.sendLink);
  const err = h('p', { class: 'form-error', role: 'alert', tabindex: -1 });
  const status = h('p', { class: 'muted', role: 'status' });
  const form = h('form', { novalidate: true, class: 'signin-form' },
    h('h2', {}, M.forgotTitle), h('p', {}, lead || M.forgotLead),
    h('label', { for: 'fp-email' }, S.acct.email), emailIn,
    h('div', { class: 'row-actions' }, submit, back), err, status);
  /** @param {string} m */
  const fail = (m) => {
    err.textContent = m;
    err.focus();
  };
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const mail = String(emailIn.value).trim();
    err.textContent = '';
    status.textContent = '';
    if (!validEmail(mail)) return fail(S.acct.badEmail);
    submit.textContent = S.acct.working;
    submit.setAttribute('disabled', '');
    form.setAttribute('aria-busy', 'true');
    let res;
    try {
      res = await onSubmit(mail);
    } finally {
      if (!res?.cancelled) form.removeAttribute('aria-busy');
    }
    if (res.cancelled) return;
    submit.textContent = M.sendLink;
    if (res.ok) {
      status.textContent = fmt(M.resetSent, { email: mail });
      const until = now() + 60000;
      const off = ticker.register((/** @type {number} */ t) => {
        if (until - t > 0) return;
        submit.removeAttribute('disabled');
        off();
      });
      return;
    }
    if (res.disableUntil) return lockout(res, submit, err, M.resetRate, M.sendLink);
    if (!res.noMail) submit.removeAttribute('disabled');
    fail(res.message);
  });
  return { form, email: emailIn, submit, err, status };
}

/** The `onSubmit` of the reset-request form over the api. @param {any} ctx */
export function forgotSubmit(ctx) {
  return async (/** @type {string} */ email) => {
    try {
      await ctx.api.requestPasswordReset(email, ctx.signal);
      if (ctx.signal?.aborted) return { ok: false, cancelled: true };
      return { ok: true };
    } catch (e) {
      if (ctx.signal?.aborted) return { ok: false, cancelled: true };
      const err = /** @type {any} */ (e);
      if (err.code === 'invalid_email') return { ok: false, message: S.acct.badEmail };
      if (err.code === 'mail_unavailable') return { ok: false, noMail: true, message: S.mail.noMailReset };
      if (err.kind === 'rate_limited') return { ok: false, disableUntil: ctx.now() + (err.retryAfterMs ?? 30000), now: ctx.now, ticker: ctx.ticker, message: '' };
      return { ok: false, message: signinMessage(err) };
    }
  };
}

/**
 * Sign-up form. `onSubmit(email, password, createKey)` -> `{ok}` or `{ok:false, ...}`.
 * @param {{onSubmit:(email:string, password:string, createKey:boolean)=>Promise<any>, onSwitch:(email:string)=>void, email?:string}} o
 */
export function renderSignupForm({ onSubmit, onSwitch, onForgot, email = '' }) {
  const emailIn = h('input', { id: 'su-email', class: 'input', type: 'email', autocomplete: 'username', autocapitalize: 'off', spellcheck: 'false', inputmode: 'email', maxlength: 254 });
  emailIn.value = email;
  const pw = passwordField('su-password', 'new-password');
  const confirm = passwordField('su-confirm', 'new-password');
  const makeKey = h('input', { id: 'su-key', type: 'checkbox', checked: true });
  makeKey.checked = true;
  const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, S.acct.signup);
  const err = h('p', { class: 'form-error', role: 'alert', tabindex: -1 });
  const back = h('button', { type: 'button', class: 'btn btn--quiet' }, S.acct.backToLogin);
  const forgot = h('button', { type: 'button', class: 'btn btn--quiet', hidden: true, 'data-fk': 'forgot' }, S.mail.forgot);
  forgot.addEventListener('click', () => onForgot && onForgot(emailIn.value.trim()));
  const form = h('form', { novalidate: true, class: 'signin-form' },
    h('label', { for: 'su-email' }, S.acct.email), emailIn,
    h('label', { for: 'su-password' }, S.acct.password), pw.row,
    h('p', { class: 'hint' }, S.acct.newPasswordHint),
    h('label', { for: 'su-confirm' }, S.acct.confirmPassword), confirm.row,
    h('label', { class: 'check', for: 'su-key' }, makeKey, ' ', S.acct.createKeyNow),
    submit, err, forgot,
    h('p', { class: 'muted' }, S.acct.haveAccount, ' ', back));
  back.addEventListener('click', () => onSwitch(emailIn.value.trim()));
  /** @param {string} m */
  const fail = (m) => {
    err.textContent = m;
    err.focus();
  };
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const mail = String(emailIn.value).trim();
    const password = String(pw.input.value);
    err.textContent = '';
    forgot.setAttribute('hidden', '');
    if (!validEmail(mail)) return fail(S.acct.badEmail);
    const problem = newPasswordProblem(password);
    if (problem) return fail(problem);
    if (password !== String(confirm.input.value)) return fail(S.acct.mismatch);
    submit.textContent = S.acct.signupBusy;
    submit.setAttribute('disabled', '');
    form.setAttribute('aria-busy', 'true');
    let res;
    try {
      res = await onSubmit(mail, password, makeKey.checked);
    } finally {
      if (!res?.cancelled) form.removeAttribute('aria-busy');
    }
    pw.input.value = '';
    confirm.input.value = '';
    if (res.cancelled) return;
    if (res.ok) {
      emailIn.value = '';
      return;
    }
    submit.textContent = S.acct.signup;
    if (res.disableUntil) return lockout(res, submit, err, S.acct.signupRate, S.acct.signup);
    submit.removeAttribute('disabled');
    if (res.forgot) forgot.removeAttribute('hidden');
    fail(res.message);
  });
  return { form, email: emailIn, password: pw.input, confirm: confirm.input, submit, err };
}

/** @param {HTMLElement} container @param {any} ctx @param {{message?:string, messageRole?:string, tab?:'email'|'key', email?:string, embedded?:boolean}} [opts] */
export function mount(container, ctx, opts = {}) {
  if (!opts.embedded) ctx.setTitle(S.views.signin);
  /** @type {'email'|'key'} */
  let tab = opts.tab === 'key' ? 'key' : 'email';
  let mode = 'login'; // login | signup | forgot, inside the Email tab
  const keyUi = renderSignin({
    message: tab === 'key' ? opts.message : undefined, messageRole: opts.messageRole,
    onSubmit: async (key, remember) => {
      const r = await ctx.signIn(key, remember);
      if (ctx.signal?.aborted) return { ok: false, cancelled: true };
      if (r.ok || r.cancelled) return r;
      const e = r.error;
      if (e.kind === 'rate_limited') return { ok: false, disableUntil: ctx.now() + (e.retryAfterMs ?? 30000), now: ctx.now, ticker: ctx.ticker, message: '' };
      return { ok: false, message: signinMessage(e) };
    },
  });
  /** @param {(m:{message:string, rate:boolean, clearPassword?:boolean})=>any} map */
  const outcome = (map) => (/** @type {any} */ r) => {
    if (ctx.signal?.aborted) return { ok: false, cancelled: true };
    if (r.ok || r.cancelled) return r;
    const e = r.error;
    const m = map(e);
    if (m.rate) return { ok: false, disableUntil: ctx.now() + (e.retryAfterMs ?? 30000), now: ctx.now, ticker: ctx.ticker, message: '' };
    return { ok: false, message: m.message, forgot: FEATURES.email && e.code === 'email_taken' };
  };
  const emailBox = h('div', { class: 'tab-body' });
  let carriedEmail = opts.email ?? '';
  /** @type {HTMLElement|null} */
  let emailFirst = null;
  function showEmailMode(focus = false) {
    if (mode === 'signup') {
      const ui = renderSignupForm({
        email: carriedEmail,
        onSwitch: (mail) => { carriedEmail = mail; mode = 'login'; showEmailMode(true); },
        onForgot: (mail) => { carriedEmail = mail; mode = 'forgot'; showEmailMode(true); },
        onSubmit: async (email, password, createKey) => outcome(signupMessage)(await ctx.signUp(email, password, createKey)),
      });
      replace(emailBox, h('h2', { class: 'visually-hidden' }, S.acct.createAccount), ui.form);
      emailFirst = ui.email;
      if (focus) ui.email.focus();
      return;
    }
    if (mode === 'forgot') {
      const back = h('button', { type: 'button', class: 'btn btn--quiet' }, S.mail.backToLogin);
      const ui = renderForgotForm({ email: carriedEmail, back, now: ctx.now, ticker: ctx.ticker, onSubmit: forgotSubmit(ctx) });
      back.addEventListener('click', () => { carriedEmail = ui.email.value.trim(); mode = 'login'; showEmailMode(true); });
      replace(emailBox, ui.form);
      emailFirst = ui.email;
      if (focus) ui.email.focus();
      return;
    }
    const ui = renderLoginForm({
      email: carriedEmail,
      onForgot: (mail) => { carriedEmail = mail; mode = 'forgot'; showEmailMode(true); },
      message: tab === 'email' ? opts.message : undefined, messageRole: opts.messageRole,
      onSwitch: (mail) => { carriedEmail = mail; mode = 'signup'; showEmailMode(true); },
      onSubmit: async (email, password, remember) => outcome(loginMessage)(await ctx.loginWithPassword(email, password, remember)),
    });
    replace(emailBox, ui.form, disclosure({ label: S.acct.handling, content: h('p', {}, S.acct.handlingBody) }).root);
    emailFirst = ui.email;
    if (focus) ui.email.focus();
  }
  const keyBox = h('div', { class: 'tab-body' }, keyUi.form, disclosure({ label: S.signin.handling, content: h('p', {}, S.signin.handlingBody) }).root);

  const tabs = [['email', S.acct.tabEmail, emailBox], ['key', S.acct.tabKey, keyBox]];
  const buttons = tabs.map(([id, label]) => h('button', { type: 'button', role: 'tab', id: `tab-${id}`, class: 'tab', 'aria-controls': `panel-${id}` }, label));
  const panels = tabs.map(([id, , body]) => h('div', { role: 'tabpanel', id: `panel-${id}`, 'aria-labelledby': `tab-${id}` }, body));
  function selectTab(/** @type {'email'|'key'} */ id, focus = false) {
    tab = id;
    tabs.forEach(([tid], i) => {
      const on = tid === id;
      buttons[i].setAttribute('aria-selected', String(on));
      buttons[i].setAttribute('tabindex', on ? '0' : '-1');
      if (on) panels[i].removeAttribute('hidden');
      else panels[i].setAttribute('hidden', '');
    });
    if (focus) buttons[tabs.findIndex(([tid]) => tid === id)].focus();
  }
  buttons.forEach((b, i) => {
    b.addEventListener('click', () => {
      selectTab(/** @type {'email'|'key'} */ (tabs[i][0]));
      if (tabs[i][0] === 'email') showEmailMode(true);
      else keyUi.input.focus();
    });
    b.addEventListener('keydown', (ev) => {
      if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') return;
      ev.preventDefault();
      const j = (i + (ev.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length;
      selectTab(/** @type {'email'|'key'} */ (tabs[j][0]), true);
    });
  });
  showEmailMode();
  selectTab(tab);
  replace(container, h('section', { class: 'view signin' },
    h(opts.embedded ? 'h2' : 'h1', { tabindex: -1 }, S.signin.title), h('p', {}, S.signin.lead),
    h('div', { role: 'tablist', 'aria-label': S.acct.tabsLabel, class: 'tabs' }, buttons), panels,
    h('p', { class: 'muted' }, S.signin.noKey, ' ', h('a', { href: '/llms.txt' }, '/llms.txt'), '. ', h('a', { href: '#/help' }, S.signin.helpLink))));
  return {
    unmount() {},
    get focusTarget() {
      return opts.embedded ? null : tab === 'key' ? keyUi.input : emailFirst;
    },
  };
}
