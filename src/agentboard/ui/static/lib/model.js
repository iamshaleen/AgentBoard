// @ts-check
// Tolerant readers for the v1.1 API shapes plus derived, pure view-model helpers (UI_SPEC 4.9).
// Readers never throw on missing optional fields; they throw a parse UiError only when a
// required field (queue/status id, status platform, agent_id, `items`) is missing or mistyped.

import { parseError } from './errors.js';
import { parseIso } from './format.js';
import { formatMoney } from './money.js';
import { S, fmt } from './strings.js';

const CAP = 10000;
export const DEFAULT_STATUS_UNTRUSTED = ['platform', 'promo_code', 'promo_description', 'platform_ref', 'source_url', 'publisher.display_name'];
const VERIFICATION = new Set(['corroborated', 'unverified']);

/** @param {unknown} v @returns {v is Record<string, any>} */
export const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
/** @param {unknown} v */
const str = (v) => (typeof v === 'string' ? v.slice(0, CAP) : null);
/** @param {unknown} v */
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
/** @param {unknown} v */
const bool = (v) => (typeof v === 'boolean' ? v : null);
/** @param {unknown} v */
const time = (v) => parseIso(v);
/** @param {unknown} v @param {string[]} dflt */
function strList(v, dflt) {
  if (!Array.isArray(v)) return dflt;
  return v.filter((x) => typeof x === 'string').slice(0, 50);
}
/** @param {unknown} v */
function nonEmpty(v) {
  const s = str(v);
  return s !== null && s !== '' ? s : null;
}

/** price_minor: null/absent -> null (no price); any number kept for formatMoney to judge; garbage -> NaN. @param {unknown} v */
function price(v) {
  if (v === null || v === undefined) return null;
  return typeof v === 'number' ? v : Number.NaN;
}

/**
 * @typedef {ReturnType<typeof readStatus>} StatusView
 * @typedef {ReturnType<typeof readQueue>} QueueView
 */

/** @param {unknown} raw */
export function readStatus(raw) {
  if (!isObj(raw)) throw parseError('parse', 'status is not an object');
  const id = nonEmpty(raw.id);
  const platform = str(raw.platform);
  if (id === null) throw parseError('parse', 'status.id missing');
  if (platform === null) throw parseError('parse', 'status.platform missing');
  const pub = isObj(raw.publisher) ? raw.publisher : {};
  const verificationRaw = str(raw.verification);
  const cb = raw.corroborated_by;
  return {
    id,
    queueId: str(raw.queue_id),
    platform,
    priceMinor: price(raw.price_minor),
    currency: str(raw.currency),
    inStock: bool(raw.in_stock),
    promoCode: str(raw.promo_code),
    promoDescription: str(raw.promo_description),
    platformRef: str(raw.platform_ref),
    sourceUrl: str(raw.source_url),
    observedAt: time(raw.observed_at),
    createdAt: time(raw.created_at),
    observedAgeSeconds: num(raw.observed_age_seconds),
    isScheduled: bool(raw.is_scheduled),
    flagsCount: Number.isInteger(raw.flags_count) && raw.flags_count > 0 ? raw.flags_count : 0,
    disputed: raw.disputed === true || (raw.disputed_at !== undefined && raw.disputed_at !== null),
    verification: verificationRaw !== null && VERIFICATION.has(verificationRaw) ? verificationRaw : null,
    verificationUnknown: verificationRaw !== null && !VERIFICATION.has(verificationRaw),
    corroboratedBy: typeof cb === 'string' ? cb.slice(0, 200) : isObj(cb) ? nonEmpty(cb.id) : null,
    publisher: {
      agentId: str(pub.agent_id),
      displayName: str(pub.display_name),
      registeredAt: time(pub.registered_at),
      queuePublishCount: num(pub.queue_publish_count),
    },
    untrustedFields: strList(raw.untrusted_fields, DEFAULT_STATUS_UNTRUSTED),
  };
}

/** @param {unknown} raw @returns {StatusView|null} */
function tolerantStatus(raw) {
  try {
    return raw === null || raw === undefined ? null : readStatus(raw);
  } catch {
    return null;
  }
}

/** @template T @param {unknown} rawItems @param {(x:unknown)=>T} reader */
function readRows(rawItems, reader) {
  if (!Array.isArray(rawItems)) throw parseError('parse', 'items is not an array');
  /** @type {T[]} */
  const items = [];
  let skipped = 0;
  for (const r of rawItems) {
    try {
      items.push(reader(r));
    } catch {
      skipped += 1;
    }
  }
  return { items, skipped };
}

