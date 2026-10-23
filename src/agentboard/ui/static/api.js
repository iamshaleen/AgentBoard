// @ts-check
// The console's only network access: same-origin GET /v1/** with a Bearer credential, plus the eleven
// account POSTs of UI_SPEC 10.1, 10.10 and 10.12 (and nothing else). No retries here; retry policy belongs to the
// pollers. The credential exists only in the `headers` object given to fetch; passwords and keys
// travel only in JSON bodies and responses and are never put on errors, URLs or logs.

import { UiError, fromException, fromHttp, parseError } from './lib/errors.js';
import { FEATURES } from './lib/features.js';

const PATH_OK = /^\/v1\/[A-Za-z0-9/_.-]*$/;
/** The only non-GET requests the console may make (U-2 as amended by addendum 18.1.8). */
const POST_PATHS = new Set(['/v1/auth/signup', '/v1/auth/login', '/v1/auth/logout', '/v1/account/key', '/v1/account/key/reveal', '/v1/account/password']);
/** The five email paths (UI_SPEC 10.10, 10.12): allowed only while `FEATURES.email` is on. */
const EMAIL_POSTS = new Set(['/v1/auth/verify-email', '/v1/auth/password-reset', '/v1/auth/password-reset/confirm', '/v1/account/email/resend-verification', '/v1/auth/email-token/inspect']);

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
   * @param {{method:string, path:string, query?:Record<string, unknown>, body?:Record<string, unknown>|null,
   *          signal?:AbortSignal, priority?:'interactive'|'background', useAuth?:boolean, timeoutMs?:number, quiet401?:boolean, skipBudget?:boolean, bearer?:string|null}} o
   * @returns {Promise<{body:Record<string, any>, requestId:string, date:string|null}>}
   */
  async function call({ method, path, query = {}, body: payload = null, signal, priority = 'background', useAuth = true, timeoutMs: limitMs = timeoutMs, quiet401 = false, skipBudget = false, bearer = null }) {
    checkPath(path);
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) {
      if (v === null || v === undefined || v === '') continue;
      params.append(k, String(v));
    }
    const qs = params.toString();
    const url = qs ? `${path}?${qs}` : path;
    const key = bearer ?? (useAuth ? auth.get() : null);
    if (useAuth && !key) throw new UiError({ kind: 'auth', status: 401 });
    if (!skipBudget) await budget.take(priority, signal);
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
    }, limitMs);
    const onViewAbort = () => ctl.abort(signal?.reason);
    if (signal) signal.addEventListener('abort', onViewAbort, { once: true });
    try {
      const requestId = newRequestId();
      const sentAt = now();
      const doFetch = fetchImpl ?? globalThis.fetch.bind(globalThis);
      /** @type {Response} */
      let res;
      try {
        /** @type {Record<string,string>} */
        const headers = { Accept: 'application/json', 'X-Request-Id': requestId };
        if (key) headers.Authorization = 'Bearer ' + key;
        if (payload !== null) headers['Content-Type'] = 'application/json';
        res = await doFetch(url, {
          method,
          headers,
          ...(payload !== null ? { body: JSON.stringify(payload) } : {}),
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
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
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
        if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
        const err = fromHttp(res.status, env, res.headers.get('Retry-After'), { hadCursor: Boolean(query.cursor), nowMs: receivedAt });
        if (!err.requestId) err.requestId = rid;
        if (err.kind === 'auth') {
          // `invalid_credentials` = a wrong password typed into a form: the sign-in itself is fine.
          if (useAuth && !quiet401 && !signal?.aborted && key === auth.get() && err.code !== 'invalid_credentials') {
            auth.clear();
            onAuthLost();
          }
        } else if (err.kind === 'rate_limited' && method === 'GET') budget.blockFor(err.retryAfterMs ?? 30000);
        throw err;
      }
      const ct = res.headers.get('Content-Type') ?? '';
      if (!ct.includes('application/json')) throw Object.assign(parseError('parse', 'not json'), { requestId: rid });
      /** @type {any} */
      let body;
      try {
        body = await res.json();
      } catch {
        if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
        throw Object.assign(parseError('parse', 'bad json'), { requestId: rid });
      }
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
      if (body === null || typeof body !== 'object' || Array.isArray(body)) {
        throw Object.assign(parseError('parse', 'not an object'), { requestId: rid });
      }
      return { body, requestId: rid, date };
    } finally {
      clearTimeout(timer);
      if (signal) signal.removeEventListener('abort', onViewAbort);
    }
  }

  /**
   * @param {string} path
   * @param {Record<string, unknown>} [query]
   * @param {{signal?:AbortSignal, priority?:'interactive'|'background'}} [opts]
   * @returns {Promise<{body:Record<string, any>, requestId:string, date:string|null}>}
   */
  const get = (path, query = {}, { signal, priority = 'background' } = {}) => call({ method: 'GET', path, query, signal, priority });

  /**
   * One of the six account POSTs. A 429 here does NOT block the shared read budget: these routes have
   * their own server buckets (addendum 18.1.6).
   * @param {string} path @param {Record<string, unknown>} body
   * @param {{signal?:AbortSignal, useAuth?:boolean, timeoutMs?:number, quiet401?:boolean, skipBudget?:boolean}} [opts]
   */
  function post(path, body, opts = {}) {
    if (!(POST_PATHS.has(path) || (FEATURES.email && EMAIL_POSTS.has(path)))) throw new Error('api: invalid path');
    return call({ method: 'POST', path, body, priority: 'interactive', ...opts });
  }

  return {
    get,
    login: (email, password, signal) => post('/v1/auth/login', { email, password }, { useAuth: false, signal }),
    signup: (email, password, createApiKey, signal) =>
      post('/v1/auth/signup', { email, password, create_api_key: createApiKey }, { useAuth: false, signal }),
    /** Fire-and-forget by callers: 5 s timeout, a 401 (already ended) is not an error to act on. It does not wait for the
     * read budget: sign-out resets the budget at once, and a session left alive on the server would be worse than one extra request. */
    logout: (all = false) => post('/v1/auth/logout', { all }, { timeoutMs: 5000, quiet401: true, skipBudget: true }),
    getAccount: (signal) => get('/v1/account', {}, { signal, priority: 'interactive' }),
    createKey: (/** @type {string} */ password, signal) => post('/v1/account/key', { password }, { signal }),
    revealKey: (/** @type {string} */ password, signal) => post('/v1/account/key/reveal', { password }, { signal }),
    changePassword: (current, next, signal) =>
      post('/v1/account/password', { current_password: current, new_password: next }, { signal }),
    // UI_SPEC 10.10: the open calls never send Authorization, even when signed in; the token travels only in the body.
    // 10.12.2: verify carries the credential of the account it confirms (the tab's, or a fresh session given as `bearer`)
    verifyEmail: (/** @type {string} */ token, signal, /** @type {string|null} */ bearer = null) =>
      post('/v1/auth/verify-email', { token }, bearer ? { useAuth: false, bearer, signal } : { useAuth: auth.get() !== null, signal }),
    inspectEmailToken: (/** @type {string} */ token, signal) => post('/v1/auth/email-token/inspect', { token }, { useAuth: false, signal }),
    requestPasswordReset: (/** @type {string} */ email, signal) => post('/v1/auth/password-reset', { email }, { useAuth: false, signal }),
    confirmPasswordReset: (/** @type {string} */ token, /** @type {string} */ newPassword, /** @type {boolean} */ revokeApiKey, signal) =>
      post('/v1/auth/password-reset/confirm', { token, new_password: newPassword, revoke_api_key: revokeApiKey === true }, { useAuth: false, signal }),
    resendVerification: (signal) => post('/v1/account/email/resend-verification', {}, { signal }),
  };
}
