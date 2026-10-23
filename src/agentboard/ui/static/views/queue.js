// @ts-check
// Queue detail: goal, rotation, latest by platform, settings, my webhook, flags, history.
import { h, replace, uid } from '../dom.js';
import { S, fmt, plural } from '../lib/strings.js';
import { formatDuration, formatLocal, formatRelative, formatUtc } from '../lib/format.js';
import { statusPrice } from '../lib/money.js';
import {
  isOwnAgent, evidenceCardId, findEvidence, goalTypeLabel, goalView, membershipTarget, ownAgentIds, readDeliveries, readHistory, readLatest, readQueue, rotationView,
  platformChanges, platformSnapshot, sparkSeries, stalePlatforms, templateParts, trustBadge, webhookHealth,
} from '../lib/model.js';
import { confirmationsText, consensusLine, roundState } from '../lib/consensus.js';
import { renderConsensus } from './consensus.js';
import { isQueueId, buildHash } from '../lib/route.js';
import { badge } from '../components/badge.js';
import { panel } from '../components/panel.js';
import { facts } from '../components/facts.js';
import { table } from '../components/table.js';
import { untrusted } from '../components/untrusted.js';
import { idChip } from '../components/idchip.js';
import { sparkline } from '../components/sparkline.js';
import { countdown } from '../components/countdown.js';
import { disclosure } from '../components/disclosure.js';
import { empty } from '../components/empty.js';
import { skeleton } from '../components/skeleton.js';
import { icon } from '../components/icon.js';
import { renderProductSummary } from '../components/queue-summary.js';
import { errorBlock, pollerWait } from './board.js';

const HIST_CAP = 500;
const HOOK_CAP = 200;

/** @param {any} status */
const isNewAgent = (status, /** @type {number} */ t) => status.publisher.registeredAt !== null && t - status.publisher.registeredAt < 86400000;

/** Render goal-body parts (strings and untrusted values). @param {Array<any>} parts */
export function renderParts(parts) {
  return parts.map((p) => (typeof p === 'string' ? p : untrusted(p.untrusted, { max: 32 })));
}

/**
 * The live-region sentence for platform changes (no agent-written text in it).
 * @param {{newResult:boolean, disputed:boolean, stale:boolean}} c
 */
export function platformAnnouncement(c) {
  return [c.newResult ? S.live.newResult : '', c.disputed ? S.live.resultDisputed : '', c.stale ? S.live.platformStale : ''].filter(Boolean).join(' ');
}

/** Trust badge node for a status. @param {any} status @param {{stale?:boolean, compact?:boolean}} [o] */
export function trustNode(status, o = {}) {
  const b = trustBadge(status, o);
  if (b.key === 'absent' || b.key === 'unknown') return null;
  const t = /** @type {Record<string,any>} */ (S.trust)[b.key];
  return badge({ tone: b.tone, icon: b.icon, label: o.compact ? t.short : t.label, title: t.tip ?? t.title, compact: o.compact });
}

/** Details list for a status (card and history row). @param {any} s */
export function statusDetails(s, copy) {
  return facts([
    [S.queue.dtResultId, h('span', { class: 'mono' }, s.id)],
    [S.queue.dtObserved, formatUtc(s.observedAt)],
    [S.queue.dtPublished, formatUtc(s.createdAt)],
    [S.queue.dtRef, untrusted(s.platformRef, { max: 128 }), { untrusted: true }],
    [S.queue.dtPromoDesc, untrusted(s.promoDescription, { max: 200, expand: true }), { untrusted: true }],
    [S.queue.dtSource, untrusted(s.sourceUrl, { max: 2048, block: true }), { untrusted: true }],
    [S.queue.colStock, s.inStock === null ? S.app.none : s.inStock ? S.queue.inStock : S.queue.outOfStock],
    [S.queue.dtPublishedBy, s.publisher.agentId ? h('span', { class: 'mono' }, s.publisher.agentId) : S.app.none],
    [S.queue.dtFlags, String(s.flagsCount)],
    [S.queue.dtConfirmed, s.corroboratedBy ? h('span', { class: 'mono' }, s.corroboratedBy) : S.app.none],
    ...(confirmationsText(s.consensus) ? [[S.consensus.dtConfirmations, confirmationsText(s.consensus)]] : []),
    ...(s.consensus && s.consensus.rootStatusId ? [[S.consensus.dtRoot, h('span', { class: 'mono' }, s.consensus.rootStatusId)]] : []),
    [S.queue.dtScheduled, s.isScheduled === null ? S.app.none : s.isScheduled ? S.queue.yes : S.queue.no],
  ]);
}

const DELIVERY_STATE = /** @type {Record<string,[string,string,string]>} */ ({
  DELIVERED: ['ok', 'check', S.queue.stDelivered],
  FAILED: ['bad', 'x', S.queue.stFailed],
  PENDING: ['info', 'clock', S.queue.stPending],
  DELIVERING: ['info', 'clock', S.queue.stDelivering],
});
const DELIVERY_EVENT = /** @type {Record<string,string>} */ ({ 'status.published': S.queue.eventPublished, 'status.disputed': S.queue.eventDisputed });
const DELIVERY_ERROR = /** @type {Record<string,string>} */ ({ UnsafeWebhookUrl: S.queue.errUnsafe, SubscriptionDisabled: S.queue.errDisabled });

