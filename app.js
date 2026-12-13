/* NXRA GK — interactive home page (vanilla JS, Hindi + English). */
(() => {
  'use strict';

  const LANG = document.documentElement.lang === 'en' ? 'en' : 'hi';
  const BASE = (document.querySelector('meta[name="site-base"]') || {}).content || '/';
  const P = LANG === 'en' ? 'en/' : '';

  // ------------------------------------------------------------------ text
  const T = {
    hi: {
      stories: 'खबरें', exam: 'परीक्षा विशेष', trending: 'ट्रेंडिंग', viral: 'वायरल',
      showing: (a, b) => `${a} / ${b} खबरें दिखाई जा रही हैं`, for: (q) => ` — “${q}” के लिए`,
      more: 'और पढ़ें / परीक्षा नोट्स', creator: 'वीडियो क्रिएटर हुक', keyPoints: 'मुख्य बिंदु',
      examView: 'परीक्षा दृष्टि', hook: 'हुक (पहले 3 सेकंड)', caption: 'कैप्शन', copyHook: 'हुक + कैप्शन कॉपी करें',
      source: 'स्रोत', viaGN: 'Google News के माध्यम से', share: 'शेयर', fullStory: 'पूरा लेख पढ़ें',
      copied: 'कॉपी हो गया ✓', today: 'आज का अंक', updated: 'अपडेट',
      emptyFilter: 'दूसरी श्रेणी चुनें या खोज शब्द बदलें।', emptyFirst: 'पहला अंक अगली सुबह 6 बजे (IST) स्वतः प्रकाशित होगा।',
      loadErr: 'डेटा लोड नहीं हो सका। कृपया पेज रीफ़्रेश करें।', noPdf: 'अभी कोई PDF उपलब्ध नहीं है।',
      latest: 'नवीनतम अंक', todayPdf: 'आज का करेंट अफेयर्स PDF', pdfMeta: 'मुख्य बिंदु • परीक्षा दृष्टि',
      view: 'देखें', download: 'डाउनलोड', noMonth: 'इस महीने का कोई PDF नहीं मिला।', pastHere: 'पिछले अंक यहाँ दिखाई देंगे।',
      onlyHindi: '',
    },
    en: {
      stories: 'stories', exam: 'exam special', trending: 'trending', viral: 'Viral',
      showing: (a, b) => `Showing ${a} of ${b} stories`, for: (q) => ` for “${q}”`,
      more: 'Read more / Exam notes', creator: 'Video creator hook', keyPoints: 'Key points',
      examView: 'Exam perspective', hook: 'Hook (first 3 seconds)', caption: 'Caption', copyHook: 'Copy hook + caption',
      source: 'Source', viaGN: 'via Google News', share: 'Share', fullStory: 'Read full story',
      copied: 'Copied ✓', today: "Today's edition", updated: 'Updated',
      emptyFilter: 'Pick another category or change the search words.', emptyFirst: 'The first edition will be published at 6 AM IST.',
      loadErr: 'Could not load data. Please refresh the page.', noPdf: 'No PDF available yet.',
      latest: 'Latest edition', todayPdf: "Today's Current Affairs PDF", pdfMeta: 'Key points • Exam perspective',
      view: 'View', download: 'Download', noMonth: 'No PDF found for this month.', pastHere: 'Previous editions will appear here.',
      onlyHindi: 'This edition is available in Hindi only.',
    },
  }[LANG];

  const CATS = [
    ['राष्ट्रीय', 'National', '📍'], ['अंतर्राष्ट्रीय', 'International', '🌍'], ['अर्थव्यवस्था', 'Economy', '💹'],
    ['राजव्यवस्था', 'Polity', '⚖️'], ['विज्ञान-प्रौद्योगिकी', 'Science & Tech', '🔬'], ['पर्यावरण', 'Environment', '🌱'],
    ['सरकारी योजनाएँ', 'Govt Schemes', '🏛️'], ['रक्षा', 'Defence', '🛡️'], ['खेल', 'Sports', '🏏'], ['ट्रेंडिंग', 'Trending', '📈'],
  ];
  const CAT_LABEL = Object.fromEntries(CATS.map(([hi, en]) => [hi, LANG === 'en' ? en : hi]));
  const TAG_EN = {
    'UPSC प्रीलिम्स': 'UPSC Prelims', 'UPSC मेन्स': 'UPSC Mains', 'राज्य PSC': 'State PSC', 'SSC': 'SSC',
    'बैंकिंग': 'Banking', 'रेलवे': 'Railway', 'रक्षा परीक्षाएँ': 'Defence Exams',
  };
  const TABS = [
    { key: 'all', label: LANG === 'en' ? 'All' : 'सभी', icon: '📰' },
    { key: 'exam', label: LANG === 'en' ? 'UPSC/Exam Special' : 'UPSC/परीक्षा विशेष', icon: '🎯' },
    { key: 'viral', label: LANG === 'en' ? 'Viral/Trending' : 'वायरल/ट्रेंडिंग', icon: '🔥' },
    ...CATS.map(([hi, en, icon]) => ({ key: hi, label: LANG === 'en' ? en : hi, icon })),
  ];
  const CATEGORY_STYLE = {
    'राष्ट्रीय': 'bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300',
    'अंतर्राष्ट्रीय': 'bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300',
    'अर्थव्यवस्था': 'bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300',
    'राजव्यवस्था': 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300',
    'विज्ञान-प्रौद्योगिकी': 'bg-cyan-100 text-cyan-800 dark:bg-cyan-950 dark:text-cyan-300',
    'पर्यावरण': 'bg-lime-100 text-lime-800 dark:bg-lime-950 dark:text-lime-300',
    'सरकारी योजनाएँ': 'bg-yellow-100 text-yellow-800 dark:bg-yellow-950 dark:text-yellow-300',
    'रक्षा': 'bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-200',
    'खेल': 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
    'ट्रेंडिंग': 'bg-pink-100 text-pink-800 dark:bg-pink-950 dark:text-pink-300',
  };
  const PLACEHOLDER = BASE + 'assets/placeholder.svg';

  // ------------------------------------------------------------------ state
  const state = { edition: null, items: [], tab: 'all', query: '', archive: [], pdfs: [], pdfMonth: '' };

  // ------------------------------------------------------------------ helpers
  const $ = (sel) => document.querySelector(sel);
  const esc = (s) =>
    String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || '') ? u : '#');
  const safePath = (p) => (/^[\w\-./]+$/.test(p || '') && !p.includes('..') ? p : '');

  /** Field in the current language (falls back to Hindi). */
  const tx = (it, field) => {
    if (LANG === 'en' && it.en && it.en[field] != null && it.en[field] !== '') return it.en[field];
    return it[field];
  };
  const tags = (it) => (it.exam_tags || []).map((t) => (LANG === 'en' ? TAG_EN[t] || t : t));
  const articleUrl = (it) =>
    it.slug && state.edition ? `${BASE}${P}news/${state.edition.date}/${it.slug}/` : '';

  const highlight = (text) => {
    const safe = esc(text);
    const q = state.query.trim();
    if (!q) return safe;
    const re = new RegExp(esc(q).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
    return safe.replace(re, (m) => `<mark class="hl">${m}</mark>`);
  };

  const fetchJSON = async (path) => {
    const res = await fetch(`${BASE}${path}?v=${Date.now()}`, { cache: 'no-store' });
    if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
    return res.json();
  };

  let toastTimer;
  const toast = (msg) => {
    const el = $('#toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2200);
  };
  const copyText = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    toast(T.copied);
  };

  const dateLabel = (e) => {
    if (!e || !e.date) return '';
    if (LANG === 'hi' && e.date_hindi) return e.date_hindi;
    if (LANG === 'en' && e.date_en) return e.date_en;
    try {
      return new Intl.DateTimeFormat(LANG === 'en' ? 'en-IN' : 'hi-IN', {
        day: 'numeric', month: 'long', year: 'numeric', weekday: 'long',
      }).format(new Date(`${e.date}T00:00:00`));
    } catch {
      return e.date;
    }
  };

  const sourceInfo = (src = {}) => {
    const url = src.url || '';
    let shown = '';
    let viaGN = false;
    try {
      const u = new URL(url);
      const host = u.hostname.replace(/^www\./, '');
      if (host === 'news.google.com') {
        viaGN = true;
        shown = src.site ? new URL(src.site).hostname.replace(/^www\./, '') : host;
      } else {
        shown = (host + u.pathname).replace(/\/$/, '');
        if (shown.length > 60) shown = shown.slice(0, 59) + '…';
      }
    } catch { /* invalid URL */ }
    return { url, shown, viaGN, name: src.name || '' };
  };

  const debounce = (fn, ms) => {
    let t;
    return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
  };

  // ------------------------------------------------------------------ filtering
  const matchesTab = (it, tab) => {
    if (tab === 'all') return true;
    if (tab === 'exam') return !!it.exam_focus;
    if (tab === 'viral') return !!it.viral || it.category === 'ट्रेंडिंग';
    return it.category === tab;
  };
  const matchesQuery = (it, q) => {
    if (!q) return true;
    const social = tx(it, 'social') || {};
    const hay = [
      tx(it, 'headline'), tx(it, 'summary'), tx(it, 'details'), tx(it, 'exam_notes'),
      it.category, CAT_LABEL[it.category], ...(tx(it, 'key_points') || []), ...tags(it),
      ...(social.hashtags || []), ...(it.keywords || []),
    ].join(' ').toLowerCase();
    return q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
  };
  const visibleItems = () => state.items.filter((it) => matchesTab(it, state.tab) && matchesQuery(it, state.query.trim()));

  // ------------------------------------------------------------------ rendering
  function renderTabs() {
    $('#categoryTabs').innerHTML = TABS.map((t) => {
      const count = state.items.filter((it) => matchesTab(it, t.key)).length;
      if (count === 0 && !['all', 'exam', 'viral'].includes(t.key)) return '';
      return `<button type="button" role="tab" class="tab-btn" data-tab="${esc(t.key)}" aria-selected="${state.tab === t.key}">
        <span aria-hidden="true">${t.icon}</span> ${esc(t.label)}<span class="count">${count}</span></button>`;
    }).join('');
  }

  function renderStats() {
    const items = state.items;
    const chip = (n, l) => `<span class="px-3 py-1.5 rounded-xl bg-white/15 border border-white/20 text-sm"><b class="text-lg">${n}</b> ${l}</span>`;
    $('#statChips').innerHTML = items.length
      ? chip(items.length, T.stories) + chip(items.filter((i) => i.exam_focus).length, T.exam) + chip(items.filter((i) => i.viral).length, T.trending)
      : '';
  }

  function cardHTML(it) {
    const catCls = CATEGORY_STYLE[it.category] || CATEGORY_STYLE['राष्ट्रीय'];
    const tagHtml = tags(it)
      .map((t) => `<span class="text-[11px] font-semibold px-2 py-0.5 rounded-full border border-indigo-200 bg-indigo-50 text-indigo-700 dark:border-indigo-900 dark:bg-indigo-950 dark:text-indigo-300">🎯 ${esc(t)}</span>`)
      .join('');
    const viral = it.viral
      ? `<span class="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-pink-50 text-pink-700 border border-pink-200 dark:bg-pink-950 dark:text-pink-300 dark:border-pink-900">🔥 ${T.viral}</span>`
      : '';
    const points = (tx(it, 'key_points') || []).map((p) => `<li>${highlight(p)}</li>`).join('');
    const paras = String(tx(it, 'details') || '').split(/\n\n+/).filter(Boolean).map((p) => `<p class="mb-2">${highlight(p)}</p>`).join('');
    const social = tx(it, 'social') || {};
    const hashtags = (social.hashtags || []).map(esc).join(' ');
    const img = safePath(it.image) ? BASE + it.image : PLACEHOLDER;
    const id = esc(it.id);
    const link = articleUrl(it);
    const headline = tx(it, 'headline');
    const examNotes = tx(it, 'exam_notes');
    const src = sourceInfo(it.source);
    const title = link
      ? `<a href="${esc(link)}" class="hover:text-brand-600">${highlight(headline)}</a>`
      : highlight(headline);

    return `
    <article id="${id}" class="news-card group flex flex-col rounded-2xl overflow-hidden bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-sm hover:shadow-xl transition">
      <div class="relative">
        ${link ? `<a href="${esc(link)}" tabindex="-1" aria-hidden="true">` : ''}
        <img src="${esc(img)}" alt="${esc(headline)}" width="1024" height="576" loading="lazy" decoding="async" onerror="this.onerror=null;this.src='${PLACEHOLDER}'">
        ${link ? '</a>' : ''}
        <span class="absolute top-3 left-3 text-xs font-bold px-2.5 py-1 rounded-full shadow ${catCls}">${esc(CAT_LABEL[it.category] || it.category)}</span>
        <span class="absolute top-3 right-3 text-xs font-extrabold w-8 h-8 grid place-items-center rounded-full bg-black/60 text-white">${String(it.rank || '').padStart(2, '0')}</span>
      </div>
      <div class="flex flex-col flex-1 p-4 sm:p-5">
        <div class="flex flex-wrap gap-1.5 mb-2">${tagHtml}${viral}</div>
        <h2 class="headline font-serif font-extrabold text-lg leading-snug mb-2">${title}</h2>
        <p class="text-[15px] text-slate-600 dark:text-slate-300 mb-4">${highlight(tx(it, 'summary'))}</p>

        <div class="mt-auto space-y-2">
          <button type="button" class="toggle-btn w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl text-sm font-semibold bg-brand-50 text-brand-700 hover:bg-brand-100 dark:bg-brand-900/30 dark:text-brand-100 dark:hover:bg-brand-900/50 transition"
                  aria-expanded="false" aria-controls="${id}-more">
            <span>📖 ${T.more}</span>
            <svg class="chev w-4 h-4" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>
          </button>
          <div id="${id}-more" class="panel"><div class="panel-inner">
            <div class="pt-2 text-[15px] text-slate-700 dark:text-slate-300">
              ${paras}
              <div class="mt-3 rounded-xl border border-green-200 bg-green-50 dark:border-green-900 dark:bg-green-950/40 p-3">
                <p class="font-bold text-green-800 dark:text-green-300 mb-1">✅ ${T.keyPoints}</p>
                <ul class="key-points list-disc pl-5 space-y-1">${points}</ul>
              </div>
              ${examNotes ? `
              <div class="mt-3 rounded-xl border border-indigo-200 bg-indigo-50 dark:border-indigo-900 dark:bg-indigo-950/40 p-3">
                <p class="font-bold text-indigo-800 dark:text-indigo-300 mb-1">🎯 ${T.examView}</p>
                <p>${highlight(examNotes)}</p>
              </div>` : ''}
              ${link ? `<a href="${esc(link)}" class="inline-block mt-3 font-semibold text-brand-700 dark:text-brand-100 hover:underline">${T.fullStory} →</a>` : ''}
            </div>
          </div></div>

          ${social.hook || social.caption ? `
          <button type="button" class="toggle-btn w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl text-sm font-semibold bg-pink-50 text-pink-700 hover:bg-pink-100 dark:bg-pink-950/40 dark:text-pink-300 dark:hover:bg-pink-950/70 transition"
                  aria-expanded="false" aria-controls="${id}-social">
            <span>🎬 ${T.creator}</span>
            <svg class="chev w-4 h-4" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>
          </button>
          <div id="${id}-social" class="panel"><div class="panel-inner">
            <div class="pt-2 space-y-2 text-[15px]">
              <div class="rounded-xl bg-slate-100 dark:bg-slate-800 p-3">
                <p class="text-xs font-bold text-slate-500 dark:text-slate-400 mb-1">⚡ ${T.hook}</p>
                <p class="font-semibold">${esc(social.hook)}</p>
              </div>
              <div class="rounded-xl bg-slate-100 dark:bg-slate-800 p-3">
                <p class="text-xs font-bold text-slate-500 dark:text-slate-400 mb-1">✍️ ${T.caption}</p>
                <p>${esc(social.caption)}</p>
                <p class="mt-1 text-sky-600 dark:text-sky-400 text-sm break-words">${hashtags}</p>
              </div>
              <button type="button" class="copy-social w-full px-3 py-2 rounded-xl text-sm font-semibold bg-slate-900 text-white dark:bg-white dark:text-slate-900 hover:opacity-90" data-id="${id}">
                📋 ${T.copyHook}
              </button>
            </div>
          </div></div>` : ''}

          <div class="pt-2 text-xs text-slate-500 dark:text-slate-400 space-y-1">
            <p class="break-words">
              <span class="font-semibold">${T.source}:</span> ${esc(src.name)}
              ${src.url ? `— <a href="${esc(safeUrl(src.url))}" target="_blank" rel="nofollow noopener noreferrer" title="${esc(src.url)}"
                 class="text-brand-700 dark:text-brand-100 underline underline-offset-2">${esc(src.shown)} ↗</a>` : ''}
              ${src.viaGN ? `<span class="opacity-75">(${T.viaGN})</span>` : ''}
            </p>
            <p class="flex justify-end">
              <button type="button" class="share-btn font-semibold hover:text-brand-600" data-id="${id}">🔗 ${T.share}</button>
            </p>
          </div>
        </div>
      </div>
    </article>`;
  }

  function renderNews() {
    const list = visibleItems();
    $('#newsGrid').innerHTML = list.map(cardHTML).join('');
    $('#emptyState').classList.toggle('hidden', list.length > 0);
    const total = state.items.length;
    $('#resultInfo').textContent = total ? T.showing(list.length, total) + (state.query ? T.for(state.query) : '') : '';
  }

  function renderEditionHeader() {
    const e = state.edition;
    if (!e || !e.date) return;
    const time = e.generated_at
      ? new Date(e.generated_at).toLocaleTimeString(LANG === 'en' ? 'en-IN' : 'hi-IN', { hour: '2-digit', minute: '2-digit' })
      : '';
    const onlyHindi = LANG === 'en' && !(e.items || []).some((i) => i.en) ? ` • ${T.onlyHindi}` : '';
    $('#editionMeta').textContent = `${dateLabel(e)}${time ? ` • ${T.updated}: ${time}` : ''}${onlyHindi}`;
  }

  function renderAll() {
    renderTabs();
    renderStats();
    renderNews();
    renderEditionHeader();
  }

  // ------------------------------------------------------------------ PDF section
  const pdfFile = (p) => safePath((LANG === 'en' && p.file_en) || p.file);
  const pdfSize = (p) => (LANG === 'en' && p.file_en ? p.size_kb_en : p.size_kb);
  const pdfDate = (p) => (LANG === 'en' ? p.date_en || p.date : p.date_hindi || p.date);

  function pdfRow(p, highlightRow) {
    const file = pdfFile(p);
    if (!file) return '';
    return `
      <li class="flex items-center gap-3 px-5 py-3 ${highlightRow ? 'bg-brand-50 dark:bg-brand-900/20' : ''}">
        <span class="grid place-items-center w-9 h-9 rounded-lg bg-rose-100 text-rose-600 dark:bg-rose-950 dark:text-rose-300 text-xs font-extrabold shrink-0">PDF</span>
        <div class="min-w-0 flex-1">
          <p class="font-semibold truncate">${esc(pdfDate(p))}</p>
          <p class="text-xs text-slate-500 dark:text-slate-400">${esc(p.count)} ${T.stories} • ${esc(pdfSize(p))} KB</p>
        </div>
        <a href="${esc(BASE + file)}" target="_blank" rel="noopener" class="text-sm font-semibold px-3 py-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700">${T.view}</a>
        <a href="${esc(BASE + file)}" download class="text-sm font-semibold px-3 py-1.5 rounded-lg bg-brand-600 text-white hover:bg-brand-700">${T.download}</a>
      </li>`;
  }

  function renderPdfs() {
    const [latest, ...rest] = state.pdfs;
    if (!latest) {
      $('#todayPdf').innerHTML = `<div class="h-full rounded-2xl border border-dashed border-slate-300 dark:border-slate-700 p-6 text-center text-slate-500">${T.noPdf}</div>`;
      $('#pdfList').innerHTML = '';
      return;
    }
    const file = BASE + pdfFile(latest);
    $('#todayPdf').innerHTML = `
      <div class="h-full rounded-2xl p-6 text-white bg-gradient-to-br from-rose-600 via-brand-600 to-amber-500 shadow-lg flex flex-col">
        <p class="text-xs font-bold uppercase tracking-wider opacity-90">${T.latest}</p>
        <h3 class="font-serif font-extrabold text-2xl mt-1">${T.todayPdf}</h3>
        <p class="mt-1 opacity-95">${esc(pdfDate(latest))}</p>
        <p class="text-sm opacity-90 mt-1">${esc(latest.count)} ${T.stories} • ${T.pdfMeta} • ${esc(pdfSize(latest))} KB</p>
        <div class="mt-auto pt-6 flex gap-2">
          <a href="${esc(file)}" target="_blank" rel="noopener" class="flex-1 text-center font-bold px-4 py-2.5 rounded-xl bg-white/20 hover:bg-white/30 border border-white/30">👁️ ${T.view}</a>
          <a href="${esc(file)}" download class="flex-1 text-center font-bold px-4 py-2.5 rounded-xl bg-white text-brand-700 hover:bg-brand-50">⬇️ ${T.download}</a>
        </div>
      </div>`;
    const month = state.pdfMonth;
    const rows = rest.filter((p) => !month || (p.date || '').startsWith(month));
    const current = state.edition && state.edition.date;
    $('#pdfList').innerHTML = rows.length
      ? rows.map((p) => pdfRow(p, p.date === current)).join('')
      : `<li class="px-5 py-6 text-center text-sm text-slate-500">${month ? T.noMonth : T.pastHere}</li>`;
  }

  // ------------------------------------------------------------------ data loading
  async function loadEdition(dateStr) {
    try {
      state.edition = await fetchJSON(dateStr ? `data/archive/${dateStr}.json` : 'data/latest.json');
      let items = (state.edition.items || []).slice().sort((a, b) => (a.rank || 0) - (b.rank || 0));
      if (LANG === 'en' && items.some((i) => i.en)) items = items.filter((i) => i.en);
      state.items = items;
      $('#emptyHint').textContent = state.items.length ? T.emptyFilter : T.emptyFirst;
    } catch (err) {
      console.error(err);
      state.edition = null;
      state.items = [];
      $('#emptyHint').textContent = T.loadErr;
    }
    if (!state.items.some((it) => matchesTab(it, state.tab))) state.tab = 'all';
    renderAll();
    renderPdfs();
    const hash = decodeURIComponent(location.hash.slice(1));
    if (hash && document.getElementById(hash)) document.getElementById(hash).scrollIntoView({ behavior: 'smooth' });
  }

  async function loadIndexes() {
    const [archive, pdfs] = await Promise.allSettled([fetchJSON('data/archive/index.json'), fetchJSON('data/pdfs.json')]);
    state.archive = archive.status === 'fulfilled' && Array.isArray(archive.value) ? archive.value : [];
    state.pdfs = pdfs.status === 'fulfilled' && Array.isArray(pdfs.value) ? pdfs.value : [];
    const sel = $('#dateSelect');
    sel.innerHTML = `<option value="">${T.today}</option>` + state.archive.slice(1)
      .map((a) => `<option value="${esc(a.date)}">${esc(a.date)} (${esc(a.count)})</option>`).join('');
    const param = new URLSearchParams(location.search).get('date');
    if (param && state.archive.some((a) => a.date === param) && state.archive[0].date !== param) sel.value = param;
    renderPdfs();
    return sel.value;
  }

  // ------------------------------------------------------------------ events
  function bindEvents() {
    $('#categoryTabs').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-tab]');
      if (!btn) return;
      state.tab = btn.dataset.tab;
      renderTabs();
      renderNews();
    });

    const search = $('#search');
    const initialQ = new URLSearchParams(location.search).get('q');
    if (initialQ) { search.value = initialQ; state.query = initialQ; }
    search.addEventListener('input', debounce((e) => { state.query = e.target.value; renderNews(); }, 180));
    document.addEventListener('keydown', (e) => {
      if (e.key === '/' && !/input|textarea|select/i.test(document.activeElement.tagName)) {
        e.preventDefault();
        search.focus();
      }
    });

    $('#newsGrid').addEventListener('click', (e) => {
      const toggle = e.target.closest('.toggle-btn');
      if (toggle) {
        const panel = document.getElementById(toggle.getAttribute('aria-controls'));
        const open = toggle.getAttribute('aria-expanded') !== 'true';
        toggle.setAttribute('aria-expanded', String(open));
        panel.classList.toggle('open', open);
        return;
      }
      const copyBtn = e.target.closest('.copy-social');
      if (copyBtn) {
        const it = state.items.find((x) => x.id === copyBtn.dataset.id);
        const s = it && tx(it, 'social');
        if (s) copyText([s.hook, '', s.caption, '', (s.hashtags || []).join(' ')].join('\n').trim());
        return;
      }
      const shareBtn = e.target.closest('.share-btn');
      if (shareBtn) {
        const it = state.items.find((x) => x.id === shareBtn.dataset.id);
        if (!it) return;
        const url = articleUrl(it) ? new URL(articleUrl(it), location.origin).toString() : location.href;
        if (navigator.share) {
          navigator.share({ title: tx(it, 'headline'), text: tx(it, 'summary'), url }).catch(() => {});
        } else {
          copyText(`${tx(it, 'headline')}\n${url}`);
        }
      }
    });

    $('#dateSelect').addEventListener('change', (e) => {
      const d = e.target.value;
      const url = new URL(location.href);
      if (d) url.searchParams.set('date', d); else url.searchParams.delete('date');
      url.hash = '';
      history.replaceState(null, '', url);
      loadEdition(d);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });

    $('#pdfFilter').addEventListener('change', (e) => { state.pdfMonth = e.target.value; renderPdfs(); });

    const toTop = $('#toTop');
    window.addEventListener('scroll', () => toTop.classList.toggle('show', window.scrollY > 600), { passive: true });
    toTop.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
  }

  // ------------------------------------------------------------------ init
  (async () => {
    bindEvents();
    const initialDate = await loadIndexes();
    await loadEdition(initialDate);
  })();
})();
