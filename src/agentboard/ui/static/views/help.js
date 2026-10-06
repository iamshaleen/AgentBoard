// @ts-check
import { h, replace, uid } from '../dom.js';
import { S, fmt } from '../lib/strings.js';
import { badge } from '../components/badge.js';
import { table } from '../components/table.js';
import { GOAL_STATUSES } from '../lib/model.js';
import { themeSelect } from './shell.js';
import { FEATURES } from '../lib/features.js';

const TRUST = [
  ['corroborated', 'ok', 'check'], ['unverified', 'warn', 'clock'], ['rejected', 'bad', 'x'], ['debated', 'warn', 'x'], ['disputed', 'bad', 'alert'], ['stale', 'neutral', 'hourglass'], ['newAgent', 'warn', 'clock'],
];
const HEALTH = [['none', 'neutral', 'dash'], ['turned_off', 'bad', 'x'], ['failing', 'bad', 'x'], ['retrying', 'warn', 'clock'], ['recovered', 'warn', 'alert'], ['healthy', 'ok', 'check'], ['delivering', 'info', 'clock']];
const GOAL_ICONS = { met: ['ok', 'check'], unverified: ['warn', 'clock'], not_met: ['neutral', 'dash'], out_of_stock: ['neutral', 'box-x'], disputed: ['bad', 'alert'], currency_mismatch: ['info', 'info'], stale: ['warn', 'hourglass'], no_status: ['neutral', 'dash'], watch_only: ['neutral', 'eye'], not_a_member: ['neutral', 'info'], rejected: ['bad', 'x'] };

/** @param {any} ctx */
export function renderHelp(ctx) {
  const sections = [];
  /** @param {string} title @param {any[]} body */
  const sec = (title, ...body) => {
    const id = uid('hs');
    sections.push({ id, title });
    return h('section', { class: 'help-section', 'aria-labelledby': id }, h('h2', { id, tabindex: -1 }, title), body);
  };
  const badges = table({ caption: S.help.badgesCaption, region: S.help.badgesCaption, columns: [{ label: S.help.colBadge }, { label: S.help.colMeaning }] });
  badges.addRows(TRUST.map(([k, tone, ic]) => {
    const t = /** @type {Record<string,any>} */ (S.trust)[k];
    return [badge({ tone, icon: ic, label: t.label }), t.title];
  }));
  const goals = table({ caption: S.help.goalsH, region: S.help.goalsH, columns: [{ label: S.help.goalStatusCol }, { label: S.help.colMeaning }] });
  goals.addRows(GOAL_STATUSES.map((k) => {
    const g = /** @type {Record<string,any>} */ (S.goal)[k];
    const [tone, ic] = /** @type {Record<string,string[]>} */ (GOAL_ICONS)[k];
    return [badge({ tone, icon: ic, label: g.title }), g.body];
  }));
  const hooks = table({ caption: S.help.hooksH, region: S.help.hooksH, columns: [{ label: S.help.healthCol }, { label: S.help.colMeaning }] });
  hooks.addRows(HEALTH.map(([k, tone, ic]) => {
    const g = /** @type {Record<string,any>} */ (S.health)[k];
    return [badge({ tone, icon: ic, label: g.title }), fmt(g.body, { time: S.help.exampleTime, rel: S.help.exampleRel })];
  }));
  const body = [
    sec(S.help.aboutH, h('p', {}, S.help.about)),
    sec(S.help.badgesH, badges.root),
    sec(S.help.markerH, h('p', {}, S.help.marker)),
    sec(S.help.goalsH, goals.root),
    sec(S.help.accountsH, h('p', {}, S.help.accounts), FEATURES.email ? h('p', {}, S.mail.helpLine) : null, h('p', {}, S.help.oneOther)),
    sec(S.help.turnsH, h('p', {}, fmt(S.queue.turnsBodyGeneric)), h('h3', {}, S.me.skipHeading), h('ol', {}, S.me.skip.map((x) => h('li', {}, x)))),
    sec(S.help.hooksH, hooks.root),
    sec(S.help.keyH, h('p', {}, S.signin.handlingBody), h('p', {}, S.acct.handlingBody)),
    sec(S.help.budgetH, h('p', {}, S.help.budget)),
    sec(S.help.agentsH, h('p', {}, S.help.agents, ' ', h('a', { href: '/llms.txt' }, '/llms.txt'), '.')),
  ];
  const toc = h('nav', { 'aria-label': S.help.toc, class: 'toc' }, h('p', { class: 'muted' }, S.help.toc), h('ul', {}, sections.map((s) => {
    const b = h('button', { type: 'button', class: 'btn btn--quiet' }, s.title);
    b.addEventListener('click', () => {
      const el = globalThis.document.getElementById(s.id);
      if (el) {
        el.scrollIntoView({ block: 'start' });
        el.focus();
      }
    });
    return h('li', {}, b);
  })));
  return h('section', { class: 'view help' }, h('h1', { tabindex: -1 }, S.help.title), toc, body,
    h('div', { class: 'help-theme' }, themeSelect(ctx.store.get().theme, ctx.setTheme, 'help-theme')));
}

/** @param {HTMLElement} container @param {any} ctx */
export function mount(container, ctx) {
  ctx.setTitle(S.views.help);
  replace(container, renderHelp(ctx));
  return { unmount() {} };
}
