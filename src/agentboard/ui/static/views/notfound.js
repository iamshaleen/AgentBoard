// @ts-check
import { buildHash } from '../lib/route.js';
import { h, replace } from '../dom.js';
import { S } from '../lib/strings.js';

/** @param {HTMLElement} container */
export function mount(container, ctx) {
  ctx.setTitle(S.views.notfound);
  replace(container, h('section', { class: 'view' }, h('h1', { tabindex: -1 }, S.notfound.title), h('p', {}, S.notfound.body), h('p', {}, h('a', { class: 'btn', href: buildHash('board') }, S.notfound.action))));
  return { unmount() {} };
}
