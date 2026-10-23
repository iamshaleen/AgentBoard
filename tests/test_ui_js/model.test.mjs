import test from 'node:test';
import assert from 'node:assert/strict';
import {
  readStatus, readRound, readQueue, readQueueList, readLatest, readHistory, readMe, readDeliveries, readSearch, goalView, rotationView, webhookHealth,
  stalePlatforms, sparkSeries, trustBadge, findEvidence, evidenceCardId, sortQueues, partsToText, GOAL_STATUSES,
} from '../../src/agentboard/ui/static/lib/model.js';
import { S } from '../../src/agentboard/ui/static/lib/strings.js';
import { NOW, status, queue, latest, me, delivery, legacyQueue, round, person } from './fixtures.mjs';

const ID = 'a_0b7d9c2e4f11';

test('readers accept v1.1 shapes', () => {
  const s = readStatus(status());
  assert.equal(s.platform, 'amazon');
  assert.equal(s.verification, 'corroborated');
  assert.equal(s.corroboratedBy, 's_88');
  assert.equal(s.observedAgeSeconds, 270);
  assert.equal(s.publisher.queuePublishCount, 12);
  const q = readQueue(queue());
  assert.equal(q.publishers24h, 2);
  assert.equal(q.worker.verifyPlatform, 'amazon');
  assert.equal(q.archived, false);
});

test('legacy shapes: optional fields default without throwing', () => {
  const q = readQueue(legacyQueue());
  assert.equal(q.archived, null);
  assert.equal(q.publishers24h, null);
  assert.deepEqual(q.untrustedFields, ['title']);
  assert.equal(q.worker.verifyPlatform, null);
  const s = readStatus({ id: 's1', platform: 'x', publisher: { agent_id: 'a_1' } });
  assert.equal(s.verification, null);
  assert.equal(s.disputed, false);
  assert.equal(s.priceMinor, null);
  assert.deepEqual(s.untrustedFields.slice(0, 2), ['platform', 'promo_code']);
});

test('distinct_publishers_24h alias; corroborated_by object; disputed_at implies disputed', () => {
  assert.equal(readQueue({ id: 'q', distinct_publishers_24h: 3 }).publishers24h, 3);
  assert.equal(readStatus(status({ corroborated_by: { id: 's_5' } })).corroboratedBy, 's_5');
  assert.equal(readStatus(status({ disputed: false, disputed_at: '2026-09-29T11:00:00Z' })).disputed, true);
});

test('required-field violations throw parse errors', () => {
  for (const bad of [null, [], {}, { id: 5 }, { id: '' }]) assert.throws(() => readQueue(bad), { kind: 'parse' });
  assert.throws(() => readStatus({ id: 's' }), { kind: 'parse' });
  assert.throws(() => readStatus({ platform: 'x' }), { kind: 'parse' });
  assert.throws(() => readMe({ memberships: [] }), { kind: 'parse' });
  assert.throws(() => readQueueList({ items: 'x' }), { kind: 'parse' });
  assert.throws(() => readHistory({}), { kind: 'parse' });
});

test('list readers skip malformed rows and count them', () => {
  const r = readQueueList({ items: [queue(), { nope: 1 }, queue({ id: 'q2' })], next_cursor: 'abc' });
  assert.equal(r.items.length, 2);
  assert.equal(r.skipped, 1);
  assert.equal(r.nextCursor, 'abc');
});

test('garbage types normalise to null / NaN', () => {
  const s = readStatus(status({ price_minor: '27999', in_stock: 'true', flags_count: -3, verification: 'trusted', promo_code: 12 }));
  assert.ok(Number.isNaN(s.priceMinor));
  assert.equal(s.inStock, null);
  assert.equal(s.flagsCount, 0);
  assert.equal(s.verification, null);
  assert.equal(s.verificationUnknown, true);
  assert.equal(s.promoCode, null);
  assert.equal(readStatus(status({ price_minor: null })).priceMinor, null);
});

