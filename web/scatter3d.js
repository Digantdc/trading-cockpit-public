/* scatter3d.js — every table tab's ✦ Scatter view gets a 3D chip (lane w1-options, 2026-10-23/24; inventory #14).
   Owner rule 2026-10-23: the best view stays PRIMARY and unchanged — the 2D scatter (app.js renderChart, untouched) —
   with one-click chips beside the X / Y selects: 2D • · 3D. In 3D a Z select picks any of the tab's numeric columns,
   the camera has perspective (fov 40, nearest corner drawn ~2× the farthest) and an optional TREND PLANE — the flat
   surface z = a + b·x + c·y that best fits the plotted names (least squares, S3D o.plane) — with its R² in plain words.
   The plane is a trend through the names on screen, not a fair value: a name above it has a higher Z than names with
   the same X and Y usually have, nothing more.
   Labels stay readable on dense tabs (500+ names): every name is labelled only when 25 or fewer are plotted; otherwise
   only the SELECTED name (click a point; ring + its line to the plane), your ★ watchlist names (up to 12), the two
   highest and two lowest on Z, and the two farthest above and below the plane. Hover still names any point.
   Hook-in, zero app.js edits: wraps the classic-script global renderChart (app.js calls it by name on every scatter
   paint), so the 3D view redraws — and the chips re-attach — on every filter / tab / axis change.
   Remembered per tab: 2D/3D (CVW.pref 'scatter.<tab>'), Z column (localStorage 'sc3d.z.<tab>') and the selected name
   (memory). One switch for the plane ('sc3d.plane', default on). Gate: CVW's ship switch.
   BEST ANGLE (lane p3-best-angle 2026-10-24): 3D opens at the angle S3D picks for the names on screen; "↺ Best angle"
   (CVW.bestChipHtml) sits after the Trend plane chip — on while the chart is at that angle, one click turns it back.
   A rotation the reader made is kept only for the SAME chart (same tab and X / Y / Z columns — a filter or the plane
   switch keeps it); another tab or column opens at its own best angle.
   Globals used from app.js: state, numericCols, sectorColor, fmtNum, dispSym, cssVar, render, MY_WL (★ set). */
