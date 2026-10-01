// @ts-check
// Boot: theme, session, router, shell wiring, visibility/online handling, shared ticker.
import { createAuth } from './auth.js';
import { createApi } from './api.js';
import { h, replace } from './dom.js';
import { createBudget } from './lib/budget.js';
import { createClockSkew } from './lib/clock.js';
import { createPoller } from './lib/scheduler.js';
import { createStore, createTtlCache } from './lib/store.js';
import { createTicker } from './lib/ticker.js';
import { parseHash, buildHash } from './lib/route.js';
import { readMe } from './lib/model.js';
import { S, fmt } from './lib/strings.js';
import { createFreshness } from './components/freshness.js';
import { renderHeader, renderNotice } from './views/shell.js';
import * as signinView from './views/signin.js';
import { signinMessage } from './views/signin.js';
import * as boardView from './views/board.js';
import * as findView from './views/find.js';
import * as queueView from './views/queue.js';
import * as meView from './views/me.js';
import * as helpView from './views/help.js';
import * as notFoundView from './views/notfound.js';

const THEME_KEY = 'agentboard.console.theme';
const doc = globalThis.document;
const $ = (/** @type {string} */ id) => /** @type {HTMLElement} */ (doc.getElementById(id));

const timers = { after: (/** @type {()=>void} */ fn, /** @type {number} */ ms) => setTimeout(fn, ms), cancel: (/** @type {any} */ hd) => clearTimeout(hd) };
const auth = createAuth();
const clockSkew = createClockSkew();
const budget = createBudget({ now: () => Date.now(), timers });
const store = createStore({
  session: { status: 'signed_out', agentId: /** @type {string|null} */ (null), displayName: /** @type {string|null} */ (null) },
  theme: 'system',
  net: { online: globalThis.navigator.onLine !== false },
  updatesPaused: false,
  hidden: doc.hidden === true,
  route: /** @type {any} */ (parseHash(globalThis.location.hash)),
  contentNotice: /** @type {string|null} */ (null),
});
const serverNow = () => Date.now() + clockSkew.offset();
const ticker = createTicker({ every: (fn, ms) => setInterval(fn, ms), cancelEvery: (hd) => clearInterval(hd), now: serverNow });
const meCache = createTtlCache({ ttlMs: 300000, now: () => Date.now() });
let viewAbort = new AbortController();
/** @type {{unmount?:()=>void}|null} */ let current = null;
/** @type {Set<any>} */ const pollers = new Set();
/** @type {string[]} */ let knownTaskTypes = [];
let pendingHash = '';
/** @type {Promise<any>|null} */ let meInflight = null;

const mainLandmark = $('main'); // <main>: skip-link target, holds the notice + freshness slots
const main = $('view'); // where the current view is mounted
const live = $('live');

function announce(/** @type {string} */ text) {
  live.textContent = '';
  setTimeout(() => {
    live.textContent = text;
  }, 50);
}

function setTitle(/** @type {string} */ name) {
  doc.title = name + S.app.titleSuffix;
}

// ---- API
const api = createApi({
  auth, budget, clockSkew,
  onAuthLost: () => {
    if (store.get().session.status === 'verifying') return;
    signOutAll(S.signin.authLost, 'alert');
  },
});

// ---- theme
function applyTheme(/** @type {string} */ theme) {
  const root = doc.documentElement;
  if (theme === 'light' || theme === 'dark') root.setAttribute('data-theme', theme);
  else root.removeAttribute('data-theme');
}
function setTheme(/** @type {string} */ theme) {
  const t = ['light', 'dark'].includes(theme) ? theme : 'system';
  store.set({ theme: t });
  applyTheme(t);
  try {
    if (t === 'system') globalThis.sessionStorage.removeItem(THEME_KEY);
    else globalThis.sessionStorage.setItem(THEME_KEY, t);
  } catch {
    /* not remembered */
  }
  renderShell();
}
try {
  const saved = globalThis.sessionStorage.getItem(THEME_KEY);
  if (saved === 'light' || saved === 'dark') {
    store.set({ theme: saved });
    applyTheme(saved);
  }
} catch {
  /* ignore */
}

// ---- freshness / notice / shell
const freshness = createFreshness({ slot: $('freshness-slot'), now: serverNow, ticker, announce, store });

