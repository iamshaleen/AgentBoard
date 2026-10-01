// @ts-check
import { h, uid } from '../dom.js';

/**
 * @param {{title:any, headingLevel?:2|3, id?:string, className?:string, tag?:'section'|'article', children?:any[]}} p
 */
export function panel({ title, headingLevel = 2, id, className = '', tag = 'section', children = [] }) {
  const hid = uid('ph');
  const heading = h(headingLevel === 3 ? 'h3' : 'h2', { id: hid, class: 'panel-title' }, title);
  return h(tag, { id, class: ('panel ' + className).trim(), 'aria-labelledby': hid }, heading, children);
}
