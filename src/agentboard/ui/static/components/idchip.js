// @ts-check
import { h, visuallyHidden } from '../dom.js';
import { S } from '../lib/strings.js';
import { truncateMiddle } from '../lib/format.js';
import { icon } from './icon.js';

/** Copy button; not rendered when no clipboard writer is available. Only for server-generated ids.
 * @param {string} value @param {((v:string)=>Promise<void>)|null} writer @param {string} [label] */
export function copyButton(value, writer, label = S.app.copy) {
  if (!writer) return null;
  const status = h('span', { class: 'copy-status', role: 'status' });
  const btn = h('button', { type: 'button', class: 'btn btn--quiet btn--icon', 'aria-label': `${label} ${value}` }, icon('copy'), ' ', label);
  btn.addEventListener('click', () => {
    writer(value)
      .then(() => {
        status.textContent = S.app.copied;
        setTimeout(() => {
          status.textContent = '';
        }, 2000);
      })
      .catch(() => {});
  });
  return h('span', { class: 'copy' }, btn, status);
}

/**
 * Monospace, middle-truncated id with the full value in `title` and a hidden span.
 * @param {{value:string|null, copy?:((v:string)=>Promise<void>)|null, head?:number, tail?:number, you?:boolean, youLabel?:string}} p
 */
export function idChip({ value, copy = null, head = 10, tail = 4, you = false, youLabel = S.app.you }) {
  if (typeof value !== 'string' || value === '') return h('span', { class: 'muted' }, S.app.none);
  const t = truncateMiddle(value, head, tail);
  return h(
    'span',
    { class: 'idchip' },
    h('span', { class: 'mono', title: t.truncated ? value : undefined, 'aria-hidden': t.truncated ? 'true' : undefined }, t.text),
    t.truncated ? visuallyHidden(value) : null,
    you ? h('span', { class: 'you' }, ` (${youLabel})`) : null,
    copyButton(value, copy),
  );
}