function renderShell() {
  const st = store.get();
  renderHeader({
    slot: $('site-header'), footer: $('site-footer'), session: st.session, route: st.route, theme: st.theme,
    onSignOut: () => signOutAll(S.fresh.signedOut, 'status'), onTheme: setTheme,
  });
  const showNotice = st.session.status === 'signed_in' && ['board', 'find', 'queue', 'me'].includes(st.route.name);
  renderNotice({ slot: $('notice-slot'), visible: showNotice, contentNotice: st.contentNotice });
}

// ---- pollers
function applyPollerFlags(/** @type {any} */ p) {
  const st = store.get();
  p.setOnline(st.net.online);
  p.setHidden(st.hidden);
  p.setPaused(st.updatesPaused);
}
store.subscribe((s, prev) => {
  if (s.net.online !== prev.net.online || s.hidden !== prev.hidden || s.updatesPaused !== prev.updatesPaused) {
    for (const p of pollers) {
      if (s.net.online !== prev.net.online) p.setOnline(s.net.online);
      if (s.hidden !== prev.hidden) p.setHidden(s.hidden);
      if (s.updatesPaused !== prev.updatesPaused) p.setPaused(s.updatesPaused);
    }
    ticker.setActive(!s.hidden && !s.updatesPaused);
    freshness.update();
  }
});

// ---- session
async function verify(/** @type {AbortSignal|undefined} */ signal) {
  const { body } = await api.get('/v1/me', { limit: 1 }, { priority: 'interactive', signal });
  return readMe(body);
}

async function signIn(/** @type {string} */ key, /** @type {boolean} */ remember) {
  auth.set(key, { remember });
  store.set({ session: { status: 'verifying', agentId: null, displayName: null } });
  try {
    const me = await verify();
    store.set({ session: { status: 'signed_in', agentId: me.agentId, displayName: me.displayName } });
    meCache.clear();
    announce(fmt(S.signin.signedIn, { agent_id: me.agentId }));
    startRoute();
    return { ok: true };
  } catch (e) {
    auth.clear();
    store.set({ session: { status: 'signed_out', agentId: null, displayName: null } });
    return { ok: false, error: /** @type {any} */ (e) };
  }
}

function signOutAll(/** @type {string} */ message, /** @type {string} */ role) {
  viewAbort.abort();
  budget.reset();
  auth.clear();
  meCache.clear();
  meInflight = null;
  for (const p of pollers) p.stop();
  pollers.clear();
  ticker.setActive(true);
  store.set({ session: { status: 'signed_out', agentId: null, displayName: null }, contentNotice: null });
  if (role === 'status') announce(message);
  startRoute({ message, messageRole: role });
}

// ---- routing
function focusHeading() {
  const h1 = main.querySelector('h1');
  if (h1) {
    h1.setAttribute('tabindex', '-1');
    h1.focus();
  } else mainLandmark.focus();
}

function startRoute(/** @type {{message?:string, messageRole?:string}} */ opts = {}, /** @type {boolean} */ moveFocus = true) {
  if (current && current.unmount) current.unmount();
  viewAbort.abort();
  for (const p of pollers) p.stop();
  pollers.clear();
  freshness.hide();
  viewAbort = new AbortController();
  const route = parseHash(globalThis.location.hash);
  store.set({ route });
  const st = store.get();
  replace(main);
  renderShell();
  const ctx = makeCtx(route);
  const signedIn = st.session.status === 'signed_in';
  try {
    if (!signedIn && route.name !== 'help') {
      pendingHash = globalThis.location.hash;
      current = signinView.mount(main, ctx, opts);
    } else if (route.name === 'board') current = boardView.mount(main, ctx);
    else if (route.name === 'find') current = findView.mount(main, ctx);
    else if (route.name === 'queue') current = queueView.mount(main, ctx);
    else if (route.name === 'me') current = meView.mount(main, ctx);
    else if (route.name === 'help') current = helpView.mount(main, ctx);
    else current = notFoundView.mount(main, ctx);
  } catch {
    crash();
    return;
  }
  if (moveFocus) {
    const target = /** @type {any} */ (current) && /** @type {any} */ (current).focusTarget;
    if (target) target.focus();
    else focusHeading();
  }
}

