import test from 'node:test';
import assert from 'node:assert/strict';
import { installDomShim, allElements } from './dom-shim.mjs';
import { NOW, queue, status, delivery } from './fixtures.mjs';

installDomShim();
const { badge } = await import('../../src/agentboard/ui/static/components/badge.js');
const { table } = await import('../../src/agentboard/ui/static/components/table.js');
const { sparkline } = await import('../../src/agentboard/ui/static/components/sparkline.js');
const { renderQueueCard, nextText, rotationBadge } = await import('../../src/agentboard/ui/static/views/board.js');
const { trustNode, statusDetails, deliveryDetails } = await import('../../src/agentboard/ui/static/views/queue.js');
const { renderSignin } = await import('../../src/agentboard/ui/static/views/signin.js');
const { renderHelp } = await import('../../src/agentboard/ui/static/views/help.js');
const { readQueue, readStatus, readDeliveries, GOAL_STATUSES } = await import('../../src/agentboard/ui/static/lib/model.js');
const { S } = await import('../../src/agentboard/ui/static/lib/strings.js');
const { facts } = await import('../../src/agentboard/ui/static/components/facts.js');
const { untrusted } = await import('../../src/agentboard/ui/static/components/untrusted.js');
const { empty } = await import('../../src/agentboard/ui/static/components/empty.js');

const by = (root, sel) => root.querySelectorAll(sel);

test('badge always renders an icon and a visible label', () => {
  const b = badge({ tone: 'ok', icon: 'check', label: 'Corroborated', title: 'meaning' });
  assert.equal(b.getAttribute('class'), 'badge badge--ok');
  assert.equal(by(b, 'svg').length, 1);
  assert.equal(by(b, 'svg')[0].getAttribute('aria-hidden'), 'true');
  assert.equal(b.textContent, 'Corroborated');
  assert.equal(b.getAttribute('title'), 'meaning');
  assert.throws(() => badge({ tone: 'purple', icon: 'check', label: 'x' }));
});

test('table has caption, scoped headers, row headers and a scroll region', () => {
  const t = table({ caption: 'Cap', region: 'Region', rowHeader: 0, columns: [{ label: 'A' }, { label: 'B', numeric: true }] });
  t.addRows(Array.from({ length: 250 }, (_, i) => [`r${i}`, String(i)]));
  assert.equal(t.root.getAttribute('role'), 'region');
  assert.equal(t.root.getAttribute('aria-label'), 'Region');
  assert.equal(t.root.getAttribute('tabindex'), '0');
  assert.equal(by(t.root, 'caption')[0].textContent, 'Cap');
  assert.equal(by(t.root, 'th[scope=col]').length, 2);
  assert.equal(by(t.root, 'th[scope=row]').length, 250);
  assert.equal(by(t.root, 'td').length, 250);
});

test('table: a tableClass adds modifier classes to the region and the table', () => {
  const t = table({ caption: 'C', region: 'R', tableClass: 'hist', columns: [{ label: 'A', className: 'c-a' }] });
  assert.match(t.root.getAttribute('class'), /table-scroll--hist/);
  assert.match(by(t.root, 'table')[0].getAttribute('class'), /data--hist/);
  assert.equal(by(table({ caption: 'C', region: 'R', columns: [{ label: 'A' }] }).root, 'table')[0].getAttribute('class'), 'data');
});

test('untrusted: titled always carries the full text as a title (for CSS-ellipsized cells), as text only', () => {
  const plain = untrusted('SAVE10', { max: 24, mono: true });
  assert.ok(!plain.getAttribute('title'), 'no title unless truncated or titled');
  const node = untrusted('SAVE10<b>', { max: 24, mono: true, titled: true });
  const el = node.tagName === 'BDI' ? node : by(node, 'bdi')[0];
  assert.equal(el.getAttribute('title'), 'SAVE10<b>');
  assert.equal(by(node, 'b').length, 0);
});

test('status details repeat the values of columns that drop out on narrow tables', () => {
  const d = statusDetails(readStatus(status()));
  for (const label of [S.queue.colStock, S.queue.dtPublishedBy, S.queue.dtFlags]) assert.match(d.textContent, new RegExp(label));
});

