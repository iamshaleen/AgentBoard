// @ts-check
// HTTP / exception -> typed UiError, and UiError -> user copy.

import { S, fmt } from './strings.js';

const KINDS = new Set([
  'auth', 'not_a_member', 'forbidden', 'not_found', 'rate_limited', 'host', 'cursor', 'validation',
  'unexpected', 'server', 'offline', 'network', 'timeout', 'parse',
]);

const DETAIL_KEYS = ['allowed', 'reason', 'retry_after_seconds', 'queue_id', 'field', 'limit', 'bucket'];

/** @param {unknown} v @param {number} n */
function cap(v, n) {
  return typeof v === 'string' ? v.slice(0, n) : v;
}

/**
 * Allow-listed copy of `details`; string values capped at 200 chars.
 * @param {unknown} details
 * @returns {Record<string, any>}
 */
export function safeDetails(details) {
  /** @type {Record<string, any>} */
  const out = {};
  if (!details || typeof details !== 'object' || Array.isArray(details)) return out;
  const d = /** @type {Record<string, unknown>} */ (details);
  for (const k of DETAIL_KEYS) {
    if (!Object.prototype.hasOwnProperty.call(d, k)) continue;
    const v = d[k];
    if (typeof v === 'string') out[k] = cap(v, 200);
    else if (typeof v === 'number' && Number.isFinite(v)) out[k] = v;
    else if (Array.isArray(v)) out[k] = v.filter((x) => typeof x === 'string').slice(0, 20).map((x) => cap(x, 200));
  }
  return out;
}

export class UiError extends Error {
  /**
   * @param {{kind:string, status?:number|null, code?:string|null, requestId?:string|null,
   *          serverMessage?:string|null, retryAfterMs?:number|null, details?:unknown}} p
   */
  constructor(p) {
    super(p.kind);
    this.name = 'UiError';
    this.kind = KINDS.has(p.kind) ? p.kind : 'unexpected';
    this.status = p.status ?? null;
    this.code = p.code ?? null;
    this.requestId = p.requestId ?? null;
    this.serverMessage = typeof p.serverMessage === 'string' ? p.serverMessage.slice(0, 300) : null;
    this.retryAfterMs = p.retryAfterMs ?? null;
    this.details = safeDetails(p.details);
  }

  toJSON() {
    return {
      kind: this.kind, status: this.status, code: this.code, requestId: this.requestId,
      serverMessage: this.serverMessage, retryAfterMs: this.retryAfterMs, details: this.details,
    };
  }
}

/**
 * Retry-After: delta-seconds or HTTP-date; clamped to 1 s .. 1 h; garbage -> null.
 * @param {unknown} value @param {number} nowMs
 */
export function parseRetryAfter(value, nowMs) {
  if (value === null || value === undefined) return null;
  const s = String(value).trim();
  if (s === '') return null;
  let ms;
  if (/^\d+$/.test(s)) ms = Number(s) * 1000;
  else {
    const t = Date.parse(s);
    if (!Number.isFinite(t)) return null;
    ms = t - nowMs;
  }
  return Math.min(3600000, Math.max(1000, ms));
}

/**
 * @param {number} status
 * @param {any} envelope parsed error envelope or null
 * @param {unknown} retryAfterHeader
 * @param {{hadCursor?:boolean, nowMs?:number}} [ctx]
 */
export function fromHttp(status, envelope, retryAfterHeader, ctx = {}) {
  const err = envelope && typeof envelope === 'object' && envelope.error && typeof envelope.error === 'object' ? envelope.error : {};
  const code = typeof err.code === 'string' ? err.code.slice(0, 64) : null;
  const base = {
    status,
    code,
    requestId: typeof err.request_id === 'string' ? err.request_id.slice(0, 64) : null,
    serverMessage: typeof err.message === 'string' ? err.message : null,
    details: err.details,
  };
  /** @param {string} kind @param {number|null} [retry] */
  const mk = (kind, retry = null) => new UiError({ ...base, kind, retryAfterMs: retry });
  if (status === 401) return mk('auth');
  if (status === 403) return mk(code === 'not_a_member' ? 'not_a_member' : 'forbidden');
  if (status === 404) return mk('not_found');
  if (status === 429) {
    const hdr = parseRetryAfter(retryAfterHeader, ctx.nowMs ?? 0);
    const dsec = safeDetails(err.details).retry_after_seconds;
    const fromDetails = typeof dsec === 'number' ? Math.min(3600000, Math.max(1000, dsec * 1000)) : null;
    return mk('rate_limited', hdr ?? fromDetails ?? 30000);
  }
  if (status === 400 && code === 'invalid_host') return mk('host');
  if (status === 400 && code === 'invalid_cursor') return mk('cursor');
  if ((status === 400 || status === 422) && code === 'invalid_request' && ctx.hadCursor) return mk('cursor');
  if (status === 400 || status === 422) return mk('validation');
  if (status >= 500) return mk('server');
  return mk('unexpected');
}

/**
 * @param {unknown} err
 * @param {{online?:boolean, timedOut?:boolean}} [ctx]
 */
export function fromException(err, ctx = {}) {
  if (err instanceof UiError) return err;
  if (ctx.timedOut) return new UiError({ kind: 'timeout' });
  if (ctx.online === false) return new UiError({ kind: 'offline' });
  return new UiError({ kind: 'network' });
}

/** @param {string} kind @param {string} [detail] */
export function parseError(kind = 'parse', detail) {
  return new UiError({ kind, serverMessage: detail ?? null });
}

/**
 * A 401 that means "the password you typed is wrong" (sign-in, key and password routes), not "your
 * sign-in has ended": `invalid_credentials`. It must never sign the console out.
 * @param {{kind?:string, code?:string|null}} e
 */
export function isWrongPassword(e) {
  return Boolean(e) && e.kind === 'auth' && e.code === 'invalid_credentials';
}

/**
 * User copy for an error. `context` supplies countdown / status / request_id substitutions.
 * @param {UiError} error
 * @param {{countdown?:string, id?:string}} [context]
 */
export function copyFor(error, context = {}) {
  const entry = /** @type {Record<string,{title:string, body:string}>} */ (S.errors)[error.kind] ?? S.errors.unexpected;
  const vars = {
    countdown: context.countdown ?? '',
    status: error.status ?? '',
    request_id: error.requestId ?? '',
    code: error.code ?? '',
    id: context.id ?? '',
  };
  return { title: entry.title, body: fmt(entry.body, vars) };
}

/** Lines for the [Details] disclosure. @param {UiError} error */
export function detailLines(error) {
  /** @type {string[]} */
  const lines = [];
  if (error.code) lines.push(fmt(S.generic.detailsCode, { code: error.code }));
  if (error.status) lines.push(fmt(S.generic.detailsStatus, { status: error.status }));
  if (error.requestId) lines.push(fmt(S.generic.detailsRef, { request_id: error.requestId }));
  if (error.serverMessage) lines.push(fmt(S.generic.detailsMessage, { message: error.serverMessage }));
  return lines;
}
