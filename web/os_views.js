/* os_views.js — Options ▸ Strategy Board ▸ setup cards: secondary views of each card's P&L (lane w1-options, 2026-10-23).
   Owner rule 2026-10-23: the best view stays PRIMARY and unchanged — here the card's own payoff-at-expiry line (bf_tabs.js
   osPayoffSvg, untouched) — and other views are one-click chips under it: At expiry • · Curves · Heat map · 3D.
   Hook-in, zero edits to bf_tabs.js: wraps BRIEFINGS.optstrat.views[brief].html (a public global), and once app.js has
   painted the returned html into #bf-body (a microtask later) adds one CVW chip row under each card's payoff row.
   Every repaint of the board calls html() again, so the chips re-attach on every redraw; the old mounts are destroyed
   (CVW keeps a card's 3D angle only when the reader moved it, and only for the same card and grid). The 3D view opens at
   the loss-side angle (fewest losing grid points hidden) as its best angle — "↺ Best angle" in the chip row returns to it.
   Model — same legs, same entry mids as the card: Black-Scholes (the standard option-pricing formula) per leg at the
   implied vol that reprices its OWN entry mid (so "today, price unchanged" = $0); the banked leg IV, then the row's iv_ref,
   when a mid cannot be inverted. Rate 4%, no dividends. Why not the banked leg IV: on 2026-10-22's board it disagrees
   with its own mid by a median 7% and a p90 32% of the mid (ASML 1560 put, 22d: IV 43.8% prices 64.6, mid 23.65), which
   drew instant 'profits' of up to 2.5× the entry on the today line; the Curves caption names such a leg. Time runs from today to the SHORTEST leg's expiry (the
   date the card says the position resolves on); a later leg keeps its time value there (calendars). Legs on the same
   right / strike / expiry are netted first, so a +1/−1 pair that cancels is skipped and never priced twice.
   P&L is per 1 lot (×100 shares) against the entry mids, i.e. the card's own "pay / receive" number.
   3D opens at the angle (from 8 candidates) that hides the fewest LOSING grid points — short-premium trades otherwise
   tuck their loss wings behind the profit ridge — unless the reader already rotated it (CVW remembers that angle).
   Gate: CVW's ship switch (CVW.live()). Globals used from app.js (classic script): tvUrl, prettyTag, dispSym. */
/* ═══ OPTPNL — the ONE Black-Scholes P&L-grid helper for option positions (defined before the ship gate: pure maths,
   no DOM, so any page can call it). Shared with the Options Desk (web/odesk_strat.js has its own copy today — its owner
   can switch to this one; see state/LANE_w1-options.md). Units: S spot, K strike, T years, v vol as a FRACTION (0.33),
   r a fraction (0.04). Legs: {right 'C'|'P'|'S', strike, dte, expiry?, qty (signed: + long / − short), price (entry mid),
   iv? (vol POINTS, 33.6)} — the shape options_strategies.json rows and ODESK_S.legsOf() already produce.
     OPTPNL.bs(S, K, T, v, r, right) → price · OPTPNL.impliedVol(S, K, T, right, price, r?) → fraction | null
     OPTPNL.netLegs(legs) → {legs, cash}: same right/strike/expiry netted (a +1/−1 pair that cancels is skipped), cash =
       the entry cost at the mids over ALL legs
     OPTPNL.model({close, legs, dte?, iv_ref?, breakevens?}, {rate?, dv?, horizon?}) → M | null: each leg priced at the vol
       that reprices its OWN entry mid (so "today, price unchanged" = $0), else its banked iv, else iv_ref; dv = a what-if
       shift of every leg's vol in vol POINTS (+5 = five points richer); horizon M.T = the SHORTEST leg's days (default
       'first': where the position resolves; a later leg keeps its time value there) or the longest ('last'). M.val(price, daysElapsed) = P&L per
       1 lot (×100) vs the entry; M.xsN(n) = n prices over ±M.R of spot (R widened to show every strike / breakeven);
       M.daysLeft(n) = up to n whole days-left values, T … 0; M.off = legs whose mid and banked iv disagree by > 25%.
     OPTPNL.grid(M, nx, ny, {elapsed?}) → CVW GRID core {x: prices, y: days left (or days elapsed), z[iy][ix] P&L $}. */
