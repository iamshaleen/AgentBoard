// @ts-check
import { h } from '../dom.js';
import { icon } from './icon.js';

/** @param {{icon?:string, title:string, body?:any, action?:any}} p */
export function empty({ icon: name = 'dash', title, body, action }) {
  return h('div', { class: 'empty' }, icon(name, { size: 24 }), h('p', { class: 'empty-title' }, title), body ? h('p', { class: 'muted' }, body) : null, action ?? null);
}
