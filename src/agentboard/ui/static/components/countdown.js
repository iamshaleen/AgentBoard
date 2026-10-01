// @ts-check
import { h, visuallyHidden } from '../dom.js';
import { formatCountdown, formatLocal } from '../lib/format.js';

/**
 * Countdown text updated by the shared ticker (not a live region).
 * @param {{deadlineMs:number, ticker:{register:Function}, now:()=>number, signal?:AbortSignal, doneText?:string,
 *          onDone?:()=>void}} p
 */
export function countdown({ deadlineMs, ticker, now, signal, doneText, onDone }) {
  const span = h('span', { class: 'countdown' });
  let done = false;
  const update = (/** @type {number} */ t) => {
    const left = deadlineMs - t;
    span.textContent = left <= 0 && doneText ? doneText : formatCountdown(left);
    if (left <= 0 && !done) {
      done = true;
      if (onDone) onDone();
    }
  };
  update(now());
  ticker.register(update, signal);
  return h('span', { class: 'countdown-wrap' }, span, visuallyHidden(` (at ${formatLocal(deadlineMs)})`));
}