window.OPTPNL = window.OPTPNL || (function () {
  'use strict';
  const RATE = 0.04;
  const fin = v => typeof v === 'number' && isFinite(v);
  const ncdf = x => {
    const t = 1 / (1 + 0.2316419 * Math.abs(x)), d = 0.3989423 * Math.exp(-x * x / 2);
    const p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274))));
    return x > 0 ? 1 - p : p;
  };
  function bs(S, K, T, v, r, right) {
    if (T <= 1e-9 || !(v > 0)) return right === 'C' ? Math.max(0, S - K) : Math.max(0, K - S);
    const sq = v * Math.sqrt(T), d1 = (Math.log(S / K) + (r + v * v / 2) * T) / sq, d2 = d1 - sq;
    return right === 'C' ? S * ncdf(d1) - K * Math.exp(-r * T) * ncdf(d2) : K * Math.exp(-r * T) * ncdf(-d2) - S * ncdf(-d1);
  }
  function impliedVol(S, K, T, right, price, r) {     // bisection; null when the mid sits at / below the no-vol value
    r = fin(r) ? r : RATE;
    if (!(price > 0) || !(T > 0) || !(K > 0)) return null;
    let lo = 0.005, hi = 5;
    if (price <= bs(S, K, T, lo, r, right) + 1e-6 || price >= bs(S, K, T, hi, r, right)) return null;
    for (let i = 0; i < 64; i++) { const m = (lo + hi) / 2; if (bs(S, K, T, m, r, right) < price) lo = m; else hi = m; }
    return (lo + hi) / 2;
  }
  function netLegs(legs) {
    const m = new Map(); let cash = 0;
    for (const l of legs || []) {
      if (!l || !fin(l.qty)) continue;
      cash += l.qty * (fin(l.price) ? l.price : 0);
      const k = l.right === 'S' ? 'S' : `${l.right}|${l.strike}|${l.expiry || l.dte}`;
      const g = m.get(k);
      if (g) g.qty += l.qty; else m.set(k, { right: l.right, strike: l.strike, dte: l.dte, iv: l.iv, price: l.price, qty: l.qty });
    }
    return { legs: [...m.values()].filter(l => Math.abs(l.qty) > 1e-9), cash };
  }
  function model(r, o) {
    const rate = o && fin(o.rate) ? o.rate : RATE, dv = o && fin(o.dv) ? o.dv / 100 : 0, last = !!(o && o.horizon === 'last');
    const S = r && r.close; if (!fin(S) || S <= 0) return null;
    const N = netLegs(r.legs), opt = N.legs.filter(l => l.right === 'C' || l.right === 'P');
    if (!N.legs.length) return null;
    const legDte = opt.map(l => l.dte).filter(fin);
    const T = Math.max(1, Math.round(legDte.length ? (last ? Math.max(...legDte) : Math.min(...legDte)) : (r.dte || 1)));
    const ivRef = fin(r.iv_ref) && r.iv_ref > 0 ? r.iv_ref / 100 : null;
    const off = [];
    for (const l of opt) {
      const T0 = Math.max(0, l.dte) / 365, bank = fin(l.iv) && l.iv > 0 ? l.iv / 100 : null;
      const im = impliedVol(S, l.strike, T0, l.right, l.price, rate);
      l.vol = im !== null && im >= 0.02 && im <= 3 ? im : (bank || ivRef);
      l.volFrom = l.vol === im ? 'mid' : l.vol === bank ? 'leg' : 'ref';
      if (im !== null && bank && Math.abs(im - bank) / bank > 0.25) off.push({ l, im, bank });
      const intr = l.right === 'C' ? S - l.strike : l.strike - S;
      if (im === null && fin(l.price) && l.price < intr - 0.005) off.push({ l, under: intr });
      if (!(l.vol > 0)) return null;
      if (dv) l.vol = Math.max(0.01, l.vol + dv);
    }
    const val = (x, e) => 100 * (N.legs.reduce((a, l) => {
      if (l.right === 'S') return a + l.qty * x;
      return a + l.qty * bs(x, l.strike, Math.max(0, l.dte - e) / 365, l.vol, rate, l.right);
    }, 0) - N.cash);
    const marks = opt.map(l => l.strike).concat(r.breakevens || []).filter(v => fin(v) && v > 0);
    let R = 0.3;
    marks.forEach(k => { R = Math.max(R, Math.abs(k / S - 1) + 0.08); });
    R = Math.min(0.7, Math.ceil(R * 20) / 20);
    const xsN = n => Array.from({ length: n }, (_, i) => S * (1 - R + 2 * R * i / (n - 1)));
    const daysLeft = n => { const s = new Set(); for (let i = 0; i < n; i++) s.add(Math.round(T * (1 - i / (n - 1)))); return [...s].sort((a, b) => b - a); };
    return { r, S, T, R, rate, dv: dv * 100, val, xsN, daysLeft, off, legs: N.legs, skipped: (r.legs || []).length - N.legs.length };
  }
  function grid(M, nx, ny, o) {
    const xs = M.xsN(nx), left = M.daysLeft(ny), el = !!(o && o.elapsed);
    return { x: xs, y: el ? left.map(d => M.T - d) : left, z: left.map(d => xs.map(x => +M.val(x, M.T - d).toFixed(2))) };
  }
  return { RATE, ncdf, bs, impliedVol, netLegs, model, grid };
})();

