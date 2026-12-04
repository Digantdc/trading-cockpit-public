/* cvw_macro.js — secondary chart views for Macro, Markets and Home (lane w1-macro, 2026-10-23/24). Hook-in module: it
   wraps page globals and edits no shared file. Owner rule (2026-10-23): the best view stays PRIMARY and unchanged; other
   views are one-click chips on ONE line, the primary chip first and marked, the choice remembered per chart (CVW.pref).
   Engine = CVW (chart_views.js) + S3D (surface3d.js); this file only shapes grids, writes the reads and mounts them.

   Ship switch: nothing here runs unless CVW's switch is on (PUBLIC_ON, or localhost). CVW.live is defined twice in
   chart_views.js (the second, "renderers alive", wins), so gate() mirrors the switch rule itself. On the public site the
   page is byte-for-byte what it was: no wrapper is installed.

   A view is offered only when it shows something the primary does not; 3D only where both floor axes are ORDERED
   (time, maturity, window length) — a surface between "Energy" and "Utilities" invents a slope that does not exist.
   Every secondary view opens with a one-line read in plain English with the numbers behind it.

   Charts (inventory state/LAB3D_INVENTORY.md):
     #3  Macro ▸ Risk gauges ▸ Instruments — NEW US Treasury yield-curve panel (MacroInsights.register('gauges','board')
         wraps the generic page). Primary Curves (today vs 1 and 3 months ago, today's yields printed); Heat map
         (maturity × session, change in bp since the window start); 3D (maturity × session, level).
     #4  Macro ▸ Countries, Macro family (wraps rotCountryHtml). Primary = the table; Curves (one line per country)
         · Heat map (country × maturity). No 3D: the country axis is a list, and gappy curves broke the surface.
     #16 Markets ▸ sector leaderboard (wraps TABS.rotation.customTop). Primary = the table (already shaded per column, so
         a heat map would repeat it); Curves (return against window length, the whole market dashed).
     #17 Macro ▸ FX ▸ Currency board (wraps fxBoardHtml). Primary = the board; Heat map (currency × window, each window
         coloured on its own scale) · Curves (S$, ₹, US$ and the extremes labelled).
     #15 Home ▸ Where money is rotating (wraps h2Heat). Primary = the heat table; Curves for one market picked in the row.
     #1  Macro ▸ Seasonality ▸ Year path + Summary card (wraps SeasonalityFace.draw.path). Primary = the typical path;
         Heat map (year × week, return so far) · 3D. No Curves: the Seasonals page is that view.
     #6  Seasonality ▸ Calendar (wraps SeasonalityFace.pages.calendar). Primary = the matrix; Curves (each month's
         10-year average, year by year — is the pattern fading?). No 3D: that surface was jagged noise.
     #12 Seasonality matrices: Months (wraps pages.months; months / quarters, not halves) → Curves (one line per index
         through the year, the median index dashed); From today (wraps pages.path) → Curves (median return against
         horizon); US presidential cycle (wraps pages.halves) → Curves (median path through the year per term year,
         this year so far on top).
   Re-attach: every wrapper inserts a slot (data-cvwm) into the HTML it returns; a microtask after the call mounts it, so
   every repaint gets fresh chips with the remembered view. Charts redraw on width / theme / skin via CVW.
   Exposes window.CVWM = {version, mounted(), rescan(), peek()} for QA only. */
