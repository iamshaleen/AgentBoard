// @ts-check
// Client-side token bucket shared by the whole tab (UI_SPEC 4.7). Clock and timers injected.
// Ceiling: capacity + refill per minute (20 + 12 = 32 requests in any 60 s span).

export class BudgetDropped extends Error {
  constructor() {
    super('budget_dropped');
    this.name = 'BudgetDropped';
    this.kind = 'budget_dropped';
  }
}

/**
 * @param {{capacity?:number, refillPerMinute?:number, maxQueue?:number,
 *          now:()=>number, timers:{after:(fn:()=>void, ms:number)=>any, cancel:(h:any)=>void}}} o
 */
export function createBudget({ capacity = 20, refillPerMinute = 12, maxQueue = 50, now, timers }) {
  const perMs = refillPerMinute / 60000;
  let tokens = capacity;
  let last = now();
  let blockedUntil = 0;
  /** @type {any} */
  let timer = null;
  /** @type {Array<{resolve:(v:void)=>void, reject:(e:any)=>void, priority:string, signal?:AbortSignal, onAbort?:()=>void}>} */
  let waiters = [];

  function refill() {
    const t = now();
    if (t > last) {
      tokens = Math.min(capacity, tokens + (t - last) * perMs);
      last = t;
    }
  }

  function pickIndex() {
    const i = waiters.findIndex((w) => w.priority === 'interactive');
    return i >= 0 ? i : waiters.length ? 0 : -1;
  }

  function schedule() {
    if (timer !== null) {
      timers.cancel(timer);
      timer = null;
    }
    if (!waiters.length) return;
    const t = now();
    let wait;
    if (blockedUntil > t) wait = blockedUntil - t;
    else wait = Math.max(1, Math.ceil((1 - tokens) / perMs));
    timer = timers.after(drain, wait);
  }

  function drain() {
    timer = null;
    const t = now();
    if (blockedUntil > t) return schedule();
    refill();
    while (waiters.length && tokens >= 1 - 1e-9) {
      const i = pickIndex();
      const [w] = waiters.splice(i, 1);
      if (w.signal && w.onAbort) w.signal.removeEventListener('abort', w.onAbort);
      tokens = Math.max(0, tokens - 1);
      w.resolve();
    }
    schedule();
  }

  return {
    /** @param {'interactive'|'background'} [priority] @param {AbortSignal} [signal] */
    take(priority = 'background', signal) {
      return new Promise((resolve, reject) => {
        if (signal && signal.aborted) return reject(new DOMException('Aborted', 'AbortError'));
        const t = now();
        refill();
        if (!waiters.length && blockedUntil <= t && tokens >= 1 - 1e-9) {
          tokens = Math.max(0, tokens - 1);
          return resolve();
        }
        /** @type {any} */
        const w = { resolve, reject, priority, signal };
        if (signal) {
          w.onAbort = () => {
            waiters = waiters.filter((x) => x !== w);
            reject(new DOMException('Aborted', 'AbortError'));
            schedule();
          };
          signal.addEventListener('abort', w.onAbort, { once: true });
        }
        waiters.push(w);
        if (waiters.length > maxQueue) {
          let idx = waiters.findIndex((x) => x.priority !== 'interactive');
          if (idx < 0) idx = 0;
          const [dropped] = waiters.splice(idx, 1);
          if (dropped.signal && dropped.onAbort) dropped.signal.removeEventListener('abort', dropped.onAbort);
          dropped.reject(new BudgetDropped());
        }
        schedule();
      });
    },
    /** Empty the bucket and block all takes until now + ms. @param {number} ms */
    blockFor(ms) {
      const t = now();
      blockedUntil = Math.max(blockedUntil, t + Math.max(0, ms));
      tokens = 0;
      last = blockedUntil;
      schedule();
    },
    /** Drop every waiter (sign-out). */
    reset() {
      const w = waiters;
      waiters = [];
      for (const x of w) {
        if (x.signal && x.onAbort) x.signal.removeEventListener('abort', x.onAbort);
        x.reject(new DOMException('Aborted', 'AbortError'));
      }
      if (timer !== null) timers.cancel(timer);
      timer = null;
      tokens = capacity;
      last = now();
      blockedUntil = 0;
    },
    state() {
      refill();
      return { tokens, pending: waiters.length, blockedUntil, blocked: blockedUntil > now() };
    },
  };
}