(function () {
  'use strict';
  function shipOn() {                               // CVW.live() is the ship switch; while chart_views.js also exports its
    const C = window.CVW;                           // QA renderer count under the same key, apply the rule it documents
    if (!C || typeof C.live !== 'function' || typeof C.mount !== 'function') return false;
    const v = C.live();
    if (typeof v === 'boolean') return v;
    return C.PUBLIC_ON === true || /^(127\.0\.0\.1|localhost)$/.test(location.hostname);
  }
  if (!shipOn()) return;

  const fin = v => typeof v === 'number' && isFinite(v);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const { model } = window.OPTPNL;
  const gridOf = (M, nx, ny) => window.OPTPNL.grid(M, nx, ny);

  /* ═══ formats ═══ */
  const px = v => String(Math.abs(v) >= 1000 ? Math.round(v) : Math.abs(v) >= 100 ? +v.toFixed(1) : +v.toFixed(2));
  const money = v => {
    if (!fin(v)) return '—';
    const a = Math.abs(v), s = v < -0.5 ? '−' : v > 0.5 ? '+' : '';
    return s + '$' + (a >= 10000 ? (a / 1000).toFixed(0) + 'k' : a >= 1000 ? (a / 1000).toFixed(1) + 'k' : a.toFixed(0));
  };
  const short$ = v => {
    if (!fin(v)) return '';
    const a = Math.abs(v), s = v < -0.5 ? '−' : '';
    return s + (a >= 10000 ? (a / 1000).toFixed(0) + 'k' : a >= 1000 ? (a / 1000).toFixed(1) + 'k' : a.toFixed(0));
  };
  const pct = (x, S) => { const p = (x / S - 1) * 100; return (p >= 0.05 ? '+' : p <= -0.05 ? '−' : '') + Math.abs(p).toFixed(0) + '%'; };
  const dayWord = d => d === 1 ? '1 day' : d + ' days';

  /* ═══ the three secondary views ═══ */
  function cap(box, html) { const p = document.createElement('p'); p.className = 'osv-cap'; p.innerHTML = html; box.appendChild(p); }
  function plot(box) { const d = document.createElement('div'); d.className = 'osv-plot'; box.appendChild(d); return d; }

  function drawCurves(box, M) {
    const h = Math.round(M.T / 2), xs = M.xsN(81), es = [0, h, M.T];
    const grid = {
      x: xs, y: es, z: es.map(e => xs.map(x => +M.val(x, e).toFixed(2))), diverging: true, zCenter: 0,
      xLabel: `Stock price (spot ${px(M.S)})`, yLabel: 'When', zLabel: 'P&L per lot $', xFmt: px, zFmt: short$,
    };
    const name = e => (e === 0 ? 'today' : e === M.T ? `at expiry (day ${M.T})` : `halfway (day ${e})`);
    const sym = typeof dispSym === 'function' ? dispSym(M.r.symbol) : M.r.symbol;
    const H = CVW.curves(plot(box), grid, {
      height: 220, labels: false, lineName: v => name(v), ref: [{ axis: 'h', v: M.S, label: 'spot' }],
      tip: d => `<b>${esc(name(d.y))}</b> · ${esc(sym)} at ${px(d.x)} (${pct(d.x, M.S)})<br>P&L <b>${money(d.z)}</b> per lot`,
    });
    const a = M.val(M.S, 0), b = M.val(M.S, h), c = M.val(M.S, M.T);
    const decay = c - a;
    cap(box, `Black-Scholes value of these legs on each date (each leg at the implied vol that reprices its entry mid, 4% rate). If ${esc(sym)} stays at ` +
      `${px(M.S)}: <b>${money(a)}</b> today, <b>${money(b)}</b> by day ${h}, <b>${money(c)}</b> at expiry — ` +
      `${Math.abs(decay) < 1 ? 'time barely moves this position' : decay > 0 ? `time decay pays you ${money(decay).replace('+', '')}` : `time decay costs you ${money(decay).replace('−', '')}`}.` +
      (M.skipped > 0 ? ` <span class="muted">${M.skipped} leg${M.skipped > 1 ? 's' : ''} that cancel out skipped.</span>` : '') + offNote(M));
    return H;
  }
  function offNote(M) {   // a banked leg IV that disagrees with its own mid is a data warning, said once, in plain words
    if (!M.off || !M.off.length) return '';
    const u = M.off.find(o => o.under);
    if (u) return ` <span class="osv-warn">Check the quote: the ${px(u.l.strike)} ${u.l.right === 'C' ? 'call' : 'put'} mid ${px(u.l.price)} is below what ` +
      `exercising it is worth now (${px(u.under)}) — a stale price, so the today line starts ${money(M.val(M.S, 0))} off zero.</span>`;
    const o = M.off.slice().sort((a, b) => Math.abs(b.im - b.bank) / b.bank - Math.abs(a.im - a.bank) / a.bank)[0], l = o.l;
    return ` <span class="osv-warn">Check the quote: the ${px(l.strike)} ${l.right === 'C' ? 'call' : 'put'} mid ${px(l.price)} implies ${(o.im * 100).toFixed(0)}% vol ` +
      `but the board's IV for it is ${(o.bank * 100).toFixed(0)}%${M.off.length > 1 ? ` (${M.off.length} legs disagree)` : ''} — the lines use the mid, as the card's entry does.</span>`;
  }
  function heatRange(z) {
    const v = [].concat(...z).filter(fin), pos = Math.max(0, ...v), neg = Math.max(0, ...v.map(x => -x));
    if (!(pos > 0) || !(neg > 0)) return null;               // one-sided: CVW's own symmetric range is fine
    const m = Math.min(Math.max(pos, neg), 2.5 * Math.min(pos, neg));
    return m < Math.max(pos, neg) ? [-m, m] : null;
  }
  function drawHeat(box, M) {
    const G = gridOf(M, 21, Math.min(M.T + 1, 10));
    const zr = heatRange(G.z);
    const grid = Object.assign(G, {
      diverging: true, zCenter: 0, xLabel: `Stock price (spot ${px(M.S)})`, yLabel: 'Days left', zLabel: 'P&L per lot $',
      xFmt: v => (v >= 100 ? String(Math.round(v)) : v >= 10 ? v.toFixed(1) : v.toFixed(2)), yFmt: v => v + 'd', zFmt: short$,
    });
    const H = CVW.heat(plot(box), grid, Object.assign({
      rowHeight: 18,
      tip: d => `${px(d.x)} (${pct(d.x, M.S)}) with ${dayWord(d.y)} left<br>P&L <b>${money(d.z)}</b> per lot`,
    }, zr ? { zRange: zr } : {}));
    cap(box, `Each cell = profit or loss per lot if the stock is at that price (columns) with that many days left (rows, today at ` +
      `the top, expiry at the bottom). Green = profit, red = loss${zr ? `; colours stop deepening past ${money(zr[1]).replace('+', '±')} so the smaller side still shows` : ''}.`);
    return H;
  }
  /* candidate openings, nicest first (the standard angle, then a little higher / more frontal); az 0 is left out — looking
     straight down the days axis stacks its labels on the P&L axis. The loss-side pick is this chart's BEST ANGLE (lane
     p3-best-angle 2026-10-24): passed as S3D o.bestView, so it is the opening view, "↺ Best angle" and double-click. */
  const CAMS = [{ az: -38, el: 26 }, { az: -38, el: 35 }, { az: -25, el: 35 }, { az: -15, el: 35 }, { az: -38, el: 45 },
    { az: -25, el: 45 }, { az: 15, el: 35 }, { az: 25, el: 35 }, { az: -50, el: 45 }, { az: -15, el: 55 }, { az: 15, el: 55 }];
  const lossHid = (H, c) => { const o = H.occlusion(c); return { o, loss: o.list.filter(n => n.z < 0).length }; };
  const LOSS_BEST = new Map();   // grid signature → the loss-side angle, measured once per chart on a detached probe
  function lossAngle(grid) {
    const sig = CVW._gridSig ? CVW._gridSig(grid) : null;
    if (sig && LOSS_BEST.has(sig)) return LOSS_BEST.get(sig);
    const P = CVW.surface(document.createElement('div'), grid, { autoView: false, mesh: true });
    let best = null;
    if (P) {
      try {
        CAMS.forEach((c, i) => {
          const m = lossHid(P, c), score = m.loss * 1000 + m.o.hidden * 2 + i;    // fewest hidden losses, then fewest hidden, then the nicer angle
          if (!best || score < best.score) best = { c, score };
        });
      } finally { P.destroy(); }
    }
    const c = best ? best.c : CAMS[0];
    if (sig) { LOSS_BEST.set(sig, c); if (LOSS_BEST.size > 60) LOSS_BEST.delete(LOSS_BEST.keys().next().value); }
    return c;
  }
  function draw3d(box, M, ctx) {
    const G = gridOf(M, 31, Math.min(M.T + 1, 14));
    const grid = Object.assign(G, {
      diverging: true, zCenter: 0, xLabel: 'Stock price', yLabel: 'Days left', zLabel: 'P&L / lot $',
      xFmt: px, yFmt: v => v + 'd', zFmt: short$,
    });
    const host = plot(box), bv = lossAngle(grid);
    const H = CVW.surface(host, grid, {
      camera: ctx && ctx.camera, bestView: bv, height: (box.clientWidth || 600) < 480 ? 280 : 320, mesh: true,
      tip: d => `${px(d.x)} (${pct(d.x, M.S)}) with ${dayWord(Math.round(d.y))} left<br>P&L <b>${money(d.z)}</b> per lot`,
    });
    if (!H) return null;
    let note = '';
    try {
      const atBest = H.current() === 'best', m = lossHid(H, atBest ? 'best' : null);
      const losing = [].concat(...G.z).filter(v => fin(v) && v < 0).length;
      note = losing
        ? `${m.loss ? `<b>${m.loss}</b> of ${losing} losing grid points are hidden at this angle — drag to see them` : `all ${losing} losing grid points are in view at this angle`}`
        : 'no losing grid points in this range';
      if (atBest && (bv.az !== CAMS[0].az || bv.el !== CAMS[0].el)) {
        const iso = lossHid(H, 'iso');
        if (iso.loss > m.loss) note += ` (the standard angle would hide ${iso.loss})`;
      }
    } catch (e) { /* measurement is a nicety */ }
    cap(box, `The heat map as a surface: across = stock price, depth = days left, height = P&L per lot (green above zero, red below). ` +
      `${note.charAt(0).toUpperCase() + note.slice(1)}. Drag to rotate, double-click or ↺ Best angle to come back.`);
    return H;
  }

  /* ═══ cards ═══ */
  const LIVE = new Set();
  let lastRows = null;
  function rowFor(card, rows) {
    const a = card.querySelector('.bf-card-h a.sym'), st = card.querySelector('.bf-card-h .chip-bg'), ex = card.querySelector('.bf-card-h .chip-dim');
    if (!a || !st) return null;
    const href = a.getAttribute('href'), s = st.textContent.trim(), e = ex ? ex.textContent.trim() : '';
    const ok = r => r && r.symbol && tvUrl(r.symbol) === href && prettyTag(r.structure) === s && (!e || e.indexOf(String(r.expiry || (r.dte + 'd'))) === 0);
    return rows.find(r => r.top_pick && ok(r)) || rows.find(ok) || null;
  }
  function enhance() {
    const body = document.getElementById('bf-body');
    for (const m of [...LIVE]) if (!m.el.isConnected) { try { m.destroy(); } catch (e) { /* gone */ } LIVE.delete(m); }
    if (!body || !lastRows || typeof state === 'undefined' || state.tab !== 'optstrat') return;
    body.querySelectorAll('.bf-card').forEach(card => {
      const row = card.querySelector('.os-row'), svg = row && row.querySelector('svg.os-payoff');
      if (!svg || card.querySelector(':scope .osv')) return;
      const r = rowFor(card, lastRows); if (!r) return;
      const M = model(r); if (!M) return;
      const host = document.createElement('div'); host.className = 'osv';
      row.insertAdjacentElement('afterend', host);
      const m = CVW.mount(host, {
        id: `os.${r.symbol}.${r.structure}.${r.expiry || r.dte}`, primary: 'exp',
        views: [
          { key: 'exp', label: 'At expiry', tip: 'the payoff line above — profit and loss on the expiry date', draw: () => null },
          { key: 'curves', label: 'Curves', tip: 'P&L today, halfway and at expiry, one line each', draw: b => drawCurves(b, M) },
          { key: 'heat', label: 'Heat map', tip: 'stock price × days left → P&L per lot', draw: b => drawHeat(b, M) },
          { key: '3d', label: '3D', tip: 'the heat map as a surface — drag to rotate', draw: (b, c) => draw3d(b, M, c) },
        ].filter(v => v.key !== '3d' || (window.S3D && window.S3D.surface)),
      });
      if (m) LIVE.add(m);
    });
  }
  let queued = false;
  function queue() {
    if (queued) return; queued = true;
    const run = () => { queued = false; try { enhance(); } catch (e) { console.error('os_views · enhance', e); } };
    if (typeof queueMicrotask === 'function') queueMicrotask(run); else Promise.resolve().then(run);
  }

  function hook() {
    const B = window.BRIEFINGS && window.BRIEFINGS.optstrat;
    const v = B && (B.views || []).find(x => x && x.id === 'brief');
    if (!v || typeof v.html !== 'function') return false;
    if (v.html._osv) return true;
    const orig = v.html;
    const w = function (ctx) {
      const out = orig.apply(this, arguments);
      try { lastRows = (ctx && (ctx.rows || ctx.all)) || null; if (/os-payoff/.test(out)) queue(); } catch (e) { /* the card stays as it was */ }
      return out;
    };
    w._osv = orig;
    v.html = w;
    return true;
  }
  const CSS = `
.osv{margin:6px 0 2px;min-width:0}
.osv .cvw-row{margin:0 0 4px}
.osv .cvw-view:not([data-k="exp"]){margin-top:2px}
.osv-cap{margin:4px 0 0;font-size:11.5px;line-height:1.45;color:var(--muted)}
.osv-cap b{color:var(--text);font-variant-numeric:tabular-nums}
.osv-warn{color:var(--amber,#b7791f)}
.osv-plot{min-width:0}`;
  function css() {
    if (document.getElementById('osv-css')) return;
    const s = document.createElement('style'); s.id = 'osv-css'; s.textContent = CSS; document.head.appendChild(s);
  }
  function boot() {
    css();
    if (!hook()) window.addEventListener('load', () => { hook(); }, { once: true });
    // the board may already be on screen (deferred scripts ran after the first paint): repaint it once through the hook
    try {
      if (typeof state !== 'undefined' && state.tab === 'optstrat' && document.querySelector('#bf-body svg.os-payoff') && typeof render === 'function') render();
    } catch (e) { /* next render attaches */ }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();

  window.OSVIEWS = { model, netLegs: window.OPTPNL.netLegs, enhance, live: () => LIVE.size };
})();
