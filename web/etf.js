/* etf.js — the ETFs tab (2026-11-03, lane etf-C). Spec: state/briefs/etf-dashboard.md (§3 pages, §4 page specs, §5 metric
   definitions, §7 data contract, §8 the owner's UI rules).

   WHAT. Every US-listed ETF and ETN (~6,100 primary listings, leveraged and inverse included) on pages that teach as they
   show. Summary (the landing page, #etf): one verdict sentence, six numbers, a segment / theme heat map, a rotation
   quadrant, the month's biggest flows, the strongest trends (descriptive, never a forecast) and new launches. Screener
   (#etf/screener): the whole universe as one dense matrix in six column groups, on total or price return. Themes & sectors:
   the taxonomy (asset class → segment → theme) with money and median returns. Leveraged & inverse: daily-reset funds grouped
   by what they multiply, with the decay they really delivered. Holders: which ETFs hold a stock in their top 10. Compare:
   2–6 funds side by side. Tracked: funds tracked in this browser, return since added against SPY. Fund page (#etf/f/SPY):
   one fund in depth. ⓘ Guide is a drawer ("ETFs in five minutes" + a glossary of every column), never a page.

   CHROME. At most two lines of filters. Line 1 (every page, sticky with the page bar): asset class · leverage · scope
   (Main = AUM ≥ $100M | All) · search (ticker, name, issuer, index, theme — and holdings once the holders index is in).
   Line 2 only on Screener: column group · Total | Price. Every other filter is a COLUMN filter: a column's NAME opens sort +
   filter — text columns list their values as tick boxes with counts (ticks are ORed), number and date columns list ranges
   with counts plus a typed min / max and presets. Active filters show once, as removable pills on one line. Page, global
   filters, column filters, sorts, column group, basis, the selected funds and the chart range live in the address, so a
   link reproduces the view. Two lists live in this browser only: the Cockpit's shared ✓ shortlist (app.js SHORTLIST — a
   consequence-free mark; ★ stays the paper-trade action and is not used here) and the Tracked list (localStorage
   "etf-tracked": the data date and the fund's / SPY's levels when it was added).

   DATA. web/data/etf.json (columnar, dict-encoded strings; pipeline/build_etf.py) paints every page. A fund's profile —
   description, top 10, sector / region / asset exposure, weekly total-return and price series — is in
   web/data/etf/p/NN.json (NN = the row's pb bucket, two digits), fetched on demand; web/data/etf/holders.json (the reverse
   index of the top 10s) loads for Holders and for holding search. Every fetch goes through window.fetch, so dfetch.js
   serves the content-addressed URLs on the public site; a file the public hash map does not list is treated as not built.
   Returns are FRACTIONS everywhere (0.12 = +12%); $ are plain numbers. A null is an expected state: it paints "—" with a tip
   that says why (too young for the window, or not served). A missing shard or holders file paints one line. No fair value,
   target, rating or consensus anywhere (owner rule).

   MARKETS (phase 2, 2026-11-06, state/briefs/etf-asia.md). etf.json carries the US funds and a "markets" list (US JP KR TW HK
   IN: name, flag, fund counts, as_of, trading currency, US$ rate, benchmark, cash fund, file). Each other market's funds are in
   web/data/etf/m/<ID>.json (the same columnar shape, its own dicts), fetched the first time a page needs that market and merged
   into the one row store (re-encoded into etf.json's column order, dict strings decoded). Keys: US funds keep the plain ticker
   (SPY); others are TICKER.MK (069500.KR, NIFTYBEES.IN) — the suffix says which file a link needs. The market chips lead
   filter line 1 (US default; address mk=jp; All = every market). Returns, prices and 52-week / average distances are in the
   fund's own trading currency; AUM, flows and $/day are US$ at that market's as-of rate. Main scope = AUM ≥ $100M, or — where
   AUM is not served (India) or the line is a cross-listing of a US fund (xl, whose AUM is the whole fund and is never summed) —
   ≥ $1M traded a day. Every comparison stays inside a fund's own market: its benchmark (SPY · NIFTYBEES · 069500 · 2800 ·
   0050 · 1306), its group median, its cheaper twin, its alternatives.

   HOOK. Zero app.js edits: a classic script after app.js that registers TABS.etf as a virtual custom tab (the TABS.mrm /
   TABS.ipo idiom). Delegated click / keydown / input listeners on #table-wrap carry every interaction (no per-row
   listeners); window hashchange carries links and back / forward; a window keydown closes the drawer or a column menu on
   Escape. window.__etf is the only global. Installation is all-or-nothing. */
