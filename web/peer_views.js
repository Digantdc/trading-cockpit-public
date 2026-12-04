/* peer_views.js — Competitor Analysis secondary views (lane w1-options, 2026-10-24; inventory #21 + #22).
   Owner rule 2026-10-23: the best view stays PRIMARY and unchanged; other views are one-click chips, primary first and
   marked, the choice remembered per chart (CVW.pref). Hook-in, ZERO edits to company*.js — wraps classic-script globals.

   #21 Relative performance — Lines • · Heat map, on the Company Overview card (CVC.relPerf, #cv-relperf) and on the
       Charts tab's "Price path, rebased to 100" panel (cmpLine, panel p-rel). The heat map is company × week: each cell
       is that week's close-to-close move (Friday to Friday, or the last close of each week), green up / red down. The
       line chart answers "where did each end up"; the heat map answers "WHEN did each move, and with whom" — a column
       that is one colour is a sector-wide week, a lone dark cell is that company's own news (earnings, guidance).
       Rows: the company, the peer median week (the median of the peers' weekly moves), pinned peers, then the rest by
       their change over the window. Colours stop deepening past the 90th percentile move so ordinary weeks still read.
   #22 Backlog ▸ Peer backlogs (bcPaint, company_cmp_backlog.js):
       · "Who the backlog is with": Bars • · Heat map — counterparty × company, each cell the $ that company is owed by
         that counterparty (or the share of its backlog in Mix mode); the 12 largest named counterparties across the set,
         then everything unnamed. Read along a row for every company one customer owes; down a column for one book.
       · "Counterparty risk": Bubbles • · 3D — the same X and Y as the bubble chart plus a Height select (any other
         backlog metric; the bubble can only ever show size), perspective camera, and a peer plane with R² when 5 or
         more companies have all three. Offered only when 5+ companies have X, Y and a height. The plane is a peer trend,
         not a fair value: the subject's gap to it is "above / below the peer plane".
   Gate: CVW's ship switch (CVW.live()). Globals used: CVC, cmpLine, CMP, CMP_CHARTS, cvSpark, cmpIsGuest, dispSym,
   BC, BC_MET, bcPaint, bcDraw, bcSetItems, bcAxes, bcVal0, bcSelf, bcPinIdx, bcPinCol, bcCounterparties, bcCpBn, bcGen,
   bcFmt, blgSym, blgBn. One global: PEERVIEWS (test hooks). */
