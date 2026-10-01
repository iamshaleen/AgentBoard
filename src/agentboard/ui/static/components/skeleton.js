// @ts-check
import { h, visuallyHidden } from '../dom.js';
import { S } from '../lib/strings.js';

/** @param {{rows?:number, kind?:'row'|'card'|'line'}} p */
export function skeleton({ rows = 3, kind = 'row' } = {}) {
  const blocks = [];
  for (let i = 0; i < rows; i += 1) blocks.push(h('div', { class: `skel skel--${kind}`, 'aria-hidden': 'true' }));
  return h('div', { class: 'skeleton', 'aria-busy': 'true' }, visuallyHidden(S.app.loading), blocks);
}
