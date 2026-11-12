(() => {
  'use strict';
  const button = document.querySelector('[data-logout-csrf]');
  if (!button) return;
  const status = document.querySelector('[data-logout-status]');
  button.disabled = false;
  button.addEventListener('click', async () => {
    if (button.disabled) return;
    button.disabled = true;
    status.textContent = '';
    try {
      const response = await fetch('/logout', {
        method: 'POST',
        mode: 'same-origin',
        credentials: 'same-origin',
        redirect: 'error',
        referrerPolicy: 'same-origin',
        referrer: '',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({csrf_token: button.dataset.logoutCsrf})
      });
      if (response.status === 204) {
        location.replace('/login');
        return;
      }
    } catch {
      // A failed request or lost response can leave the session state uncertain.
    }
    status.textContent = 'Logout could not be confirmed. Check your session on the Account page.';
    button.disabled = false;
  });
})();
