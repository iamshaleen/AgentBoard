// @ts-check
/** Re-render a section while keeping keyboard focus on the same `data-fk` element. */
export function keepFocus(/** @type {any} */ box, /** @type {()=>void} */ fn) {
  const active = globalThis.document.activeElement;
  const key = active && box.contains(active) && active.getAttribute ? active.getAttribute('data-fk') : null;
  fn();
  if (key) {
    const el = Array.from(box.querySelectorAll('[data-fk]')).find((/** @type {any} */ n) => n.getAttribute('data-fk') === key);
    if (el) /** @type {any} */ (el).focus();
  }
}
