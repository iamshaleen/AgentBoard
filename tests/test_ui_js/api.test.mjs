import test from 'node:test';
import assert from 'node:assert/strict';
import { createApi } from '../../src/agentboard/ui/static/api.js';

const KEY = 'ab_testkey_0123456789abcdefghij';

function setup(handler, opts = {}) {
  const calls = [];
  const auth = { key: KEY, get() { return this.key; }, clear() { this.key = null; this.cleared = true; } };
  const budget = { taken: [], blocked: [], take: async (p) => { budget.taken.push(p); }, blockFor: (ms) => budget.blocked.push(ms) };
  const skew = { samples: [], add: (s) => skew.samples.push(s) };
  let lost = 0;
  const fetchImpl = async (url, init) => { calls.push({ url, init }); return handler(url, init); };
  const api = createApi({ auth, budget, clockSkew: skew, onAuthLost: () => { lost += 1; }, fetchImpl, isOnline: () => true, ...opts });
  return { api, calls, auth, budget, skew, lost: () => lost };
}
const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });

test('GET request shape: relative URL, query without empties, bearer and request id', async () => {
  const t = setup(() => json({ items: [] }, 200, { 'X-Request-Id': 'req_9', Date: 'Tue, 29 Sep 2026 12:00:00 GMT' }));
  const r = await t.api.get('/v1/queues', { limit: 50, q: '', cursor: null, state: 'IDLE' }, { priority: 'interactive' });
  assert.equal(t.calls[0].url, '/v1/queues?limit=50&state=IDLE');
  const init = t.calls[0].init;
  assert.equal(init.method, 'GET');
  assert.equal(init.headers.Authorization, 'Bearer ' + KEY);
  assert.match(init.headers['X-Request-Id'], /^ui_[0-9a-f]{16}$/);
  assert.equal(init.credentials, 'omit');
  assert.equal(init.redirect, 'error');
  assert.equal(init.referrerPolicy, 'no-referrer');
  assert.equal(init.cache, 'no-store');
  assert.equal(r.requestId, 'req_9');
  assert.deepEqual(r.body, { items: [] });
  assert.deepEqual(t.budget.taken, ['interactive']);
  assert.equal(t.skew.samples.length, 1);
});

test('invalid paths throw before any request', async () => {
  const t = setup(() => json({}));
  for (const p of ['/v2/x', 'https://x.example/v1/me', '/v1/../etc', '/v1//x', '/v1/./x', '/v1/a b', 'v1/me']) {
    await assert.rejects(() => t.api.get(p), /invalid path/, p);
  }
  assert.equal(t.calls.length, 0);
});

test('non-JSON and non-object 2xx become parse errors', async () => {
  const t = setup(() => new Response('<html>', { status: 200, headers: { 'Content-Type': 'text/html' } }));
  await assert.rejects(() => t.api.get('/v1/me'), { kind: 'parse' });
  const t2 = setup(() => json([1, 2]));
  await assert.rejects(() => t2.api.get('/v1/me'), { kind: 'parse' });
});

test('envelope mapping and request id fallback', async () => {
  const env = (code, status, extra = {}) => json({ error: { code, message: 'm', request_id: 'req_e', ...extra } }, status);
  let t = setup(() => env('not_a_member', 403));
  await assert.rejects(() => t.api.get('/v1/queues/q/webhook/deliveries'), { kind: 'not_a_member', requestId: 'req_e' });
  t = setup(() => env('queue_not_found', 404));
  await assert.rejects(() => t.api.get('/v1/queues/q'), { kind: 'not_found' });
  t = setup(() => env('invalid_task_type', 422, { details: { allowed: ['price_watch'] } }));
  await assert.rejects(() => t.api.get('/v1/queues'), (e) => e.kind === 'validation' && e.details.allowed[0] === 'price_watch');
  t = setup(() => env('invalid_cursor', 400));
  await assert.rejects(() => t.api.get('/v1/queues', { cursor: 'x' }), { kind: 'cursor' });
  t = setup(() => new Response('oops', { status: 502, headers: { 'X-Request-Id': 'gw_1' } }));
  await assert.rejects(() => t.api.get('/v1/queues'), (e) => e.kind === 'server' && e.requestId === 'gw_1');
});

test('401 clears the key and signals auth loss', async () => {
  const t = setup(() => json({ error: { code: 'invalid_key', message: 'no' } }, 401));
  await assert.rejects(() => t.api.get('/v1/me'), { kind: 'auth' });
  assert.equal(t.auth.cleared, true);
  assert.equal(t.lost(), 1);
});

test('missing key fails as auth without a request', async () => {
  const t = setup(() => json({}));
  t.auth.key = null;
  await assert.rejects(() => t.api.get('/v1/me'), { kind: 'auth' });
  assert.equal(t.calls.length, 0);
});

test('429 blocks the shared budget for Retry-After', async () => {
  const t = setup(() => json({ error: { code: 'rate_limited', message: 'slow', details: { retry_after_seconds: 7 } } }, 429, { 'Retry-After': '7' }));
  await assert.rejects(() => t.api.get('/v1/me'), (e) => e.kind === 'rate_limited' && e.retryAfterMs === 7000);
  assert.deepEqual(t.budget.blocked, [7000]);
});

test('network, offline and timeout errors', async () => {
  let t = setup(() => { throw new TypeError('failed'); });
  await assert.rejects(() => t.api.get('/v1/me'), { kind: 'network' });
  t = setup(() => { throw new TypeError('failed'); }, { isOnline: () => false });
  await assert.rejects(() => t.api.get('/v1/me'), { kind: 'offline' });
  t = setup((url, init) => new Promise((_, rej) => init.signal.addEventListener('abort', () => rej(init.signal.reason))), { timeoutMs: 20 });
  await assert.rejects(() => t.api.get('/v1/me'), { kind: 'timeout' });
});

test('view abort surfaces as AbortError, not a UiError', async () => {
  const ac = new AbortController();
  const t = setup((url, init) => new Promise((_, rej) => init.signal.addEventListener('abort', () => rej(init.signal.reason))));
  const p = t.api.get('/v1/me', {}, { signal: ac.signal });
  ac.abort();
  await assert.rejects(p, (e) => e.name === 'AbortError' && e.kind === undefined);
});

test('R2: asynchronous successful JSON completion after route abort rejects AbortError', async () => {
  let resolveBody, started;
  const body = new Promise((r) => { resolveBody = r; });
  const parsing = new Promise((r) => { started = r; });
  const t = setup(() => ({ ok: true, headers: new Headers({ 'Content-Type': 'application/json' }), json() { started(); return body; } }));
  const ctl = new AbortController(); const pending = t.api.get('/v1/queues', {}, { signal: ctl.signal });
  await parsing; ctl.abort(); resolveBody({ items: [] });
  await assert.rejects(pending, { name: 'AbortError' }); assert.equal(t.lost(), 0);
});

test('T243: a 401 for an old bearer cannot clear the replacement credential', async () => {
  let release;
  const held = new Promise((r) => { release = r; });
  const t = setup(() => held);
  const request = t.api.get('/v1/me');
  await new Promise((r) => setImmediate(r));
  t.auth.key = 'ab_synthetic_REPLACEMENT_01234567890';
  release(json({ error: { code: 'invalid_key' } }, 401));
  await assert.rejects(request, { kind: 'auth' });
  assert.equal(t.auth.key, 'ab_synthetic_REPLACEMENT_01234567890');
  assert.equal(t.auth.cleared, undefined); assert.equal(t.lost(), 0);
});