test('delivery details repeat every column of the narrow deliveries table, error as text only', () => {
  const hostile = '<img src=x onerror=alert(1)> connect timeout';
  const [d] = readDeliveries({ items: [delivery({ state: 'FAILED', attempts: 6, last_status_code: 502, last_error: hostile, delivered_at: null, next_retry_at: null })] }).items;
  const node = deliveryDetails(d, NOW);
  for (const label of [S.queue.colEvent, S.queue.colCreated, S.queue.colAttempts, S.queue.colResponse, S.queue.colError, S.queue.colNext, S.queue.colLastAttempt]) {
    assert.match(node.textContent, new RegExp(label), label);
  }
  assert.match(node.textContent, /6 of 6/);
  assert.match(node.textContent, /502/);
  assert.ok(node.textContent.includes(hostile)); // shown literally
  assert.equal(by(node, 'img').length, 0); // and never parsed as markup
});

test('delivery details give a known error reason its plain-language label', () => {
  const [d] = readDeliveries({ items: [delivery({ state: 'FAILED', last_error: 'UnsafeWebhookUrl' })] }).items;
  assert.match(deliveryDetails(d, NOW).textContent, new RegExp(S.queue.errUnsafe));
});

test('deliveries table: the hooks table class puts the region in a named container', () => {
  const t = table({ caption: 'C', region: 'R', tableClass: 'hooks', columns: [{ label: 'A', className: 'c-created' }, { label: 'B', className: 'vh-col c-details' }] });
  assert.match(t.root.getAttribute('class'), /table-scroll--hooks/);
  assert.match(by(t.root, 'table')[0].getAttribute('class'), /data--hooks/);
});

test('sparkline: text fallback under two points, svg with label otherwise', () => {
  const few = sparkline({ points: [{ priceMinor: 100, verification: null, disputed: false }], currency: 'USD', locale: 'en-US' });
  assert.equal(few.textContent, S.queue.noTrend);
  const pts = [100, 200, 150].map((p) => ({ priceMinor: p * 100, verification: 'corroborated', disputed: false }));
  const s = sparkline({ points: pts, currency: 'USD', locale: 'en-US' });
  const svg = by(s, 'svg')[0];
  assert.equal(svg.getAttribute('role'), 'img');
  assert.match(svg.getAttribute('aria-label'), /low \$100\.00, high \$200\.00, latest \$150\.00/);
  assert.equal(by(s, 'polyline').length, 1);
  assert.equal(by(s, 'circle').length, 1);
  const disp = sparkline({ points: pts.map((p, i) => ({ ...p, disputed: i === 2 })), currency: 'USD' });
  assert.equal(by(disp, 'circle').length, 0);
  assert.equal(by(disp, 'path.spark-x').length, 1);
});

