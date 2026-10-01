// @ts-check
// Freshness bar: one line of status, [Refresh now], [Pause updates] (WCAG 2.2.2).
import { h, replace, uid } from '../dom.js';
import { S, fmt } from '../lib/strings.js';
import { formatAge, formatCountdown, formatDuration, formatLocalSeconds } from '../lib/format.js';
import { aggregateFreshness } from '../lib/scheduler.js';
import { icon } from './icon.js';

/**
 * @param {{slot:HTMLElement, now:()=>number, ticker:{register:Function}, announce:(t:string)=>void,
 *          store:{get:()=>any, set:(p:any)=>void}}} o
 */
export function createFreshness({ slot, now, ticker, announce, store }) {
  /** @type {null|{intervalMs:number, getStates:()=>any[], onRefresh:()=>void, pagedPaused?:()=>boolean}} */
  let cfg = null;
  let lastKind = '';
  const textEl = h('span', { class: 'fresh-text' });
  const iconWrap = h('span', { class: 'fresh-icon' });
  const reasonId = uid('fr');
  const reason = h('span', { id: reasonId, class: 'visually-hidden' });
  const refreshBtn = h('button', { type: 'button', class: 'btn', 'aria-describedby': reasonId }, S.fresh.refreshNow);
  const pauseBtn = h('button', { type: 'button', class: 'btn', 'aria-pressed': 'false' }, S.fresh.pause);
  const bar = h('div', { class: 'freshness', hidden: true }, iconWrap, textEl, reason, refreshBtn, pauseBtn);
  replace(slot, bar);

  refreshBtn.addEventListener('click', () => {
    if (cfg) cfg.onRefresh();
  });
  pauseBtn.addEventListener('click', () => {
    const p = !store.get().updatesPaused;
    store.set({ updatesPaused: p });
    announce(p ? S.live.paused : S.live.resumed);
  });

  function copyFor(/** @type {ReturnType<typeof aggregateFreshness>} */ a, /** @type {number} */ t) {
    const time = a.lastSuccessAt === null ? S.app.unknownTime : formatLocalSeconds(a.lastSuccessAt);
    const cd = a.nextAt === null ? '…' : formatCountdown(a.nextAt - t);
    switch (a.kind) {
      case 'refreshing': return S.fresh.refreshing;
      case 'stale': return fmt(S.fresh.stale, { time, age: a.lastSuccessAt === null ? '' : formatAge(t - a.lastSuccessAt) });
      case 'backoff': return fmt(S.fresh.backoff, { countdown: cd });
      case 'rate_limited': return fmt(S.fresh.rateLimited, { countdown: cd });
      case 'offline': return S.fresh.offline;
      case 'paged_paused': return S.fresh.pagedPaused;
      case 'user_paused': return fmt(S.fresh.userPaused, { time });
      default: return fmt(S.fresh.ok, { time, interval: formatDuration(Math.round((cfg ? cfg.intervalMs : 0) / 1000)) });
    }
  }

  function update() {
    if (!cfg) return;
    const t = now();
    const st = store.get();
    const a = aggregateFreshness(cfg.getStates(), {
      now: t, online: st.net.online, userPaused: st.updatesPaused,
      pagedPaused: cfg.pagedPaused ? cfg.pagedPaused() : false, intervalMs: cfg.intervalMs,
    });
    const msg = copyFor(a, t);
    if (textEl.textContent !== msg) textEl.textContent = msg;
    const warn = ['stale', 'backoff', 'rate_limited', 'offline'].includes(a.kind);
    bar.className = 'freshness' + (warn ? ' freshness--warn' : '');
    const want = a.kind === 'refreshing' ? 'refresh' : warn ? 'alert' : 'refresh';
    if (iconWrap.getAttribute('data-icon') !== want + (a.kind === 'refreshing' ? '!' : '')) {
      iconWrap.setAttribute('data-icon', want + (a.kind === 'refreshing' ? '!' : ''));
      iconWrap.className = 'fresh-icon' + (a.kind === 'refreshing' ? ' spin' : '');
      replace(iconWrap, icon(want, { size: 16 }));
    }
    const blocked = a.kind === 'rate_limited' || a.kind === 'offline';
    if (blocked) refreshBtn.setAttribute('disabled', '');
    else refreshBtn.removeAttribute('disabled');
    reason.textContent = a.kind === 'rate_limited' ? S.fresh.disabledRate : a.kind === 'offline' ? S.fresh.disabledOffline : '';
    pauseBtn.textContent = st.updatesPaused ? S.fresh.resume : S.fresh.pause;
    pauseBtn.setAttribute('aria-pressed', String(st.updatesPaused));
    if (a.kind !== lastKind) {
      if (a.kind === 'rate_limited') announce(S.live.rateLimited);
      else if (a.kind === 'offline') announce(S.live.offline);
      else if (a.kind === 'stale' || (a.kind === 'backoff' && lastKind !== 'stale')) announce(S.live.refreshFailed);
      else if (lastKind === 'offline') announce(S.live.online);
      lastKind = a.kind;
    }
  }

  /** @type {null|(()=>void)} */
  let off = null;
  return {
    /** @param {{intervalMs:number, getStates:()=>any[], onRefresh:()=>void, pagedPaused?:()=>boolean}} c */
    show(c) {
      cfg = c;
      lastKind = '';
      if (off) off();
      off = ticker.register(update);
      bar.removeAttribute('hidden');
      update();
    },
    update,
    hide() {
      cfg = null;
      if (off) off();
      off = null;
      bar.setAttribute('hidden', '');
    },
  };
}
