// @ts-check
import { h, uid } from '../dom.js';
import { icon } from './icon.js';

/**
 * Button + hidden panel. Toggled with the `hidden` attribute.
 * @param {{label:string, content:any, open?:boolean, onToggle?:(open:boolean)=>void}} p
 */
export function disclosure({ label, content, open = false, onToggle }) {
  const pid = uid('dc');
  const panelEl = h('div', { id: pid, class: 'disclosure-panel', hidden: !open }, content);
  const btn = h('button', { type: 'button', class: 'disclosure-btn', 'aria-expanded': String(open), 'aria-controls': pid }, icon('chevron'), h('span', {}, label));
  btn.addEventListener('click', () => {
    const now = btn.getAttribute('aria-expanded') !== 'true';
    btn.setAttribute('aria-expanded', String(now));
    if (now) panelEl.removeAttribute('hidden');
    else panelEl.setAttribute('hidden', '');
    if (onToggle) onToggle(now);
  });
  return { root: h('div', { class: 'disclosure' }, btn, panelEl), button: btn, panel: panelEl };
}
