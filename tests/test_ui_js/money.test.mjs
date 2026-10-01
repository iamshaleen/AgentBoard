import test from 'node:test';
import assert from 'node:assert/strict';
import { formatMoney, exponentFor } from '../../src/agentboard/ui/static/lib/money.js';

const norm = (s) => s.replace(/ /g, ' ');
const f = (m, c) => norm(formatMoney(m, c, { locale: 'en-US' }).text);

test('spec examples', () => {
  assert.equal(f(27999, 'USD'), '$279.99');
  assert.equal(f(1500, 'JPY'), '¥1,500');
  assert.equal(f(1234, 'KWD'), 'KWD 1.234');
  assert.equal(f(0, 'EUR'), '€0.00');
  assert.equal(f(5, 'USD'), '$0.05');
  assert.equal(f(10 ** 11, 'USD'), '$1,000,000,000.00');
});

test('exponent classes', () => {
  assert.equal(exponentFor('JPY'), 0);
  assert.equal(exponentFor('KWD'), 3);
  assert.equal(exponentFor('CLF'), 4);
  assert.equal(exponentFor('USD'), 2);
  assert.equal(f(12345, 'CLF').includes('1.2345'), true);
});

test('invalid inputs and no price', () => {
  for (const m of [1.5, -1, '100', NaN, 2 ** 60, undefined]) assert.deepEqual(formatMoney(m, 'USD'), { text: '—', valid: false });
  for (const c of ['usd', 'US', null, 5]) assert.equal(formatMoney(100, c).valid, false);
  assert.deepEqual(formatMoney(null, 'USD'), { text: 'No price', valid: true });
});

test('formatting input is a string, never a float division', () => {
  const Orig = Intl.NumberFormat;
  const seen = [];
  Intl.NumberFormat = function (...a) {
    const nf = new Orig(...a);
    return { format: (v) => { seen.push(v); return nf.format(v); } };
  };
  try {
    formatMoney(27999, 'USD', { locale: 'en-US' });
  } finally {
    Intl.NumberFormat = Orig;
  }
  assert.deepEqual(seen, ['279.99']);
});
