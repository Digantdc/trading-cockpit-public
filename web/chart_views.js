/* chart_views.js — CVW: one-click SECONDARY views for any chart, site-wide (lane p2-core, 2026-10-23). Public file.
   Owner rule (2026-10-23): the best view stays PRIMARY and unchanged; other views (Curves · Heat map · 3D …) are one-click
   chips — no confirm dialogs, ONE line of chrome, the primary chip first and marked (•, "best view"), the reader's choice
   remembered per chart id (localStorage 'cvw.v.<id>', every access in try/catch; works without storage).
   ONE global: CVW. Classic script, no dependencies; CVW.surface needs window.S3D (surface3d.js) and gridViews drops the
   3D chip when it is missing. Colours = the page's CSS tokens (--text --muted --border --row-border --panel --accent --bull
   --bear; reference / median lines --cvc-orange, never --muted beside the accent). Every renderer redraws on data-theme /
   data-skin / class change and when its width changes; SVG text is real text (hover, copy, readable at 375 px).

   ── mounting views ──
   CVW.mount(el, {id, views:[{key, label, draw(box, ctx), tip?}], primary, extra?, onChange?(key)}) → M
       Chip row (only when there are 2+ views or an `extra`) + one box per view. Only the chosen view is drawn — lazily, the
       first time it is shown; showing it again calls its handle's redraw(). draw(box, ctx) may return {redraw?, destroy?,
       camera?}; ctx = {id, key, camera} (camera = the last 3D angle of this chart, so a re-mount keeps the reader's
       rotation). The primary view's draw can simply call an existing chart function on `box`.
       extra = html string or element at the right end of the chip row (e.g. a Level | 5-day change switch).
       Re-mounting the same el destroys the previous mount. A view whose draw throws shows a one-line note (console has it).
       M = {el, primary, set(key), current(), box(key), redraw(), destroy()}
   CVW.pref(id) → the remembered view key or null · CVW.pref(id, key) stores it (what mount does on a chip click).
   CVW.chipsHtml(views[{key,label,tip?}], cur, primary, attr='data-cvw-k', more='') → html of a chip row (class cvw-bar)
       for places where a full mount does not fit (e.g. a figcaption); the caller wires its own delegated click on [attr].

   ── renderers on a GRID ──
   GRID = {x[], y[], z[][] (z[iy][ix]; null = no data — gaps stay blank, never interpolated), xLabel, yLabel, zLabel,
           xFmt(v), yFmt(v), zFmt(v) (default: short numbers), diverging? (colour centred on zCenter, default 0),
           points?[{x, y, z}] (measured values drawn as dots on the matching curve)}
   CVW.curves(el, grid, {by:'row'|'col', …}) → handle
       by 'row' (default) = one line per y value, x across (colour = y); by 'col' = one line per x value, y across.
       Lines are coloured in order along a viridis ramp (one line = the accent colour); legend above (gradient past 12 lines).
       opts: height (240), lines [values] = draw only these rows / columns, lineName(v, i) → legend / tooltip name,
             hScale 'lin'|'sqrt'|'log' (horizontal axis), hTicks [values], hRange [lo, hi], zRange [lo, hi],
             ref [{axis:'h'|'z', v, label}] = dashed reference lines in --cvc-orange (diverging grids get the zCenter line),
             labels true|false|'auto' (values printed on the points; auto = 16 points or fewer), legend false,
             tip(d) → html with d = {x, y, z, line, measured}. Hover: the nearest point, its line highlighted.
   CVW.heat(el, grid, {}) → handle
       Cells sequential (viridis — the same ramp as the 3D surface) or diverging (bear ↔ neutral ↔ bull around zCenter);
       first row at the top (opts.flipY = first row at the bottom); numbers printed in the cells when they fit
       (opts.numbers 'auto'|true|false); colour scale line under the map. opts: rowHeight, xTicks / yTicks (label the
       nearest column / row only), zRange, tip(d) → html with d = {x, y, z}.
   CVW.surface(el, grid, {}) → the S3D handle. opts pass through to S3D.surface (height, xScale/yScale, xTicks/yTicks,
       camera, tip, mesh …); its preset-button row is off (bar:false) so the chart keeps one line of chips.
       BEST ANGLE + camera policy (lane p3-best-angle 2026-10-24, owner: "one default view, so I don't have to move it"):
       every 3D surface opens at its own best angle (S3D 'best'); inside a mount, the chip row then carries
       "↺ Best angle" while the 3D view shows — marked on while the chart sits at that angle, one click turns it back.
       A reader's rotation is remembered ONLY for the same chart: mount keeps the angle per chart id with a signature of
       the grid (labels, axes, values — CVW._gridSig; ctx.camera = {bySig}) and CVW.surface uses only the angle kept for
       ITS grid, so another company / Level vs Change / new data opens at its own best angle (coming back to a chart
       finds its angle again); an angle left at 'best' is not remembered at all.
   CVW.bestChipHtml(on, attrs='data-cvw-best') → html of the "↺ Best angle" chip (one label and tip everywhere: peer3d.js
       and scatter3d.js use it beside their 2D | 3D chips and wire their own click to handle.view('best')).
   CVW.gridViews(el, {id, grid, primary:'curves'|'heat'|'3d', views?:['curves','heat','3d'], labels?{curves,heat,'3d'},
       curves?{…}, heat?{…}, surface?{…}, extra?}) → M   — the one-liner most integrations use.
   Handles: {el, redraw(), destroy()}. Helpers: CVW.tokens(el), CVW.ramp(t, T), CVW.lineColour(t, T), CVW.diverge(t, T),
   CVW.nice(lo, hi, n). QA: CVW.alive() = renderers alive. Ship switch: CVW.live() → true / false. */