test('board card: link, markers, rotation badge, next text', () => {
  const row = readQueue(queue());
  const card = renderQueueCard(row, { meIds: new Set(['q_sony']), meAgentId: 'a_0b7d9c2e4f11', now: () => NOW, live: [] });
  assert.equal(by(card, 'a')[0].getAttribute('href'), '#/queue/q_sony');
  assert.match(card.textContent, /Sony WH-1000XM5/);
  assert.match(card.textContent, /Yours/);
  assert.match(card.textContent, /You're checking/);
  assert.match(card.textContent, /lease 4:00/);
  assert.match(card.textContent, /4 tracking · 2 publishers in 24 h/);
  const single = renderQueueCard(readQueue(queue({ members_count: 1, publishers_24h: 1 })), { meIds: new Set(), meAgentId: null, now: () => NOW, live: [] });
  assert.match(single.textContent, /1 tracking · 1 publisher in 24 h/);
  assert.doesNotMatch(single.textContent, /1 publishers/);
  const none = renderQueueCard(readQueue(queue({ members_count: 0, publishers_24h: 0 })), { meIds: new Set(), meAgentId: null, now: () => NOW, live: [] });
  assert.match(none.textContent, /0 tracking · 0 publishers in 24 h/);
  const other = rotationBadge(row, 'a_someone');
  assert.match(other.textContent, /Checking now/);
  const idle = readQueue(queue({ worker: { state: 'IDLE', next_check_due_at: '2026-09-29T12:11:00Z' } }));
  assert.equal(nextText(idle, NOW), 'in 11 min');
  assert.equal(nextText(idle, NOW + 20 * 60000), 'due now');
  assert.equal(nextText(readQueue(queue({ worker: { state: 'IDLE' } })), NOW), '—');
  assert.equal(nextText(row, NOW + 600000), 'lease ended');
  const untitled = renderQueueCard(readQueue(queue({ title: '   ' })), { meIds: new Set(), meAgentId: null, now: () => NOW, live: null });
  assert.match(untitled.textContent, /\(untitled\)/);
});

test('trust badges and details list', () => {
  assert.match(trustNode(readStatus(status())).textContent, /Corroborated/);
  assert.match(trustNode(readStatus(status({ verification: 'unverified' }))).textContent, /Unverified/);
  assert.match(trustNode(readStatus(status({ disputed: true }))).textContent, /Disputed/);
  assert.match(trustNode(readStatus(status()), { stale: true }).textContent, /Stale/);
  assert.equal(trustNode(readStatus(status({ verification: undefined }))), null);
  const d = statusDetails(readStatus(status()));
  assert.match(d.textContent, /Source address \(text only, not a link\)/);
  assert.equal(by(d, 'a').length, 0);
  assert.match(d.textContent, /2026-09-29 11:55:30 UTC/);
});

test('sign-in form: local key check and busy handling', async () => {
  let called = 0;
  const ui = renderSignin({ onSubmit: async () => { called += 1; return { ok: false, message: 'nope' }; }, message: '', messageRole: 'status' });
  assert.equal(ui.input.getAttribute('type'), 'password');
  ui.input.value = 'short';
  let prevented = 0;
  await ui.form.dispatchEvent({ type: 'submit', preventDefault() { prevented += 1; } });
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(prevented, 1);
  assert.equal(called, 0);
  assert.equal(ui.err.textContent, S.signin.badFormat);
  ui.input.value = ' ab_1234567890123456789012 ';
  await ui.form.dispatchEvent({ type: 'submit', preventDefault() {} });
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(called, 1);
  assert.equal(ui.err.textContent, 'nope');
  assert.equal(ui.submit.textContent, S.signin.submit);
});

test('help page shows every goal status and health state', () => {
  const help = renderHelp({ store: { get: () => ({ theme: 'system' }) }, setTheme() {} });
  const t = help.textContent;
  for (const k of GOAL_STATUSES) assert.ok(t.includes(S.goal[k].title), k);
  for (const k of ['none', 'turned_off', 'failing', 'retrying', 'recovered', 'healthy', 'delivering']) assert.ok(t.includes(S.health[k].title), k);
  for (const k of ['corroborated', 'unverified', 'disputed', 'stale']) assert.ok(t.includes(S.trust[k].label), k);
  assert.equal(by(help, 'h1').length, 1);
  assert.equal(by(help, 'a').every((a) => ['/llms.txt'].includes(a.getAttribute('href'))), true);
  assert.ok(allElements(help).length > 50);
});

test('empty state', () => {
  const e = empty({ title: 'No queues yet', body: 'Body' });
  assert.match(e.textContent, /No queues yet/);
});

test('facts list: a size-container host around dl.facts, one dt/dd pair per row, long values as plain text', () => {
  const uuid = '6ee5e387-7ddf-54ce-8653-ff64229fe917';
  const hostile = '<img src=x onerror=alert(1)>';
  const host = facts([['Result id', uuid], ['Source address (text only, not a link)', untrusted(hostile, { max: 2048, block: true }), { untrusted: true }]]);
  assert.equal(host.getAttribute('class'), 'facts-host');
  const dl = by(host, 'dl.facts');
  assert.equal(dl.length, 1);
  assert.equal(by(host, 'dt').length, 2);
  assert.equal(by(host, 'dd').length, 2);
  assert.equal(by(host, 'dd')[0].textContent, uuid);
  assert.ok(by(host, 'dt')[1].textContent.includes(S.app.writtenByAgent));
  assert.equal(by(host, 'img').length, 0);
});

test('status and delivery details are facts lists inside the host (layout lives in CSS, T-140)', () => {
  const s = statusDetails(readStatus(status()));
  assert.equal(s.getAttribute('class'), 'facts-host');
  assert.equal(by(s, 'dl.facts').length, 1);
  assert.equal(by(s, 'dt').length, by(s, 'dd').length);
  const [d] = readDeliveries({ items: [delivery({})] }).items;
  const dd = deliveryDetails(d, NOW);
  assert.equal(dd.getAttribute('class'), 'facts-host');
  assert.equal(by(dd, 'dt').length, by(dd, 'dd').length);
});
