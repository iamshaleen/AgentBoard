import test from 'node:test';
import assert from 'node:assert/strict';
import { parseHash, buildHash, takeMailToken } from '../../src/agentboard/ui/static/lib/route.js';

test('parse/build round trips', () => {
  assert.deepEqual(parseHash(''), { name: 'landing', params: {}, query: {} });
  assert.deepEqual(parseHash('#/'), { name: 'landing', params: {}, query: {} });
  assert.equal(parseHash('#/me').name, 'me');
  assert.equal(parseHash('#/help').name, 'help');
  assert.deepEqual(parseHash('#/queue/q_sony'), { name: 'queue', params: { id: 'q_sony' }, query: {} });
  const b = parseHash('#/?q=sony%20headphones&state=IDLE&archived=1&task_type=price_watch&zzz=1');
  assert.deepEqual(b.query, { q: 'sony headphones', state: 'IDLE', archived: '1', task_type: 'price_watch' });
  assert.equal(buildHash('board', {}, b.query), '#/board?q=sony%20headphones&state=IDLE&archived=1&task_type=price_watch');
  assert.deepEqual(parseHash(buildHash('board', {}, b.query)).query, b.query);
  const f = parseHash('#/find?task_type=price_watch&gtin=00027242920262&brand=Sony');
  assert.equal(f.name, 'find');
  assert.deepEqual(parseHash(buildHash('find', {}, f.query)).query, f.query);
  assert.equal(buildHash('queue', { id: 'q_1' }), '#/queue/q_1');
  assert.equal(buildHash('me'), '#/me');
});

test('bad queue ids and unknown routes are notfound', () => {
  for (const h of ['#/queue/', '#/queue/a b', '#/queue/../x', '#/queue/' + 'a'.repeat(65), '#/queue/q/extra', '#/nope', '#main', '#/queue/%E0%A4%A']) {
    assert.equal(parseHash(h).name, 'notfound', h);
  }
  assert.throws(() => buildHash('queue', { id: '../x' }));
});

test('secret-like query names never survive parse or build', () => {
  const p = parseHash('#/?key=ab_x&token=y&API_KEY=z&Authorization=b&q=ok');
  assert.deepEqual(p.query, { q: 'ok' });
  const built = buildHash('board', {}, { key: 'ab_x', token: 't', api_key: 'k', authorization: 'a', q: 'ok' });
  assert.equal(built, '#/board?q=ok');
});

test('values trimmed and capped at 200; built hashes satisfy the href allow-list', () => {
  const p = parseHash('#/?q=' + 'x'.repeat(300));
  assert.equal(p.query.q.length, 200);
  assert.equal(parseHash('#/?q=%20%20').query.q, undefined);
  assert.match(buildHash('board', {}, { q: "it's (a) *test*!" }), /^#\/[A-Za-z0-9/_\-?=&%.~]*$/);
});

test('mail-link routes parse without the token and build as the bare route', () => {
  for (const name of ['verify-email', 'reset-password']) {
    assert.deepEqual(parseHash('#/' + name), { name, params: {}, query: {} });
    assert.deepEqual(parseHash(`#/${name}?token=abv_stubVALID_0123456789abcdefghij`), { name, params: {}, query: {} });
    assert.equal(buildHash(name, {}, { token: 'abv_x' }), '#/' + name);
  }
});

test('takeMailToken strips the token from the address at once (UI_SPEC 10.10)', () => {
  const TOK = 'abv_stubVALID_0123456789abcdefghij';
  const loc = { hash: '#/verify-email?token=' + TOK };
  const calls = [];
  const hist = { replaceState: (state, title, url) => { calls.push([state, title, url]); loc.hash = url; } };
  assert.deepEqual(takeMailToken(loc, hist), { name: 'verify-email', token: TOK });
  assert.deepEqual(calls, [[null, '', '#/verify-email']]);
  assert.ok(!loc.hash.includes('token') && !loc.hash.includes(TOK));
  // a second call (the same route again) finds nothing to take and does not touch history
  assert.deepEqual(takeMailToken(loc, hist), { name: 'verify-email', token: null });
  assert.equal(calls.length, 1);
  // any extra query on a mail route is dropped with it; the reset route works the same way
  const loc2 = { hash: '#/reset-password?x=1&token=abr_zzzzzzzzzzzzzzzzzzzzzzzz&y=2' };
  assert.equal(takeMailToken(loc2, { replaceState: (a, b, url) => { loc2.hash = url; } }).token, 'abr_zzzzzzzzzzzzzzzzzzzzzzzz');
  assert.equal(loc2.hash, '#/reset-password');
  // other routes are never touched, whatever their query holds
  const other = { hash: '#/?token=abv_x' };
  assert.equal(takeMailToken(other, { replaceState() { throw new Error('must not run'); } }), null);
  assert.equal(takeMailToken({ hash: '' }, { replaceState() { throw new Error('must not run'); } }), null);
});

test('T241: eight screens round-trip, with real queue identity and safe chooser routes', () => {
  for (const name of ['landing', 'trends', 'shopping', 'finance', 'travel', 'asset']) {
    assert.equal(parseHash(buildHash(name)).name, name);
  }
  for (const name of ['product', 'price-history', 'task']) {
    assert.equal(parseHash(buildHash(name)).params.id, undefined);
    assert.equal(parseHash(buildHash(name, { id: 'q_real-1' })).params.id, 'q_real-1');
    for (const bad of ['../oops', '%', 'x'.repeat(65), 'a%2Fb']) assert.equal(parseHash('#/' + name + '/' + bad).name, 'notfound');
    assert.throws(() => buildHash(name, { id: '../oops' }));
    assert.deepEqual(parseHash('#/' + name + '/q_real?token=secret').query, {});
  }
  assert.deepEqual(parseHash('#/?q=sony').query, { q: 'sony' });
  assert.deepEqual(parseHash('#/trends/shopping?task_type=other&q=sony&token=x').query, { task_type: 'price_watch', q: 'sony' });
  assert.equal(buildHash('shopping', {}, { task_type: 'other', state: 'IDLE' }), '#/trends/shopping?task_type=price_watch&state=IDLE');
});


test('T243 public root, canonical Board, About and safe legacy selection', () => {
  for (const hash of ['', '#', '#/', '/', '#/landing', '#/?', '#/?q=%20&state=&archived=', '#/?unknown=1&token=secret&API_KEY=secret']) {
    assert.equal(parseHash(hash).name, 'landing', hash);
    assert.deepEqual(parseHash(hash).query, {});
  }
  for (const name of ['board', 'about', 'account', 'me']) assert.equal(parseHash(buildHash(name)).name, name);
  assert.equal(buildHash('landing'), '#/');
  for (const filter of ['q', 'state', 'archived', 'task_type']) {
    const parsed = parseHash('#/?' + filter.toUpperCase() + '=value&token=secret');
    assert.equal(parsed.name, 'board'); assert.deepEqual(parsed.query, { [filter]: 'value' });
    assert.equal(buildHash('board', {}, parsed.query), '#/board?' + filter + '=value');
  }
  const hostile = '<script>" & x=1';
  const hash = buildHash('board', {}, { Q: '  ' + hostile + '  ', token: 'secret' });
  assert.deepEqual(parseHash(hash), { name: 'board', params: {}, query: { q: hostile } });
  assert.equal(parseHash('#/board?q=' + 'x'.repeat(300)).query.q.length, 200);
});
