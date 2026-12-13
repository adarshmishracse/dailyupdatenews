/* Small shared script: theme toggle, language preference, copy buttons. */
(() => {
  'use strict';
  const btn = document.getElementById('themeToggle');
  if (btn) {
    btn.addEventListener('click', () => {
      const dark = document.documentElement.classList.toggle('dark');
      localStorage.setItem('theme', dark ? 'dark' : 'light');
    });
  }

  // Remember the reader's language choice.
  document.querySelectorAll('.lang-switch [data-lang]').forEach((a) => {
    a.addEventListener('click', () => {
      try { localStorage.setItem('lang', a.dataset.lang); } catch (e) { /* private mode */ }
    });
  });

  const toast = (msg) => {
    const t = document.createElement('div');
    t.className = 'copy-toast';
    t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 1800);
  };
  document.addEventListener('click', async (e) => {
    const b = e.target.closest('.copy-btn');
    if (!b) return;
    try {
      await navigator.clipboard.writeText(b.dataset.copy || '');
    } catch {
      const ta = document.createElement('textarea');
      ta.value = b.dataset.copy || '';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    toast(document.documentElement.lang === 'en' ? 'Copied ✓' : 'कॉपी हो गया ✓');
  });
})();
