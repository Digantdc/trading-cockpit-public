/* peer3d.js — 3D on Competitor Analysis ▸ Charts (public; lane p2-core 2026-10-23, ported from the localhost prototype
   web/lab3d/cv3d.js; lane p2-peer3d-presets 2026-10-24 added label thinning and the readout wording; lane p3-best-angle
   2026-10-24 added the best-angle chip and the camera policy, and removed the "3D peer map" card — owner: "remove this").
   Engine: S3D (surface3d.js) — perspective camera (fov 40), the peer plane (o.plane, plane() incl. sd) and the BEST ANGLE.
   "2D | 3D" on the 12 Charts panels: 2D stays PRIMARY and untouched; 3D adds a Z select (a third metric as height).
   The choice is remembered per panel (CVW.pref 'peer3d:<panel id>'), the Z pick per panel too (localStorage 'peer3d.z').
   Every 3D view: labels only on the company, pinned peers (CMP.pins), the highest and lowest on the height and the 2 peers
   farthest from the plane (the web/scatter3d.js approach — hover names any dot, a click pins it); the plane readout says
   "above / below the peer plane … a gap to the peer trend, not a fair value", "on the peer trend" within 0.25 of the typical
   peer gap, and that the fit is weak when R² < 0.2. Returns that end on the same day (two or more return windows with one
   of them as height) get NO plane — the windows overlap, so the fit would mostly measure shared days; the readout then
   ranks the company on each axis instead.
   BEST ANGLE (owner 2026-10-24: "one default view, so I don't have to move it"): every 3D panel opens at the angle the
   engine picks for ITS data (S3D 'best': fewest peer pairs read the wrong way round, nothing hidden, X across). Beside
   2D | 3D sits "↺ Best angle" (CVW.bestChipHtml; shown in 3D, on while the chart sits at that angle, one click turns it
   back; double-click on the chart does the same). The measured line under the chart says what the angle on screen gets
   wrong: at the best angle "Best angle (picked for this chart): 9% of peer pairs read the wrong way round — 17% at the
   standard angle" (S3D misread('best') vs misread('iso'); when the best is not lower on pairs it says what the standard
   angle hides instead); after a drag "At this angle 24% … — ↺ Best angle reads 9%".
   Camera policy: a reader's rotation is kept ONLY for redraws of the SAME chart — same company and same X / Y / height
   keys (a pin, the plane switch, a resize) — and only when the reader moved it; another company or axis opens at its own
   best angle.
   Hook-in, ZERO edits to company*.js / app.js — wraps classic-script globals of company_compare.js:
     cmpScatter(plot, c, note)   every Charts-tab scatter panel gets the 2D | 3D switch in its caption
     cmpPositioning(box, d)      the same switch on the Overview Positioning chart (#cv-scatter) — that card is not on
                                 today's page (the Charts tab replaced it); the hook stays dormant until it returns
   PEER3D_DEFAULTS (below) = the per-panel 3D Z order per face — the ONE place to change what panel 3D opens on.
   One global besides that: PEER3D (state + test hooks: measure(panelId, view?), handle(panelId), handles(), _t). */