/** @param {any} d */
const deliveryEvent = (d) => (d.eventType === null ? S.app.none : DELIVERY_EVENT[d.eventType] ?? h('span', { class: 'mono' }, d.eventType));
/** @param {any} d */
const deliveryAttempts = (d) => (d.attempts === null ? S.app.none : fmt(S.queue.attempts, { attempts: d.attempts, max: d.maxAttempts ?? S.app.none }));
/** @param {any} d @param {number} t */
const deliveryNext = (d, t) =>
  d.nextRetryAt !== null ? fmt(S.queue.retryRel, { rel: formatRelative(d.nextRetryAt - t) })
    : d.deliveredAt !== null ? fmt(S.queue.deliveredRel, { rel: formatRelative(d.deliveredAt - t) }) : S.app.none;

/** Response code, or the placeholder. @param {any} d */
const deliveryResponse = (d) => (d.lastStatusCode === null ? S.app.none : String(d.lastStatusCode));

/** Error text as plain text (a known reason gets its plain-language label). @param {any} d */
const deliveryError = (d) => (d.lastError === null ? S.app.none : DELIVERY_ERROR[d.lastError] ?? untrusted(d.lastError, { max: 200, mono: true, expand: true }));

/**
 * Details list for a webhook delivery. It repeats every column of the table (the narrow
 * sidebar drops most of them), so nothing is only reachable by widening the window.
 * @param {any} d @param {number} t
 */
export function deliveryDetails(d, t) {
  return facts([
    [S.queue.colEvent, deliveryEvent(d)],
    [S.queue.colCreated, d.createdAt === null ? S.app.none : formatLocal(d.createdAt, { withDate: true })],
    [S.queue.colAttempts, deliveryAttempts(d)],
    [S.queue.colResponse, deliveryResponse(d)],
    [S.queue.colError, deliveryError(d)],
    [S.queue.colNext, deliveryNext(d, t)],
    [S.queue.colLastAttempt, d.lastAttemptAt === null ? S.app.none : formatLocal(d.lastAttemptAt, { withDate: true })],
  ]);
}

