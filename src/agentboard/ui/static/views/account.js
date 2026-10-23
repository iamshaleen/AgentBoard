// @ts-check
// Account (UI_SPEC 10.4): the person's account, agents, API key (create / show again / rotate, each
// with the password), password change and sign-ins. Only the sibling membership section polls. A key shown on screen lives ONLY in
// the `reveal` variable below: never in storage, the URL, the store or a log, and it is dropped when
// hidden, when the view is left, on sign-out or on 401.
import { h, replace, uid } from '../dom.js';
import { S, fmt, plural } from '../lib/strings.js';
import { formatCountdown, formatLocal } from '../lib/format.js';
import { copyFor, isWrongPassword } from '../lib/errors.js';
import { readAccount } from '../lib/model.js';
import { badge } from '../components/badge.js';
import { panel } from '../components/panel.js';
import { table } from '../components/table.js';
import { untrusted } from '../components/untrusted.js';
import { idChip } from '../components/idchip.js';
import { skeleton } from '../components/skeleton.js';
import { icon } from '../components/icon.js';
import { keepFocus } from '../components/focus.js';
import { errorBlock } from './board.js';
import { lockout, newPasswordProblem, passwordField } from './signin.js';
import { emailStateLine } from './mail.js';
import { mount as mountMemberships } from './me.js';

const A = S.acct;
const REVEAL_MS = 60000;

/**
 * 429 copy by `details.bucket` (UI_SPEC 10.4, addendum 18.1.6 S-c). `kind`: reveal | create | password.
 * @param {'reveal'|'create'|'password'} kind @param {string|undefined} bucket
 */
export function rateTemplate(kind, bucket) {
  if (bucket === 'password_reentry') return A.reentryRate;
  if (kind === 'reveal' && bucket === 'key_reveal') return A.revealRate;
  if (kind === 'create' && bucket === 'key_rotation') return A.rotationRate;
  return A.otherRate;
}

/** The agents table (Name untrusted, id chip, created, queues, status). @param {Array<any>} agents @param {{thisAgentId?:string|null, copy?:any}} [o] */
export function renderAgentsTable(agents, { thisAgentId = null, copy = null } = {}) {
  const tbl = table({
    caption: A.agentsCaption, region: A.agentsCaption, rowHeader: 0,
    columns: [{ label: A.colName }, { label: A.colAgentId }, { label: A.colCreated }, { label: A.colQueues, numeric: true }, { label: A.colStatus }],
  });
  tbl.addRows(agents.map((a) => [
    h('span', {}, a.name === null ? '—' : untrusted(a.name, { max: 40, mono: true, titled: true }), thisAgentId && a.agentId === thisAgentId ? ' ' + A.thisAgent : null),
    idChip({ value: a.agentId, copy, head: 8, tail: 3 }),
    a.createdAt === null ? S.app.none : formatLocal(a.createdAt, { dateOnly: true }),
    a.activeMemberships === null ? S.app.none : String(a.activeMemberships),
    a.disabled ? badge({ tone: 'bad', icon: 'x', label: A.disabled }) : badge({ tone: 'neutral', icon: 'check', label: A.active }),
  ]));
  return tbl.root;
}

