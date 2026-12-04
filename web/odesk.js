/* odesk.js — OPTIONS DESK tab (2026-10-23): one tab for a focus universe of names (pipeline/odesk_focus.json), with views
   inside it — DESK (verdict · ranked shortlist · focus board as matrix / heat map / term curves / smiles), NAME (vol surface
   smiles·heat·term·3D, IV history + realized-vol cone, expected-move cone with earnings marked, greeks ladder, OI walls +
   dealer gamma, ranked structures), STRATEGY (odesk_strat.js: payoff lines · heat · 3D P&L, what-if sliders, ENTRY CARD,
   IBKR steps, management rules), BOOK (localhost-only: what the desk would do with the shares he owns), TABLES (the three
   legacy tables one click away, untouched). Data: web/data/odesk/index.json + odesk/<SYM>.json (pipeline/build_options_desk.py,
   schema in state/OPTIONS_DESK_STATE.md §4); optional web/data/vol_surfaces.json (deeper surfaces) and web/data/book.json
   (private; never shipped).
   HOOK: zero app.js edits — registers TABS.odesk as a virtual custom tab (the TABS.ipo idiom); delegated listeners on
   #table-wrap and #custom-top; hashchange carries links and back/forward. Hash: #odesk · #odesk/<SYM> ·
   #odesk/<SYM>/s/<structure>/<expiry> · #odesk/book · #odesk/tables. Charts: CVW (chart_views.js) + S3D for grids, an SVG
   line chart here for everything else. One global: window.__odesk (state + test hooks). No fair value anywhere. */
