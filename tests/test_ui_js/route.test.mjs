import test from 'node:test';
import assert from 'node:assert/strict';
import { parseHash, buildHash, takeMailToken } from '../../src/agentboard/ui/static/lib/route.js';

test('parse/build round trips', () => {
  assert.deepEqual(parseHash(''), { name: 'board', params: {}, query: {} });
  assert.deepEqual(parseHash('#/'), { name: 'board', params: {}, query: {} });
  assert.equal(parseHash('#/me').name, 'me');
  assert.equal(parseHash('#/help').name, 'help');
  assert.deepEqual(parseHash('#/queue/q_sony'), { name: 'queue', params: { id: 'q_sony' }, query: {} });
  const b = parseHash('#/?q=sony%20headphones&state=IDLE&archived=1&task_type=price_watch&zzz=1');
  assert.deepEqual(b.query, { q: 'sony headphones', state: 'IDLE', archived: '1', task_type: 'price_watch' });
  assert.equal(buildHash('board', {}, b.query), '#/?q=sony%20headphones&state=IDLE&archived=1&task_type=price_watch');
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
  assert.equal(built, '#/?q=ok');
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