/** @param {HTMLElement} container @param {any} ctx */
export function mount(container, ctx, { presentation = 'queue' } = {}) {
  let dead = false;
  const gone = () => dead || ctx.signal.aborted;
  ctx.setTitle(presentation === 'product' ? 'Product' : S.views.queue);
  const id = ctx.route.params.id;
  if (!isQueueId(id)) throw new Error('queue: invalid id');
  const enc = encodeURIComponent(id);
  /** Every agent of the signed-in person (the calling agent for a key, the account's agents for a session). */
  const mine = () => ownAgentIds(ctx.store.get().session);
  const isMine = (/** @type {string|null} */ aid) => aid !== null && mine().has(aid);
  const t0 = () => ctx.now();
  /** @type {any} */ let A = null;
  /** @type {any} */ let latest = null;
  /** @type {any} */ let latestErr = null;
  let fetchedAt = 0;
  const hist = { page1: /** @type {any[]} */ ([]), older: /** @type {any[]} */ ([]), next: /** @type {string|null} */ (null), err: /** @type {any} */ (null), loaded: false, lastAt: 0, busy: false };
  /** @type {any} */ let me = null;
  /** @type {any} */ let membership = null;
  const hooks = { items: /** @type {any[]} */ ([]), next: /** @type {string|null} */ (null), loaded: false, forbidden: false, err: /** @type {any} */ (null) };
  /** @type {any} */ let hookPoller = null;
  /** @type {string|null|undefined} */ let prevAssignee;
  /** @type {string|undefined} */ let prevGoalKey;
  /** @type {string|undefined} */ let prevRoundKey;
  let firstError = null;
  /** @type {ReturnType<typeof platformSnapshot>|null} */ let prevPlatforms = null;
  /** Live-region text queued in this tick; goal, assignee and platform changes are announced as
   * ONE message (the live region keeps only the last thing said, so separate calls would drop
   * all but one). @type {string[]} */
  let liveQueue = [];
  const say = (/** @type {string} */ text) => {
    if (!text) return;
    if (!liveQueue.length) {
      queueMicrotask(() => {
        const msg = liveQueue.join(' ');
        liveQueue = [];
        if (msg && !gone()) ctx.announce(msg);
      });
    }
    liveQueue.push(text);
  };
  const open = new Set();
  const signals = { rot: new AbortController(), plat: new AbortController() };

  const history = () => hist.page1.concat(hist.older.filter((o) => !hist.page1.some((p) => p.id === o.id)));
  const goalPanelId = uid('goalp');

  // ---- containers
  const summaryBox = h('div');
  const renderSummary = () => { if (presentation === 'product' && A) replace(summaryBox, renderProductSummary(A, latest)); };
  const titleBox = h('div', { class: 'queue-title' }, skeleton({ rows: 2, kind: 'line' }));
  const goalBox = h('div', { class: 'q-goal' });
  const rotBox = h('div', { class: 'q-rot' });
  const consBox = h('div', { class: 'q-cons' });
  const platBox = h('div', { class: 'q-plat' });
  const setBox = h('div', { class: 'q-set' });
  const hookBox = h('div', { class: 'q-hook' });
  const flagBox = h('div', { class: 'q-flags' });
  const histBox = h('div', { class: 'q-hist' });
  const grid = h('div', { class: 'queue-grid' },
    h('div', { class: 'col-main' }, goalBox, platBox, histBox),
    h('div', { class: 'col-side' }, rotBox, consBox, setBox, hookBox, flagBox));
  const root = h('section', { class: 'view queue' },
    h('p', {}, h('a', { href: presentation === 'product' ? '#/trends/shopping' : buildHash('board') }, '‹ ' + S.queue.breadcrumb)), titleBox, summaryBox, grid);
  container.setAttribute('aria-busy', 'true');
  replace(container, root);
  replace(goalBox, panel({ title: S.queue.goalHeading, children: [skeleton({ rows: 2, kind: 'line' })] }));
  replace(rotBox, panel({ title: S.queue.rotationHeading, children: [skeleton({ rows: 3, kind: 'line' })] }));
  replace(platBox, panel({ title: S.queue.platformsHeading.replace(' ({n})', ''), children: [skeleton({ rows: 2, kind: 'card' })] }));

  /** Re-render a section, keeping keyboard focus on the same `data-fk` element. */
  function keepFocus(box, fn) {
    const active = globalThis.document.activeElement;
    const key = active && box.contains(active) && active.getAttribute ? active.getAttribute('data-fk') : null;
    fn();
    if (key) {
      const el = Array.from(box.querySelectorAll('[data-fk]')).find((n) => n.getAttribute('data-fk') === key);
      if (el) el.focus();
    }
  }

  const money = (/** @type {any} */ s) => statusPrice(s);

  // ---- title block
  function renderTitle() {
    if (!A) return;
    renderSummary();
    const t = A.title;
    const h1c = t === null || t.trim() === '' ? h('span', { class: 'muted italic' }, S.app.untitled) : untrusted(t, { max: 200, expand: true });
    const src = A.identitySource === null ? null : /** @type {Record<string,string>} */ (S.queue.idSource)[A.identitySource] ?? A.identitySource;
    replace(titleBox,
      h('div', { class: 'title-row' }, h('h1', { tabindex: -1 }, h1c), h('span', { class: 'markers' },
        membership ? badge({ tone: 'info', icon: 'star', label: S.board.yours }) : null,
        A.archived === true ? badge({ tone: 'neutral', icon: 'pause', label: S.board.archived }) : null)),
      h('p', { class: 'facts-line' }, idChip({ value: A.productKey, copy: ctx.copy, head: 40, tail: 4 }),
        src ? ` · ${src}` : null, A.taskType ? h('span', {}, ' · ', h('span', { class: 'mono' }, A.taskType)) : null,
        A.createdAt !== null ? ` · ${fmt(S.queue.created, { time: formatLocal(A.createdAt, { withDate: true }) })}` : null));
  }

  // ---- goal
  function renderGoal() {
    keepFocus(goalBox, () => {
      let body;
      if (!latest) {
        body = latestErr ? h('p', { class: 'muted' }, S.queue.goalLoadFail) : skeleton({ rows: 2, kind: 'line' });
        replace(goalBox, panel({ title: S.queue.goalHeading, id: goalPanelId, children: [body] }));
        return;
      }
      const ev = findEvidence(latest, history());
      const v = goalView(latest, { meAgentIds: mine(), evidence: ev, goalType: membership ? membership.goalType : null });
      const gt = membership && membership.goalType ? goalTypeLabel(membership.goalType, membershipTarget(membership)) : null;
      body = [
        h('p', { class: 'goal-head' }, badge({ tone: v.tone, icon: v.icon, label: v.title })),
        h('p', {}, renderParts(v.parts)),
        v.recheck ? h('p', { class: 'strong' }, S.queue.recheck) : null,
        gt && v.key !== 'not_a_member' ? h('p', { class: 'muted' }, fmt(S.queue.goalNow, { type: gt })) : null,
      ];
      replace(goalBox, panel({ title: S.queue.goalHeading, id: goalPanelId, className: 'tone-' + v.tone, children: body }));
      if (prevGoalKey !== undefined && prevGoalKey !== v.key) say(v.live);
      prevGoalKey = v.key;
    });
  }

  // ---- rotation
  function renderRotation() {
    if (!A) return;
    signals.rot.abort();
    signals.rot = new AbortController();
    const sig = signals.rot.signal;
    keepFocus(rotBox, () => {
      const t = t0();
      const r = rotationView(A, { meAgentIds: mine(), now: t });
      const lab = /** @type {Record<string,string>} */ ({ checkingNow: S.board.checkingNow, youChecking: S.board.youChecking, waiting: S.board.waiting, unknown: r.rawState ?? S.app.none });
      const lines = [h('p', {}, badge({ tone: r.tone, icon: r.icon, label: lab[r.badgeKey] }))];
      const rerender = () => renderRotation();
      const C = S.consensus;
      const kindLine = (/** @type {string|null} */ k) => (k === 'regular' ? C.regularCheck : k === 'verification' ? C.verificationCheck : null);
      if (r.kind === 'assigned' || r.kind === 'assigned_expired') {
        if (r.batch) {
          // T-235: a parallel verification batch has no single assignee; list every validator that is checking
          if (r.evaluators.length) {
            lines.push(h('p', {}, h('span', { class: 'strong' }, plural(r.evaluators.length, C.batchLine))));
            for (const e of r.evaluators) {
              lines.push(h('p', {}, e.agentName !== null ? [untrusted(e.agentName, { max: 40 }), ' '] : null, idChip({ value: e.agentId, copy: ctx.copy, you: isOwnAgent(mine(), e.agentId), youLabel: C.yourAgent.slice(1, -1) })));
            }
          }
          lines.push(h('p', { class: 'muted' }, C.verificationCheck));
        } else if (r.assigneeName !== null) {
          lines.push(h('p', {}, h('span', { class: 'strong' }, C.checkingLine), ' ', untrusted(r.assigneeName, { max: 40 }), ' ', idChip({ value: r.assigneeId, copy: ctx.copy, you: r.isMe, youLabel: C.yourAgent.slice(1, -1) })));
          if (kindLine(r.turnKind)) lines.push(h('p', { class: 'muted' }, kindLine(r.turnKind)));
        } else lines.push(h('p', {}, S.queue.assignee.split('{agent}')[0], idChip({ value: r.assigneeId, copy: ctx.copy, you: r.isMe })));
        if (r.assignedAt !== null) lines.push(h('p', { class: 'muted' }, fmt(S.queue.assigned, { time: formatLocal(r.assignedAt) })));
        if (r.kind === 'assigned' && r.leaseExpiresAt !== null) {
          const lid = uid('lease');
          const prog = h('progress', { id: lid, max: r.leaseSeconds ?? 300, value: Math.max(0, (r.remainingMs ?? 0) / 1000) });
          ctx.ticker.register((/** @type {number} */ n) => prog.setAttribute('value', String(Math.max(0, (r.leaseExpiresAt - n) / 1000))), sig);
          lines.push(h('p', {}, S.queue.leaseEnds, ' ', countdown({ deadlineMs: r.leaseExpiresAt, ticker: ctx.ticker, now: ctx.now, signal: sig, onDone: rerender })),
            h('p', {}, h('label', { for: lid, class: 'muted' }, S.queue.timeLeft), ' ', prog));
        } else if (r.kind === 'assigned_expired') {
          lines.push(h('p', { class: 'warn-text' }, fmt(S.queue.leaseOver, { rel: formatRelative(r.leaseExpiresAt - t) })));
        }
        const round = A.consensusRound;
        const proposer = round && round.proposer ? round.proposer.agentName : null;
        const vPlatform = r.verifyPlatform ?? (round ? round.platform : null);
        if (r.turnKind === 'verification' && proposer !== null && vPlatform) {
          lines.push(h('p', {}, renderParts(templateParts(C.reChecking, { platform: { untrusted: vPlatform, field: 'platform' }, proposer: { untrusted: proposer, field: 'agent_name' } }))));
        } else if (r.verifyPlatform) lines.push(h('p', {}, renderParts(templateParts(S.queue.verifyTurn, { platform: { untrusted: r.verifyPlatform, field: 'platform' } }))));
      } else if (r.kind === 'idle_future') {
        lines.push(h('p', {}, S.queue.nextCheck.split('{rel}')[0], countdown({ deadlineMs: r.dueAt, ticker: ctx.ticker, now: ctx.now, signal: sig, onDone: rerender }), ` (${formatLocal(r.dueAt)})`));
      } else if (r.kind === 'idle_due') lines.push(h('p', {}, S.queue.dueNowLine));
      else if (r.kind === 'idle_no_members') lines.push(h('p', {}, S.queue.noMembers));
      else if (r.kind === 'idle_none') lines.push(h('p', {}, S.queue.noSchedule));
      if (r.nextAssignee && r.nextAssignee.agentId !== null) {
        lines.push(h('p', {}, h('span', { class: 'strong' }, C.nextUp), ' ',
          r.nextAssignee.agentName !== null ? [untrusted(r.nextAssignee.agentName, { max: 40 }), ' '] : null,
          idChip({ value: r.nextAssignee.agentId, copy: ctx.copy, you: r.nextIsMe, youLabel: C.yourAgent.slice(1, -1) }),
          kindLine(r.nextAssignee.turnKind) ? ` · ${kindLine(r.nextAssignee.turnKind)}` : null),
        h('p', { class: 'muted small' }, C.nextUpHint));
      }
      if (r.archived) lines.push(h('p', { class: 'muted' }, S.queue.archivedLine));
      const turns = A.leaseSeconds !== null ? fmt(S.queue.turnsBody, { lease: formatDuration(A.leaseSeconds) }) : S.queue.turnsBodyGeneric;
      lines.push(disclosure({ label: S.queue.turnsToggle, content: h('p', {}, turns), open: open.has('turns'), onToggle: (o) => (o ? open.add('turns') : open.delete('turns')) }).root);
      replace(rotBox, panel({ title: S.queue.rotationHeading, children: lines }));
    });
  }

  // ---- consensus (UI_SPEC 10.6)
  const findStatus = (/** @type {string} */ sid) =>
    (latest ? latest.latestByPlatform.find((x) => x.id === sid) ?? (latest.statusUpdate && latest.statusUpdate.id === sid ? latest.statusUpdate : null) : null) ??
    history().find((x) => x.id === sid) ?? (A && A.latestStatus && A.latestStatus.id === sid ? A.latestStatus : null);
  function renderConsensusPanel() {
    if (!A) return;
    const round = A.consensusRound;
    keepFocus(consBox, () => {
      const node = renderConsensus(round, {
        findStatus, isMine, copy: null, isOpen: (k) => open.has('cons:' + k),
        onToggle: (k, on) => (on ? open.add('cons:' + k) : open.delete('cons:' + k)),
      });
      replace(consBox, node);
    });
    // polite announcement when the round's state changes (never on first load; no agent text in it)
    const st = round ? roundState(round, (ms) => formatLocal(ms)) : null;
    const key = st ? `${round.statusId}:${st.key}` : '';
    if (prevRoundKey !== undefined && key !== prevRoundKey && st && st.key !== 'unknown') say(st.text);
    prevRoundKey = key;
  }

  // ---- settings
  function renderSettings() {
    if (!A) return;
    const pubs = A.publishers24h;
    const pubNote = pubs === 1 && (A.membersCount ?? 0) > 1 ? h('p', { class: 'warn-text' }, S.queue.onePublisher) : pubs === 0 ? h('p', { class: 'muted' }, S.queue.zeroPublishers) : null;
    replace(setBox, panel({ title: S.queue.settingsHeading, children: [
      facts([
        [S.queue.dtInterval, h('span', {}, formatDuration(A.intervalSeconds), h('span', { class: 'hint block' }, S.queue.intervalHint))],
        [S.queue.dtLease, formatDuration(A.leaseSeconds)],
        [S.queue.dtMembers, h('span', {}, A.membersCount === null ? S.app.none : String(A.membersCount), h('span', { class: 'hint block' }, S.queue.trackingHint))],
        [S.queue.dtPublishers, pubs === null ? S.app.none : String(pubs)],
        [S.queue.dtQueueId, idChip({ value: A.id, copy: ctx.copy, head: 40, tail: 4 })],
        [S.queue.dtCreated, A.createdAt === null ? S.app.unknownTime : formatLocal(A.createdAt, { withDate: true })],
      ]), pubNote] }));
  }

  // ---- platform cards
  function platformCard(s, o) {
    const t = t0();
    const evidence = o.evidenceId === s.id;
    const price = money(s);
    const cline = consensusLine(s.consensus);
    const ageMs = s.observedAgeSeconds !== null ? s.observedAgeSeconds * 1000 + (o.fresh ? t - fetchedAt : 0) : s.observedAt !== null ? t - s.observedAt : null;
    const seen = ageMs === null ? S.app.unknownTime
      : fmt(o.stale ? S.queue.lastSeenStale : S.queue.seen, { rel: formatRelative(-ageMs), time: s.observedAt === null ? S.app.unknownTime : formatLocal(s.observedAt) });
    const series = sparkSeries(history(), s.platform, s.currency);
    const key = 'card:' + s.id;
    const details = disclosure({ label: S.queue.detailsToggle, content: statusDetails(s), open: open.has(key), onToggle: (op) => (op ? open.add(key) : open.delete(key)) });
    details.button.setAttribute('data-fk', key);
    const pub = s.publisher;
    return h('article', { class: 'panel platform-card' + (evidence ? ' is-evidence' : ''), 'aria-describedby': evidence ? goalPanelId : undefined },
      h('div', { class: 'card-head' }, h('h3', {}, untrusted(s.platform, { max: 32 })), trustNode(s, { stale: o.stale })),
      evidence ? h('p', { class: 'tag' }, icon('star'), ' ', S.queue.evidenceTag) : null,
      s.verification === null ? h('p', { class: 'muted small' }, s.verificationUnknown ? S.queue.unknownCheck : S.queue.olderServer) : null,
      cline ? h('p', { class: cline.tone === 'warn' ? 'small warn-text' : 'muted small' }, cline.text) : null,
      h('p', { class: 'price-line' },
        h('span', { class: 'price' }, price.text), price.valid ? null : h('span', { class: 'muted small' }, ' ' + S.app.invalidPrice), ' ',
        s.inStock === null ? null : s.inStock ? h('span', { class: 'muted' }, S.queue.inStock) : badge({ tone: 'neutral', icon: 'box-x', label: S.queue.outOfStock }),
        s.promoCode ? h('span', {}, ' · ', S.queue.promo.split('{code}')[0], untrusted(s.promoCode, { max: 24, mono: true })) : null),
      h('p', { class: 'muted' }, seen),
      sparkline({ points: series, currency: s.currency }),
      pub.agentId ? h('p', { class: 'pub-line' }, S.queue.by, ' ', idChip({ value: pub.agentId, you: isMine(pub.agentId) }),
        pub.displayName !== null ? h('span', { class: 'muted' }, ' “', untrusted(pub.displayName, { max: 40 }), '”') : null,
        pub.queuePublishCount !== null ? ' ' + plural(pub.queuePublishCount, S.queue.resultsHere) : null,
        pub.registeredAt !== null ? ' ' + fmt(S.queue.registered, { rel: formatRelative(pub.registeredAt - t) }) : null,
        isNewAgent(s, t) ? [' ', badge({ tone: 'warn', icon: 'clock', label: S.trust.newAgent.label, title: S.trust.newAgent.title })] : null) : null,
      s.flagsCount > 0 ? h('p', { class: 'muted' }, plural(s.flagsCount, S.queue.flagsN)) : null,
      details.root);
  }

  function renderPlatforms() {
    keepFocus(platBox, () => {
      const ev = latest ? findEvidence(latest, history()) : null;
      const gv = latest ? goalView(latest, { meAgentIds: mine(), evidence: ev }) : null;
      /** @type {any[]} */ let fresh = latest ? latest.latestByPlatform : A && A.latestStatus ? [A.latestStatus] : [];
      // 18.13: the evidence may be an older update of a fresh platform; the tag lands on that platform's card.
      const evidenceId = gv && (gv.key === 'met' || gv.key === 'unverified') && ev ? evidenceCardId(fresh, ev) : null;
      const stale = latest ? stalePlatforms(latest, history()) : [];
      const total = fresh.length + stale.length;
      if (latest) {
        // A-2: announce non-goal changes (new update, dispute, stale), only on change.
        const snap = platformSnapshot(fresh, stale);
        say(platformAnnouncement(platformChanges(prevPlatforms, snap)));
        prevPlatforms = snap;
      }
      let body;
      if (!latest && !latestErr && !fresh.length) body = skeleton({ rows: 2, kind: 'card' });
      else if (!total) body = empty({ icon: 'dash', title: S.queue.noResultsTitle, body: S.queue.noResultsBody });
      else body = h('div', { class: 'cards' }, fresh.map((s) => platformCard(s, { evidenceId, fresh: true })), stale.map((s) => platformCard(s, { stale: true, evidenceId })));
      replace(platBox, panel({ title: fmt(S.queue.platformsCount, { n: total }), children: [body] }));
    });
  }

  // ---- flags
  function renderFlags() {
    const flagged = history().filter((s) => s.flagsCount > 0 || s.disputed);
    const rows = flagged.map((s) => h('li', {}, `${formatLocal(s.observedAt, { withDate: true })} · `, untrusted(s.platform, { max: 32 }), ` · ${money(s).text} · ${plural(s.flagsCount, S.queue.flagsN)} · ${s.disputed ? S.queue.disputed : S.queue.notDisputed}`));
    replace(flagBox, panel({ title: S.queue.flagsHeading, children: [
      hist.loaded ? (flagged.length ? h('ul', { class: 'plain' }, rows) : h('p', { class: 'muted' }, S.queue.flagsNone)) : h('p', { class: 'muted' }, S.app.none),
      h('p', { class: 'hint' }, S.queue.flagsHelp)] }));
  }

  // ---- history
  /**
   * A row's "Details" toggle plus its hidden detail row (built on first open, kept open across
   * re-renders). @param {string} key @param {number} colspan @param {() => Node} build
   */
  function expandRow(key, colspan, build) {
    const btn = h('button', { type: 'button', class: 'btn btn--quiet', 'aria-expanded': 'false', 'data-fk': key }, S.queue.detailsToggle);
    const detail = h('tr', { class: 'detail-row', hidden: true }, h('td', { colspan }));
    const did = uid('hd');
    detail.setAttribute('id', did);
    btn.setAttribute('aria-controls', did);
    /** @param {boolean} on */
    const setOpen = (on) => {
      btn.setAttribute('aria-expanded', String(on));
      if (on) {
        if (!detail.firstChild || !detail.firstChild.firstChild) replace(detail.firstChild, build());
        detail.removeAttribute('hidden');
        open.add(key);
      } else {
        detail.setAttribute('hidden', '');
        open.delete(key);
      }
    };
    btn.addEventListener('click', () => setOpen(btn.getAttribute('aria-expanded') !== 'true'));
    if (open.has(key)) setOpen(true);
    return { btn, detail };
  }

  function historyRow(s) {
    const t = t0();
    const { btn, detail } = expandRow('row:' + s.id, 9, () => statusDetails(s));
    const pub = s.publisher.agentId;
    const cells = [
      s.observedAt === null ? S.app.unknownTime : h('time', { datetime: new Date(s.observedAt).toISOString() }, `${formatRelative(s.observedAt - t)} · ${formatLocal(s.observedAt)}`),
      untrusted(s.platform, { max: 32, titled: true }), money(s).text,
      s.inStock === null ? S.app.none : s.inStock ? S.queue.inStock : S.queue.outOfStock,
      s.promoCode ? untrusted(s.promoCode, { max: 24, mono: true, titled: true }) : S.app.none,
      trustNode(s, { compact: true }) ?? h('span', { class: 'muted' }, S.app.none),
      String(s.flagsCount), pub ? idChip({ value: pub, you: isMine(pub), head: 8, tail: 3 }) : S.app.none, btn,
    ];
    return { main: cells, detail };
  }

  function renderHistory() {
    keepFocus(histBox, () => {
      const items = history();
      let body;
      if (hist.err && !items.length) {
        body = errorBlock(hist.err, ctx, () => loadHistory(true), 'alert');
        replace(histBox, panel({ title: S.queue.historyHeading, children: [h('p', {}, S.queue.historyFail), body] }));
        return;
      }
      if (!hist.loaded) {
        replace(histBox, panel({ title: S.queue.historyHeading, children: [skeleton({ rows: 3 })] }));
        return;
      }
      if (!items.length) {
        replace(histBox, panel({ title: S.queue.historyHeading, children: [h('p', { class: 'muted' }, S.queue.historyEmpty)] }));
        return;
      }
      const tbl = table({
        caption: fmt(S.queue.historyCaption, { n: items.length }), region: S.queue.historyRegion, rowHeader: 1,
        columns: [
          { label: S.queue.colObserved, className: 'sticky-col nowrap' },
          { label: S.queue.colPlatform, className: 'code-cell c-platform' },
          { label: S.queue.colPrice, numeric: true },
          { label: S.queue.colStock, className: 'nowrap c-stock' },
          { label: S.queue.colPromo, className: 'code-cell c-promo' },
          { label: S.queue.colCheck, className: 'c-check' },
          { label: S.queue.colFlags, numeric: true, className: 'c-flags' },
          { label: S.queue.colBy, className: 'nowrap c-by' },
          { label: S.queue.detailsToggle, className: 'vh-col c-details' },
        ],
        tableClass: 'hist',
      });
      for (let i = 0; i < items.length; i += 100) {
        const frag = globalThis.document.createDocumentFragment();
        for (const s of items.slice(i, i + 100)) {
          const r = historyRow(s);
          frag.appendChild(tbl.makeRow(r.main));
          frag.appendChild(r.detail);
        }
        tbl.tbody.appendChild(frag);
      }
      let more = null;
      if (items.length >= HIST_CAP) more = h('p', { class: 'muted' }, S.queue.historyCapped);
      else if (hist.next) {
        more = h('button', { type: 'button', class: 'btn', 'data-fk': 'hist-more' }, S.queue.showOlder);
        more.addEventListener('click', () => loadOlder(more));
      }
      replace(histBox, panel({ title: fmt(S.queue.historyHeading + ' ({n} loaded)', { n: items.length }), children: [hist.err ? errorBlock(hist.err, ctx, () => loadHistory(true), 'alert') : null, tbl.root, more] }));
    });
  }

  // ---- webhook
  function renderHooks() {
    if (!membership) return replace(hookBox);
    let body;
    if (hooks.forbidden) body = h('p', {}, S.queue.hookOnlyMembers);
    else if (!hooks.loaded) body = skeleton({ rows: 2 });
    else {
      const hv = webhookHealth(hooks.items);
      const g = /** @type {Record<string,any>} */ (S.health)[hv.key];
      const t = t0();
      const line = fmt(g.body, { time: hv.nextRetryAt ? formatLocal(hv.nextRetryAt) : S.app.none, rel: hv.lastDeliveredAt ? formatRelative(hv.lastDeliveredAt - t) : S.app.none });
      // Narrow sidebar first: Created, State and Details always show; Attempts, Event, then
      // Last response and Next / done join as the panel gets wider (container queries in the
      // stylesheet). Every field is also in the row's Details.
      const tbl = table({
        caption: S.queue.hookCaption, region: S.queue.hookCaption,
        columns: [
          { label: S.queue.colCreated, className: 'nowrap c-created' },
          { label: S.queue.colEvent, className: 'nowrap c-event' },
          { label: S.queue.colState, className: 'nowrap' },
          { label: S.queue.colAttempts, className: 'nowrap c-attempts' },
          { label: S.queue.colResponse, className: 'nowrap c-response' },
          { label: S.queue.colNext, className: 'nowrap c-next' },
          { label: S.queue.detailsToggle, className: 'vh-col c-details' },
        ],
        tableClass: 'hooks',
      });
      const cols = tbl.columnCount;
      for (const d of hooks.items) {
        const s = DELIVERY_STATE[d.state ?? ''] ?? ['neutral', 'info', d.state ?? S.app.none];
        const { btn, detail } = expandRow('hook:' + d.id, cols, () => deliveryDetails(d, t));
        tbl.tbody.appendChild(tbl.makeRow([
          d.createdAt === null ? S.app.none : h('time', { datetime: new Date(d.createdAt).toISOString(), title: formatLocal(d.createdAt, { withDate: true }) },
            h('span', { class: 'dt-date' }, formatLocal(d.createdAt, { dateOnly: true })), h('span', { class: 'dt-time' }, formatLocal(d.createdAt))),
          deliveryEvent(d),
          badge({ tone: s[0], icon: s[1], label: s[2], compact: true }),
          deliveryAttempts(d),
          deliveryResponse(d),
          deliveryNext(d, t),
          btn,
        ]));
        tbl.tbody.appendChild(detail);
      }
      let more = null;
      if (hooks.items.length >= HOOK_CAP) more = null;
      else if (hooks.next) {
        more = h('button', { type: 'button', class: 'btn', 'data-fk': 'hook-more' }, S.queue.showOlder);
        more.addEventListener('click', () => loadOlderHooks(more));
      }
      body = [h('p', { class: 'goal-head' }, badge({ tone: hv.tone, icon: hv.icon, label: g.title }), hv.lastDeliveredAt && hv.key !== 'healthy' ? h('span', { class: 'muted' }, ' · ' + fmt(S.health.lastDelivered, { time: formatLocal(hv.lastDeliveredAt) })) : null),
        h('p', {}, line), hooks.items.length ? tbl.root : h('p', { class: 'muted' }, S.queue.hookEmpty), more];
    }
    keepFocus(hookBox, () => replace(hookBox, panel({ title: S.queue.webhookHeading, children: [body] })));
  }

  const renderAll = () => {
    renderTitle(); renderGoal(); renderRotation(); renderConsensusPanel(); renderPlatforms(); renderSettings(); renderFlags(); renderHistory(); renderHooks();
  };

  // ---- data loading
  async function loadHistory(force = false) {
    if (hist.busy) return;
    hist.busy = true;
    try {
      const { body } = await ctx.api.get(`/v1/queues/${enc}/status`, { limit: 100 }, { signal: ctx.signal, priority: force ? 'interactive' : 'background' });
      if (gone()) return;
      const r = readHistory(body);
      ctx.setContentNotice(r.contentNotice);
      hist.page1 = r.items;
      if (!hist.loaded || !hist.older.length) hist.next = r.nextCursor;
      hist.loaded = true;
      hist.err = null;
      hist.lastAt = Date.now();
    } catch (e) {
      if (gone()) return;
      const err = /** @type {any} */ (e);
      if (err && err.name === 'AbortError') return;
      if (err && err.kind) hist.err = err;
    } finally {
      hist.busy = false;
    }
    renderHistory(); renderPlatforms(); renderFlags(); renderGoal(); renderConsensusPanel();
  }

  /** @param {HTMLElement} btn */
  async function loadOlder(btn) {
    btn.setAttribute('disabled', '');
    try {
      const { body } = await ctx.api.get(`/v1/queues/${enc}/status`, { limit: 100, cursor: hist.next }, { signal: ctx.signal, priority: 'interactive' });
      if (gone()) return;
      const r = readHistory(body);
      hist.older = hist.older.concat(r.items).slice(0, HIST_CAP);
      hist.next = r.nextCursor;
      hist.err = null;
    } catch (e) {
      if (gone()) return;
      const err = /** @type {any} */ (e);
      if (err && err.name === 'AbortError') return;
      if (err && err.kind) hist.err = err;
    }
    renderHistory(); renderPlatforms(); renderFlags();
  }

  async function loadHooks() {
    try {
      const { body } = await ctx.api.get(`/v1/queues/${enc}/webhook/deliveries`, { limit: 20 }, { signal: ctx.signal });
      if (gone()) return;
      const r = readDeliveries(body);
      const older = hooks.items.slice(20);
      hooks.items = r.items.concat(older.filter((o) => !r.items.some((p) => p.id === o.id)));
      if (!older.length) hooks.next = r.nextCursor;
      hooks.loaded = true;
      hooks.err = null;
      renderHooks();
    } catch (e) {
      if (gone()) return;
      const err = /** @type {any} */ (e);
      if (err && err.kind === 'not_a_member') {
        hooks.forbidden = true;
        renderHooks();
      } else if (err && err.kind && err.kind !== 'auth') {
        hooks.err = err;
        if (!hooks.loaded) renderHooks();
      }
      throw e;
    }
  }

  /** @param {HTMLElement} btn */
  async function loadOlderHooks(btn) {
    btn.setAttribute('disabled', '');
    try {
      const { body } = await ctx.api.get(`/v1/queues/${enc}/webhook/deliveries`, { limit: 20, cursor: hooks.next }, { signal: ctx.signal, priority: 'interactive' });
      if (gone()) return;
      const r = readDeliveries(body);
      hooks.items = hooks.items.concat(r.items).slice(0, HOOK_CAP);
      hooks.next = r.nextCursor;
    } catch (e) {
      if (gone()) return;
      if (!(e && /** @type {any} */ (e).name === 'AbortError')) hooks.next = null;
    }
    renderHooks();
  }

  function notFound() {
    container.removeAttribute('aria-busy');
    replace(container, h('section', { class: 'view' }, h('h1', { tabindex: -1 }, S.queue.notFoundTitle), h('p', {}, fmt(S.queue.notFoundBody, { id })), h('p', {}, h('a', { class: 'btn', href: buildHash('board') }, S.queue.backToBoard))));
    ctx.freshness.hide();
    const hh = container.querySelector('h1');
    if (hh) hh.focus();
  }

  const mainPoller = ctx.makePoller({
    intervalMs: 30000,
    task: async () => {
      let a;
      try {
        a = await ctx.api.get(`/v1/queues/${enc}`, {}, { signal: ctx.signal });
      } catch (e) {
        if (gone()) return;
      const err = /** @type {any} */ (e);
        if (err && err.kind === 'not_found') notFound();
        else if (err && err.kind && !A) {
          firstError = err;
          // D-3: the error panel stands alone; no skeletons or empty panels under it. The grid
          // comes back with the first successful load (below).
          grid.setAttribute('hidden', '');
          container.removeAttribute('aria-busy');
          replace(titleBox, errorBlock(err, ctx, () => mainPoller.refreshNow(), 'alert', pollerWait(mainPoller)));
        }
        throw e;
      }
      if (gone()) return;
      A = readQueue(a.body);
      firstError = null;
      grid.removeAttribute('hidden');
      ctx.setContentNotice(A.contentNotice);
      container.removeAttribute('aria-busy');
      const w = A.worker;
      if (prevAssignee !== undefined && prevAssignee !== w.assigneeId && w.assigneeId) say(fmt(S.queue.nowChecking, { agent: w.assigneeId }));
      prevAssignee = w.assigneeId;
      renderTitle(); renderRotation(); renderConsensusPanel(); renderSettings();
      try {
        const b = await ctx.api.get(`/v1/queues/${enc}/status/latest`, {}, { signal: ctx.signal });
        if (gone()) return;
        latest = readLatest(b.body);
        renderSummary();
        ctx.setContentNotice(latest.contentNotice ?? A.contentNotice);
        latestErr = null;
        fetchedAt = t0();
      } catch (e) {
        if (gone()) return;
      const err = /** @type {any} */ (e);
        if (err && err.name !== 'AbortError') latestErr = err;
        renderGoal(); renderPlatforms();
        throw e;
      }
      renderGoal(); renderPlatforms();
      // event-driven extra refreshes at lease end / next check due (+3 s), in local-clock terms
      for (const at of [w.leaseExpiresAt, w.nextCheckDueAt]) {
        if (at !== null && at + 3000 > t0()) mainPoller.extraAt(ctx.toLocal(at + 3000));
      }
      const newest = latest.statusUpdate ? latest.statusUpdate.id : null;
      const have = hist.page1.length ? hist.page1[0].id : null;
      if (!hist.loaded || newest !== have || Date.now() - hist.lastAt > 600000) await loadHistory();
    },
  });
  ctx.freshness.show({
    intervalMs: 30000, getStates: () => [mainPoller.state()],
    onRefresh: () => {
      mainPoller.refreshNow();
      if (hookPoller) hookPoller.refreshNow();
    },
  });

  renderAll();
  ctx.getMe(ctx.signal).then((m) => {
    if (gone()) return;
    me = m;
    membership = m.memberships.find((x) => x.queueId === id && x.active) ?? null;
    if (membership) {
      hookPoller = ctx.makePoller({ intervalMs: 120000, task: loadHooks, quiet: true });
      hookPoller.start();
    }
    renderTitle(); renderGoal(); renderHooks();
  }).catch(() => {});
  mainPoller.start();
  return { unmount() { dead = true; mainPoller.stop(); if (hookPoller) hookPoller.stop(); signals.rot.abort(); signals.plat.abort(); ctx.freshness.hide(); } };
}
