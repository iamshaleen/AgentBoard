// @ts-check
// The console's only network access: same-origin GET /v1/** with a Bearer key. No retries here;
// retry policy belongs to the pollers. The key exists only in the `headers` object given to fetch.

import { UiError, fromException, fromHttp, parseError } from './lib/errors.js';

const PATH_OK = /^\/v1\/[A-Za-z0-9/_.-]*$/;

/** @param {string} path */
function checkPath(path) {
  if (typeof path !== 'string' || !PATH_OK.test(path) || path.includes('//') || path.split('/').some((seg) => seg === '.' || seg === '..')) {
    throw new Error('api: invalid path');
  }
}

/** @returns {string} */
function newId() {
  const b = new Uint8Array(8);
  globalThis.crypto.getRandomValues(b);
  return 'ui_' + Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

/**
 * @param {{auth:{get:()=>string|null, clear:()=>void}, budget:{take:Function, blockFor:(ms:number)=>void},
 *          clockSkew?:{add:Function}, onAuthLost?:()=>void, fetchImpl?:typeof fetch, timeoutMs?:number,
 *          newRequestId?:()=>string, now?:()=>number, isOnline?:()=>boolean}} o
 */
export function createApi({
  auth, budget, clockSkew, onAuthLost = () => {}, fetchImpl, timeoutMs = 15000,
  newRequestId = newId, now = () => Date.now(), isOnline = () => globalThis.navigator?.onLine !== false,
}) {
  /**
   * @param {string} path
   * @param {Record<string, unknown>} [query]
   * @param {{signal?:AbortSignal, priority?:'interactive'|'background'}} [opts]
   * @returns {Promise<{body:Record<string, any>, requestId:string, date:string|null}>}
   */
  async function get(path, query = {}, { signal, priority = 'background' } = {}) {
    checkPath(path);
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) {
      if (v === null || v === undefined || v === '') continue;
      params.append(k, String(v));
    }
    const qs = params.toString();
    const url = qs ? `${path}?${qs}` : path;
    const key = auth.get();
    if (!key) throw new UiError({ kind: 'auth', status: 401 });
    await budget.take(priority, signal);
    if (signal && signal.aborted) throw new DOMException('Aborted', 'AbortError');
    // A ref'd timer + our own controller instead of AbortSignal.timeout(): Node unrefs that
    // signal's timer, so a pending request alone cannot keep the event loop (and tests) alive.
    // The abort reason is the same TimeoutError DOMException, and the timer lives until the
    // response body is read, exactly like the signal did. Cleared in `finally`.
    const ctl = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      ctl.abort(new DOMException('The operation timed out.', 'TimeoutError'));
    }, timeoutMs);
    const onViewAbort = () => ctl.abort(signal?.reason);
    if (signal) signal.addEventListener('abort', onViewAbort, { once: true });
    try {
      const requestId = newRequestId();
      const sentAt = now();
      const doFetch = fetchImpl ?? globalThis.fetch.bind(globalThis);
      /** @type {Response} */
      let res;
      try {
        res = await doFetch(url, {
          method: 'GET',
          headers: { Authorization: 'Bearer ' + key, Accept: 'application/json', 'X-Request-Id': requestId },
          credentials: 'omit',
          cache: 'no-store',
          redirect: 'error',
          referrerPolicy: 'no-referrer',
          mode: 'same-origin',
          signal: ctl.signal,
        });
      } catch (e) {
        if (signal && signal.aborted) throw e;
        throw fromException(e, { online: isOnline(), timedOut });
      }
      const receivedAt = now();
      const date = res.headers.get('Date');
      if (clockSkew) clockSkew.add({ date, sentAt, receivedAt });
      const rid = res.headers.get('X-Request-Id') ?? requestId;
      if (!res.ok) {
        /** @type {any} */
        let env = null;
        try {
          env = await res.json();
        } catch {
          env = null;
        }
        const err = fromHttp(res.status, env, res.headers.get('Retry-After'), { hadCursor: Boolean(query.cursor), nowMs: receivedAt });
        if (!err.requestId) err.requestId = rid;
        if (err.kind === 'auth') {
          auth.clear();
          onAuthLost();
        } else if (err.kind === 'rate_limited') budget.blockFor(err.retryAfterMs ?? 30000);
        throw err;
      }
      const ct = res.headers.get('Content-Type') ?? '';
      if (!ct.includes('application/json')) throw Object.assign(parseError('parse', 'not json'), { requestId: rid });
      /** @type {any} */
      let body;
      try {
        body = await res.json();
      } catch {
        throw Object.assign(parseError('parse', 'bad json'), { requestId: rid });
      }
      if (body === null || typeof body !== 'object' || Array.isArray(body)) {
        throw Object.assign(parseError('parse', 'not an object'), { requestId: rid });
      }
      return { body, requestId: rid, date };
    } finally {
      clearTimeout(timer);
      if (signal) signal.removeEventListener('abort', onViewAbort);
    }
  }
  return { get };
}
