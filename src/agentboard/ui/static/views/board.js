// @ts-check
// Board: queue list with filters, rotation at a glance, "Yours" markers.
import { h, replace, uid } from '../dom.js';
import { S, fmt, plural } from '../lib/strings.js';
import { formatCountdown, formatRelative, truncateMiddle } from '../lib/format.js';
import { isOwnAgent, ownAgentIds, readQueueList, sortQueues } from '../lib/model.js';
import { buildHash } from '../lib/route.js';
import { badge } from '../components/badge.js';
import { table } from '../components/table.js';
import { untrusted } from '../components/untrusted.js';
import { idChip } from '../components/idchip.js';
import { empty } from '../components/empty.js';
import { skeleton } from '../components/skeleton.js';
import { banner } from '../components/banner.js';
import { copyFor, detailLines } from '../lib/errors.js';

const MAX_ROWS = 500;

/** @param {any} row @param {string|Set<string>|null} meAgentId one agent id, or all of the person's agent ids */
export function rotationBadge(row, meAgentId) {
  const w = row.worker;
  const label = S.board;
  if (w.state === 'ASSIGNED') {
    if (isOwnAgent(meAgentId, w.assigneeId)) return badge({ tone: 'ok', icon: 'check', label: label.youChecking });
    return badge({ tone: 'info', icon: 'user', label: label.checkingNow });
  }
  if (w.state === 'IDLE') return badge({ tone: 'neutral', icon: 'pause', label: label.waiting });
  return badge({ tone: 'neutral', icon: 'info', label: w.state ?? S.app.none });
}

/** Text for the "Next" column at server time `t`. @param {any} row @param {number} t */
export function nextText(row, t, refreshing = false) {
  const w = row.worker;
  if (w.state === 'ASSIGNED' && w.leaseExpiresAt !== null) {
    return w.leaseExpiresAt - t <= 0 ? (refreshing ? S.board.leaseRefreshing : S.board.leaseEnded) : fmt(S.board.lease, { time: formatCountdown(w.leaseExpiresAt - t) });
  }
  if (w.state === 'IDLE' && w.nextCheckDueAt !== null) return w.nextCheckDueAt - t <= 0 ? S.board.dueNow : formatRelative(w.nextCheckDueAt - t);
  return S.app.none;
}

/** @param {any} row */
function titleNode(row) {
  const t = row.title;
  const inner = t === null || t.trim() === '' ? h('span', { class: 'muted italic' }, S.app.untitled) : untrusted(t, { max: 120 });
  return h('a', { href: '#/queue/' + encodeURIComponent(row.id), class: 'queue-link' }, inner);
}

/**
 * The Rotation cell: the badge as before; while ASSIGNED also the assignee's name (untrusted, 24
 * graphemes) and id, and an info badge on a verification turn (UI_SPEC 10.5). Missing fields -> the badge only.
 * @param {any} row @param {string|Set<string>|null} meAgentId
 */
export function rotationCell(row, meAgentId) {
  const w = row.worker;
  const assigned = w.state === 'ASSIGNED';
  const who = assigned && w.assigneeName !== null
    ? h('span', { class: 'assignee' }, untrusted(w.assigneeName, { max: 24, titled: true }), ' ', idChip({ value: w.assigneeId, head: 6, tail: 3 }))
    : null;
  const verifying = assigned && w.turnKind === 'verification'
    ? badge({ tone: 'info', icon: 'check', label: S.consensus.verifying, title: S.consensus.verifyingTitle })
    : null;
  if (!who && !verifying) return rotationBadge(row, meAgentId);
  return h('span', { class: 'rot-cell' }, rotationBadge(row, meAgentId), who, verifying);
}

/** @param {any} row @param {any} o */
function markers(row, o) {
  return [
    o.meIds.has(row.id) ? badge({ tone: 'info', icon: 'star', label: S.board.yours }) : null,
    row.archived === true ? badge({ tone: 'neutral', icon: 'pause', label: S.board.archived }) : null,
  ];
}

