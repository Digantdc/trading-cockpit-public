/* company_compare.js — Competitor Analysis, 2026-09-26: the CHARTS sub-tab (linked small
   multiples over the peer set) and the VERDICT drawn as widgets instead of prose.

   Classic script loaded BEFORE company.js (so company.js's first paint already finds these
   functions); it reads CV and the cv* helpers by name at call time (same global scope) and
   computes no number of its own: values come through cvVal / cvDir / cvMedHtml (the Markets
   column renderers), peers are CV.peers, closes are spark.json via cvCloses.

   Charts: one panel per question, each with its own default X/Y and editable axes. A dot
   hovered in any panel lights up in every panel; clicked, it is pinned and keeps its own
   colour everywhere (the two closest competitors are pinned by default). The pin box searches
   the whole Markets universe, so ANY listing can be pinned: one from outside the peer set is a
   "guest" — drawn and lined up like any pin, never counted in a peer median or a rank, and one
   click (+) moves it into the peer set proper. Extreme values sit
   on the axis edge as arrows so they do not squash the rest. The head-to-head table (companies
   as rows, metrics as columns, each value heat-shaded by where it sits in the peer set, score
   columns last) moved to the PEERS tab on 2026-11-28 as the matrix's Summary face
   (cmpH2hTableHtml), under a verdict line + per-group scorecard (cmpScoreHtml — also small on
   the Overview verdict) and with row options shared by every face (cmpH2hOptsHtml); Charts
   keeps one line pointing there.

   Global names: CMP (state), cmp* functions, CMP_* constants. */
'use strict';

const CMP = {
  S: null, P: null, rows: [],   // subject, peer set, [S, ...peers]
  pins: [],                     // pinned symbols (per subject, localStorage): peers or guests
  peerIds: new Set(),           // the peer set's symbols; a pin outside it is a guest
  fx: null, fxOf: null,         // the search index over the Markets universe
  hov: null,                    // symbol under the pointer in any panel
  grp: 'all',                   // group filter
  axes: null,                   // panel id -> {x, y} (localStorage, kept across companies)
  met: null, st: new Map(), bd: new Map(), opt: null,
  ro: null, roW: 0,
};
const CMP_LS_PINS = 'company-pins:', CMP_LS_AXES = 'company-cmp-axes', CMP_LS_GRP = 'company-cmp-grp', CMP_LS_VTXT = 'company-verdict-text';
const CMP_MAXPIN = 5;
const CMP_PIN = ['var(--cmp-p1)', 'var(--cmp-p2)', 'var(--cmp-p3)', 'var(--cmp-p4)', 'var(--cmp-p5)'];
const CMP_GROUPS = [['all', 'All'], ['perf', 'Performance'], ['fund', 'Fundamentals'], ['cap', 'Capital'], ['bonds', 'Credit']];
const CMP_GLAB = { perf: 'Performance', fund: 'Fundamentals', cap: 'Capital', bonds: 'Credit' };
/* multiples and sizes: a log axis when every value is positive and they span 15× or more */
const CMP_LOG = new Set(['ev_s', 'ev_ebitda_now', 'fwd_pe', 'pe', 'peg', 'bd_gs_w', 'bd_gs_10y', 'mcap', 'avg_val20', 'implied_x', 'bd_out', 'pb']);
/* returns and margins print green/red in the verdict rows */
const CMP_SIGNED = new Set(['r_1w', 'r_1m', 'r_3m', 'r_6m', 'r_1y', 'ytd', 'rev_g', 'eps_g', 'roic_spread', 'op_margin', 'ret_val', 'fcf_yield']);
/* word or glyph columns: nothing to plot */
const CMP_SKIP = new Set(['above50', 'mom_bucket', 'fdiv', 'vdict', 'ret_basis']);
const CMP_LAB = {
  r_1w: '1-week return', r_1m: '1-month return', rs_reg_1m: '1-month return vs its own market', r_3m: '3-month return', r_6m: '6-month return', r_1y: '1-year return', ytd: 'YTD return',
  atr_pct: 'ATR % (daily volatility)', mom_score: 'Momentum score', from_52w_high: 'vs 52-week high', rng52w_pos: '52-week range position',
  ret_val: 'Return on capital (ROIC, else ROE)', rev_g: 'Revenue growth', gross_margin: 'Gross margin', op_margin: 'Operating margin',
  ev_s: 'EV / Sales', fwd_pe: 'Forward P/E', pe: 'Current P/E (trailing 12 months)', peg: 'PEG (P/E ÷ 3-year EPS growth)', nd_ebitda: 'Net debt / EBITDA', fcf_yield: 'FCF yield',
  roic_spread: 'ROIC − WACC', ev_ebitda_now: 'EV / EBITDA', req_cagr: 'Growth the price needs (Req g)', hurdle: 'Hurdle (needed − delivered)',
  bd_gs_w: 'Bond spread over govvies (bp)', bd_ytw_w: 'Bond yield to worst', mcap: 'Market cap',
};
const CMP_SHORT = {
  r_1m: '1M', rs_reg_1m: '1M vs market', r_3m: '3M', r_6m: '6M', r_1y: '1Y', atr_pct: 'ATR %', ret_val: 'Return on capital', rev_g: 'Revenue growth',
  gross_margin: 'Gross margin', op_margin: 'Op margin', ev_s: 'EV/Sales', fwd_pe: 'Fwd P/E', peg: 'PEG', nd_ebitda: 'ND/EBITDA',
  roic_spread: 'ROIC−WACC', ev_ebitda_now: 'EV/EBITDA', req_cagr: 'Needed g', bd_gs_w: 'Spread', mom_score: 'Momentum',
};
/* the panels: one question each; q = corner labels for the default axes (t/b = top/bottom,
   l/r = left/right on screen); the good/bad tint comes from each axis's own direction */
const CMP_CHARTS = [
  { id: 'p-rel', g: 'perf', t: 'Price path, rebased to 100', sub: '6 months · every peer faint, pinned in colour', kind: 'line' },
  { id: 'p-trend', g: 'perf', t: 'Trend vs the latest month', sub: 'who is leading, who is fading', x: 'r_6m', y: 'r_1m',
    q: { tr: 'Leading', tl: 'Recovering', br: 'Fading', bl: 'Lagging' } },
  { id: 'p-risk', g: 'perf', t: 'Return vs volatility', sub: 'return per unit of daily swing', x: 'atr_pct', y: 'r_3m',
    q: { tl: 'Strong & steady', tr: 'Strong but jumpy', bl: 'Weak but steady', br: 'Weak & jumpy' } },
  { id: 'f-margin', g: 'fund', t: 'Margin structure', sub: 'the gap between the two = operating costs', x: 'gross_margin', y: 'op_margin',
    q: { tr: 'High-margin model', tl: 'Lean operator', br: 'Heavy opex', bl: 'Thin margins' } },
  { id: 'f-quality', g: 'fund', t: 'Growth vs returns on capital', sub: 'is the growth profitable?', x: 'rev_g', y: 'ret_val',
    q: { tr: 'Compounder', tl: 'Cash cow', br: 'Buying growth', bl: 'Neither' } },
  { id: 'f-price', g: 'fund', t: 'Growth vs price', sub: 'what the market pays per unit of growth', x: 'rev_g', y: 'ev_s',
    q: { br: 'Cheap growth', tr: 'Priced for growth', bl: 'Cheap, slow', tl: 'Pricey, slow' } },
  { id: 'f-bank', g: 'fund', t: 'Price-to-book vs return on equity', sub: 'the bank and insurer read: what is paid for book, against what that book earns', x: 'roe', y: 'pb', only: 'book',
    q: { br: 'High ROE, cheap book', tr: 'Quality priced in', bl: 'Cheap for a reason', tl: 'Paying up for low ROE' } },
  { id: 'c-hurdle', g: 'cap', t: 'Growth needed vs growth delivered', sub: 'above the line = the price needs it to accelerate', x: '_cv_del', y: 'req_cagr',
    zones: { tl: ['Needs acceleration', 'bad'], br: ['Allows a slowdown', 'good'] } },
  { id: 'c-value', g: 'cap', t: 'Value creation vs multiple', sub: 'does it earn its cost of capital, and what is paid for it?', x: 'roic_spread', y: 'ev_ebitda_now',
    q: { br: 'Creates value, cheap', tr: 'Quality at a price', bl: 'Cheap for a reason', tl: 'Pricey, destroys value' } },
  { id: 'c-bank', g: 'cap', t: 'ROE the price implies vs ROE delivered', sub: 'Book lens · above the line = the price needs a higher ROE than the book earns', x: 'vm_roe_act', y: 'vm_roe_impl', only: 'book',
    zones: { tl: ['Needs a higher ROE', 'bad'], br: ['Allows a lower ROE', 'good'] } },
  { id: 'b-rating', g: 'bonds', t: 'Rating vs spread', sub: 'what agencies say vs what bond buyers charge', x: '_cv_notch', y: 'bd_gs_w',
    q: { tr: 'Market doubts the rating', bl: 'Market kinder than agencies', tl: 'Weak credit', br: 'Strong credit' } },
  { id: 'b-gap', g: 'bonds', t: 'Agency rating vs the rating bonds trade at', sub: 'above the line = bond buyers are kinder than the agencies', x: '_cv_notch', y: '_cv_inotch',
    zones: { tl: ['Market kinder', 'good'], br: ['Market harsher', 'bad'] } },
  { id: 'b-lev', g: 'bonds', t: 'Leverage vs spread', sub: 'debt load against the price of that debt', x: 'nd_ebitda', y: 'bd_gs_w',
    q: { bl: 'Low debt, tight', tr: 'Levered, wide', tl: 'Wide for its debt', br: 'Tight for its debt' } },
];
/* pairs where y = x means something: priced as delivered / priced as rated */
const CMP_DIAG = new Set(['_cv_del|req_cagr', 'vm_mult_peer|vm_mult_own', '_cv_notch|_cv_inotch', 'vm_roe_act|vm_roe_impl']);
/* corner labels for the Overview Positioning defaults that no Charts panel shares */
const CMP_PAIR = {
  'rev_g|fwd_pe': { q: { br: 'Cheap growth', tr: 'Priced for growth', bl: 'Cheap, slow', tl: 'Pricey, slow' } },
  'vm_mult_peer|vm_mult_own': { zones: { tl: ['Richer than peers', 'bad'], br: ['Cheaper than peers', 'good'] } },
};
/* the ◇ Models face: each lens prints its implied and delivered sides in its own columns
   (Book: vm_b_impl / vm_b_del, tangible-aware); [x = delivered, y = implied, same unit?] */
const CMP_LENS_COL = { roe_impl: 'vm_b_impl', roe_act: 'vm_b_del' };
function cmpLensPair(S) {
  const L = cvSafe(() => cvLensSel(S), null), def = L && typeof VM_LENS_DEF !== 'undefined' ? VM_LENS_DEF[L] : null;
  if (!def || !def.imp || !def.del) return null;
  const col = n => CMP_LENS_COL[n] || 'vm_' + n;
  return [col(def.del[0]), col(def.imp[0]), def.imp[2] === def.del[2]];
}
const CMP_LENS_ZONES = { zones: { tl: ['Price needs more', 'bad'], br: ['Price allows less', 'good'] } };
/* balance-sheet businesses: P/B against ROE is their chart (bank, insurer, lender routes, or the Book lens) */
const CMP_BOOK = new Set(['bank', 'insurer', 'lender']);
function cmpIsBook(S) { const v = S && cvSafe(() => cvVm(S.symbol), null); return !!v && (CMP_BOOK.has(v.route) || v.lens_auto === 'B'); }
/* head to head (2026-09-29 review): Return on capital (ROIC, else ROE) is out — it fell back to ROE for 18%
   of listings (the same number twice) and ranked 0.94 alike with ROIC − WACC (ROIC counted twice); ROE stays
   (0.83 with ROIC — the leverage gap, and the bank measure). Current P/E sits beside Fwd P/E (0.82 alike;
   2,325 listings have only a trailing P/E) but is shown, not scored, so Fundamentals stays 4 business + 4 price.
   PEG (2026-11-21) sits right after P/E as on Markets, shown and not scored for the same reason: it IS the
   trailing P/E divided by EPS growth, so scoring it would count the earnings multiple a second time. */
const CMP_NOSCORE = new Set(['pe', 'peg']);
/* Fwd P/E basis (2026-10-31): next-twelve-months EPS where TradingView covers most names (the row
   carries fwd_basis '12M'), next-fiscal-year EPS elsewhere. Said once under the head to head when a
   peer set mixes the two, naming the markets on the fiscal-year basis; silent otherwise. */
function cmpFwdBasisNote(rows) {
  const fy = new Map(); let n12 = 0, nfy = 0;
  for (const r of rows || []) {
    if (!r || !(r.fwd_pe > 0)) continue;
    if (r.fwd_basis === '12M') { n12++; continue; }
    nfy++; const k = r.region || r.market || 'Other'; fy.set(k, (fy.get(k) || 0) + 1);
  }
  if (!n12 || !nfy) return '';
  const where = [...fy].sort((a, b) => b[1] - a[1]).map(x => cmpX(x[0])).join(', ');
  return ` <span class="mix">Fwd P/E uses the next 12 months' EPS for ${n12} of these and this fiscal year's EPS for ${nfy} (${where}), where TradingView has few 12-month estimates.</span>`;
}
const CMP_H2H = [
  ['perf', ['r_1m', 'rs_reg_1m', 'r_3m', 'r_6m', 'r_1y', 'mom_score', 'atr_pct']],
  ['fund', ['rev_g', 'gross_margin', 'op_margin', 'roe', 'fcf_yield', 'pe', 'peg', 'fwd_pe', 'pb', 'ev_s']],
  ['cap', ['roic_spread', 'ev_ebitda_now', 'req_cagr', '_cv_del', 'hurdle']],
  ['bonds', ['_cv_notch', 'bd_gs_w', 'nd_ebitda']],
];

/* ═════════════════════════════ shared helpers ═════════════════════════════ */

function cmpTry(fn, where) { try { return fn(); } catch (e) { console.error('Competitor Analysis · ' + where, e); return undefined; } }
function cmpBd(r) {
  if (!r) return r;
  let b = CMP.bd.get(r.symbol);
  if (!b) { b = cvSafe(() => cvBd(r), r) || r; CMP.bd.set(r.symbol, b); }
  return b;
}
/* IQR fence (2×) so one outlier cannot squash the rest; `keep` values always stay inside */
function cmpFence(vals, keep, log) {
  const f = log ? Math.log : (v => v);
  const t = vals.map(f).filter(Number.isFinite).sort((a, b) => a - b);
  if (!t.length) return [0, 1];
  const n = t.length;
  let lo = t[0], hi = t[n - 1];
  if (n >= 6) {
    const q1 = t[Math.floor((n - 1) * 0.25)], q3 = t[Math.ceil((n - 1) * 0.75)], iqr = q3 - q1;
    if (iqr > 0) { lo = Math.max(lo, q1 - 2 * iqr); hi = Math.min(hi, q3 + 2 * iqr); }
  }
  for (const k of keep || []) { const v = f(k); if (Number.isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; } }
  if (!(hi > lo)) { const d = Math.abs(lo) * 0.1 || 1; lo -= d; hi += d; }
  return log ? [Math.exp(lo), Math.exp(hi)] : [lo, hi];
}
function cmpDomain(vals, keep, log, pad = 0.07) {
  const [lo, hi] = cmpFence(vals, keep, log);
  if (log) { const a = Math.log(lo), b = Math.log(hi), p = (b - a) * pad; return [Math.exp(a - p), Math.exp(b + p)]; }
  const p = (hi - lo) * pad;
  return [lo - p, hi + p];
}
function cmpTicks(lo, hi, n, int) {
  const span = hi - lo;
  if (!(span > 0)) return [lo];
  const s0 = span / Math.max(1, n), mag = Math.pow(10, Math.floor(Math.log10(s0))), e = s0 / mag;
  let step = (e >= 7.5 ? 10 : e >= 3.5 ? 5 : e >= 1.5 ? 2 : 1) * mag;
  if (int) step = Math.max(1, Math.round(step));
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}
function cmpLogTicks(lo, hi) {
  let out = [];
  for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) {
    for (const m of [1, 2, 5]) { const v = m * Math.pow(10, e); if (v >= lo && v <= hi) out.push(+v.toPrecision(6)); }
  }
  if (out.length > 7) out = out.filter(v => /^1/.test(String(v)) || /^5/.test(String(v)));
  return out.length >= 2 ? out : [lo, hi];
}
const cmpX = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const cmpColorOf = sym => {
  if (CMP.S && sym === CMP.S.symbol) return 'var(--accent)';
  const i = CMP.pins.indexOf(sym);
  return i >= 0 ? CMP_PIN[i % CMP_PIN.length] : null;
};
/* in the set = the subject or one of its peers; guests (pins from outside) never enter a
   median or a rank, so pinning one cannot move the verdict */
const cmpInSet = sym => !!CMP.S && (sym === CMP.S.symbol || CMP.peerIds.has(sym));
const cmpIsGuest = sym => !!CMP.S && sym !== CMP.S.symbol && !CMP.peerIds.has(sym);
/* rows = subject + peers + the guest pins' own Markets rows; value caches follow the rows */
function cmpSetRows() {
  const idx = cvIndex();
  CMP.peerIds = new Set(CMP.P ? CMP.P.rows.map(r => r.symbol) : []);
  const guests = CMP.pins.filter(cmpIsGuest).map(s => idx && idx.get(s)).filter(Boolean);
  CMP.rows = [CMP.S, ...(CMP.P ? CMP.P.rows : []), ...guests];
  CMP.st = new Map(); CMP.opt = null;
}
const cmpGuestRows = () => CMP.rows.filter(r => cmpIsGuest(r.symbol));

/* ═════════════════════════════ metric catalogue ═════════════════════════════
   Every numeric Markets column of the four faces (the first face that has a key wins) plus
   the derived axes company.js already defines. Rebuilt per render: the face arrays can
   change with the Markets state. */
