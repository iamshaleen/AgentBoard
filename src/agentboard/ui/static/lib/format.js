// @ts-check
// Time, duration and truncation helpers. Pure: locale and time zone are injectable.

export { truncateGraphemes } from './text.js';

const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$/;

/**
 * Strict ISO-8601 with an explicit zone -> epoch ms, else null.
 * @param {unknown} s
 * @returns {number|null}
 */
export function parseIso(s) {
  if (typeof s !== 'string' || !ISO.test(s)) return null;
  const y = Number(s.slice(0, 4));
  const mo = Number(s.slice(5, 7));
  const d = Number(s.slice(8, 10));
  const dim = [31, y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  if (mo < 1 || mo > 12 || d < 1 || d > dim[mo - 1]) return null;
  if (Number(s.slice(11, 13)) > 23 || Number(s.slice(14, 16)) > 59 || Number(s.slice(17, 19)) > 59) return null;
  const ms = Date.parse(s.replace(/(\.\d{3})\d+/, '$1'));
  return Number.isFinite(ms) ? ms : null;
}

/**
 * @param {number|null} ms
 * `dateOnly` gives just the day (for cells that stack the date above the time).
 * @param {{withDate?:boolean, dateOnly?:boolean, timeZone?:string, locale?:string}} [opts]
 */
export function formatLocal(ms, opts = {}) {
  if (ms === null || !Number.isFinite(ms)) return 'Unknown time';
  const { withDate = false, dateOnly = false, timeZone, locale } = opts;
  /** @type {Intl.DateTimeFormatOptions} */
  const o = dateOnly ? { dateStyle: 'medium' } : withDate ? { dateStyle: 'medium', timeStyle: 'short' } : { timeStyle: 'short' };
  if (timeZone) o.timeZone = timeZone;
  try {
    return new Intl.DateTimeFormat(locale, o).format(new Date(ms));
  } catch {
    return 'Unknown time';
  }
}

/** Time with seconds (freshness bar). @param {number} ms @param {{timeZone?:string, locale?:string}} [opts] */
export function formatLocalSeconds(ms, opts = {}) {
  if (!Number.isFinite(ms)) return 'Unknown time';
  /** @type {Intl.DateTimeFormatOptions} */
  const o = { hour: 'numeric', minute: '2-digit', second: '2-digit' };
  if (opts.timeZone) o.timeZone = opts.timeZone;
  try {
    return new Intl.DateTimeFormat(opts.locale, o).format(new Date(ms));
  } catch {
    return 'Unknown time';
  }
}

/** @param {number|null} ms `2026-09-29 12:30:00 UTC` */
export function formatUtc(ms) {
  if (ms === null || !Number.isFinite(ms)) return 'Unknown time';
  return new Date(ms).toISOString().slice(0, 19).replace('T', ' ') + ' UTC';
}

/**
 * Relative time. Negative delta = past.
 * @param {number} deltaMs
 */
export function formatRelative(deltaMs) {
  const abs = Math.abs(deltaMs);
  if (!Number.isFinite(abs)) return '—';
  if (abs < 5000) return 'just now';
  let x;
  if (abs < 45000) x = `${Math.round(abs / 1000)} s`;
  else if (abs < 90000) x = '1 min';
  else if (abs < 45 * 60000) x = `${Math.round(abs / 60000)} min`;
  else if (abs < 90 * 60000) x = '1 h';
  else if (abs < 22 * 3600000) x = `${Math.round(abs / 3600000)} h`;
  else if (abs < 36 * 3600000) x = '1 day';
  else x = `${Math.round(abs / 86400000)} days`;
  return deltaMs < 0 ? `${x} ago` : `in ${x}`;
}

/** Age without direction words ("5 min"). @param {number} ms */
export function formatAge(ms) {
  return formatRelative(-Math.abs(ms)).replace(/ ago$/, '');
}

/** @param {number} ms */
export function formatCountdown(ms) {
  if (!Number.isFinite(ms) || ms <= 0) return '0:00';
  const total = Math.ceil(ms / 1000);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const ss = String(s).padStart(2, '0');
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
}

/** @param {unknown} seconds */
export function formatDuration(seconds) {
  if (typeof seconds !== 'number' || !Number.isInteger(seconds) || seconds < 0) return '—';
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) {
    const m = Math.floor(seconds / 60);
    const s = seconds % 60;
    return s === 0 ? `${m} min` : `${m} min ${s} s`;
  }
  if (seconds < 86400) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    return m === 0 ? `${h} h` : `${h} h ${m} min`;
  }
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const base = `${d} ${d === 1 ? 'day' : 'days'}`;
  return h === 0 ? base : `${base} ${h} h`;
}

/**
 * Middle truncation by code points.
 * @param {string} s @param {number} head @param {number} tail
 * @returns {{text:string, truncated:boolean}}
 */
export function truncateMiddle(s, head, tail) {
  const cps = Array.from(String(s));
  if (cps.length <= head + tail + 1) return { text: cps.join(''), truncated: false };
  return { text: cps.slice(0, head).join('') + '…' + cps.slice(cps.length - tail).join(''), truncated: true };
}
