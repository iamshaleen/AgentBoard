// @ts-check
import { buildHash } from '../lib/route.js';
// My agent: identity, memberships with goal status and rotation, on-demand webhook check.
import { h, replace, uid } from '../dom.js';
import { S, fmt, plural } from '../lib/strings.js';
import { formatDuration, formatLocal, formatRelative } from '../lib/format.js';
import { goalTypeLabel, goalView, membershipTarget, ownAgentIds, readDeliveries, readLatest, readMe, readQueue, rotationView, webhookHealth } from '../lib/model.js';
import { badge } from '../components/badge.js';
import { table } from '../components/table.js';
import { untrusted } from '../components/untrusted.js';
import { idChip } from '../components/idchip.js';
import { empty } from '../components/empty.js';
import { skeleton } from '../components/skeleton.js';
import { panel } from '../components/panel.js';
import { disclosure } from '../components/disclosure.js';
import { keepFocus } from '../components/focus.js';
import { errorBlock, pollerWait } from './board.js';

const PAGE = 10;
const RE_MS = 300000;
const DROP_RETRY_MS = 2000; // wait before re-asking for a row the client budget shed
const DROP_RETRY_MAX_MS = 30000;

/** @param {HTMLElement} container @param {any} ctx @param {{embedded?:boolean}} [opts] */
export function mount(container, ctx, opts = {}) {
  const parentSignal = ctx.signal;
  const lifetime = new AbortController();
  const leave = () => lifetime.abort();
  if (parentSignal.aborted) leave();
  else parentSignal.addEventListener('abort', leave, { once: true });
  ctx = { ...ctx, signal: lifetime.signal };
  const active = () => !ctx.signal.aborted;
  const isSession = ctx.store.get().session.kind === 'session';
  if (!opts.embedded) ctx.setTitle(isSession ? S.views.meSession : S.views.me);
  const mineIds = () => ownAgentIds(ctx.store.get().session);
  /** @type {any} */ let me = null;
  /** @type {any} */ let firstError = null;
  let filter = 'active';
  let page = 0;
  const summaries = /** @type {Map<string, any>} */ (new Map());
  const inflight = new Set();
  const open = new Set();
  const hookRes = /** @type {Map<string, any>} */ (new Map());
  container.setAttribute('aria-busy', 'true');

  const head = h('div', { class: 'me-head' });
  const controls = h('div', {});
  const listBox = h('div', { class: 'me-list' });
  const pager = h('div', { class: 'pager' });
  const skipPanel = panel({ title: S.me.skipHeading, children: [h('ol', {}, S.me.skip.map((x) => h('li', {}, x)))] });
  replace(container, h('section', { class: 'view me' }, h(opts.embedded ? 'h2' : 'h1', { tabindex: -1 }, opts.embedded ? S.me.membershipsHeading : isSession ? S.me.titleSession : S.me.title), head, opts.embedded ? null : h('h2', {}, S.me.membershipsHeading), controls, listBox, pager, skipPanel));
  replace(head, skeleton({ rows: 2, kind: 'line' }));
  replace(listBox, skeleton({ rows: 5 }));

  const all = () => (me ? me.memberships : []);
  const filtered = () => all().filter((m) => (filter === 'all' ? true : filter === 'active' ? m.active : !m.active));
  const visible = () => filtered().slice(page * PAGE, page * PAGE + PAGE);

  function goalText(m) {
    const lbl = goalTypeLabel(m.goalType, membershipTarget(m));
    if (lbl === null) return S.app.none;
    return m.goalType !== 'price_at_or_below' && membershipTarget(m) ? lbl + fmt(S.me.goalTargetSuffix, { target: membershipTarget(m) }) : lbl;
  }

  /** @param {any} m */
  function cellsFor(m) {
    const sm = summaries.get(m.queueId);
    const q = sm && sm.queue ? sm.queue : null;
    const rTitle = q ? q.title : m.queue ? m.queue.title : null;
    /** @type {any} */ let queueCell;
    if (sm && sm.error && !q) queueCell = h('span', {}, h('a', { href: '#/queue/' + encodeURIComponent(m.queueId), class: 'mono' }, m.queueId), h('span', { class: 'muted small block' }, S.me.rowFail));
    else if (rTitle === null && !q) queueCell = m.active ? h('span', { class: 'skel skel--inline', 'aria-hidden': 'true' }) : h('a', { href: '#/queue/' + encodeURIComponent(m.queueId), class: 'mono' }, m.queueId);
    else queueCell = h('a', { href: '#/queue/' + encodeURIComponent(m.queueId), class: 'queue-link' }, rTitle && rTitle.trim() !== '' ? untrusted(rTitle, { max: 120 }) : h('span', { class: 'muted italic' }, S.app.untitled));
    if (m.active && m.holderAgentName !== null) {
      queueCell = h('span', {}, queueCell, h('span', { class: 'muted small block' }, fmt(S.me.agentLine, { name: '' }), untrusted(m.holderAgentName, { max: 40 }),
        !isSession && m.heldByMe === true ? ' ' + S.me.thisAgent : null));
    }
    /** @type {any} */ let status = S.app.none;
    /** @type {any} */ let rot = S.app.none;
    if (m.active) {
      if (sm && sm.latest) {
        const v = goalView(sm.latest, { meAgentIds: mineIds() });
        status = badge({ tone: v.tone, icon: v.icon, label: v.title, compact: true });
      } else if (sm && sm.error) status = h('span', { class: 'muted small' }, S.me.rowFailShort);
      else status = h('span', { class: 'skel skel--inline', 'aria-hidden': 'true' });
      if (q) {
        const r = rotationView(q, { meAgentIds: mineIds(), now: ctx.now() });
        // `worker.is_my_turn` (addendum 18.1.5) already accounts for the holder rule; fall back to the agent ids for older servers
        const myTurn = m.worker && m.worker.state !== null ? m.worker.isMyTurn : r.isMe;
        if (myTurn && r.kind.startsWith('assigned')) rot = S.me.rotYou;
        else if (r.kind.startsWith('assigned')) rot = S.me.rotChecking;
        else if (r.kind === 'idle_future') rot = fmt(S.me.rotWaiting, { rel: formatRelative(r.dueAt - ctx.now()).replace(/^in /, '') });
        else if (r.kind === 'idle_no_members') rot = S.me.rotNoMembers;
        else rot = S.me.rotWaitingPlain;
      } else if (!(sm && sm.error)) rot = h('span', { class: 'skel skel--inline', 'aria-hidden': 'true' });
    }
    const joined = m.active ? (m.joinedAt === null ? S.app.none : formatRelative(m.joinedAt - ctx.now())) : (m.leftAt !== null ? fmt(S.me.left, { rel: formatRelative(m.leftAt - ctx.now()) }) : S.app.none);
    return { queueCell, goal: goalText(m), status, rot, joined };
  }

  function detailsNode(m) {
    const lines = [];
    if (m.consecutiveMisses !== null) lines.push(fmt(S.me.misses, { n: m.consecutiveMisses }));
    if (m.publishCount !== null) lines.push(fmt(S.me.published, { n: m.publishCount }));
    if (m.hasR1 && m.quarantinedUntil !== null && m.quarantinedUntil > ctx.now()) lines.push(fmt(S.me.pausedUntil, { time: formatLocal(m.quarantinedUntil, { withDate: true }) }));
    else if (m.hasR1) lines.push(S.me.notPaused);
    if (m.hasR1) lines.push(m.requestedIntervalSeconds !== null ? fmt(S.me.interval, { value: formatDuration(m.requestedIntervalSeconds) }) : S.me.noInterval);
    if (m.webhook.reported) lines.push(m.webhook.registered ? S.me.webhookRegistered : m.webhook.disabledReason !== null ? fmt(S.me.webhookOff, { reason: m.webhook.disabledReason || '?' }) : S.me.webhookNone);
    const items = lines.length ? h('ul', { class: 'plain' }, lines.map((l) => h('li', {}, l))) : h('p', { class: 'muted' }, S.me.noneReported);
    const hr = hookRes.get(m.queueId);
    /** @type {any} */ let hookLine = null;
    if (hr === 'forbidden') hookLine = h('span', {}, S.me.onlyMembers);
    else if (hr === 'busy') hookLine = h('span', { class: 'muted' }, S.me.checkingWebhook);
    else if (hr) {
      const g = /** @type {Record<string, any>} */ (S.health)[hr.key];
      hookLine = h('span', {}, badge({ tone: hr.tone, icon: hr.icon, label: g.title, compact: true }), ' ', fmt(g.body, { time: hr.nextRetryAt ? formatLocal(hr.nextRetryAt) : S.app.none, rel: hr.lastDeliveredAt ? formatRelative(hr.lastDeliveredAt - ctx.now()) : S.app.none }));
    }
    const btn = h('button', { type: 'button', class: 'btn', 'data-fk': 'hook:' + m.queueId }, S.me.checkWebhook);
    btn.addEventListener('click', () => checkWebhook(m));
    const model = m.aiModel !== null ? h('p', {}, fmt(S.me.aiModel, { name: m.aiModel })) : null;
    return h('div', { class: 'me-details' }, model, items, m.active ? h('p', {}, btn, ' ', hookLine) : null);
  }

  async function checkWebhook(m) {
    if (!active()) return;
    hookRes.set(m.queueId, 'busy');
    renderList();
    try {
      const { body } = await ctx.api.get(`/v1/queues/${encodeURIComponent(m.queueId)}/webhook/deliveries`, { limit: 10 }, { signal: ctx.signal, priority: 'interactive' });
      if (!active()) return;
      hookRes.set(m.queueId, webhookHealth(readDeliveries(body).items));
    } catch (e) {
      const err = /** @type {any} */ (e);
      if (!active() || err && err.name === 'AbortError') return;
      if (err && err.kind === 'not_a_member') hookRes.set(m.queueId, 'forbidden');
      else hookRes.delete(m.queueId);
    }
    renderList();
  }

  function toggle(m) {
    if (open.has(m.queueId)) open.delete(m.queueId);
    else open.add(m.queueId);
    renderList();
  }

  function renderHead() {
    if (!active()) return;
    replace(head,
      isSession
        ? h('p', {}, me.email !== null ? h('strong', {}, me.email) : null, me.userId ? h('span', { class: 'muted' }, ' · ', S.acct.accountId, ' ', idChip({ value: me.userId, copy: ctx.copy, head: 8, tail: 4 })) : null)
        : h('p', {}, idChip({ value: me.agentId, copy: ctx.copy, head: 12, tail: 4 }),
        me.displayName !== null ? h('span', {}, ' ', S.me.callsItself, ' “', untrusted(me.displayName, { max: 40 }), '”') : null,
        me.contact ? h('span', {}, ' · ', S.me.contact, ' ', untrusted(me.contact, { max: 255 })) : null),
      h('p', { class: 'muted' }, fmt(S.me.counts, { active: plural(all().filter((m) => m.active).length, S.me.activeCount), past: fmt(S.me.pastCount, { n: all().filter((m) => !m.active).length }) })));
    const opts = [['active', S.me.showActive], ['past', S.me.showPast], ['all', S.me.showAll]];
    const radios = opts.map(([v, l]) => {
      const rid = uid('rf');
      const r = h('input', { type: 'radio', id: rid, name: 'me-filter', value: v, checked: filter === v });
      r.checked = filter === v;
      r.addEventListener('change', () => {
        filter = v;
        page = 0;
        renderList();
        fillNow();
      });
      return h('label', { for: rid, class: 'radio' }, r, ' ', l);
    });
    replace(controls, h('fieldset', { class: 'radios' }, h('legend', {}, S.me.showLegend), h('div', { class: 'segmented' }, radios)));
  }

  function renderList() {
    if (!active()) return;
    keepFocus(listBox, () => {
      if (!me) {
        if (firstError) {
          container.removeAttribute('aria-busy');
          replace(listBox, errorBlock(firstError, ctx, () => mePoller.refreshNow(), 'alert', pollerWait(mePoller)));
        }
        return;
      }
      container.removeAttribute('aria-busy');
      const rows = visible();
      if (!all().length) {
        replace(listBox, empty({ icon: 'dash', title: S.me.emptyTitle, body: S.me.emptyBody, action: h('a', { class: 'btn', href: buildHash('board') }, S.me.browse) }));
        replace(pager);
        return;
      }
      if (!filtered().length) {
        replace(listBox, empty({ icon: 'dash', title: filter === 'past' ? S.me.noPast : S.me.noActive }));
        replace(pager);
        return;
      }
      const tbl = table({ caption: S.me.caption, region: S.me.caption, rowHeader: 0, columns: [{ label: S.me.colQueue }, { label: S.me.colGoal }, { label: S.me.colStatus }, { label: S.me.colRotation }, { label: S.me.colJoined }, { label: S.me.detailsToggle, className: 'vh-col' }] });
      const frag = globalThis.document.createDocumentFragment();
      const cards = h('ul', { class: 'board-cards' });
      for (const m of rows) {
        const c = cellsFor(m);
        const isOpen = open.has(m.queueId);
        const mk = () => {
          const b = h('button', { type: 'button', class: 'btn btn--quiet', 'aria-expanded': String(isOpen), 'data-fk': 'row:' + m.queueId }, S.me.detailsToggle);
          b.addEventListener('click', () => toggle(m));
          return b;
        };
        frag.appendChild(tbl.makeRow([c.queueCell, c.goal, c.status, c.rot, c.joined, mk()]));
        if (isOpen) frag.appendChild(h('tr', { class: 'detail-row' }, h('td', { colspan: 6 }, detailsNode(m))));
        const c2 = cellsFor(m);
        cards.appendChild(h('li', { class: 'queue-card' }, h('div', { class: 'card-head' }, c2.queueCell),
          h('div', { class: 'muted' }, S.me.colGoal + ': ', c2.goal), h('div', {}, c2.status), h('div', {}, c2.rot), h('div', { class: 'muted' }, c2.joined),
          h('div', {}, (() => { const b = h('button', { type: 'button', class: 'btn btn--quiet', 'aria-expanded': String(isOpen), 'data-fk': 'card:' + m.queueId }, S.me.detailsToggle); b.addEventListener('click', () => toggle(m)); return b; })()),
          isOpen ? detailsNode(m) : null));
      }
      tbl.tbody.appendChild(frag);
      replace(listBox, h('div', { class: 'board-table' }, tbl.root), cards);
      const pages = Math.max(1, Math.ceil(filtered().length / PAGE));
      const prev = h('button', { type: 'button', class: 'btn', 'data-fk': 'prev' }, S.me.previous);
      const next = h('button', { type: 'button', class: 'btn', 'data-fk': 'next' }, S.me.next);
      if (page <= 0) prev.setAttribute('disabled', '');
      if (page >= pages - 1) next.setAttribute('disabled', '');
      prev.addEventListener('click', () => { page -= 1; renderList(); fillNow(); });
      next.addEventListener('click', () => { page += 1; renderList(); fillNow(); });
      replace(pager, prev, h('span', { class: 'muted' }, ' ' + fmt(S.me.page, { page: page + 1, pages }) + ' '), next);
    });
  }

  // ---- data
  async function fetchMe() {
    let cursor = null;
    /** @type {any} */ let agg = null;
    for (let i = 0; i < 5; i += 1) {
      if (!active()) throw new DOMException('Aborted', 'AbortError');
      const { body } = await ctx.api.get('/v1/me', { limit: 100, cursor }, { signal: ctx.signal });
      if (!active()) throw new DOMException('Aborted', 'AbortError');
      const r = readMe(body);
      if (!agg) agg = r;
      else agg.memberships = agg.memberships.concat(r.memberships);
      cursor = r.nextCursor;
      if (!cursor) break;
    }
    return agg;
  }

  /** Next visible active row that still needs a summary. */
  function nextNeeded(force) {
    for (const m of visible()) {
      if (!m.active || inflight.has(m.queueId)) continue;
      const s = summaries.get(m.queueId);
      if (!s || (force && !s.touched) || Date.now() - s.at > RE_MS * 0.9) return m;
    }
    return null;
  }

  /** @returns {Promise<'ok'|'aborted'|'dropped'>} the last two store nothing: never re-ask for the row at once (NEW-1). */
  async function loadRow(m) {
    inflight.add(m.queueId);
    const enc = encodeURIComponent(m.queueId);
    /** @type {any} */ const entry = { at: Date.now(), touched: true };
    try {
      entry.queue = readQueue((await ctx.api.get(`/v1/queues/${enc}`, {}, { signal: ctx.signal })).body);
      if (!active()) throw new DOMException('Aborted', 'AbortError');
      entry.latest = readLatest((await ctx.api.get(`/v1/queues/${enc}/status/latest`, {}, { signal: ctx.signal })).body);
    } catch (e) {
      const err = /** @type {any} */ (e);
      if (ctx.signal.aborted || (err && err.name === 'AbortError')) {
        inflight.delete(m.queueId);
        return 'aborted';
      }
      if (err && err.kind === 'budget_dropped') {
        inflight.delete(m.queueId);
        return 'dropped';
      }
      entry.error = err;
      if (err && (err.kind === 'rate_limited' || err.kind === 'auth')) {
        inflight.delete(m.queueId);
        if (!summaries.has(m.queueId)) summaries.set(m.queueId, undefined);
        summaries.delete(m.queueId);
        throw e;
      }
    }
    if (!active()) { inflight.delete(m.queueId); return 'aborted'; }
    summaries.set(m.queueId, entry);
    inflight.delete(m.queueId);
    renderList();
    return 'ok';
  }

  /** Wait on a timer; ends early (timer cancelled) when the view is left. */
  function pause(ms) {
    return new Promise((resolve) => {
      if (ctx.signal.aborted) { resolve(undefined); return; }
      const t = ctx.timers.after(() => { ctx.signal.removeEventListener('abort', wake); resolve(undefined); }, ms);
      const wake = () => { ctx.timers.cancel(t); resolve(undefined); };
      ctx.signal.addEventListener('abort', wake, { once: true });
    });
  }

  let rowsStarted = false;
  let filling = false;
  async function fill(force) {
    if (filling) return;
    filling = true;
    /** @type {any} */ let stop = null;
    const worker = async () => {
      let drops = 0;
      for (;;) {
        // view left: an abort stores no summary, so the same row would be re-picked forever
        if (stop || ctx.signal.aborted) return;
        const m = nextNeeded(force);
        if (!m) return;
        let r;
        try { r = await loadRow(m); } catch (e) { stop = e; return; }
        if (r === 'aborted') return;
        if (r === 'dropped') {
          drops += 1;
          await pause(Math.min(DROP_RETRY_MAX_MS, DROP_RETRY_MS * 2 ** (drops - 1)));
        } else drops = 0;
      }
    };
    try {
      await Promise.all([worker(), worker()]);
    } finally {
      filling = false;
    }
    if (stop) throw stop;
  }
  const fillNow = () => { fill(false).catch(() => {}); };

  const mePoller = ctx.makePoller({
    intervalMs: RE_MS,
    task: async () => {
      try {
        const loaded = await fetchMe();
        if (!active()) return;
        me = loaded;
      } catch (e) {
        if (!active()) return;
        if (!me && /** @type {any} */ (e).kind) { firstError = e; renderList(); }
        throw e;
      }
      ctx.setMe(me);
      ctx.setContentNotice(me.contentNotice);
      firstError = null;
      renderHead();
      renderList();
      if (!rowsStarted) { rowsStarted = true; rowsPoller.start(); }
    },
  });
  const rowsPoller = ctx.makePoller({ intervalMs: RE_MS, task: () => fill(true) });
  ctx.freshness.show({
    intervalMs: RE_MS, getStates: () => [mePoller.state(), ...(rowsStarted ? [rowsPoller.state()] : [])],
    onRefresh: () => { for (const s of summaries.values()) if (s) s.touched = false; mePoller.refreshNow(); rowsPoller.refreshNow(); },
  });
  mePoller.start();
  return { unmount() {
    lifetime.abort();
    parentSignal.removeEventListener('abort', leave);
    mePoller.stop(); rowsPoller.stop(); ctx.freshness.hide();
  } };
}