function cmpMetrics() {
  if (CMP.met) return CMP.met;
  const m = new Map();
  const notch = l => { const k = cvSafe(() => bdRank(l), null); return k === null || k === undefined ? null : 21 - k; };
  const nfmt = v => cvSafe(() => CV_SC_DERIVED._cv_notch.fmt(v), String(v));
  m.set('_cv_del', { key: '_cv_del', g: 'cap', label: 'Growth delivered (Del g)', short: 'Delivered g', dir: 1,
    get: r => cvSafe(() => CV_SC_DERIVED._cv_del.get(r), null), fmt: v => fmtSigned(v, 1) + '%' });
  m.set('_cv_notch', { key: '_cv_notch', g: 'bonds', label: 'Official rating (agencies)', short: 'Official rating', dir: 1, int: true,
    get: r => notch(cmpBd(r).bd_official_l), fmt: nfmt });
  m.set('_cv_inotch', { key: '_cv_inotch', g: 'bonds', label: 'Rating the bonds trade at (implied)', short: 'Implied rating', dir: 1, int: true,
    get: r => notch(cmpBd(r).bd_implied_l), fmt: nfmt });
  const fin = k => r => (cvFin(r[k]) ? r[k] : null), pos = k => r => (cvFin(r[k]) && r[k] > 0 ? r[k] : null);
  m.set('roe', { key: 'roe', g: 'fund', label: 'Return on equity (ROE)', short: 'ROE', dir: 1, get: fin('roe'), fmt: v => fmtNum(v, 1) + '%' });
  m.set('pb', { key: 'pb', g: 'fund', label: 'Price / book', short: 'P/B', dir: -1, get: pos('pb'), fmt: v => fmtNum(v, 2) + '×' });
  m.set('vm_roe_impl', { key: 'vm_roe_impl', g: 'cap', label: 'ROE the price implies (Book lens)', short: 'Implied ROE', dir: -1, get: fin('vm_roe_impl'), fmt: v => fmtNum(v, 1) + '%' });
  m.set('vm_roe_act', { key: 'vm_roe_act', g: 'cap', label: 'ROE delivered (Book lens)', short: 'Delivered ROE', dir: 1, get: fin('vm_roe_act'), fmt: v => fmtNum(v, 1) + '%' });
  for (const f of ['perf', 'fund', 'cap', 'bonds']) {
    for (const c of (cvSafe(() => cvFaceArray(f), []) || [])) {
      if (!c || !c.key || m.has(c.key) || c.key === 'symbol' || c.key === 'name' || CV_RATING.has(c.key) || CMP_SKIP.has(c.key)) continue;
      if (!cvSafe(() => cvStatable(c, f), false)) continue;
      const bd = f === 'bonds';
      m.set(c.key, {
        key: c.key, g: f, col: c, label: CMP_LAB[c.key] || cvPlain(c.label), short: CMP_SHORT[c.key] || cvPlain(c.label),
        dir: cvSafe(() => cvDir(c), 0) || 0,
        get: bd ? (r => cvVal(c, cmpBd(r))) : (r => cvVal(c, r)),
        fmt: v => cvPlain(cvMedHtml(c, v, CMP.S || {})) || String(v),
      });
    }
  }
  CMP.met = m;
  return m;
}
/* values of one metric over subject + peers: {m, vals: Map(sym → v), med (peers only), n} */
function cmpStat(key) {
  if (CMP.st.has(key)) return CMP.st.get(key);
  const m = cmpMetrics().get(key);
  let s = null;
  if (m) {
    const vals = new Map();
    for (const r of CMP.rows) { const v = cvSafe(() => m.get(r), null); if (cvFin(v)) vals.set(r.symbol, v); }
    const pv = CMP.P.rows.filter(r => vals.has(r.symbol)).map(r => vals.get(r.symbol));
    s = { m, vals, med: pv.length ? cvMedian(pv) : null, n: vals.size };
  }
  CMP.st.set(key, s);
  return s;
}
function cmpRank(s, sym) {
  if (!s || !s.m.dir || !s.vals.has(sym) || !cmpInSet(sym)) return null;
  const v = s.vals.get(sym), d = s.m.dir;
  let r = 1, n = 0;
  for (const [k, x] of s.vals) { if (!cmpInSet(k)) continue; n++; if (k !== sym && (d > 0 ? x > v : x < v)) r++; }
  return { rank: r, n };
}
function cmpOptList() {
  if (CMP.opt) return CMP.opt;
  const g = {};
  for (const [k, m] of cmpMetrics()) { const s = cmpStat(k); if (s && s.n >= 3) (g[m.g] = g[m.g] || []).push(m); }
  CMP.opt = g;
  return g;
}
function cmpOptsHtml(cur) {
  const g = cmpOptList();
  let html = ['perf', 'fund', 'cap', 'bonds'].filter(k => g[k]).map(k => `<optgroup label="${CMP_GLAB[k]}">`
    + g[k].map(m => `<option value="${cmpX(m.key)}"${m.key === cur ? ' selected' : ''}>${cmpX(m.label)}</option>`).join('') + '</optgroup>').join('');
  const has = Object.values(g).some(a => a.some(m => m.key === cur));
  const m = cmpMetrics().get(cur);
  if (!has && m) html = `<option value="${cmpX(cur)}" selected>${cmpX(m.label)} (too few values)</option>` + html;
  return html;
}

/* ═════════════════════════════ state: pins, axes, group ═════════════════════════════ */

function cmpLoadPins(S, P) {
  const ids = new Set(P.rows.map(r => r.symbol)), idx = cvIndex();
  let a = null;
  try { a = JSON.parse(cvLsGet(CMP_LS_PINS + S.symbol) || 'null'); } catch (e) { a = null; }
  if (!Array.isArray(a)) a = P.rows.slice(0, 2).map(r => r.symbol);   // default: the two closest competitors
  return a.filter(s => s !== S.symbol && (ids.has(s) || (idx && idx.has(s)))).slice(0, CMP_MAXPIN);
}
function cmpSavePins() { if (CMP.S) cvLsSet(CMP_LS_PINS + CMP.S.symbol, JSON.stringify(CMP.pins)); }
function cmpAxes() {
  if (!CMP.axes) { try { CMP.axes = JSON.parse(cvLsGet(CMP_LS_AXES) || '{}') || {}; } catch (e) { CMP.axes = {}; } }
  return CMP.axes;
}
function cmpAx(c) { const a = cmpAxes()[c.id] || {}; return { x: a.x || c.x, y: a.y || c.y }; }
function cmpIsDefault(c) { const a = cmpAx(c); return a.x === c.x && a.y === c.y; }
function cmpTogglePin(sym) {
  if (!CMP.S || !sym || sym === CMP.S.symbol) return;
  const i = CMP.pins.indexOf(sym);
  if (i >= 0) CMP.pins.splice(i, 1);
  else if (CMP.pins.length < CMP_MAXPIN) CMP.pins.push(sym);
  else return;
  cmpSavePins();
  cmpRepaint();
}

/* ═════════════════════════════ the Charts pane ═════════════════════════════ */

/* the CMP state for one subject + peer set, without painting (2026-11-28 revamp): the Charts pane, the Peers
   matrix (Summary face, scorecard, pins, Pinned only) and the Overview scorecard all read it */
function cmpEnsure(S, P, force) {
  if (!S || !P) return false;
  if (!force && CMP.S === S && CMP.P === P) return true;
  CMP.S = S; CMP.P = P; CMP.rows = [S, ...P.rows];
  CMP.met = null; CMP.opt = null; CMP.st = new Map(); CMP.bd = new Map(); CMP.hov = null;
  CMP.grp = cvLsGet(CMP_LS_GRP) || 'all';
  if (!CMP_GROUPS.some(g => g[0] === CMP.grp)) CMP.grp = 'all';
  CMP.pins = cmpLoadPins(S, P);
  cmpSetRows();
  CMP.book = cmpIsBook(S);
  return true;
}
/* a folded note with the Financials tab's look (and its open state kept across repaints when company_fin.js is loaded) */
function cmpMore(key, label, body) {
  return typeof finMore === 'function' ? finMore(key, label, body)
    : `<details class="cv-more"><summary>${label}</summary><div class="cv-more-b">${body}</div></details>`;
}
function cmpRender(S, P) {
  const el = cvQ('cv-cmp');
  if (!el || !S || !P) return;
  cmpEnsure(S, P, true);
  el.setAttribute('data-cmp-root', '');
  el.innerHTML = cmpTry(cmpShellHtml, 'shell') || '<p class="cv-note">The charts could not be built — the console has the error.</p>';
  cmpObserve(el);
  cmpDrawAll();
}
function cmpRepaint() {
  if (CMP.S) cmpSetRows();                               // a guest pinned or unpinned changes the rows
  const pb = cvQ('cmp-pinbar');
  if (pb) pb.innerHTML = cmpPinbarHtml();
  CMP.hov = null;
  cmpDrawAll();
  if (CMP.pos) cmpTry(CMP.pos, 'positioning');
  cmpPeersRepaint();                                     // the Peers matrix: pin marks, Pinned only, the verdict line's pins
}
/* the Peers matrix is company.js's (cvRepaintTable rebuilds the Peers card: scorecard, chrome and table) */
function cmpPeersRepaint() { if (typeof cvRepaintTable === 'function' && cvQ('cv-peers')) cmpTry(cvRepaintTable, 'peers table'); }
function cmpRedraw() {
  if (CMP.S && cvQ('cv-cmp')) cmpDrawAll();
  if (CMP.pos) cmpTry(CMP.pos, 'positioning');
}
function cmpObserve(el) {
  if (typeof ResizeObserver === 'undefined') return;
  if (CMP.ro) CMP.ro.disconnect();
  CMP.roW = el.clientWidth;
  let raf = 0;
  CMP.ro = new ResizeObserver(() => {
    const w = el.clientWidth;
    if (!w || Math.abs(w - CMP.roW) < 2) return;
    CMP.roW = w;
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => cmpDrawAll());
  });
  CMP.ro.observe(el);
}
function cmpShellHtml() {
  const S = CMP.S, P = CMP.P, N = P.rows.length;
  const filt = CMP_GROUPS.map(([g, lab]) => `<button type="button" class="cmp-chip${CMP.grp === g ? ' on' : ''}" data-cmp-grp="${g}">${lab}</button>`).join('');
  const panels = CMP_CHARTS.map(c => {
    const ax = cmpAx(c), line = c.kind === 'line';
    const hide = CMP.grp !== 'all' && CMP.grp !== c.g;
    return `<figure class="cmp-panel g-${c.g}" data-cmp-id="${c.id}" data-g="${c.g}"${hide ? ' hidden' : ''}>
      <figcaption><span class="cmp-g">${CMP_GLAB[c.g]}</span><b>${cmpX(c.t)}</b>
        <button type="button" class="cmp-reset" data-cmp-reset="${c.id}"${line || cmpIsDefault(c) ? ' hidden' : ''} data-tip="Back to this chart's default axes">↺ default</button>
        ${c.sub ? `<span class="cmp-sub">${cmpX(c.sub)}</span>` : ''}</figcaption>
      ${line ? '' : `<div class="cmp-ax cmp-ay"><span class="a">▲</span><select data-cmp-ax="y" data-cmp-p="${c.id}" aria-label="Y axis">${cmpOptsHtml(ax.y)}</select></div>`}
      <div class="cmp-plot" data-cmp-plot="${c.id}"></div>
      ${line ? '' : `<div class="cmp-ax cmp-axx"><select data-cmp-ax="x" data-cmp-p="${c.id}" aria-label="X axis">${cmpOptsHtml(ax.x)}</select><span class="a">▶</span></div>`}
      <div class="cmp-note" data-cmp-note="${c.id}"></div>
    </figure>`;
  }).join('');
  return `<div class="cmp-head">
      <h3>Charts <span class="muted">— ${cmpX(dispSym(S.symbol))} against ${N} peer${N === 1 ? '' : 's'} (${cmpX(cvCutLabel(P.cut))}${P.size ? ', similar size' : ''}) · change the set on the Peers tab</span></h3>
      <div class="cmp-filter" role="group" aria-label="Chart groups">${filt}</div>
    </div>
    <div class="cmp-pinbar" id="cmp-pinbar">${cmpPinbarHtml()}</div>
    <div class="cmp-grid cmp-tipbox" id="cmp-grid">${panels}<div class="cmp-tip" hidden></div></div>
    <p class="cmp-na" id="cmp-na" hidden></p>
    <p class="cmp-h2hlink"><a data-cvsec="peers" data-cvface-to="sum" data-tip="The head-to-head table moved to the Peers tab (2026-11-28): every metric, the scores, country medians and pins, in one matrix with the Markets faces">Full peer table on Peers →</a></p>
    <div class="cmp-foot">${cmpMore('cmp-foot', 'How to read the charts', '<p>Shaded corners: green = better than the peer median on both axes, red = worse on both (each axis in its own direction — lower is better for multiples, volatility, leverage and spreads). Dashed lines = peer medians. ▸ arrows = values beyond the axis, kept on the edge so one outlier does not squash the rest (hover for the true value). Axes you pick are remembered in this browser.</p>')}</div>`;
}
function cmpPinbarHtml() {
  const S = CMP.S, idx = cvIndex();
  const name = s => { const r = idx && idx.get(s); return (r && r.name) || s; };
  const chip = (sym, color, pinned) => {
    const g = pinned && cmpIsGuest(sym);
    return `<span class="cmp-pin${pinned ? '' : ' me'}${g ? ' guest' : ''}" data-s="${cmpX(sym)}" style="--c:${color}"><i></i>`
      + (pinned ? `<a data-cvgo="${cmpX(sym)}" data-tip="${cmpX(name(sym) + (g ? ' — outside the peer set: compared here, never in a peer median or rank' : '') + ' · open its own Competitor Analysis')}">${cmpX(dispSym(sym))}</a>`
        + (g ? `<button type="button" class="gx" data-cmp-addpeer="${cmpX(sym)}" aria-label="Add ${cmpX(dispSym(sym))} to the peer set" data-tip="Add to the peer set — it then counts in the medians and ranks">+</button>` : '')
        + `<button type="button" data-cmp-unpin="${cmpX(sym)}" aria-label="Unpin ${cmpX(dispSym(sym))}">✕</button>`
        : `<b data-tip="${cmpX(name(sym) + ' — this company')}">${cmpX(dispSym(sym))}</b>`) + '</span>';
  };
  const full = CMP.pins.length >= CMP_MAXPIN;
  const add = `<span class="cmp-find"><input type="text" class="cmp-add" data-cmp-find role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="cmp-sugg" `
    + `aria-label="Compare any company" autocomplete="off" spellcheck="false" placeholder="${full ? `${CMP_MAXPIN} pinned — unpin one to add` : '+ compare any company…'}"${full ? ' disabled' : ''}>`
    + '<span class="cmp-sugg" id="cmp-sugg" role="listbox" hidden></span></span>';
  const nU = idx ? idx.size : 0;
  return `<span class="lab">Compare</span>${chip(S.symbol, 'var(--accent)', false)}${CMP.pins.map((s, i) => chip(s, CMP_PIN[i], true)).join('')}${add}`
    + (CMP.pins.length ? '<button type="button" class="cmp-clear" data-cmp-clear>clear pins</button>' : '')
    + `<span class="cmp-hint">type any ticker or name${nU ? ` (${fmtInt(nU)} listings)` : ''} · dashed = outside the peer set, never in medians · click a dot to pin or unpin (up to ${CMP_MAXPIN})</span>`;
}
function cmpApplyGrp() {
  const root = cvQ('cv-cmp');
  if (!root) return;
  root.querySelectorAll('[data-cmp-grp]').forEach(b => b.classList.toggle('on', b.dataset.cmpGrp === CMP.grp));
  root.querySelectorAll('.cmp-panel').forEach(p => { p.hidden = CMP.grp !== 'all' && CMP.grp !== p.dataset.g; });
  cmpDrawAll();
}
/* companies with both values on a panel's axes (a bank has no gross margin, EV/Sales or DCF) */
function cmpPairCount(c) {
  if (c.kind === 'line') return 99;
  const a = cmpAx(c), sx = cmpStat(a.x), sy = cmpStat(a.y);
  if (!sx || !sy) return 0;
  let n = 0;
  for (const k of sx.vals.keys()) if (sy.vals.has(k)) n++;
  return n;
}
function cmpDrawAll() {
  const root = cvQ('cv-cmp');
  if (!root || !CMP.S) return;
  const na = [];
  for (const c of CMP_CHARTS) {                           // panels with nothing to plot for this set fold away
    const fig = root.querySelector(`.cmp-panel[data-cmp-id="${c.id}"]`);
    if (!fig) continue;
    const skip = c.only === 'book' && !CMP.book;          // bank panels only for balance-sheet businesses
    fig.classList.toggle('cmp-off', skip);
    const off = !skip && cmpPairCount(c) < 2;
    fig.classList.toggle('cmp-na', off);
    if (off && !fig.hidden) na.push(c.t);
  }
  const nl = root.querySelector('#cmp-na');
  if (nl) { nl.hidden = !na.length; nl.textContent = na.length ? `Not drawn — no data for this peer set: ${na.join(' · ')}` : ''; }
  if (!root.clientWidth) return;                          // pane hidden: the observer redraws when it shows
  cmpTry(cmpH2hStick, 'head to head columns');
  cmpTip(null);
  for (const c of CMP_CHARTS) {
    const fig = root.querySelector(`.cmp-panel[data-cmp-id="${c.id}"]`);
    if (!fig || fig.hidden || fig.classList.contains('cmp-na') || fig.classList.contains('cmp-off')) continue;
    const plot = fig.querySelector('.cmp-plot'), note = fig.querySelector('.cmp-note');
    cmpTry(() => (c.kind === 'line' ? cmpLine(plot, c, note) : cmpScatter(plot, c, note)), 'panel ' + c.id);
  }
  if (CMP.hov) { const h = CMP.hov; CMP.hov = null; cmpSetHov(h); }
}