(function () {
  'use strict';
  function shipOn() {
    const C = window.CVW;
    if (!C || typeof C.live !== 'function' || typeof C.chipsHtml !== 'function') return false;
    const v = C.live();
    if (typeof v === 'boolean') return v;           // the ship switch
    return C.PUBLIC_ON === true || /^(127\.0\.0\.1|localhost)$/.test(location.hostname);   // the rule it documents
  }
  if (!shipOn()) return;

  const ALL_LABELS = 25, STARS = 12;
  const fin = v => typeof v === 'number' && isFinite(v);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ls = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { /* memory only */ } return null; };
  const ST = { plane: ls('sc3d.plane') !== '0', z: {}, cam: {}, sel: {}, h: null, tab: null, sig: null, last: null, pts: null, ax: null, hov: null };
  /* camera policy: ST.cam[tab] = {sig: tab|x|y|z, c} only when the reader moved the angle (else it reopens at its best) */
  function camSave() {
    if (!ST.h || !ST.tab) return;
    try {
      const c = ST.h.camera(), moved = ST.h.current() !== 'best' || c.zoom !== 1;
      if (moved) ST.cam[ST.tab] = { sig: ST.sig, c }; else if (ST.cam[ST.tab] && ST.cam[ST.tab].sig === ST.sig) delete ST.cam[ST.tab];
    } catch (e) { /* no angle */ }
  }
  const camFor = (tab, sig) => (ST.cam[tab] && ST.cam[tab].sig === sig ? ST.cam[tab].c : undefined);
  function bestSync(cur) {
    const b = document.querySelector('.sc3-ctl [data-sc3-best]'); if (!b) return;
    const on = cur === 'best'; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on);
  }
  const num = v => (!fin(v) ? '—' : typeof fmtNum === 'function'
    ? fmtNum(v, Number.isInteger(v) || Math.abs(v) >= 100 ? 0 : Math.abs(v) >= 10 ? 1 : 2) : String(+v.toFixed(2)));
  const mode = tab => (CVW.pref('scatter.' + tab) === '3d' ? '3d' : '2d');
  const starred = sym => { try { return typeof MY_WL !== 'undefined' && MY_WL && MY_WL.has(sym); } catch (e) { return false; } };

  function ui() {
    const wrap = document.getElementById('chart-scatter'), cv = document.getElementById('chart-canvas');
    const ctl = wrap && wrap.querySelector('.chart-controls');
    if (!wrap || !cv || !ctl) return null;
    let bar = ctl.querySelector('.sc3-ctl');
    if (!bar) {
      bar = document.createElement('span'); bar.className = 'sc3-ctl';
      const hint = document.getElementById('chart-hint');
      if (hint && hint.parentElement === ctl) ctl.insertBefore(bar, hint); else ctl.appendChild(bar);
    }
    let box = document.getElementById('sc3-box');
    if (!box) {
      box = document.createElement('div'); box.id = 'sc3-box'; box.className = 'sc3-box'; box.hidden = true;
      cv.insertAdjacentElement('afterend', box);
      wireBox(box);
    }
    let note = document.getElementById('sc3-note');
    if (!note) { note = document.createElement('div'); note.id = 'sc3-note'; note.className = 'sc3-note'; note.hidden = true; box.insertAdjacentElement('afterend', note); }
    return { wrap, cv, ctl, bar, box, note };
  }
  function drop(U) {
    if (ST.h) {
      camSave();
      try { ST.h.destroy(); } catch (e) { /* gone */ }
      ST.h = null;
    }
    ST.pts = null;
    if (U) { U.box.hidden = true; U.note.hidden = true; U.box.innerHTML = ''; U.cv.style.display = ''; }
  }
  function zKey(tab, cols, sel) {
    const saved = ST.z[tab] || ls('sc3d.z.' + tab);
    if (saved && cols.some(c => c.key === saved) && saved !== sel.x && saved !== sel.y) return saved;
    // default height: the tab's first own metric — skip the shared level columns every tab starts with (price, cap, weights, ranks)
    const LEVEL = /^(m_)?(close|mcap|ff_wt|ff_wt_sec)$|^(sym_)?rank$/;
    const c = cols.find(c => c.key !== sel.x && c.key !== sel.y && !LEVEL.test(c.key)) || cols.find(c => c.key !== sel.x && c.key !== sel.y);
    return c ? c.key : null;
  }

  function after(tabCfg, rows) {
    const U = ui(); if (!U) return;
    const tab = state.tab, sel = state.chart && state.chart[tab];
    const cols = typeof numericCols === 'function' ? numericCols(tabCfg) : [];
    ST.last = { tabCfg, rows };
    if (!sel || cols.length < 3) { U.bar.innerHTML = ''; drop(U); return; }   // a third metric is needed for 3D
    const cur = mode(tab), zk = zKey(tab, cols, sel);
    let html = CVW.chipsHtml([{ key: '2d', label: '2D', tip: 'the flat scatter: two metrics, nothing hidden' },
      { key: '3d', label: '3D', tip: 'add a third metric as height — drag to rotate' }], cur, '2d', 'data-sc3-k');
    if (cur === '3d') {
      html += `<label class="sc3-z">Z&nbsp;<select data-sc3-z>${cols.filter(c => c.key !== sel.x && c.key !== sel.y)
        .map(c => `<option value="${esc(c.key)}"${c.key === zk ? ' selected' : ''}>${esc(c.label)}</option>`).join('')}</select></label>` +
        `<button type="button" class="cvw-chip sc3-pl${ST.plane ? ' on' : ''}" data-sc3-plane aria-pressed="${ST.plane}" ` +
        `title="A flat surface fitted through the names on screen: the Z they usually have for a given X and Y (a trend, not a fair value)">Trend plane</button>` +
        (CVW.bestChipHtml ? CVW.bestChipHtml(false, 'data-sc3-best') : '');
    }
    U.bar.innerHTML = html;
    if (cur !== '3d' || !zk || !window.S3D || !window.S3D.scatter) { drop(U); return; }

    const col = k => tabCfg.columns.find(c => c.key === k) || { key: k, label: k };
    const X = col(sel.x), Y = col(sel.y), Z = col(zk);
    const sigCol = tabCfg.columns.find(c => c.key === tabCfg.signalField);
    const bull = cssVar('--bull') || '#1a7f37', bear = cssVar('--bear') || '#c62828';
    const pts = [];
    for (const r of rows || []) {
      const x = r[sel.x], y = r[sel.y], z = r[zk];
      if (!fin(x) || !fin(y) || !fin(z)) continue;
      const dir = sigCol && sigCol.cellClass ? sigCol.cellClass(r[tabCfg.signalField], r) : '';
      const sym = String(r.symbol || '');
      pts.push({ x, y, z, label: '', self: false, sym, short: typeof dispSym === 'function' ? dispSym(sym) : sym, r,
        star: starred(sym), c: dir === 'bull' ? bull : dir === 'bear' ? bear : sectorColor(r.sector) });
    }
    /* big tabs: draw at most CAP names so rotation keeps up with the pointer (16k names cost ~60 ms a frame — audit
       2026-10-24). Kept always: ★ names, the selected name, the 25 highest and 25 lowest on Z; the rest an even sample. */
    const CAP = 4000, nHave = pts.length;
    if (pts.length > CAP) {
      const keep = new Set(pts.filter(p => p.star || p.sym === ST.sel[tab]));
      const byZ = pts.slice().sort((p, q) => p.z - q.z);
      byZ.slice(0, 25).concat(byZ.slice(-25)).forEach(p => keep.add(p));
      const rest = pts.filter(p => !keep.has(p)), room = Math.max(0, CAP - keep.size), step = rest.length / Math.max(1, room);
      const out = [...keep];
      for (let i = 0; i < room && Math.floor(i * step) < rest.length; i++) out.push(rest[Math.floor(i * step)]);
      pts.length = 0; out.forEach(p => pts.push(p));
    }
    const sig = [tab, sel.x, sel.y, zk].join('|');
    drop(null);                              // saves the angle of the chart on screen (only if the reader moved it)
    const keepCam = camFor(tab, sig);
    ST.tab = tab; ST.sig = sig;
    U.cv.style.display = 'none'; U.box.hidden = false; U.box.innerHTML = '';
    const hint = document.getElementById('chart-hint');
    if (!pts.length) {
      U.box.innerHTML = `<p class="sc3-empty">No name has all three of ${esc(X.label)}, ${esc(Y.label)} and ${esc(Z.label)} with the current filters.</p>`;
      U.note.hidden = true; if (hint) hint.textContent = '';
      return;
    }
    const narrow = (U.wrap.clientWidth || 800) < 560;
    const h = window.S3D.scatter(U.box, {
      pts, xLabel: X.label, yLabel: Y.label, zLabel: Z.label, xFmt: num, yFmt: num, zFmt: num,
      color: p => p.c, fov: 40, plane: ST.plane && pts.length >= 5, residuals: 'self', shadows: pts.length <= 400,
      bar: false, height: narrow ? 360 : 470, aspect: narrow ? [1, 1, 0.8] : [1.35, 1, 0.8], camera: keepCam,
      onView: cur => { if (cur === 'best' && ST.cam[tab] && ST.cam[tab].sig === sig) delete ST.cam[tab]; bestSync(cur); },
      tip: d => {
        const p = d.p || {}, r = p.r || {};
        ST.hov = d.p || null;
        const vs = fin(d.zhat) ? `<br>vs trend plane: <b>${d.z - d.zhat >= 0 ? '+' : '−'}${num(Math.abs(d.z - d.zhat))}</b> (plane ${num(d.zhat)})` : '';
        return `<b>${p.star ? '★ ' : ''}${esc(p.short || '')}</b>${r.name ? ' ' + esc(String(r.name).slice(0, 32)) : ''}<br>${esc(X.label)}: ${num(d.x)}<br>` +
          `${esc(Y.label)}: ${num(d.y)}<br>${esc(Z.label)}: <b>${num(d.z)}</b>${vs}<br><i>click to ${p.self ? 'clear' : 'select'}</i>`;
      },
    });
    ST.h = h; ST.pts = pts; ST.ax = { X, Y, Z }; bestSync(h.current());
    if (hint) hint.textContent = `${nHave} of ${(rows || []).length} names have all three · height = ${Z.label}`
      + (nHave > pts.length ? ` · drawing an even sample of ${pts.length.toLocaleString()} (★, selected and Z extremes always kept)` : '');
    relabel();
  }

  /* which names carry a label, and the note under the chart — re-run on a selection click without rebuilding the chart */
  function residOf(pl) { return p => p.z - (pl.a + pl.b * p.x + pl.c * p.y); }
  function relabel() {
    const U = ui(), h = ST.h, pts = ST.pts; if (!U || !h || !pts) return;
    const { X, Y, Z } = ST.ax, tab = ST.tab;
    const pl = ST.plane && h.plane ? h.plane() : null, res = pl ? residOf(pl) : null;
    const want = ST.sel[tab];
    pts.forEach(p => { p.label = ''; p.self = !!want && p.sym === want; });
    const tag = p => { if (!p.label) p.label = (p.star ? '★' : '') + p.short; };
    const picks = { hi: [], lo: [], up: [], dn: [], stars: 0 };
    if (pts.length <= ALL_LABELS) pts.forEach(tag);
    else {
      pts.filter(p => p.star).slice(0, STARS).forEach(p => { tag(p); picks.stars++; });
      const byZ = pts.slice().sort((a, b) => b.z - a.z);
      // a tie at the top or bottom (a rank column capped at 100) makes "the highest two" arbitrary: count them instead
      const zMax = byZ[0].z, zMin = byZ[byZ.length - 1].z;
      picks.tieHi = byZ.filter(p => p.z === zMax).length; picks.tieLo = byZ.filter(p => p.z === zMin).length;
      picks.hi = picks.tieHi > 2 ? [] : byZ.slice(0, 2); picks.lo = picks.tieLo > 2 ? [] : byZ.slice(-2).reverse();
      picks.zMax = zMax; picks.zMin = zMin;
      if (res) {
        const byR = pts.slice().sort((a, b) => res(b) - res(a));
        picks.up = byR.slice(0, 2).filter(p => res(p) > 0); picks.dn = byR.slice(-2).reverse().filter(p => res(p) < 0);
      }
      [].concat(picks.hi, picks.lo, picks.up, picks.dn).forEach(tag);
    }
    const me = pts.find(p => p.self);
    if (me) tag(me); else if (want) ST.sel[tab] = null;   // the selected name left the filtered rows
    try { h.redraw(); } catch (e) { /* the next paint draws it */ }
    U.note.hidden = false;
    U.note.innerHTML = `<p>${planeLine(pl, X, Y, Z, pts)}</p>` + labelLine(picks, me, res, X, Y, Z, pts.length);
  }
  const nm = p => esc((p.star ? '★' : '') + p.short);
  function labelLine(pk, me, res, X, Y, Z, n) {
    const out = [];
    if (me) {
      const g = res ? res(me) : null;
      out.push(`<b>${nm(me)}</b>: ${esc(Z.label)} ${num(me.z)}` + (fin(g)
        ? ` — <b>${num(Math.abs(g))} ${g >= 0 ? 'above' : 'below'}</b> the trend plane, which puts names with its ${esc(X.label)} (${num(me.x)}) and ` +
          `${esc(Y.label)} (${num(me.y)}) at ${num(me.z - g)}: a gap to the trend of the names on screen, not a fair value.`
        : '.') + ` <button type="button" class="sc3-clr" data-sc3-clear>clear</button>`);
    }
    if (n > ALL_LABELS) {
      const list = a => a.map(p => `${nm(p)} ${num(p.z)}`).join(', ');
      const gap = a => a.map(p => `${nm(p)} ${res(p) >= 0 ? '+' : '−'}${num(Math.abs(res(p)))}`).join(', ');
      const bits = [pk.hi.length ? `highest ${esc(Z.label)} ${list(pk.hi)}` : `${pk.tieHi} tie at the highest ${esc(Z.label)} (${num(pk.zMax)})`,
        pk.lo.length ? `lowest ${list(pk.lo)}` : `${pk.tieLo} tie at the lowest (${num(pk.zMin)})`];
      if (pk.up.length) bits.push(`farthest above the plane ${gap(pk.up)}`);
      if (pk.dn.length) bits.push(`below ${gap(pk.dn)}`);
      if (pk.stars) bits.push(`${pk.stars} ★ watchlist name${pk.stars > 1 ? 's' : ''}`);
      out.push(`Labelled (${n} names, so only these): ${bits.join(' · ')}.${me ? '' : ' Click any point to select it.'}`);
    } else if (!me) out.push('Click any point to select it and see its gap to the plane.');
    return out.map(s => `<p>${s}</p>`).join('');
  }

  /* a step size in plain units: 3 significant figures, so a tiny effect (0.003) or a huge one (1,240) both read */
  const sig = v => {
    if (!fin(v)) return '—';
    const a = Math.abs(v), s = v < 0 ? '−' : '+';
    return s + (a === 0 ? '0' : a >= 1000 ? Math.round(a).toLocaleString('en-US') : a >= 100 ? a.toFixed(0) : a >= 10 ? a.toFixed(1) : a >= 1 ? a.toFixed(2) : a.toPrecision(2));
  };
  const sd = (pts, k) => {
    const n = pts.length; if (n < 2) return null;
    let m = 0; for (const p of pts) m += p[k]; m /= n;
    let s = 0; for (const p of pts) s += (p[k] - m) * (p[k] - m);
    return Math.sqrt(s / (n - 1));
  };
  function planeLine(pl, X, Y, Z, pts) {
    if (!ST.plane) return 'Trend plane off — the chip above turns it on.';
    if (!pl) return 'Too few names (or no spread) to fit a trend plane — it needs 5.';
    const r2 = Math.max(0, Math.min(1, pl.r2 || 0)), p = Math.round(r2 * 100);
    const read = r2 >= 0.5 ? 'a strong link' : r2 >= 0.2 ? 'a moderate link' : r2 >= 0.05 ? 'a weak link' : 'almost no straight-line link';
    const out = pl.nAll > pl.n ? `; ${pl.nAll - pl.n} far-off name${pl.nAll - pl.n > 1 ? 's' : ''} left out of the fit` : '';
    // slopes in "per one typical step" (1 SD = the usual spread of that metric): raw slopes on a $ market-cap column read 0.00
    const sx = sd(pts, 'x'), sy = sd(pts, 'y');
    const eff = (lab, s, b, first) => (fin(s) && s > 0 && fin(b) ? `${first ? '' : 'in '}${esc(lab)} (${num(s)}) moves ${first ? esc(Z.label) + ' ' : ''}<b>${sig(b * s)}</b>` : '');
    const steps = [eff(X.label, sx, pl.b, true), eff(Y.label, sy, pl.c, false)].filter(Boolean).join('; ');
    const eq = `${Z.label} = ${pl.a.toPrecision(3)} ${pl.b < 0 ? '−' : '+'} ${Math.abs(pl.b).toPrecision(3)}×${X.label} ${pl.c < 0 ? '−' : '+'} ${Math.abs(pl.c).toPrecision(3)}×${Y.label}`;
    return `<b>Trend plane R² ${r2.toFixed(2)}</b> — ${esc(X.label)} and ${esc(Y.label)} together explain ${p}% of the spread in ` +
      `${esc(Z.label)} across ${pl.n} names (${read}${out}).` +
      (steps ? ` On the plane, one typical step (1 standard deviation) up in ${steps}, the other held fixed.` : '') +
      ` <span class="sc3-eq" title="${esc(eq)}">equation</span>`;
  }

  /* ═══ events ═══ */
  function wireBox(box) {   // once per box: a click (not a drag) on a point selects it; a double-click stays "reset view"
    let down = null, timer = 0;
    box.addEventListener('pointerdown', e => { down = { x: e.clientX, y: e.clientY }; });
    box.addEventListener('click', e => {
      const cv = e.target && e.target.tagName === 'CANVAS' ? e.target : null;
      if (!cv || !ST.h || (down && Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4)) return;
      ST.hov = null;
      try {   // a tap on a touch screen never hovered: ask the chart what is under the finger
        cv.dispatchEvent(new PointerEvent('pointermove', { clientX: e.clientX, clientY: e.clientY, bubbles: true, pointerType: 'mouse' }));
      } catch (err) { /* old browser: hover already ran */ }
      const tip = box.querySelector('.s3d-tip'), p = ST.hov;
      if (!p || !tip || tip.style.display === 'none') return;
      clearTimeout(timer);
      timer = setTimeout(() => { ST.sel[ST.tab] = ST.sel[ST.tab] === p.sym ? null : p.sym; tip.style.display = 'none'; relabel(); }, 240);
    });
    box.addEventListener('dblclick', () => clearTimeout(timer));
  }
  document.addEventListener('click', e => {
    const t = e.target && e.target.closest ? e.target : null; if (!t) return;
    const k = t.closest('[data-sc3-k]');
    if (k && k.closest('.sc3-ctl')) {
      if (k.dataset.sc3K === mode(state.tab)) return;
      CVW.pref('scatter.' + state.tab, k.dataset.sc3K);
      redraw(); return;
    }
    if (t.closest('[data-sc3-plane]')) { ST.plane = !ST.plane; ls('sc3d.plane', ST.plane ? '1' : '0'); redraw(); return; }
    if (t.closest('[data-sc3-best]')) { if (ST.h) ST.h.view('best'); return; }
    if (t.closest('[data-sc3-clear]')) { ST.sel[state.tab] = null; relabel(); }
  });
  document.addEventListener('change', e => {
    const s = e.target; if (!s || !s.matches || !s.matches('[data-sc3-z]')) return;
    ST.z[state.tab] = s.value; ls('sc3d.z.' + state.tab, s.value); redraw();
  });
  function redraw() {
    // a 2D ⇄ 3D flip repaints through app.js (the 2D canvas sizes itself from a visible parent); a Z / plane change only
    // needs the 3D view again
    if (ST.last && mode(state.tab) === '3d' && document.getElementById('chart-canvas').style.display === 'none') {
      try { after(ST.last.tabCfg, ST.last.rows); return; } catch (err) { console.error('scatter3d', err); }
    }
    if (mode(state.tab) === '2d') drop(ui());
    if (typeof render === 'function') render();
  }

  function hook() {
    const orig = window.renderChart;
    if (typeof orig !== 'function') return false;
    if (orig._sc3) return true;
    const w = function (tabCfg, rows) {
      const out = orig.apply(this, arguments);
      try { after(tabCfg, rows); } catch (e) { console.error('scatter3d · after', e); }
      return out;
    };
    w._sc3 = orig;
    window.renderChart = w;
    return true;
  }
  const CSS = `
.sc3-ctl{display:inline-flex;align-items:center;gap:8px;flex-wrap:nowrap;min-width:0}
.sc3-ctl .sc3-z{font-size:12.5px;font-weight:600;color:var(--muted)}
.sc3-ctl .sc3-z select{max-width:150px}
.sc3-ctl .sc3-pl,.sc3-ctl .cvw-best{font-size:11px;line-height:1.5}
.sc3-box{position:relative;min-width:0}
.sc3-note{margin:6px 0 0;font-size:12px;line-height:1.45;color:var(--muted)}
.sc3-note p{margin:0 0 3px}
.sc3-note b{color:var(--text);font-variant-numeric:tabular-nums}
.sc3-eq{border-bottom:1px dotted var(--muted);cursor:help}
.sc3-clr{font:inherit;font-size:11px;padding:0 7px;border:1px solid var(--border);border-radius:9px;background:var(--panel);color:var(--muted);cursor:pointer}
.sc3-clr:hover{color:var(--text)}
.sc3-empty{margin:0;padding:40px 8px;text-align:center;font-size:12.5px;color:var(--muted)}
@media (max-width:760px){.sc3-ctl{flex-wrap:wrap}.sc3-ctl .sc3-z select{max-width:120px}}`;
  function css() {
    if (document.getElementById('sc3-css')) return;
    const s = document.createElement('style'); s.id = 'sc3-css'; s.textContent = CSS; document.head.appendChild(s);
  }
  function boot() {
    css();
    if (!hook()) { window.addEventListener('load', hook, { once: true }); return; }
    try {   // the scatter may already be on screen: attach once
      const sc = document.getElementById('chart-scatter');
      if (sc && sc.style.display !== 'none' && typeof render === 'function') render();
    } catch (e) { /* next paint attaches */ }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();

  window.SCATTER3D = { state: ST, after, relabel, live: () => !!ST.h, handle: () => ST.h };
})();
