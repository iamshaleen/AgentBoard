// @ts-check
// Server-clock offset estimator from `Date` response headers (median of the last 5 samples).

/** @param {number[]} xs */
function median(xs) {
  const a = [...xs].sort((x, y) => x - y);
  const m = a.length >> 1;
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
}

export function createClockSkew({ maxSamples = 5 } = {}) {
  /** @type {number[]} */
  let samples = [];
  return {
    /**
     * @param {{date:string|null|undefined, sentAt:number, receivedAt:number}} p
     * @returns {boolean} whether the sample was used
     */
    add({ date, sentAt, receivedAt }) {
      if (typeof date !== 'string') return false;
      const t = Date.parse(date);
      if (!Number.isFinite(t)) return false;
      // The Date header has 1 s resolution (truncated), so add half a second.
      const v = t + 500 - (sentAt + receivedAt) / 2;
      if (Math.abs(v) > 24 * 3600 * 1000) return false;
      samples.push(v);
      if (samples.length > maxSamples) samples = samples.slice(samples.length - maxSamples);
      return true;
    },
    offset() {
      return samples.length ? median(samples) : 0;
    },
    clear() {
      samples = [];
    },
  };
}
