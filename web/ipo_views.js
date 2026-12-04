/* ipo_views.js — IPOs ▸ History: a Curves view beside three of the year matrices (lane w1-options, 2026-10-24;
   inventory #13). Owner rule 2026-10-23: the best view stays PRIMARY and unchanged — here the matrix itself (ipo_hist.js,
   untouched) — and other views are one-click chips: Table • · Curves. Choice remembered per matrix (CVW.pref).
     Market × Year  → one line per market across the listing years, under the page's one metric switch.
     Sector × Year  → one line per sector (SPACs their own line), same metric, the selected market.
     Size mix       → each value-at-IPO band's SHARE of the year's IPOs with a value (the table's counts ÷ the column).
   Why lines add something: the matrix gives levels cell by cell; lines show each market's or sector's cycle shape at
   once (2021 peak, 2022–23 trough, recovery) and which ones move together. Money raised and deal counts span ~300× between
   the US and Taiwan, so those two are drawn on a LOG scale (equal steps = equal % changes) — otherwise every market
   but the US and China lies flat on the floor. Medians need 3 IPOs per point (fewer = a gap, never a guess).
   No Heat chip (the matrix's wash already is one) and no 3D (six years is too few to make a surface worth turning).
   Valuation at IPO is left alone: its cells are medians of a handful of IPOs with revenue, too thin for lines.
   Hook-in, zero edits to ipo_hist.js / ipo.js: wraps window.__ipo.P.history (public) and, once app.js has painted
   the returned html (a microtask later), mounts a CVW chip row above each matrix. Every repaint re-mounts it.
   The metric definitions mirror ipo_hist.js metric() (keep in step). Gate: CVW's ship switch. */