(function () {
  'use strict';
  if (window.CVWM) return;
  const C = window.CVW;
  if (!C || typeof C.mount !== 'function') return;
  /* The ship switch. CVW.live() answers a renderer count in this build, so a non-boolean falls back to the same rule. */
  const gate = () => {
    try { const v = C.live(); if (typeof v === 'boolean') return v; } catch (e) { /* fall through */ }
    return C.PUBLIC_ON === true || /^(127\.0\.0\.1|localhost)$/.test(location.hostname);
  };
  if (!gate()) return;

  const NS = 'http://www.w3.org/2000/svg';
  const MINUS = '−';
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const MONL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const fin = v => typeof v === 'number' && isFinite(v);
  const E = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const sg = (v, d) => (fin(v) ? (v > 0 ? '+' : v < 0 ? MINUS : '') + Math.abs(v).toFixed(d == null ? 1 : d) : '—');
  const pctS = (v, d) => (fin(v) ? sg(v, d) + '%' : '—');
  const yld = v => (fin(v) ? v.toFixed(2) + '%' : '—');
  const bp = v => (fin(v) ? sg(v, 0) + ' bp' : '—');                    // v already in basis points
  const mean = a => { const b = a.filter(fin); return b.length ? b.reduce((s, x) => s + x, 0) / b.length : null; };
  const median = a => {
    const b = a.filter(fin).sort((x, y) => x - y), n = b.length;
    return n ? (n % 2 ? b[(n - 1) / 2] : (b[n / 2 - 1] + b[n / 2]) / 2) : null;
  };
  const g = name => { try { return typeof window[name] === 'function' ? window[name] : null; } catch (e) { return null; } };
  const st = () => (typeof state !== 'undefined' ? state : null);           // app.js global (top-level const)
  const warn = (what, e) => { try { console.error('cvw_macro · ' + what, e); } catch (x) { /* no console */ } };
  /* robust symmetric colour range: the q-th percentile of |v|, so one outlier does not wash every other cell out */
  function symRange(vals, q) {
    const a = vals.filter(fin).map(Math.abs).sort((x, y) => x - y);
    if (!a.length) return null;
    const m = a[Math.min(a.length - 1, Math.floor((q || 0.9) * (a.length - 1)))] || a[a.length - 1] || 1;
    return [-m, m];
  }
  function ytdMonths(asOf) {
    const d = asOf ? new Date(String(asOf).slice(0, 10) + 'T00:00:00Z') : new Date();
    if (isNaN(d)) return 6;
    const j = Date.UTC(d.getUTCFullYear(), 0, 1);
    return Math.max(0.25, (d - j) / 86400000 / (365.25 / 12));
  }
  /* the index of the largest / smallest finite value */
  const argBy = (a, better) => { let k = -1; a.forEach((v, i) => { if (fin(v) && (k < 0 || better(v, a[k]))) k = i; }); return k; };
  const argMax = a => argBy(a, (x, y) => x > y), argMin = a => argBy(a, (x, y) => x < y);

  /* ═══ styles (page tokens only, so light / dark / every skin follow) ═══ */
  (function css() {
    if (document.getElementById('cvwm-css')) return;
    const s = document.createElement('style'); s.id = 'cvwm-css';
    s.textContent = `
.cvwm-slot{margin:6px 0 8px;min-width:0;max-width:100%}
.cvwm-slot .cvw-view,.cvwm-se .cvw-view{position:relative;min-width:0}
.cvwm-slot .cvw-view:not([hidden]):not(:empty){margin-bottom:6px}
.cvwm-note,.cvwm-read{margin:2px 0 6px;font-size:12px;line-height:1.5;color:var(--muted);overflow-wrap:anywhere}
.cvwm-note b,.cvwm-read b{color:var(--text);font-weight:600}
.cvwm-plot{position:relative;min-width:0}
.cvwm-sec{margin:12px 0 10px;min-width:0}
.cvwm-sec .cvwm-h{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 10px;margin:0 0 4px}
.cvwm-sec .cvwm-h b{font-size:13px;color:var(--text)}
.cvwm-sec .cvwm-h span{font-size:11.5px;color:var(--muted)}
svg.cvwm-has-hi .cvw-ln:not(.cvwm-hi):not(.cvwm-ref):not(.cvw-hot){opacity:.3}
svg .cvw-ln.cvwm-hi polyline{stroke-width:3px}
svg .cvw-ln.cvwm-ref polyline{stroke-dasharray:5 3;stroke-width:2px}
.cvwm-endlab,.cvwm-val{font:600 10px ui-monospace,SFMono-Regular,"SF Mono",Menlo,monospace;paint-order:stroke;stroke:var(--panel);stroke-width:3px;stroke-linejoin:round;pointer-events:none}
.cvwm-val{font-weight:500;font-size:9.5px}
.cvwm-sel{font:inherit;font-size:11px;padding:1px 4px;border:1px solid var(--border);border-radius:6px;background:var(--panel);color:var(--text);max-width:150px}
.cvwm-lab{font-size:11px;color:var(--muted);white-space:nowrap}
.cvwm-se{height:auto !important}`;
    document.head.appendChild(s);
  })();

  /* ═══ slots: wrappers return HTML with <div data-cvwm="kind">; a microtask after the call mounts every new one ═══ */
  const KINDS = {};
  let mountedN = 0, queued = false;
  function scan() {
    queued = false;
    document.querySelectorAll('[data-cvwm]').forEach(el => {
      if (el._cvwmOn) return;
      el._cvwmOn = true;
      const f = KINDS[el.dataset.cvwm];
      if (!f) return;
      try { f(el); mountedN++; } catch (e) { warn(el.dataset.cvwm, e); }
    });
  }
  function soon() {
    if (queued) return;
    queued = true;
    Promise.resolve().then(scan);
    setTimeout(scan, 80);                      // backstop for a caller that inserts the HTML a tick later
  }
  function wrap(name, mk) {
    const o = g(name);
    if (!o || o._cvwm) return false;
    const w = mk(o);
    w._cvwm = true; w._orig = o;
    window[name] = w;
    return true;
  }
  function insertBefore(html, anchor, slot) {
    if (typeof html !== 'string') return html;
    const i = html.indexOf(anchor);
    if (i < 0) return html;
    soon();
    return html.slice(0, i) + slot + html.slice(i);
  }
  const slotHtml = (kind, attrs) => `<div class="cvwm-slot" data-cvwm="${kind}"${attrs || ''}></div>`;
  /* the one-line read above a chart view; returns the element the chart draws into */
  function withRead(box, html) {
    box.innerHTML = (html ? `<p class="cvwm-read">${html}</p>` : '') + '<div class="cvwm-plot"></div>';
    return box.lastChild;
  }
  const empty = (box, msg) => { box.innerHTML = `<p class="cvw-empty">${E(msg || 'Nothing to draw for this selection.')}</p>`; return null; };

  /* A table (or any element) stays the primary view; chart views take its place while they are chosen. */
  function swapMount(slot, target, cfg) {
    const vis = on => {
      if (target) target.style.display = on ? '' : 'none';
      const ex = slot.querySelector('.cvw-extra');
      if (ex && cfg.extraOnCharts) ex.style.display = on ? 'none' : '';
    };
    const views = [{
      key: 'table', label: cfg.tableLabel || 'Table', tip: cfg.tableTip || 'the table as it was',
      draw: () => { vis(true); return { redraw: () => vis(true) }; },
    }];
    cfg.views.forEach(v => views.push({
      key: v.key, label: v.label, tip: v.tip,
      draw: (box, ctx) => {
        vis(false);
        const h = v.make(box, ctx) || null;
        const out = { redraw() { vis(false); if (h && h.redraw) h.redraw(); }, destroy() { if (h && h.destroy) h.destroy(); } };
        if (h && typeof h.camera === 'function') out.camera = () => h.camera();
        return out;
      },
    }));
    const M = C.mount(slot, { id: cfg.id, primary: 'table', views, extra: cfg.extra });
    if (M && M.current() === 'table') vis(true);
    return M;
  }

  /* Decorate a CVW.curves plot after every repaint (CVW redraws the SVG on each width / theme / skin change).
     o.hi = Set of grid ROW indexes drawn thick and labelled at their right end; o.ref = Set of rows drawn as dashed
     --cvc-orange reference lines; o.name(row) → end label ('' = none); o.colour(row, tokens) → css colour override;
     o.values(row) → strings printed on that line's points (finite points, left to right); o.dim (default true when
     something is highlighted) fades the other lines; o.want = the rows CVW was asked to draw (its opts.lines values). */
  function decorate(el, grid, o) {
    o = o || {};
    const rows = [];                                         // CVW's line k → grid row index (it skips empty rows)
    grid.y.forEach((v, i) => {
      if (o.want && !o.want.some(w => Math.abs(w - v) < 1e-9)) return;
      if ((grid.z[i] || []).some(fin)) rows.push(i);
    });
    const hi = o.hi || new Set(), ref = o.ref || new Set();
    const apply = () => {
      const svg = el.querySelector('svg.cvw-svg');
      if (!svg || svg._cvwm) return;
      svg._cvwm = true;
      const T = C.tokens(el) || {};
      const refCol = T.ref || '#d9701a';
      if (hi.size && o.dim !== false) svg.classList.add('cvwm-has-hi');
      const labs = [];
      svg.querySelectorAll('g.cvw-ln').forEach(gg => {
        const r = rows[+gg.dataset.k];
        if (r == null) return;
        const isRef = ref.has(r), isHi = hi.has(r);
        const col = isRef ? refCol : (o.colour ? o.colour(r, T) : null);
        if (col) {
          gg.querySelectorAll('polyline').forEach(n => n.setAttribute('stroke', col));
          gg.querySelectorAll('circle').forEach(n => n.setAttribute('fill', col));
          const sw = el.querySelector(`.cvw-li[data-k="${gg.dataset.k}"] i`);
          if (sw) sw.style.background = col;
        }
        if (!isRef && !isHi) return;
        gg.classList.add(isRef ? 'cvwm-ref' : 'cvwm-hi');
        gg.parentNode.insertBefore(gg, svg.querySelector('.cvw-ring'));     // on top of the other lines
        const P = [];
        gg.querySelectorAll('polyline,circle').forEach(n => {
          if (n.tagName === 'polyline') String(n.getAttribute('points') || '').trim().split(/\s+/).forEach(p => { const a = p.split(',').map(Number); if (a.length === 2 && fin(a[0]) && fin(a[1])) P.push(a); });
          else if (!n.classList.contains('cvw-meas')) P.push([+n.getAttribute('cx'), +n.getAttribute('cy')]);
        });
        if (!P.length) return;
        const first = gg.querySelector('polyline') || gg.querySelector('circle');
        const c = col || (first.tagName === 'polyline' ? first.getAttribute('stroke') : first.getAttribute('fill'));
        const ink = inkFor(c, T);
        if (o.values) {
          const vs = o.values(r) || [];
          P.forEach((p, j) => { if (vs[j] != null && vs[j] !== '') addText(svg, p[0], p[1] - 8, vs[j], 'cvwm-val', 'middle', ink); });
        }
        const nm = o.name ? o.name(r) : '';
        if (nm) { const last = P[P.length - 1]; labs.push({ x: last[0], y: last[1], t: nm, c: ink }); }
      });
      labs.sort((a, b) => a.y - b.y);
      for (let i = 1; i < labs.length; i++) if (labs[i].y - labs[i - 1].y < 11) labs[i].y = labs[i - 1].y + 11;
      labs.forEach(l => {                                   // right-aligned at the line end; flipped when it would run off the left
        const w = String(l.t).length * 6.2 + 4;
        if (l.x - 5 - w < 2) addText(svg, l.x + 5, l.y - 5, l.t, 'cvwm-endlab', 'start', l.c);
        else addText(svg, l.x - 5, l.y - 5, l.t, 'cvwm-endlab', 'end', l.c);
      });
    };
    apply();
    const mo = new MutationObserver(apply);
    mo.observe(el, { childList: true });
    return mo;
  }
  /* a label in a line's own colour unless that colour is too close to the panel (dark lines on a dark skin): then ink */
  let pc0 = null;
  function inkFor(c, T) {
    try {
      pc0 = pc0 || document.createElement('canvas').getContext('2d');
      pc0.fillStyle = '#010203'; pc0.fillStyle = c || '';
      const v = pc0.fillStyle;
      if (v === '#010203') return T.text || 'var(--text)';
      const m = v[0] === '#' ? [1, 3, 5].map(i => parseInt(v.slice(i, i + 2), 16)) : (v.match(/[\d.]+/g) || []).slice(0, 3).map(Number);
      const L = q => q[0] * 0.299 + q[1] * 0.587 + q[2] * 0.114, P = Array.isArray(T.panel) ? T.panel : [255, 255, 255];
      return Math.abs(L(m) - L(P)) < 85 ? (T.text || 'var(--text)') : c;
    } catch (e) { return c; }
  }
  function addText(svg, x, y, t, cls, anchor, fill) {
    const n = document.createElementNS(NS, 'text');
    n.setAttribute('x', x.toFixed(1)); n.setAttribute('y', y.toFixed(1));
    n.setAttribute('text-anchor', anchor); n.setAttribute('class', cls);
    n.style.fill = fill || 'var(--text)';
    n.textContent = t;
    svg.appendChild(n);
  }
  /* CVW.curves + decorate as one handle */
  function curvesD(el, grid, o, deco) {
    const h = C.curves(el, grid, o);
    const mo = decorate(el, grid, Object.assign({ want: o && o.lines }, deco || {}));
    return { redraw: () => h && h.redraw(), destroy() { mo.disconnect(); if (h) h.destroy(); } };
  }
  /* CVW.heat has one colour scale. Windows of very different length (1 day … 5 years) need one each, as a reader reads a
     table column by column: colour = value ÷ that column's usual size (its 85th-percentile |value|); the numbers in the
     cells and the tips stay the real values (looked up by cell). */
  function colScaled(z, fmt) {
    const nx = Math.max(0, ...z.map(r => r.length)), sc = [];
    for (let j = 0; j < nx; j++) {
      const a = z.map(r => r[j]).filter(fin).map(Math.abs).sort((x, y) => x - y);
      sc[j] = a.length ? (a[Math.min(a.length - 1, Math.floor(0.85 * (a.length - 1)))] || a[a.length - 1] || 1) : 1;
    }
    const raw = new Map();
    const zs = z.map(r => r.map((v, j) => {
      if (!fin(v)) return null;
      let s = v / sc[j];
      while (raw.has(s) && raw.get(s) !== v) s += 1e-9;                   // two cells, one scaled value: keep both
      raw.set(s, v);
      return s;
    }));
    const zFmt = s => (raw.has(s) ? fmt(raw.get(s)) : s < 0 ? 'weaker' : s > 0 ? 'stronger' : 'no change');
    return { zs, zFmt, rawOf: s => (raw.has(s) ? raw.get(s) : null) };
  }

  /* ═════════════ #3 US Treasury yield curve (Macro ▸ Risk gauges ▸ Instruments) ═════════════ */
  const YC = [['US13W', 0.25, '3M'], ['US02Y', 2, '2Y'], ['US05Y', 5, '5Y'], ['US10Y', 10, '10Y'], ['US30Y', 30, '30Y']];
  let ycEnv = null;
  function ycData(env) {
    const s = st();
    const rows = (env && Array.isArray(env.rows) ? env.rows : null) || (s && s.data && s.data.macro && s.data.macro.rows) || [];
    const got = YC.map(([sym, t, lab]) => {
      const r = rows.find(x => x && x.symbol === sym);
      return r && Array.isArray(r.spark) && r.spark.filter(fin).length > 10 ? { sym, t, lab, sp: r.spark, asof: r.asof, stale: !!r.stale, name: r.label } : null;
    }).filter(Boolean);
    if (got.length < 3) return null;
    const n = Math.min(...got.map(q => q.sp.length));
    const ser = got.map(q => q.sp.slice(q.sp.length - n).map(v => (fin(v) ? v : null)));
    const at = (i, back) => { const v = ser[i][n - 1 - back]; return fin(v) ? v : null; };
    return { got, ser, n, at, asof: got.map(q => q.asof).filter(Boolean).sort().pop() || '' };
  }
  /* one line: how far the curve moved in ~3 months and whether it got steeper or flatter */
  function ycRead(Y) {
    const back = Math.min(63, Y.n - 1), when = back >= 63 ? '3 months' : back + ' sessions';
    const ix = lab => Y.got.findIndex(q => q.lab === lab);
    const i10 = ix('10Y'), i2 = ix('2Y');
    const ch = Y.got.map((q, i) => { const a = Y.at(i, 0), b = Y.at(i, back); return fin(a) && fin(b) ? (a - b) * 100 : null; });
    const ok = ch.filter(fin);
    if (!ok.length) return '';
    let move;
    if (ok.every(v => v > 2) || ok.every(v => v < -2)) {
      move = `the whole curve ${ok[0] > 0 ? 'rose' : 'fell'} about <b>${Math.round(Math.abs(mean(ok)))} bp</b> in ${when}`;
    } else {
      move = `in ${when} the ${E(Y.got[0].lab)} moved <b>${bp(ch[0])}</b> and the ${E(Y.got[Y.got.length - 1].lab)} <b>${bp(ch[ch.length - 1])}</b>`;
    }
    if (i10 >= 0 && fin(Y.at(i10, 0)) && fin(Y.at(i10, back))) move += ` (10-year ${yld(Y.at(i10, back))} → <b>${yld(Y.at(i10, 0))}</b>; 1 bp = 0.01 percentage point)`;
    let slope = '';
    if (i10 >= 0 && i2 >= 0) {
      const s0 = Y.at(i10, 0) - Y.at(i2, 0), s1 = Y.at(i10, back) - Y.at(i2, back);
      if (fin(s0) && fin(s1)) {
        const d = s0 - s1;
        const how = Math.abs(d) < 0.05 ? 'its slope barely changed' : d > 0 ? 'it got steeper' : 'it got flatter';
        slope = `; ${how}: 10Y − 2Y <b>${sg(s0, 2)}</b> points vs ${sg(s1, 2)}, ${s0 < 0 ? 'inverted (the 2-year pays more)' : 'the normal shape (longer loans pay more)'}`;
      }
    }
    return `<b>Read:</b> ${move}${slope}.`;
  }
  function ycPanelHtml(env) {
    const Y = ycData(env);
    if (!Y) return '';
    ycEnv = env;
    soon();
    const stale = Y.got.some(q => q.stale) ? ' · one or more maturities are stale' : '';
    return `<section class="cvwm-sec" aria-label="US Treasury yield curve"><div class="cvwm-h"><b>US Treasury yield curve</b>`
      + `<span>yield by maturity · today vs 1 and 3 months ago · last ${Y.n} daily closes to ${E(Y.asof)}${stale}</span></div>`
      + `<p class="cvwm-note">${ycRead(Y)}</p>${slotHtml('ycurve')}</section>`;
  }
  KINDS.ycurve = slot => {
    const Y = ycData(ycEnv);
    if (!Y) { slot.remove(); return; }
    const tens = Y.got.map(q => q.t), labOf = t => (Y.got.find(q => q.t === t) || {}).lab || String(t);
    const backs = []; for (let b = 0; b < Y.n; b++) backs.push(b);
    const lineName = b => (b === 0 ? 'Today' : b === 21 ? '1M ago' : b === 63 ? '3M ago' : b + ' sessions ago');
    const want = [0, 21, 63].filter(b => b < Y.n);
    const curGrid = { x: tens, y: backs, z: backs.map(b => tens.map((_, i) => Y.at(i, b))), xLabel: 'maturity', yLabel: 'when', zLabel: 'yield %', xFmt: labOf, yFmt: lineName, zFmt: yld };
    const days = backs.slice().reverse().map(b => -b);                      // −89 … 0 (today on the right)
    const first = Y.n - 1;
    const dz = Y.got.map((_, i) => days.map(d => { const v = Y.at(i, -d), s = Y.at(i, first); return fin(v) && fin(s) ? (v - s) * 100 : null; }));
    const dayLab = v => (v === 0 ? 'today' : String(v).replace('-', MINUS));
    const ticks = [-84, -63, -42, -21, 0].filter(v => v > -Y.n);
    const tipCurve = d => {
      const i = tens.indexOf(d.x), now = Y.at(i, 0);
      return `<b>${E(labOf(d.x))} · ${E(lineName(d.y))}</b><br>yield <b>${yld(d.z)}</b>` + (d.y !== 0 && fin(now) ? `<br>today ${yld(now)} (${bp((now - d.z) * 100)} since)` : '');
    };
    const i10 = Y.got.findIndex(q => q.lab === '10Y');
    const surfRead = `<b>Read:</b> the floor is maturity × time, the height is the yield; a ridge rising toward today is a rise across the whole curve${i10 >= 0 ? ` (10-year ${yld(Y.at(i10, first))} ${Y.n - 1} sessions ago, <b>${yld(Y.at(i10, 0))}</b> now)` : ''}.`;
    /* the heat's read: the maturity that moved most over the window, and where its move peaked */
    const heatRead = () => {
      const tot = dz.map(r => r[r.length - 1]);
      const k = argBy(tot, (a, b) => Math.abs(a) > Math.abs(b));
      if (k < 0) return '';
      const r = dz[k], pk = tot[k] >= 0 ? argMax(r) : argMin(r);
      const pkTxt = pk >= 0 && pk < r.length - 1 && Math.abs(r[pk]) > Math.abs(tot[k]) + 4
        ? `; it was ${bp(r[pk])} at its extreme ${-days[pk]} sessions ago, so part of the move has reversed` : '';
      return `<b>Read:</b> each row is one maturity's yield change since ${Y.n - 1} sessions ago (green = yield up). The biggest move: the <b>${E(Y.got[k].lab)} ${bp(tot[k])}</b>${pkTxt}.`;
    };
    C.mount(slot, {
      id: 'macro.ycurve', primary: 'curves',
      views: [
        { key: 'curves', label: 'Curves', tip: 'yield by maturity: today vs 1 and 3 months ago',
          draw: box => curvesD(box, curGrid, { lines: want, hScale: 'log', hTicks: tens, hFmt: labOf, height: 250, lineName, tip: tipCurve, labels: false },
            { hi: new Set([0]), dim: false, colour: (r, T) => (r === 0 ? T.accent : null), values: r => (r === 0 ? tens.map((_, i) => yld(Y.at(i, 0))) : null) }) },
        { key: 'heat', label: 'Heat map', tip: 'maturity × session: how far each yield has moved since the start of the window, every daily close',
          draw: box => C.heat(withRead(box, heatRead()), { x: days, y: Y.got.map((_, i) => i), z: dz, diverging: true, xLabel: 'sessions back · 21 ≈ 1 month', yLabel: 'maturity', zLabel: 'bp since ' + (Y.n - 1) + ' sessions ago', xFmt: dayLab, yFmt: i => Y.got[i].lab, zFmt: bp },
            { rowHeight: 24, numbers: false, xTicks: ticks, zRange: symRange([].concat(...dz), 0.98),
              tip: d => `<b>${E(Y.got[d.y].lab)}</b> ${yld(Y.at(d.y, -d.x))} · ${d.x === 0 ? 'today' : (-d.x) + ' sessions ago'}<br>${bp(d.z)} since the window start` }) },
        { key: '3d', label: '3D', tip: 'maturity × session as a surface (yield level) — drag to rotate',
          draw: (box, ctx) => C.surface(withRead(box, surfRead),
            { x: tens, y: days, z: days.map(d => tens.map((_, i) => Y.at(i, -d))), xLabel: 'maturity', yLabel: 'sessions back', zLabel: 'yield %', xFmt: labOf, yFmt: dayLab, zFmt: yld },
            { camera: ctx.camera, xScale: 'log', xTicks: tens, yTicks: ticks, mesh: false }) },
      ],
    });
  };
  function hookGauges() {
    const MI = window.MacroInsights;
    if (!MI || typeof MI.register !== 'function' || MI._cvwmYc) return;
    MI._cvwmYc = true;
    /* the generic Instruments page is the legacy top (regime strip); the panel goes under it, above the instrument table */
    MI.register('gauges', 'board', ctx => {
      const top = ctx.legacy();
      let panel = '';
      try { panel = ycPanelHtml(ctx.env); } catch (e) { warn('yield curve panel', e); }
      return (typeof top === 'string' ? top : '') + panel;
    });
  }

  /* ═════════════ #4 sovereign curves by country (Macro ▸ Countries, Macro family) ═════════════ */
  const CT = [['01Y', 1], ['02Y', 2], ['03Y', 3], ['05Y', 5], ['10Y', 10], ['20Y', 20], ['30Y', 30]];
  function ctryData() {
    const md = (typeof macroData !== 'undefined') ? macroData : null;           // app.js global (let)
    const mk = md && md.markets;
    if (!mk || typeof mk !== 'object') return null;
    const list = Object.keys(mk).map(name => {
      const c = (mk[name] && mk[name].curve) || {};
      const z = CT.map(([k]) => (fin(c[k]) ? c[k] : null));
      return z.filter(fin).length >= 2 ? { name, z, y10: fin(c['10Y']) ? c['10Y'] : null, y2: fin(c['02Y']) ? c['02Y'] : null } : null;
    }).filter(Boolean);
    if (list.length < 2) return null;
    list.sort((a, b) => (fin(a.y10) ? a.y10 : 99) - (fin(b.y10) ? b.y10 : 99));   // low → high 10-year (colour order)
    return { list, asOf: md.as_of || '' };
  }
  function ctryRead(L) {
    const w10 = L.filter(r => fin(r.y10));
    if (w10.length < 2) return '';
    const lo = w10[0], hi = w10[w10.length - 1], us = L.find(r => r.name === 'US');
    const sl = L.filter(r => fin(r.y10) && fin(r.y2)).map(r => ({ n: r.name, s: r.y10 - r.y2 }));
    sl.sort((a, b) => b.s - a.s);
    const inv = sl.filter(x => x.s < 0);
    let txt = `<b>Read:</b> 10-year yields run from <b>${yld(lo.y10)}</b> (${E(lo.name)}) to <b>${yld(hi.y10)}</b> (${E(hi.name)})${us && fin(us.y10) ? `; US ${yld(us.y10)}` : ''}.`;
    if (sl.length >= 2) {
      txt += ` 10Y − 2Y, the slope: steepest ${E(sl[0].n)} <b>${sg(sl[0].s, 2)}</b> pts, flattest ${E(sl[sl.length - 1].n)} ${sg(sl[sl.length - 1].s, 2)}`;
      txt += inv.length ? `; inverted (2-year above 10-year): <b>${inv.map(x => E(x.n)).join(', ')}</b>.` : '; none inverted.';
    }
    return txt;
  }
  KINDS.ctrycurve = slot => {
    const target = slot.nextElementSibling;
    const D = ctryData();
    if (!D) { slot.remove(); return; }
    const s = st(), picked = new Set(((s && s.rotCtrySel) || []).map(String));
    const tens = CT.map(c => c[1]), tl = t => t + 'Y';
    const L = D.list, idx = L.map((_, i) => i);
    const nm = i => (L[i] ? L[i].name : '');
    const grid = { x: tens, y: idx, z: L.map(r => r.z), xLabel: 'maturity', yLabel: 'market (colour = its 10-year, low → high)', zLabel: 'yield %', xFmt: tl, yFmt: nm, zFmt: yld };
    const hi = new Set(idx.filter(i => picked.has(L[i].name)));
    const anyPick = hi.size > 0;
    if (!anyPick) {                                                          // nothing picked: label the US and the two ends
      const us = idx.find(i => L[i].name === 'US');
      const ends = idx.filter(i => fin(L[i].y10));
      [us, ends[0], ends[ends.length - 1]].forEach(i => { if (i != null) hi.add(i); });
    }
    const desc = idx.slice().sort((a, b) => (fin(L[b].y10) ? L[b].y10 : -99) - (fin(L[a].y10) ? L[a].y10 : -99));
    const heatGrid = { x: tens, y: desc.map((_, r) => r), z: desc.map(i => L[i].z), xLabel: 'maturity', yLabel: 'market, highest 10-year first', zLabel: 'yield %', xFmt: tl, yFmt: r => nm(desc[r]), zFmt: yld };
    const tip = d => {
      const r = L[d.y]; if (!r) return '';
      const slope = fin(r.y10) && fin(r.y2) ? `<br>10Y − 2Y ${sg(r.y10 - r.y2, 2)} pts` : '';
      return `<b>${E(r.name)}</b> · ${tl(d.x)} <b>${yld(d.z)}</b>${slope}`;
    };
    const read = ctryRead(L);
    swapMount(slot, target, {
      id: 'ctry.curves', tableLabel: 'Table', tableTip: 'the country table as it was',
      views: [
        { key: 'curves', label: 'Curves', tip: 'one line per country: its government bond yield at each maturity' + (anyPick ? ' — your picked markets highlighted' : ''),
          make: box => curvesD(withRead(box, read), grid, { hScale: 'log', hTicks: tens, hFmt: tl, height: 300, lineName: nm, tip, labels: false }, { hi, name: nm, dim: anyPick }) },
        { key: 'heat', label: 'Heat map', tip: 'country × maturity as coloured cells, highest 10-year first; blank = no bond quoted at that maturity',
          make: box => C.heat(withRead(box, read), heatGrid, { rowHeight: 18, tip: d => tip({ x: d.x, y: desc[d.y], z: d.z }) }) },
      ],
    });
  };

  /* ═════════════ #16 sector leaderboard (Markets) ═════════════ */
  let rotLast = null;
  const SEC_W = [['med_1w', '1W', 5 / 21], ['med_1m', '1M', 1], ['med_3m', '3M', 3], ['med_6m', '6M', 6], ['med_ytd', 'YTD', null], ['med_1y', '1Y', 12]];
  function secData() {
    if (!rotLast) return null;
    const { env, filtered } = rotLast;
    const s = st(), bR = g('boardRows'), lS = g('liveSecs'), lI = g('liveSecsWithIdx'), lR = g('liveSecsRs');
    if (!s || !bR || !lS || !lI || !lR) return null;
    const bRows = bR(env, filtered);
    const secs = lR(lI(lS(bRows), env.sectors), bRows);
    const regions = [...new Set(secs.map(x => x.region))];
    let reg = s.filters && s.filters.sector;
    if (!reg || !regions.includes(reg)) reg = regions.includes('India') ? 'India' : regions[0];
    const rows = secs.filter(x => x.region === reg);
    let total = null;
    try {
      const bT = g('boardTotals'), mOR = typeof marketOfRegion === 'function' ? marketOfRegion : g('marketOfRegion');   // marketOfRegion is a const (not on window)
      const tt = bT && mOR ? bT(bRows, reg, false) : null;
      total = tt && tt.get ? tt.get(mOR(reg)) : null;
    } catch (e) { total = null; }
    const ytdM = ytdMonths(env && env.as_of);
    const wins = SEC_W.map(([k, lab, m]) => ({ k, lab, m: m == null ? ytdM : m }))
      .filter(w => rows.some(r => fin(r[w.k]))).sort((a, b) => a.m - b.m);
    rows.sort((a, b) => (fin(b.med_1m) ? b.med_1m : -1e9) - (fin(a.med_1m) ? a.med_1m : -1e9));
    const lbl = (typeof REGION_LABELS !== 'undefined' && REGION_LABELS[reg]) || reg;
    return { reg, lbl, rows, wins, total };
  }
  /* "a bounce inside a falling stretch" etc.: the 1M figure set against the longest window */
  const stretch = (s, l, L) => (!fin(s) || !fin(l) ? '' : s >= 0 && l < 0 ? `a bounce inside a falling ${L}` : s >= 0 ? `on top of a rising ${L}` : l >= 0 ? `a dip inside a rising ${L}` : `falling over both`);
  function secRead(d) {
    const i1 = d.wins.findIndex(w => w.k === 'med_1m'), iL = d.wins.length - 1;
    if (i1 < 0 || iL <= i1 || !d.rows.length) return '';
    const w1 = d.wins[i1], wL = d.wins[iL];
    const one = r => `<b>${E(r.sector)} ${pctS(r[w1.k])}</b> (${wL.lab} ${pctS(r[wL.k])}: ${stretch(r[w1.k], r[wL.k], wL.lab)})`;
    const has = d.rows.filter(r => fin(r[w1.k]));
    if (!has.length) return '';
    const best = has[0], worst = has[has.length - 1];
    const tot = d.total && (fin(d.total[w1.k]) || fin(d.total[wL.k])) ? `; the whole ${E(d.lbl)} market ${pctS(d.total[w1.k])} / ${pctS(d.total[wL.k])}` : '';
    return `<b>Read:</b> best over 1M ${one(best)}; worst ${one(worst)}${tot}. A line still climbing at the right = a trend that is still running.`;
  }
  KINDS.seclead = slot => {
    const target = slot.nextElementSibling;
    let D = null;
    const data = () => D || (D = secData());
    const zFmt = v => pctS(v, 1);
    const curves = box => {
      const d = data(); if (!d || !d.rows.length || d.wins.length < 2) return empty(box, 'No sector returns to draw.');
      const xs = d.wins.map(w => w.m), names = d.rows.map(r => r.sector);
      const z = d.rows.map(r => d.wins.map(w => (fin(r[w.k]) ? r[w.k] : null)));
      let refK = null;
      if (d.total && d.wins.some(w => fin(d.total[w.k]))) { names.push('Whole market'); z.push(d.wins.map(w => (fin(d.total[w.k]) ? d.total[w.k] : null))); refK = names.length - 1; }
      const ys = names.map((_, i) => i), wl = m => (d.wins.find(w => Math.abs(w.m - m) < 1e-9) || {}).lab || '';
      const grid = { x: xs, y: ys, z, xLabel: 'window (spaced by its length)', yLabel: d.lbl + ' sectors, best 1M first', zLabel: 'return %', xFmt: wl, yFmt: i => names[i], zFmt };
      const nS = d.rows.length, iL = xs.length - 1, i1 = d.wins.findIndex(w => w.k === 'med_1m');
      const bestL = argMax(z.slice(0, nS).map(r => r[iL]));
      const one = i1 >= 0 ? z.slice(0, nS).map(r => r[i1]) : [];
      const hi = new Set([argMax(one), argMin(one), bestL].filter(i => i >= 0));
      return curvesD(withRead(box, secRead(d)), grid, { hScale: 'sqrt', hTicks: xs, hFmt: wl, height: 280, lineName: i => names[i], labels: false,
        tip: q => `<b>${E(names[q.y])}</b><br>${E(wl(q.x))} <b>${zFmt(q.z)}</b>` }, { hi, name: i => names[i], dim: false, ref: refK == null ? null : new Set([refK]) });
    };
    swapMount(slot, target, {
      id: 'mkt.seclead', tableLabel: 'Table', tableTip: 'the sector leaderboard as it was',
      views: [
        { key: 'curves', label: 'Curves', tip: 'return against window length, one line per sector, the whole market dashed — a line that climbs to the right is a trend still running; one that peaks early is a fresh burst', make: curves },
      ],
    });
  };

  /* ═════════════ #17 FX currency board ═════════════ */
  let fxLast = null;
  const FX_M = { '1D': 1 / 21, '1W': 5 / 21, '2W': 10 / 21, '1M': 1, '2M': 2, '3M': 3, '6M': 6, '12M': 12, '24M': 24, '36M': 36, '48M': 48, '60M': 60 };
  const PEG = ['HKD', 'DKK', 'CNH'];
  const FX_NAME = { SGD: 'S$', INR: '₹', USD: 'US$' };
  function fxData() {
    const b = fxLast && fxLast.board;
    if (!b || !b.matrix || !Array.isArray(b.codes)) return null;
    const hs = (b.horizons || ['1D']).filter(h => FX_M[h] != null);
    if (hs.length < 2) return null;
    const s = st(), H = s && hs.includes(s.macroHorizon) ? s.macroHorizon : hs[0];
    /* a currency against the board = the average of its moves against every other currency on the board (pegs out) */
    const avg = (base, h) => {
      const ch = [];
      b.codes.forEach(q => {
        if (q === base || PEG.includes(q)) return;
        const cell = (b.matrix[base] || {})[q];
        const c = cell && (cell.chg && typeof cell.chg === 'object' ? cell.chg[h] : null);
        if (fin(c)) ch.push(c);
      });
      return ch.length ? { v: ch.reduce((a, c) => a + c, 0) / ch.length, up: ch.filter(c => c > 0).length, n: ch.length } : null;
    };
    const rows = b.codes.map(code => ({ code, by: hs.map(h => avg(code, h)) })).filter(r => r.by.some(Boolean));
    const iH = hs.indexOf(H);
    rows.sort((a, c) => ((c.by[iH] || {}).v ?? -1e9) - ((a.by[iH] || {}).v ?? -1e9));
    return { hs, H, iH, rows };
  }
  function fxRead(D) {
    const v = (r, i) => (r && r.by[i] ? r.by[i].v : null);
    const top = D.rows[0], bot = D.rows[D.rows.length - 1], last = D.hs.length - 1;
    const own = code => {
      const r = D.rows.find(x => x.code === code); if (!r) return '';
      const n = r.by.filter(Boolean).length, up = r.by.filter(q => q && q.v > 0).length;
      return `${FX_NAME[code] || code} up on the board at <b>${up} of ${n}</b> windows (${E(D.hs[last])} ${pctS(v(r, last), 0)})`;
    };
    const mine = ['SGD', 'INR'].map(own).filter(Boolean).join(', ');
    return `<b>Read:</b> over ${E(D.H)} <b>${E(top.code)}</b> rose most against the board (${pctS(v(top, D.iH), 1)}), <b>${E(bot.code)}</b> fell most (${pctS(v(bot, D.iH), 1)}); `
      + `${mine}. Board = the average of the other currencies.`;
  }
  KINDS.fxboard = slot => {
    const target = slot.nextElementSibling;
    const D = fxData();
    if (!D) { slot.remove(); return; }
    const fmt = v => pctS(v, Math.abs(v) < 10 ? 1 : 0);
    const z = D.rows.map(r => r.by.map(q => (q ? q.v : null)));
    const tipOf = (r, i) => { const q = r.by[i]; return q ? `<b>${E(r.code)}</b> vs the board over ${E(D.hs[i])}: <b>${pctS(q.v, 2)}</b><br>stronger against ${q.up} of ${q.n} currencies` : ''; };
    const read = fxRead(D);
    const heatV = box => {
      const S = colScaled(z, fmt);
      return C.heat(withRead(box, read), { x: D.hs.map((_, i) => i), y: D.rows.map((_, i) => i), z: S.zs, diverging: true, xLabel: 'window', yLabel: 'currency, strongest over ' + D.H + ' first', zLabel: 'vs the board, each window on its own colour scale', xFmt: i => D.hs[i], yFmt: i => D.rows[i].code, zFmt: S.zFmt },
        { rowHeight: 18, zRange: [-1.0000001, 1.0000001], tip: q => tipOf(D.rows[q.y], q.x) });
    };
    const curves = box => {
      const xs = D.hs.map(h => FX_M[h]), hl = m => D.hs[xs.findIndex(x => Math.abs(x - m) < 1e-9)] || '';
      const names = D.rows.map(r => r.code);
      const hi = new Set(names.map((c, i) => (FX_NAME[c] || i === 0 || i === names.length - 1 ? i : -1)).filter(i => i >= 0));
      return curvesD(withRead(box, read), { x: xs, y: names.map((_, i) => i), z, xLabel: 'window (log scale)', yLabel: 'currency (colour = rank over ' + D.H + ')', zLabel: '% vs board', xFmt: hl, yFmt: i => names[i], zFmt: fmt, diverging: true },
        { hScale: 'log', hTicks: xs, hFmt: hl, height: 300, lineName: i => names[i], labels: false, tip: q => tipOf(D.rows[q.y], xs.findIndex(x => Math.abs(x - q.x) < 1e-9)) },
        { hi, name: i => FX_NAME[names[i]] || names[i] });
    };
    swapMount(slot, target, {
      id: 'fx.board', tableLabel: 'Board', tableTip: 'every cross on one grid at the chosen window',
      views: [
        { key: 'heat', label: 'Heat map', tip: 'each currency against the board (the average of the others) at every window at once', make: heatV },
        { key: 'curves', label: 'Curves', tip: 'one line per currency: its move against the board as the window lengthens; S$, ₹, US$ and the extremes labelled', make: curves },
      ],
    });
  };

  /* ═════════════ #15 Home ▸ Where money is rotating ═════════════ */
  let homeLast = null;
  const HOME_M = { '1D': 1 / 21, '1W': 5 / 21, '2W': 10 / 21, '3W': 15 / 21, '1M': 1, '2M': 2, '3M': 3, '6M': 6, 'YTD': null, '1Y': 12 };
  const HOME_R = { '1D': 'd1', '1W': 'w1', '2W': 'w2', '3W': 'w3', '1M': 'm1', '2M': 'm2', '3M': 'm3', '6M': 'm6', 'YTD': 'ytd', '1Y': 'y1' };
  const homeMk = (id, def) => { try { const v = localStorage.getItem('cvwm.home.mk'); if (id === undefined) return v || def; localStorage.setItem('cvwm.home.mk', id); } catch (e) { /* storage blocked */ } return id === undefined ? def : id; };
  function homeData(mkId) {
    const h = homeLast, H = h && h.heat;
    if (!H || !H.h || !Array.isArray(H.sectors) || !Array.isArray(H.markets)) return null;
    const HM = (typeof HOME !== 'undefined' && HOME) ? HOME : null;          // home.js global (top-level const)
    const mkOf = id => (HM && HM.mk && HM.mk.get ? HM.mk.get(id) : null);
    const ytdM = ytdMonths(h.as_of);
    const wins = Object.keys(H.h).filter(k => HOME_M[k] !== undefined).map(k => ({ k, m: HOME_M[k] == null ? ytdM : HOME_M[k] })).sort((a, b) => a.m - b.m);
    const def = H.markets.includes('US') ? 'US' : H.markets[0];
    let id = mkId || (HM && HM.focus && H.markets.includes(HM.focus) ? HM.focus : homeMk(undefined, def));
    if (!H.markets.includes(id)) id = def;
    const j = H.markets.indexOf(id);
    const i1m = wins.findIndex(w => w.k === '1M');
    const rows = H.sectors.map((sec, i) => ({ sec, z: wins.map(w => { const v = ((H.h[w.k] || [])[i] || [])[j]; return fin(v) ? v : null; }) })).filter(r => r.z.some(fin));
    rows.sort((a, b) => ((i1m >= 0 && fin(b.z[i1m])) ? b.z[i1m] : -1e9) - ((i1m >= 0 && fin(a.z[i1m])) ? a.z[i1m] : -1e9));
    const m = mkOf(id);
    const whole = m && m.r ? wins.map(w => (fin(m.r[HOME_R[w.k]]) ? m.r[HOME_R[w.k]] : null)) : null;
    const opts = H.markets.map(x => { const q = mkOf(x); return { id: x, code: q ? q.code : x, name: q ? q.name : x }; });
    return { id, name: m ? m.name : id, wins, rows, whole, opts, i1m };
  }
  function homeRead(D) {
    const i1 = D.i1m, iL = D.wins.length - 1;
    if (i1 < 0 || iL <= i1) return '';
    const L = D.wins[iL].k, col = i => D.rows.map(r => r.z[i]);
    const b1 = D.rows[0], w1 = D.rows[D.rows.length - 1], bL = D.rows[argMax(col(iL))];
    const whole = D.whole && (fin(D.whole[i1]) || fin(D.whole[iL])) ? ` The whole market: ${pctS(D.whole[i1])} over 1M, ${pctS(D.whole[iL])} over ${E(L)}.` : '';
    return `<b>Read:</b> in ${E(D.name)} money moved most into <b>${E(b1.sec)}</b> over 1M (${pctS(b1.z[i1])}; ${E(L)} ${pctS(b1.z[iL])}) and out of <b>${E(w1.sec)}</b> (${pctS(w1.z[i1])})`
      + `${bL && bL !== b1 ? `; the ${E(L)} leader is <b>${E(bL.sec)}</b> ${pctS(bL.z[iL])}` : ''}.${whole}`;
  }
  KINDS.homeheat = slot => {
    const target = slot.nextElementSibling;
    const D = homeData(slot.dataset.mk || null);
    if (!D || !D.rows.length || D.wins.length < 2) { slot.remove(); return; }
    const zFmt = v => pctS(v, 1);
    const xs = D.wins.map(w => w.m), wl = m => (D.wins.find(w => Math.abs(w.m - m) < 1e-9) || {}).k || '';
    const sel = document.createElement('label');
    sel.className = 'cvwm-lab';
    sel.innerHTML = `market <select class="cvwm-sel" aria-label="Market for the Curves view">${D.opts.map(o => `<option value="${E(o.id)}"${o.id === D.id ? ' selected' : ''}>${E(o.code)} · ${E(o.name)}</option>`).join('')}</select>`;
    sel.querySelector('select').addEventListener('change', e => {
      const v = e.target.value; homeMk(v);
      slot.dataset.mk = v;
      try { KINDS.homeheat(slot); } catch (x) { warn('home market switch', x); }
    });
    const curves = box => {
      const names = D.rows.map(r => r.sec), z = D.rows.map(r => r.z);
      let refK = null;
      if (D.whole && D.whole.some(fin)) { names.push('Whole market'); z.push(D.whole); refK = names.length - 1; }
      const nS = D.rows.length, iL = xs.length - 1;
      const hi = new Set([0, nS - 1, argMax(D.rows.map(r => r.z[iL]))].filter(i => i >= 0));
      return curvesD(withRead(box, homeRead(D)), { x: xs, y: names.map((_, i) => i), z, xLabel: 'window (spaced by its length)', yLabel: D.name + ' sectors, best 1M first', zLabel: 'cap-weighted return %', xFmt: wl, yFmt: i => names[i], zFmt },
        { hScale: 'sqrt', hTicks: xs, hFmt: wl, height: 280, lineName: i => names[i], labels: false, tip: q => `<b>${E(names[q.y])}</b> · ${E(D.name)}<br>${E(wl(q.x))} <b>${zFmt(q.z)}</b>` },
        { hi, name: i => names[i], dim: false, ref: refK == null ? null : new Set([refK]) });
    };
    swapMount(slot, target, {
      id: 'home.heat', tableLabel: 'Heat map', tableTip: 'sector × market at the chosen window', extra: sel, extraOnCharts: true,
      views: [
        { key: 'curves', label: 'Curves', tip: 'one market: cap-weighted sector return against window length, the whole market dashed', make: curves },
      ],
    });
  };

  /* ═════════════ Seasonality helpers ═════════════ */
  function seBase() {
    const F = window.SeasonalityFace, K = window.SeasonKit;
    if (!F || !K || !F.SE || !F.SE.data || !F.P) return null;
    const ix = F.SE.byId[F.P.ix] || F.SE.data.indexes[0];
    if (!ix) return null;
    const usd = F.P.ccy === 'usd' && !!ix.mu;
    return { F, K, ix, usd, nm: ix.short || ix.name };
  }
  const seNum = s => { const t = String(s == null ? '' : s).replace(/[●◐▲▼]/g, '').replace(MINUS, '-').replace('%', '').trim(); if (!t || t === '—') return null; const v = parseFloat(t); return fin(v) ? v : null; };
  const anchorTxt = a => { const p = String(a || '').split('-').map(Number); return p.length === 2 && fin(p[0]) && fin(p[1]) ? p[1] + ' ' + MON[p[0] - 1] : 'today’s date'; };

  /* ═════════════ #1 Seasonality ▸ Year path (and the Summary path card) ═════════════ */
  function seState() {
    const B = seBase();
    if (!B || typeof B.F.pathStats !== 'function') return null;
    const ps = B.F.pathStats(B.ix, B.usd);
    if (!ps || !ps.dl || !ps.dl.path) return null;
    return Object.assign(B, { ps });
  }
  function seYears(S) {
    const ys = S.ps.ys.slice().sort((a, b) => a - b);
    const out = ys.map(y => ({ y, vals: S.ps.dl.path.get(y), end: 364 }));
    if (S.ps.cur && S.ps.curEnd >= 0 && !ys.includes(S.ps.cy)) out.push({ y: S.ps.cy, vals: S.ps.cur, end: S.ps.curEnd, cur: true });
    return out.filter(r => r.vals);
  }
  function slotName(K, s) { const md = K.slotLabel(Math.round(s)); return md[1] + ' ' + MON[md[0] - 1]; }
  function seViews(S) {
    const K = S.K, YR = seYears(S);
    const mStarts = MON.map((_, m) => K.slot(m + 1, 1));
    const zFmt = v => pctS(v, 1);
    const at = (r, s) => (s <= r.end && fin(r.vals[s]) ? r.vals[s] : null);
    const weeks = []; for (let w = 0; w < 53; w++) weeks.push(w);
    const wSlot = w => Math.min(364, w * 7 + 6);
    const desc = YR.slice().reverse();
    /* where this year stands against the past years on the same calendar day */
    const cur = YR.find(r => r.cur), past = YR.filter(r => !r.cur);
    let read = '';
    if (cur && fin(cur.vals[cur.end])) {
      const now = cur.vals[cur.end], vs = past.map(r => at(r, cur.end)).filter(fin);
      const below = vs.filter(v => v < now).length;
      read = `<b>Read:</b> ${cur.y} so far <b>${pctS(now)}</b> to ${slotName(K, cur.end)} — above <b>${below} of ${vs.length}</b> past years on the same day (the median year: ${pctS(median(vs))}).`;
    }
    const heatGrid = { x: weeks, y: desc.map(r => r.y), z: desc.map(r => weeks.map(w => at(r, wSlot(w)))), diverging: true, xLabel: 'week of the year (return so far at its end)', yLabel: 'year, newest first', zLabel: '% since the prior year-end', xFmt: w => MON[K.slotLabel(wSlot(w))[0] - 1], yFmt: String, zFmt };
    const heatV = box => C.heat(withRead(box, read && read + ' Each row is one year; read across for its path.'), heatGrid,
      { numbers: false, xTicks: mStarts.map(s => Math.round(s / 7)), zRange: symRange([].concat(...heatGrid.z), 0.95),
        tip: d => `<b>${d.y}</b> · to ${E(slotName(K, wSlot(d.x)))}<br>so far <b>${zFmt(d.z)}</b>` });
    /* the deepest canyon in the surface: the year and week with the lowest return so far */
    let deep = null;
    YR.forEach(r => weeks.forEach(w => { const v = at(r, wSlot(w)); if (fin(v) && (!deep || v < deep.v)) deep = { y: r.y, w, v }; }));
    const deepTxt = deep && deep.v < 0 ? ` The deepest canyon: <b>${deep.y}</b>, ${pctS(deep.v)} by ${slotName(K, wSlot(deep.w))}.` : '';
    const surf = (box, ctx) => C.surface(withRead(box, (read || '<b>Read:</b>') + deepTxt), { x: weeks, y: YR.map(r => r.y), z: YR.map(r => weeks.map(w => at(r, wSlot(w)))), diverging: true, xLabel: 'week', yLabel: 'year', zLabel: '% so far', xFmt: w => MON[K.slotLabel(wSlot(w))[0] - 1], yFmt: String, zFmt },
      { camera: ctx.camera, mesh: false, xTicks: mStarts.filter((_, i) => i % 3 === 0).map(s => Math.round(s / 7)) });
    return [
      { key: 'heat', label: 'Heat map', tip: 'year × week: the return so far at each week’s end, newest year on top', draw: heatV },
      { key: '3d', label: '3D', tip: 'year × week as a surface — drag to rotate', draw: surf },
    ];
  }
  function hookSeasonPath() {
    const F = window.SeasonalityFace;
    if (!F || !F.draw || typeof F.draw.path !== 'function' || F.draw.path._cvwm) return;
    const orig = F.draw.path;
    const w = function (el, s, W) {
      try {
        if (el._cvwmSe && el._cvwmSe.s === s && el._cvwM) {          // same chart, new width: redraw the primary if it is showing
          const M = el._cvwM;
          if (M.current() === 'path') { const b = M.box('path'); if (b) orig(b, s, Math.floor(b.clientWidth) || W); }
          return;
        }
        const S = seState();
        if (!S || seYears(S).length < 3) return orig(el, s, W);
        el._cvwmSe = { s };
        el.classList.add('cvwm-se');
        const prim = { key: 'path', label: 'Typical path', tip: 'the median path with the middle band and this year over it',
          draw: box => { box.style.height = s.h + 'px'; orig(box, s, Math.floor(box.clientWidth) || W); return { redraw() { orig(box, s, Math.floor(box.clientWidth) || W); } }; } };
        C.mount(el, { id: 'se.path' + (s.h < 300 ? '.card' : ''), primary: 'path', views: [prim].concat(seViews(S)) });
        mountedN++;
      } catch (e) { warn('seasonality path', e); return orig(el, s, W); }   // if the original throws too, its own error path shows the page's note
    };
    w._cvwm = true;
    F.draw.path = w;
  }

  /* ═════════════ #6 Seasonality ▸ Calendar: is each month's pattern fading? ═════════════ */
  const ROLL = 10;
  function calData() {
    const B = seBase();
    if (!B) return null;
    const { F, ix, usd } = B, rows = ix[usd ? 'mu' : 'm'];
    if (!Array.isArray(rows)) return null;
    const L = F.SE.data.last_full_year, y0 = ix.y0;
    const val = (y, k) => { const r = rows[y - y0]; return r && fin(r[k]) ? r[k] : null; };
    const ends = [], z = MON.map(() => []);                    // z[month][end year] = that month's 10-year average
    for (let Y = y0 + ROLL - 1; Y <= L; Y++) {
      ends.push(Y);
      MON.forEach((_, k) => {
        const a = []; for (let y = Y - ROLL + 1; y <= Y; y++) { const v = val(y, k); if (fin(v)) a.push(v); }
        z[k].push(a.length >= ROLL - 2 ? mean(a) : null);
      });
    }
    const keep = ends.map((_, j) => z.some(r => fin(r[j])));
    const e2 = ends.filter((_, j) => keep[j]), z2 = z.map(r => r.filter((_, j) => keep[j]));
    if (e2.length < 3) return null;
    const pm = Number(ix.cur_partial_month) || Number(String(ix.anchor || '').split('-')[0]) || 1;
    return Object.assign(B, { ends: e2, z: z2, cm: pm - 1 });               // cm = this month's index (0-based)
  }
  function calRead(D) {
    const last = D.ends.length - 1, back = Math.max(0, last - 20);
    const one = k => {
      const a = D.z[k][last], b = D.z[k][back];
      return fin(a) ? `${MONL[k]} averaged <b>${pctS(a, 2)}</b> in ${D.ends[last] - ROLL + 1}–${D.ends[last]}${fin(b) && back !== last ? ` vs ${pctS(b, 2)} in ${D.ends[back] - ROLL + 1}–${D.ends[back]}` : ''}` : '';
    };
    const parts = [one(D.cm), one((D.cm + 1) % 12)].filter(Boolean);
    return parts.length ? `<b>Read:</b> ${parts.join('; ')}. Each line is one month's average over the 10 years to that date — a line drifting toward zero is a pattern fading.` : '';
  }
  KINDS.secal = slot => {
    const target = slot.nextElementSibling;
    const D = calData();
    if (!D) { slot.remove(); return; }
    const months = MON.map((_, i) => i), zFmt = v => pctS(v, 2);
    const read = calRead(D);
    const curGrid = { x: D.ends, y: months, z: D.z, xLabel: '10 years to', yLabel: 'month', zLabel: 'month’s 10-year average return %', xFmt: String, yFmt: k => MON[k], zFmt };
    const curves = box => curvesD(withRead(box, read), curGrid, { height: 300, labels: false, lineName: k => MON[k], ref: [{ axis: 'z', v: 0, label: '' }],
      tip: d => `<b>${MONL[d.y]}</b>, 10 years to ${d.x} (${d.x - ROLL + 1}–${d.x})<br>average <b>${zFmt(d.z)}</b>` },
    { hi: new Set([D.cm, (D.cm + 1) % 12]), name: k => MON[k], colour: (r, T) => (r === D.cm ? T.accent : r === (D.cm + 1) % 12 ? T.text : null) });
    swapMount(slot, target, {
      id: 'se.calendar', tableLabel: 'Matrix', tableTip: 'every month of every year as a grid',
      views: [
        { key: 'curves', label: 'Curves', tip: `each month's average over the 10 years to each date (${D.usd ? 'US dollars' : 'local currency'}, all history) — is the pattern fading?`, make: curves },
      ],
    });
  };
  function hookPage(name, fn) {
    const F = window.SeasonalityFace;
    if (!F || !F.pages || typeof F.pages[name] !== 'function' || F.pages[name]._cvwm) return;
    const orig = F.pages[name];
    const w = function () {
      const html = orig.apply(this, arguments);
      try { return fn(html); } catch (e) { warn('seasonality ' + name, e); return html; }
    };
    w._cvwm = true;
    F.pages[name] = w;
  }

  /* ═════════════ #12a Seasonality ▸ Months matrix: one line per index through the year ═════════════ */
  function monthsData(slot) {
    const B = seBase(), wrapEl = slot.nextElementSibling, tb = wrapEl && wrapEl.querySelector('table.se-matrix');
    if (!B || !tb) return null;
    const per = B.F.P.period;
    if (per !== 'months' && per !== 'quarters') return null;
    const rows = [];
    let colIds = null;
    tb.querySelectorAll('tbody tr').forEach(tr => {
      const b = tr.querySelector('.se-ixbtn[data-se-ix]'); if (!b) return;
      const cells = [...tr.querySelectorAll('td.se-cell')].filter(td => /\|(m\d+|q\d)$/.test(td.dataset.seCell || ''));
      if (!colIds) colIds = cells.map(td => td.dataset.seCell.split('|')[1]);
      const ix = B.F.SE.byId[b.dataset.seIx];
      rows.push({ id: b.dataset.seIx, name: ix ? ix.short || ix.name : b.textContent.trim(), me: tr.classList.contains('se-me'), z: cells.map(td => seNum(td.textContent)) });
    });
    if (!colIds || colIds.length < 4 || rows.length < 2) return null;
    const foot = {};
    tb.querySelectorAll('tfoot tr.se-ft').forEach(tr => { const t = [...tr.children]; foot[t[0].textContent.trim()] = t.slice(1, 1 + colIds.length).map(td => td.textContent.trim()); });
    const labs = colIds.map(c => (c[0] === 'm' ? MON[+c.slice(1) - 1] : c.toUpperCase()));
    const ml = (B.F.P.metric || 'median');
    const mlab = { median: 'median', mean: 'average', hit: 'share of years up', excess: 'vs rest of year', vol: 'volatility', worst: 'worst year', best: 'best year' }[ml] || ml;
    return { B, rows, labs, foot, per, metric: ml, mlab, table: wrapEl };
  }
  function monthsRead(D, med) {
    const fmt = D.metric === 'hit' ? v => (fin(v) ? v.toFixed(0) + '%' : '—') : D.metric === 'vol' ? v => (fin(v) ? v.toFixed(0) : '—') : v => pctS(v, 1);
    const hiK = argMax(med), loK = argMin(med);
    if (hiK < 0 || loK < 0) return '';
    const unit = D.per === 'months' ? 'month' : 'quarter';
    const above = D.foot['Indexes above zero'] || [];
    const me = D.rows.find(r => r.me);
    const meTxt = me ? ` ${E(me.name)}: ${E(D.labs[hiK])} ${fmt(me.z[hiK])}, ${E(D.labs[loK])} ${fmt(me.z[loK])}.` : '';
    if (D.metric === 'vol') return `<b>Read:</b> across ${D.rows.length} indexes the roughest ${unit} is <b>${E(D.labs[hiK])}</b> (median volatility ${fmt(med[hiK])}) and the calmest <b>${E(D.labs[loK])}</b> (${fmt(med[loK])}).${meTxt}`;
    const ab = k => (above[k] ? `, ${D.metric === 'hit' ? 'more often up than down in' : 'above zero in'} ${E(above[k])} indexes` : '');
    return `<b>Read:</b> by ${E(D.mlab)}, across ${D.rows.length} indexes the strongest ${unit} is <b>${E(D.labs[hiK])}</b> (median index ${fmt(med[hiK])}${ab(hiK)}) and the weakest <b>${E(D.labs[loK])}</b> (${fmt(med[loK])}${ab(loK)}).${meTxt}`;
  }
  KINDS.semonths = slot => {
    const D = monthsData(slot);
    if (!D) { slot.remove(); return; }
    const xs = D.labs.map((_, i) => i + 1);
    const med = xs.map((_, j) => median(D.rows.map(r => r.z[j])));
    const fmt = D.metric === 'hit' ? v => (fin(v) ? v.toFixed(0) + '%' : '—') : D.metric === 'vol' ? v => (fin(v) ? v.toFixed(1) : '—') : v => pctS(v, 2);
    const names = D.rows.map(r => r.name).concat(['Median index']);
    const z = D.rows.map(r => r.z).concat([med]);
    const refK = names.length - 1, me = D.rows.findIndex(r => r.me);
    const grid = { x: xs, y: names.map((_, i) => i), z, xLabel: D.per === 'months' ? 'month' : 'quarter', yLabel: 'index', zLabel: D.mlab + (D.metric === 'vol' || D.metric === 'hit' ? '' : ' %'), xFmt: i => D.labs[i - 1] || '', yFmt: i => names[i], zFmt: fmt };
    const ref = D.metric === 'hit' ? [{ axis: 'z', v: 50, label: '' }] : D.metric === 'vol' ? [] : [{ axis: 'z', v: 0, label: '' }];
    swapMount(slot, D.table, {
      id: 'se.months.' + D.per, tableLabel: 'Matrix', tableTip: 'every index × ' + (D.per === 'months' ? 'month' : 'quarter') + ' as a grid',
      views: [
        { key: 'curves', label: 'Curves', tip: 'one line per index through the year (the shown figure), your index thick, the median index dashed — do the markets share one calendar?',
          make: box => curvesD(withRead(box, monthsRead(D, med)), grid, { hTicks: xs, hFmt: i => D.labs[i - 1] || '', height: 280, labels: false, lineName: i => names[i], ref, legend: false,
            tip: d => `<b>${E(names[d.y])}</b> · ${E(D.labs[d.x - 1])}<br>${E(D.mlab)} <b>${fmt(d.z)}</b>` },
          { hi: new Set(me >= 0 ? [me] : []), ref: new Set([refK]), name: i => (i === refK ? 'median' : names[i]), colour: (r, T) => (r === me ? T.accent : null) }) },
      ],
    });
  };

  /* ═════════════ #12b Seasonality ▸ From today's date, every index ═════════════ */
  function fwdData(slot) {
    const B = seBase(), wrapEl = slot.nextElementSibling, tb = wrapEl && wrapEl.querySelector('table.se-fwd');
    const H = B && B.F.SE.data.horizons;
    if (!B || !tb || !Array.isArray(H) || H.length < 3) return null;
    const a = String(B.ix.anchor || '').split('-').map(Number);
    const yeM = a.length === 2 && fin(a[0]) && fin(a[1]) ? Math.max(0.1, (Date.UTC(2001, 11, 31) - Date.UTC(2001, a[0] - 1, a[1])) / 86400000 / (365.25 / 12)) : null;
    const hm = H.map(h => (h.k === 'ye' ? yeM : fin(h.td) ? h.td / 21 : null));
    const order = H.map((_, i) => i).filter(i => fin(hm[i])).sort((p, q) => hm[p] - hm[q]);
    const rows = [];
    tb.querySelectorAll('tbody tr').forEach(tr => {
      const b = tr.querySelector('.se-ixbtn[data-se-ix]'); if (!b) return;
      const cells = [...tr.querySelectorAll('td.se-cell2')];
      if (cells.length < H.length) return;
      const ix = B.F.SE.byId[b.dataset.seIx];
      const val = td => seNum(td.firstChild ? td.firstChild.textContent : td.textContent);
      const hit = td => { const u = td.querySelector('.se-up'); return u ? seNum(u.textContent) : null; };
      rows.push({ id: b.dataset.seIx, name: ix ? ix.short || ix.name : b.textContent.trim(), me: tr.classList.contains('se-me'),
        z: order.map(i => val(cells[i])), hit: order.map(i => hit(cells[i])) });
    });
    if (rows.length < 2) return null;
    return { B, H: order.map(i => H[i]), xs: order.map(i => hm[i]), rows, table: wrapEl };
  }
  function fwdRead(D, med) {
    const me = D.rows.find(r => r.me) || D.rows.find(r => r.id === D.B.ix.id);
    if (!me) return '';
    const pick = ['1m', '3m', 'ye'].map(k => D.H.findIndex(h => h.k === k)).filter(i => i >= 0);
    const span = h => (h.k === 'ye' ? 'to year-end' : 'over ' + h.label.toLowerCase());
    const bits = pick.map((i, j) => `<b>${pctS(me.z[i], 1)}</b> ${span(D.H[i])}${fin(me.hit[i]) ? ` (up in ${me.hit[i].toFixed(0)}%${j ? '' : ' of years'})` : ''}`);
    const i3 = D.H.findIndex(h => h.k === '3m');
    return `<b>Read:</b> from ${anchorTxt(D.B.ix.anchor)} in past years ${E(me.name)} returned a median ${bits.join(', ')}`
      + `${i3 >= 0 && fin(med[i3]) ? `; the median index ${pctS(med[i3], 1)} over 3 months` : ''}. History, not a forecast.`;
  }
  KINDS.sefwd = slot => {
    const D = fwdData(slot);
    if (!D) { slot.remove(); return; }
    const med = D.xs.map((_, j) => median(D.rows.map(r => r.z[j])));
    const names = D.rows.map(r => r.name).concat(['Median index']);
    const z = D.rows.map(r => r.z).concat([med]);
    const refK = names.length - 1, me = D.rows.findIndex(r => r.me);
    const short = { '1w': '1W', '1m': '1M', '3m': '3M', ye: 'To YE', '6m': '6M', '12m': '12M' };
    const hl = m => { const j = D.xs.findIndex(x => Math.abs(x - m) < 1e-9); return j >= 0 ? short[D.H[j].k] || D.H[j].label : ''; };
    const grid = { x: D.xs, y: names.map((_, i) => i), z, xLabel: 'horizon from today’s date (spaced by its length)', yLabel: 'index', zLabel: 'median return %', xFmt: hl, yFmt: i => names[i], zFmt: v => pctS(v, 1) };
    swapMount(slot, D.table, {
      id: 'se.fwd', tableLabel: 'Matrix', tableTip: 'every index × horizon as a grid',
      views: [
        { key: 'curves', label: 'Curves', tip: 'median return from today’s date against how long you hold, one line per index, yours thick, the median index dashed',
          make: box => curvesD(withRead(box, fwdRead(D, med)), grid, { hScale: 'sqrt', hTicks: D.xs, hFmt: hl, height: 280, labels: false, lineName: i => names[i], legend: false, ref: [{ axis: 'z', v: 0, label: '' }],
            tip: d => { const j = D.xs.findIndex(x => Math.abs(x - d.x) < 1e-9), r = D.rows[d.y]; return `<b>${E(names[d.y])}</b> · ${E(D.H[j] ? D.H[j].label : '')}<br>median <b>${pctS(d.z, 2)}</b>${r && fin(r.hit[j]) ? `<br>up in ${r.hit[j].toFixed(0)}% of years` : ''}`; } },
          { hi: new Set(me >= 0 ? [me] : []), ref: new Set([refK]), name: i => (i === refK ? 'median' : names[i]), colour: (r, T) => (r === me ? T.accent : null) }) },
      ],
    });
  };

  /* ═════════════ #12c Seasonality ▸ US presidential cycle: the median path of each term year ═════════════ */
  const CYC = [[1, 'Post-election', 'us_post'], [2, 'Midterm', 'us_mid'], [3, 'Pre-election', 'us_pre'], [0, 'Election', 'us_elec']];
  const cumPath = r => {
    const out = [0]; let c = 1, ok = true;
    for (let k = 0; k < 12; k++) { if (!ok || !r || !fin(r[k])) { ok = false; out.push(null); continue; } c *= 1 + r[k] / 100; out.push((c - 1) * 100); }
    return out;
  };
  function cycleData() {
    const B = seBase();
    if (!B || typeof B.F.V !== 'function') return null;
    const { F, ix, usd } = B, cy = F.SE.data.cur_year;
    const lines = CYC.map(([mod, name, yf]) => {
      const v = F.V(ix, { yf });
      const paths = (v.rows || []).map(cumPath);
      const med = []; for (let k = 0; k <= 12; k++) { const a = paths.map(p => p[k]).filter(fin); med.push(a.length >= 3 ? median(a) : null); }
      return { mod, name, n: paths.filter(p => fin(p[12])).length, med, ys: v.ys || [] };
    }).filter(L => L.med.slice(1).some(fin));
    if (lines.length < 2) return null;
    const row = (ix[usd ? 'mu' : 'm'] || [])[cy - ix.y0];
    const cur = cumPath(row);
    return Object.assign(B, { lines, cur, cy, curMod: ((cy % 4) + 4) % 4 });
  }
  function cycleRead(D) {
    const L = D.lines.find(l => l.mod === D.curMod);
    if (!L) return '';
    const lastK = D.cur.reduce((k, v, i) => (fin(v) ? i : k), 0);                     // last month with a figure (0 = none)
    const done = Math.max(1, (Number(D.ix.cur_partial_month) || lastK + 1) - 1);       // last complete month
    const span = L.ys.length ? `${L.ys[0]}–${L.ys[L.ys.length - 1]}` : '';
    return `<b>Read:</b> ${E(L.name.toLowerCase())} years (${L.n}${span ? ' in ' + span : ''}) ran a median <b>${pctS(L.med[done], 1)}</b> by the end of ${MONL[done - 1]} and <b>${pctS(L.med[12], 1)}</b> by December`
      + `${fin(D.cur[lastK]) && lastK > 0 ? `; ${D.cy} so far <b>${pctS(D.cur[lastK], 1)}</b>` : ''}. About ${Math.max(...D.lines.map(l => l.n))} years per line — read the shape, not the decimals.`;
  }
  KINDS.secycle = slot => {
    const target = slot.nextElementSibling;
    const D = cycleData();
    if (!D) { slot.remove(); return; }
    const ks = []; for (let k = 0; k <= 12; k++) ks.push(k);
    const names = D.lines.map(l => `${l.name} (${l.n})`), z = D.lines.map(l => l.med);
    let curK = null;
    if (D.cur.slice(1).some(fin)) { names.push(`${D.cy} so far`); z.push(D.cur); curK = names.length - 1; }
    const hiL = D.lines.findIndex(l => l.mod === D.curMod);
    const xf = k => (k === 0 ? 'start' : MON[k - 1]);
    const grid = { x: ks, y: names.map((_, i) => i), z, xLabel: 'month end', yLabel: 'year of the US presidential term (years)', zLabel: '% since the prior year-end', xFmt: xf, yFmt: i => names[i], zFmt: v => pctS(v, 1) };
    swapMount(slot, target, {
      id: 'se.cycle', tableLabel: 'Table', tableTip: 'term year × quarter, as it was',
      views: [
        { key: 'curves', label: 'Curves', tip: 'the median path through the year for each year of the US presidential term, this year so far on top',
          make: box => curvesD(withRead(box, cycleRead(D)), grid, { hTicks: [0, 3, 6, 9, 12], hFmt: xf, height: 260, labels: false, lineName: i => names[i], ref: [{ axis: 'z', v: 0, label: '' }],
            tip: d => `<b>${E(names[d.y])}</b> to the end of ${d.x === 0 ? 'the prior year' : MONL[d.x - 1]}<br><b>${pctS(d.z, 1)}</b>` },
          { hi: new Set([hiL, curK].filter(i => i != null && i >= 0)), name: i => names[i].replace(/ \(\d+\)$/, ''), dim: false, colour: (r, T) => (r === curK ? T.accent : null) }) },
      ],
    });
  };

  /* ═════════════ install ═════════════ */
  function install() {
    hookGauges();
    wrap('rotCountryHtml', o => function () {
      const html = o.apply(this, arguments);
      try {
        if (typeof html !== 'string' || html.indexOf('Country comparison — <b>macro</b>') < 0) return html;
        return insertBefore(html, '<div class="ctry-tablewrap">', slotHtml('ctrycurve'));
      } catch (e) { warn('countries', e); return html; }
    });
    /* TABS.rotation took rotationTopHtml by value when app.js loaded (and asset_floor.js wraps customTop after us, calling
       ours underneath when its face is off), so compose on whatever TABS.rotation.customTop is right now. */
    try {
      const T = (typeof TABS !== 'undefined') ? TABS.rotation : null, cur = T && T.customTop;
      if (typeof cur === 'function' && !cur._cvwm) {
        const w = function (env, filtered) {
          const html = cur.apply(this, arguments);
          try {
            if (typeof html !== 'string' || html.indexOf('Sector leaderboard — ') < 0 || html.indexOf('data-cvwm="seclead"') >= 0) return html;
            rotLast = { env, filtered };
            return insertBefore(html, '<div class="ctry-tablewrap"><table class="rot-lead sec-main">', slotHtml('seclead'));
          } catch (e) { warn('sector leaderboard', e); return html; }
        };
        w._cvwm = true; w._orig = cur;
        T.customTop = w;
      }
    } catch (e) { warn('markets tab hook', e); }
    wrap('fxBoardHtml', o => function (env) {
      const html = o.apply(this, arguments);
      try {
        if (typeof html !== 'string' || !html) return html;
        fxLast = env;
        return insertBefore(html, '<div class="fxb-scroll">', slotHtml('fxboard'));
      } catch (e) { warn('fx board', e); return html; }
    });
    wrap('h2Heat', o => function (h) {
      const html = o.apply(this, arguments);
      try {
        homeLast = h;
        return insertBefore(html, '<div class="h2-scroll"><table class="h2-heat">', slotHtml('homeheat'));
      } catch (e) { warn('home heat', e); return html; }
    });
    hookSeasonPath();
    hookPage('calendar', html => insertBefore(html, '<div class="se-mwrap"><table class="se-matrix se-cal">', slotHtml('secal')));
    hookPage('months', html => insertBefore(html, '<div class="se-mwrap"><table class="se-matrix">', slotHtml('semonths')));
    hookPage('path', html => insertBefore(html, '<div class="se-mwrap"><table class="se-matrix se-fwd">', slotHtml('sefwd')));
    hookPage('halves', html => insertBefore(html, '<div class="se-mwrap"><table class="se-tbl se-cyc">', slotHtml('secycle')));
  }
  install();
  window.CVWM = { version: 2, mounted: () => mountedN, rescan: scan, peek: () => ({ rotLast, fxLast, homeLast }) };
})();