test('latest_by_platform as array, object keyed by platform, absent', () => {
  const arr = readLatest(latest());
  assert.deepEqual(arr.latestByPlatform.map((s) => s.platform), ['amazon', 'bestbuy']);
  const obj = readLatest({ ...latest(), latest_by_platform: { walmart: status({ id: 's3', platform: 'walmart' }), amazon: status() } });
  assert.deepEqual(obj.latestByPlatform.map((s) => s.platform), ['amazon', 'walmart']);
  const noPlat = readLatest({ status_update: status(), goal_reached: false });
  assert.equal(noPlat.latestByPlatform.length, 1);
  assert.equal(noPlat.goalStatus, null);
  assert.equal(readLatest({ status_update: null, goal_reached: null }).latestByPlatform.length, 0);
});

test('me reader: goal shapes, R-1 fields, paging', () => {
  const m = readMe(me());
  assert.equal(m.agentId, ID);
  assert.equal(m.memberships[0].goalType, 'price_at_or_below');
  assert.equal(m.memberships[0].hasR1, false);
  assert.equal(m.memberships[1].active, false);
  assert.ok(m.memberships[1].leftAt > 0);
  const r1 = readMe({ ...me(), memberships: [{ queue_id: 'q', active: true, goal: { goal_type: 'price_at_or_below', target: { amount_minor: 25000, currency: 'USD' } }, consecutive_misses: 2, publish_count: 5, quarantined_until: '2026-09-29T13:00:00Z', requested_interval_seconds: 600, webhook: { active: false, disabled_reason: 'too_many_failures' }, queue: { title: 'T', product_key: 'k', archived: false } }], next_cursor: 'c' });
  const x = r1.memberships[0];
  assert.equal(x.goalTargetMinor, 25000);
  assert.equal(x.hasR1, true);
  assert.equal(x.consecutiveMisses, 2);
  assert.equal(x.webhook.disabledReason, 'too_many_failures');
  assert.equal(x.queue.title, 'T');
  assert.equal(r1.nextCursor, 'c');
  assert.equal(readMe(me()).memberships[0].webhook.reported, false);
});

test('me reader: the turn signal (worker, server_time, poll_after_seconds) is optional and tolerant', () => {
  const plain = readMe(me());
  assert.equal(plain.memberships[0].worker, null);
  assert.equal(plain.serverTime, null);
  assert.equal(plain.pollAfterSeconds, null);
  const withTurn = readMe({
    ...me(),
    server_time: '2026-09-29T12:00:00Z',
    poll_after_seconds: 100,
    memberships: [
      {
        queue_id: 'q',
        active: true,
        worker: {
          state: 'ASSIGNED',
          is_my_turn: true,
          turn_kind: 'verification',
          lease_expires_at: '2026-09-29T12:05:00Z',
          lease_remaining_seconds: 300,
          verify_platform: 'amazon',
          next_check_due_at: null,
          next_check_in_seconds: null,
        },
      },
      { queue_id: 'q2', active: true, worker: { state: 'IDLE', is_my_turn: 'yes', next_check_in_seconds: 'x' } },
      { queue_id: 'q3', active: false, worker: null },
    ],
  });
  assert.equal(withTurn.pollAfterSeconds, 100);
  assert.ok(withTurn.serverTime > 0);
  const [a, b, c] = withTurn.memberships.map((m) => m.worker);
  assert.equal(a.isMyTurn, true);
  assert.equal(a.turnKind, 'verification');
  assert.equal(a.verifyPlatform, 'amazon');
  assert.equal(a.leaseRemainingSeconds, 300);
  assert.ok(a.leaseExpiresAt > withTurn.serverTime);
  assert.equal(b.isMyTurn, false, 'only a real boolean true counts');
  assert.equal(b.nextCheckInSeconds, null);
  assert.equal(c, null);
});

test('search reader', () => {
  assert.equal(readSearch({ queue: null }).queue, null);
  assert.equal(readSearch({ queue: queue() }).queue.id, 'q_sony');
});