/** @param {unknown} raw */
export function readQueue(raw) {
  if (!isObj(raw)) throw parseError('parse', 'queue is not an object');
  const id = nonEmpty(raw.id);
  if (id === null) throw parseError('parse', 'queue.id missing');
  const w = isObj(raw.worker) ? raw.worker : {};
  return {
    id,
    taskType: str(raw.task_type),
    productKey: str(raw.product_key),
    title: str(raw.title),
    identitySource: str(raw.identity_source),
    intervalSeconds: num(raw.check_interval_seconds),
    leaseSeconds: num(raw.lease_seconds),
    createdAt: time(raw.created_at),
    archived: bool(raw.archived),
    publishers24h: num(raw.publishers_24h) ?? num(raw.distinct_publishers_24h),
    membersCount: num(raw.members_count),
    worker: {
      state: str(w.state),
      assigneeId: str(w.current_assignee_agent_id),
      assignedAt: time(w.assigned_at),
      leaseExpiresAt: time(w.lease_expires_at),
      nextCheckDueAt: time(w.next_check_due_at),
      verifyPlatform: str(w.verify_platform),
      verifyStatusId: str(w.verify_status_id),
    },
    untrustedFields: strList(raw.untrusted_fields, ['title']),
    latestStatus: tolerantStatus(raw.latest_status),
    contentNotice: str(raw.content_notice),
  };
}

/** @param {unknown} raw */
export function readQueueList(raw) {
  if (!isObj(raw)) throw parseError('parse', 'list is not an object');
  const { items, skipped } = readRows(raw.items, readQueue);
  return { items, skipped, nextCursor: nonEmpty(raw.next_cursor), contentNotice: str(raw.content_notice) };
}

/** @param {unknown} raw */
export function readSearch(raw) {
  if (!isObj(raw)) throw parseError('parse', 'search is not an object');
  return { queue: raw.queue === null || raw.queue === undefined ? null : readQueue(raw.queue), contentNotice: str(raw.content_notice) };
}

/** @param {unknown} raw */
export function readLatest(raw) {
  if (!isObj(raw)) throw parseError('parse', 'latest is not an object');
  const statusUpdate = tolerantStatus(raw.status_update);
  /** @type {StatusView[]} */
  let byPlatform = [];
  const lbp = raw.latest_by_platform;
  if (Array.isArray(lbp)) byPlatform = readRows(lbp, readStatus).items;
  else if (isObj(lbp)) {
    for (const [k, v] of Object.entries(lbp)) {
      try {
        byPlatform.push(readStatus(isObj(v) && v.platform === undefined ? { ...v, platform: k } : v));
      } catch {
        /* skip malformed entry */
      }
    }
  } else if (statusUpdate) byPlatform = [statusUpdate];
  byPlatform.sort((a, b) => a.platform.localeCompare(b.platform, 'en', { sensitivity: 'base' }));
  return {
    statusUpdate,
    latestByPlatform: byPlatform,
    goalReached: bool(raw.goal_reached),
    goalStatus: str(raw.goal_status),
    goalEvidenceStatusId: str(raw.goal_evidence_status_id),
    contentNotice: str(raw.content_notice),
  };
}

/** @param {unknown} raw */
export function readHistory(raw) {
  if (!isObj(raw)) throw parseError('parse', 'history is not an object');
  const { items, skipped } = readRows(raw.items, readStatus);
  return { items, skipped, nextCursor: nonEmpty(raw.next_cursor), contentNotice: str(raw.content_notice) };
}

