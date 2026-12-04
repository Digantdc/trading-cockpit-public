/* cv3d.js — 3D prototypes inside Competitor Analysis ▸ Charts. LOCALHOST ONLY (lane lab3d-cv, 2026-10-23).
   Loaded last by the localhost-only loader at the end of web/index.html, after lab3d/surface3d.js (engine: S3D).
   Zero edits to shared files: it hooks in by wrapping classic-script globals of company_compare.js —
     cmpScatter(plot, c, note)      every Charts-tab scatter panel gets a "2D | 3D" switch; 3D adds a Z select, the
                                    count of companies skipped for a missing value, and one measured line (misread()
                                    of the current angle, recomputed when a rotation ends)
     cmpPositioning(box, d)         the same switch on the Overview Positioning chart (#cv-scatter). That card was removed
                                    from the page (the Charts tab replaced it); the hook stays so it works if it returns
     cmpRender(S, P) / cmpRedraw()  the "Volatility surface (prototype)" card after the Charts card, for names in
                                    lab3d/data/vol_surfaces.json (fetched once, the first time the Charts section opens)
   2D = the original chart, untouched. Mode and Z are remembered per panel (per face on Positioning) for the session.
   One global: CV3D (boot timing, state, measurements, test hooks). */
(function () {
  'use strict';
  const BOOT = {
    readyState: document.readyState,                       // 'interactive' = ran deferred, after company*.js
    companyFirst: typeof window.cmpScatter === 'function',
    engine: !!window.S3D, t: Math.round(performance.now()), hooked: null, lateRedraw: false,
  };
  const VOL_URL = 'lab3d/data/vol_surfaces.json';
  const SS_KEY = 'cv3d-state';
  const ST = { mode: {}, z: {}, volMode: 'level', vol: null, volP: null, volErr: null };
  const live = new Set();                                    // {h: engine handle, el}

  try {
    const o = JSON.parse(sessionStorage.getItem(SS_KEY) || '{}') || {};
    ST.mode = o.mode || {}; ST.z = o.z || {}; if (o.vm === 'chg') ST.volMode = 'chg';
  } catch (e) { /* storage blocked: memory only */ }
  function save() {
    try { sessionStorage.setItem(SS_KEY, JSON.stringify({ mode: ST.mode, z: ST.z, vm: ST.volMode })); } catch (e) { /* memory only */ }
  }

  /* ---- helpers ---- */
  const fin = v => typeof v === 'number' && isFinite(v);
  const X = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ds = s => (typeof dispSym === 'function' ? dispSym(s) : String(s));
  const plain = s => (typeof cvPlain === 'function' ? cvPlain(s) : String(s == null ? '' : s).replace(/<[^>]*>/g, ''));
  const has = n => typeof window[n] === 'function';
  const mode = k => (ST.mode[k] === '3d' ? '3d' : '2d');
  function cssVar(el, v) {
    const m = /^var\((--[\w-]+)\)$/.exec(String(v || '').trim());
    if (!m) return v;
    return getComputedStyle(el || document.documentElement).getPropertyValue(m[1]).trim() || '#888';
  }
  function kill(el) { for (const r of live) if (r.el === el) { try { r.h.destroy(); } catch (e) { /* gone */ } live.delete(r); } }
  function sweep() { for (const r of live) if (!r.el.isConnected) { try { r.h.destroy(); } catch (e) { /* gone */ } live.delete(r); } }
  const cam = {};   // last angle per chart kind, so a redraw (Z change, Level / Change) keeps the reader's rotation
  function mount(el, kind, o) {
    for (const r of live) if (r.el === el && r.h.camera) cam[kind] = r.h.camera();
    kill(el); const h = window.S3D[kind](el, Object.assign({ camera: cam[kind] }, o));
    live.add({ h, el, kind }); return h;
  }
  addEventListener('pointerup', () => { for (const r of live) if (r.h.camera && r.kind) cam[r.kind] = r.h.camera(); }, true);
  const dshort = d => { const t = new Date(d + 'T00:00:00Z'); return isNaN(t) ? String(d) : t.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }); };
  const sgn = (v, dp) => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(dp === undefined ? 1 : dp);

  /* ═══ the measured line: misread() of the angle on screen ═══ */
  function misHtml(h) {
    const r = h.misread();
    if (!r || !r.any || !r.any.n) return 'Too few companies far enough apart to measure how this angle reads.';
    const ax = k => `${k.toUpperCase()} ${r[k].bad}/${r[k].n}`;
    return `At this angle <b>${Math.round(r.pct * 100)}%</b> of peer pairs read the wrong way round on at least one axis — drag to check.`
      + ` <span class="cv3d-mis-d" title="Pairs whose on-screen order contradicts their true order, per axis. Pairs closer than 10% of an axis's range are not counted on it.">${ax('x')} · ${ax('y')} · ${ax('z')} pairs</span>`;
  }
  function liveMis(box, h, out) {
    box._cv3d = { h, out };
    out.innerHTML = misHtml(h);
    if (box._cv3dWired) return;
    box._cv3dWired = true;
    const upd = () => { const s = box._cv3d; if (s && s.out.isConnected) s.out.innerHTML = misHtml(s.h); };
    box.addEventListener('pointerup', () => setTimeout(upd, 0));
    box.addEventListener('click', e => { if (e.target.closest && e.target.closest('.s3d-bar button')) setTimeout(upd, 380); });
    box.addEventListener('dblclick', () => setTimeout(upd, 380));
  }

  /* ═══ shared 3D scatter: A = 3 axes {key, short, fmt, get(r), log, int}; rows face-stamped ═══ */
  function scatter3d(box, A, rows, S, noteEl, H) {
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
      return { x: tf[0].f(c[0]), y: tf[1].f(c[1]), z: tf[2].f(c[2]), tv: v, cut, label: ds(r.symbol), name: r.name || '', self: r.symbol === S.symbol, pin: pins.indexOf(r.symbol) };
    });
    if (noteEl) {
      const list = skipped.slice(0, 4).join(', ') + (skipped.length > 4 ? ` +${skipped.length - 4}` : '');
      noteEl.textContent = `3D: ${pts.length} of ${rows.length} companies have all three values`
        + (skipped.length ? ` — ${skipped.length} skipped (${list})` : '')
        + (clipped ? ` · ${clipped} beyond an axis, kept on the edge (hover for the true value)` : '');
    }
    if (pts.length < 3) {
      kill(box);
      box.innerHTML = `<p class="cv3d-empty">Only ${pts.length} compan${pts.length === 1 ? 'y has' : 'ies have'} all three values — pick another Z.</p>`;
      return null;
    }
    const col = p => cssVar(box, p.self ? 'var(--accent)' : p.pin >= 0 ? (pinCol[p.pin] || 'var(--accent)') : 'var(--muted)');
    return mount(box, 'scatter', {
      pts, color: col, height: H || 300, aspect: (box.clientWidth || 600) > 560 ? [1.35, 1, 0.8] : [1, 1, 0.8],
      xLabel: A[0].short, yLabel: A[1].short, zLabel: A[2].short,
      xFmt: tf[0].fmt, yFmt: tf[1].fmt, zFmt: tf[2].fmt, xTicks: tf[0].ticks, yTicks: tf[1].ticks, zTicks: tf[2].ticks,
      viewNames: { iso: '3D', front: 'X vs Z', side: 'Y vs Z', top: 'X vs Y (flat)' },
      tip: d => {
        const p = d.p; if (!p) return '';
        return `<b>${X(p.label)}</b>${p.name ? ' ' + X(p.name) : ''}${p.self ? ' <i>(this company)</i>' : ''}<br>`
          + A.map((a, i) => `${X(a.short)}: ${X(a.fmt(p.tv[i]))}${p.cut[i] ? ' <i>(beyond the axis)</i>' : ''}`).join('<br>');
      },
    });
  }

  /* ═══ the 2D | 3D switch ═══ */
  function segHtml(key) {
    const m = mode(key), b = (v, lab) => `<button type="button" data-cv3d-mode="${v}" data-cv3d-key="${X(key)}" class="${m === v ? 'on' : ''}" aria-pressed="${m === v}">${lab}</button>`;
    return `<span class="cv3d-seg" role="group" aria-label="Flat or 3D chart" data-tip="3D adds a third metric as height — a prototype; drag the chart to rotate">${b('2d', '2D')}${b('3d', '3D')}</span>`;
  }
  function segSync(host, key, place) {
    if (!host) return;
    let s = host.querySelector(':scope > .cv3d-seg');
    if (!s) { place(segHtml(key)); return; }
    const m = mode(key);
    s.querySelectorAll('button').forEach(b => { const on = b.dataset.cv3dMode === m; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  }

  /* ═══ Charts tab: scatter panels ═══ */
  const Z_PANEL = {
    'p-trend': 'atr_pct', 'p-risk': 'r_1y', 'f-margin': 'rev_g', 'f-quality': 'ev_s', 'f-price': 'op_margin', 'f-bank': 'eps_g',
    'c-hurdle': 'roic_spread', 'c-value': 'rev_g', 'c-bank': 'pb', 'b-rating': 'nd_ebitda', 'b-gap': 'bd_gs_w', 'b-lev': '_cv_notch',
  };
  const Z_ANY = ['rev_g', 'op_margin', 'ev_s', 'r_3m', 'roe', 'nd_ebitda', 'atr_pct', 'r_6m', 'fwd_pe', 'mcap'];
  function pickZ(key, xk, yk, prefs, ok) {
    const want = ST.z[key];
    if (want && want !== xk && want !== yk && ok(want)) return want;
    for (const k of prefs) if (k && k !== xk && k !== yk && ok(k)) return k;
    return null;
  }
  const WRAP = '<div class="cv3d-wrap"><div class="cv3d-zrow"><label class="cmp-ax"><span class="a">Z ▲</span>'
    + '<select data-cv3d-z aria-label="Z axis (height)"></select></label><span class="cv3d-hz">height = a third metric</span></div>'
    + '<div class="cv3d-plot"></div></div>';
  function axisFromStat(s) {
    const m = s.m, vals = [...s.vals.values()];
    return {
      key: m.key, short: m.short || m.label, fmt: v => m.fmt(v), int: !!m.int,
      log: typeof CMP_LOG !== 'undefined' && CMP_LOG.has(m.key) && vals.length > 0 && vals.every(v => v > 0),
      get: r => s.vals.get(r.symbol),
    };
  }
  function panelTo2d(fig) {
    const w = fig.querySelector(':scope > .cv3d-wrap');
    if (w) { kill(w.querySelector('.cv3d-plot')); w.remove(); }
    fig.querySelectorAll(':scope > .cv3d-mis').forEach(e => e.remove());
    fig.classList.remove('cv3d-on');
  }
  function panel3d(fig, plot, c, noteEl) {
    const key = 'p:' + c.id, ax = cmpAx(c);
    const allKeys = [].concat(...Object.values(cmpOptList() || {})).map(m => m.key);
    const zk = pickZ(key, ax.x, ax.y, [Z_PANEL[c.id], ...Z_ANY, ...allKeys], k => { const s = cmpStat(k); return !!s && s.n >= 3; });
    let wrap = fig.querySelector(':scope > .cv3d-wrap');
    if (!wrap) { plot.insertAdjacentHTML('afterend', WRAP); wrap = fig.querySelector(':scope > .cv3d-wrap'); }
    let out = fig.querySelector(':scope > .cv3d-mis');   // under the X select, above the panel note
    if (!out) {
      out = document.createElement('p'); out.className = 'cv3d-mis';
      const xr = fig.querySelector(':scope > .cmp-axx'); (xr || wrap).insertAdjacentElement('afterend', out);
    }
    fig.classList.add('cv3d-on');
    plot.innerHTML = ''; plot._pts = [];
    const sel = wrap.querySelector('[data-cv3d-z]');
    sel.dataset.cv3dKey = key;
    sel.innerHTML = cmpOptsHtml(zk || '');
    sel.querySelectorAll('option').forEach(op => { if (op.value === ax.x || op.value === ax.y) op.disabled = true; });
    const box = wrap.querySelector('.cv3d-plot');
    const sx = cmpStat(ax.x), sy = cmpStat(ax.y), sz = zk && cmpStat(zk);
    if (!sx || !sy || !sz) { kill(box); box.innerHTML = '<p class="cv3d-empty">No third metric with enough values for this set.</p>'; out.textContent = ''; return; }
    const h = scatter3d(box, [axisFromStat(sx), axisFromStat(sy), axisFromStat(sz)], CMP.rows, CMP.S, noteEl, 340);
    if (h) liveMis(box, h, out); else out.textContent = '';
  }
  function hookPanels() {
    const orig = window.cmpScatter;
    if (typeof orig !== 'function') return false;
    if (orig._cv3d) return true;
    const w = function (plot, c, noteEl) {
      const fig = plot && plot.closest && plot.closest('.cmp-panel');
      if (!fig || !c || !c.id) return orig.apply(this, arguments);
      const key = 'p:' + c.id;
      try {
        segSync(fig.querySelector('figcaption'), key, html => {
          const cap = fig.querySelector('figcaption'), rb = cap.querySelector(':scope > .cmp-reset');
          if (rb) rb.insertAdjacentHTML('afterend', html); else cap.insertAdjacentHTML('beforeend', html);
        });
      } catch (e) { console.error('cv3d · toggle', e); }
      if (mode(key) !== '3d' || !window.S3D) { panelTo2d(fig); return orig.apply(this, arguments); }
      try { panel3d(fig, plot, c, noteEl); } catch (e) { console.error('cv3d · panel ' + c.id, e); panelTo2d(fig); return orig.apply(this, arguments); }
      return undefined;
    };
    w._cv3d = orig;
    window.cmpScatter = w;
    return true;
  }
  function redrawPanel(id) {
    const root = has('cvQ') && cvQ('cv-cmp'), c = typeof CMP_CHARTS !== 'undefined' && CMP_CHARTS.find(q => q.id === id);
    const fig = root && root.querySelector(`.cmp-panel[data-cmp-id="${CSS.escape(id)}"]`);
    if (c && fig) window.cmpScatter(fig.querySelector('.cmp-plot'), c, fig.querySelector('.cmp-note'));
  }

  /* ═══ Overview Positioning (#cv-scatter) — absent from today's page; kept for when it returns ═══ */
  const Z_FACE = { perf: ['atr_pct', 'r_3m', 'r_1y'], fund: ['op_margin', 'rev_g', 'ev_s', 'roe'], cap: ['roic_spread', 'ret_val', 'req_cagr'],
    bonds: ['nd_ebitda', 'bd_gs_w', '_cv_notch'], val: [] };
  function posOpts(d) { return has('cvScOptions') ? (cvSafe(() => cvScOptions(d.face, d.cols), []) || []) : []; }
  function posZ(d, key) {
    const opts = posOpts(d), byKey = new Map(opts.map(o => [o.key, o]));
    const ok = k => { const o = byKey.get(k); if (!o) return false; let n = 0; for (const r of d.rows) { try { if (fin(o.get(r))) n++; } catch (e) { /* skip */ } } return n >= 3; };
    const k = pickZ(key, d.ox.key, d.oy.key, [...(Z_FACE[d.face] || []), ...opts.map(o => o.key)], ok);
    return { opts, oz: k ? byKey.get(k) : null };
  }
  function posControls(box, d, key) {
    const host = (typeof CV !== 'undefined' && CV.el && CV.el.querySelector('#cv-scsel')) || box.parentElement;
    if (!host) return;
    host.querySelectorAll(':scope > .cv3d-seg, :scope > .cv3d-pz').forEach(e => e.remove());
    let html = segHtml(key);
    if (mode(key) === '3d') {
      const { opts, oz } = posZ(d, key);
      html += `<label class="cv3d-pz">Z <select data-cv3d-z data-cv3d-key="${X(key)}">${opts.map(o => `<option value="${X(o.key)}"${oz && o.key === oz.key ? ' selected' : ''}${o.key === d.ox.key || o.key === d.oy.key ? ' disabled' : ''}>${X(plain(o.label))}</option>`).join('')}</select></label>`;
    }
    host.insertAdjacentHTML('beforeend', html);
  }
  function posTo2d(box) {
    const w = box.querySelector(':scope > .cv3d-wrap');
    if (w) { kill(w.querySelector('.cv3d-plot')); w.remove(); }
    box.classList.remove('cv3d-on');
  }
  function pos3d(box, d, key) {
    const { oz } = posZ(d, key);
    box.classList.add('cv3d-pos', 'cv3d-on');
    let wrap = box.querySelector(':scope > .cv3d-wrap');
    if (!wrap) { box.insertAdjacentHTML('beforeend', '<div class="cv3d-wrap"><div class="cv3d-plot"></div><p class="cv3d-note"></p><p class="cv3d-mis"></p></div>'); wrap = box.querySelector(':scope > .cv3d-wrap'); }
    const pbox = wrap.querySelector('.cv3d-plot'), out = wrap.querySelector('.cv3d-mis'), note = wrap.querySelector('.cv3d-note');
    if (!oz) { kill(pbox); pbox.innerHTML = '<p class="cv3d-empty">No third metric with enough values on this face.</p>'; out.textContent = ''; return; }
    const ax = o => {
      let all = true;
      for (const r of d.rows) { let v = null; try { v = o.get(r); } catch (e) { /* skip */ } if (fin(v) && v <= 0) all = false; }
      return { key: o.key, short: plain(o.label), fmt: v => plain(o.fmt(v)), get: o.get, int: o.key === '_cv_notch',
        log: typeof CMP_LOG !== 'undefined' && CMP_LOG.has(o.key) && all };
    };
    const h = scatter3d(pbox, [ax(d.ox), ax(d.oy), ax(oz)], d.rows, d.S, note, 320);
    if (h) liveMis(pbox, h, out); else out.textContent = '';
  }
  function hookPositioning() {
    const orig = window.cmpPositioning;
    if (typeof orig !== 'function') return false;
    if (orig._cv3d) return true;
    const w = function (box, d) {
      if (!box || !d || !d.S || !d.ox || !d.oy) return orig.apply(this, arguments);
      const key = 'f:' + (d.face || 'x');
      try { posControls(box, d, key); } catch (e) { console.error('cv3d · positioning toggle', e); }
      if (mode(key) !== '3d' || !window.S3D) { posTo2d(box); return orig.apply(this, arguments); }
      try { pos3d(box, d, key); } catch (e) { console.error('cv3d · positioning', e); posTo2d(box); return orig.apply(this, arguments); }
      return undefined;
    };
    w._cv3d = orig;
    window.cmpPositioning = w;
    return true;
  }
  function redrawPositioning() {     // the same call company.js makes when its X / Y selects change
    if (typeof CV === 'undefined' || !CV.S || !CV.peers || !has('cvDrawPeerCharts')) return;
    const cols = cvFaceCols(CV.face, CV.S), all = cvFaceRows(CV.face, [CV.S, ...CV.peers.rows], CV.S);
    cvDrawPeerCharts(all[0], CV.peers, CV.face, cols, all, CV.token);
  }

  /* ═══ Volatility surface card ═══ */
  function volLoad() {
    if (ST.volP) return ST.volP;
    ST.volP = fetch(VOL_URL, { cache: 'no-cache' })
      .then(r => (r.ok ? r.json() : null))
      .catch(e => { ST.volErr = String(e); return null; })
      .then(j => { ST.vol = j && j.names ? j : null; return ST.vol; });
    return ST.volP;
  }
  function volKey(S, names) {
    if (!S || !names) return null;
    const c = [S.symbol];
    if (S.market === 'US' || /United States/.test(S.region || '')) {
      const d = ds(S.symbol);
      c.push(d, d.replace(/[./ ]/g, '-'), d.replace(/[./-]/g, ' '), d.replace(/[-/ ]/g, '.'));
    }
    return c.find(k => k && Object.prototype.hasOwnProperty.call(names, k)) || null;
  }
  function atmNear(V, N, grid) {                            // the at-the-money node of the expiry nearest 30 days
    const ix = V.m.findIndex(m => Math.abs(m - 1) < 1e-6);
    if (ix < 0) return null;
    let best = null;
    (N.dte || []).forEach((d, i) => { const v = grid[i] && grid[i][ix]; if (fin(v) && (!best || Math.abs(d - 30) < Math.abs(best.dte - 30))) best = { dte: d, v }; });
    return best;
  }
  function skewWord(p, c) {
    if (p > 0 && c > 0) return `both sides cost more than at-the-money (a smile), ${p >= c ? 'downside' : 'upside'} slightly more`;
    if (p <= 0 && c <= 0) return 'both sides are cheaper than at-the-money';
    return p > c ? 'the market pays up for downside protection' : 'upside calls are bid over downside puts';
  }
  function levelRead(V, N) {
    const r = N.read || {}, f1 = v => Math.abs(v).toFixed(1), out = [];
    if (fin(r.atm30)) out.push(`30-day at-the-money IV <b>${r.atm30.toFixed(1)}%</b> — options price a typical one-month move of about ±${(r.atm30 / Math.sqrt(12)).toFixed(1)}%.`);
    else { const a = atmNear(V, N, N.iv || []); if (a) out.push(`At-the-money IV <b>${a.v.toFixed(1)}%</b> at ${a.dte} days (no expiries on both sides of 30 days, so no 30-day figure).`); }
    let p = r.put10, c = r.call10, at = '';
    if (!fin(p) && !fin(c)) {                               // no 30-day skew: read it off the expiry nearest 30 days (10–60)
      const ix = k => V.m.findIndex(m => Math.abs(m - k) < 1e-6), i0 = ix(1), ip = ix(0.9), ic = ix(1.1);
      let bi = -1;
      (N.dte || []).forEach((d, i) => { const row = (N.iv || [])[i] || []; if (d >= 10 && d <= 60 && fin(row[i0]) && (fin(row[ip]) || fin(row[ic])) && (bi < 0 || Math.abs(d - 30) < Math.abs(N.dte[bi] - 30))) bi = i; });
      if (bi >= 0) { const row = N.iv[bi]; p = fin(row[ip]) ? row[ip] - row[i0] : null; c = fin(row[ic]) ? row[ic] - row[i0] : null; at = ` at ${N.dte[bi]} days`; }
    }
    const mo = v => (v >= 0 ? 'more' : 'less');
    if (fin(p) && fin(c)) out.push(`Puts 10% below spot cost ${f1(p)} vol points ${mo(p)}${at}, calls 10% above ${f1(c)} ${mo(c)} — ${skewWord(p, c)}.`);
    else if (fin(p)) out.push(`Puts 10% below spot cost ${f1(p)} vol points ${mo(p)} than at-the-money${at}${p > 0 ? ' — the market pays up for downside protection' : ''}.`);
    else if (fin(c)) out.push(`Calls 10% above spot cost ${f1(c)} vol points ${mo(c)} than at-the-money${at}${c < 0 ? ' — upside is priced cheaper than the middle' : ''}.`);
    else out.push('Too few strikes quoted 10% either side of spot around 30 days to measure the skew.');
    const dd = N.dte || [];
    if (fin(r.term) && dd.length > 1) {
      const span = `(${Math.max(...dd)} vs ${Math.min(...dd)} days)`;
      out.push(r.term < 0 ? `Long-dated IV ${f1(r.term)} pts under short-dated ${span} — near-term risk is priced higher.`
        : r.term > 0 ? `Long-dated IV ${f1(r.term)} pts over short-dated ${span} — the usual upward slope.` : `Long- and short-dated IV are level ${span}.`);
    }
    return out.join(' ');
  }
  function chgRead(V, N) {
    let up = 0, dn = 0, n = 0, hi = null, lo = null;
    (N.chg || []).forEach((row, i) => (row || []).forEach((v, j) => {
      if (!fin(v)) return;
      n++; if (v >= 0.05) up++; else if (v <= -0.05) dn++;
      if (!hi || v > hi.v) hi = { v, m: V.m[j], d: N.dte[i] };
      if (!lo || v < lo.v) lo = { v, m: V.m[j], d: N.dte[i] };
    }));
    if (!n) return 'No 5-day change: none of today\'s expiries had clean quotes five sessions ago.';
    const a = atmNear(V, N, N.chg || []), at = p => `${p.m.toFixed(2)} × spot, ${p.d} days`;
    return `Since ${dshort(V.prev_as_of)}: IV rose on <b>${up}</b> of ${n} surface points and fell on <b>${dn}</b>.`
      + (a ? ` At-the-money ${a.dte}-day IV ${sgn(a.v)} pts.` : '')
      + (hi && hi.v > 0 ? ` Biggest rise ${sgn(hi.v)} pts at ${at(hi)}.` : '')
      + (lo && lo.v < 0 ? ` Biggest fall ${sgn(lo.v)} pts at ${at(lo)}.` : '');
  }
  function volPaint() {
    const card = document.getElementById('cv3d-vol'), V = ST.vol;
    if (!card || !V || typeof CMP === 'undefined' || !CMP.S) return;
    const key = volKey(CMP.S, V.names), N = key && V.names[key];
    if (!N || !Array.isArray(N.dte) || !N.dte.length) return;
    card.dataset.sym = key;
    const hasChg = (N.chg || []).some(r => (r || []).some(fin));
    const m = ST.volMode === 'chg' && hasChg ? 'chg' : 'level';
    card.dataset.mode = m;
    const one = N.dte.length < 2, r = N.read || {};
    const b = (v, lab, dis) => `<button type="button" data-cv3d-vol="${v}" class="${m === v ? 'on' : ''}" aria-pressed="${m === v}"${dis ? ` disabled title="${X(dis)}"` : ''}>${lab}</button>`;
    kill(card.querySelector('.cv3d-surf'));
    card.innerHTML = `<div class="cv3d-vh"><h3>Volatility surface <span class="muted">(prototype)</span></h3>
        <span class="cv3d-seg cv3d-vseg" role="group" aria-label="Level or 5-day change">${b('level', 'Level')}${b('chg', '5-day change', hasChg ? '' : `None of today's expiries had clean quotes on ${V.prev_as_of}`)}</span></div>
      <p class="cv3d-read">${m === 'chg' ? chgRead(V, N) : levelRead(V, N)}</p>
      ${one ? '<p class="cv3d-one">Only one expiry has clean quotes, so this is its smile — a surface needs two or more.</p>' : ''}
      <div class="cv3d-surf"></div>
      <p class="cv3d-terms"><b>IV</b> (implied volatility) = the yearly swing the option prices imply; a vol point is 1 point of IV.
        <b>Skew</b> = how much more options away from spot cost than at-the-money. <b>Term structure</b> = how IV changes with time to expiry.
        Views: <b>Smiles</b> = IV across strikes, one line per expiry · <b>Term</b> = IV across expiries · <b>Heat map</b> = the same grid flat.</p>
      <p class="cv3d-foot">Data ${X(V.as_of)}${m === 'chg' ? ` vs ${X(V.prev_as_of)} (same expiry, same strike ÷ spot)` : ''} · ${fin(r.n_quotes) ? r.n_quotes : (N.pts || []).length} quotes used${N.src ? ` (${X(N.src)})` : ''}
        · dots = measured quotes · between quoted strikes only — gaps are left blank · prototype, this computer only</p>`;
    const el = card.querySelector('.cv3d-surf');
    const lo = Math.min(...N.dte), hi = Math.max(...N.dte);
    let yt = [7, 30, 90, 180, 365].filter(t => t >= lo && t <= hi);
    if (yt.length < 2) yt = [...new Set([lo, ...yt, hi])];
    const m0 = V.m[0], m1 = V.m[V.m.length - 1];
    const expOf = d => { const i = N.dte.indexOf(Math.round(d)); return i >= 0 && N.expiry ? N.expiry[i] : null; };
    const o = {
      x: V.m, y: N.dte, z: m === 'chg' ? N.chg : N.iv,
      points: m === 'level' ? (N.pts || []).filter(p => p && fin(p[0]) && fin(p[1]) && fin(p[2]) && p[0] >= m0 && p[0] <= m1).map(p => ({ x: p[0], y: p[1], z: p[2] })) : [],
      diverging: m === 'chg', zCenter: 0,
      xLabel: 'Strike ÷ spot', yLabel: 'Days to expiry', zLabel: m === 'chg' ? 'IV change, pts' : 'IV %',
      xFmt: v => v.toFixed(2), yFmt: v => String(Math.round(v)), zFmt: m === 'chg' ? v => sgn(v) : v => v.toFixed(1),
      xTicks: [0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3].filter(t => t >= m0 - 1e-9 && t <= m1 + 1e-9), yScale: 'sqrt', yTicks: yt,
      viewNames: { iso: '3D', front: 'Smiles', side: 'Term', top: 'Heat map' },
      height: window.innerWidth < 600 ? 300 : 360,
      tip: d => {
        const e = expOf(d.y), k = fin(N.spot) ? ` (strike ≈ ${(d.x * N.spot).toFixed(N.spot < 20 ? 2 : 0)})` : '';
        return `Strike ÷ spot ${d.x.toFixed(2)}${k}<br>${Math.round(d.y)} days to expiry${e ? ' · ' + X(e) : ''}<br><b>`
          + (m === 'chg' ? `IV ${sgn(d.z)} pts since ${X(dshort(V.prev_as_of))}` : `IV ${d.z.toFixed(1)}%`) + `</b>${d.measured ? '<br><i>measured quote</i>' : ''}`;
      },
    };
    if (one) { o.views = ['front']; o.view = 'front'; }
    mount(el, 'surface', o);
  }
  function volEnsure() {
    sweep();
    if (typeof CMP === 'undefined' || !CMP.S || !has('cvQ')) return;
    const cmpEl = cvQ('cv-cmp');
    if (!cmpEl) return;
    if (!ST.vol) {
      if (!ST.volP && typeof CV !== 'undefined' && CV.sec === 'charts') volLoad().then(j => { if (j) volEnsure(); });
      return;
    }
    const key = volKey(CMP.S, ST.vol.names);
    let card = document.getElementById('cv3d-vol');
    if (!key) { if (card) { kill(card.querySelector('.cv3d-surf')); card.remove(); } return; }
    if (card && card.previousElementSibling !== cmpEl) { kill(card.querySelector('.cv3d-surf')); card.remove(); card = null; }
    if (!card) { cmpEl.insertAdjacentHTML('afterend', '<section class="cv-card cv3d-volcard" id="cv3d-vol"></section>'); card = document.getElementById('cv3d-vol'); }
    if (card.dataset.sym !== key || !card.querySelector('.cv3d-surf canvas')) volPaint();
  }
  function hookVol() {
    for (const n of ['cmpRender', 'cmpRedraw']) {
      const orig = window[n];
      if (typeof orig !== 'function' || orig._cv3d) continue;
      const w = function () {
        const r = orig.apply(this, arguments);
        try { volEnsure(); } catch (e) { console.error('cv3d · vol card', e); }
        return r;
      };
      w._cv3d = orig;
      window[n] = w;
    }
  }

  /* ═══ events (delegated; attribute names do not collide with company*.js) ═══ */
  document.addEventListener('click', e => {
    const t = e.target && e.target.closest ? e.target : null;
    if (!t) return;
    const b = t.closest('[data-cv3d-mode]');
    if (b) {
      const key = b.dataset.cv3dKey, m = b.dataset.cv3dMode;
      if (mode(key) === m) return;
      ST.mode[key] = m; save();
      if (key.startsWith('p:')) redrawPanel(key.slice(2)); else if (key.startsWith('f:')) redrawPositioning();
      return;
    }
    const v = t.closest('[data-cv3d-vol]');
    if (v && !v.disabled && ST.volMode !== v.dataset.cv3dVol) { ST.volMode = v.dataset.cv3dVol; save(); volPaint(); }
  });
  document.addEventListener('change', e => {
    const t = e.target;
    if (!t || !t.matches || !t.matches('[data-cv3d-z]')) return;
    const key = t.dataset.cv3dKey;
    ST.z[key] = t.value; save();
    if (key.startsWith('p:')) redrawPanel(key.slice(2)); else if (key.startsWith('f:')) redrawPositioning();
  });

  /* ═══ boot: hook at once if company*.js already ran (deferred), else after DOMContentLoaded ═══ */
  let tries = 0;
  function hook() {
    const a = hookPanels(), b = hookPositioning();
    hookVol();
    BOOT.hooked = a && b; BOOT.hookState = document.readyState; BOOT.hookT = Math.round(performance.now());
    if (!BOOT.hooked && tries++ < 1) { window.addEventListener('load', hook, { once: true }); return; }
    if (typeof CMP !== 'undefined' && CMP.S && has('cvQ') && cvQ('cv-cmp')) { BOOT.lateRedraw = true; window.cmpRedraw(); }
    if (typeof CV !== 'undefined' && CV.el && CV.el.querySelector('#cv-scatter')) redrawPositioning();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', hook, { once: true });
  else hook();

  window.CV3D = {
    boot: BOOT, state: ST,
    measure(id, view) {        // misread() of a Charts panel in 3D: {pct, x, y, z, any}; view = 'iso' | 'front' | … | undefined (on screen)
      for (const r of live) { const f = r.el.closest && r.el.closest('.cmp-panel'); if (f && f.dataset.cmpId === id) return r.h.misread(view); }
      return null;
    },
    handles: () => live.size,
    useVolData(j) { ST.vol = j; ST.volP = Promise.resolve(j); const c = document.getElementById('cv3d-vol'); if (c) c.dataset.sym = ''; volEnsure(); },
  };
})();