/* ---- scatter panel ---- */
function cmpEmpty(W, H, msg) {
  return `<svg class="cmp-svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><text x="${W / 2}" y="${H / 2}" class="cmp-empty" text-anchor="middle">${cmpX(msg)}</text></svg>`;
}
function cmpScatter(plot, c, noteEl) {
  const ax = cmpAx(c), dflt = cmpIsDefault(c);
  cmpScatterCore(plot, { sx: cmpStat(ax.x), sy: cmpStat(ax.y), preset: dflt ? c : null, diag: CMP_DIAG.has(ax.x + '|' + ax.y), H: 250 }, noteEl);
}
/* o = {sx, sy (stats: {m, vals, med, n}), preset ({q} or {zones}: corner labels), diag, H} */
function cmpScatterCore(plot, o, noteEl) {
  const W = plot.clientWidth, H = o.H || 250;
  if (!W) return;
  cmpWire(plot);
  plot._kind = 'sc'; plot._pts = [];
  const sx = o.sx, sy = o.sy, S = CMP.S;
  if (!sx || !sy) { plot.innerHTML = cmpEmpty(W, H, 'metric not available'); if (noteEl) noteEl.textContent = ''; return; }
  const mx = sx.m, my = sy.m;
  const pts = [];
  for (const r of CMP.rows) {
    if (!sx.vals.has(r.symbol) || !sy.vals.has(r.symbol)) continue;
    pts.push({ sym: r.symbol, name: r.name || '', x: sx.vals.get(r.symbol), y: sy.vals.get(r.symbol), self: r.symbol === S.symbol, pin: CMP.pins.indexOf(r.symbol) });
  }
  const notes = [];
  if (!pts.some(p => p.self)) notes.push(`${dispSym(S.symbol)} not plotted: no ${!sx.vals.has(S.symbol) ? mx.short : my.short}`);
  const miss = CMP.P.rows.filter(r => !sx.vals.has(r.symbol) || !sy.vals.has(r.symbol)).length;
  if (miss > 0) notes.push(`${miss} of ${CMP.P.rows.length} peers lack a value`);
  const gone = cmpGuestRows().filter(r => !sx.vals.has(r.symbol) || !sy.vals.has(r.symbol)).map(r => dispSym(r.symbol));
  if (gone.length) notes.push(`${gone.join(', ')} not plotted: no value`);
  if (pts.length < 2) {
    plot.innerHTML = cmpEmpty(W, H, pts.length ? 'only one company has both values' : `no company here has both ${mx.short} and ${my.short}`);
    if (noteEl) noteEl.textContent = notes.join(' · ');
    return;
  }
  const xs = pts.map(p => p.x), ys = pts.map(p => p.y);
  const keep = pts.filter(p => p.self || p.pin >= 0);
  const spanOK = a => { const lo = Math.min(...a), hi = Math.max(...a); return lo > 0 && hi / lo >= 15; };
  const diag = !!o.diag;
  const logX = !diag && CMP_LOG.has(mx.key) && spanOK(xs), logY = !diag && CMP_LOG.has(my.key) && spanOK(ys);
  let dx, dy;
  if (diag) { dx = dy = cmpDomain([...xs, ...ys], [...keep.map(p => p.x), ...keep.map(p => p.y)], false); }
  else { dx = cmpDomain(xs, keep.map(p => p.x), logX); dy = cmpDomain(ys, keep.map(p => p.y), logY, 0.09); }
  const P = { l: 50, r: 12, t: 8, b: 22 };
  const sc = (d, log, r0, r1) => {
    if (log) { const a = Math.log(d[0]), b = Math.log(d[1]); return v => r0 + (Math.log(v) - a) / (b - a) * (r1 - r0); }
    return v => r0 + (v - d[0]) / (d[1] - d[0]) * (r1 - r0);
  };
  const X = sc(dx, logX, P.l, W - P.r), Y = sc(dy, logY, H - P.b, P.t);
  const L = P.l, R = W - P.r, T = P.t, B = H - P.b;
  let g = '';
  /* regions: quadrant tint at the peer medians, or the two sides of the diagonal */
  const mxv = sx.med, myv = sy.med;
  const inX = v => v !== null && v > dx[0] && v < dx[1], inY = v => v !== null && v > dy[0] && v < dy[1];
  const corners = { tl: [L + 6, T + 12, 'start'], tr: [R - 6, T + 12, 'end'], bl: [L + 6, B - 6, 'start'], br: [R - 6, B - 6, 'end'] };
  const capBoxes = [];
  const corner = (k, s, cls) => {
    const [x, y, a] = corners[k], w = s.length * 5.6 + 4;
    g += `<text x="${x}" y="${y}" text-anchor="${a}" class="cmp-ql ${cls}">${cmpX(s.toUpperCase())}</text>`;
    const x0 = a === 'start' ? x : x - w;
    capBoxes.push({ x0, x1: x0 + w, y0: y - 10, y1: y + 3 });
  };
  if (diag) {
    const z = o.preset && o.preset.zones ? o.preset.zones : null, up = z ? z.tl[1] : null;
    if (up) g += `<path d="M${L} ${T}L${L} ${B}L${R} ${T}Z" class="${up === 'good' ? 'cmp-qg' : 'cmp-qb'}"/><path d="M${R} ${B}L${L} ${B}L${R} ${T}Z" class="${up === 'good' ? 'cmp-qb' : 'cmp-qg'}"/>`;
    g += `<line x1="${L}" y1="${B}" x2="${R}" y2="${T}" class="cmp-diag"/>`;
    if (z) { corner('tl', z.tl[0], z.tl[1]); corner('br', z.br[0], z.br[1]); }
  } else if (inX(mxv) && inY(myv)) {
    const qx = X(mxv), qy = Y(myv), gx = mx.dir, gy = my.dir;
    const good = gx && gy ? (gy > 0 ? 't' : 'b') + (gx > 0 ? 'r' : 'l') : null;
    const bad = good ? (good[0] === 't' ? 'b' : 't') + (good[1] === 'r' ? 'l' : 'r') : null;
    const rect = (k, cls) => {
      const x0 = k[1] === 'l' ? L : qx, x1 = k[1] === 'l' ? qx : R, y0 = k[0] === 't' ? T : qy, y1 = k[0] === 't' ? qy : B;
      g += `<rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${Math.max(0, x1 - x0).toFixed(1)}" height="${Math.max(0, y1 - y0).toFixed(1)}" class="${cls}"/>`;
    };
    if (good) { rect(good, 'cmp-qg'); rect(bad, 'cmp-qb'); }
    const q = o.preset && o.preset.q ? o.preset.q : (good ? { [good]: 'better on both', [bad]: 'worse on both' } : null);
    if (q) for (const k of ['tl', 'tr', 'bl', 'br']) if (q[k]) corner(k, q[k], k === good ? 'good' : k === bad ? 'bad' : 'flat');
  }
  /* grid + ticks */
  const yt = logY ? cmpLogTicks(dy[0], dy[1]) : cmpTicks(dy[0], dy[1], 5, my.int);
  for (const t of yt) {
    if (t < dy[0] || t > dy[1]) continue;
    g += `<line x1="${L}" x2="${R}" y1="${Y(t).toFixed(1)}" y2="${Y(t).toFixed(1)}" class="cmp-grid"/><text x="${L - 6}" y="${(Y(t) + 3).toFixed(1)}" class="cmp-tick" text-anchor="end">${cmpX(my.fmt(t))}</text>`;
  }
  const xn = Math.max(3, Math.min(7, Math.floor((R - L) / 64)));
  const xt = logX ? cmpLogTicks(dx[0], dx[1]) : cmpTicks(dx[0], dx[1], xn, mx.int);
  for (const t of xt) {
    if (t < dx[0] || t > dx[1]) continue;
    g += `<line x1="${X(t).toFixed(1)}" x2="${X(t).toFixed(1)}" y1="${T}" y2="${B}" class="cmp-grid v"/><text x="${X(t).toFixed(1)}" y="${H - 7}" class="cmp-tick" text-anchor="middle">${cmpX(mx.fmt(t))}</text>`;
  }
  if (!logY && dy[0] < 0 && dy[1] > 0) g += `<line x1="${L}" x2="${R}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" class="cmp-zero"/>`;
  if (!logX && dx[0] < 0 && dx[1] > 0) g += `<line x1="${X(0).toFixed(1)}" x2="${X(0).toFixed(1)}" y1="${T}" y2="${B}" class="cmp-zero"/>`;
  if (inX(mxv)) g += `<line x1="${X(mxv).toFixed(1)}" x2="${X(mxv).toFixed(1)}" y1="${T}" y2="${B}" class="cmp-med"/>`;
  if (inY(myv)) g += `<line x1="${L}" x2="${R}" y1="${Y(myv).toFixed(1)}" y2="${Y(myv).toFixed(1)}" class="cmp-med"/>`;
  g += `<rect x="${L}" y="${T}" width="${R - L}" height="${B - T}" class="cmp-frame"/>`;
  /* points: clamped to the frame, with an arrow when beyond it */
  let clipped = 0;
  for (const p of pts) {
    const cx = Math.max(dx[0], Math.min(dx[1], p.x)), cy = Math.max(dy[0], Math.min(dy[1], p.y));
    p.px = X(cx); p.py = Y(cy);
    p.clip = (p.x > dx[1] ? 'r' : p.x < dx[0] ? 'l' : '') + (p.y > dy[1] ? 't' : p.y < dy[0] ? 'b' : '');
    if (p.clip) clipped++;
    p.r = p.self ? 6 : p.pin >= 0 ? 5.2 : 4;
  }
  if (clipped) notes.push(`${clipped} beyond the axis (▸ on the edge)`);
  const order = [...pts.filter(p => !p.self && p.pin < 0), ...pts.filter(p => p.pin >= 0), ...pts.filter(p => p.self)];
  for (const p of order) {
    const col = cmpColorOf(p.sym), cls = p.self ? 'me' : p.pin >= 0 ? 'pin' : 'peer';
    const st = col ? ` style="--c:${col}"` : '';
    if (p.clip) {
      const d = p.clip.includes('r') ? [1, 0] : p.clip.includes('l') ? [-1, 0] : p.clip.includes('t') ? [0, -1] : [0, 1];
      const s = p.r + 1.5, x = p.px, y = p.py;
      const tri = d[0] ? `M${x + d[0] * s} ${y}L${x - d[0] * s * 0.6} ${y - s * 0.8}L${x - d[0] * s * 0.6} ${y + s * 0.8}Z`
        : `M${x} ${y + d[1] * s}L${x - s * 0.8} ${y - d[1] * s * 0.6}L${x + s * 0.8} ${y - d[1] * s * 0.6}Z`;
      g += `<path d="${tri}" class="cmp-dot ${cls}" data-s="${cmpX(p.sym)}"${st}/>`;
    } else {
      g += `<circle cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="${p.r}" class="cmp-dot ${cls}" data-s="${cmpX(p.sym)}"${st}/>`;
    }
  }
  /* labels: greedy — right, left, above, below; the subject and the pinned first; skip on collision */
  const placed = [...capBoxes, ...pts.map(p => ({ x0: p.px - p.r - 1, x1: p.px + p.r + 1, y0: p.py - p.r - 1, y1: p.py + p.r + 1 }))];
  const hit = b => placed.some(q => b.x0 < q.x1 && b.x1 > q.x0 && b.y0 < q.y1 && b.y1 > q.y0);
  const labelAll = pts.length <= 32;
  for (const p of [...pts.filter(q => q.self), ...pts.filter(q => q.pin >= 0), ...pts.filter(q => !q.self && q.pin < 0)]) {
    if (!labelAll && !p.self && p.pin < 0) continue;
    const s = dispSym(p.sym), strong = p.self || p.pin >= 0;
    const w = s.length * (strong ? 6.4 : 5.6) + 2, h = 10, r = p.r + 3;
    let done = false;
    for (const [x, y, a] of [[p.px + r, p.py + 3.5, 'start'], [p.px - r, p.py + 3.5, 'end'], [p.px, p.py - r - 1, 'middle'], [p.px, p.py + r + 8, 'middle']]) {
      const bx = a === 'start' ? x : a === 'end' ? x - w : x - w / 2, b = { x0: bx, x1: bx + w, y0: y - h + 2, y1: y + 2 };
      if (b.x0 < L - 2 || b.x1 > W - 1 || b.y0 < 0 || b.y1 > B + 1 || hit(b)) continue;
      g += `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${a}" class="cmp-lab ${p.self ? 'me' : p.pin >= 0 ? 'pin' : 'peer'}" data-s="${cmpX(p.sym)}"${strong ? ` style="--c:${cmpColorOf(p.sym)}"` : ''}>${cmpX(s)}</text>`;
      placed.push(b); done = true; break;
    }
    if (!done && strong) g += `<text x="${(p.px + r).toFixed(1)}" y="${(p.py + 3.5).toFixed(1)}" class="cmp-lab ${p.self ? 'me' : 'pin'}" data-s="${cmpX(p.sym)}" style="--c:${cmpColorOf(p.sym)}">${cmpX(s)}</text>`;
  }
  plot.innerHTML = `<svg class="cmp-svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${cmpX(my.label + ' against ' + mx.label)}">${g}</svg>`;
  plot._pts = pts; plot._ax = { sx, sy, mx, my, diag };
  if (noteEl) noteEl.textContent = notes.join(' · ');
}
function cmpTipScatter(plot, p) {
  const { sx, sy, mx, my, diag } = plot._ax;
  const rk = (s, sym) => { const r = cmpRank(s, sym); return r ? ` <em>rank ${r.rank}/${r.n}</em>` : ''; };
  const med = (s, m) => s.med === null ? '' : ` <em>med ${cmpX(m.fmt(s.med))}</em>`;
  const role = p.self ? 'this company' : p.pin >= 0 ? (cmpIsGuest(p.sym) ? 'outside the peer set · not in the medians · click to unpin' : 'pinned · click to unpin') : 'click to pin';
  const gap = diag ? `<div class="r"><span>needed − delivered</span><span>${fmtSigned(p.y - p.x, 1)}pp</span></div>` : '';
  const nm = p.name && p.name !== p.sym && p.name !== dispSym(p.sym) ? p.name : '';
  const pr = cmpProf(p.sym), one = pr && pr.one && pr.conf !== 'l' ? `<div class="o">${cmpX(pr.one)}</div>` : '';
  return `<b style="--c:${cmpColorOf(p.sym) || 'var(--muted)'}"><i></i>${cmpX(dispSym(p.sym))} <span>${cmpX(nm)}</span></b>`
    + `<div class="r"><span>${cmpX(my.short)}</span><span>${cmpX(my.fmt(p.y))}${rk(sy, p.sym)}${med(sy, my)}</span></div>`
    + `<div class="r"><span>${cmpX(mx.short)}</span><span>${cmpX(mx.fmt(p.x))}${rk(sx, p.sym)}${med(sx, mx)}</span></div>`
    + gap + one + `<div class="h">${role}</div>`;
}

/* ---- the Overview Positioning chart: company.js keeps its Face / X / Y selects and hands the
   chosen options (cvScOptions: {key, label, get, fmt}) and the face-stamped rows here ---- */
function cmpOptStat(o, cols, rows) {
  const col = (cols || []).find(c => c.key === o.key);
  const dir = col ? (cvSafe(() => cvDir(col), 0) || 0) : ({ _cv_del: 1, _cv_notch: 1, roe: 1, pb: -1, vm_roe_act: 1, vm_roe_impl: -1 }[o.key] || 0);
  const m = { key: o.key, label: cvPlain(o.label), short: cvPlain(o.label), dir, int: o.key === '_cv_notch', fmt: v => cvPlain(o.fmt(v)) || String(v) };
  const vals = new Map();
  for (const r of rows) { const v = cvSafe(() => o.get(r), null); if (cvFin(v)) vals.set(r.symbol, v); }
  const pv = rows.filter(r => r.symbol !== CMP.S.symbol && !cmpIsGuest(r.symbol) && vals.has(r.symbol)).map(r => vals.get(r.symbol));
  return { m, vals, med: pv.length ? cvMedian(pv) : null, n: vals.size };
}
function cmpPosKeyHtml() {
  const S = CMP.S, dot = (sym, col, lab) => `<span class="k" data-s="${cmpX(sym)}" style="--c:${col}"><i></i>${lab}</span>`;
  return dot(S.symbol, 'var(--accent)', `${cmpX(dispSym(S.symbol))} <em>this company</em>`)
    + CMP.pins.map((s, i) => dot(s, CMP_PIN[i], cmpX(dispSym(s)))).join('')
    + '<span class="k peer"><i></i>peers</span><span class="k med"><i></i>peer median</span>'
    + `<span class="h">click a dot to pin it · <a data-cvsec="charts">manage pins on Charts →</a></span>`;
}
function cmpPositioning(box, d) {
  if (!box || !d || !d.S || !d.ox || !d.oy) return;
  if (!CMP.S || CMP.S.symbol !== d.S.symbol || !CMP.P) {   // the Charts tab normally sets these first
    CMP.S = d.S; CMP.P = CV.peers;
    CMP.pins = CV.peers ? cmpLoadPins(d.S, CV.peers) : [];
    cmpSetRows();
  }
  const sec = box.closest('section');
  if (sec) {
    sec.setAttribute('data-cmp-root', '');
    sec.classList.add('cmp-tipbox');
    if (!sec.querySelector(':scope > .cmp-tip')) sec.insertAdjacentHTML('beforeend', '<div class="cmp-tip" hidden></div>');
  }
  if (!box.querySelector(':scope > .cmp-plot')) box.innerHTML = '<div class="cmp-plot cmp-pos"></div><div class="cmp-note"></div><div class="cmp-poskey"></div>';
  const plot = box.querySelector('.cmp-plot'), note = box.querySelector('.cmp-note'), key = box.querySelector('.cmp-poskey');
  const pair = d.ox.key + '|' + d.oy.key;
  let diag = CMP_DIAG.has(pair), preset = CMP_PAIR[pair] || CMP_CHARTS.find(c => c.x === d.ox.key && c.y === d.oy.key) || null;
  const lp = d.face === 'val' ? cmpLensPair(d.S) : null;
  if (lp && pair === lp[0] + '|' + lp[1] && !CMP_PAIR[pair]) {   // a y = x line only where the lens prices both sides in one unit
    diag = lp[2];
    preset = diag ? CMP_LENS_ZONES : null;
  }
  const rows = d.rows.concat(cmpGuestRows());
  const sx = cmpOptStat(d.ox, d.cols, rows), sy = cmpOptStat(d.oy, d.cols, rows);
  const draw = () => {
    if (!box.isConnected) { if (CMP.pos === draw) CMP.pos = null; return; }
    cmpScatterCore(plot, { sx, sy, preset, diag, H: 280 }, note);
    key.innerHTML = cmpPosKeyHtml();
  };
  CMP.pos = draw;
  draw();
  if (typeof ResizeObserver !== 'undefined') {
    if (CMP.roPos) CMP.roPos.disconnect();
    let w0 = box.clientWidth, raf = 0;
    CMP.roPos = new ResizeObserver(() => {
      const w = box.clientWidth;
      if (!w || Math.abs(w - w0) < 2) return;
      w0 = w; cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => { if (CMP.pos) cmpTry(CMP.pos, 'positioning'); });
    });
    CMP.roPos.observe(box);
  }
}