function crash() {
  replace(main, h('section', { class: 'view' }, h('h1', { tabindex: -1 }, S.app.name), h('p', { role: 'alert' }, S.app.crashed)));
  freshness.hide();
}

function makeCtx(/** @type {any} */ route) {
  const signal = viewAbort.signal;
  return {
    api, store, route, signal, announce, setTitle, freshness, budget, meCache, ticker,
    now: serverNow,
    toLocal: (/** @type {number} */ serverMs) => serverMs - clockSkew.offset(),
    timers,
    copy: globalThis.navigator.clipboard && typeof globalThis.navigator.clipboard.writeText === 'function' ? (/** @type {string} */ v) => globalThis.navigator.clipboard.writeText(v) : null,
    signIn,
    setTheme,
    setContentNotice(/** @type {string|null} */ n) {
      if (n !== store.get().contentNotice) {
        store.set({ contentNotice: n });
        renderNotice({ slot: $('notice-slot'), visible: ['board', 'find', 'queue', 'me'].includes(store.get().route.name), contentNotice: n });
      }
    },
    replaceHash(/** @type {string} */ hash) {
      if (globalThis.location.hash !== hash) globalThis.history.replaceState(null, '', hash === '#/' ? '#/' : hash);
    },
    noteTaskTypes(/** @type {string[]} */ t) {
      knownTaskTypes = [...new Set([...knownTaskTypes, ...t])];
    },
    knownTaskTypes: () => knownTaskTypes,
    setMe(/** @type {any} */ me) {
      meCache.set('me', me);
    },
    /** Cached `/v1/me` (5 min TTL), single flight. */
    getMe(/** @type {AbortSignal|undefined} */ sig) {
      const hit = meCache.get('me');
      if (hit) return Promise.resolve(hit);
      if (!meInflight) {
        meInflight = api.get('/v1/me', { limit: 100 }, { signal: sig }).then(({ body }) => {
          const me = readMe(body);
          meCache.set('me', me);
          return me;
        }).finally(() => {
          meInflight = null;
        });
      }
      return meInflight;
    },
    makePoller({ task, intervalMs }) {
      const p = createPoller({
        task, intervalMs, timers, now: () => Date.now(), random: Math.random, onState: () => freshness.update(),
      });
      pollers.add(p);
      applyPollerFlags(p);
      signal.addEventListener('abort', () => {
        p.stop();
        pollers.delete(p);
      }, { once: true });
      return p;
    },
    buildHash,
  };
}

// ---- events
globalThis.addEventListener('hashchange', () => {
  startRoute();
});
doc.addEventListener('visibilitychange', () => {
  store.set({ hidden: doc.hidden === true });
});
globalThis.addEventListener('online', () => store.set({ net: { online: true } }));
globalThis.addEventListener('offline', () => store.set({ net: { online: false } }));
globalThis.addEventListener('error', () => crash());
globalThis.addEventListener('unhandledrejection', (ev) => {
  const r = /** @type {any} */ (ev.reason);
  if (r && (r.name === 'AbortError' || r.kind)) {
    ev.preventDefault();
    return;
  }
  crash();
});
const skip = doc.querySelector('.skip-link');
if (skip) {
  skip.addEventListener('click', (ev) => {
    ev.preventDefault();
    mainLandmark.focus();
  });
}

// ---- boot
async function boot() {
  if (auth.restore()) {
    store.set({ session: { status: 'verifying', agentId: null, displayName: null } });
    renderShell();
    replace(main, h('p', { class: 'muted', role: 'status' }, S.signin.verifying));
    try {
      const me = await verify();
      store.set({ session: { status: 'signed_in', agentId: me.agentId, displayName: me.displayName } });
      startRoute({}, false);
      return;
    } catch (e) {
      const err = /** @type {any} */ (e);
      store.set({ session: { status: 'signed_out', agentId: null, displayName: null } });
      if (err && err.kind === 'auth') startRoute({ message: S.signin.savedGone, messageRole: 'status' }, false);
      else startRoute({ message: signinMessage(err), messageRole: 'alert' }, false);
      return;
    }
  }
  startRoute({}, false);
}
boot();
