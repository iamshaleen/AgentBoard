// @ts-check
import { h, replace } from '../dom.js';
import { S, fmt } from '../lib/strings.js';
import { formatCountdown } from '../lib/format.js';
import { disclosure } from '../components/disclosure.js';

const KEY_RE = /^[A-Za-z0-9_-]{20,256}$/;

/** Build the form. Pure builder; `onSubmit(key, remember)` returns a result. */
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
      form.removeAttribute('aria-busy');
    }
    if (res.ok) {
      input.value = '';
      return;
    }
    submit.textContent = S.signin.submit;
    if (res.disableUntil) {
      const tick = (/** @type {number} */ t) => {
        const left = res.disableUntil - t;
        if (left > 0) {
          err.textContent = fmt(S.signin.tooMany, { countdown: formatCountdown(left) });
          return false;
        }
        err.textContent = '';
        submit.removeAttribute('disabled');
        return true;
      };
      tick(res.now());
      res.ticker.register((/** @type {number} */ t) => tick(t));
      err.focus();
      return;
    }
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

/** @param {HTMLElement} container @param {any} ctx @param {{message?:string, messageRole?:string}} [opts] */
export function mount(container, ctx, opts = {}) {
  ctx.setTitle(S.views.signin);
  const ui = renderSignin({
    message: opts.message, messageRole: opts.messageRole,
    onSubmit: async (key, remember) => {
      const r = await ctx.signIn(key, remember);
      if (r.ok) return r;
      const e = r.error;
      if (e.kind === 'rate_limited') return { ok: false, disableUntil: ctx.now() + (e.retryAfterMs ?? 30000), now: ctx.now, ticker: ctx.ticker, message: '' };
      const message = signinMessage(e);
      return { ok: false, message };
    },
  });
  replace(container, h('section', { class: 'view signin' },
    h('h1', { tabindex: -1 }, S.signin.title), h('p', {}, S.signin.lead), h('p', { class: 'muted' }, S.signin.readOnly),
    ui.form,
    disclosure({ label: S.signin.handling, content: h('p', {}, S.signin.handlingBody) }).root,
    h('p', { class: 'muted' }, S.signin.noKey, ' ', h('a', { href: '/llms.txt' }, '/llms.txt'), '. ', h('a', { href: '#/help' }, S.signin.helpLink))));
  return { unmount() {}, focusTarget: ui.input };
}
