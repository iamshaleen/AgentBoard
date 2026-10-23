// @ts-check
// Summaries consume normalized records; chart sampling never changes summary statistics.
const lexical = (a, b) => a < b ? -1 : a > b ? 1 : 0;
const currencies = new Set(Intl.supportedValuesOf('currency'));
export const validPrice = (s) => Number.isSafeInteger(s.priceMinor) && s.priceMinor >= 0 && currencies.has(s.currency);
export const dated = (s) => typeof s.observedAt === 'number' && Number.isFinite(s.observedAt);
const chronological = (a, b) => (dated(a) ? a.observedAt : Infinity) - (dated(b) ? b.observedAt : Infinity) || lexical(a.id, b.id);

export function summarizeLoadedQueues(items) {
  const seen = new Set();
  const rows = items.filter((r) => r.id && !seen.has(r.id) && seen.add(r.id));
  const ranked = rows.filter((r) => Number.isFinite(r.membersCount) && r.membersCount >= 0)
    .sort((a, b) => b.membersCount - a.membersCount || lexical(a.id, b.id));
  return { count: rows.length, mostTracked: ranked[0] ?? null };
}

export function summarizePriceHistory(items) {
  const seen = new Set();
  const groups = new Map();
  let excluded = 0;
  for (const s of items) {
    if (!s.id || seen.has(s.id)) continue;
    seen.add(s.id);
    if (!validPrice(s)) { excluded++; continue; }
    const key = JSON.stringify([s.platform, s.currency]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(s);
  }
  const summaries = [...groups.values()].map((rows) => {
    rows.sort(chronological);
    const timed = rows.filter(dated);
    // Sorted input makes equal extrema prefer earliest valid time and smallest status ID.
    const min = rows.reduce((a, b) => b.priceMinor < a.priceMinor ? b : a);
    const max = rows.reduce((a, b) => b.priceMinor > a.priceMinor ? b : a);
    const latest = timed.at(-1) ?? null;
    const exact = latest ? timed.filter((r) => r.observedAt === latest.observedAt - 30 * 86400000).at(-1) : null;
    const baseline = exact ?? timed[0] ?? null;
    let change = null;
    let changeLabel = 'Percentage unavailable — insufficient dated history';
    if (latest && baseline && latest.observedAt !== baseline.observedAt) {
      if (baseline.priceMinor === 0) changeLabel = 'Percentage unavailable — zero baseline';
      else {
        const value = (latest.priceMinor - baseline.priceMinor) / baseline.priceMinor * 100;
        if (Number.isFinite(value)) {
          change = value;
          changeLabel = exact ? '30-day change' : 'Change over observed interval';
        }
      }
    }
    const n = Math.min(30, timed.length);
    const points = Array.from({ length: n }, (_, i) => timed[n === 1 ? 0 : Math.round(i * (timed.length - 1) / (n - 1))]);
    return { platform: rows[0].platform, currency: rows[0].currency, count: rows.length, undated: rows.length - timed.length,
      min, max, latest, baseline, change, changeLabel, points, observations: rows };
  }).sort((a, b) => lexical(a.platform, b.platform) || lexical(a.currency, b.currency));
  return { groups: summaries, excluded };
}

// Shared bounded snapshots for Trends and price history. A refresh invalidates pending pages;
// a failed refresh preserves the previous snapshot. All accepted pages keep their first identity.
export function createSnapshot(ctx, { path, query = {}, read, onChange }) {
  const state = { rows: [], cursor: null, loaded: false, busy: false, stale: false, error: null, reason: '', retryAt: 0, skipped: 0 };
  let generation = 0;
  let dead = false;
  let consumed = new Set();
  let request = null;
  const alive = (g) => !dead && !ctx.signal.aborted && g === generation;
  const unique = (items, seen) => items.filter((r) => r.id && !seen.has(r.id) && seen.add(r.id));
  async function load(more = false) {
    if (dead || ctx.signal.aborted || (more && (state.busy || !state.cursor || state.reason)) || ctx.now() < state.retryAt) return;
    if (!more) { generation++; request?.abort(); }
    const g = generation;
    const cursor = more ? state.cursor : null;
    const ctl = new AbortController();
    request = ctl;
    const abort = () => ctl.abort();
    ctx.signal.addEventListener('abort', abort, { once: true });
    state.busy = true; state.error = null; state.stale = !more && state.loaded;
    onChange(state);
    try {
      const { body } = await ctx.api.get(path, { ...query, limit: 100, ...(cursor ? { cursor } : {}) }, { signal: ctl.signal, priority: 'interactive' });
      if (!alive(g)) return;
      const list = read(body);
      if (!alive(g)) return;
      const added = unique(list.items, new Set(more ? state.rows.map((r) => r.id) : []));
      state.rows = (more ? state.rows.concat(added) : added).slice(0, 500);
      state.skipped = (more ? state.skipped : 0) + (list.skipped ?? 0);
      if (!more) consumed = new Set();
      if (cursor) consumed.add(cursor);
      state.cursor = list.nextCursor;
      state.reason = state.rows.length >= 500 ? '500 loaded rows reached.'
        : more && !added.length ? 'No new rows in this page.'
        : state.cursor && consumed.has(state.cursor) ? 'Repeated cursor.'
        : !state.cursor ? 'No further pages.' : '';
      state.loaded = true; state.stale = false; state.retryAt = 0;
      ctx.setContentNotice(list.contentNotice);
    } catch (e) {
      if (!alive(g) || e?.name === 'AbortError') return;
      state.error = e;
      if (e?.kind === 'cursor') state.reason = 'Cursor expired. Refresh from first page.';
      else if (['auth', 'not_found', 'not_a_member', 'validation', 'parse'].includes(e?.kind)) state.reason = 'Paging unavailable. Refresh from first page.';
      if (e?.kind === 'rate_limited') state.retryAt = ctx.now() + (e.retryAfterMs ?? 30000);
      throw e;
    } finally {
      ctx.signal.removeEventListener('abort', abort);
      if (alive(g)) { state.busy = false; onChange(state); }
    }
  }
  return { state, load, dispose() { dead = true; generation++; request?.abort(); } };
}
