// @ts-check
// API-key holder. The key lives only in this closure (memory) and, if the user opts in,
// in sessionStorage. Never long-term storage, cookies, URLs or logs (U-3).

export const KEY_STORAGE = 'agentboard.console.key';

/** @param {{getStorage?:()=>Storage}} [o] */
export function createAuth({ getStorage = () => globalThis.sessionStorage } = {}) {
  /** @type {string|null} */
  let key = null;
  let remembered = false;

  /** @param {(s:Storage)=>any} fn */
  function withStorage(fn) {
    try {
      const s = getStorage();
      if (s) return fn(s);
    } catch {
      /* storage unavailable: behave as not remembered */
    }
    return undefined;
  }

  return {
    /** @param {string} value @param {{remember?:boolean}} [opts] */
    set(value, { remember = false } = {}) {
      key = value;
      remembered = false;
      if (remember) {
        const ok = withStorage((s) => {
          s.setItem(KEY_STORAGE, value);
          return true;
        });
        remembered = ok === true;
      }
    },
    get: () => key,
    has: () => key !== null,
    get remembered() {
      return remembered;
    },
    /** Load a remembered key into memory. @returns {boolean} */
    restore() {
      const v = withStorage((s) => s.getItem(KEY_STORAGE));
      if (typeof v === 'string' && v !== '') {
        key = v;
        remembered = true;
        return true;
      }
      return false;
    },
    clear() {
      key = null;
      remembered = false;
      withStorage((s) => s.removeItem(KEY_STORAGE));
    },
  };
}