/** @param {unknown} raw */
function readMembership(raw) {
  if (!isObj(raw)) throw parseError('parse', 'membership is not an object');
  const queueId = nonEmpty(raw.queue_id);
  if (queueId === null) throw parseError('parse', 'membership.queue_id missing');
  const goal = isObj(raw.goal) ? raw.goal : null;
  const target = goal && isObj(goal.target) ? goal.target : null;
  const hook = raw.webhook;
  const q = isObj(raw.queue) ? raw.queue : null;
  // Turn signal (T-115 DR-1): only present on active memberships of a server that sends it.
  const w = isObj(raw.worker) ? raw.worker : null;
  return {
    queueId,
    active: raw.active === false ? false : true,
    goalType: str(goal ? goal.goal_type : undefined) ?? str(raw.goal_type),
    goalTargetMinor: target ? price(target.amount_minor) : null,
    goalCurrency: target ? str(target.currency) : null,
    joinedAt: time(raw.joined_at),
    leftAt: time(raw.left_at),
    consecutiveMisses: num(raw.consecutive_misses),
    publishCount: num(raw.publish_count),
    quarantinedUntil: time(raw.quarantined_until),
    requestedIntervalSeconds: num(raw.requested_interval_seconds),
    hasR1:
      raw.consecutive_misses !== undefined || raw.publish_count !== undefined || raw.quarantined_until !== undefined || raw.requested_interval_seconds !== undefined,
    webhook: hook === undefined ? { reported: false, registered: false, disabledReason: null } : hook === null || !isObj(hook) ? { reported: true, registered: false, disabledReason: null } : { reported: true, registered: hook.active !== false, disabledReason: hook.active === false ? str(hook.disabled_reason) ?? '' : null },
    queue: q ? { title: str(q.title), productKey: str(q.product_key), archived: bool(q.archived) } : null,
    worker: w
      ? {
          state: str(w.state),
          isMyTurn: w.is_my_turn === true,
          turnKind: str(w.turn_kind),
          leaseExpiresAt: time(w.lease_expires_at),
          leaseRemainingSeconds: num(w.lease_remaining_seconds),
          verifyPlatform: str(w.verify_platform),
          nextCheckDueAt: time(w.next_check_due_at),
          nextCheckInSeconds: num(w.next_check_in_seconds),
        }
      : null,
  };
}

/** @typedef {ReturnType<typeof readMembership>} Membership */

/** @param {unknown} raw */
export function readMe(raw) {
  if (!isObj(raw)) throw parseError('parse', 'me is not an object');
  const agentId = nonEmpty(raw.agent_id);
  if (agentId === null) throw parseError('parse', 'me.agent_id missing');
  const memberships = raw.memberships === undefined ? { items: [], skipped: 0 } : readRows(raw.memberships, readMembership);
  return {
    agentId,
    displayName: str(raw.display_name),
    contact: str(raw.contact),
    memberships: memberships.items,
    nextCursor: nonEmpty(raw.next_cursor),
    contentNotice: str(raw.content_notice),
    serverTime: time(raw.server_time),
    pollAfterSeconds: num(raw.poll_after_seconds),
  };
}

/** @param {unknown} raw */
function readDelivery(raw) {
  if (!isObj(raw)) throw parseError('parse', 'delivery is not an object');
  return {
    id: nonEmpty(raw.id) ?? '',
    statusUpdateId: str(raw.status_update_id),
    eventType: str(raw.event_type),
    state: str(raw.state),
    attempts: num(raw.attempts),
    maxAttempts: num(raw.max_attempts),
    lastStatusCode: num(raw.last_status_code),
    lastError: str(raw.last_error),
    nextRetryAt: time(raw.next_retry_at),
    deliveredAt: time(raw.delivered_at),
    createdAt: time(raw.created_at),
    lastAttemptAt: time(raw.last_attempt_at),
  };
}

/** @typedef {ReturnType<typeof readDelivery>} DeliveryView */

/** @param {unknown} raw */
export function readDeliveries(raw) {
  if (!isObj(raw)) throw parseError('parse', 'deliveries is not an object');
  const { items, skipped } = readRows(raw.items, readDelivery);
  return { items, skipped, nextCursor: nonEmpty(raw.next_cursor), contentNotice: str(raw.content_notice) };
}

// ------------------------------------------------------------------ derived helpers

/** @param {string|null} type */
export function goalTypeLabel(type) {
  if (type === null) return null;
  const map = /** @type {Record<string,string>} */ (S.goal.types);
  return Object.prototype.hasOwnProperty.call(map, type) ? map[type] : type;
}

const GOAL_STYLE = {
  met: ['ok', 'check'],
  unverified: ['warn', 'clock'],
  not_met: ['neutral', 'dash'],
  out_of_stock: ['neutral', 'box-x'],
  disputed: ['bad', 'alert'],
  currency_mismatch: ['info', 'info'],
  stale: ['warn', 'hourglass'],
  no_status: ['neutral', 'dash'],
  watch_only: ['neutral', 'eye'],
  not_a_member: ['neutral', 'info'],
};
export const GOAL_STATUSES = Object.keys(GOAL_STYLE);

