'use strict';
/* Review harness only. Not part of the proposed product.
   1. ?theme=light|dark pins the colour scheme so the gallery can show both.
   2. Forms in these static mock-ups keep their real method, action and fields,
      but must not post anywhere: submission is stopped here. */
(() => {
  const theme = new URLSearchParams(location.search).get('theme');
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
  document.addEventListener('submit', (event) => { event.preventDefault(); });
  document.addEventListener('click', (event) => {
    const a = event.target instanceof Element ? event.target.closest('a[href^="/"]') : null;
    if (a) event.preventDefault(); // real console routes do not exist in the mock-up
    if (theme) {
      const rel = event.target instanceof Element ? event.target.closest('a[href$=".html"]') : null;
      if (rel && !rel.href.includes('theme=')) { event.preventDefault(); location.href = rel.getAttribute('href') + '?theme=' + theme; }
    }
  });
})();
