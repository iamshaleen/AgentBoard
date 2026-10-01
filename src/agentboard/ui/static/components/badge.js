// @ts-check
import { h } from '../dom.js';
import { icon } from './icon.js';

const TONES = new Set(['ok', 'warn', 'bad', 'info', 'neutral']);

/**
 * Status badge: always icon + visible label; `title` is supplementary only.
 * @param {{tone:string, icon:string, label:string, title?:string, compact?:boolean}} p
 */
export function badge({ tone, icon: iconName, label, title, compact = false }) {
  if (!TONES.has(tone)) throw new Error(`badge: unknown tone "${tone}"`);
  return h(
    'span',
    { class: `badge badge--${tone}${compact ? ' badge--compact' : ''}`, title },
    icon(iconName),
    h('span', { class: 'badge-label' }, label),
  );
}
