// @ts-check
// Integer minor units + ISO-4217 exponent -> display text. Never floating-point division.

const EXP0 = new Set('BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF'.split(' '));
const EXP3 = new Set('BHD IQD JOD KWD LYD OMR TND'.split(' '));
const EXP4 = new Set('CLF UYW'.split(' '));

/** @param {string} currency */
export function exponentFor(currency) {
  if (EXP0.has(currency)) return 0;
  if (EXP3.has(currency)) return 3;
  if (EXP4.has(currency)) return 4;
  return 2;
}

/**
 * @param {unknown} minor
 * @param {unknown} currency
 * @param {{locale?:string}} [opts]
 * @returns {{text:string, valid:boolean}}
 */
export function formatMoney(minor, currency, opts = {}) {
  if (minor === null) return { text: 'No price', valid: true };
  if (typeof minor !== 'number' || !Number.isSafeInteger(minor) || minor < 0) return { text: '—', valid: false };
  if (typeof currency !== 'string' || !/^[A-Z]{3}$/.test(currency)) return { text: '—', valid: false };
  const exp = exponentFor(currency);
  const digits = String(minor).padStart(exp + 1, '0');
  const decimal = exp === 0 ? digits : `${digits.slice(0, digits.length - exp)}.${digits.slice(digits.length - exp)}`;
  try {
    const nf = new Intl.NumberFormat(opts.locale, {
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
