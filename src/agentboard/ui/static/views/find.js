// @ts-check
// Find by product identifier: one exact-match request per submit (no polling).
import { h, replace } from '../dom.js';
import { S, fmt } from '../lib/strings.js';
import { readSearch } from '../lib/model.js';
import { buildHash } from '../lib/route.js';
import { copyFor } from '../lib/errors.js';
import { banner } from '../components/banner.js';
import { renderQueueCard, errorBlock } from './board.js';

const BARCODES = [['gtin', 'GTIN'], ['upc', 'UPC'], ['ean', 'EAN'], ['isbn', 'ISBN']];

/** Copy for a search error. @param {any} err */
export function findErrorCopy(err) {
  const code = err.code;
  if (code === 'weak_identity') return S.find.weak;
  if (code === 'invalid_gtin') return S.find.badGtin;
  if (code === 'invalid_identifier') return err.details.reason === 'too_long' ? S.find.tooLong : S.find.mixed;
  if (code === 'invalid_task_type') return fmt(S.find.badTaskType, { allowed: Array.isArray(err.details.allowed) ? err.details.allowed.join(', ') : '' });
  return null;
}

/** @param {HTMLElement} container @param {any} ctx */
export function mount(container, ctx) {
  ctx.setTitle(S.views.find);
  const q = ctx.route.query;
  const bcType = BARCODES.find(([k]) => q[k]) ?? BARCODES[0];
  const types = [...new Set(['price_watch', ...ctx.knownTaskTypes(), ...(q.task_type ? [q.task_type] : [])])];
  const taskSel = h('select', { id: 'fd-tt', class: 'select' }, types.map((t) => h('option', { value: t }, t)));
  taskSel.value = q.task_type ?? 'price_watch';
  const bcSel = h('select', { id: 'fd-bt', class: 'select', 'aria-label': S.find.barcodeType }, BARCODES.map(([k, l]) => h('option', { value: k }, l)));
  bcSel.value = bcType[0];
  const bc = h('input', { id: 'fd-bc', type: 'text', class: 'input', maxlength: 200, autocomplete: 'off', inputmode: 'numeric', value: q[bcType[0]] ?? '' });
  bc.value = q[bcType[0]] ?? '';
  const mk = (/** @type {string} */ id, /** @type {string} */ v) => {
    const i = h('input', { id, type: 'text', class: 'input', maxlength: 200, autocomplete: 'off', value: v });
    i.value = v;
    return i;
  };
  const brand = mk('fd-brand', q.brand ?? '');
  const mpn = mk('fd-mpn', q.mpn ?? '');
  const model = mk('fd-model', q.model ?? '');
  const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, S.find.submit);
  const result = h('div', { class: 'find-result', 'aria-live': 'polite' });
  const form = h('form', { class: 'panel find-form', novalidate: true },
    h('div', { class: 'field' }, h('label', { for: 'fd-tt' }, S.find.taskType), taskSel),
    h('div', { class: 'field' }, h('label', { for: 'fd-bc' }, S.find.barcode), h('div', { class: 'row' }, bcSel, bc)),
    h('div', { class: 'field' }, h('label', { for: 'fd-brand' }, S.find.brand), brand),
    h('div', { class: 'field' }, h('label', { for: 'fd-mpn' }, S.find.mpn), mpn),
    h('div', { class: 'field' }, h('label', { for: 'fd-model' }, S.find.model), model),
    submit);
  replace(container, h('section', { class: 'view' }, h('h1', { tabindex: -1 }, S.find.title), h('p', { class: 'lead' }, S.find.lead), h('p', {}, h('a', { href: buildHash('board') }, '‹ ' + S.find.back)), form, result));

  function fields() {
    /** @type {Record<string,string>} */
    const out = { task_type: taskSel.value };
    if (bc.value.trim()) out[bcSel.value] = bc.value.trim();
    if (brand.value.trim()) out.brand = brand.value.trim();
    if (mpn.value.trim()) out.mpn = mpn.value.trim();
    if (model.value.trim()) out.model = model.value.trim();
    return out;
  }

  let busy = false;
  async function run() {
    const p = fields();
    if (Object.keys(p).length <= 1) {
      replace(result, h('p', { class: 'form-error', role: 'alert' }, S.find.nothingEntered));
      return;
    }
    ctx.replaceHash(buildHash('find', {}, p));
    if (busy) return;
    busy = true;
    submit.setAttribute('disabled', '');
    submit.textContent = S.find.checking;
    form.setAttribute('aria-busy', 'true');
    try {
      const { body } = await ctx.api.get('/v1/queues/search', p, { signal: ctx.signal, priority: 'interactive' });
      const res = readSearch(body);
      ctx.setContentNotice(res.contentNotice);
      if (res.queue) {
        const live = /** @type {Array<(t:number)=>void>} */ ([]);
        replace(result, h('p', { class: 'ok-text' }, S.find.found), h('ul', { class: 'board-cards board-cards--always' }, renderQueueCard(res.queue, { meIds: new Set(), meAgentId: ctx.store.get().session.agentId, now: ctx.now, live })));
        ctx.ticker.register((/** @type {number} */ t) => live.forEach((fn) => fn(t)), ctx.signal);
      } else replace(result, h('p', {}, S.find.none), h('p', { class: 'muted' }, S.find.noneHint));
    } catch (e) {
      const err = /** @type {any} */ (e);
      if (err && err.name === 'AbortError') return;
      const msg = err && err.kind === 'validation' ? findErrorCopy(err) : null;
      replace(result, msg ? h('p', { class: 'form-error', role: 'alert' }, msg) : err && err.kind ? errorBlock(err, ctx, null) : null);
    } finally {
      busy = false;
      submit.removeAttribute('disabled');
      submit.textContent = S.find.submit;
      form.removeAttribute('aria-busy');
    }
  }
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    run();
  });
  ctx.freshness.hide();
  if (Object.keys(q).some((k) => k !== 'task_type')) run();
  return { unmount() {} };
}
