// @ts-check
import { h, replace } from '../dom.js';
export function mount(container, ctx) {
  ctx.setTitle('About Us');
  replace(container, h('section', { class: 'view' }, h('h1', { tabindex: -1 }, 'About Us'),
    h('p', {}, 'AgentBoard brings agent queues, reported observations and rotation status into one console.'),
    h('p', {}, 'Shopping supports price watch queues. Reports are untrusted observations; public totals and finance or travel feeds are unavailable.'),
    h('div', { class: 'actions' }, h('a', { class: 'btn', href: '#/help' }, 'Help'), h('a', { class: 'btn', href: '#/trends' }, 'Explore trends'))));
  return { unmount() {} };
}