/** @param {any} row @param {number} max */
function keyNode(row, max = 28) {
  const k = row.productKey;
  if (k === null) return h('span', { class: 'muted' }, S.app.none);
  const t = k.length > max ? truncateMiddle(k, max - 10, 8) : { text: k, truncated: false };
  return h('span', { class: 'mono', title: k }, t.text);
}

/** @param {any} row @param {any} o {meIds, meAgentId, now, live} */
export function renderQueueCard(row, o) {
  const next = h('span', { class: 'num' });
  const upd = (/** @type {number} */ t) => {
    next.textContent = nextText(row, t, true);
  };
  upd(o.now());
  if (o.live) o.live.push(upd);
  const pub = row.publishers24h === null ? S.app.none : String(row.publishers24h);
  return h('li', { class: 'queue-card' },
    h('div', { class: 'card-head' }, titleNode(row), h('span', { class: 'markers' }, markers(row, o))),
    h('div', {}, keyNode(row)),
    h('div', { class: 'card-rot' }, rotationCell(row, o.meAgentId), ' ', next),
    h('div', { class: 'muted' }, fmt(S.board.trackingCount, { n: row.membersCount ?? S.app.none }), ' · ', plural(pub, S.board.publishersLine)));
}

/** @param {any} row @param {any} o */
function rowCells(row, o) {
  const next = h('span', { class: 'num' });
  const upd = (/** @type {number} */ t) => {
    next.textContent = nextText(row, t, true);
  };
  upd(o.now());
  o.live.push(upd);
  return [
    h('span', { class: 'cell-title' }, titleNode(row), markers(row, o)),
    keyNode(row), rotationCell(row, o.meAgentId), next,
    row.membersCount === null ? S.app.none : String(row.membersCount),
    row.publishers24h === null ? S.app.none : String(row.publishers24h),
  ];
}

/** @type {null|(()=>void)} the one live "Try again in m:ss" registration (a re-rendered block replaces it) */
let stopWait = null;

/**
 * While a Retry-After is pending the retry button is disabled and counts the wait down; when the wait
 * ends it is enabled again (the poller's own automatic retry fires at the same moment).
 * @param {HTMLElement} btn @param {()=>number|null} wait local epoch ms of the next attempt, or null @param {any} ctx
 */
function bindWait(btn, wait, ctx) {
  if (stopWait) stopWait();
  const local = () => (typeof ctx.toLocal === 'function' ? ctx.toLocal(ctx.now()) : ctx.now());
  const update = () => {
    const at = wait();
    const left = at === null ? 0 : at - local();
    const text = left > 0 ? fmt(S.app.tryAgainIn, { countdown: formatCountdown(left) }) : S.app.tryAgain;
    if (btn.textContent !== text) btn.textContent = text;
    if (left > 0) btn.setAttribute('disabled', '');
    else btn.removeAttribute('disabled');
  };
  update();
  const off = ctx.ticker.register(update, ctx.signal);
  stopWait = () => {
    off();
    stopWait = null;
  };
  // The block is built inside the poller task, before the poller has armed its Retry-After timer.
  globalThis.setTimeout(update, 0);
}

/**
 * The poller's pending Retry-After, for errorBlock.
 * @param {{state:()=>{phase:string, nextAt:number|null}}} poller
 */
export function pollerWait(poller) {
  return () => {
    const s = poller.state();
    return s.phase === 'rate_limited' ? s.nextAt : null;
  };
}

/**
 * Error block with Details disclosure. `wait` (with a rate_limited error) makes the retry button honest:
 * disabled with the remaining wait until the Retry-After has elapsed.
 * @param {any} err @param {any} ctx @param {null|(()=>void)} onRetry @param {string} [role] @param {()=>number|null} [wait]
 */
export function errorBlock(err, ctx, onRetry, role = 'alert', wait) {
  const c = copyFor(err, { countdown: '' });
  // The freshness bar already says "slow down" (with the countdown): the panel must not repeat it.
  if (err.kind === 'rate_limited') c.body = S.errors.rate_limited.panelBody;
  const retry = onRetry ? h('button', { type: 'button', class: 'btn' }, S.app.tryAgain) : null;
  if (retry) retry.addEventListener('click', onRetry);
  if (retry && wait && err.kind === 'rate_limited' && ctx.ticker) bindWait(retry, wait, ctx);
  return banner({ tone: 'bad', title: c.title, body: c.body.replace(/\s*Trying again in\s*\./, ''), details: detailLines(err), role, actions: retry ? [retry] : [] });
}

