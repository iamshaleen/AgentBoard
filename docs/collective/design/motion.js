'use strict';
/* Agents Collective console: optional gesture layer for the confirmation sheet.

   Design proposal, not product code. Nothing depends on it: the sheet is a native
   popover that opens, closes and animates with CSS alone. This file only adds the
   physical part on touch-sized layouts:

   - 1:1 tracking from the point where the grabber was caught (pointer capture)
   - rubber-banding when pulled above its resting position
   - release velocity projected forward to decide "dismiss" or "stay"
   - a spring that starts from the on-screen position and the finger's velocity,
     and can be grabbed again at any frame (no locked-out transition)

   It changes no form, field or request. Served from the same origin, it fits the
   `script-src 'self'` policy the join, invitation and member pages already use. */
(() => {
  const narrow = window.matchMedia('(max-width: 47.99rem)');
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)');

  // Apple's projection: where would this velocity come to rest under scroll-like decay?
  const project = (v, rate = 0.998) => (v / 1000) * rate / (1 - rate);
  // Progressive resistance past a boundary.
  const rubber = (over, dim, c = 0.55) => (over * dim * c) / (dim + c * Math.abs(over));

  function attach(sheet) {
    const grab = sheet.querySelector('.grab');
    if (!grab) return;
    let y = 0;          // current offset in px: the presentation value, owned here
    let v = 0;          // px per second
    let frame = 0;
    let drag = null;    // { id, downY, startY, samples[] }

    const paint = () => {
      const h = sheet.offsetHeight || 1;
      sheet.style.translate = `0 ${y}px`;
      sheet.style.setProperty('--sheet-drag', String(Math.min(1, Math.max(0, y / h))));
    };
    const clear = () => {
      cancelAnimationFrame(frame);
      frame = 0; y = 0; v = 0;
      sheet.style.transition = '';
      sheet.style.translate = '';
      sheet.style.removeProperty('--sheet-drag');
    };

    // damping 1.0 = no overshoot (default); 0.8 only when a flick carried momentum.
    function spring(target, damping, response, done) {
      cancelAnimationFrame(frame);
      const omega = (2 * Math.PI) / response;
      let last = performance.now();
      const step = (now) => {
        const dt = Math.min(0.032, (now - last) / 1000);
        last = now;
        const a = -omega * omega * (y - target) - 2 * damping * omega * v;
        v += a * dt;
        y += v * dt;
        if (Math.abs(y - target) < 0.5 && Math.abs(v) < 20) {
          y = target; v = 0; paint(); frame = 0;
          if (done) done();
          return;
        }
        paint();
        frame = requestAnimationFrame(step);
      };
      frame = requestAnimationFrame(step);
    }

    grab.addEventListener('pointerdown', (e) => {
      if (!narrow.matches || calm.matches) return;
      grab.setPointerCapture(e.pointerId);
      cancelAnimationFrame(frame);       // interrupt: keep y exactly where it is on screen
      frame = 0;
      sheet.style.transition = 'none';
      drag = { id: e.pointerId, downY: e.clientY, startY: y, samples: [[e.timeStamp, e.clientY]] };
    });
    grab.addEventListener('pointermove', (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const raw = drag.startY + (e.clientY - drag.downY);
      y = raw < 0 ? rubber(raw, sheet.offsetHeight) : raw;
      drag.samples.push([e.timeStamp, e.clientY]);
      if (drag.samples.length > 6) drag.samples.shift();
      paint();
    });
    const release = (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const s = drag.samples;
      const [t0, y0] = s[0];
      const [t1, y1] = s[s.length - 1];
      v = t1 > t0 ? ((y1 - y0) / (t1 - t0)) * 1000 : 0;
      drag = null;
      const h = sheet.offsetHeight;
      const rest = y + project(v);
      if (rest > h * 0.5) {
        // Leaves the way it came in, at the finger's speed.
        spring(h, 1, 0.3, () => { sheet.hidePopover(); });
      } else {
        spring(0, Math.abs(v) > 300 ? 0.8 : 1, 0.3, () => { sheet.style.transition = ''; });
      }
    };
    grab.addEventListener('pointerup', release);
    grab.addEventListener('pointercancel', release);
    sheet.addEventListener('toggle', (e) => { if (e.newState === 'closed' || e.newState === 'open') clear(); });
  }

  document.querySelectorAll('.sheet[popover]').forEach(attach);
})();
