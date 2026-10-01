// @ts-check
import { h } from '../dom.js';
import { S } from '../lib/strings.js';

/**
 * Facts list (label/value pairs), returned as `div.facts-host > dl.facts`. The host is a size
 * container (see styles.css): the label column is capped (`fit-content`) and only used when the
 * HOST is wide enough, otherwise each label sits above its value. It must never be sized by the
 * viewport or by the longest label, which once squeezed the value column to 0 px (T-140).
 * Rows: [term, valueNode, {untrusted?:boolean}?]
 * @param {Array<[string, any, {untrusted?:boolean}?]>} rows
 */
export function facts(rows) {
  const dl = h('dl', { class: 'facts' });
  for (const [term, value, opts] of rows) {
    dl.appendChild(h('dt', {}, opts && opts.untrusted ? `${term} ${S.app.writtenByAgent}` : term));
    dl.appendChild(h('dd', {}, value));
  }
  return h('div', { class: 'facts-host' }, dl);
}
