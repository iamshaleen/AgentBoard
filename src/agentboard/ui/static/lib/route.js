// @ts-check
// Hash routing: pure parse/build with per-route query allow-lists.

const QUEUE_ID = /^[A-Za-z0-9_-]{1,64}$/;
const FORBIDDEN = new Set(['key', 'api_key', 'apikey', 'token', 'authorization']);
const ALLOWED = {
  board: ['q', 'state', 'archived', 'task_type'],
  shopping: ['q', 'state', 'archived', 'task_type'],
  find: ['task_type', 'gtin', 'upc', 'ean', 'isbn', 'brand', 'mpn', 'model'],
};

/** @param {string} id */
export function isQueueId(id) {
  return typeof id === 'string' && QUEUE_ID.test(id);
}

/** @param {string} s */
function safeDecode(s) {
  try {
    return decodeURIComponent(s);
  } catch {
    return null;
  }
}

/**
 * @param {string} name
 * @param {Iterable<[string,string]>} pairs
 * @returns {Record<string,string>}
 */
function filterQuery(name, pairs) {
  const allow = /** @type {Record<string,string[]>} */ (ALLOWED)[name];
  /** @type {Record<string,string>} */
  const out = {};
  if (!allow) return out;
  for (const [k, v] of pairs) {
    const key = String(k).toLowerCase();
    if (FORBIDDEN.has(key) || !allow.includes(key)) continue;
    const val = String(v).trim().slice(0, 200);
    if (val !== '') out[key] = val;
  }
  if (name === 'shopping') out.task_type = 'price_watch';
  return out;
}

/**
 * @param {string} hash
 * @returns {{name:'board'|'find'|'queue'|'me'|'account'|'help'|'about'|'verify-email'|'reset-password'|'landing'|'trends'|'shopping'|'finance'|'travel'|'asset'|'product'|'price-history'|'task'|'notfound', params:{id?:string}, query:Record<string,string>}}
 */
export function parseHash(hash) {
  let h = String(hash ?? '');
  if (h.startsWith('#')) h = h.slice(1);
  if (h === '') h = '/';
  const qi = h.indexOf('?');
  const path = qi >= 0 ? h.slice(0, qi) : h;
  const qs = qi >= 0 ? h.slice(qi + 1) : '';
  const notfound = /** @type {const} */ ({ name: 'notfound', params: {}, query: {} });
  if (!path.startsWith('/')) return notfound;
  const parts = path.split('/').slice(1);
  if (parts.length && parts[parts.length - 1] === '' && parts.length > 1) parts.pop();
  const pairs = qs ? [...new URLSearchParams(qs).entries()] : [];
  if (parts.length === 1 && parts[0] === '') {
    const query = filterQuery('board', pairs);
    return { name: Object.keys(query).length ? 'board' : 'landing', params: {}, query };
  }
  if (parts.length === 1 && parts[0] === 'board') return { name: 'board', params: {}, query: filterQuery('board', pairs) };
  if (parts.length === 1 && ['landing', 'trends', 'asset', 'product', 'price-history', 'task'].includes(parts[0])) return { name: parts[0], params: {}, query: {} };
  if (parts.length === 2 && parts[0] === 'trends' && ['shopping', 'finance', 'travel'].includes(parts[1])) return { name: parts[1], params: {}, query: filterQuery(parts[1], pairs) };
  if (parts.length === 1 && parts[0] === 'find') return { name: 'find', params: {}, query: filterQuery('find', pairs) };
  if (parts.length === 1 && parts[0] === 'me') return { name: 'me', params: {}, query: {} };
  if (parts.length === 1 && parts[0] === 'account') return { name: 'account', params: {}, query: {} };
  if (parts.length === 1 && parts[0] === 'help') return { name: 'help', params: {}, query: {} };
  if (parts.length === 1 && parts[0] === 'about') return { name: 'about', params: {}, query: {} };
  if (parts.length === 1 && (parts[0] === 'verify-email' || parts[0] === 'reset-password')) return { name: parts[0], params: {}, query: {} };
  if (parts.length === 2 && ['queue', 'product', 'price-history', 'task'].includes(parts[0])) {
    const id = safeDecode(parts[1]);
    if (id !== null && QUEUE_ID.test(id)) return { name: parts[0], params: { id }, query: {} };
  }
  return notfound;
}

/** encodeURIComponent plus the characters it leaves alone that the href allow-list rejects. @param {string} s */
function enc(s) {
  return encodeURIComponent(s).replace(/[!'()*]/g, (c) => '%' + c.charCodeAt(0).toString(16).toUpperCase());
}

/**
 * @param {string} name
 * @param {{id?:string}} [params]
 * @param {Record<string,string>} [query]
 */
export function buildHash(name, params = {}, query = {}) {
  if (['queue', 'product', 'price-history', 'task'].includes(name)) {
    if (!params.id && name !== 'queue') return '#/' + name;
    if (!params.id || !QUEUE_ID.test(params.id)) throw new Error('route: invalid queue id');
    return '#/' + name + '/' + encodeURIComponent(params.id);
  }
  if (name === 'landing') return '#/';
  if (['trends', 'asset', 'about'].includes(name)) return '#/' + name;
  if (name === 'finance' || name === 'travel') return '#/trends/' + name;
  if (name === 'me') return '#/me';
  if (name === 'account') return '#/account';
  if (name === 'help') return '#/help';
  if (name === 'verify-email' || name === 'reset-password') return '#/' + name;
  const q = filterQuery(name, Object.entries(query));
  const qs = Object.entries(q)
    .map(([k, v]) => enc(k) + '=' + enc(v))
    .join('&');
  if (name === 'shopping') return '#/trends/shopping' + (qs ? '?' + qs : '');
  if (name === 'find') return '#/find' + (qs ? '?' + qs : '');
  if (name === 'board') return '#/board' + (qs ? '?' + qs : '');
  return '#/' + (qs ? '?' + qs : '');
}

/**
 * UI_SPEC 10.10: the one place a secret may sit in the address. On the two mail-link routes, read `token` from the
 * fragment and at once replace the entry with the bare route, so the address (and history) never keeps it.
 * @param {{hash:string}} loc @param {{replaceState:(a:null, b:string, c:string)=>void}} hist
 * @returns {{name:string, token:string|null}|null}
 */
export function takeMailToken(loc, hist) {
  const raw = String(loc.hash ?? '');
  const qi = raw.indexOf('?');
  const route = parseHash(qi >= 0 ? raw.slice(0, qi) : raw).name;
  if (route !== 'verify-email' && route !== 'reset-password') return null;
  if (qi < 0) return { name: route, token: null };
  const token = new URLSearchParams(raw.slice(qi + 1)).get('token');
  hist.replaceState(null, '', '#/' + route);
  return { name: route, token: token === null || token === '' ? null : token.slice(0, 200) };
}
