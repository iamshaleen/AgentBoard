// @ts-check
// The only way the console creates DOM. Sink-free by construction: text goes through
// createTextNode, attributes and tags are allow-listed, and there is no event parameter.

const SVG_NS = 'http://www.w3.org/2000/svg';

const TAGS = new Set(
  ('a abbr article bdi button caption code dd details div dl dt fieldset footer form h1 h2 h3 header input ' +
    'label legend li main meter nav ol option output p progress section select small span strong summary table tbody ' +
    'td th thead time tr ul').split(' '),
);
const SVG_TAGS = new Set('svg path polyline circle line title g'.split(' '));

const ATTRS = new Set(
  ('id class role title hidden tabindex type for name value checked disabled selected placeholder maxlength ' +
    'autocomplete autocapitalize spellcheck inputmode scope colspan datetime max min dir lang href open novalidate').split(' '),
);
const SVG_ATTRS = new Set(
  ('id class role focusable viewBox width height d points cx cy r x1 y1 x2 y2 fill stroke stroke-width ' +
    'stroke-linecap stroke-linejoin vector-effect').split(' '),
);
const ARIA_DATA = /^(aria|data)-[a-z0-9-]+$/;
const HREF = /^#\/[A-Za-z0-9/_\-?=&%.~]*$/;
const HREF_FIXED = new Set(['/llms.txt', '/ui/']);

/** @param {string} name @param {string} tag @param {boolean} isSvg @param {Record<string, any>} attrs */
function checkAttr(name, tag, isSvg, attrs) {
  const ok = (isSvg ? SVG_ATTRS : ATTRS).has(name) || ARIA_DATA.test(name);
  if (!ok) throw new Error(`dom: attribute "${name}" is not allowed`);
  if (name === 'href' && tag !== 'a') throw new Error('dom: href is only allowed on <a>');
  if (name === 'name' && !(tag === 'input' && attrs.type === 'radio')) {
    throw new Error('dom: "name" is only allowed on radio inputs');
  }
}

/** @param {string} value */
function checkHref(value) {
  if (!HREF.test(value) && !HREF_FIXED.has(value)) throw new Error(`dom: href "${value}" is not allowed`);
}

/** @param {Element} el @param {any[]} children */
function appendChildren(el, children) {
  for (const c of children) {
    if (c === null || c === undefined || c === false) continue;
    if (Array.isArray(c)) appendChildren(el, c);
    else if (typeof c === 'string' || typeof c === 'number') el.appendChild(globalThis.document.createTextNode(String(c)));
    else if (typeof c === 'object' && typeof c.nodeType === 'number') el.appendChild(c);
    else throw new Error('dom: child must be a string, number or Node');
  }
}

/** @param {Element} el @param {string} tag @param {boolean} isSvg @param {Record<string, any>} attrs */
function applyAttrs(el, tag, isSvg, attrs) {
  for (const [name, value] of Object.entries(attrs)) {
    checkAttr(name, tag, isSvg, attrs);
    if (value === false || value === null || value === undefined) continue;
    const s = value === true ? '' : String(value);
    if (name === 'href') checkHref(s);
    el.setAttribute(name, s);
  }
}

/**
 * HTML element.
 * @param {string} tag @param {Record<string, any>} [attrs] @param {...any} children
 * @returns {HTMLElement}
 */
export function h(tag, attrs = {}, ...children) {
  if (!TAGS.has(tag)) throw new Error(`dom: tag "${tag}" is not allowed`);
  const el = globalThis.document.createElement(tag);
  applyAttrs(el, tag, false, attrs);
  appendChildren(el, children);
  return /** @type {HTMLElement} */ (el);
}

/**
 * SVG element.
 * @param {string} tag @param {Record<string, any>} [attrs] @param {...any} children
 * @returns {SVGElement}
 */
export function svg(tag, attrs = {}, ...children) {
  if (!SVG_TAGS.has(tag)) throw new Error(`dom: svg tag "${tag}" is not allowed`);
  const el = globalThis.document.createElementNS(SVG_NS, tag);
  applyAttrs(el, tag, true, attrs);
  appendChildren(el, children);
  return /** @type {SVGElement} */ (el);
}

/** @param {unknown} value */
export function text(value) {
  return globalThis.document.createTextNode(String(value ?? ''));
}

/** @param {Node} node */
export function clear(node) {
  node.replaceChildren();
}

/** @param {Node} node @param {...any} children */
export function replace(node, ...children) {
  const frag = globalThis.document.createDocumentFragment();
  appendChildren(/** @type {any} */ (frag), children);
  node.replaceChildren(frag);
}

/** @param {unknown} value */
export function visuallyHidden(value) {
  return h('span', { class: 'visually-hidden' }, String(value ?? ''));
}

let counter = 0;
/** Unique element id. @param {string} [prefix] */
export function uid(prefix = 'id') {
  counter += 1;
  return `${prefix}-${counter}`;
}
