/* lab.js — the localhost 3D lab (web/lab3d/index.html), 2026-10-23.
   Question: does a 3D chart say more than the best 2D chart of the SAME numbers? Each use case is drawn twice from one
   grid / point list — S3D (surface3d.js) in 3D, and its best 2D partner — and the engine measures, live, what the 3D
   version costs: hidden = occlusion('iso') / overlap('iso'), misread = misread('iso'). 2D partners are measured on their
   positional axes with the same engine (heat map = 'top', smiles / overlaid curves = 'front') or are plain SVG charts
   (2s10s line, payoff lines, bubble scatter) whose x / y are perpendicular by construction.
   Data: data/*.json written by pipeline/build_lab3d.py. Localhost only — web/lab3d/ never ships. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const fin = v => v !== null && v !== undefined && isFinite(v);
  const f1 = v => (fin(v) ? (+v).toFixed(1) : '—');
  const sg = (v, d) => (fin(v) ? (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(d === undefined ? 1 : d) : '—');
  const pc = v => (fin(v) ? Math.round(v * 100) + '%' : '…');
  const med = a => { const b = a.filter(fin).sort((x, y) => x - y); if (!b.length) return null; const m = b.length >> 1; return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2; };
  const money = v => (fin(v) ? (v < -0.5 ? '−$' : '$') + Math.abs(v).toLocaleString('en-US', { maximumFractionDigits: 0 }) : '—');
  const px = v => (fin(v) ? '$' + (v >= 100 ? v.toFixed(0) : v >= 10 ? v.toFixed(1) : v.toFixed(2)) : '—');
  // yield between measurement chunks via a message port (not throttled like setTimeout); a hidden tab may be frozen
  // after load, so there the chunks simply run straight through — nobody is waiting on the page to respond
  const mc = new MessageChannel(), queue = [];
  mc.port1.onmessage = () => { const f = queue.shift(); if (f) f(); };
  const idle = fn => { if (document.hidden) { fn(); return; } queue.push(fn); mc.port2.postMessage(0); };

  /* ---------------- theme: the Cockpit's key and cycle (Auto -> Light -> Dark) ---------------- */
  function themeInit() {
    const KEY = 'dash-theme-mode', LBL = { auto: '🌗 Auto', light: '☀ Light', dark: '☾ Dark' };
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    let mode = 'auto';
    try { mode = localStorage.getItem(KEY) || 'auto'; } catch (e) { /* private mode */ }
    const apply = (m, save) => {
      mode = LBL[m] ? m : 'auto';
      if (save) { try { localStorage.setItem(KEY, mode); } catch (e) { /* private mode */ } }
      document.documentElement.dataset.theme = mode === 'auto' ? (mq.matches ? 'dark' : 'light') : mode;
      const b = $('theme-btn'); b.textContent = LBL[mode]; b.title = 'Theme: ' + mode + ' (click to cycle)';
    };
    apply(mode, false);
    const follow = () => { if (mode === 'auto') apply('auto', false); };
    if (mq.addEventListener) mq.addEventListener('change', follow); else if (mq.addListener) mq.addListener(follow);
    $('theme-btn').addEventListener('click', () => apply({ auto: 'light', light: 'dark', dark: 'auto' }[mode], true));
  }

  /* ---------------- measurement helpers ---------------- */
  let host = null;
  function offscreen(make) {   // build a chart off-screen at a typical pane width, measure it at the default angle, drop it
    if (!host) { host = document.createElement('div'); host.style.cssText = 'position:absolute;left:-12000px;top:0;width:560px;visibility:hidden'; document.body.appendChild(host); }
    const el = document.createElement('div'); host.appendChild(el);
    const c = make(el);
    const o = c.overlap('iso'), m = c.misread('iso');
    c.destroy(); el.remove();
    return { hid: o ? o.pct : null, mis: m.pct, n: o ? o.total : null };
  }
  function mis2d(c, view, axes) {
    const m = c.misread(view); let b = 0, n = 0;
    axes.forEach(k => { b += m[k].bad; n += m[k].n; });
    return n ? b / n : 0;
  }
  function sampleMedian(id, items, make) {   // chunked so the page stays responsive
    const H = [], M = [], K = []; let i = 0;
    const step = () => {
      const t0 = performance.now();
      while (i < items.length && performance.now() - t0 < 40) {
        try { const r = offscreen(el => make(el, items[i])); H.push(r.hid); M.push(r.mis); K.push(r.n); } catch (e) { /* one bad item never blocks the board */ }
        i++;
      }
      if (i < items.length) idle(step);
      else { SC[id].med = { hid: med(H), mis: med(M), n: items.length, all: { hid: H, mis: M, nodes: K } }; board(); }
    };
    idle(step);
  }
  const measLine = (occ, mis, extra) => `At the default 3D angle: <b>${occ ? occ.hidden + ' of ' + occ.total : '—'}</b> ${extra || 'grid nodes'} hidden (<b>${pc(occ && occ.pct)}</b>) · <b>${pc(mis.pct)}</b> of ${mis.any.n.toLocaleString()} pairs misread (x ${mis.x.bad}/${mis.x.n}, y ${mis.y.bad}/${mis.y.n}, z ${mis.z.bad}/${mis.z.n}).`;
  const meas2 = (m2, what) => `2D: <b>0</b> hidden · <b>${pc(m2)}</b> misread on its positional axes${what ? ' — ' + what : ''}.`;

  /* ---------------- scoreboard ---------------- */
  const SC = {
    vol: { name: 'Vol surface', shape: 'strike/spot × expiry → IV', adds: 'Skew (across strikes) and term (across expiries) in one picture', alt: 'Heat map + one smile line per expiry', sample: 'names' },
    chg: { name: 'Vol surface 5-day change', shape: 'strike/spot × expiry → Δ IV pts', adds: 'Where the surface moved: wings vs ATM, near vs far', alt: 'Diverging heat map of the change', sample: 'names' },
    ust: { name: 'Treasury curve through time', shape: 'tenor × week → yield', adds: 'Curve shape through time: the 2022–24 inversion as a fold', alt: 'Heat map + 2s10s line', sample: '' },
    fut: { name: 'Futures curves through time', shape: 'contract # × session → % vs front', adds: 'Little yet: 21 sessions of history, so the surface is one curve repeated', alt: 'Overlaid curves, one per session', sample: 'roots', gain: false, why: 'one month of history adds no shape' },
    pnl: { name: 'Strategy P&L surface', shape: 'price × days elapsed → P&L', adds: 'Price move and time decay at once', alt: 'Payoff lines: today / halfway / expiry', sample: 'strategies' },
    peer: { name: 'Peer positioning (3 metrics)', shape: 'metric × metric → metric', adds: 'No surface shape: the third metric moves from bubble size to an axis you must rotate to read', alt: '2D scatter, third metric = bubble area', sample: 'sets', gain: false, why: 'no shape the bubble chart lacks' },
  };
  const ORDER = ['vol', 'chg', 'ust', 'fut', 'pnl', 'peer'];
  window.LAB3D = { SC };   // inspection only (console / verification)
  const VERD = { keep: ['Keep 3D', 'vd-keep', 3], extra: ['3D as an extra view', 'vd-extra', 2], '2d': ['2D wins', 'vd-2d', 1] };
  function verdictOf(s) {
    const h = s.med && fin(s.med.hid) ? s.med.hid : s.cur && s.cur.hid, m = s.med && fin(s.med.mis) ? s.med.mis : s.cur && s.cur.mis;
    if (!fin(h) || !fin(m)) return null;
    if (s.gain === false) return '2d';
    if (h < 0.10 && m < 0.25) return 'keep';
    if (h < 0.30 && m < 0.40) return 'extra';
    return '2d';
  }
  const ibar = (v, cur, zero) => {
    const w = fin(v) ? Math.max(1, Math.min(40, v * 40)) : 0;
    return `<div class="ib${zero ? ' zero' : ''}"><div class="bt"><i style="width:${w}px"></i></div><span>${pc(v)}</span>${fin(cur) ? `<em>(${pc(cur)})</em>` : ''}</div>`;
  };
  const rng = a => { const f = (a || []).filter(fin); return f.length ? Math.round(Math.min(...f) * 100) + '–' + Math.round(Math.max(...f) * 100) + '%' : '—'; };
  function board() {
    const rows = ORDER.map(id => ({ id, s: SC[id], v: verdictOf(SC[id]) }));
    const cost = r => { const s = r.s, h = (s.med && s.med.hid) ?? (s.cur && s.cur.hid) ?? 1, m = (s.med && s.med.mis) ?? (s.cur && s.cur.mis) ?? 1; return h + m; };
    rows.sort((a, b) => ((b.v ? VERD[b.v][2] : 0) - (a.v ? VERD[a.v][2] : 0)) || (cost(a) - cost(b)));
    $('scoreboard').tBodies[0].innerHTML = rows.map((r, i) => {
      const s = r.s, hasMed = s.med && s.sample;
      const hid = hasMed ? s.med.hid : s.cur && s.cur.hid, mis = hasMed ? s.med.mis : s.cur && s.cur.mis;
      return `<tr><td class="rk">${i + 1}</td><td class="uc"><a href="#uc-${r.id}">${esc(s.name)}</a><div class="shp">${esc(s.shape)}</div></td>
        <td class="small">${s.grid || '…'}</td><td class="small">${esc(s.adds)}</td><td class="small">${esc(s.alt)}</td>
        <td>${ibar(hid, hasMed ? s.cur && s.cur.hid : null)}${hasMed ? `<div class="rng">median of ${s.med.n} ${s.sample} · range ${rng(s.med.all.hid)}</div>` : ''}</td>
        <td>${ibar(mis, hasMed ? s.cur && s.cur.mis : null)}${hasMed ? `<div class="rng">range ${rng(s.med.all.mis)}</div>` : ''}</td>
        <td>${ibar(s.cur ? s.cur.mis2 : null, null, true)}</td>
        <td>${r.v ? `<span class="vd ${VERD[r.v][1]}">${VERD[r.v][0]}</span><div class="why">${esc(whyOf(s, r.v, hid, mis))}</div>` : '…'}</td></tr>`;
    }).join('');
    verdictLine(rows);
  }
  function whyOf(s, v, h, m) {
    if (s.gain === false) return s.why;
    if (v === 'keep') return 'shape at a glance, little hidden';
    if (v === 'extra') return `shape at a glance; values stay on 2D (${pc(h)} hidden, ${pc(m)} misread)`;
    return h >= 0.30 ? `hides ${pc(h)} of the grid` : `${pc(m)} of pairs misread`;
  }
  function verdictLine(rows) {
    if (rows.some(r => !r.v) || ORDER.some(id => SC[id].sample && !SC[id].med)) { $('verdict').innerHTML = 'Measuring every use case on the real data…'; return; }
    const by = k => rows.filter(r => r.v === k).map(r => r.s.name);
    const keep = by('keep'), extra = by('extra'), two = by('2d');
    const list = a => (a.length > 1 ? a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1] : a[0]);
    const val = (r, k) => { const s = r.s; return s.med && fin(s.med[k]) ? s.med[k] : s.cur && s.cur[k]; };
    const span = (k, v) => { const a = rows.filter(r => r.v === v).map(r => val(r, k)).filter(fin); return a.length ? (Math.min(...a) === Math.max(...a) ? pc(a[0]) : pc(Math.min(...a)) + '–' + pc(Math.max(...a))) : ''; };
    let t = '<b>Verdict:</b> ';
    t += keep.length ? `3D earns a permanent place for <b>${list(keep)}</b>. ` : 'no use case clears the bar for 3D as the main chart. ';
    if (extra.length) t += `3D is worth an <b>extra view</b> (a toggle beside the 2D chart) for <b>${list(extra)}</b> — the shape reads at a glance, but at the default angle it hides ${span('hid', 'extra')} of the grid and puts ${span('mis', 'extra')} of point pairs in the wrong order, so the values stay on the 2D chart. `;
    if (two.length) t += `<b>2D wins</b> for ${rows.filter(r => r.v === '2d').map(r => `${esc(r.s.name)} (${esc(whyOf(r.s, '2d', val(r, 'hid'), val(r, 'mis')))})`).join('; ')}. `;
    t += 'Every 2D partner shows the same numbers with nothing hidden.';
    $('verdict').innerHTML = t;
  }

  /* ---------------- small SVG charts: lines, bubbles ---------------- */
  function svgChart(el, draw) {
    el.classList.add('l2');
    let W = 0;
    const run = () => { W = el.clientWidth || 520; draw(W); };
    run();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => { if (el.clientWidth && el.clientWidth !== W) run(); }) : null;
    if (ro) ro.observe(el);
    return { destroy() { if (ro) ro.disconnect(); el.innerHTML = ''; } };
  }
  function axesSvg(W, H, L, R, T, B, xt, yt, X, Y, xF, yF, xL, yL) {
    let s = '';
    yt.forEach(v => { s += `<line class="gl" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 5}" y="${Y(v) + 3}" text-anchor="end">${esc(yF(v))}</text>`; });
    xt.forEach(v => { s += `<line class="gl" x1="${X(v)}" x2="${X(v)}" y1="${T}" y2="${H - B}"/><text x="${X(v)}" y="${H - B + 13}" text-anchor="middle">${esc(xF(v))}</text>`; });
    s += `<line class="ax" x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}"/><line class="ax" x1="${L}" x2="${L}" y1="${T}" y2="${H - B}"/>`;
    s += `<text class="t" x="${(L + W - R) / 2}" y="${H - 3}" text-anchor="middle">${esc(xL)}</text>`;
    s += `<text class="t" x="${L}" y="${T - 2}" text-anchor="start">${esc(yL)}</text>`;
    return s;
  }
  function lineChart(el, o) {
    return svgChart(el, W => {
      const H = o.height || 200, L = 48, R = 12, T = 16, B = 32;
      const all = [].concat(...o.series.map(s => s.pts)).filter(p => fin(p[0]) && fin(p[1]));
      let xlo = Math.min(...all.map(p => p[0])), xhi = Math.max(...all.map(p => p[0]));
      let ylo = Math.min(...all.map(p => p[1])), yhi = Math.max(...all.map(p => p[1]));
      if (o.zero) { ylo = Math.min(ylo, 0); yhi = Math.max(yhi, 0); }
      const pad = (yhi - ylo) * 0.06 || 1; ylo -= pad; yhi += pad;
      const X = v => L + (v - xlo) / ((xhi - xlo) || 1) * (W - L - R), Y = v => T + (1 - (v - ylo) / ((yhi - ylo) || 1)) * (H - T - B);
      const xt = o.xTicks || S3D.nice(xlo, xhi, Math.max(3, Math.floor(W / 90))), yt = S3D.nice(ylo, yhi, 4);
      let s = axesSvg(W, H, L, R, T, B, xt.filter(v => v >= xlo && v <= xhi), yt.filter(v => v >= ylo && v <= yhi), X, Y, o.xFmt || String, o.yFmt || String, o.xLabel || '', o.yLabel || '');
      if (o.zero && ylo < 0 && yhi > 0) s += `<line class="zero" x1="${L}" x2="${W - R}" y1="${Y(0)}" y2="${Y(0)}"/>`;
      (o.marks || []).forEach(m => { if (m.x >= xlo && m.x <= xhi) s += `<line class="zero" x1="${X(m.x)}" x2="${X(m.x)}" y1="${T}" y2="${H - B}"/><text x="${X(m.x) + 3}" y="${T + 9}">${esc(m.label)}</text>`; });
      o.series.forEach(se => {
        let d = '', on = false;
        se.pts.forEach(p => { if (!fin(p[1])) { on = false; return; } d += (on ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1); on = true; });
        s += `<path d="${d}" fill="none" style="stroke:${se.color};stroke-width:${se.width || 1.8};${se.dash ? 'stroke-dasharray:' + se.dash : ''}"/>`;
      });
      const lg = o.series.length > 1 || o.legend ? `<div class="lg">${o.series.map(se => `<span><i style="background:${se.color}"></i>${esc(se.name)}</span>`).join('')}</div>` : '';
      el.innerHTML = `${lg}<svg viewBox="0 0 ${W} ${H}" height="${H}">${s}<line class="hv" x1="0" x2="0" y1="${T}" y2="${H - B}" style="stroke:var(--muted);display:none"/></svg><div class="tip"></div>`;
      const svg = el.querySelector('svg'), tip = el.querySelector('.tip'), hv = el.querySelector('.hv');
      svg.addEventListener('pointermove', e => {
        const r = svg.getBoundingClientRect(), mx = e.clientX - r.left, xv = xlo + (mx - L) / ((W - L - R) || 1) * (xhi - xlo);
        if (mx < L || mx > W - R) { tip.style.display = 'none'; hv.style.display = 'none'; return; }
        const rowsH = o.series.map(se => {
          let best = null; se.pts.forEach(p => { if (fin(p[1]) && (!best || Math.abs(p[0] - xv) < Math.abs(best[0] - xv))) best = p; });
          return best ? `<span style="color:${se.color}">■</span> ${esc(se.name)}: <b>${esc((o.tFmt || o.yFmt || String)(best[1]))}</b>` : '';
        }).filter(Boolean);
        tip.innerHTML = `${esc((o.tX || o.xFmt || String)(xv))}<br>${rowsH.join('<br>')}`;
        tip.style.display = 'block'; hv.style.display = ''; hv.setAttribute('x1', mx); hv.setAttribute('x2', mx);
        const tw = tip.offsetWidth; tip.style.left = (mx + 14 + tw > W ? mx - tw - 10 : mx + 14) + 'px'; tip.style.top = (e.clientY - r.top + svg.offsetTop + 8) + 'px';
      });
      svg.addEventListener('pointerleave', () => { tip.style.display = 'none'; hv.style.display = 'none'; });
    });
  }
  function bubbleChart(el, o) {
    return svgChart(el, W => {
      const H = o.height || 330, L = 50, R = 16, T = 18, B = 34;
      const P = o.pts;
      const pad = (lo, hi) => { const s = (hi - lo) || Math.abs(hi) || 1; return [lo - s * 0.08, hi + s * 0.08]; };
      const [xlo, xhi] = pad(Math.min(...P.map(p => p.x)), Math.max(...P.map(p => p.x)));
      const [ylo, yhi] = pad(Math.min(...P.map(p => p.y)), Math.max(...P.map(p => p.y)));
      const zlo = Math.min(...P.map(p => p.z)), zhi = Math.max(...P.map(p => p.z));
      const X = v => L + (v - xlo) / (xhi - xlo) * (W - L - R), Y = v => T + (1 - (v - ylo) / (yhi - ylo)) * (H - T - B);
      const rad = v => Math.sqrt(16 + ((v - zlo) / ((zhi - zlo) || 1)) * (400 - 16));      // area linear in z: r 4 .. 20 px
      let s = axesSvg(W, H, L, R, T, B, S3D.nice(xlo, xhi, 5).filter(v => v >= xlo && v <= xhi), S3D.nice(ylo, yhi, 4).filter(v => v >= ylo && v <= yhi),
        X, Y, o.xFmt, o.yFmt, o.xLabel, o.yLabel);
      P.slice().sort((a, b) => b.z - a.z).forEach(p => {
        const col = p.self ? 'var(--accent)' : 'var(--muted)';
        s += `<circle cx="${X(p.x).toFixed(1)}" cy="${Y(p.y).toFixed(1)}" r="${rad(p.z).toFixed(1)}" style="fill:${col};fill-opacity:.28;stroke:${col};stroke-width:1.2"/>`;
      });
      P.forEach(p => { s += `<text x="${(X(p.x) + 3).toFixed(1)}" y="${(Y(p.y) + 3).toFixed(1)}" style="${p.self ? 'fill:var(--accent);font-weight:600' : ''}">${esc(p.label)}</text>`; });
      const legend = `<div class="lg"><span>bubble area = ${esc(o.zLabel)}: smallest ${esc(o.zFmt(zlo))}, largest ${esc(o.zFmt(zhi))}</span></div>`;
      el.innerHTML = `${legend}<svg viewBox="0 0 ${W} ${H}" height="${H}">${s}</svg><div class="tip"></div>`;
      const svg = el.querySelector('svg'), tip = el.querySelector('.tip');
      svg.addEventListener('pointermove', e => {
        const r = svg.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
        let best = null, bd = 22; P.forEach(p => { const d = Math.hypot(X(p.x) - mx, Y(p.y) - my); if (d < bd) { bd = d; best = p; } });
        if (!best) { tip.style.display = 'none'; return; }
        tip.innerHTML = `<b>${esc(best.label)}</b><br>${esc(o.xLabel)}: ${esc(o.xFmt(best.x))}<br>${esc(o.yLabel)}: ${esc(o.yFmt(best.y))}<br>${esc(o.zLabel)}: ${esc(o.zFmt(best.z))}`;
        tip.style.display = 'block'; const tw = tip.offsetWidth;
        tip.style.left = (mx + 14 + tw > W ? mx - tw - 10 : mx + 14) + 'px'; tip.style.top = (my + svg.offsetTop + 8) + 'px';
      });
      svg.addEventListener('pointerleave', () => { tip.style.display = 'none'; });
    });
  }

  /* ================= a + b: vol surface and its 5-session change ================= */
  let VOL = null, volCharts = [];
  const volYT = d => { const t = [7, 14, 30, 60, 90, 180, 365, 730].filter(v => v >= d[0] && v <= d[d.length - 1]); return t.length >= 2 ? t : null; };
  function volOpts(sym, isChg) {
    const s = VOL.names[sym], z = isChg ? s.chg : s.iv;
    const nodePts = isChg ? [].concat(...s.chg.map((r, iy) => r.map((v, ix) => (fin(v) ? { x: VOL.m[ix], y: s.dte[iy], z: v } : null)))).filter(Boolean)
      : s.pts.map(p => ({ x: p[0], y: p[1], z: p[2] }));
    const expOf = d => { const i = s.dte.findIndex(v => Math.abs(v - d) < 0.5); return i >= 0 ? s.expiry[i] : ''; };
    return {
      x: VOL.m, y: s.dte, z, points: nodePts, xLabel: 'Strike / spot', yLabel: 'Days to expiry', zLabel: isChg ? 'Δ IV pts' : 'IV %',
      yScale: 'sqrt', yTicks: volYT(s.dte), xTicks: window.innerWidth < 600 ? [0.7, 0.9, 1.1, 1.3] : [0.7, 0.8, 0.9, 1, 1.1, 1.2, 1.3], xFmt: v => v.toFixed(2), yFmt: v => Math.round(v) + 'd',
      zFmt: v => (isChg ? sg(v) : v.toFixed(0)), diverging: isChg, zCenter: 0,
      viewNames: { front: isChg ? 'Front' : 'Smiles', side: isChg ? 'Side' : 'Term', top: 'Heat map' },
      tip: d => `${esc(sym)} · ${d.x.toFixed(2)}× spot · ${Math.round(d.y)}d ${expOf(d.y)}<br><b>${isChg ? 'Δ IV ' + sg(d.z) + ' pts' : 'IV ' + f1(d.z) + '%'}</b>${d.measured ? (isChg ? '<br><i>grid node</i>' : '<br><i>measured quote</i>') : ''}`,
    };
  }
  const nodesOf = rows => { let n = 0, q = 0; rows.forEach(r => r.forEach(v => { n++; if (fin(v)) q++; })); return { n, q }; };
  function renderVol(sym) {
    const s = VOL.names[sym];
    if (!s) return;
    volCharts.forEach(c => c.destroy()); volCharts = [];
    try { history.replaceState(null, '', '#t=' + encodeURIComponent(sym)); } catch (e) { /* file:// */ }
    $('volPick').value = sym;
    const g = nodesOf(s.iv), r = s.read;
    const src = s.src === 'close' ? 'IV backed out from last trades (can be stale)' : s.src === 'chain' ? 'IV from the live chain' : 'IV from the chain and last trades';
    $('volMeta').textContent = `${sym}: ${s.dte.length} expir${s.dte.length === 1 ? 'y' : 'ies'} (${s.dte.length > 1 ? s.dte[0] + '–' + s.dte[s.dte.length - 1] : s.dte[0]} days) · ${r.n_quotes} quotes · ${src}`;
    // a: the level surface
    const c3 = S3D.surface($('vol3d'), Object.assign(volOpts(sym, false), { height: 330 }));
    const ct = S3D.surface($('volTop'), Object.assign(volOpts(sym, false), { views: ['top'], height: 215, aspect: [1.8, 1, 0.62], yLabel: 'DTE' }));
    const cf = S3D.surface($('volFront'), Object.assign(volOpts(sym, false), { views: ['front'], height: 190 }));
    volCharts.push(c3, ct, cf);
    const occ = c3.occlusion('iso'), mis = c3.misread('iso');
    const m2 = Math.max(mis2d(ct, 'top', ['x', 'y']), mis2d(cf, 'front', ['x', 'z']));
    SC.vol.cur = { hid: occ.pct, mis: mis.pct, mis2: m2 };
    SC.vol.grid = `13 × ${s.dte.length} = ${g.n} nodes, ${g.q} filled (${sym})`;
    $('volM3').innerHTML = measLine(occ, mis);
    $('volM2').innerHTML = meas2(m2, 'heat map reads x/y by position, smiles read strike and IV by position; expiry is colour');
    const one = s.dte.length < 2 ? ' <span class="warn">Only one expiry survives cleaning, so there is no surface — just one smile.</span>' : '';
    const atm = fin(r.atm30) ? `30-day ATM IV <b>${f1(r.atm30)}%</b>` : '<span class="warn">no expiry on each side of 30 days, so no 30-day read</span>';
    const skew = fin(r.put10) && fin(r.call10) ? `; 10% OTM puts <b>${f1(Math.abs(r.put10))} pts ${r.put10 >= 0 ? 'dearer' : 'cheaper'}</b>, calls <b>${f1(Math.abs(r.call10))} ${r.call10 <= 0 ? 'cheaper' : 'dearer'}</b>` : (fin(r.atm30) ? '; the 0.90 / 1.10 strikes are not quoted at 30 days' : '');
    const term = fin(r.term) ? `Term: the longest expiry's ATM IV is <b>${sg(r.term)} pts</b> vs the shortest (${r.term < 0 ? 'inverted — the near term carries an event premium' : 'upward — normal'}).` : '';
    $('volRead').innerHTML = `<b>${esc(sym)}</b> (spot ${px(s.spot)}): ${atm}${skew}. ${term} ${Math.round((1 - g.q / g.n) * 100)}% of the grid has no quote nearby and stays empty — nothing is invented.${one}`;
    renderChg(sym);
    board();
  }
  function renderChg(sym) {
    const s = VOL.names[sym], g = nodesOf(s.chg);
    const c3 = S3D.surface($('chg3d'), Object.assign(volOpts(sym, true), { height: 330 }));
    const ct = S3D.surface($('chgTop'), Object.assign(volOpts(sym, true), { views: ['top'], height: 300, aspect: [1.6, 1, 0.62], yLabel: 'DTE' }));
    volCharts.push(c3, ct);
    const occ = c3.occlusion('iso'), mis = c3.misread('iso'), m2 = mis2d(ct, 'top', ['x', 'y']);
    SC.chg.cur = { hid: occ.pct, mis: mis.pct, mis2: m2 };
    SC.chg.grid = `13 × ${s.dte.length} = ${g.n} nodes, ${g.q} comparable (${sym})`;
    $('chgM3').innerHTML = measLine(occ, mis);
    $('chgM2').innerHTML = meas2(m2, 'the change is colour, centred on zero');
    $('chgMeta').textContent = `${VOL.as_of} vs ${VOL.prev_as_of} (5 sessions) · same expiry and strike/spot node on both dates`;
    if (!g.q) {
      $('chgRead').innerHTML = `<span class="warn">No expiry × strike node of <b>${esc(sym)}</b> is quoted on both ${VOL.prev_as_of} and ${VOL.as_of}</span> — the change surface is empty. Denser names: ${CHG_SUGGEST.map(n => `<a href="#t=${n}" data-t="${n}">${n}</a>`).join(', ')}.`;
      return;
    }
    let lo = null, hi = null, sum = 0;
    s.chg.forEach((row, iy) => row.forEach((v, ix) => {
      if (!fin(v)) return; sum += v;
      const c = { v, m: VOL.m[ix], d: s.dte[iy] };
      if (!lo || v < lo.v) lo = c; if (!hi || v > hi.v) hi = c;
    }));
    const atmRows = s.chg.map((row, iy) => ({ v: row[VOL.m.indexOf(1)], d: s.dte[iy] })).filter(x => fin(x.v));
    const atmTxt = atmRows.length ? ` ATM: ${atmRows.map(x => `${x.d}d ${sg(x.v)}`).join(', ')}.` : '';
    $('chgRead').innerHTML = `<b>${esc(sym)}</b> since ${VOL.prev_as_of}: ${g.q} of ${g.n} nodes comparable, average move <b>${sg(sum / g.q)} pts</b>; biggest rise <b>${sg(hi.v)}</b> at ${hi.m.toFixed(2)}× spot / ${hi.d}d, ${lo.v < 0 ? 'biggest fall' : 'smallest rise'} <b>${sg(lo.v)}</b> at ${lo.m.toFixed(2)}× / ${lo.d}d.${atmTxt}`;
  }
  let CHG_SUGGEST = [];
  function initVol() {
    const names = Object.keys(VOL.names).sort();
    $('volNames').innerHTML = names.map(n => `<option value="${n}">`).join('');
    const rich = names.map(n => ({ n, q: nodesOf(VOL.names[n].iv).q, c: nodesOf(VOL.names[n].chg).q, e: VOL.names[n].dte.length }));
    CHG_SUGGEST = rich.slice().sort((a, b) => b.c - a.c).slice(0, 4).map(x => x.n);
    const go = () => { const v = $('volPick').value.trim().toUpperCase(); if (VOL.names[v]) renderVol(v); };
    $('volPick').addEventListener('change', go);
    $('volPick').addEventListener('input', () => { const v = $('volPick').value.trim().toUpperCase(); if (VOL.names[v] && v.length > 1) renderVol(v); });
    $('volPick').addEventListener('keydown', e => { if (e.key === 'Enter') go(); });
    document.addEventListener('click', e => { const a = e.target.closest('a[data-t]'); if (a) { e.preventDefault(); renderVol(a.dataset.t); } });
    const h = decodeURIComponent((location.hash.match(/t=([^&]+)/) || [])[1] || '').toUpperCase();
    renderVol(VOL.names[h] ? h : VOL.names.AAPL ? 'AAPL' : names[0]);
    // the scoreboard median: the 30 richest surfaces (3+ expiries) and the 30 names with the most comparable change nodes
    const sampV = rich.filter(x => x.e >= 3).sort((a, b) => b.q - a.q).slice(0, 30).map(x => x.n);
    const sampC = rich.filter(x => x.e >= 3).sort((a, b) => b.c - a.c).slice(0, 30).map(x => x.n);
    sampleMedian('vol', sampV, (el, n) => S3D.surface(el, volOpts(n, false)));
    sampleMedian('chg', sampC, (el, n) => S3D.surface(el, volOpts(n, true)));
  }

  /* ================= c: US Treasury curve ================= */
  const decYear = d => { const t = Date.parse(d + 'T00:00:00Z'), y = new Date(t).getUTCFullYear(); return y + (t - Date.UTC(y, 0, 1)) / (365.25 * 864e5); };
  function initUst(C) {
    const ys = C.weeks.map(decYear), i2 = C.tenors.indexOf(2), i10 = C.tenors.indexOf(10), i30 = C.tenors.indexOf(30);
    const wk = y => { let b = 0; ys.forEach((v, i) => { if (Math.abs(v - y) < Math.abs(ys[b] - y)) b = i; }); return C.weeks[b]; };
    const base = {
      x: C.tenors, y: ys, z: C.y, xScale: 'log', xTicks: [1, 2, 5, 10, 30], xFmt: v => v + 'Y', yTicks: [2017, 2019, 2021, 2023, 2025], yFmt: v => String(Math.round(v)),
      zFmt: v => v.toFixed(1), xLabel: 'Tenor', yLabel: 'Week', zLabel: 'Yield %', mesh: false, aspect: [1, 1.5, 0.6],
      tip: d => `${d.x}Y · week of ${wk(d.y)}<br><b>${d.z.toFixed(2)}%</b>`,
    };
    const c3 = S3D.surface($('ust3d'), Object.assign({}, base, { height: 330, viewNames: { front: 'Curves', side: 'History', top: 'Heat map' } }));
    // the heat map is the same grid transposed so time runs left to right (the usual way to read a history)
    const zT = C.tenors.map((_, it) => C.y.map(r => r[it]));
    const ct = S3D.surface($('ustTop'), Object.assign({}, base, {
      x: ys, y: C.tenors, z: zT, xScale: 'lin', yScale: 'log', xTicks: [2017, 2019, 2021, 2023, 2025], yTicks: [1, 2, 5, 10, 30],
      xFmt: v => String(Math.round(v)), yFmt: v => v + 'Y', xLabel: 'Week', yLabel: 'Tenor', aspect: [2.4, 1, 0.6], views: ['top'], height: 220,
      tip: d => `${d.y}Y · week of ${wk(d.x)}<br><b>${d.z.toFixed(2)}%</b>`,
    }));
    const s2 = C.y.map((r, i) => [ys[i], fin(r[i10]) && fin(r[i2]) ? (r[i10] - r[i2]) * 100 : null]);
    lineChart($('ust2s10'), {
      series: [{ name: '2s10s (10Y − 2Y), bp', color: 'var(--accent)', pts: s2 }], zero: true, legend: true, height: 150,
      xFmt: v => String(Math.round(v)), xTicks: [2017, 2019, 2021, 2023, 2025], yFmt: v => String(Math.round(v)), tFmt: v => sg(v, 0) + ' bp', tX: y => 'week of ' + wk(y), xLabel: '', yLabel: 'bp',
    });
    const occ = c3.occlusion('iso'), mis = c3.misread('iso'), m2 = mis2d(ct, 'top', ['x', 'y']);
    SC.ust.cur = { hid: occ.pct, mis: mis.pct, mis2: m2 };
    const g = nodesOf(C.y);
    SC.ust.grid = `7 × ${C.weeks.length} = ${g.n.toLocaleString()} nodes, ${g.q.toLocaleString()} filled`;
    $('ustM3').innerHTML = measLine(occ, mis);
    $('ustM2').innerHTML = meas2(m2, 'tenor and week by position, yield by colour; the 2s10s line reads the inversion exactly');
    const last = C.y[C.y.length - 1];
    const inv = s2.filter(p => fin(p[1]) && p[1] < 0), deep = inv.reduce((a, p) => (!a || p[1] < a[1] ? p : a), null);
    const lastInv = inv.length ? wk(inv[inv.length - 1][0]) : null, firstInv = inv.length ? wk(inv[0][0]) : null;
    $('ustMeta').textContent = `TradingView TVC:US.. closes, last of each week, ${C.weeks[0]} → ${C.as_of}` + (C.dropped.length ? ` · ${C.dropped.length} bad prints dropped` : ' · yield_guard found no bad prints to drop') + ' · 20Y starts 2020-05';
    $('ustRead').innerHTML = `Week ending ${C.weeks[C.weeks.length - 1]}: 2Y <b>${f1(last[i2])}%</b>, 10Y <b>${f1(last[i10])}%</b>, 30Y <b>${f1(last[i30])}%</b>; 2s10s <b>${sg((last[i10] - last[i2]) * 100, 0)} bp</b>. ` +
      (inv.length ? `The curve was inverted (10Y below 2Y) in <b>${inv.length}</b> weeks between ${firstInv} and ${lastInv}; deepest <b>${sg(deep[1], 0)} bp</b> in the week of ${wk(deep[0])}. In 3D that is a fold where the short end rises above the long end — the 2s10s line shows the same thing to the basis point.` : '') +
      (occ.hidden ? (() => {
        const pre = Math.round(occ.list.filter(n => n.y < 2022).length / occ.hidden * 100);
        const byT = C.tenors.map(t => ({ t, k: occ.list.filter(n => n.x === t).length, n: C.y.filter(r => fin(r[C.tenors.indexOf(t)])).length })).sort((a, b) => b.k / b.n - a.k / a.n);
        return ` At the default angle the 3D view hides <b>${occ.hidden.toLocaleString()}</b> of ${occ.total.toLocaleString()} weekly points (${pre}% of them before 2022); worst hit is the ${byT[0].t}Y tenor, <b>${byT[0].k}</b> of its ${byT[0].n} weeks out of sight, and the ${byT[byT.length - 1].t}Y the least (${byT[byT.length - 1].k}).`;
      })() : '');
    board();
  }

  /* ================= d: commodity futures curves ================= */
  let FUT = null, futCharts = [];
  function futOpts(root, field) {
    const r = FUT.roots[root], t0 = Date.parse(r.sessions[0]);
    const ys = r.sessions.map(d => (Date.parse(d) - t0) / 864e5), x = Array.from({ length: r.n }, (_, i) => i + 1);
    const lab = y => { const i = ys.findIndex(v => Math.abs(v - y) < 0.5); return i >= 0 ? r.sessions[i] : ''; };
    const yt = ys.filter((_, i) => i % 7 === 0);
    const unit = r.currency === 'USX' ? '¢' : '$';
    return {
      x, y: ys, z: field === 'pct' ? r.pct : r.settle, xLabel: 'Contract (1 = front)', yLabel: 'Session', zLabel: field === 'pct' ? '% vs front' : 'Settle ' + unit,
      xFmt: v => String(Math.round(v)), yFmt: y => lab(y).slice(5), yTicks: yt, zFmt: v => (field === 'pct' ? sg(v) : v.toFixed(v >= 100 ? 0 : 2)), aspect: [1, 1, 0.6],
      viewNames: { front: 'Curves', side: 'History', top: 'Heat map' },
      tip: d => { const iy = ys.findIndex(v => Math.abs(v - d.y) < 0.5), ix = Math.round(d.x) - 1; return `${esc(root)} ${esc((r.contract[iy] || [])[ix] || '#' + (ix + 1))} · ${lab(d.y)}<br><b>${field === 'pct' ? sg(d.z) + '% vs front' : unit + d.z}</b>${fin((r.dte[iy] || [])[ix]) ? '<br>' + r.dte[iy][ix] + ' days to expiry' : ''}`; },
    };
  }
  function renderFut() {
    const root = $('futPick').value, field = $('futVal').value, r = FUT.roots[root];
    futCharts.forEach(c => c.destroy());
    const c3 = S3D.surface($('fut3d'), Object.assign(futOpts(root, field), { height: 330 }));
    const cf = S3D.surface($('futFront'), Object.assign(futOpts(root, field), { views: ['front'], height: 330 }));
    futCharts = [c3, cf];
    const occ = c3.occlusion('iso'), mis = c3.misread('iso'), m2 = mis2d(cf, 'front', ['x', 'z']);
    SC.fut.cur = { hid: occ.pct, mis: mis.pct, mis2: m2 };
    SC.fut.grid = `${r.n} × ${r.sessions.length} = ${r.n * r.sessions.length} nodes (${root})`;
    $('futM3').innerHTML = measLine(occ, mis);
    $('futM2').innerHTML = meas2(m2, 'contract and price by position, session by colour');
    const unit = r.currency === 'USX' ? '¢' : '$', L = r.settle.length - 1, k = Math.min(12, r.n) - 1;
    const now = r.settle[L], f = now[0], back = now[k], p0 = r.pct[0][k], p1 = r.pct[L][k];
    $('futMeta').textContent = `${r.name} · ${r.exchange} · ${r.sessions.length} sessions ${r.sessions[0]} → ${r.sessions[L]}`;
    $('futRead').innerHTML = `<b>${esc(r.name)}</b> on ${r.sessions[L]}: front ${unit}${f}, contract ${k + 1} ${unit}${back} → <b>${sg(r.pct[L][k])}%</b> vs front (${r.pct[L][k] < 0 ? 'backwardation' : 'contango'}). Over ${r.sessions.length} sessions that spread went from ${sg(p0)}% to ${sg(p1)}%. ` +
      `<span class="warn">History starts ${FUT.first}: ${FUT.n_sessions} sessions is one month — too short for the "through time" axis to show a regime change; the surface is mostly one curve repeated.</span>`;
    board();
  }
  function initFut(F) {
    FUT = F;
    const roots = Object.keys(F.roots);
    $('futPick').innerHTML = roots.map(r => `<option value="${r}"${r === 'CL' ? ' selected' : ''}>${r} · ${esc(F.roots[r].name)}</option>`).join('');
    $('futPick').addEventListener('change', renderFut); $('futVal').addEventListener('change', () => { renderFut(); sampleFut(); });
    renderFut(); sampleFut();
  }
  const sampleFut = () => { SC.fut.med = null; sampleMedian('fut', Object.keys(FUT.roots), (el, r) => S3D.surface(el, futOpts(r, $('futVal').value))); };

  /* ================= e: option strategy P&L ================= */
  const ncdf = x => { const t = 1 / (1 + 0.2316419 * Math.abs(x)), d = 0.3989423 * Math.exp(-x * x / 2); const p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274)))); return x > 0 ? 1 - p : p; };
  function bs(S, K, T, v, r, right) {
    if (T <= 1e-9 || v <= 0) return right === 'C' ? Math.max(0, S - K) : Math.max(0, K - S);
    const sq = v * Math.sqrt(T), d1 = (Math.log(S / K) + (r + v * v / 2) * T) / sq, d2 = d1 - sq;
    return right === 'C' ? S * ncdf(d1) - K * Math.exp(-r * T) * ncdf(d2) : K * Math.exp(-r * T) * ncdf(-d2) - S * ncdf(-d1);
  }
  function pnlGrid(st) {
    const T = Math.max(1, st.dte), xs = Array.from({ length: 41 }, (_, i) => +(st.close * (0.7 + 0.015 * i)).toFixed(4));
    const set = new Set([0, Math.round(T / 2), T]); for (let i = 1; i < 15; i++) set.add(Math.round(i * T / 15));
    const ys = [...set].sort((a, b) => a - b);
    const val = (S, el) => st.legs.reduce((a, l) => {
      const v = l.right === 'S' ? S : bs(S, l.strike, Math.max(0, (l.dte - el)) / 365, (l.iv || st.iv_ref) / 100, 0.04, l.right);
      return a + l.qty * (v - l.price) * 100;
    }, 0);
    const z = ys.map(el => xs.map(S => +val(S, el).toFixed(2)));
    return { xs, ys, z, T, val };
  }
  const STRUCT = s => s.replace(/_/g, ' ');
  function pnlOpts(st, G) {
    return {
      x: G.xs, y: G.ys, z: G.z, diverging: true, zCenter: 0, xLabel: 'Price at the time', yLabel: 'Days elapsed', zLabel: 'P&L / lot $',
      xFmt: v => '$' + (v >= 100 ? v.toFixed(0) : v.toFixed(1)), yFmt: v => Math.round(v) + 'd', zFmt: v => (Math.abs(v) >= 1000 ? (v / 1000).toFixed(1) + 'k' : v.toFixed(0)),
      viewNames: { front: 'By price', side: 'By time', top: 'Heat map' },
      tip: d => `${esc(st.symbol)} at ${px(d.x)} (${sg((d.x / st.close - 1) * 100, 0)}%) · day ${Math.round(d.y)} of ${G.T}<br><b>${money(d.z)}</b> per lot`,
    };
  }
  let STR = null, pnlCharts = [];
  function renderPnl() {
    const st = STR.rows[+$('pnlPick').value], G = pnlGrid(st);
    pnlCharts.forEach(c => c.destroy());
    const c3 = S3D.surface($('pnl3d'), Object.assign(pnlOpts(st, G), { height: 330 }));
    const half = Math.round(G.T / 2), row = d => G.z[G.ys.indexOf(d)];
    const l2 = lineChart($('pnl2d'), {
      series: [{ name: 'today', color: 'var(--accent)', pts: G.xs.map((x, i) => [x, row(0)[i]]) },
        { name: `halfway (day ${half})`, color: 'var(--amber)', pts: G.xs.map((x, i) => [x, row(half)[i]]), dash: '5 3' },
        { name: `expiry (day ${G.T})`, color: 'var(--text)', pts: G.xs.map((x, i) => [x, row(G.T)[i]]), width: 2.2 }],
      zero: true, height: 330, xFmt: v => '$' + (v >= 100 ? v.toFixed(0) : v.toFixed(1)), yFmt: v => (Math.abs(v) >= 1000 ? (v / 1000).toFixed(1) + 'k' : v.toFixed(0)),
      tFmt: money, tX: v => `price ${px(v)} (${sg((v / st.close - 1) * 100, 0)}%)`, xLabel: 'Price at the time', yLabel: 'P&L / lot $', marks: [{ x: st.close, label: 'spot' }],
    });
    pnlCharts = [c3, l2];
    const occ = c3.occlusion('iso'), mis = c3.misread('iso');
    SC.pnl.cur = { hid: occ.pct, mis: mis.pct, mis2: 0 };
    SC.pnl.grid = `41 × ${G.ys.length} = ${41 * G.ys.length} nodes (${st.symbol})`;
    $('pnlM3').innerHTML = measLine(occ, mis);
    $('pnlM2').innerHTML = meas2(0, 'three rows of the same grid as lines; price and P&L by position');
    const exp = row(G.T), mx = Math.max(...exp), mn = Math.min(...exp), atS = t => G.val(st.close, t);
    const legs = st.legs.map(l => `${l.qty > 0 ? '+' : '−'}${Math.abs(l.qty)} ${l.right === 'S' ? 'stock' : (l.right === 'C' ? 'call' : 'put') + ' ' + l.strike}`).join(', ');
    $('pnlMeta').textContent = `${legs} · expiry ${st.expiry} (${st.dte}d) · ref IV ${f1(st.iv_ref)}% · rank ${st.rank}`;
    $('pnlRead').innerHTML = `<b>${esc(st.symbol)} ${esc(STRUCT(st.structure))}</b> at spot ${px(st.close)}: if the price does not move, the position is <b>${money(atS(half))}</b> by day ${half} and <b>${money(atS(G.T))}</b> at expiry (time decay alone). ` +
      `Across ±30% at expiry: best <b>${money(mx)}</b> at ${px(G.xs[exp.indexOf(mx)])}, worst <b>${money(mn)}</b> at ${px(G.xs[exp.indexOf(mn)])}` + (st.breakevens && st.breakevens.length ? `; breakeven ${st.breakevens.map(px).join(' / ')}.` : '.') +
      (occ.hidden ? ` The 3D view hides <b>${occ.hidden}</b> of ${occ.total} grid points at its default angle, and <b>${occ.list.filter(n => n.z < 0).length}</b> of those are losing outcomes${occ.list.filter(n => n.z < 0).length > occ.hidden / 2 ? ' — the loss side sits behind the profit plateau until you rotate' : ''}; the payoff lines show all of them.` : ' Nothing is hidden at the default angle: this surface rises toward the viewer.');
    board();
  }
  function initPnl(S) {
    STR = S;
    $('pnlPick').innerHTML = S.rows.map((r, i) => `<option value="${i}">${esc(r.symbol)} · ${esc(STRUCT(r.structure))} · ${r.expiry.slice(5)} (#${r.rank})</option>`).join('');
    $('pnlPick').addEventListener('change', renderPnl);
    renderPnl();
    sampleMedian('pnl', S.rows, (el, st) => S3D.surface(el, pnlOpts(st, pnlGrid(st))));
  }

  /* ================= f: peers ================= */
  let PEER = null, peerCharts = [];
  const mFmt = k => v => (!fin(v) ? '—' : /^(ev_s|pb|pe)$/.test(k) ? v.toFixed(1) + '×' : v.toFixed(1) + '%');
  function peerPts(set, kx, ky, kz) {
    return set.rows.filter(r => fin(r.v[kx]) && fin(r.v[ky]) && fin(r.v[kz])).map((r, i) => ({ x: r.v[kx], y: r.v[ky], z: r.v[kz], label: r.symbol, self: i === 0 }));
  }
  const peerOpts = (set, kx, ky, kz) => ({ pts: peerPts(set, kx, ky, kz), xLabel: set.labels[kx], yLabel: set.labels[ky], zLabel: set.labels[kz], xFmt: mFmt(kx), yFmt: mFmt(ky), zFmt: mFmt(kz) });
  function fillAxes() {
    const set = PEER.sets[+$('peerSet').value];
    ['peerX', 'peerY', 'peerZ'].forEach((id, i) => { $(id).innerHTML = set.metrics.map(m => `<option value="${m}"${m === set.default[i] ? ' selected' : ''}>${esc(set.labels[m])}</option>`).join(''); });
  }
  function renderPeer() {
    const set = PEER.sets[+$('peerSet').value], kx = $('peerX').value, ky = $('peerY').value, kz = $('peerZ').value;
    peerCharts.forEach(c => c.destroy());
    const o = peerOpts(set, kx, ky, kz);
    const c3 = S3D.scatter($('peer3d'), Object.assign({}, o, { height: 360 }));
    const b2 = bubbleChart($('peer2d'), Object.assign({}, o, { height: 360 }));
    peerCharts = [c3, b2];
    const occ = c3.overlap('iso'), mis = c3.misread('iso');
    SC.peer.cur = { hid: occ.pct, mis: mis.pct, mis2: 0 };
    SC.peer.grid = `${o.pts.length} names × 3 (${set.id})`;
    $('peerM3').innerHTML = measLine(occ, mis, 'markers');
    $('peerM2').innerHTML = meas2(0, 'x and y by position; the third metric by bubble area keeps its order but ratios read loosely');
    const p = o.pts[0], bx = o.pts.reduce((a, q) => (q.x > a.x ? q : a)), bz = o.pts.reduce((a, q) => (q.z > a.z ? q : a));
    $('peerRead').innerHTML = `<b>${esc(set.title)}</b> (${o.pts.length} names): ${esc(p.label)} — ${esc(o.xLabel)} <b>${o.xFmt(p.x)}</b>, ${esc(o.yLabel)} <b>${o.yFmt(p.y)}</b>, ${esc(o.zLabel)} <b>${o.zFmt(p.z)}</b>. ` +
      `Highest ${esc(o.xLabel)}: ${esc(bx.label)} (${o.xFmt(bx.x)}); highest ${esc(o.zLabel)}: ${esc(bz.label)} (${o.zFmt(bz.z)}). In 3D, <b>${pc(mis.pct)}</b> of name pairs sit in the wrong order on at least one axis until you rotate.`;
    board();
  }
  function initPeer(P) {
    PEER = P;
    $('peerSet').innerHTML = P.sets.map((s, i) => `<option value="${i}">${esc(s.title)}</option>`).join('');
    fillAxes();
    $('peerSet').addEventListener('change', () => { fillAxes(); renderPeer(); });
    ['peerX', 'peerY', 'peerZ'].forEach(id => $(id).addEventListener('change', renderPeer));
    renderPeer();
    sampleMedian('peer', P.sets, (el, s) => S3D.scatter(el, peerOpts(s, s.default[0], s.default[1], s.default[2])));
  }

  /* ================= boot ================= */
  themeInit();
  const files = ['vol_surfaces', 'yield_curve_us', 'futures_curves', 'strategies_lite', 'peers_demo'];
  Promise.all(files.map(f => fetch('data/' + f + '.json', { cache: 'no-cache' }).then(r => { if (!r.ok) throw new Error(f + ' ' + r.status); return r.json(); })))
    .then(([vol, ust, fut, str, peer]) => {
      VOL = vol;
      $('asof').textContent = `Data: option chains ${vol.as_of} (change vs ${vol.prev_as_of}) · Treasury to ${ust.as_of} · futures ${fut.first} → ${fut.as_of} · strategies ${str.as_of} · peers ${peer.as_of}. Localhost prototype — never published.`;
      const steps = [() => initVol(), () => initUst(ust), () => initFut(fut), () => initPnl(str), () => initPeer(peer)];
      steps.forEach(fn => { try { fn(); } catch (e) { console.error('lab3d section failed', e); } });
      board();
    })
    .catch(e => { $('verdict').textContent = 'Could not load the lab data — run python3 pipeline/build_lab3d.py (' + e.message + ').'; });
})();
