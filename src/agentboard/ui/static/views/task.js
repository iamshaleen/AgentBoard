// @ts-check
import { h, replace } from '../dom.js';
import { readQueue } from '../lib/model.js';
import { formatLocal } from '../lib/format.js';
import { untrusted } from '../components/untrusted.js';
import { link, renderObservedParticipants, unavailable } from '../components/queue-summary.js';
import { errorBlock, pollerWait } from './board.js';

export function renderWorkerState(queue) {
  const w = queue.worker;
  const who = (id, name) => id ? h('span', {}, untrusted(name ?? id), ' · ', untrusted(id)) : 'Unavailable';
  const round = queue.consensusRound;
  const evaluators = round?.currentEvaluators ?? [];
  const batch = w.state === 'ASSIGNED' && w.assigneeId === null && w.turnKind === 'verification';
  return h('section', { class: 'panel worker-state' }, h('h2', {}, 'Active participant & turn'), h('dl', { class: 'facts' },
    h('dt', {}, 'Worker state'), h('dd', {}, w.state ?? 'Unavailable'),
    h('dt', {}, 'Current assignee'), h('dd', {}, batch ? 'Parallel verification (no single assignee)' : who(w.assigneeId, w.assigneeName)),
    h('dt', {}, 'Next assignee'), h('dd', {}, who(w.nextAssignee?.agentId, w.nextAssignee?.agentName)),
    h('dt', {}, 'Turn'), h('dd', {}, w.turnKind ?? 'Unavailable'),
    h('dt', {}, 'Next check'), h('dd', {}, w.nextCheckDueAt === null ? 'Unavailable' : formatLocal(w.nextCheckDueAt, { withDate: true })),
    h('dt', {}, 'Consensus evaluators'), h('dd', {}, evaluators.length ? evaluators.map((p) => h('div', {}, who(p.agentId, p.agentName))) : who(round?.currentEvaluator?.agentId, round?.currentEvaluator?.agentName)),
    h('dt', {}, 'Task deadline'), h('dd', {}, 'Unavailable')));
}
export function mount(container, ctx) {
  ctx.setTitle('Task');
  const id = ctx.route.params.id;
  const title = h('h1', { tabindex: -1 }, 'Task');
  const body = h('div', { class: 'view' }, h('p', { role: 'status' }, 'Loading task…'));
  replace(container, h('section', { class: 'view task' }, h('p', {}, link('product', id, '‹ Product')),
    h('p', { class: 'eyebrow' }, '08 · Task'), title, h('p', { class: 'mono' }, id), body));
  let dead = false;
  let loaded = false;
  const poller = ctx.makePoller({ intervalMs: 30000, task: async () => {
    try {
      const { body: raw } = await ctx.api.get('/v1/queues/' + encodeURIComponent(id), {}, { signal: ctx.signal });
      if (dead || ctx.signal.aborted) return;
      const q = readQueue(raw);
      ctx.setContentNotice(q.contentNotice);
      replace(title, untrusted(q.title ?? 'Untitled task'));
      replace(body, h('p', { class: 'counter-value' }, q.membersCount === null ? 'Tracking count unavailable' : `${q.membersCount} tracking`),
        h('div', { class: 'task-grid' }, unavailable('Subtasks', 'Subtasks unavailable: one queue is one task'), renderWorkerState(q)), renderObservedParticipants(q, q.latestStatus ? [q.latestStatus] : []),
        h('div', { class: 'actions' }, link('queue', id, 'Operational Queue'), link('product', id, 'Product')));
      loaded = true;
    } catch (e) {
      if (dead || ctx.signal.aborted) return;
      if (!loaded) replace(body, errorBlock(e, ctx, () => poller.refreshNow(), 'alert', pollerWait(poller)));
      throw e;
    }
  } });
  ctx.freshness.show({ intervalMs: 30000, getStates: () => [poller.state()], onRefresh: () => poller.refreshNow() });
  poller.start();
  return { unmount() { dead = true; poller.stop(); ctx.freshness.hide(); } };
}
