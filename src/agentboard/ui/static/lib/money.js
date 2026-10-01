// @ts-check
// Integer minor units (or exact decimal strings) + ISO-4217 exponent -> display text. Never
// floating-point arithmetic: decimals are handled as strings.

const EXP0 = new Set('BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF'.split(' '));
const EXP3 = new Set('BHD IQD JOD KWD LYD OMR TND'.split(' '));
const EXP4 = new Set('CLF UYW'.split(' '));
/** The decimal form the API sends for goal targets and prices (DESIGN_ADDENDUM 18.2). */
const DECIMAL = /^[0-9]{1,15}(\.[0-9]{1,6})?$/;
const INVALID = Object.freeze({ text: '—', valid: false });

/** @param {string} currency */
export function exponentFor(currency) {
  if (EXP0.has(currency)) return 0;
  if (EXP3.has(currency)) return 3;
  if (EXP4.has(currency)) return 4;
  return 2;
}

/** @param {string} decimal @param {string} currency @param {string} [locale] */
function render(decimal, currency, locale) {
  const exp = exponentFor(currency);
  try {
    const nf = new Intl.NumberFormat(locale, {
      style: 'currency',
      currency,
      minimumFractionDigits: exp,
      maximumFractionDigits: exp,
    });
    return { text: nf.format(/** @type {any} */ (decimal)), valid: true };
  } catch {
    return { text: `${decimal} ${currency}`, valid: true };
  }
}

/**
 * @param {unknown} minor
 * @param {unknown} currency
 * @param {{locale?:string}} [opts]
 * @returns {{text:string, valid:boolean}}
 */
export function formatMoney(minor, currency, opts = {}) {
  if (minor === null) return { text: 'No price', valid: true };
  if (typeof minor !== 'number' || !Number.isSafeInteger(minor) || minor < 0) return { ...INVALID };
  if (typeof currency !== 'string' || !/^[A-Z]{3}$/.test(currency)) return { ...INVALID };
  const exp = exponentFor(currency);
  const digits = String(minor).padStart(exp + 1, '0');
  const decimal = exp === 0 ? digits : `${digits.slice(0, digits.length - exp)}.${digits.slice(digits.length - exp)}`;
  return render(decimal, currency, opts.locale);
}

/**
 * An exact decimal string (`"250.00"`) in the currency's own number of fraction digits, by string
 * arithmetic only. Extra fraction digits must all be zero (`"250.000"` USD is fine, `"250.001"` is
 * not representable); otherwise null.
 * @param {unknown} amount @param {string} currency @returns {string|null}
 */
function normalizeDecimal(amount, currency) {
  if (typeof amount !== 'string' || !DECIMAL.test(amount)) return null;
  const exp = exponentFor(currency);
  const [whole, frac = ''] = amount.split('.');
  if (frac.length > exp && /[1-9]/.test(frac.slice(exp))) return null;
  const kept = frac.slice(0, exp).padEnd(exp, '0');
  const intPart = whole.replace(/^0+(?=\d)/, '');
  return exp === 0 ? intPart : `${intPart}.${kept}`;
}

/**
 * Display text for a decimal string such as `"250.00"` (UI_SPEC 10.7). Anything that is not a
 * plain decimal (`"1e3"`, `"-5"`, `"1,000"`) or has more precision than the currency -> "—".
 * @param {unknown} amount @param {unknown} currency @param {{locale?:string}} [opts]
 * @returns {{text:string, valid:boolean}}
 */
export function formatDecimal(amount, currency, opts = {}) {
  if (typeof currency !== 'string' || !/^[A-Z]{3}$/.test(currency)) return { ...INVALID };
  const d = normalizeDecimal(amount, currency);
  return d === null ? { ...INVALID } : render(d, currency, opts.locale);
}

/** @param {unknown} v */
const usableMinor = (v) => typeof v === 'number' && Number.isSafeInteger(v) && v >= 0;

/**
 * A goal target `{amount_minor?, amount?, currency}` (snake or camel case): minor units when they
 * are a safe integer, else the decimal string, else "—".
 * @param {any} target @param {{locale?:string}} [opts]
 * @returns {{text:string, valid:boolean}}
 */
export function goalTarget(target, opts = {}) {
  if (target === null || typeof target !== 'object') return { ...INVALID };
  const minor = target.amount_minor ?? target.amountMinor;
  if (usableMinor(minor)) return formatMoney(minor, target.currency, opts);
  return formatDecimal(target.amount, target.currency, opts);
}

/**
 * A status price `{priceMinor, price, currency}`: `price_minor` first, `price` (decimal string) as
 * the fallback when the minor value is unusable, otherwise whatever `formatMoney` says (null ->
 * "No price", garbage -> "—").
 * @param {{priceMinor:unknown, price?:unknown, currency:unknown}} s @param {{locale?:string}} [opts]
 */
export function statusPrice(s, opts = {}) {
  if (usableMinor(s.priceMinor)) return formatMoney(s.priceMinor, s.currency, opts);
  if (typeof s.price === 'string') {
    const d = formatDecimal(s.price, s.currency, opts);
    if (d.valid) return d;
  }
  return formatMoney(s.priceMinor, s.currency, opts);
}
