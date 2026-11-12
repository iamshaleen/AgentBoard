(() => {
  'use strict';
  const key = 'agents-collective-theme';
  const root = document.documentElement;
  try {
    const saved = localStorage.getItem(key);
    if (saved === 'light' || saved === 'dark') root.dataset.theme = saved;
  } catch {
    // System preferences still apply when storage is unavailable.
  }
  document.addEventListener('DOMContentLoaded', () => {
    const picker = document.querySelector('[data-theme-picker]');
    if (!picker) return;
    picker.value = root.dataset.theme || 'system';
    picker.closest('label').hidden = false;
    picker.addEventListener('change', () => {
      const theme = picker.value;
      const pinned = theme === 'light' || theme === 'dark';
      if (pinned) root.dataset.theme = theme;
      else delete root.dataset.theme;
      try {
        if (pinned) localStorage.setItem(key, theme);
        else localStorage.removeItem(key);
      } catch {
        // The current page keeps the selection even without storage.
      }
    });
  });
})();