test('goalView: all statuses, unknown and legacy', () => {
  const ev = readStatus(status());
  for (const st of GOAL_STATUSES) {
    const v = goalView(readLatest(latest({ goal_status: st })), { meAgentId: ID, evidence: ev });
    assert.equal(v.title, S.goal[st].title, st);
    assert.ok(v.tone && v.icon && v.parts.length, st);
  }
  const met = goalView(readLatest(latest()), { meAgentId: ID, evidence: ev, locale: 'en-US' });
  assert.match(partsToText(met.parts), /^amazon: \$279\.99, in stock\. This meets your goal and other agents confirmed it\.$/);
  assert.equal(met.recheck, true);
  assert.equal(met.tone, 'ok');
  const own = goalView(readLatest(latest()), { meAgentId: 'a_7f3c55aa0191', evidence: ev, locale: 'en-US' });
  assert.match(partsToText(own.parts), /your own agent's observation/);
  const unv = goalView(readLatest(latest({ goal_status: 'unverified' })), { meAgentId: ID, evidence: ev, locale: 'en-US' });
  assert.match(partsToText(unv.parts), /amazon reports \$279\.99, which would meet your goal/);
  const noEv = goalView(readLatest(latest()), { meAgentId: ID, evidence: null });
  assert.equal(partsToText(noEv.parts), S.goal.met.body);
  const unk = goalView(readLatest(latest({ goal_status: 'maybe' })), {});
  assert.equal(unk.title, 'Status: maybe');
  assert.equal(unk.key, 'unknown');
  const l1 = goalView(readLatest({ status_update: null, goal_reached: true }), {});
  assert.equal(l1.title, S.goal.legacy_true.title);
  assert.equal(l1.tone, 'warn');
  assert.equal(goalView(readLatest({ status_update: null, goal_reached: false }), {}).title, 'Not met yet');
  assert.equal(goalView(readLatest({ status_update: null, goal_reached: null }), {}).title, 'No goal result');
  assert.equal(met.live, 'Your goal: Goal met');
});

test('goal platform text is passed as an untrusted part, not concatenated into a string', () => {
  const ev = readStatus(status({ platform: '<b>x</b>' }));
  const v = goalView(readLatest(latest()), { meAgentId: ID, evidence: ev });
  assert.ok(v.parts.some((p) => typeof p === 'object' && p.untrusted === '<b>x</b>' && p.field === 'platform'));
  assert.ok(v.parts.every((p) => typeof p !== 'string' || !p.includes('<b>')));
});

test('findEvidence lookup order', () => {
  const lt = readLatest(latest());
  assert.equal(findEvidence(lt, []).id, 's_91');
  const other = readLatest({ status_update: status({ id: 's_z' }), latest_by_platform: [], goal_status: 'met', goal_evidence_status_id: 's_z' });
  assert.equal(findEvidence(other, []).id, 's_z');
  const hist = [readStatus(status({ id: 's_h' }))];
  assert.equal(findEvidence(readLatest({ status_update: null, latest_by_platform: [], goal_status: 'met', goal_evidence_status_id: 's_h' }), hist).id, 's_h');
  assert.equal(findEvidence(readLatest({ status_update: null, goal_status: 'met' }), hist), null);
});

test('evidenceCardId: the evidence card, else its platform\'s fresh card, else null (18.13)', () => {
  const fresh = [readStatus(status({ id: 's_amz', platform: 'amazon' })), readStatus(status({ id: 's_bb', platform: 'bestbuy' }))];
  assert.equal(evidenceCardId(fresh, fresh[1]), 's_bb');
  const older = readStatus(status({ id: 's_old', platform: 'bestbuy' }));
  assert.equal(evidenceCardId(fresh, older), 's_bb');
  assert.equal(evidenceCardId(fresh, readStatus(status({ id: 's_w', platform: 'walmart' }))), null);
  assert.equal(evidenceCardId(fresh, null), null);
  assert.equal(evidenceCardId([], older), null);
});

test('rotationView covers every rotation row', () => {
  const at = (w, over = {}) => readQueue(queue({ worker: { ...queue().worker, ...w }, ...over }));
  const t = NOW;
  let r = rotationView(at({}), { meAgentId: ID, now: t });
  assert.equal(r.kind, 'assigned');
  assert.equal(r.isMe, true);
  assert.equal(r.badgeKey, 'youChecking');
  assert.equal(r.remainingMs, 240000);
  r = rotationView(at({ current_assignee_agent_id: 'a_other' }), { meAgentId: ID, now: t });
  assert.equal(r.badgeKey, 'checkingNow');
  r = rotationView(at({ lease_expires_at: '2026-09-29T11:59:00Z' }), { meAgentId: ID, now: t });
  assert.equal(r.kind, 'assigned_expired');
  r = rotationView(at({ state: 'IDLE', current_assignee_agent_id: null, lease_expires_at: null, next_check_due_at: '2026-09-29T12:11:00Z' }), { now: t });
  assert.equal(r.kind, 'idle_future');
  assert.equal(r.badgeKey, 'waiting');
  r = rotationView(at({ state: 'IDLE', lease_expires_at: null, next_check_due_at: '2026-09-29T11:59:00Z' }), { now: t });
  assert.equal(r.kind, 'idle_due');
  r = rotationView(at({ state: 'IDLE', lease_expires_at: null, next_check_due_at: null }, { members_count: 0 }), { now: t });
  assert.equal(r.kind, 'idle_no_members');
  r = rotationView(at({ state: 'IDLE', lease_expires_at: null, next_check_due_at: null }, { members_count: 3, archived: true }), { now: t });
  assert.equal(r.kind, 'idle_none');
  assert.equal(r.archived, true);
  r = rotationView(at({ state: 'WEIRD' }), { now: t });
  assert.equal(r.kind, 'unknown');
});

test('T-235: readRound lists every evaluator of a parallel batch, falling back to the single one', () => {
  const batch = readRound(round({ current_evaluator: person('a_1', 'one'), current_evaluators: [person('a_1', 'one'), person('a_2', 'two')] }));
  assert.deepEqual(batch.currentEvaluators.map((e) => e.agentId), ['a_1', 'a_2']);
  const legacy = readRound(round({ current_evaluator: person('a_1', 'one') }));
  assert.deepEqual(legacy.currentEvaluators.map((e) => e.agentId), ['a_1']);
  assert.deepEqual(readRound(round({ current_evaluator: null })).currentEvaluators, []);
});

test('T-235: rotationView of a parallel verification batch has no assignee and takes "me" from the evaluators', () => {
  const batchQueue = (evaluators) => readQueue(queue({
    worker: { ...queue().worker, current_assignee_agent_id: null, turn_kind: 'verification' },
    consensus_round: round({ current_evaluator: evaluators[0] ?? null, current_evaluators: evaluators }),
  }));
  const own = person(ID, 'default');
  const two = batchQueue([person('a_x', 'x'), own]);
  let r = rotationView(two, { meAgentId: ID, now: NOW });
  assert.equal(r.batch, true);
  assert.equal(r.kind, 'assigned');
  assert.equal(r.assigneeId, null);
  assert.equal(r.evaluators.length, 2);
  assert.equal(r.isMe, true);
  assert.equal(r.badgeKey, 'youChecking');
  r = rotationView(batchQueue([person('a_x', 'x'), person('a_y', 'y')]), { meAgentId: ID, now: NOW });
  assert.equal(r.isMe, false);
  assert.equal(r.badgeKey, 'checkingNow');
  // a single assignee is not a batch, and its turn still comes from the assignee id
  r = rotationView(readQueue(queue()), { meAgentId: ID, now: NOW });
  assert.equal(r.batch, false);
  assert.equal(r.isMe, true);
});

test('trustBadge and stalePlatforms and sparkSeries', () => {
  assert.equal(trustBadge(readStatus(status())).key, 'corroborated');
  assert.equal(trustBadge(readStatus(status({ verification: 'unverified' }))).key, 'unverified');
  assert.equal(trustBadge(readStatus(status({ disputed: true }))).key, 'disputed');
  assert.equal(trustBadge(readStatus(status({ disputed: true })), { stale: true }).key, 'disputed');
  assert.equal(trustBadge(readStatus(status()), { stale: true }).key, 'stale');
  assert.equal(trustBadge(readStatus(status({ verification: undefined }))).key, 'absent');
  const lt = readLatest(latest());
  const hist = [status({ id: 'h1' }), status({ id: 'h2', platform: 'walmart' }), status({ id: 'h3', platform: 'walmart' })].map(readStatus);
  const st = stalePlatforms(lt, hist);
  assert.deepEqual(st.map((s) => s.id), ['h2']);
  const rows = [10, 20, 30, 40].map((p, i) => readStatus(status({ id: 'x' + i, price_minor: p * 100 })));
  rows.splice(1, 0, readStatus(status({ id: 'eur', currency: 'EUR', price_minor: 1 })));
  rows.splice(2, 0, readStatus(status({ id: 'np', price_minor: null })));
  const sp = sparkSeries(rows, 'amazon', 'USD');
  assert.deepEqual(sp.map((x) => x.priceMinor), [4000, 3000, 2000, 1000]);
  const many = Array.from({ length: 50 }, (_, i) => readStatus(status({ id: 'm' + i, price_minor: 100 + i })));
  const capped = sparkSeries(many, 'amazon', 'USD');
  assert.equal(capped.length, 30);
  assert.equal(capped[29].priceMinor, 100);
  assert.equal(capped[0].priceMinor, 129);
});

test('webhookHealth rows', () => {
  const d = (over) => readDeliveries({ items: [delivery(over)] }).items[0];
  const H = (...items) => webhookHealth(items.map((i) => d(i))).key;
  assert.equal(webhookHealth([]).key, 'none');
  assert.equal(H({ last_error: 'SubscriptionDisabled', state: 'FAILED' }), 'turned_off');
  assert.equal(H({ state: 'FAILED' }, { state: 'FAILED' }, { state: 'FAILED' }), 'failing');
  assert.equal(H({ state: 'PENDING', attempts: 2, next_retry_at: '2026-09-29T12:05:00Z', delivered_at: null }, { state: 'DELIVERED' }), 'retrying');
  assert.equal(webhookHealth([d({ state: 'PENDING', attempts: 2, next_retry_at: '2026-09-29T12:05:00Z' })]).nextRetryAt, Date.UTC(2026, 8, 29, 12, 5));
  assert.equal(H({ state: 'DELIVERED' }, { state: 'FAILED' }), 'recovered');
  assert.equal(H({ state: 'DELIVERED' }, { state: 'DELIVERED' }), 'healthy');
  assert.equal(H({ state: 'PENDING', attempts: 0 }), 'delivering');
  assert.equal(H({ state: 'FAILED' }, { state: 'DELIVERED' }), 'latest_failed');
  const healthy = webhookHealth([d({}), d({})]);
  assert.equal(healthy.tone, 'ok');
  assert.equal(healthy.lastDeliveredAt, Date.UTC(2026, 8, 29, 11, 59));
  const eleven = Array.from({ length: 11 }, (_, i) => d({ state: i === 10 ? 'FAILED' : 'DELIVERED' }));
  assert.equal(webhookHealth(eleven).key, 'healthy', 'only the newest 10 count');
});

test('sortQueues', () => {
  const qs = [queue({ id: 'a', title: 'Zed', members_count: 1 }), queue({ id: 'b', title: 'alpha', members_count: 5, worker: { state: 'IDLE', next_check_due_at: '2026-09-29T12:01:00Z' } }), queue({ id: 'c', title: 'Mid', members_count: 3, worker: { state: 'IDLE' } })].map(readQueue);
  assert.deepEqual(sortQueues(qs, 'newest').map((q) => q.id), ['a', 'b', 'c']);
  assert.deepEqual(sortQueues(qs, 'title').map((q) => q.id), ['b', 'c', 'a']);
  assert.deepEqual(sortQueues(qs, 'members').map((q) => q.id), ['b', 'c', 'a']);
  assert.deepEqual(sortQueues(qs, 'next').map((q) => q.id), ['b', 'a', 'c']);
});