/** @param {HTMLElement} container @param {any} ctx */
export function mount(container, ctx) {
  ctx.setTitle(S.views.board);
  const q = ctx.route.query;
  const f = { q: q.q ?? '', state: q.state ?? '', archived: q.archived === '1', taskType: q.task_type ?? '' };
  let sortMode = 'newest';
  /** @type {any[]} */ let rows = [];
  /** @type {string|null} */ let nextCursor = null;
  let pages = 1;
  let loaded = false;
  /** @type {any} */ let firstError = null;
  let taskErr = '';
  let loadErr = '';
  let lastCount = -1;
  /** @type {Set<string>} */ let meIds = new Set();
  /** @type {Set<string>} */ let meAgentId = new Set();
  let renderAbort = new AbortController();
  container.setAttribute('aria-busy', 'true');

  // --- filter controls
  const search = h('input', { id: 'f-q', type: 'text', class: 'input', maxlength: 200, autocomplete: 'off', value: f.q });
  search.value = f.q;
  const rot = h('select', { id: 'f-state', class: 'select' }, [['', S.board.rotationAll], ['ASSIGNED', S.board.rotationAssigned], ['IDLE', S.board.rotationIdle]].map(([v, l]) => h('option', { value: v }, l)));
  rot.value = f.state;
  const arch = h('input', { id: 'f-arch', type: 'checkbox', checked: f.archived });
  arch.checked = f.archived;
  const sortSel = h('select', { id: 'f-sort', class: 'select' }, [['newest', S.board.sortNewest], ['title', S.board.sortTitle], ['next', S.board.sortNext], ['members', S.board.sortMembers]].map(([v, l]) => h('option', { value: v }, l)));
  const ttWrap = h('div', { class: 'field', hidden: true });
  const ttSel = h('select', { id: 'f-tt', class: 'select' });
  const filterErr = h('p', { class: 'form-error', role: 'alert' });
  const findLink = h('a', { class: 'btn', href: '#/find' + (f.taskType ? buildHash('find', {}, { task_type: f.taskType }).slice(6) : '') }, S.board.findLink);
  const filters = h('form', { class: 'panel filters', novalidate: true, 'aria-label': S.board.filters },
    h('div', { class: 'field' }, h('label', { for: 'f-q' }, S.board.search), search),
    h('div', { class: 'field' }, h('label', { for: 'f-state' }, S.board.rotation), rot),
    ttWrap,
    h('div', { class: 'field check' }, h('label', { for: 'f-arch' }, arch, ' ', S.board.includeArchived)),
    h('div', { class: 'field' }, h('label', { for: 'f-sort' }, S.board.sort), sortSel),
    h('div', { class: 'field' }, findLink), filterErr);
  filters.addEventListener('submit', (e) => e.preventDefault());

  const status = h('p', { class: 'muted', 'aria-live': 'polite' });
  const listBox = h('div', { class: 'board-list' });
  const moreBox = h('div', { class: 'more' });
  const errBox = h('div', {});
  replace(container, h('section', { class: 'view' }, h('h1', { tabindex: -1 }, S.board.title), h('p', { class: 'lead' }, S.board.lead), status, filters, errBox, listBox, moreBox));

  function currentQuery() {
    /** @type {Record<string,string>} */
    const out = {};
    if (search.value.trim()) out.q = search.value.trim();
    if (rot.value) out.state = rot.value;
    if (arch.checked) out.archived = '1';
    if (ttSel.value) out.task_type = ttSel.value;
    return out;
  }
  function syncHash() {
    ctx.replaceHash(buildHash('board', {}, currentQuery()));
  }
  const filtered = () => Boolean(search.value.trim() || rot.value || arch.checked || ttSel.value);

  function updateTaskTypes() {
    const types = [...new Set(rows.map((r) => r.taskType).filter(Boolean))];
    ctx.noteTaskTypes(types);
    if (types.length > 1 || ttSel.value) {
      const all = [...new Set([...types, ...(ttSel.value ? [ttSel.value] : [])])];
      replace(ttSel, [h('option', { value: '' }, S.board.rotationAll), ...all.map((t) => h('option', { value: t }, t))]);
      ttSel.value = f.taskType;
      replace(ttWrap, h('label', { for: 'f-tt' }, S.board.taskType), ttSel);
      ttWrap.removeAttribute('hidden');
    }
  }

  function renderStatus() {
    if (!loaded) {
      status.textContent = firstError ? '' : S.board.loading;
      return;
    }
    if (rows.length !== lastCount) {
      status.textContent = fmt(nextCursor ? S.board.loadedMore : S.board.loaded, { n: rows.length });
      lastCount = rows.length;
    }
  }

  function renderList() {
    renderAbort.abort();
    renderAbort = new AbortController();
    replace(errBox);
    filterErr.textContent = taskErr;
    if (!loaded) {
      if (firstError) replace(listBox, errorBlock(firstError, ctx, () => poller.refreshNow(), 'alert', pollerWait(poller)));
      else replace(listBox, skeleton({ rows: 6 }));
      replace(moreBox);
      renderStatus();
      return;
    }
    container.removeAttribute('aria-busy');
    if (!rows.length) {
      replace(listBox, filtered()
        ? empty({ icon: 'dash', title: S.board.emptyFiltered, action: clearBtn() })
        : empty({ icon: 'dash', title: S.board.emptyTitle, body: S.board.emptyBody }));
      replace(moreBox);
      renderStatus();
      return;
    }
    const live = /** @type {Array<(t:number)=>void>} */ ([]);
    const o = { meIds, meAgentId, now: ctx.now, live };
    const sorted = sortQueues(rows, sortMode);
    const tbl = table({
      caption: S.board.caption, region: S.board.caption, rowHeader: 0,
      columns: [{ label: S.board.colQueue }, { label: S.board.colKey }, { label: S.board.colRotation }, { label: S.board.colNext }, { label: S.board.colMembers, numeric: true, title: S.board.colMembersTitle }, { label: S.board.colPublishers, numeric: true }],
    });
    tbl.addRows(sorted.map((r) => rowCells(r, o)));
    const cards = h('ul', { class: 'board-cards', 'aria-label': S.board.loaded_list });
    const frag = globalThis.document.createDocumentFragment();
    sorted.forEach((r) => frag.appendChild(renderQueueCard(r, o)));
    cards.appendChild(frag);
    replace(listBox, h('div', { class: 'board-table' }, tbl.root), cards);
    // one refresh just after the viewer's own lease ends, so the row never contradicts its badge (same +3 s as the Queue view)
    for (const r of sorted) {
      const w = r.worker;
      if (w.state === 'ASSIGNED' && isOwnAgent(meAgentId, w.assigneeId) && w.leaseExpiresAt !== null && w.leaseExpiresAt + 3000 > ctx.now()) poller.extraAt(ctx.toLocal(w.leaseExpiresAt + 3000));
    }
    ctx.ticker.register((/** @type {number} */ t) => live.forEach((fn) => fn(t)), renderAbort.signal);
    // more / capped
    if (rows.length >= MAX_ROWS) replace(moreBox, h('p', { class: 'muted' }, S.board.capped));
    else if (nextCursor) {
      const b = h('button', { type: 'button', class: 'btn' }, S.board.loadMore);
      b.addEventListener('click', () => loadMore(b));
      replace(moreBox, b, loadErr ? h('p', { class: 'form-error' }, loadErr) : null);
    } else replace(moreBox);
    renderStatus();
  }

  function clearBtn() {
    const b = h('button', { type: 'button', class: 'btn' }, S.board.clearFilters);
    b.addEventListener('click', () => {
      search.value = '';
      rot.value = '';
      arch.checked = false;
      ttSel.value = '';
      f.taskType = '';
      syncHash();
      poller.refreshNow();
    });
    return b;
  }

  function params() {
    return { limit: 50, q: search.value.trim() || undefined, state: rot.value || undefined, task_type: ttSel.value || f.taskType || undefined, include_archived: arch.checked ? 'true' : undefined };
  }

  /** @param {'interactive'|'background'} priority */
  async function fetchFirst(priority) {
    const mePromise = ctx.getMe(ctx.signal).catch(() => null);
    try {
      const { body } = await ctx.api.get('/v1/queues', params(), { signal: ctx.signal, priority });
      const list = readQueueList(body);
      ctx.setContentNotice(list.contentNotice);
      rows = list.items;
      nextCursor = list.nextCursor;
      pages = 1;
      taskErr = '';
      loadErr = '';
      firstError = null;
      const me = await mePromise;
      if (me) {
        meAgentId = new Set([...ownAgentIds(ctx.store.get().session), ...(me.agentId ? [me.agentId] : []), ...me.agents.map((a) => a.agentId)]);
        meIds = new Set(me.memberships.filter((m) => m.active).map((m) => m.queueId));
      }
      const first = !loaded;
      loaded = true;
      updateTaskTypes();
      renderList();
      if (first) ctx.announce(plural(rows.length, S.live.boardLoaded));
    } catch (e) {
      const err = /** @type {any} */ (e);
      if (err && err.kind === 'validation' && err.code === 'invalid_task_type') {
        const allowed = Array.isArray(err.details.allowed) ? err.details.allowed.join(', ') : '';
        taskErr = fmt(S.board.badTaskType, { allowed });
        loaded = true;
        rows = [];
        nextCursor = null;
        renderList();
      } else if (!loaded && err && err.kind) {
        firstError = err;
        renderList();
      }
      throw e;
    }
  }

  /** @param {HTMLElement} btn */
  async function loadMore(btn) {
    btn.setAttribute('disabled', '');
    try {
      const { body } = await ctx.api.get('/v1/queues', { ...params(), cursor: nextCursor }, { signal: ctx.signal, priority: 'interactive' });
      const list = readQueueList(body);
      const seen = new Set(rows.map((r) => r.id));
      rows = rows.concat(list.items.filter((r) => !seen.has(r.id))).slice(0, MAX_ROWS);
      nextCursor = list.nextCursor;
      pages += 1;
      loadErr = '';
      updateTaskTypes();
    } catch (e) {
      const err = /** @type {any} */ (e);
      if (err && err.kind === 'cursor') {
        ctx.announce(S.board.cursorReset);
        pages = 1;
        poller.refreshNow();
        return;
      }
      if (err && err.name === 'AbortError') return;
      loadErr = err && err.kind ? copyFor(err, { countdown: '' }).body : '';
    }
    ctx.freshness.update();
    renderList();
  }

  const poller = ctx.makePoller({
    intervalMs: 60000,
    task: async () => {
      if (pages > 1) return;
      await fetchFirst('background');
    },
  });
  ctx.freshness.show({
    intervalMs: 60000, getStates: () => [poller.state()], pagedPaused: () => pages > 1,
    onRefresh: () => {
      pages = 1;
      poller.refreshNow();
    },
  });

  // --- events
  /** @type {any} */ let debounce = null;
  const reload = () => {
    syncHash();
    pages = 1;
    poller.refreshNow();
  };
  search.addEventListener('input', () => {
    if (debounce) clearTimeout(debounce);
    debounce = setTimeout(reload, 400);
  });
  search.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      if (debounce) clearTimeout(debounce);
      reload();
    }
  });
  rot.addEventListener('change', reload);
  arch.addEventListener('change', reload);
  ttSel.addEventListener('change', () => {
    f.taskType = ttSel.value;
    reload();
  });
  sortSel.addEventListener('change', () => {
    sortMode = sortSel.value;
    renderList();
  });
  renderList();
  poller.start();
  return { unmount() { renderAbort.abort(); if (debounce) clearTimeout(debounce); ctx.freshness.hide(); } };
}
