/* ipo.js — the IPOs tab, v3 (2026-10-20, lane ipo-v3-ui). Spec: state/briefs/ipo-v3-revamp.md.

   WHAT. Four pages that answer, in two minutes: what is pricing now and whether the window is open in
   each market (Now — the landing page, #ipo), who has filed and what pre-IPO markets imply (Pipeline),
   how the IPO market looked over five years by market, sector and valuation (History), and what IPOs did
   for investors afterwards — value at IPO against value now, against the local index (Performance).
   The Guide is no longer a page: ⓘ How to read opens a drawer scoped to the page you are on.

   CHROME. At most two lines of filters per page. Line 1 is global and sticks with the page bar: market
   segmented control · Institutional | All listings · search. Line 2 exists only on History (one metric
   switch) and Performance (cohort chips). Every other filter is a COLUMN filter: each table header has a
   ▾ that opens sort ↑/↓ plus a min/max range with presets (numbers, dates) or a pick-list (text); active
   filters show once, as removable pills on one line above their table. Page, market, scope, search,
   metric, cohort, calendar cell, open deal, every column filter and every sort live in the address, so a
   link reproduces the view; nothing is remembered in localStorage.

   DATA. web/data/ipo.json (the live calendar, pipeline/build_ipo.py) paints Now and Pipeline at once.
   web/data/ipo_history.json (every IPO since 2021, columnar) and web/data/ipo_perf.json (the aftermarket:
   split-corrected returns, value at IPO vs now, vs index, cohorts, basket, window states, supply —
   pipeline/build_ipo_perf.py, contract in brief §8) load lazily, once each, and are joined on `id` once per
   load (hist()). A missing or partial ipo_perf.json is an expected state: a block that needs it says
   "aftermarket analytics are building" in one line, and returns fall back to ipo_history's day-1 / since
   offer, labelled "not split-checked". Returns are FRACTIONS everywhere in this file (0.12 = +12%); the
   live feed's percent fields are divided once where they are read. No fair value, target, rating or
   consensus anywhere (owner rule).

   HOOK. Zero app.js edits: a classic script after app.js that registers TABS.ipo as a virtual custom tab
   (the TABS.mrm idiom). Delegated click / keydown / input listeners on #table-wrap carry every
   interaction; window hashchange carries links and back/forward; a window keydown closes the drawer or a
   column menu on Escape. History and Performance are drawn by ipo_hist.js, which registers its renderers on
   window.__ipo (the only global) and repaints when it lands. Installation is all-or-nothing. */
