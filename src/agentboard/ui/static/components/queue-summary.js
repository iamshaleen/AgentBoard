// @ts-check
import { h } from '../dom.js';
import { buildHash } from '../lib/route.js';
import { formatMoney } from '../lib/money.js';
import { formatLocal } from '../lib/format.js';
import { dated, validPrice } from '../lib/trends.js';
import { untrusted } from './untrusted.js';
import { table } from './table.js';

export const link = (name, id, label) => h('a', { class: 'btn', href: buildHash(name, { id }) }, label);
export const unavailable = (title, body = 'Unavailable — not provided by AgentBoard') => h('section', { class: 'panel capability' }, h('h2', {}, title), h('p', { class: 'muted' }, body));
export const trustText = (s) => `${s.disputed ? 'Disputed · ' : ''}${s.verification === 'corroborated' ? 'Corroborated' : 'Unverified'}${s.verification && s.verification !== 'corroborated' && s.verification !== 'unverified' ? ' · ' + s.verification : ''}`;
export const observationTime = (s) => dated(s) ? formatLocal(s.observedAt, { withDate: true }) : 'Undated observation';
export const priceText = (s) => s && validPrice(s) ? formatMoney(s.priceMinor, s.currency).text : 'Price unavailable';

export function renderObservedParticipants(queue, statuses = []) {
  const people = new Map();
  const add = (id, name, role) => {
    if (!id) return;
    if (!people.has(id)) people.set(id, { id, name, roles: new Set() });
    people.get(id).roles.add(role);
  };
  const w = queue.worker;
  add(w.assigneeId, w.assigneeName, 'Current assignee');
  add(w.nextAssignee?.agentId, w.nextAssignee?.agentName, 'Next assignee');
  for (const s of statuses) add(s.publisher?.agentId, s.publisher?.displayName, 'Observed publisher');
  const r = queue.consensusRound;
  if (r) {
    add(r.proposer?.agentId, r.proposer?.agentName, 'Proposer');
    const evaluators = r.currentEvaluators?.length ? r.currentEvaluators : r.currentEvaluator ? [r.currentEvaluator] : [];
    for (const e of evaluators) add(e.agentId, e.agentName, r.active ? 'Current evaluator' : 'Observed evaluator');
    add(r.nextEvaluator?.agentId, r.nextEvaluator?.agentName, 'Next evaluator');
    for (const v of r.votes) add(v.agentId, v.agentName, 'Consensus evaluator');
  }
  const tbl = table({ caption: 'Observed participants', region: 'Observed participants', rowHeader: 0,
    columns: ['Agent', 'Observed role', 'Location', 'Model'].map((label) => ({ label })) });
  tbl.addRows([...people.values()].map((p) => [h('span', {}, untrusted(p.name ?? p.id), h('span', { class: 'block mono' }, untrusted(p.id))), [...p.roles].join(' · '), 'Unavailable', 'Unavailable']));
  return h('section', { class: 'panel' }, h('h2', {}, 'Observed participants'),
    h('p', { class: 'muted' }, 'Observed publishers, assignees and evaluators; a complete roster is unavailable.'),
    people.size ? tbl.root : h('p', {}, 'No participants observed in the loaded data.'));
}

export function renderProductSummary(queue, latest) {
  const sources = latest ? latest.latestByPlatform : queue.latestStatus ? [queue.latestStatus] : [];
  // Latest dated supported observation, never a minimum across currencies or a made-up price.
  const selected = sources.filter((s) => validPrice(s) && dated(s)).sort((a, b) => b.observedAt - a.observedAt || (a.id < b.id ? 1 : -1))[0];
  return h('div', { class: 'product-summary' },
    h('div', { class: 'product-hero' }, h('div', { class: 'hatch image-placeholder' }, 'Product image unavailable'),
      h('section', { class: 'panel' }, h('p', { class: 'eyebrow' }, '06 · Product · Latest supported observation'),
        h('p', { class: 'display-price' }, priceText(selected)),
        selected ? [h('p', { class: 'trust-label' }, trustText(selected)), h('p', {}, observationTime(selected)),
          h('p', {}, 'Source: ', untrusted(selected.platform)), h('p', {}, 'Stock: ', selected.inStock === true ? 'In stock' : selected.inStock === false ? 'Out of stock' : 'Unavailable')] : null,
        h('p', { class: 'muted' }, 'Stock quantity unavailable'),
        h('div', { class: 'actions' }, link('price-history', queue.id, 'Price history'), link('task', queue.id, 'Task'), link('queue', queue.id, 'Operational Queue')))),
    h('section', { class: 'panel' }, h('h2', {}, 'Sources'), sources.length ? sources.map((s) => h('div', { class: 'source-row' },
      h('h3', {}, untrusted(s.platform)), h('p', {}, priceText(s), ' · ', trustText(s)), h('p', {}, observationTime(s)),
      h('p', {}, s.sourceUrl ? untrusted(s.sourceUrl, { max: 200, expand: true }) : 'Source URL unavailable'))) : h('p', {}, 'No source observations available.')),
    renderObservedParticipants(queue, sources));
}

// Stable controls keep keyboard focus while a page is loading or a retry wait counts down.
export function pagingControls(ctx, snapshot) {
  const refresh = h('button', { type: 'button', class: 'btn' }, 'Refresh from first page');
  const more = h('button', { type: 'button', class: 'btn' }, 'Load more');
  const status = h('p', { class: 'muted', role: 'status' });
  refresh.addEventListener('click', () => { void snapshot.load().catch(() => {}); });
  more.addEventListener('click', () => { void snapshot.load(true).catch(() => {}); });
  const update = () => {
    const s = snapshot.state;
    const waiting = ctx.now() < s.retryAt;
    const set = (button, disabled) => disabled ? button.setAttribute('disabled', '') : button.removeAttribute('disabled');
    set(refresh, waiting || (s.busy && s.stale));
    set(more, waiting || s.busy || !s.cursor || Boolean(s.reason));
    more.textContent = s.busy ? 'Loading…' : s.error ? 'Retry load more' : 'Load more';
    status.textContent = `${s.rows.length} loaded${s.cursor && !s.reason ? ' · Partial results; more available' : ''}${s.stale ? ' · Stale snapshot' : ''}${s.reason ? ' · ' + s.reason : ''}${s.skipped ? ' · ' + s.skipped + ' malformed rows skipped' : ''}${waiting ? ' · Waiting for Retry-After' : ''}`;
  };
  const off = ctx.ticker.register(update, ctx.signal);
  return { root: h('div', { class: 'paging' }, status, h('div', { class: 'actions' }, more, refresh)), update, dispose: off };
}
