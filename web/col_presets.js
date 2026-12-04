/* col_presets.js — per-sleeve column presets beside ⚙ Columns (2026-10-16, assessment Wave G2). Hook-in, zero
   app.js edits. The Markets Performance face opens with 31 columns; the owner's sleeves are value 70 % / momentum
   swing 25 % / options 5 %, so two presets cut each face to the ~12 columns that sleeve reads, and Default restores
   the tab's own defaults. Storage is app.js's own: localStorage 'dash-cols-<tab>' = hidden keys, mirrored in
   state.hiddenCols[tab]. Identity (sticky) columns are never hidden. Applies per FACE: keys of other faces of the
   same tab are left as they were. */
(function () {
  if (window.__colPresetsInstalled) return;
  window.__colPresetsInstalled = true;
  var SWING = ['mcap', 'mom_score', 'mom_sec', 'rs_mkt', 'rs_sec', 'accel', 'r_1w', 'r_2w', 'r_1m', 'r_3m',
               'rng52w_pos', 'vs50d', 'from_52w_high', 'atr_pct', 'days_to_earnings', 'si_decile',
               'q_score', 'v_score', 'g_score', 'beta_1y', 'vdict', 'hurdle', 'req_cagr', 'roic_spread',
               'iv30', 'iv_pctile', 'vrp', 'exp_move', 'edge', 'strategy', 'setup'];
  var VALUE = ['mcap', 'v_score', 'q_score', 'g_score', 'f_score', 'fcf_yield', 'fcf_conv', 'ret_val', 'nd_ebitda', 'shy',
               'rev_g', 'op_margin', 'eps_g', 'fwd_pe', 'pe', 'peg', 'ebit_ev', 'ev_s', 'beta_1y',
               'vdict', 'roic_spread', 'implied_x', 'ev_ebitda_now', 'req_cagr', 'hurdle', 'implied_g', 'wacc', 'accruals', 'fdep',
               'pb', 'ptbv', 'floor_pct', 'ey', 'tier',
               'r_3m', 'r_6m', 'r_1y', 'rng52w_pos', 'from_52w_high', 'days_to_earnings', 'si_decile'];
  var PRESETS = { swing: SWING, value: VALUE };
  var MIN_COLS = 5;
  function g(name) { try { return (0, eval)(name); } catch (e) { return undefined; } }   // app.js top-level const/function
  function colsFor(tab) {
    var TABS = g('TABS'); var cfg = TABS && TABS[tab];
    try { return (cfg && (cfg._ownColsFn ? cfg._ownColsFn() : cfg.columns)) || []; } catch (e) { return []; }
  }
  function hiddenKey(tab) { return 'dash-cols-' + tab; }
  function currentHidden(tab) {
    var st = g('state');
    if (st && st.hiddenCols && st.hiddenCols[tab]) return new Set(st.hiddenCols[tab]);
    try { var v = JSON.parse(localStorage.getItem(hiddenKey(tab)) || 'null'); return new Set(Array.isArray(v) ? v : []); } catch (e) { return new Set(); }
  }
  function targetHidden(tab, preset) {
    var cols = colsFor(tab).filter(function (c) { return c && c.key; });
    var keep = new Set(PRESETS[preset] || []);
    var faceKeys = new Set(cols.map(function (c) { return c.key; }));
    var kept = cols.filter(function (c) { return !c.identity && keep.has(c.key); }).length;
    if (kept < MIN_COLS) return null;
    var out = new Set();
    currentHidden(tab).forEach(function (k) { if (!faceKeys.has(k)) out.add(k); });       // other faces: untouched
    cols.forEach(function (c) { if (!c.identity && !keep.has(c.key)) out.add(c.key); });
    return out;
  }
  function apply(preset) {
    var st = g('state'), render = g('render'); if (!st || typeof render !== 'function') return;
    var tab = st.tab;
    if (preset === 'default') {
      try { localStorage.removeItem(hiddenKey(tab)); } catch (e) { /* ignore */ }
      if (st.hiddenCols) delete st.hiddenCols[tab];
      render(); mark(); return;
    }
    var hidden = targetHidden(tab, preset);
    if (!hidden) { flash('No ' + preset + ' columns on this face — try another face'); return; }
    st.hiddenCols = st.hiddenCols || {}; st.hiddenCols[tab] = hidden;
    try { localStorage.setItem(hiddenKey(tab), JSON.stringify(Array.from(hidden))); } catch (e) { /* ignore */ }
    render(); mark();
  }
  var box, note, noteTimer;
  function flash(msg) {
    if (!note) { note = document.createElement('span'); note.className = 'col-presets-note'; box.appendChild(note); }
    note.textContent = msg; clearTimeout(noteTimer); noteTimer = setTimeout(function () { note.textContent = ''; }, 2600);
  }
  function sameSet(a, b) { if (!a || !b || a.size !== b.size) return false; var ok = true; a.forEach(function (k) { if (!b.has(k)) ok = false; }); return ok; }
  function mark() {
    var st = g('state'); if (!st || !box) return;
    var cur = currentHidden(st.tab);
    box.querySelectorAll('button[data-preset]').forEach(function (b) {
      var p = b.dataset.preset, on = false;
      if (p === 'default') { try { on = localStorage.getItem(hiddenKey(st.tab)) == null; } catch (e) { on = false; } }
      else { var t = targetHidden(st.tab, p); on = !!t && sameSet(t, cur); }
      b.classList.toggle('on', on);
    });
  }
  function syncVisibility(fc) {
    var hidden = fc.hidden || fc.classList.contains('hidden') || getComputedStyle(fc).display === 'none';
    box.hidden = hidden;
  }
  function mount() {
    var fc = document.getElementById('f-cols');
    if (!fc || document.getElementById('col-presets')) return;
    box = document.createElement('span'); box.id = 'col-presets'; box.className = 'col-presets'; box.setAttribute('role', 'group');
    box.setAttribute('aria-label', 'Column presets');
    box.innerHTML = '<button type="button" data-preset="swing" title="Momentum-swing sleeve: the ~12 columns a 1–2 week entry reads (RS, Accel, returns, Own 1M, ATR, earnings, SI decile)">Swing</button>' +
      '<button type="button" data-preset="value" title="Value sleeve: quality, cash yield, leverage, the reverse-DCF read and long-horizon context">Value</button>' +
      '<button type="button" data-preset="default" title="This tab’s default columns (clears your saved column choice for it)">Default</button>';
    fc.parentNode.insertBefore(box, fc.nextSibling);
    box.addEventListener('click', function (e) { var b = e.target.closest('button[data-preset]'); if (b) apply(b.dataset.preset); });
    new MutationObserver(function () { syncVisibility(fc); }).observe(fc, { attributes: true, attributeFilter: ['hidden', 'class', 'style'] });
    window.addEventListener('hashchange', function () { setTimeout(function () { syncVisibility(fc); mark(); }, 50); });
    syncVisibility(fc); mark();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount();
  setTimeout(mount, 1000);
})();