(function () {
  'use strict';
  if (window.__odesk && window.__odesk.installed) return;
  let have = false;
  try { have = typeof TABS === 'object' && TABS !== null && typeof state === 'object' && typeof render === 'function' && typeof switchTab === 'function' && typeof esc === 'function' && typeof DATA_DIR === 'string'; } catch (e) { have = false; }
  if (!have) { console.warn('odesk.js: app.js globals missing — Options Desk not installed'); return; }
  const TAB = 'odesk', wrap = document.getElementById('table-wrap'), ctop = document.getElementById('custom-top');
  if (!wrap) { console.warn('odesk.js: #table-wrap missing'); return; }
  if (TABS[TAB]) { console.warn('odesk.js: TABS.odesk already defined — left untouched'); return; }
  const OS = window.ODESK_S;
  const fin = v => typeof v === 'number' && isFinite(v);
  const num = v => (v === null || v === undefined || v === '' ? null : (fin(+v) ? +v : null));
  const X = s => esc(String(s == null ? '' : s));
  const ds = s => (typeof dispSym === 'function' ? dispSym(s) : String(s));
  const n1 = v => (fin(v) ? (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(1)) : '—');
  const n0 = v => (fin(v) ? Math.round(v).toLocaleString('en-US') : '—');
  const pc = (v, dp) => (fin(v) ? v.toFixed(dp === undefined ? 1 : dp) + '%' : '—');
  const sg = (v, dp) => (!fin(v) ? '—' : (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(dp === undefined ? 1 : dp));
  const $$ = (v, dp) => (!fin(v) ? '—' : (v < 0 ? '−' : '') + '$' + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: dp === undefined ? 2 : dp, maximumFractionDigits: dp === undefined ? 2 : dp }));
  /* a timer, not requestAnimationFrame: a hidden pane or background tab never fires rAF, and the charts would stay empty */
  const later = f => setTimeout(() => { try { f(); } catch (e) { console.warn('odesk.js: ' + (e && e.message)); } }, 0);
  const dshort = d => { const t = new Date(String(d) + 'T00:00:00Z'); return isNaN(t) ? String(d || '') : t.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }); };
  const LS = 'odesk.'; const lsGet = k => { try { return localStorage.getItem(LS + k); } catch (e) { return null; } }; const lsSet = (k, v) => { try { localStorage.setItem(LS + k, v); } catch (e) { /* blocked */ } };
  const isLocal = /^(127\.0\.0\.1|localhost)$/.test(location.hostname);
  function unpublished(file) { try { const m = window.__DATA_HASHES && window.__DATA_HASHES.files; return !!(m && !(file in m)); } catch (e) { return false; } }
  const fileOf = sym => String(sym).replace(/[\/ ]/g, '-');
  /* CVW ships behind its own switch (chart_views.js PUBLIC_ON): chips and 3D only where CVW.live() says so; otherwise the
     primary SVG charts draw alone */
  const cvwOn = () => !!(window.CVW && (typeof window.CVW.live !== 'function' || window.CVW.live()));
  const vp = v => (fin(v) && v > 0 && v < 3 ? v * 100 : v);   // IV as vol points whether banked as 0.49 or 49

  /* ═══ state + feeds ═══ */
  const S = { page: 'desk', sym: null, structure: null, expiry: null, tier: lsGet('tier') || 'all', view: lsGet('view') || 'board',
    sort: { key: 'score', dir: 'desc' }, exp: null, dv: 0, day: 0, guide: false, q: '' };
  const F = { index: { data: undefined, loading: null }, vols: { data: undefined, loading: null }, book: { data: undefined, loading: null }, local: { data: undefined, loading: null } };
  /* holdings never ship: data/odesk/_local.json (build_public.sh excludes it) lists the names you hold; public = no file = no chip */
  const heldSet = () => new Set(F.local.data && Array.isArray(F.local.data.held) ? F.local.data.held : []);
  const NAMES = {};   // sym → {data|null, loading}
  function getJSON(file, opt) {
    if (unpublished(file)) return Promise.resolve(null);
    return fetch(DATA_DIR + file, { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null);
  }
  function loadIndex() {
    if (F.index.data !== undefined) return Promise.resolve(F.index.data);
    if (F.index.loading) return F.index.loading;
    F.index.loading = getJSON('odesk/index.json').then(d => { F.index.data = d && Array.isArray(d.names) ? d : null; F.index.loading = null; rerender(); return F.index.data; });
    return F.index.loading;
  }
  function loadName(sym) {
    const N = NAMES[sym] = NAMES[sym] || {};
    if (N.data !== undefined) return Promise.resolve(N.data);
    if (N.loading) return N.loading;
    N.loading = getJSON('odesk/' + fileOf(sym) + '.json').then(d => { if (d && Array.isArray(d.expiries)) d.expiries.forEach(e => { e.atm_iv = vp(num(e.atm_iv)); e.put25_iv = vp(num(e.put25_iv)); e.call25_iv = vp(num(e.call25_iv)); }); N.data = d && d.sym ? d : null; N.loading = null; rerender(); return N.data; });
    return N.loading;
  }
  function loadOpt(k, file) {
    if (F[k].data !== undefined) return Promise.resolve(F[k].data);
    if (F[k].loading) return F[k].loading;
    F[k].loading = getJSON(file).then(d => { F[k].data = d || null; F[k].loading = null; rerender(); return F[k].data; });
    return F[k].loading;
  }
  const idx = () => F.index.data;
  const rowOf = sym => { const I = idx(); return I ? I.names.find(r => r.sym === sym) : null; };

  /* ═══ hash ═══ */
  function parseHash(h) {
    if (!/^#odesk([\/?]|$)/.test(h || '')) return null;
    const parts = h.replace(/^#odesk\/?/, '').split('?')[0].split('/').filter(Boolean).map(decodeURIComponent);
    const p = { page: 'desk', sym: null, structure: null, expiry: null };
    if (!parts.length) return p;
    if (parts[0] === 'book' || parts[0] === 'tables') { p.page = parts[0]; return p; }
    p.sym = parts[0].toUpperCase(); p.page = 'name';
    if (parts[1] === 's' && parts[2]) { p.page = 'strat'; p.structure = parts[2]; p.expiry = parts[3] || null; }
    return p;
  }
  function applyHash(p) {
    const ch = p.page !== S.page || p.sym !== S.sym || p.structure !== S.structure || p.expiry !== S.expiry;
    if (p.sym !== S.sym) { S.exp = null; S.dv = 0; S.day = 0; }
    if (p.structure !== S.structure || p.expiry !== S.expiry) { S.dv = 0; S.day = 0; }
    S.page = p.page; S.sym = p.sym; S.structure = p.structure; S.expiry = p.expiry;
    return ch;
  }
  function wantHash() {
    if (S.page === 'book' || S.page === 'tables') return '#odesk/' + S.page;
    if (S.page === 'name' && S.sym) return '#odesk/' + encodeURIComponent(S.sym);
    if (S.page === 'strat' && S.sym) return '#odesk/' + encodeURIComponent(S.sym) + '/s/' + encodeURIComponent(S.structure || '') + (S.expiry ? '/' + encodeURIComponent(S.expiry) : '');
    return '#odesk';
  }
  function syncHash() { const w = wantHash(); if (location.hash !== w) { try { history.replaceState(null, '', w); } catch (e) { location.hash = w; } } }
  function onHash(e) {
    let h = location.hash;
    try { if (e && e.newURL) h = new URL(e.newURL).hash; } catch (err) { /* keep */ }
    const p = parseHash(h); if (!p) return;
    const changed = applyHash(p);
    if (state.tab !== TAB) switchTab(TAB); else if (changed) render(); else syncHash();
  }
  const go = h => { if (location.hash === h) { const p = parseHash(h); if (p) { applyHash(p); render(); } } else location.hash = h; };
  function rerender() { if (state.tab === TAB) render(); }

  /* ═══ tokens + tiny helpers ═══ */
  function tokens() {
    if (window.CVW) return window.CVW.tokens(document.documentElement);
    const cs = getComputedStyle(document.documentElement), g = n => (cs.getPropertyValue(n) || '').trim();
    return { text: g('--text') || '#222', muted: g('--muted') || '#777', border: g('--border') || '#ddd', grid: g('--row-border') || '#e5e5e5', accent: g('--accent') || '#2962ff', ref: g('--cvc-orange') || '#e08a2e', bull: [26, 127, 55], bear: [198, 40, 40], panel: [255, 255, 255], dark: false };
  }
  const rgb = c => (Array.isArray(c) ? `rgb(${c.map(Math.round).join(',')})` : c);
  function nice(lo, hi, n) {
    if (!fin(lo) || !fin(hi)) return [];
    if (hi === lo) { hi = lo + 1; lo = lo - 1; }
    const span = hi - lo, raw = span / Math.max(n || 5, 2), mag = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / mag;
    const step = (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * mag, out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + step / 2; v += step) out.push(+v.toFixed(10));
    return out;
  }
  function bar(v, lo, hi, o) {   // inline bar; o.div = diverging around 0; o.fmt
    o = o || {};
    const txt = o.fmt ? o.fmt(v) : n1(v);
    if (!fin(v)) return `<span class="od-bar"><span class="muted">—</span></span>`;
    if (o.div) { const m = Math.max(Math.abs(lo), Math.abs(hi), 1e-9), w = Math.min(50, 50 * Math.abs(v) / m); return `<span class="od-bar div"><i class="${v < 0 ? 'neg' : 'pos'}" style="width:${w.toFixed(1)}%"></i><span>${txt}</span></span>`; }
    const w = Math.max(0, Math.min(100, 100 * (v - lo) / ((hi - lo) || 1)));
    return `<span class="od-bar"><i style="width:${w.toFixed(1)}%"></i><span>${txt}</span></span>`;
  }
  const chip = (t, cls, tip) => `<span class="chip ${cls || 'chip-grey'}"${tip ? ` title="${X(tip)}"` : ''}>${X(t)}</span>`;
  const VOLC = { rich: ['Rich vol', 'chip-green', 'implied vol well above what the stock delivers (VRP ≥ +8): the seller’s edge, measured +1.28 vol points (audit of 2026-09-24)'], cheap: ['Cheap vol', 'chip-red', 'implied vol at the bottom of its own year (IV %ile ≤ 10) or below realized: the buyer’s edge, measured +1.91 at IV %ile ≤ 10 (audit of 2026-09-24)'], fair: ['Fair vol', 'chip-grey', 'neither rich nor cheap by the measured rules — no vol edge; trade direction or stand aside'] };
  const TERMC = { inverted: ['Front high', 'chip-amber', 'near-dated IV above far-dated: event risk priced in the front'], steep: ['Steep term', 'chip-blue', 'far-dated IV well above near: calm now, uncertainty later'], flat: ['Flat term', 'chip-grey', 'near and far IV about equal'] };
  const GEXC = { long_gamma: ['Dealers long γ', 'chip-green', 'dealer hedging DAMPS moves near here: favours selling premium, pins'], short_gamma: ['Dealers short γ', 'chip-red', 'dealer hedging AMPLIFIES moves: favours owning gamma, hostile to short premium'] };
  const LIQC = { ok: ['Liquid', 'chip-green', 'tight at-the-money market and deep open interest'], thin: ['Thin', 'chip-amber', 'wider market or lighter open interest: work orders, size down'], avoid: ['Illiquid', 'chip-red', 'too costly to trade: ATM spread > 12% of mid or < 5,000 contracts open'] };
  const cc = (M, k) => (M[k] ? chip(M[k][0], M[k][1], M[k][2]) : '');
  const pretty = k => (OS ? OS.pretty(k) : String(k || '').replace(/_/g, ' '));

  /* ═══ SVG line chart ═══  sp = {height, xLabel, yLabel, xFmt, yFmt, xScale, series:[{name, pts:[[x,y]], color, width, dash, dots, end}],
     bands:[{pts:[[x,lo,hi]], color, opacity}], refs:[{axis:'x'|'y', v, label}], marks:[{x, label}], zero, legend, xTicks, sub} */
  function lineChart(el, sp) {
    const T = tokens(), W = Math.max(el.clientWidth || (el.parentNode && el.parentNode.clientWidth) || 600, 300), H = sp.height || 240;
    const pl = sp.padL || 48, pr = sp.padR || 16, pt = 10, pb = 30;
    const lg = sp.xScale === 'log'; const fx = v => (lg ? Math.log(Math.max(v, 1e-9)) : v);
    const xs = [], ys = [];
    (sp.series || []).forEach(s => s.pts.forEach(p => { if (fin(p[0]) && fin(p[1])) { xs.push(p[0]); ys.push(p[1]); } }));
    (sp.bands || []).forEach(b => b.pts.forEach(p => { if (fin(p[0])) { xs.push(p[0]); if (fin(p[1])) ys.push(p[1]); if (fin(p[2])) ys.push(p[2]); } }));
    (sp.refs || []).forEach(r => { if (r.axis === 'y' && fin(r.v)) ys.push(r.v); if (r.axis === 'x' && fin(r.v)) xs.push(r.v); });
    (sp.marks || []).forEach(m => { if (fin(m.x)) xs.push(m.x); });
    if (sp.zero) ys.push(0);
    if (!xs.length || !ys.length) { el.innerHTML = '<div class="od-note">No data to draw.</div>'; return null; }
    let xlo = Math.min(...xs), xhi = Math.max(...xs), ylo = Math.min(...ys), yhi = Math.max(...ys);
    if (sp.yRange) { ylo = fin(sp.yRange[0]) ? sp.yRange[0] : ylo; yhi = fin(sp.yRange[1]) ? sp.yRange[1] : yhi; }
    if (yhi === ylo) { yhi += 1; ylo -= 1; } const yp = (yhi - ylo) * 0.06; ylo -= yp; yhi += yp;
    if (xhi === xlo) { xhi += 1; xlo -= 1; }
    const iw = W - pl - pr, ih = H - pt - pb;
    const PX = v => pl + (fx(v) - fx(xlo)) / ((fx(xhi) - fx(xlo)) || 1) * iw, PY = v => pt + (yhi - v) / (yhi - ylo) * ih;
    const yt = nice(ylo, yhi, 5), xt = sp.xTicks || (lg ? [7, 14, 30, 60, 90, 180, 365, 730].filter(v => v >= xlo && v <= xhi) : nice(xlo, xhi, 6));
    const xf = sp.xFmt || (v => n1(v)), yf = sp.yFmt || (v => n1(v));
    let g = '';
    yt.forEach(v => { g += `<line x1="${pl}" x2="${W - pr}" y1="${PY(v).toFixed(1)}" y2="${PY(v).toFixed(1)}" stroke="${T.grid}" stroke-width="1"/><text x="${pl - 5}" y="${(PY(v) + 3.5).toFixed(1)}" text-anchor="end" font-size="10" fill="${T.muted}">${X(yf(v))}</text>`; });
    xt.forEach(v => { g += `<line x1="${PX(v).toFixed(1)}" x2="${PX(v).toFixed(1)}" y1="${pt}" y2="${H - pb}" stroke="${T.grid}" stroke-width="1"/><text x="${PX(v).toFixed(1)}" y="${H - pb + 13}" text-anchor="middle" font-size="10" fill="${T.muted}">${X(xf(v))}</text>`; });
    (sp.bands || []).forEach(b => {
      const P = b.pts.filter(p => fin(p[0]) && fin(p[1]) && fin(p[2]));
      if (P.length < 2) return;
      const d = 'M' + P.map(p => PX(p[0]).toFixed(1) + ',' + PY(p[1]).toFixed(1)).join('L') + 'L' + P.slice().reverse().map(p => PX(p[0]).toFixed(1) + ',' + PY(p[2]).toFixed(1)).join('L') + 'Z';
      g += `<path d="${d}" fill="${b.color || T.accent}" opacity="${b.opacity || 0.14}"/>`;
    });
    (sp.refs || []).forEach(r => {
      if (!fin(r.v)) return;
      if (r.axis === 'y') g += `<line x1="${pl}" x2="${W - pr}" y1="${PY(r.v).toFixed(1)}" y2="${PY(r.v).toFixed(1)}" stroke="${r.v === 0 && sp.zero ? T.muted : T.ref}" stroke-width="1" stroke-dasharray="${r.v === 0 && sp.zero ? '' : '4 3'}"/>` + (r.label ? `<text x="${W - pr - 2}" y="${(PY(r.v) - 3).toFixed(1)}" text-anchor="end" font-size="10" fill="${T.ref}">${X(r.label)}</text>` : '');
      else g += `<line x1="${PX(r.v).toFixed(1)}" x2="${PX(r.v).toFixed(1)}" y1="${pt}" y2="${H - pb}" stroke="${T.ref}" stroke-width="1" stroke-dasharray="4 3"/>` + (r.label ? `<text x="${(PX(r.v) + 3).toFixed(1)}" y="${pt + 10}" font-size="10" fill="${T.ref}">${X(r.label)}</text>` : '');
    });
    (sp.marks || []).forEach(m => { if (!fin(m.x)) return; g += `<line x1="${PX(m.x).toFixed(1)}" x2="${PX(m.x).toFixed(1)}" y1="${pt}" y2="${H - pb}" stroke="${T.ref}" stroke-width="1.4"/><text x="${(PX(m.x) + 3).toFixed(1)}" y="${H - pb - 4}" font-size="10" fill="${T.ref}">${X(m.label || '')}</text>`; });
    const SER = (sp.series || []).filter(s => s.pts.some(p => fin(p[0]) && fin(p[1])));
    SER.forEach((s, i) => {
      const col = s.color || (window.CVW ? rgb(window.CVW.lineColour(SER.length > 1 ? i / (SER.length - 1) : 0, T)) : T.accent);
      const P = s.pts.filter(p => fin(p[0]) && fin(p[1]));
      g += `<polyline fill="none" stroke="${col}" stroke-width="${s.width || 1.6}" ${s.dash ? `stroke-dasharray="${s.dash}"` : ''} stroke-linejoin="round" points="${P.map(p => PX(p[0]).toFixed(1) + ',' + PY(p[1]).toFixed(1)).join(' ')}"/>`;
      if (s.dots) P.forEach(p => { g += `<circle cx="${PX(p[0]).toFixed(1)}" cy="${PY(p[1]).toFixed(1)}" r="2.6" fill="${col}"/>`; });
      if (s.end && P.length) { const q = P[P.length - 1]; g += `<text x="${(PX(q[0]) + 4).toFixed(1)}" y="${(PY(q[1]) + 3.5).toFixed(1)}" font-size="10" fill="${col}">${X(s.end === true ? s.name : s.end)}</text>`; }
    });
    const legend = sp.legend === false ? '' : `<div class="od-lg">${SER.map((s, i) => `<span><i style="color:${s.color || (window.CVW ? rgb(window.CVW.lineColour(SER.length > 1 ? i / (SER.length - 1) : 0, T)) : T.accent)};${s.dash ? 'border-top-style:dashed' : ''}"></i>${X(s.name)}</span>`).join('')}${sp.sub ? `<b>${X(sp.sub)}</b>` : ''}</div>`;
    const yl = sp.yLabel ? `<text transform="translate(11,${(pt + ih / 2).toFixed(0)}) rotate(-90)" text-anchor="middle" font-size="10" fill="${T.muted}">${X(sp.yLabel)}</text>` : '';
    const xl = sp.xLabel ? `<text x="${(pl + iw / 2).toFixed(0)}" y="${H - 3}" text-anchor="middle" font-size="10" fill="${T.muted}">${X(sp.xLabel)}</text>` : '';
    el.innerHTML = legend + `<div style="position:relative"><svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">${g}${yl}${xl}<rect class="od-hov" x="${pl}" y="${pt}" width="${iw}" height="${ih}" fill="transparent"/></svg><div class="od-tip"></div></div>`;
    const svg = el.querySelector('svg'), tip = el.querySelector('.od-tip'), hov = el.querySelector('.od-hov');
    if (hov && SER.length) {
      hov.addEventListener('mousemove', ev => {
        const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * W / r.width;
        const xv = lg ? Math.exp(fx(xlo) + (mx - pl) / iw * (fx(xhi) - fx(xlo))) : xlo + (mx - pl) / iw * (xhi - xlo);
        const rows = SER.map(s => { let best = null, bd = Infinity; s.pts.forEach(p => { if (!fin(p[0]) || !fin(p[1])) return; const d = Math.abs(fx(p[0]) - fx(xv)); if (d < bd) { bd = d; best = p; } }); return best ? `${X(s.name)}: <b>${X(yf(best[1]))}</b>` : ''; }).filter(Boolean);
        const first = SER[0].pts.reduce((a, p) => (fin(p[0]) && Math.abs(fx(p[0]) - fx(xv)) < Math.abs(fx(a[0]) - fx(xv)) ? p : a), SER[0].pts[0]);
        tip.innerHTML = `<div class="muted">${X(xf(first ? first[0] : xv))}</div>` + rows.join('<br>');
        tip.style.display = 'block'; const left = (ev.clientX - r.left) + 12, top = (ev.clientY - r.top) - 10;
        tip.style.left = (left + 160 > r.width ? left - 175 : left) + 'px'; tip.style.top = Math.max(0, top) + 'px';
      });
      hov.addEventListener('mouseleave', () => { tip.style.display = 'none'; });
    }
    return { el, redraw: () => lineChart(el, sp) };
  }

  /* ═══ chrome ═══ */
  const PAGES = [['desk', 'Desk', 'The verdict, the ranked shortlist and the focus board'], ['name', 'Name', 'One name: surface, history, expected move, greeks, dealer gamma, structures'], ['book', 'Book', 'What the desk would do with the shares you own (localhost only)'], ['tables', 'Tables', 'The three legacy tables: Scanner · Strategy Board · Open Interest']];
  function chrome() {
    const I = idx(), cur = S.page === 'strat' ? 'name' : S.page;
    const names = I ? I.names : [];
    return `<div class="od-chrome"><div class="od-pbar"><div class="od-pages">${PAGES.map(p => `<button type="button" class="od-page ${cur === p[0] ? 'active' : ''}" data-od-go="${p[0] === 'desk' ? '#odesk' : p[0] === 'name' ? (S.sym ? '#odesk/' + encodeURIComponent(S.sym) : '#odesk/' + encodeURIComponent(names.length ? names[0].sym : 'NVDA')) : '#odesk/' + p[0]}" title="${X(p[2])}">${p[1]}${p[0] === 'name' && S.sym ? ` <b>${X(ds(S.sym))}</b>` : ''}</button>`).join('')}
      <input class="od-q" list="od-names" placeholder="ticker…" value="${X(S.q)}" data-od-q aria-label="Open a name"><datalist id="od-names">${names.map(r => `<option value="${X(r.sym)}">${X(r.name || '')}</option>`).join('')}</datalist>
      <button type="button" class="od-chip" data-od-guide title="What every number means, how the rules were measured, what this does that TradingView does not">ⓘ Guide</button></div>
      <div class="od-fresh">${I ? `chain <b>${X(dshort(I.chain_date || I.as_of))}</b> · ${names.length} names · built ${X(String(I.built_at || '').replace('T', ' ').slice(0, 16))} UTC` : ''}</div></div></div>`;
  }

  /* ═══ DESK page ═══ */
  const COLS = [
    ['sym', 'Name', '', 'The focus name; click for its page'],
    ['spot', 'Spot', 'num', 'Last close'],
    ['iv30', 'IV30', 'bar', '30-day at-the-money implied volatility, annualised %'],
    ['iv_rank', 'IV rank', 'bar', 'Where today’s IV sits in its own 1-year range (0 = the year’s low, 100 = its high)'],
    ['vrp', 'VRP', 'div', 'IV30 − realized vol of the last 20 sessions, vol points: + = options price more movement than delivered (seller-friendly)'],
    ['term_slope', 'Term', 'div', 'IV(60–90d) − IV(30d): negative = the front month is elevated (event risk)'],
    ['skew_25d', 'Skew', 'div', 'IV of the 25-delta put − 25-delta call: + = downside protection bid'],
    ['exp_move', 'Exp move', 'num', 'Straddle-implied expected move to the near expiry, % of spot'],
    ['days_to_earnings', 'Earn', 'num', 'Days to the next earnings release; ⚠ = inside the near expiry'],
    ['gex_regime', 'Dealer γ', 'chip', 'Dealer gamma regime from the open-interest book: long damps moves, short amplifies them'],
    ['liquidity', 'Liq', 'chip', 'Tradeability: ATM spread and open interest'],
    ['best', 'Best structure', '', 'The engine’s top tradeable structure for this name (history-scored, moment-matched); click the row for its entry card'],
    ['edge', 'Edge', 'div', 'History minus model probability of profit for the best structure, percentage points'],
    ['score', 'Score', 'bar', 'Actionability 0–100: rich/cheap vol, an evidenced structure, term shape, an earnings decision, liquidity (the rules are in the Guide)'],
  ];
  const cellVal = (r, k) => (k === 'edge' ? (r.best ? num(r.best.edge_pp) : null) : k === 'best' ? (r.best ? r.best.structure : '') : k === 'sym' ? r.sym : r[k]);
  function tierRows(I) { const t = S.tier, H = heldSet(); if (t === 'positions' && !H.size) { S.tier = 'all'; return I.names; } return I.names.filter(r => t === 'all' || r.tier === t || (t === 'positions' && H.has(r.sym))); }
  function sortRows(rows) {
    const k = S.sort.key, d = S.sort.dir === 'asc' ? 1 : -1;
    return rows.slice().sort((a, b) => { const va = cellVal(a, k), vb = cellVal(b, k); if (va === vb) return 0; if (va === null || va === undefined || va === '') return 1; if (vb === null || vb === undefined || vb === '') return -1; return (va < vb ? -1 : 1) * d; });
  }
  // Max profit, one lot at expiry. Empty max_profit = a long call leg with no cap. The tooltip gives reward : risk.
  function mpCell(x) {
    const mp = num(x.max_profit), ml = num(x.max_loss);
    if (x.profit_unbounded === true || x.profit_unbounded === 'True' || !fin(mp)) return '<td class="od-num" title="A long call leg keeps gaining as the stock rises: no cap">uncapped</td>';
    const tip = fin(ml) && ml !== 0 ? `Reward : risk ${(mp / Math.abs(ml)).toFixed(2)} : 1 (max profit ÷ max loss)` : 'Loss is uncapped, so there is no reward : risk ratio';
    return `<td class="od-num" title="${tip}">${$$(mp, 0)}</td>`;
  }
  function deskHtml(I) {
    const N = I.names, rich = N.filter(r => r.vol_state === 'rich'), cheap = N.filter(r => r.vol_state === 'cheap'), ern = N.filter(r => fin(num(r.days_to_earnings)) && r.days_to_earnings >= 0 && r.days_to_earnings <= 14);
    const ok = N.filter(r => r.liquidity !== 'avoid'), top = ok.slice().sort((a, b) => (b.score || 0) - (a.score || 0));
    const best3 = top.slice(0, 3).map(r => `<a class="od-link" data-od-go="#odesk/${encodeURIComponent(r.sym)}">${X(ds(r.sym))}</a>${r.best ? ' (' + X(pretty(r.best.structure)) + ')' : ''}`).join(', ');
    const verdict = `<p class="od-verdict">Chain of <b>${X(dshort(I.chain_date || I.as_of))}</b>, ${N.length} focus names: <b>${rich.length}</b> have rich vol (sell premium), <b>${cheap.length}</b> cheap vol (buy it), ${N.length - rich.length - cheap.length} fair; <b>${ern.length}</b> report within 14 days. Highest-conviction today: ${best3 || '—'}. ${N.length - ok.length ? `${N.length - ok.length} names are too illiquid to trade and sit at the bottom.` : ''}</p>`;
    const short = top.slice(0, 8).map(r => {
      const b = r.best || {};
      return `<tr class="od-row-link" data-od-go="${b.structure ? `#odesk/${encodeURIComponent(r.sym)}/s/${encodeURIComponent(b.structure)}${b.expiry ? '/' + encodeURIComponent(b.expiry) : ''}` : `#odesk/${encodeURIComponent(r.sym)}`}">
        <td class="od-name">${X(ds(r.sym))}<small>${X(r.name || '')}</small></td><td>${cc(VOLC, r.vol_state)} ${cc(TERMC, r.term_state)}${r.earnings_inside ? chip('Earnings inside', 'chip-amber', 'earnings land before the near expiry') : ''}</td>
        <td>${b.structure ? `<b>${X(pretty(b.structure))}</b> <span class="muted">${X(b.expiry ? dshort(b.expiry) : '')} (${b.dte || '?'}d)</span>${b.fit === false ? `<br><small class="muted od-cellnote">⚠ trades against the vol verdict — no defined-risk ${r.vol_state === 'rich' ? 'short-vol' : 'long-vol'} row is tradeable tonight</small>` : ''}${b.open_alt ? `<br><small class="muted od-cellnote">uncapped alt: ${X(pretty(b.open_alt.structure))} ${sg(num(b.open_alt.edge_pp))} pp</small>` : ''}` : '<span class="muted">no tradeable structure</span>'}</td>
        <td class="od-num">${b.structure ? (b.credit === true || b.credit === 'True' ? '<span class="od-up">' + $$(Math.abs(num(b.net_cost)), 0) + ' cr</span>' : $$(Math.abs(num(b.net_cost)), 0) + ' db') : '—'}</td>
        <td class="od-num">${b.structure ? (fin(num(b.max_loss)) ? $$(Math.abs(num(b.max_loss)), 0) : 'uncapped') : '—'}</td>
        ${b.structure ? mpCell(b) : '<td class="od-num">—</td>'}
        <td class="od-num">${b.structure ? pc(num(b.p_emp), 0) : '—'}</td><td class="od-num">${b.structure ? sg(num(b.edge_pp)) : '—'}</td>
        <td class="od-why">${(r.reasons || []).slice(0, 3).map(X).join(' · ')}</td><td class="od-num">${bar(num(r.score), 0, 100, { fmt: n0 })}</td></tr>`;
    }).join('');
    const shortlist = `<div class="od-card"><h3>Shortlist <span class="od-sub">top 8 by actionability · click a row for the entry card</span></h3><div class="od-twrap"><table class="od-t"><thead><tr><th>Name</th><th>State</th><th>Best structure</th><th class="od-num">Credit / debit</th><th class="od-num">Max loss</th><th class="od-num" title="Best case at expiry, one lot">Max profit</th><th class="od-num" title="History-based probability of profit">POP</th><th class="od-num" title="History − model, pp">Edge</th><th>Why</th><th class="od-num">Score</th></tr></thead><tbody>${short}</tbody></table></div></div>`;
    if (F.local.data === undefined) loadOpt('local', 'odesk/_local.json');
    const tiers = [['all', 'All'], ['ai_core', 'AI / IT']].concat(heldSet().size ? [['positions', 'Positions']] : []).concat([['other', 'Other sectors']]);
    const views = [['board', 'Board'], ['heat', 'Heat map'], ['term', 'Term curves'], ['smile', 'Smiles']];
    const rows = tierRows(I);
    const chips = `<div class="od-chips"><span class="od-lab">Focus</span>${tiers.map(t => `<button type="button" class="od-chip ${S.tier === t[0] ? 'on' : ''}" data-od-tier="${t[0]}">${t[1]}</button>`).join('')}<span class="od-lab" style="margin-left:10px">View</span>${views.map(v => `<button type="button" class="od-chip ${S.view === v[0] ? 'on' : ''}" data-od-view="${v[0]}">${v[1]}</button>`).join('')}<span class="muted">${rows.length} names</span></div>`;
    let body = '';
    if (S.view === 'board') body = boardHtml(rows);
    else if (S.view === 'heat') body = heatHtml(rows);
    else body = `<div id="od-cross" class="od-chart"><div class="od-note">Loading ${Math.min(rows.length, 24)} names…</div></div><p class="od-note">${S.view === 'term' ? 'At-the-money implied vol by days to expiry, one line per name (the 24 highest-scoring in the focus). A line that falls to the right has event risk in the front; a line well above its peers is the rich one to sell against them.' : 'Implied vol across strikes at the expiry nearest 30 days, one line per name. Steeper on the left = more downside fear priced; a flatter smile = calmer book.'}</p>`;
    return verdict + shortlist + `<div class="od-card"><h3>Focus board <span class="od-sub">every name in the focus universe · sort by any column</span></h3>${chips}${body}</div>`;
  }
  function boardHtml(rows) {
    const R = sortRows(rows);
    const rng = k => { const v = rows.map(r => num(cellVal(r, k))).filter(fin); return v.length ? [Math.min(...v), Math.max(...v)] : [0, 1]; };
    const RG = {}; COLS.forEach(c => { if (c[2] === 'bar' || c[2] === 'div') RG[c[0]] = rng(c[0]); });
    const th = COLS.map(c => `<th class="${c[2] === 'num' || c[2] === 'bar' || c[2] === 'div' ? 'od-num' : ''} ${S.sort.key === c[0] ? 'sorted' : ''}" data-od-sort="${c[0]}" title="${X(c[3])}">${X(c[1])}${S.sort.key === c[0] ? (S.sort.dir === 'asc' ? ' ▲' : ' ▼') : ''}</th>`).join('');
    const tr = R.map(r => `<tr class="od-row-link" data-od-go="#odesk/${encodeURIComponent(r.sym)}">` + COLS.map(c => {
      const k = c[0], v = cellVal(r, k);
      if (k === 'sym') return `<td class="od-name">${X(ds(r.sym))}<small>${X((r.name || '').slice(0, 22))}</small></td>`;
      if (k === 'spot') return `<td class="od-num">${$$(num(v))}</td>`;
      if (k === 'exp_move') return `<td class="od-num">${pc(num(v))}</td>`;
      if (k === 'days_to_earnings') return `<td class="od-num">${fin(num(v)) ? n0(num(v)) + (r.earnings_inside ? ' <span title="earnings before the near expiry">⚠</span>' : '') : '—'}</td>`;
      if (k === 'gex_regime') return `<td>${cc(GEXC, v) || '<span class="muted">—</span>'}</td>`;
      if (k === 'liquidity') return `<td>${cc(LIQC, v)}</td>`;
      if (k === 'best') return `<td>${v ? X(pretty(v)) + (r.best && r.best.dte ? ` <span class="muted">${r.best.dte}d</span>` : '') + (r.best && r.best.fit === false ? ' <span title="trades against the vol verdict: no defined-risk structure on the right side of vol is tradeable tonight">⚠</span>' : '') : '<span class="muted">—</span>'}</td>`;
      if (c[2] === 'bar') return `<td class="od-num">${bar(num(v), k === 'iv_rank' || k === 'score' ? 0 : RG[k][0], k === 'iv_rank' || k === 'score' ? 100 : RG[k][1], { fmt: k === 'score' ? n0 : n1 })}</td>`;
      if (c[2] === 'div') return `<td class="od-num">${bar(num(v), RG[k][0], RG[k][1], { div: true, fmt: v2 => sg(v2) })}</td>`;
      return `<td class="od-num">${n1(num(v))}</td>`;
    }).join('') + '</tr>').join('');
    return `<div class="od-twrap"><table class="od-t"><thead><tr>${th}</tr></thead><tbody>${tr}</tbody></table></div>`;
  }
  const HCOLS = [['iv30', 'IV30'], ['iv_rank', 'IV rank'], ['iv_pctile', 'IV %ile'], ['vrp', 'VRP'], ['iv_chg_5d', 'IV Δ5d'], ['term_slope', 'Term'], ['skew_25d', 'Skew'], ['exp_move', 'Exp move %'], ['days_to_earnings', 'Earn (d)'], ['atm_spread_pct', 'Spread %'], ['edge', 'Edge pp'], ['score', 'Score']];
  function heatHtml(rows) {
    const R = sortRows(rows), Q = {};
    HCOLS.forEach(c => { const v = rows.map(r => num(cellVal(r, c[0]))).filter(fin).sort((a, b) => a - b); Q[c[0]] = v; });
    const kls = (k, v) => { const a = Q[k]; if (!fin(v) || a.length < 3) return ''; let i = 0; while (i < a.length && a[i] <= v) i++; const p = (i - 0.5) / a.length; return p < 0.2 ? 'k0' : p < 0.4 ? 'k1' : p < 0.6 ? 'k2' : p < 0.8 ? 'k3' : 'k4'; };
    const th = `<th data-od-sort="sym" class="${S.sort.key === 'sym' ? 'sorted' : ''}">Name</th>` + HCOLS.map(c => `<th class="od-c ${S.sort.key === c[0] ? 'sorted' : ''}" data-od-sort="${c[0]}">${X(c[1])}</th>`).join('');
    const tr = R.map(r => `<tr class="od-row-link" data-od-go="#odesk/${encodeURIComponent(r.sym)}"><td class="od-name">${X(ds(r.sym))}</td>` + HCOLS.map(c => { const v = num(cellVal(r, c[0])); return `<td class="od-c ${kls(c[0], v)}">${c[0] === 'score' || c[0] === 'days_to_earnings' ? n0(v) : c[0] === 'vrp' || c[0] === 'term_slope' || c[0] === 'skew_25d' || c[0] === 'iv_chg_5d' || c[0] === 'edge' ? sg(v) : n1(v)}</td>`; }).join('') + '</tr>').join('');
    return `<div class="od-twrap"><table class="od-t od-heat"><thead><tr>${th}</tr></thead><tbody>${tr}</tbody></table></div><p class="od-leg">Colour = where the value sits among these names (deep red = lowest fifth, deep green = highest fifth); the number is the value itself. Sort by any column to read a ranking.</p>`;
  }
  function drawCross(I) {
    const box = wrap.querySelector('#od-cross'); if (!box) return;
    const rows = tierRows(I).filter(r => r.liquidity !== 'avoid').sort((a, b) => (b.score || 0) - (a.score || 0)).slice(0, 24);
    const ready = rows.filter(r => NAMES[r.sym] && NAMES[r.sym].data), pending = rows.filter(r => !NAMES[r.sym] || NAMES[r.sym].data === undefined);
    pending.forEach(r => loadName(r.sym));
    if (!ready.length) return;
    const T = tokens();
    if (S.view === 'term') {
      const series = ready.map(r => { const d = NAMES[r.sym].data; return { name: ds(r.sym), pts: (d.expiries || []).filter(e => fin(num(e.atm_iv)) && fin(num(e.dte)) && e.dte > 0).map(e => [e.dte, num(e.atm_iv)]), end: true, width: 1.4 }; }).filter(s => s.pts.length >= 2);
      lineChart(box, { height: 320, xScale: 'log', xLabel: 'days to expiry', yLabel: 'ATM implied vol %', series, xFmt: v => v + 'd', padR: 44, legend: false, sub: pending.length ? `${pending.length} more loading…` : '' });
    } else {
      const series = ready.map(r => { const d = NAMES[r.sym].data, s = d.surface; if (!s || !Array.isArray(s.dte) || !s.dte.length) return null; let bi = 0; s.dte.forEach((v, i) => { if (Math.abs(v - 30) < Math.abs(s.dte[bi] - 30)) bi = i; }); const pts = s.m.map((m, i) => [m, vp(num(s.iv[bi][i]))]).filter(p => fin(p[1])); return pts.length >= 3 ? { name: `${ds(r.sym)} ${s.dte[bi]}d`, pts, end: ds(r.sym), width: 1.4 } : null; }).filter(Boolean);
      lineChart(box, { height: 320, xLabel: 'strike / spot', yLabel: 'implied vol %', series, xFmt: v => v.toFixed(2), padR: 44, legend: false, refs: [{ axis: 'x', v: 1, label: 'at the money' }], sub: pending.length ? `${pending.length} more loading…` : '' });
    }
  }

  /* ═══ NAME page ═══ */
  function kpi(l, v, s, cls) { return `<div class="od-kpi ${cls || ''}"><div class="l">${X(l)}</div><div class="v">${v}</div><div class="s">${s || ''}</div></div>`; }
  function nameHtml(d) {
    const h = d.head || {}, spot = num(d.spot), E = d.earnings || {}, G = d.gamma || {}, best = h.best || null;
    const near = (d.expiries || []).find(e => e.dte >= 7) || (d.expiries || [])[0] || {};
    const rich = h.vol_state === 'rich', cheap = h.vol_state === 'cheap';
    let what = `<b>${X(d.name || d.sym)}</b> (${X(ds(d.sym))}, ${X(h.sector || '')}) at <b>${$$(spot)}</b>: `;
    what += rich ? `vol is <b>RICH</b> — options price ${sg(num(h.vrp))} vol points more movement than the stock delivered over the last 20 sessions (IV30 ${n1(num(h.iv30))} vs realized ${n1(num(h.rv20))}), so the measured edge is to <b>sell premium</b>. `
      : cheap ? `vol is <b>CHEAP</b> — IV30 ${n1(num(h.iv30))} sits at the ${n0(num(h.iv_pctile))}th percentile of its own year (realized ${n1(num(h.rv20))}), so the measured edge is to <b>own options</b>. `
      : `vol is <b>FAIR</b> — IV30 ${n1(num(h.iv30))} vs realized ${n1(num(h.rv20))} (VRP ${sg(num(h.vrp))}), no vol edge either way; a trade here is a view on direction or on an event, not on vol. `;
    if (fin(num(near.exp_move_pct))) what += `The straddle to ${X(dshort(near.expiry))} (${near.dte}d) prices a move of <b>±${pc(num(near.exp_move_pct))}</b> (±${$$(spot * num(near.exp_move_pct) / 100, 0)})${fin(num(h.emp_move_mean)) ? `; the stock’s own mean move over that horizon has been ${pc(num(h.emp_move_mean))}` : ''}. `;
    if (fin(num(E.days_to)) && E.days_to >= 0 && E.days_to <= 45) what += `<b>Earnings in ${E.days_to} days</b>${fin(num(E.implied_event_move_pct)) ? ` — the market prices a ${pc(num(E.implied_event_move_pct))} reaction` : ''}${fin(num(E.exp_move_q50)) ? `, history says ${pc(num(E.exp_move_q50))} (q25–q75 ${pc(num(E.band_q25))}–${pc(num(E.band_q75))})` : ''}${fin(num(E.crush_ratio_expected)) ? `; IV has typically fallen to ${num(E.crush_ratio_expected).toFixed(2)}× after the print` : ''}. `;
    if (G.gex_regime) what += G.gex_regime === 'short_gamma' ? `Dealers are <b>short gamma</b> (their hedging amplifies moves${fin(num(G.gamma_flip)) ? `; they turn long above ${$$(num(G.gamma_flip))}` : ''}). ` : `Dealers are <b>long gamma</b> (their hedging damps moves${fin(num(G.gamma_peak_strike)) ? `; the biggest wall is ${$$(num(G.gamma_peak_strike))}` : ''}). `;
    what += best ? `Best-evidenced structure: <a class="od-link" data-od-go="#odesk/${encodeURIComponent(d.sym)}/s/${encodeURIComponent(best.structure)}${best.expiry ? '/' + encodeURIComponent(best.expiry) : ''}"><b>${X(pretty(best.structure))}</b></a>, ${X(dshort(best.expiry))} (${best.dte}d), POP ${pc(num(best.p_emp), 0)}, edge ${sg(num(best.edge_pp))} pp — open it for the entry card.${best.fit === false ? ` <b>Note:</b> it trades ${h.vol_state === 'rich' ? 'long' : 'short'} vol, against the verdict above — no defined-risk structure on the right side of vol is tradeable tonight, so this is a direction view, not a vol trade.` : ''}${best.open_alt ? ` (The engine’s overall top row is an uncapped <a class="od-link" data-od-go="#odesk/${encodeURIComponent(d.sym)}/s/${encodeURIComponent(best.open_alt.structure)}${best.open_alt.expiry ? '/' + encodeURIComponent(best.open_alt.expiry) : ''}">${X(pretty(best.open_alt.structure))}</a>, edge ${sg(num(best.open_alt.edge_pp))} pp — shown second because its loss is unlimited.)` : ''}` : 'No tradeable structure clears the engine’s gates today.';
    const kp = `<div class="od-kpis">
      ${kpi('IV30 vs RV20', `${n1(num(h.iv30))} <span class="muted">/</span> ${n1(num(h.rv20))}`, `VRP ${sg(num(h.vrp))} · ${X(VOLC[h.vol_state] ? VOLC[h.vol_state][0] : '')}`, rich ? 'rich' : cheap ? 'cheap' : '')}
      ${kpi('IV rank · %ile', `${n0(num(h.iv_rank))} <span class="muted">·</span> ${n0(num(h.iv_pctile))}`, `Δ5d ${sg(num(h.iv_chg_5d))} pts · 1y of IBKR IV`)}
      ${kpi('Expected move', fin(num(near.exp_move_pct)) ? '±' + pc(num(near.exp_move_pct)) : '—', `to ${X(dshort(near.expiry || ''))} (${near.dte || '?'}d) · ±${$$(spot * (num(near.exp_move_pct) || 0) / 100, 0)}`)}
      ${kpi('Term · skew', `${sg(num(h.term_slope))} <span class="muted">·</span> ${sg(num(h.skew_25d))}`, `${X(TERMC[h.term_state] ? TERMC[h.term_state][0] : '')} · 25Δ put − call`)}
      ${kpi('Earnings', fin(num(E.days_to)) ? `${E.days_to}d` : '—', fin(num(E.implied_event_move_pct)) ? `priced ${pc(num(E.implied_event_move_pct))} · hist ${pc(num(E.exp_move_q50))}` : (E.report_date ? X(dshort(E.report_date)) : 'no date'), fin(num(E.days_to)) && E.days_to <= 21 ? 'warn' : '')}
      ${kpi('Dealer gamma', G.gex_regime ? (G.gex_regime === 'short_gamma' ? 'Short' : 'Long') : '—', `${fin(num(G.gex_1pct_musd)) ? '$' + n1(num(G.gex_1pct_musd)) + 'm per 1%' : ''}${fin(num(G.gamma_flip)) ? ' · flip ' + $$(num(G.gamma_flip), 0) : ''}`, G.gex_regime === 'short_gamma' ? 'cheap' : G.gex_regime === 'long_gamma' ? 'rich' : '')}
      ${kpi('Liquidity', X(LIQC[h.liquidity] ? LIQC[h.liquidity][0] : '—'), `ATM spread ${pc(num(h.atm_spread_pct))} · OI ${n0(num(h.oi_total))}`, h.liquidity === 'avoid' ? 'cheap' : '')}
      ${kpi('Score', n0(num(h.score)), (h.reasons || []).slice(0, 2).map(X).join(' · '))}
    </div>`;
    const okSurf = d.surface && Array.isArray(d.surface.dte) && d.surface.dte.length >= 2;
    const surf = `<div class="od-card"><h3>Volatility surface <span class="od-sub">implied vol by strike (as a share of spot) and expiry · ${okSurf ? d.surface.dte.length + ' expiries, ' + ((d.surface.pts || []).length) + ' quotes' : 'not enough strikes banked yet'}</span></h3>
      <p class="od-read">${okSurf ? surfRead(d) : 'The nightly job banks only a few strikes per expiry for this name; the vol-surface lane is widening the chains (state/LANE_p2-strikes.md). The term structure below still reads from the at-the-money quotes.'}</p>
      <div id="od-surf" class="od-chart"></div></div>`;
    const term = `<div class="od-card"><h3>Term structure <span class="od-sub">at-the-money IV by expiry, with realized vol for reference</span></h3><p class="od-read">${termRead(d)}</p><div id="od-term" class="od-chart"></div></div>`;
    const hist = `<div class="od-card"><h3>IV history &amp; realized-vol cone <span class="od-sub">one year of 30-day IV vs the vol the stock delivered</span></h3><p class="od-read">${histRead(d)}</p><div id="od-hist" class="od-chart"></div></div>`;
    const cone = `<div class="od-card"><h3>Expected move <span class="od-sub">where the options say the stock can be, by expiry</span></h3><p class="od-read">${coneRead(d)}</p><div id="od-cone" class="od-chart"></div></div>`;
    const ladder = ladderHtml(d);
    const walls = `<div class="od-card"><h3>Open interest &amp; dealer gamma <span class="od-sub">contracts open by strike, all banked expiries</span></h3><p class="od-read">${wallsRead(d)}</p><div id="od-walls" class="od-chart"></div></div>`;
    const structs = structsHtml(d);
    const picks = picksHtml(d);
    return `<div class="od-crumb"><a class="od-link" data-od-go="#odesk">Desk</a> › <b>${X(ds(d.sym))}</b> <span class="muted">· ${X(d.name || '')} · ${X(h.sector || '')} · chain ${X(dshort(d.chain_date || d.as_of))}</span></div>
      <p class="od-verdict">${what}</p>${kp}<div class="od-grid2">${surf}${term}${hist}${cone}</div>${ladder}<div class="od-grid2">${walls}${structs}</div>${picks}`;
  }
  function surfRead(d) {
    const s = d.surface, spot = num(d.spot); let bi = 0; s.dte.forEach((v, i) => { if (Math.abs(v - 30) < Math.abs(s.dte[bi] - 30)) bi = i; });
    const row = s.iv[bi] || [], at = v => { let b = -1, bd = 1; s.m.forEach((m, i) => { if (fin(num(row[i])) && Math.abs(m - v) < bd) { bd = Math.abs(m - v); b = i; } }); return b >= 0 && bd <= 0.026 ? vp(num(row[b])) : null; };
    const atm = at(1), p10 = at(0.9), c10 = at(1.1);
    let t = `At ${s.dte[bi]} days: at-the-money IV <b>${n1(atm)}</b>`;
    if (fin(p10) && fin(atm)) t += `, 10% OTM puts ${sg(p10 - atm)} pts ${p10 > atm ? 'dearer' : 'cheaper'}`;
    if (fin(c10) && fin(atm)) t += `, 10% OTM calls ${sg(c10 - atm)} pts ${c10 > atm ? 'dearer' : 'cheaper'}`;
    t += '. Smiles: one line per expiry (left = puts below spot, right = calls above). Heat map and 3D are the same grid; empty cells have no quote nearby — nothing is interpolated.';
    return t;
  }
  function termRead(d) {
    const h = d.head || {}, ex = (d.expiries || []).filter(e => fin(num(e.atm_iv)));
    if (ex.length < 2) return 'Fewer than two expiries with an at-the-money quote.';
    const a = ex[0], b = ex[ex.length - 1];
    return `From <b>${n1(num(a.atm_iv))}</b> at ${a.dte}d to <b>${n1(num(b.atm_iv))}</b> at ${b.dte}d: ${X(TERMC[h.term_state] ? TERMC[h.term_state][2] : '')}. Realized 20d ${n1(num(h.rv20))} / 60d ${n1(num(h.rv60))} drawn as reference lines — expiries above them are where the premium is.`;
  }
  function histRead(d) {
    const h = d.head || {}, H = d.iv_hist || {}, iv = (H.iv || []).filter(fin);
    if (!iv.length) return 'No IV history banked for this name.';
    const lo = Math.min(...iv), hi = Math.max(...iv);
    return `IV30 ranged <b>${n1(lo)}–${n1(hi)}</b> over the year; today ${n1(num(h.iv30))} = rank ${n0(num(h.iv_rank))}, percentile ${n0(num(h.iv_pctile))}. The cone view shows the range of realized vol the stock delivered over 10- to 120-day windows (box = middle half) with today’s values as dots and IV30 as the line: IV above the box is premium you are paid for.`;
  }
  function coneRead(d) {
    const ex = (d.expiries || []).filter(e => fin(num(e.exp_move_pct))), E = d.earnings || {}, spot = num(d.spot);
    if (!ex.length) return 'No at-the-money straddle to price the move from.';
    const far = ex[ex.length - 1];
    return `The straddle says ±${pc(num(ex[0].exp_move_pct))} by ${X(dshort(ex[0].expiry))} and ±${pc(num(far.exp_move_pct))} (${$$(spot * (1 - num(far.exp_move_pct) / 100), 0)}–${$$(spot * (1 + num(far.exp_move_pct) / 100), 0)}) by ${X(dshort(far.expiry))}. The dark band is one expected move (the straddle price), the light band two; the stock lands inside the dark band roughly two times in three if the options are priced right.${fin(num(E.days_to)) && E.days_to >= 0 && E.days_to <= far.dte ? ' Earnings are marked.' : ''}`;
  }
  function wallsRead(d) {
    const G = d.gamma || {}; if (!G.gex_regime && !fin(num(G.c_strike))) return 'No open-interest book banked for this name (the OI tab needs a full IBKR walk).';
    return `Largest call wall <b>${$$(num(G.c_strike), 0)}</b> (${n0(num(G.c_oi))} open), largest put wall <b>${$$(num(G.p_strike), 0)}</b> (${n0(num(G.p_oi))}); put/call ${fin(num(G.pc_ratio)) ? num(G.pc_ratio).toFixed(2) : '—'}. ${G.gex_regime === 'short_gamma' ? 'Dealers are net short gamma: moves get amplified, so expect follow-through rather than pinning.' : G.gex_regime === 'long_gamma' ? 'Dealers are net long gamma: moves get damped and the stock tends to pin near the big strikes into expiry.' : ''}${fin(num(G.max_pain)) ? ` Max pain ${$$(num(G.max_pain), 0)} (a folk level: assumes all OI is held to expiry).` : ''}`;
  }
  function ladderHtml(d) {
    const ex = d.chain || [], spot = num(d.spot), r = num(d.r);
    if (!ex.length) return '';
    if (!S.exp || !ex.some(e => e.expiry === S.exp)) { const m = ex.find(e => e.dte >= 20) || ex[0]; S.exp = m.expiry; }
    const E = ex.find(e => e.expiry === S.exp), chips = ex.map(e => `<button type="button" class="od-chip ${e.expiry === S.exp ? 'on' : ''}" data-od-exp="${X(e.expiry)}">${X(dshort(e.expiry))} <span class="muted">${e.dte}d</span></button>`).join('');
    const C = {}, P = {}; (E.rows || []).forEach(q => { (q[1] === 'C' ? C : P)[q[0]] = q; });
    const strikes = Object.keys(Object.assign({}, C, P)).map(Number).filter(k => k >= spot * 0.8 && k <= spot * 1.2).sort((a, b) => a - b);
    let near = strikes.length ? strikes.reduce((a, k) => (Math.abs(k - spot) < Math.abs(a - spot) ? k : a), strikes[0]) : null;
    const T = E.dte / 365;
    const cell = (q, right, K) => {
      if (!q) return '<td class="od-num muted">—</td><td class="od-num muted">—</td><td class="od-num muted">—</td><td class="od-num muted">—</td><td class="od-num muted">—</td><td class="od-num muted">—</td>';
      const g = OS ? OS.bs(right, spot, K, vp(num(q[6])), T, r) : null;
      return `<td class="od-num">${fin(num(q[4])) ? $$(num(q[4])) : '—'}</td><td class="od-num">${n1(vp(num(q[6])))}</td><td class="od-num">${g ? g.delta.toFixed(2) : fin(num(q[9])) ? num(q[9]).toFixed(2) : '—'}</td><td class="od-num">${g ? g.gamma.toFixed(3) : '—'}</td><td class="od-num">${g ? g.theta.toFixed(2) : '—'}</td><td class="od-num">${g ? g.vega.toFixed(2) : '—'}</td><td class="od-num">${n0(num(q[7]))}</td>`;
    };
    const rows = strikes.slice(Math.max(0, strikes.indexOf(near) - 12), strikes.indexOf(near) + 13).map(K => `<tr class="${K === near ? 'od-self' : ''}">${cell(C[K], 'C', K)}<td class="od-num" style="font-weight:650">${$$(K, K >= 100 ? 0 : 2)}</td>${cell(P[K], 'P', K)}</tr>`).join('');
    return `<div class="od-card"><h3>Greeks ladder <span class="od-sub">${X(dshort(E.expiry))} · ${E.dte} days · per contract (×100 shares) · theta per day, vega per vol point</span></h3>
      <div class="od-chips"><span class="od-lab">Expiry</span>${chips}</div>
      <div class="od-twrap"><table class="od-t"><thead><tr><th colspan="7" style="text-align:center">CALLS</th><th class="od-num">Strike</th><th colspan="7" style="text-align:center">PUTS</th></tr><tr><th class="od-num">Mid</th><th class="od-num">IV</th><th class="od-num">Δ</th><th class="od-num">Γ</th><th class="od-num">Θ</th><th class="od-num">V</th><th class="od-num">OI</th><th></th><th class="od-num">Mid</th><th class="od-num">IV</th><th class="od-num">Δ</th><th class="od-num">Γ</th><th class="od-num">Θ</th><th class="od-num">V</th><th class="od-num">OI</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="od-note">Δ: how much the option moves per $1 in the stock (and roughly the chance it finishes in the money). Γ: how fast Δ changes. Θ: what a day costs the holder. V: what one vol point is worth. Greeks are Black-Scholes from the banked IV; the highlighted row is at the money.</p></div>`;
  }
  function structsHtml(d) {
    const R = (d.structures || []).slice().sort((a, b) => (num(a.rank) || 999) - (num(b.rank) || 999));
    if (!R.length) return `<div class="od-card"><h3>Structures</h3><p class="od-note">The strategy board has no rows for this name (it needs a full IBKR chain walk).</p></div>`;
    const tr = R.map(x => { const cr = x.credit === true || x.credit === 'True', trd = !(x.tradeable === false || x.tradeable === 'False'); return `<tr class="od-row-link ${trd ? '' : 'muted'}" data-od-go="#odesk/${encodeURIComponent(d.sym)}/s/${encodeURIComponent(x.structure)}/${encodeURIComponent(x.expiry || '')}"><td class="od-name">${X(pretty(x.structure))}<small class="od-desc">${X(OS && OS.DICT[x.structure] ? OS.DICT[x.structure][3] : x.direction || '')}</small></td><td class="od-nw">${X(dshort(x.expiry))} <span class="muted">${x.dte}d</span></td><td class="od-num">${cr ? '<span class="od-up">' + $$(Math.abs(num(x.net_cost)), 0) + ' cr</span>' : $$(Math.abs(num(x.net_cost)), 0) + ' db'}</td><td class="od-num">${x.loss_unbounded === true || x.loss_unbounded === 'True' ? 'uncapped' : $$(Math.abs(num(x.max_loss)), 0)}</td>${mpCell(x)}<td class="od-num">${pc(num(x.p_emp), 0)}</td><td class="od-num">${sg(num(x.edge_pp))}</td><td class="od-num">${fin(num(x.ev_on_risk)) ? sg(num(x.ev_on_risk) * 100, 0) + '¢' : '—'}</td><td class="od-num">${sg(num(x.theta), 0)}</td><td class="od-num">${sg(num(x.vega), 0)}</td><td>${trd ? chip('ok', 'chip-green') : chip(String(x.gate || 'no'), 'chip-red', 'the engine’s liquidity / evidence gate')}</td></tr>`; }).join('');
    return `<div class="od-card"><h3>Structures ranked <span class="od-sub">every template priced off this chain, scored on the name’s own history · click for the entry card</span></h3><div class="od-twrap"><table class="od-t"><thead><tr><th>Structure</th><th>Expiry</th><th class="od-num">Cr / db</th><th class="od-num">Max loss</th><th class="od-num" title="best case at expiry, one lot">Max profit</th><th class="od-num" title="history-based probability of profit">POP</th><th class="od-num" title="history − model, pp">Edge</th><th class="od-num" title="expected value per $ risked">EV/$</th><th class="od-num" title="$ per day, one lot">Θ</th><th class="od-num" title="$ per vol point, one lot">V</th><th>Trade</th></tr></thead><tbody>${tr}</tbody></table></div></div>`;
  }
  function picksHtml(d) {
    const P = (d.picks || []).filter(p => !(p.expired === true || p.expired === 'True'));
    if (!P.length) return '';
    return `<div class="od-card"><h3>Open Options Picks on this name <span class="od-sub">from the nightly Picks engine, scored forward</span></h3><div class="od-twrap"><table class="od-t"><thead><tr><th>Structure</th><th>Legs</th><th>Expiry</th><th class="od-num">P&amp;L if expired now</th><th>Verdict</th></tr></thead><tbody>${P.map(p => `<tr><td>${X(pretty(p.strategy))}</td><td>${X(OS ? OS.legsOf(p).map(l => (l.qty > 0 ? '+' : '−') + Math.abs(l.qty) + ' ' + (l.right === 'S' ? 'stk' : l.strike + l.right)).join(' ') : '')}</td><td>${X(dshort(p.exp_date))}</td><td class="od-num">${$$(num(p.pnl_if_expiry_now), 0)}</td><td>${X(p.verdict || '')}</td></tr>`).join('')}</tbody></table></div></div>`;
  }
  function drawName(d) {
    const T = tokens(), spot = num(d.spot), h = d.head || {};
    /* surface: prefer the deeper public surface file when it has more expiries */
    let s = d.surface, V = F.vols.data && F.vols.data.names && (F.vols.data.names[d.sym] || F.vols.data.names[ds(d.sym)]);
    if (F.vols.data === undefined) loadOpt('vols', 'vol_surfaces.json');
    if (V && Array.isArray(V.dte) && (!s || V.dte.length > (s.dte || []).length)) s = { m: F.vols.data.m, dte: V.dte, expiry: V.expiry, iv: V.iv, pts: V.pts };
    const sb = wrap.querySelector('#od-surf');
    if (sb && s && Array.isArray(s.dte) && s.dte.length >= 2 && cvwOn()) {
      const grid = { x: s.m, y: s.dte, z: s.iv.map(r => r.map(v => vp(num(v)))), xLabel: 'strike / spot', yLabel: 'days to expiry', zLabel: 'IV %', xFmt: v => (+v).toFixed(2), yFmt: v => v + 'd', zFmt: v => n1(v), points: (s.pts || []).map(p => ({ x: p[0], y: p[1], z: vp(num(p[2])) })) };
      window.CVW.gridViews(sb, { id: 'odesk-surf', grid, primary: 'curves', labels: { curves: 'Smiles', heat: 'Heat map', '3d': '3D' }, curves: { by: 'row', height: 250, lineName: v => v + 'd', labels: false, ref: [{ axis: 'h', v: 1, label: 'ATM' }] }, heat: { numbers: 'auto' }, surface: { height: 300, yScale: 'sqrt' } });
    } else if (sb && s && Array.isArray(s.dte) && s.dte.length >= 2) { const ex = s.dte.map((d, i) => ({ d, i })); lineChart(sb, { height: 250, xLabel: 'strike / spot', yLabel: 'IV %', xFmt: v => (+v).toFixed(2), series: ex.map(e => ({ name: e.d + 'd', pts: s.m.map((m, j) => [m, vp(num(s.iv[e.i][j]))]).filter(q => fin(q[1])) })).filter(q => q.pts.length >= 2), refs: [{ axis: 'x', v: 1, label: 'ATM' }] }); } else if (sb) sb.innerHTML = '';
    const tb = wrap.querySelector('#od-term');
    if (tb) { const ex = (d.expiries || []).filter(e => fin(num(e.atm_iv)) && e.dte > 0); lineChart(tb, { height: 200, xScale: 'log', xLabel: 'days to expiry', yLabel: 'IV %', xFmt: v => v + 'd', series: [{ name: 'ATM IV', pts: ex.map(e => [e.dte, num(e.atm_iv)]), dots: true, color: T.accent, width: 2 }, { name: '25Δ put IV', pts: ex.filter(e => fin(num(e.put25_iv))).map(e => [e.dte, num(e.put25_iv)]), color: rgb(T.bear), width: 1.2, dash: '4 3' }, { name: '25Δ call IV', pts: ex.filter(e => fin(num(e.call25_iv))).map(e => [e.dte, num(e.call25_iv)]), color: rgb(T.bull), width: 1.2, dash: '4 3' }], refs: [{ axis: 'y', v: num(h.rv20), label: 'RV20 ' + n1(num(h.rv20)) }, { axis: 'y', v: num(h.rv60), label: 'RV60 ' + n1(num(h.rv60)) }] }); }
    const hb = wrap.querySelector('#od-hist');
    if (hb) {
      const H = d.iv_hist || {}, C = d.rv_cone || {};
      const histDraw = b => { const n = (H.dates || []).length; lineChart(b, { height: 220, xLabel: 'sessions ago', yLabel: 'vol %', xFmt: v => (v === 0 ? 'now' : Math.abs(v) + ''), series: [{ name: 'IV30 (IBKR)', pts: (H.iv || []).map((v, i) => [i - n + 1, num(v)]), color: T.accent, width: 1.8 }, { name: 'realized 30d', pts: (H.hv || []).map((v, i) => [i - n + 1, num(v)]), color: T.ref, width: 1.3 }], refs: [{ axis: 'y', v: num(h.iv30), label: 'IV30 today ' + n1(num(h.iv30)) }] }); };
      const coneDraw = b => { const W = C.windows || []; lineChart(b, { height: 220, xLabel: 'window (sessions)', yLabel: 'realized vol %', xFmt: v => v + 'd', xTicks: W, bands: [{ pts: W.map((w, i) => [w, num(C.min[i]), num(C.max[i])]), color: T.accent, opacity: 0.1 }, { pts: W.map((w, i) => [w, num(C.q25[i]), num(C.q75[i])]), color: T.accent, opacity: 0.22 }], series: [{ name: 'median (2y)', pts: W.map((w, i) => [w, num(C.med[i])]), color: T.accent, width: 1.6 }, { name: 'now', pts: W.map((w, i) => [w, num(C.now[i])]), color: T.ref, width: 1.4, dots: true }], refs: [{ axis: 'y', v: num(h.iv30), label: 'IV30 ' + n1(num(h.iv30)) }] }); };
      if (cvwOn() && C.windows && C.windows.length) window.CVW.mount(hb, { id: 'odesk-hist', primary: 'hist', views: [{ key: 'hist', label: 'IV history', draw: histDraw }, { key: 'cone', label: 'Realized-vol cone', draw: coneDraw }] }); else histDraw(hb);
    }
    const cb = wrap.querySelector('#od-cone');
    if (cb) {
      const P = d.px_hist || {}, dates = P.dates || [], last = dates.length ? new Date(dates[dates.length - 1] + 'T00:00:00Z') : new Date();
      const dayOf = s => Math.round((new Date(s + 'T00:00:00Z') - last) / 864e5);
      const ex = (d.expiries || []).filter(e => fin(num(e.exp_move_pct)) && e.dte > 0).sort((a, b) => a.dte - b.dte);
      const b1 = [[0, spot, spot]].concat(ex.map(e => [e.dte, spot * (1 - num(e.exp_move_pct) / 100), spot * (1 + num(e.exp_move_pct) / 100)]));
      const b2 = [[0, spot, spot]].concat(ex.map(e => [e.dte, spot * (1 - 2 * num(e.exp_move_pct) / 100), spot * (1 + 2 * num(e.exp_move_pct) / 100)]));
      const E = d.earnings || {}, marks = fin(num(E.days_to)) && E.days_to >= 0 && ex.length && E.days_to <= ex[ex.length - 1].dte ? [{ x: E.days_to, label: 'earnings' }] : [];
      lineChart(cb, { height: 230, xLabel: 'calendar days from today', yLabel: 'price', xFmt: v => (v === 0 ? 'today' : (v > 0 ? '+' : '') + v + 'd'), yFmt: v => '$' + (v >= 100 ? v.toFixed(0) : v.toFixed(1)), series: [{ name: 'close (90 sessions)', pts: dates.map((s, i) => [dayOf(s), num(P.close[i])]), color: T.text, width: 1.4 }, { name: 'one expected move', pts: b1.map(p => [p[0], p[2]]), color: T.accent, width: 1, dots: true }, { name: 'two expected moves', pts: b2.map(p => [p[0], p[2]]), color: T.accent, width: 0.6, dash: '3 3' }], bands: [{ pts: b2, color: T.accent, opacity: 0.08 }, { pts: b1, color: T.accent, opacity: 0.2 }], refs: [{ axis: 'x', v: 0 }, { axis: 'y', v: spot, label: 'spot ' + $$(spot) }], marks });
    }
    const wb = wrap.querySelector('#od-walls');
    if (wb) {
      const O = (d.oi_by_strike || []).filter(q => fin(num(q[0])) && q[0] >= spot * 0.7 && q[0] <= spot * 1.3), G = d.gamma || {};
      if (!O.length) wb.innerHTML = '<div class="od-note">No open-interest book by strike.</div>';
      else {
        const W = Math.max(wb.clientWidth || 500, 300), Hh = 220, pl = 46, pr = 10, pt = 8, pb = 26, iw = W - pl - pr, ih = Hh - pt - pb;
        const mx = Math.max(...O.map(q => Math.max(num(q[1]) || 0, num(q[2]) || 0)), 1), xlo = Math.min(...O.map(q => q[0])), xhi = Math.max(...O.map(q => q[0]));
        const PX = v => pl + (v - xlo) / ((xhi - xlo) || 1) * iw, mid = pt + ih / 2, bw = Math.max(2, iw / O.length * 0.7);
        let g = `<line x1="${pl}" x2="${W - pr}" y1="${mid}" y2="${mid}" stroke="${T.grid}"/>`;
        O.forEach(q => { const c = (num(q[1]) || 0) / mx * ih / 2, p = (num(q[2]) || 0) / mx * ih / 2; g += `<rect x="${(PX(q[0]) - bw / 2).toFixed(1)}" y="${(mid - c).toFixed(1)}" width="${bw.toFixed(1)}" height="${c.toFixed(1)}" fill="${rgb(T.bull)}" opacity=".8"><title>${$$(q[0], 0)}: calls ${n0(num(q[1]))} · puts ${n0(num(q[2]))}</title></rect><rect x="${(PX(q[0]) - bw / 2).toFixed(1)}" y="${mid}" width="${bw.toFixed(1)}" height="${p.toFixed(1)}" fill="${rgb(T.bear)}" opacity=".8"><title>${$$(q[0], 0)}: calls ${n0(num(q[1]))} · puts ${n0(num(q[2]))}</title></rect>`; });
        const vl = (v, label, col) => (fin(v) && v >= xlo && v <= xhi ? `<line x1="${PX(v).toFixed(1)}" x2="${PX(v).toFixed(1)}" y1="${pt}" y2="${Hh - pb}" stroke="${col}" stroke-dasharray="4 3"/><text x="${(PX(v) + 3).toFixed(1)}" y="${pt + 10}" font-size="10" fill="${col}">${X(label)}</text>` : '');
        g += vl(spot, 'spot', T.text) + vl(num(G.gamma_flip), 'γ flip', T.ref) + vl(num(G.gamma_peak_strike), 'γ peak', T.ref);
        nice(xlo, xhi, 6).forEach(v => { g += `<text x="${PX(v).toFixed(1)}" y="${Hh - pb + 13}" text-anchor="middle" font-size="10" fill="${T.muted}">${$$(v, 0)}</text>`; });
        g += `<text x="${pl - 4}" y="${pt + 12}" text-anchor="end" font-size="10" fill="${rgb(T.bull)}">calls</text><text x="${pl - 4}" y="${Hh - pb - 4}" text-anchor="end" font-size="10" fill="${rgb(T.bear)}">puts</text>`;
        wb.innerHTML = `<svg viewBox="0 0 ${W} ${Hh}" width="${W}" height="${Hh}">${g}</svg>`;
      }
    }
  }

  /* ═══ BOOK page ═══ */
  /* the option leg(s) alone, for shares already owned: the engine's net_cost includes buying the 100 shares */
  function optPrem(x) { const L = OS ? OS.legsOf(x).filter(l => l.right !== 'S') : []; if (!L.length) return ''; const c = L.reduce((a, l) => a + l.qty * (fin(l.price) ? l.price : 0) * 100, 0); return (c < 0 ? '<span class="od-up">' + $$(-c, 0) + ' credit</span>' : $$(c, 0) + ' premium') + ' on the option alone'; }
  function bookHtml() {
    const B = F.book.data;
    if (F.book.data === undefined) { loadOpt('book', 'book.json'); return `<div class="placeholder">Loading the book…</div>`; }
    if (!B) return `<div class="od-card"><h3>Book</h3><p class="od-read">The live IBKR book is private: it is read from web/data/book.json on localhost only and never published.${isLocal ? ' The file is missing or empty — fetch_book.py runs with the close job.' : ''}</p></div>`;
    const rows = Array.isArray(B.rows) ? B.rows : (Array.isArray(B) ? B : []);
    const I = idx(); const tr = rows.map(p => {
      const sym = p.sym, r = I ? rowOf(sym) : null, N = NAMES[sym]; if (r && !N) loadName(sym);
      const d = N && N.data, ov = d ? (d.structures || []).filter(x => x.structure === 'covered_call' || x.structure === 'protective_put') : [];
      return `<tr><td class="od-name">${r ? `<a class="od-link" data-od-go="#odesk/${encodeURIComponent(sym)}">${X(ds(sym))}</a>` : X(ds(sym))}<small>${X(p.label || p.name || '')}</small></td><td>${X(p.kind || '')}${p.opt ? ' ' + X(String(p.opt)) : ''}</td><td class="od-num">${n0(num(p.qty))}</td><td class="od-num">${$$(num(p.mv), 0)}</td><td>${r ? cc(VOLC, r.vol_state) + ' ' + (fin(num(r.days_to_earnings)) ? chip('earn ' + r.days_to_earnings + 'd', r.days_to_earnings <= 21 ? 'chip-amber' : 'chip-grey') : '') : '<span class="muted">not in the focus universe</span>'}</td><td>${ov.length ? ov.map(x => `<a class="od-link" data-od-go="#odesk/${encodeURIComponent(sym)}/s/${encodeURIComponent(x.structure)}/${encodeURIComponent(x.expiry || '')}">${X(pretty(x.structure))} ${X(dshort(x.expiry))} ${optPrem(x)} · POP ${pc(num(x.p_emp), 0)}</a>`).join('<br>') : (!r ? '—' : (N && N.data !== undefined) ? `<span class="muted">no covered call or protective put among tonight’s ranked structures — </span><a class="od-link" data-od-go="#odesk/${encodeURIComponent(sym)}">open ${X(ds(sym))}</a>` : '<span class="muted">loading…</span>')}</td></tr>`;
    }).join('');
    const mv = rows.reduce((a, p) => a + (num(p.mv) || 0), 0);
    return `<div class="od-crumb"><a class="od-link" data-od-go="#odesk">Desk</a> › <b>Book</b> <span class="muted">· IBKR positions as of ${X(dshort(B.as_of || ''))} · localhost only</span></div>
      <p class="od-verdict">${rows.length} positions, ${$$(mv, 0)} at IBKR’s marks. For each holding in the focus universe the desk shows its vol state and the two stock overlays priced tonight — a <b>covered call</b> (income, upside capped) and a <b>protective put</b> (a floor) — with the entry card one click away. The rule of the book: options are 5% of capital.</p>
      <div class="od-card"><div class="od-twrap"><table class="od-t"><thead><tr><th>Position</th><th>Kind</th><th class="od-num">Qty</th><th class="od-num">Value</th><th>Vol state</th><th>Overlays priced tonight</th></tr></thead><tbody>${tr}</tbody></table></div></div>`;
  }

  /* ═══ TABLES page ═══ */
  function tablesHtml() {
    const T3 = [['options', 'Options Scanner', 'Every US name with a chain: IV30, IV rank, VRP, term, skew, expected vs delivered move, wing pricing, liquidity — 480 rows, 30 columns.'], ['optstrat', 'Strategy Board', 'Every structure template priced off every banked chain, scored on history — 3,000+ rows.'], ['oi', 'Open Interest', 'The open-interest book per name: walls, dealer gamma, flip and peak strikes, max pain.']];
    return `<div class="od-crumb"><a class="od-link" data-od-go="#odesk">Desk</a> › <b>Tables</b></div><p class="od-verdict">The three tables the Desk replaced are still here, unchanged, for the whole universe. The Desk reads the same files for the focus names only.</p>
      <div class="od-grid2">${T3.map(t => `<div class="od-card"><h3>${X(t[1])}</h3><p class="od-read">${X(t[2])}</p><button type="button" class="od-chip" data-od-tab="${t[0]}">Open ${X(t[1])} →</button></div>`).join('')}</div>`;
  }

  /* ═══ GUIDE ═══ */
  function guideHtml() {
    const I = idx() || {};
    return `<div class="od-drawer" id="od-guide"><h2>Options Desk — guide <button type="button" class="od-x" data-od-guide>close</button></h2>
      <h3>What the numbers mean</h3><dl>
      <dt>IV30</dt><dd>30-day at-the-money implied volatility: the annualised move the options are priced for. 40 = the market expects ±40% a year, about ±2.5% a day.</dd>
      <dt>RV20 / RV60</dt><dd>Realized volatility: the move the stock actually delivered over the last 20 / 60 sessions.</dd>
      <dt>VRP</dt><dd>Variance risk premium = IV30 − RV20. Positive: options cost more than the stock moves. The audit of 2026-09-24 measured sellers earning +1.28 vol points when VRP ≥ 8.</dd>
      <dt>IV rank / IV %ile</dt><dd>Rank: where today’s IV sits between the year’s low (0) and high (100). Percentile: the share of the year spent below today. Buying at %ile ≤ 10 measured +1.91 points of edge (95% range +0.16 to +4.03, audit of 2026-09-24).</dd>
      <dt>Term</dt><dd>IV(60–90d) − IV(30d). Negative = the front is elevated: an event is priced.</dd>
      <dt>Skew (25Δ)</dt><dd>IV of the 25-delta put minus the 25-delta call. Positive = downside protection is bid.</dd>
      <dt>Expected move</dt><dd>The at-the-money straddle price ÷ spot: the average absolute move the options are priced for by that expiry.</dd>
      <dt>Dealer gamma</dt><dd>Estimated from the open-interest book assuming dealers are short what customers own. Long: dealer hedging damps moves. Short: it amplifies them. An assumption, not a measurement.</dd>
      <dt>POP (history) / model / Edge</dt><dd>History: share of past windows (moment-matched to today’s IV) in which the structure finished profitable. Model: the lognormal answer. Edge = history − model, in points.</dd>
      <dt>EV/$</dt><dd>Average P&amp;L per dollar of maximum loss, from the same history.</dd></dl>
      <h3>Rules behind the Desk (all measured on this platform)</h3>
      <p>Rich vol = VRP ≥ +8. Cheap vol = IV %ile ≤ 10 or VRP ≤ −2. Everything else is "fair" and the Desk says so. Liquidity: avoid if ATM spread &gt; 12% of mid or &lt; 5,000 contracts open; thin if spread &gt; 4% or &lt; 20,000 open.</p>
      <p>Score (0–100): +25 rich or cheap vol (+10 more at the extremes), +20 an evidenced structure with ≥ 2 pp edge (+10 at ≥ 5), +10 inverted or steep term, +10 earnings within 21 days, +5 a position you hold, −25 illiquid, −10 thin, −15 short premium into an earnings print.</p>
      ${I.method ? `<p class="muted">${X(String(I.method)).slice(0, 600)}</p>` : ''}
      <h3>What a desk does that a scanner does not</h3>
      <p>Trades vol before direction (implied vs realized by horizon, the cone). Judges a name against its peers (term curves and smiles across names). Isolates the event (the earnings panel). Knows the dealer (gamma, walls). Prices a trade by what it does to the book (Book page). Enters at mid with a worst price and a management rule written before the fill (entry card).</p>
      <h3>Versus TradingView’s options tools</h3>
      <p>TradingView’s chain and Strategy Builder look at one underlying at a time: a viewer with payoff / T+0 lines and what-if overlays, no open-interest column, no IV rank or history, no term or skew view, no expected move, no screener across names, no probability of profit, no order handoff, no position view. The Desk is built around exactly those gaps: ranked across names, history-scored, with the entry card.</p>
      <h3>Data</h3><p>IBKR chains (OPRA, delayed) banked nightly by the options job; TradingView chains as the fallback (no open interest). IV history from IBKR. No other source. Nothing here is a fair value or a forecast of direction.</p></div>`;
  }

  /* ═══ tab plumbing ═══ */
  function build() {
    if (F.index.data === undefined) { loadIndex(); return { loading: true }; }
    if (F.index.data === null) return { missing: true };
    return F.index.data;
  }
  function custom(env) {
    let body;
    try {
      if (!env || env.loading) body = `<div class="placeholder">Loading the Options Desk…</div>`;
      else if (env.missing) body = `<div class="placeholder"><b>Options Desk data not built yet.</b><br><br>${X(DATA_DIR)}odesk/index.json is missing — run <code>python3 pipeline/build_options_desk.py</code> (it also runs at the tail of the nightly options job).</div>`;
      else if (S.page === 'desk') body = deskHtml(env);
      else if (S.page === 'book') body = bookHtml();
      else if (S.page === 'tables') body = tablesHtml();
      else {
        const N = NAMES[S.sym];
        if (!N || N.data === undefined) { loadName(S.sym); body = `<div class="placeholder">Loading ${X(S.sym)}…</div>`; }
        else if (!N.data) { const r = rowOf(S.sym); body = `<div class="od-card"><h3>${X(S.sym)}</h3><p class="od-read">${r ? 'The per-name file is missing for this name.' : `<b>${X(S.sym)}</b> is not in the focus universe. Add it to pipeline/odesk_focus.json and rebuild, or open it in the <a class="od-link" data-od-tab="options">Options Scanner</a>.`}</p></div>`; }
        else if (S.page === 'strat') {
          const d = N.data, row = (d.structures || []).find(x => x.structure === S.structure && (!S.expiry || x.expiry === S.expiry)) || (d.structures || []).find(x => x.structure === S.structure);
          body = row && OS ? OS.page(d, row, num(d.spot), num(d.r), S) : `<div class="od-card"><h3>${X(pretty(S.structure))}</h3><p class="od-read">No priced row for this structure on ${X(S.sym)}${S.expiry ? ' at ' + X(S.expiry) : ''}. <a class="od-link" data-od-go="#odesk/${encodeURIComponent(S.sym)}">Back to ${X(S.sym)}</a>.</p></div>`;
        } else body = nameHtml(N.data);
      }
    } catch (err) { console.warn('odesk.js: paint failed — ' + (err && err.stack || err)); body = `<div class="placeholder"><b>The Options Desk could not be drawn.</b><br>${X(err && err.message)}</div>`; }
    syncHash();
    later(drawCharts);
    return `<div class="od-tab">${chrome()}${body}${S.guide ? guideHtml() : ''}</div>`;
  }
  function drawCharts() {
    if (state.tab !== TAB) return;
    const I = idx(); if (!I) return;
    if (S.page === 'desk' && (S.view === 'term' || S.view === 'smile')) drawCross(I);
    else if (S.page === 'name' && NAMES[S.sym] && NAMES[S.sym].data) drawName(NAMES[S.sym].data);
    else if (S.page === 'strat' && NAMES[S.sym] && NAMES[S.sym].data && OS) {
      const d = NAMES[S.sym].data, row = (d.structures || []).find(x => x.structure === S.structure && (!S.expiry || x.expiry === S.expiry)) || (d.structures || []).find(x => x.structure === S.structure);
      if (row) OS.draw(wrap, d, row, num(d.spot), num(d.r), S, lineChart);
    }
  }
  function onClick(e) {
    const t = e.target; if (!t || !t.closest) return;
    let el;
    if ((el = t.closest('[data-od-go]'))) { e.preventDefault(); go(el.getAttribute('data-od-go')); return; }
    if (state.tab !== TAB) return;
    if ((el = t.closest('[data-od-guide]'))) { S.guide = !S.guide; render(); return; }
    if ((el = t.closest('[data-od-tab]'))) { e.preventDefault(); switchTab(el.getAttribute('data-od-tab')); return; }
    if ((el = t.closest('[data-od-tier]'))) { S.tier = el.getAttribute('data-od-tier'); lsSet('tier', S.tier); render(); return; }
    if ((el = t.closest('[data-od-view]'))) { S.view = el.getAttribute('data-od-view'); lsSet('view', S.view); render(); return; }
    if ((el = t.closest('[data-od-exp]'))) { S.exp = el.getAttribute('data-od-exp'); render(); return; }
    if ((el = t.closest('[data-od-sort]'))) { const k = el.getAttribute('data-od-sort'); if (S.sort.key === k) S.sort.dir = S.sort.dir === 'asc' ? 'desc' : 'asc'; else S.sort = { key: k, dir: k === 'sym' || k === 'best' || k === 'days_to_earnings' ? 'asc' : 'desc' }; render(); return; }
  }
  function onInput(e) {
    const t = e.target; if (!t || state.tab !== TAB) return;
    if (t.hasAttribute('data-od-iv')) { S.dv = +t.value || 0; const b = t.parentNode.querySelector('b'); if (b) b.textContent = (S.dv > 0 ? '+' : S.dv < 0 ? '−' : '') + Math.abs(S.dv) + ' pts'; later(drawCharts); return; }
    if (t.hasAttribute('data-od-day')) { S.day = +t.value || 0; const b = t.parentNode.querySelector('b'); if (b) b.textContent = S.day + ' / ' + t.max; later(drawCharts); return; }
  }
  function onChange(e) {
    const t = e.target; if (!t || state.tab !== TAB) return;
    if (t.hasAttribute('data-od-q')) { const v = String(t.value || '').trim().toUpperCase(); if (v) { S.q = ''; go('#odesk/' + encodeURIComponent(v)); } }
  }
  function onKey(e) {
    if (e.key === 'Escape' && S.guide && state.tab === TAB) { S.guide = false; render(); return; }
    const t = e.target; if (e.key === 'Enter' && t && t.hasAttribute && t.hasAttribute('data-od-q')) { onChange({ target: t }); }
  }
  let rt = null;
  function onResize() { if (state.tab !== TAB) return; clearTimeout(rt); rt = setTimeout(() => later(drawCharts), 160); }
  /* legacy tables: a one-line strip pointing back to the Desk (decoration; a missing hook changes nothing) */
  function stripLegacy() {
    ['options', 'optstrat', 'oi'].forEach(k => {
      const cfg = TABS[k]; if (!cfg) return; const prev = cfg.customTop;
      cfg.customTop = function (env, ...a) { const base = typeof prev === 'function' ? (prev.call(this, env, ...a) || '') : ''; return `<div class="od-strip">This table is part of the <a class="od-link" data-od-go="#odesk">Options Desk</a> — the focused view with verdicts, charts and entry cards.</div>` + base; };
    });
  }

  try {
    TABS[TAB] = { virtual: true, sources: [], build, custom, file: 'odesk/index.json', title: 'Options Desk', desc: 'One desk for a focus universe of names: verdict, ranked structures, vol surface, expected move, greeks, dealer gamma, entry cards.', group: false, hasRvol: false, hasVal: false, hasWatchlist: false, noSector: true };
    wrap.addEventListener('click', onClick); if (ctop) ctop.addEventListener('click', onClick);
    wrap.addEventListener('input', onInput); wrap.addEventListener('change', onChange); wrap.addEventListener('keydown', onKey);
    window.addEventListener('hashchange', onHash); window.addEventListener('resize', onResize); window.addEventListener('keydown', e => { if (e.key === 'Escape') onKey(e); });
    try { new MutationObserver(() => onResize()).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-skin', 'class'] }); } catch (e) { /* no observer */ }
    stripLegacy();
    window.__odesk = { installed: true, S, F, NAMES, parseHash, wantHash, lineChart, rerender, cvwOn };
  } catch (err) { try { delete TABS[TAB]; } catch (e) { /* frozen */ } console.warn('odesk.js: install failed — ' + (err && err.message)); return; }
  try { document.querySelectorAll('.nav-item[data-tab="odesk"]').forEach(b => b.addEventListener('click', () => { S.page = 'desk'; S.sym = null; S.structure = null; }, true)); } catch (e) { /* no nav button */ }
  try {
    let h = typeof window.ODESK_BOOT_HASH === 'string' ? window.ODESK_BOOT_HASH : '';
    if (!h) { try { const nav = performance.getEntriesByType && performance.getEntriesByType('navigation')[0]; if (nav && nav.name) h = new URL(nav.name).hash; } catch (e) { /* none */ } }
    if (!/^#odesk([\/?]|$)/.test(h)) h = location.hash;
    const p = parseHash(h);
    if (p) { applyHash(p); if (state.tab !== TAB) switchTab(TAB); }
  } catch (err) { console.warn('odesk.js: deep link ignored — ' + (err && err.message)); }
})();
