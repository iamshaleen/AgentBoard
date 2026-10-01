// @ts-check
// One shared 1 s ticker for every countdown (UI_SPEC 4.7). Timers and clock are injected.

/**
 * @param {{every:(fn:()=>void, ms:number)=>any, cancelEvery:(h:any)=>void, now:()=>number}} o
 */
export function createTicker({ every, cancelEvery, now }) {
  /** @type {Set<(serverNow:number)=>void>} */
  const fns = new Set();
  let active = true;
  /** @type {any} */
  let handle = null;

  function tick() {
    const t = now();
    for (const fn of [...fns]) fn(t);
  }
  function sync() {
    const want = active && fns.size > 0;
    if (want && handle === null) handle = every(tick, 1000);
    else if (!want && handle !== null) {
      cancelEvery(handle);
      handle = null;
    }
  }
  return {
    /** @param {(serverNow:number)=>void} fn @param {AbortSignal} [signal] */
    register(fn, signal) {
      fns.add(fn);
      sync();
      const off = () => {
        fns.delete(fn);
        sync();
      };
      if (signal) {
        if (signal.aborted) off();
        else signal.addEventListener('abort', off, { once: true });
      }
      return off;
    },
    /** Run every registered function once now. */
    tickNow: tick,
    /** @param {boolean} b visible and not user-paused */
    setActive(b) {
      active = b;
      sync();
    },
    get running() {
      return handle !== null;
    },
    get size() {
      return fns.size;
    },
  };
}