/* ---- rebased price lines (spark.json closes, the same file the Overview chart reads) ---- */
function cmpLine(plot, c, noteEl) {
  const W = plot.clientWidth, H = 250;
  if (!W) return;
  cmpWire(plot);
  plot._kind = 'line'; plot._pts = [];
  const sp = cvSpark();
  if (!sp || !Array.isArray(sp.dates) || sp.dates.length < 5) { plot.innerHTML = cmpEmpty(W, H, 'closes not loaded'); return; }
  const dates = sp.dates, n = dates.length, S = CMP.S;
  const series = [];
  for (const r of CMP.rows) {
    const a = sp.series && sp.series[r.symbol];
    if (!Array.isArray(a)) continue;
    let base = null, i0 = -1;
    const ys = new Array(n).fill(null);
    for (let i = 0; i < n && i < a.length; i++) {
      const v = a[i];
      if (!cvFin(v) || v <= 0) continue;
      if (base === null) { base = v; i0 = i; }
      ys[i] = v / base * 100;
    }
    if (base !== null) series.push({ sym: r.symbol, name: r.name || '', ys, i0, self: r.symbol === S.symbol, pin: CMP.pins.indexOf(r.symbol) });
  }
  const peersS = series.filter(s => !s.self && !cmpIsGuest(s.sym));
  const med = new Array(n).fill(null);
  for (let i = 0; i < n; i++) { const v = peersS.map(s => s.ys[i]).filter(cvFin); if (v.length >= 2) med[i] = cvMedian(v); }
  if (!series.length) { plot.innerHTML = cmpEmpty(W, H, 'no closes on file for this set'); return; }
  const keep = [], other = [];
  for (const s of series) for (const v of s.ys) if (cvFin(v)) (s.self || s.pin >= 0 ? keep : other).push(v);
  for (const v of med) if (cvFin(v)) keep.push(v);
  const [lo, hi] = cmpDomain(other.concat(keep), keep, false, 0.05);
  const P = { l: 40, r: 78, t: 8, b: 22 }, L = P.l, R = W - P.r, T = P.t, B = H - P.b;
  const X = i => L + i / (n - 1) * (R - L), Y = v => B - (v - lo) / (hi - lo) * (B - T);
  const path = ys => { let d = '', pen = false; for (let i = 0; i < n; i++) { const v = ys[i]; if (!cvFin(v)) { pen = false; continue; } d += (pen ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(v).toFixed(1); pen = true; } return d; };
  const cid = 'cmpclip-' + c.id;
  let g = `<defs><clipPath id="${cid}"><rect x="${L}" y="${T - 2}" width="${R - L + 2}" height="${B - T + 4}"/></clipPath></defs>`;
  for (const t of cmpTicks(lo, hi, 5)) {
    if (t < lo || t > hi) continue;
    g += `<line x1="${L}" x2="${R}" y1="${Y(t).toFixed(1)}" y2="${Y(t).toFixed(1)}" class="cmp-grid${t === 100 ? ' base' : ''}"/><text x="${L - 6}" y="${(Y(t) + 3).toFixed(1)}" class="cmp-tick" text-anchor="end">${t}</text>`;
  }
  let lastM = '', lastX = -99;
  for (let i = 0; i < n; i++) {
    const m = String(dates[i]).slice(0, 7);
    if (m === lastM) continue;
    lastM = m;
    if (i === 0 || X(i) - lastX < 42) continue;
    lastX = X(i);
    const lab = new Date(dates[i] + 'T00:00:00Z').toLocaleDateString('en-US', { month: 'short', timeZone: 'UTC' });
    g += `<line x1="${X(i).toFixed(1)}" x2="${X(i).toFixed(1)}" y1="${T}" y2="${B}" class="cmp-grid v"/><text x="${X(i).toFixed(1)}" y="${H - 7}" class="cmp-tick" text-anchor="middle">${lab}</text>`;
  }
  g += `<rect x="${L}" y="${T}" width="${R - L}" height="${B - T}" class="cmp-frame"/><g clip-path="url(#${cid})">`;
  for (const s of series.filter(s => !s.self && s.pin < 0)) g += `<path d="${path(s.ys)}" class="cmp-ln peer" data-s="${cmpX(s.sym)}"/>`;
  g += `<path d="${path(med)}" class="cmp-ln med"/>`;
  for (const s of series.filter(s => s.pin >= 0)) g += `<path d="${path(s.ys)}" class="cmp-ln pin" data-s="${cmpX(s.sym)}" style="--c:${cmpColorOf(s.sym)}"/>`;
  for (const s of series.filter(s => s.self)) g += `<path d="${path(s.ys)}" class="cmp-ln me" data-s="${cmpX(s.sym)}" style="--c:var(--accent)"/>`;
  g += '</g>';
  /* end labels for the subject, the pinned and the median, pushed apart */
  const lastOf = ys => { for (let i = n - 1; i >= 0; i--) if (cvFin(ys[i])) return [i, ys[i]]; return null; };
  const ends = [];
  for (const s of [...series.filter(s => s.self), ...series.filter(s => s.pin >= 0)]) { const e = lastOf(s.ys); if (e) ends.push({ sym: s.sym, lab: dispSym(s.sym), v: e[1], y: Y(Math.max(lo, Math.min(hi, e[1]))), col: cmpColorOf(s.sym) }); }
  const em = lastOf(med);
  if (em) ends.push({ sym: null, lab: 'median', v: em[1], y: Y(Math.max(lo, Math.min(hi, em[1]))), col: 'var(--muted)' });
  ends.sort((a, b) => a.y - b.y);
  for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 11) ends[i].y = ends[i - 1].y + 11;
  const over = ends.length ? ends[ends.length - 1].y - (B + 2) : 0;
  if (over > 0) for (const e of ends) e.y -= over;
  for (const e of ends) {
    g += `<text x="${R + 5}" y="${(e.y + 3.5).toFixed(1)}" class="cmp-end${e.sym ? '' : ' med'}"${e.sym ? ` data-s="${cmpX(e.sym)}"` : ''} style="--c:${e.col}">${cmpX(e.lab)} ${fmtSigned(e.v - 100, 0)}%</text>`;
  }
  g += `<line class="cmp-xh" x1="0" x2="0" y1="${T}" y2="${B}" style="display:none"/>`;
  plot.innerHTML = `<svg class="cmp-svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Price rebased to 100, subject against peers">${g}</svg>`;
  plot._line = { series, med, X, Y, dates, n, L, R };
  const late = series.filter(s => s.i0 > 0).length;
  if (noteEl) noteEl.textContent = [`since ${dates[0]} · right edge = % change over the window`, late ? `${late} rebased from their first close in the window` : ''].filter(Boolean).join(' · ');
}
function cmpTipLine(plot, hit) {
  const Ld = plot._line, i = hit.idx, S = CMP.S;
  const v = ys => cvFin(ys[i]) ? fmtSigned(ys[i] - 100, 1) + '%' : '—';
  const row = (s, lab, col) => `<div class="r"><span><i style="--c:${col}"></i>${cmpX(lab)}</span><span>${v(s.ys)}</span></div>`;
  let h = `<b>${cmpX(Ld.dates[i])} <span>change since ${cmpX(Ld.dates[0])}</span></b>`;
  const me = Ld.series.find(s => s.self);
  if (me) h += row(me, dispSym(S.symbol), 'var(--accent)');
  for (const s of Ld.series.filter(s => s.pin >= 0)) h += row(s, dispSym(s.sym), cmpColorOf(s.sym));
  h += `<div class="r"><span><i style="--c:var(--muted)"></i>peer median</span><span>${v(Ld.med)}</span></div>`;
  const hs = hit.sym && Ld.series.find(s => s.sym === hit.sym && !s.self && s.pin < 0);
  if (hs) h += row(hs, dispSym(hs.sym) + ' · click to pin', 'var(--text)');
  return h;
}

/* ---- hover, linked across every panel; tooltip; click to pin ---- */
function cmpWire(plot) {
  if (plot._wired) return;
  plot._wired = true;
  plot.addEventListener('mousemove', e => {
    const rc = plot.getBoundingClientRect(), mx = e.clientX - rc.left, my = e.clientY - rc.top;
    if (plot._kind === 'line' && plot._line) {
      const Ld = plot._line;
      if (mx < Ld.L - 4 || mx > Ld.R + 4) { cmpSetHov(null); cmpTip(null); cmpXh(plot, null); return; }
      const i = Math.max(0, Math.min(Ld.n - 1, Math.round((mx - Ld.L) / (Ld.R - Ld.L) * (Ld.n - 1))));
      let sym = null, bd = 12;
      for (const s of Ld.series) { const v = s.ys[i]; if (!cvFin(v)) continue; const d = Math.abs(Ld.Y(v) - my); if (d < bd) { bd = d; sym = s.sym; } }
      cmpSetHov(sym);
      cmpXh(plot, Ld.X(i));
      cmpTip(e, cmpTipLine(plot, { idx: i, sym }), plot);
      return;
    }
    let best = null, bd = 15;
    for (const p of plot._pts || []) { const d = Math.hypot(p.px - mx, p.py - my); if (d < bd) { bd = d; best = p; } }
    cmpSetHov(best ? best.sym : null);
    cmpTip(e, best ? cmpTipScatter(plot, best) : null, plot);
    plot.style.cursor = best && !best.self ? 'pointer' : '';
  });
  plot.addEventListener('mouseleave', () => { cmpSetHov(null); cmpTip(null); cmpXh(plot, null); });
  plot.addEventListener('click', e => {                   // own hit test: a click can arrive without a mousemove first
    const rc = plot.getBoundingClientRect(), mx = e.clientX - rc.left, my = e.clientY - rc.top;
    let s = null;
    if (plot._kind === 'line' && plot._line) {
      const Ld = plot._line, i = Math.max(0, Math.min(Ld.n - 1, Math.round((mx - Ld.L) / (Ld.R - Ld.L) * (Ld.n - 1))));
      let bd = 12;
      for (const q of Ld.series) { const v = q.ys[i]; if (cvFin(v) && Math.abs(Ld.Y(v) - my) < bd) { bd = Math.abs(Ld.Y(v) - my); s = q.sym; } }
    } else {
      let bd = 15;
      for (const p of plot._pts || []) { const d = Math.hypot(p.px - mx, p.py - my); if (d < bd) { bd = d; s = p.sym; } }
    }
    if (s && CMP.S && s !== CMP.S.symbol) cmpTogglePin(s);
  });
}
function cmpXh(plot, x) {
  const l = plot.querySelector('.cmp-xh');
  if (!l) return;
  if (x === null) { l.style.display = 'none'; return; }
  l.setAttribute('x1', x); l.setAttribute('x2', x); l.style.display = '';
}
function cmpSetHov(sym) {
  if (CMP.hov === sym) return;
  CMP.hov = sym;
  if (!CV.el) return;
  for (const root of CV.el.querySelectorAll('[data-cmp-root]')) {
    root.querySelectorAll('.hl').forEach(e => e.classList.remove('hl'));
    root.classList.toggle('hovering', !!sym);
    if (sym) root.querySelectorAll(`[data-s="${CSS.escape(sym)}"]`).forEach(e => e.classList.add('hl'));
  }
}
function cmpTip(e, html, plot) {
  if (!e || !html) { if (CV.el) CV.el.querySelectorAll('.cmp-tip').forEach(t => { t.hidden = true; }); return; }
  const g = plot && plot.closest('.cmp-tipbox'), t = g && g.querySelector(':scope > .cmp-tip');
  if (!t) return;
  t.innerHTML = html;
  t.hidden = false;
  const rc = g.getBoundingClientRect(), w = t.offsetWidth, h = t.offsetHeight;
  let x = e.clientX - rc.left + 16, y = e.clientY - rc.top + 14;
  if (x + w > rc.width - 4) x = e.clientX - rc.left - w - 16;
  if (y + h > rc.height - 4) y = e.clientY - rc.top - h - 14;
  t.style.left = Math.max(0, x) + 'px';
  t.style.top = Math.max(0, y) + 'px';
}

/* ---- head to head (rebuilt 2026-09-29): companies as ROWS, metrics as COLUMNS, shaded with
   the Markets heat fill (heatStyle, app.js) — the same reading direction as every other table
   in the Cockpit. Shading = standing inside the peer set in the metric's own direction (the
   share of the other companies it beats: green better, red worse, blank mid-pack), so a
   multiple, a return and a spread all read the same way. Score columns (last, after the
   metrics they sum up) are the verdict: that share averaged over a group's metrics, and over all of them. One line above
   the table says it in words. Rows: the whole peer set (default) or just the subject and its
   pins; any header sorts (first click = best first), ○ pins a row into every chart. A guest
   (pinned from outside the set) is shaded and ranked by where it WOULD sit (≈) and never
   enters a median, a score rank or another company's standing. */
const CMP_LS_H2H = 'company-h2h-view';
const CMP_H2H_SHORT = {
  r_1m: '1M', rs_reg_1m: '1M vs own market', r_3m: '3M', r_6m: '6M', r_1y: '1Y', mom_score: 'Momentum', atr_pct: 'ATR %',
  rev_g: 'Revenue growth', gross_margin: 'Gross margin', op_margin: 'Op margin', ret_val: 'Return on capital', roe: 'ROE',
  fcf_yield: 'FCF yield', pe: 'P/E', peg: 'PEG', fwd_pe: 'Fwd P/E', pb: 'P/B', ev_s: 'EV/ Sales',
  roic_spread: 'ROIC − WACC', ev_ebitda_now: 'EV/ EBITDA', req_cagr: 'Growth needed', _cv_del: 'Growth delivered', hurdle: 'Hurdle',
  _cv_notch: 'Rating', bd_gs_w: 'Spread (bp)', nd_ebitda: 'Net debt/ EBITDA',
};
/* frozen beside the name: where it lists and how big it is — the Peers tab's own cells (cvCell) */
const CMP_H2H_ID = [['close', 'Close'], ['mcap', 'Mkt Cap'], ['ff_wt', 'Wt %'], ['ff_wt_sec', 'Wt % Sec']];
/* the official sector (owner, 2026-10-28), frozen right after the name as on Markets: the classification
   Markets' Sector column shows and Wt % Sec divides by — GICS-11, except India's NSE buckets (GICS on
   hover). Frozen slot 1, so the size columns are slots 2-5. Not sortable: the table is grouped by market. */
function cmpSecTd(r) {
  const sec = r.sector || '';
  if (!sec) return '<td class="fz sec" data-fz="1"><span class="muted">—</span></td>';
  const vm = cvSafe(() => cvVm(r.symbol), null) || {};
  const tip = [`${dispSym(r.symbol)} · official sector: ${sec}`,
    r.sector_raw && r.sector_raw !== sec ? `GICS: ${r.sector_raw}` : null,
    vm.industry ? `industry: ${vm.industry}` : null,
    `Wt % Sec is its share of ${r.region || 'United States'} ${sec}`].filter(Boolean).join(' · ');
  return `<td class="fz sec" data-fz="1" data-tip="${cmpX(tip)}">${cmpX(sec)}</td>`;
}
/* a median row's sector cell: the group's one sector, or how many it spans */
function cmpSecMedTd(ps) {
  const s = [...new Set(ps.map(r => r.sector).filter(Boolean))];
  const h = s.length === 1 ? cmpX(s[0]) : s.length ? `${s.length} sectors` : '';
  return `<td class="fz sec" data-fz="1"${s.length > 1 ? ` data-tip="${cmpX(s.join(' · '))}"` : ''}>${h}</td>`;
}
function cmpH2hState() {
  if (!CMP.h2h) {
    let v = null;
    try { v = JSON.parse(cvLsGet(CMP_LS_H2H) || 'null'); } catch (e) { v = null; }
    v = v && typeof v === 'object' ? v : {};
    CMP.h2h = {
      rows: v.rows === 'pins' ? 'pins' : 'all',
      grp: CMP_GROUPS.some(g => g[0] === v.grp) ? v.grp : 'all',
      sort: typeof v.sort === 'string' ? v.sort : 'sc:_all',
      best: v.best !== false,
      byMkt: v.byMkt !== false,
      foldM: Array.isArray(v.foldM) ? v.foldM.filter(x => typeof x === 'string') : [],
    };
  }
  return CMP.h2h;
}
function cmpH2hSave() { cvLsSet(CMP_LS_H2H, JSON.stringify(CMP.h2h)); }
function cmpH2hPaint() { cmpPeersRepaint(); }          // one row state for every face: the whole Peers card repaints
/* the name and the size columns stay put while the metrics scroll — on a wide pane only (a
   phone keeps just the name frozen); offsets are measured from the header row */
function cmpH2hStick() {
  const t = document.querySelector('#cmp-h2h .cmp-h2t'), hd = t && t.querySelector('tr.hd');
  if (!hd || !t.offsetWidth) return;
  const lefts = [];
  let x = 0;
  for (const th of hd.querySelectorAll('.fz')) { lefts.push(x); x += th.getBoundingClientRect().width; }
  const on = t.parentElement.clientWidth >= 900 && x <= t.parentElement.clientWidth * 0.55;
  t.classList.toggle('fz-on', on);
  for (const c of t.querySelectorAll('tr:not(.band) [data-fz]')) { const l = lefts[+c.dataset.fz]; c.style.left = on && l !== undefined ? l.toFixed(1) + 'px' : ''; }
}
const cmpHeat = p => (p === null || typeof heatStyle !== 'function' ? '' : heatStyle(p, 0.5, 0.5));
/* standing inside the peer set: the share of the OTHER in-set companies this value beats (ties
   count as beaten, as in the verdict's rank). A guest is placed among the set's values. ok =
   at least four companies in all, the verdict's own floor for a tier. */
