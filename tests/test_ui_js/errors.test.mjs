import test from 'node:test';
import assert from 'node:assert/strict';
import { UiError, fromHttp, fromException, parseRetryAfter, copyFor, safeDetails, detailLines } from '../../src/agentboard/ui/static/lib/errors.js';
import { S } from '../../src/agentboard/ui/static/lib/strings.js';

const env = (code, extra = {}) => ({ error: { code, message: 'm', request_id: 'req_1', ...extra } });
const kind = (s, e, h, c) => fromHttp(s, e, h, c).kind;

test('status/code -> kind mapping (spec 4.5 table)', () => {
  assert.equal(kind(401, env('invalid_key')), 'auth');
  assert.equal(kind(401, null), 'auth');
  assert.equal(kind(403, env('not_a_member')), 'not_a_member');
  assert.equal(kind(403, env('forbidden')), 'forbidden');
  assert.equal(kind(404, env('queue_not_found')), 'not_found');
  assert.equal(kind(429, env('rate_limited'), '7'), 'rate_limited');
  assert.equal(kind(400, env('invalid_host')), 'host');
  assert.equal(kind(400, env('invalid_cursor')), 'cursor');
  assert.equal(kind(422, env('invalid_request'), null, { hadCursor: true }), 'cursor');
  assert.equal(kind(422, env('invalid_request'), null, { hadCursor: false }), 'validation');
  assert.equal(kind(422, env('invalid_task_type')), 'validation');
  for (const s of [405, 409, 413]) assert.equal(kind(s, null), 'unexpected');
  for (const s of [500, 502, 503]) assert.equal(kind(s, null), 'server');
});

test('429 retry-after from header, details, or default', () => {
  assert.equal(fromHttp(429, env('rate_limited'), '7').retryAfterMs, 7000);
  assert.equal(fromHttp(429, env('rate_limited', { details: { retry_after_seconds: 9 } }), null).retryAfterMs, 9000);
  assert.equal(fromHttp(429, null, null).retryAfterMs, 30000);
});

test('parseRetryAfter', () => {
  assert.equal(parseRetryAfter('7', 0), 7000);
  assert.equal(parseRetryAfter('0', 0), 1000);
  assert.equal(parseRetryAfter('99999', 0), 3600000);
  assert.equal(parseRetryAfter('Tue, 29 Sep 2026 12:00:10 GMT', Date.UTC(2026, 8, 29, 12, 0, 0)), 10000);
  assert.equal(parseRetryAfter('garbage', 0), null);
  assert.equal(parseRetryAfter(null, 0), null);
  assert.equal(parseRetryAfter('', 0), null);
});

test('details allow-list and caps', () => {
  const d = safeDetails({ allowed: ['a', 'b', 5], reason: 'x'.repeat(500), secret: 'nope', field: 'brand', limit: 3 });
  assert.deepEqual(Object.keys(d).sort(), ['allowed', 'field', 'limit', 'reason']);
  assert.equal(d.reason.length, 200);
  assert.deepEqual(d.allowed, ['a', 'b']);
  const e = fromHttp(400, env('x', { message: 'y'.repeat(1000) }), null);
  assert.equal(e.serverMessage.length, 300);
});

test('fromException', () => {
  assert.equal(fromException(new TypeError('x'), { online: true }).kind, 'network');
  assert.equal(fromException(new TypeError('x'), { online: false }).kind, 'offline');
  assert.equal(fromException(new Error('x'), { timedOut: true }).kind, 'timeout');
});

test('copyFor defined for every kind and JSON-safe', () => {
  for (const k of Object.keys(S.errors)) {
    const c = copyFor(new UiError({ kind: k, status: 503, requestId: 'r1' }), { countdown: '0:10' });
    assert.ok(c.title && c.body, k);
    assert.ok(!c.body.includes('{'), k + ' has unresolved placeholder');
  }
  const e = new UiError({ kind: 'server', status: 503, requestId: 'r1', serverMessage: 'boom' });
  assert.ok(detailLines(e).some((l) => l.includes('boom')));
  assert.ok(!JSON.stringify(e).includes('Bearer'));
});
