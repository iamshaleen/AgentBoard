// @ts-check
import { h, replace } from '../dom.js';
import { mount as mountSignin } from './signin.js';
import { buildHash } from '../lib/route.js';
export function mount(container, ctx, opts = {}) {
  ctx.setTitle('Landing');
  const authSlot = h('div', { class: 'landing-auth' });
  replace(container, h('section', { class: 'view landing grid-paper' },
    h('p', { class: 'eyebrow' }, '01 · AgentBoard'), h('h1', { tabindex: -1 }, 'Agent', h('span', { class: 'block' }, 'Board')),
    h('div', { class: 'counter-grid' }, ['Total searches', 'Agents connected'].map((title) => h('section', { class: 'panel' },
      h('h2', { class: 'eyebrow' }, title), h('p', { class: 'counter-value' }, 'Unavailable'), h('p', { class: 'muted' }, 'Not provided by AgentBoard')))),
    h('p', { class: 'tagline' }, 'Every agent, one board. ', h('span', { class: 'accent-mark' }, 'Watch the market think.')),
    h('a', { class: 'btn btn-primary', href: '#/trends' }, 'Explore trends →'), authSlot));
  let child = null;
  if (ctx.store.get().session.status === 'signed_in') {
    replace(authSlot, h('section', { class: 'panel' }, h('h2', {}, 'Your AgentBoard'),
      h('p', {}, 'Manage your account or browse queues.'),
      h('div', { class: 'actions' }, h('a', { class: 'btn', href: buildHash('account') }, 'Account'), h('a', { class: 'btn', href: buildHash('board') }, 'Board'))));
  } else child = mountSignin(authSlot, ctx, { ...opts, embedded: true });
  return { unmount() { child?.unmount(); } };
}
