// @ts-check
import { h, svg } from '../dom.js';
import { S, fmt } from '../lib/strings.js';
import { formatMoney } from '../lib/money.js';

const r1 = (/** @type {number} */ n) => Math.round(n * 10) / 10;

/**
 * @param {{points:Array<{priceMinor:number, verification:string|null, disputed:boolean}>, currency:string|null, locale?:string}} p
 */
export function sparkline({ points, currency, locale }) {
  if (points.length < 2) return h('p', { class: 'muted spark-empty' }, S.queue.noTrend);
  const vals = points.map((p) => p.priceMinor);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const pad = 3;
  const w = 120;
  const ht = 32;
  const xy = points.map((p, i) => {
    const x = pad + (i * (w - 2 * pad)) / (points.length - 1);
    const y = hi === lo ? ht / 2 : ht - pad - ((p.priceMinor - lo) * (ht - 2 * pad)) / (hi - lo);
    return [r1(x), r1(y)];
  });
  const money = (/** @type {number} */ v) => formatMoney(v, currency, { locale }).text;
  const last = points[points.length - 1];
  const [lx, ly] = xy[xy.length - 1];
  let marker;
  if (last.disputed) {
    marker = svg('path', { class: 'spark-x', d: `M${r1(lx - 2.5)} ${r1(ly - 2.5)}L${r1(lx + 2.5)} ${r1(ly + 2.5)}M${r1(lx + 2.5)} ${r1(ly - 2.5)}L${r1(lx - 2.5)} ${r1(ly + 2.5)}` });
  } else {
    marker = svg('circle', { class: last.verification === 'corroborated' ? 'spark-dot' : 'spark-dot spark-dot--hollow', cx: lx, cy: ly, r: 2.5 });
  }
  const label = fmt(S.queue.sparkSummary, { n: points.length, low: money(lo), high: money(hi), last: money(last.priceMinor) });
  const chart = svg('svg', { viewBox: '0 0 120 32', width: 120, height: 32, role: 'img', 'aria-label': label, class: 'sparkline' },
    svg('polyline', { class: 'spark-line', points: xy.map(([x, y]) => `${x},${y}`).join(' ') }), marker);
  return h('div', { class: 'spark' }, chart, h('span', { class: 'spark-text' }, fmt(S.queue.lowHigh, { low: money(lo), high: money(hi) })));
}