function cmpPct(s, sym) {
  if (!s || !s.m.dir || !s.vals.has(sym)) return null;
  const v = s.vals.get(sym), d = s.m.dir;
  let better = 0, n = 0;
  for (const [k, x] of s.vals) { if (k === sym || !cmpInSet(k)) continue; n++; if (d > 0 ? x > v : x < v) better++; }
  if (!n) return null;
  return { pct: (n - better) / n, rank: better + 1, n: n + 1, ok: n >= 3, guest: cmpIsGuest(sym) };
}
/* where a value that is not a company's (a market's median) would sit among the set's values */
function cmpPctOf(s, v) {
  if (!s || !s.m.dir || !cvFin(v)) return null;
  let better = 0, n = 0;
  for (const [k, x] of s.vals) { if (!cmpInSet(k)) continue; n++; if (s.m.dir > 0 ? x > v : x < v) better++; }
  return n ? { pct: (n - better) / n, ok: n >= 3 } : null;
}
/* the table's model: metric columns, each company's standing per column, and the scores */
function cmpH2hModel() {
  if (CMP._hm && CMP._hm.st === CMP.st) return CMP._hm.m;   // one model per row set: CMP.st is rebuilt whenever the rows change
  const cols = [];
  for (const [g, keys] of CMP_H2H) for (const k of keys) { const s = cmpStat(k); if (s && s.n) cols.push({ key: k, g, s }); }
  const syms = CMP.rows.map(r => r.symbol);
  const pct = new Map();
  for (const c of cols) {
    const m = new Map();
    if (c.s.m.dir) for (const sym of syms) { const p = cmpPct(c.s, sym); if (p) m.set(sym, p); }
    pct.set(c.key, m);
  }
  const score = new Map();
  for (const sym of syms) {
    const o = {};
    for (const gk of ['_all', 'perf', 'fund', 'cap', 'bonds']) {
      let t = 0, c = 0;
      for (const col of cols) {
        if ((gk !== '_all' && col.g !== gk) || CMP_NOSCORE.has(col.key)) continue;
        const p = pct.get(col.key).get(sym);
        if (p && p.ok) { t += p.pct; c++; }
      }
      o[gk] = c ? { v: t / c, c } : null;
    }
    score.set(sym, o);
  }
  /* rank on a score among the set (a guest: where it would sit) */
  const scRank = (gk, sym) => {
    const x = (score.get(sym) || {})[gk];
    if (!x) return null;
    let better = 0, n = 0;
    for (const r of CMP.rows) {
      if (r.symbol === sym || !cmpInSet(r.symbol)) continue;
      const y = (score.get(r.symbol) || {})[gk];
      if (!y) continue;
      n++; if (y.v > x.v) better++;
    }
    return { rank: better + 1, n: n + 1, guest: cmpIsGuest(sym) };
  };
  const m = { cols, pct, score, scRank };
  CMP._hm = { st: CMP.st, m };
  return m;
}
/* the peer set's market mix, largest first: [[market, n]] */
function cmpMixL() {
  const mix = new Map();
  for (const r of CMP.P.rows) { const k = r.region || 'Other'; mix.set(k, (mix.get(k) || 0) + 1); }
  return [...mix].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}
function cmpMixTxt() {
  const S = CMP.S, N = CMP.P.rows.length, mixL = cmpMixL();
  if (mixL.length < 2) return '';
  const ones = mixL.filter(x => x[1] === 1);
  const parts = [mixL.filter(x => x[1] > 1).map(([m, n]) => `${m} ${n}`).join(', '),
    !ones.length ? '' : ones.length === 1 ? `${ones[0][0]} 1` : ones.length <= 4 ? `1 each from ${ones.map(x => x[0]).join(', ')}` : `1 each from ${ones.length} others`]
    .filter(Boolean).join(', ');
  return `Measured against ${N} peers in ${mixL.length} markets — ${parts}${mixL.some(x => x[0] === S.region) ? '' : ` (none from ${S.region || 'its market'})`}.`
    + ' Price returns carry each market\'s own currency and tide — 1M vs own market takes that out.';
}
/* rows segmented by market? (a pinned short list stays flat) — one rule for every face of the Peers matrix */
const cmpGrouped = (st, rows) => !!st.byMkt && st.rows === 'all' && new Set(rows.map(r => r.region || '')).size > 1;

/* ═══ the Peers matrix, Summary face (2026-11-28 revamp: the Charts tab's head-to-head table, moved) ═══
   Every group's key metrics side by side with the scores last. The row options (Group by market · Medians
   only · All | Pinned) and the verdict line + scorecard sit in the Peers card above the table, shared with the
   Markets faces (cmpH2hOptsHtml, cmpScoreHtml); the legend folds under it (cmpH2hLegendHtml). */
function cmpH2hTableHtml(S0, P0) {
  if (!cmpEnsure(S0, P0)) return '';
  const S = CMP.S, st = cmpH2hState(), N = CMP.P.rows.length, idx = cvIndex();
  const { cols, pct, score, scRank } = cmpH2hModel();
  const gShow = ['perf', 'fund', 'cap', 'bonds'].filter(g => cols.some(c => c.g === g));   // every group: one group alone is its Markets face
  const scCols = [['_all', 'Overall']].concat(gShow.map(g => [g, CMP_GLAB[g]]));
  const mCols = cols.filter(c => gShow.includes(c.g));
  const pc = v => Math.round(v * 100);

  /* sort: a score or a metric; best first on the first click (the metric's own direction) */
  const idOf = k => CMP_H2H_ID.find(x => 'id:' + x[0] === k);
  const okKey = k => (k.startsWith('sc:') ? scCols.some(([g]) => 'sc:' + g === k) : k.startsWith('id:') ? !!idOf(k) : mCols.some(c => c.key === k));
  const sk = okKey(st.sort) ? st.sort : 'sc:_all', best = okKey(st.sort) ? st.best : true;
  const skId = sk.startsWith('id:') ? sk.slice(3) : null;
  const skCol = sk.startsWith('sc:') || skId ? null : mCols.find(c => c.key === sk);
  const rowOf = new Map(CMP.rows.map(r => [r.symbol, r]));
  const val = sym => {
    if (skId) { const v = (rowOf.get(sym) || {})[skId]; return cvFin(v) ? v : null; }
    if (!skCol) { const x = (score.get(sym) || {})[sk.slice(3)]; return x ? x.v : null; }
    return skCol.s.vals.has(sym) ? skCol.s.vals.get(sym) : null;
  };
  const kd = (skCol ? skCol.s.m.dir || 1 : 1) * (best ? 1 : -1);
  const mixL = cmpMixL();
  let rows = st.rows === 'pins' ? [S, ...CMP.pins.map(s => rowOf.get(s)).filter(Boolean)] : CMP.rows.slice();
  rows = rows.slice().sort((a, b) => {
    const x = val(a.symbol), y = val(b.symbol);
    if (x === null || y === null) return x === null ? (y === null ? 0 : 1) : -1;
    return kd * (y - x);
  });
  /* rank on a size column among the set (bigger = 1); none for a local-currency price */
  const idRank = (k, sym) => {
    const v = (rowOf.get(sym) || {})[k];
    if (!cvFin(v)) return null;
    let better = 0, n = 0;
    for (const r of CMP.rows) { if (r.symbol === sym || !cmpInSet(r.symbol) || !cvFin(r[k])) continue; n++; if (r[k] > v) better++; }
    return { rank: better + 1, n: n + 1, guest: cmpIsGuest(sym) };
  };
  const rankOf = sym => (skId ? (skId === 'close' ? null : idRank(skId, sym))
    : skCol ? pct.get(skCol.key).get(sym) || null : scRank(sk.slice(3), sym));
  const sortLab = skId ? idOf(sk)[1] : skCol ? skCol.s.m.label : (sk === 'sc:_all' ? 'overall score' : CMP_GLAB[sk.slice(3)] + ' score');

  /* header: one row. Column groups read as on the Markets tables (owner, 2026-09-29): a coloured
     2px rule down the full height at each group's first column and a small tag on its header —
     borders, never fills, since the cells already carry the heat */
  const bandG = gShow.map(g => [g, mCols.filter(c => c.g === g).length]).filter(x => x[1]);
  const CMP_GATE = { perf: 'gate-strength', fund: 'gate-good', cap: 'gate-price', bonds: 'gate-credit' };
  const GS_SC = ' gs gate-start gate-score';
  const thSort = (key, lab, tip, cls, ex = '', tag = '') => {
    const on = key === sk;
    return `<th class="num${cls ? ' ' + cls : ''}${on ? ' sorted' : ''}"${ex} data-h2h-sort="${cmpX(key)}" data-tip="${cmpX(tip + (on ? ` · sorted ${best ? 'best' : 'worst'} first — click to flip` : ' · click to sort, best first'))}">`
      + `${tag ? `<span class="gate-tag">${cmpX(tag)}</span>` : ''}${cmpX(lab)}${on ? `<i class="ar">${best ? '▼' : '▲'}</i>` : ''}</th>`;
  };
  const firstOfG = new Set(bandG.map(([g]) => mCols.find(c => c.g === g).key));
  const gOfKey = new Map(mCols.map(c => [c.key, c.g]));
  const gsOf = k => (firstOfG.has(k) ? ` gs gate-start ${CMP_GATE[gOfKey.get(k)] || ''}` : '');
  const idTh = CMP_H2H_ID.map(([k, lab], i) => {
    const c = cvCol('perf', k);
    const tip = (c && c.tip ? cvSafe(() => tipShort(c.tip), c.tip) : lab) + (k === 'close' ? ' — in its own currency, so not ranked' : '');
    return thSort('id:' + k, lab, tip, 'fz' + (i === CMP_H2H_ID.length - 1 ? ' fzl' : ''), ` data-fz="${i + 2}"`);
  }).join('');
  const secTh = '<th class="fz sec" data-fz="1" data-tip="Official sector — the one Markets shows and Wt % Sec is measured against (GICS; India: NSE sector)">Sector</th>';
  const head = `<tr class="hd"><th class="co fz" data-fz="0">Company <span class="muted">· # on ${cmpX(sortLab)}</span></th>${secTh}${idTh}`
    + mCols.map(c => thSort(c.key, CMP_H2H_SHORT[c.key] || c.s.m.short || c.s.m.label,
      `${c.s.m.label}${c.s.m.dir ? ` · ${c.s.m.dir > 0 ? 'higher' : 'lower'} is better` : ''} · ${c.s.n} of ${CMP.rows.length} companies have a value${CMP_NOSCORE.has(c.key) ? (c.key === 'peg' ? ' · shown, not scored (Fwd P/E carries the earnings multiple in the scores). PEG = trailing P/E ÷ yearly EPS growth over the last three fiscal years, growth counted at no more than 50%/yr; lower = cheaper growth. Blank = no positive P/E, a loss in either end year, or EPS that shrank (no PEG exists)' : ' · shown, not scored (Fwd P/E carries the earnings multiple in the scores)') : ''}`, gsOf(c.key).trim(), '', firstOfG.has(c.key) ? CMP_GLAB[c.g] : '')).join('')
    + scCols.map(([g, lab], i) => thSort('sc:' + g, lab, g === '_all' ? 'Overall score: the share of peers beaten, averaged over every metric with at least four values'
      : `${CMP_GLAB[g]} score: the share of peers beaten, averaged over the ${CMP_GLAB[g]} metrics`, 'sc' + (i ? '' : GS_SC), '', i ? '' : 'Score · % beaten')).join('') + '</tr>';

  /* body */
  const full = CMP.pins.length >= CMP_MAXPIN;
  const coCell = (sym, rk, ct) => {
    const me = sym === S.symbol, pin = CMP.pins.includes(sym), g = cmpIsGuest(sym);
    const r = idx && idx.get(sym), nm = (r && r.name) || '';
    const lead = me ? '<i class="dot"></i>'
      : `<button type="button" class="pin${pin ? ' on' : ''}" data-cmp-pinrow="${cmpX(sym)}"${!pin && full ? ' disabled' : ''} aria-label="${pin ? 'Unpin' : 'Pin'} ${cmpX(dispSym(sym))}" data-tip="${pin ? 'Pinned — lit up in every chart · click to unpin' : full ? `${CMP_MAXPIN} pinned — unpin one first` : 'Pin — lights it up in every chart'}"></button>`;
    const rkTxt = rk ? `${rk.guest ? '≈' : ''}${rk.rank}` : '';
    return `<td class="co fz" data-fz="0"><span class="rk"${rk ? ` data-tip="${cmpX(`${rk.guest ? 'Would rank' : 'Rank'} ${rk.rank} of ${rk.n} in the peer set on ${sortLab} (1 = best)`)}"` : ''}>${rkTxt}</span>${lead}`
      + (me ? `<b class="tk">${cmpX(dispSym(sym))}</b>` : `<a class="tk" data-cvgo="${cmpX(sym)}" data-tip="${cmpX(nm + ' · open its own Competitor Analysis')}">${cmpX(dispSym(sym))}</a>`)
      + `<span class="nm">${ct ? `<span class="ct">${cmpX(ct)}</span> · ` : ''}${cmpX(nm)}</span>${g ? '<span class="gx" data-tip="Outside the peer set: shaded and ranked by where it would sit, never in a median or another company\'s standing">outside set</span>' : ''}</td>`;
  };
  const rowHtml = (r, ct, g0) => {
    const sym = r.symbol, me = sym === S.symbol, pin = CMP.pins.includes(sym), g = cmpIsGuest(sym), c = cmpColorOf(sym), D = dispSym(sym);
    const scs = scCols.map(([gk, lab], i) => {
      const x = (score.get(sym) || {})[gk], cl = 'num sc' + (i ? '' : GS_SC);
      if (!x) return `<td class="${cl}"><span class="muted">—</span></td>`;
      const rk = scRank(gk, sym);
      const tip = `${D} · ${gk === '_all' ? 'overall' : lab} score ${pc(x.v)}: beats ${pc(x.v)}% of peers on the average ${gk === '_all' ? '' : lab + ' '}metric (${x.c} metric${x.c === 1 ? '' : 's'})`
        + (rk ? ` · ${g ? 'would rank' : 'rank'} ${rk.rank} of ${rk.n}` : '');
      return `<td class="${cl}" style="${cmpHeat(x.v)}" data-tip="${cmpX(tip)}">${g ? '≈' : ''}${pc(x.v)}</td>`;
    }).join('');
    const ms = mCols.map(col => {
      const s = col.s, cl = 'num' + gsOf(col.key);
      if (!s.vals.has(sym)) return `<td class="${cl}"><span class="muted">—</span></td>`;
      const v = s.vals.get(sym), p = pct.get(col.key).get(sym), f = s.m.fmt(v);
      let tip = `${D} · ${s.m.label}: ${f}`;
      if (p) tip += ` · ${p.guest ? 'would rank' : 'rank'} ${p.rank} of ${p.n} (1 = best; ${s.m.dir > 0 ? 'higher' : 'lower'} is better)` + (p.ok ? ` · beats ${pc(p.pct)}% of the others` : '');
      if (col.key === 'roic_spread' && cvFin(r.roic) && cvFin(r.wacc)) tip += ` · ROIC ${fmtNum(r.roic, 1)}% − WACC ${fmtNum(r.wacc * 100, 1)}%`;
      if (s.med !== null) tip += ` · peer median ${s.m.fmt(s.med)}`;
      return `<td class="${cl}" style="${p && p.ok ? cmpHeat(p.pct) : ''}" data-tip="${cmpX(tip)}">${cmpX(f)}</td>`;
    }).join('');
    const ids = CMP_H2H_ID.map(([k], i) => {
      const cl = 'fz num' + (i === CMP_H2H_ID.length - 1 ? ' fzl' : '');
      return `<td class="${cl}" data-fz="${i + 2}">${isNil(r[k]) ? '<span class="muted">—</span>' : cvCell('perf', k, r)}</td>`;
    }).join('');
    return `<tr data-s="${cmpX(sym)}" class="${me ? 'me' : pin ? 'pinned' : ''}${g ? ' guest' : ''}${g0 ? ' g0' : ''}"${c ? ` style="--c:${c}"` : ''}>${coCell(sym, rankOf(sym), ct)}${cmpSecTd(r)}${ids}${ms}${scs}</tr>`;
  };
  const medScore = gk => { const pv = CMP.P.rows.map(r => ((score.get(r.symbol) || {})[gk] || {}).v).filter(cvFin); return pv.length ? pc(cvMedian(pv)) : '—'; };
  const idMed = k => {
    if (k === 'close') return '';
    const pv = CMP.P.rows.map(r => r[k]).filter(cvFin);
    if (!pv.length) return '—';
    const m = cvMedian(pv), c = cvCol('perf', k);
    return cvSafe(() => cvMedHtml(c, m, S), cmpX(fmtNum(m, 2)));
  };
  const med = `<tr class="med"><td class="co fz" data-fz="0"><span class="rk"></span><i class="dot md"></i><b class="tk">Peer median</b><span class="nm">${N} peer${N === 1 ? '' : 's'}${mixL.length > 1 ? ` · ${mixL.length} markets` : ''}${cmpGuestRows().length ? ', guests excluded' : ''}</span></td>`
    + cmpSecMedTd(CMP.P.rows)
    + CMP_H2H_ID.map(([k], i) => `<td class="fz num${i === CMP_H2H_ID.length - 1 ? ' fzl' : ''}" data-fz="${i + 2}">${idMed(k)}</td>`).join('')
    + mCols.map(c => `<td class="num${gsOf(c.key)}">${c.s.med === null ? '—' : cmpX(c.s.m.fmt(c.s.med))}</td>`).join('')
    + scCols.map(([gk], i) => `<td class="num sc${i ? '' : GS_SC}">${medScore(gk)}</td>`).join('') + '</tr>';
  /* Group by market (owner, 2026-09-29 — a blank row between countries, and the country named in the
     company column only, no column of its own): a country with two or more peers closes with its median
     row, labelled with the country (peers only — the subject and guests never enter it): a grey band
     with bold italic values coloured by where the median would sit in the whole set (green top third,
     red bottom third), so it never reads as a company. A one-company country puts its name in front of
     the company's. Order: home market first, then countries by their median on the sorted column, then
     one-company countries by their company's value. The sort runs inside each country; # stays the rank
     in the whole peer set; clicking a median row folds its companies ("Medians only" folds them all). */
  const grouped = cmpGrouped(st, rows);
  let body = '';                                           // the all-peer median closes the table (owner, 2026-09-29)
  const gap = `<tr class="gsp" aria-hidden="true"><td colspan="${2 + CMP_H2H_ID.length + mCols.length + scCols.length}"></td></tr>`;
  if (!grouped) body += rows.map(r => rowHtml(r, r.region || '')).join('');
  else {
    const home = S.region || '', groups = new Map();
    for (const r of rows) { const k = r.region || ''; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); }
    const peersOf = list => list.filter(r => r.symbol !== S.symbol && cmpInSet(r.symbol));
    const isM = k => peersOf(groups.get(k)).length >= 2;
    const gVal = k => {
      if (skId === 'close') return null;
      const list = groups.get(k);
      if (!isM(k)) return list.length === 1 ? val(list[0].symbol) : null;
      const vs = peersOf(list).map(r => val(r.symbol)).filter(cvFin);
      return vs.length ? cvMedian(vs) : null;
    };
    const tier = k => (k === home ? 0 : isM(k) ? 1 : 2);
    const gv = new Map([...groups.keys()].map(k => [k, gVal(k)]));
    const order = [...groups.keys()].sort((a, b) => tier(a) - tier(b)
      || (gv.get(a) === null || gv.get(b) === null ? (gv.get(a) === null) - (gv.get(b) === null) : kd * (gv.get(b) - gv.get(a)))
      || groups.get(b).length - groups.get(a).length || a.localeCompare(b));
    const fold = new Set(st.foldM);
    const tc = p => (p === null ? '' : p >= 2 / 3 ? 'up' : p <= 1 / 3 ? 'dn' : '');
    const medRow = (nm, ps, lab) => {
      const ids = CMP_H2H_ID.map(([key], i) => {
        const pv = key === 'close' ? [] : ps.map(r => r[key]).filter(cvFin);
        return `<td class="fz num${i === CMP_H2H_ID.length - 1 ? ' fzl' : ''}" data-fz="${i + 2}">${pv.length ? cvSafe(() => cvMedHtml(cvCol('perf', key), cvMedian(pv), S), '') : ''}</td>`;
      }).join('');
      const ms = mCols.map(col => {
        const s = col.s, cl = 'num' + gsOf(col.key);
        const pv = ps.filter(r => s.vals.has(r.symbol)).map(r => s.vals.get(r.symbol));
        if (!pv.length) return `<td class="${cl}">—</td>`;
        const m = cvMedian(pv), p = cmpPctOf(s, m);
        const tip = `${nm} median · ${s.m.label}: ${s.m.fmt(m)} (${pv.length} peer${pv.length === 1 ? '' : 's'})`
          + (p && p.ok ? ` · would beat ${pc(p.pct)}% of the whole set` : '') + (s.med !== null ? ` · all-peer median ${s.m.fmt(s.med)}` : '');
        return `<td class="${cl}" data-tip="${cmpX(tip)}"><span class="${tc(p && p.ok ? p.pct : null)}">${cmpX(s.m.fmt(m))}</span></td>`;
      }).join('');
      const scs = scCols.map(([gk, lab], i) => {
        const pv = ps.map(r => ((score.get(r.symbol) || {})[gk] || {}).v).filter(cvFin), cl = 'num sc' + (i ? '' : GS_SC);
        if (!pv.length) return `<td class="${cl}">—</td>`;
        const m = cvMedian(pv);
        return `<td class="${cl}" data-tip="${cmpX(`${nm} median ${gk === '_all' ? 'overall' : lab} score ${pc(m)} (${pv.length} peers) — the typical ${nm} peer beats ${pc(m)}% of the set`)}"><span class="${tc(m)}">${pc(m)}</span></td>`;
      }).join('');
      return `${lab}${cmpSecMedTd(ps)}${ids}${ms}${scs}`;
    };
    for (const k of order) {
      if (body) body += gap;
      const list = groups.get(k), ps = peersOf(list), m = ps.length >= 2, f = m && fold.has(k);
      const shown = f ? list.filter(r => r.symbol === S.symbol) : list;          // folded: the median, plus this company in its home market
      body += shown.map((r, i) => rowHtml(r, m ? '' : k, !i)).join('');
      if (m) {                                                // the country's median closes its group (owner, 2026-09-29)
        const lab = `<td class="co fz" data-fz="0" data-h2h-foldm="${cmpX(k)}" data-tip="${f ? 'Show' : 'Fold'} ${cmpX(k)}'s companies — its median stays">`
          + `<span class="rk">${f ? '▸' : '▴'}</span><b class="tk">${cmpX(k || '—')}</b><span class="nm">median · ${ps.length} peers${f ? ' · folded' : ''}</span></td>`;
        body += `<tr class="gmed${shown.length ? '' : ' g0'}">${medRow(k, ps, lab)}</tr>`;
      }
    }
  }
  body += (grouped ? gap : '') + med;
  return `<div class="cmp-h2h" id="cmp-h2h" data-cmp-root><table class="cmp-tbl cmp-h2t">${head}${body}</table></div>`;
}
/* the row options of the Peers matrix, one state for every face (localStorage company-h2h-view) */
function cmpH2hOptsHtml(S0, P0, face) {
  if (!cmpEnsure(S0, P0)) return '';
  const S = CMP.S, st = cmpH2hState(), N = CMP.P.rows.length;
  const rows = face === 'sum' ? CMP.rows : [S, ...CMP.P.rows];        // a Markets face shows the set only (no outside pins)
  const mkts = new Set(rows.filter(r => r.symbol !== S.symbol && r.region).map(r => r.region));
  const can = mkts.size > 1 || (mkts.size === 1 && !mkts.has(S.region));
  const grouped = cmpGrouped(st, rows), nG = face === 'sum' ? cmpGuestRows().length : 0, np = CMP.pins.length;
  const mkt = !can ? '' : `<button type="button" class="cv-chip${st.byMkt ? ' on' : ''}" data-h2h-bymkt aria-pressed="${st.byMkt}" data-tip="Segment the rows by country; each country with two or more peers closes with its median row (peers only, coloured by where that median would sit in the whole set). Ranks stay ranks in the whole peer set">Group by market</button>`
    + (grouped ? `<button type="button" class="cv-chip${st.foldM.length ? ' on' : ''}" data-h2h-medonly aria-pressed="${!!st.foldM.length}" data-tip="Fold every market to its median row — a compact market-against-market table. Click one median row to fold or open just that market">Medians only</button>` : '');
  const seg = `<div class="cmp-seg" role="group" aria-label="Rows shown"><button type="button" data-h2h-rows="all" class="${st.rows === 'all' ? 'on' : ''}" data-tip="${cmpX(dispSym(S.symbol))} and its whole peer set${nG ? ` + ${nG} pinned from outside it` : ''}">All ${N + 1 + nG}</button>`
    + `<button type="button" data-h2h-rows="pins" class="${st.rows === 'pins' ? 'on' : ''}" data-tip="Only ${cmpX(dispSym(S.symbol))} and the pinned companies — ○ on a row pins it (up to ${CMP_MAXPIN}); pins also light up on Charts">Pinned${np ? ' ' + np : ''}</button></div>`;
  return mkt + seg;
}
/* the scorecard (2026-11-28 revamp): Overall + one cell per group = the share of peers beaten on the average
   metric (the Summary table's score columns) and the rank in the set. where = 'peers' (verdict line + cells that
   switch the matrix to that face) | 'ov' (small, in the Overview verdict; a cell opens Peers on that face) */
