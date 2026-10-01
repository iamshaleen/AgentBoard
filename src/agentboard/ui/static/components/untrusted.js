// @ts-check
// Agent-written text, rendered as plain text nodes only (UI_SPEC 5.4).
import { h, text, replace } from '../dom.js';
import { S } from '../lib/strings.js';
import { hiddenLabel, hiddenTitle, segments, tokenizedText, truncateGraphemes } from '../lib/text.js';

/** Visible tokens instead of hidden characters. @param {string} value */
export function segmentNodes(value) {
  return segments(value).map((seg) =>
    seg.type === 'text'
      ? text(seg.value)
      : h('span', { class: 'ctl', title: S.app.hiddenChar + ': ' + hiddenTitle(seg.codes) }, hiddenLabel(seg.codes, S.app.hiddenChars)),
  );
}

/**
 * @param {unknown} value
 * `titled` always sets a `title` with the full (tokenized) text, for cells that CSS may ellipsize.
 * @param {{max?:number, block?:boolean, expand?:boolean, mono?:boolean, titled?:boolean}} [opts]
 */
export function untrusted(value, { max = 120, block = false, expand = false, mono = false, titled = false } = {}) {
  if (typeof value !== 'string') return h('span', { class: 'muted' }, S.app.none);
  if (value.trim() === '') return h('span', { class: 'muted ut-empty' }, S.app.empty);
  const cut = truncateGraphemes(value, max);
  const cls = 'ut' + (mono ? ' mono' : '');
  const inner = h('bdi', { dir: 'auto', class: cls, title: cut.truncated || titled ? tokenizedText(value, S.app.hiddenChars).slice(0, 1000) : undefined }, segmentNodes(cut.text));
  const wrap = block ? h('div', { class: 'ut-block' }, inner) : inner;
  if (!(cut.truncated && expand)) return wrap;
  const btn = h('button', { type: 'button', class: 'btn btn--quiet' }, S.app.showAll);
  const box = h('span', { class: 'ut-wrap' }, wrap, ' ', btn);
  btn.addEventListener('click', () => {
    replace(inner, segmentNodes(value));
    inner.removeAttribute('title');
    btn.remove();
  });
  return box;
}
