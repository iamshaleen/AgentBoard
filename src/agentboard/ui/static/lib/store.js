// @ts-check
// Tiny observable store and TTL cache. Time is injected.

/** @template T @param {T} initial */
export function createStore(initial) {
  let state = initial;
  /** @type {Set<(s:T, prev:T)=>void>} */
  const subs = new Set();
  return {
    get: () => state,
    /** @param {Partial<T>|((s:T)=>Partial<T>)} patchOrFn */
    set(patchOrFn) {
      const patch = typeof patchOrFn === 'function' ? patchOrFn(state) : patchOrFn;
      let changed = false;
      for (const k of Object.keys(patch)) {
        if (!Object.is(/** @type {any} */ (state)[k], /** @type {any} */ (patch)[k])) changed = true;
      }
      if (!changed) return;
      const prev = state;
      state = { ...state, ...patch };
      for (const fn of [...subs]) fn(state, prev);
    },
    /** @param {(s:T, prev:T)=>void} fn */
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
  };
}

/** @param {{ttlMs:number, now:()=>number}} o */
export function createTtlCache({ ttlMs, now }) {
  /** @type {Map<string,{value:any, at:number}>} */
  const m = new Map();
  return {
    /** @param {string} key */
    get(key) {
      const e = m.get(key);
      if (!e) return undefined;
      if (now() - e.at >= ttlMs) {
        m.delete(key);
        return undefined;
      }
      return e.value;
    },
    /** @param {string} key @param {any} value */
    set(key, value) {
      m.set(key, { value, at: now() });
    },
    /** @param {string} key */
    delete(key) {
      m.delete(key);
    },
    clear() {
      m.clear();
    },
    get size() {
      return m.size;
    },
  };
}
