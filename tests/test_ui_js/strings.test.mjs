import test from 'node:test';
import assert from 'node:assert/strict';
import { S, fmt, plural } from '../../src/agentboard/ui/static/lib/strings.js';

test('plural picks the singular only for exactly 1', () => {
  const forms = { one: '{n} member', other: '{n} members' };
  assert.equal(plural(1, forms), '1 member');
  assert.equal(plural('1', forms), '1 member');
  assert.equal(plural(0, forms), '0 members');
  assert.equal(plural(2, forms), '2 members');
  assert.equal(plural(11, forms), '11 members');
  assert.equal(plural('—', forms), '— members');
  assert.equal(plural(null, forms), 'null members');
});

test('plural supports extra placeholders and does not mutate the frozen strings', () => {
  assert.equal(plural(1, { one: '{n} of {total}', other: '{n} of {total}' }, { total: 5 }), '1 of 5');
  assert.ok(Object.isFrozen(S.board.publishersLine));
});

test('board counts: "{n} tracking" (one agent per account), 1 publisher, others plural', () => {
  assert.equal(fmt(S.board.trackingCount, { n: 1 }), '1 tracking');
  assert.equal(fmt(S.board.trackingCount, { n: 3 }), '3 tracking');
  assert.equal(plural(1, S.board.publishersLine), '1 publisher in 24 h');
  assert.equal(plural(0, S.board.publishersLine), '0 publishers in 24 h');
  assert.equal(plural(1, S.live.boardLoaded), 'Board loaded, 1 queue');
  assert.equal(plural(2, S.live.boardLoaded), 'Board loaded, 2 queues');
});

test('other counts: memberships, results, flags', () => {
  const line = (a, p) => fmt(S.me.counts, { active: plural(a, S.me.activeCount), past: fmt(S.me.pastCount, { n: p }) });
  assert.equal(line(1, 0), '1 active membership · 0 past');
  assert.equal(line(2, 1), '2 active memberships · 1 past');
  assert.equal(plural(1, S.queue.resultsHere), '· 1 result here');
  assert.equal(plural(4, S.queue.resultsHere), '· 4 results here');
  assert.equal(plural(1, S.queue.flagsN), '1 flag');
  assert.equal(plural(2, S.queue.flagsN), '2 flags');
});

test('copy that mentions server limits does not state them as fixed facts', () => {
  const hint = S.queue.intervalHint;
  assert.match(hint, /configured limits/);
  assert.match(hint, /by default/);
  assert.doesNotMatch(hint, /kept between 5 and 60 minutes/);
  assert.match(S.help.budget, /the default is 120 requests a minute/);
  // The sign-in note states the console's own ceiling (12 a minute) and names 120 as the
  // DEFAULT, never as "10 % of the allowance" (true only for the default read limit).
  const handling = S.signin.handlingBody;
  assert.match(handling, /at most 12 requests a minute/);
  assert.match(handling, /about 10 % of the default read limit of 120 a minute/);
  assert.doesNotMatch(handling, /about 10 % of it at most/);
  assert.doesNotMatch(S.help.budget, /server's default of 120 a minute/);
  assert.match(S.trust.corroborated.title, /by default/);
  const paused = S.me.skip.join(' ');
  assert.match(paused, /server-set maximum \(7 days by default\)/);
  assert.doesNotMatch(paused, /After 3 missed turns/);
});
