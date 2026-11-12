'use strict';
/* Review harness only: the "Throw it" demo on the design-system specimen.
   Shows the rules the system asks of any gesture: 1:1 tracking from the grab point,
   velocity handoff, momentum projection, rubber-banding, per-axis springs, and
   interruption from the current on-screen position. */
(() => {
  const stage = document.getElementById('stage');
  const chip = document.getElementById('chip');
  if (!stage || !chip) return;
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)');
  const pos = { x: 0, y: 0 };
  const vel = { x: 0, y: 0 };
  let frame = 0;
  let drag = null;
  const pad = 16;
  const bounds = () => ({ w: stage.clientWidth - chip.offsetWidth - pad * 2, h: stage.clientHeight - chip.offsetHeight - pad * 2 });
  const paint = () => { chip.style.translate = pos.x + 'px ' + pos.y + 'px'; };
  const project = (v, rate = 0.998) => (v / 1000) * rate / (1 - rate);
  const rubber = (over, dim, c = 0.55) => (over * dim * c) / (dim + c * Math.abs(over));
  const band = (v, max) => (v < 0 ? rubber(v, max || 1) : v > max ? max + rubber(v - max, max || 1) : v);

  function settle(target, damping) {
    cancelAnimationFrame(frame);
    if (calm.matches) { pos.x = target.x; pos.y = target.y; vel.x = vel.y = 0; paint(); return; }
    const omega = (2 * Math.PI) / 0.4;
    let last = performance.now();
    const step = (now) => {
      const dt = Math.min(0.032, (now - last) / 1000);
      last = now;
      let moving = false;
      for (const k of ['x', 'y']) {            // one spring per axis
        const a = -omega * omega * (pos[k] - target[k]) - 2 * damping * omega * vel[k];
        vel[k] += a * dt;
        pos[k] += vel[k] * dt;
        if (Math.abs(pos[k] - target[k]) > 0.4 || Math.abs(vel[k]) > 12) moving = true;
        else { pos[k] = target[k]; vel[k] = 0; }
      }
      paint();
      frame = moving ? requestAnimationFrame(step) : 0;
    };
    frame = requestAnimationFrame(step);
  }

  chip.addEventListener('pointerdown', (e) => {
    chip.setPointerCapture(e.pointerId);
    cancelAnimationFrame(frame); frame = 0;       // catch it where it is
    drag = { id: e.pointerId, dx: e.clientX - pos.x, dy: e.clientY - pos.y, s: [[e.timeStamp, e.clientX, e.clientY]] };
  });
  chip.addEventListener('pointermove', (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const b = bounds();
    pos.x = band(e.clientX - drag.dx, b.w);
    pos.y = band(e.clientY - drag.dy, b.h);
    drag.s.push([e.timeStamp, e.clientX, e.clientY]);
    if (drag.s.length > 6) drag.s.shift();
    paint();
  });
  const up = (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const s = drag.s; const a = s[0]; const z = s[s.length - 1];
    const dt = (z[0] - a[0]) / 1000;
    vel.x = dt > 0 ? (z[1] - a[1]) / dt : 0;
    vel.y = dt > 0 ? (z[2] - a[2]) / dt : 0;
    drag = null;
    const b = bounds();
    const end = { x: pos.x + project(vel.x), y: pos.y + project(vel.y) };
    const target = { x: end.x > b.w / 2 ? b.w : 0, y: end.y > b.h / 2 ? b.h : 0 };
    settle(target, Math.hypot(vel.x, vel.y) > 400 ? 0.8 : 1);
  };
  chip.addEventListener('pointerup', up);
  chip.addEventListener('pointercancel', up);
  const curves = document.getElementById('curves');
  if (curves) curves.addEventListener('click', () => curves.classList.toggle('go'));
})();
