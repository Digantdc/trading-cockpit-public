/* saved_views.js — named saved views + copy-link (2026-10-16, assessment Wave F3). Hook-in, zero app.js edits.
   The app already encodes tab + filters + sort in the hash (#<tab>?<filters>&sort=key.a|.d, #macro/<face>,
   #company=<SYM>, #mrm/<view>). This adds a ☆ Views button in the header: copy the current link, save the current
   view under a name, re-open or delete saved ones. Storage: localStorage 'dash-saved-views' (this browser only). */
(function () {
  if (window.__savedViewsInstalled) return;
  window.__savedViewsInstalled = true;
  var KEY = 'dash-saved-views';
  function load() { try { var v = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(v) ? v : []; } catch (e) { return []; } }
  function save(list) { try { localStorage.setItem(KEY, JSON.stringify(list)); } catch (e) { /* private mode */ } }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function tabOf(hash) { var m = /^#([a-z0-9_]+)/i.exec(hash || ''); return m ? m[1] : 'home'; }
  function describe(hash) {
    var h = hash || '#home', q = h.indexOf('?') >= 0 ? h.slice(h.indexOf('?') + 1) : '';
    var n = q ? q.split('&').filter(Boolean).length : 0;
    var head = h.split('?')[0].replace(/^#/, '') || 'home';
    return head + (n ? ' · ' + n + ' setting' + (n > 1 ? 's' : '') : '');
  }
  function applyHash(hash) {
    if (!hash) return;
    if (location.hash === hash) { try { window.dispatchEvent(new HashChangeEvent('hashchange')); } catch (e) { location.reload(); } }
    else location.hash = hash;
  }
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text);
    return new Promise(function (res, rej) {
      try { var ta = document.createElement('textarea'); ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select(); var ok = document.execCommand('copy'); document.body.removeChild(ta); ok ? res() : rej(new Error('copy failed')); }
      catch (e) { rej(e); }
    });
  }

  var btn, panel, open = false;
  function render() {
    var list = load();
    var cur = location.hash || '#home';
    var rows = list.length ? list.map(function (v, i) {
      return '<li class="sv-row" data-i="' + i + '"><button type="button" class="sv-open" data-i="' + i + '" title="' + esc(v.hash) + '">' +
        '<b>' + esc(v.name) + '</b><span class="sv-sub">' + esc(describe(v.hash)) + ' · saved ' + esc((v.saved_at || '').slice(0, 10)) + '</span></button>' +
        '<button type="button" class="sv-del" data-i="' + i + '" title="Delete this saved view">✕</button></li>';
    }).join('') : '<li class="sv-empty">No saved views yet. Set up a tab — filters, sort, face — then save it under a name.</li>';
    panel.innerHTML =
      '<div class="sv-head"><span>☆ Views</span><button type="button" class="sv-close" title="Close (Esc)">✕</button></div>' +
      '<div class="sv-cur"><div class="sv-label">This view</div><code class="sv-hash" title="' + esc(cur) + '">' + esc(describe(cur)) + '</code>' +
      '<button type="button" class="sv-copy" title="Copy a link to exactly this view">Copy link</button></div>' +
      '<form class="sv-save"><input type="text" class="sv-name" maxlength="48" placeholder="Save this view as…" aria-label="View name" autocomplete="off">' +
      '<button type="submit" class="sv-savebtn">Save</button></form>' +
      '<ul class="sv-list">' + rows + '</ul>' +
      '<div class="sv-foot">Saved in this browser only · the link carries the whole view, so it can be shared or bookmarked.</div>';
  }
  function toggle(force) {
    open = typeof force === 'boolean' ? force : !open;
    panel.hidden = !open; btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) { render(); var inp = panel.querySelector('.sv-name'); if (inp) setTimeout(function () { inp.focus(); }, 0); }
    else btn.focus();
  }
  function mount() {
    var anchor = document.getElementById('skin-btn') || document.getElementById('theme-btn');
    if (!anchor || document.getElementById('views-btn')) return;
    btn = document.createElement('button'); btn.type = 'button'; btn.id = 'views-btn'; btn.textContent = '☆ Views';
    btn.setAttribute('aria-haspopup', 'dialog'); btn.setAttribute('aria-expanded', 'false');
    btn.title = 'Saved views: copy a link to this view, save it under a name, re-open a saved one';
    anchor.parentNode.insertBefore(btn, anchor.nextSibling);
    panel = document.createElement('div'); panel.id = 'views-panel'; panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-label', 'Saved views'); panel.hidden = true;
    document.body.appendChild(panel);
    btn.addEventListener('click', function () { toggle(); });
    panel.addEventListener('click', function (e) {
      var t = e.target.closest('button'); if (!t) return;
      if (t.classList.contains('sv-close')) return toggle(false);
      if (t.classList.contains('sv-copy')) {
        copyText(location.href).then(function () { t.textContent = 'Copied ✓'; setTimeout(function () { t.textContent = 'Copy link'; }, 1600); },
                                     function () { t.textContent = 'Copy blocked — select the address bar'; });
        return;
      }
      if (t.classList.contains('sv-open')) { var v = load()[+t.dataset.i]; if (v) { toggle(false); applyHash(v.hash); } return; }
      if (t.classList.contains('sv-del')) { var l = load(); l.splice(+t.dataset.i, 1); save(l); render(); return; }
    });
    panel.addEventListener('submit', function (e) {
      e.preventDefault();
      var inp = panel.querySelector('.sv-name'); var name = (inp.value || '').trim();
      if (!name) { inp.focus(); return; }
      var l = load().filter(function (v) { return v.name.toLowerCase() !== name.toLowerCase(); });
      l.unshift({ name: name, hash: location.hash || '#home', tab: tabOf(location.hash), saved_at: new Date().toISOString() });
      save(l.slice(0, 40)); render();
    });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && open) { e.stopPropagation(); toggle(false); } }, true);
    document.addEventListener('click', function (e) { if (open && !panel.contains(e.target) && e.target !== btn) toggle(false); });
    window.addEventListener('hashchange', function () { if (open) render(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount();
  setTimeout(mount, 800);   // skins.js may mount its button after us; retry once so ☆ Views sits beside it
})();
