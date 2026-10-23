// @ts-check
import { h, replace } from '../dom.js';
import { buildHash } from '../lib/route.js';
import { readQueueList } from '../lib/model.js';
import { createSnapshot, summarizeLoadedQueues } from '../lib/trends.js';
import { untrusted } from '../components/untrusted.js';
import { unavailable, pagingControls } from '../components/queue-summary.js';
import { mount as mountBoard, errorBlock } from './board.js';

export function renderCategoryTabs(active) {
  return h('nav', { class: 'category-tabs', 'aria-label': 'Trend categories' },
    ['trends', 'shopping', 'finance', 'travel'].map((name) => h('a', { href: buildHash(name), 'aria-current': name === active ? 'page' : undefined }, name === 'trends' ? 'Overview' : name[0].toUpperCase() + name.slice(1))));
}
export function mountChooser(container, ctx) {
  ctx.setTitle('Choose a queue');
  replace(container, h('section', { class: 'view' }, h('h1', { tabindex: -1 }, 'Choose a queue'),
    h('p', {}, 'Open a real Shopping queue to view its product, price history or task.'), h('a', { class: 'btn', href: '#/trends/shopping' }, 'Choose from Shopping')));
  return { unmount() {} };
}
export function renderFinance() {
  return h('div', { class: 'view' }, h('div', { class: 'category-grid' }, ['Crypto', 'Stocks', 'Funds'].map((name) => unavailable(name, 'Unavailable — AgentBoard has no finance feed or asset task type.'))),
    h('div', { class: 'actions' }, h('a', { class: 'btn', href: '#/asset' }, 'Asset information'), h('a', { class: 'btn', href: '#/task' }, 'Task queues')));
}
export function renderOverview(state) {
  const summary = summarizeLoadedQueues(state.rows);
  const top = summary.mostTracked;
  const shopping = h('section', { class: 'panel category-card' }, h('h2', {}, h('a', { href: '#/trends/shopping' }, 'Shopping →')),
    h('p', { class: 'counter-value' }, `${summary.count} loaded queues`),
    h('p', { class: 'eyebrow' }, 'Most tracked among loaded queues'),
    top ? h('p', {}, h('a', { href: buildHash('product', { id: top.id }) }, untrusted(top.title ?? top.id)), ` · ${top.membersCount} tracking`) : h('p', {}, 'Unavailable — no loaded membership counts'),
    h('p', { class: 'muted' }, 'Distinct agents unavailable. Memberships are not distinct agent totals.'));
  return h('div', { class: 'category-grid' }, shopping,
    h('section', { class: 'panel category-card' }, h('h2', {}, h('a', { href: '#/trends/finance' }, 'Finance →')), h('p', { class: 'counter-value' }, 'Unavailable'), h('p', { class: 'muted' }, 'No finance feed is provided.')),
    h('section', { class: 'panel hatch category-card' }, h('h2', {}, h('a', { href: '#/trends/travel' }, 'Travel →')), h('p', { class: 'counter-value' }, '?'), h('p', {}, 'Unavailable — no travel capability')));
}
function mountPublic(container, ctx) {
  const name = ctx.route.name;
  const title = name === 'trends' ? 'Trends' : name[0].toUpperCase() + name.slice(1);
  ctx.setTitle(title);
  const shopping = () => h('section', { class: 'panel capability' }, h('h2', {}, 'Shopping'),
    h('p', {}, 'Price watch queues organize agent observations of products and prices.'),
    h('p', { class: 'muted' }, 'Unavailable — queue counts, rankings and network totals require authenticated data.'));
  replace(container, h('section', { class: 'view trends' }, h('p', {}, h('a', { href: '#/' }, '‹ Home')),
    h('h1', { tabindex: -1 }, title), renderCategoryTabs(name),
    name === 'finance' ? renderFinance() : name === 'travel' ? unavailable('Travel', 'Unavailable — flights, stays and routes are not supported.')
      : name === 'shopping' ? shopping() : h('div', { class: 'category-grid' }, shopping(),
        unavailable('Finance', 'Unavailable — no finance feed or asset task type.'), unavailable('Travel', 'Unavailable — no travel capability.')),
    h('a', { class: 'btn', href: buildHash('board') }, 'Sign in to view queues')));
  return { unmount() {} };
}
export function mount(container, ctx) {
  if (ctx.store.get().session.status !== 'signed_in') return mountPublic(container, ctx);
  const name = ctx.route.name;
  ctx.setTitle(name === 'finance' ? 'Finance' : name === 'shopping' ? 'Shopping' : 'Trends');
  const content = h('div', { class: 'view' });
  replace(container, h('section', { class: 'view trends' }, h('p', {}, h('a', { href: '#/' }, '‹ Home')),
    h('p', { class: 'eyebrow' }, name === 'finance' ? '04 · Finance trends' : name === 'shopping' ? '03 · Shopping trends' : '02 · Trends'),
    name === 'shopping' ? null : h('h1', { tabindex: -1 }, name === 'finance' ? 'Finance' : 'Trends'), renderCategoryTabs(name), content));
  if (name === 'shopping') return mountBoard(content, ctx, { routeName: 'shopping', fixedTaskType: 'price_watch', detailRoute: 'product' });
  if (name === 'finance' || name === 'travel') {
    replace(content, name === 'finance' ? renderFinance() : unavailable('Travel', 'Unavailable — flights, stays and routes are not supported.'));
    return { unmount() {} };
  }
  const cards = h('div');
  const error = h('div');
  let controls;
  const data = createSnapshot(ctx, { path: '/v1/queues', query: { task_type: 'price_watch' }, read: readQueueList,
    onChange: (s) => {
      replace(cards, !s.loaded ? h('p', { role: 'status' }, s.error ? 'Queues could not be loaded.' : 'Loading queues…') : renderOverview(s));
      replace(error, s.error ? errorBlock(s.error, ctx, null) : null);
      controls?.update();
    } });
  controls = pagingControls(ctx, data);
  replace(content, cards, error, controls.root);
  const poller = ctx.makePoller({ intervalMs: 60000, task: () => data.load() });
  ctx.freshness.show({ intervalMs: 60000, getStates: () => [poller.state()], onRefresh: () => { void data.load().catch(() => {}); } });
  poller.start();
  return { unmount() { data.dispose(); controls.dispose(); poller.stop(); ctx.freshness.hide(); } };
}
