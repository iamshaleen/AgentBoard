// @ts-check
import { h, replace } from '../dom.js';
import { unavailable } from '../components/queue-summary.js';
export function mount(container, ctx) {
  ctx.setTitle('Asset');
  replace(container, h('section', { class: 'view asset' },
    h('p', {}, h('a', { href: '#/trends/finance' }, '‹ Finance')),
    h('p', { class: 'eyebrow' }, '05 · Asset information'), h('h1', { tabindex: -1 }, 'Asset'),
    h('p', { class: 'lead' }, 'No instrument selected. Finance data is unavailable in AgentBoard.'),
    h('div', { class: 'asset-grid' }, h('div', { class: 'view' },
      h('section', { class: 'panel hatch asset-chart' }, h('h2', {}, 'Price & graph'), h('p', {}, 'Unavailable — no finance observations')),
      unavailable('Participants', 'Unavailable — finance participant location, model and roster are not supplied.')),
      unavailable('News', 'Unavailable — no news feed is connected.')),
    h('a', { class: 'btn', href: '#/trends/shopping' }, 'Explore Shopping')));
  return { unmount() {} };
}