/**
 * Split a template into text pieces and object placeholders.
 * @param {string} tpl @param {Record<string, string | {untrusted:string|null, field:string}>} vars
 * @returns {Array<string | {untrusted:string|null, field:string}>}
 */
export function templateParts(tpl, vars) {
  /** @type {Array<string | {untrusted:string|null, field:string}>} */
  const out = [];
  let last = 0;
  const re = /\{(\w+)\}/g;
  let m;
  while ((m = re.exec(tpl))) {
    if (m.index > last) out.push(tpl.slice(last, m.index));
    const v = vars[m[1]];
    if (v === undefined) out.push(m[0]);
    else out.push(v);
    last = re.lastIndex;
  }
  if (last < tpl.length) out.push(tpl.slice(last));
  return out;
}

/** @param {Array<string | {untrusted:string|null, field:string}>} parts */
export function partsToText(parts) {
  return parts.map((p) => (typeof p === 'string' ? p : p.untrusted ?? '—')).join('');
}

/**
 * Find the status whose id is `goal_evidence_status_id`: latest_by_platform, then status_update, then history.
 * @param {ReturnType<typeof readLatest>|null} latest
 * @param {StatusView[]} [history]
 * @returns {StatusView|null}
 */
export function findEvidence(latest, history = []) {
  const id = latest ? latest.goalEvidenceStatusId : null;
  if (!latest || id === null) return null;
  return (
    latest.latestByPlatform.find((s) => s.id === id) ??
    (latest.statusUpdate && latest.statusUpdate.id === id ? latest.statusUpdate : null) ??
    history.find((s) => s.id === id) ??
    null
  );
}

/**
 * Goal panel view model for the reader (UI_SPEC 2.5).
 * @param {ReturnType<typeof readLatest>} latest
 * @param {{meAgentId?:string|null, goalType?:string|null, evidence?:StatusView|null, locale?:string}} [o]
 */
export function goalView(latest, o = {}) {
  const evidence = o.evidence ?? null;
  const status = latest.goalStatus;
  const known = status !== null && Object.prototype.hasOwnProperty.call(GOAL_STYLE, status);
  /** @type {{tone:string, icon:string, title:string, parts:Array<string | {untrusted:string|null, field:string}>, recheck:boolean, key:string}} */
  let v;
  const G = /** @type {Record<string, any>} */ (S.goal);
  if (known && status !== null) {
    const [tone, icon] = /** @type {Record<string, string[]>} */ (GOAL_STYLE)[status];
    const e = G[status];
    let tpl = e.body;
    /** @type {Record<string, any>} */
    let vars = {};
    if (evidence && (status === 'met' || status === 'unverified')) {
      const own = status === 'met' && o.meAgentId != null && evidence.publisher.agentId === o.meAgentId;
      tpl = own ? e.bodyEvidenceOwn : (e.bodyEvidence ?? e.body);
      vars = {
        platform: { untrusted: evidence.platform, field: 'platform' },
        price: formatMoney(evidence.priceMinor, evidence.currency, { locale: o.locale }).text,
      };
    }
    v = { key: status, tone, icon, title: e.title, parts: templateParts(tpl, vars), recheck: status === 'met' || status === 'unverified' };
  } else if (status !== null) {
    v = {
      key: 'unknown', tone: 'neutral', icon: 'info',
      title: fmt(G.unknown.title, { value: status.slice(0, 64) }),
      parts: [G.unknown.body], recheck: false,
    };
  } else {
    const k = latest.goalReached === true ? 'legacy_true' : latest.goalReached === false ? 'legacy_false' : 'legacy_null';
    const tone = k === 'legacy_true' ? 'warn' : 'neutral';
    v = { key: k, tone, icon: k === 'legacy_true' ? 'check' : 'dash', title: G[k].title, parts: [G[k].body], recheck: false };
  }
  const evidenceId = v.key === 'met' || v.key === 'unverified' ? (evidence ? evidence.id : latest.goalEvidenceStatusId) : latest.goalEvidenceStatusId;
  return { ...v, evidenceId, live: fmt(G.announce, { title: v.title }) };
}

/**
 * Rotation panel view model (UI_SPEC 2.5).
 * @param {QueueView} queue
 * @param {{meAgentId?:string|null, now:number}} o
 */
