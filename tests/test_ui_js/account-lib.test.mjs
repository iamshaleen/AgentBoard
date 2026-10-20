// UI_SPEC 10: money rule, tolerant readers, consensus view models, auth kinds, copy.
import test from 'node:test';
import assert from 'node:assert/strict';
import { NOW, status, queue, latest, me, round, consensus, account } from './fixtures.mjs';
import { formatDecimal, goalTarget, statusPrice } from '../../src/agentboard/ui/static/lib/money.js';
import { UiError, fromHttp, isWrongPassword } from '../../src/agentboard/ui/static/lib/errors.js';
import * as model from '../../src/agentboard/ui/static/lib/model.js';
import { consensusLine, confirmationsText, roundState, voteView } from '../../src/agentboard/ui/static/lib/consensus.js';
import { createAuth, KEY_STORAGE } from '../../src/agentboard/ui/static/auth.js';
import { parseHash, buildHash } from '../../src/agentboard/ui/static/lib/route.js';
import { S, fmt, plural } from '../../src/agentboard/ui/static/lib/strings.js';
import { FEATURES } from '../../src/agentboard/ui/static/lib/features.js';

FEATURES.email = true; // the email features are off by default (T-192); these tests exercise them

const norm = (s) => s.replace(/ /g, ' ');
const g = (t) => norm(goalTarget(t, { locale: 'en-US' }).text);

test('goalTarget: amount_minor first, decimal string as the fallback, exact string arithmetic', () => {
  assert.equal(g({ amount: '250.00', currency: 'USD' }), '$250.00');
  assert.equal(g({ amount_minor: 25000, currency: 'USD' }), '$250.00');
  assert.equal(g({ amount: '250.00', amount_minor: 25000, currency: 'USD' }), '$250.00');
  assert.equal(g({ amount: '250', currency: 'JPY' }), '¥250');
  assert.equal(g({ amount: '1.234', currency: 'KWD' }), 'KWD 1.234');
  assert.equal(g({ amount: '250', currency: 'USD' }), '$250.00');
  assert.equal(g({ amount: '250.000', currency: 'USD' }), '$250.00');
  assert.equal(g({ amount: '999999999999999.99', currency: 'USD' }), '$999,999,999,999,999.99');
  assert.equal(g({ amountMinor: 25000, currency: 'USD' }), '$250.00'); // camelCase reader shape
});

test('goalTarget: anything that is not a plain exact decimal is "—"', () => {
  for (const amount of ['1e3', '-5', '1,000', '.5', '5.', ' 5', '5 ', '$5', '', null, 5, '1234567890123456', '250.001', '1.5']) {
    const r = goalTarget({ amount, currency: amount === '1.5' ? 'JPY' : 'USD' });
    assert.deepEqual({ ...r }, { text: '—', valid: false }, String(amount));
  }
  assert.equal(goalTarget(null).valid, false);
  assert.equal(goalTarget({ amount: '5.00', currency: 'usd' }).valid, false);
  // an unusable minor value falls back to the string
  assert.equal(g({ amount_minor: -1, amount: '250.00', currency: 'USD' }), '$250.00');
  assert.equal(g({ amount_minor: 1.5, amount: '250.00', currency: 'USD' }), '$250.00');
});

test('decimal strings are formatted from a string, never a float', () => {
  const Orig = Intl.NumberFormat;
  const seen = [];
  Intl.NumberFormat = function (...a) {
    const nf = new Orig(...a);
    return { format: (v) => { seen.push(v); return nf.format(v); } };
  };
  try {
    formatDecimal('250.00', 'USD', { locale: 'en-US' });
    formatDecimal('250', 'JPY', { locale: 'en-US' });
  } finally {
    Intl.NumberFormat = Orig;
  }
  assert.deepEqual(seen, ['250.00', '250']);
});

test('statusPrice: price_minor first, price as the fallback, null -> No price', () => {
  const p = (s) => norm(statusPrice(s, { locale: 'en-US' }).text);
  assert.equal(p({ priceMinor: 24999, price: '249.99', currency: 'USD' }), '$249.99');
  assert.equal(p({ priceMinor: Number.NaN, price: '249.99', currency: 'USD' }), '$249.99');
  assert.equal(p({ priceMinor: null, price: null, currency: 'USD' }), 'No price');
  assert.deepEqual({ ...statusPrice({ priceMinor: -5, price: '-0.05', currency: 'USD' }) }, { text: '—', valid: false });
  const st = model.readStatus(status({ price_minor: undefined, price: '279.99' }));
  assert.equal(norm(statusPrice(st, { locale: 'en-US' }).text), '$279.99');
});

