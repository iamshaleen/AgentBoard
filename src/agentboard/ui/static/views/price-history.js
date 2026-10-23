// @ts-check
import { h, svg, replace } from '../dom.js';
import { readHistory, readLatest } from '../lib/model.js';
import { createSnapshot, summarizePriceHistory } from '../lib/trends.js';
import { formatMoney } from '../lib/money.js';
import { sparkline } from '../components/sparkline.js';
import { untrusted } from '../components/untrusted.js';
import { link, observationTime, trustText, pagingControls } from '../components/queue-summary.js';
import { errorBlock } from './board.js';

export function renderSourceRanges(summary) {
  return summary.groups.map((g) => {
    const money = (s) => formatMoney(s.priceMinor, g.currency).text;
    const points = g.points;
    const extent = g.max.priceMinor - g.min.priceMinor;
    const bars = svg('svg', { class: 'range-chart', viewBox: '0 0 320 100', role: 'img', 'aria-label': `Loaded ${g.currency} observations; minimum ${money(g.min)}, maximum ${money(g.max)}` },
      points.map((s, i) => svg('line', { class: s.disputed ? 'range-bar disputed' : 'range-bar', x1: 5 + i * 310 / Math.max(1, points.length - 1), x2: 5 + i * 310 / Math.max(1, points.length - 1), y1: 95, y2: extent ? 90 - (s.priceMinor - g.min.priceMinor) / extent * 80 : 50 }, svg('title', {}, `${observationTime(s)} · ${money(s)} · ${trustText(s)}`))));
    return h('section', { class: 'panel history-source' }, h('h2', {}, untrusted(g.platform), ' · ', g.currency),
      h('p', { class: 'eyebrow' }, `${g.count} loaded observations · ${g.undated} undated (excluded from charts and changes)`),
      h('p', { class: 'display-price' }, 'Lowest observed: ', money(g.min)), h('p', { class: 'trust-label' }, trustText(g.min), ' · ', observationTime(g.min)),
      h('p', {}, `Loaded range: ${money(g.min)} – ${money(g.max)}`), h('p', {}, 'Maximum: ', trustText(g.max), ' · ', observationTime(g.max)),
      h('p', {}, g.changeLabel, g.change === null ? '' : `: ${g.change.toFixed(2)}%`),
      g.change !== null ? h('p', {}, observationTime(g.baseline), ' → ', observationTime(g.latest), ' · ', trustText(g.baseline), ' → ', trustText(g.latest)) : null,
      bars, sparkline({ points, currency: g.currency }),
      h('details', {}, h('summary', {}, 'Read loaded source observations'), h('ul', { class: 'plain' }, g.observations.map((s) => h('li', {}, observationTime(s), ' · ', money(s), ' · ', trustText(s), ' · ', untrusted(s.id))))));
  });
}
export function mount(container, ctx) {
  ctx.setTitle('Price history');
  const id = ctx.route.params.id;
  const path = '/v1/queues/' + encodeURIComponent(id);
  const content = h('div', { class: 'view' });
  const errors = h('div');
  const latestBox = h('p', { class: 'muted' }, 'Latest source snapshot loading…');
  replace(container, h('section', { class: 'view price-history' }, h('p', {}, link('product', id, '‹ Product')),
    h('p', { class: 'eyebrow' }, '07 · Price history'), h('h1', { tabindex: -1 }, 'Price history'), h('p', { class: 'mono' }, id),
    h('p', { class: 'lead' }, 'Ranges cover loaded observations only. Prices in different currencies are never compared.'), latestBox, errors, content));
  let controls;
  let dead = false;
  const data = createSnapshot(ctx, { path: path + '/status', read: readHistory, onChange: (s) => {
    const summary = summarizePriceHistory(s.rows);
    replace(content, !s.loaded ? h('p', { role: 'status' }, s.error ? 'History could not be loaded.' : 'Loading history…') : summary.groups.length ? renderSourceRanges(summary) : h('p', {}, 'No supported prices in loaded history.'),
      summary.excluded ? h('p', { class: 'muted' }, `${summary.excluded} invalid or missing prices/currencies excluded.`) : null);
    replace(errors, s.error ? errorBlock(s.error, ctx, null) : null);
    controls?.update();
  } });
  controls = pagingControls(ctx, { state: data.state, load: (more) => more ? data.load(true) : refresh() });
  container.firstChild.appendChild(controls.root);
  // History is an initial/manual snapshot, not a recurring polling task.
  let running = null;
  let latestRetryAt = 0;
  const state = { phase: 'idle', nextAt: null, lastSuccessAt: null, failures: 0, lastError: null, intervalMs: 60000 };
  const alive = () => !dead && !ctx.signal.aborted;
  function refresh() {
    if (running) return running;
    if (!alive() || ctx.now() < Math.max(data.state.retryAt, latestRetryAt)) return Promise.resolve();
    state.phase = 'running';
    ctx.freshness.update();
    running = (async () => {
      try {
        await data.load();
        if (!alive()) return;
        const { body } = await ctx.api.get(path + '/status/latest', {}, { signal: ctx.signal, priority: 'interactive' });
        if (!alive()) return;
        const latest = readLatest(body);
        latestBox.textContent = `${latest.latestByPlatform.length} sources in latest snapshot; history ranges use loaded history only.`;
        latestRetryAt = 0;
        state.lastSuccessAt = ctx.now();
        state.failures = 0;
        state.lastError = null;
      } catch (e) {
        if (!alive() || e?.name === 'AbortError' || e?.kind === 'abort') return;
        state.lastError = e;
        state.failures++;
        if (e?.kind === 'rate_limited') latestRetryAt = ctx.now() + (e.retryAfterMs ?? 30000);
        latestBox.textContent = 'Snapshot refresh unavailable; loaded history retained. Refresh from first page to retry.';
      } finally {
        running = null;
        if (alive()) {
          state.phase = state.lastError?.kind === 'rate_limited' ? 'rate_limited' : state.lastError ? 'backoff' : 'idle';
          state.nextAt = state.phase === 'rate_limited' ? Math.max(data.state.retryAt, latestRetryAt) : null;
          controls.update();
          ctx.freshness.update();
        }
      }
    })();
    return running;
  }
  // The freshness ticker expires the UI wait; only a real fetch can clear errors or advance success.
  const getStates = () => [state.phase === 'rate_limited' && ctx.now() >= state.nextAt
    ? { ...state, phase: 'backoff', nextAt: null } : state];
  ctx.freshness.show({ intervalMs: 60000, getStates, onRefresh: () => { void refresh(); } });
  void refresh();
  return { unmount() { dead = true; data.dispose(); controls.dispose(); ctx.freshness.hide(); } };
}
