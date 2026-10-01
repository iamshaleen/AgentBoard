// @ts-check
// Credential holder: an agent API key or an account session token (`kind`). It lives only in this
// closure (memory) and, if the user opts in, in sessionStorage (the token string alone). Never
// long-term storage, cookies, URLs or logs (U-3). A key shown on the Account page is NOT held here.

export const KEY_STORAGE = 'agentboard.console.key';

/** @param {{getStorage?:()=>Storage}} [o] */
export function createAuth({ getStorage = () => globalThis.sessionStorage } = {}) {
  /** @type {string|null} */
  let key = null;
  /** @type {'key'|'session'} */
  let kind = 'key';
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
    /** @param {string} value @param {{remember?:boolean, kind?:'key'|'session'}} [opts] */
    set(value, { remember = false, kind: k = 'key' } = {}) {
      key = value;
      kind = k === 'session' ? 'session' : 'key';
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
    /** Which credential this is. After `restore()` it is unknown (`key`) until `setKind` is called with what the server said. */
    get kind() {
      return kind;
    },
    /** @param {'key'|'session'} k */
    setKind(k) {
      kind = k === 'session' ? 'session' : 'key';
    },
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
      kind = 'key';
      remembered = false;
      withStorage((s) => s.removeItem(KEY_STORAGE));
    },
  };
}
