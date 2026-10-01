// @ts-check
// Hostile-text helpers: invisible-character segmentation and grapheme-safe truncation.

const PICTO = /\p{Extended_Pictographic}/u;

/** @param {number} cp */
function isHiddenBase(cp) {
  return (
    cp <= 0x1f ||
    (cp >= 0x7f && cp <= 0x9f) ||
    cp === 0x00ad ||
    cp === 0x061c ||
    cp === 0x115f ||
    cp === 0x1160 ||
    cp === 0x180e ||
    (cp >= 0x200b && cp <= 0x200f) ||
    (cp >= 0x2028 && cp <= 0x202e) ||
    (cp >= 0x2060 && cp <= 0x2064) ||
    (cp >= 0x2066 && cp <= 0x2069) ||
    cp === 0x3164 ||
    cp === 0xfeff ||
    cp === 0xffa0 ||
    (cp >= 0xfff9 && cp <= 0xfffb) ||
    (cp >= 0xe0000 && cp <= 0xe007f) ||
    (cp >= 0xe0100 && cp <= 0xe01ef)
  );
}

/** @param {number} cp */
export function codeLabel(cp) {
  return 'U+' + cp.toString(16).toUpperCase().padStart(4, '0');
}

/**
 * Split a string into visible text runs and runs of hidden code points.
 * A ZWJ inside an emoji sequence is kept as text.
 * @param {string} value
 * @returns {Array<{type:'text', value:string} | {type:'hidden', codes:number[]}>}
 */
export function segments(value) {
  const cps = Array.from(String(value));
  /** @type {Array<{type:'text', value:string} | {type:'hidden', codes:number[]}>} */
  const out = [];
  let text = '';
  /** @type {number[]} */
  let hidden = [];
  const flushText = () => {
    if (text) out.push({ type: 'text', value: text });
    text = '';
  };
  const flushHidden = () => {
    if (hidden.length) out.push({ type: 'hidden', codes: hidden });
    hidden = [];
  };
  for (let i = 0; i < cps.length; i += 1) {
    const cp = /** @type {number} */ (cps[i].codePointAt(0));
    let hide = isHiddenBase(cp);
    if (cp === 0x200d) {
      const prev = i > 0 ? cps[i - 1] : '';
      const next = i + 1 < cps.length ? cps[i + 1] : '';
      const prevOk = prev !== '' && (prev === '️' || PICTO.test(prev));
      hide = !(prevOk && next !== '' && PICTO.test(next));
    }
    if (hide) {
      flushText();
      hidden.push(cp);
    } else {
      flushHidden();
      text += cps[i];
    }
  }
  flushText();
  flushHidden();
  return out;
}

/**
 * Visible label for a hidden run: `U+202E` or `12 hidden characters`.
 * @param {number[]} codes
 * @param {string} manyTemplate template containing {n}
 */
export function hiddenLabel(codes, manyTemplate) {
  return codes.length === 1 ? codeLabel(codes[0]) : manyTemplate.replace('{n}', String(codes.length));
}

/** @param {number[]} codes @param {number} [limit] */
export function hiddenTitle(codes, limit = 8) {
  const shown = codes.slice(0, limit).map(codeLabel).join(' ');
  return codes.length > limit ? shown + ' …' : shown;
}

/**
 * Plain-text form of a value with hidden runs replaced by tokens (for `title` attributes).
 * @param {string} value
 * @param {string} manyTemplate
 */
export function tokenizedText(value, manyTemplate) {
  return segments(value)
    .map((s) => (s.type === 'text' ? s.value : '[' + hiddenLabel(s.codes, manyTemplate) + ']'))
    .join('');
}

/**
 * Truncate to at most `max` grapheme clusters, appending an ellipsis when cut.
 * @param {string} value
 * @param {number} max
 * @returns {{text:string, truncated:boolean}}
 */
export function truncateGraphemes(value, max) {
  const s = String(value);
  if (s.length <= max) return { text: s, truncated: false };
  /** @type {Iterable<{segment:string}>} */
  let parts;
  if (typeof Intl !== 'undefined' && typeof Intl.Segmenter === 'function') {
    parts = new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(s);
  } else {
    parts = Array.from(s, (c) => ({ segment: c }));
  }
  let out = '';
  let n = 0;
  for (const p of parts) {
    if (n >= max) return { text: out + '…', truncated: true };
    out += p.segment;
    n += 1;
  }
  return { text: out, truncated: false };
}
