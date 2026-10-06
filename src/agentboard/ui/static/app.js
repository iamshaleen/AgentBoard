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
import { parseHash, buildHash, takeMailToken } from './lib/route.js';
import { FEATURES } from './lib/features.js';
import { readMe } from './lib/model.js';
import { parseError } from './lib/errors.js';
import { S, fmt } from './lib/strings.js';
import { createFreshness } from './components/freshness.js';
import { renderHeader, renderNotice } from './views/shell.js';
import * as signinView from './views/signin.js';
import { signinMessage } from './views/signin.js';
import * as boardView from './views/board.js';
import * as findView from './views/find.js';
import * as queueView from './views/queue.js';
import * as meView from './views/me.js';
import * as accountView from './views/account.js';
import * as mailView from './views/mail.js';
import * as helpView from './views/help.js';
import * as notFoundView from './views/notfound.js';

const THEME_KEY = 'agentboard.console.theme';
const doc = globalThis.document;
const $ = (/** @type {string} */ id) => /** @type {HTMLElement} */ (doc.getElementById(id));

const timers = { after: (/** @type {()=>void} */ fn, /** @type {number} */ ms) => setTimeout(fn, ms), cancel: (/** @type {any} */ hd) => clearTimeout(hd) };
const auth = createAuth();
const clockSkew = createClockSkew();
const budget = createBudget({ now: () => Date.now(), timers });
/** The signed-out session record (and the shape of a signed-in one, see `sessionFrom`). */
const signedOut = () => ({
  status: 'signed_out', kind: /** @type {'key'|'session'} */ ('key'), agentId: /** @type {string|null} */ (null), displayName: /** @type {string|null} */ (null),
  email: /** @type {string|null} */ (null), userId: /** @type {string|null} */ (null), agentIds: /** @type {string[]} */ ([]),
});
const store = createStore({
  session: signedOut(),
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
/** A key just created by sign-up, handed to the Account view once and then forgotten. @type {string|null} */
let pendingKey = null;
/** @type {Promise<any>|null} */ let meInflight = null;

// UI_SPEC 10.10: a mail-link token is read from the fragment and stripped from the address before anything else runs.
/** @type {{name:string, token:string|null, info?:any}|null} */ let held = null;
function captureMailToken() {
  const t = takeMailToken(globalThis.location, globalThis.history);
  if (t && t.token !== null && FEATURES.email) held = t;
}
captureMailToken();
/** Email-verification state of the signed-in account (10.10.1). @type {{unverified:boolean, email:string|null}} */
let verif = { unverified: false, email: null };
let bannerKey = '';
/** Email to prefill on the sign-in gate after a password reset ended this tab's session. @type {string|null} */
let prefillEmail = null;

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

// ---- email verification (10.10.1)
/** @param {any} body login / sign-up / GET /v1/account body */
function setVerif(body) {
  const b = body && typeof body === 'object' ? body : {};
  verif = { unverified: mailView.isUnverified(b), email: typeof b.email === 'string' ? b.email : verif.email };
  updateBanner();
}
/** One GET /v1/account; resolves to whether the account now has a confirmed email (null when unknown). */
async function refreshVerification() {
  try {
    const { body } = await api.getAccount();
    setVerif(body);
    return body.email_verified_at === undefined ? null : body.email_verified_at !== null;
  } catch {
    return null; // no banner change: the person can still use the console
  }
}
function updateBanner() {
  const s = store.get().session;
  const show = s.status === 'signed_in' && verif.unverified;
  const email = s.email ?? verif.email;
  const key = show ? `${s.kind}|${email}` : '';
  if (key === bannerKey) return;
  bannerKey = key;
  replace($('mail-banner-slot'), show ? mailView.mailBanner({ isSession: s.kind === 'session', email, resend: { api, now: serverNow, ticker, onAlready: refreshVerification } }) : null);
}

// ---- API
const api = createApi({
  auth, budget, clockSkew,
  onAuthLost: () => {
    if (store.get().session.status === 'verifying') return;
    // on a mail-link view a re-route would replace the result: clear quietly instead
    if (['reset-password', 'verify-email'].includes(store.get().route.name)) return endSession();
    const wasSession = store.get().session.kind === 'session';
    signOutAll(wasSession ? S.acct.sessionEnded : S.signin.authLost, 'alert', wasSession ? 'email' : 'key');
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
    onSignOut: () => signOutAll(S.fresh.signedOut, 'status', st.session.kind === 'session' ? 'email' : 'key'), onTheme: setTheme,
  });
  const showNotice = st.session.status === 'signed_in' && ['board', 'find', 'queue', 'me'].includes(st.route.name);
  renderNotice({ slot: $('notice-slot'), visible: showNotice, contentNotice: st.contentNotice });
  updateBanner();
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
  return Object.assign(readMe(body), { raw: body }); // `raw` carries the two verification fields (10.10.1)
}

/** @param {ReturnType<typeof readMe>} me */
function sessionFrom(me) {
  return {
    status: 'signed_in', kind: /** @type {'key'|'session'} */ (me.isSession ? 'session' : 'key'), agentId: me.agentId, displayName: me.displayName,
    email: me.email, userId: me.userId, agentIds: me.agents.map((a) => a.agentId),
  };
}

/** Hold `token`, verify it with GET /v1/me and start the requested route. @returns {Promise<{ok:true}|{ok:false, error:any}>} */
async function enter(/** @type {string} */ token, /** @type {boolean} */ remember, /** @type {'key'|'session'} */ kind, /** @type {string|null} */ label, /** @type {any} */ info = null, /** @type {boolean} */ reroute = true) {
  auth.set(token, { remember, kind });
  store.set({ session: { ...signedOut(), status: 'verifying' } });
  try {
    const me = await verify();
    auth.setKind(me.isSession ? 'session' : 'key');
    store.set({ session: sessionFrom(me) });
    meCache.clear();
    setVerif(info ?? me.raw);
    announce(me.isSession ? fmt(S.acct.signedIn, { email: me.email ?? label ?? '' }) : fmt(S.signin.signedIn, { agent_id: me.agentId ?? '' }));
    if (reroute) startRoute();
    else renderShell();
    return { ok: true };
  } catch (e) {
    auth.clear();
    pendingKey = null;
    store.set({ session: signedOut() });
    return { ok: false, error: /** @type {any} */ (e) };
  }
}

const signIn = (/** @type {string} */ key, /** @type {boolean} */ remember) => enter(key, remember, 'key', null);

/** Email + password sign-in: the password goes to POST /v1/auth/login once and is not kept. */
async function loginWithPassword(/** @type {string} */ email, /** @type {string} */ password, /** @type {boolean} */ remember) {
  let res;
  try {
    res = await api.login(email, password);
  } catch (e) {
    return { ok: false, error: /** @type {any} */ (e) };
  }
  const token = res.body.session && res.body.session.token;
  if (typeof token !== 'string' || token === '') return { ok: false, error: parseError('parse', 'session token missing') };
  return enter(token, remember, 'session', email, res.body);
}

/** Create an account; with "Create my API key now" the key is shown once on the Account view. */
async function signUp(/** @type {string} */ email, /** @type {string} */ password, /** @type {boolean} */ createKey) {
  let res;
  try {
    res = await api.signup(email, password, createKey);
  } catch (e) {
    return { ok: false, error: /** @type {any} */ (e) };
  }
  const token = res.body.session && res.body.session.token;
  if (typeof token !== 'string' || token === '') return { ok: false, error: parseError('parse', 'session token missing') };
  const k = res.body.api_key;
  if (k && typeof k.api_key === 'string' && k.api_key !== '') {
    pendingKey = k.api_key;
    globalThis.history.replaceState(null, '', '#/account');
  }
  return enter(token, false, 'session', email, res.body);
}

function signOutAll(/** @type {string} */ message, /** @type {string} */ role, /** @type {'email'|'key'} */ tab = 'email') {
  // an account session is ended on the server too (fire-and-forget, 5 s, failure ignored)
  if (auth.has() && auth.kind === 'session') api.logout(false).catch(() => {});
  viewAbort.abort();
  budget.reset();
  auth.clear();
  meCache.clear();
  meInflight = null;
  pendingKey = null;
  verif = { unverified: false, email: null };
  for (const p of pollers) p.stop();
  pollers.clear();
  ticker.setActive(true);
  store.set({ session: signedOut(), contentNotice: null });
  if (role === 'status') announce(message);
  startRoute({ message, messageRole: role, tab });
}

/** "Sign out everywhere": ends every session of the account on the server first; a failure keeps the person signed in. */
async function signOutEverywhere() {
  try {
    await api.logout(true);
  } catch (e) {
    if (!(e && /** @type {any} */ (e).kind === 'auth')) return { ok: false, error: e };
  }
  signOutAll(S.acct.signedOutEverywhere, 'status', 'email');
  return { ok: true };
}

/** After a password reset: the server already ended every session, so clear this tab's own without a logout call or a re-route. */
function endSession() {
  const s = store.get().session;
  prefillEmail = s.kind === 'session' ? s.email : null;
  budget.reset();
  auth.clear();
  meCache.clear();
  meInflight = null;
  pendingKey = null;
  verif = { unverified: false, email: null };
  for (const p of pollers) p.stop();
  pollers.clear();
  store.set({ session: signedOut(), contentNotice: null });
  renderShell();
}

// ---- routing
function focusHeading() {
  const h1 = main.querySelector('h1');
  if (h1) {
    h1.setAttribute('tabindex', '-1');
    h1.focus();
  } else mainLandmark.focus();
}

function startRoute(/** @type {{message?:string, messageRole?:string, tab?:'email'|'key'}} */ opts = {}, /** @type {boolean} */ moveFocus = true) {
  if (current && current.unmount) current.unmount();
  viewAbort.abort();
  for (const p of pollers) p.stop();
  pollers.clear();
  freshness.hide();
  viewAbort = new AbortController();
  captureMailToken();
  let route = parseHash(globalThis.location.hash);
  if (!FEATURES.email && (route.name === 'verify-email' || route.name === 'reset-password')) {
    globalThis.history.replaceState(null, '', '#/'); // email features are off: the board (or the sign-in gate) instead
    route = parseHash('#/');
  }
  if (held && held.name !== route.name) held = null; // the token is dropped on leave
  store.set({ route });
  const st = store.get();
  // countdowns on the sign-in and Account views (retry timers) must run even if "Pause updates" was pressed elsewhere
  ticker.setActive(!st.hidden && (!st.updatesPaused || route.name === 'account' || st.session.status !== 'signed_in'));
  replace(main);
  renderShell();
  const ctx = makeCtx(route);
  const signedIn = st.session.status === 'signed_in';
  try {
    if (!signedIn && !['help', 'verify-email', 'reset-password'].includes(route.name)) {
      pendingHash = globalThis.location.hash;
      current = signinView.mount(main, ctx, prefillEmail ? { ...opts, email: prefillEmail } : opts);
      prefillEmail = null;
    } else if (route.name === 'board') current = boardView.mount(main, ctx);
    else if (route.name === 'find') current = findView.mount(main, ctx);
    else if (route.name === 'queue') current = queueView.mount(main, ctx);
    else if (route.name === 'me') current = meView.mount(main, ctx);
    else if (route.name === 'account') current = accountView.mount(main, ctx);
    else if (route.name === 'help') current = helpView.mount(main, ctx);
    else if (route.name === 'verify-email') current = mailView.mountVerify(main, ctx);
    else if (route.name === 'reset-password') current = mailView.mountReset(main, ctx);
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
    loginWithPassword,
    signUp,
    signOutEverywhere,
    mailToken: () => (held && held.name === route.name ? held.token : null),
    // the inspect result lives with the token, so a re-render or sign-out never asks again (10.12.2)
    mailInfo: () => (held && held.name === route.name ? held.info ?? null : null),
    setMailInfo(/** @type {any} */ info) {
      if (held && held.name === route.name) held.info = info;
    },
    dropMailToken() {
      held = null;
    },
    refreshVerification,
    endSession,
    signOut: () => signOutAll(S.fresh.signedOut, 'status', 'email'),
    // a session made inside a mail view (10.12.2): held without re-routing, so the result stays on screen
    adoptSession: (/** @type {string} */ tok, /** @type {string} */ mail, /** @type {any} */ body) => enter(tok, false, 'session', mail, body, false),
    noteAccount: setVerif,
    mailPending: () => verif.unverified,
    takePendingKey() {
      const k = pendingKey;
      pendingKey = null;
      return k;
    },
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
    const wasSession = String(auth.get()).startsWith('abs_');
    store.set({ session: { ...signedOut(), status: 'verifying' } });
    renderShell();
    replace(main, h('p', { class: 'muted', role: 'status' }, wasSession ? S.acct.verifying : S.signin.verifying));
    try {
      const me = await verify();
      auth.setKind(me.isSession ? 'session' : 'key');
      store.set({ session: sessionFrom(me) });
      setVerif(me.raw);
      startRoute({}, false);
      return;
    } catch (e) {
      const err = /** @type {any} */ (e);
      store.set({ session: signedOut() });
      const tab = wasSession ? 'email' : 'key';
      if (err && err.kind === 'auth') startRoute({ message: wasSession ? S.acct.savedGone : S.signin.savedGone, messageRole: 'status', tab }, false);
      else startRoute({ message: signinMessage(err), messageRole: 'alert', tab }, false);
      return;
    }
  }
  startRoute({}, false);
}
boot();
