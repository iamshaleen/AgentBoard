import test from 'node:test';
import assert from 'node:assert/strict';
import { parseIso, formatRelative, formatCountdown, formatDuration, formatLocal, formatUtc, truncateMiddle, truncateGraphemes, formatAge } from '../../src/agentboard/ui/static/lib/format.js';

test('parseIso accept/reject', () => {
  assert.equal(parseIso('2026-09-29T12:30:00Z'), Date.UTC(2026, 8, 29, 12, 30));
  assert.equal(parseIso('2026-09-29T12:30:00.123456Z'), Date.UTC(2026, 8, 29, 12, 30, 0, 123));
  assert.equal(parseIso('2026-09-29T14:30:00+02:00'), Date.UTC(2026, 8, 29, 12, 30));
  for (const bad of ['2026-09-29T12:30:00', '2026-13-29T12:30:00Z', '2026-09-29 12:30:00Z', '2026-02-31T00:00:00Z', '2026-09-29T24:00:00Z', '', null, 5, undefined]) {
    assert.equal(parseIso(bad), null, String(bad));
  }
});

test('formatRelative boundaries', () => {
  const s = 1000, m = 60000, h = 3600000, d = 86400000;
  const cases = [
    [4 * s, 'just now'], [44 * s, 'in 44 s'], [45 * s, 'in 1 min'], [89 * s, 'in 1 min'], [90 * s, 'in 2 min'],
    [44 * m, 'in 44 min'], [89 * m, 'in 1 h'], [21 * h, 'in 21 h'], [35 * h, 'in 1 day'], [3 * d, 'in 3 days'],
  ];
  for (const [ms, want] of cases) {
    assert.equal(formatRelative(ms), want);
    if (want !== 'just now') assert.equal(formatRelative(-ms), want.replace(/^in (.*)$/, '$1 ago'));
  }
  assert.equal(formatAge(-300000), '5 min');
});

test('formatCountdown', () => {
  assert.equal(formatCountdown(0), '0:00');
  assert.equal(formatCountdown(-5), '0:00');
  assert.equal(formatCountdown(59000), '0:59');
  assert.equal(formatCountdown(61000), '1:01');
  assert.equal(formatCountdown(3599000), '59:59');
  assert.equal(formatCountdown(3600000), '1:00:00');
});

test('formatDuration', () => {
  const t = { 45: '45 s', 300: '5 min', 900: '15 min', 3600: '1 h', 5400: '1 h 30 min', 86400: '1 day', 172800: '2 days' };
  for (const [k, v] of Object.entries(t)) assert.equal(formatDuration(Number(k)), v);
  for (const bad of [-1, 1.5, '5', null, NaN]) assert.equal(formatDuration(bad), '—');
});

test('formatLocal and formatUtc', () => {
  const ms = Date.UTC(2026, 8, 29, 12, 30);
  assert.match(formatLocal(ms, { timeZone: 'UTC', locale: 'en-US' }), /12:30\sPM/);
  assert.match(formatLocal(ms, { withDate: true, timeZone: 'UTC', locale: 'en-US' }), /Sep 29, 2026/);
  assert.equal(formatLocal(null), 'Unknown time');
  const dayOnly = formatLocal(ms, { dateOnly: true, timeZone: 'UTC', locale: 'en-US' });
  assert.match(dayOnly, /Sep 29, 2026/);
  assert.doesNotMatch(dayOnly, /12:30/);
  assert.equal(formatUtc(ms), '2026-09-29 12:30:00 UTC');
});

test('truncation helpers', () => {
  assert.deepEqual(truncateMiddle('gtin:00027242920262', 10, 4), { text: 'gtin:00027…0262', truncated: true });
  assert.deepEqual(truncateMiddle('short', 10, 4), { text: 'short', truncated: false });
  assert.deepEqual(truncateGraphemes('abcdef', 3), { text: 'abc…', truncated: true });
  const fam = '👨‍👩‍👧‍👦';
  assert.equal(truncateGraphemes(fam + 'x', 1).text, fam + '…');
  assert.equal(truncateGraphemes('🇺🇳🇺🇳', 1).text, '🇺🇳…');
});