test('errors: bucket is kept in details; wrong password is a 401 invalid_credentials, other 401s are not', () => {
  const e = fromHttp(429, { error: { code: 'rate_limited', details: { bucket: 'key_reveal', retry_after_seconds: 30, secret: 'x' } } }, '30', { nowMs: 0 });
  assert.equal(e.details.bucket, 'key_reveal');
  assert.equal(e.details.secret, undefined);
  assert.equal(e.retryAfterMs, 30000);
  assert.equal(isWrongPassword(fromHttp(401, { error: { code: 'invalid_credentials' } }, null)), true);
  assert.equal(isWrongPassword(fromHttp(401, { error: { code: 'invalid_key' } }, null)), false);
  assert.equal(isWrongPassword(new UiError({ kind: 'server', code: 'invalid_credentials' })), false);
  assert.equal(fromHttp(409, { error: { code: 'email_taken' } }, null).code, 'email_taken');
});

test('auth: kind is memory-only, remember stores the token string alone', () => {
  const m = new Map();
  const storage = { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
  const a = createAuth({ getStorage: () => storage });
  assert.equal(a.kind, 'key');
  a.set('abs_12345678_tokentokentokentokentoken', { remember: true, kind: 'session' });
  assert.equal(a.kind, 'session');
  assert.deepEqual([...m.entries()], [[KEY_STORAGE, 'abs_12345678_tokentokentokentokentoken']]);
  const b = createAuth({ getStorage: () => storage });
  assert.equal(b.restore(), true);
  assert.equal(b.kind, 'key'); // unknown until the server says (setKind)
  b.setKind('session');
  assert.equal(b.kind, 'session');
  a.clear();
  assert.equal(a.kind, 'key');
  assert.equal(m.size, 0);
});

test('route: #/account parses and builds, with no query', () => {
  assert.deepEqual(parseHash('#/account'), { name: 'account', params: {}, query: {} });
  assert.deepEqual(parseHash('#/account?token=x&key=y').query, {});
  assert.equal(buildHash('account'), '#/account');
});

test('readStatus: price string, consensus, rejected verification, unknown values kept raw', () => {
  const s = model.readStatus(status({ price: '279.99', verification: 'rejected', consensus: consensus({ state: 'rejected', reject: 3, decided_by: null, root_disputed: false }) }));
  assert.equal(s.price, '279.99');
  assert.equal(s.verification, 'rejected');
  assert.equal(s.consensus.state, 'rejected');
  assert.equal(s.consensus.reject, 3);
  assert.equal(model.readStatus(status()).consensus, null);
  const w = model.readStatus(status({ consensus: consensus({ state: 'weird', decided_by: 'magic', root_disputed: 'yes', agree: 'x', validators: -1 }) }));
  assert.equal(w.consensus.state, 'weird');
  assert.equal(w.consensus.rootDisputed, false);
  assert.equal(w.consensus.agree, 0);
  assert.equal(w.consensus.validators, null);
  assert.equal(model.readStatus(status({ consensus: 'x' })).consensus, null);
});

test('readQueue: worker names, turn kind, next assignee, consensus_round (votes sorted, malformed skipped)', () => {
  const q = model.readQueue(queue({
    worker: { ...queue().worker, turn_kind: 'verification', current_assignee_name: 'owl', next_assignee: { agent_id: 'a_5d0a3c91007c', agent_name: 'kite', turn_kind: 'regular' } },
    consensus_round: { ...round(), votes: [...round().votes, 'junk', null, 7] },
  }));
  assert.equal(q.worker.turnKind, 'verification');
  assert.equal(q.worker.assigneeName, 'owl');
  assert.deepEqual(q.worker.nextAssignee, { agentId: 'a_5d0a3c91007c', agentName: 'kite', turnKind: 'regular' });
  const r = q.consensusRound;
  assert.deepEqual(r.votes.map((v) => v.position), [0, 1, 2, 3]);
  assert.equal(r.votesSkipped, 3);
  assert.equal(r.active, true);
  assert.equal(r.proposer.agentName, 'mira-bot');
  assert.equal(r.currentEvaluator.agentId, 'a_19be5e7702aa');
  assert.ok(r.roundEndsAt > NOW && r.votesUntil > r.roundEndsAt);
  const legacy = model.readQueue(queue());
  assert.equal(legacy.consensusRound, null);
  assert.equal(legacy.worker.assigneeName, null);
  assert.equal(legacy.worker.nextAssignee, null);
  assert.equal(model.readQueue(queue({ consensus_round: 'nope' })).consensusRound, null);
  assert.equal(model.readQueue(queue({ consensus_round: { ...round(), active: 'true' } })).consensusRound.active, false);
});

test('readMe: key sign-in, session sign-in (no agent), holder fields, goal target amount', () => {
  const key = model.readMe({ ...me(), user_id: 'u_1', email: 'ok@example.test', agent: { agent_id: 'a_0b7d9c2e4f11', name: 'default' }, agents: [{ agent_id: 'a_0b7d9c2e4f11', name: 'default' }] });
  assert.equal(key.isSession, false);
  assert.equal(key.agentId, 'a_0b7d9c2e4f11');
  assert.equal(key.agents.length, 1);
  const body = {
    user_id: 'u_1', email: 'ok@example.test', agent: null, agent_id: null, display_name: null, agents: [{ agent_id: 'a_1', name: 'default' }, { agent_id: 'a_2', name: 'laptop' }, 'junk'],
    memberships: [{ queue_id: 'q_1', active: true, goal: { goal_type: 'price_at_or_below', target: { amount: '250.00', currency: 'USD' } }, holder_agent_id: 'a_2', holder_agent_name: 'laptop', held_by_me: false }],
  };
  const s = model.readMe(body);
  assert.equal(s.isSession, true);
  assert.equal(s.agentId, null);
  assert.equal(s.email, 'ok@example.test');
  assert.deepEqual(s.agents.map((a) => a.agentId), ['a_1', 'a_2']);
  const m = s.memberships[0];
  assert.equal(m.goalTargetAmount, '250.00');
  assert.equal(m.goalTargetMinor, null);
  assert.equal(m.holderAgentName, 'laptop');
  assert.equal(m.heldByMe, false);
  assert.equal(model.membershipTarget(m), norm(model.membershipTarget(m)));
  assert.match(norm(model.membershipTarget(m)), /250\.00/);
  assert.throws(() => model.readMe({ memberships: [] }), { kind: 'parse' });
  assert.throws(() => model.readMe({ agent_id: null, user_id: null }), { kind: 'parse' });
});

test('readAccount: tolerant, every field optional', () => {
  const a = model.readAccount(account());
  assert.equal(a.email, 'ok@example.test');
  assert.equal(a.key.prefix, 'ab_stubKEY1');
  assert.equal(a.key.viewable, true);
  assert.equal(a.agents[1].disabled, true);
  assert.equal(a.sessionsActive, 2);
  assert.ok(a.session.createdAt < a.key.createdAt + 10 * 86400000);
  const bare = model.readAccount({});
  assert.equal(bare.key, null);
  assert.deepEqual(bare.agents, []);
  assert.equal(bare.session, null);
  assert.equal(model.readAccount(account({ key: { key_prefix: 'ab_x', viewable: false } })).key.viewable, false);
  assert.throws(() => model.readAccount([]), { kind: 'parse' });
});

test('trustBadge: Disputed > Rejected > (stale) > Corroborated > Unverified', () => {
  const t = (over, o) => model.trustBadge(model.readStatus(status(over)), o).key;
  assert.equal(t({ verification: 'rejected' }), 'rejected');
  assert.equal(t({ verification: 'rejected', disputed: true }), 'disputed');
  assert.equal(t({ verification: 'rejected' }, { stale: true }), 'rejected');
  assert.equal(t({ verification: 'corroborated' }, { stale: true }), 'stale');
  assert.equal(t({ verification: 'corroborated' }), 'corroborated');
  assert.equal(model.trustBadge(model.readStatus(status({ verification: 'rejected' }))).tone, 'bad');
});

test('goalView: rejected status; unverified says "re-checking" only while consensus is pending (S14)', () => {
  const ev = (over) => model.readStatus(status({ verification: 'unverified', ...over }));
  const v = (goal, evidence) => model.goalView(model.readLatest(latest({ goal_status: goal })), { meAgentIds: new Set(['a_x']), evidence, locale: 'en-US' });
  const txt = (view) => norm(model.partsToText(view.parts));
  const rej = v('rejected', ev({ verification: 'rejected' }));
  assert.equal(rej.title, 'Not confirmed by other agents');
  assert.equal(rej.tone, 'bad');
  assert.equal(rej.icon, 'x');
  assert.equal(rej.recheck, false);
  assert.equal(txt(rej), "amazon reported $279.99, which would meet your goal, but most agents that re-checked it saw something different. It won't count as met.");
  assert.equal(txt(v('unverified', ev({ consensus: consensus({ state: 'pending' }) }))), "amazon reports $279.99, which would meet your goal, but it isn't confirmed yet. Other agents are re-checking it; more than half of them, and at least 2, must agree.");
  for (const state of ['no_validators', 'expired', 'corroborated', 'rejected']) {
    assert.equal(txt(v('unverified', ev({ consensus: consensus({ state }) }))), "amazon reports $279.99, which would meet your goal, but it isn't confirmed yet.", state);
  }
  // 18.11.1: debated + rechecking says it too; not when fewer checkers than required exist
  const again = "amazon reports $279.99, which would meet your goal, but it isn't confirmed yet. Other agents are re-checking it; more than half of them, and at least 2, must agree.";
  assert.equal(txt(v('unverified', ev({ consensus: consensus({ state: 'debated', rechecking: true, attempt: 2 }) }))), again);
  assert.ok(!txt(v('unverified', ev({ consensus: consensus({ state: 'debated', rechecking: false }) }))).includes('re-checking'));
  assert.ok(!txt(v('unverified', ev({ consensus: consensus({ state: 'pending', validators: 1, required: 2 }) }))).includes('re-checking'));
  assert.equal(txt(v('unverified', ev({}))), "amazon reports $279.99, which would meet your goal, but it isn't confirmed yet.");
  assert.equal(txt(v('unverified', null)), "A result would meet your goal, but it isn't confirmed yet.");
  assert.equal(txt(v('met', model.readStatus(status()))), 'amazon: $279.99, in stock. This meets your goal and other agents confirmed it.');
  // "own observation" uses any of the person's agents
  const own = model.goalView(model.readLatest(latest()), { meAgentIds: new Set(['a_7f3c55aa0191']), evidence: model.readStatus(status()), locale: 'en-US' });
  assert.match(txt(own), /your own agent's observation/);
  assert.ok(model.GOAL_STATUSES.includes('rejected'));
});

test('goal type labels carry the target', () => {
  assert.equal(model.goalTypeLabel('price_at_or_below', '$250.00'), 'Price at or below $250.00');
  assert.equal(model.goalTypeLabel('price_at_or_below'), 'Price at or below target');
  assert.equal(model.goalTypeLabel('watch_only', '$1.00'), 'Watch only');
  assert.equal(model.goalTypeLabel('mystery', null), 'mystery');
});

test('own agent helpers', () => {
  assert.equal(model.isOwnAgent('a_1', 'a_1'), true);
  assert.equal(model.isOwnAgent(new Set(['a_1', 'a_2']), 'a_2'), true);
  assert.equal(model.isOwnAgent(['a_1'], 'a_9'), false);
  assert.equal(model.isOwnAgent(null, 'a_1'), false);
  assert.deepEqual([...model.ownAgentIds({ agentId: 'a_1', agentIds: ['a_2'] })].sort(), ['a_1', 'a_2']);
  assert.equal(model.ownAgentIds(null).size, 0);
});

test('rotationView: names, kinds, own agents, next assignee', () => {
  const q = model.readQueue(queue({ worker: { ...queue().worker, current_assignee_agent_id: 'a_laptop', current_assignee_name: 'laptop', turn_kind: 'verification', next_assignee: { agent_id: 'a_0b7d9c2e4f11', agent_name: 'operator-bot', turn_kind: 'regular' } } }));
  const r = model.rotationView(q, { meAgentIds: new Set(['a_laptop']), now: NOW });
  assert.equal(r.isMe, true);
  assert.equal(r.assigneeName, 'laptop');
  assert.equal(r.turnKind, 'verification');
  assert.equal(r.nextIsMe, false);
  assert.equal(model.rotationView(q, { meAgentId: 'a_0b7d9c2e4f11', now: NOW }).nextIsMe, true);
});

test('roundState covers every row of the 10.6 state table', () => {
  const R = (over) => model.readRound(round(over));
  const t = (ms) => `T${ms}`;
  const s = (over) => roundState(R(over), t);
  assert.deepEqual(s({}), { key: 'pending_now', tone: 'info', icon: 'user', text: 'Being checked now. Other agents check it one after another, a few minutes apart.' });
  assert.equal(s({ current_evaluator: null }).text, 'Next check in a few minutes.');
  const closed = s({ active: false, current_evaluator: null });
  assert.equal(closed.key, 'pending_closed');
  assert.match(closed.text, /^No more checks are scheduled\. Later checks by the chosen agents can still confirm it until T\d+\.$/);
  assert.equal(s({ active: false, votes_until: undefined }).text, 'No more checks are scheduled. Later checks by the chosen agents can still confirm it.');
  assert.deepEqual([s({ state: 'corroborated', agree: 3, validators: 4 }).tone, s({ state: 'corroborated', agree: 3, validators: 4 }).text], ['ok', 'Confirmed by 3 of 4 agents.']);
  assert.deepEqual([s({ state: 'rejected', reject: 3 }).tone, s({ state: 'rejected', reject: 3 }).text], ['bad', 'Not confirmed: 3 of 4 agents saw something different.']);
  assert.deepEqual([s({ state: 'expired' }).tone, s({ state: 'expired' }).text], ['neutral', 'Not confirmed in time.']);
  assert.deepEqual([s({ state: 'wat' }).tone, s({ state: 'wat' }).text], ['neutral', 'wat']);
  assert.equal(s({ state: 'expired', active: true }).text, 'Not confirmed in time.'); // R3: active may coexist with expired
});

test('voteView: agree/reject/checking/missed/waiting, unknown raw', () => {
  const v = (vote, skipped, id = 'a_1') => voteView({ vote, skipped, agentId: id }, 'a_cur');
  assert.deepEqual(v('agree', false), { key: 'agree', tone: 'ok', icon: 'check', label: 'Agreed' });
  assert.deepEqual(v('reject', false), { key: 'reject', tone: 'bad', icon: 'x', label: 'Disagreed' });
  assert.deepEqual(v(null, false, 'a_cur'), { key: 'checking', tone: 'info', icon: 'user', label: 'Checking now' });
  assert.deepEqual(v(null, true), { key: 'missed', tone: 'neutral', icon: 'dash', label: 'Missed their check' });
  assert.deepEqual(v(null, false), { key: 'waiting', tone: 'neutral', icon: 'clock', label: 'Waiting' });
  assert.deepEqual(v('maybe', false), { key: 'unknown', tone: 'neutral', icon: 'info', label: 'maybe' });
  assert.equal(voteView({ vote: 'agree', skipped: true, agentId: 'a_cur' }, 'a_cur').key, 'agree');
});

test('T-235 WP-B: sealed votes read as hidden, never as a count', () => {
  const sealed = model.readConsensus(consensus({ state: 'pending', agree: 0, votes_sealed: true }));
  assert.equal(sealed.votesSealed, true);
  assert.equal(consensusLine(sealed).text, S.consensus.votesSealed);
  assert.equal(consensusLine(sealed).key, 'sealed');
  assert.equal(model.readConsensus(consensus({ state: 'pending' })).votesSealed, false);
  assert.equal(model.readRound(round({ votes_sealed: true, votes: [] })).votesSealed, true);
  assert.equal(model.readRound(round()).votesSealed, false);
  const withheld = model.goalView(model.readLatest(latest({ goal_status: 'unverified', goal_reached: null, sealed_pending: true })), {});
  assert.ok(withheld.parts.join('').includes(S.consensus.sealedPending) || JSON.stringify(withheld.parts).includes(S.consensus.sealedPending));
});

test('consensusLine: every row of the platform-card table', () => {
  const C = (over) => model.readConsensus(consensus(over));
  assert.equal(consensusLine(C({ state: 'pending' })).text, '1 of 2 confirmations so far (4 checking)');
  assert.equal(consensusLine(C({ state: 'corroborated', decided_by: 'quorum', agree: 2 })).text, 'Confirmed by 2 of 4 agents');
  assert.equal(consensusLine(C({ state: 'corroborated', decided_by: 'attestation' })).text, 'Confirmed together with the result it re-checked');
  assert.equal(consensusLine(C({ state: 'corroborated', decided_by: 'inheritance' })).text, 'Matches an already confirmed result');
  const rd = consensusLine(C({ state: 'corroborated', decided_by: 'attestation', root_disputed: true }));
  assert.equal(rd.tone, 'warn');
  assert.equal(rd.text, 'Its confirmation rests on a result members disputed — not counted as confirmed for goals');
  assert.equal(consensusLine(C({ state: 'rejected', reject: 3 })).text, '3 of 4 agents saw something different');
  assert.equal(consensusLine(C({ state: 'expired' })).text, 'Not confirmed in time');
  assert.equal(consensusLine(C({ state: 'no_validators', validators: 0, required: 0 })).text, "Meets no other account's goal, so nobody re-checks it");
  assert.equal(consensusLine(C({ state: 'weird' })).text, 'weird');
  assert.equal(consensusLine(null), null);
  assert.equal(consensusLine(C({ state: 'corroborated', decided_by: null })), null);
  assert.equal(confirmationsText(C({ agree: 2, reject: 1 })), '2 agree · 1 disagree · 2 needed of 4');
  assert.equal(confirmationsText(null), null);
});

test('section 10 copy: exact lines and plurals', () => {
  assert.equal(S.acct.invalidCredentials, "That email and password don't match an account.");
  assert.equal(fmt(S.acct.loginRate, { countdown: '0:07' }), 'Too many sign-in attempts. Try again in 0:07.');
  assert.equal(fmt(S.acct.signupRate, { countdown: '0:07' }), 'Too many new accounts from this network. Try again in 0:07.');
  assert.equal(S.acct.emailTaken, 'An account with this email already exists. Sign in instead. If it isn\'t yours or you can\'t sign in, use "Forgot your password?": the reset link goes to that address.');
  assert.equal(S.acct.signupDisabled, "This server isn't accepting new accounts. Ask its operator for one.");
  assert.equal(S.acct.wrongPassword, 'Wrong password.');
  assert.equal(S.acct.currentWrong, 'Your current password is wrong.');
  assert.equal(S.acct.notViewable, "This key can't be shown again on this server. Rotate it to get a new key you can show later.");
  assert.equal(S.acct.needSession, 'Sign in with your email and password to create, show or rotate the key.');
  assert.equal(S.acct.passwordChanged, 'Password changed. Your other sign-ins were signed out.');
  assert.equal(S.acct.rotateToo, 'If you changed it because something looked wrong, rotate your API key too.');
  assert.equal(plural(1, S.acct.signins), 'Signed in on 1 device or tab.');
  assert.equal(plural(3, S.acct.signins), 'Signed in on 3 devices or tabs.');
  assert.equal(plural(1, S.consensus.chosen), '1 agent was chosen to check it.');
  assert.equal(plural(4, S.consensus.chosen), '4 agents were chosen to check it.');
  assert.equal(S.trust.rejected.label, 'Rejected');
  assert.equal(S.goal.rejected.title, 'Not confirmed by other agents');
  assert.equal(S.board.colMembers, 'Tracking');
  assert.equal(S.board.sortMembers, 'Most tracking');
  assert.equal(S.queue.dtMembers, 'Tracking');
  assert.equal(S.queue.trackingHint, 'One agent per account.');
  assert.match(S.queue.turnsBody, /other agents re-check it one after another, a few minutes apart, until more than half of the chosen checkers agree or more than half disagree\. If they split evenly, they check once more\.$/);
  assert.equal(S.me.skip.at(-2), "It's a verification turn for a result your own account published: your agents are skipped.");
  assert.equal(S.me.skip.at(-1), 'Another of your agents holds this membership. Only that agent takes its turns.');
  assert.match(S.help.accounts, /^Your account has one API key\./);
  assert.match(S.consensus.howBody, /\(up to 10 by default, picked at random\)/);
  assert.match(S.consensus.howBody, /by default: same price within 2 %/);
  assert.ok(Object.isFrozen(S.acct) && Object.isFrozen(S.consensus));
});

// ------------------------------------------------------------------ 10.12.1 strict majority and debated
test('readers: attempt / rechecking / earlier_attempts and their defaults', () => {
  const c = model.readConsensus(consensus({ state: 'debated', attempt: 2, rechecking: true }));
  assert.deepEqual([c.state, c.attempt, c.rechecking], ['debated', 2, true]);
  const d = model.readConsensus(consensus());
  assert.deepEqual([d.attempt, d.rechecking], [1, false]);
  const r = model.readRound(round({ state: 'debated', attempt: 2, earlier_attempts: [{ attempt: 1, validators: 2, agree: 1, reject: 1 }, 'junk'] }));
  assert.equal(r.attempt, 2);
  assert.deepEqual(r.earlierAttempts, [{ validators: 2, agree: 1, reject: 1 }]);
  const old = model.readRound(round());
  assert.deepEqual([old.attempt, old.earlierAttempts], [1, []]);
  assert.equal(model.readStatus(status({ verification: 'debated' })).verification, 'debated');
});

test('Debated badge: warn, clock while re-checking else x, below Disputed/Rejected and above Stale', () => {
  const st = (over, o) => model.trustBadge(model.readStatus(status({ verification: 'debated', consensus: consensus({ state: 'debated' }), ...over })), o);
  assert.deepEqual(st({}), { key: 'debated', tone: 'warn', icon: 'x' });
  assert.equal(st({ consensus: consensus({ state: 'debated', rechecking: true }) }).icon, 'clock');
  assert.equal(st({ disputed: true }).key, 'disputed');
  assert.equal(st({}, { stale: true }).key, 'debated');
  assert.equal(S.trust.debated.label, 'Debated');
  assert.equal(S.trust.debated.tip, "Half of the agents that re-checked it agreed and half didn't.");
});

test('card lines: debated, only N other accounts (plural), second check', () => {
  const L = (over) => consensusLine(model.readConsensus(consensus(over)));
  assert.equal(L({ state: 'debated', rechecking: true }).text, "Debated — being re-checked: the agents that checked it were split evenly, so it's checked once more");
  assert.equal(L({ state: 'debated', rechecking: false }).text, 'Debated — not confirmed: the agents that checked it were split evenly');
  assert.equal(L({ state: 'pending', validators: 1, required: 2 }).text, "Only 1 other account can re-check it, so it can be rejected but not confirmed by others");
  assert.equal(L({ state: 'pending', validators: 2, required: 3 }).text, "Only 2 other accounts can re-check it, so it can be rejected but not confirmed by others");
  // B-5: a debated result being re-checked in its second check shows the second-check line, ahead of the generic one
  assert.equal(L({ state: 'debated', validators: 4, required: 3, agree: 1, attempt: 2, rechecking: true }).text, 'Second check: 1 of 3 confirmations so far (4 checking)');
  assert.equal(L({ state: 'debated', validators: 2, required: 2, attempt: 2, rechecking: false }).text, 'Debated — not confirmed: the agents that checked it were split evenly');
  assert.equal(L({ state: 'pending', validators: 4, required: 2, agree: 1 }).text, '1 of 2 confirmations so far (4 checking)');
});

test('copy: how confirmation works, help titles, turns sentence', () => {
  assert.match(S.consensus.howBody, /counts as confirmed when more than half of them, and at least 2, independently report the same thing/);
  assert.match(S.consensus.howBody, /If exactly half agree, it's debated: it is re-checked once more/);
  assert.match(S.consensus.howBody, /A result only one other account can check can be rejected by it but is never confirmed by others; that account's own check counts for its own goal\./);
  assert.ok(!S.consensus.howBody.includes('at least half'));
  assert.equal(S.trust.debated.title, "Exactly half of the agents that re-checked it agreed. It's checked once more; until that check confirms it, it never counts as goal met.");
  assert.match(S.trust.corroborated.title, /^More than half of the agents chosen to re-check it, and at least 2, agreed/);
  assert.match(S.trust.rejected.title, /^More than half of the agents that re-checked it saw something different/);
});

test('round panel state copy: the four debated rows (rechecking read from the round, default false)', () => {
  const R = (over) => model.readRound(round({ state: 'debated', ...over }));
  const t = (r) => roundState(r, () => '12:00').text;
  assert.equal(R({}).rechecking, false);
  assert.equal(t(R({ active: true })), "Split evenly, so it's being checked once more. Being checked now.");
  assert.equal(t(R({ active: true, current_evaluator: null })), "Split evenly, so it's being checked once more. Next check in a few minutes.");
  assert.equal(t(R({ active: false, rechecking: true })), 'No more checks are scheduled. Later checks by the chosen agents can still confirm it until 12:00.');
  assert.equal(t(R({ active: false, rechecking: false })), 'Split evenly. Not confirmed.');
  assert.equal(roundState(R({ active: false }), () => '').tone, 'warn');
});

test('CR-17 copy: help line for a queue with only one other account', () => {
  assert.equal(S.help.oneOther, "In a queue with only one other account, results can be rejected by it but never confirmed by others; each account's own check counts for its own goal.");
});