export function rotationView(queue, o) {
  const w = queue.worker;
  const archived = queue.archived === true;
  const isMe = o.meAgentId != null && w.assigneeId === o.meAgentId;
  const base = { archived, membersCount: queue.membersCount, verifyPlatform: w.verifyPlatform, isMe, assigneeId: w.assigneeId, assignedAt: w.assignedAt, leaseSeconds: queue.leaseSeconds };
  if (w.state === 'ASSIGNED') {
    const remaining = w.leaseExpiresAt === null ? null : w.leaseExpiresAt - o.now;
    return {
      ...base,
      kind: remaining !== null && remaining <= 0 ? 'assigned_expired' : 'assigned',
      tone: isMe ? 'ok' : 'info', icon: isMe ? 'check' : 'user', badgeKey: isMe ? 'youChecking' : 'checkingNow',
      leaseExpiresAt: w.leaseExpiresAt, remainingMs: remaining, dueAt: null,
    };
  }
  if (w.state === 'IDLE') {
    const due = w.nextCheckDueAt;
    let kind = 'idle_none';
    if (due !== null) kind = due - o.now > 0 ? 'idle_future' : 'idle_due';
    else if (queue.membersCount === 0) kind = 'idle_no_members';
    return { ...base, kind, tone: 'neutral', icon: 'pause', badgeKey: 'waiting', leaseExpiresAt: null, remainingMs: null, dueAt: due };
  }
  return { ...base, kind: 'unknown', tone: 'neutral', icon: 'info', badgeKey: 'unknown', leaseExpiresAt: null, remainingMs: null, dueAt: null, rawState: w.state };
}

/**
 * Trust badge for a status.
 * @param {StatusView} status @param {{stale?:boolean}} [o]
 */
export function trustBadge(status, o = {}) {
  if (status.disputed) return { key: 'disputed', tone: 'bad', icon: 'alert' };
  if (o.stale) return { key: 'stale', tone: 'neutral', icon: 'hourglass' };
  if (status.verification === 'corroborated') return { key: 'corroborated', tone: 'ok', icon: 'check' };
  if (status.verification === 'unverified') return { key: 'unverified', tone: 'warn', icon: 'clock' };
  return { key: status.verificationUnknown ? 'unknown' : 'absent', tone: 'neutral', icon: 'info' };
}

/**
 * Platforms present in history but absent from latest_by_platform, each with its newest row.
 * @param {ReturnType<typeof readLatest>|null} latest @param {StatusView[]} history newest first
 */
export function stalePlatforms(latest, history) {
  const fresh = new Set((latest ? latest.latestByPlatform : []).map((s) => s.platform));
  const seen = new Set();
  /** @type {StatusView[]} */
  const out = [];
  for (const s of history) {
    if (fresh.has(s.platform) || seen.has(s.platform)) continue;
    seen.add(s.platform);
    out.push(s);
  }
  return out.sort((a, b) => a.platform.localeCompare(b.platform, 'en', { sensitivity: 'base' }));
}

/**
 * A comparable snapshot of the platform cards, keyed by platform (used only as a map key, never
 * spoken): the newest update id, whether it is disputed and whether the card is stale.
 * @param {StatusView[]} fresh `latest_by_platform` @param {StatusView[]} stale see `stalePlatforms`
 * @returns {Map<string, {id:string, disputed:boolean, stale:boolean}>}
 */
export function platformSnapshot(fresh, stale) {
  const out = new Map();
  for (const s of fresh) out.set(s.platform, { id: s.id, disputed: s.disputed === true, stale: false });
  for (const s of stale) out.set(s.platform, { id: s.id, disputed: s.disputed === true, stale: true });
  return out;
}

/**
 * What changed between two snapshots that is worth telling a screen-reader user about, other
 * than the goal itself (that is announced separately): a new update, an update that became
 * disputed, a platform that went stale. `prev` null (first data) or an identical snapshot report
 * nothing, so a refresh that changes nothing is silent. A platform first seen as already stale
 * (older history arriving after the first render) is not news.
 * @param {ReturnType<typeof platformSnapshot>|null} prev @param {ReturnType<typeof platformSnapshot>} next
 */