(function () {
  'use strict';
  function shipOn() {
    const C = window.CVW;
    if (!C || typeof C.live !== 'function' || typeof C.mount !== 'function' || typeof C.heat !== 'function') return false;
    const v = C.live();
    if (typeof v === 'boolean') return v;           // the ship switch
    return C.PUBLIC_ON === true || /^(127\.0\.0\.1|localhost)$/.test(location.hostname);   // the rule it documents
  }
  if (!shipOn()) return;

  const DAY = 864e5, MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const fin = v => typeof v === 'number' && isFinite(v);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ls = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { /* memory only */ } return null; };
  const sym = s => (typeof dispSym === 'function' ? dispSym(s) : String(s || ''));
  const median = a => { const v = a.filter(fin).sort((x, y) => x - y), n = v.length; return n ? (n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2) : null; };
  const quant = (a, p) => { const v = a.filter(fin).sort((x, y) => x - y); return v.length ? v[Math.min(v.length - 1, Math.max(0, Math.round(p * (v.length - 1))))] : null; };
  const pctS = (v, dp = 1) => (!fin(v) ? '—' : (v > 0.0005 ? '+' : v < -0.0005 ? '−' : '') + Math.abs(v * 100).toFixed(dp) + '%');
  const dShort = t => { const d = new Date(t); return d.getUTCDate() + ' ' + MON[d.getUTCMonth()]; };
  const tOf = d => (typeof d === 'number' ? d : Date.parse(/^\d{4}-\d{2}-\d{2}$/.test(String(d)) ? d + 'T00:00:00Z' : d));
  const wk = t => Math.floor((t / DAY + 3) / 7);   // Monday-start week number (1 Jan 1970 was a Thursday)
  function cap(box, html, cls) { const p = document.createElement('p'); p.className = 'pv-cap' + (cls ? ' ' + cls : ''); p.innerHTML = html; box.appendChild(p); return p; }
  function plot(box) { const d = document.createElement('div'); d.className = 'pv-plot'; box.appendChild(d); return d; }
  function colour(el, c) {   // a canvas cannot paint var(--x): resolve it against the element
    const m = /^var\((--[\w-]+)/.exec(String(c || '').trim());
    if (!m) return c;
    try { return getComputedStyle(el || document.documentElement).getPropertyValue(m[1]).trim() || null; } catch (e) { return null; }
  }

  /* ═══ #21 weekly-move heat map ═══ */
  /* series [{sym, name, self, pin, guest, pts:[[t, px]] ascending}] → {weeks:[{k, prev, end}], rows:[{…, r:[ret|null], tot}]} */
  function weekly(series) {
    const subj = series.find(s => s.self) || series[0];
    const lastOf = pts => { const m = new Map(); for (const [t, p] of pts) if (fin(t) && p > 0) m.set(wk(t), { t, p }); return m; };
    const maps = series.map(s => lastOf(s.pts)), sm = maps[series.indexOf(subj)];
    const keys = [...sm.keys()].sort((a, b) => a - b);
    const weeks = keys.slice(1).map((k, i) => ({ k, prev: keys[i], end: sm.get(k).t }));
    const rows = series.map((s, si) => {
      const m = maps[si], r = weeks.map(w => { const a = m.get(w.prev), b = m.get(w.k); return a && b ? b.p / a.p - 1 : null; });
      const ks = keys.filter(k => m.has(k)), first = ks.length ? m.get(ks[0]) : null, last = ks.length ? m.get(ks[ks.length - 1]) : null;
      return Object.assign({}, s, { r, tot: first && last && last.t > first.t ? last.p / first.p - 1 : null });
    });
    return { weeks, rows };
  }
  function drawWeekHeat(box, series, what) {
    if (!series.length || !series.some(s => s.pts.length > 10)) {
      const loading = typeof cvSpark === 'function' && !cvSpark();
      cap(box, loading ? 'Loading the closes… the map draws when they land.' : 'No closes on file for this set.');
      return null;
    }
    const W = weekly(series);
    if (W.weeks.length < 3) { cap(box, 'Too few weeks of closes for a week-by-week map.'); return null; }
    const subj = W.rows.find(r => r.self), peers = W.rows.filter(r => !r.self && !r.guest);
    const med = { sym: 'peer median', name: `the median of ${peers.length} peers' weekly moves`, med: true,
      r: W.weeks.map((_, i) => { const v = peers.map(p => p.r[i]).filter(fin); return v.length >= 2 ? median(v) : null; }), tot: null };
    const pins = W.rows.filter(r => !r.self && r.pin >= 0).sort((a, b) => a.pin - b.pin);
    const rest = W.rows.filter(r => !r.self && !(r.pin >= 0)).sort((a, b) => (fin(b.tot) ? b.tot : -9) - (fin(a.tot) ? a.tot : -9));
    const rows = [].concat(subj ? [subj] : [], peers.length >= 2 ? [med] : [], pins, rest).filter(r => r.r.some(fin));
    const z = rows.map(r => r.r.map(v => (fin(v) ? +(v * 100).toFixed(2) : null)));
    const lim = Math.max(2, Math.ceil(2 * (quant([].concat(...z.filter((_, i) => !rows[i].med)).map(Math.abs), 0.9) || 2)) / 2);
    const lab = r => (r.med ? 'peer median' : (r.guest ? '◦' : '') + sym(r.sym) + (fin(r.tot) ? ' ' + pctS(r.tot, 0) : ''));
    const guests = rows.some(r => r.guest);
    const grid = {
      x: W.weeks.map((_, i) => i), y: rows.map((_, i) => i), z, diverging: true, zCenter: 0,
      xLabel: 'Week ending', yLabel: what, zLabel: 'Weekly move %',
      xFmt: i => dShort(W.weeks[i].end), yFmt: i => lab(rows[i]), zFmt: v => (v > 0.05 ? '+' : v < -0.05 ? '−' : '') + Math.abs(v).toFixed(1),
    };
    const H = CVW.heat(plot(box), grid, {
      zRange: [-lim, lim], rowHeight: rows.length > 16 ? 15 : 20, numbers: 'auto',
      tip: d => {
        const r = rows[d.y], w = W.weeks[d.x], m = med.r[d.x];
        return `<b>${esc(r.med ? 'Peer median' : sym(r.sym))}</b>${r.name && !r.med ? ' ' + esc(String(r.name).slice(0, 28)) : ''}<br>week to ${esc(dShort(w.end))}: ` +
          `<b>${esc(pctS(d.z / 100))}</b>${!r.med && fin(m) ? ` <span style="opacity:.75">(peer median ${esc(pctS(m))})</span>` : ''}` +
          (fin(r.tot) ? `<br>over the window: ${esc(pctS(r.tot))}` : '');
      },
    });
    const sName = subj ? sym(subj.sym) : 'the company';
    let best = null;
    if (subj) subj.r.forEach((v, i) => { const m = med.r[i]; if (fin(v) && fin(m) && (!best || Math.abs(v - m) > Math.abs(best.g))) best = { i, g: v - m, v }; });
    cap(box, `Each row a company, each column a week (last close to last close); green up, red down, colours full at ±${lim}%. ` +
      `Rows: ${esc(sName)}, the peer median week${pins.length ? ', your pinned peers' : ''}, then the rest by their change over the window. ` +
      `A column all one colour is a move the whole group made; a lone dark cell is one company's own news.` +
      (guests ? ' ◦ = outside the peer set, never in the median.' : '') +
      (best ? ` ${esc(sName)}'s biggest gap to the peer median: week to ${esc(dShort(W.weeks[best.i].end))}, <b>${esc(pctS(best.v))}</b> vs ${esc(pctS(med.r[best.i]))}.` : ''));
    return H;
  }

  /* Company Overview card: #cv-relperf via CVC.relPerf(box, d) */
  function relSeries(d) {
    const pairs = a => (Array.isArray(a) ? a : []).map(p => [tOf(p[0]), +p[1]]).filter(p => fin(p[0]) && p[1] > 0).sort((x, y) => x[0] - y[0]);
    const S = d.subject || {};
    return [{ sym: S.sym, name: S.name, self: true, pin: -1, pts: pairs(S.closes) }]
      .concat((d.peers || []).filter(p => p && p.sym !== S.sym).map(p => ({ sym: p.sym, name: p.name, self: false, pin: -1, pts: pairs(p.closes) })));
  }
  function hookRelPerf() {
    const C = window.CVC;
    if (!C || typeof C.relPerf !== 'function') return false;
    if (C.relPerf._pv) return true;
    const orig = C.relPerf;
    const w = function (box, d) {
      const out = orig.apply(this, arguments);
      try { if (box && box.id === 'cv-relperf') mountRel(box, d || {}); } catch (e) { console.error('peer_views · relPerf', e); }
      return out;
    };
    w._pv = orig;
    C.relPerf = w;
    return true;
  }
  function mountRel(box, d) {
    let host = box.previousElementSibling;
    if (!host || !host.classList.contains('pv-rel')) { host = document.createElement('div'); host.className = 'pv-rel'; box.insertAdjacentElement('beforebegin', host); }
    const series = relSeries(d);
    const sync = k => { box.style.display = k === 'heat' ? 'none' : ''; };
    const M = CVW.mount(host, {
      id: 'cv.relperf', primary: 'lines', onChange: sync,
      views: [
        { key: 'lines', label: 'Lines', tip: 'every company rebased to 100 — where each ended up', draw: () => null },
        { key: 'heat', label: 'Heat map', tip: 'company × week: when each one moved, and with whom', draw: b => drawWeekHeat(b, series, 'Company') },
      ],
    });
    if (M) sync(M.current());
  }

  /* Charts tab panel p-rel: cmpLine(plot, c, note) */
  const relMode = id => (CVW.pref('cmp.' + id) === 'heat' ? 'heat' : 'lines');
  function cmpSeries() {
    const sp = typeof cvSpark === 'function' ? cvSpark() : null;
    if (!sp || !Array.isArray(sp.dates) || typeof CMP !== 'object' || !CMP || !Array.isArray(CMP.rows)) return [];
    const ts = sp.dates.map(tOf), S = CMP.S || {};
    return CMP.rows.map(r => {
      const a = sp.series && sp.series[r.symbol]; if (!Array.isArray(a)) return null;
      const pts = []; for (let i = 0; i < a.length && i < ts.length; i++) if (fin(a[i]) && a[i] > 0 && fin(ts[i])) pts.push([ts[i], a[i]]);
      return { sym: r.symbol, name: r.name || '', self: r.symbol === S.symbol, pin: Array.isArray(CMP.pins) ? CMP.pins.indexOf(r.symbol) : -1,
        guest: typeof cmpIsGuest === 'function' ? !!cmpIsGuest(r.symbol) : false, pts };
    }).filter(Boolean);
  }
  function hookCmpLine() {
    const orig = window.cmpLine;
    if (typeof orig !== 'function') return false;
    if (orig._pv) return true;
    const w = function (plotEl, c, noteEl) {
      const fig = plotEl && plotEl.closest && plotEl.closest('.cmp-panel');
      if (!fig || !c || c.kind !== 'line') return orig.apply(this, arguments);
      let cur = relMode(c.id);
      try {
        const capEl = fig.querySelector(':scope > figcaption');
        let seg = capEl && capEl.querySelector(':scope > .pv-seg');
        const html = CVW.chipsHtml([{ key: 'lines', label: 'Lines', tip: 'every company rebased to 100 — where each ended up' },
          { key: 'heat', label: 'Heat map', tip: 'company × week: when each one moved, and with whom' }], cur, 'lines', 'data-pv-k',
        `data-pv-cid="${esc(c.id)}"`).replace('class="cvw-bar"', 'class="cvw-bar pv-seg"');
        if (capEl) { if (seg) seg.outerHTML = html; else capEl.insertAdjacentHTML('beforeend', html); }
      } catch (e) { console.error('peer_views · chips', e); cur = 'lines'; }
      let hb = fig.querySelector(':scope > .pv-heat');
      if (cur !== 'heat') {
        if (hb) { hb.hidden = true; hb.innerHTML = ''; }
        plotEl.style.display = '';
        return orig.apply(this, arguments);
      }
      plotEl.style.display = 'none';
      if (!hb) { hb = document.createElement('div'); hb.className = 'pv-heat'; plotEl.insertAdjacentElement('afterend', hb); }
      hb.hidden = false; hb.innerHTML = '';
      if (noteEl) noteEl.textContent = '';
      try { drawWeekHeat(hb, cmpSeries(), 'Company'); } catch (e) { console.error('peer_views · p-rel heat', e); hb.innerHTML = '<p class="cvw-empty">This view could not be drawn.</p>'; }
      return undefined;
    };
    w._pv = orig;
    window.cmpLine = w;
    return true;
  }
  function redrawCmp(id) {
    const root = typeof cvQ === 'function' ? cvQ('cv-cmp') : document.getElementById('cv-cmp');
    const c = typeof CMP_CHARTS !== 'undefined' ? CMP_CHARTS.find(q => q.id === id) : null;
    const fig = root && root.querySelector(`.cmp-panel[data-cmp-id="${CSS.escape(id)}"]`);
    if (c && fig) window.cmpLine(fig.querySelector('.cmp-plot'), c, fig.querySelector('.cmp-note'));
  }

  /* ═══ #22 backlog: counterparty × company heat, and the risk scatter in 3D ═══ */
  const BCV = { z: ls('pv.bc.z'), plane: ls('peer3d.plane') !== '0' };
  const tick = it => (it.sym ? (typeof blgSym === 'function' ? blgSym(it.sym) : sym(it.sym)) : (it.r && it.r.name) || it.id);
  const bn = v => (typeof blgBn === 'function' ? blgBn(v) : '$' + (+v).toFixed(1) + 'B');
  const bnShort = v => (!fin(v) ? '' : v <= 0 ? '$0' : v >= 100 ? '$' + Math.round(v) + 'B' : v >= 1 ? '$' + (+v.toFixed(1)) + 'B' : '$' + Math.round(v * 1000) + 'M');
  function drawBcHeat(box, items) {
    const pct = BC.mode === 'pct', cps = bcCounterparties(items);
    const top = cps.slice(0, 12).map(c => c.name);
    if (BC.hl && top.indexOf(BC.hl) > 0) { top.splice(top.indexOf(BC.hl), 1); top.unshift(BC.hl); }
    const cols = items.slice().sort((a, b) => b.r.total_bn - a.r.total_bn);
    const rowsN = top.concat([cps.length > top.length ? 'All other / unnamed' : 'Unnamed / not split']);
    const z = rowsN.map((name, iy) => cols.map(it => {
      const tot = it.r.total_bn;
      let v;
      if (iy < top.length) v = it.nosplit ? 0 : bcCpBn(it, name);
      else v = Math.max(0, tot - top.reduce((s, n) => s + (it.nosplit ? 0 : bcCpBn(it, n)), 0));
      if (!(v > 1e-6)) return null;
      return pct ? v / tot : v;
    }));
    const vals = [].concat(...z.slice(0, top.length)).filter(fin);
    const hi = pct ? Math.min(1, Math.max(0.05, quant(vals, 0.9) || 1)) : Math.max(0.5, quant(vals, 0.9) || 1);
    const grid = {
      x: cols.map((_, i) => i), y: rowsN.map((_, i) => i), z, xLabel: 'Company (largest backlog first)', yLabel: 'Owed by',
      zLabel: pct ? 'Share of the company\'s backlog' : 'Backlog owed, $B',
      xFmt: i => { const t = String(tick(cols[i])); return t.length > 7 ? t.slice(0, 6) + '…' : t; }, yFmt: i => { const n = rowsN[i]; return n.length > 22 ? n.slice(0, 21) + '…' : n; },
      zFmt: v => (pct ? Math.round(v * 100) + '%' : bnShort(v)),
    };
    const H = CVW.heat(plot(box), grid, {
      zRange: [0, hi], rowHeight: rowsN.length > 12 ? 18 : 22, numbers: 'auto',
      tip: d => {
        const it = cols[d.x], name = rowsN[d.y], raw = pct ? d.z * it.r.total_bn : d.z;
        return `<b>${esc(tick(it))}</b> ← ${esc(name)}<br><b>${esc(bn(raw))}</b> · ${Math.round(raw / it.r.total_bn * 100)}% of its ${esc(bn(it.r.total_bn))} backlog`;
      },
    });
    const many = cps.length > top.length ? ` (the 12 largest of ${cps.length})` : '';
    cap(box, `Rows = who the backlog is owed by${many}, then everything else (unnamed, not split by customer${many ? ', or a smaller counterparty' : ''}); columns = the companies, largest backlog first. ` +
      `Each cell = ${pct ? 'that counterparty\'s share of the company\'s backlog' : 'the dollars it is owed'}; blank = none disclosed; colours full at ${pct ? Math.round(hi * 100) + '%' : bnShort(hi)}. ` +
      `Read along a row for every company one customer owes; down a column for one company's book.${BC.hl ? ` ${esc(BC.hl)} (highlighted) is the top row.` : ''}`);
    return H;
  }
  /* the 3D risk scatter: X / Y = the bubble chart's axes; Z = the reader's height pick */
  const isLog = (k, vals) => { const m = BC_MET[k] || {}, a = vals.filter(fin); if (!a.length || !a.every(v => v > 0)) return false; return !!m.log || (!m.pct && Math.max(...a) / Math.min(...a) >= 15); };
  function zKeys(items, ax) {
    return Object.keys(BC_MET).filter(k => k !== ax.x && k !== ax.y)
      .map(k => ({ k, n: items.filter(i => bcVal0(i, ax.x) !== null && bcVal0(i, ax.y) !== null && bcVal0(i, k) !== null).length }))
      .filter(o => o.n >= 5);
  }
  function draw3d(box, items, ax, ctx) {
    const zs = zKeys(items, ax);
    if (!zs.length || !window.S3D) { cap(box, 'Fewer than 5 companies have both axes and a third figure.'); return null; }
    const ORDER = ['size', 'cover', 'grow', 'debt', 'named', 'top', 'ig'];
    const zk = zs.some(o => o.k === BCV.z) ? BCV.z : (ORDER.map(k => zs.find(o => o.k === k)).find(Boolean) || zs[0]).k;
    const mX = BC_MET[ax.x], mY = BC_MET[ax.y], mZ = BC_MET[zk];
    const P = items.map(it => ({ it, x: bcVal0(it, ax.x), y: bcVal0(it, ax.y), z0: bcVal0(it, zk) })).filter(p => p.x !== null && p.y !== null && p.z0 !== null);
    const lx = isLog(ax.x, P.map(p => p.x)), ly = isLog(ax.y, P.map(p => p.y)), lz = isLog(zk, P.map(p => p.z0));
    const fig = box.closest('.bc-panel') || box;
    const acc = colour(fig, 'var(--accent)'), mut = colour(fig, 'var(--muted)');
    const pts = P.map(p => {
      const self = bcSelf(p.it), pi = bcPinIdx(p.it);
      return { x: p.x, y: p.y, z: lz ? Math.log10(p.z0) : p.z0, z0: p.z0, it: p.it, label: tick(p.it), self,
        c: self ? acc : pi >= 0 ? (colour(fig, bcPinCol(pi)) || acc) : mut };
    });
    const row = document.createElement('div'); row.className = 'pv-zrow';
    row.innerHTML = `<label>Height <select data-pv-bcz aria-label="Height metric">${zs.map(o => `<option value="${o.k}"${o.k === zk ? ' selected' : ''}>${esc(BC_MET[o.k].lab)} (${o.n})</option>`).join('')}</select></label>` +
      (pts.length >= 5 ? `<button type="button" class="cvw-chip pv-pl${BCV.plane ? ' on' : ''}" data-pv-plane aria-pressed="${BCV.plane}" title="A flat surface fitted through these companies: the height they usually have for a given X and Y (a peer trend, not a fair value)">Peer plane</button>` : '');
    box.appendChild(row);
    const host = plot(box);
    const f = (k, log) => v => (typeof bcFmt === 'function' ? bcFmt(k, log ? Math.pow(10, v) : v) : String(v));
    const h = window.S3D.scatter(host, {
      pts, xLabel: mX.sh, yLabel: mY.sh, zLabel: mZ.sh + (lz ? ' (log)' : ''), xFmt: v => bcFmt(ax.x, v), yFmt: v => bcFmt(ax.y, v), zFmt: f(zk, lz),
      xScale: lx ? 'log' : 'lin', yScale: ly ? 'log' : 'lin', color: p => p.c, fov: 40, plane: BCV.plane && pts.length >= 5, residuals: 'self',
      shadows: true, bar: false, height: (box.clientWidth || 500) < 480 ? 300 : 340, aspect: [1.2, 1, 0.8], camera: ctx && ctx.camera,
      tip: d => {
        const p = d.p || {}, it = p.it;
        const g = fin(d.zhat) ? d.z - d.zhat : null;
        const vs = g === null ? '' : `<br>vs peer plane: <b>${lz ? (g >= 0 ? '+' : '−') + Math.round(Math.abs(Math.pow(10, g) - 1) * 100) + '%' : (g >= 0 ? '+' : '−') + esc(bcFmt(zk, Math.abs(g)))}</b>`;
        return `<b>${esc(p.label || '')}</b>${it && it.r && it.r.name ? ' ' + esc(String(it.r.name).slice(0, 28)) : ''}<br>${esc(mX.sh)}: ${esc(bcFmt(ax.x, d.x))}<br>` +
          `${esc(mY.sh)}: ${esc(bcFmt(ax.y, d.y))}<br>${esc(mZ.sh)}: <b>${esc(bcFmt(zk, p.z0))}</b>${vs}`;
      },
    });
    let line = `${pts.length} of ${items.length} companies have ${esc(mX.sh.toLowerCase())}, ${esc(mY.sh.toLowerCase())} and ${esc(mZ.sh.toLowerCase())}` +
      `${lz ? ' (height on a log scale)' : ''} · drag to rotate, double-click to reset.`;
    const pl = h && h.plane ? h.plane() : null;
    if (BCV.plane && pts.length >= 5) {
      if (pl) {
        const r2 = Math.max(0, Math.min(1, pl.r2 || 0));
        line += ` <b>Peer plane R² ${r2.toFixed(2)}</b>: ${esc(mX.sh.toLowerCase())} and ${esc(mY.sh.toLowerCase())} together explain ${Math.round(r2 * 100)}% of the spread in ${esc(mZ.sh.toLowerCase())} across ${pl.n} companies.`;
        if (pl.self) {
          const g = pl.self.resid, me = pts.find(p => p.self);
          const gTxt = lz ? `${Math.round(Math.abs(Math.pow(10, g) - 1) * 100)}% ${g >= 0 ? 'above' : 'below'}` : `${bcFmt(zk, Math.abs(g))} ${g >= 0 ? 'above' : 'below'}`;
          line += ` ${esc(me ? me.label : '')} sits <b>${esc(gTxt)}</b> the peer plane — a gap to the peer trend, not a fair value.`;
        }
      } else line += ' Too little spread to fit a peer plane.';
    }
    cap(box, line);
    return h;
  }
  function hookBc() {
    const orig = window.bcPaint;
    if (typeof orig !== 'function') return false;
    if (orig._pv) return true;
    const w = function (fig) {
      try { if (fig) fig.querySelectorAll('.pv-bc').forEach(n => { if (n._cvwM) n._cvwM.destroy(); }); } catch (e) { /* keeps no angle */ }
      const out = orig.apply(this, arguments);
      try { enhanceBc(fig); } catch (e) { console.error('peer_views · backlog', e); }
      return out;
    };
    w._pv = orig;
    window.bcPaint = w;
    return true;
  }
  function enhanceBc(fig) {
    if (!fig || typeof BC !== 'object' || !BC.set) return;
    const items = bcSetItems(BC.set), body = fig.querySelector('.bc-body');
    if (!body || !items.length) return;
    const cols = body.querySelectorAll(':scope > .bc-col');
    // 1 · bars → heat
    const c1 = cols[0], h1 = c1 && c1.querySelector(':scope > .bc-h');
    if (h1 && bcCounterparties(items).length >= 2 && items.filter(i => !i.nosplit).length >= 2) {
      const host = document.createElement('div'); host.className = 'pv-bc';
      h1.insertAdjacentElement('afterend', host);
      const sync = k => {
        const heat = k === 'heat';
        c1.querySelectorAll(':scope > .blg-legend, :scope > .bc-bars, :scope > .bc-noplot').forEach(n => { n.style.display = heat ? 'none' : ''; });
        body.classList.toggle('pv-one', heat);
      };
      const M = CVW.mount(host, {
        id: 'bc.bars', primary: 'bars', onChange: sync,
        views: [
          { key: 'bars', label: 'Bars', tip: 'each company\'s backlog split by customer', draw: () => null },
          { key: 'heat', label: 'Heat map', tip: 'counterparty × company: who owes whom, all at once', draw: b => drawBcHeat(b, items) },
        ],
      });
      if (M) sync(M.current());
    }
    // 2 · risk bubbles → 3D
    const c2 = cols[1], h2 = c2 && c2.querySelector(':scope > .bc-h'), plotEl = c2 && c2.querySelector(':scope > .bc-plot');
    const ax = typeof bcAxes === 'function' ? bcAxes(items) : null;
    if (h2 && plotEl && ax && window.S3D && zKeys(items, ax).length) {
      const host = document.createElement('div'); host.className = 'pv-bc';
      h2.insertAdjacentElement('afterend', host);
      const sync = k => { c2.querySelectorAll(':scope > .bc-plot, :scope > .bc-note').forEach(n => { n.style.display = k === '3d' ? 'none' : ''; }); };
      const M = CVW.mount(host, {
        id: 'bc.risk', primary: 'bubbles', onChange: sync,
        views: [
          { key: 'bubbles', label: 'Bubbles', tip: 'X × Y, bubble = backlog size', draw: () => null },
          { key: '3d', label: '3D', tip: 'X × Y × a height you pick — drag to rotate', draw: (b, ctx) => draw3d(b, items, ax, ctx) },
        ],
      });
      if (M) {
        const b3 = M.box('3d');   // the 3D box takes the bubble plot's place: Y select above it, X select below, as in 2D
        if (b3) plotEl.insertAdjacentElement('afterend', b3);
        sync(M.current());
      }
    }
  }

  /* ═══ events ═══ */
  document.addEventListener('click', e => {
    const t = e.target && e.target.closest ? e.target : null; if (!t) return;
    const k = t.closest('.pv-seg [data-pv-k]');
    if (k) {
      const id = k.dataset.pvCid;
      if (!id || relMode(id) === k.dataset.pvK) return;
      CVW.pref('cmp.' + id, k.dataset.pvK);
      try { redrawCmp(id); } catch (err) { console.error('peer_views · redraw', err); }
      return;
    }
    if (t.closest('[data-pv-plane]')) { BCV.plane = !BCV.plane; ls('peer3d.plane', BCV.plane ? '1' : '0'); if (typeof bcDraw === 'function') bcDraw(); }
  });
  document.addEventListener('change', e => {
    const s = e.target; if (!s || !s.matches || !s.matches('[data-pv-bcz]')) return;
    BCV.z = s.value; ls('pv.bc.z', s.value); if (typeof bcDraw === 'function') bcDraw();
  });

  const STYLE = `
.pv-rel{margin:0 0 2px;min-width:0}
.pv-rel .cvw-row,.pv-bc .cvw-row{margin:0 0 4px}
.cmp-panel figcaption > .pv-seg{margin-left:auto;align-self:center}
.cmp-reset:not([hidden]) + .pv-seg{margin-left:6px}
.pv-heat{min-width:0}
.pv-bc{margin:0 0 4px;min-width:0}
.bc-body.pv-one{grid-template-columns:minmax(0,1fr)}
.pv-cap{margin:4px 0 0;font-size:11.5px;line-height:1.45;color:var(--muted)}
.pv-cap b{color:var(--text);font-variant-numeric:tabular-nums}
.pv-plot{min-width:0}
.pv-zrow{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;margin:0 0 4px;font-size:11.5px;color:var(--muted)}
.pv-zrow select{max-width:220px;font:inherit;font-size:11.5px;padding:1px 4px;border:1px solid transparent;border-radius:4px;background:transparent;color:var(--muted)}
.pv-zrow select:hover,.pv-zrow select:focus{border-color:var(--border);color:var(--text);background:var(--bg)}
.pv-zrow .pv-pl{font-size:11px;line-height:1.5}
@media (max-width:760px){.pv-zrow select{max-width:170px}}`;
  function css() {
    if (document.getElementById('pv-css')) return;
    const s = document.createElement('style'); s.id = 'pv-css'; s.textContent = STYLE; document.head.appendChild(s);
  }
  function boot() {
    css();
    const go = () => { const a = hookRelPerf(), b = hookCmpLine(), c = hookBc(); return a && b && c; };
    if (!go()) window.addEventListener('load', go, { once: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();

  window.PEERVIEWS = { weekly, drawWeekHeat, enhanceBc, hooks: () => ({ relPerf: !!(window.CVC && CVC.relPerf._pv), cmpLine: !!(window.cmpLine && window.cmpLine._pv), bcPaint: !!(window.bcPaint && window.bcPaint._pv) }) };
})();
