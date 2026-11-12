(() => {
  'use strict';
  const panel = document.querySelector('[data-invite-batch]');
  if (!panel) return;

  const all = panel.querySelector('[data-invite-all]');
  const run = panel.querySelector('button');
  const status = panel.querySelector('[data-batch-status]');
  const rows = Array.from(document.querySelectorAll('[data-invite-select]'), (checkbox) => {
    const row = checkbox.closest('.row-item');
    return {
      checkbox,
      form: row.querySelector('form'),
      badge: row.querySelector('.badge--ok'),
      date: row.querySelector('[data-invite-date]')
    };
  });
  const revokeForms = new Set(rows.map(({form}) => form));
  let locked = false;
  let running = false;
  document.addEventListener('submit', (event) => {
    if (!locked) return;
    if (!running && !revokeForms.has(event.target)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);

  function refreshSelection() {
    const available = rows.filter(({checkbox}) => !checkbox.disabled);
    const selected = available.filter(({checkbox}) => checkbox.checked).length;
    all.checked = selected > 0 && selected === available.length;
    all.indeterminate = selected > 0 && selected < available.length;
    all.disabled = locked || available.length === 0;
    run.disabled = locked || selected === 0;
  }

  for (const {checkbox, form} of rows) {
    form.querySelector('button').hidden = true;
    checkbox.closest('label').hidden = false;
    checkbox.addEventListener('change', refreshSelection);
  }
  panel.hidden = false;
  all.addEventListener('change', () => {
    for (const {checkbox} of rows) {
      if (!checkbox.disabled) checkbox.checked = all.checked;
    }
    refreshSelection();
  });
  refreshSelection();

  async function revoke(form) {
    try {
      const action = new URL(form.action);
      const nextPath = location.pathname;
      if (action.origin !== location.origin ||
          !action.pathname.startsWith(nextPath.replace('/console/', '/console/api/') + '/') ||
          !action.pathname.endsWith('/revoke') || action.search || action.hash) return 'unknown';
      const response = await fetch(action, {
        method: 'POST',
        mode: 'same-origin',
        credentials: 'same-origin',
        redirect: 'error',
        headers: {Accept: 'application/json'},
        body: new URLSearchParams(new FormData(form)),
        signal: AbortSignal.timeout(30000)
      });
      const type = response.headers.get('content-type') || '';
      if (type.split(';', 1)[0].trim().toLowerCase() !== 'application/json') return 'unknown';
      const data = await response.json();
      if (response.status === 200 && data && Object.keys(data).length === 1 &&
          data.next_path === nextPath) return 'confirmed';
      if (response.status >= 400 && response.status < 500 &&
          typeof data?.error?.code === 'string') {
        // A 404 can also mean access to the workspace was lost.
        if ([401, 403, 404, 429].includes(response.status)) return 'stop';
        if ([400, 409, 422].includes(response.status)) return 'refused';
      }
    } catch {
      // A failed request or lost response leaves the mutation outcome uncertain.
    }
    return 'unknown';
  }

  run.addEventListener('click', async () => {
    if (locked) return;
    const selected = rows.filter(({checkbox}) => !checkbox.disabled && checkbox.checked);
    if (!selected.length) return;
    const buttons = Array.from(document.querySelectorAll('form[data-kind] button'))
      .filter((button) => !button.form.hidden);
    if (buttons.some((button) => button.disabled)) {
      status.textContent = 'An invitation request is already in progress. Reload to check its outcome.';
      return;
    }
    locked = running = true;
    for (const button of buttons) button.disabled = true;
    for (const {checkbox} of rows) checkbox.disabled = true;
    refreshSelection();
    status.textContent = 'Revoking selected invitations…';

    let confirmed = 0;
    let refused = 0;
    let unknown = 0;
    let stopped = false;
    for (const {checkbox, form, badge, date} of selected) {
      const result = await revoke(form);
      if (result === 'confirmed') {
        confirmed++;
        checkbox.closest('label').hidden = true;
        form.hidden = true;
        date.hidden = true;
        badge.textContent = 'revoked';
        badge.classList.replace('badge--ok', 'badge--danger');
        continue;
      }
      if (result === 'unknown') unknown++;
      else refused++;
      if (result !== 'refused') {
        stopped = true;
        break;
      }
    }

    const unattempted = selected.length - confirmed - refused - unknown;
    status.textContent =
      `Confirmed: ${confirmed}. Refused: ${refused}. Unattempted: ${unattempted}. Unknown: ${unknown}.` +
      (stopped ? ' Reload to check the current state.' : '');
    for (const button of buttons) {
      const form = button.form;
      button.disabled = form.hidden || (stopped && revokeForms.has(form));
    }
    for (const {checkbox, form} of rows) {
      checkbox.disabled = stopped || form.hidden;
      checkbox.checked = false;
    }
    running = false;
    locked = stopped;
    refreshSelection();
  });
})();
