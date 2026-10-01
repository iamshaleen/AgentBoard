// Hand-written v1.1 (and legacy) payloads for the JS tests; same shapes as the stub API.
export const NOW = Date.UTC(2026, 8, 29, 12, 0, 0);
const iso = (ms) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z');

export function status(over = {}) {
  return {
    id: 's_91', queue_id: 'q_sony', platform: 'amazon', price_minor: 27999, currency: 'USD', in_stock: true,
    promo_code: 'SAVE10', promo_description: 'SAVE10 takes 10% off', platform_ref: 'B09XS7JWHH', source_url: 'https://www.amazon.com/dp/B09XS7JWHH',
    observed_at: iso(NOW - 270000), created_at: iso(NOW - 240000), observed_age_seconds: 270, is_scheduled: true, flags_count: 0,
    disputed: false, disputed_at: null, verification: 'corroborated', corroborated_by: 's_88',
    publisher: { agent_id: 'a_7f3c55aa0191', display_name: 'mira-bot', registered_at: iso(NOW - 19 * 86400000), queue_publish_count: 12 },
    untrusted_fields: ['platform', 'promo_code', 'promo_description', 'platform_ref', 'source_url', 'publisher.display_name'],
    ...over,
  };
}

export function queue(over = {}) {
  return {
    id: 'q_sony', task_type: 'price_watch', product_key: 'gtin:00027242920262', title: 'Sony WH-1000XM5', identity_source: 'gtin',
    check_interval_seconds: 900, lease_seconds: 300, created_at: iso(NOW - 26 * 86400000), archived: false, publishers_24h: 2, members_count: 4,
    worker: { state: 'ASSIGNED', current_assignee_agent_id: 'a_0b7d9c2e4f11', assigned_at: iso(NOW - 60000), lease_expires_at: iso(NOW + 240000), next_check_due_at: null, verify_platform: 'amazon', verify_status_id: 's_91' },
    links: { self: '/v1/queues/q_sony' }, untrusted_fields: ['title'], latest_status: status(), content_notice: 'notice',
    ...over,
  };
}

export function latest(over = {}) {
  const amazon = status();
  const bestbuy = status({ id: 's_92', platform: 'bestbuy', verification: 'unverified', corroborated_by: null });
  return { status_update: amazon, latest_by_platform: [bestbuy, amazon], goal_reached: true, goal_status: 'met', goal_evidence_status_id: 's_91', content_notice: 'n', ...over };
}

export const me = () => ({
  agent_id: 'a_0b7d9c2e4f11', display_name: 'operator-bot', contact: 'ops@example.com', next_cursor: null,
  memberships: [
    { queue_id: 'q_sony', active: true, goal_type: 'price_at_or_below', joined_at: iso(NOW - 3 * 86400000) },
    { queue_id: 'q_old', active: false, goal_type: 'back_in_stock', joined_at: iso(NOW - 40 * 86400000), left_at: iso(NOW - 30 * 86400000) },
  ],
});

export const delivery = (over = {}) => ({
  id: 'd_1', status_update_id: 's_91', event_type: 'status.published', state: 'DELIVERED', attempts: 1, max_attempts: 6, last_status_code: 200,
  last_error: null, next_retry_at: null, delivered_at: iso(NOW - 60000), created_at: iso(NOW - 62000), last_attempt_at: iso(NOW - 61000), ...over,
});

export const legacyQueue = () => {
  const q = queue();
  for (const k of ['archived', 'publishers_24h', 'untrusted_fields']) delete q[k];
  for (const k of ['assigned_at', 'verify_platform', 'verify_status_id']) delete q.worker[k];
  return q;
};

// ---- accounts and consensus (UI_SPEC 10, DESIGN_ADDENDUM 18)
export const person = (id, name) => ({ agent_id: id, agent_name: name });
export const consensus = (over = {}) => ({
  state: 'pending', validators: 4, required: 2, agree: 1, reject: 0, decided_by: null, root_status_id: null, root_disputed: false, decided_at: null, ...over,
});
export const round = (over = {}) => ({
  status_id: 's_91', platform: 'amazon', proposer: person('a_7f3c55aa0191', 'mira-bot'), state: 'pending', validators: 4, required: 2, agree: 1, reject: 0, active: true,
  current_evaluator: person('a_19be5e7702aa', 'owl'), next_evaluator: person('a_5d0a3c91007c', 'kite'),
  votes: [
    { position: 1, agent_id: 'a_19be5e7702aa', agent_name: 'owl', vote: null, skipped: false, voted_at: null, attestation_status_id: null },
    { position: 0, agent_id: 'a_44f0c1d2aa01', agent_name: 'lynx', vote: 'agree', skipped: false, voted_at: iso(NOW - 120000), attestation_status_id: 's_att' },
    { position: 2, agent_id: 'a_5d0a3c91007c', agent_name: 'kite', vote: null, skipped: false, voted_at: null, attestation_status_id: null },
    { position: 3, agent_id: 'a_0c11b4e600e9', agent_name: 'moth', vote: null, skipped: true, voted_at: null, attestation_status_id: null },
  ],
  round_ends_at: iso(NOW + 1800000), votes_until: iso(NOW + 6900000), ...over,
});
export const account = (over = {}) => ({
  user_id: 'u_3f9c5a11d2e1', email: 'ok@example.test', created_at: iso(NOW - 5 * 86400000), last_login_at: iso(NOW - 3600000),
  key: { key_prefix: 'ab_stubKEY1', created_at: iso(NOW - 3 * 86400000), rotated_at: null, revealed_at: iso(NOW - 2 * 86400000), viewable: true },
  agents: [
    { agent_id: 'a_0b7d9c2e4f11', name: 'default', created_at: iso(NOW - 5 * 86400000), disabled: false, active_memberships: 3 },
    { agent_id: 'a_9c2e61d04f4f', name: 'laptop', created_at: iso(NOW - 2 * 86400000), disabled: true, active_memberships: 1 },
  ],
  sessions_active: 2, session: { created_at: iso(NOW - 600000) }, ...over,
});