(function () {
  'use strict';
  const PRE = (typeof window.__etf === 'object' && window.__etf) ? window.__etf : null;
  if (PRE && PRE.installed) return;
  /* app.js declares its globals with const / let / function: bindings, not window properties — test each by name */
  let have = false;
  try { have = typeof TABS === 'object' && TABS !== null && typeof state === 'object' && state !== null && typeof render === 'function' && typeof switchTab === 'function' && typeof esc === 'function' && typeof DATA_DIR === 'string'; } catch (e) { have = false; }
  if (!have) { console.warn('etf.js: app.js globals missing — ETFs tab not installed'); return; }
  const TAB = 'etf';
  const wrap = document.getElementById('table-wrap');
  if (!wrap) { console.warn('etf.js: #table-wrap missing — ETFs tab not installed'); return; }
  if (TABS[TAB]) { console.warn('etf.js: TABS.etf is already defined — left untouched'); return; }
  const API = PRE || {};

  /* ─────────────────────────── vocabularies ─────────────────────────── */
  const PAGES = [
    ['summary', 'Summary', 'where money and leadership are moving: verdict, six numbers, heat map, rotation, flows, strongest trends, new launches'],
    ['screener', 'Screener', 'every fund in one dense table — a column name sorts and filters; a row click marks it ✓'],
    ['themes', 'Themes & sectors', 'asset class → segment → theme: funds, money and median returns, one row per node'],
    ['leveraged', 'Leveraged & inverse', 'daily-reset funds grouped by what they multiply, and the decay they really delivered'],
    ['holders', 'Holders', 'which ETFs hold a stock in their top 10, how much, and the most-held stocks'],
    ['compare', 'Compare', '2–6 funds side by side: facts, returns, risk, cost, chart, top-10 overlap, sectors'],
    ['tracked', 'Tracked', 'funds you track in this browser: return since you added them against their benchmark (SPY for US funds)'],
  ];
  const PAGE_IDS = PAGES.map(p => p[0]);
  const ACS = [['all', 'All'], ['equity', 'Equity'], ['bonds', 'Bonds'], ['commodities', 'Commodities'], ['crypto', 'Crypto'], ['other', 'Other']];
  const AC_IDS = ACS.map(a => a[0]);
  const LVS = [['plain', 'Plain'], ['lev', 'Leveraged & inverse'], ['all', 'All']];
  const LV_IDS = LVS.map(a => a[0]);
  const MAIN_AUM = 1e8, CLOSE_AUM = 25e6, MAIN_DV = 1e6;
  /* markets: the chip order (All last), and what a market is called when the file's list leaves a field out.
     [name, short, flag, currency, benchmark key, benchmark's index] */
  const MK_ORDER = ['US', 'JP', 'KR', 'TW', 'HK', 'IN'];
  const MK_DEF = { US: ['United States', 'US', '🇺🇸', 'USD', 'SPY', ''], JP: ['Japan', 'Japan', '🇯🇵', 'JPY', '1306.JP', 'TOPIX'],
    KR: ['South Korea', 'Korea', '🇰🇷', 'KRW', '069500.KR', 'KOSPI 200'], TW: ['Taiwan', 'Taiwan', '🇹🇼', 'TWD', '0050.TW', 'Taiwan 50'],
    HK: ['Hong Kong', 'Hong Kong', '🇭🇰', 'HKD', '2800.HK', 'Hang Seng'], IN: ['India', 'India', '🇮🇳', 'INR', 'NIFTYBEES.IN', 'Nifty 50'] };
  const mkOrd = id => { const i = MK_ORDER.indexOf(id); return i < 0 ? 99 : i; };
  const CGS = [['perf', 'Performance'], ['risk', 'Risk'], ['flows', 'Flows & size'], ['cost', 'Cost & income'], ['profile', 'Profile'], ['trend', 'Trend']];
  const CG_IDS = CGS.map(a => a[0]);
  const CRS = [['1y', '1Y'], ['5y', '5Y'], ['max', 'Max']];
  const CR_IDS = CRS.map(a => a[0]);
  const HMW = [['r1w', '1W'], ['r1m', '1M'], ['r3m', '3M'], ['rytd', 'YTD'], ['r1y', '1Y'], ['r3y', '3Y']];
  const HM_IDS = HMW.map(a => a[0]);
  /* the tables on each page — only these write their filters and sorts into the address */
  const PT = { summary: ['tnd', 'new'], screener: ['scr'], themes: ['thm'], leveraged: ['lev'], holders: ['hld', 'mh'], compare: [], tracked: ['trk'], fund: [] };
  const TRACK_KEY = 'etf-tracked';
  const SHOW0 = 100;   // first paint: 100 rows keeps a full repaint under ~150 ms in Chrome (lane C timing)
  /* windows: [suffix, label, years (null = computed)] — total return r<sfx>, price return p<sfx> (brief §5) */
  const WIN = [['1d', '1D', 1 / 365], ['1w', '1W', 7 / 365], ['2w', '2W', 14 / 365], ['3w', '3W', 21 / 365], ['1m', '1M', 1 / 12], ['3m', '3M', 0.25],
    ['6m', '6M', 0.5], ['ytd', 'YTD', null], ['1y', '1Y', 1], ['2y', '2Y', 2], ['3y', '3Y', 3], ['5y', '5Y', 5], ['10y', '10Y', 10], ['15y', '15Y', 15], ['sl', 'Since launch', null]];
  const WIN_BY = {};
  for (const w of WIN) WIN_BY[w[0]] = w;
  const PERYEAR = ['2y', '3y', '5y', '10y', '15y', 'sl'];
  /* a fixed set of colour slots for overlaid series — never red / green (they mean gain / loss here) and never the orange the
     reference lines use */
  const SLOTS = 6;

  /* ─────────────────────────── state (the address is its store; the two browser lists are not state) ─────────────────────────── */
  const S = {
    page: 'summary', fund: '',
    mk: 'US',              // the market chip: a market id, or 'ALL'
    ac: 'all', lv: 'all', sc: 'main', q: '',
    cg: 'perf', bs: 't', sl: false,
    sel: [],               // Compare: the funds, in order
    hs: '',                // Holders: the stock (a TradingView symbol, or what was typed)
    cr: '1y',              // the chart range on the fund page and Compare
    hm: 'r3m',             // Summary: the heat map's sort window
    f: {}, sort: {}, show: {},   // column filters, sorts and rows shown, per table id
    menu: null,            // the open column menu: { t, k, lo, hi, find, err }
    drawer: false, fold: {},
  };

  /* ─────────────────────────── primitives ─────────────────────────── */
  const fin = v => typeof v === 'number' && isFinite(v);
  const nil = v => v === null || v === undefined || (typeof v === 'number' && !isFinite(v));
  const str = v => (nil(v) || typeof v === 'object') ? '' : String(v);
  const E = s => esc(str(s));
  /* tip() escapes — hand it RAW text */
  const tip = t => t ? ` data-tip="${E(t)}"` : '';
  const na = t => `<span class="etf-na"${tip(t || 'not served by the source for this fund')}>—</span>`;
  const MINUS = '−';
  const finOr = v => fin(v) ? v : null;
  const arr = a => Array.isArray(a) ? a : [];
  const blankV = v => nil(v) || v === '' || (Array.isArray(v) && !v.length);
  /* a fast fixed-decimals formatter with thousands separators (Intl is ~10× slower and runs thousands of times a paint) */
  function fnum(v, d) {
    if (!fin(v)) return '—';
    const s = Math.abs(v).toFixed(d), i = s.indexOf('.'), ip = i < 0 ? s : s.slice(0, i), fp = i < 0 ? '' : s.slice(i);
    let o = ip;
    if (ip.length > 3) { o = ''; for (let k = ip.length; k > 0; k -= 3) o = ip.slice(Math.max(0, k - 3), k) + (o ? ',' + o : ''); }
    return (v < 0 && Number(s) !== 0 ? MINUS : '') + o + fp;
  }
  const num = (v, d) => fnum(v, d === undefined ? 0 : d);
  const pdig = a => a < 100 ? 1 : 0;
  /* a fraction as a signed percent: +4.1% · −62.0% · +245% */
  function sp(v, d) {
    if (!fin(v)) return '—';
    const a = Math.abs(v * 100), dd = d !== undefined ? d : pdig(a), s = fnum(a, dd);
    return (Number(a.toFixed(dd)) === 0 ? '' : v > 0 ? '+' : MINUS) + s + '%';
  }
  /* a share 0..1 as a percent, no sign: 71% · 0.09% */
  const pc = (v, d) => fin(v) ? fnum(v * 100, d === undefined ? 0 : d) + '%' : '—';
  const ppt = v => fin(v) ? sp(v).replace('%', ' pp') : '—';
  const ink = v => !fin(v) || Math.abs(v) < 1e-12 ? '' : v > 0 ? 'bull' : 'bear';
  const plural = (n, w, ws) => num(n, 0) + ' ' + (n === 1 ? w : (ws || w + 's'));
  const safeUrl = u => (typeof u === 'string' && /^https?:\/\/[^\s"'<>]+$/i.test(u)) ? u : null;
  /* $1.26B · $84.1M · −$310B — three significant figures */
  function abbr(v, sym) {
    if (!fin(v)) return '—';
    const a = Math.abs(v), s = (v < 0 ? MINUS : '') + (sym === undefined ? '$' : sym);
    const f = (x, u) => s + (x >= 100 ? fnum(x, 0) : x >= 10 ? fnum(x, 1) : fnum(x, 2)) + u;
    if (a >= 1e12) return f(a / 1e12, 'T');
    if (a >= 1e9) return f(a / 1e9, 'B');
    if (a >= 1e6) return f(a / 1e6, 'M');
    if (a >= 1e3) return f(a / 1e3, 'K');
    return s + fnum(a, 0);
  }
  const usd = v => abbr(v, '$');
  const usdS = v => !fin(v) ? '—' : (v > 0 ? '+' : '') + abbr(v, '$');
  const pad2 = n => (n < 10 ? '0' : '') + n;
  /* medians, never means; quantiles by linear interpolation over the sorted finite values */
  function quant(a, q) {
    const v = a.filter(fin).sort((x, y) => x - y), n = v.length;
    if (!n) return null;
    const p = (n - 1) * q, i = Math.floor(p), f = p - i;
    return i + 1 < n ? v[i] + (v[i + 1] - v[i]) * f : v[i];
  }
  const median = a => quant(a, 0.5);
  const sum = a => { let s = 0; for (const v of a) if (fin(v)) s += v; return s; };
  /* a sum that is null when nothing is known (India serves no AUM: "$0" would be a wrong number, "—" is the truth) */
  const sumN = a => { let s = 0, n = 0; for (const v of a) if (fin(v)) { s += v; n++; } return n ? s : null; };
  /* crc32 — the bucket rule (brief §7: pb = crc32(s) % 64) when a row carries no pb */
  let CRC = null;
  function crc32(s) {
    if (!CRC) { CRC = []; for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; CRC[n] = c >>> 0; } }
    let c = 0xFFFFFFFF;
    const b = typeof TextEncoder === 'function' ? new TextEncoder().encode(String(s)) : String(s).split('').map(ch => ch.charCodeAt(0) & 255);
    for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8);
    return (c ^ 0xFFFFFFFF) >>> 0;
  }

  /* ─────────────────────────── dates (the data's session day is "today") ─────────────────────────── */
  const DAY = 86400e3;
  function parseD(s) {
    if (typeof s !== 'string') return null;
    const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(s);
    if (!m) return null;
    const t = Date.UTC(+m[1], +m[2] - 1, +m[3]);
    return isFinite(t) ? t : null;
  }
  const iso = t => new Date(t).toISOString().slice(0, 10);
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const fmtDY = s => { const t = parseD(s); if (t === null) return '—'; const d = new Date(t); return d.getUTCDate() + ' ' + MON[d.getUTCMonth()] + ' ' + d.getUTCFullYear(); };
  const fmtMY = t => { const d = new Date(t); return MON[d.getUTCMonth()] + ' ' + d.getUTCFullYear(); };
  function today() {
    const o = API.now;
    if (typeof o === 'string' && parseD(o) !== null) return parseD(o);
    if (D.asOfT !== null) return D.asOfT;
    const d = new Date(Date.now() + 8 * 3600e3);
    return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
  }
  function ageH(s) { const t = Date.parse(typeof s === 'string' ? s : ''); return isFinite(t) ? (Date.now() - t) / 3600e3 : null; }
  /* a date column value: "YYYY-MM-DD", or epoch seconds / ms from a source that kept TradingView's launch_date as is */
  function dateStr(v) {
    if (typeof v === 'string') return parseD(v) !== null ? v.slice(0, 10) : null;
    if (fin(v) && v > 0) { const t = v < 1e11 ? v * 1000 : v; return iso(t); }
    return null;
  }

  /* ─────────────────────────── data: etf.json, the profile shards, the holders index ─────────────────────────── */
  const D = { st: undefined, bad: '', v: 0, cols: [], ci: Object.create(null), dict: Object.create(null), meta: {}, rows: [], bySym: new Map(),
    as_of: '', asOfT: null, gen: '', n: 0, bench: {}, tax: [], summary: {}, basis: {}, thSeg: new Map(), segAc: new Map(), idxOf: new Map(), close: null,
    mk: new Map(), mkIds: [], chip: new Map(), plain: new Map() };
  const H = { data: undefined, loading: null, v: 0, codes: null, wc: new Map() };
  const SH = new Map();                    // bucket → { data: undefined | null | object, loading }
  const PV = { v: 0 };                     // bumped when any shard lands
  let LOADING = null;
  /* the public build inlines a map of every data file it ships (dfetch.js): a file it does not list is not there */
  function unpublished(file) {
    try { const m = window.__DATA_HASHES; return !!(m && m.files && typeof m.files === 'object' && !Object.prototype.hasOwnProperty.call(m.files, file)); } catch (e) { return false; }
  }
  const okMain = d => !!d && typeof d === 'object' && Array.isArray(d.cols) && Array.isArray(d.rows) && d.cols.indexOf('s') >= 0;
  function loadMain() {
    if (D.st !== undefined) return Promise.resolve(D.st);
    if (LOADING) return LOADING;
    LOADING = fetch(DATA_DIR + 'etf.json', { cache: 'no-store' })
      .then(res => { if (!res.ok) throw new Error('HTTP ' + res.status); return res.json(); })
      .then(d => {
        if (!okMain(d)) { D.bad = 'not in the shape the tab reads (cols / rows / an "s" column)'; D.st = 'bad'; return D.st; }
        decode(d); D.st = 'ok'; return D.st;
      })
      .catch(err => { D.bad = (err && err.message) || 'unreadable'; D.st = /^HTTP 404/.test(D.bad) || /^HTTP/.test(D.bad) ? 'missing' : 'bad'; return D.st; })
      .then(st => { LOADING = null; if (state.tab === TAB) rerender(); return st; });
    return LOADING;
  }
  /* one market's file (etf/m/<ID>.json), fetched once, the first time a page needs it; st: undefined (not asked) · 'ok' ·
     'missing' (not built, or the public build does not ship it) · 'bad' (unreadable) */
  function loadMarket(id) {
    const M = D.mk.get(id);
    if (!M) return Promise.resolve('missing');
    if (M.st !== undefined) return Promise.resolve(M.st);
    if (M.loading) return M.loading;
    if (!M.file || unpublished(M.file)) { M.st = 'missing'; M.bad = 'not published'; return Promise.resolve(M.st); }
    M.loading = fetch(DATA_DIR + M.file, { cache: 'no-store' })
      .then(res => { if (!res.ok) throw new Error('HTTP ' + res.status); return res.json(); })
      .then(d => {
        if (D.mk.get(id) !== M) return 'missing';
        if (!okMain(d)) { M.bad = 'not in the shape the tab reads'; M.st = 'bad'; return M.st; }
        merge(d, M); M.st = 'ok'; return M.st;
      })
      .catch(err => { M.bad = (err && err.message) || 'unreadable'; M.st = /^HTTP/.test(M.bad) ? 'missing' : 'bad'; return M.st; })
      .then(st => { M.loading = null; if (state.tab === TAB) rerender(); return st; });
    return M.loading;
  }
  function loadHolders() {
    if (H.data !== undefined) return Promise.resolve(H.data);
    if (H.loading) return H.loading;
    if (unpublished('etf/holders.json')) { H.data = null; H.v++; return Promise.resolve(null); }
    H.loading = fetch(DATA_DIR + 'etf/holders.json', { cache: 'no-store' })
      .then(res => res.ok ? res.json() : null)
      .then(d => (d && typeof d === 'object' && d.h && typeof d.h === 'object' && !Array.isArray(d.h)) ? d : null)
      .catch(() => null)
      .then(d => { H.data = d; H.codes = null; H.wc = new Map(); H.v++; H.loading = null; GC.clear(); if (state.tab === TAB) rerender(); return d; });
    return H.loading;
  }
  function shard(b) {
    let e = SH.get(b);
    if (!e) { e = { data: undefined, loading: null }; SH.set(b, e); }
    if (e.data !== undefined || e.loading) return e;
    const file = 'etf/p/' + pad2(b) + '.json';
    if (unpublished(file)) { e.data = null; return e; }
    e.loading = fetch(DATA_DIR + file, { cache: 'no-store' })
      .then(res => res.ok ? res.json() : null)
      .then(d => (d && typeof d === 'object' && !Array.isArray(d)) ? d : null)
      .catch(() => null)
      .then(d => { e.data = d; e.loading = null; PV.v++; if (state.tab === TAB) rerender(); return d; });
    return e;
  }

  /* ── decode: keep the columnar rows as arrays (fast), read a cell through its column index, decode dict strings on read ── */
  const truthy = v => v === 1 || v === true || v === '1' || v === 'true' || v === 'Y' || v === 'yes';
  function V(r, k) {
    const i = D.ci[k];
    if (i === undefined) return null;
    const v = r[i];
    if (v === null || v === undefined) return null;
    const dc = D.dict[k];
    if (dc && typeof v === 'number') { const s = dc[v]; return s === undefined || s === null ? null : s; }
    if (typeof v === 'number' && !isFinite(v)) return null;
    return v;
  }
  const NV = (r, k) => { const v = V(r, k); return typeof v === 'number' ? (isFinite(v) ? v : null) : (typeof v === 'string' && v.trim() !== '' && isFinite(+v) ? +v : null); };
  const SV = (r, k) => { const v = V(r, k); return typeof v === 'string' ? v.trim() : fin(v) ? String(v) : ''; };
  function acBucket(s) {
    const l = String(s || '').toLowerCase();
    if (/equit|stock/.test(l)) return 'equity';
    if (/bond|fixed|income|treasur|credit|debt/.test(l)) return 'bonds';
    if (/commod/.test(l)) return 'commodities';
    if (/crypto|digital|bitcoin|ether/.test(l)) return 'crypto';
    return 'other';
  }
  function levOf(v) {
    if (fin(v)) return v;
    if (typeof v === 'string') { const m = /(-|−)?\s*(\d+(?:\.\d+)?)/.exec(v); if (m) return (m[1] ? -1 : 1) * Number(m[2]); }
    return 1;
  }
  function decode(d) {
    D.cols = d.cols.slice();
    D.ci = Object.create(null);
    D.cols.forEach((c, i) => { if (typeof c === 'string') D.ci[c] = i; });
    D.dict = Object.create(null);
    if (d.dict && typeof d.dict === 'object') for (const k of Object.keys(d.dict)) if (Array.isArray(d.dict[k])) D.dict[k] = d.dict[k].map(x => (x === null || x === undefined) ? null : String(x));
    D.meta = d.meta && typeof d.meta === 'object' && !Array.isArray(d.meta) ? d.meta : {};
    D.as_of = typeof d.as_of === 'string' ? d.as_of.slice(0, 10) : '';
    D.asOfT = parseD(D.as_of);
    D.gen = typeof d.generated === 'string' ? d.generated : '';
    D.bench = d.bench && typeof d.bench === 'object' ? d.bench : {};
    D.tax = Array.isArray(d.taxonomy) ? d.taxonomy : [];
    D.summary = d.summary && typeof d.summary === 'object' ? d.summary : {};
    D.close = ['c', 'close', 'px', 'last'].find(k => D.ci[k] !== undefined) || null;
    D.basis = d.basis && typeof d.basis === 'object' ? d.basis : {};
    /* the asset-class switch: the file's own chip map ({"Other": ["Currency", …]}) wins over the name rules */
    const chip = new Map();
    if (d.ac_chips && typeof d.ac_chips === 'object') for (const [lab, L] of Object.entries(d.ac_chips)) { const id = String(lab).toLowerCase(); if (AC_IDS.includes(id)) for (const a of arr(L)) chip.set(String(a), id); }
    D.chip = chip;
    D.rows = []; D.bySym = new Map(); D.n = 0;
    D.thSeg = new Map(); D.segAc = new Map(); D.idxOf = new Map(); D.plain = new Map();
    mkList(d);
    addRows(d.rows, 'US', D.asOfT);
    D.v++;
    cacheReset();
  }
  const cacheReset = () => { GC.clear(); agReset(); PEER.clear(); CHEAP.clear(); };
  /* the markets list (etf.json "markets"): a file without one is the US alone — no chips */
  function mkSet(M, m) {
    const fv = (k, v) => { if (v !== null && v !== undefined && v !== '') M[k] = v; };
    fv('name', str(m.name)); fv('short', str(m.short)); fv('flag', str(m.flag)); fv('cur', str(m.cur).toUpperCase());
    fv('n', finOr(m.n)); fv('nMain', finOr(m.n_main)); fv('aum', finOr(m.aum_usd)); fv('fx', finOr(m.fx_usd));
    const a = str(m.as_of).slice(0, 10);
    if (parseD(a) !== null) { M.as_of = a; M.asOfT = parseD(a); }
    if (m.bench && typeof m.bench === 'object') M.bench = m.bench;
    if (m.rf && typeof m.rf === 'object') M.rf = m.rf;
  }
  function mkList(d) {
    D.mk = new Map();
    const L = arr(d.markets).filter(m => m && typeof m === 'object' && /^[A-Za-z]{2}$/.test(str(m.id)));
    if (!L.some(m => str(m.id).toUpperCase() === 'US')) L.unshift({ id: 'US' });
    for (const m of L) {
      const id = str(m.id).toUpperCase();
      if (D.mk.has(id)) continue;
      const def = MK_DEF[id] || [id, id, '', '', '', ''];
      const f = typeof m.file === 'string' && /^etf\/m\/[A-Za-z]{2}\.json$/.test(m.file) ? m.file : 'etf/m/' + id + '.json';
      const M = { id, name: def[0], short: def[1], flag: def[2], cur: def[3], n: null, nMain: null, aum: null, fx: id === 'US' ? 1 : null,
        as_of: id === 'US' ? D.as_of : '', asOfT: id === 'US' ? D.asOfT : null, bench: null, rf: null,
        file: id === 'US' ? null : f, st: id === 'US' ? 'ok' : undefined, loading: null, bad: '', summary: id === 'US' ? D.summary : {}, basis: id === 'US' ? D.basis : {} };
      mkSet(M, m);
      D.mk.set(id, M);
    }
    D.mkIds = [...D.mk.keys()].sort((a, b) => mkOrd(a) - mkOrd(b) || (a < b ? -1 : 1));
  }
  /* one market's file into the row store: its rows re-encoded into etf.json's column order (dict strings decoded — V passes
     a string through), columns etf.json lacks appended (shorter rows read null there) */
  function merge(d, M) {
    const mc = d.cols.map(c => (typeof c === 'string' ? c : null));
    for (const c of mc) if (c && D.ci[c] === undefined) { D.ci[c] = D.cols.length; D.cols.push(c); }
    const md = d.dict && typeof d.dict === 'object' ? d.dict : {};
    const plan = [];
    mc.forEach((c, j) => { if (c) plan.push([j, D.ci[c], Array.isArray(md[c]) ? md[c] : null, !!D.dict[c]]); });
    const W = D.cols.length, rows = [];
    for (const r of d.rows) {
      if (!Array.isArray(r)) continue;
      const o = new Array(W).fill(null);
      for (const [j, i, dc, mainDict] of plan) {
        let v = r[j];
        if (v === null || v === undefined) continue;
        if (dc && typeof v === 'number') { v = dc[v]; if (v === null || v === undefined) continue; v = String(v); }
        else if (mainDict && typeof v === 'number') v = String(v);
        o[i] = v;
      }
      rows.push(o);
    }
    const mm = arr(d.markets).find(x => x && str(x.id).toUpperCase() === M.id);
    if (mm) mkSet(M, mm);
    if (M.asOfT === null) { const a = typeof d.as_of === 'string' ? d.as_of.slice(0, 10) : ''; if (parseD(a) !== null) { M.as_of = a; M.asOfT = parseD(a); } }
    M.summary = d.summary && typeof d.summary === 'object' ? d.summary : {};
    M.basis = d.basis && typeof d.basis === 'object' ? d.basis : (M.summary.basis || {});
    if (d.bench && typeof d.bench === 'object') for (const [k, b] of Object.entries(d.bench)) if (b && typeof b === 'object' && !D.bench[k]) D.bench[k] = b;
    addRows(rows, M.id, M.asOfT !== null ? M.asOfT : D.asOfT);
    D.v++;
    cacheReset();
  }
  /* Main scope (decision 6): AUM ≥ $100M; a line with no AUM, or a cross-listing (whose AUM is the whole fund), on ≥ $1M a day */
  const mainOf = (aum, dv, xl) => (!xl && fin(aum)) ? aum >= MAIN_AUM : fin(dv) && dv >= MAIN_DV;
  function addRows(src, mk, t0) {
    const rows = D.rows, by = D.bySym;
    for (const r of src) {
      if (!Array.isArray(r)) continue;
      const s = SV(r, 's').toUpperCase();
      if (!s || by.has(s)) continue;
      const ln = dateStr(V(r, 'ln'));
      let age = null;
      if (ln && t0 !== null) age = Math.max(0, (t0 - parseD(ln)) / (365.25 * DAY));
      else { const a = NV(r, 'age'); if (fin(a)) { const u = D.meta.age && D.meta.age.unit ? String(D.meta.age.unit).toLowerCase() : ''; age = /^d/.test(u) ? a / 365.25 : a; } }
      const ac = SV(r, 'ac'), seg = SV(r, 'seg'), th = SV(r, 'th'), lev = levOf(V(r, 'lev'));
      const cm = SV(r, 'mk').toUpperCase(), rmk = D.mk.has(cm) ? cm : mk, xl = SV(r, 'xl').toUpperCase(), aum = NV(r, 'aum');
      let pb = NV(r, 'pb');
      if (!fin(pb) || pb < 0 || pb > 63) pb = crc32(s) % 64;
      r.$ = { s, mk: rmk, xl, ln, age, ac, seg, th, lev, plain: lev === 1, acb: D.chip.get(ac) || acBucket(ac), aum, own: xl ? null : aum, main: mainOf(aum, NV(r, 'dv30'), xl),
        pb: Math.round(pb), grp: th || seg || ac || '',
        hay: [s, SV(r, 'n'), SV(r, 'iss'), SV(r, 'br'), SV(r, 'idx'), th, seg, ac, SV(r, 'geo'), SV(r, 'isin')].join(' ').toLowerCase() };
      rows.push(r);
      by.set(s, r);
      /* which segments / asset classes a theme or segment name sits under — a filter names the parent only when the name repeats */
      if (th) { if (!D.thSeg.has(th)) D.thSeg.set(th, new Set()); D.thSeg.get(th).add(ac + '|' + seg); }
      if (seg) { if (!D.segAc.has(seg)) D.segAc.set(seg, new Set()); D.segAc.get(seg).add(ac); }
      /* the same index is matched inside one market only (decision 8) */
      const ix = SV(r, 'idx').toLowerCase();
      if (ix) { const k = rmk + '|' + ix; if (!D.idxOf.has(k)) D.idxOf.set(k, []); D.idxOf.get(k).push(r); }
      const code = s.replace(/\.[A-Z]{2}$/, '');
      if (code !== s) { if (!D.plain.has(code)) D.plain.set(code, []); D.plain.get(code).push(r); }
    }
    D.n = rows.length;
  }
  const rowOf = s => D.bySym.get(String(s || '').toUpperCase()) || null;
  /* ── markets ── */
  const mkOf = id => D.mk.get(id) || null;
  const mkName = id => { const M = mkOf(id); return M ? M.name : str(id); };
  const mkShort = id => { const M = mkOf(id); return M ? M.short : str(id); };
  /* the market a key belongs to: TICKER.MK for a market in the list, else the US */
  function keyMk(s) {
    const t = str(s).toUpperCase(), i = t.lastIndexOf('.');
    if (i > 0) { const m = t.slice(i + 1); if (m !== 'US' && D.mk.has(m)) return m; }
    return 'US';
  }
  const loaded = () => D.mkIds.filter(id => (mkOf(id) || {}).st === 'ok');
  /* the markets the list pages show, and whether that is more than one (then a Market column appears) */
  const mkView = () => S.mk === 'ALL' ? loaded() : [S.mk];
  const multi = () => S.mk === 'ALL' && loaded().length > 1;
  const curOf = r => SV(r, 'cur').toUpperCase() || (mkOf(r.$.mk) || {}).cur || 'USD';
  const rowT = r => { const M = mkOf(r.$.mk); return M && M.asOfT !== null ? M.asOfT : today(); };
  const mkAsOf = id => { const M = mkOf(id); return (M && M.as_of) || D.as_of; };
  /* a market's benchmark (decision 7): the list's bench block, else the default; lab = what a tip calls it */
  function benchOf(m) {
    const M = mkOf(m) || mkOf('US'), b = M && M.bench, def = MK_DEF[m] || MK_DEF.US;
    let s = str(b && b.s).toUpperCase() || def[4] || 'SPY';
    if (m !== 'US' && !rowOf(s) && rowOf(s + '.' + m)) s = s + '.' + m;
    const code = s.replace(/\.[A-Z]{2}$/, '');
    return { s, code, lab: m === 'US' || !def[5] ? code : def[5] + ' (' + code + ')', n: str(b && b.n) };
  }
  /* a benchmark value: the file's bench block first, else the benchmark's own row */
  function benchV(k, m) {
    const s = benchOf(m || 'US').s, b = D.bench && D.bench[s];
    if (b && typeof b === 'object' && fin(b[k])) return b[k];
    const r = rowOf(s);
    return r ? NV(r, k) : null;
  }
  /* the markets a column tip speaks for: the one given (a fund page), the one in view, or every market under All */
  const tipMks = m => m ? [m] : S.mk === 'ALL' ? (loaded().length ? loaded() : ['US']) : [S.mk];
  const curLab = id => id === 'US' ? 'US$' : ((mkOf(id) || {}).cur || id);
  function curNote(m) {
    const ids = tipMks(m);
    if (ids.length === 1) return ids[0] === 'US' ? 'In US$.' : `In ${curLab(ids[0])}, the fund's trading currency.`;
    return `In each fund's trading currency (${ids.map(id => (id === 'US' ? 'USD for the US' : curLab(id) + ' for ' + mkShort(id))).join(', ')}) — never converted.`;
  }
  function usdNote(m) {
    const ids = tipMks(m).filter(id => id !== 'US');
    if (!ids.length) return 'in US$';
    if (ids.length === 1) { const M = mkOf(ids[0]) || {}; return `in US$ at the ${fmtDY(M.as_of)} exchange rate` + (fin(M.fx) && M.fx > 0 ? ` (1 ${M.cur} = US$${String(Number(M.fx.toPrecision(3)))})` : ''); }
    return 'in US$ at each market\'s as-of exchange rate';
  }
  function benchNote(m) {
    const ids = tipMks(m);
    if (ids.length === 1) return benchOf(ids[0]).lab;
    return 'its market\'s benchmark (' + ids.map(id => benchOf(id).lab + (id === 'US' ? ' for US funds' : ' for ' + mkShort(id))).join(', ') + ')';
  }
  function rfNote(m) {
    const ids = tipMks(m), one1 = id => { const M = mkOf(id) || {}, rf = M.rf; if (id === 'US') return 'T-bills (BIL)'; if (rf && str(rf.tv)) return 'cash (' + str(rf.tv).replace(/^[^:]*:/, '') + ')'; return 'zero — no local cash fund has a clean 3-year history'; };
    return ids.length === 1 ? one1(ids[0]) : 'its market\'s cash rate (' + ids.map(id => one1(id) + (id === 'US' ? ' in the US' : ' in ' + mkShort(id))).join('; ') + ')';
  }
  const lastClose = r => D.close ? NV(r, D.close) : null;
  /* a price in the fund's own currency: $412.10 · 34,250 KRW */
  const pxTxt = (r, v) => { if (!fin(v)) return '—'; const c = curOf(r); return c === 'USD' ? '$' + fnum(v, 2) : fnum(v, v >= 1000 ? 0 : 2) + ' ' + c; };

  /* ── the holders index: TradingView symbol → [[etf, weight]]; a word of the search finds funds by a holding ── */
  function hCodes() {
    if (H.codes || !H.data) return H.codes;
    const out = [], names = H.data.names && typeof H.data.names === 'object' ? H.data.names : {};
    for (const k of Object.keys(H.data.h)) {
      const i = k.indexOf(':'), code = (i < 0 ? k : k.slice(i + 1)).toUpperCase();
      out.push([k, code, str(names[k]).toLowerCase()]);
    }
    H.codes = out;
    return out;
  }
  const wNorm = w => (fin(w) ? (w > 1.0001 ? w / 100 : w) : null);
  function heldBy(word) {
    if (!H.data) return null;
    const W = String(word).toUpperCase(), wl = String(word).toLowerCase();
    if (H.wc.has(W)) return H.wc.get(W);
    const set = new Set();
    for (const [k, code, nm] of hCodes()) {
      if (code === W || code.replace(/[.\-_]/g, '') === W.replace(/[.\-_]/g, '') || (wl.length >= 4 && nm && nm.includes(wl))) for (const e of arr(H.data.h[k])) if (Array.isArray(e) && e[0]) set.add(String(e[0]).toUpperCase());
    }
    H.wc.set(W, set);
    return set;
  }

  /* ─────────────────────────── the row pools (global filters), memoised per data version ─────────────────────────── */
  const GC = new Map();
  const words = q => String(q || '').toLowerCase().split(/\s+/).filter(Boolean).slice(0, 8);
  /* o: { mk, ac, lv, sc, q } — undefined takes the global value; 'ALL' / 'all' / '' switch a filter off */
  function pool(o) {
    o = o || {};
    const mk = o.mk !== undefined ? o.mk : S.mk, ac = o.ac !== undefined ? o.ac : S.ac, lv = o.lv !== undefined ? o.lv : S.lv, sc = o.sc !== undefined ? o.sc : S.sc, q = o.q !== undefined ? o.q : S.q;
    const W = words(q);
    const key = [D.v, H.v, mk, ac, lv, sc, W.join(' ')].join('|');
    if (GC.has(key)) return GC.get(key);
    if (W.length && H.data === undefined) loadHolders();
    const hb = W.map(w => (w.length >= 2 ? heldBy(w) : null));
    const out = [];
    for (const r of D.rows) {
      const x = r.$;
      if (mk !== 'ALL' && x.mk !== mk) continue;
      if (ac !== 'all' && x.acb !== ac) continue;
      if (lv === 'plain' && !x.plain) continue;
      if (lv === 'lev' && x.plain) continue;
      if (sc === 'main' && !x.main) continue;
      let ok = true;
      for (let i = 0; i < W.length; i++) { if (x.hay.indexOf(W[i]) >= 0) continue; const h = hb[i]; if (h && h.has(x.s)) continue; ok = false; break; }
      if (ok) out.push(r);
    }
    if (GC.size > 40) GC.clear();
    GC.set(key, out);
    return out;
  }
  /* medians are taken over plain funds (a 3× fund would distort a segment's median) unless Leveraged & inverse is chosen */
  const medPool = rows => (S.lv === 'lev' ? rows : rows.filter(r => r.$.plain));
  const leafKey = r => r.$.ac + '|' + r.$.seg + '|' + r.$.th;
  /* the leaves (asset class | segment | theme) of a pool, memoised on the pool array itself (pool() hands back the same array
     for the same filters, so a repaint reuses the grouping) */
  let AG = new WeakMap();
  const agReset = () => { AG = new WeakMap(); };
  function leaves(rows) {
    let m = AG.get(rows);
    if (m) return m;
    m = new Map();
    for (const r of rows) {
      const k = leafKey(r);
      if (!m.has(k)) m.set(k, { k, ac: r.$.ac, seg: r.$.seg, th: r.$.th, acb: r.$.acb, rows: [] });
      m.get(k).rows.push(r);
    }
    AG.set(rows, m);
    return m;
  }
  /* the peer group of a fund for "segment median": its theme when it has ≥ 5 plain funds with the value, else its segment —
     always inside the fund's own market (decision 8) */
  const PEER = new Map();
  function peerMedian(r, k) {
    const mk = r.$.s + '|' + k;
    if (PEER.has(mk)) return PEER.get(mk);
    const plain = pool({ mk: r.$.mk, ac: 'all', lv: 'plain', sc: 'all', q: '' });
    const byTh = r.$.th ? plain.filter(x => x.$.th === r.$.th && x.$.seg === r.$.seg && fin(NV(x, k))) : [];
    let out;
    if (byTh.length >= 5) out = { v: median(byTh.map(x => NV(x, k))), n: byTh.length, lab: r.$.th, rows: byTh };
    else {
      const bySeg = r.$.seg ? plain.filter(x => x.$.seg === r.$.seg && x.$.ac === r.$.ac && fin(NV(x, k))) : [];
      out = bySeg.length >= 3 ? { v: median(bySeg.map(x => NV(x, k))), n: bySeg.length, lab: r.$.seg, rows: bySeg }
        : { v: null, n: bySeg.length || byTh.length, lab: r.$.th || r.$.seg || 'its segment', rows: [] };
    }
    if (PEER.size > 2000) PEER.clear();
    PEER.set(mk, out);
    return out;
  }

  /* ─────────────────────────── units: cell text, pill text, typed input ─────────────────────────── */
  /* pct = signed fraction · pp = signed fraction shown in percentage points · frac = unsigned fraction · cap = capture ratio ·
     usd = $ · usdf = signed $ (flows) · usd0 = whole dollars · x = plain ratio · num / int = plain number · yrs = years · date */
  const PCTU = { pct: 1, pp: 1, frac: 1, cap: 1 };
  /* [text, small unit, ink class] — the unit is printed small after the number */
  function fmtParts(u, v, dp) {
    if (u === 'date') return [str(v), '', ''];
    if (!fin(v)) return ['—', '', ''];
    if (u === 'pct' || u === 'pp') {
      const a = Math.abs(v * 100), d = dp !== undefined ? dp : pdig(a), s = fnum(a, d), z = Number(a.toFixed(d)) === 0;
      return [(z ? '' : v > 0 ? '+' : MINUS) + s, u === 'pp' ? ' pp' : '%', z ? '' : ink(v)];
    }
    if (u === 'frac') return [fnum(v * 100, dp !== undefined ? dp : Math.abs(v) < 0.01 ? 2 : 1), '%', ''];
    if (u === 'cap') return [fnum(v * 100, 0), '%', ''];
    if (u === 'usd' || u === 'usdf') {
      const t = abbr(v, '$'), m = /^(.*?)([KMBT]?)$/.exec(t);
      return [(u === 'usdf' && v > 0 ? '+' : '') + m[1], m[2], u === 'usdf' ? ink(v) : ''];
    }
    if (u === 'usd0') return ['$' + fnum(v, v < 10 ? 2 : 0), '', ''];
    if (u === 'x') return [fnum(v, dp !== undefined ? dp : 2), '', ''];
    if (u === 'yrs') return [fnum(v, v < 10 ? 1 : 0), ' y', ''];
    if (u === 'int') return [fnum(v, 0), '', ''];
    return [fnum(v, dp !== undefined ? dp : (Number.isInteger(v) ? 0 : 1)), '', ''];
  }
  function fmtCell(u, v, dp) {
    const [t, un, cls] = fmtParts(u, v, dp);
    return `<span class="etf-v${cls ? ' ' + cls : ''}">${E(t)}${un ? `<small>${E(un)}</small>` : ''}</span>`;
  }
  const fmtTxt = (u, v, dp) => { const [t, un] = fmtParts(u, v, dp); return t + un; };
  const trimN = v => String(Number(Number(v).toPrecision(8)));
  function edgeFmt(u, v) {
    const t = x => String(Number(Number(x).toPrecision(3)));
    if (u === 'pct') return v === 0 ? '0%' : (v > 0 ? '+' : MINUS) + t(Math.abs(v) * 100) + '%';
    if (u === 'pp') return v === 0 ? '0 pp' : (v > 0 ? '+' : MINUS) + t(Math.abs(v) * 100) + ' pp';
    if (u === 'frac' || u === 'cap') return t(v * 100) + '%';
    if (u === 'usd' || u === 'usdf') return (u === 'usdf' && v > 0 ? '+' : '') + abbr(v, '$').replace(/\.0+([KMBT])$/, '$1');
    if (u === 'usd0') return '$' + t(v);
    if (u === 'yrs') return t(v) + ' y';
    return (v < 0 ? MINUS : '') + t(Math.abs(v));
  }
  const HINT = { pct: 'in % — 10 means +10%, −5 means −5%', pp: 'in percentage points — −5 means −5 pp', frac: 'in % — 0.2 means 0.2%',
    cap: 'in % — 100 means 100%', usd: 'in $M — or 250M, 1.5B', usdf: 'in $M, signed — −100 means −$100M (1.5B works)', usd0: 'in $', x: 'a plain number — 1.2',
    num: 'a plain number', int: 'a whole number', yrs: 'in years — 3 means 3 years', date: 'YYYY-MM-DD, or a year' };
  function dispU(u, v) {
    if (u === 'date') return str(v);
    if (!fin(v)) return '';
    if (PCTU[u]) return trimN(v * 100);
    if (u === 'usd' || u === 'usdf') return trimN(v / 1e6);
    return trimN(v);
  }
  /* text typed into a range box → the raw value: '' → null, unreadable → undefined */
  function parseU(u, s) {
    const t = str(s).trim();
    if (!t) return null;
    if (u === 'date') { if (/^\d{4}$/.test(t)) return t + '-01-01'; return /^\d{4}-\d\d-\d\d$/.test(t) && parseD(t) !== null ? t : undefined; }
    const m = /^([+−-])?\s*\$?\s*(\d*\.?\d+)\s*([kmbt%×x]|pp|y)?$/i.exec(t.replace(/,/g, ''));
    if (!m) return undefined;
    let v = parseFloat(m[2]);
    if (m[1] && m[1] !== '+') v = -v;
    const suf = (m[3] || '').toLowerCase(), mul = { k: 1e3, m: 1e6, b: 1e9, t: 1e12 };
    if (PCTU[u]) v /= 100;
    else if (u === 'usd' || u === 'usdf') v *= mul[suf] || 1e6;
    else if (mul[suf]) v *= mul[suf];
    return isFinite(v) ? v : undefined;
  }
  const ageTxt = a => !fin(a) ? '—' : a < 1 / 12 ? Math.max(1, Math.round(a * 365.25)) + ' days' : a < 1 ? Math.round(a * 12) + ' months' : fnum(a, a < 10 ? 1 : 0) + ' years';
  const needTxt = y => y < 1 / 12 ? Math.round(y * 365) + ' days' : y < 1 ? Math.round(y * 12) + ' months' : y + (y === 1 ? ' year' : ' years');
  const levTxt = l => !fin(l) ? '' : (l < 0 ? MINUS : '') + String(Number(Math.abs(l).toPrecision(3))) + '×';

  /* ─────────────────────────── the fund columns (brief §5 / §7) ─────────────────────────── */
  /* col = { k, lab, u, t 'num'|'text'|'date', tipD, get(r), html(r), fv(r) (tick values), sk(r) (sort key), bar 's'|'u'|'r', pre [[label, {lo, hi}]],
             lad [edges], need (years of history, or fn), why(r), dp, d0 'asc'|'desc', id (sticky identity), cls } */
  const C = {};
  function col(k, lab, u, tipD, o) {
    const c = Object.assign({ k, lab, u, tipD, t: u === 'text' ? 'text' : u === 'date' ? 'date' : 'num' }, o || {});
    if (!c.get) c.get = c.t === 'text' ? (r => SV(r, k) || null) : c.t === 'date' ? (r => dateStr(V(r, k))) : (r => NV(r, k));
    C[k] = c;
    return c;
  }
  const ctip = c => c.tipD || (D.meta[c.k] && typeof D.meta[c.k].tip === 'string' ? D.meta[c.k].tip : '') || c.lab;
  function whyNull(r, c) {
    if (c.why) { const w = c.why(r); if (w) return w; }
    const need = typeof c.need === 'function' ? c.need(r) : c.need, x = r && r.$;
    if (x && fin(need) && fin(x.age) && x.age + 2 / 365 < need) return `too young — launched ${fmtDY(x.ln)}, ${ageTxt(x.age)} ago; ${c.lab} needs ${needTxt(need)} of history`;
    if (x && fin(need) && !fin(x.age)) return 'not served — and the launch date is unknown, so it cannot say whether the fund is too young';
    if (x && BARK.test(c.k) && truthy(V(r, 'rb'))) return `not served yet — until this fund's daily history is built its figures come from TradingView, which has no ${c.lab} figure for it`;
    return c.nullTip || 'not served by the source for this fund';
  }
  /* the columns the daily-history job fills (TradingView's own figures cover only some windows) */
  const BARK = /^(r|p|a)(1d|1w|2w|3w|1m|3m|6m|ytd|1y|2y|3y|5y|10y|15y|sl)$|^(vol1y|mdd1y|mdd5y|mdda|cdd|beta1y|corr1y|shp3y|srt3y|upc3y|dnc3y|mom|dec1m|dec3m|dec1y|fxu1y|gap1y)$/;
  const RET_PRE = [['Up', { lo: 0, hi: null }], ['Down', { lo: null, hi: 0 }], ['≥ +10%', { lo: 0.1, hi: null }], ['≤ −10%', { lo: null, hi: -0.1 }]];
  /* the Total | Price switch belongs to the Screener; every other page reads total return */
  const basis = () => (S.page === 'screener' && S.bs === 'p' ? 'p' : 't');
  const perfGet = sfx => r => NV(r, (basis() === 'p' ? 'p' : 'r') + sfx);
  function perYear(r, sfx) {
    const yrs = sfx === 'sl' ? r.$.age : WIN_BY[sfx][2], b = basis();
    if (b === 't') { const a = NV(r, 'a' + sfx); if (fin(a)) return a; }
    const c = NV(r, (b === 'p' ? 'p' : 'r') + sfx);
    if (!fin(c) || !fin(yrs) || yrs < 1 || c <= -1) return null;
    return Math.pow(1 + c, 1 / yrs) - 1;
  }
  const basisWord = () => basis() === 'p' ? 'Price return' : 'Total return';
  for (const [sfx, lab, yrs] of WIN) {
    const def = sfx === 'sl' ? 'since the fund\'s first trading day' : sfx === 'ytd' ? 'since the last session of last year' : 'over ' + lab;
    col('r' + sfx, sfx === 'sl' ? 'Since launch' : lab, 'pct', null, {
      get: perfGet(sfx), bar: 's', pre: RET_PRE, need: sfx === 'ytd' ? (r => (today() - Date.UTC(new Date(today()).getUTCFullYear(), 0, 1)) / (365.25 * DAY)) : yrs,
      tipF: m => `${basisWord()} ${def}: ` + (basis() === 'p' ? 'price change only, dividends left out.' : 'price change plus dividends reinvested.') +
        (sfx === 'sl' ? '' : ' R = level today ÷ level on the last session on or before the start − 1; blank when the fund is younger than the window.') + ' ' + curNote(m),
    });
  }
  for (const sfx of PERYEAR) {
    const y = WIN_BY[sfx][2];
    col('a' + sfx, (sfx === 'sl' ? 'Since launch' : WIN_BY[sfx][1]) + ' /yr', 'pct', null, {
      get: r => perYear(r, sfx), bar: 's', pre: RET_PRE, need: sfx === 'sl' ? 1 : y,
      why: sfx === 'sl' ? (r => fin(r.$.age) && r.$.age < 1 ? 'under a year old — a since-launch return is not annualised' : '') : null,
      tipF: m => `${basisWord()} per year (compound annual growth) ${sfx === 'sl' ? 'since launch' : 'over ' + WIN_BY[sfx][1]}: (1 + total)^(1/years) − 1. ` +
        `+10%/yr for 3 years is +33.1% in all.` + (sfx === 'sl' ? ' Compares funds of different ages.' : '') + ' ' + curNote(m),
    });
  }
  col('s', 'Ticker', 'text', 'the fund\'s ticker — click it for the fund page; click anywhere else on the row to ✓ shortlist it', {
    id: true, get: r => r.$.s, d0: 'asc', html: r => tkHtml(r) });
  col('n', 'Name', 'text', 'the fund\'s name — hover for the issuer', { d0: 'asc', cls: 'etf-nmc',
    html: r => `<span class="etf-nm"${tip(SV(r, 'n') + (SV(r, 'iss') ? ' · ' + SV(r, 'iss') : ''))}>${E(SV(r, 'n'))}</span>` });
  col('mk', 'Market', 'text', 'the market the fund is listed in — its returns are in that market\'s currency, its AUM and flows in US$', { d0: 'asc',
    get: r => mkShort(r.$.mk) || null, html: r => { const M = mkOf(r.$.mk) || {}; return `<span class="etf-mkc"${tip((M.name || r.$.mk) + ' — trades in ' + curOf(r) + '; data as of ' + fmtDY(M.as_of))}>${E(M.flag || '')} ${E(M.short || r.$.mk)}</span>`; } });
  col('grp', 'Theme', 'text', 'the fund\'s theme — or its segment when it has no theme (asset class → segment → theme)', { d0: 'asc', cls: 'etf-grc',
    get: r => r.$.grp || null, html: r => `<span${tip([r.$.ac, r.$.seg, r.$.th].filter(Boolean).join(' › '))}>${E(r.$.grp)}</span>` });
  const MAIN_TXT = 'Main scope keeps funds of $100M or more — and, where AUM is not served (India) or the line is a cross-listing, funds trading $1M or more a day';
  col('aum', 'AUM', 'usd', 'assets under management: the money in the fund, in US$. ' + MAIN_TXT, { bar: 'r',
    tipF: m => `assets under management: the money in the fund, ${usdNote(m)}. A cross-listing (↔) carries the whole fund's AUM, so totals leave it out. ${MAIN_TXT}`,
    why: r => r.$.xl ? '' : r.$.mk === 'IN' ? 'TradingView serves no AUM for Indian ETFs — Main scope uses $/day instead' : '',
    pre: [['≥ $100M', { lo: 1e8, hi: null }], ['≥ $1B', { lo: 1e9, hi: null }], ['≥ $10B', { lo: 1e10, hi: null }]] });
  /* risk */
  col('vol1y', 'Vol 1Y', 'frac', 'volatility: how much daily returns swing, annualised — stdev of daily log total returns over 252 sessions × √252. SPY is usually 12–20%', {
    need: 1, bar: 'u', dp: 1, lad: [0.05, 0.1, 0.15, 0.2, 0.3, 0.5, 0.8], pre: [['< 15%', { lo: null, hi: 0.15 }], ['< 25%', { lo: null, hi: 0.25 }], ['≥ 50%', { lo: 0.5, hi: null }]] });
  const ddTip = w => `max drawdown ${w}: the worst fall from a peak to a later low, on total return. −20% means $10,000 fell to $8,000 at the worst point`;
  col('mdd1y', 'Max DD 1Y', 'pct', ddTip('over the last year'), { need: 1, bar: 's', d0: 'asc', lad: [-0.8, -0.5, -0.3, -0.2, -0.1, -0.05] });
  col('mdd5y', 'Max DD 5Y', 'pct', ddTip('over 5 years'), { need: 5, bar: 's', d0: 'asc', lad: [-0.8, -0.5, -0.3, -0.2, -0.1, -0.05] });
  col('mdda', 'Max DD all', 'pct', ddTip('since launch'), { bar: 's', d0: 'asc', lad: [-0.9, -0.8, -0.5, -0.3, -0.2, -0.1] });
  col('cdd', 'DD now', 'pct', 'drawdown now: how far below its own all-time high (total return) the fund is today', { bar: 's', d0: 'asc', lad: [-0.5, -0.3, -0.2, -0.1, -0.05, -0.01],
    pre: [['At a high (within 1%)', { lo: -0.01, hi: null }], ['≥ 20% below the high', { lo: null, hi: -0.2 }]] });
  /* the benchmark columns name the benchmark of the market in view (SPY for US funds, Nifty 50 (NIFTYBEES) for India, …) */
  col('beta1y', 'Beta 1Y', 'x', 'beta vs the benchmark — SPY for US funds (1 year of daily total returns): 1.2 means it moved about 1.2% for each 1% the benchmark moved', { need: 1, lad: [-1, 0, 0.5, 0.8, 1.2, 1.5, 2],
    tipF: m => `beta vs ${benchNote(m)} (1 year of daily total returns): 1.2 means it moved about 1.2% for each 1% the benchmark moved` });
  col('corr1y', 'Corr 1Y', 'x', 'correlation with the benchmark (1 year, daily): 1 = moves in lockstep, 0 = unrelated, −1 = opposite', { need: 1, lad: [-0.5, 0, 0.3, 0.6, 0.8, 0.9],
    tipF: m => `correlation with ${benchNote(m)} (1 year, daily): 1 = moves in lockstep, 0 = unrelated, −1 = opposite` });
  col('shp3y', 'Sharpe 3Y', 'x', 'Sharpe 3Y: (3Y return per year − cash return per year) ÷ 3Y volatility — return per unit of risk; above 1 is strong', { need: 3, lad: [-1, 0, 0.5, 1, 1.5],
    tipF: m => `Sharpe 3Y: (3Y return per year − the cash return per year, ${rfNote(m)}) ÷ 3Y volatility — return per unit of risk; above 1 is strong` });
  col('srt3y', 'Sortino 3Y', 'x', 'Sortino 3Y: like Sharpe, but divides by downside volatility only — falls count, rises do not', { need: 3, lad: [-1, 0, 0.5, 1, 2] });
  col('upc3y', 'Up capt 3Y', 'cap', 'up capture 3Y: in months the benchmark rose, the share of its gain the fund captured (monthly returns). 110% = gained more than the benchmark', { need: 3,
    tipF: m => `up capture 3Y: in months ${benchNote(m)} rose, the share of its gain the fund captured (monthly returns). 110% = gained more than the benchmark` });
  col('dnc3y', 'Down capt 3Y', 'cap', 'down capture 3Y: in months the benchmark fell, the share of its loss the fund took. 80% = fell less than the benchmark', { need: 3, d0: 'asc',
    tipF: m => `down capture 3Y: in months ${benchNote(m)} fell, the share of its loss the fund took. 80% = fell less than the benchmark` });
  col('h52', 'From 52w high', 'pct', 'distance from the 52-week high: −10% = 10% below the highest close of the past year', { bar: 's', lad: [-0.5, -0.3, -0.2, -0.1, -0.05, -0.01],
    pre: [['Within 5% of the high', { lo: -0.05, hi: null }]] });
  col('l52', 'From 52w low', 'pct', 'distance from the 52-week low: +25% = 25% above the lowest close of the past year', { lad: [0.01, 0.05, 0.1, 0.25, 0.5, 1] });
  /* flows & size */
  col('dv30', '$/day', 'usd', 'dollars traded per day, 30-day average — how easily you can get in and out', { bar: 'r', lad: [1e5, 1e6, 1e7, 1e8, 1e9],
    tipF: m => `dollars traded per day, 30-day average, ${usdNote(m)} — how easily you can get in and out`,
    pre: [['≥ $1M/day', { lo: 1e6, hi: null }], ['≥ $10M/day', { lo: 1e7, hi: null }], ['≥ $100M/day', { lo: 1e8, hi: null }]] });
  const flowTip = (w, m) => `net money in (+) or out (−) over ${w}: new shares created minus shares redeemed, ${usdNote(m)}`;
  const FLOW_PRE = [['Inflows', { lo: 0, hi: null }], ['Outflows', { lo: null, hi: 0 }]];
  for (const [k, lab, w] of [['f1m', 'Flow 1M', '1 month'], ['f3m', 'Flow 3M', '3 months'], ['fytd', 'Flow YTD', 'the year to date'], ['f1y', 'Flow 1Y', '1 year']])
    col(k, lab, 'usdf', flowTip(w), { bar: 's', pre: FLOW_PRE, tipF: m => flowTip(w, m) });
  col('f1mp', 'Flow 1M %', 'pct', '1M flow as a share of the fund before it: flows ÷ (AUM − flows). +10% = the fund grew 10% from new money alone', { bar: 's', pre: FLOW_PRE });
  col('f1yp', 'Flow 1Y %', 'pct', '1Y flow as a share of the fund before it: flows ÷ (AUM − flows)', { bar: 's', pre: FLOW_PRE });
  col('pd', 'Prem/disc', 'pct', 'premium (+) or discount (−) of the market price to the value of the holdings (NAV). Big funds sit within ±0.1%', { dp: 2, lad: [-0.02, -0.005, -0.001, 0, 0.001, 0.005, 0.02] });
  col('hc', 'Holdings', 'int', 'the number of holdings', { lad: [10, 30, 50, 100, 500, 1000, 5000] });
  col('t10', 'Top-10 %', 'frac', 'top-10 concentration: the share of the fund in its 10 largest holdings', { dp: 0, bar: 'u', lad: [0.2, 0.35, 0.5, 0.75, 0.95] });
  /* cost & income */
  col('er', 'Expense', 'frac', 'expense ratio: the yearly fee, taken out of the fund every day. 0.09% = $9 a year per $10,000', { dp: 2, d0: 'asc', bar: 'u',
    lad: [0.0005, 0.001, 0.002, 0.003, 0.005, 0.0075, 0.01], pre: [['≤ 0.10%', { lo: null, hi: 0.001 }], ['≤ 0.20%', { lo: null, hi: 0.002 }], ['≤ 0.50%', { lo: null, hi: 0.005 }]] });
  col('c10k', '$/yr per $10k', 'usd0', 'what the fee costs a year on $10,000 invested (expense ratio × $10,000)', { d0: 'asc', get: r => { const e = NV(r, 'er'); return fin(e) ? e * 1e4 : null; }, lad: [5, 10, 20, 50, 100] });
  col('yld', 'Yield', 'frac', 'dividend yield: income paid over the last year ÷ price', { dp: 1, bar: 'u', lad: [0.01, 0.02, 0.03, 0.05, 0.08, 0.12],
    pre: [['≥ 2%', { lo: 0.02, hi: null }], ['≥ 4%', { lo: 0.04, hi: null }], ['≥ 8%', { lo: 0.08, hi: null }]] });
  col('dfreq', 'Pays', 'text', 'how often it pays a dividend', { d0: 'asc' });
  col('gap1y', 'Income 1Y', 'pp', '1Y total return minus 1Y price return: how much of the year came from income. A big gap on a flat price = the return is mostly the payout (JEPI: price +1.1%, total +9.5%)', {
    need: 1, get: r => { const a = NV(r, 'r1y'), b = NV(r, 'p1y'); return fin(a) && fin(b) ? a - b : null; } });
  col('cheap', 'Cheaper twin', 'text', 'the cheapest fund on the same index in the same market, when it costs less than this one — sorted by the yearly saving', {
    get: r => { const c = cheaper(r); return c ? c.$.s : null; }, sk: r => { const c = cheaper(r); return c ? NV(r, 'er') - NV(c, 'er') : null; }, d0: 'desc',
    html: r => { const c = cheaper(r); return c ? `${fl(c.$.s)} <small class="muted">${E(pc(NV(c, 'er'), 2))}</small>` : na(SV(r, 'idx') ? 'no fund on the same index costs less' : 'no index recorded for this fund'); } });
  /* profile */
  col('iss', 'Issuer', 'text', 'the company that runs the fund', { d0: 'asc' });
  col('br', 'Brand', 'text', 'the fund family', { d0: 'asc' });
  col('ln', 'Launched', 'date', 'launch (inception) date', { d0: 'desc', get: r => r.$.ln,
    pre: [['Last 90 days', { lo: '__d90', hi: null }], ['Last year', { lo: '__d365', hi: null }]] });
  col('age', 'Age', 'yrs', 'years since launch', { get: r => r.$.age, lad: [1, 3, 5, 10, 15, 20],
    pre: [['≥ 1 year', { lo: 1, hi: null }], ['≥ 3 years', { lo: 3, hi: null }], ['≥ 10 years', { lo: 10, hi: null }]] });
  col('ac', 'Asset class', 'text', 'what the fund holds: equity, bonds, commodities, crypto, currency or a mix', { d0: 'asc', get: r => r.$.ac || null });
  col('seg', 'Segment', 'text', 'the segment inside the asset class (asset class → segment → theme)', { d0: 'asc', get: r => r.$.seg || null });
  col('th', 'Theme', 'text', 'the theme inside the segment, where it has one', { d0: 'asc', get: r => r.$.th || null });
  col('geo', 'Geography', 'text', 'where the holdings are', { d0: 'asc' });
  col('idx', 'Index', 'text', 'the index the fund tracks (blank for most active funds)', { d0: 'asc', cls: 'etf-nmc' });
  col('prov', 'Index provider', 'text', 'who calculates the index', { d0: 'asc' });
  col('strat', 'Strategy', 'text', 'the strategy class TradingView files the fund under', { d0: 'asc' });
  col('wt', 'Weighting', 'text', 'how holdings are weighted (market cap, equal, …)', { d0: 'asc' });
  col('kind', 'ETF / ETN', 'text', 'ETF = a fund that owns its holdings. ETN = a bank\'s IOU that tracks an index — you also carry the bank\'s credit risk', { d0: 'asc' });
  col('act', 'Active', 'text', 'Active = a manager picks the holdings; Index = it follows an index', { d0: 'asc',
    get: r => { const v = V(r, 'act'); return v === null ? null : truthy(v) ? 'Active' : 'Index'; } });
  col('levf', 'Leverage', 'text', 'the daily factor: 3× aims for three times the index\'s DAILY move, −1× for the opposite of the daily move; 1× = plain', {
    get: r => levTxt(r.$.lev), sk: r => r.$.lev, d0: 'desc' });
  col('dom', 'Domicile', 'text', 'where the fund is domiciled (US funds carry 30% dividend withholding for non-US holders)', { d0: 'asc' });
  col('cur', 'Currency', 'text', 'the trading currency', { d0: 'asc' });
  col('flags', 'Flags', 'text', 'Options income · Buffer · Single-stock · Closure risk (AUM under $25M after a year) · New (last 90 days) · ETN · Leveraged · Inverse · Cross-listing (a listing of a US fund — its AUM is the whole fund) · Data check (a one-day jump in the history that reversed)', {
    get: r => flagsOf(r), html: r => { const f = flagsOf(r); return f.length ? E(f.join(' · ')) : ''; } });
  /* trend */
  col('ma50', 'vs 50d', 'pct', 'price vs its 50-day average: +5% = 5% above it', { bar: 's', pre: [['Above', { lo: 0, hi: null }], ['Below', { lo: null, hi: 0 }]] });
  col('ma200', 'vs 200d', 'pct', 'price vs its 200-day average: +5% = 5% above it. Above the 200-day is the most common definition of an uptrend', { bar: 's',
    pre: [['Above (uptrend)', { lo: 0, hi: null }], ['Below', { lo: null, hi: 0 }]] });
  col('rsi', 'RSI', 'num', 'RSI (14 days, 0–100): above 70 = stretched up, below 30 = stretched down — a description, not a signal', { lad: [30, 40, 50, 60, 70],
    pre: [['< 30', { lo: null, hi: 30 }], ['> 70', { lo: 70, hi: null }]] });
  col('mom', '12-1 mom', 'pct', '12-1 momentum: total return from 12 months ago to 1 month ago (skips the last month, which tends to reverse)', { need: 1, bar: 's', pre: RET_PRE });
  const RS_PRE = [['Beat the benchmark', { lo: 0, hi: null }], ['Lagged it', { lo: null, hi: 0 }]];
  col('rs1m', 'RS 1M', 'pct', 'relative strength vs the benchmark over 1M: (1 + fund return) ÷ (1 + benchmark return) − 1. +5% = beat it by about 5%', { bar: 's', need: 1 / 12, pre: RS_PRE,
    tipF: m => `relative strength vs ${benchNote(m)} over 1M: (1 + fund return) ÷ (1 + benchmark return) − 1. +5% = beat it by about 5%` });
  col('rs3m', 'RS 3M', 'pct', 'relative strength vs the benchmark over 3M: (1 + fund return) ÷ (1 + benchmark return) − 1', { bar: 's', need: 0.25, pre: RS_PRE,
    tipF: m => `relative strength vs ${benchNote(m)} over 3M: (1 + fund return) ÷ (1 + benchmark return) − 1` });
  /* leveraged */
  /* the underlying is a plain ETF (uk 'f', a row of its own) or, for a single-stock fund, the stock itself (uk 's') */
  const isStk = r => SV(r, 'uk') === 's';
  /* the underlying's total return over a window: carried on the row (ur1m/ur3m/ur1y — same start date as the fund), else the plain fund's row */
  const undR = (r, w) => { const v = NV(r, 'ur' + w); if (fin(v)) return v; if (isStk(r)) return null; const u = rowOf(SV(r, 'und')); return u ? NV(u, 'r' + w) : null; };
  const stkLink = (tv, nm) => { const co = coSym(tv), code = codeOf(tv), t = 'the stock itself: ' + (nm || code);
    return co ? `<button class="etf-co" data-etf-co="${E(co)}"${tip(t + ' — open it in the Company view')}>${E(code)}</button>` : `<span class="etf-hk"${tip(t)}>${E(code)}</span>`; };
  const NO_UND = r => truthy(V(r, 'single')) ? 'the stock it tracks could not be identified with certainty (its name, holdings and index disagree or say nothing) — decay is never guessed'
    : 'no plain ETF tracks the same index — decay cannot be measured, and is never guessed';
  col('und', 'Underlying', 'text', 'what the fund multiplies: the largest plain ETF on the same index, or for a single-stock fund the stock itself (blank when unsure; never guessed)', { d0: 'asc',
    html: r => { const u = SV(r, 'und'); return !u ? na(NO_UND(r)) : isStk(r) ? stkLink(SV(r, 'utv') || u, SV(r, 'un')) : rowOf(u) ? fl(u) : E(u); } });
  const decTip = w => `decay over ${w}: what the fund delivered minus factor × the underlying's return over the same window. Negative = lost to daily resetting (and fees)`;
  const decWhy = w => r => {
    if (!SV(r, 'und')) return truthy(V(r, 'single')) ? 'the stock could not be identified with certainty — never guessed' : 'no plain ETF on the same index — never guessed';
    if (fin(NV(r, 'r' + w)) && !fin(undR(r, w))) return isStk(r) ? `the stock has not traded for the whole ${w.toUpperCase()} yet` : `the underlying fund has no ${w.toUpperCase()} figure`;
    return '';
  };
  col('dec1m', 'Decay 1M', 'pp', decTip('1M'), { bar: 's', d0: 'asc', why: decWhy('1m'), need: 1 / 12 });
  col('dec3m', 'Decay 3M', 'pp', decTip('3M'), { bar: 's', d0: 'asc', why: decWhy('3m'), need: 0.25 });
  col('dec1y', 'Decay 1Y', 'pp', decTip('1Y'), { bar: 's', d0: 'asc', why: decWhy('1y'), need: 1 });
  col('fxu1y', 'Factor × und 1Y', 'pct', 'what a constant factor × the underlying\'s 1Y total return would have been — the naive expectation', { bar: 's', need: 1,
    get: r => { const v = undR(r, '1y'); return fin(v) ? r.$.lev * v : null; }, why: decWhy('1y') });

  function flagsOf(r) {
    const x = r.$, out = [];
    if (truthy(V(r, 'oi'))) out.push('Options income');
    if (truthy(V(r, 'buf'))) out.push('Buffer');
    if (truthy(V(r, 'single'))) out.push('Single-stock');
    if (closure(r)) out.push('Closure risk');
    if (isNew(r)) out.push('New');
    if (SV(r, 'kind').toUpperCase() === 'ETN') out.push('ETN');
    if (!x.plain) out.push(x.lev < 0 ? 'Inverse' : 'Leveraged');
    if (x.xl) out.push('Cross-listing');
    if (dqN(r)) out.push('Data check');
    return out;
  }
  const isNew = r => { if (truthy(V(r, 'new'))) return true; if (!r.$.ln) return false; const t = rowT(r), l = parseD(r.$.ln); return t - l <= 90 * DAY && t >= l; };
  /* closure risk (brief §5): AUM < $25M and at least a year old — the file's flag wins where it has one; never on a
     cross-listing (its AUM is the whole fund) or where AUM is not served */
  function closure(r) {
    if (r.$.xl) return false;
    const f = V(r, 'clos');
    if (f !== null) return truthy(f);
    return fin(r.$.aum) && r.$.aum < CLOSE_AUM && fin(r.$.age) && r.$.age >= 1;
  }
  /* the cheapest fund on the same index (plain, same factor) in the same market, when it costs less */
  const CHEAP = new Map();
  const idxRows = r => { const ix = SV(r, 'idx').toLowerCase(); return ix ? D.idxOf.get(r.$.mk + '|' + ix) || [] : []; };
  function cheaper(r) {
    if (CHEAP.has(r)) return CHEAP.get(r);
    let best = null;
    const ix = SV(r, 'idx').toLowerCase(), e = NV(r, 'er');
    if (ix && fin(e)) for (const o of idxRows(r)) { if (o === r || o.$.lev !== r.$.lev) continue; const oe = NV(o, 'er'); if (fin(oe) && oe < e - 1e-9 && (!best || oe < NV(best, 'er') || (oe === NV(best, 'er') && (o.$.aum || 0) > (best.$.aum || 0)))) best = o; }
    CHEAP.set(r, best);
    return best;
  }
  const fl = (s, lab) => `<a class="etf-fl" href="#etf/f/${encodeURIComponent(s)}"${tip((rowOf(s) ? SV(rowOf(s), 'n') + ' — ' : '') + 'open the fund page')}>${E(lab || s)}</a>`;
  function badges(r, full) {
    const x = r.$, out = [];
    if (!x.plain) out.push([levTxt(x.lev), x.lev < 0 ? `inverse: aims for ${levTxt(x.lev)} the index's DAILY move — it resets daily, so over longer spans it drifts from ${levTxt(x.lev)} the period's move` : `leveraged: aims for ${levTxt(x.lev)} the index's DAILY move — it resets daily, so over longer spans it drifts from ${levTxt(x.lev)} the period's move`, x.lev < 0 ? 'etf-b-inv' : 'etf-b-lev']);
    if (SV(r, 'kind').toUpperCase() === 'ETN') out.push(['ETN', 'an exchange-traded NOTE: a bank\'s IOU that tracks an index — you also carry the issuing bank\'s credit risk', 'etf-b-etn']);
    if (isNew(r)) out.push(['new', 'launched ' + fmtDY(x.ln) + ' — in the last 90 days', 'etf-b-new']);
    if (closure(r)) out.push(['closure risk', `AUM ${usd(x.aum)} — under $25M after more than a year; small funds like this are the ones issuers close (holders are paid out in cash, often with a taxable gain)`, 'etf-b-cls']);
    if (x.xl) out.push([full ? 'cross-listing of ' + x.xl : '↔ ' + x.xl, `cross-listing of ${x.xl} — AUM is the whole fund (every listing), so market totals leave it out`, 'etf-b-xl']);
    if (full) {
      if (V(r, 'act') !== null && truthy(V(r, 'act'))) out.push(['active', 'a manager picks the holdings — it follows no index', 'etf-b-act']);
      if (truthy(V(r, 'oi'))) out.push(['options income', 'sells options on its holdings to pay a high income — it gives up much of the upside in strong markets', 'etf-b-oi']);
      if (truthy(V(r, 'buf'))) out.push(['buffer', 'defined outcome: options cap the gain and absorb a set part of the loss over an outcome period', 'etf-b-oi']);
      if (truthy(V(r, 'single'))) out.push(['single-stock', 'built on ONE company\'s shares — all of that company\'s risk, amplified by the strategy', 'etf-b-inv']);
    }
    return out.map(([t, w, c]) => `<span class="etf-b ${c}"${tip(w)}>${E(t)}</span>`).join('');
  }
  /* a table's ticker cell shows the exchange code (069500); the key (069500.KR) stays in the link and the row id */
  const codeK = s => str(s).replace(/\.[A-Z]{2}$/, '');
  const tkLink = r => fl(r.$.s, r.$.mk === 'US' ? '' : codeK(r.$.s));
  const tkHtml = r => `${tkLink(r)}${badges(r, false)}${dqBadge(r)}`;

  /* the Screener's column groups: identity columns + the group's columns; LEAD carries inline bars (and so does the sorted column) */
  const GROUPS = {
    perf: ['r1d', 'r1w', 'r2w', 'r3w', 'r1m', 'r3m', 'r6m', 'rytd', 'r1y', 'r2y', 'r3y', 'r5y', 'r10y', 'r15y', 'rsl', 'a2y', 'a3y', 'a5y', 'a10y', 'a15y', 'asl'],
    risk: ['vol1y', 'mdd1y', 'mdd5y', 'mdda', 'cdd', 'beta1y', 'corr1y', 'upc3y', 'dnc3y', 'shp3y', 'srt3y', 'h52', 'l52'],
    flows: ['aum', 'dv30', 'f1m', 'f3m', 'fytd', 'f1y', 'f1mp', 'f1yp', 'pd', 'hc', 't10'],
    cost: ['er', 'c10k', 'cheap', 'yld', 'dfreq', 'gap1y'],
    profile: ['iss', 'br', 'ln', 'age', 'ac', 'seg', 'th', 'geo', 'idx', 'prov', 'strat', 'wt', 'kind', 'act', 'levf', 'dom', 'cur', 'flags'],
    trend: ['ma50', 'ma200', 'h52', 'rsi', 'mom', 'rs1m', 'rs3m', 'r1m', 'r3m'],
  };
  const LEAD = { perf: ['r1y'], risk: ['vol1y'], flows: ['aum', 'f1m'], cost: ['er'], profile: [], trend: ['ma200'] };
  const IDENT = { perf: ['s', 'n', 'grp', 'aum'], risk: ['s', 'n', 'grp', 'aum'], flows: ['s', 'n', 'grp'], cost: ['s', 'n', 'grp', 'aum'], profile: ['s', 'n', 'aum'], trend: ['s', 'n', 'grp', 'aum'] };
  /* under All the identity block gains the Market column, right after the name */
  const identOf = g => multi() ? IDENT[g].slice(0, 2).concat(['mk'], IDENT[g].slice(2)) : IDENT[g];
  const groupCols = g => identOf(g).concat(GROUPS[g]).map(k => C[k]);
  /* any table's columns: the Market column goes in after the name when the list spans more than one market */
  const withMk = (cols, on) => { if (!on) return cols; const i = cols.indexOf(C.n); const out = cols.slice(); out.splice(i < 0 ? 1 : i + 1, 0, C.mk); return out; };
  /* the Screener's column BLOCKS (2026-11-06, as on Markets): a label row over the header and a coloured rule where each block
     opens. [colour id, label, tip, keys] in display order — the colour ids are Markets' (styles.css --seg-*): grey who / how big,
     teal returns, olive per year, purple what you pay, amber income, red risk, steel blue vs the benchmark, blue flows and price
     position, brown what it holds. A column no block names joins the block to its left. The Market column (under All) is in Fund. */
  const FUND_SEG = k => ['mkt', 'Fund', 'which fund, its market, its theme and its size', k.concat(['mk'])];
  const SEGS = {
    perf: [FUND_SEG(IDENT.perf),
      ['ret', 'Days & weeks', 'total return over the last day to three weeks', ['r1d', 'r1w', 'r2w', 'r3w']],
      ['ret', 'Months', 'total return over 1, 3 and 6 months', ['r1m', 'r3m', 'r6m']],
      ['ret', 'This year', 'total return year to date and over the last 12 months', ['rytd', 'r1y']],
      ['ret', 'Years · total', 'total return over 2 to 15 years and since launch, cumulative — not per year', ['r2y', 'r3y', 'r5y', 'r10y', 'r15y', 'rsl']],
      ['grw', 'Per year', 'the same windows compounded to a yearly rate, so a 10-year and a 3-year figure compare directly', ['a2y', 'a3y', 'a5y', 'a10y', 'a15y', 'asl']]],
    risk: [FUND_SEG(IDENT.risk),
      ['rate', 'Swings & drawdowns', 'how much it moves (volatility) and the deepest falls from a peak', ['vol1y', 'mdd1y', 'mdd5y', 'mdda', 'cdd']],
      ['brd', 'Vs benchmark', 'how it moves with its market\'s benchmark (SPY for US funds): beta, correlation, and the share of the benchmark\'s up and down months it took', ['beta1y', 'corr1y', 'upc3y', 'dnc3y']],
      ['ret', 'Return per risk', 'Sharpe and Sortino over 3 years: return earned per unit of swing', ['shp3y', 'srt3y']],
      ['crv', '52-week range', 'where the price sits between the past year\'s high and low', ['h52', 'l52']]],
    flows: [FUND_SEG(IDENT.flows),
      ['mkt', 'Size & trading', 'the money in the fund and the dollars traded a day, in US$', ['aum', 'dv30']],
      ['crv', 'Net flows', 'new money in (+) or out (−), in US$', ['f1m', 'f3m', 'fytd', 'f1y']],
      ['crv', 'Flows vs size', 'the same flows as a share of the fund before them', ['f1mp', 'f1yp']],
      ['eco', 'NAV & holdings', 'price against the value of the holdings, how many holdings, and how concentrated', ['pd', 'hc', 't10']]],
    cost: [FUND_SEG(IDENT.cost),
      ['val', 'Cost', 'the yearly fee, what it costs on $10,000, and a cheaper fund on the same index', ['er', 'c10k', 'cheap']],
      ['qua', 'Income', 'what it pays, how often, and how much of the last year\'s return came from income', ['yld', 'dfreq', 'gap1y']]],
    profile: [FUND_SEG(IDENT.profile),
      ['mkt', 'Issuer & age', 'who runs it and when it launched', ['iss', 'br', 'ln', 'age']],
      ['eco', 'What it holds', 'asset class → segment → theme, and where the holdings are', ['ac', 'seg', 'th', 'geo']],
      ['crv', 'How it is built', 'the index, strategy, weighting, wrapper, active or not, and leverage', ['idx', 'prov', 'strat', 'wt', 'kind', 'act', 'levf']],
      ['mkt', 'Listing & flags', 'domicile, trading currency and the warning flags', ['dom', 'cur', 'flags']]],
    trend: [FUND_SEG(IDENT.trend),
      ['crv', 'Price position', 'price against its 50- and 200-day averages and the 52-week high', ['ma50', 'ma200', 'h52']],
      ['grw', 'Momentum', 'RSI and 12-1 momentum', ['rsi', 'mom']],
      ['brd', 'Vs benchmark', 'relative strength against its market\'s benchmark (SPY for US funds)', ['rs1m', 'rs3m']],
      ['ret', 'Returns', 'total return over 1 and 3 months', ['r1m', 'r3m']]],
  };

  /* ─────────────────────────── column filters: tick boxes (text), ranges with counts + typed min / max + presets (numbers, dates) ─────────────────────────── */
  const TCOL = {}, TDEF = {}, TOUT = {};
  const BLANK = '(no value)';
  const unitOf = c => c.t === 'date' ? 'date' : c.u;
  const isNumC = c => c.t !== 'text';
  /* a preset's lo / hi may be a relative date token: __d90 = 90 days before the data date */
  const relD = v => (typeof v === 'string' && /^__d\d+$/.test(v)) ? iso(today() - Number(v.slice(3)) * DAY) : v;
  function fText(c, f) {
    const pre = (c.pre || []).find(p => sameRange(f, p[1]));
    if (pre) return c.lab + ': ' + pre[0];
    if (f.in) { const L = c.t === 'text' ? f.in : f.in.map(k => binLab(c, k)); return c.lab + ': ' + L.slice(0, 3).join(', ') + (L.length > 3 ? ' +' + (L.length - 3) : ''); }
    if (f.has) return c.lab + ' has “' + f.has + '”';
    const u = unitOf(c), lo = !nil(f.lo) && f.lo !== '', hi = !nil(f.hi) && f.hi !== '';
    const fv = v => u === 'date' ? fmtDY(relD(v)) : fmtTxt(u, v, c.dp);
    if (lo && hi) return c.lab + ' ' + fv(f.lo) + ' … ' + fv(f.hi);
    return lo ? c.lab + ' ≥ ' + fv(f.lo) : c.lab + ' ≤ ' + fv(f.hi);
  }
  function fOk(c, f) {
    if (!f || typeof f !== 'object') return false;
    if (f.in) return Array.isArray(f.in) && f.in.length > 0 && (c.t === 'text' || f.in.every(k => binOk(c, k)));
    if (f.has) return typeof f.has === 'string' && f.has.trim() !== '' && c.t === 'text';
    if (c.t === 'text') return false;
    const ok = v => nil(v) || v === '' || (c.t === 'date' ? parseD(str(relD(v))) !== null : fin(v));
    return ok(f.lo) && ok(f.hi) && !((nil(f.lo) || f.lo === '') && (nil(f.hi) || f.hi === ''));
  }
  const tvals = (c, r) => { const v = c.get(r); return Array.isArray(v) ? (v.length ? v.map(x => str(x).trim() || BLANK) : [BLANK]) : [str(v).trim() || BLANK]; };
  function colPass(c, f, r) {
    if (f.in && c.t !== 'text') { const v = c.get(r); return f.in.some(k => (k === BLANK ? (c.t === 'date' ? parseD(str(v)) === null : !fin(v)) : binHit(c, k, v))); }
    if (f.in) { const vals = tvals(c, r); return f.in.some(x => vals.includes(x)); }
    if (f.has) { const v = c.get(r); return (Array.isArray(v) ? v.map(str).join(' ') : str(v)).toLowerCase().includes(f.has.toLowerCase()); }
    const v = c.get(r);
    if (c.t === 'date') { const s = str(v).slice(0, 10), lo = relD(f.lo), hi = relD(f.hi); if (parseD(s) === null) return false; return (!lo || s >= lo) && (!hi || s <= hi); }
    if (!fin(v)) return false;
    return (!fin(f.lo) || v >= f.lo - 1e-12) && (!fin(f.hi) || v <= f.hi + 1e-12);
  }
  /* decorate-sort: one key per row, numbers numerically, text lower-cased; blanks sink whichever way the column runs */
  function sortRows(rows, c, dir, tie) {
    const d = dir === 'asc' ? 1 : -1, n = rows.length, key = new Array(n), ix = new Array(n), sk = c.sk || c.get;
    for (let i = 0; i < n; i++) {
      let v = sk(rows[i]);
      if (Array.isArray(v)) v = v.join(', ');
      if (typeof v === 'string') v = v.toLowerCase();
      key[i] = blankV(v) ? null : v; ix[i] = i;
    }
    ix.sort((a, b) => {
      const va = key[a], vb = key[b];
      if (va === null || vb === null) { if (va !== vb) return va === null ? 1 : -1; }
      else if (va !== vb) return (va < vb ? -1 : 1) * d;
      return tie ? (tie(rows[a], rows[b]) || a - b) : a - b;
    });
    const out = new Array(n);
    for (let i = 0; i < n; i++) out[i] = rows[ix[i]];
    return out;
  }
  const byAum = (a, b) => ((b.$ && b.$.aum) || 0) - ((a.$ && a.$.aum) || 0);
  const LAD = { pct: [-0.5, -0.2, -0.1, -0.05, 0, 0.05, 0.1, 0.2, 0.5, 1], pp: [-0.2, -0.1, -0.05, -0.02, 0, 0.02, 0.05], frac: [0.001, 0.0025, 0.005, 0.01, 0.02, 0.05, 0.1, 0.25, 0.5],
    cap: [0.5, 0.8, 1, 1.2, 1.5], usd: [1e7, 2.5e7, 1e8, 5e8, 1e9, 1e10, 1e11], usdf: [-1e9, -1e8, -1e7, 0, 1e7, 1e8, 1e9], x: [-1, 0, 0.5, 1, 1.5, 2], yrs: [1, 3, 5, 10, 15, 20], usd0: [5, 10, 20, 50, 100] };
  function autoLad(vals) {
    const pos = vals.filter(v => v > 0), out = vals.some(v => v < 0) ? [0] : [];
    if (!pos.length) return out;
    let lo = Infinity, hi = -Infinity;
    for (const v of pos) { if (v < lo) lo = v; if (v > hi) hi = v; }
    const k0 = Math.floor(Math.log10(lo)), k1 = Math.ceil(Math.log10(hi)), steps = k1 - k0 >= 3 ? [1] : [1, 2, 5];
    for (let k = k0; k <= k1; k++) for (const st of steps) { const e = Number((st * Math.pow(10, k)).toPrecision(6)); if (e > lo && e <= hi && !out.includes(e)) out.push(e); }
    return out.sort((a, b) => a - b);
  }
  function binOk(c, k) {
    if (k === BLANK) return true;
    return c.t === 'date' ? /^(\d{4}-\d\d-\d\d)?\.\.(\d{4}-\d\d-\d\d)?$/.test(k) : /^(-?\d*\.?\d+(e[+-]?\d+)?)?\.\.(-?\d*\.?\d+(e[+-]?\d+)?)?$/i.test(k);
  }
  function binHit(c, k, v) {
    const i = k.indexOf('..');
    if (i < 0) return false;
    const a = k.slice(0, i), b = k.slice(i + 2);
    if (c.t === 'date') { const s = str(v).slice(0, 10); if (parseD(s) === null) return false; return (!a || s >= a) && (!b || s <= b); }
    if (!fin(v)) return false;
    return (a === '' || v >= Number(a)) && (b === '' || v < Number(b));
  }
  function binLab(c, k) {
    if (k === BLANK) return 'no value';
    const i = k.indexOf('..'), a = k.slice(0, i), b = k.slice(i + 2);
    if (!a && !b) return 'any value';
    if (c.t === 'date') {
      if (/^\d{4}-01-01$/.test(a) && b === a.slice(0, 4) + '-12-31') return a.slice(0, 4);
      return !a ? 'to ' + fmtDY(b) : !b ? 'from ' + fmtDY(a) : fmtDY(a) + ' – ' + fmtDY(b);
    }
    const u = unitOf(c), f = v => edgeFmt(u, Number(v));
    return !a ? '< ' + f(b) : !b ? '≥ ' + f(a) : f(a) + ' – ' + f(b);
  }
  function binKeys(c, vals) {
    if (!vals.length) return [];
    if (c.t === 'date') {
      let lo = Infinity, hi = -Infinity;
      for (const s of vals) { const y = +s.slice(0, 4); if (y < lo) lo = y; if (y > hi) hi = y; }
      const ks = [];
      for (let y = hi; y >= lo && ks.length < 40; y--) ks.push(y + '-01-01..' + y + '-12-31');
      return ks;
    }
    const e = (c.lad || LAD[unitOf(c)] || autoLad(vals)).slice().sort((x, y) => x - y);
    if (!e.length) return ['..'];
    const ks = ['..' + trimN(e[0])];
    for (let i = 0; i + 1 < e.length; i++) ks.push(trimN(e[i]) + '..' + trimN(e[i + 1]));
    ks.push(trimN(e[e.length - 1]) + '..');
    return ks;
  }
  function binsOf(c, pool, sel) {
    const vals = [];
    let blank = 0;
    for (const r of pool) {
      const v = c.get(r);
      if (c.t === 'date') { const s = str(v).slice(0, 10); if (parseD(s) === null) blank++; else vals.push(s); }
      else if (fin(v)) vals.push(v); else blank++;
    }
    const keys = binKeys(c, vals), cnt = new Map(keys.map(k => [k, 0]));
    for (const v of vals) for (const k of keys) if (binHit(c, k, v)) { cnt.set(k, cnt.get(k) + 1); break; }
    const out = keys.map(k => ({ k, lab: binLab(c, k), n: cnt.get(k) })).filter(o => o.n > 0 || sel.has(o.k));
    for (const k of sel) if (k !== BLANK && !out.some(o => o.k === k) && binOk(c, k)) out.push({ k, lab: binLab(c, k), n: 0 });
    if (blank || sel.has(BLANK)) out.push({ k: BLANK, lab: 'no value', n: blank });
    return out;
  }
  function optBtns(id, c, opts, sel, cap) {
    let i = 0, h = '';
    for (const o of opts.slice(0, cap)) {
      const on = sel.has(o.k);
      h += `<label class="etf-cm-o${on ? ' on' : ''}${o.n ? '' : ' etf-cm-o0'}"><input type="checkbox" id="etf-cmo-${i++}" data-etf-mpick="${E(o.k)}" data-etf-t="${id}"${on ? ' checked' : ''}><span>${E(o.lab)}</span><b>${num(o.n, 0)}</b></label>`;
    }
    return `<div class="etf-cm-opts" role="group" aria-label="${E('Values of ' + c.lab)}">${opts.length ? h : '<span class="muted">no value matches</span>'}</div>` +
      (opts.length > cap ? `<div class="etf-cm-more muted">+${num(opts.length - cap, 0)} more — type to find one</div>` : '');
  }
  const sameRange = (f, p) => !!f && !f.in && !f.has && (nil(f.lo) ? nil(p.lo) : f.lo === p.lo) && (nil(f.hi) ? nil(p.hi) : f.hi === p.hi);
  function menuHtml(id, c, pool) {
    const M = S.menu, f = (S.f[id] || {})[c.k], u = unitOf(c);
    const w = c.t === 'text' ? ['A → Z', 'Z → A'] : c.t === 'date' ? ['oldest first', 'newest first'] : ['low → high', 'high → low'];
    const sel = new Set(f && f.in ? f.in : []);
    let body;
    if (c.t === 'text') {
      const cnt = new Map();
      for (const r of pool) for (const k of tvals(c, r)) cnt.set(k, (cnt.get(k) || 0) + 1);
      let opts = [...cnt.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([v, n]) => ({ k: v, lab: v, n }));
      for (const v of sel) if (!cnt.has(v)) opts.push({ k: v, lab: v, n: 0 });
      const find = str(M.find).trim(), fl0 = find.toLowerCase();
      if (fl0) opts = opts.filter(o => o.lab.toLowerCase().includes(fl0));
      body = (cnt.size > 10 ? `<input type="search" id="etf-cm-find" class="etf-in etf-cm-find" value="${E(M.find)}" placeholder="find a value — Enter keeps every match" aria-label="Find a value" autocomplete="off" spellcheck="false" maxlength="40">` : '') +
        (fl0 && cnt.size > 10 ? `<div class="etf-cm-row"><button class="etf-chip" data-etf-mact="has" data-etf-t="${id}"${tip('keep every row whose ' + c.lab + ' contains this text')}>Contains “${E(find)}”</button></div>` : '') +
        optBtns(id, c, opts, sel, 40);
    } else {
      const lo = M.lo !== undefined ? M.lo : f && !f.in ? dispU(u, relD(f.lo)) : '', hi = M.hi !== undefined ? M.hi : f && !f.in ? dispU(u, relD(f.hi)) : '';
      const ph = c.t === 'date' ? ['from', 'to'] : ['min', 'max'];
      const box = (bid, v, p) => `<input type="text" id="${bid}" class="etf-in etf-cm-in${c.t === 'date' ? ' etf-cm-d' : ''}" value="${E(v)}" placeholder="${p}" aria-label="${E(c.lab + ' ' + p)}" inputmode="${c.t === 'date' ? 'numeric' : 'decimal'}" autocomplete="off">`;
      const pre = (c.pre || []).map((p, i) => `<button class="etf-chip${sameRange(f, p[1]) ? ' active' : ''}" data-etf-mpre="${i}" data-etf-t="${id}">${E(p[0])}</button>`).join('');
      body = (pre ? `<div class="etf-cm-row etf-cm-pre">${pre}</div>` : '') + optBtns(id, c, binsOf(c, pool, sel), sel, 40) + `<div class="etf-cm-sub">or type a range</div>` +
        `<div class="etf-cm-row">${box('etf-cm-lo', lo, ph[0])}<span class="muted">to</span>${box('etf-cm-hi', hi, ph[1])}<button class="etf-chip etf-cm-go" data-etf-mact="apply" data-etf-t="${id}">Apply</button></div>` +
        `<div class="etf-cm-hint muted">${E(HINT[u] || '')} · Enter applies</div>` + (M.err ? `<div class="etf-cm-err" role="alert">${E(M.err)}</div>` : '');
    }
    return `<div class="etf-cmenu" id="etf-cmenu" role="dialog" aria-label="${E('Sort and filter: ' + c.lab)}" data-col="${E(c.k)}" data-t="${id}">` +
      `<div class="etf-cm-h"><b>${E(c.lab)}</b><button class="etf-cm-x" id="etf-cm-x" data-etf-mact="close" data-etf-t="${id}" aria-label="Close (Esc)">✕</button></div>` +
      `<div class="etf-cm-def">${E(c.tipF ? c.tipF() : ctip(c))}</div>` +
      `<div class="etf-cm-row"><button class="etf-chip" data-etf-mact="asc" data-etf-t="${id}">↑ ${E(w[0])}</button><button class="etf-chip" data-etf-mact="desc" data-etf-t="${id}">↓ ${E(w[1])}</button></div>` +
      body + (f ? `<div class="etf-cm-row"><button class="etf-chip etf-reset" data-etf-mact="clear" data-etf-t="${id}">✕ Clear this filter</button></div>` : '') + `</div>`;
  }
  /* the column menu hangs under its header cell; it sits outside the table's own scroll box so it is never clipped */
  function placeMenu() {
    try {
      const m = document.getElementById('etf-cmenu');
      if (!m || !S.menu || typeof m.getBoundingClientRect !== 'function') return;
      const blk = document.getElementById('etf-tb-' + S.menu.t), tw = document.getElementById('etf-tw-' + S.menu.t);
      const th = tw && tw.querySelector ? tw.querySelector('th[data-col="' + S.menu.k + '"]') : null;
      if (!blk || !tw || !th) return;
      const b = blk.getBoundingClientRect(), h = th.getBoundingClientRect();
      m.style.left = Math.max(0, Math.min(h.left - b.left, b.width - m.offsetWidth - 2)) + 'px';
      m.style.top = (h.bottom - b.top + 2) + 'px';
    } catch (e) { /* layout not ready */ }
  }

  /* ─────────────────────────── the dense table ─────────────────────────── */
  /* o = { id, cols, rows, def {k, dir}, unit, total (N in "n of N"), attrs(r) → ' data-…', cls(r), arrange(rows) → items (a row, or {gh} for a
           group heading), tie(a, b), lead [keys with bars], limit, empty, extra (html at the end of the bar) } */
  function barHtml(c, v, s) {
    if (!fin(v) || !(s > 0)) return '';
    const m = Math.min(1, (c.bar === 'r' ? Math.sqrt(Math.abs(v)) : Math.abs(v)) / s);
    if (m <= 0) return '';
    if (c.bar === 's') return `<i class="etf-db ${v >= 0 ? 'etf-db-p' : 'etf-db-n'}" style="width:${(m * 48).toFixed(1)}%"></i>`;
    return `<i class="etf-db etf-db-u" style="width:${(m * 94).toFixed(1)}%"></i>`;
  }
  function cellOf(c, r, sc) {
    const v = c.get(r);
    let inner;
    if (c.html) inner = c.html(r);
    else if (blankV(v)) inner = na(whyNull(r, c));
    else if (c.t === 'text') inner = E(Array.isArray(v) ? v.join(' · ') : v);
    else if (c.t === 'date') inner = `<span class="etf-v"${tip(str(v))}>${E(fmtDY(str(v)))}</span>`;
    else inner = fmtCell(unitOf(c), v, c.dp);
    if (sc !== undefined && !blankV(v)) { const b = barHtml(c, v, sc); if (b) return `<td class="num etf-bc${c.cls ? ' ' + c.cls : ''}">${b}${inner}</td>`; }
    return `<td class="${isNumC(c) ? 'num' : ''}${c.id ? ' etf-idc' : ''}${c.cls ? ' ' + c.cls : ''}">${inner}</td>`;
  }
  function dtable(o) {
    const id = o.id, cols = o.cols.filter(Boolean), CM = new Map(arr(o.fcols).filter(Boolean).map(c => [c.k, c]));
    for (const c of cols) CM.set(c.k, c);
    TCOL[id] = CM;
    TDEF[id] = o.def || { k: cols[0].k, dir: 'asc' };
    const F = {};
    for (const [k, f] of Object.entries(S.f[id] || {})) if (CM.has(k) && fOk(CM.get(k), f)) F[k] = f;
    S.f[id] = F;
    const act = [...CM.values()].filter(c => F[c.k]);
    const pass = (r, skip) => { for (const c of act) if (c.k !== skip && !colPass(c, F[c.k], r)) return false; return true; };
    let rows = act.length ? o.rows.filter(r => pass(r)) : o.rows;
    let so = S.sort[id];
    if (so && !CM.has(so.k)) delete S.sort[id];   // a link's sort on a column this table lacks: dropped, so the address says what is shown
    if (!so || !CM.has(so.k)) so = TDEF[id];
    rows = sortRows(rows, CM.get(so.k) || cols[0], so.dir, o.tie);
    const items = o.arrange ? o.arrange(rows) : rows;
    const lim = S.show[id] === -1 ? Infinity : Math.max(o.limit || SHOW0, S.show[id] || 0);
    const shownIt = [];
    let nr = 0;
    for (const it of items) {
      if (it && it.gh !== undefined) { shownIt.push(it); continue; }
      if (nr >= lim) break;
      shownIt.push(it); nr++;
    }
    while (shownIt.length && shownIt[shownIt.length - 1].gh !== undefined) shownIt.pop();
    const shown = shownIt.filter(it => !(it && it.gh !== undefined));
    TOUT[id] = { rows, shown, cols, unit: o.unit || 'rows' };
    if (o.out) { o.out.rows = rows; o.out.shown = shown; }
    /* inline bars on the lead columns and the sorted column, scaled within the rows on screen (95th percentile, so one outlier
       does not flatten the rest; the number is always printed) */
    const scale = {};
    for (const k of new Set((o.lead || []).concat([so.k]))) {
      const c = CM.get(k);
      if (!c || !c.bar) continue;
      const vals = [];
      for (const r of shown) { const v = c.get(r); if (fin(v)) vals.push(c.bar === 'r' ? Math.sqrt(Math.abs(v)) : Math.abs(v)); }
      if (!vals.length) continue;
      const q = quant(vals, 0.95);
      scale[k] = q > 0 ? q : Math.max(...vals);
    }
    const menuOn = S.menu && S.menu.t === id && CM.has(S.menu.k);
    /* column blocks (o.segs, the Screener): a coloured rule on the first cell of each block, header and body, and a label row
       above the header. The frozen ticker column gets its own label cell so the label stays over it on a sideways scroll. */
    const segAt = new Map();
    let segRow = '';
    if (o.segs) {
      const of = new Map();
      for (const s of o.segs) for (const k of s[3]) if (!of.has(k)) of.set(k, s);
      const runs = [];
      for (const c of cols) {
        const s = of.get(c.k), last = runs[runs.length - 1];
        if (s && (!last || last.s !== s)) runs.push({ s, n: 1, k: c.k });
        else if (last) last.n++;
        else runs.push({ s: null, n: 1, k: c.k });
      }
      segRow = runs.map((g, i) => {
        const s = g.s, lab = s ? E(s[1]) : '', at = s ? ` data-segc="${E(s[0])}"${tip(s[2])}` : '';
        if (i === 0 && cols[0].id) return `<th class="etf-segl etf-idc"${at}>${lab}</th>` + (g.n > 1 ? `<th class="etf-segl" colspan="${g.n - 1}"></th>` : '');
        if (i > 0 && s) segAt.set(g.k, s[0]);
        return `<th class="etf-segl" colspan="${g.n}"${i > 0 && s ? ' data-segs' : ''}${at}>${lab}</th>`;
      }).join('');
      segRow = `<tr class="etf-segr">${segRow}</tr>`;
    }
    const segA = k => segAt.has(k) ? ` data-segs data-segc="${E(segAt.get(k))}"` : '';
    const th = cols.map(c => {
      const on = !!F[c.k], sorted = so.k === c.k, open = menuOn && S.menu.k === c.k;
      return `<th class="${isNumC(c) ? 'num' : ''}${c.id ? ' etf-idc' : ''}${sorted ? ' sorted' : ''}"${segA(c.k)} data-col="${E(c.k)}" aria-sort="${sorted ? (so.dir === 'asc' ? 'ascending' : 'descending') : 'none'}">` +
        `<button class="etf-thb${on ? ' on' : ''}${open ? ' open' : ''}" id="etf-m-${id}-${E(c.k)}" data-etf-menu="${E(c.k)}" data-etf-t="${id}" aria-haspopup="dialog" aria-expanded="${open}"` +
        `${tip((c.tipF ? c.tipF() : ctip(c)) + ' — click for sort and filter')}>${E(c.lab)}${sorted ? `<i class="etf-ar" aria-hidden="true">${so.dir === 'asc' ? '▲' : '▼'}</i>` : `<i class="etf-car" aria-hidden="true">▾</i>`}${on ? '<i class="etf-fdot" aria-hidden="true">●</i>' : ''}</button></th>`;
    }).join('');
    const parts = [];
    for (const it of shownIt) {
      if (it && it.gh !== undefined) { parts.push(`<tr class="etf-grp"><th colspan="${cols.length}">${it.gh}</th></tr>`); continue; }
      let cells = '';
      for (const c of cols) { const h = cellOf(c, it, scale[c.k]); cells += segAt.has(c.k) ? '<td' + segA(c.k) + h.slice(3) : h; }
      parts.push(`<tr class="${o.cls ? o.cls(it) : ''}"${o.attrs ? o.attrs(it) : ''}>${cells}</tr>`);
    }
    const body = shown.length ? parts.join('') : `<tr><td class="etf-none" colspan="${cols.length}">${E(act.length ? 'No row passes the column filters — remove a pill above.' : (o.empty || 'Nothing to show.'))}</td></tr>`;
    const pills = act.map(c => `<button class="etf-pill" data-etf-unf="${E(c.k)}" data-etf-t="${id}" aria-label="${E('Remove filter ' + fText(c, F[c.k]))}"${tip('click to remove this filter')}>${E(fText(c, F[c.k]))} <i aria-hidden="true">✕</i></button>`).join('');
    const sc0 = CM.get(so.k), hidSort = sc0 && !cols.includes(sc0) ? `<span class="etf-tbhint">sorted by ${E(sc0.lab)} ${so.dir === 'asc' ? '▲' : '▼'} (a column of another group)</span>` : '';
    const hint = (act.length ? '' : `<span class="etf-tbhint">▾ click any column name to filter or sort</span>`) + hidSort;
    const N = fin(o.total) ? o.total : o.rows.length;
    const unit = o.unit || 'rows';
    const bar = `<div class="etf-tbar"><span class="etf-tn"${tip(o.countTip || '')}><b>${num(rows.length, 0)}</b>${rows.length !== N ? ' of ' + num(N, 0) : ''} ${E(unit)}</span>${pills}${hint}` +
      (act.length > 1 ? `<button class="etf-pill etf-pill-x" data-etf-unf="*" data-etf-t="${id}">✕ Clear all</button>` : '') + (o.extra || '') + `</div>`;
    const more = rows.length > shown.length
      ? `<div class="etf-more"><button class="etf-chip" data-etf-more="${id}">Show ${num(Math.min(SHOW0, rows.length - shown.length), 0)} more</button> <button class="etf-chip" data-etf-all="${id}">Show all ${num(rows.length, 0)}</button> <span class="muted">${num(shown.length, 0)} shown</span></div>`
      : (S.show[id] && rows.length > (o.limit || SHOW0) ? `<div class="etf-more"><button class="etf-chip" data-etf-less="${id}">Show fewer</button></div>` : '');
    const menu = menuOn ? menuHtml(id, CM.get(S.menu.k), o.rows.filter(r => pass(r, S.menu.k))) : '';
    return `<div class="etf-tblock" id="etf-tb-${id}">${bar}<div class="etf-twrap" id="etf-tw-${id}"><table class="etf-dt etf-dt-${id}${segRow ? ' etf-segd' : ''}"><thead>${segRow}<tr>${th}</tr></thead><tbody>${body}</tbody></table></div>${menu}${more}</div>`;
  }
  /* CSV of a table as it stands: every row the filters keep, in its order, the columns on screen; percentages as numbers */
  function csvOf(id) {
    const T = TOUT[id];
    if (!T) return '';
    const q = s => { const t = String(s === null || s === undefined ? '' : s); return /[",\n\r]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t; };
    const unitLab = c => { const u = unitOf(c); return PCTU[u] ? ' (%)' : u === 'usd' || u === 'usdf' || u === 'usd0' ? ' ($)' : u === 'yrs' ? ' (years)' : ''; };
    const lines = [T.cols.map(c => q(c.lab + unitLab(c))).join(',')];
    for (const r of T.rows) lines.push(T.cols.map(c => {
      const v = c.get(r);
      if (blankV(v)) return '';
      if (Array.isArray(v)) return q(v.join('; '));
      if (typeof v === 'number') { const u = unitOf(c); return PCTU[u] ? String(Number((v * 100).toFixed(4))) : String(Number(v.toPrecision(12))); }
      return q(v);
    }).join(','));
    return lines.join('\r\n') + '\r\n';
  }
  function download(name, text) {
    try {
      if (typeof Blob !== 'function' || typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function' || !document.createElement) return false;
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
      a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => { try { URL.revokeObjectURL(a.href); } catch (e) { /* gone */ } }, 4000);
      return true;
    } catch (e) { return false; }
  }

  /* ─────────────────────────── shared markup ─────────────────────────── */
  /* a section: its title, ONE legend line, and "+ How to read" folding the rest */
  function sect(id, title, legend, body, how) {
    const open = !!S.fold[id];
    return `<section class="etf-sec" id="${id}"><div class="etf-sh"><h3 class="etf-h">${E(title)}</h3>${legend ? `<span class="etf-leg">${legend}</span>` : ''}` +
      (how ? `<button class="etf-howb" id="etf-hb-${id}" data-etf-set="fold:${id}" aria-expanded="${open}">${open ? '− How to read' : '+ How to read'}</button>` : '') + `</div>` +
      (how && open ? `<div class="etf-how">${how}</div>` : '') + body + `</section>`;
  }
  const one = (msg, cls) => `<div class="etf-one${cls ? ' ' + cls : ''}">${msg}</div>`;
  const pv = (v, d) => `<b class="${ink(v)}">${E(sp(v, d))}</b>`;
  const shortSet = () => { try { return (typeof SHORTLIST !== 'undefined' && SHORTLIST instanceof Set) ? SHORTLIST : new Set(); } catch (e) { return new Set(); } };
  const etfShort = () => { const s = shortSet(), out = []; for (const x of s) { const r = rowOf(x); if (r) out.push(r.$.s); } return out; };
  const markCls = r => shortSet().has(r.$.s) ? 'etf-mk' : '';
  const rowAttr = r => ` data-etf-row="${E(r.$.s)}"`;
  function segLab(ac, seg) { const s = D.segAc.get(seg); return (s && s.size > 1 && ac ? ac + ' · ' : '') + (seg || ac || 'Unfiled'); }

  /* ─────────────────────────── charts (inline SVG; every colour is a token in etf.css) ─────────────────────────── */
  const PCT_LEVELS = [-95, -90, -80, -70, -60, -50, -40, -30, -20, -10, 0, 10, 20, 30, 50, 75, 100, 150, 200, 300, 400, 500, 700, 1000, 1500, 2000, 3000, 5000, 10000, 20000, 50000];
  /* series: [{ lab, pts [[t, v]] (rebased: 100 = the start), slot 0..5, ref (the dashed orange reference series) }]; dd: [[t, drawdown ≤ 0]] */
  function lineChart(o) {
    const ser = o.series.filter(s => s.pts.length > 1);
    if (!ser.length) return '';
    const VW = 780, ddH = o.dd ? 58 : 0, L = 6, R = 96, T = 10, B = 20, gap = o.dd ? 14 : 0, VH = (o.h || 240) + ddH + gap;
    const ph = VH - T - B - ddH - gap;
    let t0 = Infinity, t1 = -Infinity, lo = Infinity, hi = -Infinity;
    for (const s of ser) for (const p of s.pts) { if (p[0] < t0) t0 = p[0]; if (p[0] > t1) t1 = p[0]; if (p[1] < lo) lo = p[1]; if (p[1] > hi) hi = p[1]; }
    const log = lo > 0;
    const f = v => (log ? Math.log(v) : v);
    let a = f(Math.min(lo, 100)), b = f(Math.max(hi, 100));
    if (b - a < 1e-6) { a -= 0.05; b += 0.05; }
    const padY = (b - a) * 0.06; a -= padY; b += padY;
    const X = t => L + (t - t0) / ((t1 - t0) || 1) * (VW - L - R);
    const Y = v => T + (1 - (f(v) - a) / (b - a)) * ph;
    /* y grid: % change from the start, thinned to ≤ 6 lines; 0% is the reference line */
    let lv = PCT_LEVELS.map(p => 100 * (1 + p / 100)).filter(v => v > 0 && f(v) >= a && f(v) <= b);
    while (lv.length > 6) lv = lv.filter((v, i) => i % 2 === 0 || v === 100);
    const grid = lv.map(v => `<line class="${v === 100 ? 'etf-ref' : 'etf-grid'}" x1="${L}" x2="${VW - R + 4}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/>` +
      `<text class="etf-ax" x="${VW - R + 8}" y="${(Y(v) + 3.5).toFixed(1)}">${E(sp(v / 100 - 1, 0))}</text>`).join('');
    /* x ticks: years over long spans, months over short ones */
    const span = (t1 - t0) / (365.25 * DAY), xt = [];
    const d0 = new Date(t0);
    if (span > 2.2) { for (let y = d0.getUTCFullYear() + 1; Date.UTC(y, 0, 1) <= t1; y++) xt.push(Date.UTC(y, 0, 1)); }
    else { for (let y = d0.getUTCFullYear(), m = d0.getUTCMonth() + 1; Date.UTC(y, m, 1) <= t1; m++) xt.push(Date.UTC(y, m, 1)); }
    let xs = xt;
    const maxT = 8;
    if (xs.length > maxT) { const k = Math.ceil(xs.length / maxT); xs = xs.filter((t, i) => i % k === 0); }
    const xl = xs.map(t => `<line class="etf-grid etf-gx" x1="${X(t).toFixed(1)}" x2="${X(t).toFixed(1)}" y1="${T}" y2="${T + ph}"/><text class="etf-ax" x="${X(t).toFixed(1)}" y="${VH - 5}" text-anchor="middle">${E(span > 2.2 ? String(new Date(t).getUTCFullYear()) : MON[new Date(t).getUTCMonth()] + (new Date(t).getUTCMonth() === 0 ? ' ' + new Date(t).getUTCFullYear() : ''))}</text>`).join('');
    /* thin long series to ≤ 700 points (the last point is always kept) */
    const thin = pts => { if (pts.length <= 700) return pts; const k = Math.ceil(pts.length / 700); return pts.filter((p, i) => i % k === 0 || i === pts.length - 1); };
    const path = pts => thin(pts).map((p, i) => (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join('');
    const lines = ser.slice().sort((x, y) => (y.ref ? 1 : 0) - (x.ref ? 1 : 0)).map(s =>
      `<path class="etf-ln ${s.ref ? 'etf-ln-ref' : 'etf-s' + (s.slot % SLOTS)}" d="${path(s.pts)}"><title>${E(s.lab + ': ' + sp(s.pts[s.pts.length - 1][1] / 100 - 1) + ' over the range')}</title></path>`).join('');
    /* end labels at the right edge, nudged apart */
    const ends = ser.map(s => ({ s, y: Y(s.pts[s.pts.length - 1][1]) })).sort((x, y) => x.y - y.y);
    for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 12) ends[i].y = ends[i - 1].y + 12;
    const endL = ends.map(e => `<text class="etf-endl ${e.s.ref ? 'etf-endl-ref' : 'etf-st' + (e.s.slot % SLOTS)}" x="${VW - R + 8}" y="${(e.y + 4).toFixed(1)}">${E(e.s.lab)} ${E(sp(e.s.pts[e.s.pts.length - 1][1] / 100 - 1, 0))}</text>`).join('');
    let ddSvg = '';
    if (o.dd && o.dd.length > 1) {
      const top = T + ph + gap, mn = Math.min(-0.01, ...o.dd.map(p => p[1]));
      const Yd = v => top + (v / mn) * ddH;
      const pts = thin(o.dd);
      const area = `M${X(pts[0][0]).toFixed(1)} ${top}` + pts.map(p => 'L' + X(p[0]).toFixed(1) + ' ' + Yd(p[1]).toFixed(1)).join('') + `L${X(pts[pts.length - 1][0]).toFixed(1)} ${top}Z`;
      let wi = 0;
      for (let i = 1; i < o.dd.length; i++) if (o.dd[i][1] < o.dd[wi][1]) wi = i;
      ddSvg = `<line class="etf-grid" x1="${L}" x2="${VW - R + 4}" y1="${top}" y2="${top}"/><path class="etf-dd" d="${area}"><title>${E('drawdown: how far below its running peak the fund stood — worst ' + sp(o.dd[wi][1]) + ' in ' + fmtMY(o.dd[wi][0]))}</title></path>` +
        `<text class="etf-ax" x="${VW - R + 8}" y="${top + 10}">drawdown</text><text class="etf-ax etf-ax-dd" x="${VW - R + 8}" y="${(top + ddH).toFixed(1)}">${E(sp(o.dd[wi][1], 0))} ${E(fmtMY(o.dd[wi][0]))}</text>`;
    }
    return `<svg class="etf-chart" viewBox="0 0 ${VW} ${VH}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${E(o.aria || 'total return chart')}">${grid}${xl}${lines}${endL}${ddSvg}</svg>`;
  }
  /* the rotation quadrant: x = RS vs SPY over 3M, y = over 1M; the axes are the reference lines */
  function quadChart(pts, bl) {
    if (!pts.length) return '';
    bl = bl || 'SPY';
    const VW = 600, VH = 400, M = 40;
    let mx = 0.02, my = 0.02;
    for (const p of pts) { mx = Math.max(mx, Math.abs(p.x)); my = Math.max(my, Math.abs(p.y)); }
    mx *= 1.2; my *= 1.2;
    const X = v => M + (v + mx) / (2 * mx) * (VW - 2 * M), Y = v => M + (1 - (v + my) / (2 * my)) * (VH - 2 * M);
    const ax = `<line class="etf-ref" x1="${X(0)}" x2="${X(0)}" y1="${M}" y2="${VH - M}"/><line class="etf-ref" x1="${M}" x2="${VW - M}" y1="${Y(0)}" y2="${Y(0)}"/>` +
      `<rect class="etf-qframe" x="${M}" y="${M}" width="${VW - 2 * M}" height="${VH - 2 * M}"/>` +
      [[mx / 2, 'x'], [-mx / 2, 'x'], [my / 2, 'y'], [-my / 2, 'y']].map(([v, k]) => k === 'x' ? `<text class="etf-ax" x="${X(v).toFixed(1)}" y="${VH - M + 13}" text-anchor="middle">${E(sp(v, 0))}</text>` : `<text class="etf-ax" x="${M - 4}" y="${(Y(v) + 3).toFixed(1)}" text-anchor="end">${E(sp(v, 0))}</text>`).join('') +
      `<text class="etf-ax" x="${VW - M}" y="${VH - 8}" text-anchor="end">relative strength vs ${E(bl)}, 3 months →</text><text class="etf-ax" x="${M}" y="${M - 8}">↑ relative strength vs ${E(bl)}, 1 month</text>` +
      `<text class="etf-qlab" x="${VW - M - 6}" y="${M + 14}" text-anchor="end">Leading</text><text class="etf-qlab" x="${VW - M - 6}" y="${VH - M - 6}" text-anchor="end">Weakening</text>` +
      `<text class="etf-qlab" x="${M + 6}" y="${VH - M - 6}">Lagging</text><text class="etf-qlab" x="${M + 6}" y="${M + 14}">Improving</text>`;
    /* labels: right, left, above, below — the first spot that overlaps no label already placed */
    const boxes = [], out = [];
    for (const p of pts.slice().sort((a, b) => (Math.abs(b.x) + Math.abs(b.y)) - (Math.abs(a.x) + Math.abs(a.y)))) {
      const cx = X(p.x), cy = Y(p.y), w = p.t.length * 6.4 + 2, h = 11;
      const cand = [[cx + 6, cy + 4, 'start'], [cx - 6, cy + 4, 'end'], [cx, cy - 7, 'middle'], [cx, cy + 15, 'middle']];
      let pick = cand[0];
      for (const c of cand) {
        const x0 = c[2] === 'start' ? c[0] : c[2] === 'end' ? c[0] - w : c[0] - w / 2, y0 = c[1] - 9;
        if (!boxes.some(bx => x0 < bx[0] + bx[2] && x0 + w > bx[0] && y0 < bx[1] + bx[3] && y0 + h > bx[1])) { pick = c; boxes.push([x0, y0, w, h]); break; }
      }
      out.push(`<a href="#etf/f/${encodeURIComponent(p.s)}" class="etf-qa"><circle class="etf-qp ${p.kind === 'sector' ? 'etf-qp-sec' : 'etf-qp-th'}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="4.5"/>` +
        `<text class="etf-ql" x="${pick[0].toFixed(1)}" y="${pick[1].toFixed(1)}" text-anchor="${pick[2]}">${E(p.t)}</text><title>${E(p.t + ' · ' + p.lab + ' — 3M vs ' + p.b + ' ' + sp(p.x) + ', 1M vs ' + p.b + ' ' + sp(p.y))}</title></a>`);
    }
    return `<svg class="etf-quad" viewBox="0 0 ${VW} ${VH}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="rotation quadrant">${ax}${out.join('')}</svg>`;
  }
  /* a signed horizontal bar with its number printed on it */
  function hbar(v, s, txt, cls) {
    const m = fin(v) && s > 0 ? Math.min(1, Math.abs(v) / s) : 0;
    return `<span class="etf-hb${cls ? ' ' + cls : ''}"><i class="${fin(v) && v < 0 ? 'neg' : 'pos'}" style="width:${(m * 100).toFixed(1)}%"></i><em>${txt}</em></span>`;
  }
  /* a weight bar (0..1 of the scale) with the weight printed */
  function wbar(w, s) {
    const m = fin(w) && s > 0 ? Math.min(1, w / s) : 0;
    return `<span class="etf-wb"><i style="width:${(m * 100).toFixed(1)}%"></i><em>${E(pc(w, w < 0.1 ? 1 : 0))}</em></span>`;
  }

  /* ─────────────────────────── Summary ─────────────────────────── */
  function rsOf(r, w) {
    const v = NV(r, 'rs' + w);
    if (fin(v)) return v;
    const f = NV(r, 'r' + w), b = benchV('r' + w, r.$.mk);
    return fin(f) && fin(b) && b > -1 ? (1 + f) / (1 + b) - 1 : null;
  }
  /* a fund's own flow: a cross-listing carries the whole fund's flows (and AUM), so sums leave it out */
  const ownF = (r, k) => (r.$.xl ? null : NV(r, k));
  /* the same rule as build_etf.premium_driven: outside the US a fund 10–60% above its NAV moves with its premium, not its
     holdings (India's MONQ50) — kept out of the verdict's theme pick and the trends */
  const premDriven = r => { const v = NV(r, 'pd'); return r.$.mk !== 'US' && fin(v) && v >= 0.10 && v <= 0.60; };
  /* "Japan · " ahead of a sentence when one non-US market is in view, "All markets · " under All */
  const mkLead = () => S.mk === 'ALL' ? (multi() ? 'All markets · ' : '') : S.mk === 'US' ? '' : mkName(S.mk) + ' · ';
  function verdict(B) {
    const segs = new Map();
    for (const r of B) { const f = ownF(r, 'f1m'); if (!fin(f)) continue; const k = r.$.ac + '|' + r.$.seg; if (!segs.has(k)) segs.set(k, { lab: segLab(r.$.ac, r.$.seg), v: 0 }); segs.get(k).v += f; }
    const L = [...segs.values()].sort((a, b) => b.v - a.v);
    const ins = L.filter(x => x.v > 0).slice(0, 2), outs = L.filter(x => x.v < 0).slice(-1);
    const th = [...leaves(medPool(B.filter(r => !premDriven(r)))).values()].filter(l => l.th).map(l => { const vs = l.rows.map(r => NV(r, 'r3m')).filter(fin); return { lab: l.th, m: median(vs), n: vs.length }; })
      .filter(l => l.n >= 3 && fin(l.m)).sort((a, b) => b.m - a.m);
    const eqOnly = S.ac === 'all' || S.ac === 'equity';
    const pool200 = B.filter(r => r.$.plain && (!eqOnly || r.$.acb === 'equity') && fin(NV(r, 'ma200')));
    const above = pool200.filter(r => NV(r, 'ma200') > 0).length, share = pool200.length ? above / pool200.length : null;
    const who = eqOnly ? 'equity funds' : (ACS.find(a => a[0] === S.ac) || ['', 'these'])[1].toLowerCase() + ' funds';
    const parts = [];
    if (ins.length || outs.length) {
      parts.push('Last month money went ' + (ins.length ? 'into ' + ins.map(x => `<b>${E(x.lab)}</b> <span class="bull">${E(usdS(x.v))}</span>`).join(' and ') : 'into no segment on balance') +
        (outs.length ? ' and out of ' + outs.map(x => `<b>${E(x.lab)}</b> <span class="bear">${E(usdS(x.v))}</span>`).join('') : ''));
    }
    if (th.length >= 2) parts.push(`over 3 months <b>${E(th[0].lab)}</b> led (median ${pv(th[0].m)}) and <b>${E(th[th.length - 1].lab)}</b> lagged (${pv(th[th.length - 1].m)})`);
    if (fin(share)) parts.push(`<b>${E(pc(share))}</b> of ${E(who)} are above their 200-day average`
      + (pool200.length < 50 && pool200.some(r => r.$.mk !== 'US') ? ` (${num(above, 0)} of ${num(pool200.length, 0)})` : ''));
    const lead = mkLead();
    const head = (lead ? `<b>${E(lead.replace(/ · $/, ''))}</b> · ` : '') + (parts.length ? parts.join('; ') + '.' : 'No fund in view carries flows, theme returns or a 200-day average yet.');
    const tone = !fin(share) ? 'info' : share >= 0.6 ? 'bull' : share <= 0.4 ? 'bear' : 'warn';
    const nonUS = mkView().some(id => id !== 'US');
    const sub = `Medians use plain funds (a 3× fund would distort them). Flows are net creations minus redemptions${nonUS ? ', in US$; returns are in each fund\'s own currency' : ''}. Descriptive only — nothing here is a forecast or a recommendation.`;
    const v = typeof bfVerdict === 'function' ? bfVerdict(tone, head, E(sub)) : `<div class="bf-verdict bf-t-${tone}"><div class="bf-vh">${head}</div><div class="bf-vs">${E(sub)}</div></div>`;
    return `<div class="etf-verdict" id="etf-verdict">${v}</div>`;
  }
  /* every fund of the markets in view, whatever the switches (the "of N" in counts) */
  const mkTotal = () => pool({ ac: 'all', lv: 'all', sc: 'all', q: '' }).length;
  function tiles(B) {
    const aum = sumN(B.map(r => r.$.own)), f1m = sumN(B.map(r => ownF(r, 'f1m')));
    const eqOnly = S.ac === 'all' || S.ac === 'equity';
    const p200 = B.filter(r => r.$.plain && (!eqOnly || r.$.acb === 'equity') && fin(NV(r, 'ma200')));
    const share = p200.length ? p200.filter(r => NV(r, 'ma200') > 0).length / p200.length : null;
    /* the cross-asset tiles ignore the asset-class switch (they compare classes) but keep scope and search */
    const X = pool({ ac: 'all', lv: 'all' });
    const eq = median(X.filter(r => r.$.plain && r.$.acb === 'equity').map(r => NV(r, 'r1m'))), bd = median(X.filter(r => r.$.plain && r.$.acb === 'bonds').map(r => NV(r, 'r1m')));
    const XL = pool({ lv: 'all' });
    const lf = sumN(XL.filter(r => r.$.lev > 1).map(r => ownF(r, 'f1m'))), inv = sumN(XL.filter(r => r.$.lev < 0).map(r => ownF(r, 'f1m')));
    const lvd = fin(lf) || fin(inv) ? (lf || 0) - (inv || 0) : null;
    const tot = mkTotal(), hidden = tot - B.length, xn = B.filter(r => r.$.xl).length;
    const usdW = mkView().some(id => id !== 'US') ? ' (US$ at each market\'s as-of exchange rate)' : '';
    const T = [
      ['Funds in view', `${num(B.length, 0)}`, `of ${num(tot, 0)} in the file`, `${num(B.length, 0)} funds pass the switches above${hidden ? '; ' + num(hidden, 0) + ' are hidden by asset class, leverage, scope (Main = AUM ≥ $100M, or ≥ $1M a day where AUM is not served) or search' : ''}`],
      ['Money in them', fin(aum) ? usd(aum) : '—', fin(aum) ? 'total AUM' : 'AUM not served', 'the sum of every fund\'s assets under management' + usdW + (xn ? `; ${plural(xn, 'cross-listing')} of US funds left out (their AUM is the whole fund)` : '') + (fin(aum) ? '' : ' — TradingView serves no AUM for these funds')],
      ['Net flows 1M', fin(f1m) ? `<span class="${ink(f1m)}">${E(usdS(f1m))}</span>` : '—', fin(f1m) && fin(aum) && aum > f1m ? sp(f1m / (aum - f1m)) + ' of AUM' : fin(f1m) ? '' : 'flows not served', 'new money in minus money out over the last month, summed over the funds in view' + usdW],
      ['Above 200-day', fin(share) ? pc(share) : '—', eqOnly ? 'of plain equity funds' : 'of plain funds in view', 'the share whose price is above its 200-day average — the most common definition of an uptrend. Above 60% is a broad uptrend; below 40% a broad downtrend'],
      ['Equity vs bonds 1M', `${fin(eq) ? `<span class="${ink(eq)}">${E(sp(eq))}</span>` : '—'} <small>vs</small> ${fin(bd) ? `<span class="${ink(bd)}">${E(sp(bd))}</span>` : '—'}`, 'median total return', 'median 1-month total return of plain equity funds against plain bond funds (every asset class, scope and search kept)'],
      ['Lev. long − inverse', fin(lvd) ? `<span class="${ink(lvd)}">${E(usdS(lvd))}</span>` : '—', 'flows 1M', `money into leveraged LONG funds (${usdS(lf)}) minus money into INVERSE funds (${usdS(inv)}) last month. Positive = traders adding bullish leverage; negative = adding bets on a fall`],
    ];
    return `<div class="etf-tiles">${T.map(([l, v, s, t]) => `<div class="etf-tile"${tip(t)}><i>${E(l)}</i><b>${v}</b><small>${E(s)}</small></div>`).join('')}</div>`;
  }
  const washK = (v, s) => { if (!fin(v) || !(s > 0)) return ''; const m = Math.abs(v) / s, st = m < 0.25 ? 1 : m < 0.5 ? 2 : m < 0.8 ? 3 : 4; return (v >= 0 ? 'etf-p' : 'etf-n') + st; };
  const washA = (v, s) => { if (!fin(v) || !(s > 0)) return ''; const m = Math.abs(v) / s; return 'etf-a' + (m < 0.25 ? 1 : m < 0.5 ? 2 : m < 0.8 ? 3 : 4); };
  let HEAT = [];
  function secHeat(B) {
    const L = [];
    for (const l of leaves(medPool(B)).values()) {
      const o = { l, lab: l.th || l.seg || l.ac || 'Unfiled', path: [l.ac, l.seg, l.th].filter(Boolean).join(' › '), n: l.rows.length };
      for (const [k] of HMW) { const vs = l.rows.map(r => NV(r, k)).filter(fin); o[k] = vs.length >= 3 ? median(vs) : null; o['n' + k] = vs.length; }
      if (o.n >= 3) L.push(o);
    }
    const k0 = S.hm;
    L.sort((a, b) => (fin(b[k0]) ? b[k0] : -Infinity) - (fin(a[k0]) ? a[k0] : -Infinity) || b.n - a.n);
    HEAT = L;
    if (!L.length) return sect('etf-heat', 'Heat map', '', one('No segment or theme has three plain funds in view — widen the switches above.'), '');
    const scale = {};
    for (const [k] of HMW) { const vs = L.map(o => o[k]).filter(fin).map(Math.abs); scale[k] = quant(vs, 0.9) || Math.max(0, ...vs); }
    const cap = S.fold['heat-all'] ? L.length : 30;
    const head = `<tr><th class="etf-hl">Segment / theme <small>plain funds</small></th>${HMW.map(([k, lab]) => `<th class="num${k === k0 ? ' sorted' : ''}"><button class="etf-thb" data-etf-set="hm:${k}"${tip('sort the heat map by the ' + lab + ' median')}>${E(lab)}${k === k0 ? '<i class="etf-ar">▼</i>' : ''}</button></th>`).join('')}</tr>`;
    const body = L.slice(0, cap).map((o, i) => `<tr><th class="etf-hl"${tip(o.path + ' — ' + plural(o.n, 'plain fund'))}><span class="etf-hlt">${E(o.lab)}</span> <small>${num(o.n, 0)}</small></th>` +
      HMW.map(([k, lab]) => fin(o[k]) ? `<td class="num etf-hc ${washK(o[k], scale[k])}" data-etf-go="h:${i}:${k}" tabindex="0"${tip(`${o.path}: median ${lab} total return ${sp(o[k])} over ${plural(o['n' + k], 'plain fund')} — click for these funds in the Screener, sorted by ${lab}`)}>${E(sp(o[k]))}</td>`
        : `<td class="num etf-hc">${na('fewer than 3 funds have a ' + lab + ' return here')}</td>`).join('') + `</tr>`).join('');
    const more = L.length > 30 ? `<div class="etf-more"><button class="etf-chip" data-etf-set="fold:heat-all">${S.fold['heat-all'] ? 'Show the first 30' : 'Show all ' + num(L.length, 0)}</button></div>` : '';
    const how = `Each row is a segment or theme; each cell is the MEDIAN total return of its plain funds over the window (the middle fund — one wild fund cannot move it). Green = up, red = down, deeper = further from zero within that column. ` +
      `Rows are sorted by the column marked ▼ — click another window to re-sort. A cell opens the Screener on exactly those funds, sorted by that window. Leveraged and inverse funds are left out unless the leverage switch says Leveraged & inverse.`;
    return sect('etf-heat', 'Heat map', `median total return by segment and theme · ${num(L.length, 0)} rows · sorted by ${E((HMW.find(h => h[0] === k0) || HMW[2])[1])}`,
      `<div class="etf-twrap etf-heatw"><table class="etf-heat"><thead>${head}</thead><tbody>${body}</tbody></table></div>${more}`, how);
  }
  function secQuad(B0) {
    const B = B0.filter(r => r.$.plain && r.$.acb === 'equity');
    const isSec = r => /sector/i.test(r.$.seg), isTh = r => /theme/i.test(r.$.seg);
    const pickTop = (rows, keyOf) => { const m = new Map(); for (const r of rows) { const k = keyOf(r); if (!k) continue; const cur = m.get(k); if (!cur || (r.$.aum || 0) > (cur.$.aum || 0)) m.set(k, r); } return m; };
    const sec = [...pickTop(B.filter(isSec), r => r.$.th).values()];
    const thAum = new Map();
    for (const r of B.filter(isTh)) if (r.$.th) thAum.set(r.$.th, (thAum.get(r.$.th) || 0) + (r.$.aum || 0));
    const topTh = new Set([...thAum.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8).map(e => e[0]));
    const ths = [...pickTop(B.filter(r => isTh(r) && topTh.has(r.$.th)), r => r.$.th).values()];
    const ml = multi();
    const pts = sec.map(r => ({ r, kind: 'sector' })).concat(ths.map(r => ({ r, kind: 'theme' })))
      .map(({ r, kind }) => ({ s: r.$.s, t: r.$.mk === 'US' ? r.$.s : r.$.s.replace(/\.[A-Z]{2}$/, ''), b: benchOf(r.$.mk).lab, x: rsOf(r, '3m'), y: rsOf(r, '1m'), kind, lab: (ml ? mkShort(r.$.mk) + ' · ' : '') + (r.$.th || r.$.seg) })).filter(p => fin(p.x) && fin(p.y));
    const bl = ml ? 'its benchmark' : benchOf(mkView()[0] || 'US').lab;
    const legend = `<span class="etf-key"><i class="etf-k-sec"></i>sector fund (largest per sector)</span> <span class="etf-key"><i class="etf-k-th"></i>theme fund (largest per top-8 theme)</span>`;
    const how = `x = how much the fund beat (+) or trailed (−) ${E(benchNote())} over 3 months; y = the same over 1 month. Top-right <b>Leading</b>: ahead on both. Bottom-right <b>Weakening</b>: ahead over 3 months but slipping this month. ` +
      `Bottom-left <b>Lagging</b>. Top-left <b>Improving</b>: behind over 3 months but ahead this month. Funds tend to rotate clockwise, but the quadrant DESCRIBES where they are — it does not forecast where they go. RS = (1 + fund) ÷ (1 + benchmark) − 1, total return, each fund against its own market's benchmark.`;
    if (pts.length < 3) return sect('etf-quad', 'Rotation', legend, one('The quadrant reads plain equity sector and theme funds — none are in view. Set asset class to All or Equity and leverage to Plain or All.'), how);
    return sect('etf-quad', 'Rotation', legend, `<div class="etf-quadw">${quadChart(pts, bl)}</div>`, how);
  }
  function secFlows(B) {
    const F = B.filter(r => fin(ownF(r, 'f1m')));
    if (!F.length) return sect('etf-flows', 'Flows', '', one('No fund in view carries flows' + (mkView().includes('IN') ? ' — TradingView serves no AUM or flows for Indian ETFs' : '') + '.', 'etf-gap'), '');
    const ins = F.filter(r => NV(r, 'f1m') > 0).sort((a, b) => NV(b, 'f1m') - NV(a, 'f1m')).slice(0, 10);
    const outs = F.filter(r => NV(r, 'f1m') < 0).sort((a, b) => NV(a, 'f1m') - NV(b, 'f1m')).slice(0, 10);
    const s = Math.max(0, ...ins.concat(outs).map(r => Math.abs(NV(r, 'f1m'))));
    const row = r => { const f = NV(r, 'f1m'), p = NV(r, 'f1mp'); return `<div class="etf-fr">${tkLink(r)}<span class="etf-fr-n"${tip(SV(r, 'n') + (multi() ? ' · ' + mkName(r.$.mk) : ''))}>${E(SV(r, 'n'))}</span>${hbar(f, s, E(usdS(f)))}<small class="${ink(p)}"${tip('as a share of the fund before the flow')}>${fin(p) ? E(sp(p)) : ''}</small></div>`; };
    const col2 = (title, rows) => `<div class="etf-fcol"><div class="etf-fh">${title}</div>${rows.length ? rows.map(row).join('') : '<span class="muted">none in view</span>'}</div>`;
    return sect('etf-flows', 'Flows', `the 10 biggest inflows and outflows over 1 month · US$ on the bars, % of the fund beside them`,
      `<div class="etf-fgrid">${col2('Money in', ins)}${col2('Money out', outs)}</div>`,
      'A flow is money investors put in (new shares created) minus money they took out (shares redeemed). It is not a price move: a fund can rise while money leaves it. Big flows into a fund that is already huge (SPY, VOO) are routine; the % beside each bar says how big the flow was for that fund.');
  }
  function trendRows(B) {
    if (!B.some(r => fin(NV(r, 'vol1y')))) {
      /* no daily history yet: each market's own file ranks its trends on TradingView's figures */
      const inB = new Set(B.map(r => r.$.s)), L = [];
      for (const id of mkView()) { const M = mkOf(id); const sm = id === 'US' ? D.summary : M && M.summary; for (const o of arr(sm && sm.trends && sm.trends.rows)) if (o && fin(o.score)) L.push(o); }
      L.sort((a, b) => b.score - a.score);
      const out = [];
      for (const o of L) {
        const r = rowOf(o.s);
        if (!r || !inB.has(r.$.s) || out.includes(r)) continue;
        r.$.tsc = o.score; r.$.tvol = finOr(o.vol); r.$.trk = out.length + 1; out.push(r);
        if (out.length >= 15) break;
      }
      TRV = 'tv';
      return out;
    }
    TRV = '';
    /* the same rule as build_etf.py: cash-like funds are left out and volatility is floored at 10%, otherwise a T-bill
       fund (+2% on 0.2% volatility) out-scores every real trend just by not moving. Liquid = US: AUM ≥ $500M and ≥ $10M a
       day; elsewhere (decision 9): AUM ≥ $100M or not served, and ≥ $1M a day */
    const liquid = r => { const a = r.$.aum, dv = NV(r, 'dv30'); return r.$.mk === 'US' ? fin(a) && a >= 5e8 && fin(dv) && dv >= 1e7 : (!fin(a) || a >= 1e8) && fin(dv) && dv >= 1e6; };
    const c = B.filter(r => r.$.plain && liquid(r) && fin(NV(r, 'r6m')) && fin(NV(r, 'vol1y')) && NV(r, 'vol1y') > 0 && str(r.$.seg) !== 'T-bills & cash' && !premDriven(r))
      .map(r => ({ r, sc: NV(r, 'r6m') / Math.max(NV(r, 'vol1y'), 0.10) })).sort((a, b) => b.sc - a.sc);
    const per = new Map(), out = [];
    for (const x of c) { const k = x.r.$.grp || x.r.$.s; const n = per.get(k) || 0; if (n >= 2) continue; per.set(k, n + 1); out.push(x); if (out.length >= 15) break; }
    out.forEach((x, i) => { x.r.$.tsc = x.sc; x.r.$.trk = i + 1; });
    return out.map(x => x.r);
  }
  let TRV = '';
  function secTrends(B) {
    const rows = trendRows(B);
    const SC = { k: 'tsc', lab: '6M ÷ vol', u: 'x', t: 'num', tipD: '6-month total return ÷ ' + (TRV ? 'volatility (TradingView\'s 1-month figure, annualised, until the 1-year figure is built)' : '1-year volatility') + ': return per unit of swing. A fund up 20% with 10% volatility scores 2.0', get: r => finOr(r.$.tsc), bar: 'u' };
    const VC = TRV ? { k: 'tvol', lab: 'Vol (1M)', u: 'frac', t: 'num', dp: 1, tipD: 'TradingView\'s 1-month volatility, annualised — stands in until the 1-year figure is built', get: r => finOr(r.$.tvol) } : C.vol1y;
    const RK = { k: 'trk', lab: '#', u: 'int', t: 'num', tipD: 'rank by 6M ÷ vol', get: r => finOr(r.$.trk), d0: 'asc' };
    const cols = withMk([RK, C.s, C.n, C.grp, C.r6m, VC, SC, C.r1m, C.ma200, C.aum], multi());
    const how = `Liquid plain funds only (US: AUM ≥ $500M and ≥ $10M traded a day; other markets: AUM ≥ $100M or not served, and ≥ $1M a day), ranked by 6-month total return ÷ 1-year volatility (volatility counted as at least 10%, and T-bill / cash funds left out, so a fund that barely moves cannot top the list), at most two per theme so one hot theme cannot fill the list. ` +
      `It DESCRIBES which trends have been strongest and smoothest — it is not a forecast, a signal or a recommendation.`;
    return sect('etf-trends', 'Strongest trends', `15 liquid plain funds by 6M return per unit of volatility · ≤ 2 per theme · <b>descriptive — not a forecast</b>`,
      dtable({ id: 'tnd', cols, rows, def: { k: 'trk', dir: 'asc' }, unit: 'funds', limit: 15, lead: ['tsc'], attrs: rowAttr, cls: markCls, empty: 'No fund in view is big and liquid enough (AUM ≥ $500M, ≥ $10M a day).' }), how);
  }
  function secNew(B0) {
    const B = pool({ sc: 'all' });
    const rows = B.filter(isNew);
    const cols = withMk([C.s, C.n, C.iss, C.ln, C.grp, C.aum, C.er, C.f1m], multi());
    const all = `<a class="etf-olink" href="${E(goHash('screener', { sc: 'all', cg: 'profile', f: { scr: { ln: { lo: '__d90', hi: null } } }, sort: { scr: { k: 'ln', dir: 'desc' } } }))}">every launch in the Screener →</a>`;
    return sect('etf-new', 'New launches', `funds launched in the last 90 days, every size · ${plural(rows.length, 'fund')} · ${all}`,
      dtable({ id: 'new', cols, rows, def: { k: 'ln', dir: 'desc' }, unit: 'new funds', limit: 12, attrs: rowAttr, cls: markCls, empty: 'No fund in view launched in the last 90 days.' }), '');
  }
  function pageSummary() {
    const B = pool();
    if (!B.length) return one('No fund passes the switches above — widen the asset class, leverage, scope or search.');
    return verdict(B) + tiles(B) + secHeat(B) + secQuad(B) + secFlows(B) + secTrends(B) + secNew(B);
  }

  /* ─────────────────────────── Screener ─────────────────────────── */
  function pageScreener() {
    let B = pool();
    if (S.sl) { const SL = shortSet(); B = B.filter(r => SL.has(r.$.s)); }
    const tot = mkTotal(), hidden = tot - pool().length;
    return dtable({ id: 'scr', cols: groupCols(S.cg), segs: SEGS[S.cg], fcols: Object.values(C), rows: B, def: { k: 'aum', dir: 'desc' }, unit: 'funds', total: tot, tie: byAum, lead: LEAD[S.cg],
      attrs: rowAttr, cls: markCls,
      countTip: `funds kept by every filter, of every fund in the file${hidden ? ' — the switches above hide ' + num(hidden, 0) : ''}${S.sl ? '; ✓ Shortlist only' : ''}`,
      empty: S.sl ? 'No ✓ shortlisted fund passes the switches above — click rows to shortlist them, or switch ✓ Shortlist off.' : 'No fund passes the switches above.' });
  }

  /* ─────────────────────────── Themes & sectors ─────────────────────────── */
  let NODES = [];
  function themeNodes(B) {
    const segs = new Map(), ths = new Map();
    for (const r of B) {
      const x = r.$, sk = x.ac + '|' + x.seg;
      if (!segs.has(sk)) segs.set(sk, { lvl: 1, ac: x.ac, seg: x.seg, th: '', rows: [] });
      segs.get(sk).rows.push(r);
      if (x.th) { const tk = sk + '|' + x.th; if (!ths.has(tk)) ths.set(tk, { lvl: 2, ac: x.ac, seg: x.seg, th: x.th, rows: [] }); ths.get(tk).rows.push(r); }
    }
    const out = [];
    for (const n of [...segs.values()].concat([...ths.values()])) {
      const M = medPool(n.rows), aum = sumN(n.rows.map(r => r.$.own)), f1m = sumN(n.rows.map(r => ownF(r, 'f1m')));
      const o = { lvl: n.lvl, ac: n.ac, seg: n.seg, th: n.th, lab: n.lvl === 1 ? (n.seg || n.ac || 'Unfiled') : n.th, n: n.rows.length, nm: M.length, aum, f1m,
        f1mp: fin(aum) && fin(f1m) && aum - f1m > 0 ? f1m / (aum - f1m) : null, kids: 0 };
      for (const k of ['r1m', 'r3m', 'r1y', 'r3y']) { const vs = M.map(r => NV(r, k)).filter(fin); o['m' + k.slice(1)] = vs.length ? median(vs) : null; o['n' + k.slice(1)] = vs.length; }
      const y = M.filter(r => fin(NV(r, 'r1y'))).sort((a, b) => NV(b, 'r1y') - NV(a, 'r1y'));
      o.best = y.length ? y[0] : null; o.worst = y.length > 1 ? y[y.length - 1] : null;
      out.push(o);
    }
    for (const o of out) if (o.lvl === 2) { const p = out.find(x => x.lvl === 1 && x.ac === o.ac && x.seg === o.seg); if (p) p.kids++; }
    out.forEach((o, i) => { o.i = i; });
    NODES = out;
    return out;
  }
  const medTip = w => `median ${w} total return of the node's plain funds (the middle fund — one wild fund cannot move it)`;
  const bestCol = (k, lab, pick) => ({ k, lab, u: 'pct', t: 'num', tipD: `the ${lab.toLowerCase().startsWith('best') ? 'best' : 'worst'} plain fund in the node by 1Y total return`, bar: 's',
    get: n => { const r = pick(n); return r ? NV(r, 'r1y') : null; }, html: n => { const r = pick(n); return r ? `${fl(r.$.s)} ${fmtCell('pct', NV(r, 'r1y'))}` : na('no plain fund here has a 1Y return'); } });
  const THM_COLS = [
    { k: 'lab', lab: 'Segment / theme', t: 'text', u: 'text', id: true, tipD: 'asset class → segment → theme; a theme row sits under its segment', get: n => n.lab, d0: 'asc',
      html: n => `<span class="etf-tl etf-tl${n.lvl}"${tip([n.ac, n.seg, n.th].filter(Boolean).join(' › ') + ' — click for these funds in the Screener')}>${n.lvl === 2 ? '<i aria-hidden="true">└</i> ' : ''}${E(n.lab)}</span>` },
    { k: 'ac', lab: 'Asset class', t: 'text', u: 'text', tipD: 'the asset class', get: n => n.ac || null, d0: 'asc' },
    { k: 'n', lab: 'Funds', t: 'num', u: 'int', tipD: 'funds in the node (every fund the switches keep)', get: n => n.n, bar: 'u' },
    { k: 'aum', lab: 'AUM', t: 'num', u: 'usd', tipD: 'the money in the node\'s funds', get: n => n.aum, bar: 'r' },
    { k: 'f1m', lab: 'Flow 1M', t: 'num', u: 'usdf', tipD: 'net money in (+) or out (−) over 1 month, summed', get: n => n.f1m, bar: 's' },
    { k: 'f1mp', lab: 'Flow 1M %', t: 'num', u: 'pct', tipD: 'the 1M flow as a share of the node before it', get: n => n.f1mp },
    { k: 'm1m', lab: 'Median 1M', t: 'num', u: 'pct', tipD: medTip('1M'), get: n => n.m1m, bar: 's' },
    { k: 'm3m', lab: 'Median 3M', t: 'num', u: 'pct', tipD: medTip('3M'), get: n => n.m3m, bar: 's' },
    { k: 'm1y', lab: 'Median 1Y', t: 'num', u: 'pct', tipD: medTip('1Y'), get: n => n.m1y, bar: 's' },
    { k: 'm3y', lab: 'Median 3Y', t: 'num', u: 'pct', tipD: medTip('3Y (cumulative)'), get: n => n.m3y, bar: 's' },
    bestCol('best', 'Best 1Y', n => n.best), bestCol('worst', 'Worst 1Y', n => n.worst),
  ];
  for (const c of THM_COLS) if (!c.html && c.t !== 'text') { const g = c.get; c.why = n => n && fin(n.n) && n.nm === 0 ? 'no plain fund in this node' : 'fewer funds than the window needs'; }
  /* asset class → segment → its themes, each level in the sort the reader chose; a theme the filters keep brings its segment along */
  function thmArrange(sorted) {
    const keep = new Set(sorted);
    const acOrder = new Map();
    for (const n of NODES) if (n.lvl === 1) acOrder.set(n.ac, (acOrder.get(n.ac) || 0) + (n.aum || 0) + n.n * 1e-6);
    const acs = [...acOrder.entries()].sort((a, b) => b[1] - a[1]).map(e => e[0]);
    const pos = new Map(sorted.map((n, i) => [n, i]));
    const items = [];
    for (const ac of acs) {
      const segN = NODES.filter(n => n.lvl === 1 && n.ac === ac);
      const kids = seg => sorted.filter(n => n.lvl === 2 && n.ac === ac && n.seg === seg.seg);
      const show = segN.filter(sg => keep.has(sg) || kids(sg).length).sort((a, b) => (pos.has(a) ? pos.get(a) : 1e9) - (pos.has(b) ? pos.get(b) : 1e9));
      if (!show.length) continue;
      const tot = sumN(segN.map(n => n.aum)), cnt = sum(segN.map(n => n.n));
      items.push({ gh: `<span class="etf-gh">${E(ac || 'Unfiled')}</span> <span class="muted">${plural(cnt, 'fund')}${fin(tot) ? ' · ' + E(usd(tot)) : ''}</span>` });
      for (const sg of show) { items.push(sg); for (const k of kids(sg)) items.push(k); }
    }
    return items;
  }
  function pageThemes() {
    const B = pool();
    const nodes = themeNodes(B);
    const how = `One row per segment, with its themes indented beneath it. Funds and AUM count every fund the switches keep; the medians use plain funds only (unless leverage says Leveraged & inverse). ` +
      `Best / Worst 1Y name the plain fund with the highest / lowest 1-year total return in the node. A row opens the Screener on exactly those funds.`;
    return sect('etf-themes', 'Themes & sectors', `asset class → segment → theme · ${plural(nodes.filter(n => n.lvl === 1).length, 'segment')}, ${plural(nodes.filter(n => n.lvl === 2).length, 'theme')} · a row opens the Screener`,
      dtable({ id: 'thm', cols: THM_COLS, rows: nodes, def: { k: 'aum', dir: 'desc' }, unit: 'segments & themes', arrange: thmArrange, limit: 400,
        attrs: n => ` data-etf-go="n:${n.i}" tabindex="0"`, cls: n => n.lvl === 1 ? 'etf-r-seg' : 'etf-r-th', empty: 'No fund passes the switches above.' }), how);
  }

  /* ─────────────────────────── Leveraged & inverse ─────────────────────────── */
  const levKey = r => { const u = SV(r, 'und').toUpperCase(); if (u) return (isStk(r) ? 's:' : 'u:') + u; const ix = SV(r, 'idx'); return ix ? 'i:' + ix : 'o:'; };
  function levArrange(sorted) {
    const G = new Map();
    for (const r of sorted) { const k = levKey(r); if (!G.has(k)) G.set(k, []); G.get(k).push(r); }
    const order = [...G.entries()].map(([k, rs]) => [k, rs, sumN(rs.map(r => r.$.own))]).sort((a, b) => (b[2] || 0) - (a[2] || 0) || b[1].length - a[1].length);
    const items = [];
    for (const [k, rs, aum] of order) {
      let gh;
      if (k.startsWith('u:')) {
        const u = k.slice(2), ur = rowOf(u);
        gh = `<span class="etf-gh">${ur ? fl(u) : E(u)}</span> ${ur ? `<span class="etf-ghn">${E(SV(ur, 'n'))}</span> <span class="etf-ghm">plain fund: 1M ${fmtCell('pct', NV(ur, 'r1m'))} · 3M ${fmtCell('pct', NV(ur, 'r3m'))} · 1Y ${fmtCell('pct', NV(ur, 'r1y'))}</span>` : ''}`;
      } else if (k.startsWith('s:')) {
        const r0 = rs[0];
        gh = `<span class="etf-gh">${holdLink(SV(r0, 'utv') || k.slice(2), SV(r0, 'un'))}</span> <span class="etf-ghm">the stock itself: 1M ${fmtCell('pct', undR(r0, '1m'))} · 3M ${fmtCell('pct', undR(r0, '3m'))} · 1Y ${fmtCell('pct', undR(r0, '1y'))}</span>`;
      } else if (k.startsWith('i:')) gh = `<span class="etf-gh">${E(k.slice(2))}</span> <span class="etf-ghm muted">no plain ETF tracks this index — decay is not measured (never guessed)</span>`;
      else gh = `<span class="etf-gh">No index or stock identified</span> <span class="etf-ghm muted">decay is not measured (never guessed)</span>`;
      items.push({ gh: gh + ` <span class="muted">· ${plural(rs.length, 'fund')}${fin(aum) ? ' · ' + E(usd(aum)) : ''}</span>` });
      for (const r of rs) items.push(r);
    }
    return items;
  }
  function pageLeveraged() {
    const B = pool({ lv: 'lev' });
    const cols = withMk(['s', 'n', 'levf', 'r1d', 'r1m', 'r3m', 'r1y', 'fxu1y', 'dec1m', 'dec3m', 'dec1y', 'vol1y', 'aum', 'f1m'].map(k => C[k]), multi());
    const how = DECAY_HOW;
    return sect('etf-lev', 'Leveraged & inverse', `daily-reset funds grouped by what they multiply — a plain ETF, or the stock itself for single-stock funds · decay = delivered − factor × underlying · ${plural(B.length, 'fund')}`,
      dtable({ id: 'lev', cols, rows: B, def: { k: 'levf', dir: 'desc' }, unit: 'leveraged & inverse funds', arrange: levArrange, tie: byAum, lead: ['dec1y'], attrs: rowAttr, cls: markCls,
        empty: 'No leveraged or inverse fund passes the switches above — scope Main hides funds under $100M.' }), how);
  }

  /* ─────────────────────────── profiles: a fund's shard record and its weekly series ─────────────────────────── */
  /* undefined = still loading · null = not built (no shard, or no record in it) · object */
  function prof(s) {
    const r = rowOf(s);
    if (!r) return null;
    const e = shard(r.$.pb);
    if (e.data === undefined) return undefined;
    const p = e.data ? e.data[r.$.s] : null;
    return p && typeof p === 'object' && !Array.isArray(p) ? p : null;
  }
  const STEP = { D: DAY, W: 7 * DAY };
  /* ser: { t0, step "W" | "D" | "M" | days, tr [levels], px [levels], d? [dates] } → [[t, level]] (finite, positive) */
  function serOf(p, k) {
    const s = p && p.ser;
    if (!s || typeof s !== 'object') return [];
    const a = arr(s[k]);
    if (a.length < 2) return [];
    const ds = Array.isArray(s.d) && s.d.length === a.length ? s.d : null, t0 = parseD(s.t0), st = str(s.step).toUpperCase() || 'W';
    if (!ds && t0 === null) return [];
    const out = [];
    for (let i = 0; i < a.length; i++) {
      const v = a[i];
      if (!fin(v) || v <= 0) continue;
      let t;
      if (ds) t = parseD(ds[i]);
      else if (st === 'M') { const d0 = new Date(t0); t = Date.UTC(d0.getUTCFullYear(), d0.getUTCMonth() + i, d0.getUTCDate()); }
      else t = t0 + i * (STEP[st] || (fin(+st) && +st > 0 ? +st * DAY : 7 * DAY));
      if (t !== null && (!out.length || t > out[out.length - 1][0])) out.push([t, v]);
    }
    return out;
  }
  const RANGE_Y = { '1y': 1, '5y': 5, max: null };
  function atOrBefore(pts, t) { let v = null; for (const p of pts) { if (p[0] <= t) v = p[1]; else break; } return v; }
  /* the range's points, starting at the last point on or before the range start (a whole window), ending at tEnd */
  function cut(pts, cr, tEnd) {
    if (!pts.length) return [];
    const y = RANGE_Y[cr], from = y ? tEnd - y * 365.25 * DAY : -Infinity;
    let i0 = 0;
    for (let i = 0; i < pts.length; i++) { if (pts[i][0] <= from) i0 = i; else break; }
    return pts.slice(i0).filter(p => p[0] <= tEnd);
  }
  function rebase(pts, t0) {
    const b = atOrBefore(pts, t0);
    return fin(b) && b > 0 ? pts.filter(p => p[0] >= t0).map(p => [p[0], p[1] / b * 100]) : [];
  }
  const ddOf = pts => { let pk = -Infinity; return pts.map(p => { if (p[1] > pk) pk = p[1]; return [p[0], p[1] / pk - 1]; }); };
  const trLevel = r => { const p = r ? prof(r.$.s) : null, s = p ? serOf(p, 'tr') : []; return s.length ? s[s.length - 1][1] : null; };
  /* the range chips (1Y · 5Y · Max) every chart shares */
  const rangeChips = () => `<span class="etf-seg etf-crs" role="group" aria-label="Chart range">${CRS.map(([id, lab]) =>
    `<button class="etf-sg${S.cr === id ? ' on' : ''}" data-etf-set="cr:${id}" aria-pressed="${S.cr === id}">${E(lab)}</button>`).join('')}</span>`;
  /* list: [{ s, slot, ref }] → the rebased total-return chart, or one line saying what is missing */
  function trChart(list, o) {
    o = o || {};
    const got = [], miss = [], wait = [];
    for (const it of list) {
      const p = prof(it.s);
      if (p === undefined) { wait.push(it.s); continue; }
      const pts = serOf(p, 'tr');
      if (pts.length < 2) { if (!it.ref) miss.push(it.s); continue; }
      got.push({ it, pts });
    }
    const main = got.filter(g => !g.it.ref);
    if (!main.length) {
      if (wait.length) return one('Loading the history…', 'etf-wait');
      return one(`No weekly total-return history for ${E(miss.join(', ') || 'these funds')} in the file yet — the chart appears once the nightly history job has filled it. The returns above come from TradingView's figures.`, 'etf-gap');
    }
    const tEnd = Math.min(...got.map(g => g.pts[g.pts.length - 1][0]));
    const cuts = got.map(g => ({ g, c: cut(g.pts, S.cr, tEnd) })).filter(x => x.c.length > 1);
    if (!cuts.length) return one('Not enough history in this range — try Max.', 'etf-gap');
    const t0 = Math.max(...cuts.filter(x => !x.g.it.ref).map(x => x.c[0][0]));
    const series = cuts.map(({ g, c }) => ({ lab: g.it.s, slot: g.it.slot || 0, ref: !!g.it.ref, pts: rebase(c, t0) })).filter(s => s.pts.length > 1);
    const lead = series.find(s => !s.ref);
    const svg = lineChart({ series, dd: o.dd && lead ? ddOf(lead.pts) : null, h: o.h || 230, aria: (o.aria || 'total return') + ' from ' + fmtDY(iso(t0)) });
    const note = (miss.length ? `no history yet for ${E(miss.join(', '))}` : '') + (wait.length ? (miss.length ? ' · ' : '') + `loading ${E(wait.join(', '))}…` : '');
    return svg + (note ? `<div class="etf-cnote muted">${note}</div>` : '');
  }

  /* ─────────────────────────── the Company view, and where a holding goes ─────────────────────────── */
  const US_EX = /^(NASDAQ|NYSE|AMEX|NYSE ARCA|ARCA|NYSEARCA|BATS|CBOE|OTC)$/i;
  /* a holding's TradingView symbol → the Cockpit's own symbol when the Company view knows the company, else null */
  function coSym(tv) {
    try {
      if (typeof cvIndex !== 'function') return null;
      const idx = cvIndex();
      if (!idx || typeof idx.has !== 'function') return null;
      const t = str(tv), i = t.indexOf(':'), ex = i < 0 ? '' : t.slice(0, i), code = i < 0 ? t : t.slice(i + 1);
      if (i > 0 && typeof cvTvIndex === 'function') { const m = cvTvIndex(), u = 'https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(t); if (m && typeof m.get === 'function' && m.get(u)) return m.get(u); }
      if (!ex || US_EX.test(ex)) for (const c of [code, code.replace(/\./g, '-')]) if (idx.has(c)) return c;
    } catch (e) { /* the Company view is not loaded */ }
    return null;
  }
  const codeOf = tv => { const t = str(tv), i = t.indexOf(':'); return i < 0 ? t : t.slice(i + 1); };
  const hHref = tv => '#etf/holders?s=' + encodeURIComponent(str(tv)).replace(/%3A/gi, ':');
  /* a holding: its code opens the Company view when the Cockpit knows it; "who holds it" opens Holders */
  function holdLink(tv, nm) {
    const co = coSym(tv), code = codeOf(tv);
    const tk = co ? `<button class="etf-co" data-etf-co="${E(co)}"${tip('open ' + (nm || code) + ' in the Company view')}>${E(code)}</button>` : `<span class="etf-hk">${E(code)}</span>`;
    return `${tk} <a class="etf-hn" href="${E(hHref(tv))}"${tip('which ETFs hold ' + (nm || code) + ' in their top 10')}>${E(nm || tv)}</a>`;
  }
  const tvSymUrl = r => { let t = SV(r, 'tv'); if (!t) { const x = SV(r, 'x'); t = x ? x + ':' + r.$.s : ''; } return t ? 'https://www.tradingview.com/symbols/' + encodeURIComponent(t.replace(':', '-')) + '/' : null; };

  /* ─────────────────────────── Holders ─────────────────────────── */
  /* the stock the reader asked for → TradingView symbols, best first: an exact symbol, a ticker on any exchange, or a name */
  function hResolve(q) {
    if (!H.data) return null;
    const t = str(q).trim();
    if (!t) return { keys: [], exact: false };
    const byN = k => arr(H.data.h[k]).length, T = t.toUpperCase();
    if (Object.prototype.hasOwnProperty.call(H.data.h, T)) return { keys: [T], exact: true };
    const codes = hCodes(), T2 = T.replace(/[.\-_]/g, '');
    const ex = codes.filter(c => c[1] === T || c[1].replace(/[.\-_]/g, '') === T2).map(c => c[0]);
    if (ex.length) return { keys: ex.sort((a, b) => byN(b) - byN(a)), exact: true };
    const tl = t.toLowerCase();
    return { keys: tl.length >= 2 ? codes.filter(c => c[2] && c[2].includes(tl)).map(c => c[0]).sort((a, b) => byN(b) - byN(a)).slice(0, 12) : [], exact: false };
  }
  const hName = k => (H.data && H.data.names && str(H.data.names[k])) || codeOf(k);
  /* the most-held stocks among the funds in view: funds holding it in their top 10, implied $ held, the biggest holder */
  const MH = new WeakMap();
  function mostHeld(B) {
    const c = MH.get(B);
    if (c && c.v === H.v) return c.rows;
    const inB = new Map(B.map(r => [r.$.s, r])), out = [];
    for (const k of Object.keys(H.data.h)) {
      let n = 0, imp = 0, top = null, topV = -1, wmax = null;
      for (const e of arr(H.data.h[k])) {
        if (!Array.isArray(e)) continue;
        const r = inB.get(String(e[0]).toUpperCase()), w = wNorm(e[1]);
        if (!r || !fin(w)) continue;
        n++;
        const v = fin(r.$.own) ? w * r.$.own : null;
        if (fin(v)) { imp += v; if (v > topV) { topV = v; top = r; } }
        if (wmax === null || w > wmax) wmax = w;
      }
      if (n) out.push({ k, code: codeOf(k), nm: hName(k), n, imp: imp || null, top, topV: topV >= 0 ? topV : null, wmax });
    }
    MH.set(B, { v: H.v, rows: out });
    return out;
  }
  const MH_COLS = [
    { k: 'code', lab: 'Stock', t: 'text', u: 'text', id: true, d0: 'asc', tipD: 'the stock — click the row for every ETF that holds it', get: o => o.code,
      html: o => { const co = coSym(o.k); return co ? `<button class="etf-co" data-etf-co="${E(co)}"${tip('open ' + o.nm + ' in the Company view')}>${E(o.code)}</button>` : `<b>${E(o.code)}</b>`; } },
    { k: 'nm', lab: 'Name', t: 'text', u: 'text', d0: 'asc', cls: 'etf-nmc', tipD: 'the company', get: o => o.nm, html: o => `<span class="etf-nm"${tip(o.k)}>${E(o.nm)}</span>` },
    { k: 'n', lab: 'ETFs', t: 'num', u: 'int', bar: 'u', tipD: 'how many funds in view hold it in their top 10', get: o => o.n },
    { k: 'imp', lab: 'Implied $ held', t: 'num', u: 'usd', bar: 'r', tipD: 'Σ weight × AUM over those funds — dollars of the stock held through top-10 positions (a floor: smaller positions are not in the data)', get: o => o.imp },
    { k: 'wmax', lab: 'Max weight', t: 'num', u: 'frac', dp: 1, bar: 'u', tipD: 'the largest weight any of those funds gives it', get: o => o.wmax },
    { k: 'top', lab: 'Biggest holder', t: 'text', u: 'text', d0: 'asc', tipD: 'the fund holding the most dollars of it (weight × AUM)', get: o => o.top ? o.top.$.s : null,
      html: o => o.top ? `${fl(o.top.$.s)} <small class="muted">${E(usd(o.topV))}</small>` : na('no holder in view has an AUM') },
  ];
  /* the funds holding one stock: weight comes from the index entry, so the columns read it through HW */
  let HW = new Map();
  const HLD_COLS = () => withMk([C.s, C.n, C.grp,
    { k: 'hw', lab: 'Weight', t: 'num', u: 'frac', dp: 2, bar: 'u', tipD: 'the stock\'s share of the fund (top-10 data)', get: r => finOr(HW.get(r.$.s)),
      pre: [['≥ 5%', { lo: 0.05, hi: null }], ['≥ 10%', { lo: 0.1, hi: null }]] },
    C.aum,
    { k: 'imp', lab: 'Implied $ held', t: 'num', u: 'usd', bar: 'r', tipD: 'weight × AUM: roughly how many dollars of the stock the fund holds', get: r => { const w = HW.get(r.$.s); return fin(w) && fin(r.$.own) ? w * r.$.own : null; },
      why: r => r.$.xl ? `a cross-listing of ${r.$.xl} — its AUM is the whole fund, counted on ${r.$.xl}` : fin(r.$.aum) ? '' : 'no AUM served for this fund' },
    C.r1m, C.r1y, C.er], multi());
  function pageHolders() {
    const box = `<div class="etf-hbox"><span class="etf-qi" aria-hidden="true">⌕</span><input type="search" id="etf-hq" class="etf-in etf-hq" value="${E(S.hs)}" placeholder="a stock: NVDA, Apple, TSE:7203…" aria-label="Find a stock" autocomplete="off" spellcheck="false" maxlength="40"${tip('a ticker, a TradingView symbol (EXCHANGE:CODE) or part of a company name — Enter searches')}></div>`;
    if (H.data === undefined) { loadHolders(); return sect('etf-hold', 'Holders', 'which ETFs hold a stock in their top 10', box + one('Loading the holdings index…', 'etf-wait'), ''); }
    if (H.data === null) return sect('etf-hold', 'Holders', 'which ETFs hold a stock in their top 10', box + one('The holdings index (etf/holders.json) is not built yet — the nightly ETF build writes it.', 'etf-gap'), '');
    const B = pool();
    const how = `Built from each fund's 10 largest holdings (TradingView, anonymous: top 10 only). A fund that holds the stock below its top 10 is not listed, so counts and dollars are floors. ` +
      `Implied $ held = the stock's weight × the fund's AUM: a fund of $10B with 5% in the stock holds about $500M of it. Holdings are as of each fund's last report.`;
    if (!str(S.hs).trim()) {
      const rows = mostHeld(B);
      return sect('etf-hold', 'Holders', `search a stock to see every ETF that holds it in its top 10 · below: the most-held stocks among the ${num(B.length, 0)} funds in view`, box +
        dtable({ id: 'mh', cols: MH_COLS, rows, def: { k: 'imp', dir: 'desc' }, unit: 'stocks', limit: 50, attrs: o => ` data-etf-set="hs:${E(o.k)}" tabindex="0"`, empty: 'No fund in view reports its holdings.' }), how);
    }
    const R = hResolve(S.hs);
    if (!R.keys.length) return sect('etf-hold', 'Holders', 'which ETFs hold a stock in their top 10', box + one(`No stock matching “${E(S.hs)}” is in any fund's top 10. Try the ticker (NVDA), a name (Nvidia) or EXCHANGE:CODE.`), how);
    if (!R.exact && R.keys.length > 1) {
      const pick = R.keys.map(k => `<button class="etf-chip" data-etf-set="hs:${E(k)}"${tip(k + ' — held by ' + plural(arr(H.data.h[k]).length, 'fund'))}>${E(hName(k))} <small>${E(k)}</small></button>`).join('');
      return sect('etf-hold', 'Holders', 'which ETFs hold a stock in their top 10', box + `<div class="etf-picks"><span class="muted">Which one?</span> ${pick}</div>`, how);
    }
    const k = R.keys[0], nm = hName(k), all = arr(H.data.h[k]);
    HW = new Map();
    for (const e of all) if (Array.isArray(e) && fin(wNorm(e[1]))) HW.set(String(e[0]).toUpperCase(), wNorm(e[1]));
    const rows = B.filter(r => HW.has(r.$.s));
    const imp = sum(rows.map(r => fin(r.$.own) ? HW.get(r.$.s) * r.$.own : null));
    let big = null;
    for (const r of rows) if (fin(r.$.own) && (!big || HW.get(r.$.s) * r.$.own > HW.get(big.$.s) * big.$.own)) big = r;
    const other = R.keys.length > 1 ? `<div class="etf-picks"><span class="muted">Also listed as</span> ${R.keys.slice(1, 6).map(o => `<button class="etf-chip" data-etf-set="hs:${E(o)}">${E(o)} <small>${num(arr(H.data.h[o]).length, 0)}</small></button>`).join('')}</div>` : '';
    const co = coSym(k);
    const head = `<div class="etf-hhead"><b class="etf-hname">${E(nm)}</b> <span class="muted">${E(k)}</span>${co ? ` <button class="etf-chip" data-etf-co="${E(co)}">Company view →</button>` : ''}</div>` +
      one(`In the top 10 of <b>${num(all.length, 0)}</b> ETFs; the <b>${num(rows.length, 0)}</b> in view hold about <b>${E(usd(imp))}</b> of it through those positions` +
        (big ? ` — the most through ${fl(big.$.s)} (${E(usd(HW.get(big.$.s) * big.$.aum))}, ${E(pc(HW.get(big.$.s), 1))} of the fund).` : '.') +
        (all.length > rows.length ? ` <span class="muted">${num(all.length - rows.length, 0)} more are hidden by the switches above (scope Main hides funds under $100M).</span>` : ''), 'etf-hsum');
    return sect('etf-hold', 'Holders', `every ETF holding ${E(codeOf(k))} in its top 10 · weight bars · implied $ = weight × AUM`, box + other + head +
      dtable({ id: 'hld', cols: HLD_COLS(), rows, def: { k: 'imp', dir: 'desc' }, unit: 'funds', total: all.length, tie: byAum, lead: ['hw', 'imp'], attrs: rowAttr, cls: markCls,
        countTip: 'funds in view holding the stock in their top 10, of every fund that does', empty: 'No fund the switches keep holds it — set scope to All.' }), how);
  }

  /* ─────────────────────────── Compare ─────────────────────────── */
  const CMP = [['Facts'], ['mk'], ['grp'], ['iss'], ['ln'], ['age'], ['idx'], ['kind'], ['levf'], ['act'],
    ['Returns (total return)'], ['r1w', 'hi'], ['r1m', 'hi'], ['r3m', 'hi'], ['r6m', 'hi'], ['rytd', 'hi'], ['r1y', 'hi'], ['a3y', 'hi'], ['a5y', 'hi'], ['a10y', 'hi'], ['asl', 'hi'],
    ['Risk'], ['vol1y'], ['mdd1y', 'hi'], ['mdd5y', 'hi'], ['mdda', 'hi'], ['cdd', 'hi'], ['beta1y'], ['corr1y'], ['shp3y', 'hi'], ['srt3y', 'hi'], ['upc3y'], ['dnc3y'],
    ['Cost & income'], ['er', 'lo'], ['c10k', 'lo'], ['yld'], ['dfreq'], ['gap1y'],
    ['Size & flows'], ['aum', 'hi'], ['dv30', 'hi'], ['pd'], ['f1m'], ['f1y'], ['f1yp'], ['hc'], ['t10'],
    ['Trend'], ['ma50'], ['ma200'], ['rsi'], ['mom'], ['rs3m']];
  const topMap = p => { const m = new Map(); for (const t of arr(p && p.top)) if (Array.isArray(t) && t[0] && fin(wNorm(t[2]))) m.set(String(t[0]), wNorm(t[2])); return m; };
  /* top-10 overlap of two funds = Σ over shared holdings of the smaller weight (a floor: holdings past the top 10 are not in the data) */
  function overlap(a, b) { let s = 0, n = 0; for (const [k, w] of a) if (b.has(k)) { s += Math.min(w, b.get(k)); n++; } return { v: s, n }; }
  const sectOf = p => { const s = arr(p && p.sect).length ? p.sect : arr(p && p.bsect); return arr(s).filter(x => Array.isArray(x) && x[0] && fin(x[1])).map(x => [str(x[0]), x[1]]); };
  function cmpMatrix(R) {
    const head = `<tr><th class="etf-cmk"></th>${R.map((r, i) => `<th class="etf-cmf etf-st${i % SLOTS}">${fl(r.$.s)}${badges(r, false)}<button class="etf-x" data-etf-csel="-${E(r.$.s)}" aria-label="${E('Remove ' + r.$.s)}"${tip('remove from the comparison')}>✕</button><div class="etf-cmn">${E(SV(r, 'n'))}</div></th>`).join('')}</tr>`;
    const body = CMP.map(([k, better]) => {
      if (!C[k] && better === undefined) return `<tr class="etf-grp"><th colspan="${R.length + 1}">${E(k)}</th></tr>`;
      const c = C[k];
      if (!c) return '';
      const vs = R.map(r => c.get(r));
      const lab = `<th class="etf-cmk"${tip(c.tipF ? c.tipF() : ctip(c))}>${E(c.lab)}</th>`;
      if (c.t !== 'num') return `<tr>${lab}${R.map(r => cellOf(c, r)).join('')}</tr>`;
      const fv = vs.filter(fin), s = fv.length ? Math.max(...fv.map(v => c.bar === 'r' ? Math.sqrt(Math.abs(v)) : Math.abs(v))) : 0;
      const best = better && fv.length > 1 ? (better === 'hi' ? Math.max(...fv) : Math.min(...fv)) : null;
      return `<tr>${lab}${R.map((r, i) => {
        const v = vs[i];
        if (!fin(v)) return `<td class="num">${na(whyNull(r, c))}</td>`;
        const b = c.bar ? barHtml(c, v, s) : '';
        return `<td class="num${b ? ' etf-bc' : ''}${best !== null && v === best ? ' etf-best' : ''}"${best !== null && v === best ? tip('the best of these funds on this row') : ''}>${b}${fmtCell(unitOf(c), v, c.dp)}</td>`;
      }).join('')}</tr>`;
    }).join('');
    return `<div class="etf-twrap"><table class="etf-dt etf-cmp"><thead>${head}</thead><tbody>${body}</tbody></table></div>`;
  }
  function cmpOverlap(R, P) {
    const M = R.map((r, i) => topMap(P[i]));
    if (M.every(m => !m.size)) return one(P.some(p => p === undefined) ? 'Loading the holdings…' : 'None of these funds reports its top 10.', 'etf-gap');
    const head = `<tr><th></th>${R.map((r, i) => `<th class="num etf-st${i % SLOTS}">${E(r.$.s)}</th>`).join('')}</tr>`;
    const body = R.map((r, i) => `<tr><th class="etf-st${i % SLOTS}">${E(r.$.s)}</th>${R.map((r2, j) => {
      if (i === j) return `<td class="num muted"${tip('its top 10 make up ' + pc(NV(r, 't10')) + ' of the fund')}>${fin(NV(r, 't10')) ? E(pc(NV(r, 't10'))) : '—'}</td>`;
      if (!M[i].size || !M[j].size) return `<td class="num">${na('one of the two does not report its top 10')}</td>`;
      const o = overlap(M[i], M[j]);
      return `<td class="num etf-hc ${washA(o.v, 0.6)}"${tip(`${r.$.s} and ${r2.$.s} share ${plural(o.n, 'top-10 holding')}; counting the smaller weight of each, ${pc(o.v, 1)} of the fund overlaps`)}>${E(pc(o.v, 1))}</td>`;
    }).join('')}</tr>`).join('');
    /* the holdings two or more of them share */
    const cnt = new Map();
    M.forEach(m => { for (const k of m.keys()) cnt.set(k, (cnt.get(k) || 0) + 1); });
    const names = new Map();
    P.forEach(p => { for (const t of arr(p && p.top)) if (Array.isArray(t) && t[0]) names.set(String(t[0]), str(t[1])); });
    const shared = [...cnt.entries()].filter(e => e[1] >= 2).sort((a, b) => b[1] - a[1] || sum(M.map(m => m.get(b[0]))) - sum(M.map(m => m.get(a[0])))).slice(0, 15);
    const sh = shared.length ? `<div class="etf-twrap"><table class="etf-dt etf-shr"><thead><tr><th>Shared holding</th>${R.map((r, i) => `<th class="num etf-st${i % SLOTS}">${E(r.$.s)}</th>`).join('')}</tr></thead><tbody>${shared.map(([k]) =>
      `<tr><td class="etf-nmc">${holdLink(k, names.get(k))}</td>${M.map(m => `<td class="num">${m.has(k) ? wbar(m.get(k), 0.25) : '<span class="muted">—</span>'}</td>`).join('')}</tr>`).join('')}</tbody></table></div>` : one('They share no top-10 holding.');
    return `<div class="etf-twrap"><table class="etf-dt etf-ovl"><thead>${head}</thead><tbody>${body}</tbody></table></div>${sh}`;
  }
  function cmpSectors(R, P) {
    const L = P.map(sectOf);
    if (L.every(l => !l.length)) return one(P.some(p => p === undefined) ? 'Loading the exposures…' : 'None of these funds reports a sector breakdown.', 'etf-gap');
    const all = new Map();
    L.forEach(l => { for (const [n, w] of l) all.set(n, Math.max(all.get(n) || 0, w)); });
    const names = [...all.entries()].sort((a, b) => b[1] - a[1]).map(e => e[0]).slice(0, 16), s = Math.max(0.05, ...all.values());
    const maps = L.map(l => new Map(l));
    return `<div class="etf-twrap"><table class="etf-dt etf-sec2"><thead><tr><th>Sector</th>${R.map((r, i) => `<th class="num etf-st${i % SLOTS}">${E(r.$.s)}</th>`).join('')}</tr></thead><tbody>${names.map(n =>
      `<tr><td>${E(n)}</td>${maps.map((m, i) => `<td class="num">${m.has(n) ? wbar(m.get(n), s) : L[i].length ? '<span class="muted">—</span>' : na('no sector data for this fund')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  }
  const CMP_EX = [['SPY', 'VOO', 'IVV'], ['QQQ', 'QQQM'], ['SCHD', 'VYM', 'DGRO'], ['JEPI', 'JEPQ', 'SPY'], ['QQQ', 'TQQQ', 'SQQQ'], ['GLD', 'IAU', 'GLDM'], ['TLT', 'IEF', 'SHY']];
  function pageCompare() {
    const R = S.sel.map(rowOf).filter(Boolean), gone = S.sel.filter(s => !rowOf(s));
    const SL = etfShort();
    const pick = `<div class="etf-cmpbar"><span class="etf-qi" aria-hidden="true">＋</span><input type="search" id="etf-cq" class="etf-in etf-cq" placeholder="add a ticker — QQQ" aria-label="Add a fund to compare" list="etf-dl" autocomplete="off" spellcheck="false" maxlength="24"${tip('type a ticker and press Enter — up to 6 funds')}>` +
      `${dlist()}` + (SL.length ? `<button class="etf-chip" data-etf-csel="short"${tip('compare the ✓ shortlisted funds: ' + SL.slice(0, 6).join(', '))}>✓ Shortlist (${num(SL.length, 0)})</button>` : '') +
      (S.sel.length ? `<button class="etf-chip etf-reset" data-etf-csel="*">✕ Clear</button>` : '') +
      (gone.length ? ` <span class="muted">${E(gone.join(', '))} ${gone.length > 1 ? 'are' : 'is'} not in the file</span>` : '') + `</div>`;
    if (R.length < 2) {
      /* with a market chosen, its three largest plain funds lead the examples */
      const big = S.mk !== 'US' && S.mk !== 'ALL' ? pool({ ac: 'all', lv: 'plain', sc: 'all', q: '' }).slice().sort((a, b) => ((b.$.aum || 0) - (a.$.aum || 0)) || ((NV(b, 'dv30') || 0) - (NV(a, 'dv30') || 0))).slice(0, 3).map(r => r.$.s) : [];
      const ex = (big.length >= 2 ? [big] : []).concat(CMP_EX).filter(g => g.every(s => rowOf(s))).map(g => `<a class="etf-chip" href="#etf/compare?s=${g.map(encodeURIComponent).join(',')}">${E(g.map(codeK).join(' · '))}</a>`).join('');
      return sect('etf-cmp', 'Compare', '2–6 funds side by side', pick + one(`Pick ${R.length ? 'one more fund' : 'two to six funds'} — type tickers above, use “Compare” on a fund page, or shortlist rows (✓) in the Screener and press “Compare selected”.` +
        (ex ? `<div class="etf-picks">Try: ${ex}</div>` : '')), '');
    }
    const P = R.map(r => prof(r.$.s));
    /* the reference line: the one market's benchmark when every fund is from that market; none across markets (each line is in
       its own currency, so no one benchmark is the yardstick) */
    const mks = [...new Set(R.map(r => r.$.mk))], ref = mks.length === 1 ? benchOf(mks[0]) : null, refOn = !!ref && !!rowOf(ref.s) && !R.some(r => r.$.s === ref.s);
    const cl = R.map((r, i) => ({ s: r.$.s, slot: i })).concat(refOn ? [{ s: ref.s, ref: true }] : []);
    const curs = [...new Set(R.map(curOf))];
    const lead = R.filter(r => fin(NV(r, 'r1y'))).sort((a, b) => NV(b, 'r1y') - NV(a, 'r1y'));
    const cheap = R.filter(r => fin(NV(r, 'er'))).sort((a, b) => NV(a, 'er') - NV(b, 'er'));
    const vd = (lead.length > 1 ? `Over 1 year <b>${E(lead[0].$.s)}</b> returned the most (${pv(NV(lead[0], 'r1y'))}) and <b>${E(lead[lead.length - 1].$.s)}</b> the least (${pv(NV(lead[lead.length - 1], 'r1y'))})` : 'Too few 1-year returns to rank') +
      (cheap.length > 1 ? `; <b>${E(cheap[0].$.s)}</b> is the cheapest at ${E(pc(NV(cheap[0], 'er'), 2))} a year ($${E(fnum(NV(cheap[0], 'er') * 1e4, 0))} per $10,000), <b>${E(cheap[cheap.length - 1].$.s)}</b> the dearest at ${E(pc(NV(cheap[cheap.length - 1], 'er'), 2))}` : '') + '.';
    return pick + `<div class="etf-verdict">${typeof bfVerdict === 'function' ? bfVerdict('info', vd, E('Total return, dividends reinvested' + (curs.length > 1 ? ', each in its own trading currency (' + curs.join(', ') + ') — never converted; AUM and flows in US$' : '') + '. Bold marks the best on a row where better is clear (returns, cost, drawdown, Sharpe, size). Descriptive — not a recommendation.')) : `<div class="bf-verdict bf-t-info"><div class="bf-vh">${vd}</div></div>`}</div>` +
      sect('etf-cmpm', 'Side by side', `${plural(R.length, 'fund')} · facts, returns, risk, cost, size, trend · bars scaled within each row`, cmpMatrix(R),
        'Each row is one measure; each column one fund. Bars are scaled within the row, so the longest bar is the largest value on that row. A dash with a tip means the source has no value (often: the fund is too young for the window).') +
      sect('etf-cmpc', 'Total return, rebased to 100', `${rangeChips()} · every line starts at 100 on the same day · ${refOn ? `<span class="etf-key"><i class="etf-k-ref"></i>${E(ref.lab)}</span>` : mks.length > 1 ? 'each line in its own currency' : ''}`, trChart(cl, { aria: 'total return of ' + R.map(r => r.$.s).join(', ') }),
        'Each line is the fund\'s total return (dividends reinvested) rebased to 100 on the first day all of them have history in the range: 130 means 10,000 became 13,000. The scale is logarithmic, so equal % moves look equal. ' + (refOn ? 'The dashed orange line is ' + E(ref.lab) + ', the market\'s benchmark.' : 'Funds from different markets are each in their own currency, so no benchmark line is drawn.')) +
      sect('etf-cmpo', 'Top-10 overlap', 'how much two funds hold the same thing · diagonal = each fund\'s top-10 share', cmpOverlap(R, P),
        'For two funds, each holding in both top 10s counts at the smaller of its two weights, and those are summed: if A holds Apple at 7% and B at 12%, Apple adds 7%. 40%+ means much of what you own twice is the same. Only the top 10 is in the data, so the true overlap is at least this.') +
      sect('etf-cmps', 'Sector mix', 'the share of each fund in each sector, side by side', cmpSectors(R, P), '');
  }
  /* a datalist for the ticker boxes: the 400 largest funds (a full list would be thousands of options on every repaint) */
  let DL = { v: -1, html: '' };
  function dlist() {
    if (DL.v !== D.v) DL = { v: D.v, html: `<datalist id="etf-dl">${D.rows.slice().sort(byAum).slice(0, 400).map(r => `<option value="${E(r.$.s)}">${E(SV(r, 'n'))}</option>`).join('')}</datalist>` };
    return DL.html;
  }

  /* ─────────────────────────── Tracked (this browser) ─────────────────────────── */
  const TRK = { list: null };
  function trkLoad() {
    if (TRK.list) return TRK.list;
    let a = [];
    try { const j = JSON.parse(localStorage.getItem(TRACK_KEY) || '[]'); if (Array.isArray(j)) a = j.filter(e => e && typeof e === 'object' && typeof e.s === 'string' && TK.test(e.s)).slice(0, 200); } catch (e) { a = []; }
    TRK.list = a;
    return a;
  }
  function trkSave() { try { localStorage.setItem(TRACK_KEY, JSON.stringify(TRK.list || [])); } catch (e) { /* private mode: the list lives until the page closes */ } }
  const trkGet = s => trkLoad().find(e => e.s === s) || null;
  /* an entry: the data date, the fund's price and its benchmark's price that day (spx — SPY for a US fund; b names any other) */
  const trkBench = e => rowOf((e && e.b) || 'SPY');
  function trkAdd(s) {
    const r = rowOf(s);
    if (!r || trkGet(r.$.s)) return false;
    const bk = benchOf(r.$.mk).s, spy = rowOf(bk), e = { s: r.$.s, d: mkAsOf(r.$.mk) || iso(today()), px: lastClose(r), spx: spy ? lastClose(spy) : null };
    if (bk !== 'SPY') e.b = bk;
    const tl = trLevel(r), ts = trLevel(spy);
    if (fin(tl)) e.tr = tl;
    if (fin(ts)) e.str = ts;
    trkLoad().push(e);
    trkSave();
    return true;
  }
  function trkDel(s) { TRK.list = trkLoad().filter(e => e.s !== s); trkSave(); }
  /* since added: the stored total-return level (exact), else the weekly series at the added date, else price only */
  function since(e, r, trK, pxK) {
    if (!e || !r) return { v: null };
    const now = trLevel(r);
    if (fin(e[trK]) && e[trK] > 0 && fin(now)) return { v: now / e[trK] - 1, kind: 'tr' };
    const p = prof(r.$.s), pts = p ? serOf(p, 'tr') : [], t = parseD(e.d);
    if (pts.length && t !== null && pts[0][0] <= t && fin(now)) { const b = atOrBefore(pts, t); if (fin(b) && b > 0) return { v: now / b - 1, kind: 'tr' }; }
    const px = lastClose(r);
    if (fin(e[pxK]) && e[pxK] > 0 && fin(px)) return { v: px / e[pxK] - 1, kind: 'px' };
    return { v: null };
  }
  const trendTxt = r => { const a = NV(r, 'ma200'), b = NV(r, 'ma50'); if (!fin(a)) return null; return a > 0 ? (fin(b) && b < 0 ? 'Up, pulling back' : 'Uptrend') : (fin(b) && b > 0 ? 'Down, bouncing' : 'Downtrend'); };
  function pageTracked() {
    const L = trkLoad();
    const SL = etfShort().filter(s => !trkGet(s));
    const addS = SL.length ? `<button class="etf-chip" data-etf-track="*short"${tip('track every ✓ shortlisted fund: ' + SL.slice(0, 12).join(', '))}>+ Track ✓ shortlisted (${num(SL.length, 0)})</button>` : '';
    const how = `Kept in this browser only (nothing leaves it). When you track a fund the tab notes the data date, the fund's price and its benchmark's price that day — SPY for a US fund, its own market's benchmark otherwise (and the total-return level once the history is built). ` +
      `Since added = total return from then to the latest data, dividends included — or price only (marked “price”) until the fund's history is in the file; in the fund's own currency. vs benchmark = (1 + fund) ÷ (1 + benchmark) − 1: +3% means it beat its benchmark by about 3%.`;
    if (!L.length) return sect('etf-trk', 'Tracked', 'funds you track in this browser', one(`Nothing tracked yet. Open a fund (click its ticker) and press <b>+ Track</b>${SL.length ? ', or track your ✓ shortlist:' : '.'} ${addS}`), how);
    const EM = new Map(L.map(e => [e.s, e]));
    const rows = [], gone = [];
    for (const e of L) { const r = rowOf(e.s); if (r) { rows.push(r); prof(r.$.s); const b = trkBench(e); if (b) prof(b.$.s); } else gone.push(e.s); }
    const fS = r => since(EM.get(r.$.s), r, 'tr', 'px'), sS = r => since(EM.get(r.$.s), trkBench(EM.get(r.$.s)), 'str', 'spx');
    const bLab = r => { const b = trkBench(EM.get(r.$.s)); return b ? (b.$.s === 'SPY' ? 'SPY' : benchOf(b.$.mk).lab) : 'its benchmark'; };
    const kindTip = o => o.kind === 'px' ? 'price only — dividends are left out until the fund\'s history is in the file' : 'total return, dividends reinvested';
    const pxC = (k, lab, t, g) => ({ k, lab, t: 'num', u: 'usd0', tipD: t + ' — in the fund\'s own currency', get: g, html: r => { const v = g(r); return fin(v) ? `<span class="etf-v">${E(pxTxt(r, v))}</span>` : na('no price for that day'); } });
    const cols = withMk([C.s, C.n,
      { k: 'added', lab: 'Added', t: 'date', u: 'date', d0: 'desc', tipD: 'the data date when you tracked it', get: r => (EM.get(r.$.s) || {}).d || null, html: r => E(fmtDY((EM.get(r.$.s) || {}).d)) },
      pxC('pxt', 'Price then', 'the fund\'s price on the day you tracked it', r => finOr((EM.get(r.$.s) || {}).px)),
      pxC('pxn', 'Price now', 'the last close in the file', r => lastClose(r)),
      { k: 'sin', lab: 'Since added', t: 'num', u: 'pct', bar: 's', tipD: 'return since you tracked it — total return when the history allows, else price only', get: r => fS(r).v,
        html: r => { const o = fS(r); return fin(o.v) ? `<span${tip(kindTip(o))}>${fmtCell('pct', o.v)}${o.kind === 'px' ? '<small class="etf-pxm"> price</small>' : ''}</span>` : na('no price for the day it was added'); } },
      { k: 'ssin', lab: 'Benchmark since', t: 'num', u: 'pct', tipD: 'the fund\'s benchmark over the same span — SPY for a US fund, its own market\'s benchmark otherwise', get: r => sS(r).v,
        html: r => { const v = sS(r).v; return fin(v) ? `<span${tip(bLab(r) + ' since you tracked it')}>${fmtCell('pct', v)}</span>` : na('no price for the benchmark that day'); } },
      { k: 'vs', lab: 'vs benchmark', t: 'num', u: 'pct', bar: 's', tipD: '(1 + fund since added) ÷ (1 + benchmark since added) − 1', get: r => { const a = fS(r).v, b = sS(r).v; return fin(a) && fin(b) && b > -1 ? (1 + a) / (1 + b) - 1 : null; } },
      C.r1m, C.r3m,
      { k: 'trend', lab: 'Trend', t: 'text', u: 'text', d0: 'asc', tipD: 'price against its 200-day and 50-day averages: above the 200-day = uptrend', get: r => trendTxt(r),
        html: r => { const t = trendTxt(r); return t ? `<span class="${/^Up/.test(t) ? 'bull' : 'bear'}"${tip('vs 200-day ' + sp(NV(r, 'ma200')) + ' · vs 50-day ' + sp(NV(r, 'ma50')))}>${E(t)}</span>` : na('no moving averages served'); } },
      { k: 'rm', lab: '', t: 'text', u: 'text', tipD: 'stop tracking', get: () => null, html: r => `<button class="etf-x" data-etf-track="-${E(r.$.s)}" aria-label="${E('Stop tracking ' + r.$.s)}"${tip('stop tracking ' + r.$.s)}>✕</button>` }], new Set(rows.map(r => r.$.mk)).size > 1);
    const cnt = rows.map(r => fS(r).v).filter(fin), beat = rows.filter(r => { const a = fS(r).v, b = sS(r).v; return fin(a) && fin(b) && a > b; }).length;
    const vd = cnt.length ? `${plural(rows.length, 'tracked fund')}: median ${pv(median(cnt))} since added; ${num(beat, 0)} of ${num(cnt.length, 0)} ahead of their benchmark over the same span.` : `${plural(rows.length, 'tracked fund')}.`;
    return sect('etf-trk', 'Tracked', `${vd} ${addS}`, (gone.length ? one(`${E(gone.join(', '))} ${gone.length > 1 ? 'are' : 'is'} no longer in the file. ${gone.map(s => `<button class="etf-chip" data-etf-track="-${E(s)}">✕ ${E(s)}</button>`).join(' ')}`, 'etf-gap') : '') +
      dtable({ id: 'trk', cols, rows, def: { k: 'added', dir: 'desc' }, unit: 'tracked funds', tie: byAum, attrs: rowAttr, cls: markCls, empty: 'Nothing tracked.' }), how);
  }

  /* ─────────────────────────── the fund page ─────────────────────────── */
  const DECAY_HOW = `<b>How decay works.</b> A 3× fund resets every day: it aims for three times the index's move TODAY, not over a month or a year. Over longer spans that reset costs money whenever the index swings. ` +
    `Worked example: the index rises 10% one day and falls 10% the next. $100 → $110 → $99: the index is down <b>1%</b>. The 3× fund goes $100 → $130 (+30%) → $91 (−30%): down <b>9%</b>, not 3 × −1% = −3%. ` +
    `The missing 6 points are decay. In a steady trend the reset can work the other way (+10% two days running: index +21%, 3× fund +69%, more than 3 × 21% = 63%). ` +
    `<br><b>Decay</b> here = what the fund delivered − factor × the underlying's return over the same window and from the same start date, total return. The underlying is the largest plain ETF on the same index — or, for a single-stock fund (NVDL, TSLL…), the stock itself, identified from the fund's name, holdings and index and checked against TradingView's US list. Where there is none, or the clues disagree, decay is left blank — never guessed. ` +
    `Single stocks swing far more than indexes, so their funds lose far more to the reset: a 2× fund on a stock that swings 60% a year gives up roughly a third of a year's return (0.6² ≈ 0.36) even when the stock ends flat. ` +
    `Inverse funds (−1×, −3×) lose to the same reset in choppy markets. These funds are built for days, not years.`;
  const dqN = r => { const v = NV(r, 'dq'); return fin(v) && v > 0 ? v : 0; };
  const dqTip = () => (D.meta.dq && str(D.meta.dq.tip)) || 'data check: TradingView\'s history for this fund has a one-day jump that reverses the next day — returns spanning that day may be off';
  const dqBadge = r => dqN(r) ? `<span class="etf-b etf-b-dq"${tip(dqTip() + ' (' + plural(dqN(r), 'day') + ')')}>⚠</span>` : '';
  function fundVerdict(r) {
    const x = r.$, pm = peerMedian(r, 'r1y'), y = NV(r, 'r1y'), bo = benchOf(x.mk), b = benchV('r1y', x.mk), er = NV(r, 'er'), f = ownF(r, 'f1m'), cd = NV(r, 'cdd'), cur = curOf(r);
    const where = x.mk === 'US' ? '' : ' listed in ' + mkName(x.mk);
    const kind = [x.ac, x.seg, x.th].filter(Boolean).join(' › ') || 'fund';
    const what = `<b>${E(x.s)}</b> is ${E(usd(x.own) === '—' ? (/^[aeiou]/i.test(kind) ? 'an' : 'a') : 'a ' + usd(x.own))} ${E(kind)}${!x.plain ? ' ' + E(levTxt(x.lev)) + ' daily' : ''} fund${E(where)}` +
      (x.xl ? ` — a cross-listing of ${fl(x.xl)} (its AUM, ${E(usd(x.aum))}, is the whole fund)` : '') +
      (SV(r, 'idx') ? ` tracking <b>${E(SV(r, 'idx'))}</b>` : SV(r, 'act') !== '' && truthy(V(r, 'act')) ? ' run by a manager (no index)' : '') + (fin(er) ? ` for ${E(pc(er, 2))} a year` : '');
    const perf = fin(y) ? `; over 1 year ${pv(y)} total return${cur !== 'USD' ? ' in ' + E(cur) : ''}` + (fin(b) && x.s !== bo.s ? ` against ${E(bo.lab)} ${pv(b)}` : '') + (fin(pm.v) ? ` and its group's median ${pv(pm.v)} (${E(pm.lab)})` : '') : '';
    const dd = fin(cd) ? (cd > -0.01 ? '; it is at its high' : `; ${E(sp(cd))} below its high`) : '';
    const fl1 = fin(f) && Math.abs(f) >= 1e5 ? `; money ${f > 0 ? 'in' : 'out'} last month (<span class="${ink(f)}">${E(usdS(f))}</span>)` : '';
    const tone = !fin(y) ? 'info' : fin(b) && x.s !== bo.s ? (y >= b ? 'bull' : 'bear') : 'info';
    const sub = 'Descriptive — what the fund is and did, never a forecast or a recommendation.' + (truthy(V(r, 'rb')) ? ' Returns: TradingView\'s NAV total return and price change until the daily history is built.' : '');
    return `<div class="etf-verdict">${typeof bfVerdict === 'function' ? bfVerdict(tone, what + perf + dd + fl1 + '.', E(sub)) : `<div class="bf-verdict bf-t-${tone}"><div class="bf-vh">${what + perf + dd + fl1}.</div></div>`}</div>`;
  }
  function fundHead(r, p) {
    const x = r.$, on = shortSet().has(x.s), tr = !!trkGet(x.s), inC = S.sel.includes(x.s), tvu = tvSymUrl(r);
    const M = mkOf(x.mk) || {};
    const sub = [SV(r, 'iss'), SV(r, 'br') && SV(r, 'br') !== SV(r, 'iss') ? SV(r, 'br') : '', x.ln ? 'launched ' + fmtDY(x.ln) + ' · ' + ageTxt(x.age) : '', (x.mk === 'US' ? '' : (M.flag ? M.flag + ' ' : '') + (M.name || x.mk) + ' · ') + SV(r, 'x'), fin(lastClose(r)) ? pxTxt(r, lastClose(r)) : ''].filter(Boolean);
    const acts = `<button class="etf-chip${on ? ' active' : ''}" data-etf-short="${E(x.s)}" aria-pressed="${on}"${tip('the Cockpit\'s ✓ shortlist — a consequence-free mark shared with every tab')}>✓ ${on ? 'Shortlisted' : 'Shortlist'}</button>` +
      `<button class="etf-chip${tr ? ' active' : ''}" data-etf-track="${tr ? '-' : '+'}${E(x.s)}" aria-pressed="${tr}"${tip(tr ? 'tracked since ' + fmtDY(trkGet(x.s).d) + ' — click to stop' : 'track it in this browser: return since today against ' + benchOf(x.mk).lab + ', on the Tracked page')}>${tr ? '● Tracked' : '+ Track'}</button>` +
      `<button class="etf-chip${inC ? ' active' : ''}" data-etf-csel="${inC ? '-' : '+'}${E(x.s)}"${tip(inC ? 'in the comparison (' + S.sel.join(', ') + ') — click to remove' : 'add to Compare (' + (S.sel.length ? S.sel.join(', ') : 'empty') + ')')}>${inC ? '⇆ In Compare' : '⇆ Compare'}</button>` +
      (S.sel.length >= 2 && inC ? `<a class="etf-chip" href="#etf/compare?s=${S.sel.map(encodeURIComponent).join(',')}">Open Compare →</a>` : '') +
      (tvu ? `<a class="etf-chip etf-tv" href="${E(tvu)}" target="_blank" rel="noopener"${tip('the fund on TradingView (a new tab)')}>TradingView ↗</a>` : '');
    const desc = p && str(p.d) ? `<p class="etf-desc">${E(p.d)}</p>` : p === undefined ? `<p class="etf-desc muted">Loading the description…</p>` : `<p class="etf-desc muted">No description in the file${p === null ? ' — this fund\'s profile is not built yet' : ''}.</p>`;
    const dqs = p && arr(p.dq).filter(d => Array.isArray(d) && d[0]);
    const dqLine = dqN(r) ? `<div class="etf-dq">${dqBadge(r)} <button class="etf-howb" data-etf-set="fold:dq" aria-expanded="${!!S.fold.dq}">${S.fold.dq ? '−' : '+'} data check: ${plural(dqN(r), 'one-day jump')} that reversed</button>` +
      (S.fold.dq ? ` <span class="etf-dqd">${dqs && dqs.length ? dqs.map(d => `${E(fmtDY(str(d[0])))}: ${E(sp(finOr(d[1])))} then ${E(sp(finOr(d[2])))} next day`).join(' · ') : E(p === undefined ? 'loading…' : 'dates not in the profile')} — ${E(dqTip())}</span>` : '') + `</div>` : '';
    return `<div class="etf-fh"><div class="etf-fht"><span class="etf-fsym">${E(x.s)}</span>${badges(r, true)}${dqBadge(r)}<span class="etf-fname">${E(SV(r, 'n'))}</span></div>` +
      `<div class="etf-fsub muted">${E(sub.join(' · '))}</div><div class="etf-acts">${acts}</div>${desc}${dqLine}</div>`;
  }
  function fact(lab, val, t) { return val ? `<div class="etf-fact"${tip(t || '')}><i>${E(lab)}</i><b>${val}</b></div>` : ''; }
  function fundFacts(r, p) {
    const x = r.$, er = NV(r, 'er'), ch = cheaper(r), P = p || {}, M = mkOf(x.mk) || {}, nonUS = x.mk !== 'US';
    const f = [
      fact('What it is', E([x.ac, x.seg, x.th].filter(Boolean).join(' › ')), 'asset class › segment › theme'),
      nonUS ? fact('Market', `${E((M.flag ? M.flag + ' ' : '') + (M.name || x.mk))} <small>· ${E(SV(r, 'x') || x.mk)} · trades in ${E(curOf(r))} · data ${E(fmtDY(M.as_of))}</small>`,
        `returns and prices are in ${curOf(r)}; AUM, flows and $/day in US$ at the ${fmtDY(M.as_of)} exchange rate; benchmark ${benchOf(x.mk).lab}`) : '',
      fact('Index', SV(r, 'idx') ? E(SV(r, 'idx')) + (SV(r, 'prov') ? ` <small>${E(SV(r, 'prov'))}</small>` : '') : (truthy(V(r, 'act')) ? 'none — actively managed' : ''), 'the index the fund follows, and who calculates it'),
      fact('Structure', E([str(P.struct), SV(r, 'kind'), str(P.repl)].filter(Boolean).join(' · ')), 'legal form · ETF or ETN · physical (owns the holdings) or synthetic (swaps)'),
      fact('Management', E([V(r, 'act') === null ? '' : truthy(V(r, 'act')) ? 'Active' : 'Index', SV(r, 'strat'), SV(r, 'wt')].filter(Boolean).join(' · ')), 'active or index · strategy · weighting'),
      fact('Cost', fin(er) ? `${E(pc(er, 2))} a year <small>= $${E(fnum(er * 1e4, er * 1e4 < 10 ? 2 : 0))} per $10,000</small>` + (ch ? ` <small>· cheaper on the same index: ${fl(ch.$.s)} ${E(pc(NV(ch, 'er'), 2))}</small>` : '') : '', C.er.tipD),
      fact('Size', fin(x.aum) || fin(NV(r, 'dv30')) ? (fin(x.aum) ? E(usd(x.aum)) + (x.xl ? ` <small>· the whole fund — this line is a cross-listing of ${fl(x.xl)}</small>` : '') : '<small>AUM not served</small>') + (fin(NV(r, 'dv30')) ? ` <small>· ${E(usd(NV(r, 'dv30')))} traded a day</small>` : '') : '',
        'assets under management · dollars traded per day (30-day average)' + (nonUS ? ' — in US$ at the ' + fmtDY(M.as_of) + ' exchange rate' : '')),
      fact('Price vs holdings', fin(NV(r, 'pd')) ? fmtCell('pct', NV(r, 'pd'), 2) : '', C.pd.tipD),
      fact('Holdings', fin(NV(r, 'hc')) ? E(num(NV(r, 'hc'), 0)) + (fin(NV(r, 't10')) ? ` <small>· top 10 = ${E(pc(NV(r, 't10')))}</small>` : '') : '', 'how many holdings; the share in the 10 largest'),
      fact('Income', fin(NV(r, 'yld')) ? E(pc(NV(r, 'yld'), 1)) + ' yield' + (SV(r, 'dfreq') ? ` <small>· pays ${E(SV(r, 'dfreq').toLowerCase())}</small>` : '') + (str(P.divt) ? ` <small>· ${E(str(P.divt).toLowerCase())}</small>` : '') : '', C.yld.tipD),
      fact('Tax', E([str(P.tax), str(P.taxd)].filter(Boolean).join(' · ')), 'how the source classes its gains and dividends for US tax'),
      fact('Domicile', SV(r, 'dom') ? E(SV(r, 'dom')) + (SV(r, 'dom') === 'US' ? ' <small>· a non-US holder pays 30% withholding on dividends</small>' : '') : '', 'where the fund is legally based'),
      fact('Adviser', E(str(P.adv)), 'the firm that manages the money'),
      fact('Identifiers', E([(str(P.isin) || SV(r, 'isin')) && 'ISIN ' + (str(P.isin) || SV(r, 'isin')), str(P.cusip) && 'CUSIP ' + str(P.cusip)].filter(Boolean).join(' · ')), ''),
      fact('Holdings as of', str(P.hd) ? E(fmtDY(str(P.hd))) : '', 'the date of the holdings report behind the top 10'),
      fact('Website', safeUrl(P.home) ? `<a href="${E(safeUrl(P.home))}" target="_blank" rel="noopener">${E(String(safeUrl(P.home)).replace(/^https?:\/\/(www\.)?/, '').slice(0, 42))} ↗</a>` : '', 'the issuer\'s page for the fund'),
    ].join('');
    return sect('etf-facts', 'Key facts', '', `<div class="etf-facts">${f}</div>`, '');
  }
  const FP_W = ['1d', '1w', '1m', '3m', '6m', 'ytd', '1y', '2y', '3y', '5y', '10y', '15y', 'sl'];
  function fundPerf(r) {
    const bo = benchOf(r.$.mk), spy = rowOf(bo.s), isSpy = r.$.s === bo.s, bl = bo.lab;
    const spyP = spy ? prof(bo.s) : null, spyS = spyP ? serOf(spyP, 'tr') : [];
    const rows = FP_W.map(sfx => {
      const k = 'r' + sfx, w = WIN_BY[sfx];
      let sv = benchV(k, r.$.mk);
      if (sfx === 'sl') { sv = null; const t = parseD(r.$.ln); if (spyS.length && t !== null && spyS[0][0] <= t) { const b = atOrBefore(spyS, t); if (fin(b) && b > 0) sv = spyS[spyS.length - 1][1] / b - 1; } }
      const pm = sfx === 'sl' ? { v: null, lab: '' } : peerMedian(r, k);
      return { sfx, lab: w[1], f: NV(r, k), px: NV(r, 'p' + sfx), s: isSpy ? null : sv, m: pm.v, ml: pm.lab, mn: pm.n, a: PERYEAR.includes(sfx) ? perYear(r, sfx) : null };
    });
    const vals = [];
    for (const o of rows) for (const v of [o.f, o.px, o.s, o.m]) if (fin(v)) vals.push(Math.abs(v));
    const sc = quant(vals, 0.9) || Math.max(0, ...vals);
    const cell = (v, why) => fin(v) ? `<td class="num etf-bc">${barHtml({ bar: 's' }, v, sc)}${fmtCell('pct', v)}</td>` : `<td class="num">${na(why)}</td>`;
    const body = rows.map(o => `<tr><th class="etf-cmk"${tip((C['r' + o.sfx].tipF ? C['r' + o.sfx].tipF(r.$.mk) : ''))}>${E(o.lab)}${fin(o.a) ? ` <small class="muted"${tip('per year (compound): ' + sp(o.a))}>${E(sp(o.a))}/yr</small>` : ''}</th>` +
      cell(o.f, whyNull(r, C['r' + o.sfx])) + cell(o.px, 'no price change served for this window') +
      (isSpy ? '' : cell(o.s, o.sfx === 'sl' ? bl + ' over the fund\'s life needs its history (not in the file yet)' : bl + ' has no value for this window')) +
      cell(o.m, o.sfx === 'sl' ? 'funds of different ages — a since-launch median would mix spans' : `fewer than 3 plain funds in ${o.ml || 'its group'} have this window`) + `</tr>`).join('');
    const pmL = peerMedian(r, 'r1y');
    const head = `<tr><th></th><th class="num">${E(codeK(r.$.s))} <small>total</small></th><th class="num">${E(codeK(r.$.s))} <small>price</small></th>${isSpy ? '' : `<th class="num"${tip('the benchmark of ' + mkName(r.$.mk) + ': ' + bl + (bo.n ? ' — ' + bo.n : ''))}>${E(bo.code)} <small>total</small></th>`}<th class="num"${tip('median of the plain funds in ' + (pmL.lab || 'its group') + (r.$.mk === 'US' ? '' : ', in ' + mkName(r.$.mk)))}>Group median <small>${E(pmL.lab || '')}</small></th></tr>`;
    return sect('etf-perf', 'Performance', `total return by window against ${E(bl)} and the median of its group · price return beside it (the gap is the income) · numbers on the bars${curOf(r) !== 'USD' ? ' · in ' + E(curOf(r)) : ''}`,
      `<div class="etf-twrap"><table class="etf-dt etf-perf"><thead>${head}</thead><tbody>${body}</tbody></table></div>`,
      'Total return = price change plus dividends reinvested; price return leaves the dividends out, so for an income fund the two differ by about the yield. Group = the fund\'s theme when it has 5 or more plain funds with the window, else its segment. ' +
      'A window longer than the fund\'s life is blank (never a partial window). Per-year figures (≥ 2Y) are compound annual rates: +33.1% over 3 years = +10%/yr.');
  }
  function fundChart(r, p) {
    const bo = benchOf(r.$.mk), isB = r.$.s === bo.s || !rowOf(bo.s);
    const list = [{ s: r.$.s, slot: 0 }].concat(isB ? [] : [{ s: bo.s, ref: true }]);
    if (p === null) return sect('etf-chart', 'Total return', rangeChips(), one('This fund\'s profile (with its history) is not built yet.', 'etf-gap'), '');
    return sect('etf-chart', 'Total return', `${rangeChips()} · log scale, rebased to 100 · drawdown below${isB ? '' : ` · <span class="etf-key"><i class="etf-k-ref"></i>${E(bo.lab)}</span>`}${curOf(r) !== 'USD' ? ' · in ' + E(curOf(r)) : ''}`,
      trChart(list, { dd: true, aria: r.$.s + ' total return' }),
      'The line is total return (dividends reinvested) rebased to 100 at the start of the range: 150 = 10,000 grew to 15,000. The scale is logarithmic, so a 10% move is the same height anywhere. ' +
      `The shaded band underneath is the drawdown: how far below its running peak the fund stood each week. The dashed orange line is ${E(bo.lab)}, its market's benchmark, over the same days.`);
  }
  function fundHold(r, p) {
    if (p === undefined) return sect('etf-top', 'Top 10 holdings', '', one('Loading the holdings…', 'etf-wait'), '');
    const T = arr(p && p.top).filter(t => Array.isArray(t) && t[0]).map(t => ({ tv: str(t[0]), nm: str(t[1]), w: wNorm(t[2]), ch: finOr(t[3]), mv: finOr(t[4]) }));
    if (!T.length) return sect('etf-top', 'Top 10 holdings', '', one(p === null ? 'This fund\'s profile is not built yet.' : 'The source lists no holdings for this fund (common for futures-based, synthetic and some active funds).', 'etf-gap'), '');
    const s = Math.max(0.01, ...T.map(t => fin(t.w) ? t.w : 0));
    const arrow = v => !fin(v) ? '<span class="muted">—</span>' : Math.abs(v) < 0.001 ? `<span class="muted"${tip('shares held barely changed over the month')}>＝ 0%</span>` :
      `<span class="${ink(v)}"${tip('shares held ' + (v > 0 ? 'rose' : 'fell') + ' ' + pc(Math.abs(v), 1) + ' over the month')}>${v > 0 ? '▲' : '▼'} ${E(sp(v))}</span>`;
    const body = T.map((t, i) => `<tr><td class="num muted">${i + 1}</td><td class="etf-nmc">${holdLink(t.tv, t.nm)}</td><td class="num etf-wc">${wbar(t.w, s)}</td><td class="num">${arrow(t.ch)}</td><td class="num">${fin(t.mv) ? E(usd(t.mv)) : '<span class="muted">—</span>'}</td></tr>`).join('');
    const t10 = NV(r, 't10'), hc = NV(r, 'hc');
    return sect('etf-top', 'Top 10 holdings', `${fin(t10) ? 'the top 10 are ' + pc(t10) + ' of the fund' : ''}${fin(hc) ? ' · ' + plural(hc, 'holding') + ' in all' : ''}${str(p.hd) ? ' · as of ' + fmtDY(str(p.hd)) : ''} · a name opens who else holds it`,
      `<div class="etf-twrap"><table class="etf-dt etf-top"><thead><tr><th class="num">#</th><th>Holding</th><th class="num">Weight</th><th class="num"${tip('change in shares held over 1 month')}>Shares 1M</th><th class="num">$ held</th></tr></thead><tbody>${body}</tbody></table></div>`,
      'Weight = the holding\'s share of the fund. Shares 1M = how the number of shares the fund holds changed over the month: when every line moves by the same small % the fund itself shrank or grew (money out or in), not a decision about one stock. ' +
      'A ticker opens the company in the Company view when the Cockpit covers it; a name opens the list of ETFs that hold it.');
  }
  function wlist(L, s) {
    return L.length ? `<div class="etf-wl">${L.map(([n, w]) => `<div class="etf-wr"><span class="etf-wn"${tip(n)}>${E(n)}</span>${wbar(w, s)}</div>`).join('')}</div>` : '<span class="muted">not reported</span>';
  }
  function fundExpo(r, p) {
    if (p === undefined) return sect('etf-expo', 'What it is made of', '', one('Loading the exposures…', 'etf-wait'), '');
    const pick = k => arr(p && p[k]).filter(x => Array.isArray(x) && x[0] && fin(x[1]) && Math.abs(x[1]) >= 0.0005).map(x => [str(x[0]), x[1]]).sort((a, b) => b[1] - a[1]);
    const sc = pick('sect').length ? pick('sect') : pick('bsect'), rg = pick('reg'), as = pick('asset');
    if (!sc.length && !rg.length && !as.length) return sect('etf-expo', 'What it is made of', '', one(p === null ? 'This fund\'s profile is not built yet.' : 'The source reports no sector, region or asset breakdown for this fund.', 'etf-gap'), '');
    const s = L => Math.max(0.05, ...L.map(x => x[1]));
    return sect('etf-expo', 'What it is made of', 'sector, region and asset mix · % on the bars', `<div class="etf-expo">` +
      `<div><div class="etf-fh3">${pick('sect').length ? 'Sectors' : 'Bond sectors'}</div>${wlist(sc.slice(0, 14), s(sc))}</div>` +
      `<div><div class="etf-fh3">Regions</div>${wlist(rg.slice(0, 10), s(rg))}</div><div><div class="etf-fh3">Assets</div>${wlist(as.slice(0, 6), s(as))}</div></div>`,
      'Sectors use TradingView\'s sector names (Electronic Technology holds the chip makers; Technology Services the software and internet companies). A negative weight (cash, derivatives) means a short position or money owed.');
  }
  function fundFlows(r) {
    const aum = r.$.aum, W = [['f1m', '1 month'], ['f3m', '3 months'], ['fytd', 'year to date'], ['f1y', '1 year']];
    const V2 = W.map(([k, lab]) => { const v = NV(r, k); return { k, lab, v, pc: fin(v) && fin(aum) && aum - v > 0 ? v / (aum - v) : null }; });
    if (!V2.some(o => fin(o.v))) return sect('etf-flow', 'Flows', '', one('No flows served for this fund.', 'etf-gap'), '');
    const s = Math.max(0, ...V2.map(o => fin(o.v) ? Math.abs(o.v) : 0));
    return sect('etf-flow', 'Flows', 'net money in (+) or out (−) · $ on the bars, % of the fund beside them',
      `<div class="etf-fl2">${V2.map(o => `<div class="etf-fr"><span class="etf-frl">${E(o.lab)}</span>${hbar(o.v, s, E(usdS(o.v)))}<small class="${ink(o.pc)}">${fin(o.pc) ? E(sp(o.pc)) : ''}</small></div>`).join('')}</div>`,
      'A flow is money investors put in (new shares created) minus money they took out (shares redeemed) — not a price move. The % is the flow over the fund\'s size before it: +10% = the fund grew 10% from new money alone.');
  }
  const RISK_ROWS = [['Risk'], ['vol1y'], ['mdd1y'], ['mdd5y'], ['mdda'], ['cdd'], ['beta1y'], ['corr1y'], ['shp3y'], ['srt3y'], ['upc3y'], ['dnc3y'], ['Trend'], ['h52'], ['l52'], ['ma50'], ['ma200'], ['rsi'], ['mom'], ['rs1m'], ['rs3m']];
  function fundRisk(r) {
    const bo = benchOf(r.$.mk), isSpy = r.$.s === bo.s, bl = bo.lab;
    const body = RISK_ROWS.map(([k]) => {
      const c = C[k];
      if (!c) return `<tr class="etf-grp"><th colspan="${isSpy ? 3 : 4}">${E(k)}</th></tr>`;
      const v = c.get(r), b = benchV(k, r.$.mk), pm = peerMedian(r, k);
      const cell = (x, why) => fin(x) ? `<td class="num">${fmtCell(unitOf(c), x, c.dp)}</td>` : `<td class="num">${na(why)}</td>`;
      return `<tr><th class="etf-cmk"${tip(c.tipF ? c.tipF(r.$.mk) : ctip(c))}>${E(c.lab)}</th>${cell(v, whyNull(r, c))}${isSpy ? '' : cell(b, 'not served for ' + bl)}${cell(pm.v, 'fewer than 3 plain funds in its group have it')}</tr>`;
    }).join('');
    return sect('etf-risk', 'Risk & trend', `against ${E(bl)} and the median of its group (${E(peerMedian(r, 'vol1y').lab || 'its group')})`,
      `<div class="etf-twrap"><table class="etf-dt etf-risk"><thead><tr><th></th><th class="num">${E(codeK(r.$.s))}</th>${isSpy ? '' : `<th class="num"${tip(bl)}>${E(bo.code)}</th>`}<th class="num">Group median</th></tr></thead><tbody>${body}</tbody></table></div>`,
      `Volatility = how much it swings in a year (SPY is usually 12–20%). Max drawdown = the worst fall from a peak: −20% means 10,000 fell to 8,000 at the worst point. Beta 1.2 = it moved about 1.2% for each 1% ${E(bl)} moved. ` +
      `Sharpe = return above ${E(rfNote(r.$.mk))} per unit of swing (above 1 is strong). Trend rows describe where the price sits against its own averages — a description, not a signal.`);
  }
  function fundLev(r) {
    const stk = isStk(r), uSym = SV(r, 'und'), u = stk ? null : rowOf(uSym), l = r.$.lev;
    const rows = [['1m', '1M'], ['3m', '3M'], ['1y', '1Y']].map(([w, lab]) => {
      const f = NV(r, 'r' + w), uv = undR(r, w), fx = fin(uv) ? l * uv : null;
      let dc = NV(r, 'dec' + w);
      if (!fin(dc) && fin(f) && fin(fx) && !truthy(V(r, 'rb'))) dc = f - fx;
      const uWhy = !uSym ? NO_UND(r) : stk ? `the stock has not traded for the whole ${lab} yet` : 'not served for the underlying';
      return `<tr><th class="etf-cmk">${E(lab)}</th><td class="num">${fin(f) ? fmtCell('pct', f) : na(whyNull(r, C['r' + w]))}</td><td class="num">${fin(uv) ? fmtCell('pct', uv) : na(uWhy)}</td>` +
        `<td class="num">${fin(fx) ? fmtCell('pct', fx) : na('needs the underlying\'s return')}</td><td class="num">${fin(dc) ? fmtCell('pp', dc) : na('needs both returns, from the same start date')}</td></tr>`;
    }).join('');
    const uLab = stk ? `${holdLink(SV(r, 'utv') || uSym, SV(r, 'un'))} — the stock itself` : u ? fl(u.$.s) + ' ' + E(SV(u, 'n'))
      : truthy(V(r, 'single')) ? 'the stock could not be identified with certainty (decay not measured — never guessed)' : 'none on the same index (decay not measured — never guessed)';
    return sect('etf-levb', `${levTxt(l)} daily — what it really delivered`, `underlying: ${uLab} · decay = delivered − ${E(levTxt(l))} × underlying`,
      `<div class="etf-twrap"><table class="etf-dt etf-levt"><thead><tr><th></th><th class="num">${E(r.$.s)}</th><th class="num">Underlying</th><th class="num">${E(levTxt(l))} × underlying</th><th class="num">Decay</th></tr></thead><tbody>${rows}</tbody></table></div>`, DECAY_HOW);
  }
  function fundAlt(r) {
    const x = r.$, seen = new Set([x.s]), out = [], why = new Map();
    for (const o of idxRows(r)) if (!seen.has(o.$.s) && o.$.lev === x.lev) { seen.add(o.$.s); out.push(o); why.set(o.$.s, 'same index'); }
    if (x.th || x.seg) {
      const peers = D.rows.filter(o => !seen.has(o.$.s) && o.$.mk === x.mk && o.$.lev === x.lev && o.$.seg === x.seg && (x.th ? o.$.th === x.th : true) && fin(o.$.aum)).sort(byAum).slice(0, 8);
      for (const o of peers) { seen.add(o.$.s); out.push(o); why.set(o.$.s, x.th ? 'same theme' : 'same segment'); }
    }
    if (!out.length) return '';
    const me = { er: NV(r, 'er'), aum: x.aum, y: NV(r, 'r1y') };
    const WHY = { k: 'why', lab: 'Why it is here', t: 'text', u: 'text', d0: 'asc', tipD: 'same index or same theme · cheaper, bigger or better over 1Y than this fund', get: o => why.get(o.$.s) || null,
      html: o => { const t = [why.get(o.$.s)], e = NV(o, 'er'), y = NV(o, 'r1y');
        if (fin(e) && fin(me.er) && e < me.er - 1e-9) t.push(`<b class="bull">cheaper</b> (${E(pc(e, 2))} vs ${E(pc(me.er, 2))})`);
        if (fin(o.$.aum) && fin(me.aum) && o.$.aum > me.aum) t.push('bigger');
        if (fin(y) && fin(me.y) && y > me.y) t.push(`better 1Y (${E(sp(y))})`);
        return t.join(' · '); } };
    return sect('etf-alt', 'Alternatives', `${plural(out.length, 'fund')} on the same index or theme${x.mk === 'US' ? '' : ' in ' + E(mkName(x.mk))} · cheaper, bigger or better 1Y is marked`,
      dtable({ id: 'alt', cols: [C.s, C.n, WHY, C.er, C.aum, C.dv30, C.r1y, C.a3y], rows: out, def: { k: 'aum', dir: 'desc' }, unit: 'funds', limit: 20, attrs: rowAttr, cls: markCls }),
      'Same index = funds following the same index at the same leverage: they hold nearly the same things, so cost, size and trading volume decide. Same theme = the biggest funds in the same theme, which may hold different things.');
  }
  function pageFund() {
    const r = rowOf(S.fund);
    if (!r) {
      const km = keyMk(S.fund), M = mkOf(km);
      const why = km !== 'US' && M && M.st !== 'ok' ? `${E(M.name)}'s ETF file is not built yet` : `${num(D.n, 0)} ETFs and ETNs loaded${loaded().length > 1 ? ' across ' + E(loaded().map(mkShort).join(', ')) : ''}, as of ${E(fmtDY(mkAsOf(km)))}`;
      return one(`<b>${E(S.fund || '—')}</b> is not in the ETF file (${why}). <a href="#etf/screener?sc=all&q=${encodeURIComponent(codeK(S.fund))}${km !== 'US' ? '&mk=' + km.toLowerCase() : ''}">Search the Screener →</a>`);
    }
    const p = prof(r.$.s), bk = benchOf(r.$.mk).s;
    if (r.$.s !== bk && rowOf(bk)) prof(bk);
    return fundVerdict(r) + fundHead(r, p) + fundFacts(r, p) + fundPerf(r) + fundChart(r, p) + fundHold(r, p) + fundExpo(r, p) + fundFlows(r) + fundRisk(r) + (r.$.plain ? '' : fundLev(r)) + fundAlt(r);
  }

  /* ─────────────────────────── ⓘ Guide: ETFs in five minutes + a glossary of every column ─────────────────────────── */
  function five() {
    const spy = rowOf('SPY'), sp0 = spy ? prof('SPY') : null, t0 = sp0 && arr(sp0.top)[0];
    const px = spy ? lastClose(spy) : null, er = spy ? NV(spy, 'er') : null;
    const top1 = Array.isArray(t0) && fin(wNorm(t0[2])) ? `${str(t0[1]).replace(/,? Inc\.?$|,? Corporation$/, '')} is about ${pc(wNorm(t0[2]), 1)} of it` : 'its largest holding is only a few % of it';
    const jepi = rowOf('JEPI'), jy = jepi ? NV(jepi, 'r1y') : null, jp = jepi ? NV(jepi, 'p1y') : null;
    return [
      ['What an ETF is', `An exchange-traded fund is a basket of investments sold as one share on the stock exchange. One SPY share${fin(px) ? ` (about $${fnum(px, 0)})` : ''} holds a slice of the 500 companies in the S&P 500 — ${E(top1)} — so one trade buys all 500. You buy and sell it like a stock, while the market is open.`],
      ['ETF, ETN, trust', `Most funds own their holdings (an ETF). An <b>ETN</b> is different: a bank's promise to pay what an index did — if the bank fails you can lose money even when the index rose. Commodity and bitcoin funds are often <b>grantor trusts</b> that hold the metal, coin or futures directly. The Structure line on a fund page says which.`],
      ['What it costs', `The <b>expense ratio</b> is the yearly fee, taken out of the fund a little every day — you never see a bill. ${fin(er) ? `SPY charges ${pc(er, 2)}: $${fnum(er * 1e4, er * 1e4 < 10 ? 2 : 0)} a year on $10,000. ` : ''}A 0.75% fund costs $75 a year on the same $10,000 — over 20 years at 7% a year that gap grows to roughly $11,000. Funds on the same index are near-copies, so the cheaper one usually wins (the Screener's Cost group shows a “cheaper twin”).`],
      ['Total return vs price', `<b>Total return</b> counts the dividends as if reinvested; <b>price return</b> leaves them out. For income funds the difference is large${fin(jy) && fin(jp) ? ` — JEPI over 1 year: price ${sp(jp)}, total ${sp(jy)}` : ''}. This tab shows total return unless you switch the Screener to Price.`],
      ['Index or active', `An <b>index fund</b> copies a published index (S&P 500, Nasdaq-100…) — several funds often copy the same one (SPY, IVV and VOO all hold the S&P 500). An <b>active</b> fund has a manager choosing. Same index → compare cost, size and trading volume; active → compare the manager's record against SPY and the group median.`],
      ['Size and trading', `<b>AUM</b> is the money in the fund; <b>$/day</b> is how much trades each day. Bigger and busier = cheaper to get in and out. The price can drift from the value of the holdings (the <b>premium / discount</b>): big funds sit within ±0.1%. Funds under $25M after a year are the ones issuers close (marked “closure risk”).`],
      ['Leveraged and inverse', `A 3× fund aims for three times the index's move <b>each day</b>, then resets. Index +10% then −10%: $100 → $110 → $99 (−1%); the 3× fund: $100 → $130 → $91 (−9%). That gap is <b>decay</b>: it grows when markets swing, so these funds are built for days, not years. The Leveraged page measures it for every fund.`],
      ['Reading risk', `<b>Volatility</b> is how much it swings in a year (SPY is usually 12–20%). <b>Max drawdown</b> is the worst fall from a peak: −20% means $10,000 fell to $8,000 at the worst point. <b>Beta</b> 1.2 = it tends to move 1.2% when SPY moves 1%.`],
      ['Where you live matters', `A US-listed fund held from outside the US (Singapore, say) usually pays 30% US withholding tax on its dividends, and large US holdings can face US estate tax. Irish-domiciled “UCITS” twins of many of these funds avoid most of that — they are not on this tab yet. The market chips add funds listed in Japan, Korea, Taiwan, Hong Kong and India: their returns are in their own currency (yen, won…), their AUM and flows in US$, and each is compared with its own market's benchmark.`],
      ['How to use this tab', `Start on <b>Summary</b> (where money and leadership moved). Find funds in the <b>Screener</b> — a column's name sorts and filters it, a row click marks it ✓. Open a fund (click its ticker) for what it holds and how it did. Put 2–6 side by side in <b>Compare</b>, and <b>Track</b> the ones you want to follow: the Tracked page shows their return since you added them, against SPY.`],
    ];
  }
  const EXTRA_G = ['c10k', 'gap1y', 'cheap', 'levf', 'fxu1y', 'flags', 'grp'];
  function drawerHtml() {
    const G = new Map();
    for (const [k, m] of Object.entries(D.meta || {})) {
      if (!m || typeof m !== 'object' || !str(m.label) || k === 'pb') continue;
      const g = str(m.group) || 'Other';
      if (!G.has(g)) G.set(g, []);
      G.get(g).push([str(m.label), str(m.tip) || (C[k] ? ctip(C[k]) : '')]);
    }
    const extra = EXTRA_G.filter(k => C[k]).map(k => [C[k].lab, C[k].tipD || '']);
    const glo = [...G.entries()].map(([g, L]) => `<div class="etf-dr-g"><b>${E(g)}</b><dl>${L.map(([l, t]) => `<dt>${E(l)}</dt><dd>${E(t)}</dd>`).join('')}</dl></div>`).join('') +
      (extra.length ? `<div class="etf-dr-g"><b>Worked out on this tab</b><dl>${extra.map(([l, t]) => `<dt>${E(l)}</dt><dd>${E(t)}</dd>`).join('')}</dl></div>` : '');
    const bs = (D.summary && D.summary.basis) || D.basis || {};
    const mkl = D.mkIds.length > 1 ? `<p><b>Markets.</b> ${D.mkIds.map(id => { const M = mkOf(id); return `${E(M.flag)} ${E(M.name)}: ${fin(M.n) ? num(M.n, 0) + ' funds' : M.st === 'ok' ? num(pool({ mk: id, ac: 'all', lv: 'all', sc: 'all', q: '' }).length, 0) + ' funds' : 'funds'}, data ${E(fmtDY(M.as_of))}, returns in ${E(M.cur || '?')}, benchmark ${E(benchOf(id).lab)}${M.st === 'missing' ? ' (file not built)' : ''}`; }).join(' · ')}. AUM, flows and $/day are in US$ at each market's as-of exchange rate; a line that cross-lists a US fund carries that fund's whole AUM and is left out of every total.</p>` : '';
    const data = `<p>Data as of <b>${E(fmtDY(D.as_of))}</b> (built ${E(str(D.gen).replace('T', ' ').slice(0, 16) || '—')}) · ${num(pool({ mk: 'US', ac: 'all', lv: 'all', sc: 'all', q: '' }).length, 0)} US-listed ETFs and ETNs, primary listings · holdings index ${H.data ? 'as of ' + E(fmtDY(str(H.data.as_of))) : H.data === null ? 'not built' : 'not loaded yet'}.</p>` + mkl +
      (str(bs.text) ? `<p><b>Return basis.</b> ${E(bs.text)}.</p>` : '') +
      `<p>Everything comes from TradingView: the scanner (prices, AUM, flows, costs, NAV total return), each fund's symbol page (description, top 10, sector / region mix) and its daily chart history with dividends reinvested. Holdings are the top 10 only. No fair value, target, rating or consensus appears anywhere — the tab describes, it does not recommend.</p>`;
    return `<div class="etf-dr-bg" data-etf-drawer="close"></div><aside class="etf-drawer" role="dialog" aria-label="Guide: ETFs in five minutes">` +
      `<div class="etf-dr-h"><b>ⓘ ETFs in five minutes</b><button class="etf-dr-x" id="etf-dr-x" data-etf-drawer="close" aria-label="Close the guide (Esc)">✕</button></div>` +
      `<div class="etf-dr-b">${five().map(([h, t]) => `<div class="etf-dr-s"><b>${E(h)}</b><p>${t}</p></div>`).join('')}` +
      `<h4>Glossary — every column</h4>${glo}<h4>The data</h4>${data}</div></aside>`;
  }

  /* ─────────────────────────── chrome: the sticky page bar + at most two lines of filters ─────────────────────────── */
  const LIST_PAGES = ['summary', 'screener', 'themes', 'leveraged', 'holders'];
  /* the data date of the market(s) on screen: the chosen market on list pages, the fund's market on a fund page */
  function freshness() {
    let ids = LIST_PAGES.includes(S.page) ? mkView() : mkNeed().filter(id => (mkOf(id) || {}).st === 'ok');
    if (!ids.length) ids = ['US'];
    const Ms = ids.map(mkOf).filter(Boolean);
    const bsOf = M => M.id === 'US' ? ((D.summary && D.summary.basis) || D.basis || {}) : (M.basis || {});
    const tv = Ms.filter(M => { const b = bsOf(M); return fin(b.funds_bars) && b.funds_bars === 0; });
    const dates = [...new Set(Ms.map(M => M.as_of || D.as_of))].sort();
    const shown = dates.length ? dates[dates.length - 1] : D.as_of;
    const t = (Ms.length > 1 ? Ms.map(M => M.short + ' ' + fmtDY(M.as_of || D.as_of)).join(' · ') : 'data as of ' + fmtDY(shown)) + ' · built ' + (str(D.gen) || '?') +
      (Ms.length === 1 && str(bsOf(Ms[0]).text) ? ' · ' + bsOf(Ms[0]).text : '');
    return `<span class="etf-fresh"${tip(t)}>data <b>${E(fmtDY(shown))}</b>${dates.length > 1 ? ' <small>(latest)</small>' : ''}` +
      (tv.length ? ` <span class="etf-bchip"${tip((tv.length === 1 && str(bsOf(tv[0]).text)) || ((tv.length < Ms.length ? tv.map(M => M.short).join(', ') + ': ' : '') + 'returns from TradingView\'s figures until the daily history is built'))}>TV returns</span>` : '') + `</span>`;
  }
  /* the market chips (decision 11): only markets whose file the build ships; All = every market at once */
  function mkChips() {
    const ids = D.mkIds.filter(id => id === 'US' || !unpublished((mkOf(id) || {}).file));
    if (ids.length < 2) return '';
    const cnt = M => fin(M.n) ? M.n : M.st === 'ok' ? pool({ mk: M.id, ac: 'all', lv: 'all', sc: 'all', q: '' }).length : null;
    const tf = M => `${M.name}: ${fin(cnt(M)) ? num(cnt(M), 0) + ' ETFs' : 'its ETFs'}${fin(M.nMain) ? ', ' + num(M.nMain, 0) + ' in Main scope' : ''}. Data as of ${fmtDY(M.as_of)}; returns in ${M.cur || '?'}, AUM and flows in US$; compared with ${benchOf(M.id).lab}.` + (M.st === 'missing' ? ' Its file is not built yet.' : '');
    const all = ids.reduce((a, id) => a + (cnt(mkOf(id)) || 0), 0);
    const opts = ids.map(id => [id, mkOf(id).short, tf(mkOf(id))]).concat([['ALL', 'All', `every market at once — ${num(all, 0)} ETFs; each fund keeps its own currency and benchmark, and a Market column appears`]]);
    return `<span class="etf-seg etf-mks" role="group" aria-label="Market">${opts.map(([id, l, t]) =>
      `<button class="etf-sg${S.mk === id ? ' on' : ''}" data-etf-set="mk:${id}" aria-pressed="${S.mk === id}"${tip(t)}>${E(l)}</button>`).join('')}</span>`;
  }
  function line1() {
    const n = o => pool(o).length;
    const acTip = (id, lab) => `${num(n({ ac: id }), 0)} funds ${id === 'all' ? 'in every asset class' : id === 'other' ? 'in currency, multi-asset and alternatives' : 'in ' + lab.toLowerCase()} (with the other switches)`;
    const seg = (k, opts, cur, tf, lab) => `<span class="etf-seg" role="group" aria-label="${E(lab)}">${opts.map(([id, l]) =>
      `<button class="etf-sg${cur === id ? ' on' : ''}" data-etf-set="${k}:${id}" aria-pressed="${cur === id}"${tip(tf(id, l))}>${E(l)}</button>`).join('')}</span>`;
    const ac = seg('ac', ACS, S.ac, acTip, 'Asset class');
    const lv = S.page === 'leveraged' ? '' : seg('lv', LVS, S.lv, (id, l) => id === 'all' ? `plain and leveraged / inverse funds — ${num(n({ lv: 'all' }), 0)}` :
      id === 'plain' ? `plain (1×) funds only — ${num(n({ lv: 'plain' }), 0)}` : `only funds that multiply (2×, 3×) or invert (−1×) the daily move — ${num(n({ lv: 'lev' }), 0)}`, 'Leverage');
    const hid = n({ sc: 'all' }) - n({ sc: 'main' });
    const sc = seg('sc', [['main', 'Main'], ['all', 'All']], S.sc, id => id === 'main' ? `Main keeps funds with AUM of $100M or more (or $1M+ traded a day where AUM is not served, or for a cross-listing) — it hides ${num(hid, 0)} smaller funds here` : `every fund, however small — ${num(n({ sc: 'all' }), 0)}`, 'Scope');
    const q = `<span class="etf-qbox"><span class="etf-qi" aria-hidden="true">⌕</span><input type="search" id="etf-q" class="etf-in etf-q" value="${E(S.q)}" placeholder="Search ticker, name, issuer, holding…" aria-label="Search every page" autocomplete="off" spellcheck="false" maxlength="80"${tip('every word must match the ticker, name, issuer, index, theme — or a stock in the fund\'s top 10 (NVDA finds the funds holding Nvidia)')}></span>`;
    return mkChips() + ac + lv + sc + q;
  }
  function line2() {
    const SL = etfShort();
    const cg = `<span class="etf-seg" role="group" aria-label="Column group">${CGS.map(([id, l]) => `<button class="etf-sg${S.cg === id ? ' on' : ''}" data-etf-set="cg:${id}" aria-pressed="${S.cg === id}"${tip('show the ' + l + ' columns (filters on other groups stay on)')}>${E(l)}</button>`).join('')}</span>`;
    const bs = `<span class="etf-seg" role="group" aria-label="Return basis"><button class="etf-sg${S.bs === 't' ? ' on' : ''}" data-etf-set="bs:t" aria-pressed="${S.bs === 't'}"${tip('total return: price change plus dividends reinvested (the default)')}>Total</button>` +
      `<button class="etf-sg${S.bs === 'p' ? ' on' : ''}" data-etf-set="bs:p" aria-pressed="${S.bs === 'p'}"${tip('price return: price change only, dividends left out')}>Price</button></span>`;
    const sl = `<button class="etf-chip${S.sl ? ' active' : ''}" data-etf-set="sl:tog" aria-pressed="${S.sl}"${tip('show only the ✓ shortlisted funds (a row click marks one)')}>✓ Shortlist (${num(SL.length, 0)})</button>`;
    const cmp = SL.length >= 2 ? `<button class="etf-chip" data-etf-csel="short"${tip('compare the ✓ shortlisted funds: ' + SL.slice(0, 6).join(', ') + (SL.length > 6 ? ' (the first 6)' : ''))}>⇆ Compare selected</button>` : '';
    const csv = `<button class="etf-chip" data-etf-csv="scr"${tip('download the rows the filters keep, in this order, with the columns on screen')}>⬇ CSV</button>`;
    return cg + bs + sl + cmp + csv;
  }
  function chrome() {
    const pb = PAGES.map(([id, lab, t]) => {
      const k = id === 'compare' ? S.sel.length : id === 'tracked' ? trkLoad().length : 0;
      return `<button class="etf-page${S.page === id ? ' active' : ''}" role="tab" aria-selected="${S.page === id}" data-etf-set="p:${id}"${tip(lab + ' — ' + t)}>${E(lab)}${k ? ` <b>${num(k, 0)}</b>` : ''}</button>`;
    }).join('');
    const crumb = S.page === 'fund' ? `<span class="etf-crumb" aria-current="page">› <b>${E(S.fund)}</b></span>` : '';
    const info = `<button class="etf-info${S.drawer ? ' active' : ''}" id="etf-info" data-etf-drawer="${S.drawer ? 'close' : 'open'}" aria-expanded="${S.drawer}"${tip('ETFs in five minutes · glossary of every column · where the data comes from (Esc closes)')}>ⓘ Guide</button>`;
    const l1 = LIST_PAGES.includes(S.page) ? line1() : '', l2 = S.page === 'screener' ? line2() : '';
    return `<div class="etf-chrome" id="etf-chrome"><div class="etf-pbar"><div class="etf-pages" role="tablist" aria-label="ETF pages">${pb}${crumb}</div>${freshness()}${info}</div>` +
      (l1 ? `<div class="etf-ctl">${l1}</div>` : '') + (l2 ? `<div class="etf-l2">${l2}</div>` : '') + `</div>`;
  }

  /* ─────────────────────────── the tab ─────────────────────────── */
  const PAGEFN = { summary: pageSummary, screener: pageScreener, themes: pageThemes, leveraged: pageLeveraged, holders: pageHolders, compare: pageCompare, tracked: pageTracked, fund: pageFund };
  /* the market files the page on screen needs: the chosen market(s) on list pages, the funds' own markets elsewhere */
  function mkNeed() {
    if (LIST_PAGES.includes(S.page)) return S.mk === 'ALL' ? D.mkIds.filter(id => id === 'US' || !unpublished((mkOf(id) || {}).file)) : [S.mk];
    if (S.page === 'fund') return [keyMk(S.fund)];
    if (S.page === 'compare') return [...new Set(S.sel.map(keyMk))];
    if (S.page === 'tracked') return [...new Set(trkLoad().map(e => keyMk(e.s)))];
    return [];
  }
  /* asks for every needed file not asked yet; wait = still on the way, gone = not built / unreadable */
  function mkWait(ids) {
    const wait = [], gone = [];
    for (const id of ids) {
      const M = mkOf(id);
      if (!M || id === 'US') continue;
      if (M.st === undefined) { loadMarket(id); if (M.st === undefined) wait.push(id); else if (M.st !== 'ok') gone.push(id); }
      else if (M.st !== 'ok') gone.push(id);
    }
    return { wait, gone };
  }
  const goneTxt = ids => ids.map(id => `${E(mkName(id))}'s ETF file (${E((mkOf(id) || {}).file || '')}) is ${(mkOf(id) || {}).st === 'bad' ? 'unreadable (' + E((mkOf(id) || {}).bad) + ')' : 'not built yet — the nightly ETF build writes it'}`).join('; ');
  function paint() {
    if (S.page === 'fund' ? !S.fund : !PAGE_IDS.includes(S.page)) S.page = 'summary';
    if (S.mk !== 'ALL' && !D.mk.has(S.mk)) S.mk = 'US';
    let body, ch = '', note = '';
    const need = mkWait(mkNeed());
    const listOne = LIST_PAGES.includes(S.page) && S.mk !== 'ALL' && need.gone.length;
    if (need.wait.length) body = one(`Loading ${E(need.wait.map(mkName).join(', '))} ETFs…`, 'etf-wait');
    else if (listOne) body = one(goneTxt(need.gone) + '. Pick another market above.', 'etf-gap');
    else {
      if (need.gone.length && LIST_PAGES.includes(S.page)) note = one(goneTxt(need.gone) + ' — the other markets are shown.', 'etf-gap');
      try { body = note + PAGEFN[S.page](); }
      catch (err) { console.warn('etf.js: ' + S.page + ' page failed — ' + (err && err.stack || err)); body = one(`<b>This page could not be drawn.</b> ${E(err && err.message)}`, 'etf-gap'); }
    }
    try { ch = chrome(); } catch (err) { console.warn('etf.js: chrome failed — ' + (err && err.stack || err)); }
    return `<div class="etf-tab etf-p-${S.page}" id="etf-tab">${ch}<div class="etf-body">${body}</div>${S.drawer ? drawerHtml() : ''}</div>`;
  }
  function build() {
    if (D.st === undefined) { loadMain(); return { rows: [], loading: true }; }
    return { rows: [], st: D.st };
  }
  /* custom() never throws into app.js's render(): a missing file, a malformed file and a paint bug each get a placeholder */
  function custom(env) {
    if (!env || env.loading || D.st === undefined) return `<div class="placeholder">Loading ETFs…</div>`;
    if (D.st !== 'ok') return `<div class="placeholder"><b>ETF data not built yet.</b><br><br>${E(DATA_DIR + 'etf.json')} is ${D.st === 'missing' ? 'missing' : 'not readable'} (${E(D.bad)}). Run <b>pipeline/build_etf.py</b> (the nightly close run does it).</div>`;
    let html;
    try { html = paint(); }
    catch (err) { console.warn('etf.js: paint failed — ' + (err && err.stack || err)); return `<div class="placeholder"><b>The ETFs tab could not be drawn.</b><br><br>${E(err && err.message)}</div>`; }
    syncHash();
    later(placeMenu);
    return html;
  }
  const later = fn => { try { if (typeof requestAnimationFrame === 'function') requestAnimationFrame(fn); else setTimeout(fn, 0); } catch (e) { /* none */ } };
  const DESC = 'ETFs — every US-listed ETF and ETN, leveraged and inverse included, plus the funds listed in Japan, Korea, Taiwan, Hong Kong and India: where money and leadership are moving across asset classes, segments and themes; ' +
    'a screener on total return with costs, risk, flows and trend; leveraged decay measured; which ETFs hold a stock; compare and track funds. TradingView data; descriptive, never a fair value or a rating.';

  /* ─────────────────────────── the address ─────────────────────────── */
  const encV = v => encodeURIComponent(v).replace(/%3A/gi, ':').replace(/%2C/gi, ',');
  const encF = f => f.in ? '=' + f.in.map(v => String(v).replace(/\|/g, '/')).join('|') : f.has ? '~' + f.has
    : (nil(f.lo) || f.lo === '' ? '' : typeof f.lo === 'number' ? trimN(f.lo) : f.lo) + '..' + (nil(f.hi) || f.hi === '' ? '' : typeof f.hi === 'number' ? trimN(f.hi) : f.hi);
  function decF(s) {
    s = str(s);
    if (s.startsWith('=')) { const v = s.slice(1).split('|').map(x => x.trim()).filter(Boolean).slice(0, 40); return v.length ? { in: v } : null; }
    if (s.startsWith('~')) { const v = s.slice(1).trim().slice(0, 40); return v ? { has: v } : null; }
    const i = s.indexOf('..');
    if (i < 0) return null;
    const side = x => { x = x.trim(); if (!x) return null; if (/^\d{4}-\d\d-\d\d$/.test(x) || /^__d\d{1,5}$/.test(x)) return x; const v = Number(x); return isFinite(v) ? v : undefined; };
    const lo = side(s.slice(0, i)), hi = side(s.slice(i + 2));
    if (lo === undefined || hi === undefined || (lo === null && hi === null)) return null;
    return { lo, hi };
  }
  const snap = () => ({ page: S.page, fund: S.fund, mk: S.mk, ac: S.ac, lv: S.lv, sc: S.sc, q: S.q, cg: S.cg, bs: S.bs, sl: S.sl, sel: S.sel.slice(), hs: S.hs, cr: S.cr, hm: S.hm, f: S.f, sort: S.sort });
  function hashOf(X) {
    const p = [], add = (k, v) => p.push(k + '=' + encV(v));
    if (LIST_PAGES.includes(X.page)) {
      if (X.mk && X.mk !== 'US') add('mk', X.mk.toLowerCase());
      if (X.ac !== 'all') add('ac', X.ac);
      if (X.lv !== 'all' && X.page !== 'leveraged') add('lv', X.lv);
      if (X.sc !== 'main') add('sc', X.sc);
      if (str(X.q).trim()) add('q', str(X.q).trim());
    }
    if (X.page === 'screener') { if (X.cg !== 'perf') add('cg', X.cg); if (X.bs !== 't') add('bs', X.bs); if (X.sl) add('sl', '1'); }
    if (X.page === 'summary' && X.hm !== 'r3m') add('hm', X.hm);
    if (X.page === 'holders' && str(X.hs).trim()) add('s', str(X.hs).trim());
    if (X.page === 'compare' && X.sel.length) add('s', X.sel.join(','));
    if ((X.page === 'fund' || X.page === 'compare') && X.cr !== '1y') add('cr', X.cr);
    for (const t of PT[X.page] || []) {
      const F = (X.f && X.f[t]) || {};
      for (const k of Object.keys(F).sort()) add(t + '.' + k, encF(F[k]));
      const so = X.sort && X.sort[t], d = TDEF[t];
      if (so && !(d && d.k === so.k && d.dir === so.dir)) add(t + '.s', (so.dir === 'desc' ? '-' : '') + so.k);
    }
    const base = X.page === 'fund' ? '#etf/f/' + encodeURIComponent(X.fund) : '#etf' + (X.page !== 'summary' ? '/' + X.page : '');
    return base + (p.length ? '?' + p.join('&') : '');
  }
  const wantHash = () => hashOf(snap());
  /* a link to another view: this one with the page and the given keys changed (f / sort replace whole tables) */
  function goHash(page, o) {
    o = o || {};
    const X = Object.assign(snap(), o, { page });
    X.f = Object.assign({}, S.f, o.f || {});
    X.sort = Object.assign({}, S.sort, o.sort || {});
    return hashOf(X);
  }
  function syncHash() {
    if (state.tab !== TAB) return;
    const h = wantHash();
    if (location.hash === h) return;
    try { history.replaceState(null, '', h); } catch (e) { /* file:// */ }
  }
  /* a fund key: a US ticker (SPY) or TICKER.MK (069500.KR, NIFTYBEES.IN) */
  const TK = /^[A-Z0-9][A-Z0-9.\-]{0,23}$/;
  /* "#etf/screener?ac=bonds&cg=risk&scr.er=..0.001&scr.s=-r1y" → the whole view; a key the link leaves out is its default */
  function parseHash(h) {
    const m = /^#etf(?:\/([^?]*))?(?:\?(.*))?$/.exec(typeof h === 'string' ? h : '');
    if (!m) return null;
    const dec = x => { try { return decodeURIComponent(x); } catch (e) { return ''; } };
    const segs = (m[1] || '').split('/').filter(Boolean), s0 = (segs[0] || '').toLowerCase();
    const out = { page: 'summary', fund: '', mk: 'US', ac: 'all', lv: 'all', sc: 'main', q: '', cg: 'perf', bs: 't', sl: false, sel: null, hs: '', cr: '1y', hm: 'r3m', f: {}, sort: {}, guide: false };
    if (s0 === 'f' && segs[1]) { const f = dec(segs[1]).toUpperCase().trim(); if (TK.test(f)) { out.page = 'fund'; out.fund = f; } }
    else if (PAGE_IDS.includes(s0)) out.page = s0;
    else if (s0 === 'guide') out.guide = true;
    let sv = '';
    for (const part of (m[2] || '').split('&')) {
      const i = part.indexOf('=');
      if (i < 1) continue;
      const k = part.slice(0, i), v = dec(part.slice(i + 1).replace(/\+/g, ' '));
      if (k === 'mk') { const u = v.toUpperCase(); if (/^[A-Z]{2}$/.test(u) || u === 'ALL') out.mk = u; }
      else if (k === 'ac') { if (AC_IDS.includes(v)) out.ac = v; }
      else if (k === 'lv') { if (LV_IDS.includes(v)) out.lv = v; }
      else if (k === 'sc') out.sc = v === 'all' ? 'all' : 'main';
      else if (k === 'q') out.q = v.slice(0, 80);
      else if (k === 'cg') { if (CG_IDS.includes(v)) out.cg = v; }
      else if (k === 'bs') out.bs = v === 'p' ? 'p' : 't';
      else if (k === 'sl') out.sl = v === '1';
      else if (k === 'hm') { if (HM_IDS.includes(v)) out.hm = v; }
      else if (k === 'cr') { if (CR_IDS.includes(v)) out.cr = v; }
      else if (k === 's') sv = v;
      else if (k === 'guide') out.guide = v === '1';
      else {
        const mm = /^([a-z]{2,4})\.([a-z0-9_]{1,16})$/.exec(k);
        if (!mm) continue;
        if (mm[2] === 's') { const so = /^(-?)([a-z0-9_]{1,16})$/.exec(v); if (so) out.sort[mm[1]] = { k: so[2], dir: so[1] ? 'desc' : 'asc' }; }
        else { const f = decF(v); if (f) (out.f[mm[1]] = out.f[mm[1]] || {})[mm[2]] = f; }
      }
    }
    if (out.page === 'compare') { const L = []; for (const x of sv.split(',')) { const t = x.trim().toUpperCase(); if (TK.test(t) && !L.includes(t)) L.push(t); } out.sel = L.slice(0, 6); }
    if (out.page === 'holders') out.hs = sv.trim().slice(0, 40);
    return out;
  }
  /* the global switches live in list pages' addresses only: a fund, Compare or Tracked link keeps the reader's switches */
  function applyHash(p) {
    const before = wantHash() + '|' + S.drawer;
    S.page = p.page;
    if (p.page === 'fund') S.fund = p.fund;
    if (LIST_PAGES.includes(p.page)) { S.mk = p.mk; S.ac = p.ac; if (p.page !== 'leveraged') S.lv = p.lv; S.sc = p.sc; S.q = p.q; }
    if (p.page === 'screener') { S.cg = p.cg; S.bs = p.bs; S.sl = p.sl; }
    if (p.page === 'summary') S.hm = p.hm;
    if (p.page === 'holders') S.hs = p.hs;
    if (p.page === 'compare' && p.sel) S.sel = p.sel;
    if (p.page === 'fund' || p.page === 'compare') S.cr = p.cr;
    for (const t of PT[p.page] || []) { S.f[t] = p.f[t] || {}; if (p.sort[t]) S.sort[t] = p.sort[t]; else delete S.sort[t]; }
    if (p.guide) S.drawer = true;
    S.menu = null;
    return before !== wantHash() + '|' + S.drawer;
  }

  /* ─────────────────────────── events ─────────────────────────── */
  const ACT = '[data-etf-set],[data-etf-menu],[data-etf-mact],[data-etf-mpick],[data-etf-mpre],[data-etf-unf],[data-etf-more],[data-etf-all],[data-etf-less],[data-etf-row],[data-etf-go],[data-etf-drawer],[data-etf-csv],[data-etf-track],[data-etf-csel],[data-etf-short],[data-etf-co]';
  function refocus(id, s0, s1) {
    try {
      const el = document.getElementById(id);
      if (!el || typeof el.focus !== 'function') return;
      el.focus({ preventScroll: true });
      if (s0 !== null && s0 !== undefined && typeof el.setSelectionRange === 'function') el.setSelectionRange(s0, s1);
    } catch (e) { /* a field that takes no caret */ }
  }
  /* every interaction ends here: ONE render(), the reader's place and focus kept */
  function repaint() {
    const st = wrap.scrollTop;
    let fid = null, s0 = null, s1 = null;
    try { const ae = document.activeElement; if (ae && typeof ae.id === 'string' && /^etf-/.test(ae.id)) { fid = ae.id; if (typeof ae.selectionStart === 'number') { s0 = ae.selectionStart; s1 = ae.selectionEnd; } } } catch (e) { /* none */ }
    render();
    wrap.scrollTop = st;
    if (fid) refocus(fid, s0, s1);
    placeMenu();
  }
  function rerender() { if (state.tab === TAB) repaint(); }
  function setPage(pg) {
    S.page = pg; S.menu = null;
    try { const h = wantHash(); if (location.hash !== h) history.pushState(null, '', h); } catch (e) { /* file:// */ }
    render();
    wrap.scrollTop = 0;
  }
  function setPairs(spec) {
    let page = null;
    for (const part of String(spec).split(';')) {
      const i = part.indexOf(':'), k = i < 0 ? part : part.slice(0, i), v = i < 0 ? '' : part.slice(i + 1);
      if (k === 'p') { if (PAGE_IDS.includes(v)) page = v; }
      else if (k === 'mk') { const u = v.toUpperCase(); if ((u === 'ALL' || D.mk.has(u)) && u !== S.mk) { S.mk = u; S.show = {}; } }
      else if (k === 'ac') { if (AC_IDS.includes(v)) S.ac = v; }
      else if (k === 'lv') { if (LV_IDS.includes(v)) S.lv = v; }
      else if (k === 'sc') S.sc = v === 'all' ? 'all' : 'main';
      else if (k === 'cg') { if (CG_IDS.includes(v)) S.cg = v; }
      else if (k === 'bs') S.bs = v === 'p' ? 'p' : 't';
      else if (k === 'sl') S.sl = v === 'tog' ? !S.sl : v === '1';
      else if (k === 'hm') { if (HM_IDS.includes(v)) S.hm = v; }
      else if (k === 'cr') { if (CR_IDS.includes(v)) S.cr = v; }
      else if (k === 'hs') { S.hs = v.slice(0, 40); delete S.show.hld; if (S.page !== 'holders') page = 'holders'; }
      else if (k === 'fold') { if (/^[a-z0-9-]{1,24}$/.test(v)) S.fold[v] = !S.fold[v]; }
    }
    S.menu = null;
    if (page && page !== S.page) { setPage(page); return; }
    repaint();
  }
  function menuToggle(tb, k) {
    S.menu = S.menu && S.menu.t === tb && S.menu.k === k ? null : { t: tb, k, lo: undefined, hi: undefined, find: '', err: '' };
    repaint();
    if (S.menu) { let f = null; try { f = document.getElementById('etf-cm-find'); } catch (e) { f = null; } refocus(f ? 'etf-cm-find' : 'etf-cmo-0'); }
    else refocus('etf-m-' + tb + '-' + k);
  }
  function menuClose() { const M = S.menu; S.menu = null; repaint(); if (M) refocus('etf-m-' + M.t + '-' + M.k); }
  function menuAct(tb, a) {
    const M = S.menu;
    if (!M || M.t !== tb) { S.menu = null; repaint(); return; }
    if (a === 'close') { menuClose(); return; }
    if (a === 'asc' || a === 'desc') { S.sort[tb] = { k: M.k, dir: a }; delete S.show[tb]; menuClose(); return; }
    if (a === 'clear') { if (S.f[tb]) delete S.f[tb][M.k]; menuClose(); return; }
    if (a === 'has') { const v = str(M.find).trim(); if (v) (S.f[tb] = S.f[tb] || {})[M.k] = { has: v.slice(0, 40) }; menuClose(); return; }
    if (a === 'apply') menuApply();
  }
  function menuApply() {
    const M = S.menu, c = M && TCOL[M.t] && TCOL[M.t].get(M.k);
    if (!c || c.t === 'text') return;
    const u = unitOf(c), F = S.f[M.t] = S.f[M.t] || {};
    const read = (v, k) => v !== undefined ? v : (F[M.k] && !F[M.k].in ? dispU(u, relD(F[M.k][k])) : '');
    const lo = parseU(u, read(M.lo, 'lo')), hi = parseU(u, read(M.hi, 'hi'));
    if (lo === undefined || hi === undefined) {
      M.err = c.t === 'date' ? 'Type a date as YYYY-MM-DD (or a year).' : 'Type a number — ' + (HINT[u] || 'a plain number') + '.';
      repaint(); refocus(lo === undefined ? 'etf-cm-lo' : 'etf-cm-hi'); return;
    }
    if (lo === null && hi === null) delete F[M.k];
    else F[M.k] = (lo !== null && hi !== null && lo > hi) ? { lo: hi, hi: lo } : { lo, hi };
    delete S.show[M.t];
    menuClose();
  }
  function menuPick(tb, v) {
    const M = S.menu;
    if (!M || M.t !== tb) return;
    const F = S.f[tb] = S.f[tb] || {}, cur = F[M.k] && F[M.k].in ? F[M.k].in.slice() : [];
    const i = cur.indexOf(v);
    if (i >= 0) cur.splice(i, 1); else cur.push(v);
    if (cur.length) F[M.k] = { in: cur }; else delete F[M.k];
    delete S.show[tb];
    let fid = null;
    try { const ae = document.activeElement; if (ae && /^etf-cmo-/.test(ae.id || '')) fid = ae.id; } catch (e) { /* none */ }
    repaint();
    if (fid) refocus(fid);
  }
  function menuPreset(tb, i) {
    const M = S.menu, c = M && M.t === tb && TCOL[tb] && TCOL[tb].get(M.k);
    if (!c || !c.pre || !c.pre[i]) return;
    const F = S.f[tb] = S.f[tb] || {}, p = c.pre[i][1];
    if (sameRange(F[M.k], p)) delete F[M.k]; else F[M.k] = { lo: nil(p.lo) ? null : p.lo, hi: nil(p.hi) ? null : p.hi };
    delete S.show[tb];
    menuClose();
  }
  function unfilter(tb, k) {
    if (k === '*') S.f[tb] = {}; else if (S.f[tb]) delete S.f[tb][k];
    S.menu = null;
    repaint();
  }
  const shortFlip = s => {
    try {
      if (typeof shortToggle === 'function') { shortToggle(s); return; }
      const L = shortSet(); if (L.has(s)) L.delete(s); else L.add(s);
      if (typeof shortSave === 'function') shortSave();
    } catch (e) { /* the app's list is not there */ }
  };
  function rowShort(s) { const r = rowOf(s); if (!r) return; shortFlip(r.$.s); S.menu = null; repaint(); }
  /* the parents a theme / segment name needs in a filter: only when the same name sits under two parents */
  function leafF(ac, seg, th, lvl) {
    const f = {}, segNeed = () => { const pa = D.segAc.get(seg); if (pa && pa.size > 1 && ac) f.ac = { in: [ac] }; };
    if (th) { f.th = { in: [th] }; const ps = D.thSeg.get(th); if (ps && ps.size > 1) { f.seg = { in: [seg || BLANK] }; segNeed(); } }
    else { f.seg = { in: [seg || BLANK] }; segNeed(); if (lvl !== 1) f.th = { in: [BLANK] }; }
    return f;
  }
  function goCell(v) {
    const m = /^(h|n):(\d+)(?::([a-z0-9]+))?$/.exec(str(v));
    if (!m) return;
    const o = m[1] === 'h' ? HEAT[+m[2]] : NODES[+m[2]];
    if (!o) return;
    if (m[1] === 'h') {
      const l = o.l;
      S.f.scr = leafF(l.ac, l.seg, l.th, 2);
      if (HM_IDS.includes(m[3])) S.sort.scr = { k: m[3], dir: 'desc' }; else delete S.sort.scr;
      if (S.lv === 'all') S.lv = 'plain';
    } else { S.f.scr = leafF(o.ac, o.seg, o.th, o.lvl); delete S.sort.scr; }
    S.cg = 'perf'; S.sl = false; delete S.show.scr;
    setPage('screener');
  }
  function drawerAct(a) {
    S.drawer = a === 'open' ? true : a === 'close' ? false : !S.drawer;
    S.menu = null;
    repaint();
    refocus(S.drawer ? 'etf-dr-x' : 'etf-info');
  }
  function csvAct(id) { const t = csvOf(id); if (t) download('etfs-' + (D.as_of || 'view') + '.csv', t); }
  function trackAct(v) {
    v = str(v);
    if (v === '*short') { for (const s of etfShort()) trkAdd(s); }
    else if (v[0] === '+') trkAdd(v.slice(1));
    else if (v[0] === '-') trkDel(v.slice(1));
    S.menu = null;
    repaint();
  }
  function cselAct(v) {
    v = str(v);
    if (v === '*') S.sel = [];
    else if (v === 'short') { S.sel = etfShort().slice(0, 6); setPage('compare'); return; }
    else if (v[0] === '+') { const s = v.slice(1).toUpperCase(); if (TK.test(s) && !S.sel.includes(s) && S.sel.length < 6) S.sel.push(s); }
    else if (v[0] === '-') S.sel = S.sel.filter(s => s !== v.slice(1));
    S.menu = null;
    repaint();
  }
  /* a typed ticker → a fund key: the key itself, a code without its market (069500 → the largest fund of that code), or a
     key of a market whose file has not landed yet (kept; it resolves when the file does) */
  function findKey(x) {
    const t = str(x).toUpperCase().trim();
    if (!t || !TK.test(t)) return null;
    if (rowOf(t)) return rowOf(t).$.s;
    const L = D.plain.get(t);
    if (L && L.length) return L.slice().sort((a, b) => ((b.$.aum || 0) - (a.$.aum || 0)) || ((NV(b, 'dv30') || 0) - (NV(a, 'dv30') || 0)))[0].$.s;
    const m = keyMk(t);
    return m !== 'US' && (mkOf(m) || {}).st === undefined ? t : null;
  }
  function cmpAdd(text) {
    for (const x of str(text).toUpperCase().split(/[\s,;]+/)) { const k = findKey(x); if (k && !S.sel.includes(k) && S.sel.length < 6) S.sel.push(k); }
    S.menu = null;
    repaint();
    refocus('etf-cq');
  }
  function coAct(s) {
    try {
      if (typeof cvGo === 'function') { cvGo(s); return; }
      if (typeof mrmOpenCompany === 'function') mrmOpenCompany(s);
    } catch (e) { console.warn('etf.js: the Company view did not open — ' + (e && e.message)); }
  }
  function act(t) {
    const d = t.dataset || {}, tb = d.etfT;
    if (d.etfSet !== undefined) return setPairs(d.etfSet);
    if (d.etfMenu !== undefined) return menuToggle(tb, d.etfMenu);
    if (d.etfMact !== undefined) return menuAct(tb, d.etfMact);
    if (d.etfMpick !== undefined) return menuPick(tb, d.etfMpick);
    if (d.etfMpre !== undefined) return menuPreset(tb, Number(d.etfMpre));
    if (d.etfUnf !== undefined) return unfilter(tb, d.etfUnf);
    if (d.etfMore !== undefined) { S.show[d.etfMore] = Math.max(SHOW0, S.show[d.etfMore] || 0) + SHOW0; S.menu = null; return repaint(); }
    if (d.etfAll !== undefined) { S.show[d.etfAll] = -1; S.menu = null; return repaint(); }
    if (d.etfLess !== undefined) { delete S.show[d.etfLess]; S.menu = null; return repaint(); }
    if (d.etfRow !== undefined) return rowShort(d.etfRow);
    if (d.etfShort !== undefined) return rowShort(d.etfShort);
    if (d.etfGo !== undefined) return goCell(d.etfGo);
    if (d.etfDrawer !== undefined) return drawerAct(d.etfDrawer);
    if (d.etfCsv !== undefined) return csvAct(d.etfCsv);
    if (d.etfTrack !== undefined) return trackAct(d.etfTrack);
    if (d.etfCsel !== undefined) return cselAct(d.etfCsel);
    if (d.etfCo !== undefined) return coAct(d.etfCo);
  }
  function onClick(e) {
    if (state.tab !== TAB) return;
    const el = e.target && e.target.closest ? e.target : null;
    if (!el || el.closest('a')) return;                          // links keep their own behaviour (fund pages, TradingView)
    const t = el.closest(ACT);
    /* a click outside the open column menu closes it */
    if (S.menu && !el.closest('.etf-cmenu') && !(t && t.dataset && t.dataset.etfMenu !== undefined)) {
      S.menu = null;
      if (!t) { repaint(); return; }
    }
    if (!t) return;
    if (t.tagName === 'INPUT' && t.type === 'search') return;
    e.preventDefault();
    act(t);
  }
  let qTimer = null, hTimer = null, fTimer = null;
  const stop = t => { if (t !== null) { try { clearTimeout(t); } catch (x) { /* none */ } } return null; };
  function applyQ() { qTimer = null; S.menu = null; repaint(); }
  function applyH() { hTimer = null; S.menu = null; delete S.show.hld; repaint(); }
  function escape() {
    if (S.menu) { menuClose(); return true; }
    if (S.drawer) { drawerAct('close'); return true; }
    return false;
  }
  function onKey(e) {
    if (state.tab !== TAB) return;
    const tg = e.target, id = tg && typeof tg.id === 'string' ? tg.id : '';
    if (e.key === 'Escape') { e.__etfEsc = true; if (escape()) e.preventDefault(); return; }
    if (id === 'etf-q') { if (e.key === 'Enter') { e.preventDefault(); S.q = str(tg.value).slice(0, 80); qTimer = stop(qTimer); applyQ(); } return; }
    if (id === 'etf-hq') { if (e.key === 'Enter') { e.preventDefault(); S.hs = str(tg.value).trim().slice(0, 40); hTimer = stop(hTimer); applyH(); } return; }
    if (id === 'etf-cq') { if (e.key === 'Enter') { e.preventDefault(); cmpAdd(tg.value); } return; }
    if (id === 'etf-cm-lo' || id === 'etf-cm-hi') { if (e.key === 'Enter' && S.menu) { e.preventDefault(); S.menu[id === 'etf-cm-lo' ? 'lo' : 'hi'] = str(tg.value); menuApply(); } return; }
    if (id === 'etf-cm-find') { if (e.key === 'Enter') { e.preventDefault(); if (S.menu) { S.menu.find = str(tg.value).slice(0, 40); menuAct(S.menu.t, 'has'); } } return; }
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const t = tg && tg.closest ? tg.closest(ACT) : null;
    if (!t || t.tagName === 'BUTTON' || t.tagName === 'A' || t.tagName === 'INPUT') return;     // native controls act on Enter / Space already
    e.preventDefault();
    act(t);
  }
  function onWinKey(e) {
    if (state.tab !== TAB || e.key !== 'Escape' || e.__etfEsc || (!S.menu && !S.drawer)) return;
    try { if (e.target && wrap.contains && wrap.contains(e.target)) return; } catch (x) { /* detached */ }
    if (escape()) e.preventDefault();
  }
  function onInput(e) {
    if (state.tab !== TAB) return;
    const t = e.target, id = t && typeof t.id === 'string' ? t.id : '';
    if (id === 'etf-q') { S.q = str(t.value).slice(0, 80); qTimer = stop(qTimer); qTimer = setTimeout(applyQ, 260); }
    else if (id === 'etf-hq') { S.hs = str(t.value).trim().slice(0, 40); hTimer = stop(hTimer); hTimer = setTimeout(applyH, 400); }
    else if (S.menu && (id === 'etf-cm-lo' || id === 'etf-cm-hi')) { S.menu[id === 'etf-cm-lo' ? 'lo' : 'hi'] = str(t.value); S.menu.err = ''; }
    else if (S.menu && id === 'etf-cm-find') { S.menu.find = str(t.value).slice(0, 40); fTimer = stop(fTimer); fTimer = setTimeout(() => { fTimer = null; repaint(); }, 150); }
  }
  /* back / forward and in-page #etf links — read the NEW url, which switchTab's replaceState cannot have touched */
  function onHash(e) {
    let h = location.hash;
    try { if (e && e.newURL) h = new URL(e.newURL).hash; } catch (err) { /* keep location.hash */ }
    const p = parseHash(h);
    if (!p) return;
    const pg = S.page + '|' + S.fund, changed = applyHash(p);
    if (state.tab !== TAB) switchTab(TAB);
    else if (changed) { render(); if (pg !== S.page + '|' + S.fund) wrap.scrollTop = 0; }
    else syncHash();
  }

  /* ─────────────────────────── install: all of it, or none of it ─────────────────────────── */
  try {
    TABS[TAB] = { virtual: true, sources: [], build, custom, file: 'etf.json', title: 'ETFs', desc: DESC,
      group: false, hasRvol: false, hasVal: false, hasWatchlist: false, noSector: true };
    wrap.addEventListener('click', onClick);
    wrap.addEventListener('keydown', onKey);
    wrap.addEventListener('input', onInput);
    window.addEventListener('hashchange', onHash);
    window.addEventListener('keydown', onWinKey);
    Object.assign(API, { installed: true, S, D, H, C, TOUT, TCOL, parseHash, wantHash, hashOf, goHash, pool, rowOf, prof, serOf, overlap, topMap, since, trk: { load: trkLoad, add: trkAdd, del: trkDel, reset: () => { TRK.list = null; } },
      loadMarket, keyMk, benchOf, findKey,
      cut, rebase, sortRows, colPass, csvOf, ready: () => rerender() });
    window.__etf = API;
  } catch (err) {
    try { delete TABS[TAB]; } catch (e) { /* frozen registry */ }
    try { wrap.removeEventListener('click', onClick); wrap.removeEventListener('keydown', onKey); wrap.removeEventListener('input', onInput); window.removeEventListener('hashchange', onHash); window.removeEventListener('keydown', onWinKey); } catch (e) { /* nothing bound */ }
    API.installed = false;
    console.warn('etf.js: install failed, nothing registered — ' + (err && err.message));
    return;
  }
  /* decoration only — a missing nav button or helper must not undo the install. The nav button opens Summary (capture: before switchTab) */
  try { document.querySelectorAll('.nav-item[data-tab="etf"]').forEach(b => b.addEventListener('click', () => { S.page = 'summary'; S.menu = null; }, true)); } catch (e) { /* no nav button */ }
  try { document.querySelectorAll('.nav-item[data-tab="etf"]').forEach(b => { if (!b.dataset.tip) b.dataset.tip = typeof tipShort === 'function' ? tipShort(DESC) : DESC; }); } catch (e) { /* no nav button */ }

  /* deep link at boot: bootRoute() ran before this file and sent #etf to Home, so read index.html's stash */
  try {
    let h = typeof window.ETF_BOOT_HASH === 'string' ? window.ETF_BOOT_HASH : '';
    if (!h) { try { const nav = performance.getEntriesByType && performance.getEntriesByType('navigation')[0]; if (nav && nav.name) h = new URL(nav.name).hash; } catch (e) { /* no entry */ } }
    if (!/^#etf([\/?]|$)/.test(h)) h = location.hash;
    const p = parseHash(h);
    if (p) { applyHash(p); if (state.tab !== TAB) switchTab(TAB); }
  } catch (err) { console.warn('etf.js: deep link ignored — ' + (err && err.message)); }
})();