(function () {
  'use strict';
  const PRE = (typeof window.__ipo === 'object' && window.__ipo) ? window.__ipo : null;
  if (PRE && PRE.installed) return;
  /* app.js declares its globals with const/function: bindings, not window properties — test each by name */
  let have = false;
  try { have = typeof TABS === 'object' && TABS !== null && typeof state === 'object' && state !== null && typeof render === 'function' && typeof switchTab === 'function' && typeof esc === 'function' && typeof DATA_DIR === 'string'; } catch (e) { have = false; }
  if (!have) { console.warn('ipo.js: app.js globals missing — IPOs tab not installed'); return; }
  const TAB = 'ipo';
  const wrap = document.getElementById('table-wrap');
  if (!wrap) { console.warn('ipo.js: #table-wrap missing — IPOs tab not installed'); return; }
  if (TABS[TAB]) { console.warn('ipo.js: TABS.ipo is already defined — left untouched'); return; }
  const API = PRE || {};
  API.P = API.P || {};      // page renderers from ipo_hist.js: P.history(env), P.performance(env)
  API.L2 = API.L2 || {};    // line-2 controls per page
  API.DR = API.DR || {};    // drawer sections per page

  /* ─────────────────────────── vocabularies ─────────────────────────── */
  const MK = [['US', 'United States', 'US'], ['IN', 'India', 'India'], ['HK', 'Hong Kong', 'HK'], ['JP', 'Japan', 'Japan'],
    ['TW', 'Taiwan', 'Taiwan'], ['KR', 'Korea', 'Korea'], ['CN', 'China', 'China']];
  const CCS = MK.map(m => m[0]);
  const MNAME = {}, MSHORT = {}, CC_OF = {};
  for (const [cc, n, s] of MK) { MNAME[cc] = n; MSHORT[cc] = s; CC_OF[n] = cc; }
  const ALIAS = { us: 'US', usa: 'US', unitedstates: 'US', in: 'IN', india: 'IN', hk: 'HK', hongkong: 'HK', jp: 'JP', japan: 'JP',
    tw: 'TW', taiwan: 'TW', kr: 'KR', korea: 'KR', southkorea: 'KR', cn: 'CN', china: 'CN', all: 'ALL' };
  const FLAG = { US: '🇺🇸', IN: '🇮🇳', HK: '🇭🇰', JP: '🇯🇵', TW: '🇹🇼', KR: '🇰🇷', CN: '🇨🇳', GB: '🇬🇧', SG: '🇸🇬', AU: '🇦🇺', CA: '🇨🇦' };
  /* the local index each market's returns are set against (perf.bench names it when the file lands) */
  const IDX = { US: 'S&P 500', IN: 'Nifty 500', HK: 'Hang Seng', JP: 'TOPIX', TW: 'TAIEX', KR: 'KOSPI / KOSDAQ', CN: 'CSI 300' };
  function idxLabel(cc, board) {
    const P = FEEDS.perf.data, R = P && P.bench_rule && typeof P.bench_rule === 'object' ? P.bench_rule : null, B = P && P.bench && typeof P.bench === 'object' ? P.bench : null;
    const key = R ? (R[cc + ':' + str(board).toLowerCase()] || R[cc]) : null, b = B && key ? B[key] : null;
    return b && b.label ? str(b.label) : (IDX[cc] || 'the local index');
  }
  const SYM = { USD: '$', INR: '₹', HKD: 'HK$', JPY: '¥', TWD: 'NT$', KRW: '₩', CNY: 'CN¥', GBP: '£', EUR: '€', SGD: 'S$' };
  /* +08:00 is the Cockpit's own clock (SGT) — the same wall time in Hong Kong, Taipei and Shanghai */
  const ZONE = { '+05:30': 'IST', '+08:00': 'SGT', '+09:00': 'JST', 'Z': 'UTC', '+00:00': 'UTC', '-04:00': 'ET', '-05:00': 'ET' };
  const GICS = ['Communication Services', 'Consumer Discretionary', 'Consumer Staples', 'Energy', 'Financials', 'Health Care',
    'Industrials', 'Information Technology', 'Materials', 'Real Estate', 'Utilities', 'Other'];
  const ST = {
    filed: { lab: 'Filed', g: '○', cls: 'chip-grey', mean: 'registration filed; no terms or date yet' },
    approved: { lab: 'Approved', g: '◇', cls: 'chip-blue', mean: 'cleared to list (effective / RHP / PHIP / approval); not yet open' },
    open: { lab: 'Open', g: '●', cls: 'ipo-chip-open', mean: 'books open — subscription or book-building in progress' },
    closed: { lab: 'Closed', g: '◐', cls: 'chip-amber', mean: 'books closed; pricing or allotment pending' },
    allotted: { lab: 'Allotted', g: '◑', cls: 'chip-amber', mean: 'shares allotted; listing pending' },
    listed: { lab: 'Listed', g: '✔', cls: 'chip-green', mean: 'trading — prices from TradingView' },
    withdrawn: { lab: 'Withdrawn', g: '✕', cls: 'chip-red', mean: 'deal pulled' },
    postponed: { lab: 'Postponed', g: '⏸', cls: 'chip-amber', mean: 'date pushed out; new date not set' },
  };
  const LIVE = ['approved', 'open', 'closed', 'allotted'];
  const EV = { open: 'Opens', close: 'Closes', allot: 'Allotment', list: 'Lists', price: 'Prices', lockup: 'Lock-up ends' };
  const KIND = { ipo: 'IPO', second_listing: '2nd listing', spac: 'SPAC', fpo: 'FPO', reit_invit: 'REIT/InvIT', direct: 'Direct' };
  const KIND_TIP = { ipo: 'a first listing with new or selling shareholders\' shares sold at an offer price', second_listing: 'company already listed elsewhere; pricing anchors to that line',
    spac: 'a blank-cheque company raising cash to buy a business later', fpo: 'a follow-on offer by a company that is already listed', reit_invit: 'a REIT or an infrastructure investment trust',
    direct: 'a direct listing: existing shares start trading with no offer sold through a book' };
  /* "Institutional" (brief §3, scope decision 2026-10-20): not a SPAC, not an SME / GEM / KONEX board, not an FPO, not a direct
     listing, and a deal of US$25M+ — or, where the market publishes no deal size, a value at IPO of US$100M+. Second listings
     (an A+H pair, SK hynix's US ADS) stay in, marked "2nd listing". */
  const SMALL_BOARD = new Set(['sme', 'gem', 'konex']);
  /* US quiet period (brief §5): Nasdaq's QuietPeriodExpirationDate. The ~25 days is market practice, never a rule */
  const QUIET_LAB = 'Quiet period ends (Nasdaq)';
  const QUIET_TIP = 'Nasdaq\'s QuietPeriodExpirationDate — 40 days after pricing. Underwriter research usually starts about 25 days after the IPO by market practice; FINRA Rule 2241\'s minimum is 10 days, and emerging-growth companies are exempt.';
  /* the aftermarket file names each unlock in a few words ("Anchor 50% 90d", "Controlling 36m", "Lock-up 180d (typical)"):
     keep them, except the US quiet period, which always reads with its source */
  function evLabel(e) {
    const s = String(e === null || e === undefined ? '' : e).trim(), l = s.toLowerCase();
    if (/quiet/.test(l)) return QUIET_LAB;
    if (!l || l === 'lockup' || l === 'lock-up') return 'Lock-up ends';
    return s.slice(0, 60);
  }
  function evTip(ev) {
    const l = ev.toLowerCase();
    if (ev === QUIET_LAB) return QUIET_TIP;
    const out = [];
    if (/anchor/.test(l)) out.push('India: anchor investors\' shares unlock 50% at 30 days and 50% at 90 days from allotment');
    if (/cornerstone/.test(l)) out.push('Hong Kong: cornerstone investors are locked for 6 months');
    if (/controlling|promoter/.test(l)) out.push('the controlling shareholders\' / promoters\' lock-up');
    if (/pre-ipo/.test(l)) out.push('shareholders from before the IPO');
    if (/insider/.test(l)) out.push('insiders\' shares held in custody');
    if (/institution|strategic|offline/.test(l)) out.push('institutional, strategic or offline placement shares');
    if (/typical/.test(l)) out.push('the market\'s typical period, not a filed date');
    return (out.length ? out.join('; ') : 'a lock-up on pre-IPO or insider shares ends') + ' — from the aftermarket file';
  }
  /* a rule estimate carries the rule's confidence (state/research/ipo/lockup_rules.json: high / medium / low) */
  function ruleTip(src, conf) {
    const c = String(conf || '').toLowerCase() || ((/(high|medium|low)/.exec(String(src || '').toLowerCase()) || [])[1] || '');
    return 'the market\'s standard rule applied to the listing date — an estimate, not a filed date' + (c ? '; rule confidence: ' + c : '') + (c === 'low' ? ' — LOW confidence: the rule is uncertain or deal-specific, treat the date as a rough guide' : '');
  }
  const INST_DEAL = 25e6, INST_VAL = 100e6;
  const PAGES = [
    ['now', 'Now', 'what prices, opens or lists this week and next, how hot each market\'s window is, last month\'s debuts and the lock-ups ahead'],
    ['pipeline', 'Pipeline', 'filed and approved deals, what pre-IPO markets imply, and what was withdrawn'],
    ['history', 'History', 'the IPO market since 2021 by market, year, sector, size and valuation'],
    ['performance', 'Performance', 'what every IPO since 2021 did afterwards: value at IPO vs now, returns vs the local index'],
  ];
  const PAGE_IDS = PAGES.map(p => p[0]);
  /* v1/v2 addresses → [page, cohort, drawer] (brief §3) */
  const OLD = { summary: ['now'], live: ['now'], all: ['now'], matrix: ['history'], listed: ['performance', 'l12m'], preipo: ['pipeline'], guide: ['now', null, true] };
  /* the History metric switch (ipo_hist.js draws it; the address parser needs the vocabulary) */
  const HM = ['usd', 'n', 'd1', 'above', 'vsidx', 'val', 'left'];
  /* the tables on each page — only these write their filters and sorts into the address */
  const PT = { now: ['cal', 'deb', 'sup'], pipeline: ['pipe', 'pre', 'wd'], history: ['lg', 'bk'], performance: ['co'] };
  const Y0 = 2021;

  /* ─────────────────────────── state (the address is its only store) ─────────────────────────── */
  const S = {
    page: 'now', market: 'ALL', scope: 'inst', q: '',
    hm: 'usd',             // History: the metric
    co: 'all',             // Performance: the cohort — all · l12m · a year
    cal: 'ALL.this',       // Now: the calendar cell whose deals are listed under the matrix
    x: {},                 // the open (expanded) row per table, by row key
    f: {}, sort: {}, all: {},   // column filters, sorts and "show all" per table id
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
  const na = t => `<span class="ipo-na"${tip(t || 'not available from the source')}>—</span>`;
  const num = (v, d) => fin(v) ? Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) : '—';
  const MINUS = '\u2212';
  const posOr = v => fin(v) && v > 0 ? v : null;
  const finOr = v => fin(v) ? v : null;
  const arr = a => Array.isArray(a) ? a.filter(x => x && typeof x === 'object') : [];
  /* a fraction as a signed percent: +4.1% · −62% · +245% (one decimal under 10%) */
  function sp(v, d) {
    if (!fin(v)) return '—';
    const p = v * 100, dd = d !== undefined ? d : Math.abs(p) < 9.95 ? 1 : 0, s = num(Math.abs(p), dd);
    const zero = Number(s.replace(/,/g, '')) === 0;
    return (zero ? '' : p > 0 ? '+' : MINUS) + s + '%';
  }
  /* a share 0..1 as a percent, no sign: 71% */
  const pc = (v, d) => fin(v) ? num(v * 100, d === undefined ? 0 : d) + '%' : '—';
  /* percentage points from two fractions' difference */
  const ppt = v => fin(v) ? sp(v).replace('%', ' pp') : '—';
  const mult = x => !fin(x) ? '—' : (x >= 100 ? num(x, 0) : x >= 10 ? num(x, 1) : num(x, 2)) + '×';
  const prob = p => !fin(p) ? '—' : (p * 100 >= 10 || p === 0 ? num(p * 100, 0) : num(p * 100, 1)) + '%';
  const ink = v => !fin(v) || Math.abs(v) < 1e-9 ? '' : v > 0 ? 'bull' : 'bear';
  const glyph = v => !fin(v) ? '' : v > 0 ? '▲ ' : v < 0 ? '▼ ' : '· ';
  const plural = (n, w, ws) => num(n, 0) + ' ' + (n === 1 ? w : (ws || w + 's'));
  const safeUrl = u => (typeof u === 'string' && /^https?:\/\//i.test(u)) ? u : null;
  /* $1.26B · $84.1M · −$310B — two or three significant figures */
  function abbr(v, sym) {
    if (!fin(v)) return '—';
    const a = Math.abs(v), s = (v < 0 ? MINUS : '') + (sym === undefined ? '$' : sym);
    const f = (x, u) => s + (x >= 100 ? num(x, 0) : x >= 10 ? num(x, 1) : num(x, 2)) + u;
    if (a >= 1e12) return f(a / 1e12, 'T');
    if (a >= 1e9) return f(a / 1e9, 'B');
    if (a >= 1e6) return f(a / 1e6, 'M');
    if (a >= 1e3) return f(a / 1e3, 'K');
    return s + num(a, 0);
  }
  const usd = v => abbr(v, '$');
  const sym = ccy => SYM[ccy] || (ccy ? ccy + ' ' : '');
  function price(v, ccy) {
    if (!fin(v)) return '—';
    const a = Math.abs(v), d = (ccy === 'JPY' || ccy === 'KRW') ? 0 : a >= 1000 ? 0 : (a > 0 && a < 1) ? 3 : Number.isInteger(v) ? 0 : 2;
    return sym(ccy) + num(v, d);
  }
  function lcSize(v, ccy) {
    if (!fin(v)) return '—';
    if (ccy === 'INR') return '₹' + num(v / 1e7, v / 1e7 >= 100 ? 0 : 1) + ' Cr';
    return abbr(v, sym(ccy));
  }
  /* medians, never means; quantiles by linear interpolation over the sorted finite values */
  function quant(a, q) {
    const v = a.filter(fin).sort((x, y) => x - y), n = v.length;
    if (!n) return null;
    const p = (n - 1) * q, i = Math.floor(p), f = p - i;
    return i + 1 < n ? v[i] + (v[i + 1] - v[i]) * f : v[i];
  }
  const median = a => quant(a, 0.5);
  const sum = a => a.reduce((s, v) => s + (fin(v) ? v : 0), 0);
  const nameOf = r => str(r.name_en).trim() || str(r.name) || str(r.ticker) || str(r.id) || '(unnamed)';
  const nativeOf = r => { const en = str(r.name_en).trim(), n = str(r.name).trim(); return en && n && n !== en ? n : ''; };
  const secOf = r => GICS.includes(r.sector) ? r.sector : 'Other';
  function ccOfRaw(cc, market) { const c = str(cc).toUpperCase(); return CCS.includes(c) ? c : (CC_OF[str(market)] || 'OT'); }
  const ccOf = r => ccOfRaw(r.cc, r.market);
  const flag = cc => FLAG[cc] || '🌐';
  const tvHref = s => typeof tvUrl === 'function' ? tvUrl(s) : 'https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(s);
  const tvA = (s, label) => s ? `<a class="ipo-tva" href="${E(tvHref(str(s)))}" target="_blank" rel="noopener noreferrer"${tip('open ' + str(s) + ' on TradingView')}>${label || '↗'}</a>` : na('no TradingView symbol for this listing');

  /* ─────────────────────────── dates (the session day, SGT; __ipo.now overrides it in tests) ─────────────────────────── */
  const DAY = 86400e3;
  function today() {
    const o = API.now;
    if (typeof o === 'string' && /^\d{4}-\d\d-\d\d/.test(o)) return Date.UTC(+o.slice(0, 4), +o.slice(5, 7) - 1, +o.slice(8, 10));
    const d = new Date(Date.now() + 8 * 3600e3);
    return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
  }
  function parseD(s) {
    if (typeof s !== 'string') return null;
    const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(s);
    if (!m) return null;
    const t = Date.UTC(+m[1], +m[2] - 1, +m[3]);
    return isFinite(t) ? t : null;
  }
  const iso = t => new Date(t).toISOString().slice(0, 10);
  const daysTo = s => { const t = parseD(s); return t === null ? null : Math.round((t - today()) / DAY); };
  const curYear = () => new Date(today()).getUTCFullYear();
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  function fmtD(s, precision, withDow) {
    const t = parseD(s);
    if (t === null || precision === 'tbd') return 'TBA';
    const d = new Date(t), yr = d.getUTCFullYear() !== curYear() ? ' ' + d.getUTCFullYear() : '';
    const core = d.getUTCDate() + ' ' + MON[d.getUTCMonth()] + yr;
    if (precision === 'week') return 'wk of ' + core;
    return (withDow ? DOW[d.getUTCDay()] + ' ' : '') + core;
  }
  const fmtDY = s => { const t = parseD(s); if (t === null) return '—'; const d = new Date(t); return d.getUTCDate() + ' ' + MON[d.getUTCMonth()] + ' ' + d.getUTCFullYear(); };
  function rel(s, precision) {
    const n = daysTo(s);
    if (n === null || precision === 'tbd') return 'TBA';
    if (precision === 'week') return n > 0 ? 'starts in ' + n + ' d' : n > -7 ? 'this week' : 'past';
    if (n === 0) return 'today';
    if (n === 1) return 'tomorrow';
    if (n === -1) return 'yesterday';
    return n > 0 ? 'in ' + n + ' d' : (-n) + ' d ago';
  }
  function clock(isoS) {
    const m = /T(\d\d:\d\d)(?::\d\d(?:\.\d+)?)?(Z|[+-]\d\d:\d\d)?/.exec(typeof isoS === 'string' ? isoS : '');
    return m ? m[1] + (m[2] ? ' ' + (ZONE[m[2]] || 'UTC' + m[2]) : '') : '';
  }
  const stamp = s => clock(s) || (parseD(s) !== null ? fmtD(s) : 'time n/a');
  function ageH(s) { const t = Date.parse(typeof s === 'string' ? s : ''); return isFinite(t) ? (Date.now() - t) / 3600e3 : null; }
  const ageTxt = h => h === null ? '—' : h < 1 ? '<1 h' : h < 48 ? Math.round(h) + ' h' : Math.floor(h / 24) + ' d';
  /* "19–25 Oct" · "26 Oct–1 Nov" */
  function spanTxt(a, b) {
    const x = new Date(a), y = new Date(b);
    return x.getUTCMonth() === y.getUTCMonth() ? x.getUTCDate() + '–' + y.getUTCDate() + ' ' + MON[y.getUTCMonth()]
      : x.getUTCDate() + ' ' + MON[x.getUTCMonth()] + '–' + y.getUTCDate() + ' ' + MON[y.getUTCMonth()];
  }
  function weeks() {
    const t = today(), dow = new Date(t).getUTCDay(), mon = t - ((dow + 6) % 7) * DAY;
    return { t, mon, sun: mon + 6 * DAY, nmon: mon + 7 * DAY, nsun: mon + 13 * DAY, end: t + 30 * DAY, l7: t - 7 * DAY };
  }

  /* ─────────────────────────── data: three feeds, each fetched once ─────────────────────────── */
  const FEEDS = {
    ipo: { file: 'ipo.json', data: undefined, loading: null, v: 0, bad: '' },
    hist: { file: 'ipo_history.json', data: undefined, loading: null, v: 0, bad: '' },
    perf: { file: 'ipo_perf.json', data: undefined, loading: null, v: 0, bad: '' },
  };
  const SHAPE = {
    ipo: d => !!d && typeof d === 'object' && Array.isArray(d.rows),
    hist: d => !!d && typeof d === 'object' && Array.isArray(d.cols) && Array.isArray(d.rows),
    perf: d => !!d && typeof d === 'object' && !Array.isArray(d),     // partial is fine: each block checks its own part
  };
  /* the public build inlines a map of every data file it ships (dfetch.js): an optional file it does not list is not there */
  function unpublished(file) {
    try { const m = window.__DATA_HASHES; return !!(m && m.files && typeof m.files === 'object' && !Object.prototype.hasOwnProperty.call(m.files, file)); } catch (e) { return false; }
  }
  function loadFeed(k) {
    const F = FEEDS[k];
    if (F.data !== undefined) return Promise.resolve(F.data);
    if (F.loading) return F.loading;
    try { if (typeof MOCK !== 'undefined' && MOCK) { F.data = null; F.v++; return Promise.resolve(null); } } catch (e) { /* no MOCK */ }
    if (k !== 'ipo' && unpublished(F.file)) { F.data = null; F.v++; return Promise.resolve(null); }
    F.loading = fetch(DATA_DIR + F.file, { cache: 'no-store' })
      .then(res => { if (!res.ok) { if (k === 'ipo') throw new Error('HTTP ' + res.status); return null; } return res.json(); })
      .then(d => { F.bad = d && !SHAPE[k](d) ? 'not in the shape the tab reads' : ''; F.data = SHAPE[k](d) ? d : null; F.v++; return F.data; })
      /* the history and the aftermarket file are optional while they are being built: no console noise */
      .catch(err => { if (k === 'ipo') console.warn('ipo.js: feed unavailable — ' + (err && err.message)); F.data = null; F.v++; return null; })
      .then(d => { F.loading = null; if (state.tab === TAB) rerender(); return d; });
    return F.loading;
  }
  const perfD = () => FEEDS.perf.data || null;
  const perfPart = k => { const P = perfD(); const v = P ? P[k] : null; return v && typeof v === 'object' ? v : null; };

  /* ONE row per listing. The same listing can arrive twice — a tracker slug and an exchange code ("엘리스" twice on 20 Oct),
     a tracker-only SME row beside its NSE code. Rows are the same listing when they share an id, a market + ticker + listing
     day (tickers are recycled: SPAC units, HK codes), a market + listing day + name (English or native, legal suffixes
     stripped), or — only between a row WITHOUT a ticker and one with, and only for an amount that is not a round $100K — a
     market + listing day + exact deal size (two real listings can raise the same round amount on one day: SPAC units at
     $200M, India Shelter and DOMS at ₹1,200 Cr each). The richest row is kept. */
  const normName = s => str(s).toLowerCase().replace(/\b(limited|ltd|inc|incorporated|corp|corporation|co|company|holdings?|group|plc|sa|ag|nv|llc|lp|bhd|tbk|kk)\b\.?/g, '').replace(/[^\p{L}\p{N}]+/gu, '');
  /* reg = the keys a row is filed under, look = the keys it is looked up by (the deal-size key pairs ticker-less with ticker rows only) */
  function sameKeys(cc, id, ticker, list, deal, names) {
    const reg = ['id:' + id], look = ['id:' + id], both = k => { reg.push(k); look.push(k); };
    if (ticker) both('tk:' + cc + ':' + String(ticker).toUpperCase() + ':' + (list || ''));
    if (list) {
      for (const n of names) { const x = normName(n); if (x.length >= 2) both('nm:' + cc + ':' + list + ':' + x); }
      if (fin(deal) && deal >= 1e6 && Math.round(deal) % 100000 !== 0) { const d = cc + ':' + list + ':' + Math.round(deal); if (ticker) { reg.push('ddt:' + d); look.push('ddq:' + d); } else { reg.push('ddq:' + d); look.push('ddt:' + d); } }
    }
    return { reg, look };
  }
  function dedupe(rows, keysOf, rich) {
    const seen = new Map(), out = [], alias = new Map();
    for (const r of rows) {
      const { reg, look } = keysOf(r);
      let slot = null;
      for (const k of look) if (seen.has(k)) { slot = seen.get(k); break; }
      if (!slot) { slot = { r, ids: [] }; out.push(slot); }
      else if (rich(r) > rich(slot.r)) slot.r = r;
      slot.ids.push(r);
      for (const k of reg) if (!seen.has(k)) seen.set(k, slot);
    }
    for (const sl of out) for (const r of sl.ids) alias.set(r, sl.r);
    return { rows: out.map(sl => sl.r), alias };
  }
  const liveKeys = r => sameKeys(ccOf(r), str(r.id), r.ticker, r.status === 'listed' ? listDay(r) : '', r.deal_size_usd, [r.name_en, r.name]);
  const liveRich = r => (r.tv_symbol ? 8 : 0) + (r.ticker ? 4 : 0) + (str(r.name_en).trim() ? 2 : 0) + (fin(r.deal_size_usd) ? 1 : 0) + (r.gmp ? 1 : 0);
  const jKeys = j => sameKeys(j.cc, j.id, j.tk, j.list, j.deal, [j.nm, j.nat]);
  const jRich = j => (j.tv ? 8 : 0) + (j.tk ? 4 : 0) + (j.p ? 2 : 0) + (fin(j.deal) ? 1 : 0);

  /* the five-year history joined to the aftermarket file on id — rebuilt only when either file changes.
     Every joined row is in fractions; a figure the aftermarket file has is preferred over the history's. */
  const J = { key: '', rows: [], byId: new Map(), perf: new Map(), perfRows: 0, dupes: 0 };
  function colIx(cols) { const ix = []; cols.forEach((c, i) => { if (typeof c === 'string') ix.push([c, i]); }); return ix; }
  function hist() {
    const key = FEEDS.hist.v + '.' + FEEDS.perf.v;
    if (J.key === key) return J;
    J.key = key; J.rows = []; J.byId = new Map(); J.perf = new Map(); J.perfRows = 0; J.dupes = 0;
    const P = perfD();
    if (P && Array.isArray(P.cols) && Array.isArray(P.rows)) {
      const ix = colIx(P.cols);
      for (const a of P.rows) {
        if (!Array.isArray(a)) continue;
        const o = {};
        for (const [c, i] of ix) o[c] = a[i];
        if (o.id !== undefined && o.id !== null) J.perf.set(String(o.id), o);
      }
      J.perfRows = J.perf.size;
    }
    const D = FEEDS.hist.data;
    if (D) {
      const ix = new Map(colIx(D.cols));
      for (const a of D.rows) {
        if (!Array.isArray(a)) continue;
        const g = k => ix.has(k) ? a[ix.get(k)] : null;
        const list = str(g('list_date')).slice(0, 10);
        if (parseD(list) === null) continue;
        J.rows.push(joinRow(g, list));
      }
      const d = dedupe(J.rows, jKeys, jRich);
      J.dupes = J.rows.length - d.rows.length;
      for (const [r, keep] of d.alias) J.byId.set(r.id, keep);      // a dropped duplicate's id still finds the kept row
      J.rows = d.rows;
    }
    return J;
  }
  function joinRow(g, list) {
    const id = str(g('id')) || (str(g('cc')).toLowerCase() + ':' + str(g('ticker')));
    const p = J.perf.get(id) || null;
    const pf = k => p && fin(p[k]) ? p[k] : null;
    const raw = { name: g('name'), name_en: g('name_en'), ticker: g('ticker'), id };
    const nm = nameOf(raw), nat = nativeOf(raw);
    const spac = g('is_spac') === true, direct = g('is_direct') === true, reit = g('is_reit') === true;
    const kind = str(p && p.kind) || str(g('kind')) || (spac ? 'spac' : direct ? 'direct' : /\bFPO\b/i.test(nm) ? 'fpo' : reit ? 'reit_invit' : 'ipo');
    const deal = posOr(g('deal_size_usd')), mcap = posOr(g('mcap_usd'));
    const hd1 = finOr(g('day1_ret')), hsn = finOr(g('since_ret'));
    const since = pf('since') !== null ? pf('since') : hsn;
    /* value at IPO: the aftermarket file's (exact or approx.); without it ≈ today's market cap ÷ (1 + since) = today's shares
       × offer, an estimate. An approx. value that cannot be true (over $3T, or over 400× the deal — a death-spiral reverse
       split multiplies today's share count back up) is rejected rather than summed. */
    const plaus = v => v !== null && v <= 3e12 && !(deal !== null && v > 400 * deal);
    const pVal0 = pf('val_ipo_usd'), pVal = plaus(pVal0) ? pVal0 : null;
    const est = mcap !== null && hsn !== null && hsn > -0.999 ? mcap / (1 + hsn) : null;
    const valIpo = pVal !== null ? pVal : pVal0 === null && plaus(est) ? est : null;
    const valNow = pf('val_now_usd') !== null ? pf('val_now_usd') : mcap;
    const d1 = pf('d1') !== null ? pf('d1') : hd1;
    const lm = g('lead_managers');
    const board = str(g('board')).toLowerCase();
    const o = {
      id, tk: str(g('ticker')), tv: str(g('tv_symbol')) || null, nm, nat, cc: ccOfRaw(g('cc'), g('market')), ex: str(g('exchange')), board,
      sec: GICS.includes(g('sector')) ? g('sector') : 'Other', ind: str(g('industry')), list, y: +list.slice(0, 4), ccy: str(g('currency')),
      offer: posOr(g('issue_price')), deal, lc: posOr(g('deal_size_lc')), spac, reit, direct, kind,
      lead: Array.isArray(lm) ? lm.map(str).filter(Boolean) : str(lm) ? str(lm).split(/\s*[,;]\s*/).filter(Boolean) : [],
      trading: g('trading') !== false, last: finOr(g('last')), lastAt: str(g('last_asof')),
      d1, d1src: pf('d1') !== null ? 'perf' : str(g('day1_src')), since, sinceOk: pf('since') !== null,
      valIpo, valSrc: pVal !== null ? (str(p.val_src) || 'exact') : pVal0 !== null ? 'rejected' : valIpo !== null ? 'est' : '', valNote: p ? str(p.val_note) : '', valNow,
      valChg: valIpo !== null && valNow !== null ? (pVal !== null && pf('val_chg') !== null ? pf('val_chg') : valNow - valIpo) : null,
      left: pf('left_usd') !== null ? pf('left_usd') : (deal !== null && d1 !== null ? deal * d1 : null),
      p, px: p ? str(p.px_status) : '', split: pf('split_f'),
      r: p ? { '1w': pf('r1w'), '1m': pf('r1m'), '3m': pf('r3m'), '6m': pf('r6m'), '1y': pf('r1y'), '18m': pf('r18m'), '2y': pf('r2y'), '3y': pf('r3y') } : null,
      /* the file may leave out what follows from other columns: vs index, peak, Δ value and money left are derived here */
      a: pf('a_since'), b: pf('b_since'), x1y: pf('x1y'), peakAt: p ? str(p.peak_date) : '', dd: pf('dd_peak'),
      x: pf('x_since') !== null ? pf('x_since') : (pf('since') !== null && pf('b_since') !== null && pf('b_since') > -1 ? (1 + pf('since')) / (1 + pf('b_since')) - 1 : null),
      peak: pf('peak_ret') !== null ? pf('peak_ret') : (pf('since') !== null && pf('dd_peak') !== null && pf('dd_peak') > -1 ? (1 + pf('since')) / (1 + pf('dd_peak')) - 1 : null),
      above: pf('days_above'), psIpo: pVal !== null ? pf('ps_ipo') : null, psNow: pf('ps_now'), revX: pf('rev_x'), revFy: p ? str(p.rev_fy || p.fy_ipo) : '',
      lockup: p ? str(p.lockup) : '', lockSrc: p ? str(p.lockup_src) : '', lockEv: p ? str(p.lockup_ev) : '', lockConf: p ? str(p.lockup_conf) : '',
      quiet: p ? str(p.quiet) : '', secPct: pf('sec_pct'),
    };
    const pin = flagOf(p && p.inst);
    o.inst = pin !== null ? pin : instRule(o.kind, spac, board, deal, valIpo);
    return o;
  }
  function instRule(kind, spac, board, deal, val) { return instWhy(kind, spac, board, deal, val) === null; }
  /* a yes/no from a file: true/false or 1/0; anything else is "not stated" */
  const flagOf = v => v === true || v === 1 ? true : v === false || v === 0 ? false : null;
  /* why a listing falls outside the institutional scope: 'spac' · 'fpo' · 'direct' · 'board' · 'size' — null when it is in */
  function instWhy(kind, spac, board, deal, val) {
    if (spac || kind === 'spac') return 'spac';
    if (kind === 'fpo') return 'fpo';
    if (kind === 'direct') return 'direct';
    if (SMALL_BOARD.has(str(board).toLowerCase())) return 'board';
    if (deal !== null && deal !== undefined) return deal >= INST_DEAL ? null : 'size';
    if (val !== null && val !== undefined) return val >= INST_VAL ? null : 'size';
    return null;      // the market publishes neither: kept — it cannot be shown to be small
  }

  /* ─────────────────────────── the live feed: accessors (fractions out) ─────────────────────────── */
  const listDay = r => (r.dates && typeof r.dates.list === 'string') ? r.dates.list.slice(0, 10) : '';
  const LST = r => (r.listing && typeof r.listing === 'object') ? r.listing : {};
  const nextEv = r => (r.next_event && typeof r.next_event === 'object' && r.next_event.date) ? r.next_event : { what: 'list', date: r.dates && r.dates.list };
  const nextDate = r => str(nextEv(r).date) || null;
  const kindLive = r => { const j = J.byId.get(str(r.id)); if (j) return j.kind; return r.is_spac ? 'spac' : /\bFPO\b/i.test(nameOf(r)) ? 'fpo' : r.is_reit ? 'reit_invit' : 'ipo'; };
  function whyLive(r) {
    const p = J.perf.get(str(r.id)), pin = flagOf(p && p.inst);
    if (pin !== null) return pin ? null : (instWhy(kindLive(r), !!r.is_spac, r.board, posOr(r.deal_size_usd), posOr(r.mcap_usd)) || 'rule');
    return instWhy(kindLive(r), !!r.is_spac, r.board, posOr(r.deal_size_usd), posOr(r.mcap_usd));
  }
  const instLive = r => whyLive(r) === null;
  const gmpQuoted = g => !!g && g.quoted !== false && fin(g.pct);
  /* day 1 and since offer for a live row: the aftermarket file (split-checked) → the history → the live feed */
  function d1Live(r) {
    const j = J.byId.get(str(r.id));
    if (j && fin(j.d1)) return j.d1;
    return fin(LST(r).day1_ret) ? LST(r).day1_ret / 100 : null;
  }
  function sinceLive(r) {
    const j = J.byId.get(str(r.id));
    if (j && fin(j.since)) return { v: j.since, ok: j.sinceOk };
    return { v: fin(LST(r).since_ret) ? LST(r).since_ret / 100 : null, ok: false };
  }
  const openRet = r => { const L = LST(r); return fin(L.open) && fin(r.issue_price) && r.issue_price > 0 ? L.open / r.issue_price - 1 : null; };
  /* one demand number per deal, in its market's own word */
  function subOf(r) {
    if (r.sub && fin(r.sub.total)) return { v: r.sub.total, w: 'sub', t: 'subscription: bids ÷ shares on offer, all categories (' + (str(r.sub.source) || 'exchange') + ' · ' + stamp(r.sub.asof) + ')' };
    const d = (r.demand && typeof r.demand === 'object') ? r.demand : {}, src = str(d.source) || 'tracker';
    if (fin(d.oversub_x)) return { v: d.oversub_x, w: 'public', t: 'public-tranche over-subscription (' + src + ')' + (fin(d.one_lot_success_pct) ? ' · one-lot success ' + num(d.one_lot_success_pct, 1) + '%' : '') };
    if (fin(d.inst_competition_x)) return { v: d.inst_competition_x, w: 'inst', t: 'institutional demand-forecast competition ratio (' + src + ')' + (fin(d.lockup_commit_pct) ? ' · lock-up commitments ' + num(d.lockup_commit_pct, 1) + '%' : '') };
    if (fin(d.public_competition_x)) return { v: d.public_competition_x, w: 'public', t: 'public subscription competition ratio (' + src + ')' };
    return null;
  }
  /* the grey-market premium (India) or the pre-listing premium (Taiwan ESB, Korea OTC), as a fraction */
  function gmpOf(r) {
    if (gmpQuoted(r.gmp)) return { v: r.gmp.pct / 100, w: 'GMP', src: str(r.gmp.source) || 'tracker', at: r.gmp.asof };
    const p = r.pre_price;
    if (p && fin(p.prem_pct)) return { v: p.prem_pct / 100, w: 'pre-list', src: str(p.source) || 'pre-listing market', at: p.asof };
    return null;
  }

  /* ─────────────────────────── the global line: market · scope · search ─────────────────────────── */
  const HAY = new WeakMap();
  function hayLive(r) {
    let h = HAY.get(r);
    if (h === undefined) {
      const lm = Array.isArray(r.lead_managers) ? r.lead_managers.map(str) : [str(r.lead_managers)];
      h = [r.ticker, r.name, r.name_en, r.exchange, r.market, MSHORT[ccOf(r)], ccOf(r), secOf(r), r.industry].map(str).concat(lm).join(' ').toLowerCase();
      HAY.set(r, h);
    }
    return h;
  }
  function hayJ(j) {
    let h = HAY.get(j);
    if (h === undefined) { h = [j.tk, j.nm, j.nat, j.ex, MNAME[j.cc], MSHORT[j.cc], j.cc, j.sec, j.ind, KIND[j.kind]].concat(j.lead).map(str).join(' ').toLowerCase(); HAY.set(j, h); }
    return h;
  }
  const qWords = () => str(S.q).toLowerCase().split(/\s+/).filter(Boolean);
  /* rows → the rows the global line keeps. kind 'live' (ipo.json rows) or 'j' (joined history rows); o.noMarket keeps every market */
  function gfilter(rows, kind, o) {
    const w = qWords(), all = S.market === 'ALL' || (o && o.noMarket), inst = S.scope === 'inst';
    return rows.filter(r => {
      if (kind === 'live') {
        if (!all && ccOf(r) !== S.market) return false;
        if (inst && !instLive(r)) return false;
        return !w.length || w.every(x => hayLive(r).includes(x));
      }
      if (!all && r.cc !== S.market) return false;
      if (inst && !r.inst) return false;
      return !w.length || w.every(x => hayJ(r).includes(x));
    });
  }
  /* what "Institutional" removes from this page's population, for the toggle's tip */
  function scopeTip(rows, kind) {
    const w = qWords(), c = { spac: 0, fpo: 0, direct: 0, board: 0, size: 0, rule: 0 };
    let n = 0;
    for (const r of rows) {
      if (S.market !== 'ALL' && (kind === 'live' ? ccOf(r) : r.cc) !== S.market) continue;
      if (w.length && !w.every(x => (kind === 'live' ? hayLive(r) : hayJ(r)).includes(x))) continue;
      n++;
      const why = kind === 'live' ? whyLive(r) : (r.inst ? null : (instWhy(r.kind, r.spac, r.board, r.deal, r.valIpo) || 'rule'));
      if (why) c[why]++;
    }
    const out = c.spac + c.fpo + c.direct + c.board + c.size + c.rule;
    return 'Institutional leaves out SPACs, SME / GEM / KONEX boards, FPOs, direct listings and deals under US$25M (where a market publishes no deal size: a value at IPO under US$100M); second listings stay in. ' +
      `Here it sets aside ${num(out, 0)} of ${num(n, 0)}: ${num(c.spac, 0)} SPACs, ${num(c.board, 0)} on SME / GEM / KONEX boards, ${num(c.fpo, 0)} FPOs, ${num(c.direct, 0)} direct listings, ${num(c.size, 0)} under $25M` + (c.rule ? `, ${num(c.rule, 0)} by the aftermarket file's own flag` : '') + '.';
  }

  /* ─────────────────────────── the dense table: ▾ column menus, pills, ≤100 rows, an open row ─────────────────────────── */
  const BLANK = '(blank)';
  const TCOL = {};          // table id → Map(col key → col), from the last paint (menu actions read it)
  const TDEF = {};          // table id → default sort, from the last paint (the address omits a default)
  const HINT = { pct: 'in % — −50 means −50%', pp: 'in percentage points', usd: 'in $M — or 250M, 1.5B', x: 'times — 10 means 10×',
    days: 'days', int: 'a whole number', px: 'in the listing\'s own currency', date: 'YYYY-MM-DD', share: 'in % — 70 means 70%' };
  const unitOf = c => c.u || (c.t === 'date' ? 'date' : 'num');
  function fmtU(u, v) {
    if (u === 'date') return fmtDY(str(v));
    if (!fin(v)) return '—';
    if (u === 'pct') return sp(v);
    if (u === 'pp') return ppt(v);
    if (u === 'share') return pc(v);
    if (u === 'usd') return usd(v);
    if (u === 'x') return mult(v);
    if (u === 'days') return num(v, 0) + ' d';
    return num(v, Number.isInteger(v) ? 0 : 2);
  }
  const trimN = v => String(Number(v.toPrecision(8)));
  function dispU(u, v) {
    if (u === 'date') return str(v);
    if (!fin(v)) return '';
    if (u === 'pct' || u === 'pp' || u === 'share') return trimN(v * 100);
    if (u === 'usd') return trimN(v / 1e6);
    return trimN(v);
  }
  /* text typed into a range box → the raw value: '' → null, unreadable → undefined */
  function parseU(u, s) {
    const t = str(s).trim();
    if (!t) return null;
    if (u === 'date') { if (/^\d{4}$/.test(t)) return t + '-01-01'; return /^\d{4}-\d\d-\d\d$/.test(t) && parseD(t) !== null ? t : undefined; }
    const m = /^([+−-])?\s*\$?\s*(\d*\.?\d+)\s*([kmbt%×x]|pp)?$/i.exec(t.replace(/,/g, ''));
    if (!m) return undefined;
    let v = parseFloat(m[2]);
    if (m[1] && m[1] !== '+') v = -v;
    const suf = (m[3] || '').toLowerCase(), mul = { k: 1e3, m: 1e6, b: 1e9, t: 1e12 };
    if (u === 'pct' || u === 'pp' || u === 'share') v /= 100;
    else if (u === 'usd') v *= mul[suf] || 1e6;
    else if (mul[suf]) v *= mul[suf];
    return isFinite(v) ? v : undefined;
  }
  function fText(c, f) {
    const pre = (c.pre || []).find(p => sameRange(f, p[1]));
    if (pre) return c.lab + ': ' + pre[0];
    if (f.in) { const L = c.t === 'text' ? f.in : f.in.map(k => binLab(c, k)); return c.lab + ': ' + L.slice(0, 3).join(', ') + (L.length > 3 ? ' +' + (L.length - 3) : ''); }
    if (f.has) return c.lab + ' has “' + f.has + '”';
    const u = unitOf(c), lo = !nil(f.lo) && f.lo !== '', hi = !nil(f.hi) && f.hi !== '';
    if (lo && hi) return c.lab + ' ' + fmtU(u, f.lo) + ' … ' + fmtU(u, f.hi);
    return lo ? c.lab + ' ≥ ' + fmtU(u, f.lo) : c.lab + ' ≤ ' + fmtU(u, f.hi);
  }
  /* a filter survives only when it still makes sense for its column */
  function fOk(c, f) {
    if (!f || typeof f !== 'object') return false;
    if (f.in) return Array.isArray(f.in) && f.in.length > 0 && (c.t === 'text' || f.in.every(k => binOk(c, k)));
    if (f.has) return typeof f.has === 'string' && f.has.trim() !== '' && c.t === 'text';
    if (c.t === 'text') return false;
    const ok = v => nil(v) || v === '' || (c.t === 'date' ? parseD(str(v)) !== null : fin(v));
    return ok(f.lo) && ok(f.hi) && !((nil(f.lo) || f.lo === '') && (nil(f.hi) || f.hi === ''));
  }
  function colPass(c, f, r) {
    if (f.in && c.t !== 'text') { const v = c.get(r); return f.in.some(k => (k === BLANK ? (c.t === 'date' ? parseD(str(v).slice(0, 10)) === null : !fin(v)) : binHit(c, k, v))); }
    const v = f.in && c.fv ? c.fv(r).map(x => x[1]) : c.get(r);
    if (f.in) { const vals = Array.isArray(v) ? (v.length ? v.map(x => str(x).trim() || BLANK) : [BLANK]) : [str(v).trim() || BLANK]; return f.in.some(x => vals.includes(x)); }
    if (f.has) return (Array.isArray(v) ? v.map(str).join(' ') : str(v)).toLowerCase().includes(f.has.toLowerCase());
    if (c.t === 'date') { const s = str(v).slice(0, 10); if (parseD(s) === null) return false; return (!f.lo || s >= f.lo) && (!f.hi || s <= f.hi); }
    if (!fin(v)) return false;
    return (!fin(f.lo) || v >= f.lo) && (!fin(f.hi) || v <= f.hi);
  }
  const blankV = v => nil(v) || v === '' || (Array.isArray(v) && !v.length);
  function sortRows(rows, c, dir, tie) {
    const d = dir === 'asc' ? 1 : -1, cache = new Map();
    const key = r => { if (!cache.has(r)) { const v = c.get(r); cache.set(r, Array.isArray(v) ? v.join(', ') : v); } return cache.get(r); };
    rows.sort((a, b) => {
      const va = key(a), vb = key(b), ba = blankV(va), bb = blankV(vb);
      if (ba !== bb) return ba ? 1 : -1;                       // blanks sink whichever way the column runs
      if (!ba && va !== vb) return (typeof va === 'number' && typeof vb === 'number' ? va - vb : String(va).localeCompare(String(vb))) * d;
      return tie ? tie(a, b) : 0;
    });
  }
  /* ── tick-box options for every column (2026-10-20, owner: "select any option from all metrics — e.g. NSE and KRX") ──
     Text columns list their values; a Market column lists markets, then exchanges, then boards (fv → [group, value]).
     Number and date columns list value ranges with counts — fixed edges per unit (deal size, %, ×, days), a 1-2-5 ladder
     for raw numbers, weeks around today or calendar years for dates. A range's key is "lo..hi" (number: lo ≤ v < hi;
     date: both ends inclusive); ticking several keeps rows in ANY of them; a typed min/max stays as the other way in. */
  const MKT_FG = ['Market', 'Exchange', 'Board'];
  function mktFv(cc, ex, board) {
    const m = MSHORT[cc] || 'Other', out = [['Market', m]];
    if (typeof ex === 'string' && ex.trim()) out.push(['Exchange', ex.trim().toUpperCase()]);
    if (typeof board === 'string' && board && board !== 'main') out.push(['Board', m + ' ' + board.toUpperCase()]);
    return out;
  }
  const LAD = { usd: [1e7, 5e7, 1e8, 2.5e8, 5e8, 1e9, 5e9, 1e10, 5e10], pct: [-0.5, -0.2, -0.1, 0, 0.1, 0.2, 0.5, 1, 2], pp: [-0.1, -0.05, 0, 0.05, 0.1],
    share: [0.1, 0.25, 0.5, 0.75, 0.9], x: [1, 2, 5, 10, 25, 50, 100, 250], days: [7, 30, 90, 180, 365, 730] };
  const DAYLAB = { 7: '1 wk', 30: '1 mo', 90: '3 mo', 180: '6 mo', 365: '1 yr', 730: '2 yr' };
  function autoLad(vals) {                                 // raw numbers (prices in their own currency, counts): a 1-2-5 ladder over the values
    const pos = vals.filter(v => v > 0), out = vals.some(v => v < 0) ? [0] : [];
    if (!pos.length) return out;
    const lo = Math.min(...pos), hi = Math.max(...pos), k0 = Math.floor(Math.log10(lo)), k1 = Math.ceil(Math.log10(hi));
    const steps = k1 - k0 >= 3 ? [1] : [1, 2, 5];
    for (let k = k0; k <= k1; k++) for (const st of steps) { const e = Number((st * Math.pow(10, k)).toPrecision(6)); if (e > lo && e <= hi && !out.includes(e)) out.push(e); }
    return out.sort((a, b) => a - b);
  }
  function edgeFmt(u, v) {
    const t = x => String(Number(x.toPrecision(3)));
    const cmp = (v, s) => { const a = Math.abs(v); return (v < 0 ? MINUS : '') + s + (a >= 1e12 ? t(a / 1e12) + 'T' : a >= 1e9 ? t(a / 1e9) + 'B' : a >= 1e6 ? t(a / 1e6) + 'M' : a >= 1e3 ? t(a / 1e3) + 'K' : t(a)); };
    if (u === 'usd') return cmp(v, '$');
    if (u === 'pct') return sp(v, 0);
    if (u === 'pp') return sp(v, 0).replace('%', ' pp');
    if (u === 'share') return pc(v, 0);
    if (u === 'x') return t(v) + '×';
    if (u === 'days') return DAYLAB[v] || t(v) + ' d';
    return cmp(v, '');
  }
  function weekBins() {                                    // the calendar around today: before · this week · next week · 2–4 weeks · later
    const t = today(), m0 = t - ((new Date(t).getUTCDay() + 6) % 7) * DAY, d = n => iso(m0 + n * DAY);
    const rng = (a, b) => { const A = new Date(parseD(a)), B = new Date(parseD(b)); return A.getUTCMonth() === B.getUTCMonth() ? A.getUTCDate() + '–' + B.getUTCDate() + ' ' + MON[B.getUTCMonth()] : fmtD(a) + ' – ' + fmtD(b); };
    return [['..' + d(-1), 'Before this week'], [d(0) + '..' + d(6), 'This week · ' + rng(d(0), d(6))], [d(7) + '..' + d(13), 'Next week · ' + rng(d(7), d(13))],
      [d(14) + '..' + d(27), 'In 2–4 weeks'], [d(28) + '..', 'Later']];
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
      const w = weekBins().find(x => x[0] === k);
      if (w) return w[1];
      if (/^\d{4}-01-01$/.test(a) && b === a.slice(0, 4) + '-12-31') return a.slice(0, 4) + (Number(a.slice(0, 4)) === curYear() ? ' to date' : '');
      return !a ? 'to ' + fmtD(b) : !b ? 'from ' + fmtD(a) : fmtD(a) + ' – ' + fmtD(b);
    }
    const u = unitOf(c), f = v => edgeFmt(u, Number(v));
    return !a ? '< ' + f(b) : !b ? '≥ ' + f(a) : f(a) + ' – ' + f(b);
  }
  function binKeys(c, vals) {
    if (!vals.length) return [];
    if (c.t === 'date') {
      const ts = vals.map(parseD), lo = Math.min(...ts), hi = Math.max(...ts);
      if ((hi - lo) / DAY <= 200) return weekBins().map(x => x[0]);
      const ks = [];
      for (let y = new Date(hi).getUTCFullYear(); y >= new Date(lo).getUTCFullYear(); y--) ks.push(y + '-01-01..' + y + '-12-31');
      return ks;
    }
    const e = (LAD[unitOf(c)] || autoLad(vals)).slice().sort((x, y) => x - y);
    if (!e.length) return ['..'];
    const ks = ['..' + trimN(e[0])];
    for (let i = 0; i + 1 < e.length; i++) ks.push(trimN(e[i]) + '..' + trimN(e[i + 1]));
    ks.push(trimN(e[e.length - 1]) + '..');
    return ks;
  }
  function binsOf(c, pool, sel) {                          // [{k, lab, n}] — only ranges that hold a row (or are ticked), then "no value"
    const vals = [];
    let blank = 0;
    for (const r of pool) {
      const v = c.get(r);
      if (c.t === 'date') { const s = str(v).slice(0, 10); if (parseD(s) === null) blank++; else vals.push(s); }
      else if (fin(v)) vals.push(v); else blank++;
    }
    const out = binKeys(c, vals).map(k => ({ k, lab: binLab(c, k), n: vals.filter(v => binHit(c, k, v)).length })).filter(o => o.n > 0 || sel.has(o.k));
    for (const k of sel) if (k !== BLANK && !out.some(o => o.k === k) && binOk(c, k)) out.push({ k, lab: binLab(c, k), n: 0 });
    if (blank || sel.has(BLANK)) out.push({ k: BLANK, lab: 'no value', n: blank });
    return out;
  }
  function optBtns(id, c, opts, sel, cap) {
    let i = 0, lastG = null, h = '';
    for (const o of opts.slice(0, cap)) {
      if (o.g && o.g !== lastG) { h += `<div class="ipo-cm-g">${E(o.g)}</div>`; lastG = o.g; }
      const on = sel.has(o.k);
      /* a real tick box, as in the Cockpit's own column filters: the row is its label, the count sits on the right. The click
         lands once on the input (a click on the label text is passed to it by the browser; the delegated handler acts on the input) */
      h += `<label class="ipo-cm-o${on ? ' on' : ''}${o.n ? '' : ' ipo-cm-o0'}"><input type="checkbox" id="ipo-cmo-${i++}" data-ipo-mpick="${E(o.k)}" data-ipo-t="${id}"${on ? ' checked' : ''}><span>${E(o.lab)}</span><b>${num(o.n, 0)}</b></label>`;
    }
    return `<div class="ipo-cm-opts" role="group" aria-label="${E('Values of ' + c.lab)}">${opts.length ? h : '<span class="muted">no value matches</span>'}</div>` +
      (opts.length > cap ? `<div class="ipo-cm-more muted">+${num(opts.length - cap, 0)} more — type to find one</div>` : '');
  }
  const sameRange = (f, p) => !!f && !f.in && !f.has && (nil(f.lo) ? nil(p.lo) : f.lo === p.lo) && (nil(f.hi) ? nil(p.hi) : f.hi === p.hi);
  /* o = { id, cols, rows, sort {k, dir}, limit, key(r), after(r) → html (the open row), tvRow(r) → symbol (a row opens TradingView),
           rowTip(r), group(r) → key, groupHead(key, rows) → html, groupOrder [keys], groupLimit (rows per group until Show all),
           unit, empty, tie(a, b), out (receives .rows) }
     col = { k, lab, tip, t 'num'|'text'|'date', get(r), html(r), cls, u, pre [[label, {lo, hi}]], id (identity, sticky), d0, nof } */
  function dtable(o) {
    const id = o.id, cols = o.cols, C = new Map(cols.map(c => [c.k, c]));
    TCOL[id] = C;
    TDEF[id] = o.sort || { k: cols[0].k, dir: 'asc' };
    const F = {};
    for (const [k, f] of Object.entries(S.f[id] || {})) if (C.has(k) && fOk(C.get(k), f)) F[k] = f;
    S.f[id] = F;
    const act = cols.filter(c => F[c.k]);
    const pass = (r, skip) => { for (const c of act) if (c.k !== skip && !colPass(c, F[c.k], r)) return false; return true; };
    const rows = act.length ? o.rows.filter(r => pass(r)) : o.rows.slice();
    let so = S.sort[id];
    if (!so || !C.has(so.k)) so = TDEF[id];
    sortRows(rows, C.get(so.k) || cols[0], so.dir, o.tie);
    if (o.out) o.out.rows = rows;                              // the rows the column filters keep, for blocks that describe them
    const limit = o.limit || 100, lim = S.all[id] ? rows.length : limit;
    let shown = rows.slice(0, lim);
    /* a grouped table shows the first few rows of each group until Show all */
    const groupCap = rs => { const per = new Map(); return rs.filter(r => { const g = o.group(r), n = per.get(g) || 0; per.set(g, n + 1); return n < o.groupLimit; }); };
    const perGroup = !!(o.group && o.groupLimit);
    if (perGroup && !S.all[id]) shown = groupCap(rows);
    const menuOn = S.menu && S.menu.t === id && C.has(S.menu.k);
    const th = cols.map(c => {
      const on = !!F[c.k], sorted = so.k === c.k, open = menuOn && S.menu.k === c.k;
      return `<th class="${c.cls || ''}${c.id ? ' ipo-idc' : ''}${sorted ? ' sorted' : ''}" data-col="${E(c.k)}" aria-sort="${sorted ? (so.dir === 'asc' ? 'ascending' : 'descending') : 'none'}">` +
        `<span class="ipo-thw"><button class="ipo-thb" ${c.nof ? 'data-ipo-sort' : 'data-ipo-menu'}="${E(c.k)}" data-ipo-t="${id}"${tip((c.tip || c.lab) + (c.nof ? ' — click to sort' : ' — click for sort and filter options'))}>${E(c.lab)}${sorted ? `<i class="ipo-ar" aria-hidden="true">${so.dir === 'asc' ? '▲' : '▼'}</i>` : ''}</button>` +
        (c.nof ? '' : `<button class="ipo-thm${on ? ' on' : ''}${open ? ' open' : ''}" id="ipo-m-${id}-${E(c.k)}" data-ipo-menu="${E(c.k)}" data-ipo-t="${id}" aria-haspopup="dialog" aria-expanded="${open}" aria-label="${E('Sort and filter: ' + c.lab)}">▾</button>`) +
        `</span></th>`;
    }).join('');
    const tr = r => {
      const key = str(o.key(r)), open = !!o.after && S.x[id] === key, tv = o.tvRow ? o.tvRow(r) : null;
      const att = o.after ? ` data-ipo-row="${E(key)}" data-ipo-t="${id}" tabindex="0" aria-expanded="${open}"` : tv ? ` data-ipo-tv="${E(tv)}" tabindex="0"` : '';
      return `<tr class="${open ? 'ipo-open' : ''}"${att}${tip(o.rowTip ? o.rowTip(r) : '')}>` + cols.map(c => `<td class="${c.cls || ''}${c.id ? ' ipo-idc' : ''}">${c.html(r)}</td>`).join('') + `</tr>` +
        (open ? `<tr class="ipo-xrow"><td colspan="${cols.length}"><div class="ipo-xin">${o.after(r)}</div></td></tr>` : '');
    };
    let body;
    if (!shown.length) body = `<tr><td class="ipo-none" colspan="${cols.length}">${E(act.length ? 'No row passes the column filters — remove a pill above.' : (o.empty || 'Nothing to show.'))}</td></tr>`;
    else if (o.group) {
      const G = new Map();
      for (const r of shown) { const g = o.group(r); if (!G.has(g)) G.set(g, []); G.get(g).push(r); }
      const order = (o.groupOrder || []).filter(g => G.has(g)).concat([...G.keys()].filter(g => !(o.groupOrder || []).includes(g)));
      const all = new Map();
      for (const r of rows) { const g = o.group(r); if (!all.has(g)) all.set(g, []); all.get(g).push(r); }
      body = order.map(g => `<tr class="ipo-grp"><th colspan="${cols.length}">${o.groupHead(g, all.get(g) || G.get(g))}</th></tr>` + G.get(g).map(tr).join('')).join('');
    } else body = shown.map(tr).join('');
    const pills = act.map(c => `<button class="ipo-pill" data-ipo-unf="${E(c.k)}" data-ipo-t="${id}" aria-label="${E('Remove filter ' + fText(c, F[c.k]))}"${tip('click to remove this filter')}>${E(fText(c, F[c.k]))} <i aria-hidden="true">✕</i></button>`).join('');
    const hint = act.length ? '' : `<span class="ipo-tbhint">▾ click any column name to filter or sort</span>`;
    const bar = `<div class="ipo-tbar"><span class="ipo-tn"><b>${num(rows.length, 0)}</b>${act.length ? ' of ' + num(o.rows.length, 0) : ''} ${E(o.unit || 'rows')}</span>${pills}${hint}` +
      (act.length > 1 ? `<button class="ipo-pill ipo-pill-x" data-ipo-unf="*" data-ipo-t="${id}">✕ Clear all</button>` : '') + (o.barExtra || '') + `</div>`;
    const capped = perGroup ? groupCap(rows).length < rows.length : rows.length > limit;
    const more = rows.length > shown.length ? `<div class="ipo-more"><button class="ipo-chip" data-ipo-all="${id}"${tip('draw every row (' + num(shown.length, 0) + ' are shown)')}>Show all ${num(rows.length, 0)}</button> <span class="muted">${num(shown.length, 0)} shown</span></div>`
      : (S.all[id] && capped ? `<div class="ipo-more"><button class="ipo-chip" data-ipo-all="${id}">Show fewer</button></div>` : '');
    const menu = menuOn ? menuHtml(id, C.get(S.menu.k), o.rows.filter(r => pass(r, S.menu.k))) : '';
    return `<div class="ipo-tblock" id="ipo-tb-${id}">${bar}<div class="ipo-twrap" id="ipo-tw-${id}"><table class="ipo-dt ipo-dt-${id}"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>${menu}${more}</div>`;
  }
  function menuHtml(id, c, pool) {
    const M = S.menu, f = (S.f[id] || {})[c.k], u = unitOf(c);
    const w = c.t === 'text' ? ['A → Z', 'Z → A'] : c.t === 'date' ? ['oldest first', 'newest first'] : ['low → high', 'high → low'];
    const sel = new Set(f && f.in ? f.in : []);
    let body;
    if (c.t === 'text') {
      const cnt = new Map(), grp = new Map();
      for (const r of pool) {
        const v = c.get(r), pairs = c.fv ? c.fv(r) : (Array.isArray(v) ? (v.length ? v : ['']) : [v]).map(s => ['', s]);
        for (const [g, s] of pairs) { const k = str(s).trim() || BLANK; cnt.set(k, (cnt.get(k) || 0) + 1); if (!grp.has(k)) grp.set(k, g); }
      }
      let opts = [...cnt.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([v, n]) => ({ k: v, lab: v, n, g: grp.get(v) || '' }));
      for (const v of sel) if (!cnt.has(v)) opts.push({ k: v, lab: v, n: 0, g: '' });
      const find = str(M.find).trim().toLowerCase();
      if (find) opts = opts.filter(o => o.lab.toLowerCase().includes(find));
      if (c.fv) { const G = c.fg || MKT_FG, gi = g => (G.indexOf(g) < 0 ? 99 : G.indexOf(g)); opts.sort((a, b) => gi(a.g) - gi(b.g) || b.n - a.n || a.lab.localeCompare(b.lab)); }
      body = (cnt.size > 10 ? `<input type="search" id="ipo-cm-find" class="ipo-in ipo-cm-find" value="${E(M.find)}" placeholder="find a value" aria-label="Find a value" autocomplete="off" spellcheck="false" maxlength="40">` : '') +
        optBtns(id, c, opts, sel, 40);
    } else {
      const lo = M.lo !== undefined ? M.lo : f ? dispU(u, f.lo) : '', hi = M.hi !== undefined ? M.hi : f ? dispU(u, f.hi) : '';
      const ph = c.t === 'date' ? ['from', 'to'] : ['min', 'max'];
      const box = (bid, v, p) => `<input type="text" id="${bid}" class="ipo-in ipo-cm-in${c.t === 'date' ? ' ipo-cm-d' : ''}" value="${E(v)}" placeholder="${p}" aria-label="${E(c.lab + ' ' + p)}" inputmode="${c.t === 'date' ? 'numeric' : 'decimal'}" autocomplete="off">`;
      body = optBtns(id, c, binsOf(c, pool, sel), sel, 40) + `<div class="ipo-cm-sub">or type a range</div>` +
        `<div class="ipo-cm-row">${box('ipo-cm-lo', lo, ph[0])}<span class="muted">to</span>${box('ipo-cm-hi', hi, ph[1])}<button class="ipo-chip ipo-cm-go" data-ipo-mact="apply" data-ipo-t="${id}">Apply</button></div>` +
        `<div class="ipo-cm-hint muted">${E(HINT[u] || '')} · Enter applies</div>` + (M.err ? `<div class="ipo-cm-err" role="alert">${E(M.err)}</div>` : '');
    }
    return `<div class="ipo-cmenu" id="ipo-cmenu" role="dialog" aria-label="${E('Sort and filter: ' + c.lab)}" data-col="${E(c.k)}" data-t="${id}">` +
      `<div class="ipo-cm-h"><b>${E(c.lab)}</b><button class="ipo-cm-x" id="ipo-cm-x" data-ipo-mact="close" data-ipo-t="${id}" aria-label="Close (Esc)">✕</button></div>` +
      (c.tip ? `<div class="ipo-cm-def">${E(c.tip)}</div>` : '') +
      `<div class="ipo-cm-row"><button class="ipo-chip" data-ipo-mact="asc" data-ipo-t="${id}">↑ ${E(w[0])}</button><button class="ipo-chip" data-ipo-mact="desc" data-ipo-t="${id}">↓ ${E(w[1])}</button></div>` +
      body + (f ? `<div class="ipo-cm-row"><button class="ipo-chip ipo-reset" data-ipo-mact="clear" data-ipo-t="${id}">✕ Clear this filter</button></div>` : '') + `</div>`;
  }
  /* the column menu hangs under its header cell; it sits outside the table's own scroll box so it is never clipped */
  function placeMenu() {
    try {
      const m = document.getElementById('ipo-cmenu');
      if (!m || !S.menu || typeof m.getBoundingClientRect !== 'function') return;
      const blk = document.getElementById('ipo-tb-' + S.menu.t), tw = document.getElementById('ipo-tw-' + S.menu.t);
      const th = tw && tw.querySelector ? tw.querySelector('th[data-col="' + S.menu.k + '"]') : null;
      if (!blk || !tw || !th) return;
      const b = blk.getBoundingClientRect(), h = th.getBoundingClientRect();
      const left = Math.max(0, Math.min(h.left - b.left, b.width - m.offsetWidth - 2));
      m.style.left = left + 'px';
      m.style.top = (h.bottom - b.top + 2) + 'px';
    } catch (e) { /* layout not ready */ }
  }

  /* ─────────────────────────── shared markup ─────────────────────────── */
  /* a section: its title, ONE legend line, and "+ How to read" folding the rest */
  function sect(id, title, legend, body, how) {
    const open = !!S.fold[id];
    return `<section class="ipo-sec" id="${id}"><div class="ipo-sh"><h3 class="ipo-h">${E(title)}</h3>${legend ? `<span class="ipo-leg">${legend}</span>` : ''}` +
      (how ? `<button class="ipo-howb" id="ipo-hb-${id}" data-ipo-set="fold:${id}" aria-expanded="${open}">${open ? '− How to read' : '+ How to read'}</button>` : '') + `</div>` +
      (how && open ? `<div class="ipo-how">${how}</div>` : '') + body + `</section>`;
  }
  const ul = items => `<ul class="ipo-ul">${items.map(x => `<li>${x}</li>`).join('')}</ul>`;
  /* one line where a block needs the aftermarket file */
  function building(what) {
    const P = FEEDS.perf;
    if (P.data === undefined || P.loading) return `<div class="ipo-bld">${E(what)} — loading the aftermarket file…</div>`;
    return `<div class="ipo-bld">${E(what)} — aftermarket analytics are building${P.data ? ' (not in this build of ipo_perf.json yet)' : ''}.</div>`;
  }
  const stChip = r => { const m = ST[r.status] || { lab: str(r.status) || 'Unknown', g: '·', cls: 'chip-grey', mean: 'status not in the vocabulary' };
    return `<span class="chip ${m.cls} ipo-stc"${tip((r.status_native ? str(r.status_native) + ' — ' : '') + m.mean)}>${m.g} ${E(m.lab)}</span>`; };
  const secChip = s => `<span class="ipo-sect"${tip('GICS sector (Other until a source or TradingView names one)')}>${E(s)}</span>`;
  const exChip = r => {
    const brd = (typeof r.board === 'string' && r.board && r.board !== 'main') ? r.board : null, cc = ccOf(r);
    return `<span class="ipo-ex"${tip((MNAME[cc] || str(r.market) || 'market') + (brd ? ' · ' + brd + ' board' : ''))}>${E(r.exchange || MSHORT[cc] || 'TBA')}${brd ? ` <i>${E(brd.toUpperCase())}</i>` : ''}</span>`;
  };
  const kindTag = k => k && k !== 'ipo' ? ` <span class="ipo-kind${k === 'second_listing' ? ' ipo-kind-2' : ''}"${tip((KIND[k] || k) + ' — ' + (KIND_TIP[k] || ''))}>${E(KIND[k] || k)}</span>` : '';
  const dealName = r => `<span class="ipo-flag">${flag(ccOf(r))}</span><span class="ipo-nmw"${tip(nameOf(r).length > 28 || nativeOf(r) ? nameOf(r) + (nativeOf(r) ? ' · ' + nativeOf(r) : '') : '')}><b class="ipo-nm">${E(nameOf(r))}</b>` + (r.ticker ? ` <span class="ipo-tk">${E(r.ticker)}</span>` : '') + kindTag(kindLive(r)) +
    (nativeOf(r) ? `<span class="ipo-nat">${E(nativeOf(r))}</span>` : '') + `</span>`;
  function band(r) {
    const c = r.currency;
    if (fin(r.price_lo) && fin(r.price_hi) && r.price_lo !== r.price_hi) return price(r.price_lo, c) + '–' + price(r.price_hi, c);
    if (fin(r.price_hi)) return price(r.price_hi, c);
    if (fin(r.price_lo)) return price(r.price_lo, c);
    return null;
  }
  const hasRange = r => fin(r.price_lo) && fin(r.price_hi) && r.price_lo !== r.price_hi;
  function priceHtml(r) {
    const b = band(r), ip = fin(r.issue_price) ? price(r.issue_price, r.currency) : null;
    if (!b && !ip) return null;
    if (!b) return `<span${tip('issue price — the source published no band')}>${E(ip)}</span>`;
    if (!ip || ip === b) return E(b);
    return `${E(b)} <span class="ipo-arrow">→</span> <b>${E(ip)}</b>`;
  }
  const rangeChip = r => r.range_pos === 'above' ? `<span class="chip chip-green"${tip('priced above the filed range')}>▲ Above</span>`
    : r.range_pos === 'below' ? `<span class="chip chip-red"${tip('priced below the filed range')}>▼ Below</span>`
    : r.range_pos === 'within' && !hasRange(r) ? `<span class="chip chip-grey"${tip('a fixed-price deal — no range to price against')}>· Fixed</span>`
    : r.range_pos === 'within' ? `<span class="chip chip-grey"${tip('priced inside the filed range')}>= Within</span>` : '';
  /* an inline size bar on a log scale: $1M → 3 %, $20B → 100 % */
  function bar(v) {
    if (!fin(v) || v <= 0) return '';
    const w = Math.max(3, Math.min(100, (Math.log10(v) - 6) / (Math.log10(2e10) - 6) * 100));
    return `<span class="ipo-bar" aria-hidden="true"><i style="width:${w.toFixed(1)}%"></i></span>`;
  }
  /* a signed bar: ±100 % fills a half */
  function sbar(v) {
    if (!fin(v)) return '';
    const w = Math.min(Math.abs(v), 1) * 50;
    return `<span class="ipo-sbar" aria-hidden="true"><i class="${v >= 0 ? 'pos' : 'neg'}" style="width:${w.toFixed(1)}%"></i></span>`;
  }
  const retCell = (v, t, o) => fin(v) ? `<span class="${ink(v)}${o && o.unchecked ? ' ipo-unck' : ''}"${tip(t || '')}>${o && o.bar ? sbar(v) : ''}${E(sp(v))}${o && o.unchecked ? '<sup aria-hidden="true">*</sup>' : ''}</span>` : na(o && o.why);
  const moneyCell = (v, why) => fin(v) ? `${bar(v)}<span>${E(usd(v))}</span>` : na(why);
  const SRC_SHORT = { InvestorGain: 'IG', 'TPEx ESB': 'ESB', '38.co.kr': '38', AAStocks: 'AAS' };
  const srcS = s => SRC_SHORT[s] || s;
  const gmpBadge = g => `<span class="ipo-badge"${tip('Grey-market premium — an unofficial dealer quote over the band top, from ' + (str(g.source) || 'the tracker') + ' at ' + stamp(g.asof) + '. Indicative only; a direction signal, never a forecast of the level.')}>GMP · ${E(str(g.source) || 'tracker')} · ${E(stamp(g.asof))}</span>`;
  const preBadge = p => `<span class="ipo-badge"${tip('pre-listing price on ' + (str(p.source) || 'a pre-listing market') + (p.source === 'TPEx ESB' ? ' — Taiwan\'s regulated Emerging Stock Board (official)' : ' — a tracker\'s OTC quote, unofficial'))}>pre-list · ${E(str(p.source) || 'source n/a')} · ${E(stamp(p.asof))}</span>`;
  const subHtml = r => { const s = subOf(r); return s ? `<span class="ipo-dv"${tip(s.t)}>${E(mult(s.v))} <i>${E(s.w)}</i></span>` : (ccOf(r) === 'US' ? `<span class="muted"${tip('US books are not published; demand shows as priced vs range and the first day')}>n/p</span>` : na('no demand figure from this market\'s source yet')); };
  function gmpHtml(r) {
    const g = gmpOf(r);
    if (g) return `<span class="${ink(g.v)} ipo-dv"${tip(g.w + ' ' + sp(g.v) + ' · ' + g.src + ' · ' + stamp(g.at) + (g.w === 'GMP' ? ' — an unofficial grey-market quote over the band top' : ' — the pre-listing price against the offer'))}>${glyph(g.v)}${E(sp(g.v))}</span> <span class="ipo-badge ipo-badge-s"${tip((g.w === 'GMP' ? 'Grey-market premium, unofficial' : 'Pre-listing price') + ' — source ' + g.src + ', quoted ' + stamp(g.at))}>${E(srcS(g.src))} ${E(stamp(g.at))}</span>`;
    if (r.gmp && r.status !== 'listed') return `<span class="muted"${tip('the tracker lists this issue but prints no grey-market quote — not a zero premium')}>no quote</span>`;
    const p = r.pre_price;
    if (p && fin(p.value)) return `<span class="ipo-dv"${tip('pre-listing price — no offer price yet, so no premium')}>${E(price(p.value, r.currency))}</span> ${preBadge(p)}`;
    return ccOf(r) === 'US' ? `<span class="muted"${tip('no grey market: US IPO shares cannot legally trade before the registration is effective')}>none</span>` : na('no grey-market or pre-listing quote for this deal');
  }

  /* ─────────────────────────── the deal card (opens inline under its row) ─────────────────────────── */
  function ladder(r) {
    const d = r.dates || {};
    const steps = (d.open || d.close || d.allot) ? [['open', 'Open'], ['close', 'Close'], ['allot', 'Allot'], ['list', 'List']]
      : [(d.filed || !d.approved) ? ['filed', 'Filed'] : ['approved', 'Approved'], ['priced', 'Price'], ['list', 'List'], ['lockup', 'Lock-up']];
    const nxN = daysTo(nextDate(r));
    let lastKnown = -1;
    steps.forEach(([k], i) => { if (daysTo(d[k]) !== null) lastKnown = i; });
    let nextSeen = false;
    return `<div class="ipo-ladder">` + steps.map(([k, lab], i) => {
      const v = d[k], n = daysTo(v);
      const prec = (r.date_precision === 'week' && n !== null && nxN !== null && n >= nxN) ? 'week' : 'day';
      let cls = 'tba';
      if (n !== null) { if (n + (prec === 'week' ? 6 : 0) < 0) cls = 'done'; else if (!nextSeen) { cls = 'next'; nextSeen = true; } else cls = 'ahead'; }
      const unk = n === null && (i < lastKnown || r.status === 'listed' || r.status === 'withdrawn');
      if (unk) cls = 'unk';
      const t = n !== null ? lab + ' ' + fmtD(v, prec, true) + ' (' + rel(v, prec) + ')' : unk ? lab + ': date not published by the source' : lab + ': to be announced';
      return `<span class="ipo-step ${cls}"${tip(t)}><i class="ipo-dot"></i><em>${lab}</em><small>${n !== null ? E(prec === 'week' ? 'wk of ' + fmtD(v) : fmtD(v)) : unk ? '—' : 'TBA'}</small></span>`;
    }).join('') + `</div>`;
  }
  function subBars(s) {
    const cats = [['qib', 'QIB'], ['nii', 'NII'], ['retail', 'Retail'], ['total', 'Total']].filter(([k]) => fin(s[k]));
    if (!cats.length) return '';
    return `<div class="ipo-sbs"${tip('subscription by category — bids ÷ shares reserved; bars cap at 100×, the number does not (' + (str(s.source) || 'exchange') + ' · ' + stamp(s.asof) + ')')}>` + cats.map(([k, lab]) =>
      `<div class="ipo-sb${k === 'total' ? ' total' : ''}"><i>${lab}</i><span class="ipo-sbt"><span style="width:${Math.max(0, Math.min(s[k], 100)).toFixed(1)}%"></span></span><b>${E(mult(s[k]))}</b></div>`).join('') + `</div>`;
  }
  function demandTile(r) {
    const d = (r.demand && typeof r.demand === 'object') ? r.demand : {}, src = str(d.source) || 'tracker';
    const kv = (k, v, t) => `<div class="ipo-dkv"${tip(t)}><i>${k}</i><b>${v}</b></div>`;
    const g = r.gmp, live = r.status !== 'listed';
    let html = '';
    if (g && gmpQuoted(g)) {
      const spark = (typeof bfSpark === 'function' && Array.isArray(g.trend)) ? bfSpark(g.trend.map(p => p && p.v), { w: 76, h: 20 }) : '';
      html += `<div class="ipo-dhead"><b class="${ink(g.pct)} ipo-dbig">${glyph(g.pct)}${E(price(g.value, r.currency))} · ${E(sp(g.pct / 100))}</b>${gmpBadge(g)}</div>` +
        `<div class="ipo-dsub muted">${fin(g.est_list_price) ? 'est. listing ' + E(price(g.est_list_price, r.currency)) : 'no listing estimate'}` + (spark ? ` <span class="ipo-spark"${tip(g.trend.length + '-day GMP trend (our stored snapshots)')}>${spark}</span>` : '') + `</div>`;
    } else if (g && live && g.quoted !== false && fin(g.value)) {
      html += `<div class="ipo-dhead"><b class="ipo-dbig">${E(price(g.value, r.currency))}</b>${gmpBadge(g)}</div><div class="ipo-dsub muted">no price band yet — no percentage</div>`;
    } else if (g && live) {
      html += `<div class="ipo-dhead"><b class="muted"${tip('the tracker lists this issue but prints no grey-market quote')}>no grey-market quote yet</b>${gmpBadge(g)}</div>`;
    }
    if (r.sub && fin(r.sub.total)) html += subBars(r.sub);
    if (fin(d.oversub_x)) html += kv('Over-sub', E(mult(d.oversub_x)), 'public-tranche over-subscription (' + src + ')');
    if (fin(d.one_lot_success_pct)) html += kv('One-lot success', E(num(d.one_lot_success_pct, 1)) + '%', 'share of one-lot applicants allotted stock (' + src + ')');
    if (fin(d.inst_competition_x)) html += kv('Inst. competition', E(mult(d.inst_competition_x)), 'institutional demand forecast (' + src + ')');
    if (fin(d.public_competition_x)) html += kv('Public competition', E(mult(d.public_competition_x)), 'public subscription competition (' + src + ')');
    if (fin(d.lockup_commit_pct)) html += kv('Lock-up commit', E(num(d.lockup_commit_pct, 1)) + '%', 'share of institutional allocations with a voluntary lock-up (' + src + ')');
    if (fin(d.lottery_rate_pct)) html += kv('Lottery rate', E(num(d.lottery_rate_pct, 4)) + '%', '中签率 — online lottery hit rate; lower = hotter (' + src + ')');
    const p = r.pre_price;
    if (p && fin(p.prem_pct)) html += `<div class="ipo-dhead"><b class="${ink(p.prem_pct)} ipo-dbig">${glyph(p.prem_pct)}${E(sp(p.prem_pct / 100))}</b>${preBadge(p)}</div>`;
    else if (p && fin(p.value)) html += `<div class="ipo-dhead"><b class="ipo-dbig">${E(price(p.value, r.currency))}</b>${preBadge(p)}</div><div class="ipo-dsub muted">no offer price yet — no premium</div>`;
    if (r.status === 'listed') {
      const s = sinceLive(r), d1 = d1Live(r);
      if (fin(s.v)) html += `<div class="ipo-dhead"><b class="${ink(s.v)} ipo-dbig">${glyph(s.v)}${E(sp(s.v))}</b><span class="ipo-badge">since offer · TradingView · ${s.ok ? 'split-checked' : 'not split-checked'}</span></div>` +
        `<div class="ipo-dsub muted">day 1 ${fin(d1) ? `<span class="${ink(d1)}">${E(sp(d1))}</span>` : '—'}` + (fin(openRet(r)) ? ` · open ${E(sp(openRet(r)))}` : '') + `</div>`;
      else html += `<div class="ipo-dsub muted">Listed ${E(fmtD(listDay(r)))} — no TradingView price for this listing yet.</div>`;
    }
    if (!html) html = ccOf(r) === 'US' ? `<div class="ipo-dsub muted">No grey market in the US — demand shows as priced vs range and the first day.</div>` : `<div class="ipo-dsub muted">No demand figure from this market's source yet.</div>`;
    return `<div class="ipo-dtile">${html}</div>`;
  }
  const toneOf = r => r.status === 'listed' ? (ink(sinceLive(r).v) || 'flat') : r.status === 'open' ? 'info' : (r.status === 'closed' || r.status === 'allotted' || r.status === 'postponed') ? 'warn' : r.status === 'withdrawn' ? 'bear' : 'flat';
  function card(r) {
    const links = [], u = (r.urls && typeof r.urls === 'object') ? r.urls : {};
    if (safeUrl(u.official)) links.push(`<a href="${E(safeUrl(u.official))}" target="_blank" rel="noopener noreferrer">Official ↗</a>`);
    if (safeUrl(u.tracker)) links.push(`<a href="${E(safeUrl(u.tracker))}" target="_blank" rel="noopener noreferrer">Tracker ↗</a>`);
    if (r.tv_symbol && r.status === 'listed') links.push(`<a href="${E(tvHref(str(r.tv_symbol)))}" target="_blank" rel="noopener noreferrer">TradingView ↗</a>`);
    const px = priceHtml(r), rc = r.range_pos && hasRange(r) && fin(r.issue_price) ? ' ' + rangeChip(r) : '';
    const lot = fin(r.lot_size) ? `${E(num(r.lot_size, 0))} sh` + (fin(r.lot_cost_lc) ? ` · ${E(price(r.lot_cost_lc, r.currency))}` : '') : null;
    const kv = (k, v) => `<div class="ipo-kv"><i>${k}</i><b>${v}</b></div>`;
    const lm = Array.isArray(r.lead_managers) ? r.lead_managers.map(str).filter(Boolean) : [];
    return `<div class="ipo-card ipo-tone-${toneOf(r)}" id="ipo-card-${E(r.id)}">` +
      `<div class="ipo-card-a"><div class="ipo-crow">${stChip(r)}${exChip(r)}${secChip(secOf(r))}${kindTag(kindLive(r))}</div>` +
      `<div class="ipo-kvs">${kv('Price', (px || na('no band or offer price published yet')) + rc)}` +
      kv('Size', (fin(r.deal_size_usd) ? E(usd(r.deal_size_usd)) : na('no shares or price yet')) + (fin(r.deal_size_lc) && r.currency !== 'USD' ? ` <span class="muted">· ${E(lcSize(r.deal_size_lc, r.currency))}</span>` : '') + (fin(r.fresh_pct) ? ` <span class="muted"${tip('share of the deal that is new money to the company; the rest is selling holders')}>· ${E(num(r.fresh_pct, 0))}% fresh</span>` : '')) +
      (fin(r.mcap_usd) ? kv('Value at IPO', `<span${tip('issue price × shares outstanding after the deal, as the source gives it')}>${E(usd(r.mcap_usd))}</span>`) : '') +
      (lot ? kv('Lot', `<span${tip('minimum application at the top of the band')}>${lot}</span>`) : '') +
      (lm.length ? kv('Managers', `<span${tip(lm.join(', '))}>${E(lm.slice(0, 3).join(', '))}${lm.length > 3 ? ` <span class="muted">+${lm.length - 3}</span>` : ''}</span>`) : '') + `</div></div>` +
      `<div class="ipo-card-b">${ladder(r)}${links.length ? `<div class="ipo-cfoot">${links.join('')}</div>` : ''}</div>` +
      `<div class="ipo-card-c">${demandTile(r)}</div></div>`;
  }

  /* ─────────────────────────── NOW ─────────────────────────── */
  const CALC = [['l7', 'Listed · last 7 d'], ['this', 'This week'], ['next', 'Next week'], ['later', 'Later · ≤ 30 d']];
  /* a deal sits in the week of its NEXT event (open, close, allotment, pricing, listing); a debut of the last 7 days in its own column */
  function calCol(r, W) {
    const s = r.status;
    if (s === 'listed') { const t = parseD(listDay(r)); return t !== null && t <= W.t && t >= W.l7 ? 'l7' : null; }
    if (!LIVE.includes(s)) return null;
    const active = s !== 'approved';                       // open, closed, allotted: in its process this week whatever the date says
    if (r.date_precision === 'tbd') return active ? 'this' : null;
    const t = parseD(nextDate(r));
    if (t === null || t < W.mon) return active ? 'this' : null;
    if (t <= W.sun) return 'this';
    if (t <= W.nsun) return 'next';
    return t <= W.end ? 'later' : null;
  }
  function colSpan(c, W) {
    return c === 'l7' ? spanTxt(W.l7, W.t) : c === 'this' ? spanTxt(W.mon, W.sun) : c === 'next' ? spanTxt(W.nmon, W.nsun) : 'to ' + fmtD(iso(W.end));
  }
  function calendar(R, W) {
    const B = new Map(), all = { l7: [], this: [], next: [], later: [] };
    for (const r of R) {
      const c = calCol(r, W);
      if (!c) continue;
      const cc = ccOf(r);
      if (!B.has(cc)) B.set(cc, { l7: [], this: [], next: [], later: [] });
      B.get(cc)[c].push(r); all[c].push(r);
    }
    return { B, all };
  }
  /* the deal's position in its own process, for the cell's stage mix */
  function stageWord(r) {
    if (r.status === 'listed') return 'listed';
    if (r.status === 'open') return 'open';
    const w = str(nextEv(r).what);
    return w === 'open' ? 'opens' : w === 'close' ? 'closes' : w === 'allot' ? 'allot' : w === 'list' ? 'lists' : w === 'price' ? 'prices' : r.status;
  }
  function stageMix(rs) {
    const m = new Map();
    for (const r of rs) { const w = stageWord(r); m.set(w, (m.get(w) || 0) + 1); }
    return [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 3).map(([w, n]) => n + ' ' + w).join(' · ');
  }
  /* one demand hint per cell, in the market's own word */
  function hintOf(rs, cc, col) {
    if (col === 'l7') { const v = rs.map(d1Live).filter(fin); return v.length ? { txt: 'day 1 ' + sp(median(v)), tip: 'median day-1 move of ' + plural(v.length, 'debut') + ' (first close ÷ offer − 1)', v: median(v) } : null; }
    if (cc === 'IN') {
      const g = rs.filter(r => gmpQuoted(r.gmp)).map(r => r.gmp.pct / 100), s = rs.map(r => r.sub && fin(r.sub.total) ? r.sub.total : null).filter(fin);
      if (!g.length && !s.length) return null;
      return { txt: (g.length ? 'GMP ' + sp(median(g)) : '') + (g.length && s.length ? ' · ' : '') + (s.length ? mult(median(s)) : ''), tip: (g.length ? 'median grey-market premium of ' + plural(g.length, 'quoted issue') + ' (unofficial)' : '') + (s.length ? (g.length ? '; ' : '') + 'median subscription × of ' + plural(s.length, 'issue') : ''), v: g.length ? median(g) : null };
    }
    if (cc === 'HK') { const v = rs.map(r => r.demand && fin(r.demand.oversub_x) ? r.demand.oversub_x : null).filter(fin); return v.length ? { txt: mult(median(v)) + ' public', tip: 'median public-tranche over-subscription of ' + plural(v.length, 'deal') } : null; }
    if (cc === 'KR') { const v = rs.map(r => r.demand && fin(r.demand.inst_competition_x) ? r.demand.inst_competition_x : null).filter(fin); return v.length ? { txt: mult(median(v)) + ' inst', tip: 'median institutional demand-forecast competition ratio of ' + plural(v.length, 'deal') } : null; }
    if (cc === 'CN') { const v = rs.map(r => r.demand && fin(r.demand.lottery_rate_pct) ? r.demand.lottery_rate_pct : null).filter(fin); return v.length ? { txt: 'lottery ' + num(median(v), 3) + '%', tip: 'median online lottery hit rate — the lower, the hotter' } : null; }
    if (cc === 'TW') { const v = rs.map(r => r.pre_price && fin(r.pre_price.prem_pct) ? r.pre_price.prem_pct / 100 : null).filter(fin); return v.length ? { txt: 'ESB ' + sp(median(v)), tip: 'median Emerging Stock Board premium over the underwriting price', v: median(v) } : null; }
    if (cc === 'US') {
      const k = { above: 0, within: 0, below: 0 };
      for (const r of rs) if (k[r.range_pos] !== undefined && hasRange(r) && fin(r.issue_price)) k[r.range_pos]++;
      const n = k.above + k.within + k.below;
      return n ? { txt: k.above + '▲ ' + k.within + '= ' + k.below + '▼', tip: 'priced vs the filed range: ' + k.above + ' above, ' + k.within + ' within, ' + k.below + ' below' } : null;
    }
    return null;
  }
  /* the window read per market: the aftermarket file's state and reasons, else the three numbers from the history */
  let WINC = { key: '', v: null };
  function windows() {
    const H = hist(), key = J.key + '.' + today();
    if (WINC.key === key) return WINC.v;
    const W = perfPart('window'), t = today(), out = {};
    const by = new Map(CCS.map(cc => [cc, []]));
    for (const j of H.rows) if (j.inst && by.has(j.cc)) by.get(j.cc).push(j);
    const m0 = new Date(t).getUTCFullYear() * 12 + new Date(t).getUTCMonth();
    for (const cc of CCS) {
      const rs = by.get(cc), age = j => (t - parseD(j.list)) / DAY;
      const r90 = rs.filter(j => age(j) >= 0 && age(j) < 90), r3y = rs.filter(j => age(j) >= 0 && age(j) < 1095), r6 = rs.filter(j => age(j) >= 0 && age(j) < 182);
      const avg = r3y.length * 90 / 1095, s6 = r6.filter(j => fin(j.since));
      const spark = new Array(24).fill(0);
      for (const j of rs) { const d = new Date(parseD(j.list)), k = m0 - (d.getUTCFullYear() * 12 + d.getUTCMonth()); if (k >= 0 && k < 24 && fin(j.deal)) spark[23 - k] += j.deal; }
      const w = W ? (W[cc] || W[MNAME[cc]] || W[cc.toLowerCase()]) : null, ok = w && typeof w === 'object';
      const share = v => !fin(v) ? null : v > 1.0001 ? v / 100 : v;
      out[cc] = {
        state: ok && typeof w.state === 'string' ? (w.state.charAt(0).toUpperCase() + w.state.slice(1).toLowerCase()) : null,
        reasons: ok && Array.isArray(w.reasons) ? w.reasons.map(str).filter(Boolean) : [],
        pace: ok && fin(w.pace_x) ? w.pace_x : (H.rows.length && avg > 0 ? r90.length / avg : null),
        d1: ok && fin(w.med_d1_90d) ? w.med_d1_90d : median(r90.map(j => j.d1)),
        above: ok && fin(w.pct_above_6m) ? share(w.pct_above_6m) : (s6.length ? s6.filter(j => j.since > 0).length / s6.length : null),
        rel: ok && fin(w.basket_rel_6m) ? w.basket_rel_6m : null,
        n90: r90.length, n6: s6.length, spark, src: ok ? 'perf' : H.rows.length ? 'hist' : '',
      };
    }
    WINC = { key, v: out };
    return out;
  }
  const WSTATE = { Hot: 'ipo-ws-hot', Open: 'ipo-ws-open', Selective: 'ipo-ws-sel', Shut: 'ipo-ws-shut' };
  function windowStrip() {
    const Wn = windows(), loading = FEEDS.hist.data === undefined || FEEDS.perf.data === undefined;
    const tiles = CCS.map(cc => {
      const w = Wn[cc], sel = S.market === cc, mx = Math.max(...w.spark, 1);
      const st = w.state ? `<b class="ipo-ws ${WSTATE[w.state] || 'ipo-ws-sel'}"${tip(w.state + ' — ' + (w.reasons.length ? w.reasons.join('; ') : 'from the market\'s own 3-year percentiles') + '. Descriptive, not a forecast.')}>${E(w.state)}</b>`
        : `<b class="ipo-ws ipo-ws-na"${tip('window states come from the aftermarket file (the market\'s own 3-year percentiles); it is ' + (loading ? 'loading' : 'still building') + ' — the three numbers are read from the history meanwhile')}>${loading ? '…' : '—'}</b>`;
      const n = (v, lab, t) => `<span class="ipo-wn"${tip(t)}><b class="${lab === 'day 1' ? ink(v) : ''}">${v === null || v === undefined || (typeof v === 'number' && !fin(v)) ? '—' : lab === 'pace' ? E(mult(v)) : lab === 'day 1' ? E(sp(v)) : E(pc(v))}</b><i>${lab}</i></span>`;
      const sp24 = `<span class="ipo-wsp" role="img" aria-label="${E(MNAME[cc] + ': money raised per month, last 24 months')}"${tip('$ raised per month, last 24 months (institutional): latest ' + usd(w.spark[23]) + ', peak ' + usd(mx > 1 ? mx : null))}>` +
        w.spark.map(v => `<i style="height:${v > 0 ? Math.max(4, v / mx * 100).toFixed(0) : 0}%"></i>`).join('') + `</span>`;
      return `<button class="ipo-wt${sel ? ' on' : ''}" data-ipo-set="m:${cc};tog" aria-pressed="${sel}"${tip(sel ? 'showing ' + MNAME[cc] + ' — click again for every market' : 'click to show ' + MNAME[cc] + ' on every page')}>` +
        `<span class="ipo-wt-h"><span class="ipo-flag">${flag(cc)}</span>${E(MSHORT[cc])}${st}</span>` +
        `<span class="ipo-wt-n">${n(w.pace, 'pace', 'deals listed in the last 90 days ÷ the market\'s own 3-year average per 90 days (' + plural(w.n90, 'listing') + ' in 90 d, institutional)')}` +
        n(w.d1, 'day 1', 'median day-1 move of the last 90 days\' institutional IPOs (first close ÷ offer − 1)') +
        n(w.above, 'above', 'share of the last 6 months\' institutional IPOs trading above their offer now (' + plural(w.n6, 'priced listing') + ')') + `</span>` +
        `<span class="ipo-wr"${tip(w.reasons.length ? w.reasons.join(' · ') : 'the reasons arrive with the aftermarket file')}>${w.reasons[0] ? E(w.reasons[0]) : '&nbsp;'}</span>${sp24}</button>`;
    }).join('');
    return `<div class="ipo-win" id="ipo-win" role="group" aria-label="Window per market">${tiles}</div>`;
  }
  function verdictNow(R, CAL, W) {
    const wk = CAL.all.this, wkUsd = sum(wk.map(r => posOr(r.deal_size_usd))), sized = wk.filter(r => posOr(r.deal_size_usd)).length;
    const big = wk.filter(r => posOr(r.deal_size_usd)).sort((a, b) => b.deal_size_usd - a.deal_size_usd)[0];
    const Wn = windows(), ccs = S.market === 'ALL' ? CCS : [S.market];
    /* one sentence: markets grouped by window state (each name carries its strongest reason as a tip; the tiles print it) */
    const byState = new Map();
    for (const cc of ccs) { const w = Wn[cc]; if (!w.state) continue; if (!byState.has(w.state)) byState.set(w.state, []); byState.get(w.state).push(cc); }
    const ORDER = ['Hot', 'Open', 'Selective', 'Shut'], rankSt = x => ORDER.includes(x) ? ORDER.indexOf(x) : 9;
    const winTxt = [...byState.keys()].sort((a, b) => rankSt(a) - rankSt(b)).map(st => `<span class="${WSTATE[st] || ''} ipo-wsw">${E(st)}</span> ` +
      byState.get(st).map(cc => `<b${tip(MNAME[cc] + ': ' + (Wn[cc].reasons[0] || st))}>${E(MSHORT[cc])}</b>` + (ccs.length === 1 && Wn[cc].reasons[0] ? ` <span class="muted">(${E(Wn[cc].reasons[0])})</span>` : '')).join(', '));
    const nb = ev => { const e = nextEv(ev); return (EV[e.what] || 'Next event').toLowerCase() + ' ' + fmtD(e.date, ev.date_precision, true); };
    const where = S.market !== 'ALL' && !winTxt.length ? MNAME[S.market] + ': ' : '';
    const week = wk.length ? `this week ${plural(wk.length, 'deal')}` + (sized ? ` raise <b>${E(usd(wkUsd))}</b>` + (sized < wk.length ? ` <span class="muted">(${sized} sized)</span>` : '') : '') +
      (big ? `; biggest <b>${E(nameOf(big))}</b> ${E(usd(big.deal_size_usd))} ${E(nb(big))}` : '') : 'no deal has an event this week';
    const l7 = CAL.all.l7, d1 = median(l7.map(d1Live));
    const deb = l7.length ? `; last 7 days ${plural(l7.length, 'debut')}` + (fin(d1) ? `, median day 1 <span class="${ink(d1)}">${E(sp(d1))}</span>` : '') : '';
    const winPart = winTxt.length ? winTxt.join(' · ') + ' — ' : (FEEDS.perf.data === undefined ? '' : `<span class="muted">window states are building</span> — `);
    const head = `${E(where)}${winPart}${week}${deb}.`;
    const tone = (() => { const st = ccs.map(cc => Wn[cc].state).filter(Boolean); if (!st.length) return 'info'; const hot = st.filter(s => s === 'Hot' || s === 'Open').length, shut = st.filter(s => s === 'Shut').length; return hot > shut ? 'bull' : shut > hot ? 'bear' : 'warn'; })();
    const v = typeof bfVerdict === 'function' ? bfVerdict(tone, head, '') : `<div class="bf-verdict bf-t-${tone}"><div class="bf-vh">${head}</div></div>`;
    return `<div class="ipo-verdict" id="ipo-verdict">${v}</div>`;
  }
  function calSel() {
    const [m0, c0] = String(S.cal).split('.');
    const c = CALC.some(x => x[0] === c0) ? c0 : 'this';
    const m = S.market !== 'ALL' ? S.market : (m0 === 'ALL' || CCS.includes(m0) || m0 === 'OT' ? m0 : 'ALL');
    return [m, c];
  }
  const WASH = (v, max) => v > 0 && max > 0 ? Math.max(1, Math.min(5, Math.ceil(Math.sqrt(v / max) * 5))) : 0;
  function calMatrix(CAL, W) {
    const [sm, sc] = calSel();
    const mk = CCS.concat(['OT']).filter(cc => CAL.B.has(cc) && (S.market === 'ALL' || cc === S.market));
    let max = 0;
    for (const cc of mk) for (const [c] of CALC) max = Math.max(max, sum(CAL.B.get(cc)[c].map(r => posOr(r.deal_size_usd))));
    const cell = (cc, c, rs) => {
      const sel = sm === cc && sc === c, n = rs.length;
      const lab = (cc === 'ALL' ? 'every market' : (MNAME[cc] || 'Other')) + ' · ' + CALC.find(x => x[0] === c)[1] + ' (' + colSpan(c, W) + ')';
      if (!n) return `<td class="ipo-cc ipo-cc0${sel ? ' sel' : ''}" data-ipo-cell="${cc}.${c}" tabindex="0"${tip(lab + ': no deal')}><span class="muted">·</span></td>`;
      const u = sum(rs.map(r => posOr(r.deal_size_usd))), sized = rs.filter(r => posOr(r.deal_size_usd)).length, h = hintOf(rs, cc, c);
      const w = cc === 'ALL' ? 0 : WASH(u, max);
      return `<td class="ipo-cc ipo-w${w}${cc === 'ALL' ? ' ipo-cc-all' : ''}${sel ? ' sel' : ''}" data-ipo-cell="${cc}.${c}" tabindex="0" aria-pressed="${sel}"${tip(lab + ': ' + plural(n, 'deal') + (sized ? ', Σ ' + usd(u) + (sized < n ? ' over the ' + sized + ' with a size' : '') : ', none with a published size') + ' — click to list them below')}>` +
        `<span class="ipo-cc-1"><b>${num(n, 0)}</b><span class="ipo-cc-u">${sized ? E(usd(u)) : '<span class="muted">size n/a</span>'}</span></span>` +
        `<span class="ipo-cc-2">${E(stageMix(rs))}</span>` + (h ? `<span class="ipo-cc-3${h.v !== undefined ? ' ' + ink(h.v) : ''}"${tip(h.tip)}>${E(h.txt)}</span>` : '') + `</td>`;
    };
    const head = `<tr><th class="ipo-cal-c">Market</th>` + CALC.map(([c, lab]) => `<th${tip(c === 'l7' ? 'listed in the last 7 days' : c === 'later' ? 'next event after next week, within 30 days' : 'the deal\'s next event (open, close, allotment, pricing or listing) falls in this week, Monday to Sunday')}>${E(lab)}<small>${E(colSpan(c, W))}</small></th>`).join('') + `</tr>`;
    const rowsH = mk.map(cc => `<tr${sm === cc ? ' class="ipo-cal-on"' : ''}><th class="ipo-cal-r"><span class="ipo-flag">${flag(cc)}</span>${E(MNAME[cc] || 'Other')}</th>` + CALC.map(([c]) => cell(cc, c, CAL.B.get(cc)[c])).join('') + `</tr>`).join('');
    const tot = S.market === 'ALL' && mk.length > 1 ? `<tr class="ipo-cal-tot"><th class="ipo-cal-r">All markets</th>` + CALC.map(([c]) => cell('ALL', c, CAL.all[c])).join('') + `</tr>` : '';
    const body = mk.length ? `<div class="ipo-twrap ipo-calw"><table class="ipo-cal" id="ipo-cal"><thead>${head}</thead><tbody>${rowsH}${tot}</tbody></table></div>`
      : `<div class="bf-empty">No deal opens, closes, allots, prices or lists in the next 30 days${S.market !== 'ALL' ? ' in ' + E(MNAME[S.market]) : ''}${S.scope === 'inst' ? ' at institutional scope — try All listings' : ''}.</div>`;
    const how = ul(['A deal sits in the week of its <b>next</b> event: books opening or closing, allotment, pricing or listing. Books already open count this week whatever the source\'s date says.',
      'Each cell: deal count and Σ deal size, the stage mix (“3 open · 2 lists”) and one demand hint in the market\'s own word — India the median grey-market premium (unofficial) and subscription ×, Hong Kong the public-tranche over-subscription, Korea the institutional competition ratio, the US how many priced above / within / below the range, Taiwan the Emerging-board premium, China the lottery rate.',
      'The wash deepens with Σ $ (square-root steps). Click a cell to list its deals under the matrix; click a deal for its card.']);
    return sect('ipo-calm', 'Calendar', 'markets × weeks · count · Σ $ · stage mix · demand hint · click a cell', body, how);
  }
  function evHtml(r, glyphOn) {
    const m = ST[r.status], g = glyphOn && m ? `<span class="ipo-stg ipo-stg-${E(r.status)}"${tip(m.lab + (r.status_native ? ' (' + str(r.status_native) + ')' : '') + ' — ' + m.mean)}>${m.g}</span>` : '';
    if (r.status === 'listed') return `${g}<b>Listed</b> <span class="ipo-nw">${E(fmtD(listDay(r), 'day', true))}</span>`;
    const e = nextEv(r);
    return `${g}<b>${E(EV[e.what] || str(e.what) || 'Event')}</b> <span class="ipo-nw">${E(fmtD(e.date, r.date_precision, true))}</span> <span class="muted ipo-nw">${E(rel(e.date, r.date_precision))}</span>`;
  }
  function keyDates(r) {
    const d = r.dates || {}, out = [];
    if (d.open || d.close) out.push((d.open ? fmtD(d.open) : '?') + '–' + (d.close ? fmtD(d.close) : '?'));
    if (d.priced && !d.open) out.push('price ' + fmtD(d.priced, r.date_precision));
    if (d.list) out.push('list ' + fmtD(d.list, d.open ? 'day' : r.date_precision));
    return out.length ? `<span class="ipo-nw"${tip('books open–close · pricing · listing, as the source gives them')}>${E(out.join(' → '))}</span>` : na('no dates published yet');
  }
  const PRE_USD = [['≥ $100M', { lo: 1e8 }], ['≥ $500M', { lo: 5e8 }], ['≥ $1B', { lo: 1e9 }]];
  const PRE_VAL = [['≥ $1B', { lo: 1e9 }], ['≥ $10B', { lo: 1e10 }]];
  const PRE_RET = [['above offer', { lo: 0 }], ['below offer', { hi: 0 }], ['below −50%', { hi: -0.5 }], ['doubled', { lo: 1 }]];
  const PRE_X = [['≥ 10×', { lo: 10 }], ['≥ 100×', { lo: 100 }]];
  const colDeal = { k: 'deal', lab: 'Deal', t: 'text', id: true, d0: 'asc', get: nameOf, html: dealName, tip: 'the company — English name first where a source gives one' };
  const colMkt = { k: 'mkt', lab: 'Market', t: 'text', get: r => MSHORT[ccOf(r)] || 'Other', fv: r => mktFv(ccOf(r), r.exchange, r.board), fg: MKT_FG, html: exChip, tip: 'market, exchange and board' };
  function calDrill(CAL, W) {
    const [m, c] = calSel(), rs = m === 'ALL' ? CAL.all[c] : (CAL.B.get(m) || {})[c] || [];
    const u = sum(rs.map(r => posOr(r.deal_size_usd)));
    const cols = [colDeal, colMkt,
      { k: 'when', lab: 'Next event', t: 'date', get: r => r.status === 'listed' ? listDay(r) : (nextDate(r) || ''), html: r => evHtml(r, true), tip: 'the stage (● open · ◐ closed · ◑ allotted · ◇ approved · ✔ listed) and the next event with its date; a week-precision date reads “wk of”' },
      { k: 'usd', lab: 'Size', t: 'num', u: 'usd', cls: 'num', pre: PRE_USD, get: r => posOr(r.deal_size_usd), html: r => moneyCell(posOr(r.deal_size_usd), 'no shares or price yet'), tip: 'deal size in USD (band midpoint until priced)' },
      { k: 'px', lab: 'Band → price', t: 'num', u: 'px', cls: 'num', get: r => fin(r.issue_price) ? r.issue_price : fin(r.price_hi) ? r.price_hi : null, html: r => priceHtml(r) || na('no band or price filed yet'), tip: 'the price band, and the final offer price once set, in the listing currency' },
      { k: 'dates', lab: 'Key dates', t: 'date', get: r => str((r.dates || {}).open || listDay(r)), html: keyDates, tip: 'books open–close → listing' },
      { k: 'sub', lab: 'Demand ×', t: 'num', u: 'x', cls: 'num', pre: PRE_X, get: r => { const s = subOf(r); return s ? s.v : null; }, html: subHtml, tip: 'subscription × (India), public over-subscription (HK), institutional competition (Korea) — bids ÷ shares on offer' },
      { k: 'gmp', lab: 'GMP / pre-list', t: 'num', u: 'pct', cls: 'num', pre: [['premium', { lo: 0.0001 }], ['≥ +20%', { lo: 0.2 }], ['discount', { hi: -0.0001 }]], get: r => { const g = gmpOf(r); return g ? g.v : null; }, html: gmpHtml, tip: 'India grey-market premium over the band top (unofficial, with source and time), or the Taiwan / Korea pre-listing premium' },
      { k: 'val', lab: 'Value at IPO', t: 'num', u: 'usd', cls: 'num', pre: PRE_VAL, get: r => posOr(r.mcap_usd), html: r => fin(r.mcap_usd) ? E(usd(r.mcap_usd)) : na('no share count after the deal from the source'), tip: 'offer price × shares outstanding after the deal, as the source gives it' },
    ];
    if (c === 'l7') cols.push({ k: 'd1', lab: 'Day 1', t: 'num', u: 'pct', cls: 'num', pre: PRE_RET, get: d1Live, html: r => retCell(d1Live(r), 'first close ÷ offer − 1', { why: 'no day-1 close captured yet' }), tip: 'first close ÷ offer − 1' },
      { k: 'since', lab: 'Since offer', t: 'num', u: 'pct', cls: 'num', pre: PRE_RET, get: r => sinceLive(r).v, html: r => { const s = sinceLive(r); return retCell(s.v, 'last close vs the offer' + (s.ok ? ', split-checked' : ' — not split-checked yet'), { unchecked: !s.ok, why: 'no TradingView price yet' }); }, tip: 'last close ÷ offer − 1' });
    const t = dtable({ id: 'cal', cols, rows: rs, key: r => str(r.id), after: card, unit: 'deals', limit: 25,
      sort: { k: 'when', dir: 'asc' }, tie: (a, b) => (b.deal_size_usd || 0) - (a.deal_size_usd || 0) || nameOf(a).localeCompare(nameOf(b)),
      empty: 'No deal in this cell.' });
    const lab = (m === 'ALL' ? 'All markets' : (MNAME[m] || 'Other')) + ' · ' + CALC.find(x => x[0] === c)[1] + ' (' + colSpan(c, W) + ')';
    const back = (m !== 'ALL' && S.market === 'ALL') || c !== 'this' ? `<button class="ipo-chip ipo-reset" data-ipo-set="cal:${S.market === 'ALL' ? 'ALL' : S.market}.this"${tip('back to this week')}>✕ This week</button>` : '';
    const legend = `${E(lab)} · ${plural(rs.length, 'deal')}${u ? ' · Σ ' + E(usd(u)) : ''} · click a deal for its card ${back}`;
    return sect('ipo-drill', 'Deals in the cell', legend, t, ul(['One row per deal, ≈30 px; the card (terms, dates ladder, demand with its source and time) opens under the row you click — one at a time.',
      'Every header has a ▾: sort, a min/max range with presets for numbers, a pick-list for text. Filters show as pills above the table and travel in the address.']));
  }
  function debuts(R) {
    const rows = R.filter(r => r.status === 'listed' && (n => n !== null && n <= 0 && n >= -30)(daysTo(listDay(r))));
    const gain = r => { const o = openRet(r); return fin(o) ? o : d1Live(r); };
    const vsg = r => { const g = gmpQuoted(r.gmp) ? r.gmp.pct / 100 : null, x = gain(r); return fin(g) && fin(x) ? x - g : null; };
    const cols = [colDeal, colMkt,
      { k: 'list', lab: 'Listed', t: 'date', get: listDay, html: r => `<span class="ipo-nw">${E(fmtD(listDay(r)))}</span> <span class="muted ipo-nw">${E(rel(listDay(r)))}</span>`, tip: 'the listing day' },
      { k: 'usd', lab: 'Raised', t: 'num', u: 'usd', cls: 'num', pre: PRE_USD, get: r => posOr(r.deal_size_usd), html: r => moneyCell(posOr(r.deal_size_usd), 'no deal size from the source'), tip: 'deal size in USD' },
      { k: 'sub', lab: 'Demand ×', t: 'num', u: 'x', cls: 'num', pre: PRE_X, get: r => { const s = subOf(r); return s ? s.v : null; }, html: subHtml, tip: 'final subscription × / over-subscription / competition ratio' },
      { k: 'gmp', lab: 'GMP at listing', t: 'num', u: 'pct', cls: 'num', get: r => gmpQuoted(r.gmp) ? r.gmp.pct / 100 : null, html: r => gmpQuoted(r.gmp) ? gmpHtml(r) : (ccOf(r) === 'IN' ? na('no grey-market quote was captured for this issue') : '<span class="muted">·</span>'), tip: 'India: the last grey-market premium before listing (unofficial, with source and time)' },
      { k: 'd1', lab: 'Day 1', t: 'num', u: 'pct', cls: 'num', pre: PRE_RET, get: d1Live, html: r => retCell(d1Live(r), 'first close ÷ offer − 1', { why: 'no day-1 close captured yet' }), tip: 'first close ÷ offer − 1' },
      { k: 'since', lab: 'Since offer', t: 'num', u: 'pct', cls: 'num', pre: PRE_RET, get: r => sinceLive(r).v, html: r => { const s = sinceLive(r); return retCell(s.v, 'TradingView last vs the offer' + (s.ok ? ', split-checked' : ' — not split-checked yet'), { bar: true, unchecked: !s.ok, why: r.tv_symbol ? 'no TradingView price yet' : 'no TradingView symbol for this listing' }); }, tip: 'last close ÷ offer − 1 (split- and bonus-corrected once the aftermarket file lands; * = not split-checked)' },
      { k: 'vsg', lab: 'vs GMP', t: 'num', u: 'pp', cls: 'num', pre: [['beat the GMP', { lo: 0.0001 }], ['missed it', { hi: -0.0001 }]], get: vsg, html: r => { const v = vsg(r); return fin(v) ? `<span class="${ink(v)}"${tip('listing gain ' + sp(gain(r)) + ' − last GMP ' + sp(r.gmp.pct / 100) + ' = ' + ppt(v) + (v > 0 ? ' — the grey market under-called it' : ' — the grey market over-called it'))}>${E(ppt(v))}</span>` : (ccOf(r) === 'IN' ? na(gmpQuoted(r.gmp) ? 'no listing print to compare the quote with' : 'no grey-market quote to score') : '<span class="muted">·</span>'); }, tip: 'India: listing gain (open, else first close, vs offer) minus the last GMP — did the grey market call it?' },
      { k: 'tv', lab: 'TV', t: 'text', nof: true, get: r => str(r.tv_symbol), html: r => tvA(r.tv_symbol), tip: 'open on TradingView' },
    ];
    const body = dtable({ id: 'deb', cols, rows, key: r => str(r.id), after: card, unit: 'debuts', sort: { k: 'list', dir: 'desc' }, limit: 20,
      tie: (a, b) => (b.deal_size_usd || 0) - (a.deal_size_usd || 0), empty: 'No listing in the last 30 days under the market, scope and search in force.' });
    const d1 = median(rows.map(d1Live)), ab = rows.map(r => sinceLive(r).v).filter(fin);
    const legend = `${plural(rows.length, 'debut')} in 30 days · median day 1 <b class="${ink(d1)}">${E(sp(d1))}</b> · ${ab.length ? E(pc(ab.filter(v => v > 0).length / ab.length)) + ' above offer now' : 'no prices yet'} · prices TradingView`;
    return sect('ipo-debuts', 'Recent debuts', legend, body, ul(['Day 1 = first close ÷ offer − 1. Since offer = last close ÷ offer − 1, split- and bonus-corrected from the aftermarket file; an asterisk marks a figure from the history that is not split-checked yet.',
      '“vs GMP” (India): the listing gain minus the last grey-market premium before listing — positive means the grey market under-called the debut. The GMP is an unofficial dealer quote and always shows its source and time.']));
  }
  function supply(R, L) {
    const sup = Array.isArray(perfD() && perfD().supply) ? perfD().supply.filter(x => x && typeof x === 'object') : null;
    const live = new Map(L.map(r => [str(r.id), r])), t = today();
    let rows;
    if (sup) {
      rows = sup.map(s => {
        const id = str(s.id), j = J.byId.get(id), r = live.get(id);
        if (!j && !r) return null;
        const o = { id, ev: evLabel(s.event), date: str(s.date).slice(0, 10), src: str(s.src), conf: str(s.conf || s.confidence), shares: finOr(s.shares), pct: finOr(s.pct), j, r };
        o.cc = j ? j.cc : ccOf(r); o.inst = j ? j.inst : instLive(r); o.nm = j ? j.nm : nameOf(r); o.tk = j ? j.tk : str(r.ticker); o.tv = j ? j.tv : str(r.tv_symbol);
        o.since = j ? j.since : sinceLive(r).v; o.ok = j ? j.sinceOk : false; o.list = j ? j.list : listDay(r);
        return o;
      }).filter(o => o && parseD(o.date) !== null);
      const w = qWords();
      rows = rows.filter(o => (S.market === 'ALL' || o.cc === S.market) && (S.scope !== 'inst' || o.inst) && (!w.length || w.every(x => (o.j ? hayJ(o.j) : hayLive(o.r)).includes(x))));
    } else {
      rows = R.filter(r => r.dates && parseD(r.dates.lockup) !== null).map(r => ({ id: str(r.id), ev: evLabel('lockup'), date: r.dates.lockup.slice(0, 10), src: 'exact', conf: '', shares: null, cc: ccOf(r), nm: nameOf(r), tk: str(r.ticker), tv: str(r.tv_symbol), since: sinceLive(r).v, ok: sinceLive(r).ok, list: listDay(r), r }));
    }
    rows = rows.filter(o => { const n = Math.round((parseD(o.date) - t) / DAY); o.days = n; return n >= 0 && n <= 60; });
    const cols = [
      { k: 'deal', lab: 'Company', t: 'text', id: true, d0: 'asc', get: o => o.nm, html: o => `<span class="ipo-flag">${flag(o.cc)}</span><span class="ipo-nmw"><b class="ipo-nm">${E(o.nm)}</b>${o.tk ? ` <span class="ipo-tk">${E(o.tk)}</span>` : ''}</span>`, tip: 'the company' },
      { k: 'mkt', lab: 'Market', t: 'text', get: o => MSHORT[o.cc] || 'Other', fv: o => mktFv(o.cc, o.exchange, o.board), fg: MKT_FG, html: o => E(MSHORT[o.cc] || 'Other') },
      { k: 'ev', lab: 'Event', t: 'text', get: o => o.ev, html: o => `<span class="ipo-evw"${tip(evTip(o.ev))}>${E(o.ev)}</span>`, tip: 'lock-up end, anchor unlock (India 50% at 30 d / 50% at 90 d), cornerstone unlock (HK 6 months) or the US quiet period end (Nasdaq)' },
      { k: 'date', lab: 'Date', t: 'date', get: o => o.date, html: o => `<span class="ipo-nw">${E(fmtD(o.date, 'day', true))}</span>`, tip: 'the day the shares unlock (or the quiet period ends)' },
      { k: 'days', lab: 'Days to go', t: 'num', u: 'days', cls: 'num', pre: [['next 7 d', { lo: 0, hi: 7 }], ['next 30 d', { lo: 0, hi: 30 }]], get: o => o.days, html: o => E(num(o.days, 0)) },
      { k: 'list', lab: 'Listed', t: 'date', get: o => o.list, html: o => E(o.list ? fmtD(o.list) : '—') },
      { k: 'since', lab: 'Since offer', t: 'num', u: 'pct', cls: 'num', pre: PRE_RET, get: o => o.since, html: o => retCell(o.since, 'last close vs the offer' + (o.ok ? ', split-checked' : ' — not split-checked yet'), { bar: true, unchecked: !o.ok, why: 'no TradingView price' }), tip: 'how far the holders who unlock are in the money (or under water)' },
      { k: 'shares', lab: 'Unlocking', t: 'num', u: 'int', cls: 'num', get: o => fin(o.shares) ? o.shares : null, html: o => fin(o.shares) ? E(abbr(o.shares, '')) + ' sh' : fin(o.pct) ? `<span${tip(num(o.pct, 0) + '% of that holder class\'s shares unlock on this date')}>${E(num(o.pct, 0))}% of the class</span>` : na('the share count unlocking is not published'), tip: 'shares that become free to sell, or the share of the holder class, when known' },
      { k: 'src', lab: 'Source', t: 'text', get: o => o.src === 'exact' ? 'exact' : 'rule est.', html: o => o.src === 'exact' ? `<span class="chip chip-green"${tip('the exchange or the prospectus gives the date (US: Nasdaq)')}>exact</span>` : `<span class="chip chip-amber"${tip(ruleTip(o.src, o.conf))}>rule est.</span>`, tip: 'exact (Nasdaq / prospectus) or a rule estimate with the rule\'s confidence' },
      { k: 'tv', lab: 'TV', t: 'text', nof: true, get: o => o.tv, html: o => tvA(o.tv) },
    ];
    const body = (sup ? '' : building('Rule-based lock-ups (India anchors, HK cornerstones, China strategic placings) and US quiet periods')) +
      dtable({ id: 'sup', cols, rows, key: o => o.id + '|' + o.ev + '|' + o.date, unit: 'unlocks', sort: { k: 'date', dir: 'asc' }, limit: 20, empty: 'No lock-up expiry or unlock in the next 60 days under the filters in force.', tvRow: o => o.tv || null });
    return sect('ipo-supply', 'Supply calendar', `${plural(rows.length, 'unlock')} in the next 60 days · lock-ups, anchor unlocks, US quiet period ends · exact or rule est.`, body,
      ul(['US dates are exact from Nasdaq: the lock-up expiry, and “Quiet period ends (Nasdaq)” 40 days after pricing (underwriter research usually starts about 25 days after the IPO by market practice; FINRA Rule 2241\'s minimum is 10 days, and emerging-growth companies are exempt).',
        'Elsewhere the market\'s standard rule is applied and marked “rule est.”, its confidence (high / medium / low) in the tip — India anchors 50% at 30 d / 50% at 90 d from allotment, Hong Kong cornerstones and controlling holders 6 months, China pre-IPO holders 12 months, controlling 36 months, offline ≥ 6 months, Korea largest shareholder 6 months, Taiwan insiders 50% at 6 months.',
        '“Since offer” shows how far the unlocking holders sit in the money — a deep gain tends to meet more selling.']));
  }
  function pageNow(env, L) {
    const R = gfilter(nowRows(L), 'live'), W = weeks(), CAL = calendar(R, W);
    return verdictNow(R, CAL, W) + windowStrip() + calMatrix(CAL, W) + calDrill(CAL, W) + debuts(R) + supply(R, L);
  }

  /* ─────────────────────────── PIPELINE ─────────────────────────── */
  const stageP = r => r.status === 'filed' ? 'Filed' : (r.date_precision !== 'tbd' && parseD(nextDate(r)) !== null) ? 'Expected' : 'Approved';
  function pagePipe(env, L) {
    const R = gfilter(L, 'live');
    const P = R.filter(r => r.status === 'filed' || r.status === 'approved');
    const WD = R.filter(r => r.status === 'withdrawn' || r.status === 'postponed');
    const byM = new Map();
    for (const r of P) { const cc = ccOf(r); byM.set(cc, (byM.get(cc) || 0) + 1); }
    const nf = P.filter(r => r.status === 'filed').length, nap = P.length - nf;
    const big = P.filter(r => posOr(r.deal_size_usd)).sort((a, b) => b.deal_size_usd - a.deal_size_usd).slice(0, 3);
    const head = `<b>${plural(P.length, 'deal')} in the pipeline</b>: ${num(nf, 0)} filed, ${num(nap, 0)} approved or expected` +
      (byM.size ? ' (' + [...byM.entries()].sort((a, b) => b[1] - a[1]).map(([cc, n]) => E(MSHORT[cc] || 'Other') + ' ' + n).join(' · ') + ')' : '') +
      (big.length ? '; biggest ' + big.map(r => `<b>${E(nameOf(r))}</b> ${E(usd(r.deal_size_usd))} <span class="muted">(${E(MSHORT[ccOf(r)] || '')}, ${E(stageP(r).toLowerCase())})</span>`).join(', ') : '') +
      (WD.length ? `; ${plural(WD.length, 'deal')} withdrawn or postponed` : '') + '.';
    const v = typeof bfVerdict === 'function' ? bfVerdict('info', head, '') : `<div class="bf-verdict bf-t-info"><div class="bf-vh">${head}</div></div>`;
    const d0 = r => str((r.dates || {}).filed || (r.dates || {}).approved);
    const cols = [colDeal,
      { k: 'stage', lab: 'Stage', t: 'text', get: stageP, html: r => { const s = stageP(r); return `<span class="chip ${s === 'Filed' ? 'chip-grey' : s === 'Expected' ? 'ipo-chip-open' : 'chip-blue'}"${tip(s === 'Filed' ? 'registration filed; no terms or date yet' : s === 'Expected' ? 'approved, with a dated next event' : 'approved; no date yet')}>${E(s)}</span>`; }, tip: 'filed → approved → expected (approved with a date)' },
      { k: 'filed', lab: 'Filed', t: 'date', get: d0, html: r => d0(r) ? `<span class="ipo-nw">${E(fmtD(d0(r)))}</span>` : na('no filing date from the source'), tip: 'the filing (or approval) date' },
      { k: 'when', lab: 'Expected', t: 'date', get: r => r.status === 'approved' && r.date_precision !== 'tbd' ? (nextDate(r) || '') : '', html: r => r.status === 'approved' && r.date_precision !== 'tbd' && nextDate(r) ? evHtml(r) : '<span class="muted">TBA</span>', tip: 'the next dated event, when one is set' },
      { k: 'usd', lab: 'Exp. size', t: 'num', u: 'usd', cls: 'num', pre: PRE_USD, get: r => posOr(r.deal_size_usd), html: r => moneyCell(posOr(r.deal_size_usd), 'no range or share count filed yet'), tip: 'expected deal size in USD (range midpoint × shares)' },
      { k: 'val', lab: 'Value', t: 'num', u: 'usd', cls: 'num', pre: PRE_VAL, get: r => posOr(r.mcap_usd), html: r => fin(r.mcap_usd) ? E(usd(r.mcap_usd)) : na('no post-deal share count filed'), tip: 'expected value at IPO, where the filing gives it' },
      { k: 'sec', lab: 'Sector', t: 'text', get: secOf, html: r => secChip(secOf(r)), tip: 'GICS sector' },
      { k: 'ex', lab: 'Exchange', t: 'text', get: r => str(r.exchange) || '(not named yet)', html: exChip, tip: 'exchange and board' },
      { k: 'doc', lab: 'Doc', t: 'text', nof: true, get: r => '', html: r => { const u = safeUrl((r.urls || {}).official) || safeUrl((r.urls || {}).tracker); return u ? `<a class="ipo-tva" href="${E(u)}" target="_blank" rel="noopener noreferrer"${tip('the filing or the exchange page')}>↗</a>` : na('no document link'); } },
    ];
    const order = CCS.concat(['OT']);
    const table = dtable({ id: 'pipe', cols, rows: P, key: r => str(r.id), after: card, unit: 'deals', sort: { k: 'usd', dir: 'desc' },
      group: ccOf, groupOrder: order, groupLimit: 6, groupHead: (cc, rs) => `<span class="ipo-flag">${flag(cc)}</span>${E(MNAME[cc] || 'Other')} <span class="muted">· ${plural(rs.length, 'deal')}${sum(rs.map(r => posOr(r.deal_size_usd))) ? ' · Σ ' + E(usd(sum(rs.map(r => posOr(r.deal_size_usd))))) : ''}</span>`,
      tie: (a, b) => d0(b).localeCompare(d0(a)), empty: 'No filed or approved deal under the market, scope and search in force.' });
    const wdOpen = !!S.fold.wd;
    const wdWhen = r => { const m = /(\d{4}-\d\d-\d\d)/.exec(str(r.status_native)); return m ? m[1] : ''; };
    const wd = `<section class="ipo-sec" id="ipo-wd"><div class="ipo-sh"><button class="ipo-foldb" id="ipo-hb-wd" data-ipo-set="fold:wd" aria-expanded="${wdOpen}">${wdOpen ? '▾' : '▸'} Withdrawn / postponed <b>${num(WD.length, 0)}</b></button><span class="ipo-leg">a window signal — deals pulled or pushed out</span></div>` +
      (wdOpen ? dtable({ id: 'wd', unit: 'deals', rows: WD, key: r => str(r.id), sort: { k: 'when', dir: 'desc' }, cols: [colDeal, colMkt,
        { k: 'st', lab: 'Status', t: 'text', get: r => (ST[r.status] || {}).lab || str(r.status), html: stChip },
        { k: 'filed', lab: 'Filed', t: 'date', get: d0, html: r => d0(r) ? E(fmtD(d0(r))) : na() },
        { k: 'when', lab: 'When', t: 'date', get: wdWhen, html: r => wdWhen(r) ? E(fmtD(wdWhen(r))) : na('the source gives no date for the withdrawal'), tip: 'the date of the withdrawal or postponement, when the source gives one' },
        { k: 'usd', lab: 'Size', t: 'num', u: 'usd', cls: 'num', get: r => posOr(r.deal_size_usd), html: r => moneyCell(posOr(r.deal_size_usd), 'no size filed') },
        { k: 'doc', lab: 'Doc', t: 'text', nof: true, get: r => '', html: r => { const u = safeUrl((r.urls || {}).official); return u ? `<a class="ipo-tva" href="${E(u)}" target="_blank" rel="noopener noreferrer">↗</a>` : na(); } }] }) : '') + `</section>`;
    return `<div class="ipo-verdict" id="ipo-pverdict">${v}</div>` +
      sect('ipo-pipe', 'Filed and approved', 'grouped by market · stage · filing · expected date and size · click a deal for its card', table,
        ul(['Filed = registration filed, no terms yet. Approved = cleared to list (effective / RHP / PHIP / exchange approval). Expected = approved with a dated next event.',
          'Expected size = range midpoint × shares offered; value = the post-deal share count × price where the filing gives it.'])) +
      preIpo(env) + wd;
  }
  const VB = { 'HL-io': 'Hyperliquid, EntropyIO dex — valuation perp, $1 = $1B', 'HL-xyz': 'Hyperliquid, trade.xyz dex — per-share perp',
    PM: 'Polymarket — a prediction market; pays on the first trade', KAL: 'Kalshi — a prediction market; pays on a confirmation' };
  const vb = v => `<span class="chip ${v === 'PM' || v === 'KAL' ? 'chip-grey' : 'chip-blue'} ipo-vb"${tip(VB[v] || str(v) || 'the feed names no venue for this line')}>${E(str(v) || 'n/a')}</span>`;
  function preIpo(env) {
    const w = qWords(), all = arr(env.pre_ipo);
    const list = w.length ? all.filter(c => w.every(x => (str(c.company) + ' ' + str(c.kind)).toLowerCase().includes(x))) : all;
    const t = iso(today());
    const perp = c => { const a = (c.anchor && typeof c.anchor === 'object') ? c.anchor : {}; const v = arr(c.venues).find(x => x.unit === 'val_usd_bn' && fin(x.value)); return { v, a, val: v ? v.value * 1e9 : null, round: fin(a.round_val_usd_bn) && a.round_val_usd_bn > 0 ? a.round_val_usd_bn * 1e9 : null }; };
    const head = c => { const od = arr(c.odds).filter(o => fin(o.prob) && (!o.end || str(o.end) >= t)).sort((a, b) => str(a.end).localeCompare(str(b.end))); return od.find(o => o.venue === 'PM') || od[0] || null; };
    const cols = [
      { k: 'co', lab: 'Company', t: 'text', id: true, d0: 'asc', get: c => str(c.company), html: c => `<b class="ipo-nm">${E(str(c.company) || 'Unnamed')}</b>${c.kind === 'topic' ? ' <span class="muted">a market question</span>' : ''}`, tip: 'the private company (or a market question)' },
      { k: 'round', lab: 'Last round', t: 'num', u: 'usd', cls: 'num', get: c => perp(c).round, html: c => { const p = perp(c); return p.round ? `${E(usd(p.round))}${parseD(p.a.round_date) !== null ? ` <span class="muted">${E(fmtD(p.a.round_date))}</span>` : ''}` : na(c.kind === 'topic' ? 'a market question, not a company' : 'no round anchor'); }, tip: 'the last primary round — the anchor the perp premium is measured against' },
      { k: 'impl', lab: 'Implied (perp)', t: 'num', u: 'usd', cls: 'num', get: c => perp(c).val, html: c => { const p = perp(c); return p.val ? `${vb(p.v.venue)} <b>${E(usd(p.val))}</b>` : na('no valuation perp lists this name'); }, tip: 'market-implied valuation from a pre-IPO perp ($1 = $1B) — a forecast, never a fair value' },
      { k: 'vs', lab: 'vs round', t: 'num', u: 'pct', cls: 'num', get: c => { const p = perp(c); return p.val && p.round ? p.val / p.round - 1 : null; }, html: c => { const p = perp(c); return p.val && p.round ? `<span class="${ink(p.val / p.round - 1)}">${E(sp(p.val / p.round - 1))}</span>` : na(); }, tip: 'implied ÷ last round − 1' },
      { k: 'odds', lab: 'IPO odds', t: 'num', u: 'share', cls: 'num', get: c => { const o = head(c); return o ? o.prob : null; }, html: c => { const o = head(c); return o ? `${vb(o.venue)} <b>${E(prob(o.prob))}</b> <span class="muted">by ${E(fmtD(o.end))}</span>` : na('no open prediction-market line'); }, tip: 'the nearest still-open prediction-market line — Polymarket pays on the first trade, Kalshi on a confirmation (never averaged)' },
      { k: 'oi', lab: 'OI', t: 'num', u: 'usd', cls: 'num', get: c => { const p = perp(c); return p.v && fin(p.v.oi_usd) ? p.v.oi_usd : null; }, html: c => { const p = perp(c); return p.v && fin(p.v.oi_usd) ? E(usd(p.v.oi_usd)) : na(); }, tip: 'perp open interest — under $1M is thin evidence' },
      { k: 'asof', lab: 'As of', t: 'date', get: c => { const p = perp(c); return p.v ? str(p.v.asof).slice(0, 10) : ''; }, html: c => { const p = perp(c); return p.v ? `<span class="muted">${E(ageTxt(ageH(p.v.asof)))}</span>` : na(); }, tip: 'age of the perp quote' },
      { k: 'n', lab: 'Lines', t: 'num', u: 'int', cls: 'num', get: c => arr(c.odds).length, html: c => E(num(arr(c.odds).length, 0)), tip: 'prediction-market lines on this name — click the row for all of them' },
    ];
    const body = dtable({ id: 'pre', cols, rows: list, key: c => str(c.company), after: preDetail, unit: 'names', sort: { k: 'impl', dir: 'desc' }, empty: all.length ? 'No pre-IPO name matches the search.' : 'No pre-IPO venue data in this build.' });
    return sect('ipo-pre', 'Pre-IPO markets', 'Hyperliquid perps · Polymarket · Kalshi — market-implied, never fair value · click a name for every line', body,
      ul(['US IPO shares cannot trade before effectiveness; these are cash-settled synthetics and forecasts — market-implied, never written into any post-listing price.',
        'Polymarket pays on the first trade, Kalshi on a confirmation: different rules, kept apart, never averaged. Bracket odds are probability mass by first-day value, not a valuation.']));
  }
  function preDetail(c) {
    const od = arr(c.odds), order = [];
    for (const o of od) { const k = str(o.venue) + '|' + str(o.rule); if (!order.includes(k)) order.push(k); }
    const lines = od.map((o, i) => [order.indexOf(str(o.venue) + '|' + str(o.rule)), i, o]).sort((x, y) => x[0] - y[0] || x[1] - y[1]).map(([, , o]) =>
      `<div class="ipo-odd"${tip(str(o.question) + ' — pays on: ' + (str(o.rule) || 'rule not stated') + (parseD(o.end) !== null ? ' · closes ' + fmtD(o.end) : '') + (fin(o.vol_usd) ? ' · volume ' + usd(o.vol_usd) : ''))}>` +
      `${vb(o.venue)}<span class="ipo-oq">${E(o.question)}</span><span class="ipo-ob"><span style="width:${(Math.max(0, Math.min(1, fin(o.prob) ? o.prob : 0)) * 100).toFixed(1)}%"></span></span><b>${E(prob(o.prob))}</b>` +
      (safeUrl(o.url) ? `<a href="${E(safeUrl(o.url))}" target="_blank" rel="noopener noreferrer" class="ipo-olink">↗</a>` : '<span></span>') + `</div>`).join('');
    const br = arr(c.brackets).filter(b => fin(b.prob)), bmax = Math.max(0.01, ...br.map(b => b.prob));
    const brackets = br.length ? `<div class="ipo-brk"${tip('bracket odds — probability mass by first-day value as the prediction market prices it; the mass missing from 100% sits on “no IPO in the window”. Not a valuation.')}>` +
      br.map(b => `<span class="ipo-brb"><b>${E(prob(b.prob))}</b><i style="height:${(Math.max(0, b.prob) / bmax * 100).toFixed(0)}%"></i><small>${E(b.label)}</small></span>`).join('') + `</div>` : '';
    const venues = arr(c.venues).map(v => `<div class="ipo-dkv"${tip('mark ' + (str(v.coin) || 'n/a') + ' · oracle ' + (fin(v.oracle) ? num(v.oracle, 2) : '—') + ' · quality ' + (str(v.quality) || 'n/a') + ' · quoted ' + stamp(v.asof))}><i>${vb(v.venue)} ${E(v.coin)}</i><b>${v.unit === 'val_usd_bn' && fin(v.value) ? E(usd(v.value * 1e9)) : v.unit === 'per_share' && fin(v.value) ? '$' + E(num(v.value, 2)) + '/sh' : '—'} <span class="muted">· OI ${E(usd(v.oi_usd))} · 24h ${E(usd(v.vol24_usd))}</span></b></div>`).join('');
    return `<div class="ipo-pre-x">${venues ? `<div class="ipo-pre-v">${venues}</div>` : ''}${lines ? `<div class="ipo-odds">${lines}</div>` : '<div class="muted">no prediction-market line</div>'}${brackets}</div>`;
  }

  /* ─────────────────────────── ⓘ How to read — the drawer ─────────────────────────── */
  function drSec(id, title, legend, body, openDefault) {
    const k = 'dr-' + id, open = S.fold[k] === undefined ? !!openDefault : !!S.fold[k];
    return `<div class="ipo-drs"><button class="ipo-drs-h" id="ipo-drh-${id}" data-ipo-set="fold:${k}" aria-expanded="${open}"><span>${open ? '▾' : '▸'} ${E(title)}</span><small>${E(legend)}</small></button>${open ? `<div class="ipo-drs-b">${body}</div>` : ''}</div>`;
  }
  const dl = items => `<dl class="ipo-dl">${items.map(([k, v]) => `<dt>${E(k)}</dt><dd>${v}</dd>`).join('')}</dl>`;
  const GLOSS = [
    ['Offer', 'the final IPO price. Band / range = the price window it was marketed at.'],
    ['Day 1', 'first close ÷ offer − 1.'],
    ['Since offer', 'last close ÷ (offer × split factor) − 1 — split- and bonus-corrected; * marks a figure that is not split-checked yet.'],
    ['1W … 3Y', '5, 21, 63, 126, 252, 378, 504 and 756 trading days after listing, against the offer, split-corrected.'],
    ['Split factor', 'adjusted ÷ unadjusted TradingView close on day 1; every offer-based return uses offer × factor.'],
    ['vs index', '(1 + IPO return) ÷ (1 + the local index over the same dates) − 1 — the wealth relative. US S&P 500, India Nifty 500, HK Hang Seng, Japan TOPIX, Taiwan TAIEX, Korea KOSPI / KOSDAQ, China CSI 300.'],
    ['Value at IPO', 'offer × shares outstanding after the offer (US exact, Nasdaq); elsewhere ≈ today\'s shares × split factor (approx.); USD at the listing-date FX.'],
    ['Value now', 'TradingView market cap. Δ value = value now − value at IPO.'],
    ['P/S at IPO → now', 'value at IPO ÷ revenue of the last fiscal year before listing → market cap ÷ TTM revenue. Revenue × = TTM now ÷ that year. Never off a non-positive base.'],
    ['Peak → now', 'last ÷ highest close since listing − 1 (the drawdown from the post-IPO peak).'],
    ['Money left on the table', 'deal size × day-1 return — what the issuer did not capture (negative after a broken debut).'],
    ['Lock-up', 'US exact from Nasdaq; elsewhere the market\'s standard rule (India anchors 50% at 30 d / 50% at 90 d, HK cornerstones and controlling holders 6 m, China pre-IPO 12 m, controlling 36 m, Korea largest holder 6 m, Taiwan insiders 50% at 6 m) marked “rule est.” with the rule\'s confidence.'],
    [QUIET_LAB, QUIET_TIP],
    ['Window state', 'Hot / Open / Selective / Shut from pace, pops, aftermarket and basket-vs-index percentiles of the market\'s own last 3 years. Descriptive, not a forecast.'],
    ['Pace', 'deals listed in the last 90 days ÷ the market\'s own 3-year average per 90 days.'],
    ['GMP', 'India\'s grey-market premium: an unofficial dealer quote over the band top — always shown with its source and time; a direction signal, not a level forecast.'],
    ['Demand ×', 'bids ÷ shares on offer: India subscription ×, HK public-tranche over-subscription, Korea institutional competition ratio, China lottery rate (lower = hotter).'],
    ['Institutional', 'leaves out SPACs, SME / GEM / KONEX boards, FPOs, direct listings and deals under US$25M (value at IPO under US$100M where no size is published); second listings stay in, marked “2nd listing”. All listings shows everything.'],
    ['Kind', 'IPO · 2nd listing (already listed elsewhere; pricing anchors to that line) · SPAC · FPO · REIT/InvIT · Direct.'],
    ['Medians', 'every summary figure is a median (half did better, half worse), never a mean; n is always shown.'],
  ];
  const DR_NOW = () => dl([
    ['Verdict', 'the window state per market with its strongest reason, then this week\'s deals, money and the biggest name.'],
    ['Window strip', 'per market: the state, pace ×, median day 1 of the last 90 days and the share of the last 6 months\' IPOs above offer (institutional), with $ raised per month for 24 months. Click a tile to set the market.'],
    ['Calendar', 'markets × Listed last 7 d · This week · Next week · Later (≤ 30 d). A deal sits in the week of its next event; click a cell to list its deals, a deal for its card.'],
    ['Recent debuts', 'the last 30 days: raised, demand, the last GMP, day 1, since offer and “vs GMP” (did the grey market call it?).'],
    ['Supply calendar', 'lock-up ends, anchor and cornerstone unlocks and the US quiet period end (Nasdaq) in the next 60 days — exact, or a rule estimate with its confidence.'],
  ]);
  const DR_PIPE = () => dl([
    ['Filed and approved', 'every filing and approval in the live feed, grouped by market; Expected = approved with a dated next event.'],
    ['Pre-IPO markets', 'what Hyperliquid perps and Polymarket / Kalshi lines imply for the big private names — market-implied, never a fair value.'],
    ['Withdrawn / postponed', 'deals pulled or pushed out — a window signal; folded, the count is in the heading.'],
  ]);
  function drawer(env) {
    const page = PAGES.find(p => p[0] === S.page) || PAGES[0];
    let mine = '';
    try { mine = S.page === 'now' ? DR_NOW() : S.page === 'pipeline' ? DR_PIPE() : (typeof API.DR[S.page] === 'function' ? API.DR[S.page]() : ''); } catch (e) { mine = ''; }
    const srcs = arr(env.sources);
    const pill = s => `<span class="chip ${s.status === 'ok' || s.ok === true ? 'chip-green' : s.status === 'stale' ? 'chip-amber' : 'chip-red'} ipo-spill"${tip((str(s.name) || str(s.label) || str(s.id)) + (s.kind ? ' · ' + str(s.kind) : '') + (parseD(s.fetched_at) !== null ? ' · fetched ' + fmtD(s.fetched_at) + ' ' + clock(s.fetched_at) : '') + (fin(s.rows) ? ' · ' + plural(s.rows, 'row') : '') + (s.note ? ' · ' + str(s.note) : ''))}>${s.status === 'ok' || s.ok === true ? '✔' : s.status === 'stale' ? '◐' : '✕'} ${E(str(s.id) || 'source')}</span>`;
    const H = FEEDS.hist.data, P = perfD();
    const src = `<div class="ipo-drp"><b>Live calendar</b> <span class="muted">built ${E(stamp(env.built_at))} · as of ${E(fmtDY(env.as_of))}</span></div><div class="ipo-spills">${srcs.map(pill).join('') || '<span class="muted">no sources listed</span>'}</div>` +
      (H ? `<div class="ipo-drp"><b>History</b> <span class="muted">since ${E(fmtDY(H.since || Y0 + '-01-01'))} · as of ${E(fmtDY(H.as_of))} · ${plural(H.rows.length, 'listing')}</span></div><div class="ipo-spills">${arr(H.sources).map(pill).join('')}</div>` : '<div class="ipo-drp muted">History not loaded on this page.</div>') +
      (P ? `<div class="ipo-drp"><b>Aftermarket</b> <span class="muted">as of ${E(fmtDY(P.as_of))} · built ${E(stamp(P.built_at))} · ${plural(J.perfRows, 'row')}</span></div>${P.method ? `<p class="ipo-method">${E(P.method)}</p>` : ''}` : `<div class="ipo-drp muted">Aftermarket file (ipo_perf.json): ${FEEDS.perf.data === undefined ? 'not loaded on this page yet' : 'still building — returns fall back to the history, not split-checked'}.</div>`) +
      `<p class="ipo-method">Calendar and terms come from exchanges and regulators (NSE, Nasdaq, HKEX, JPX, TWSE / TPEx, KRX / 38.co.kr, SSE / SZSE); India's grey market from InvestorGain (unofficial); every post-listing price and market cap from TradingView. No usage-billed data.</p>`;
    const gaps = ul(['Hong Kong and Taiwan publish no deal size: their institutional test uses value at IPO.', 'Beijing listings and some delisted, merged or renamed names have no TradingView price (no returns).',
      'The US history carries almost no lead-manager data; the league table covers markets that publish managers.', 'A deal\'s week can move when its source revises a date; week-precision dates read “wk of”, never a faked day.',
      'Window states and split-checked returns need the aftermarket file; until it lands they read “building”.']);
    const secs = drSec('page', 'On this page — ' + page[1], page[2], mine || '<span class="muted">—</span>', true) +
      drSec('gloss', 'Glossary', 'every figure, one line each', dl(GLOSS.map(([k, v]) => [k, E(v)])), false) +
      drSec('src', 'Sources & method', 'where every number comes from', src, false) +
      drSec('gaps', 'Known gaps', 'what the tab cannot show yet', gaps, false) +
      `<p class="ipo-honest">No fair value, no target, no rating and no consensus anywhere on this tab — descriptive figures only.</p>`;
    return `<div class="ipo-dr-bg" data-ipo-drawer="close" aria-hidden="true"></div><aside class="ipo-drawer" id="ipo-drawer" role="dialog" aria-modal="true" aria-labelledby="ipo-dr-t">` +
      `<div class="ipo-dr-h"><b id="ipo-dr-t">ⓘ How to read · ${E(page[1])}</b><button class="ipo-dr-x" id="ipo-dr-x" data-ipo-drawer="close" aria-label="Close (Esc)">✕</button></div><div class="ipo-dr-b">${secs}</div></aside>`;
  }

  /* ─────────────────────────── chrome: page bar + line 1 (+ line 2 where the page has one) ─────────────────────────── */
  function freshness(env) {
    const h = ageH(env.built_at);
    const fresh = h === null ? ['chip-grey', '? age'] : h < 24 ? ['chip-green', '✔ ' + ageTxt(h)] : h < 48 ? ['chip-amber', '◐ 1 d old'] : ['chip-red', '✕ ' + Math.floor(h / 24) + ' d old'];
    let tvAt = null, g = null;
    for (const r of arr(env.rows)) {
      if (r.listing && typeof r.listing.last_asof === 'string' && (!tvAt || r.listing.last_asof > tvAt)) tvAt = r.listing.last_asof;
      if (r.gmp && typeof r.gmp.asof === 'string' && LIVE.includes(r.status) && (!g || r.gmp.asof > g.asof)) g = r.gmp;
    }
    const sample = /SAMPLE/i.test(str(env.method));
    const P = FEEDS.perf;
    const after = S.page === 'history' || S.page === 'performance'
      ? ` · aftermarket <b>${P.data ? E(fmtD(P.data.as_of)) : P.data === null ? 'building' : '…'}</b>` : '';
    return `<span class="ipo-fresh"${tip('calendar built ' + (str(env.built_at) || '?') + (g ? ' · GMP ' + str(g.source) + ' ' + stamp(g.asof) + ' (unofficial)' : '') + ' · post-listing prices TradingView')}>` +
      `calendar <b>${E(fmtD(env.as_of))}</b>${g ? ` · GMP <b>${E(stamp(g.asof))}</b>` : ''} · TV <b>${tvAt ? E(fmtD(tvAt)) : '—'}</b>${after}` +
      ` <span class="chip ${fresh[0]} ipo-agechip">${E(fresh[1])}</span>${sample ? ' <span class="chip chip-amber">SAMPLE DATA</span>' : ''}</span>`;
  }
  function chrome(env, L) {
    const R = gfilter(S.page === 'now' ? nowRows(L) : L, 'live'), W = weeks();
    const cnt = { now: R.filter(r => calCol(r, W) === 'this').length, pipeline: R.filter(r => r.status === 'filed' || r.status === 'approved').length };
    const pb = PAGES.map(([id, lab, t]) => `<button class="ipo-page${S.page === id ? ' active' : ''}" role="tab" aria-selected="${S.page === id}" data-ipo-set="p:${id}"${tip(lab + ' — ' + t)}>${E(lab)}${cnt[id] !== undefined ? ` <b>${num(cnt[id], 0)}</b>` : ''}</button>`).join('');
    const info = `<button class="ipo-info${S.drawer ? ' active' : ''}" id="ipo-info" data-ipo-drawer="${S.drawer ? 'close' : 'open'}" aria-expanded="${S.drawer}"${tip('what every number on this page means · glossary · sources · known gaps (Esc closes)')}>ⓘ How to read</button>`;
    const seg = [['ALL', 'All']].concat(MK.map(m => [m[0], flag(m[0]) + ' ' + m[2]])).map(([cc, lab]) =>
      `<button class="ipo-sg${S.market === cc ? ' on' : ''}" data-ipo-set="m:${cc}" aria-pressed="${S.market === cc}"${tip(cc === 'ALL' ? 'every market' : MNAME[cc] + ' on every page')}>${E(lab)}</button>`).join('');
    const pop = (S.page === 'history' || S.page === 'performance') && FEEDS.hist.data ? [hist().rows, 'j'] : [S.page === 'now' ? nowRows(L) : L, 'live'];
    const scope = `<span class="ipo-seg ipo-scope" role="group" aria-label="Scope"><button class="ipo-sg${S.scope === 'inst' ? ' on' : ''}" data-ipo-set="sc:inst" aria-pressed="${S.scope === 'inst'}"${tip(scopeTip(pop[0], pop[1]))}>Institutional</button>` +
      `<button class="ipo-sg${S.scope === 'all' ? ' on' : ''}" data-ipo-set="sc:all" aria-pressed="${S.scope === 'all'}"${tip('every listing — SPACs, SME / GEM / KONEX boards, FPOs, second listings and micro deals included')}>All listings</button></span>`;
    const q = `<span class="ipo-qbox"><span class="ipo-qi" aria-hidden="true">⌕</span><input type="search" id="ipo-q" class="ipo-q" value="${E(S.q)}" placeholder="Search name, ticker, sector…" aria-label="Search every page" autocomplete="off" spellcheck="false" maxlength="80"${tip('every word must match the ticker, name, exchange, market, sector, industry or a lead manager — applies on every page')}></span>`;
    let l2 = '';
    try { l2 = typeof API.L2[S.page] === 'function' ? API.L2[S.page](env) : ''; } catch (e) { l2 = ''; }
    return `<div class="ipo-chrome" id="ipo-chrome"><div class="ipo-pbar"><div class="ipo-pages" role="tablist" aria-label="IPO pages">${pb}</div>${freshness(env)}${info}</div>` +
      `<div class="ipo-ctl"><span class="ipo-seg ipo-mkt" role="group" aria-label="Market">${seg}</span>${scope}${q}</div>` + (l2 ? `<div class="ipo-l2">${l2}</div>` : '') + `</div>`;
  }

  /* ─────────────────────────── the tab ─────────────────────────── */
  const LCACHE = new WeakMap();
  function liveRows(env) {
    let L = LCACHE.get(env);
    if (!L) {
      L = arr(env.rows);
      for (const r of L) if (!r.dates || typeof r.dates !== 'object') r.dates = {};
      L = dedupe(L, liveKeys, liveRich).rows;
      LCACHE.set(env, L);
    }
    return L;
  }
  /* Now's listings of the last 30 days come from the five-year history (with the aftermarket file's split-checked day 1 and
     since) — the live feed only keeps some of them (India's live "listed" rows are SME tracker rows) — plus any live listed row
     the history does not have yet. A history row is drawn in the live feed's shape, its grey-market quote and subscription
     joined from the live feed by id, ticker or name when the feed still carries the deal. */
  let NOWC = { key: '', rows: null };
  function nowRows(L) {
    const key = J.key + '.' + today() + '.' + L.length;
    if (NOWC.key === key && NOWC.base === L) return NOWC.rows;
    const t = today(), byId = new Map(), byKey = new Map();
    /* a live row matches a history listing by id, or by market + ticker or market + name on the same listing day */
    for (const r of L) {
      byId.set(str(r.id), r);
      const d = listDay(r);
      if (!d) continue;
      if (r.ticker) byKey.set('tk:' + ccOf(r) + ':' + String(r.ticker).toUpperCase() + ':' + d, r);
      for (const n of [r.name_en, r.name]) { const x = normName(n); if (x.length >= 2) byKey.set('nm:' + ccOf(r) + ':' + x + ':' + d, r); }
    }
    const extra = [];
    for (const j of J.rows) {
      const age = (t - parseD(j.list)) / DAY;
      if (!(age >= 0 && age <= 30)) continue;
      const m = byId.get(j.id) || (j.tk ? byKey.get('tk:' + j.cc + ':' + j.tk.toUpperCase() + ':' + j.list) : null) ||
        byKey.get('nm:' + j.cc + ':' + normName(j.nm) + ':' + j.list) || (j.nat ? byKey.get('nm:' + j.cc + ':' + normName(j.nat) + ':' + j.list) : null);
      if (m && m.status === 'listed') continue;                     // the live feed has the listing itself
      extra.push(synth(j, m));
    }
    const rows = dedupe(L.concat(extra), liveKeys, liveRich).rows;
    NOWC = { key, base: L, rows };
    return rows;
  }
  function synth(j, m) {
    return { id: j.id, name: j.nat || j.nm, name_en: j.nat ? j.nm : null, ticker: j.tk || null, tv_symbol: j.tv, market: MNAME[j.cc] || 'Other', cc: j.cc,
      exchange: j.ex || null, board: j.board || null, sector: j.sec, industry: j.ind, status: 'listed', status_native: 'listed — from the five-year history',
      date_precision: 'day', dates: { list: j.list, lockup: j.lockup || null }, next_event: null, currency: j.ccy, price_lo: null, price_hi: null, issue_price: j.offer,
      deal_size_usd: j.deal, deal_size_lc: j.lc, mcap_usd: j.valIpo, listing: { last: j.last, last_asof: j.lastAt },
      gmp: m && m.gmp ? m.gmp : null, sub: m && m.sub ? m.sub : null, demand: m && m.demand ? m.demand : null, pre_price: null, range_pos: m ? m.range_pos : null,
      is_spac: j.spac, is_reit: j.reit, lead_managers: j.lead, urls: m && m.urls ? m.urls : {}, _h: 1 };
  }
  const NEED = { now: ['hist', 'perf'], pipeline: [], history: ['hist', 'perf'], performance: ['hist', 'perf'] };
  function paint(env) {
    const page = PAGE_IDS.includes(S.page) ? S.page : 'now';
    S.page = page;
    hist();
    const L = liveRows(env);
    let body;
    if (page === 'now') body = pageNow(env, L);
    else if (page === 'pipeline') body = pagePipe(env, L);
    else {
      const fn = API.P[page];
      if (typeof fn !== 'function') body = `<div class="bf-empty">Loading the ${E(page)} page…</div>`;
      else { try { body = fn(env); } catch (err) { console.warn('ipo.js: ' + page + ' page failed — ' + (err && err.stack || err)); body = `<div class="bf-empty"><b>This page could not be drawn.</b> ${E(err && err.message)}</div>`; } }
    }
    return `<div class="ipo-tab ipo-p-${page}" id="ipo-tab">${chrome(env, L)}<div class="ipo-body">${body}</div>${S.drawer ? drawer(env) : ''}</div>`;
  }
  function build() {
    if (FEEDS.ipo.data === undefined) { loadFeed('ipo'); return { rows: [], loading: true }; }
    if (FEEDS.ipo.data === null) return { rows: [], missing: true };
    return FEEDS.ipo.data;
  }
  /* custom() never throws into app.js's render(): a missing file, a half-written file and a paint bug each get a placeholder */
  function custom(env) {
    if (!env || env.loading) return `<div class="placeholder">Loading IPO monitor…</div>`;
    if (env.missing || !Array.isArray(env.rows)) return `<div class="placeholder"><b>IPO feed not built yet.</b><br><br>${E(DATA_DIR + FEEDS.ipo.file)} is missing or invalid. Run <b>pipeline/fetch_ipo.py</b> then <b>pipeline/build_ipo.py</b> (the nightly close run does both).</div>`;
    let html;
    try { html = paint(env); }
    catch (err) {
      console.warn('ipo.js: paint failed — ' + (err && err.stack || err));
      return `<div class="placeholder"><b>The IPO monitor could not be drawn.</b><br><br>${E(DATA_DIR + FEEDS.ipo.file)} loaded, but a row is not in the shape the tab expects: ${E(err && err.message)}</div>`;
    }
    syncHash();
    /* the page is on screen first; the feeds it reads beside ipo.json follow, each repainting once when it lands */
    for (const k of NEED[S.page] || []) if (FEEDS[k].data === undefined && !FEEDS[k].loading) loadFeed(k);
    later(placeMenu);
    return html;
  }
  const later = fn => { try { if (typeof requestAnimationFrame === 'function') requestAnimationFrame(fn); else setTimeout(fn, 0); } catch (e) { /* none */ } };
  const DESC = 'IPOs — what prices, opens and lists this week and next across the US, India, Hong Kong, Japan, Taiwan, Korea and China and whether each window is open; ' +
    'the filed and approved pipeline with what pre-IPO markets imply; five years of the IPO market by market, sector, size and valuation; and what every IPO since 2021 did afterwards — ' +
    'value at IPO against value now, split-corrected returns against the local index. Calendar and terms from exchanges and regulators, prices from TradingView; never a fair value or a rating.';

  /* ─────────────────────────── the address ─────────────────────────── */
  const encF = f => f.in ? '=' + f.in.map(v => String(v).replace(/\|/g, '/')).join('|') : f.has ? '~' + f.has
    : (nil(f.lo) || f.lo === '' ? '' : typeof f.lo === 'number' ? trimN(f.lo) : f.lo) + '..' + (nil(f.hi) || f.hi === '' ? '' : typeof f.hi === 'number' ? trimN(f.hi) : f.hi);
  function decF(s) {
    s = str(s);
    if (s.startsWith('=')) { const v = s.slice(1).split('|').map(x => x.trim()).filter(Boolean).slice(0, 40); return v.length ? { in: v } : null; }
    if (s.startsWith('~')) { const v = s.slice(1).trim().slice(0, 40); return v ? { has: v } : null; }
    const i = s.indexOf('..');
    if (i < 0) return null;
    const side = x => { x = x.trim(); if (!x) return null; if (/^\d{4}-\d\d-\d\d$/.test(x)) return x; const v = Number(x); return isFinite(v) ? v : undefined; };
    const lo = side(s.slice(0, i)), hi = side(s.slice(i + 2));
    if (lo === undefined || hi === undefined || (lo === null && hi === null)) return null;
    return { lo, hi };
  }
  const calOk = v => /^(ALL|[A-Z]{2})\.(l7|this|next|later)$/.test(v);
  const coOk = v => /^(all|l12m|\d{4})$/.test(v);
  function wantHash() {
    const p = [], add = (k, v) => p.push(k + '=' + encodeURIComponent(v));
    if (S.market !== 'ALL') add('m', S.market);
    if (S.scope !== 'inst') add('sc', 'all');
    if (str(S.q).trim()) add('q', str(S.q).trim());
    if (S.page === 'now') { if (S.cal !== 'ALL.this') add('cal', S.cal); if (S.x.cal) add('d', S.x.cal); }
    if (S.page === 'history' && S.hm !== 'usd') add('hm', S.hm);
    if (S.page === 'performance' && S.co !== 'all') add('co', S.co);
    for (const t of PT[S.page] || []) {
      const F = S.f[t] || {};
      for (const k of Object.keys(F).sort()) add(t + '.' + k, encF(F[k]));
      const so = S.sort[t], d = TDEF[t];
      if (so && !(d && d.k === so.k && d.dir === so.dir)) add(t + '.s', (so.dir === 'desc' ? '-' : '') + so.k);
    }
    return '#ipo' + (S.page !== 'now' ? '/' + S.page : '') + (p.length ? '?' + p.join('&') : '');
  }
  function syncHash() {
    if (state.tab !== TAB) return;
    const h = wantHash();
    if (location.hash === h) return;
    try { history.replaceState(null, '', h); } catch (e) { /* file:// */ }
  }
  /* "#ipo/performance?m=US&co=2021&co.since=..-0.5" → a full description of the view. A key the link leaves out is
     its default, so a link reproduces exactly what its author saw. v1/v2 addresses redirect (brief §3). */
  function parseHash(h) {
    const m = /^#ipo(?:\/([^?]*))?(?:\?(.*))?$/.exec(typeof h === 'string' ? h : '');
    if (!m) return null;
    const seg = (m[1] || '').toLowerCase().replace(/\/+$/, '');
    const out = { page: 'now', m: 'ALL', sc: 'inst', q: '', cal: 'ALL.this', d: null, hm: 'usd', co: 'all', f: {}, sort: {}, drawer: false, old: false };
    if (PAGE_IDS.includes(seg)) out.page = seg;
    else if (OLD[seg]) { const o = OLD[seg]; out.page = o[0]; if (o[1]) out.co = o[1]; if (o[2]) out.drawer = true; out.old = true; }
    else if (seg) out.old = true;
    for (const part of (m[2] || '').split('&')) {
      const i = part.indexOf('=');
      if (i < 1) continue;
      const k = part.slice(0, i);
      let v = '';
      try { v = decodeURIComponent(part.slice(i + 1).replace(/\+/g, ' ')); } catch (e) { continue; }
      if (k === 'm') { const c = ALIAS[v.toLowerCase().replace(/[\s_-]+/g, '')] || (CCS.includes(v.toUpperCase()) ? v.toUpperCase() : null); if (c) out.m = c; }
      else if (k === 'sc') out.sc = v === 'all' ? 'all' : 'inst';
      else if (k === 'q') out.q = v.slice(0, 80);
      else if (k === 'cal') { if (calOk(v)) out.cal = v; }
      else if (k === 'd') out.d = v.slice(0, 80) || null;
      else if (k === 'hm') { if (HM.includes(v)) out.hm = v; }
      else if (k === 'co') { if (coOk(v)) out.co = v; }
      else {
        const mm = /^([a-z]{2,4})\.([a-z0-9_]{1,16})$/.exec(k);
        if (!mm) continue;                                  // v1/v2 keys (s=, y=, per=) and foreign keys are ignored
        if (mm[2] === 's') { const so = /^(-?)([a-z0-9_]{1,16})$/.exec(v); if (so) out.sort[mm[1]] = { k: so[2], dir: so[1] ? 'desc' : 'asc' }; }
        else { const f = decF(v); if (f) (out.f[mm[1]] = out.f[mm[1]] || {})[mm[2]] = f; }
      }
    }
    return out;
  }
  function applyHash(p) {
    const before = wantHash() + '|' + S.drawer;
    S.page = p.page; S.market = p.m; S.scope = p.sc; S.q = p.q;
    if (p.page === 'now') { S.cal = p.cal; S.x.cal = p.d; }
    if (p.page === 'history') S.hm = p.hm;
    if (p.page === 'performance') S.co = p.co;
    for (const t of PT[p.page] || []) { S.f[t] = p.f[t] || {}; if (p.sort[t]) S.sort[t] = p.sort[t]; else delete S.sort[t]; }
    if (p.drawer) S.drawer = true;
    S.menu = null;
    return before !== wantHash() + '|' + S.drawer;
  }

  /* ─────────────────────────── events ─────────────────────────── */
  const ACT = '[data-ipo-set],[data-ipo-sort],[data-ipo-menu],[data-ipo-mact],[data-ipo-mpick],[data-ipo-mpre],[data-ipo-unf],[data-ipo-all],[data-ipo-row],[data-ipo-cell],[data-ipo-drawer],[data-ipo-tv]';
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
    try { const ae = document.activeElement; if (ae && typeof ae.id === 'string' && /^ipo-/.test(ae.id)) { fid = ae.id; if (typeof ae.selectionStart === 'number') { s0 = ae.selectionStart; s1 = ae.selectionEnd; } } } catch (e) { /* none */ }
    render();
    wrap.scrollTop = st;
    if (fid) refocus(fid, s0, s1);
    placeMenu();
  }
  function rerender() { if (state.tab === TAB) repaint(); }
  function goto(id) {
    try {
      const el = document.getElementById(id);
      if (!el || typeof el.getBoundingClientRect !== 'function') return;
      const r = el.getBoundingClientRect(), w = wrap.getBoundingClientRect ? wrap.getBoundingClientRect() : null;
      if (w && r.top > w.top + w.height * 0.7) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch (e) { /* layout not ready */ }
  }
  function setPage(pg) {
    S.page = pg; S.menu = null;
    try { const h = wantHash(); if (location.hash !== h) history.pushState(null, '', h); } catch (e) { /* file:// */ }
    render();
    wrap.scrollTop = 0;
  }
  function setPairs(spec) {
    let page = null;
    const parts = String(spec).split(';'), tog = parts.includes('tog');
    for (const part of parts) {
      const i = part.indexOf(':'), k = i < 0 ? part : part.slice(0, i), v = i < 0 ? '' : part.slice(i + 1);
      if (k === 'p') { if (PAGE_IDS.includes(v)) page = v; }
      else if (k === 'm') {
        const c = v === 'ALL' || CCS.includes(v) ? v : null;
        if (!c) continue;
        S.market = tog && S.market === c ? 'ALL' : c;            // a window tile toggles; the segmented control sets
        S.cal = (S.market === 'ALL' ? 'ALL' : S.market) + '.' + calSel()[1]; S.x.cal = null;
      }
      else if (k === 'sc') S.scope = v === 'all' ? 'all' : 'inst';
      else if (k === 'hm') { if (HM.includes(v)) S.hm = v; }
      else if (k === 'co') { if (coOk(v)) S.co = v; }
      else if (k === 'cal') { if (calOk(v)) { S.cal = v; S.x.cal = null; } }
      else if (k === 'q') S.q = v;
      else if (k === 'fold') { if (/^[a-z0-9-]{1,24}$/.test(v)) S.fold[v] = !S.fold[v] && !(S.fold[v] === undefined && v === 'dr-page'); }
      else if (k === 'f') {                                       // "f:co.sector==Information Technology" — a column filter from a matrix cell
        const j = v.indexOf('='), key = j < 0 ? '' : v.slice(0, j), mm = /^([a-z]{2,4})\.([a-z0-9_]{1,16})$/.exec(key), f = mm ? decF(v.slice(j + 1)) : null;
        if (mm && f) (S.f[mm[1]] = S.f[mm[1]] || {})[mm[2]] = f;
      }
      else if (k === 'fx') { if (/^[a-z]{2,4}$/.test(v)) S.f[v] = {}; }
    }
    S.menu = null;
    if (page && page !== S.page) { setPage(page); return; }
    repaint();
  }
  function sortClick(tb, k) {
    const C = TCOL[tb]; if (!C || !C.has(k)) return;
    const c = C.get(k), cur = S.sort[tb] || TDEF[tb] || {};
    S.sort[tb] = cur.k === k ? { k, dir: cur.dir === 'asc' ? 'desc' : 'asc' } : { k, dir: c.d0 || (c.t === 'text' ? 'asc' : 'desc') };
    repaint();
  }
  function menuToggle(tb, k) {
    S.menu = S.menu && S.menu.t === tb && S.menu.k === k ? null : { t: tb, k, lo: undefined, hi: undefined, find: '', err: '' };
    repaint();
    if (S.menu) { const c = TCOL[tb] && TCOL[tb].get(k); let f = null; try { f = document.getElementById('ipo-cm-find'); } catch (e) { f = null; } refocus(f ? 'ipo-cm-find' : document.getElementById('ipo-cmo-0') ? 'ipo-cmo-0' : 'ipo-cm-lo'); }
    else refocus('ipo-m-' + tb + '-' + k);
  }
  function menuClose() { const M = S.menu; S.menu = null; repaint(); if (M) refocus('ipo-m-' + M.t + '-' + M.k); }
  function menuAct(tb, a) {
    const M = S.menu;
    if (!M || M.t !== tb) { S.menu = null; repaint(); return; }
    if (a === 'close') { menuClose(); return; }
    if (a === 'asc' || a === 'desc') { S.sort[tb] = { k: M.k, dir: a }; menuClose(); return; }
    if (a === 'clear') { if (S.f[tb]) delete S.f[tb][M.k]; menuClose(); return; }
    if (a === 'apply') menuApply();
  }
  function menuApply() {
    const M = S.menu, c = M && TCOL[M.t] && TCOL[M.t].get(M.k);
    if (!c || c.t === 'text') return;
    const u = unitOf(c), F = S.f[M.t] = S.f[M.t] || {};
    const read = (v, k) => v !== undefined ? v : (F[M.k] ? dispU(u, F[M.k][k]) : '');
    const lo = parseU(u, read(M.lo, 'lo')), hi = parseU(u, read(M.hi, 'hi'));
    if (lo === undefined || hi === undefined) { M.err = c.t === 'date' ? 'Type a date as YYYY-MM-DD (or a year).' : 'Type a number' + (u === 'usd' ? ' — 100 means $100M; 1.5B and 250K work too' : u === 'pct' ? ' — −50 means −50%' : '') + '.'; repaint(); refocus(lo === undefined ? 'ipo-cm-lo' : 'ipo-cm-hi'); return; }
    if (lo === null && hi === null) delete F[M.k];
    else F[M.k] = (lo !== null && hi !== null && (c.t === 'date' ? lo > hi : lo > hi)) ? { lo: hi, hi: lo } : { lo, hi };
    menuClose();
  }
  function menuPick(tb, v) {
    const M = S.menu;
    if (!M || M.t !== tb) return;
    const F = S.f[tb] = S.f[tb] || {}, cur = F[M.k] && F[M.k].in ? F[M.k].in.slice() : [];
    const i = cur.indexOf(v);
    if (i >= 0) cur.splice(i, 1); else cur.push(v);
    if (cur.length) F[M.k] = { in: cur }; else delete F[M.k];
    let fid = null;
    try { const ae = document.activeElement; if (ae && /^ipo-cmo-/.test(ae.id || '')) fid = ae.id; } catch (e) { /* none */ }
    repaint();
    if (fid) refocus(fid);
  }
  function menuPreset(tb, i) {
    const M = S.menu, c = M && M.t === tb && TCOL[tb] && TCOL[tb].get(M.k);
    if (!c || !c.pre || !c.pre[i]) return;
    const F = S.f[tb] = S.f[tb] || {}, p = c.pre[i][1];
    if (sameRange(F[M.k], p)) delete F[M.k]; else F[M.k] = { lo: nil(p.lo) ? null : p.lo, hi: nil(p.hi) ? null : p.hi };
    menuClose();
  }
  function unfilter(tb, k) {
    if (k === '*') S.f[tb] = {}; else if (S.f[tb]) delete S.f[tb][k];
    S.menu = null;
    repaint();
  }
  function rowClick(tb, key) {
    S.x[tb] = S.x[tb] === key ? null : key;
    S.menu = null;
    repaint();
  }
  function cellClick(v) {
    if (!calOk(v)) return;
    S.cal = v; S.x.cal = null; S.menu = null;
    repaint();
    goto('ipo-drill');
  }
  function drawerAct(a) {
    S.drawer = a === 'open' ? true : a === 'close' ? false : !S.drawer;
    S.menu = null;
    repaint();
    refocus(S.drawer ? 'ipo-dr-x' : 'ipo-info');
  }
  function openTv(sym) { try { if (sym && typeof window.open === 'function') window.open(tvHref(sym), '_blank', 'noopener'); } catch (e) { /* pop-up blocked */ } }
  function act(t) {
    const d = t.dataset || {}, tb = d.ipoT;
    if (d.ipoSet !== undefined) return setPairs(d.ipoSet);
    if (d.ipoSort !== undefined) return sortClick(tb, d.ipoSort);
    if (d.ipoMenu !== undefined) return menuToggle(tb, d.ipoMenu);
    if (d.ipoMact !== undefined) return menuAct(tb, d.ipoMact);
    if (d.ipoMpick !== undefined) return menuPick(tb, d.ipoMpick);
    if (d.ipoMpre !== undefined) return menuPreset(tb, Number(d.ipoMpre));
    if (d.ipoUnf !== undefined) return unfilter(tb, d.ipoUnf);
    if (d.ipoAll !== undefined) { S.all[d.ipoAll] = !S.all[d.ipoAll]; S.menu = null; return repaint(); }
    if (d.ipoRow !== undefined) return rowClick(tb, d.ipoRow);
    if (d.ipoCell !== undefined) return cellClick(d.ipoCell);
    if (d.ipoDrawer !== undefined) return drawerAct(d.ipoDrawer);
    if (d.ipoTv !== undefined) return openTv(d.ipoTv);
  }
  function onClick(e) {
    if (state.tab !== TAB) return;
    const el = e.target && e.target.closest ? e.target : null;
    if (!el || el.closest('a')) return;                          // links keep their own behaviour
    const t = el.closest(ACT);
    /* a click outside the open column menu closes it */
    if (S.menu && !el.closest('.ipo-cmenu') && !(t && t.dataset && t.dataset.ipoMenu !== undefined)) {
      S.menu = null;
      if (!t) { repaint(); return; }
    }
    if (!t) return;
    e.preventDefault();
    act(t);
  }
  let qTimer = null, fTimer = null;
  function applyQ() { qTimer = null; S.menu = null; repaint(); }
  function escape() {
    if (S.menu) { menuClose(); return true; }
    if (S.drawer) { drawerAct('close'); return true; }
    return false;
  }
  function onKey(e) {
    if (state.tab !== TAB) return;
    const tg = e.target, id = tg && typeof tg.id === 'string' ? tg.id : '';
    if (e.key === 'Escape') { e.__ipoEsc = true; if (escape()) e.preventDefault(); return; }
    if (id === 'ipo-q') { if (e.key === 'Enter') { e.preventDefault(); S.q = str(tg.value).slice(0, 80); if (qTimer !== null) { try { clearTimeout(qTimer); } catch (x) { /* none */ } } applyQ(); } return; }
    if (id === 'ipo-cm-lo' || id === 'ipo-cm-hi') { if (e.key === 'Enter' && S.menu) { e.preventDefault(); S.menu[id === 'ipo-cm-lo' ? 'lo' : 'hi'] = str(tg.value); menuApply(); } return; }
    if (id === 'ipo-cm-find') { if (e.key === 'Enter') e.preventDefault(); return; }
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const t = tg && tg.closest ? tg.closest(ACT) : null;
    if (!t || t.tagName === 'BUTTON' || t.tagName === 'A') return;     // native buttons and links act on Enter / Space already
    e.preventDefault();
    act(t);
  }
  function onWinKey(e) {
    if (state.tab !== TAB || e.key !== 'Escape' || e.__ipoEsc || (!S.menu && !S.drawer)) return;
    try { if (e.target && wrap.contains && wrap.contains(e.target)) return; } catch (x) { /* detached */ }
    if (escape()) e.preventDefault();
  }
  function onInput(e) {
    if (state.tab !== TAB) return;
    const t = e.target, id = t && typeof t.id === 'string' ? t.id : '';
    if (id === 'ipo-q') {
      S.q = str(t.value).slice(0, 80);
      if (qTimer !== null) { try { clearTimeout(qTimer); } catch (x) { /* none */ } }
      qTimer = setTimeout(applyQ, 260);
    } else if (S.menu && (id === 'ipo-cm-lo' || id === 'ipo-cm-hi')) { S.menu[id === 'ipo-cm-lo' ? 'lo' : 'hi'] = str(t.value); S.menu.err = ''; }
    else if (S.menu && id === 'ipo-cm-find') {
      S.menu.find = str(t.value).slice(0, 40);
      if (fTimer !== null) { try { clearTimeout(fTimer); } catch (x) { /* none */ } }
      fTimer = setTimeout(() => { fTimer = null; repaint(); }, 150);
    }
  }
  /* back / forward and in-page #ipo links — read the NEW url, which switchTab's replaceState cannot have touched */
  function onHash(e) {
    let h = location.hash;
    try { if (e && e.newURL) h = new URL(e.newURL).hash; } catch (err) { /* keep location.hash */ }
    const p = parseHash(h);
    if (!p) return;
    const changed = applyHash(p);
    if (state.tab !== TAB) switchTab(TAB);
    else if (changed) render();
    else syncHash();
  }

  /* ─────────────────────────── the kit ipo_hist.js draws with ─────────────────────────── */
  const K = { S, FEEDS, J, hist, perfD, perfPart, loadFeed, rerender, E, tip, na, fin, nil, str, num, sp, pc, ppt, mult, usd, abbr, price, plural, ink, glyph,
    median, quant, sum, posOr, finOr, arr, fmtD, fmtDY, parseD, iso, today, curYear, daysTo, DAY, MON, MK, CCS, MNAME, MSHORT, FLAG, IDX, GICS, KIND, KIND_TIP, HM, Y0,
    flag, tvHref, tvA, idxLabel, sect, ul, dl, building, dtable, TCOL, fText, gfilter, scopeTip, bar, sbar, retCell, moneyCell, secChip, encF, mktFv, MKT_FG, PRE_USD, PRE_VAL, PRE_RET, WASH, trimN, QUIET_LAB, QUIET_TIP, ruleTip };

  /* ─────────────────────────── install: all of it, or none of it ─────────────────────────── */
  try {
    TABS[TAB] = { virtual: true, sources: [], build, custom, file: FEEDS.ipo.file, title: 'IPOs', desc: DESC,
      group: false, hasRvol: false, hasVal: false, hasWatchlist: false, noSector: true };
    wrap.addEventListener('click', onClick);
    wrap.addEventListener('keydown', onKey);
    wrap.addEventListener('input', onInput);
    window.addEventListener('hashchange', onHash);
    window.addEventListener('keydown', onWinKey);
    API.installed = true; API.S = S; API.FEEDS = FEEDS; API.K = K; API.parseHash = parseHash; API.wantHash = wantHash;
    API.ready = () => rerender();
    window.__ipo = API;
  } catch (err) {
    try { delete TABS[TAB]; } catch (e) { /* frozen registry */ }
    try { wrap.removeEventListener('click', onClick); wrap.removeEventListener('keydown', onKey); wrap.removeEventListener('input', onInput); window.removeEventListener('hashchange', onHash); window.removeEventListener('keydown', onWinKey); } catch (e) { /* nothing bound */ }
    API.installed = false;
    console.warn('ipo.js: install failed, nothing registered — ' + (err && err.message));
    return;
  }
  /* decoration only — a missing nav button or helper must not undo the install. The nav button opens Now (capture: before switchTab) */
  try { document.querySelectorAll('.nav-item[data-tab="ipo"]').forEach(b => b.addEventListener('click', () => { S.page = 'now'; S.menu = null; }, true)); } catch (e) { /* no nav button */ }
  try { document.querySelectorAll('.nav-item[data-tab="ipo"]').forEach(b => { if (!b.dataset.tip) b.dataset.tip = typeof tipShort === 'function' ? tipShort(DESC) : DESC; }); } catch (e) { /* no nav button */ }

  /* deep link at boot: bootRoute() ran before this file and sent #ipo to Home, so read index.html's stash */
  try {
    let h = typeof window.IPO_BOOT_HASH === 'string' ? window.IPO_BOOT_HASH : '';
    if (!h) { try { const nav = performance.getEntriesByType && performance.getEntriesByType('navigation')[0]; if (nav && nav.name) h = new URL(nav.name).hash; } catch (e) { /* no entry */ } }
    if (!/^#ipo([\/?]|$)/.test(h)) h = location.hash;
    const p = parseHash(h);
    if (p) { applyHash(p); if (state.tab !== TAB) switchTab(TAB); }
  } catch (err) { console.warn('ipo.js: deep link ignored — ' + (err && err.message)); }
})();
