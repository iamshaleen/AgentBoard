'use strict';
/* Review harness only: switches the screen and colour scheme shown in the gallery frames. */
(() => {
  const d = document.getElementById('g-d');
  const m = document.getElementById('g-m');
  const open = document.getElementById('g-open');
  const title = document.getElementById('g-title');
  const picks = [...document.querySelectorAll('.g-pick')];
  let screen = 'task';
  const theme = () => document.querySelector('input[name="theme"]:checked').value;
  const show = () => {
    const url = 'screens/' + screen + '.html?theme=' + theme();
    d.src = url; m.src = url; open.href = url;
    picks.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.screen === screen)));
    const cur = picks.find((b) => b.dataset.screen === screen);
    if (cur) title.textContent = cur.querySelector('strong').textContent;
    document.documentElement.dataset.theme = theme();
  };
  picks.forEach((b) => b.addEventListener('click', () => { screen = b.dataset.screen; show(); }));
  document.querySelectorAll('input[name="theme"]').forEach((r) => r.addEventListener('change', show));
  if (window.matchMedia('(prefers-color-scheme: dark)').matches) document.querySelector('input[value="dark"]').checked = true;
  const wrap = document.querySelector('.g-scale');
  const fit = () => {
    const k = Math.min(1, wrap.clientWidth / 1280);
    d.style.scale = String(k);
    wrap.style.height = Math.round(1300 * k) + 'px';
  };
  new ResizeObserver(fit).observe(wrap);
  fit();
  show();
})();