(function () {
  'use strict';
  function shipOn() {
    const C = window.CVW;
    if (!C || typeof C.live !== 'function' || typeof C.mount !== 'function' || typeof C.curves !== 'function') return false;
    const v = C.live();
    if (typeof v === 'boolean') return v;           // the ship switch
    return C.PUBLIC_ON === true || /^(127\.0\.0\.1|localhost)$/.test(location.hostname);   // the rule it documents
  }
  if (!shipOn()) return;

  const MIN_N = 3;
  const fin = v => typeof v === 'number' && isFinite(v);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const HM = { usd: '$ raised', n: 'Deals', d1: 'Median day 1', above: '% above offer', vsidx: 'Median vs index', val: 'Median value at IPO', left: 'Money left on the table' };
  const LOG = { usd: 1, n: 1 };

  function K() { return window.__ipo && window.__ipo.K; }
  /* the same figure ipo_hist.js puts in a cell; medians and shares need MIN_N IPOs with the figure */
  function metric(k, rs) {
    const k_ = K(), med = k_.median, sum = k_.sum;
    const vals = f => rs.map(f).filter(fin);
    if (k === 'usd') { const v = vals(j => j.deal); return { v: v.length ? sum(v) : null, n: v.length }; }
    if (k === 'n') return { v: rs.length || null, n: rs.length };
    if (k === 'left') { const v = vals(j => j.left); return { v: v.length ? sum(v) : null, n: v.length }; }
    const v = k === 'd1' ? vals(j => j.d1) : k === 'vsidx' ? vals(j => j.x) : k === 'val' ? vals(j => j.valIpo) : vals(j => j.since);
    if (v.length < MIN_N) return { v: null, n: v.length };
    if (k === 'above') return { v: v.filter(x => x > 0).length / v.length, n: v.length };
    return { v: med(v), n: v.length };
  }
  function fmtM(k, v) {
    const k_ = K();
    if (!fin(v)) return '—';
    return k === 'n' ? k_.num(v, 0) : k === 'd1' || k === 'vsidx' ? k_.sp(v) : k === 'above' ? k_.pc(v) : k_.usd(v);
  }
  const years = () => { const k_ = K(), out = []; for (let y = k_.Y0; y <= Math.max(k_.Y0, k_.curYear()); y++) out.push(y); return out; };
  const yLab = y => (y === K().curYear() ? y + ' YTD' : String(y));
  const base = o => K().gfilter(K().hist().rows, 'j', o);

  function cap(box, html) { const p = document.createElement('p'); p.className = 'ipv-cap'; p.innerHTML = html; box.appendChild(p); }
  function plot(box) { const d = document.createElement('div'); d.className = 'ipv-plot'; box.appendChild(d); return d; }

  /* lines = [{key, name, rows}] → one curve per line over the years, in the metric k */
  function drawLines(box, lines, k, what) {
    const ys = years(), log = !!LOG[k];
    const cells = lines.map(L => ys.map(y => metric(k, L.rows.filter(j => j.y === y))));
    const z = cells.map(r => r.map(m => (!fin(m.v) ? null : log ? (m.v > 0 ? Math.log10(m.v) : null) : m.v)));
    // CVW colours lines along their order, so order by size (most IPOs first): colour then reads as rank, not noise
    const keep = z.map((r, i) => (r.some(fin) ? i : -1)).filter(i => i >= 0).sort((a, b) => lines[b].rows.length - lines[a].rows.length);
    if (!keep.length) { cap(box, `No ${esc(what)} has a ${esc(HM[k])} figure to draw under the market, scope and search in force.`); return null; }
    const L = keep.map(i => lines[i]), Z = keep.map(i => z[i]), C = keep.map(i => cells[i]);
    const signed = k === 'd1' || k === 'vsidx' || k === 'left';
    const grid = {
      x: ys, y: L.map((_, i) => i), z: Z, xLabel: 'Listing year', yLabel: what, zLabel: HM[k] + (log ? ' (log scale)' : ''),
      xFmt: yLab, yFmt: i => (L[i] ? L[i].name : ''), zFmt: v => fmtM(k, log ? Math.pow(10, v) : v),
    };
    const ref = k === 'above' ? [{ axis: 'z', v: 0.5, label: 'half above offer' }] : signed ? [{ axis: 'z', v: 0, label: '0' }] : [];
    const H = CVW.curves(plot(box), grid, {
      height: 260, hTicks: ys, hRange: [ys[0] - 0.12, ys[ys.length - 1] + 0.35], labels: false, lineName: v => (L[v] ? L[v].name : ''), ref,
      tip: d => {
        const i = d.y, iy = ys.indexOf(d.x), m = C[i] && C[i][iy];
        return `<b>${esc(L[i] ? L[i].name : '')}</b> · ${esc(yLab(d.x))}<br>${esc(HM[k])}: <b>${esc(fmtM(k, m ? m.v : null))}</b>` +
          (m && k !== 'n' ? `<br><span style="opacity:.75">n ${m.n}</span>` : '');
      },
    });
    const cy = K().curYear();
    cap(box, `One line per ${esc(what.toLowerCase())}, across the listing year; ${esc(HM[k].replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase()))}` +
      (log ? ` on a <b>log scale</b> — equal steps are equal % changes, so a small ${esc(what.toLowerCase())}'s cycle shows beside the biggest` : '') +
      `. ${cy} is year to date${LOG[k] || k === 'left' ? ', so its point is a part-year total' : ''}.` +
      (k in { d1: 1, vsidx: 1, val: 1, above: 1 } ? ` A median needs ${MIN_N} IPOs with the figure (fewer = a gap).` : '') +
      ` The legend runs from the ${esc(what.toLowerCase())} with the most IPOs to the fewest (the colour follows that order); hover a line for its value and n.`);
    return H;
  }
  function drawMarket(box) {
    const k_ = K(), S = k_.S, R = base({ noMarket: true });
    const lines = k_.CCS.filter(cc => R.some(j => j.cc === cc)).map(cc => ({ key: cc, name: k_.MSHORT[cc] || cc, rows: R.filter(j => j.cc === cc) }));
    return drawLines(box, lines, S.hm, 'Market');
  }
  function drawSector(box) {
    const k_ = K(), S = k_.S, R = base(), skey = j => (j.kind === 'spac' ? 'SPAC' : j.sec);
    const secs = k_.GICS.filter(s => R.some(j => skey(j) === s)).concat(R.some(j => j.kind === 'spac') ? ['SPAC'] : []);
    const lines = secs.map(s => ({ key: s, name: s, rows: R.filter(j => skey(j) === s) }));
    return drawLines(box, lines, S.hm, 'Sector');
  }
  const BANDS = [['under $300M', 0, 3e8], ['$300M–2B', 3e8, 2e9], ['$2–10B', 2e9, 1e10], ['over $10B', 1e10, Infinity]];
  function drawSize(box) {
    const k_ = K(), R = base().filter(j => fin(j.valIpo)), ys = years();
    const per = ys.map(y => R.filter(j => j.y === y));
    const z = BANDS.map(b => per.map(rs => (rs.length >= MIN_N ? rs.filter(j => j.valIpo >= b[1] && j.valIpo < b[2]).length / rs.length : null)));
    const cnt = BANDS.map(b => per.map(rs => rs.filter(j => j.valIpo >= b[1] && j.valIpo < b[2]).length));
    if (!R.length) { cap(box, 'No IPO with a value at IPO under the market, scope and search in force.'); return null; }
    const grid = {
      x: ys, y: BANDS.map((_, i) => i), z, xLabel: 'Listing year', yLabel: 'Value at IPO', zLabel: 'Share of the year\'s IPOs',
      xFmt: yLab, yFmt: i => BANDS[i][0], zFmt: v => k_.pc(v),
    };
    const H = CVW.curves(plot(box), grid, {
      height: 240, hTicks: ys, hRange: [ys[0] - 0.12, ys[ys.length - 1] + 0.35], labels: 'auto', lineName: v => BANDS[v][0], zRange: [0, Math.min(1, Math.max(0, ...[].concat(...z).filter(fin)) * 1.1 || 1)],
      tip: d => { const iy = ys.indexOf(d.x); return `<b>${esc(BANDS[d.y][0])}</b> · ${esc(yLab(d.x))}<br>${esc(k_.pc(d.z))} of ${per[iy].length} valued IPOs (${cnt[d.y][iy]})`; },
    });
    cap(box, `Each line = one value-at-IPO band's share of that year's IPOs with a value (the Table's counts ÷ its column), so a shift in the mix shows even when the number of deals swings. ` +
      `${K().curYear()} is year to date; a year needs ${MIN_N} valued IPOs.`);
    return H;
  }

  const MX = [
    { sec: 'ipo-hmy', id: 'ipo.mxy', draw: drawMarket, tip: 'one line per market across the years' },
    { sec: 'ipo-hsy', id: 'ipo.mxs', draw: drawSector, tip: 'one line per sector across the years' },
    { sec: 'ipo-hsize', id: 'ipo.mxz', draw: drawSize, tip: 'each size band\'s share of the year\'s IPOs' },
  ];
  const LIVE = new Set();
  function enhance() {
    for (const m of [...LIVE]) if (!m.el.isConnected) { try { m.destroy(); } catch (e) { /* gone */ } LIVE.delete(m); }
    if (!K() || !K().S || K().S.page !== 'history') return;
    for (const c of MX) {
      const sec = document.getElementById(c.sec), wrap = sec && sec.querySelector(':scope > .ipo-twrap');
      if (!wrap || sec.querySelector(':scope > .ipv')) continue;
      const host = document.createElement('div'); host.className = 'ipv';
      wrap.insertAdjacentElement('beforebegin', host);
      const sync = k => { wrap.hidden = k !== 'table'; };
      const M = CVW.mount(host, {
        id: c.id, primary: 'table', onChange: sync,
        views: [
          { key: 'table', label: 'Table', tip: 'the matrix: every cell with its n — click a cell for those IPOs', draw: () => null },
          { key: 'curves', label: 'Curves', tip: c.tip, draw: b => c.draw(b) },
        ],
      });
      if (!M) { host.remove(); continue; }
      sync(M.current());
      LIVE.add(M);
    }
  }
  let queued = false;
  function queue() {
    if (queued) return; queued = true;
    const run = () => { queued = false; try { enhance(); } catch (e) { console.error('ipo_views · enhance', e); } };
    if (typeof queueMicrotask === 'function') queueMicrotask(run); else Promise.resolve().then(run);
  }
  function hook() {
    const A = window.__ipo;
    if (!A || !A.P || typeof A.P.history !== 'function') return false;
    if (A.P.history._ipv) return true;
    const orig = A.P.history;
    const w = function () { const out = orig.apply(this, arguments); try { queue(); } catch (e) { /* the page stays as it was */ } return out; };
    w._ipv = orig;
    A.P.history = w;
    return true;
  }
  const CSS = `
.ipv{margin:2px 0 6px;min-width:0}
.ipv .cvw-row{margin:0 0 4px}
.ipv-cap{margin:4px 0 0;font-size:11.5px;line-height:1.45;color:var(--muted)}
.ipv-cap b{color:var(--text)}
.ipv-plot{min-width:0}`;
  function css() {
    if (document.getElementById('ipv-css')) return;
    const s = document.createElement('style'); s.id = 'ipv-css'; s.textContent = CSS; document.head.appendChild(s);
  }
  function boot() {
    css();
    const go = () => {
      if (!hook()) return false;
      try { if (typeof state !== 'undefined' && state.tab === 'ipo' && document.getElementById('ipo-hmy')) enhance(); } catch (e) { /* next paint */ }
      return true;
    };
    if (!go()) window.addEventListener('load', go, { once: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();

  window.IPOVIEWS = { enhance, live: () => LIVE.size };
})();