const CMP_SC_G = [['_all', 'Overall', 'sum'], ['perf', 'Performance', 'perf'], ['fund', 'Fundamentals', 'fund'], ['cap', 'Capital', 'cap'], ['bonds', 'Credit', 'bonds']];
function cmpScoreHtml(S0, P0, where, face) {
  if (!cmpEnsure(S0, P0)) return '';
  const S = CMP.S, N = CMP.P.rows.length, M = cmpH2hModel();
  const so = M.score.get(S.symbol) || {};
  const pc = v => Math.round(v * 100), tc = v => (v >= 2 / 3 ? 'up' : v <= 1 / 3 ? 'dn' : 'mid');
  const D = cmpX(dispSym(S.symbol)), big = where === 'peers';
  if (!so._all) {
    return big ? `<div class="cmp-score none"><p class="cmp-vline"><b>${D}</b> has no peer score: a score needs at least four companies with a value, and this set has ${N} peer${N === 1 ? '' : 's'}. Pick a wider set or <b>+ add</b> peers.</p></div>` : '';
  }
  const faceLab = f => (f === 'sum' ? 'Summary' : ((typeof CV_FACES !== 'undefined' && CV_FACES.find(x => x[0] === f)) || [f, f])[1]);
  const cells = CMP_SC_G.map(([g, lab, f]) => {
    const x = so[g], go = big ? `data-cvface="${f}"` : `data-cvsec="peers" data-cvface-to="${f}"`, on = big && f === face ? ' on' : '';
    if (!x) return `<button type="button" class="cmp-sc na${on}" ${go} data-tip="${cmpX(`${lab}: no score — fewer than four companies in this set have values for these metrics`)}"><span class="k">${lab}</span><span class="v">—</span><span class="bar"></span></button>`;
    const rk = M.scRank(g, S.symbol), p = pc(x.v);
    const tip = `${lab} score ${p}: ${dispSym(S.symbol)} beats ${p}% of its peers on the average ${g === '_all' ? '' : lab + ' '}metric (${x.c} metric${x.c === 1 ? '' : 's'} with at least four values)`
      + (rk ? ` · rank ${rk.rank} of ${rk.n}` : '') + ` · click: ${big ? 'show' : 'open Peers on'} the ${faceLab(f)} columns`;
    return `<button type="button" class="cmp-sc ${tc(x.v)}${on}${g !== '_all' && x.c < 2 ? ' thin' : ''}" ${go} data-tip="${cmpX(tip)}">`
      + `<span class="k">${lab}</span>${rk ? `<span class="r">#${rk.rank}<i>/${rk.n}</i></span>` : ''}`
      + `<span class="v">${p}</span><span class="bar"><b style="width:${Math.max(2, p)}%"></b></span></button>`;
  }).join('');
  if (!big) return `<div class="cmp-score sm" role="group" aria-label="Peer scorecard: share of peers beaten per group, and rank">${cells}</div>`;
  const rk = M.scRank('_all', S.symbol);
  const gs = ['perf', 'fund', 'cap', 'bonds'].filter(g => so[g] && so[g].c >= 2).map(g => [g, so[g].v]).sort((a, b) => b[1] - a[1]);
  const gl = x => `<b class="${tc(x[1])}">${CMP_GLAB[x[0]]} (${pc(x[1])}%)</b>`;
  const pins = CMP.pins.map(s => [s, (M.score.get(s) || {})._all]).filter(x => x[1]);
  const info = [cmpMixTxt(), cvPlain(cmpFwdBasisNote(CMP.rows)),
    'Scores = the share of peers a company beats, averaged over the metrics with at least four values (50 = middle of the pack; the current P/E and PEG are shown but not scored). Click a cell for that face of the table.'].filter(Boolean).join(' ');
  const line = `<b>${D}</b> beats <b class="${tc(so._all.v)}">${pc(so._all.v)}%</b> of its peers on the average metric`
    + (rk ? ` — <b>#${rk.rank} of ${rk.n}</b> on the overall score` : '') + '.'
    + (gs.length >= 2 ? ` Strongest on ${gl(gs[0])}, weakest on ${gl(gs[gs.length - 1])}.` : '')
    + (pins.length ? ` Pinned: ${pins.map(([s, x]) => `<span class="pn" style="--c:${cmpColorOf(s)}">${cmpX(dispSym(s))} <b class="${tc(x.v)}">${cmpIsGuest(s) ? '≈' : ''}${pc(x.v)}%</b></span>`).join(' · ')}.` : '')
    + ` <span class="cmp-i" data-tip="${cmpX(info)}">ⓘ</span>`;
  return `<div class="cmp-score"><p class="cmp-vline">${line}</p><div class="cmp-sccells" role="group" aria-label="Peer scorecard">${cells}</div></div>`;
}
/* the Summary face's legend, folded under the table (the colour scale stays on the fold's own line) */
function cmpH2hLegendHtml() {
  const sw = p => `<span class="sw" style="${cmpHeat(p)}"></span>`;
  const sws = `${sw(0)}${sw(0.25)}${sw(0.5)}${sw(0.75)}${sw(1)}`;
  const body = `<p>${sws ? `<span class="cmp-h2hleg">${sws}</span>` : ''} worse ← → better than the peer set, in each metric's own direction (lower is better for multiples, volatility, leverage, spreads and the growth the price needs) — the Markets heat colours. `
    + 'Scores = the share of peers a company beats, averaged over the metrics with at least four values (50 = middle of the pack; the current P/E and PEG are shown but not scored). # = rank in the whole peer set on the sorted column (grouping by market never changes it). Grouped by market: a blank row separates countries; a country with two or more peers closes with its median row, labelled with the country (grey band, bold italic, peers only), its values green or red when that median would sit in the top or bottom third of the whole set, and countries are ordered by it on the sorted column. ≈ = outside the peer set: shaded by where it would sit, never counted. Hover a value for its rank and the peer median; ○ pins a row (it lights up in every chart on Charts); click a header to sort, best first.</p>';
  return `<div class="cmp-h2hmore">${cmpMore('cmp-h2hleg', `How to read <span class="cv-more-s"><span class="cmp-h2hleg">${sws}</span> worse ← → better than the peers · scores = share of peers beaten · ○ pins a row · headers sort</span>`, body)}</div>`;
}

/* ═════════════════════════════ the verdict as widgets ═════════════════════════════
   company.js's cvVerdictHtml still builds the prose (kept one click away, and each card's
   ⓘ carries its sentence); this draws the same reads as a headline and four cards. Every
   row: the value, the peer median, a strip (each peer a tick, the median a bar, this
   company a dot; better to the right) and the rank (1 = best). */