/** @param {HTMLElement} container @param {any} ctx */
export function mount(container, ctx) {
  ctx.setTitle(S.views.account);
  let disposed = false;
  const active = () => !disposed && !ctx.signal.aborted;
  const session = () => ctx.store.get().session;
  const isSession = session().kind === 'session';
  /** @type {any} */ let account = null;
  /** @type {any} */ let loadErr = null;
  /** @type {null|'create'|'rotate'|'show'} */ let keyForm = null;
  let pwForm = false;
  let pwDone = false;
  let everywhereErr = '';
  /** The one place a displayed key string exists. @type {null|{key:string, mode:'new'|'show', deadline:number, copied:boolean}} */
  let reveal = null;
  /** @type {any} */ let revealTimer = null;
  /** @type {any} */ let copyTimer = null;
  /** The reveal panel's element, emptied when the key is dropped so no text node outlives it. @type {HTMLElement|null} */
  let revealRoot = null;
  let focusForm = false;

  const boxes = { who: h('div', {}), agents: h('div', {}), key: h('div', {}), pw: h('div', {}), signins: h('div', {}) };
  const grid = h('div', { class: 'account-grid' },
    h('div', { class: 'col-main' }, boxes.who, boxes.agents),
    h('div', { class: 'col-side' }, boxes.key, boxes.pw, boxes.signins));
  const errBox = h('div', {});
  container.setAttribute('aria-busy', 'true');
  const memberships = h('div', { class: 'account-memberships' });
  replace(container, h('section', { class: 'view account' }, h('h1', { tabindex: -1 }, A.title), errBox, grid, memberships));
  for (const [k, b] of Object.entries(boxes)) replace(b, panel({ title: k === 'who' ? A.yourAccount : k === 'agents' ? A.agentsCaption : k === 'key' ? A.keyHeading : k === 'pw' ? A.passwordHeading : A.signinsHeading, children: [skeleton({ rows: 2, kind: 'line' })] }));

  const membershipView = mountMemberships(memberships, ctx, { embedded: true });

  // ---- the displayed key
  function dropKey() {
    reveal = null;
    if (revealRoot) revealRoot.replaceChildren();
    revealRoot = null;
    if (revealTimer !== null) ctx.timers.cancel(revealTimer);
    if (copyTimer !== null) ctx.timers.cancel(copyTimer);
    revealTimer = null;
    copyTimer = null;
  }
  function hideKey(/** @type {boolean} */ say) {
    dropKey();
    renderKey();
    if (say) ctx.announce(A.keyHidden);
  }
  function startReveal(/** @type {string} */ key, /** @type {'new'|'show'} */ mode) {
    dropKey();
    reveal = { key, mode, deadline: Date.now() + REVEAL_MS, copied: false };
    const tick = () => {
      if (!reveal) return;
      if (Date.now() >= reveal.deadline) return hideKey(true);
      const el = boxes.key.querySelector('.reveal-left');
      if (el) el.textContent = fmt(A.hidesIn, { s: Math.max(0, Math.ceil((reveal.deadline - Date.now()) / 1000)) });
      revealTimer = ctx.timers.after(tick, 1000);
    };
    revealTimer = ctx.timers.after(tick, 1000);
  }
  function revealNode() {
    if (!reveal) return null;
    const r = reveal;
    const out = h('output', { class: 'key-out mono', role: 'group', tabindex: 0, 'aria-label': A.keyOutput }, r.key);
    const copyBtn = ctx.copy ? h('button', { type: 'button', class: 'btn', 'aria-label': A.copyKey }, icon('copy'), ' ', S.app.copy) : null;
    const copied = h('span', { class: 'copy-status', role: 'status' });
    if (copyBtn) {
      copyBtn.addEventListener('click', () => {
        if (!reveal) return;
        ctx.copy(reveal.key).then(() => {
          if (!active() || reveal !== r) return;
          copied.textContent = S.app.copied;
          if (copyTimer !== null) ctx.timers.cancel(copyTimer);
          copyTimer = ctx.timers.after(() => {
            copied.textContent = '';
          }, 2000);
        }).catch(() => {});
      });
    }
    const done = h('button', { type: 'button', class: 'btn btn--primary', 'data-fk': 'reveal-done' }, r.mode === 'new' ? A.saved : A.hide);
    done.addEventListener('click', () => hideKey(false));
    revealRoot = h('div', { class: 'reveal', role: 'group', 'aria-label': r.mode === 'new' ? A.revealNewHeading : A.revealHeading },
      h('h3', {}, r.mode === 'new' ? A.revealNewHeading : A.revealHeading),
      out,
      h('div', { class: 'row-actions' }, copyBtn, copied),
      r.mode === 'new' ? h('p', {}, A.revealBody) : null,
      r.mode === 'new' && ctx.mailPending && ctx.mailPending() ? h('p', {}, S.mail.keyAfter) : null,
      h('p', { class: 'muted small reveal-left' }, fmt(A.hidesIn, { s: Math.max(0, Math.ceil((r.deadline - Date.now()) / 1000)) })),
      h('div', { class: 'row-actions' }, done));
    return revealRoot;
  }

  // ---- inline password forms
  /**
   * @param {{heading:string, fields:Array<{label:string, autocomplete:string}>, submitLabel:string,
   *          check?:(values:string[])=>string|null, run:(values:string[])=>Promise<any>, onCancel:()=>void}} o
   */
  function inlineForm({ heading, fields, submitLabel, check, run, onCancel }) {
    const inputs = fields.map((f) => ({ ...f, field: passwordField(uid('pw'), f.autocomplete) }));
    const err = h('p', { class: 'form-error', role: 'alert', tabindex: -1 });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, submitLabel);
    const cancel = h('button', { type: 'button', class: 'btn', 'data-fk': 'form-cancel' }, A.cancel);
    cancel.addEventListener('click', onCancel);
    const form = h('form', { novalidate: true, class: 'inline-form' },
      h('p', { class: 'strong' }, heading),
      inputs.map((i) => [h('label', { for: i.field.input.getAttribute('id') ?? '' }, i.label), i.field.row]),
      h('div', { class: 'row-actions' }, submit, cancel), err);
    const fail = (/** @type {string} */ m) => {
      err.textContent = m;
      err.focus();
    };
    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const values = inputs.map((i) => String(i.field.input.value));
      err.textContent = '';
      const problem = check ? check(values) : values[0] === '' ? A.noPassword : null;
      if (problem) return fail(problem);
      submit.textContent = A.working;
      submit.setAttribute('disabled', '');
      form.setAttribute('aria-busy', 'true');
      let res;
      try {
        res = await run(values);
      } finally {
        form.removeAttribute('aria-busy');
        for (const i of inputs) i.field.input.value = '';
      }
      if (!active() || !res || res.ok) return;
      submit.textContent = submitLabel;
      if (res.disableUntil) return lockout(res, submit, err, res.template, submitLabel);
      submit.removeAttribute('disabled');
      fail(res.message);
    });
    return { form, first: inputs[0].field.input };
  }

  /** Map a failed account POST to the form result. @param {any} e @param {'reveal'|'create'|'password'} kind */
  function failure(e, kind) {
    if (!active()) return { ok: true };
    if (e && e.name === 'AbortError') return { ok: true };
    if (isWrongPassword(e)) return { message: kind === 'password' ? A.currentWrong : A.wrongPassword };
    if (e.kind === 'auth') return { ok: true }; // sign-in ended: the global flow takes over
    if (e.kind === 'rate_limited') {
      return { disableUntil: ctx.now() + (e.retryAfterMs ?? 30000), now: ctx.now, ticker: ctx.ticker, template: rateTemplate(kind, e.details && e.details.bucket), message: '' };
    }
    if (e.code === 'key_not_viewable') return { message: e.details && e.details.reason === 'no_key' ? A.noKey : A.notViewable };
    if (e.code === 'weak_password') {
      const reason = e.details && e.details.reason;
      return { message: reason === 'too_long' ? A.tooLong : reason === 'equals_email' ? A.equalsEmail : A.tooShort };
    }
    return { message: copyFor(e, { countdown: '' }).body };
  }

  async function submitKey(/** @type {'create'|'rotate'|'show'} */ mode, /** @type {string} */ password) {
    try {
      const { body } = mode === 'show' ? await ctx.api.revealKey(password, ctx.signal) : await ctx.api.createKey(password, ctx.signal);
      if (!active()) return { ok: true };
      const key = typeof body.api_key === 'string' ? body.api_key : '';
      keyForm = null;
      if (key) startReveal(key, mode === 'show' ? 'show' : 'new');
      await load(false);
      if (!active()) return { ok: true };
      renderKey();
      renderPassword();
      return { ok: true };
    } catch (e) {
      const err = /** @type {any} */ (e);
      return failure(err, mode === 'show' ? 'reveal' : 'create');
    }
  }

  // ---- panels
  function renderWho() {
    const a = account;
    replace(boxes.who, panel({ title: A.yourAccount, children: [
      h('p', {}, h('strong', {}, a.email ?? S.app.none)),
      a.userId ? h('p', {}, A.accountId, ' ', idChip({ value: a.userId, copy: ctx.copy, head: 8, tail: 4 })) : null,
      h('p', { class: 'muted' }, fmt(A.created, { created: a.createdAt === null ? S.app.none : formatLocal(a.createdAt, { dateOnly: true }) }) + (a.lastLoginAt === null ? '' : fmt(A.lastSignIn, { login: formatLocal(a.lastLoginAt, { withDate: true }) }))),
      emailStateLine(a, isSession ? { api: ctx.api, now: ctx.now, ticker: ctx.ticker, onAlready: () => load(false).then(renderAll) } : null),
    ] }));
  }
  function renderAgents() {
    const a = account;
    replace(boxes.agents, panel({ title: fmt(A.agentsHeading, { n: a.agents.length }), children: [
      renderAgentsTable(a.agents, { thisAgentId: isSession ? null : session().agentId, copy: ctx.copy }),
      h('p', { class: 'hint' }, A.agentsHelp),
    ] }));
  }
  function openForm(/** @type {'create'|'rotate'|'show'|null} */ f) {
    keyForm = f;
    focusForm = f !== null;
    renderKey();
  }
  function renderKey() {
    if (!account) return;
    const k = account.key;
    keepFocus(boxes.key, () => {
      /** @type {any[]} */
      const kids = [revealNode()];
      if (k === null) {
        kids.push(h('p', {}, A.noKey));
      } else {
        kids.push(h('ul', { class: 'plain' },
          h('li', { class: 'mono' }, fmt(A.keyLine, { prefix: k.prefix ?? '—', created: k.createdAt === null ? S.app.none : formatLocal(k.createdAt, { dateOnly: true }) }) + (k.rotatedAt === null ? '' : ' · ' + fmt(A.rotatedLine, { when: formatLocal(k.rotatedAt, { dateOnly: true }) }))),
          h('li', {}, k.revealedAt === null ? A.lastShownNone : fmt(A.lastShown, { when: formatLocal(k.revealedAt, { withDate: true }) }))));
      }
      if (!isSession) {
        kids.push(h('p', { class: 'muted' }, A.needSession));
      } else {
        if (keyForm) {
          const mode = keyForm;
          const f = inlineForm({
            heading: A.confirmHeading, fields: [{ label: A.password, autocomplete: 'current-password' }],
            submitLabel: mode === 'create' ? A.createKeySubmit : mode === 'rotate' ? A.rotateKey : A.showKey,
            run: (v) => submitKey(mode, v[0]), onCancel: () => openForm(null),
          });
          kids.push(f.form);
          if (focusForm) {
            focusForm = false;
            f.first.focus();
          }
        } else {
          const buttons = [];
          if (k === null) buttons.push(['create', A.createKey]);
          else {
            if (k.viewable) buttons.push(['show', A.showKey]);
            buttons.push(['rotate', A.rotateKey]);
          }
          kids.push(h('div', { class: 'row-actions' }, buttons.map(([m, label]) => {
            const b = h('button', { type: 'button', class: 'btn', 'data-fk': 'key-' + m }, label);
            b.addEventListener('click', () => openForm(/** @type {any} */ (m)));
            return b;
          })));
        }
        if (k !== null && !k.viewable) kids.push(h('p', { class: 'muted' }, A.notViewable));
        if (k !== null) kids.push(h('p', { class: 'hint' }, A.rotateWarning));
      }
      replace(boxes.key, panel({ title: A.keyHeading, children: kids }));
    });
  }
  function renderPassword() {
    if (!account) return;
    keepFocus(boxes.pw, () => {
      /** @type {any[]} */
      const kids = [];
      if (!isSession) kids.push(h('p', { class: 'muted' }, A.needSessionPassword));
      else if (pwForm) {
        const f = inlineForm({
          heading: A.changePassword,
          fields: [{ label: A.currentPassword, autocomplete: 'current-password' }, { label: A.newPassword, autocomplete: 'new-password' }, { label: A.confirmNewPassword, autocomplete: 'new-password' }],
          submitLabel: A.changePassword,
          check: (v) => (v[0] === '' ? A.noPassword : newPasswordProblem(v[1]) ?? (v[1] !== v[2] ? A.mismatch : null)),
          run: async (v) => {
            try {
              await ctx.api.changePassword(v[0], v[1], ctx.signal);
              if (!active()) return { ok: true };
              pwForm = false;
              pwDone = true;
              await load(false);
              if (!active()) return { ok: true };
              renderPassword();
              renderSignins();
              return { ok: true };
            } catch (e) {
              return failure(e, 'password');
            }
          },
          onCancel: () => {
            pwForm = false;
            renderPassword();
          },
        });
        kids.push(f.form);
        if (focusForm) {
          focusForm = false;
          f.first.focus();
        }
      } else {
        const b = h('button', { type: 'button', class: 'btn', 'data-fk': 'pw-open' }, A.changePassword);
        b.addEventListener('click', () => {
          pwForm = true;
          pwDone = false;
          focusForm = true;
          renderPassword();
        });
        kids.push(b);
      }
      if (pwDone) {
        const k = account.key;
        const after = k && k.revealedAt !== null && account.session && account.session.createdAt !== null && k.revealedAt > account.session.createdAt;
        const rotate = h('button', { type: 'button', class: 'btn', 'data-fk': 'pw-rotate' }, A.rotateKey);
        rotate.addEventListener('click', () => openForm(k === null ? 'create' : 'rotate'));
        kids.push(h('p', { class: 'ok-text', role: 'status' }, A.passwordChanged),
          h('p', { class: after ? 'warn-text strong' : 'muted' }, A.rotateToo), rotate);
      }
      replace(boxes.pw, panel({ title: A.passwordHeading, children: kids }));
    });
  }
  function renderSignins() {
    if (!account) return;
    const n = account.sessionsActive;
    /** @type {any[]} */
    const kids = [n === null ? null : h('p', {}, plural(n, A.signins))];
    if (isSession) {
      const b = h('button', { type: 'button', class: 'btn', 'data-fk': 'everywhere' }, A.signOutEverywhere);
      const err = h('p', { class: 'form-error', role: 'alert', tabindex: -1 }, everywhereErr);
      b.addEventListener('click', async () => {
        b.setAttribute('disabled', '');
        const r = await ctx.signOutEverywhere();
        if (ctx.signal.aborted || r?.cancelled) return;
        if (r && r.ok === false) {
          b.removeAttribute('disabled');
          everywhereErr = A.everywhereFailed;
          err.textContent = everywhereErr;
          err.focus();
        }
      });
      kids.push(b, err);
    } else kids.push(h('p', { class: 'muted' }, A.keySigninNote));
    replace(boxes.signins, panel({ title: A.signinsHeading, children: kids }));
  }
  function renderAll() {
    if (!active()) return;
    replace(errBox);
    if (!account) {
      if (loadErr) {
        container.removeAttribute('aria-busy');
        grid.setAttribute('hidden', '');
        replace(errBox, errorBlock(loadErr, ctx, () => load(true).then(renderAll).catch(() => {}), 'alert'), revealNode());
      }
      return;
    }
    grid.removeAttribute('hidden');
    container.removeAttribute('aria-busy');
    renderWho(); renderAgents(); renderKey(); renderPassword(); renderSignins();
  }

  /** @param {boolean} first */
  async function load(first) {
    try {
      const { body } = await ctx.api.getAccount(ctx.signal);
      if (!active()) return;
      account = readAccount(body);
      loadErr = null;
      if (ctx.noteAccount) ctx.noteAccount(body);
    } catch (e) {
      const err = /** @type {any} */ (e);
      if (!active() || err && err.name === 'AbortError') return;
      if (first && err && err.kind) loadErr = err;
      else if (!first) return;
    }
  }

  ctx.signal.addEventListener('abort', dropKey, { once: true });
  const pending = typeof ctx.takePendingKey === 'function' ? ctx.takePendingKey() : null;
  if (pending) startReveal(pending, 'new');
  load(true).then(renderAll).catch(() => {});
  return {
    unmount() {
      disposed = true;
      membershipView.unmount();
      dropKey();
    },
  };
}

