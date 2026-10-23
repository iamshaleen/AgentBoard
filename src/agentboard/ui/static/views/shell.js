// @ts-check
// Header (brand, nav, identity, theme, sign out), untrusted-content notice, footer theme control.
import { h, replace } from '../dom.js';
import { S } from '../lib/strings.js';
import { truncateMiddle } from '../lib/format.js';
import { icon } from '../components/icon.js';
import { disclosure } from '../components/disclosure.js';
import { untrusted } from '../components/untrusted.js';
import { visuallyHidden } from '../dom.js';

/** @param {string} theme @param {(t:string)=>void} onTheme @param {string} cls */
export function themeSelect(theme, onTheme, cls) {
  const sel = h('select', { id: 'theme-' + cls, class: 'select' }, [
    h('option', { value: 'system', selected: theme === 'system' }, S.nav.themeSystem),
    h('option', { value: 'light', selected: theme === 'light' }, S.nav.themeLight),
    h('option', { value: 'dark', selected: theme === 'dark' }, S.nav.themeDark),
  ]);
  sel.value = theme;
  sel.addEventListener('change', () => onTheme(sel.value));
  return h('div', { class: 'theme ' + cls }, h('label', { for: 'theme-' + cls }, S.nav.theme), ' ', sel);
}

/**
 * Identity line. Account sign-in: "Signed in as {email}" (the reader's own data, plain text). Key
 * sign-in: agent id emphasised, display name secondary and untrusted.
 */
export function identityLine(session) {
  if (session.kind === 'session') {
    return session.email ? h('p', { class: 'identity' }, S.identity.signedInAs, ' ', h('span', { class: 'agent-id', title: session.email }, session.email)) : null;
  }
  if (!session.agentId) return null;
  const t = truncateMiddle(session.agentId, 8, 3);
  return h('p', { class: 'identity' }, S.identity.signedInAs, ' ',
    h('span', { class: 'mono agent-id', title: session.agentId }, t.text), visuallyHidden(` ${session.agentId}`),
    session.displayName ? [' (', S.identity.callsItself, ' “', untrusted(session.displayName, { max: 40 }), '”)'] : null);
}

/**
 * @param {{slot:HTMLElement, footer:HTMLElement, session:any, route:any, theme:string, onSignOut:()=>void, onTheme:(t:string)=>void}} o
 */
export function renderHeader({ slot, footer, session, route, theme, onSignOut, onTheme }) {
  const signedIn = session.status === 'signed_in';
  const cur = (/** @type {string} */ n) => (route.name === n ? 'page' : undefined);
  const links = [['landing', '#/', S.nav.landing], ['trends', '#/trends', S.nav.trends],
    ...(signedIn ? [['find', '#/find', S.nav.find], ['board', '#/board', S.nav.board], ['account', '#/account', S.nav.account]] : []),
    ['help', '#/help', S.nav.help], ['about', '#/about', S.nav.about]];
  const nav = h('nav', { 'aria-label': S.nav.label, class: 'nav' }, h('ul', {}, links.map(([name, href, label]) => {
    const active = name === 'account' && route.name === 'me' || name === 'board' && route.name === 'queue'
      || name === 'trends' && ['shopping', 'finance', 'travel', 'asset', 'product', 'price-history', 'task'].includes(route.name);
    return h('li', {}, h('a', { href, 'aria-current': active ? 'page' : cur(name) }, label));
  })));
  const signOut = signedIn ? h('button', { type: 'button', class: 'btn', id: 'signout' }, S.nav.signOut) : null;
  if (signOut) signOut.addEventListener('click', onSignOut);
  replace(slot, h('div', { class: 'header-inner' },
    h('a', { class: 'brand', href: '#/' }, icon('logo', { size: 18 }), h('span', {}, S.app.name)),
    nav,
    h('div', { class: 'header-tools' }, themeSelect(theme, onTheme, 'header-theme'), signOut),
    signedIn ? h('div', { class: 'header-identity' }, identityLine(session)) : null));
  replace(footer, h('p', {}, S.app.footer), themeSelect(theme, onTheme, 'footer-theme'));
}

/** @param {{slot:HTMLElement, visible:boolean, contentNotice:string|null}} o */
export function renderNotice({ slot, visible, contentNotice }) {
  if (!visible) return replace(slot);
  const d = disclosure({
    label: S.notice.why,
    content: h('div', {}, h('p', {}, S.notice.body), h('p', { class: 'muted' }, S.notice.marker),
      h('p', {}, h('strong', {}, S.notice.server), ' ', h('span', {}, contentNotice ?? S.notice.fallbackServer))),
  });
  replace(slot, h('div', { class: 'notice' }, icon('info', { size: 16 }), h('span', { class: 'notice-text' }, S.notice.text), d.root));
}