(function () {
  'use strict';
  if (window.CVW) return;
  const VIR = [[68, 1, 84], [71, 44, 122], [59, 81, 139], [44, 113, 142], [33, 144, 141], [39, 173, 129], [92, 200, 99], [170, 220, 50], [253, 231, 37]];
  const NS = 'http://www.w3.org/2000/svg';
  const fin = v => typeof v === 'number' && isFinite(v);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt0 = v => (!fin(v) ? '' : Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : String(+v.toFixed(2)));
  const cw = s => String(s).length * 6.1 + 2;          // ≈ width of 10 px text, px
  const r1 = v => Math.round(v * 10) / 10;

  /* ═══ tokens + colour ═══ */
  let pc;
  function rgbOf(s, fb) {
    pc = pc || document.createElement('canvas').getContext('2d');
    pc.fillStyle = fb; pc.fillStyle = (s || '').trim() || fb;
    const v = pc.fillStyle;
    if (v[0] === '#') return [1, 3, 5].map(i => parseInt(v.slice(i, i + 2), 16));
    const m = v.match(/[\d.]+/g); return m ? [+m[0], +m[1], +m[2]] : [128, 128, 128];
  }
  const lum = c => c[0] * 0.299 + c[1] * 0.587 + c[2] * 0.114;
  const lerp3 = (a, b, f) => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
  const css = c => `rgb(${Math.round(c[0])},${Math.round(c[1])},${Math.round(c[2])})`;
  function tokens(el) {
    const cs = getComputedStyle(el || document.documentElement), g = n => (cs.getPropertyValue(n) || '').trim();
    const panel = rgbOf(g('--panel'), '#ffffff'), dark = lum(panel) < 128;
    return {
      panel, dark, text: g('--text') || (dark ? '#e6edf3' : '#1f2933'), muted: g('--muted') || '#6b7684',
      // --cvw-line / --cvw-grid: set by the Bonds / Nation glue CSS (their skins own the Cockpit names); unset here.
      // --bull / --bear fall back to the siblings' --green / --red, which Classic on those sites does not alias (2026-11-21)
      border: g('--cvw-line') || g('--border') || g('--line') || '#d5dbe3',
      grid: g('--cvw-grid') || g('--row-border') || g('--border') || g('--line') || '#e3e7ee', accent: g('--accent') || '#2962ff',
      ref: g('--cvc-orange') || (dark ? '#f28c3a' : '#d9701a'),
      bull: rgbOf(g('--bull') || g('--green'), '#1a7f37'), bear: rgbOf(g('--bear') || g('--red'), '#c62828'),
      mid: lerp3(panel, [128, 128, 128], dark ? 0.35 : 0.3),
    };
  }
  function viridis(t) {
    t = Math.max(0, Math.min(1, t)); const n = VIR.length - 1, i = Math.min(n - 1, Math.floor(t * n));
    return lerp3(VIR[i], VIR[i + 1], t * n - i);
  }
  const ramp = (t, T) => viridis(T && T.dark ? 0.15 + 0.85 * t : t);                 // cells (same as the 3D surface)
  const lineColour = (t, T) => viridis(T && T.dark ? 0.28 + 0.72 * t : 0.84 * t);   // lines: no pale end on the page
  function diverge(t, T) {
    t = Math.max(0, Math.min(1, t));
    return t < 0.5 ? lerp3(T.bear, T.mid, t / 0.5) : lerp3(T.mid, T.bull, (t - 0.5) / 0.5);
  }
  function nice(lo, hi, n) {
    if (!(hi > lo)) return fin(lo) ? [lo] : [];
    const raw = (hi - lo) / Math.max(1, n), p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p;
    const st = p * (m < 1.5 ? 1 : m < 3 ? 2 : m < 7 ? 5 : 10), out = [];
    for (let v = Math.ceil(lo / st - 1e-9) * st; v <= hi + st * 1e-9; v += st) out.push(Math.abs(v) < st * 1e-9 ? 0 : +v.toPrecision(12));
    return out;
  }
  const TF = { lin: v => v, sqrt: v => Math.sqrt(Math.max(0, v)), log: v => Math.log(Math.max(1e-9, v)) };

  /* ═══ storage ═══ */
  const LS = 'cvw.v.';
  function pref(id, key) {
    if (!id) return null;
    try {
      if (key === undefined) return localStorage.getItem(LS + id);
      localStorage.setItem(LS + id, String(key));
    } catch (e) { /* storage blocked: the choice lives for this page only */ }
    return key === undefined ? null : key;
  }

  /* ═══ live renderers: theme / skin / width ═══ */
  const LIVE = new Set();
  let mo = null;
  function watchTheme() {
    if (mo || typeof MutationObserver === 'undefined') return;
    mo = new MutationObserver(() => {
      for (const r of [...LIVE]) {
        if (!r.el.isConnected) { r.destroy(); continue; }
        if (r.el.clientWidth) r.redraw(); else r.dirty = true;
      }
    });
    const o = { attributes: true, attributeFilter: ['data-theme', 'data-skin', 'class'] };
    mo.observe(document.documentElement, o);
    if (document.body) mo.observe(document.body, o);
  }
  function renderer(el, paint) {
    if (el._cvwR) el._cvwR.destroy();
    el.classList.add('cvw-plot');
    let W = 0, dead = false;
    const r = {
      el, dirty: false,
      redraw() {
        if (dead) return;
        W = el.clientWidth || W || 600; r.dirty = false;
        try { paint(Math.max(220, W), tokens(el)); } catch (e) { console.error('CVW · draw', e); el.innerHTML = '<p class="cvw-empty">This view could not be drawn.</p>'; }
      },
      destroy() {
        if (dead) return; dead = true;
        if (ro) ro.disconnect(); LIVE.delete(r); if (el._cvwR === r) el._cvwR = null;
      },
    };
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => {
      const w = el.clientWidth;
      if (w && (Math.abs(w - W) > 1 || r.dirty)) r.redraw();
    }) : null;
    if (ro) ro.observe(el);
    el._cvwR = r; LIVE.add(r); watchTheme();
    r.redraw();
    return r;
  }

  /* ═══ grid normalising + tooltip ═══ */
  function norm(g) {
    g = g || {};
    const x = (g.x || []).map(Number), y = (g.y || []).map(Number);
    const z = y.map((_, iy) => x.map((__, ix) => { const v = g.z && g.z[iy] ? g.z[iy][ix] : null; return fin(v) ? v : null; }));
    return {
      x, y, z, diverging: !!g.diverging, zCenter: fin(g.zCenter) ? g.zCenter : 0,
      xLabel: g.xLabel || 'x', yLabel: g.yLabel || 'y', zLabel: g.zLabel || 'value',
      xFmt: g.xFmt || fmt0, yFmt: g.yFmt || fmt0, zFmt: g.zFmt || fmt0,
      points: (g.points || []).filter(p => p && fin(p.x) && fin(p.y) && fin(p.z)),
    };
  }
  function tipEl(el) {
    let t = el.querySelector(':scope > .cvw-tip');
    if (!t) { t = document.createElement('div'); t.className = 'cvw-tip'; t.setAttribute('role', 'tooltip'); el.appendChild(t); }
    return t;
  }
  function placeTip(el, tip, html, px, py) {
    if (!html) { tip.style.display = 'none'; return; }
    tip.innerHTML = html; tip.style.display = 'block';
    const W = el.clientWidth || 600, tw = tip.offsetWidth, th = tip.offsetHeight;
    let left = px + 14; if (left + tw > W - 2) left = Math.max(2, px - tw - 12);
    let top = py + 12; if (top + th > el.clientHeight + 40) top = Math.max(0, py - th - 10);
    tip.style.left = left + 'px'; tip.style.top = top + 'px';
  }
  const svgOpen = (W, H, label) => `<svg class="cvw-svg" xmlns="${NS}" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">`;
  const txt = (x, y, s, cls, anchor, extra) => `<text x="${r1(x)}" y="${r1(y)}" class="${cls || 'cvw-tk'}"${anchor ? ` text-anchor="${anchor}"` : ''}${extra || ''}>${esc(s)}</text>`;

  /* ═══ CVW.curves ═══ */
  function curves(el, grid, o) {
    o = o || {};
    const G = norm(grid), byRow = o.by !== 'col';
    const hv = byRow ? G.x : G.y, lv = byRow ? G.y : G.x;
    const hFmt = o.hFmt || (byRow ? G.xFmt : G.yFmt), lFmt = byRow ? G.yFmt : G.xFmt;
    const hLab = byRow ? G.xLabel : G.yLabel, lLab = byRow ? G.yLabel : G.xLabel;
    const tf = TF[o.hScale] || TF.lin;
    const want = Array.isArray(o.lines) ? o.lines.map(Number) : null;
    const lines = [];
    lv.forEach((v, i) => {
      if (want && !want.some(w => Math.abs(w - v) < 1e-9)) return;
      const pts = hv.map((h, j) => { const z = byRow ? G.z[i][j] : G.z[j][i]; return fin(z) && fin(h) ? { h, z } : null; });
      if (!pts.some(Boolean)) return;
      const meas = G.points.filter(p => Math.abs((byRow ? p.y : p.x) - v) < 1e-9).map(p => ({ h: byRow ? p.x : p.y, z: p.z, m: true }));
      lines.push({ v, i, pts, meas, name: o.lineName ? o.lineName(v, i) : lFmt(v) });
    });
    const order = lines.slice().sort((a, b) => a.v - b.v);
    order.forEach((L, k) => { L.t = order.length > 1 ? k / (order.length - 1) : 0.5; });
    const all = [].concat(...lines.map(L => L.pts.filter(Boolean)));
    const tip = () => tipEl(el);
    let hot = -1;

    function paint(W, T) {
      const H = o.height || 240;
      if (!lines.length) { el.innerHTML = '<p class="cvw-empty">No values to draw.</p>'; return; }
      const colOf = L => (lines.length === 1 ? T.accent : css(lineColour(L.t, T)));
      // ranges
      let [hlo, hhi] = o.hRange || [Math.min(...all.map(p => p.h)), Math.max(...all.map(p => p.h))];
      if (!(hhi > hlo)) { const d = Math.abs(hlo) * 0.1 || 1; hlo -= d; hhi += d; }
      const zs = all.map(p => p.z).concat(...lines.map(L => L.meas.filter(p => p.h >= hlo && p.h <= hhi).map(p => p.z)));
      (o.ref || []).forEach(r => { if (r.axis === 'z' && fin(r.v)) zs.push(r.v); });
      if (G.diverging) zs.push(G.zCenter);
      let [zlo, zhi] = o.zRange || [Math.min(...zs), Math.max(...zs)];
      if (!o.zRange) { const pad = (zhi - zlo) * 0.08 || Math.abs(zhi) * 0.1 || 1; zlo -= pad; zhi += pad; }
      const zt = nice(zlo, zhi, H < 200 ? 3 : 4).filter(v => v >= zlo - 1e-9 && v <= zhi + 1e-9);
      const L0 = Math.max(30, ...zt.map(v => cw(G.zFmt(v)))) + 8, R = 14, T0 = 20, B = 36;
      const pw = Math.max(40, W - L0 - R), ph = Math.max(40, H - T0 - B);
      const a = tf(hlo), b = tf(hhi);
      const X = h => L0 + (b > a ? (tf(h) - a) / (b - a) : 0.5) * pw;
      const Y = z => T0 + (1 - (z - zlo) / ((zhi - zlo) || 1)) * ph;
      let ht = (o.hTicks || nice(hlo, hhi, Math.max(2, Math.min(7, Math.floor(pw / 70))))).filter(v => v >= hlo - 1e-9 && v <= hhi + 1e-9);
      // thin horizontal ticks that would collide
      const kept = []; let lastX = -1e9;
      ht.forEach(v => { const xx = X(v), w = cw(hFmt(v)); if (xx - w / 2 > lastX + 4) { kept.push(v); lastX = xx + w / 2; } });
      ht = kept;
      let s = svgOpen(W, H, `${G.zLabel} by ${hLab}, one line per ${lLab}`);
      zt.forEach(v => { s += `<line class="cvw-gl" x1="${L0}" x2="${L0 + pw}" y1="${r1(Y(v))}" y2="${r1(Y(v))}"/>`; s += txt(L0 - 6, Y(v) + 3.5, G.zFmt(v), 'cvw-tk', 'end'); });
      s += `<line class="cvw-ax" x1="${L0}" x2="${L0 + pw}" y1="${T0 + ph}" y2="${T0 + ph}"/>`;
      ht.forEach(v => { s += `<line class="cvw-ax" x1="${r1(X(v))}" x2="${r1(X(v))}" y1="${T0 + ph}" y2="${T0 + ph + 4}"/>` + txt(X(v), T0 + ph + 15, hFmt(v), 'cvw-tk', 'middle'); });
      s += txt(L0 + pw / 2, H - 4, hLab, 'cvw-at', 'middle');
      s += txt(4, 12, G.zLabel, 'cvw-at', 'start');
      // reference lines
      const refs = (o.ref || []).slice();
      if (G.diverging && zlo < G.zCenter && zhi > G.zCenter) refs.push({ axis: 'z', v: G.zCenter, label: '' });
      refs.forEach(r => {
        if (!fin(r.v)) return;
        if (r.axis === 'z') {
          if (r.v < zlo || r.v > zhi) return;
          s += `<line class="cvw-ref" x1="${L0}" x2="${L0 + pw}" y1="${r1(Y(r.v))}" y2="${r1(Y(r.v))}" style="stroke:${T.ref}"/>`;
          if (r.label) s += txt(L0 + pw - 2, Y(r.v) - 4, r.label, 'cvw-reft', 'end', ` style="fill:${T.ref}"`);
        } else {
          if (r.v < hlo || r.v > hhi) return;
          s += `<line class="cvw-ref" x1="${r1(X(r.v))}" x2="${r1(X(r.v))}" y1="${T0}" y2="${T0 + ph}" style="stroke:${T.ref}"/>`;
          if (r.label) s += txt(X(r.v) + 3, T0 + 8, r.label, 'cvw-reft', 'start', ` style="fill:${T.ref}"`);
        }
      });
      // lines (drawn back to front: the last in order on top)
      const nPts = all.length, lab = o.labels === true || (o.labels !== false && nPts <= 16);
      lines.forEach((L, k) => {
        const c = colOf(L), sw = lines.length === 1 ? 2.4 : 1.8;
        let g = `<g class="cvw-ln${hot === k ? ' cvw-hot' : ''}" data-k="${k}">`, seg = [];
        const flush = () => {
          if (seg.length > 1) g += `<polyline fill="none" stroke="${c}" stroke-width="${sw}" stroke-linejoin="round" stroke-linecap="round" points="${seg.map(p => r1(X(p.h)) + ',' + r1(Y(p.z))).join(' ')}"/>`;
          else if (seg.length === 1) g += `<circle cx="${r1(X(seg[0].h))}" cy="${r1(Y(seg[0].z))}" r="3" fill="${c}"/>`;
          seg = [];
        };
        L.pts.forEach(p => { if (!p || p.h < hlo - 1e-9 || p.h > hhi + 1e-9) flush(); else seg.push(p); });
        flush();
        if (lab || lines.length === 1) L.pts.forEach(p => { if (p && p.h >= hlo - 1e-9 && p.h <= hhi + 1e-9) g += `<circle cx="${r1(X(p.h))}" cy="${r1(Y(p.z))}" r="2.6" fill="${c}"/>`; });
        L.meas.forEach(p => { if (p.h >= hlo && p.h <= hhi && p.z >= zlo && p.z <= zhi) g += `<circle class="cvw-meas" cx="${r1(X(p.h))}" cy="${r1(Y(p.z))}" r="2.1" fill="${c}"/>`; });
        if (lab) L.pts.forEach(p => { if (p && p.h >= hlo - 1e-9 && p.h <= hhi + 1e-9) g += txt(X(p.h), Y(p.z) - 7, G.zFmt(p.z), 'cvw-val', 'middle'); });
        s += g + '</g>';
      });
      s += `<circle class="cvw-ring" r="5" cx="-20" cy="-20"/>`;
      s += '</svg>';
      // legend
      let leg = '';
      if (o.legend !== false && lines.length > 1) {
        if (lines.length <= 12) {
          leg = `<div class="cvw-leg"><span class="cvw-leg-t">${esc(lLab)}</span>` + order.map(L => `<span class="cvw-li" data-k="${lines.indexOf(L)}"><i style="background:${colOf(L)}"></i>${esc(L.name)}</span>`).join('') + '</div>';
        } else {
          const st = [0, 0.25, 0.5, 0.75, 1].map(t => css(lineColour(t, T))).join(',');
          leg = `<div class="cvw-leg"><span class="cvw-leg-t">${esc(lLab)}</span><span class="cvw-li">${esc(order[0].name)}</span><i class="cvw-grad" style="background:linear-gradient(90deg,${st})"></i><span class="cvw-li">${esc(order[order.length - 1].name)}</span><span class="cvw-leg-n">${lines.length} lines</span></div>`;
        }
      }
      const keepTip = el.querySelector(':scope > .cvw-tip');
      el.innerHTML = leg + s;
      if (keepTip) { keepTip.style.display = 'none'; el.appendChild(keepTip); }
      const svg = el.querySelector('svg.cvw-svg'), ring = svg.querySelector('.cvw-ring');
      const cand = [];
      lines.forEach((L, k) => {
        L.pts.forEach(p => { if (p && p.h >= hlo - 1e-9 && p.h <= hhi + 1e-9) cand.push({ k, L, p, sx: X(p.h), sy: Y(p.z) }); });
        L.meas.forEach(p => { if (p.h >= hlo && p.h <= hhi && p.z >= zlo && p.z <= zhi) cand.push({ k, L, p, sx: X(p.h), sy: Y(p.z) }); });
      });
      const setHot = k => {
        hot = k;
        svg.classList.toggle('cvw-dim', k >= 0);
        svg.querySelectorAll('.cvw-ln').forEach(gg => gg.classList.toggle('cvw-hot', +gg.dataset.k === k));
        el.querySelectorAll('.cvw-li[data-k]').forEach(li => li.classList.toggle('cvw-hot', +li.dataset.k === k));
      };
      svg.addEventListener('pointermove', e => {
        const rc = svg.getBoundingClientRect(), mx = e.clientX - rc.left, my = e.clientY - rc.top;
        let best = null, bd = 30;
        cand.forEach(c => { const d = Math.hypot(c.sx - mx, (c.sy - my) * 0.8); if (d < bd) { bd = d; best = c; } });
        if (!best) { setHot(-1); ring.setAttribute('cx', -20); tip().style.display = 'none'; return; }
        setHot(best.k); ring.setAttribute('cx', r1(best.sx)); ring.setAttribute('cy', r1(best.sy));
        const d = { x: byRow ? best.p.h : best.L.v, y: byRow ? best.L.v : best.p.h, z: best.p.z, line: best.L.v, measured: !!best.p.m };
        const html = o.tip ? o.tip(d) : `<b>${esc(lLab)} ${esc(best.L.name)}</b><br>${esc(hLab)}: ${esc(hFmt(best.p.h))}<br>${esc(G.zLabel)}: <b>${esc(G.zFmt(best.p.z))}</b>${d.measured ? '<br><i>measured</i>' : ''}`;
        const off = svg.offsetTop;
        placeTip(el, tip(), html, svg.offsetLeft + best.sx, off + best.sy);
      });
      svg.addEventListener('pointerleave', () => { setHot(-1); ring.setAttribute('cx', -20); tip().style.display = 'none'; });
      el.querySelectorAll('.cvw-li[data-k]').forEach(li => {
        li.addEventListener('pointerenter', () => setHot(+li.dataset.k));
        li.addEventListener('pointerleave', () => setHot(-1));
      });
      if (hot >= 0) setHot(hot);
    }
    return renderer(el, paint);
  }

  /* ═══ CVW.heat ═══ */
  function heat(el, grid, o) {
    o = o || {};
    const G = norm(grid), nx = G.x.length, ny = G.y.length;
    const vals = [].concat(...G.z).filter(fin);
    const tip = () => tipEl(el);
    function paint(W, T) {
      if (!vals.length || !nx || !ny) { el.innerHTML = '<p class="cvw-empty">No values to draw.</p>'; return; }
      let [lo, hi] = o.zRange || [Math.min(...vals), Math.max(...vals)];
      if (G.diverging && !o.zRange) { const m = Math.max(Math.abs(lo - G.zCenter), Math.abs(hi - G.zCenter)) || 1; lo = G.zCenter - m; hi = G.zCenter + m; }
      const tOf = v => (hi > lo ? (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo) : 0.5);
      const col = v => (G.diverging ? diverge(tOf(v), T) : ramp(tOf(v), T));
      const ylabs = G.y.map(v => G.yFmt(v));
      const L0 = Math.max(26, ...ylabs.map(cw)) + 8, R = 8, T0 = 18, B = 34;
      const pw = Math.max(40, W - L0 - R), cwid = pw / nx;
      const rowH = o.rowHeight || (ny <= 16 ? 24 : Math.max(2, Math.floor(300 / ny)));
      const ph = rowH * ny, H = T0 + ph + B;
      const rowY = iy => T0 + (o.flipY ? ny - 1 - iy : iy) * rowH;
      const strs = []; for (let iy = 0; iy < ny; iy++) for (let ix = 0; ix < nx; ix++) if (fin(G.z[iy][ix])) strs.push(G.zFmt(G.z[iy][ix]));
      const maxTw = Math.max(0, ...strs.map(s => s.length * 5.7 + 4));
      const nums = o.numbers === true ? rowH >= 11 : o.numbers === false ? false : (cwid >= maxTw && rowH >= 14);
      let s = svgOpen(W, H, `${G.zLabel} by ${G.xLabel} and ${G.yLabel}, heat map`);
      s += `<rect class="cvw-hframe" x="${L0}" y="${T0}" width="${r1(pw)}" height="${ph}"/>`;
      const seam = cwid < 4 || rowH < 4 ? 0.6 : 0;
      for (let iy = 0; iy < ny; iy++) for (let ix = 0; ix < nx; ix++) {
        const v = G.z[iy][ix]; if (!fin(v)) continue;
        const c = col(v), x0 = L0 + ix * cwid, y0 = rowY(iy);
        s += `<rect x="${r1(x0)}" y="${y0}" width="${r1(cwid + seam)}" height="${rowH + (seam ? 0.6 : 0)}" fill="${css(c)}"${seam ? '' : ' class="cvw-cell"'}/>`;
        if (nums) s += txt(x0 + cwid / 2, y0 + rowH / 2 + 3.5, G.zFmt(v), 'cvw-num', 'middle', ` style="fill:${lum(c) > 150 ? '#111' : '#fff'}"`);
      }
      // labels: y on the left, x below; o.xTicks / o.yTicks label the nearest column / row only
      const pick = (vals2, ticks, size, need) => {
        if (ticks) return [...new Set(ticks.map(t => { let bi = 0; vals2.forEach((v, i) => { if (Math.abs(v - t) < Math.abs(vals2[bi] - t)) bi = i; }); return bi; }))];
        const step = Math.max(1, Math.ceil(need / size)), out = [];
        for (let i = 0; i < vals2.length; i += step) out.push(i);
        return out;
      };
      const xl = pick(G.x, o.xTicks, cwid, Math.max(...G.x.map(v => cw(G.xFmt(v)))) + 6);
      let lastR = -1e9;
      xl.forEach(ix => {
        const xx = L0 + (ix + 0.5) * cwid, w = cw(G.xFmt(G.x[ix]));
        if (xx - w / 2 < lastR + 3) return; lastR = xx + w / 2;
        s += txt(Math.min(W - w / 2 - 1, xx), T0 + ph + 13, G.xFmt(G.x[ix]), 'cvw-tk', 'middle');
      });
      pick(G.y, o.yTicks, rowH, 12).forEach(iy => { s += txt(L0 - 5, rowY(iy) + rowH / 2 + 3.5, ylabs[iy], 'cvw-tk', 'end'); });
      s += txt(L0 + pw / 2, H - 4, G.xLabel, 'cvw-at', 'middle');
      s += txt(4, 12, G.yLabel + ' ↓', 'cvw-at', 'start');
      s += `<rect class="cvw-hcur" x="-50" y="-50" width="0" height="0"/></svg>`;
      // colour scale
      const stops = (G.diverging ? [0, 0.25, 0.5, 0.75, 1].map(t => css(diverge(t, T))) : [0, 0.25, 0.5, 0.75, 1].map(t => css(ramp(t, T)))).join(',');
      const scale = `<div class="cvw-scale"><span class="cvw-leg-t">${esc(G.zLabel)}</span><b>${esc(G.zFmt(lo))}</b><i class="cvw-grad" style="background:linear-gradient(90deg,${stops})"></i><b>${esc(G.zFmt(hi))}</b>${G.diverging ? `<span class="cvw-leg-n">centre ${esc(G.zFmt(G.zCenter))}</span>` : ''}</div>`;
      const keepTip = el.querySelector(':scope > .cvw-tip');
      el.innerHTML = s + scale;
      if (keepTip) { keepTip.style.display = 'none'; el.appendChild(keepTip); }
      const svg = el.querySelector('svg.cvw-svg'), cur = svg.querySelector('.cvw-hcur');
      svg.addEventListener('pointermove', e => {
        const rc = svg.getBoundingClientRect(), mx = e.clientX - rc.left, my = e.clientY - rc.top;
        const ix = Math.floor((mx - L0) / cwid); let iy = Math.floor((my - T0) / rowH); if (o.flipY) iy = ny - 1 - iy;
        const v = ix >= 0 && ix < nx && iy >= 0 && iy < ny ? G.z[iy][ix] : null;
        if (!fin(v)) { cur.setAttribute('width', 0); tip().style.display = 'none'; return; }
        cur.setAttribute('x', r1(L0 + ix * cwid)); cur.setAttribute('y', rowY(iy)); cur.setAttribute('width', r1(Math.max(2, cwid))); cur.setAttribute('height', Math.max(2, rowH));
        const d = { x: G.x[ix], y: G.y[iy], z: v };
        const html = o.tip ? o.tip(d) : `${esc(G.xLabel)}: ${esc(G.xFmt(d.x))}<br>${esc(G.yLabel)}: ${esc(G.yFmt(d.y))}<br>${esc(G.zLabel)}: <b>${esc(G.zFmt(v))}</b>`;
        placeTip(el, tip(), html, svg.offsetLeft + mx, svg.offsetTop + my);
      });
      svg.addEventListener('pointerleave', () => { cur.setAttribute('width', 0); tip().style.display = 'none'; });
    }
    return renderer(el, paint);
  }

  /* ═══ CVW.surface ═══ */
  function gridSig(G) {   // the identity of a chart's data: labels, axes and values → a short hash (same grid = same string)
    const str = [G.xLabel, G.yLabel, G.zLabel, (G.x || []).join(','), (G.y || []).join(','),
      (G.z || []).map(r => (r || []).map(v => (fin(v) ? +v.toPrecision(6) : '')).join(',')).join(';')].join('|');
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return (h >>> 0).toString(36) + '.' + str.length.toString(36);
  }
  function surface(el, grid, o) {
    if (!window.S3D || typeof window.S3D.surface !== 'function') { el.innerHTML = '<p class="cvw-empty">The 3D view is not available on this page.</p>'; return null; }
    const G = norm(grid), sig = gridSig(G);
    o = Object.assign({}, o || {});
    if (o.camera && o.camera.bySig) {   // mount's memory for this chart id: only the angle remembered for THIS grid
      const c = o.camera.bySig[sig]; if (c) o.camera = c; else delete o.camera;
    } else if (o.camera && o.camera.sig !== undefined && o.camera.sig !== sig) delete o.camera;   // another chart: its own best angle
    const box = el.closest ? el.closest('.cvw-view') : null, mine = o.onView;
    o.onView = cur => {
      if (mine) { try { mine(cur); } catch (e) { console.error('CVW · onView', e); } }
      if (box && box._cvwView) box._cvwView();
    };
    const h = window.S3D.surface(el, Object.assign({
      x: G.x, y: G.y, z: G.z, points: G.points, diverging: G.diverging, zCenter: G.zCenter,
      xLabel: G.xLabel, yLabel: G.yLabel, zLabel: G.zLabel, xFmt: G.xFmt, yFmt: G.yFmt, zFmt: G.zFmt,
      bar: false, height: (el.clientWidth || 600) < 480 ? 300 : 340,
    }, o));
    if (h) { h.cvwSig = sig; if (box) { box._cvwS3D = h; if (box._cvwView) box._cvwView(); } }
    return h;
  }

  /* ═══ chips + mount ═══ */
  function chipsHtml(views, cur, primary, attr, more) {
    attr = attr || 'data-cvw-k';
    return `<span class="cvw-bar" role="group" aria-label="Chart view">` + views.map(v => {
      const on = v.key === cur, pr = v.key === primary;
      const t = (v.tip ? v.tip + (pr ? ' — ' : '') : '') + (pr ? 'best view for this chart (the default)' : '');
      return `<button type="button" class="cvw-chip${on ? ' on' : ''}${pr ? ' cvw-prim' : ''}" ${attr}="${esc(v.key)}"${more ? ' ' + more : ''} aria-pressed="${on}"${t ? ` title="${esc(t)}"` : ''}>${esc(v.label)}</button>`;
    }).join('') + '</span>';
  }
  const BEST_TIP = 'Turn the chart back to its best angle — picked for this chart\'s data so the fewest points hide or read the wrong way round. Double-clicking the chart does the same.';
  function bestChipHtml(on, attrs) {
    return `<button type="button" class="cvw-chip cvw-best${on ? ' on' : ''}" ${attrs || 'data-cvw-best'} aria-pressed="${!!on}" aria-label="Best angle" title="${esc(BEST_TIP)}">↺ Best<span class="cvw-best-l"> angle</span></button>`;   // phones: "↺ Best" (chart_views.css)
  }
  const CAM = {};   // per chart id + view: {bySig: {gridSig: {az, el, zoom, sig}}} — only angles the reader moved, per grid
  function mount(el, cfg) {
    cfg = cfg || {};
    if (el._cvwM) el._cvwM.destroy();
    const views = (cfg.views || []).filter(v => v && v.key && typeof v.draw === 'function');
    if (!views.length) { el.innerHTML = ''; return null; }
    const prim = views.some(v => v.key === cfg.primary) ? cfg.primary : views[0].key;
    const order = [views.find(v => v.key === prim), ...views.filter(v => v.key !== prim)];
    const id = cfg.id ? String(cfg.id) : null;
    let cur = pref(id); if (!order.some(v => v.key === cur)) cur = prim;
    el.classList.add('cvw'); el.innerHTML = '';
    const bar = document.createElement('div'); bar.className = 'cvw-row';
    if (order.length > 1) bar.innerHTML = chipsHtml(order, cur, prim) + bestChipHtml(false);
    const bc = bar.querySelector('[data-cvw-best]');
    if (bc) bc.hidden = true;
    if (cfg.extra) {
      const ex = document.createElement('span'); ex.className = 'cvw-extra';
      if (typeof cfg.extra === 'string') ex.innerHTML = cfg.extra; else ex.appendChild(cfg.extra);
      bar.appendChild(ex);
    }
    if (order.length > 1 || cfg.extra) el.appendChild(bar);
    const boxes = {}, st = {};
    order.forEach(v => {
      const b = document.createElement('div'); b.className = 'cvw-view'; b.dataset.k = v.key; b.hidden = true; el.appendChild(b); boxes[v.key] = b;
      b._cvwView = () => { if (cur === v.key) bestSync(); };   // CVW.surface calls it on every view change of its 3D chart
    });
    const camKey = k => (id || '') + ':' + k;
    function bestSync() {   // "↺ Best angle": shown while the current view is a 3D chart, on while it sits at its best angle
      if (!bc) return;
      const h = boxes[cur] && boxes[cur]._cvwS3D, on = !!h && typeof h.current === 'function' && h.current() === 'best';
      bc.hidden = !h; bc.classList.toggle('on', on); bc.setAttribute('aria-pressed', on);
    }
    function show(k, save) {
      const v = order.find(q => q.key === k); if (!v) return;
      cur = k;
      bar.querySelectorAll('[data-cvw-k]').forEach(b => { const on = b.dataset.cvwK === k; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
      for (const kk in boxes) boxes[kk].hidden = kk !== k;
      const s = st[k] || (st[k] = {});
      if (!s.drawn) {
        s.drawn = true;
        try { s.h = v.draw(boxes[k], { id, key: k, camera: CAM[camKey(k)] }) || null; } catch (e) {
          console.error('CVW · ' + (id || '') + ' · ' + k, e); boxes[k].innerHTML = '<p class="cvw-empty">This view could not be drawn.</p>';
        }
      } else if (s.h && typeof s.h.redraw === 'function') { try { s.h.redraw(); } catch (e) { /* the view redraws itself next time */ } }
      bestSync();
      if (save) pref(id, k);
      if (save && typeof cfg.onChange === 'function') { try { cfg.onChange(k); } catch (e) { console.error('CVW · onChange', e); } }
    }
    bar.addEventListener('click', e => {
      const t = e.target.closest ? e.target : null; if (!t) return;
      if (t.closest('[data-cvw-best]')) { const h = boxes[cur] && boxes[cur]._cvwS3D; if (h && typeof h.view === 'function') h.view('best'); return; }
      const b = t.closest('[data-cvw-k]'); if (b && bar.contains(b) && b.dataset.cvwK !== cur) show(b.dataset.cvwK, true);
    });
    const M = {
      el, primary: prim,
      set: k => show(k, true), current: () => cur, box: k => boxes[k] || null,
      redraw() { const s = st[cur]; if (s && s.h && s.h.redraw) s.h.redraw(); },
      destroy() {
        for (const k in st) {
          const h = st[k].h; if (!h) continue;
          try {   // camera policy: remember only an angle the reader moved, tagged with its grid so no other chart inherits it
            const s3 = boxes[k] && boxes[k]._cvwS3D;
            if (s3 && typeof s3.camera === 'function') {
              const c = s3.camera(), moved = typeof s3.current !== 'function' || s3.current() !== 'best' || c.zoom !== 1;
              const bag = (CAM[camKey(k)] && CAM[camKey(k)].bySig) ? CAM[camKey(k)] : (CAM[camKey(k)] = { bySig: {} }), sg = s3.cvwSig;
              delete bag.bySig[sg];
              if (moved) {
                bag.bySig[sg] = Object.assign(c, { sig: sg });
                const ks = Object.keys(bag.bySig); if (ks.length > 24) delete bag.bySig[ks[0]];   // oldest first out
              }
            } else if (typeof h.camera === 'function') CAM[camKey(k)] = h.camera();
          } catch (e) { /* no angle */ }
          try { if (typeof h.destroy === 'function') h.destroy(); } catch (e) { /* gone */ }
        }
        if (el._cvwM === M) el._cvwM = null;
        el.innerHTML = '';
      },
    };
    el._cvwM = M;
    show(cur, false);
    return M;
  }
  function gridViews(el, c) {
    c = c || {};
    const want = (c.views || ['curves', 'heat', '3d']).filter(k => k !== '3d' || (window.S3D && window.S3D.surface));
    const lab = Object.assign({ curves: 'Curves', heat: 'Heat map', '3d': '3D' }, c.labels || {});
    const mk = {
      curves: box => curves(box, c.grid, c.curves),
      heat: box => heat(box, c.grid, c.heat),
      '3d': (box, ctx) => surface(box, c.grid, Object.assign({ camera: ctx.camera }, c.surface || {})),
    };
    const tips = { curves: 'one line per row of the grid', heat: 'the grid as coloured cells', '3d': 'the grid as a surface — drag to rotate' };
    return mount(el, {
      id: c.id, primary: c.primary, extra: c.extra, onChange: c.onChange,
      views: want.filter(k => mk[k]).map(k => ({ key: k, label: lab[k], tip: tips[k], draw: mk[k] })),
    });
  }

  /* ONE ship switch for every secondary-view feature (main session 2026-10-23): on localhost everything is live; the
     public site gets them when PUBLIC_ON flips to true at the ship milestone. Integrations call CVW.live() before
     mounting chips; peer3d.js and vol_surface.js gate on it too. */
  const PUBLIC_ON = true;   // SHIPPED 2026-10-24 (owner: "Ship everything")
  const live = () => PUBLIC_ON || /^(127\.0\.0\.1|localhost)$/.test(location.hostname);
  window.CVW = {
    live, PUBLIC_ON,
    mount, gridViews, curves, heat, surface, pref, chipsHtml, bestChipHtml,
    _gridSig: g => gridSig(norm(g)), _cam: CAM,   // for tests / QA
    tokens, ramp, lineColour, diverge, viridis, nice,
    alive: () => LIVE.size,   // renderers alive (QA); NOT the ship switch — that is live()
  };
})();
