// @ts-check
import { h } from '../dom.js';
import { S } from '../lib/strings.js';
import { icon } from './icon.js';
import { disclosure } from './disclosure.js';

/**
 * @param {{tone:string, title?:string, body?:any, details?:string[], role?:string, actions?:any[], iconName?:string}} p
 */
export function banner({ tone, title, body, details, role, actions, iconName }) {
  const icons = /** @type {Record<string,string>} */ ({ bad: 'alert', warn: 'alert', info: 'info', ok: 'check', neutral: 'info' });
  const el = h('div', { class: `banner banner--${tone}`, role }, icon(iconName ?? icons[tone] ?? 'info', { size: 16 }),
    h('div', { class: 'banner-body' },
      title ? h('p', { class: 'banner-title' }, title) : null,
      body ? h('p', {}, body) : null,
      details && details.length ? disclosure({ label: S.app.details, content: h('ul', { class: 'plain' }, details.map((d) => h('li', { class: 'mono' }, d))) }).root : null,
      actions && actions.length ? h('div', { class: 'banner-actions' }, actions) : null));
  return el;
}