function cmpTone(t) {
  if (/^(Quality leader|Good business)/.test(t)) return ['good', '▲'];
  if (/^(Priced for growth|Momentum without|Credit disagrees)/.test(t)) return ['warn', '◆'];
  if (/^Weak on both/.test(t)) return ['bad', '▼'];
  return ['flat', '●'];
}
function cmpStripHtml(vs, pv, dir, med, tier) {
  const all = vs === null ? pv.slice() : pv.concat([vs]);
  if (all.length < 2) return '<span class="cmp-strip none"></span>';
  const [lo, hi] = cmpFence(all, vs === null ? [] : [vs], false);
  const pos = v => { let p = (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo); if (dir < 0) p = 1 - p; return (3 + p * 94).toFixed(1); };
  return `<span class="cmp-strip${dir ? '' : ' nodir'}">${pv.map(v => `<i style="left:${pos(v)}%"></i>`).join('')}`
    + (med === null ? '' : `<u style="left:${pos(med)}%"></u>`)
    + (vs === null ? '' : `<b class="t${tier || 0}" style="left:${pos(vs)}%"></b>`) + '</span>';
}
/* one row from raw numbers: {html, st:{rank, n}} */
function cmpVRowRaw(label, vs, pv, dir, fmtHtml, signed, none, tipExtra) {
  const med = pv.length ? cvMedian(pv) : null;
  const n = pv.length + (vs === null ? 0 : 1);
  const rank = (vs !== null && dir) ? 1 + pv.filter(x => (dir > 0 ? x > vs : x < vs)).length : null;
  const st = { rank, n, med, dir };
  const tier = cvTier(st);
  const vh = vs === null ? `<span class="muted">${none || 'n/a'}</span>`
    : signed ? `<span class="${vs > 0 ? 'pos' : vs < 0 ? 'neg' : ''}">${fmtHtml(vs)}</span>` : fmtHtml(vs);
  const mh = med === null ? '—' : fmtHtml(med);
  const tip = `${label}: ${vs === null ? (none || 'no value') : cvPlain(vh)} · peer median ${cvPlain(mh)}`
    + (rank ? ` · rank ${rank} of ${n} (1 = best; ${dir > 0 ? 'higher' : 'lower'} is better)` : '') + (tipExtra ? ' · ' + tipExtra : '');
  const rk = rank ? `<span class="cmp-rk t${tier || 0}">${rank}<i>/${n}</i></span>` : '<span class="cmp-rk t0">—</span>';
  return {
    st,
    html: `<div class="cmp-vr" data-tip="${cmpX(tip)}"><span class="k">${cmpX(label)}</span><span class="v">${vh}<small>med ${mh}</small></span>${cmpStripHtml(vs, pv, dir, med, tier)}${rk}</div>`,
  };
}
function cmpVRow(face, key, S, peers, o = {}) {
  const col = cvCol(face, key);
  if (!col || !cvSafe(() => cvStatable(col, face), false)) return null;
  const Sx = o.bd ? cmpBd(S) : S, px = o.bd ? peers.map(cmpBd) : peers;
  const vs = cvVal(col, Sx), pv = px.map(r => cvVal(col, r)).filter(v => v !== null);
  if (vs === null && !pv.length) return null;
  return cmpVRowRaw(o.label || cvPlain(col.label), vs, pv, cvDir(col), v => cmpX(cvPlain(cvMedHtml(col, v, Sx))), CMP_SIGNED.has(key), o.none, o.tip);
}
function cmpTierPill(list) {
  const ps = list.filter(x => x && x.st && x.st.rank && x.st.n >= 4).map(x => (x.st.n - x.st.rank) / (x.st.n - 1));
  if (!ps.length) return '<span class="cmp-tier flat">—</span>';
  const a = ps.reduce((s, v) => s + v, 0) / ps.length;
  const [cls, lab] = a >= 2 / 3 ? ['good', 'Top third'] : a <= 1 / 3 ? ['bad', 'Bottom third'] : ['flat', 'Mid-pack'];
  return `<span class="cmp-tier ${cls}" data-tip="${cmpX(`Average standing across the ranked rows below: better than about ${Math.round(a * 100)}% of these peers`)}">${lab}</span>`;
}
/* a card's tier pill from the scorecard's own group score (2026-11-28): one read per group on the page */
function cmpScorePill(g, x, rk) {
  const a = x.v, p = Math.round(a * 100);
  const [cls, lab] = a >= 2 / 3 ? ['good', 'Top third'] : a <= 1 / 3 ? ['bad', 'Bottom third'] : ['flat', 'Mid-pack'];
  return `<span class="cmp-tier ${cls}" data-tip="${cmpX(`${CMP_GLAB[g]} score ${p}: beats ${p}% of these peers on the average ${CMP_GLAB[g]} metric (${x.c} metric${x.c === 1 ? '' : 's'})${rk ? ` · rank ${rk.rank} of ${rk.n}` : ''} — the same score as the scorecard above and the Peers ▸ Summary table`)}">${lab}</span>`;
}
function cmpCard(title, rows, tip, extraHead, bodyTop, pill) {
  const rr = rows.filter(Boolean);
  return `<div class="cmp-card"><div class="cmp-ch"><span class="t">${title}</span>${extraHead || ''}${pill || cmpTierPill(rr)}`
    + `<span class="cmp-i" data-tip="${cmpX(tip)}">ⓘ</span></div>${bodyTop || ''}${rr.map(r => r.html).join('')}</div>`;
}
function cmpBars(items) {
  const vals = items.map(i => i.v).concat([0]);
  const lo = Math.min(...vals), hi = Math.max(...vals), span = (hi - lo) || 1;
  const z = (0 - lo) / span * 100;
  return '<div class="cmp-bars">' + items.map(i => {
    const a = (Math.min(0, i.v) - lo) / span * 100, b = (Math.max(0, i.v) - lo) / span * 100;
    return `<div class="cmp-bar"><span class="k">${i.lab}</span><span class="tr"><i class="z" style="left:${z.toFixed(1)}%"></i><i class="b ${i.cls}" style="left:${a.toFixed(1)}%;width:${Math.max(1, b - a).toFixed(1)}%"></i></span><span class="v">${i.txt}</span></div>`;
  }).join('') + '</div>';
}
function cmpVerdictHtml(S, P, d) {
  CMP.bd = new Map();
  const peers = P.rows, N = peers.length;
  const lines = new Map((d.lines || []).map(([k, v]) => [k, cvPlain(v)]));
  const txt = cvLsGet(CMP_LS_VTXT) === '1';
  const head = `<div class="cmp-vhead"><h3>Verdict <span class="muted">— against ${N} peer${N === 1 ? '' : 's'} (${cmpX(cvCutLabel(P.cut))}${P.size ? ', similar size' : ''})</span></h3>`
    + `<div class="cmp-seg" role="group" aria-label="Verdict view"><button type="button" data-cmp-vt="cards" class="${txt ? '' : 'on'}">Cards</button><button type="button" data-cmp-vt="text" class="${txt ? 'on' : ''}">Text</button></div></div>`;
  const close = String(d.close || '');
  const [tone, ic] = cmpTone(close);
  const cut = close.indexOf(' — ');
  const call = `<div class="cmp-call ${tone}"><span class="ic">${ic}</span><span><b>${cmpX(cut > 0 ? close.slice(0, cut) : close)}</b>${cut > 0 ? ' — ' + cmpX(close.slice(cut + 3)) : ''}</span></div>`;

  /* performance */
  const perf = [
    cmpVRow('perf', 'r_1w', S, peers, { label: '1-week return' }),
    cmpVRow('perf', 'r_1m', S, peers, { label: '1-month return' }),
    cmpVRow('perf', 'r_3m', S, peers, { label: '3-month return' }),
    cmpVRow('perf', 'r_6m', S, peers, { label: '6-month return' }),
    cmpVRow('perf', 'mom_score', S, peers, { label: 'Momentum score' }),
    cmpVRow('perf', 'from_52w_high', S, peers, { label: 'vs 52-week high' }),
  ];
  /* fundamentals */
  const basis = S.ret_basis || (isNil(S.roic) ? 'ROE' : 'ROIC');
  const pe = cvCol('fund', 'fwd_pe'), hasPe = pe && cvVal(pe, S) !== null;
  const fund = [
    cmpVRow('fund', 'ret_val', S, peers, { label: `${basis} (return on capital)` }),
    cmpVRow('fund', 'rev_g', S, peers, { label: 'Revenue growth' }),
    cmpIsBook(S)
      ? cmpVRowRaw('Price / book', cvFin(S.pb) && S.pb > 0 ? S.pb : null, peers.map(r => r.pb).filter(v => cvFin(v) && v > 0), -1, v => fmtNum(v, 2) + '×', false, 'n/m')
      : cmpVRow('fund', 'op_margin', S, peers, { label: 'Operating margin' }),
    hasPe ? cmpVRow('fund', 'fwd_pe', S, peers, { label: 'Forward P/E' })
      : cmpVRow('fund', 'ev_s', S, peers, { label: 'EV / Sales', tip: 'no positive forward P/E, so the sales multiple stands in' }),
  ];
  const qvg = [['Q', S.q_score, 'quality'], ['V', S.v_score, 'value'], ['G', S.g_score, 'growth']].filter(x => cvFin(x[1]));
  const qvgHtml = qvg.length ? `<span class="cmp-qvg" data-tip="Sector-relative scores, 0–100 (Markets ◆ Fundamentals Q · V · G): ${qvg.map(x => `${x[2]} ${fmtNum(x[1], 0)}`).join(', ')}">`
    + qvg.map(x => `<i class="${x[1] >= 67 ? 'good' : x[1] <= 33 ? 'bad' : ''}">${x[0]} ${fmtNum(x[1], 0)}</i>`).join('') + '</span>' : '';
  /* capital */
  const cap = [];
  let capTop = '';
  const years = (typeof valData !== 'undefined' && valData && valData.proj_years_max) || 7;
  if (cvFin(S.req_cagr) && cvFin(S.hurdle)) {
    const del = S.req_cagr - S.hurdle, bw = S.hurdle_basis || '5y';
    capTop = cmpBars([
      { lab: `Price needs <small>${years}y</small>`, v: S.req_cagr, txt: fmtSigned(S.req_cagr, 1) + '%/yr', cls: 'need' },
      { lab: `Delivered <small>${cmpX(bw)}</small>`, v: del, txt: fmtSigned(del, 1) + '%/yr', cls: 'del' },
    ]) + `<div class="cmp-pills"><span class="cmp-pill ${S.hurdle > 0 ? 'warn' : 'good'}" data-tip="Needed minus delivered revenue growth — positive = the price needs growth to accelerate from its record">${fmtSigned(S.hurdle, 1)}pp hurdle</span>`
      + `<span class="cmp-pill flat">${S.hurdle > 0 ? 'needs acceleration' : 'allows a slowdown'}</span></div>`;
    cap.push(cmpVRow('cap', 'hurdle', S, peers, { label: 'Hurdle' }));
  } else {
    const lens = (cvVm(S.symbol) || {}).lens_auto;
    const vmr = cvSafe(() => cvLensRows([S, ...peers], lens), null);
    const Sv = vmr && vmr[0], Ls = Sv && Sv.vm_lens, def = Ls && typeof VM_LENS_DEF !== 'undefined' ? VM_LENS_DEF[Ls] : null;
    if (def && def.imp && def.del && cvFin(Sv.vm_hurdle) && cvFin(Sv.vm_implied) && cvFin(Sv.vm_delivered)) {
      const dp = def.imp[3] ?? 1, iu = def.imp[2] || '', du = def.del[2] || '', hu = def.unitHur === 'pp' ? 'pp' : def.unitHur === 'yr' ? 'y' : '%';
      const lname = cvSafe(() => vmLensName(Ls), Ls);
      capTop = `<div class="cmp-lens">No reverse DCF (needs positive free cash flow) — <b>${cmpX(lname)}</b> lens</div>`
        + (iu === du      /* same unit: two bars on one scale; different units (a share against a multiple): two figures */
          ? cmpBars([
            { lab: `Price implies <small>${cmpX(def.imp[1] || '')}</small>`, v: Sv.vm_implied, txt: fmtNum(Sv.vm_implied, dp) + cmpX(iu), cls: 'need' },
            { lab: `Delivered <small>${cmpX(def.del[1] || '')}</small>`, v: Sv.vm_delivered, txt: fmtNum(Sv.vm_delivered, dp) + cmpX(du), cls: 'del' },
          ])
          : `<div class="cmp-kv"><div><span class="k">Price implies · ${cmpX(def.imp[1] || '')}</span><b>${fmtNum(Sv.vm_implied, dp)}${cmpX(iu)}</b></div>`
            + `<div><span class="k">Delivered · ${cmpX(def.del[1] || '')}</span><b>${fmtNum(Sv.vm_delivered, def.del[3] ?? dp)}${cmpX(du)}</b></div></div>`)
        + `<div class="cmp-pills"><span class="cmp-pill ${Sv.vm_hurdle > 0 ? 'warn' : 'good'}">${fmtSigned(Sv.vm_hurdle, 1)}${hu} hurdle</span>`
        + (Sv.vm_vdict ? `<span class="cmp-pill flat">${cmpX(String(Sv.vm_vdict))}</span>` : '') + '</div>';
      const same = vmr.slice(1).filter(r => r.vm_lens === Ls && cvFin(r.vm_hurdle)).map(r => r.vm_hurdle);
      cap.push(cmpVRowRaw('Lens hurdle', Sv.vm_hurdle, same, -1, v => fmtSigned(v, 1) + hu, false, null, `peers on the same lens (${same.length})`));
    } else {
      capTop = '<div class="cmp-lens">No reverse DCF (it needs positive free cash flow) and no Models-face lens has a hurdle for it.</div>';
    }
  }
  cap.push(cmpVRow('cap', 'roic_spread', S, peers, { label: 'ROIC − WACC' }));
  cap.push(cmpVRow('cap', 'ev_ebitda_now', S, peers, { label: 'EV / EBITDA', none: 'n/m (EBITDA ≤ 0)' }));
  /* credit */
  const Bs = cmpBd(S), bonds = [];
  let bTop = '';
  if (cvFin(Bs.bd_gs_w) || !isNil(Bs.bd_official_l)) {
    const gap = Bs.bd_gap;
    const rel = !cvFin(gap) ? '' : gap === 0 ? 'in line with the agencies'
      : `${fmtNum(Math.abs(gap), Number.isInteger(gap) ? 0 : 1)} notch${Math.abs(gap) === 1 ? '' : 'es'} ${gap > 0 ? 'harsher' : 'kinder'} than the agencies`;
    const jk = cvSafe(() => (typeof cvJunkPhrase === 'function' ? cvJunkPhrase(Bs.bd_official_l) : ''), '');   // "3 notches above junk" (company.js, 2026-10-07)
    bTop = `<div class="cmp-rate"><span class="k">Official</span>${cvSafe(() => bdRatingHtml(Bs.bd_official_l, Bs.bd_split), cmpX(Bs.bd_official_l || 'NR'))}`
      + (jk ? `<span class="cmp-pill flat" data-tip="Notches to the junk line: BBB-, the investment-grade floor, is 1 above junk; BB+ is the top of junk">${cmpX(jk)}</span>` : '')
      + (isNil(Bs.bd_implied_l) ? '' : `<span class="arr">→</span><span class="k">Market</span>${cvSafe(() => bdRatingHtml(Bs.bd_implied_l), cmpX(Bs.bd_implied_l))}`)
      + (rel ? `<span class="cmp-pill ${gap > 0 ? 'warn' : gap < 0 ? 'good' : 'flat'}">${rel}</span>` : '') + '</div>'
      + (Bs._bdVia ? `<div class="cmp-lens">bond family filed under ${cmpX(dispSym(Bs._bdVia))}, the other line of this company</div>` : '');
    bonds.push(cmpVRow('bonds', 'bd_gs_w', S, peers, { bd: true, label: 'Spread (bp)' }));
  } else {
    const nb = peers.filter(r => cvFin(cmpBd(r).bd_gs_w)).length;
    bTop = `<div class="cmp-none"><b>No priced bonds</b> — the credit market gives no second opinion here · ${nb} of ${N} peers have priced bonds</div>`;
  }
  bonds.push(cmpVRow('fund', 'nd_ebitda', S, peers, { label: 'Net debt / EBITDA', none: 'n/m' }));

  /* the scorecard (opinion at a glance, 2026-11-28) and the card pills read the same group scores as the Peers matrix */
  const M = cmpTry(() => (cmpEnsure(S, P) ? cmpH2hModel() : null), 'scores'), so = (M && M.score.get(S.symbol)) || {};
  const pill = g => (so[g] ? cmpScorePill(g, so[g], M.scRank(g, S.symbol)) : '');
  const score = cmpTry(() => cmpScoreHtml(S, P, 'ov'), 'scorecard') || '';
  const cards = [
    cmpCard('Performance', perf, lines.get('Performance') || '', '', '', pill('perf')),
    cmpCard('Fundamentals', fund, lines.get('Fundamentals') || '', qvgHtml, '', pill('fund')),
    cmpCard('Capital', cap, lines.get('Capital') || '', '', capTop, pill('cap')),
    cmpCard('Credit', bonds, lines.get('Bonds') || '', '', bTop, pill('bonds')),
  ].join('');
  const legend = '<div class="cmp-vleg"><span class="cmp-strip demo"><i style="left:20%"></i><i style="left:35%"></i><i style="left:62%"></i><u style="left:48%"></u><b class="t1" style="left:80%"></b></span>'
    + 'each tick a peer · bar = peer median · dot = this company · <b>better to the right</b> · n/N = rank, 1 = best · hover any row for the numbers</div>';
  const prose = String(d.prose || '').replace(/^\s*<h3>[\s\S]*?<\/h3>/, '');
  return `<div class="cmp-v${txt ? ' is-text' : ''}">${head}${score}<div class="cmp-vcards">${call}<div class="cmp-cards">${cards}</div>${legend}</div><div class="cmp-vtext">${prose}</div></div>`;
}

/* ═════════════════════════════ business profile (2026-09-26) ═════════════════════════════
   What the company does, what it sells and to whom, its moat, its competitors, R&D direction,
   drivers and risks — from data/company_profiles.json (build_company_profiles.py: written from
   public information and the company's own sources, no financial figures). Live figures next to
   it come from TradingView: headcount (scanner) and R&D intensity / revenue per employee
   (fundamentals). A company without a written profile gets the TradingView identity, its closest
   peers (with their one-liners) and a link to its TradingView profile. */
