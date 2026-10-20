// @ts-check
// Consensus panel (UI_SPEC 10.6): the round that is confirming (or just confirmed) a new result.
// Pure builder: `renderConsensus(round, opts)` returns a panel Node (or null when there is no round).
import { h } from '../dom.js';
import { S, fmt, plural } from '../lib/strings.js';
import { formatLocal, truncateMiddle } from '../lib/format.js';
import { statusPrice } from '../lib/money.js';
import { roundState, voteView } from '../lib/consensus.js';
import { badge } from '../components/badge.js';
import { panel } from '../components/panel.js';
import { disclosure } from '../components/disclosure.js';
import { idChip } from '../components/idchip.js';
import { untrusted } from '../components/untrusted.js';
import { icon } from '../components/icon.js';

const C = S.consensus;

/** Name (untrusted), id chip and the "(your agent)" marker for one person row. @param {{agentId:string|null, agentName:string|null}} p @param {(id:string|null)=>boolean} isMine @param {any} [copy] */
function personNodes(p, isMine, copy = null) {
  return [
    p.agentName !== null ? [untrusted(p.agentName, { max: 40 }), ' '] : null,
    idChip({ value: p.agentId, copy, head: 8, tail: 3, you: isMine(p.agentId), youLabel: C.yourAgent.replace(/^\(|\)$/g, '') }),
  ];
}

/** "{platform}: {price} · {stock}" from the claim's status, or "{platform}: result {id}". @param {any} round @param {any} claim */
function claimLine(round, claim) {
  if (!claim) {
    const id = round.statusId === null ? '—' : truncateMiddle(round.statusId, 6, 3).text;
    return h('p', { class: 'cons-claim' }, untrusted(round.platform, { max: 32 }), fmt(C.claimUnknown.replace('{platform}', ''), { id }));
  }
  const stock = claim.inStock === null ? null : claim.inStock ? C.inStock : C.outOfStock;
  return h('p', { class: 'cons-claim' }, untrusted(claim.platform, { max: 32 }), ': ', h('strong', {}, statusPrice(claim).text), stock ? ` · ${stock}` : null);
}

/**
 * @param {Record<string, any>|null} round
 * @param {{findStatus:(id:string)=>any, isMine:(id:string|null)=>boolean, isOpen?:(key:string)=>boolean,
 *          onToggle?:(key:string, open:boolean)=>void, copy?:any}} o
 * @returns {HTMLElement|null}
 */
export function renderConsensus(round, o) {
  if (!round) return null;
  const st = roundState(round, (ms) => formatLocal(ms));
  const claim = round.statusId !== null ? o.findStatus(round.statusId) : null;
  const toggle = (/** @type {string} */ key) => (/** @type {boolean} */ open) => {
    if (o.onToggle) o.onToggle(key, open);
  };
  const open = (/** @type {string} */ key) => (o.isOpen ? o.isOpen(key) : false);

  const required = round.required;
  const progress = round.votesSealed ? C.votesSealed : fmt(round.attempt > 1 ? C.progressSecond : C.progress, { agree: round.agree, required: required ?? '—', reject: round.reject });
  const meterId = `cons-meter-${round.statusId ?? 'x'}`.replace(/[^A-Za-z0-9_-]/g, '');
  const meter = required !== null && required > 0
    ? h('meter', { id: meterId, min: 0, max: required, value: Math.min(round.agree, required), 'aria-label': C.meter })
    : null;

  const current = round.currentEvaluator;
  // T-235: every validator of an open parallel batch is "checking now"; a serial turn has the one
  const evaluators = round.currentEvaluators.length ? round.currentEvaluators : current ? [current] : [];
  const next = round.active ? round.nextEvaluator : null;
  const evaluatorIds = new Set(evaluators.map((e) => e.agentId).filter((id) => id !== null));
  const rows = round.votes.map((v) => {
    const b = voteView(v, evaluatorIds);
    return h('li', { class: 'cons-vote' },
      personNodes({ agentId: v.agentId, agentName: v.agentName }, o.isMine),
      ' ', badge({ tone: b.tone, icon: b.icon, label: b.label }),
      v.votedAt !== null ? h('span', { class: 'muted' }, ' · ', h('time', { datetime: new Date(v.votedAt).toISOString() }, formatLocal(v.votedAt))) : null);
  });

  const children = [
    claimLine(round, claim),
    round.proposer ? h('p', { class: 'muted' }, C.reportedBy, ' ', personNodes(round.proposer, o.isMine), claim && claim.observedAt !== null ? ` · ${formatLocal(claim.observedAt)}` : null) : null,
    h('p', {}, progress),
    round.attempt > 1 ? round.earlierAttempts.map((a) => h('p', { class: 'muted' }, fmt(C.earlier, { agree: a.agree, reject: a.reject, validators: a.validators ?? '—' }))) : null,
    meter,
    round.validators !== null ? h('p', { class: 'muted' }, plural(round.validators, C.chosen)) : null,
    h('p', { class: `cons-state cons-state--${st.tone}` }, icon(st.icon), h('span', {}, st.text)),
    round.active && round.roundEndsAt !== null ? h('p', { class: 'muted small' }, fmt(C.stops, { time: formatLocal(round.roundEndsAt) })) : null,
    evaluators.length ? h('p', {}, h('span', { class: 'strong' }, C.checkingNow), ' ', evaluators.map((e, i) => [i ? ', ' : null, personNodes(e, o.isMine)])) : null,
    next ? h('p', {}, h('span', { class: 'strong' }, C.nextExpected), ' ', personNodes(next, o.isMine)) : null,
    round.votes.length
      ? disclosure({ label: fmt(C.checkers, { n: round.votes.length }), content: h('ol', { class: 'cons-votes' }, rows), open: open('checkers'), onToggle: toggle('checkers') }).root
      : null,
    disclosure({ label: C.how, content: h('p', {}, C.howBody), open: open('how'), onToggle: toggle('how') }).root,
  ];
  return panel({ title: (round.active ? C.headingActive : C.headingLast) + (round.state === 'debated' ? C.debatedSuffix : ''), className: ['ok', 'bad', 'info'].includes(st.tone) ? `cons tone-${st.tone}` : 'cons', children });
}