(function () {
  'use strict';
  if (window.PEER3D) return;
  /* Dark launch (main session, 2026-10-23): live on localhost now; the public site gets it when CVW's PUBLIC_ON flips to true at
     the ship milestone (vol data landed + readability_sweep / header_sweep clean). Owner approved shipping; this only
     stops the nightly deploy from publishing it half-finished. */
  if (!(window.CVW && CVW.live && CVW.live())) return;   // the ship switch is CVW's PUBLIC_ON (chart_views.js, loads first)

  /* ═══ per-panel 3D defaults per face: perf · fund · cap · bonds · val (Charts-tab panels: c.g; Positioning: d.face) ═══
     x / y: null = the 2D chart's own axes; a metric key = 3D opens on that metric instead (only until the reader picks an
            axis in the panel's X / Y selects — the reader's pick always wins).
     z:     an ordered list; the first metric with ≥ 3 values, not already on x / y and not a second reading of x or y (one
            bond price, one return on capital, one price of the stock) wins. The reader's Z select always wins.
     panels: per Charts-tab panel id, the same {x, y, z} fields, tried before the face's. `any` = last-resort Z order.
     Each face's list starts with its MEASURED OUTCOME (lane p2-peer3d-metrics, 2026-10-24): fund EV/Sales · cap asset
     turnover · perf 1Y return · bonds the rating bonds trade at (bd_implied_l = the Charts metric _cv_inotch) · val P/B
     (tangible for lenders). The two balance-sheet panels (f-bank, c-bank) keep the book outcome: P/B is already f-bank's Y,
     so ROE × P/B × revenue growth = the financials winner; c-bank's height = asset turnover (the book capital runner-up).
     Metric keys are company_compare.js metric keys (cmpStat / cmpOptList) or, on Positioning, cvScOptions keys. */
  window.PEER3D_DEFAULTS = window.PEER3D_DEFAULTS || {
    perf: { x: null, y: null, z: ['r_1y', 'atr_pct', 'r_3m'], panels: { 'p-trend': { z: ['r_1y', 'atr_pct'] }, 'p-risk': { z: ['r_1y'] } } },
    fund: { x: null, y: null, z: ['ev_s', 'op_margin', 'rev_g', 'roe'],
      panels: { 'f-margin': { z: ['ev_s', 'rev_g'] }, 'f-quality': { z: ['ev_s'] }, 'f-price': { z: ['ev_s', 'op_margin'] }, 'f-bank': { z: ['rev_g', 'eps_g'] } } },
    cap: { x: null, y: null, z: ['asset_turn', 'roic_spread', 'ret_val', 'req_cagr'],
      panels: { 'c-hurdle': { z: ['asset_turn', 'roic_spread'] }, 'c-value': { z: ['asset_turn', 'rev_g'] }, 'c-bank': { z: ['asset_turn', 'pb'] } } },
    bonds: { x: null, y: null, z: ['bd_implied_l', 'nd_ebitda', 'bd_gs_w', '_cv_notch'],
      panels: { 'b-rating': { z: ['bd_implied_l', 'nd_ebitda'] }, 'b-gap': { z: ['bd_implied_l', 'bd_gs_w', 'nd_ebitda'] }, 'b-lev': { z: ['bd_implied_l', '_cv_notch'] } } },
    val: { x: null, y: null, z: ['vm_b_mult', 'vm_ev_ebitda_n5', 'vm_dps_g5'], panels: {} },
    any: ['rev_g', 'op_margin', 'ev_s', 'r_3m', 'roe', 'nd_ebitda', 'atr_pct', 'r_6m', 'fwd_pe', 'mcap'],
  };

  const LS_Z = 'peer3d.z';
  const ST = { z: {} };
  try { ST.z = JSON.parse(localStorage.getItem(LS_Z) || '{}') || {}; } catch (e) { /* storage blocked: memory only */ }
  const saveZ = () => { try { localStorage.setItem(LS_Z, JSON.stringify(ST.z)); } catch (e) { /* memory only */ } };
  try { localStorage.removeItem('peer3d.map'); } catch (e) { /* the removed peer map's memory (2026-10-24) */ }
  /* peer plane (owner 2026-10-23: "use perspective camera and plane fit"): on by default, one switch for every chart */
  ST.plane = true;
  try { ST.plane = localStorage.getItem('peer3d.plane') !== '0'; } catch (e) { /* memory only */ }
  const savePlane = () => { try { localStorage.setItem('peer3d.plane', ST.plane ? '1' : '0'); } catch (e) { /* memory only */ } };
  const MODE = {};                                         // per key, for this page when storage is blocked
  const mode = k => { const v = MODE[k] || (window.CVW ? CVW.pref('peer3d:' + k) : null); return v === '3d' ? '3d' : '2d'; };
  const setMode = (k, m) => { MODE[k] = m; if (window.CVW) CVW.pref('peer3d:' + k, m); };
  const live = new Set();

  /* ---- helpers ---- */
  const fin = v => typeof v === 'number' && isFinite(v);
  const X = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ds = s => (typeof dispSym === 'function' ? dispSym(s) : String(s));
  const plain = s => (typeof cvPlain === 'function' ? cvPlain(s) : String(s == null ? '' : s).replace(/<[^>]*>/g, ''));
  const has = n => typeof window[n] === 'function';
  const arr = v => (Array.isArray(v) ? v : v ? [v] : []);
  const ord = n => n + (n % 100 >= 11 && n % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th');
  function preset(face, panelId) {
    const D = window.PEER3D_DEFAULTS || {}, f = D[face] || {}, p = (f.panels && panelId && f.panels[panelId]) || {};
    return { x: p.x || f.x || null, y: p.y || f.y || null, z: [...arr(p.z), ...arr(f.z), ...arr(D.any)] };
  }
  /* research keys the Charts catalogue holds under another key: the rating bonds trade at is notch-scaled as _cv_inotch */
  const ALIAS = { bd_implied_l: '_cv_inotch' };
  const statRaw = k => (k && has('cmpStat') ? cmpStat(k) : null);
  const resolveKey = k => (!k || statRaw(k) || !ALIAS[k] ? k : ALIAS[k]);
  /* second readings of one number — never an automatic third axis next to each other (the reader may still pick them) */
  const SAME = [['bd_gs_w', 'bd_gs_10y', 'bd_ytw_w', '_cv_inotch', 'bd_implied_l', 'bd_px_w'], ['rs_sec_1m', 'rs_reg_1m'],
    ['ret_val', 'roe'], ['ret_val', 'roic_spread'], ['pe', 'fwd_pe', 'ev_s', 'ev_ebitda_now']];
  const sameAs = (a, b) => SAME.some(g => g.includes(a) && g.includes(b));
  /* returns ending on the same day (lane p2-peer3d-metrics PRICE_SET): a plane with one as height mostly fits shared days */
  const PRICE_SET = new Set(['mom_score', 'rs_sec_1m', 'rs_reg_1m', 'accel', 'r_1w', 'r_2w', 'r_3w', 'r_1m', 'r_3m', 'r_6m', 'ytd', 'r_1y',
    'rng52w_pos', 'from_52w_high', 'vs50d']);
  const overlapping = (x, y, z) => PRICE_SET.has(z) && (PRICE_SET.has(x) || PRICE_SET.has(y));
  function overlapWhy(A) {
    const ks = A.map(a => a.key), drv = [0, 1].filter(i => PRICE_SET.has(ks[i]));
    if (drv.length === 2) return 'No peer plane: all three are price-return measures over windows that end today, so they overlap — a fitted plane would mostly measure the days they share.';
    return `No peer plane: ${X(A[2].short)} and ${X(low(A[drv[0]].short))} are returns over windows that end today, so they overlap — a fitted plane would mostly measure the days they share.`;
  }
  function cssVar(el, v) {
    const m = /^var\((--[\w-]+)\)$/.exec(String(v || '').trim());
    if (!m) return v;
    return getComputedStyle(el || document.documentElement).getPropertyValue(m[1]).trim() || '#888';
  }
  function kill(el) { for (const r of live) if (r.el === el) { try { r.h.destroy(); } catch (e) { /* gone */ } live.delete(r); } }
  /* a Charts repaint (cmpRender innerHTML, another company) drops boxes without telling us: let their handles go */
  function purge() { for (const r of live) if (!r.el.isConnected) { try { r.h.destroy(); } catch (e) { /* gone */ } live.delete(r); } }
  /* camera policy (lane p3-best-angle 2026-10-24): a rotation the reader made is kept for redraws of the SAME chart only —
     sig = company + X / Y / height keys; a chart left at its best angle remembers nothing (it reopens at its best anyway) */
  const cam = {};   // per chart key: {sig, c: {az, el, zoom}}
  const camFor = (key, sig) => (cam[key] && cam[key].sig === sig ? cam[key].c : undefined);
  function camSave(r) {
    if (!r.key || !r.h || !r.h.camera) return;
    try {
      const c = r.h.camera(), moved = r.h.current() !== 'best' || c.zoom !== 1;
      if (moved) cam[r.key] = { sig: r.sig, c }; else if (cam[r.key] && cam[r.key].sig === r.sig) delete cam[r.key];
    } catch (e) { /* gone */ }
  }
  function bestSync(key, cur) {   // the "↺ Best angle" chip of this chart: on while it sits at its best angle
    const on = cur === 'best';
    document.querySelectorAll('[data-p3d-best]').forEach(b => {
      if (b.dataset.p3dBest === key) { b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); }
    });
  }
  function onView(rec, cur) {     // S3D o.onView: a chip click, a double-click, a drag (null) or the opening angle
    if (cur === 'best' && cam[rec.key] && cam[rec.key].sig === rec.sig) delete cam[rec.key];
    bestSync(rec.key, cur);
    const s = rec.el._p3d;        // the measured line follows a jump to a view; a drag updates it when the pointer lifts
    if (cur !== null && rec.h && s && s.h === rec.h) setTimeout(() => { if (s.out.isConnected) s.out.innerHTML = misHtml(s.h); }, 0);
  }
  function mountS3D(el, key, sig, o) {
    purge();
    for (const r of live) if (r.el === el) camSave(r);
    kill(el);
    const rec = { el, key, sig, h: null };
    const h = window.S3D.scatter(el, Object.assign({ camera: camFor(key, sig), onView: c => onView(rec, c) }, o));
    rec.h = h; live.add(rec); bestSync(key, h.current());
    return h;
  }
  addEventListener('pointerup', () => { for (const r of live) camSave(r); }, true);

  /* ═══ words: a gap in the height's own unit; % when the height is on a log axis ═══ */
  const unsign = s => String(s).replace(/^[+−-]/, '');
  /* a label inside a sentence: 'Asset turnover' → 'asset turnover'; acronyms and codes (EV/Sales, ROIC − WACC, 1Y, Mkt Cap) stay */
  const low = s => (/^[A-Z][a-z][^A-Z]*$/.test(String(s)) ? String(s)[0].toLowerCase() + String(s).slice(1) : String(s));
  function gapAbs(az, d) {   // |d| in plotted units → plain words
    if (az.int) { const n = Math.round(Math.abs(d) * 10) / 10; return `${n.toFixed(1)} notch${n === 1 ? '' : 'es'}`; }   // ratings: a gap is notches, not a letter
    if (az.log) return Math.round((d >= 0 ? Math.pow(10, d) - 1 : 1 - Math.pow(10, d)) * 100) + '%';
    const s = unsign(az.fmt(Math.abs(d)));
    return /%$/.test(s) ? s.replace(/%$/, ' points') : s;
  }
  const gapSigned = (az, d) => (d >= 0 ? '+' : '−') + gapAbs(az, d).replace(' points', ' pts');
  /* the plane readout: pl = h.plane(), A = the three axes, me = the company's plotted point (tv = true values) */
  function readout(pl, A, me, sym) {
    const [ax, ay, az] = A, r2 = Math.max(0, Math.min(1, pl.r2 || 0)), out = pl.nAll > pl.n ? pl.nAll - pl.n : 0;
    const few = pl.n < 8;   // R² on a handful of peers flatters the fit — never call it strong there
    let s = `The peer plane fits ${pl.n} peers (${X(sym)} itself left out) with R² ${r2.toFixed(2)}: ${X(ax.short)} and ${X(low(ay.short))} together explain about `
      + `${Math.round(r2 * 100)}% of the spread in ${X(low(az.short))}`
      + (r2 < 0.2 ? ' — the fit is weak, so read any gap loosely' : few ? ` — only ${pl.n} peers, so read it loosely` : r2 >= 0.5 ? ' — a strong fit' : '')
      + (out ? ` (${out} far-off compan${out === 1 ? 'y' : 'ies'} left out of the fit)` : '') + '.';
    if (!pl.self || !me) return s;
    const d = pl.self.resid, sd = pl.sd, zv = me.tv[2];
    const zhat = az.log ? Math.pow(10, pl.self.zhat) : pl.self.zhat;
    const typ = !(fin(sd) && sd > 0) ? '' : az.log   // on a log axis the typical gap is a ratio: say both sides
      ? ` (a typical peer sits between ${gapAbs(az, -sd)} below and ${gapAbs(az, sd)} above it)` : ` (a typical peer sits about ${gapAbs(az, sd)} off it)`;
    const at = `peers with its ${X(low(ax.short))} of ${X(ax.fmt(me.tv[0]))} and ${X(low(ay.short))} of ${X(ay.fmt(me.tv[1]))} sit near ${X(az.fmt(zhat))} on the plane`;
    if (pl.self.outside) {   // beyond every peer on X or Y: the plane would be extrapolating there — read no gap
      const which = [pl.self.outX ? low(ax.short) : '', pl.self.outY ? low(ay.short) : ''].filter(Boolean).map(X).join(' and ');
      return s + ` <b>${X(sym)}</b>'s ${which} ${pl.self.outX && pl.self.outY ? 'lie' : 'lies'} outside the range of its peers, so the plane would be guessing at that point — no gap is read.`;
    }
    s += ` <b>${X(sym)}</b>'s ${X(low(az.short))} is ${X(az.fmt(zv))}; ${at}`;
    if (fin(sd) && sd > 0 && Math.abs(d) < 0.25 * sd) return s + `, so ${X(sym)} is <b>on the peer trend</b>${typ}.`;
    return s + `, so ${X(sym)} sits <b>${gapAbs(az, d)} ${d >= 0 ? 'above' : 'below'} the peer plane</b> — a gap to the peer trend, not a fair value${typ}.`;
  }
  /* no plane: three separate positions, each a rank among the plotted companies (1 = highest) */
  function ranksHtml(m) {
    const me = m.pts.find(p => p.self); if (!me) return '';
    const n = m.pts.length;
    const bits = m.A.map((a, i) => `${ord(1 + m.pts.filter(p => p.tv[i] > me.tv[i]).length)} on ${X(low(a.short))} (${X(a.fmt(me.tv[i]))})`);
    return ` Read three separate positions: <b>${X(m.self)}</b> ranks ${bits[2]}, ${bits[0]} and ${bits[1]} of ${n} (1st = highest).`;
  }

  /* ═══ the plane line + the measured line: misread() of the angle on screen ═══ */
  function planeHtml(h) {
    const m = h.p3dMeta || {};
    if (m.noPlane) return m.noPlane + ranksHtml(m);
    const chip = `<button type="button" class="p3d-plchip${ST.plane ? ' on' : ''}" data-p3d-plane aria-pressed="${ST.plane}" data-tip="A flat surface fitted through the peers: the height (Z) peers usually have for a given X and Y. A company above it has more of the height than that peer trend — a gap to peers, never a fair value.">Peer plane ${ST.plane ? 'on' : 'off'}</button>`;
    if (!ST.plane) return chip + ' Switch it on to see the height peers usually have for a given X and Y.';
    const pl = h.plane ? h.plane() : null;
    if (!pl || !m.A) return chip + ' Too few companies to fit a peer plane (needs 5).';
    return chip + ' ' + readout(pl, m.A, m.pts.find(p => p.self), m.self);
  }
  /* at the best angle: the gain over the standard −38° / 26° in words; when the best is not lower on pairs, what the
     standard angle gets wrong instead (S3D best().parts / stdParts: hidden dots, the company hidden, plane edge-on) */
  function bestLine(h, r) {
    const p = v => Math.round(v * 100), s = h.misread('iso'), bv = h.best(), bp = bv.parts || {}, sp = bv.stdParts || {};
    const sym = X((h.p3dMeta && h.p3dMeta.self) || 'the company');
    const t = `Best angle (picked for this chart): <b>${p(r.pct)}%</b> of peer pairs read the wrong way round on at least one axis`;
    if (Math.abs(bv.az + 38) < 0.5 && Math.abs(bv.el - 26) < 0.5) return t + ' — the standard angle is already the best for these peers.';
    if (p(r.pct) < p(s.pct)) return t + ` — <b>${p(s.pct)}%</b> at the standard angle.`;
    const why = [];
    if (sp.self && !bp.self) why.push(`hides ${sym} behind a peer`);
    if ((sp.hidden || 0) > (bp.hidden || 0)) why.push(`hides ${sp.hidden} dot${sp.hidden === 1 ? '' : 's'} behind others`);
    if ((sp.edge || 0) > (bp.edge || 0) + 0.005) why.push('shows the peer plane almost edge-on');
    return t + ` — ${p(s.pct)}% at the standard angle` + (why.length ? `, which ${why.join(' and ')}` : '') + '.';
  }
  function misHtml(h) {
    const atBest = !!h.current && h.current() === 'best';
    const r = atBest ? h.misread('best') : h.misread();
    if (!r || !r.any || !r.any.n) return `<span class="p3d-plane">${planeHtml(h)}</span><br>Too few companies far enough apart to measure how this angle reads.`;
    const ax = k => `${k.toUpperCase()} ${r[k].bad}/${r[k].n}`;
    const now = Math.round(r.pct * 100), bst = atBest ? now : Math.round(h.misread('best').pct * 100);
    const lead = atBest ? bestLine(h, r)
      : `At this angle <b>${now}%</b> of peer pairs read the wrong way round on at least one axis — ` + (now < bst
        ? `fewer than ↺ Best angle's ${bst}%, which also counts dots hidden behind others and keeps X across the screen with every axis's labels apart.`
        : `↺ Best angle reads ${bst}%.`);
    return `<span class="p3d-plane">${planeHtml(h)}</span><br>${lead} Drag to check (the flat 2D chart never misorders X or Y).`
      + ` <span class="p3d-mis-d" title="Pairs whose on-screen order contradicts their true order, per axis. Pairs closer than 10% of an axis's range are not counted on it.">${ax('x')} · ${ax('y')} · ${ax('z')} pairs</span>`;
  }
  function liveMis(box, h, out) {
    box._p3d = { h, out };
    out.innerHTML = misHtml(h);
    if (box._p3dWired) return;
    box._p3dWired = true;
    const upd = () => { const s = box._p3d; if (s && s.out.isConnected) s.out.innerHTML = misHtml(s.h); };
    box.addEventListener('pointerup', () => setTimeout(upd, 0));
    box.addEventListener('dblclick', () => setTimeout(upd, 380));
  }

  /* ═══ labels: the company, pins, highest + lowest height, the 2 farthest from the plane (web/scatter3d.js approach) ═══ */
  function thinLabels(pts, pl) {
    const pk = { self: null, pins: [], hi: null, lo: null, tieHi: 0, tieLo: 0, far: [] };
    const tag = p => { p.label = p.sym; };
    pts.forEach(p => { p.label = ''; });
    pts.forEach(p => { if (p.self) { tag(p); pk.self = p; } else if (p.pin >= 0) { tag(p); pk.pins.push(p); } });
    if (pts.length >= 2) {
      const z = p => p.tv[2];
      let hi = -Infinity, lo = Infinity;
      pts.forEach(p => { hi = Math.max(hi, z(p)); lo = Math.min(lo, z(p)); });
      if (hi > lo) {                // a tie at the top or bottom (a rating notch) makes "the highest" arbitrary: count it instead
        const H = pts.filter(p => z(p) === hi), L = pts.filter(p => z(p) === lo);
        pk.tieHi = H.length; pk.tieLo = L.length;
        if (H.length === 1) { pk.hi = H[0]; tag(H[0]); }
        if (L.length === 1) { pk.lo = L[0]; tag(L[0]); }
      }
    }
    if (pl && fin(pl.a) && fin(pl.b) && fin(pl.c)) {
      const res = p => p.z - (pl.a + pl.b * p.x + pl.c * p.y);
      pk.far = pts.filter(p => !p.self).map(p => ({ p, r: res(p) })).filter(f => fin(f.r))
        .sort((a, b) => Math.abs(b.r) - Math.abs(a.r)).slice(0, 2);
      pk.far.forEach(f => tag(f.p));
    }
    return pk;
  }
  function wirePin(box) {      // a click (not a drag, not a double-click) on a dot pins / unpins it, as on the 2D panels
    if (box._p3dPin) return;
    box._p3dPin = true;
    let down = null, timer = 0;
    box.addEventListener('pointerdown', e => { down = { x: e.clientX, y: e.clientY }; });
    box.addEventListener('click', e => {
      const cv = e.target && e.target.tagName === 'CANVAS' ? e.target : null;
      if (!cv || (down && Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4)) return;
      const tip = box.querySelector('.s3d-tip'), shown = () => !!tip && tip.style.display !== 'none';
      let p = shown() ? box._p3dHov : null;      // a mouse already hovers the dot it clicks (its tip is up)
      if (!p) {                                   // a tap on a touch screen never hovered: ask the chart what is under the finger
        box._p3dHov = null;
        try { cv.dispatchEvent(new PointerEvent('pointermove', { clientX: e.clientX, clientY: e.clientY, bubbles: true, pointerType: 'mouse' })); } catch (err) { /* old browser */ }
        p = shown() ? box._p3dHov : null;
      }
      if (!p || p.self || !has('cmpTogglePin')) return;
      clearTimeout(timer);
      timer = setTimeout(() => { tip.style.display = 'none'; cmpTogglePin(p.raw); }, 240);
    });
    box.addEventListener('dblclick', () => clearTimeout(timer));
  }

  /* ═══ shared 3D scatter: A = 3 axes {key, short, fmt, get(r), log, int}; opt {noPlane: the reason there is none} ═══ */
  function scatter3d(box, key, A, rows, S, noteEl, H, opt) {
    opt = opt || {};
    const pins = (typeof CMP !== 'undefined' && Array.isArray(CMP.pins)) ? CMP.pins : [];
    const pinCol = typeof CMP_PIN !== 'undefined' ? CMP_PIN : [];
    const ok = [], skipped = [];
    for (const r of rows) {
      const v = A.map(a => { try { return a.get(r); } catch (e) { return null; } });
      if (!v.every(fin) || A.some((a, i) => a.log && !(v[i] > 0))) { skipped.push(ds(r.symbol)); continue; }
      ok.push({ r, v });
    }
    const keep = new Set([S.symbol, ...pins]);
    const dom = A.map((a, i) => {
      const vals = ok.map(p => p.v[i]), kv = ok.filter(p => keep.has(p.r.symbol)).map(p => p.v[i]);
      if (has('cmpFence')) return cmpFence(vals, kv, a.log);   // the 2D charts' IQR fence: one outlier cannot squash the rest
      return vals.length ? [Math.min(...vals), Math.max(...vals)] : [0, 1];
    });
    let clipped = 0;
    const tf = A.map((a, i) => {
      const [lo, hi] = dom[i];
      if (a.log) {
        const tk = has('cmpLogTicks') ? cmpLogTicks(lo, hi) : [lo, hi];
        return { f: v => Math.log10(v), ticks: tk.map(Math.log10), fmt: v => a.fmt(Math.pow(10, v)) };
      }
      return { f: v => v, ticks: a.int && has('cmpTicks') ? cmpTicks(lo, hi, 4, true) : undefined, fmt: v => a.fmt(v) };
    });
    const pts = ok.map(({ r, v }) => {
      const c = v.map((x, i) => Math.max(dom[i][0], Math.min(dom[i][1], x)));
      const cut = c.map((x, i) => x !== v[i]);
      if (cut.some(Boolean)) clipped++;
      return { x: tf[0].f(c[0]), y: tf[1].f(c[1]), z: tf[2].f(c[2]), tv: v, cut, label: '', sym: ds(r.symbol), raw: r.symbol,
        name: r.name || '', self: r.symbol === S.symbol, pin: pins.indexOf(r.symbol) };
    });
    const meta = { A, self: ds(S.symbol), pts, rowsN: rows.length, skipped, clipped, noPlane: opt.noPlane || null, picks: null };
    box._p3dMeta = meta;
    const note = () => {
      if (!noteEl) return;
      const list = skipped.slice(0, 4).join(', ') + (skipped.length > 4 ? ` +${skipped.length - 4}` : '');
      noteEl.textContent = `3D: ${pts.length} of ${rows.length} companies have all three values`
        + (skipped.length ? ` — ${skipped.length} skipped (${list})` : '')
        + (clipped ? ` · ${clipped} beyond an axis, kept on the edge (hover for the true value)` : '')
        + (meta.picks ? ` · labels: this company, pins, highest and lowest height${meta.picks.far.length ? ', the 2 farthest from the plane' : ''} — hover for any other, click to pin` : '');
    };
    if (pts.length < 3) {
      kill(box);
      box.innerHTML = `<p class="p3d-empty">Only ${pts.length} compan${pts.length === 1 ? 'y has' : 'ies have'} all three values — pick another Z.</p>`;
      note();
      return null;
    }
    const plane = opt.noPlane ? false : ST.plane;
    const narrow = (box.clientWidth || 600) <= 560, title = a => (narrow && TITLE_NARROW[a.key]) || a.short;   // phones clipped long axis titles
    const col = p => cssVar(box, p.self ? 'var(--accent)' : p.pin >= 0 ? (pinCol[p.pin] || 'var(--accent)') : 'var(--muted)');
    const h3 = mountS3D(box, key, [S.symbol, ...A.map(a => a.key)].join('|'), {
      pts, color: col, height: H || 300, bar: false, fov: 40, plane, residuals: 'self', aspect: narrow ? [1, 1, 0.8] : [1.35, 1, 0.8],
      xLabel: title(A[0]), yLabel: title(A[1]), zLabel: title(A[2]),
      xFmt: tf[0].fmt, yFmt: tf[1].fmt, zFmt: tf[2].fmt, xTicks: tf[0].ticks, yTicks: tf[1].ticks, zTicks: tf[2].ticks,
      viewNames: { iso: '3D', front: 'X vs Z', side: 'Y vs Z', top: 'X vs Y (flat)' },
      tip: d => {
        const p = d.p; if (!p) return '';
        box._p3dHov = p;
        const gap = fin(d.zhat) ? p.z - d.zhat : null;
        return `<b>${X(p.sym)}</b>${p.name ? ' ' + X(String(p.name).slice(0, 34)) : ''}${p.self ? ' <i>(this company)</i>' : p.pin >= 0 ? ' <i>(pinned)</i>' : ''}<br>`
          + A.map((a, i) => `${X(a.short)}: ${X(a.fmt(p.tv[i]))}${p.cut[i] ? ' <i>(beyond the axis)</i>' : ''}`).join('<br>')
          + (fin(d.zhat) ? `<br>On the peer plane: ${X(A[2].log ? A[2].fmt(Math.pow(10, d.zhat)) : A[2].fmt(d.zhat))} · gap ${gapSigned(A[2], gap)}` : '')
          + (p.self ? '' : `<br><i>click to ${p.pin >= 0 ? 'unpin' : 'pin'}</i>`);
      },
    });
    if (!h3) return null;
    h3.p3dMeta = meta;
    meta.picks = thinLabels(pts, plane && h3.plane ? h3.plane() : null);
    try { h3.redraw(); } catch (e) { /* the next paint draws the labels */ }
    note();
    wirePin(box);
    return h3;
  }

  /* ═══ the 2D | 3D chips (CVW look; 2D = primary, first and marked) ═══ */
  const VIEWS = [{ key: '2d', label: '2D', tip: 'the flat chart' }, { key: '3d', label: '3D', tip: 'adds a third metric as height — drag to rotate' }];
  function chipsHtml(key) {     // 2D • | 3D, then "↺ Best angle" (shown in 3D only) — one line
    if (!(window.CVW && CVW.chipsHtml)) return '';
    const best = CVW.bestChipHtml ? CVW.bestChipHtml(false, `data-p3d-best="${X(key)}"${mode(key) === '3d' ? '' : ' hidden'}`) : '';
    return CVW.chipsHtml(VIEWS, mode(key), '2d', 'data-p3d-mode', `data-p3d-key="${X(key)}"`)
      .replace('class="cvw-bar"', 'class="cvw-bar p3d-seg"').replace(/<\/span>$/, best + '</span>');
  }
  function chipsSync(host, key, place) {
    if (!host) return;
    const s = host.querySelector(':scope > .p3d-seg');
    if (!s) { const h = chipsHtml(key); if (h) place(h); return; }
    const m = mode(key);
    s.querySelectorAll('[data-p3d-mode]').forEach(b => { const on = b.dataset.p3dMode === m; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
    const bb = s.querySelector('[data-p3d-best]'); if (bb) bb.hidden = m !== '3d';
  }

  /* ═══ Charts tab: scatter panels ═══ */
  function pickZ(key, xk, yk, prefs, ok) {
    const want = ST.z[key];
    if (want && want !== xk && want !== yk && ok(want)) return want;           // the reader's pick wins
    for (const k of prefs) if (k && k !== xk && k !== yk && !sameAs(k, xk) && !sameAs(k, yk) && ok(k)) return k;
    for (const k of prefs) if (k && k !== xk && k !== yk && ok(k)) return k;   // nothing clean: the first with values
    return null;
  }
  const WRAP = '<div class="p3d-wrap"><div class="p3d-zrow"><label class="cmp-ax"><span class="a">Z ▲</span>'
    + '<select data-p3d-z aria-label="Z axis (height)"></select></label><span class="p3d-hz">height = a third metric</span></div>'
    + '<div class="p3d-plot"></div></div>';
  function axisFromStat(s) {
    const m = s.m, vals = [...s.vals.values()];
    return {
      key: m.key, short: AX_LAB[m.key] || m.short || m.label, fmt: v => m.fmt(v), int: !!m.int,
      log: typeof CMP_LOG !== 'undefined' && CMP_LOG.has(m.key) && vals.length > 0 && vals.every(v => v > 0),
      get: r => s.vals.get(r.symbol),
    };
  }
  function panelTo2d(fig) {
    const w = fig.querySelector(':scope > .p3d-wrap');
    if (w) { kill(w.querySelector('.p3d-plot')); w.remove(); }
    fig.querySelectorAll(':scope > .p3d-mis').forEach(e => e.remove());
    fig.classList.remove('p3d-on');
  }
  function panel3d(fig, plot, c, noteEl) {
    const key = 'p:' + c.id, ax = cmpAx(c), P = preset(c.g, c.id);
    const own = (has('cmpAxes') && cmpAxes()[c.id]) || {};
    const okStat = k => { const s = statRaw(k); return !!s && s.n >= 3; };
    const px = resolveKey(P.x), py = resolveKey(P.y);
    const xk = !own.x && px && okStat(px) ? px : ax.x, yk = !own.y && py && okStat(py) && py !== xk ? py : ax.y;
    const allKeys = [].concat(...Object.values(cmpOptList() || {})).map(m => m.key);
    const zk = pickZ(key, xk, yk, [...P.z.map(resolveKey), ...allKeys], okStat);
    let wrap = fig.querySelector(':scope > .p3d-wrap');
    if (!wrap) { plot.insertAdjacentHTML('afterend', WRAP); wrap = fig.querySelector(':scope > .p3d-wrap'); }
    let out = fig.querySelector(':scope > .p3d-mis');   // under the X select, above the panel note
    if (!out) {
      out = document.createElement('p'); out.className = 'p3d-mis';
      const xr = fig.querySelector(':scope > .cmp-axx'); (xr || wrap).insertAdjacentElement('afterend', out);
    }
    fig.classList.add('p3d-on');
    plot.innerHTML = ''; plot._pts = [];
    const sel = wrap.querySelector('[data-p3d-z]');
    sel.dataset.p3dKey = key;
    sel.innerHTML = cmpOptsHtml(zk || '');
    sel.querySelectorAll('option').forEach(op => { if (op.value === xk || op.value === yk) op.disabled = true; });
    const box = wrap.querySelector('.p3d-plot');
    const sx = cmpStat(xk), sy = cmpStat(yk), sz = zk && cmpStat(zk);
    if (!sx || !sy || !sz) { kill(box); box.innerHTML = '<p class="p3d-empty">No third metric with enough values for this set.</p>'; out.textContent = ''; return; }
    const A = [axisFromStat(sx), axisFromStat(sy), axisFromStat(sz)];
    const h = scatter3d(box, key, A, CMP.rows, CMP.S, noteEl, 340, { noPlane: overlapping(xk, yk, zk) ? overlapWhy(A) : null });
    if (h) liveMis(box, h, out); else out.textContent = '';
  }
  function hookPanels() {
    const orig = window.cmpScatter;
    if (typeof orig !== 'function') return false;
    if (orig._p3d || orig._cv3d) return true;
    const w = function (plot, c, noteEl) {
      const fig = plot && plot.closest && plot.closest('.cmp-panel');
      if (!fig || !c || !c.id || !window.S3D || !window.CVW) return orig.apply(this, arguments);
      const key = 'p:' + c.id;
      try {
        chipsSync(fig.querySelector('figcaption'), key, html => {
          const cap = fig.querySelector('figcaption'), rb = cap.querySelector(':scope > .cmp-reset');
          if (rb) rb.insertAdjacentHTML('afterend', html); else cap.insertAdjacentHTML('beforeend', html);
        });
      } catch (e) { console.error('peer3d · chips', e); }
      if (mode(key) !== '3d') { panelTo2d(fig); return orig.apply(this, arguments); }
      try { panel3d(fig, plot, c, noteEl); } catch (e) { console.error('peer3d · panel ' + c.id, e); panelTo2d(fig); return orig.apply(this, arguments); }
      return undefined;
    };
    w._p3d = orig;
    window.cmpScatter = w;
    return true;
  }
  function redrawPanel(id) {
    const root = has('cvQ') && cvQ('cv-cmp'), c = typeof CMP_CHARTS !== 'undefined' && CMP_CHARTS.find(q => q.id === id);
    const fig = root && root.querySelector(`.cmp-panel[data-cmp-id="${CSS.escape(id)}"]`);
    if (c && fig) window.cmpScatter(fig.querySelector('.cmp-plot'), c, fig.querySelector('.cmp-note'));
  }

  /* axis titles: the Charts metric labels are long for a 3D axis — short forms, and phone forms for narrow boxes */
  const AX_LAB = { asset_turn: 'Asset turnover', ret_val: 'ROIC (else ROE)', ev_s: 'EV/Sales', roe: 'ROE', rev_g: 'Revenue growth', pb: 'P/B',
    op_margin: 'Operating margin', vm_b_mult: 'P/B (tangible for lenders)', capex_int: 'Capex % of sales', roic_spread: 'ROIC − WACC',
    vm_roe_act: 'ROE delivered', vm_roe_impl: 'ROE the price implies', accel: 'Accel', r_3w: '3W return', r_1y: '1Y return',
    r_1w: '1W return', r_1m: '1M return', r_6m: '6M return', mcap: 'Market cap', _cv_notch: 'Agency rating', _cv_inotch: 'Bond-market rating' };
  const TITLE_NARROW = { ret_val: 'ROIC', roic_spread: 'ROIC−WACC', asset_turn: 'Asset turn.', capex_int: 'Capex %', op_margin: 'Op margin',
    rev_g: 'Rev. growth', vm_b_mult: 'P/B (tang.)', vm_roe_act: 'ROE deliv.', vm_roe_impl: 'ROE implied', _cv_notch: 'Rating',
    _cv_inotch: 'Bond rating', gross_margin: 'Gross mgn', ev_ebitda_now: 'EV/EBITDA', nd_ebitda: 'ND/EBITDA', req_cagr: 'Needed g',
    r_1w: '1W', r_2w: '2W', r_3w: '3W', r_1m: '1M', r_3m: '3M', r_6m: '6M', r_1y: '1Y', ytd: 'YTD', atr_pct: 'ATR %', mcap: 'Mkt cap' };

  /* ═══ Overview Positioning (#cv-scatter) — absent from today's page; kept for when it returns ═══ */
  function posOpts(d) { return has('cvScOptions') ? ((has('cvSafe') ? cvSafe(() => cvScOptions(d.face, d.cols), []) : cvScOptions(d.face, d.cols)) || []) : []; }
  function posZ(d, key) {
    const opts = posOpts(d), byKey = new Map(opts.map(o => [o.key, o]));
    const ok = k => { const o = byKey.get(k); if (!o) return false; let n = 0; for (const r of d.rows) { try { if (fin(o.get(r))) n++; } catch (e) { /* skip */ } } return n >= 3; };
    const P = preset(d.face, null);
    const ox = P.x && ok(P.x) ? byKey.get(P.x) : d.ox, oy = P.y && ok(P.y) && P.y !== ox.key ? byKey.get(P.y) : d.oy;
    const k = pickZ(key, ox.key, oy.key, [...P.z, ...opts.map(o => o.key)], ok);
    return { opts, ox, oy, oz: k ? byKey.get(k) : null };
  }
  function posControls(box, d, key) {
    const host = (typeof CV !== 'undefined' && CV.el && CV.el.querySelector('#cv-scsel')) || box.parentElement;
    if (!host) return;
    host.querySelectorAll(':scope > .p3d-seg, :scope > .p3d-pz').forEach(e => e.remove());
    let html = chipsHtml(key);
    if (mode(key) === '3d') {
      const { opts, ox, oy, oz } = posZ(d, key);
      html += `<label class="p3d-pz">Z <select data-p3d-z data-p3d-key="${X(key)}">${opts.map(o => `<option value="${X(o.key)}"${oz && o.key === oz.key ? ' selected' : ''}${o.key === ox.key || o.key === oy.key ? ' disabled' : ''}>${X(plain(o.label))}</option>`).join('')}</select></label>`;
    }
    host.insertAdjacentHTML('beforeend', html);
  }
  function posTo2d(box) {
    const w = box.querySelector(':scope > .p3d-wrap');
    if (w) { kill(w.querySelector('.p3d-plot')); w.remove(); }
    box.classList.remove('p3d-on');
  }
  function pos3d(box, d, key) {
    const { ox, oy, oz } = posZ(d, key);
    box.classList.add('p3d-pos', 'p3d-on');
    let wrap = box.querySelector(':scope > .p3d-wrap');
    if (!wrap) { box.insertAdjacentHTML('beforeend', '<div class="p3d-wrap"><div class="p3d-plot"></div><p class="p3d-note"></p><p class="p3d-mis"></p></div>'); wrap = box.querySelector(':scope > .p3d-wrap'); }
    const pbox = wrap.querySelector('.p3d-plot'), out = wrap.querySelector('.p3d-mis'), note = wrap.querySelector('.p3d-note');
    if (!oz) { kill(pbox); pbox.innerHTML = '<p class="p3d-empty">No third metric with enough values on this face.</p>'; out.textContent = ''; return; }
    const ax = o => {
      let all = true;
      for (const r of d.rows) { let v = null; try { v = o.get(r); } catch (e) { /* skip */ } if (fin(v) && v <= 0) all = false; }
      return { key: o.key, short: plain(o.label), fmt: v => plain(o.fmt(v)), get: o.get, int: o.key === '_cv_notch',
        log: typeof CMP_LOG !== 'undefined' && CMP_LOG.has(o.key) && all };
    };
    const A = [ax(ox), ax(oy), ax(oz)];
    const h = scatter3d(pbox, key, A, d.rows, d.S, note, 320, { noPlane: overlapping(ox.key, oy.key, oz.key) ? overlapWhy(A) : null });
    if (h) liveMis(pbox, h, out); else out.textContent = '';
  }
  function hookPositioning() {
    const orig = window.cmpPositioning;
    if (typeof orig !== 'function') return false;
    if (orig._p3d || orig._cv3d) return true;
    const w = function (box, d) {
      if (!box || !d || !d.S || !d.ox || !d.oy || !window.S3D || !window.CVW) return orig.apply(this, arguments);
      const key = 'f:' + (d.face || 'x');
      try { posControls(box, d, key); } catch (e) { console.error('peer3d · positioning chips', e); }
      if (mode(key) !== '3d') { posTo2d(box); return orig.apply(this, arguments); }
      try { pos3d(box, d, key); } catch (e) { console.error('peer3d · positioning', e); posTo2d(box); return orig.apply(this, arguments); }
      return undefined;
    };
    w._p3d = orig;
    window.cmpPositioning = w;
    return true;
  }
  function redrawPositioning() {     // the same call company.js makes when its X / Y selects change
    if (typeof CV === 'undefined' || !CV.S || !CV.peers || !has('cvDrawPeerCharts')) return;
    const cols = cvFaceCols(CV.face, CV.S), all = cvFaceRows(CV.face, [CV.S, ...CV.peers.rows], CV.S);
    cvDrawPeerCharts(all[0], CV.peers, CV.face, cols, all, CV.token);
  }
  const redrawKey = key => { if (key.startsWith('p:')) redrawPanel(key.slice(2)); else if (key.startsWith('f:')) redrawPositioning(); };

  /* ═══ events (delegated; attribute names do not collide with company*.js) ═══ */
  document.addEventListener('click', e => {
    const b = e.target && e.target.closest ? e.target.closest('[data-p3d-mode]') : null;
    if (!b) return;
    const key = b.dataset.p3dKey, m = b.dataset.p3dMode;
    if (!key || mode(key) === m) return;
    setMode(key, m);
    redrawKey(key);
  });
  document.addEventListener('click', e => {   // the peer-plane switch: one preference, every live 3D chart redraws
    const b = e.target && e.target.closest && e.target.closest('[data-p3d-plane]'); if (!b) return;
    ST.plane = !ST.plane; savePlane();
    const keys = new Set([...live].map(r => r.key).filter(Boolean));
    keys.forEach(redrawKey);
  });
  document.addEventListener('click', e => {   // ↺ Best angle: the chart turns back to the angle picked for it
    const b = e.target && e.target.closest && e.target.closest('[data-p3d-best]'); if (!b) return;
    purge();
    for (const r of live) if (r.key === b.dataset.p3dBest && r.h && r.h.view) { r.h.view('best'); break; }
  });
  document.addEventListener('change', e => {
    const t = e.target;
    if (!t || !t.matches) return;
    if (!t.matches('[data-p3d-z]')) return;
    const key = t.dataset.p3dKey;
    ST.z[key] = t.value; saveZ();
    redrawKey(key);
  });

  /* ═══ boot: hook at once if company*.js already ran (deferred), else after DOMContentLoaded / load ═══ */
  let tries = 0;
  const BOOT = { readyState: document.readyState, hooked: null };
  function hook() {
    const a = hookPanels(), b = hookPositioning();
    BOOT.hooked = a && b; BOOT.hookState = document.readyState;
    if (!BOOT.hooked && tries++ < 1) { window.addEventListener('load', hook, { once: true }); return; }
    if (typeof CMP !== 'undefined' && CMP.S && has('cvQ') && cvQ('cv-cmp') && has('cmpRedraw')) window.cmpRedraw();
    if (typeof CV !== 'undefined' && CV.el && CV.el.querySelector('#cv-scatter')) redrawPositioning();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', hook, { once: true });
  else hook();

  window.PEER3D = {
    boot: BOOT, state: ST, mode,
    measure(id, view) {        // misread() of a Charts panel in 3D (id = panel id; view 'best' | 'iso' | {az, el}): {pct, x, y, z, any}
      const h = PEER3D.handle(id); return h ? h.misread(view) : null;
    },
    handle(id) {               // the S3D handle of a Charts panel in 3D (best(), current(), view(), camera() …) or null
      purge();
      for (const r of live) { const f = r.el.closest && r.el.closest('.cmp-panel'); if (f && f.dataset.cmpId === id) return r.h; }
      return null;
    },
    handles: () => { purge(); return live.size; },
    _t: { readout, thinLabels, overlapping, gapAbs, gapSigned, ranksHtml, pickZ, sameAs, preset, resolveKey, bestLine, cam, camFor, camSave },
  };
})();