const CMP_PROF = { p: null, d: null };
function cmpProfLoad() {
  if (!CMP_PROF.p) {
    CMP_PROF.p = fetch('data/company_profiles.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => { CMP_PROF.d = d || { rows: {}, emp: {} }; return CMP_PROF.d; });
  }
  return CMP_PROF.p;
}
const cmpProf = s => (CMP_PROF.d && CMP_PROF.d.rows && CMP_PROF.d.rows[s]) || null;
const cmpEmp = s => (CMP_PROF.d && CMP_PROF.d.emp && CMP_PROF.d.emp[s]) || null;
const CMP_IC = {   // 16-px line icons (stroke = currentColor)
  box: 'M21 8l-9-5-9 5v8l9 5 9-5zM3 8l9 5 9-5M12 13v8',
  users: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8',
  shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z',
  target: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20M12 18a6 6 0 1 0 0-12 6 6 0 0 0 0 12M12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4',
  flask: 'M9 3h6M10 3v6L4 19a2 2 0 0 0 2 3h12a2 2 0 0 0 2-3l-6-10V3M7 14h10',
  up: 'M22 7l-8.5 8.5-5-5L2 17M16 7h6v6',
  warn: 'M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01',
  pin: 'M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0zM12 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6',
  cal: 'M3 4h18v18H3zM16 2v4M8 2v4M3 10h18',
  link: 'M15 3h6v6M10 14L21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6',
};
const cmpIc = k => `<svg class="cmp-ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${CMP_IC[k]}"/></svg>`;
function cmpTvProfileUrl(S) {
  const u = cvSafe(() => tvUrl(S.symbol), '');
  const m = /symbol=([^&]+)/.exec(u);
  return m ? 'https://www.tradingview.com/symbols/' + decodeURIComponent(m[1]).replace(':', '-') + '/' : u;
}
function cmpFactsHtml(S, p) {
  const f = [];
  const emp = cmpEmp(S.symbol);
  const sure = p && p.conf !== 'l';                     // a thin profile's HQ / founding year may be inferred: market only
  if (sure && p.hq) f.push([cmpIc('pin'), 'HQ', cmpX(p.hq)]);
  else if (S.region) f.push([cmpIc('pin'), 'Market', cmpX(S.region)]);
  if (sure && p.fy) f.push([cmpIc('cal'), 'Founded', String(p.fy)]);
  if (emp) f.push([cmpIc('users'), 'Employees', fmtInt(emp)]);
  if (cvFin(S.rnd) && S.rnd > 0) f.push([cmpIc('flask'), 'R&amp;D / revenue', fmtNum(S.rnd, 1) + '%']);
  if (cvFin(S.rev_emp) && S.rev_emp > 0) f.push([cmpIc('box'), 'Revenue / employee', cvSafe(() => fmtMoney(S.rev_emp), '$' + fmtInt(S.rev_emp))]);
  if (!f.length) return '';
  return `<div class="cmp-facts" data-tip="Headcount, R&amp;D intensity and revenue per employee: TradingView (scanner and fundamentals), live${p && p.hq ? '; HQ and founding year from the profile' : ''}">`
    + f.map(x => `<div class="f">${x[0]}<span class="k">${x[1]}</span><b>${x[2]}</b></div>`).join('') + '</div>';
}
/* 2026-11-11 (line_status): a rival that stopped trading opens the line that carries it now — the same company
   under a new code (moved) or its buyer (merged) — whether the profile merge already re-pointed it (`was`, the
   chip's third element) or not yet; one with no successor is muted, opens its own page (which says what became
   of it) and cannot be added as a peer. */
function cmpCompChip(nm, sym, S, was) {
  const idx = cvIndex();
  const lx = typeof cvLs === 'function' ? s => cvSafe(() => cvLs(s), null) : () => null;
  let x = sym ? lx(sym) : null;
  if (x && (x.st === 'moved' || x.st === 'merged') && x.to && idx && idx.has(x.to)) { was = sym; sym = x.to; x = lx(sym); }
  const wx = was ? lx(was) : null;
  const dead = !!x && typeof CV_LS_NT !== 'undefined' && CV_LS_NT.has(x.st);
  const inU = sym && idx && idx.has(sym);
  const inPeers = inU && CV.peers && CV.peers.rows.some(r => r.symbol === sym);
  const op = sym && cmpProf(sym);
  const tip = (op && op.one) || (inU ? (idx.get(sym).name || '') : 'not in the Markets universe');
  if (!inU) return `<span class="cmp-cchip off" data-tip="${cmpX(tip)}">${cmpX(nm)}</span>`;
  if (dead) {
    return `<span class="cmp-cchip dead" data-tip="${cmpX(cvLsLine(sym, x))}"><a data-cvgo="${cmpX(sym)}"><b>${cmpX(dispSym(sym))}</b> ${cmpX(nm)}</a>`
      + `<em class="ls">${x.st === 'halted' ? 'suspended' : x.st === 'stale' ? 'no price' : 'stopped'}</em></span>`;
  }
  const wtip = wx ? cvLsLine(was, wx) + ' · ' : '';
  const ftip = x && x.st === 'feed' ? ' · ' + cvLsLine(sym, x) : '';
  return `<span class="cmp-cchip${inPeers ? ' inp' : ''}" data-tip="${cmpX(wtip + tip + (inPeers ? ' · in this peer set' : ' · not in this peer set') + ftip)}">`
    + `<a data-cvgo="${cmpX(sym)}"><b>${cmpX(dispSym(sym))}</b> ${cmpX(nm)}${wx ? `<em class="ls">${wx.st === 'merged' ? 'merged' : 'new code'}</em>` : ''}</a>`
    + (inPeers ? '<i class="dot" aria-label="in this peer set"></i>'
      : `<button type="button" data-cmp-addpeer="${cmpX(sym)}" aria-label="Add ${cmpX(dispSym(sym))} to the peer set" data-tip="Add to this company's peer set">+</button>`)
    + '</span>';
}
function cmpBizHtml(S, P) {
  const p = cmpProf(S.symbol);
  const tvp = cmpTvProfileUrl(S);
  if (!p) {
    /* no written profile: the identity TradingView gives, the closest peers with their one-liners */
    const vm = cvSafe(() => cvVm(S.symbol), null) || {};
    const chain = [S.sector, vm.industry, vm.route ? cvSafe(() => cvRouteName(vm.route), vm.route) : null].filter(Boolean);
    const near = (P ? P.rows : []).slice(0, 6);
    return `<div class="cmp-bhead"><h3>Business</h3><span class="cmp-conf l">no written profile yet</span></div>`
      + (chain.length ? `<div class="cmp-chain">${chain.map(c => `<span>${cmpX(c)}</span>`).join('<i>›</i>')}</div>` : '')
      + cmpFactsHtml(S, null)
      + (near.length ? `<div class="cmp-bsec"><div class="cmp-bl">${cmpIc('target')}Closest peers <em>what they do</em></div><div class="cmp-near">`
        + near.map(r => { const op = cmpProf(r.symbol); return `<div class="n"><a data-cvgo="${cmpX(r.symbol)}"><b>${cmpX(dispSym(r.symbol))}</b></a><span>${cmpX(op ? op.one : (r.name || ''))}</span></div>`; }).join('')
        + '</div></div>' : '')
      + `<p class="cmp-bfoot">Profiles cover your watchlists, their competitors and the larger listings in Asia and elsewhere; this one is not written yet. `
      + `<a href="${cmpX(tvp)}" target="_blank" rel="noopener">Company profile on TradingView ↗</a></p>`;
  }
  const moatW = p.moat && p.moat.w || 'none';
  const seg = ['none', 'narrow', 'wide'].map(w => `<i class="${w === moatW ? 'on ' + w : ''}"></i>`).join('');
  const prod = (p.prod || []).map(([n, core]) => `<span class="cmp-tag${core ? ' core' : ''}"${core ? ' data-tip="a core revenue driver"' : ''}>${cmpX(n)}</span>`).join('');
  const cust = (p.cust || []).map(n => `<span class="cmp-tag c">${cmpX(n)}</span>`).join('');
  const seenC = new Set();                          // two rivals that became one company (PSKY, WBD → SKYD): one chip
  const comp = (p.comp || []).map(([n, s, w]) => {
    const x = s && typeof cvLs === 'function' ? cvSafe(() => cvLs(s), null) : null;
    const k = (x && (x.st === 'moved' || x.st === 'merged') && x.to) || s;
    if (k && seenC.has(k)) return '';
    if (k) seenC.add(k);
    return cmpCompChip(n, s, S, w);
  }).join('');
  const list = (a, cls, ic) => (a || []).length ? `<ul class="cmp-ul ${cls}">${a.map(x => `<li>${ic}<span>${cmpX(x)}</span></li>`).join('')}</ul>` : '<span class="muted">—</span>';
  const conf = { h: ['h', 'high confidence'], m: ['m', 'medium confidence'], l: ['l', 'thin — partly unverified'] }[p.conf] || ['m', ''];
  if ((p.src || []).length) conf[1] += ' · sourced';
  const srcs = (p.src || []).map(u => { let h = u; try { h = new URL(u).hostname.replace(/^www\./, ''); } catch (e) { /* keep */ } return `<a href="${cmpX(u)}" target="_blank" rel="noopener">${cmpX(h)} ↗</a>`; }).join(' · ');
  const sec = (ic, lab, body, cls) => `<div class="cmp-bsec${cls ? ' ' + cls : ''}"><div class="cmp-bl">${cmpIc(ic)}${lab}</div>${body}</div>`;
  /* the page header already carries the one-liner (cmpOneHtml), so the card opens one level deeper:
     how the business earns its money (`more`). A thin profile never headlines the page, so its card
     keeps the one-liner; a profile without a second paragraph opens straight on the chips. */
  const lead = p.conf === 'l' ? `<p class="cmp-one">${cmpX(p.one)}</p>`
    : p.more ? `<p class="cmp-more" data-tip="How the business earns its money and what carries it — written from public information, no figures">${cmpX(p.more)}</p>` : '';
  /* the lead sits inside the header row (title · paragraph · confidence chip) so it uses the card's full width */
  return `<div class="cmp-bhead${lead ? ' lead' : ''}"><h3>Business</h3>${lead}<span class="cmp-conf ${conf[0]}" data-tip="How sure the profile is: written from public information${(p.src || []).length ? ' and checked against the company’s own pages' : ''}">${conf[1]}</span></div>`
    + (p.conf === 'l' ? '<p class="cmp-thin">Thin profile — little public information was available, so only the basics are filled and even those may be inferred. Verify before relying on it (TradingView profile link below).</p>' : '')
    + (p.us ? `<div class="cmp-us" data-tip="The closest US-listed business, for orientation — not a valuation comparison"><span>≈ US</span>${cmpX(p.us)}</div>` : '')
    + ((p.chain || []).length ? `<div class="cmp-chain">${p.chain.map(c => `<span>${cmpX(c)}</span>`).join('<i>›</i>')}</div>` : '')
    + cmpFactsHtml(S, p)
    + '<div class="cmp-bgrid">'
    + sec('box', 'Products &amp; segments', prod ? `<div class="cmp-tags">${prod}</div>` : '<span class="muted">—</span>')
    + sec('users', 'Customers &amp; end markets', cust ? `<div class="cmp-tags">${cust}</div>` : '<span class="muted">—</span>')
    + sec('shield', 'Moat', `<div class="cmp-moat"><span class="cmp-mw ${moatW}">${moatW}</span><span class="cmp-meter">${seg}</span>`
      + `${((p.moat && p.moat.src) || []).map(x => `<span class="cmp-tag m">${cmpX(x)}</span>`).join('')}</div>`
      + (p.moat && p.moat.why ? `<p class="cmp-why">${cmpX(p.moat.why)}</p>` : ''))
    + sec('target', 'Competitors <em>click to open · + adds to the peer set</em>', comp ? `<div class="cmp-tags">${comp}</div>` : '<span class="muted">—</span>')
    + sec('flask', 'R&amp;D and what comes next', list(p.rd, 'rd', '<i class="b">◆</i>'))
    + sec('up', 'Drivers <span class="sl">/</span> risks', `<div class="cmp-ud">${list(p.up, 'up', '<i class="b">▲</i>')}${list(p.dn, 'dn', '<i class="b">▼</i>')}</div>`)
    + '</div>'
    + `<p class="cmp-bfoot">Written from public information${srcs ? ' and the company’s own sources: ' + srcs : ''} · profile as of ${cmpX((CMP_PROF.d && CMP_PROF.d.as_of) || '')}`
    + ` · <a href="${cmpX(tvp)}" target="_blank" rel="noopener">TradingView profile ↗</a></p>`;
}
/* the header line under the company name: what it does + its US analogue */
function cmpOneHtml(S) {
  const p = S && cmpProf(S.symbol);
  if (!p || !p.one || p.conf === 'l') return '<div class="cv-one" id="cv-one"></div>';   // a thin profile never headlines the page
  return `<div class="cv-one" id="cv-one"><span class="t">${cmpX(p.one)}</span>${p.us ? `<span class="us">≈ US: ${cmpX(p.us)}</span>` : ''}</div>`;
}
function cmpBizRender(S, P) {
  const box = cvQ('cv-biz');
  if (!box || !S) return;
  const paint = () => {
    if (!CV.S || CV.S.symbol !== S.symbol) return;
    const b = cvQ('cv-biz');
    if (b) b.innerHTML = cmpTry(() => cmpBizHtml(S, CV.peers || P), 'business') || '<h3>Business</h3><p class="cv-note">The profile could not be built.</p>';
    const one = cvQ('cv-one');
    if (one) one.outerHTML = cmpOneHtml(S);
  };
  if (CMP_PROF.d) paint(); else cmpProfLoad().then(paint);
}

/* ═════════════════════════════ events (delegated; the page is rebuilt per company) ═════════════════════════════ */
/* ═════════════════════════════ pin any company ═════════════════════════════
   The pin box searches the whole Markets universe (every listing company.js can open). Empty
   box = the unpinned peers, as the old select listed them; typed = exact ticker, ticker
   prefix, name prefix, name word, then anywhere — peers first inside each tier, then size. */
function cmpFindIdx() {
  const idx = cvIndex();
  if (!idx) return null;
  if (CMP.fxOf !== idx) {
    CMP.fx = [];
    for (const r of idx.values()) {
      const t = dispSym(r.symbol).toLowerCase();
      CMP.fx.push({ r, t, b: t.replace(/\.[a-z]+$/, ''), n: ' ' + String(r.name || '').toLowerCase() });
    }
    CMP.fxOf = idx;
  }
  return CMP.fx;
}
function cmpFind(q) {
  const fx = cmpFindIdx();
  if (!fx || !CMP.S || !CMP.P) return [];
  const taken = new Set([CMP.S.symbol, ...CMP.pins]);
  q = String(q || '').trim().toLowerCase();
  if (!q) return CMP.P.rows.filter(r => !taken.has(r.symbol)).map(r => ({ r, peer: true }));
  const out = [];
  for (const o of fx) {
    if (taken.has(o.r.symbol)) continue;
    const t = o.t === q || o.b === q ? 0 : o.t.startsWith(q) ? 1 : o.n.startsWith(' ' + q) ? 2 : o.n.includes(' ' + q) ? 3 : o.n.includes(q) || o.t.includes(q) ? 4 : -1;
    if (t < 0) continue;
    const peer = CMP.peerIds.has(o.r.symbol);
    out.push({ r: o.r, peer, k: t * 2 + (peer ? 0 : 1) });
  }
  out.sort((a, b) => a.k - b.k || (b.r.mcap || 0) - (a.r.mcap || 0));
  return out.slice(0, 12);
}
function cmpSuggShow(inp, open) {
  const box = inp && inp.parentElement && inp.parentElement.querySelector('.cmp-sugg');
  if (!box) return;
  if (!open) { box.hidden = true; inp.setAttribute('aria-expanded', 'false'); return; }
  const q = inp.value.trim(), list = cmpFind(q);
  box.innerHTML = !list.length
    ? `<span class="none">${q ? 'No listing matches — the universe is the Markets tab (liquid names, 22 markets)' : 'Every peer is pinned — type a ticker or name to search all companies'}</span>`
    : (q ? '' : '<span class="hd">Peers — or type to search every company</span>') + list.map((o, i) => {
      const r = o.r, meta = [r.region, cvFin(r.mcap) && r.mcap > 0 ? fmtMoney(r.mcap) : ''].filter(Boolean).join(' · ');
      return `<span class="o${i ? '' : ' on'}" role="option" data-cmp-pick="${cmpX(r.symbol)}"><b>${cmpX(dispSym(r.symbol))}</b>`
        + `<span class="nm">${cmpX(cvShortName(r.name || ''))}</span><span class="mt">${cmpX(meta)}</span>${o.peer ? '<em>peer</em>' : ''}</span>`;
    }).join('');
  box.hidden = false;
  inp.setAttribute('aria-expanded', 'true');
}
function cmpPick(sym, refocus) {
  if (!sym) return;
  cmpTogglePin(sym);
  if (refocus) { const i = document.querySelector('#cv-cmp [data-cmp-find]'); if (i && !i.disabled) i.focus(); }
}
document.addEventListener('input', e => {
  const t = e.target;
  if (t && t.matches && t.matches('#cv-cmp [data-cmp-find]')) cmpSuggShow(t, true);
});
document.addEventListener('keydown', e => {
  const t = e.target;
  if (!t || !t.matches || !t.matches('#cv-cmp [data-cmp-find]')) return;
  const box = t.parentElement.querySelector('.cmp-sugg');
  if (e.key === 'Escape') { if (box && !box.hidden) { e.preventDefault(); cmpSuggShow(t, false); } else t.blur(); return; }
  if (e.key === 'ArrowDown' && box && box.hidden) { e.preventDefault(); cmpSuggShow(t, true); return; }
  if (!box || box.hidden) return;
  const opts = [...box.querySelectorAll('[data-cmp-pick]')];
  if (!opts.length) return;
  let i = opts.findIndex(o => o.classList.contains('on'));
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    i = e.key === 'ArrowDown' ? Math.min(opts.length - 1, i + 1) : Math.max(0, i - 1);
    opts.forEach((o, j) => o.classList.toggle('on', j === i));
    opts[i].scrollIntoView({ block: 'nearest' });
  } else if (e.key === 'Enter') {
    e.preventDefault();
    cmpPick((opts[i] || opts[0]).dataset.cmpPick, true);
  }
});
document.addEventListener('mousedown', e => {           // keep the box focused while an option is clicked
  if (e.target && e.target.closest && e.target.closest('#cv-cmp .cmp-sugg')) e.preventDefault();
});
document.addEventListener('focusout', e => {
  const t = e.target;
  if (t && t.matches && t.matches('#cv-cmp [data-cmp-find]')) cmpSuggShow(t, false);
});

document.addEventListener('click', e => {
  const t = e.target;
  if (!t || !t.closest) return;
  const vt = t.closest('[data-cmp-vt]');
  if (vt) {
    const on = vt.dataset.cmpVt === 'text';
    cvLsSet(CMP_LS_VTXT, on ? '1' : '0');
    const box = vt.closest('.cmp-v');
    if (box) { box.classList.toggle('is-text', on); box.querySelectorAll('[data-cmp-vt]').forEach(b => b.classList.toggle('on', b === vt)); }
    return;
  }
  const ap = t.closest('[data-cmp-addpeer]');
  if (ap && CV.S) {                                       // a named competitor joins this company's peer set
    e.preventDefault(); e.stopPropagation();
    const s = ap.dataset.cmpAddpeer, ed = cvPeerEdits(CV.S.symbol);
    ed.rm = ed.rm.filter(x => x !== s);
    if (!ed.add.includes(s)) ed.add.push(s);
    cvPeerEditsSave(CV.S.symbol, ed);
    cvRepaintPeers();
    return;
  }
  if (!t.closest('#cv-cmp, #cv-peers')) return;
  const hs = t.closest('[data-h2h-sort]');                // the Peers matrix (Summary face + row options): sort, rows, markets, pin a row
  if (hs) {
    const st = cmpH2hState(), k = hs.dataset.h2hSort;
    if (st.sort === k) st.best = !st.best; else { st.sort = k; st.best = true; }
    cmpH2hSave(); cmpH2hPaint(); return;
  }
  const hr = t.closest('[data-h2h-rows]');
  if (hr) { cmpH2hState().rows = hr.dataset.h2hRows; cmpH2hSave(); cmpH2hPaint(); return; }
  if (t.closest('[data-h2h-bymkt]')) { const st = cmpH2hState(); st.byMkt = !st.byMkt; cmpH2hSave(); cmpH2hPaint(); return; }
  if (t.closest('[data-h2h-medonly]')) {                  // fold every market to its median row, or open them all
    const st = cmpH2hState(), root = cvQ('cv-tw');
    st.foldM = st.foldM.length ? [] : [...(root ? root.querySelectorAll('[data-h2h-foldm]') : [])].map(e => e.dataset.h2hFoldm);
    cmpH2hSave(); cmpH2hPaint(); return;
  }
  const fm = t.closest('[data-h2h-foldm]');
  if (fm) {
    const st = cmpH2hState(), k = fm.dataset.h2hFoldm, i = st.foldM.indexOf(k);
    if (i >= 0) st.foldM.splice(i, 1); else st.foldM.push(k);
    cmpH2hSave(); cmpH2hPaint(); return;
  }
  const hg = t.closest('[data-h2h-grp]');
  if (hg) { cmpH2hState().grp = hg.dataset.h2hGrp; cmpH2hSave(); cmpH2hPaint(); return; }
  const pr = t.closest('[data-cmp-pinrow]');
  if (pr) { e.preventDefault(); cmpTogglePin(pr.dataset.cmpPinrow); return; }
  const pk = t.closest('[data-cmp-pick]');
  if (pk) { cmpPick(pk.dataset.cmpPick, false); return; }
  if (t.matches('[data-cmp-find]')) { cmpSuggShow(t, true); return; }
  const gr = t.closest('[data-cmp-grp]');
  if (gr) { CMP.grp = gr.dataset.cmpGrp; cvLsSet(CMP_LS_GRP, CMP.grp); cmpApplyGrp(); return; }
  const un = t.closest('[data-cmp-unpin]');
  if (un) { e.preventDefault(); cmpTogglePin(un.dataset.cmpUnpin); return; }
  if (t.closest('[data-cmp-clear]')) { CMP.pins = []; cmpSavePins(); cmpRepaint(); return; }
  const rs = t.closest('[data-cmp-reset]');
  if (rs) {
    const id = rs.dataset.cmpReset, c = CMP_CHARTS.find(x => x.id === id);
    delete cmpAxes()[id];
    cvLsSet(CMP_LS_AXES, JSON.stringify(cmpAxes()));
    const fig = rs.closest('.cmp-panel');
    if (fig && c) {
      fig.querySelectorAll('[data-cmp-ax]').forEach(s => { s.innerHTML = cmpOptsHtml(s.dataset.cmpAx === 'x' ? c.x : c.y); });
      rs.hidden = true;
      cmpTry(() => cmpScatter(fig.querySelector('.cmp-plot'), c, fig.querySelector('.cmp-note')), 'reset ' + id);
    }
  }
});
document.addEventListener('change', e => {
  const t = e.target;
  if (!t || !t.closest || !t.closest('#cv-cmp')) return;
  if (t.matches('[data-cmp-ax]')) {
    const id = t.dataset.cmpP, c = CMP_CHARTS.find(x => x.id === id);
    if (!c) return;
    const a = cmpAxes(), cur = cmpAx(c);
    cur[t.dataset.cmpAx] = t.value;
    if (cur.x === c.x && cur.y === c.y) delete a[id]; else a[id] = cur;
    cvLsSet(CMP_LS_AXES, JSON.stringify(a));
    const fig = t.closest('.cmp-panel'), rs = fig && fig.querySelector('.cmp-reset');
    if (rs) rs.hidden = cmpIsDefault(c);
    if (fig) cmpTry(() => cmpScatter(fig.querySelector('.cmp-plot'), c, fig.querySelector('.cmp-note')), 'axes ' + id);
  }
});
/* hovering a chip or a table column lights the company up in every chart */
document.addEventListener('mouseover', e => {
  const t = e.target;
  if (!t || !t.closest) return;
  const el = t.closest('#cmp-pinbar [data-s], #cmp-h2h tr[data-s], .cmp-poskey [data-s]');
  if (el) cmpSetHov(el.dataset.s);
});
document.addEventListener('mouseout', e => {
  const t = e.target;
  if (!t || !t.closest) return;
  const el = t.closest('#cmp-pinbar [data-s], #cmp-h2h tr[data-s], .cmp-poskey [data-s]');
  if (el && !(e.relatedTarget && el.contains(e.relatedTarget))) cmpSetHov(null);
});