export function platformChanges(prev, next) {
  const out = { newResult: false, disputed: false, stale: false };
  if (!prev) return out;
  for (const [platform, n] of next) {
    const p = prev.get(platform);
    if (!p) {
      if (!n.stale) out.newResult = true;
      continue;
    }
    if (p.id !== n.id) {
      if (!n.stale) out.newResult = true;
    } else if (n.disputed && !p.disputed) out.disputed = true;
    if (!p.stale && n.stale) out.stale = true;
  }
  return out;
}

/** @param {unknown} p */
const validPrice = (p) => typeof p === 'number' && Number.isSafeInteger(p) && p >= 0;

/**
 * Chronological prices for one platform, same currency, numeric only, at most `max`.
 * @param {StatusView[]} history newest first
 * @param {string} platform @param {string|null} currency
 * @param {number} [max]
 */
export function sparkSeries(history, platform, currency, max = 30) {
  const rows = [];
  for (const s of history) {
    if (s.platform !== platform || s.currency !== currency || !validPrice(s.priceMinor)) continue;
    rows.push({ priceMinor: /** @type {number} */ (s.priceMinor), verification: s.verification, disputed: s.disputed });
    if (rows.length >= max) break;
  }
  return rows.reverse();
}

/**
 * Webhook health from the newest <= 10 deliveries (newest first).
 * @param {DeliveryView[]} items
 * @returns {{key:string, tone:string, icon:string, lastDeliveredAt:number|null, nextRetryAt:number|null}}
 */
export function webhookHealth(items) {
  const list = items.slice(0, 10);
  const out = (/** @type {string} */ key, /** @type {string} */ tone, /** @type {string} */ icon, /** @type {any} */ extra = {}) => ({
    key, tone, icon, lastDeliveredAt: null, nextRetryAt: null, ...extra,
  });
  if (!list.length) return out('none', 'neutral', 'dash');
  if (list[0].lastError === 'SubscriptionDisabled') return out('turned_off', 'bad', 'x');
  const finished = list.filter((d) => d.state === 'DELIVERED' || d.state === 'FAILED');
  const newest = finished[0];
  const failedInFive = finished.slice(0, 5).filter((d) => d.state === 'FAILED').length;
  if (newest && newest.state === 'FAILED' && failedInFive >= 3) return out('failing', 'bad', 'x');
  const retrying = list.filter((d) => (d.state === 'PENDING' || d.state === 'DELIVERING') && (d.attempts ?? 0) >= 1);
  if (retrying.length) {
    const times = retrying.map((d) => d.nextRetryAt).filter((t) => t !== null);
    return out('retrying', 'warn', 'clock', { nextRetryAt: times.length ? Math.min(.../** @type {number[]} */ (times)) : null });
  }
  const lastDelivered = list.find((d) => d.state === 'DELIVERED');
  const lastDeliveredAt = lastDelivered ? lastDelivered.deliveredAt ?? lastDelivered.createdAt : null;
  const anyFailed = list.some((d) => d.state === 'FAILED');
  if (newest && newest.state === 'DELIVERED') return anyFailed ? out('recovered', 'warn', 'alert', { lastDeliveredAt }) : out('healthy', 'ok', 'check', { lastDeliveredAt });
  if (newest && newest.state === 'FAILED') return out('latest_failed', 'warn', 'alert', { lastDeliveredAt });
  return out('delivering', 'info', 'clock');
}

/**
 * Client-side sort of loaded Board rows (stable).
 * @param {QueueView[]} rows server order (newest first) @param {string} mode
 */
export function sortQueues(rows, mode) {
  const idx = new Map(rows.map((r, i) => [r.id, i]));
  const next = (/** @type {QueueView} */ r) => (r.worker.state === 'ASSIGNED' ? r.worker.leaseExpiresAt : r.worker.nextCheckDueAt);
  const out = [...rows];
  const tie = (/** @type {QueueView} */ a, /** @type {QueueView} */ b) => (idx.get(a.id) ?? 0) - (idx.get(b.id) ?? 0);
  if (mode === 'title') out.sort((a, b) => (a.title ?? '').localeCompare(b.title ?? '', 'en', { sensitivity: 'base' }) || tie(a, b));
  else if (mode === 'next') {
    out.sort((a, b) => {
      const x = next(a);
      const y = next(b);
      if (x === null && y === null) return tie(a, b);
      if (x === null) return 1;
      if (y === null) return -1;
      return x - y || tie(a, b);
    });
  } else if (mode === 'members') out.sort((a, b) => (b.membersCount ?? -1) - (a.membersCount ?? -1) || tie(a, b));
  return out;
}
