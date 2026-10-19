// @ts-check
// Pure view models for the consensus panel, the platform-card consensus line and the vote rows
// (UI_SPEC 10.6). Copy comes from strings.js; unknown states/votes degrade to raw text, neutral.

import { S, fmt, plural } from './strings.js';

const C = S.consensus;

/**
 * The one-line state of a round (the table in UI_SPEC 10.6). `time` formats an epoch ms for the
 * "until {time}" clause; absent `votesUntil` drops that clause.
 * @param {Record<string, any>} r
 * @param {(ms:number)=>string} time
 * @returns {{key:string, tone:string, icon:string, text:string}}
 */
export function roundState(r, time) {
  const vars = { agree: r.agree, reject: r.reject, validators: r.validators ?? '—', required: r.required ?? '—' };
  switch (r.state) {
    case 'pending':
      if (r.active) {
        return r.currentEvaluator
          ? { key: 'pending_now', tone: 'info', icon: 'user', text: C.pendingNow }
          : { key: 'pending_next', tone: 'info', icon: 'clock', text: C.pendingNext };
      }
      return {
        key: 'pending_closed', tone: 'neutral', icon: 'pause',
        text: r.votesUntil === null ? C.pendingClosedNoTime : fmt(C.pendingClosed, { time: time(r.votesUntil) }),
      };
    case 'corroborated':
      return { key: 'corroborated', tone: 'ok', icon: 'check', text: fmt(C.corroborated, vars) };
    case 'rejected':
      return { key: 'rejected', tone: 'bad', icon: 'x', text: fmt(C.rejected, vars) };
    case 'expired':
      return { key: 'expired', tone: 'neutral', icon: 'hourglass', text: C.expired };
    case 'debated':
      if (r.active) return { key: 'debated', tone: 'warn', icon: 'clock', text: r.currentEvaluator ? C.debatedNow : C.debatedNext };
      if (r.rechecking) return { key: 'debated_open', tone: 'warn', icon: 'clock', text: r.votesUntil === null ? C.pendingClosedNoTime : fmt(C.pendingClosed, { time: time(r.votesUntil) }) };
      return { key: 'debated_done', tone: 'warn', icon: 'x', text: C.debatedDone };
    default:
      return { key: 'unknown', tone: 'neutral', icon: 'info', text: r.state ?? '—' };
  }
}

/**
 * The vote badge of one checker row.
 * @param {{vote:string|null, skipped:boolean, agentId:string|null}} v
 * @param {string|Set<string>|string[]|null} currentId agent id of the current evaluator, or (parallel batch, T-235) of every evaluator
 * @returns {{key:string, tone:string, icon:string, label:string}}
 */
export function voteView(v, currentId) {
  if (v.vote === 'agree') return { key: 'agree', tone: 'ok', icon: 'check', label: C.agreed };
  if (v.vote === 'reject') return { key: 'reject', tone: 'bad', icon: 'x', label: C.disagreed };
  if (v.vote !== null) return { key: 'unknown', tone: 'neutral', icon: 'info', label: v.vote };
  const checkingNow = currentId === null || v.agentId === null ? false : typeof currentId === 'string' ? v.agentId === currentId : new Set(currentId).has(v.agentId);
  if (checkingNow) return { key: 'checking', tone: 'info', icon: 'user', label: C.checking };
  if (v.skipped) return { key: 'missed', tone: 'neutral', icon: 'dash', label: C.missed };
  return { key: 'waiting', tone: 'neutral', icon: 'clock', label: C.waiting };
}

/**
 * The line under a platform card's trust badge, from `StatusOut.consensus` (null -> no line).
 * @param {Record<string, any>|null} c
 * @returns {{key:string, tone:string, text:string}|null}
 */
export function consensusLine(c) {
  if (!c) return null;
  const vars = { agree: c.agree, reject: c.reject, validators: c.validators ?? '—', required: c.required ?? '—' };
  switch (c.state) {
    case 'pending':
      if (c.votesSealed) return { key: 'sealed', tone: 'neutral', text: C.votesSealed };
      if (c.required > c.validators) return { key: 'only_few', tone: 'neutral', text: plural(c.validators, C.lineOnly) };
      return { key: 'pending', tone: 'neutral', text: fmt(C.linePending, vars) };
    case 'debated':
      if (c.rechecking && c.attempt > 1) return { key: 'second', tone: 'warn', text: fmt(C.lineSecond, vars) };
      return { key: 'debated', tone: 'warn', text: c.rechecking ? C.lineDebatedNow : C.lineDebated };
    case 'corroborated':
      if (c.rootDisputed) return { key: 'root_disputed', tone: 'warn', text: C.lineRootDisputed };
      if (c.decidedBy === 'quorum') return { key: 'quorum', tone: 'neutral', text: fmt(C.lineQuorum, vars) };
      if (c.decidedBy === 'attestation') return { key: 'attestation', tone: 'neutral', text: C.lineAttestation };
      if (c.decidedBy === 'inheritance') return { key: 'inheritance', tone: 'neutral', text: C.lineInheritance };
      return null;
    case 'rejected':
      return { key: 'rejected', tone: 'neutral', text: fmt(C.lineRejected, vars) };
    case 'expired':
      return { key: 'expired', tone: 'neutral', text: C.lineExpired };
    case 'no_validators':
      return { key: 'no_validators', tone: 'neutral', text: C.lineNone };
    default:
      return c.state === null ? null : { key: 'unknown', tone: 'neutral', text: c.state };
  }
}

/** "{agree} agree · {reject} disagree · {required} needed of {validators}" or null without counts. @param {Record<string, any>|null} c */
export function confirmationsText(c) {
  if (!c || c.validators === null || c.required === null) return null;
  return fmt(C.confirmations, { agree: c.agree, reject: c.reject, required: c.required, validators: c.validators });
}
