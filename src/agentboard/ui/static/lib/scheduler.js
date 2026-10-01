// @ts-check
// Poller state machine (UI_SPEC 4.7). Timers, clock and randomness are injected so the whole
// thing runs deterministically under `node --test`.

const STOP_KINDS = new Set(['auth', 'not_found', 'not_a_member']);
const MAX_BACKOFF_MS = 600000;

/**
 * @typedef {{after:(fn:()=>void, ms:number)=>any, cancel:(h:any)=>void}} Timers
 * @typedef {{phase:string, nextAt:number|null, lastSuccessAt:number|null, failures:number, lastError:any, intervalMs:number}} PollerState
 */

/**
 * @param {{task:()=>Promise<void>, intervalMs:number, timers:Timers, now:()=>number,
 *          random:()=>number, onState?:(s:PollerState)=>void, minSpacingMs?:number}} o
 */
export function createPoller({ task, intervalMs, timers, now, random, onState = () => {}, minSpacingMs = 10000 }) {
  /** @type {any} */ let timer = null;
  /** @type {any} */ let extraTimer = null;
  let running = false;
  let started = false;
  let stopped = false;
  let hidden = false;
  let paused = false;
  let online = true;
  let failures = 0;
  let mode = 'ok'; // ok | backoff | rate_limited
  /** @type {number|null} */ let lastSuccessAt = null;
  /** @type {number|null} */ let lastRunAt = null;
  /** @type {number|null} */ let nextAt = null;
  /** @type {any} */ let lastError = null;
  /** @type {Promise<void>|null} */ let runPromise = null;

  const inactive = () => stopped || hidden || paused || !online || !started;

  function phase() {
    if (stopped) return 'stopped';
    if (running) return 'running';
    if (!online) return 'offline';
    if (hidden) return 'hidden';
    if (paused) return 'paused';
    if (timer !== null) return mode === 'rate_limited' ? 'rate_limited' : mode === 'backoff' ? 'backoff' : 'waiting';
    return 'idle';
  }

  function state() {
    return { phase: phase(), nextAt, lastSuccessAt, failures, lastError, intervalMs };
  }

  function emit() {
    onState(state());
  }

  function clearTimers() {
    if (timer !== null) timers.cancel(timer);
    if (extraTimer !== null) timers.cancel(extraTimer);
    timer = null;
    extraTimer = null;
    nextAt = null;
  }

  /** @param {number} ms */
  function arm(ms) {
    if (timer !== null) timers.cancel(timer);
    timer = null;
    nextAt = null;
    if (inactive()) return;
    nextAt = now() + ms;
    timer = timers.after(() => {
      timer = null;
      void run();
    }, ms);
  }

  /** @param {any} e */
  function handleError(e) {
    const kind = e && typeof e.kind === 'string' ? e.kind : e && e.name === 'AbortError' ? 'abort' : 'unexpected';
    if (kind === 'abort' || kind === 'budget_dropped') {
      arm(intervalMs);
      return;
    }
    lastError = e;
    if (STOP_KINDS.has(kind)) {
      stopped = true;
      clearTimers();
      return;
    }
    if (kind === 'offline') {
      online = false;
      clearTimers();
      return;
    }
    if (kind === 'rate_limited') {
      mode = 'rate_limited';
      const base = Math.min(MAX_BACKOFF_MS, intervalMs * 2 ** failures);
      const retry = typeof e.retryAfterMs === 'number' ? e.retryAfterMs : 0;
      arm(Math.max(retry, base) + random() * 1000);
      return;
    }
    failures += 1;
    mode = 'backoff';
    const b = Math.min(MAX_BACKOFF_MS, intervalMs * 2 ** failures);
    arm(b / 2 + (random() * b) / 2);
  }

  function run() {
    if (running) return runPromise ?? Promise.resolve();
    if (stopped || !started || !online) return Promise.resolve();
    clearTimers();
    running = true;
    lastRunAt = now();
    emit();
    runPromise = (async () => {
      try {
        await task();
        failures = 0;
        mode = 'ok';
        lastError = null;
        lastSuccessAt = now();
        arm(intervalMs * (0.9 + 0.2 * random()));
      } catch (e) {
        handleError(e);
      } finally {
        running = false;
        runPromise = null;
        emit();
      }
    })();
    return runPromise;
  }

  function resume() {
    if (inactive() || running) {
      emit();
      return;
    }
    const since = lastSuccessAt === null ? Infinity : now() - lastSuccessAt;
    if (since >= intervalMs) void run();
    else {
      arm(intervalMs - since);
      emit();
    }
  }

  return {
    start() {
      started = true;
      stopped = false;
      return run();
    },
    stop() {
      stopped = true;
      clearTimers();
      emit();
    },
    refreshNow() {
      if (stopped || !started || !online) return Promise.resolve();
      return run();
    },
    /** @param {number} epochMs */
    extraAt(epochMs) {
      if (inactive()) return false;
      if (lastRunAt !== null && epochMs - lastRunAt < minSpacingMs) return false;
      if (extraTimer !== null) timers.cancel(extraTimer);
      extraTimer = timers.after(() => {
        extraTimer = null;
        if (inactive() || running) return;
        if (lastRunAt !== null && now() - lastRunAt < minSpacingMs) return;
        void run();
      }, Math.max(0, epochMs - now()));
      return true;
    },
    /** @param {boolean} b */
    setHidden(b) {
      hidden = b;
      if (b) {
        clearTimers();
        emit();
      } else resume();
    },
    /** @param {boolean} b */
    setPaused(b) {
      paused = b;
      if (b) {
        clearTimers();
        emit();
      } else resume();
    },
    /** @param {boolean} b */
    setOnline(b) {
      online = b;
      if (!b) {
        clearTimers();
        emit();
      } else if (!inactive() && !running) void run();
      else emit();
    },
    state,
  };
}

/**
 * Combine poller states into one freshness-bar state.
 * @param {PollerState[]} states
 * @param {{now:number, online:boolean, userPaused?:boolean, pagedPaused?:boolean, intervalMs:number}} ctx
 * @returns {{kind:string, lastSuccessAt:number|null, nextAt:number|null}}
 */
export function aggregateFreshness(states, ctx) {
  const lasts = states.map((s) => s.lastSuccessAt).filter((x) => x !== null);
  const lastSuccessAt = lasts.length ? Math.min(.../** @type {number[]} */ (lasts)) : null;
  const nexts = states.map((s) => s.nextAt).filter((x) => x !== null);
  const nextAt = nexts.length ? Math.min(.../** @type {number[]} */ (nexts)) : null;
  const has = (/** @type {string} */ p) => states.some((s) => s.phase === p);
  let kind = 'ok';
  if (!ctx.online || has('offline')) kind = 'offline';
  else if (ctx.userPaused) kind = 'user_paused';
  else if (ctx.pagedPaused) kind = 'paged_paused';
  else if (has('rate_limited')) kind = 'rate_limited';
  else if (lastSuccessAt !== null && ctx.now - lastSuccessAt > 2 * ctx.intervalMs && states.some((s) => s.failures > 0 || s.lastError)) kind = 'stale';
  else if (states.some((s) => s.failures > 0 && s.phase !== 'running')) kind = 'backoff';
  else if (has('running')) kind = 'refreshing';
  return { kind, lastSuccessAt, nextAt };
}
