/* seasonality.js — Macro ▸ 📅 Seasonality (2026-10-23). One global: window.seasonTop (the face's customTop),
   plus window.SeasonalityFace for tests. Needs seasonality_kit.js (window.SeasonKit) loaded first.

   WHAT IT ANSWERS: which calendar patterns in ~30 world equity indexes are real enough to act on, which are
   folklore, and what history says from today's date. Owner's starting questions — month / quarter / week
   performance over 30 years, "H1 beats H2", "October is always down" — plus what a trader asks next: is it
   luck (every pattern labelled Holds up / Leans / Noise by one fixed rule, see seasonality_kit.js), is it two
   crashes (median and hit rate beside every mean), does it still work (10Y/20Y/30Y/Full, early vs late half),
   down or just volatile (volatility by month), what now (from-today odds, this year over the seasonal path),
   cycles (US presidential, India elections), same everywhere (cross-market matrix, local vs USD), tradeable
   (simple rules vs buy-and-hold), finer timing (turn of month, weekday, week of year, Santa, January).

   DATA: data/seasonality/index.json (every index: monthly returns, monthly volatility, from-today forward
   returns, per-year daily-derived series) and data/seasonality/d/<id>.json (daily closes, fetched for the
   focus index only). Built by pipeline/build_seasonality.py from TradingView daily closes.

   PAGES: #macro/seasonality/<page> — Summary · Months · Year path · Halves & quarters · Weeks & days ·
   Calendar · Method. app.js carries only the registry lines (TABS.mseason, MACRO_FACES, MACRO_PAGES,
   MACRO_FACE_TAB, curMacroFace, macroRoute, switchTab's face map); this file paints everything inside
   #custom-top. Charts are SVG drawn after the HTML lands (requestAnimationFrame), sized to their container and
   redrawn on resize; colours are the cockpit's CSS tokens, so skins and dark mode repaint for free. */
(function () {
  'use strict';
  const K = window.SeasonKit;
  const FACE = 'seasonality';
  const DIR = (typeof DATA_DIR === 'string' ? DATA_DIR : './data/') + 'seasonality/';
  const SE = { data: undefined, byId: {}, packs: {}, packWait: {}, specs: {}, seq: 0, memo: new Map(),
    regOpen: false, bound: false, ro: null, open: new Set() };
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const MONL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const fin = v => typeof v === 'number' && isFinite(v);

  const PAGES = [
    ['summary', 'Summary', 'The verdict: what history says from today, the patterns that hold up across markets and the ones that are folklore.'],
    ['seasonals', 'Seasonals', 'Each year on its own line from 1 January — this year against the years you pick — with every month’s return lined up underneath.'],
    ['months', 'Months', 'Every index × every month (or quarter, or half) on one matrix, each cell labelled by the evidence rule; click a cell for every year behind it.'],
    ['path', 'Year path', 'The typical path through the year with this year drawn over it, and what followed today’s date in past years — for every index.'],
    ['halves', 'Halves & quarters', 'H1 vs H2 and Nov–Apr vs May–Oct year by year, quarters, the US presidential cycle, and simple calendar rules tested against buy-and-hold.'],
    ['days', 'Weeks & days', 'Week of the year, turn of the month, day of the week, Santa rally, first five days, January barometer, pre-holiday sessions.'],
    ['calendar', 'Calendar', 'Every month of every year as a grid — the raw evidence — and each year’s return beside its worst drop.'],
    ['method', 'Method', 'How the labels are decided, how many tests run and how many false alarms to expect, the data and its caveats.'],
  ];
  const WINS = [['10Y', 'The last 10 complete years.'], ['20Y', 'The last 20 complete years.'],
    ['30Y', 'The last 30 complete years — the default.'], ['Full', 'Every complete year with daily data, back to 1950 at most. Each index starts where its daily history does (shown in the Method page).']];
  const YF = [
    ['all', 'All years', 'Every year in the window.', 'All years'],
    ['us_mid', 'US midterm years', 'Years of the US House/Senate midterm elections (…2014, 2018, 2022). 2026 is one.', 'Midterm yrs'],
    ['us_pre', 'US pre-election years', 'The third year of a presidential term (…2015, 2019, 2023).', 'Pre-election yrs'],
    ['us_elec', 'US election years', 'Presidential election years (…2016, 2020, 2024).', 'Election yrs'],
    ['us_post', 'US post-election years', 'A new term’s first year (…2017, 2021, 2025).', 'Post-election yrs'],
    ['in_elec', 'India election years', 'Years of an Indian general election (1996, 1998, 1999, 2004, 2009, 2014, 2019, 2024).', 'India election yrs'],
    ['prev_up', 'After an up year', 'The index rose over the previous calendar year.', 'After up yrs'],
    ['prev_down', 'After a down year', 'The index fell over the previous calendar year.', 'After down yrs'],
    ['jan_up', 'January was up', 'The index rose in January of that year. January itself is then the condition, not a finding.', 'Jan-up yrs'],
    ['jan_down', 'January was down', 'The index fell in January of that year. January itself is then the condition, not a finding.', 'Jan-down yrs'],
  ];
  const LAB = {
    hold: ['Holds up', '●', 'Holds up: clears the false-discovery control across every test on this screen (q ≤ 0.10), the early and late halves of the years agree, and the median agrees with the average.'],
    lean: ['Leans', '◐', 'Leans: p ≤ 0.10 before the correction for the number of tests, and the two halves of the years agree — worth watching, not worth betting on alone.'],
    noise: ['Noise', '', 'Noise: indistinguishable from chance with this many years.'],
    few: ['Too few years', '·', 'Too few years (under 8) for any verdict.'],
    opp: ['Opposite holds', '●', 'The evidence points the OTHER way from the claim.'],
  };
  /* The folklore and the documented effects the Summary tests on every index. kind says which per-year
     series feeds the test; sign is the direction the claim asserts. */
  const CLAIMS = [
    { id: 'oct', kind: 'raw', k: 10, sign: -1, name: 'October is a down month', page: 'months',
      what: 'October’s own return each year.' },
    { id: 'sep', kind: 'mex', k: 9, sign: -1, name: 'September is the weakest month', page: 'months',
      what: 'September minus the average of the same year’s other eleven months.' },
    { id: 'h1h2', kind: 'h1h2', sign: 1, name: 'The first half beats the second', page: 'halves',
      what: 'Jan–Jun return minus Jul–Dec return, each year.' },
    { id: 'sim', kind: 'sim', sign: 1, name: 'Sell in May: Nov–Apr beats May–Oct', page: 'halves',
      what: 'Nov–Apr return minus the May–Oct return that follows it.' },
    { id: 'dec', kind: 'mex', k: 12, sign: 1, name: 'December is strong', page: 'months',
      what: 'December minus the average of the same year’s other months.' },
    { id: 'tom', kind: 'tom', sign: 1, name: 'Turn-of-month days do the lifting', page: 'days',
      what: 'Average session return on the last day and first three days of each month, minus every other session, each year.' },
    { id: 'santa', kind: 'santa', sign: 1, name: 'There is a Santa Claus rally', page: 'days',
      what: 'Last five sessions of December plus the first two of January, minus a typical seven-session return.' },
    { id: 'janb', kind: 'janb', sign: 1, name: 'As January goes, so goes the year', page: 'days',
      what: 'Feb–Dec return in years January rose, minus years it fell.' },
    { id: 'f5', kind: 'f5', sign: 1, name: 'The first five days set the tone', page: 'days',
      what: 'Rest-of-year return after an up first five sessions, minus after a down start.' },
    { id: 'mon', kind: 'mon', sign: -1, name: 'Mondays are weak', page: 'days',
      what: 'Average Monday return minus the average Tuesday–Friday return, each year.' },
    { id: 'ph', kind: 'ph', sign: 1, name: 'Pre-holiday sessions are strong', page: 'days',
      what: 'Average return on a session before a market holiday minus every other session, each year.' },
  ];

  /* ---------------- preferences (this browser only) ---------------- */
  const P = (() => {
    const d = { ix: 'spx', win: '30Y', ccy: 'local', yf: 'all', metric: 'median', period: 'months', sort: null,
      regions: { 'Americas': true, 'Europe': true, 'Asia-Pacific': true }, cell: null, hy: null, wm: 'mean',
      band: '25', fsort: null, sy: null, sMed: 'on', sCtx: 'off' };
    try { const s = JSON.parse(localStorage.getItem('dash-season') || '{}'); if (s && typeof s === 'object') Object.assign(d, s); } catch (e) { /* private mode */ }
    if (!WINS.some(w => w[0] === d.win)) d.win = '30Y';
    if (!YF.some(w => w[0] === d.yf)) d.yf = 'all';
    return d;
  })();
  function save() {
    try {
      const { ix, win, ccy, yf, metric, period, sort, regions, wm, band, fsort, sy, sMed, sCtx } = P;
      localStorage.setItem('dash-season', JSON.stringify({ ix, win, ccy, yf, metric, period, sort, regions, wm, band, fsort, sy, sMed, sCtx }));
    } catch (e) { /* private mode */ }
  }

  /* ---------------- small text tools ---------------- */
  const E = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const MINUS = '−';
  const sgn = (v, d) => (fin(v) ? (v > 0 ? '+' : v < 0 ? MINUS : '') + Math.abs(v).toFixed(d == null ? 1 : d) : '—');
  const pct = (v, d) => (fin(v) ? sgn(v, d) + '%' : '—');
  const pts = (v, d) => (fin(v) ? sgn(v, d) + ' pts' : '—');
  const hitS = v => (fin(v) ? Math.round(v) + '%' : '—');
  const num = (v, d) => (fin(v) ? v.toFixed(d == null ? 1 : d) : '—');
  const pS = p => (fin(p) ? (p < 0.001 ? '<0.001' : p.toFixed(p < 0.01 ? 3 : 2)) : '—');
  const nOf = (T) => (T ? T.n : 0);
  const ofYears = (T) => (T && fin(T.hit) ? `${Math.round(T.hit * T.n / 100)} of ${T.n} years` : '');
  const fmtDate = s => {
    if (!s) return '—';
    const p = String(s).split('-').map(Number);
    return p.length === 3 ? `${p[2]} ${MON[p[1] - 1]} ${p[0]}` : s;
  };
  /* subtle green / red wash, the cockpit's convention (never a CVD rainbow); scale = the value that saturates */
  function wash(v, scale, tok) {
    if (!fin(v) || !scale) return '';
    const a = Math.min(1, Math.abs(v) / scale);
    if (a < 0.04) return '';
    const t = tok || (v >= 0 ? 'var(--bull)' : 'var(--bear)');
    return `background:color-mix(in srgb, ${t} ${Math.round(6 + a * 24)}%, transparent)`;
  }
  const signTok = v => (v >= 0 ? 'var(--bull)' : 'var(--bear)');

  /* ---------------- data ---------------- */
  function rerender() {
    SE.memo.clear();
    if (typeof render === 'function') { try { render(); } catch (e) { warn('render failed', e); } }
  }
  function warn(msg, e) { try { console.warn('[seasonality] ' + msg, e || ''); } catch (x) { /* ignore */ } }
  function curFace() {
    try { return typeof curMacroFace === 'function' ? curMacroFace() : null; } catch (e) { return null; }
  }
  function load() {
    if (SE.loading) return;
    SE.loading = fetch(DIR + 'index.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => {
        SE.data = (d && Array.isArray(d.indexes) && d.indexes.length) ? d : null;
        SE.byId = {};
        if (SE.data) for (const ix of SE.data.indexes) SE.byId[ix.id] = ix;
        if (SE.data && !SE.byId[P.ix]) P.ix = SE.byId.spx ? 'spx' : SE.data.indexes[0].id;
        if (curFace() === FACE) rerender();
      });
  }
  function pack(id) {
    if (SE.packs[id]) return SE.packs[id];
    if (SE.packWait[id]) return null;
    const ix = SE.byId[id];
    if (!ix) return null;
    SE.packWait[id] = fetch(DIR + (ix.pack || ('d/' + id + '.json')), { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => {
        try { SE.packs[id] = d && d.dt ? K.decodePack(d) : 'error'; } catch (e) { warn('pack decode failed', e); SE.packs[id] = 'error'; }
        if (curFace() === FACE) rerender();
      });
    return null;
  }
  const IX = () => SE.byId[P.ix] || (SE.data && SE.data.indexes[0]);
  const USD = () => P.ccy === 'usd';
  /* every list groups by region (the universe file is not in region order — Canada sits among Asia), keeping the
     file's order inside a region */
  const REGIONS = ['Americas', 'Asia-Pacific', 'Europe'];
  const ordered = () => {
    if (SE.ordered && SE.ordered.src === SE.data) return SE.ordered.list;
    const rk = r => { const i = REGIONS.indexOf(r); return i < 0 ? 9 : i; };
    const list = SE.data.indexes.map((ix, i) => [ix, i]).sort((a, b) => rk(a[0].region) - rk(b[0].region) || a[1] - b[1]).map(a => a[0]);
    SE.ordered = { src: SE.data, list };
    return list;
  };
  const visible = () => ordered().filter(ix => P.regions[ix.region] !== false);
  function rowOf(ix, name, y) {
    const a = ix[name];
    if (!a) return null;
    const i = y - ix.y0;
    return (i >= 0 && i < a.length) ? a[i] : null;
  }
  const mRow = (ix, y, usd) => rowOf(ix, usd && ix.mu ? 'mu' : 'm', y);
  const mv = (ix, y, k, usd) => { const r = mRow(ix, y, usd); return r ? r[k - 1] : null; };
  const full12 = r => !!r && r.length === 12 && r.every(fin);
  const annual = (ix, y, usd) => { const r = mRow(ix, y, usd); return full12(r) ? K.comp(r) : null; };
  function winSpan(ix) {
    const L = SE.data.last_full_year;
    const a = P.win === 'Full' ? ix.y0 : Math.max(ix.y0, L - parseInt(P.win, 10) + 1);
    return [a, L];
  }
  function yfPass(ix, y, usd, yf) {
    switch (yf == null ? P.yf : yf) {
      case 'us_mid': return y % 4 === 2;
      case 'us_pre': return y % 4 === 3;
      case 'us_elec': return y % 4 === 0;
      case 'us_post': return y % 4 === 1;
      case 'in_elec': return (SE.data.in_election_years || []).indexOf(y) >= 0;
      case 'prev_up': { const a = annual(ix, y - 1, usd); return fin(a) && a > 0; }
      case 'prev_down': { const a = annual(ix, y - 1, usd); return fin(a) && a <= 0; }
      case 'jan_up': { const j = mv(ix, y, 1, usd); return fin(j) && j > 0; }
      case 'jan_down': { const j = mv(ix, y, 1, usd); return fin(j) && j <= 0; }
      default: return true;
    }
  }
  const usCycle = y => ['election', 'post-election', 'midterm', 'pre-election'][((y % 4) + 4) % 4];
  const yfName = () => (YF.find(f => f[0] === P.yf) || YF[0])[1];
  const yfShort = () => (YF.find(f => f[0] === P.yf) || YF[0])[3];

  /* Everything per index for the current window / currency / year filter, memoised per render. */
  function V(ix, opt) {
    const yf = opt && opt.yf ? opt.yf : opt && opt.allYears ? 'all' : P.yf;
    const key = ix.id + '|' + P.win + '|' + P.ccy + '|' + yf;
    if (SE.memo.has(key)) return SE.memo.get(key);
    const usd = USD() && !!ix.mu;
    const span = winSpan(ix), ys = [];
    for (let y = span[0]; y <= span[1]; y++) if (yfPass(ix, y, usd, yf)) ys.push(y);
    const rows = ys.map(y => mRow(ix, y, usd));
    const prev = ys.map(y => mRow(ix, y - 1, usd));
    const months = [null], mex = [null], vol = [null];
    for (let k = 1; k <= 12; k++) {
      months[k] = rows.map(r => (r && fin(r[k - 1]) ? r[k - 1] : null));
      mex[k] = rows.map(r => (full12(r) ? r[k - 1] - (r.reduce((s, v) => s + v, 0) - r[k - 1]) / 11 : null));
      vol[k] = ys.map(y => { const r = rowOf(ix, 'v', y); return r && fin(r[k - 1]) ? r[k - 1] : null; });
    }
    const q = [null], qex = [null];
    for (let i = 1; i <= 4; i++) q[i] = rows.map(r => (r ? K.comp(r.slice(3 * i - 3, 3 * i)) : null));
    for (let i = 1; i <= 4; i++) {
      qex[i] = rows.map((r, j) => {
        const all = [1, 2, 3, 4].map(t => q[t][j]);
        if (!all.every(fin)) return null;
        return all[i - 1] - (all.reduce((s, v) => s + v, 0) - all[i - 1]) / 3;
      });
    }
    const h1 = rows.map(r => (r ? K.comp(r.slice(0, 6)) : null));
    const h2 = rows.map(r => (r ? K.comp(r.slice(6, 12)) : null));
    const winter = rows.map((r, j) => (r && prev[j] ? K.comp(prev[j].slice(10, 12).concat(r.slice(0, 4))) : null));
    const summer = rows.map(r => (r ? K.comp(r.slice(4, 10)) : null));
    const yr = rows.map(r => (full12(r) ? K.comp(r) : null));
    const pick = (name, nameU) => ys.map(y => rowOf(ix, usd && nameU && ix[nameU] ? nameU : name, y));
    const fwdRows = pick('fwd', 'fwdu');
    const fwd = (SE.data.horizons || []).map((h, i) => fwdRows.map(r => (r && fin(r[i]) ? r[i] : null)));
    const out = { ix, ys, usd, rows, months, mex, vol, q, qex, h1, h2, winter, summer, yr,
      ydd: pick('ydd', 'yddu'), fwd,
      tom: pick('tom'), santa: pick('santa'), f5: pick('f5'), f5r: pick('f5r'), mon: pick('mon'), ph: pick('ph') };
    SE.memo.set(key, out);
    return out;
  }
  /* typical return over a stretch of `td` sessions: the window's compound annual rate, scaled (all years) */
  function cagr(ix) {
    const v = V(ix, { allYears: true });
    const a = v.yr.filter(fin);
    if (!a.length) return null;
    const g = a.reduce((s, x) => s * (1 + x / 100), 1);
    return (Math.pow(g, 1 / a.length) - 1) * 100;
  }
  function typical(ix, td) {
    const c = cagr(ix);
    return fin(c) && fin(td) ? (Math.pow(1 + c / 100, td / 252) - 1) * 100 : null;
  }
  /* sessions from the anchor to year-end, from the calendar (252 sessions a year) */
  function tdToYe(ix) {
    const a = String(ix.anchor || '').split('-').map(Number);
    if (a.length !== 2) return null;
    const z = K.days(2001, a[0], a[1]), e = K.days(2001, 12, 31);
    return Math.max(0, Math.round((e - z) / 365 * 252));
  }
  const hzTd = (ix, h) => (h.k === 'ye' ? tdToYe(ix) : h.td);

  /* ---------------- tests ---------------- */
  const diff = (a, b) => a.map((x, i) => (fin(x) && fin(b[i]) ? x - b[i] : null));
  function claimTest(c, v) {
    switch (c.kind) {
      case 'raw': return K.test(v.months[c.k]);
      case 'mex': return K.test(v.mex[c.k]);
      case 'h1h2': return K.test(diff(v.h1, v.h2));
      case 'sim': return K.test(diff(v.winter, v.summer));
      case 'tom': case 'mon': case 'ph': return K.test(v[c.kind]);
      case 'santa': {
        const b = typical(v.ix, 7);
        return K.test(v.santa.map(x => (fin(x) && fin(b) ? x - b : null)));
      }
      case 'janb': {
        const out = v.rows.map(r => (full12(r) ? K.comp(r.slice(1)) : null));
        const cond = v.rows.map(r => (r && fin(r[0]) ? r[0] > 0 : null));
        return K.condTest(v.ys, out, cond);
      }
      case 'f5': return K.condTest(v.ys, v.f5r, v.f5.map(x => (fin(x) ? x > 0 : null)));
      default: return null;
    }
  }
  function outcome(T, sign) {
    if (!T || !T.lab) return 'few';
    if (T.lab === 'hold' || T.lab === 'lean') return Math.sign(T.mean) === sign ? T.lab : 'opp';
    return T.lab;
  }
  /* every claim on every visible index, one BH family */
  function claimBoard() {
    const key = 'claims|' + P.win + '|' + P.ccy + '|' + P.yf + '|' + Object.keys(P.regions).filter(r => P.regions[r]).join(',');
    if (SE.memo.has(key)) return SE.memo.get(key);
    const ixs = visible(), all = [], board = {};
    for (const c of CLAIMS) {
      board[c.id] = {};
      for (const ix of ixs) { const T = claimTest(c, V(ix)); board[c.id][ix.id] = T; all.push(T); }
    }
    K.family(all);
    for (const c of CLAIMS) for (const ix of ixs) { const T = board[c.id][ix.id]; if (T) T.out = outcome(T, c.sign); }
    SE.memo.set(key, board);
    return board;
  }
  /* the Months matrix: one BH family over every visible index × column */
  function matrixBoard(period) {
    const per = period || P.period;
    const key = 'matrix|' + P.win + '|' + P.ccy + '|' + P.yf + '|' + per + '|' + Object.keys(P.regions).filter(r => P.regions[r]).join(',');
    if (SE.memo.has(key)) return SE.memo.get(key);
    const ixs = visible(), cols = periodCols(per), all = [], tests = {};
    for (const ix of ixs) {
      const v = V(ix);
      tests[ix.id] = cols.map(c => {
        const T = c.test ? c.test(v) : null;
        if (T) all.push(T);
        return T;
      });
    }
    K.family(all);
    SE.memo.set(key, tests);
    return tests;
  }
  function periodCols(period) {
    const per = period || P.period;
    if (per === 'quarters') {
      return [1, 2, 3, 4].map(i => ({ id: 'q' + i, label: 'Q' + i, long: ['Jan–Mar', 'Apr–Jun', 'Jul–Sep', 'Oct–Dec'][i - 1],
        vals: v => v.q[i], ex: v => v.qex[i], vol: v => avgVol(v, [3 * i - 2, 3 * i - 1, 3 * i]), test: v => K.test(v.qex[i]) }))
        .concat([yearCol()]);
    }
    if (per === 'halves') {
      const h = (id, label, long, a, b, ms) => ({ id, label, long, vals: v => v[a], ex: v => diff(v[a], v[b]),
        vol: v => avgVol(v, ms), test: v => K.test(diff(v[a], v[b])), pair: true });
      return [h('h1', 'H1', 'Jan–Jun', 'h1', 'h2', [1, 2, 3, 4, 5, 6]), h('h2', 'H2', 'Jul–Dec', 'h2', 'h1', [7, 8, 9, 10, 11, 12]),
        h('win', 'Nov–Apr', 'Nov–Apr (winter)', 'winter', 'summer', [11, 12, 1, 2, 3, 4]),
        h('sum', 'May–Oct', 'May–Oct (summer)', 'summer', 'winter', [5, 6, 7, 8, 9, 10]), yearCol()];
    }
    return MON.map((m, i) => ({ id: 'm' + (i + 1), label: m, long: MONL[i], k: i + 1,
      vals: v => v.months[i + 1], ex: v => v.mex[i + 1], vol: v => v.vol[i + 1], test: v => K.test(v.mex[i + 1]) }))
      .concat([yearCol()]);
  }
  function yearCol() {
    return { id: 'yr', label: 'Year', long: 'Calendar year', vals: v => v.yr, ex: () => null,
      vol: v => avgVol(v, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]), test: null };
  }
  function avgVol(v, ms) {
    return v.ys.map((y, j) => {
      const a = ms.map(k => v.vol[k][j]).filter(fin);
      return a.length === ms.length ? K.mean(a) : null;
    });
  }
  const METRICS = [
    ['median', 'Median', 'The middle year: half the years did better, half worse. Not dragged around by one crash.'],
    ['mean', 'Average', 'The arithmetic average across the years — one 1987 can move it a lot; compare with the median.'],
    ['hit', 'Up years', 'Share of years the period closed higher. 50% is a coin flip; an average month is up about 60% of the time.'],
    ['excess', 'vs rest of year', 'The period minus the average of the same year’s other periods, averaged over years — the SEASONAL part, with the year’s general drift taken out. This is what the ● / ◐ labels test.'],
    ['vol', 'Volatility', 'Average annualised volatility of daily moves inside the period (local currency). How rough the ride is, not which way it goes.'],
    ['worst', 'Worst', 'The worst year for the period.'],
    ['best', 'Best', 'The best year for the period.'],
  ];
  function metricVal(col, v, m) {
    const xs = col.vals(v);
    switch (m) {
      case 'median': return K.median(xs);
      case 'mean': return K.mean(xs);
      case 'hit': return K.hit(xs);
      case 'excess': return K.mean(col.ex(v));
      case 'vol': return K.mean(col.vol(v));
      case 'worst': return K.minOf(xs);
      case 'best': return K.maxOf(xs);
      default: return null;
    }
  }
  function metricFmt(m, x) {
    if (m === 'hit') return hitS(x);
    if (m === 'vol') return num(x, 0);
    return sgn(x, 1);
  }
  function metricWash(m, x, period) {
    const sc = period === 'months' ? 1 : period === 'quarters' ? 2 : 3;
    if (m === 'hit') return wash(fin(x) ? x - 50 : null, 30);
    if (m === 'vol') return wash(x, 45, 'var(--amber)');
    if (m === 'excess') return wash(x, 2 * sc);
    if (m === 'worst' || m === 'best') return wash(x, 12 * sc);
    return wash(x, 3 * sc);
  }

  /* ---------------- shared html pieces ---------------- */
  function pill(lab, opts) {
    const L = LAB[lab] || LAB.noise;
    const txt = (opts && opts.text) || L[0];
    return `<span class="se-pill se-${E(lab)}" data-tip="${E((opts && opts.tip) || L[2])}">${L[1] ? `<i>${L[1]}</i>` : ''}${E(txt)}</span>`;
  }
  const glyph = lab => (lab === 'hold' ? '<i class="se-g se-g-hold" aria-label="Holds up">●</i>'
    : lab === 'lean' ? '<i class="se-g se-g-lean" aria-label="Leans">◐</i>' : '');
  function how(html, key) {
    const k = key || 'how';
    return `<details class="se-how" data-se-key="${E(k)}"${SE.open.has(k) ? ' open' : ''}><summary>How to read</summary><div class="se-how-b">${html}</div></details>`;
  }
  function head(title, line, howHtml) {
    return `<div class="se-head"><h3>${title}</h3><p>${line}</p>${howHtml ? how(howHtml, 'how:' + title) : ''}</div>`;
  }
  function tile(t) {
    return `<button type="button" class="se-tile${t.cls ? ' ' + t.cls : ''}"${t.go ? ` data-se-go="${E(t.go)}"` : ''} data-tip="${E(t.tip || '')}">`
      + `<span class="se-tile-k">${E(t.k)}</span><span class="se-tile-v">${t.v}</span>`
      + `<span class="se-tile-s">${t.s || ''}</span>${t.lab ? `<span class="se-tile-l">${t.lab}</span>` : ''}</button>`;
  }
  function statsLine(T, unit) {
    if (!T || !T.n) return '<span class="muted">no years</span>';
    const u = unit || '%';
    const f = x => (u === 'pts' ? pts(x, 2) : u === '%/d' ? sgn(x, 3) + '%' : pct(x, 2));
    return `n ${T.n} · average ${f(T.mean)} · median ${f(T.median)} · above zero ${hitS(T.hit)} · t ${num(T.t, 2)} · p ${pS(T.p)}`
      + (fin(T.q) ? ` · q ${pS(T.q)}` : '') + ` · early half ${f(T.early)} / late half ${f(T.late)}`;
  }
  function chartBox(spec, cls) {
    const id = 'sec' + (++SE.seq);
    SE.specs[id] = spec;
    return `<div class="se-chart${cls ? ' ' + cls : ''}" data-se-chart="${id}" style="height:${spec.boxH || spec.h}px"></div>`;
  }
  function legend(items) {
    return `<div class="se-legend">${items.map(it => `<span><i style="background:${it.c}${it.line ? ';height:2px' : ''}"></i>${E(it.t)}</span>`).join('')}</div>`;
  }
  const yrsText = (v) => {
    const a = v.ys.length ? v.ys[0] : null, b = v.ys.length ? v.ys[v.ys.length - 1] : null;
    return v.ys.length ? `${a}–${b}${P.yf !== 'all' ? ' · ' + E(yfName()) : ''}` : 'no years';
  };

  /* ---------------- charts (SVG, drawn after the HTML lands) ---------------- */
  const NS = 'http://www.w3.org/2000/svg';
  function niceTicks(lo, hi, n) {
    if (!fin(lo) || !fin(hi)) { lo = -1; hi = 1; }
    if (lo === hi) { lo -= 1; hi += 1; }
    const span = hi - lo, step0 = span / (n || 4), mag = Math.pow(10, Math.floor(Math.log10(step0))), err = step0 / mag;
    const step = (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1) * mag;
    const a = Math.floor(lo / step) * step, b = Math.ceil(hi / step) * step, ticks = [];
    for (let v = a; v <= b + step / 2; v += step) ticks.push(Math.abs(v) < step / 1e6 ? 0 : +v.toFixed(10));
    return { lo: a, hi: b, step, ticks };
  }
  const tickFmt = (v, step) => {
    const d = step < 0.1 ? 2 : step < 1 ? 1 : 0;
    return (v > 0 ? '+' : v < 0 ? MINUS : '') + Math.abs(v).toFixed(d);
  };
  function barPath(x, w, y0, y1) {
    const r = Math.max(0, Math.min(3, w / 2, Math.abs(y1 - y0)));
    if (y1 <= y0) return `M${x},${y0}V${y1 + r}Q${x},${y1} ${x + r},${y1}H${x + w - r}Q${x + w},${y1} ${x + w},${y1 + r}V${y0}Z`;
    return `M${x},${y0}V${y1 - r}Q${x},${y1} ${x + r},${y1}H${x + w - r}Q${x + w},${y1} ${x + w},${y1 - r}V${y0}Z`;
  }
  const DRAW = {};
  /* bars: categories along x; numbers on the bars when they fit, otherwise on the extremes only */
  DRAW.bars = (el, s, W) => {
    const H = s.h, n = s.vals.length;
    const subN = s.sub ? 1 : 0;
    const ml = 40, mr = 8, mt = (s.labs ? 30 : 20) + (s.labs && s.ref ? 12 : 0), mb = 20 + subN * 13;
    const pw = Math.max(10, W - ml - mr), ph = Math.max(10, H - mt - mb);
    const fv = s.vals.filter(fin);
    const lo = Math.min(0, ...(fv.length ? fv : [0]), s.ref && fin(s.ref.v) ? s.ref.v : 0);
    const hi = Math.max(0, ...(fv.length ? fv : [0]), s.ref && fin(s.ref.v) ? s.ref.v : 0);
    const T = niceTicks(lo, hi, 4);
    const y = v => mt + ph - (v - T.lo) / (T.hi - T.lo) * ph;
    const band = pw / n, bw = Math.max(2, band - 2);
    const showAll = s.labels !== 'none' && band >= (s.labelMin || 28);
    const order = s.vals.map((v, i) => [v, i]).filter(a => fin(a[0])).sort((a, b) => b[0] - a[0]);
    const ext = new Set(s.labels === 'none' ? [] : order.slice(0, 3).map(a => a[1]).concat(order.slice(-3).map(a => a[1])));
    const catEvery = Math.max(1, Math.ceil((s.catMin || 26) / band));
    let g = `<svg class="se-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${E(s.aria || '')}">`;
    for (const t of T.ticks) {
      g += `<line class="se-grid${t === 0 ? ' se-zero' : ''}" x1="${ml}" x2="${ml + pw}" y1="${y(t)}" y2="${y(t)}"/>`
        + `<text class="se-tick" x="${ml - 6}" y="${y(t) + 3.5}" text-anchor="end">${tickFmt(t, T.step)}${s.unit || ''}</text>`;
    }
    const y0 = y(0);
    s.vals.forEach((v, i) => {
      const x = ml + i * band + (band - bw) / 2, cx = x + bw / 2;
      if (fin(v)) {
        const col = typeof s.color === 'function' ? s.color(v, i) : s.color || signTok(v);
        g += `<path class="se-bar${s.hl && s.hl[i] ? ' se-bar-hl' : ''}" d="${barPath(x, bw, y0, y(v))}" style="fill:${col}"/>`;
        if (showAll || ext.has(i)) {
          const ty = v >= 0 ? y(v) - 4 : y(v) + 11;
          g += `<text class="se-vlab" x="${cx}" y="${ty}" text-anchor="middle">${E(s.fmt ? s.fmt(v) : sgn(v, 1))}</text>`;
        }
      }
      if (s.labs && s.labs[i]) g += `<text class="se-glab" x="${cx}" y="${mt - 18}" text-anchor="middle">${s.labs[i] === 'hold' ? '●' : s.labs[i] === 'lean' ? '◐' : ''}</text>`;
      if (i % catEvery === 0 || (s.hl && s.hl[i])) {
        g += `<text class="se-cat${s.hl && s.hl[i] ? ' se-cat-hl' : ''}" x="${cx}" y="${mt + ph + 14}" text-anchor="middle">${E(s.cats[i])}</text>`;
        if (s.sub && s.sub[i] != null) g += `<text class="se-sub" x="${cx}" y="${mt + ph + 27}" text-anchor="middle">${E(s.sub[i])}</text>`;
      }
      if (s.tips && s.tips[i]) g += `<rect class="se-hit" x="${ml + i * band}" y="${mt - 4}" width="${band}" height="${ph + 8}" data-tip="${E(s.tips[i])}" data-tip-pre=""/>`;
    });
    if (s.ref && fin(s.ref.v)) {
      /* the line runs across the bars; its label sits above the plot with a short orange key, clear of every bar label */
      const ky = s.labs ? 10 : Math.max(8, mt - 9);
      g += `<line class="se-ref" x1="${ml}" x2="${ml + pw}" y1="${y(s.ref.v)}" y2="${y(s.ref.v)}"/>`
        + `<line class="se-ref" x1="${ml + pw - 14}" x2="${ml + pw}" y1="${ky - 3.5}" y2="${ky - 3.5}"/>`
        + `<text class="se-reflab" x="${ml + pw - 18}" y="${ky}" text-anchor="end">${E(s.ref.label)}</text>`;
    }
    el.innerHTML = g + '</svg>';
  };
  /* the seasonal path: band + median + this year (+ filtered median, + one highlighted year), crosshair tooltip */
  /* room on the right for the longest line-end label, never more than a third of the chart */
  const endRoom = (labels, W) => Math.round(Math.min(W / 3, Math.max(40, 10 + 6.4 * Math.max(0, ...labels.map(t => String(t).length)))));
  DRAW.path = (el, s, W) => {
    const H = s.h, ml = 44, mt = 10, mb = 22;
    const mr = endRoom(s.series.filter(se => se.end == null || se.end >= 364).map(se => se.label + ' +00.0%'), W);
    const pw = Math.max(10, W - ml - mr), ph = Math.max(10, H - mt - mb);
    let lo = 0, hi = 0;
    const scan = a => { if (a) for (let i = 0; i < a.length; i++) if (fin(a[i])) { if (a[i] < lo) lo = a[i]; if (a[i] > hi) hi = a[i]; } };
    if (s.band) { scan(s.band.lo); scan(s.band.hi); }
    for (const se of s.series) scan(se.end != null ? Array.from(se.vals).slice(0, se.end + 1) : se.vals);
    const T = niceTicks(lo, hi, 5);
    const x = i => ml + i / 364 * pw, y = v => mt + ph - (v - T.lo) / (T.hi - T.lo) * ph;
    let g = `<svg class="se-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${E(s.aria || 'Seasonal path')}">`;
    for (const t of T.ticks) {
      g += `<line class="se-grid${t === 0 ? ' se-zero' : ''}" x1="${ml}" x2="${ml + pw}" y1="${y(t)}" y2="${y(t)}"/>`
        + `<text class="se-tick" x="${ml - 6}" y="${y(t) + 3.5}" text-anchor="end">${tickFmt(t, T.step)}%</text>`;
    }
    for (let m = 1; m <= 12; m++) {
      const xs = x(K.slot(m, 1));
      g += `<line class="se-vgrid" x1="${xs}" x2="${xs}" y1="${mt}" y2="${mt + ph}"/>`
        + `<text class="se-cat" x="${xs + (pw / 12) / 2}" y="${mt + ph + 15}" text-anchor="middle">${MON[m - 1]}</text>`;
    }
    if (s.band) {
      let d = '';
      for (let i = 0; i < 365; i++) if (fin(s.band.hi[i])) d += (d ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(s.band.hi[i]).toFixed(1);
      for (let i = 364; i >= 0; i--) if (fin(s.band.lo[i])) d += 'L' + x(i).toFixed(1) + ',' + y(s.band.lo[i]).toFixed(1);
      if (d) g += `<path class="se-band" d="${d}Z"/>`;
    }
    if (fin(s.today)) {
      g += `<line class="se-today" x1="${x(s.today)}" x2="${x(s.today)}" y1="${mt}" y2="${mt + ph}"/>`
        + `<text class="se-todaylab" x="${x(s.today) + 4}" y="${mt + 10}">${E(s.todayLabel || 'today')}</text>`;
    }
    const ends = [];
    for (const se of s.series) {
      let d = '';
      const last = se.end != null ? se.end : 364;
      for (let i = 0; i <= last; i++) if (fin(se.vals[i])) d += (d ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(se.vals[i]).toFixed(1);
      if (!d) continue;
      g += `<path class="se-line" d="${d}" style="stroke:${se.color};stroke-width:${se.w || 2}px"/>`;
      if (fin(se.vals[last])) ends.push({ y: y(se.vals[last]), x: x(last), t: se.label + ' ' + sgn(se.vals[last], 1) + '%', c: se.color, at: last });
    }
    /* direct labels at the line ends, nudged apart so they never overlap */
    ends.sort((a, b) => a.y - b.y);
    for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 13) ends[i].y = ends[i - 1].y + 13;
    for (const e of ends) {
      const right = e.at >= 364;
      g += `<text class="se-endlab" x="${right ? ml + pw + 4 : e.x + 6}" y="${e.y + 4}">${E(e.t)}</text>`;
    }
    g += `<line class="se-cross" x1="0" x2="0" y1="${mt}" y2="${mt + ph}" style="display:none"/>`
      + `<rect class="se-over" x="${ml}" y="${mt}" width="${pw}" height="${ph}"/></svg><div class="se-ctip" style="display:none"></div>`;
    el.innerHTML = g;
    const svg = el.querySelector('svg'), cross = el.querySelector('.se-cross'), tip = el.querySelector('.se-ctip');
    const over = el.querySelector('.se-over');
    const move = ev => {
      const r = svg.getBoundingClientRect();
      const px = (ev.clientX - r.left) * (W / r.width);
      const i = Math.max(0, Math.min(364, Math.round((px - ml) / pw * 364)));
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.style.display = '';
      const md = K.slotLabel(i);
      let h = `<b>${md[1]} ${MON[md[0] - 1]}</b>`;
      for (const se of s.series) {
        const last = se.end != null ? se.end : 364;
        if (i <= last && fin(se.vals[i])) h += `<div><i style="background:${se.color}"></i>${E(se.label)} <b>${sgn(se.vals[i], 1)}%</b></div>`;
      }
      if (s.band && fin(s.band.lo[i])) h += `<div class="muted">${E(s.band.label)}: ${sgn(s.band.lo[i], 1)}% to ${sgn(s.band.hi[i], 1)}%</div>`;
      tip.innerHTML = h;
      tip.style.display = 'block';
      const left = (x(i) / W) * r.width;
      tip.style.left = Math.max(0, Math.min(r.width - tip.offsetWidth, left + 12 > r.width - tip.offsetWidth ? left - tip.offsetWidth - 12 : left + 12)) + 'px';
      tip.style.top = '6px';
    };
    over.addEventListener('mousemove', move);
    over.addEventListener('mouseleave', () => { cross.style.display = 'none'; tip.style.display = 'none'; });
  };
  /* lines over an index axis (strategy equity curves) — log scale */
  DRAW.lines = (el, s, W) => {
    const H = s.h, ml = 52, mt = 10, mb = 22;
    const mr = endRoom(s.series.map(se => se.label + ' ×00'), W);
    const pw = Math.max(10, W - ml - mr), ph = Math.max(10, H - mt - mb), n = s.xs.length;
    let lo = Infinity, hi = -Infinity;
    for (const se of s.series) for (const v of se.vals) if (fin(v) && v > 0) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    if (!fin(lo)) { lo = 1; hi = 2; }
    const L = v => Math.log10(v), lt = L(lo), ht = L(hi) === lt ? lt + 1 : L(hi);
    const x = i => ml + (n > 1 ? i / (n - 1) : 0) * pw, y = v => mt + ph - (L(v) - lt) / (ht - lt) * ph;
    let g = `<svg class="se-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${E(s.aria || '')}">`;
    const cand = [0.25, 0.5, 1, 2, 3, 5, 10, 20, 30, 50, 100, 200, 500, 1000];
    const ticks = cand.filter(v => v >= lo * 0.95 && v <= hi * 1.05);
    for (const t of (ticks.length >= 2 ? ticks : [lo, hi])) {
      g += `<line class="se-grid${t === 1 ? ' se-zero' : ''}" x1="${ml}" x2="${ml + pw}" y1="${y(t)}" y2="${y(t)}"/>`
        + `<text class="se-tick" x="${ml - 6}" y="${y(t) + 3.5}" text-anchor="end">${t >= 1 ? '×' + (t % 1 ? t.toFixed(1) : t) : '×' + t}</text>`;
    }
    let lastX = -1e9;
    s.xs.forEach((lab, i) => {
      if (!lab || x(i) - lastX < 44) return;
      lastX = x(i);
      g += `<text class="se-cat" x="${x(i)}" y="${mt + ph + 15}" text-anchor="middle">${E(lab)}</text>`;
    });
    const ends = [];
    for (const se of s.series) {
      let d = '';
      se.vals.forEach((v, i) => { if (fin(v) && v > 0) d += (d ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(v).toFixed(1); });
      g += `<path class="se-line" d="${d}" style="stroke:${se.color};stroke-width:${se.w || 2}px"/>`;
      const lv = se.vals[n - 1];
      if (fin(lv)) ends.push({ y: y(lv), t: se.label + ' ×' + lv.toFixed(lv >= 10 ? 0 : 1) });
    }
    ends.sort((a, b) => a.y - b.y);
    for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 13) ends[i].y = ends[i - 1].y + 13;
    for (const e of ends) g += `<text class="se-endlab" x="${ml + pw + 4}" y="${e.y + 4}">${E(e.t)}</text>`;
    g += `<line class="se-cross" x1="0" x2="0" y1="${mt}" y2="${mt + ph}" style="display:none"/>`
      + `<rect class="se-over" x="${ml}" y="${mt}" width="${pw}" height="${ph}"/></svg><div class="se-ctip" style="display:none"></div>`;
    el.innerHTML = g;
    const svg = el.querySelector('svg'), cross = el.querySelector('.se-cross'), tip = el.querySelector('.se-ctip');
    el.querySelector('.se-over').addEventListener('mousemove', ev => {
      const r = svg.getBoundingClientRect();
      const px = (ev.clientX - r.left) * (W / r.width);
      const i = Math.max(0, Math.min(n - 1, Math.round((px - ml) / pw * (n - 1))));
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.style.display = '';
      let h = `<b>${E(s.full ? s.full[i] : s.xs[i])}</b>`;
      for (const se of s.series) if (fin(se.vals[i])) h += `<div><i style="background:${se.color}"></i>${E(se.label)} <b>×${se.vals[i].toFixed(2)}</b></div>`;
      tip.innerHTML = h; tip.style.display = 'block';
      const left = (x(i) / W) * r.width;
      tip.style.left = Math.max(0, Math.min(r.width - tip.offsetWidth, left + 12 > r.width - tip.offsetWidth ? left - tip.offsetWidth - 12 : left + 12)) + 'px';
      tip.style.top = '6px';
    });
    el.querySelector('.se-over').addEventListener('mouseleave', () => { cross.style.display = 'none'; tip.style.display = 'none'; });
  };
  /* scatter: one dot per year */
  DRAW.scatter = (el, s, W) => {
    const H = s.h, ml = 44, mr = 12, mt = 12, mb = 30;
    const pw = Math.max(10, W - ml - mr), ph = Math.max(10, H - mt - mb);
    const xs = s.pts.map(p => p.x), ys = s.pts.map(p => p.y);
    const TX = niceTicks(Math.min(0, ...xs), Math.max(0, ...xs), 5), TY = niceTicks(Math.min(0, ...ys), Math.max(0, ...ys), 5);
    const x = v => ml + (v - TX.lo) / (TX.hi - TX.lo) * pw, y = v => mt + ph - (v - TY.lo) / (TY.hi - TY.lo) * ph;
    let g = `<svg class="se-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${E(s.aria || '')}">`;
    for (const t of TY.ticks) g += `<line class="se-grid${t === 0 ? ' se-zero' : ''}" x1="${ml}" x2="${ml + pw}" y1="${y(t)}" y2="${y(t)}"/><text class="se-tick" x="${ml - 6}" y="${y(t) + 3.5}" text-anchor="end">${tickFmt(t, TY.step)}%</text>`;
    for (const t of TX.ticks) g += `<line class="se-vgrid${t === 0 ? ' se-zero' : ''}" x1="${x(t)}" x2="${x(t)}" y1="${mt}" y2="${mt + ph}"/><text class="se-tick" x="${x(t)}" y="${mt + ph + 13}" text-anchor="middle">${tickFmt(t, TX.step)}%</text>`;
    g += `<text class="se-axlab" x="${ml + pw}" y="${mt + ph + 26}" text-anchor="end">${E(s.xlab)} →</text>`
      + `<text class="se-axlab" x="${ml + 4}" y="${mt + 10}">↑ ${E(s.ylab)}</text>`;
    for (const p of s.pts) {
      g += `<circle class="se-sdot" cx="${x(p.x)}" cy="${y(p.y)}" r="4.5" style="fill:${p.c || 'var(--accent)'}"/>`
        + `<circle class="se-hitc" cx="${x(p.x)}" cy="${y(p.y)}" r="11" data-tip="${E(p.tip)}" data-tip-pre=""/>`;
      if (p.lab) g += `<text class="se-plab" x="${x(p.x) + 7}" y="${y(p.y) - 6}">${E(p.lab)}</text>`;
    }
    el.innerHTML = g + '</svg>';
  };
  /* each year's return (bar) beside its worst peak-to-trough drop inside the year (dot) */
  DRAW.dd = (el, s, W) => {
    const H = s.h, ml = 44, mr = 10, mt = 16, mb = 22, n = s.years.length;
    const pw = Math.max(10, W - ml - mr), ph = Math.max(10, H - mt - mb);
    const all = s.ret.concat(s.dd).filter(fin);
    const T = niceTicks(Math.min(0, ...all), Math.max(0, ...all), 5);
    const y = v => mt + ph - (v - T.lo) / (T.hi - T.lo) * ph;
    const band = pw / n, bw = Math.max(2, band - 2);
    let g = `<svg class="se-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${E(s.aria || '')}">`;
    for (const t of T.ticks) g += `<line class="se-grid${t === 0 ? ' se-zero' : ''}" x1="${ml}" x2="${ml + pw}" y1="${y(t)}" y2="${y(t)}"/><text class="se-tick" x="${ml - 6}" y="${y(t) + 3.5}" text-anchor="end">${tickFmt(t, T.step)}%</text>`;
    const every = Math.max(1, Math.ceil(30 / band));
    s.years.forEach((yr, i) => {
      const x0 = ml + i * band + (band - bw) / 2, cx = x0 + bw / 2, r = s.ret[i], d = s.dd[i];
      if (fin(r)) g += `<path class="se-bar" d="${barPath(x0, bw, y(0), y(r))}" style="fill:${signTok(r)}"/>`;
      if (fin(d)) g += `<circle class="se-ddot" cx="${cx}" cy="${y(d)}" r="${Math.min(4, Math.max(2.5, bw / 2))}"/>`;
      if (fin(r) && band >= 30) g += `<text class="se-vlab" x="${cx}" y="${r >= 0 ? y(r) - 4 : y(r) + 11}" text-anchor="middle">${sgn(r, 0)}</text>`;
      if (i % every === 0 || i === n - 1) g += `<text class="se-cat" x="${cx}" y="${mt + ph + 15}" text-anchor="middle">${yr}</text>`;
      g += `<rect class="se-hit" x="${ml + i * band}" y="${mt}" width="${band}" height="${ph}" data-tip="${E(`${yr}${s.partial === yr ? ' (so far)' : ''}\nReturn ${pct(r, 1)}\nWorst drop inside the year ${pct(d, 1)}`)}" data-tip-pre=""/>`;
    });
    if (fin(s.medDD)) g += `<line class="se-ref" x1="${ml}" x2="${ml + pw}" y1="${y(s.medDD)}" y2="${y(s.medDD)}"/><text class="se-reflab" x="${ml + pw}" y="${y(s.medDD) + 12}" text-anchor="end">median drop ${pct(s.medDD, 1)}</text>`;
    el.innerHTML = g + '</svg>';
  };
  /* Seasonals: year lines over a month grid, and the month table drawn in the same SVG underneath, so a month's
     cell always sits under its slice of the lines. Hover = crosshair in the plot + the month's column lit
     through plot and table + a tooltip with each year's year-to-date and that month's return. */
  const fillWash = (v, scale) => {
    if (!fin(v) || !scale) return '';
    const a = Math.min(1, Math.abs(v) / scale);
    return a < 0.04 ? '' : `fill:color-mix(in srgb, ${v >= 0 ? 'var(--bull)' : 'var(--bear)'} ${Math.round(8 + a * 30)}%, transparent)`;
  };
  DRAW.seasonals = (el, s, W) => {
    const ml = 62, mt = 10, ph = s.h, rowH = 18;
    const mr = Math.max(64, endRoom(s.lines.filter(l => l.end == null).map(l => l.label + ' +00.0%')
      .concat(s.median ? [s.medLabel + ' +00.0%'] : []), W));
    const pw = Math.max(10, W - ml - mr);
    const axisY = mt + ph + 15, top = mt + ph + 24;
    const H = top + s.rows.length * rowH + 4;
    let lo = 0, hi = 0;
    const scan = (a, end) => {
      if (!a) return;
      const n = end != null ? end + 1 : a.length;
      for (let i = 0; i < n; i++) if (fin(a[i])) { if (a[i] < lo) lo = a[i]; if (a[i] > hi) hi = a[i]; }
    };
    for (const l of s.lines) scan(l.vals, l.end);
    if (s.median) scan(s.median);
    for (const c of s.ctx) scan(c);
    const T = niceTicks(lo, hi, 5);
    const x = i => ml + i / 364 * pw, y = v => mt + ph - (v - T.lo) / (T.hi - T.lo) * ph;
    const mx = [];
    for (let k = 1; k <= 12; k++) mx.push(x(K.slot(k, 1)));
    mx.push(ml + pw);
    const minW = Math.min(...mx.slice(1).map((v, i) => v - mx[i]));
    const dp = minW >= 36 ? 1 : 0;
    let g = `<svg class="se-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${E(s.aria || '')}">`
      + `<rect class="se-colhl" x="0" y="${mt}" width="0" height="${H - mt}" style="display:none"/>`;
    for (const t of T.ticks) {
      g += `<line class="se-grid${t === 0 ? ' se-zero' : ''}" x1="${ml}" x2="${ml + pw}" y1="${y(t)}" y2="${y(t)}"/>`
        + `<text class="se-tick" x="${ml - 6}" y="${y(t) + 3.5}" text-anchor="end">${tickFmt(t, T.step)}%</text>`;
    }
    for (let k = 0; k < 12; k++) {
      g += `<line class="${k % 3 === 0 ? 'se-qgrid' : 'se-vgrid'}" x1="${mx[k]}" x2="${mx[k]}" y1="${mt}" y2="${mt + ph}"/>`
        + `<text class="se-cat" x="${(mx[k] + mx[k + 1]) / 2}" y="${axisY}" text-anchor="middle">${MON[k]}</text>`;
    }
    g += `<text class="se-cat" x="${ml + pw + 6}" y="${axisY}">Year</text>`;
    const pathD = (a, last) => {
      let d = '';
      const n = last != null ? last : 364;
      for (let i = 0; i <= n; i++) if (fin(a[i])) d += (d ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(a[i]).toFixed(1);
      return d;
    };
    for (const c of s.ctx) g += `<path class="se-ctx" d="${pathD(c)}"/>`;
    if (fin(s.today)) g += `<line class="se-today" x1="${x(s.today)}" x2="${x(s.today)}" y1="${mt}" y2="${mt + ph}"/><text class="se-todaylab" x="${x(s.today) + 4}" y="${mt + 10}">today</text>`;
    const ends = [];
    if (s.median) {
      g += `<path class="se-line" d="${pathD(s.median)}" style="stroke:var(--cvc-orange, #d9701a);stroke-width:2px"/>`;
      if (fin(s.median[364])) ends.push({ y: y(s.median[364]), x: ml + pw + 4, t: s.medLabel + ' ' + sgn(s.median[364], 1) + '%' });
    }
    for (const l of s.lines) {
      g += `<path class="se-line" d="${pathD(l.vals, l.end)}" style="stroke:${l.color};stroke-width:${l.w}px"/>`;
      const last = l.end != null ? l.end : 364;
      if (!fin(l.vals[last])) continue;
      if (l.dot) g += `<circle class="se-enddot" cx="${x(last)}" cy="${y(l.vals[last])}" r="5" style="fill:${l.color}"/>`;
      ends.push({ y: y(l.vals[last]), x: last >= 364 ? ml + pw + 4 : x(last) + 9, t: l.label + ' ' + sgn(l.vals[last], 1) + '%' });
    }
    const right = ends.filter(e => e.x >= ml + pw).sort((a, b) => a.y - b.y);
    for (let i = 1; i < right.length; i++) if (right[i].y - right[i - 1].y < 13) right[i].y = right[i - 1].y + 13;
    for (const e of ends) g += `<text class="se-endlab" x="${e.x}" y="${e.y + 4}">${E(e.t)}</text>`;
    s.rows.forEach((r, i) => {
      const ry = top + i * rowH;
      if (r.kind === 'median') g += `<line class="se-tsep" x1="4" x2="${W - 4}" y1="${ry}" y2="${ry}"/>`;
      if (r.color) g += `<rect x="4" y="${ry + 7}" width="11" height="${r.cur ? 4 : 3}" rx="1.5" style="fill:${r.color}"/>`;
      g += `<text class="se-tlab${r.cur ? ' se-tcur' : ''}" x="${r.color ? 19 : 4}" y="${ry + 12.5}">${E(r.label)}</text>`;
      for (let k = 0; k < 12; k++) {
        const vv = r.vals[k], w = mx[k + 1] - mx[k] - 2;
        const st = r.kind === 'up' ? fillWash(fin(vv) ? vv - 50 : null, 30) : fillWash(vv, 6);
        if (st) g += `<rect x="${mx[k] + 1}" y="${ry + 1.5}" width="${Math.max(1, w)}" height="${rowH - 3}" rx="2" style="${st}"/>`;
        if (fin(vv)) g += `<text class="se-tval${r.partial === k + 1 ? ' se-tpart' : ''}" x="${(mx[k] + mx[k + 1]) / 2}" y="${ry + 12.5}" text-anchor="middle">${r.kind === 'up' ? Math.round(vv) + '%' : sgn(vv, dp)}</text>`;
      }
      const tv = r.total;
      g += `<text class="se-tval se-ttot" x="${ml + pw + 6}" y="${ry + 12.5}">${fin(tv) ? (r.kind === 'up' ? Math.round(tv) + '%' : sgn(tv, 1) + '%') : '—'}${r.cur ? ' so far' : ''}</text>`;
    });
    g += `<line class="se-cross" x1="0" x2="0" y1="${mt}" y2="${mt + ph}" style="display:none"/>`
      + `<rect class="se-over" x="${ml}" y="${mt}" width="${pw}" height="${H - mt}"/></svg><div class="se-ctip" style="display:none"></div>`;
    el.innerHTML = g;
    const svg = el.querySelector('svg'), cross = el.querySelector('.se-cross'), tip = el.querySelector('.se-ctip');
    const hl = el.querySelector('.se-colhl'), over = el.querySelector('.se-over');
    over.addEventListener('mousemove', ev => {
      const rc = svg.getBoundingClientRect();
      const px = (ev.clientX - rc.left) * (W / rc.width), py = (ev.clientY - rc.top) * (H / rc.height);
      const i = Math.max(0, Math.min(364, Math.round((px - ml) / pw * 364)));
      const md = K.slotLabel(i), k = md[0] - 1;
      hl.setAttribute('x', mx[k]); hl.setAttribute('width', mx[k + 1] - mx[k]); hl.style.display = '';
      const inPlot = py <= mt + ph;
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.style.display = inPlot ? '' : 'none';
      let h = `<b>${inPlot ? md[1] + ' ' : ''}${MONL[k]}</b>`;
      for (const r of s.rows) {
        if (r.kind === 'up') { h += `<div class="muted">${MON[k]} rose in ${fin(r.vals[k]) ? Math.round(r.vals[k]) + '%' : '—'} of the window’s years</div>`; continue; }
        if (r.kind === 'median') {
          h += `<div><i style="background:var(--cvc-orange, #d9701a)"></i>Median ${MON[k]} <b>${pct(r.vals[k], 1)}</b>`
            + (s.median && inPlot && fin(s.median[i]) ? ` · path ${sgn(s.median[i], 1)}%` : '') + '</div>';
          continue;
        }
        const ln = s.lines.find(l => l.y === r.y);
        const ytd = ln && inPlot && (ln.end == null || i <= ln.end) && fin(ln.vals[i]) ? ln.vals[i] : null;
        h += `<div><i style="background:${r.color}"></i>${E(r.label)} ${MON[k]} <b>${pct(r.vals[k], 1)}</b>${r.partial === k + 1 ? ' so far' : ''}`
          + (fin(ytd) ? ` · year to date ${sgn(ytd, 1)}%` : '') + '</div>';
      }
      tip.innerHTML = h;
      tip.style.display = 'block';
      const left = (x(i) / W) * rc.width;
      tip.style.left = Math.max(0, Math.min(rc.width - tip.offsetWidth, left + 14 > rc.width - tip.offsetWidth ? left - tip.offsetWidth - 14 : left + 14)) + 'px';
      tip.style.top = '6px';
    });
    over.addEventListener('mouseleave', () => { cross.style.display = 'none'; tip.style.display = 'none'; hl.style.display = 'none'; });
  };
  function paintCharts() {
    const els = document.querySelectorAll('#custom-top [data-se-chart]');
    for (const el of els) {
      const s = SE.specs[el.dataset.seChart];
      if (!s || !DRAW[s.type]) continue;
      const w = Math.floor(el.clientWidth);
      if (w < 40) continue;
      if (el.dataset.seW === String(w) && el.firstChild) continue;
      try { DRAW[s.type](el, s, w); el.dataset.seW = String(w); } catch (e) { warn('chart ' + s.type + ' failed', e); el.innerHTML = '<div class="muted">chart unavailable</div>'; }
    }
    if (!SE.ro && typeof ResizeObserver === 'function') {
      let tm = null;
      SE.ro = new ResizeObserver(() => { clearTimeout(tm); tm = setTimeout(paintCharts, 120); });
      const host = document.getElementById('custom-top');
      if (host) SE.ro.observe(host);
    }
  }

  /* ---------------- page: Summary ---------------- */
  /* strongest / weakest month by the seasonal (vs-rest-of-year) average, labelled from the Months matrix family
     so a month reads the same on the Summary as in its matrix cell */
  function bestWorst(v) {
    const row = matrixBoard('months')[v.ix.id];
    const ex = [];
    for (let k = 1; k <= 12; k++) ex.push({ k, T: (row && row[k - 1]) || K.test(v.mex[k]), raw: K.test(v.months[k]) });
    if (!row) K.family(ex.map(e => e.T));
    const s = ex.slice().sort((a, b) => (b.T.mean || 0) - (a.T.mean || 0));
    return { all: ex, best: s[0], worst: s[s.length - 1] };
  }
  function volRatio(v, ks) {
    const all = [];
    for (let k = 1; k <= 12; k++) all.push(K.mean(v.vol[k]));
    const base = K.mean(all), m = K.mean(ks.map(k => K.mean(v.vol[k])));
    return fin(base) && fin(m) && base > 0 ? m / base : null;
  }
  function fwdTests(ix, v) {
    const H = SE.data.horizons || [];
    const tests = H.map((h, i) => {
      const b = typical(ix, hzTd(ix, h));
      const T = K.test(v.fwd[i].map(x => (fin(x) && fin(b) ? x - b : null)));
      T.raw = K.test(v.fwd[i]); T.base = b; T.h = h;
      return T;
    });
    K.family(tests);
    return tests;
  }
  function pathStats(ix, usd) {
    const Pk = SE.packs[ix.id];
    if (!Pk || Pk === 'error') return null;
    const mkey = 'path|' + ix.id + '|' + (usd ? 1 : 0) + '|' + P.win + '|' + P.yf + '|' + P.band;
    if (SE.memo.has(mkey)) return SE.memo.get(mkey);
    const dl = K.daily(Pk, usd && !!Pk.cu);
    const v = V(ix);
    const ys = v.ys.filter(y => dl.path.has(y));
    const allYs = V(ix, { allYears: true }).ys.filter(y => dl.path.has(y));
    const qband = P.band === '10' ? [0.1, 0.9] : [0.25, 0.75];
    const agg = (yrs) => {
      const med = new Float64Array(365).fill(NaN), lo = new Float64Array(365).fill(NaN), hi = new Float64Array(365).fill(NaN);
      if (!yrs.length) return { med, lo, hi, n: 0 };
      for (let s = 0; s < 365; s++) {
        const a = [];
        for (const y of yrs) { const g = dl.path.get(y); if (fin(g[s])) a.push(g[s]); }
        a.sort((p, q) => p - q);
        med[s] = K.qs(a, 0.5); lo[s] = K.qs(a, qband[0]); hi[s] = K.qs(a, qband[1]);
      }
      return { med, lo, hi, n: yrs.length };
    };
    const cy = SE.data.cur_year;
    const cur = dl.path.get(cy) || null, curEnd = dl.pathEnd.get(cy);
    const res = { dl, ys, allYs, sel: agg(ys), all: agg(allYs), cur, curEnd, cy };
    SE.memo.set(mkey, res);
    return res;
  }
  function pathChart(ix, h, opts) {
    const usd = USD() && !!ix.mu;
    const ps = pathStats(ix, usd);
    if (!ps) {
      pack(ix.id);
      return `<div class="se-wait" style="height:${h}px">${SE.packs[ix.id] === 'error' ? 'Daily history for this index failed to load.' : 'Loading daily history…'}</div>`;
    }
    const series = [], leg = [];
    const filtered = P.yf !== 'all';
    if (filtered) {
      series.push({ label: 'All years', vals: ps.all.med, color: 'var(--cvc-orange, #d9701a)', w: 1.5 });
      series.push({ label: yfShort(), vals: ps.sel.med, color: 'var(--cvc-violet, #6d4fe0)', w: 2 });
      leg.push({ c: 'var(--cvc-orange, #d9701a)', t: `Median, all ${ps.all.n} years`, line: 1 }, { c: 'var(--cvc-violet, #6d4fe0)', t: `Median, ${yfName()} (${ps.sel.n})`, line: 1 });
    } else {
      series.push({ label: 'Median', vals: ps.all.med, color: 'var(--cvc-orange, #d9701a)', w: 2 });
      leg.push({ c: 'var(--cvc-orange, #d9701a)', t: `Median of ${ps.all.n} years`, line: 1 });
    }
    if (opts && opts.hy && ps.dl.path.has(opts.hy) && opts.hy !== ps.cy) {
      series.push({ label: String(opts.hy), vals: ps.dl.path.get(opts.hy), color: 'var(--amber)', w: 1.5 });
      leg.push({ c: 'var(--amber)', t: String(opts.hy), line: 1 });
    }
    if (ps.cur && ps.curEnd >= 0) {
      series.push({ label: String(ps.cy), vals: ps.cur, color: 'var(--accent)', w: 2.5, end: ps.curEnd });
      leg.push({ c: 'var(--accent)', t: `${ps.cy} so far`, line: 1 });
    }
    const bandSrc = filtered ? ps.sel : ps.all;
    leg.push({ c: 'color-mix(in srgb, var(--accent) 22%, transparent)', t: `Middle ${P.band === '10' ? '80' : '50'}% of years` });
    const spec = { type: 'path', h, series, band: { lo: bandSrc.lo, hi: bandSrc.hi, label: `middle ${P.band === '10' ? '80' : '50'}% of years` },
      today: ps.curEnd >= 0 ? ps.curEnd : null, todayLabel: 'today', aria: `${ix.name} seasonal path` };
    return legend(leg) + chartBox(spec);
  }
  function pageSummary() {
    const ix = IX(), v = V(ix), usd = USD() && !!ix.mu;
    const bw = bestWorst(v);
    const board = claimBoard();
    const own = id => (board[id] && board[id][ix.id]) || null;
    const oct = own('oct') || K.test(v.months[10]), octEx = bw.all[9].T;
    const ovr = volRatio(v, [10]);
    const hh = own('h1h2') || K.test(diff(v.h1, v.h2)), sm = own('sim') || K.test(diff(v.winter, v.summer));
    const ft = fwdTests(ix, v);
    const H = SE.data.horizons || [];
    const iYe = H.findIndex(h => h.k === 'ye'), i1m = H.findIndex(h => h.k === '1m'), i3m = H.findIndex(h => h.k === '3m');
    const ye = ft[iYe], m1 = ft[i1m];
    const nm = ix.short || ix.name, anchor = ix.anchor ? fmtAnchor(ix.anchor) : 'today';
    const won = (T, sign) => (T && fin(T.hit) ? Math.round((sign > 0 ? T.hit : 100 - T.hit) * T.n / 100) : 0);
    /* the shaded call: each sentence is a number the page backs up below */
    const s1 = ye && ye.raw.n
      ? `From ${anchor} to year-end, the ${E(nm)} rose in <b>${won(ye.raw, 1)} of ${ye.raw.n}</b> ${P.yf === 'all' ? '' : E(yfName().toLowerCase()) + ' '}years, median <b>${pct(ye.raw.median, 1)}</b> against ${pct(ye.base, 1)} for a typical stretch that long — ${callWord(ye)}.`
      : '';
    const octTxt = `October rose in <b>${ofYears(oct)}</b>, median <b>${pct(oct.median, 1)}</b> — ${oct.median > 0 ? '<b>not a down month</b>' : 'down more often than up'}${fin(ovr) ? `, but its sessions run <b>${ovr.toFixed(1)}×</b> the average month’s volatility${ovr > 1.1 ? ', which is where the reputation comes from' : ''}` : ''}.`;
    const hhTxt = hh && hh.n ? `First half vs second: ${hh.mean > 0 ? 'H1' : 'H2'} led by ${pts(Math.abs(hh.mean), 1)} on average and won ${won(hh, Math.sign(hh.mean) || 1)} of ${hh.n} years — ${labWord(hh.lab || K.verdict(hh, hh.p))}.` : '';
    const cyc = usCycleLine(ix);
    const call = `<div class="se-call"><div class="se-call-k">${E(ix.flag || '')} ${E(ix.name)} · ${E(yrsText(v))}${usd ? ' · in US dollars' : ''}</div>`
      + `<p>${s1}</p><p>${octTxt} ${hhTxt}</p>${cyc ? `<p>${cyc}</p>` : ''}</div>`;
    const octOut = oct.out || outcome(oct, -1);
    const tiles = [
      tile({ k: 'Strongest month', v: MON[bw.best.k - 1], s: `median ${pct(bw.best.raw.median, 1)} · up ${hitS(bw.best.raw.hit)}`,
        lab: pill(bw.best.T.lab), go: 'months', tip: `${MONL[bw.best.k - 1]} beat the same year’s other months by ${pts(bw.best.T.mean, 2)} on average.\n${statsLine(bw.best.T, 'pts')}` }),
      tile({ k: 'Weakest month', v: MON[bw.worst.k - 1], s: `median ${pct(bw.worst.raw.median, 1)} · up ${hitS(bw.worst.raw.hit)}`,
        lab: pill(bw.worst.T.lab), go: 'months', tip: `${MONL[bw.worst.k - 1]} trailed the same year’s other months by ${pts(-bw.worst.T.mean, 2)} on average.\n${statsLine(bw.worst.T, 'pts')}` }),
      tile({ k: '“October is down”', v: octOut === 'hold' || octOut === 'lean' ? 'True' : oct.median > 0 ? 'Myth' : 'Unproven',
        s: `up in ${hitS(oct.hit)} of years · vol ${fin(ovr) ? ovr.toFixed(1) + '×' : '—'} normal`,
        lab: pill(octOut === 'opp' ? 'opp' : octOut === 'hold' || octOut === 'lean' ? octOut : 'noise', { text: octOut === 'opp' ? 'October is UP' : octOut === 'hold' ? 'Holds up' : octOut === 'lean' ? 'Leans' : 'No evidence' }), go: 'months',
        tip: `October’s own return: ${statsLine(oct)}.\nOctober minus the same year’s other months: ${statsLine(octEx, 'pts')} — ${LAB[octEx.lab || 'few'][0]}.` }),
      tile({ k: 'H1 vs H2', v: (hh.mean > 0 ? 'H1 ' : 'H2 ') + pts(Math.abs(hh.mean), 1), s: `H1 won ${won(hh, 1)} of ${hh.n} years`,
        lab: pill(hh.lab || 'few'), go: 'halves', tip: `Each year’s Jan–Jun return minus its Jul–Dec return.\n${statsLine(hh, 'pts')}` }),
      tile({ k: 'Sell in May', v: (sm.mean > 0 ? 'Nov–Apr ' : 'May–Oct ') + pts(Math.abs(sm.mean), 1), s: `Nov–Apr won ${won(sm, 1)} of ${sm.n} years`,
        lab: pill(sm.lab || 'few'), go: 'halves', tip: `Each Nov–Apr return minus the May–Oct return that follows it.\n${statsLine(sm, 'pts')}` }),
      tile({ k: 'Next month from here', v: m1 && m1.raw.n ? pct(m1.raw.median, 1) : '—', s: m1 && m1.raw.n ? `up in ${ofYears(m1.raw)} · typical ${pct(m1.base, 1)}` : '',
        lab: m1 ? pill(m1.lab) : '', go: 'path', tip: m1 ? `The ${H[i1m].td} sessions after ${anchor} in each past year, minus a typical month.\n${statsLine(m1, '%')}` : '' }),
    ].join('');
    const now = nowCards(ix, v, ft, i1m, i3m, iYe);
    const cards = claimCards(board, ix);
    const top = fromTodayShortlist();
    return `<div class="se-tiles">${tiles}</div>${call}`
      + `<div class="se-grid2 se-g64"><div class="se-card"><div class="se-card-h"><b>The year so far against the typical path</b><span class="muted">${E(nm)} · ${E(yrsText(v))}</span></div>${pathChart(ix, 260, { hy: P.hy })}<button type="button" class="se-link" data-se-go="seasonals">Each year on its own line, with every month’s return →</button></div>`
      + `<div class="se-card se-now"><div class="se-card-h"><b>What history says from here</b><span class="muted">${E(anchor)} onward</span></div>${now}</div></div>`
      + `<div class="se-sec"><div class="se-sec-h"><h3>Folklore, tested on ${visible().length} indexes</h3><p>Each claim gets one number per year and the same rule; the strip has one square per index (hover it; ${E(ix.short || ix.name)} is outlined). Ranked by how widely it holds.</p></div><div class="se-claims">${cards}</div></div>`
      + top;
  }
  function fmtAnchor(a) { const p = String(a).split('-').map(Number); return p.length === 2 ? `${p[1]} ${MON[p[0] - 1]}` : a; }
  function callWord(T) {
    if (T.lab === 'hold') return T.mean > 0 ? 'a seasonal tailwind that clears the evidence bar' : 'a seasonal headwind that clears the evidence bar';
    if (T.lab === 'lean') return T.mean > 0 ? 'leaning favourable, not decisive' : 'leaning unfavourable, not decisive';
    if (T.lab === 'few') return 'too few years to call';
    return 'no better than any other stretch';
  }
  function labWord(l) { return l === 'hold' ? 'a pattern that holds up' : l === 'lean' ? 'a lean, not decisive' : l === 'few' ? 'too few years' : 'noise'; }
  function usCycleLine(ix) {
    const cy = SE.data.cur_year, kind = usCycle(cy);
    if (P.yf !== 'all') return '';
    const v = V(ix, { yf: kind === 'midterm' ? 'us_mid' : kind === 'pre-election' ? 'us_pre' : kind === 'election' ? 'us_elec' : 'us_post' });
    const H = SE.data.horizons || [], iYe = H.findIndex(h => h.k === 'ye');
    const T = iYe >= 0 ? K.test(v.fwd[iYe]) : null;
    const yrs = v.ys.slice();
    if (!T || !T.n) return '';
    const yl = yrs.length > 4 ? `${yrs[0]}, ${yrs[1]} … ${yrs[yrs.length - 1]}` : yrs.join(', ');
    return `${cy} is a US <b>${kind}</b> year. In the ${T.n} ${kind} years in this window (${yl}), the ${E(ix.short || ix.name)} rose from ${fmtAnchor(ix.anchor)} to year-end in <b>${ofYears(T)}</b>, median <b>${pct(T.median, 1)}</b>${T.n < K.MIN_N ? ' — too few years to lean on; switch the window to Full for more' : ''}.`;
  }
  function nowCards(ix, v, ft, i1m, i3m, iYe) {
    const out = [];
    const H = SE.data.horizons || [];
    for (const i of [i1m, i3m, iYe]) {
      const T = ft[i];
      if (!T || !T.raw.n) continue;
      out.push({ score: T.lab === 'hold' ? 3 : T.lab === 'lean' ? 2 : 1,
        html: `<div class="se-ncard"><div class="se-ncard-h"><b>${E(H[i].label)}</b>${pill(T.lab)}</div>`
          + `<div class="se-ncard-v">${pct(T.raw.median, 1)}<span> median · up ${ofYears(T.raw)}</span></div>`
          + `<div class="se-ncard-s">typical ${pct(T.base, 1)} · worst ${pct(K.minOf(T.raw.vals), 1)} · best ${pct(K.maxOf(T.raw.vals), 1)}</div></div>` });
    }
    const ps = pathStats(ix, USD() && !!ix.mu);
    if (ps && ps.cur && ps.curEnd >= 0) {
      const s = ps.curEnd, now = ps.cur[s];
      const at = ps.allYs.map(y => ps.dl.path.get(y)[s]).filter(fin).sort((a, b) => a - b);
      const rank = at.filter(x => x < now).length, med = K.qs(at, 0.5);
      const pctile = at.length ? Math.round(100 * rank / at.length) : null;
      out.push({ score: 2.5, html: `<div class="se-ncard"><div class="se-ncard-h"><b>${ps.cy} so far</b><span class="se-pill se-noise">${pctile != null ? pctile + 'th percentile' : ''}</span></div>`
        + `<div class="se-ncard-v">${pct(now, 1)}<span> year to date</span></div>`
        + `<div class="se-ncard-s">median year by this date ${pct(med, 1)} · ${now > med ? 'running ahead of' : 'running behind'} ${rank} of ${at.length} past years’ pace</div></div>` });
    } else if (!SE.packs[ix.id]) pack(ix.id);
    const nm = ix.anchor ? Number(String(ix.anchor).split('-')[0]) : null;
    if (nm) {
      const ks = [nm, nm % 12 + 1];
      const r = volRatio(v, ks);
      if (fin(r)) out.push({ score: r > 1.15 ? 2 : 0.5, html: `<div class="se-ncard"><div class="se-ncard-h"><b>Volatility season</b><span class="se-pill se-noise">${MON[ks[0] - 1]}–${MON[ks[1] - 1]}</span></div>`
        + `<div class="se-ncard-v">${r.toFixed(2)}×<span> the average month’s daily swings</span></div>`
        + `<div class="se-ncard-s">${r > 1.15 ? 'Rougher than usual — the same position size carries more risk here.' : r < 0.9 ? 'Calmer than usual for this index.' : 'About normal for this index.'}</div></div>` });
    }
    out.sort((a, b) => b.score - a.score);
    return out.map(o => o.html).join('') + `<button type="button" class="se-link" data-se-go="path">Every horizon and every index →</button>`;
  }
  function claimCards(board, focus) {
    const ixs = visible();
    const rows = CLAIMS.map(c => {
      const per = ixs.map(ix => ({ ix, T: board[c.id][ix.id] }));
      const cnt = { hold: 0, lean: 0, noise: 0, few: 0, opp: 0 };
      for (const p of per) cnt[(p.T && p.T.out) || 'few']++;
      /* By chance alone about one index in twenty would “hold up”, so three or more is already a finding;
         a third of the tested indexes makes it broad. */
      const tested = per.length - cnt.few, broad = Math.max(3, tested / 3);
      const verdict = cnt.hold >= broad ? ['hold', 'Holds up broadly']
        : cnt.hold >= 3 ? ['hold', `Holds up in ${cnt.hold} markets`]
          : cnt.opp >= broad ? ['opp', 'The opposite holds']
            : cnt.hold + cnt.lean >= broad ? ['lean', 'Leans — mixed']
              : cnt.opp >= 3 ? ['opp', `Opposite in ${cnt.opp} markets`] : ['noise', 'Folklore — noise'];
      const fT = board[c.id][focus.id];
      return { c, per, cnt, verdict, fT, score: cnt.hold * 3 + cnt.lean - cnt.opp * 2 };
    });
    rows.sort((a, b) => b.score - a.score);
    return rows.map(r => {
      const strip = r.per.map(p => {
        const o = (p.T && p.T.out) || 'few';
        return `<span class="se-sq se-sq-${o}${p.ix.id === focus.id ? ' se-sq-me' : ''}" data-se-ix="${E(p.ix.id)}" data-tip="${E(`${p.ix.flag || ''} ${p.ix.name}: ${LAB[o][0]}\n${claimFocusText(r.c, p.T, true)}`)}" data-tip-pre=""></span>`;
      }).join('');
      return `<div class="se-claim" data-se-go="${E(r.c.page)}"><div class="se-claim-h"><b>${E(r.c.name)}</b>${pill(r.verdict[0], { text: r.verdict[1] })}</div>`
        + `<div class="se-claim-n">${E(focus.short || focus.name)}: ${pill((r.fT && r.fT.out) || 'few')} ${claimFocusText(r.c, r.fT)}</div>`
        + `<div class="se-strip">${strip}</div>`
        + `<div class="se-claim-c">holds up in <b>${r.cnt.hold}</b> · leans in ${r.cnt.lean} · opposite in ${r.cnt.opp} · noise in ${r.cnt.noise}${r.cnt.few ? ` · too few years in ${r.cnt.few}` : ''}</div></div>`;
    }).join('');
  }
  function claimFocusText(c, T, plain) {
    if (!T || !T.n) return 'not enough years';
    const b = plain ? s => s : s => `<b>${s}</b>`;
    switch (c.kind) {
      case 'raw': return `October up in ${b(ofYears(T))}, average ${pct(T.mean, 1)}, median ${pct(T.median, 1)}`;
      case 'mex': return `${c.k === 9 ? 'September' : 'December'} vs the year’s other months ${b(pts(T.mean, 2))} on average, ahead in ${ofYears(T)}`;
      case 'h1h2': return `H1 minus H2 ${b(pts(T.mean, 1))} on average; H1 won ${ofYears(T)}`;
      case 'sim': return `Nov–Apr minus May–Oct ${b(pts(T.mean, 1))} on average; winter won ${ofYears(T)}`;
      case 'tom': return `turn-of-month sessions ${b(sgn(T.mean, 3) + '%')} a day better than the rest, in ${ofYears(T)}`;
      case 'mon': return `Mondays ${b(sgn(T.mean, 3) + '%')} a day vs Tue–Fri, worse in ${Math.round((100 - T.hit) * T.n / 100)} of ${T.n} years`;
      case 'ph': return `pre-holiday sessions ${b(sgn(T.mean, 3) + '%')} vs the rest, better in ${ofYears(T)}`;
      case 'santa': return `the 7 sessions beat a typical 7 by ${b(pts(T.mean, 2))}, in ${ofYears(T)}`;
      case 'janb': return `Feb–Dec ${b(pct(T.ma, 1))} after an up January (${T.na} yrs, up ${hitS(T.hitA)}) vs ${pct(T.mb, 1)} after a down one (${T.nb} yrs, up ${hitS(T.hitB)})`;
      case 'f5': return `rest of year ${b(pct(T.ma, 1))} after an up first week (${T.na} yrs) vs ${pct(T.mb, 1)} after a down one (${T.nb} yrs)`;
      default: return '';
    }
  }
  function fromTodayShortlist() {
    const H = SE.data.horizons || [];
    const i3 = H.findIndex(h => h.k === '3m'), iY = H.findIndex(h => h.k === 'ye');
    const rows = visible().map(ix => {
      const v = V(ix), T = K.test(v.fwd[i3]), Y = K.test(v.fwd[iY]);
      return { ix, T, Y };
    }).filter(r => r.T.n >= K.MIN_N);
    rows.sort((a, b) => (b.T.median || 0) - (a.T.median || 0));
    const li = (r) => `<li data-se-ix="${E(r.ix.id)}" data-tip="${E(`${r.ix.name}: next 3 months from ${fmtAnchor(r.ix.anchor)} in each past year — median ${pct(r.T.median, 1)}, up in ${ofYears(r.T)}; to year-end median ${pct(r.Y.median, 1)}, up ${hitS(r.Y.hit)}`)}">`
      + `<span>${E(r.ix.flag || '')} ${E(r.ix.short || r.ix.name)}</span><span class="se-mini" style="${wash(r.T.median, 6)}">${pct(r.T.median, 1)}</span><span class="muted">up ${hitS(r.T.hit)}</span></li>`;
    const top = rows.slice(0, 5), bot = rows.slice(-5).reverse();
    return `<div class="se-sec"><div class="se-sec-h"><h3>Next three months from today’s date, ranked</h3><p>Median return over the 63 sessions that followed this calendar date in each past year (${E(P.win)} window${P.yf !== 'all' ? ', ' + E(yfName().toLowerCase()) : ''}). History, not a forecast.</p></div>`
      + `<div class="se-grid2"><div class="se-card"><div class="se-card-h"><b>Strongest seasonal set-ups</b></div><ol class="se-rank">${top.map(li).join('')}</ol></div>`
      + `<div class="se-card"><div class="se-card-h"><b>Weakest seasonal set-ups</b></div><ol class="se-rank">${bot.map(li).join('')}</ol></div></div>`
      + `<button type="button" class="se-link" data-se-go="path">All ${rows.length} indexes, every horizon →</button></div>`;
  }

  /* ---------------- page: Seasonals (each year on its own line) ----------------
     The owner's ask (2026-10-24, with a TradingView "Seasonals" screenshot): each year as its own line, plus
     "every month return as well". The month table is drawn INSIDE the chart's SVG under the plot, so a month's
     number always sits under its slice of the lines at any width. Colours follow the YEAR, not its position:
     this year is the accent; every other year keeps the slot it was given when picked (P.sy = [[year, slot]]),
     from a palette validated for colour-blind separation in light and dark (aqua, violet, yellow, magenta —
     orange is the median here and green/red mean up/down). Five lines at most; "all years faintly" covers the rest. */
  const SY_COL = ['var(--accent)', 'var(--se-y1, #1baf7a)', 'var(--se-y2, #4a3aa7)', 'var(--se-y3, #eda100)', 'var(--se-y4, #e87ba4)'];
  function syList() {
    const cy = SE.data.cur_year;
    let L = Array.isArray(P.sy) ? P.sy.filter(a => Array.isArray(a) && fin(a[0]) && fin(a[1])) : [];
    if (!L.length) L = [[cy, 0], [cy - 1, 1], [cy - 2, 2]];
    /* a stored list from last year: the old "this year" gives up the accent slot */
    const used = new Set(L.filter(a => a[1] > 0).map(a => a[1]));
    L = L.map(a => {
      if (a[0] === cy) return [cy, 0];
      if (a[1] > 0 && a[1] <= 4) return a;
      const free = [1, 2, 3, 4].find(k => !used.has(k));
      if (!free) return null;
      used.add(free);
      return [a[0], free];
    }).filter(Boolean);
    P.sy = L;
    return L;
  }
  const syColor = (y, slot) => (y === SE.data.cur_year ? SY_COL[0] : SY_COL[Math.max(1, Math.min(4, slot))]);
  function syToggle(y) {
    const cy = SE.data.cur_year, L = syList().slice();
    const i = L.findIndex(a => a[0] === y);
    if (i >= 0) { L.splice(i, 1); P.sy = L.length ? L : [[cy, 0]]; return true; }
    if (y === cy) { L.push([cy, 0]); P.sy = L; return true; }
    const used = new Set(L.map(a => a[1]));
    const free = [1, 2, 3, 4].find(k => !used.has(k));
    if (!free) return false;
    L.push([y, free]);
    P.sy = L;
    return true;
  }
  function syPreset(kind, ix) {
    const cy = SE.data.cur_year, L = SE.data.last_full_year;
    let ys = [];
    if (kind === 'last3') ys = [L, L - 1];
    else if (kind === 'last5') ys = [L, L - 1, L - 2, L - 3];
    else if (kind === 'cycle') { for (let y = L; y >= ix.y0 && ys.length < 4; y--) if ((((y - cy) % 4) + 4) % 4 === 0) ys.push(y); }
    else if (kind === 'extremes') {
      const usd = USD() && !!ix.mu, span = winSpan(ix), a = [];
      for (let y = span[0]; y <= span[1]; y++) { const r = annual(ix, y, usd); if (fin(r)) a.push([y, r]); }
      a.sort((p, q) => q[1] - p[1]);
      if (a.length > 1) ys = [a[0][0], a[a.length - 1][0]];
    }
    P.sy = [[cy, 0]].concat(ys.slice(0, 4).map((y, i) => [y, i + 1]));
  }
  function pageSeasonals() {
    const ix = IX(), cy = SE.data.cur_year, L = SE.data.last_full_year;
    const sel = syList();
    const selSet = new Map(sel.map(a => [a[0], a[1]]));
    const usd0 = USD() && !!ix.mu;
    const chipYears = [];
    for (let y = cy; y >= Math.max(ix.y0, cy - 9); y--) chipYears.push(y);
    /* a picked year older than the last ten gets a chip of its own too, so every line on the chart has one */
    for (const [y] of sel.slice().sort((a, b) => b[0] - a[0])) if (chipYears.indexOf(y) < 0) chipYears.push(y);
    const full = sel.length >= 5;
    const chip = y => {
      const on = selSet.has(y), off = !on && full && y !== cy;
      const sw = on ? `<i class="se-csw" style="background:${syColor(y, selSet.get(y))}"></i>` : '';
      const ret = y === cy ? (usd0 ? ix.ytdu : ix.ytd) : annual(ix, y, usd0);
      return `<button type="button" class="se-chip${on ? ' on' : ''}${off ? ' se-off' : ''}" data-se-sy="${y}" data-tip="${E(`${y}: ${y === cy ? 'year to date' : 'full year'} ${pct(ret, 1)}${off ? ' — five lines at most: clear one first' : on ? ' — click to remove' : ' — click to add'}`)}">${sw}${y}</button>`;
    };
    const older = [];
    for (let y = Math.max(ix.y0, cy - 10); y >= ix.y0; y--) older.push(y);
    const pre = [['last3', 'Last 3', 'This year and the two before it.'], ['last5', 'Last 5', 'This year and the four before it.'],
      ['cycle', `${usCycle(cy)[0].toUpperCase() + usCycle(cy).slice(1)} years`, `This year and the four most recent US ${usCycle(cy)} years — the same point in the presidential cycle.`],
      ['extremes', 'Best & worst', 'This year beside the best and the worst full year of the window.']];
    const ctl = `<div class="se-ctl2"><span class="se-ctl"><span class="se-lab">Years</span>${chipYears.map(chip).join('')}`
      + (older.length ? `<select class="se-sel" data-se-sel="sy" aria-label="Add or remove an earlier year"><option value="" selected>earlier…</option>${older.map(y => `<option value="${y}">${y}${selSet.has(y) ? ' ✓' : ''}</option>`).join('')}</select>` : '') + `</span>`
      + `<span class="se-ctl"><span class="se-lab">Quick</span>${pre.map(p => `<button type="button" class="se-chip" data-se-spre="${p[0]}" data-tip="${E(p[2])}">${E(p[1])}</button>`).join('')}</span>`
      + `<span class="se-ctl"><span class="se-lab">Show</span><button type="button" class="se-chip${P.sMed !== 'off' ? ' on' : ''}" data-se-set="sMed" data-se-val="${P.sMed !== 'off' ? 'off' : 'on'}" data-tip="The median path of the window’s years (orange) and the median month in the table.">Median</button>`
      + `<button type="button" class="se-chip${P.sCtx === 'on' ? ' on' : ''}" data-se-set="sCtx" data-se-val="${P.sCtx === 'on' ? 'off' : 'on'}" data-tip="Every other year of the window as a faint grey line, for the spread.">All years faintly</button></span></div>`;
    const hd = head('Seasonals — each year on its own line', 'Every line starts at 0% on 1 January. The table under the chart is aligned with it: each month’s return sits under its slice of the lines, with the full year (or this year so far) on the right. Hover anywhere to read a day and its month.',
      '<p><b>Reading the lines:</b> a line’s height on a date is the return from the previous year-end to that date. A line that dips and recovers inside a month shows up as a small number in that month’s cell even though the path swung a lot.</p><p><b>Reading the table:</b> green = the month rose, red = it fell, deeper = bigger. The Median and Up % rows describe the toolbar’s window (and Years filter) — the typical month, and how often it rose. The current month is in italics while it is still running.</p><p>Colours follow the year: this year is always blue; any other year keeps its colour while it stays picked.</p>');
    const Pk = SE.packs[ix.id];
    if (!Pk || Pk === 'error') {
      pack(ix.id);
      return hd + ctl + `<div class="se-wait" style="height:300px">${Pk === 'error' ? 'Daily history for this index failed to load.' : 'Loading daily history…'}</div>`;
    }
    const usd = USD() && !!Pk.cu;
    const dl = K.daily(Pk, usd);
    const v = V(ix);
    const drawOrder = sel.slice().sort((a, b) => (a[0] === cy) - (b[0] === cy) || a[0] - b[0]);
    const lines = drawOrder.filter(([y]) => dl.path.has(y)).map(([y, sl]) => ({
      y, label: String(y), color: syColor(y, sl), w: y === cy ? 2.75 : 1.75, vals: dl.path.get(y),
      end: y === cy ? dl.pathEnd.get(y) : null, dot: y === cy }));
    let median = null;
    if (P.sMed !== 'off') { const ps = pathStats(ix, usd); median = ps ? (P.yf !== 'all' ? ps.sel.med : ps.all.med) : null; }
    const ctx = P.sCtx === 'on' ? v.ys.filter(y => dl.path.has(y) && !selSet.has(y)).map(y => dl.path.get(y)) : [];
    const rowsSel = sel.slice().sort((a, b) => b[0] - a[0]).map(([y, sl]) => {
      const r = mRow(ix, y, usd0) || [];
      const isCur = y === cy;
      return { kind: 'year', y, label: String(y), color: syColor(y, sl), cur: isCur,
        vals: Array.from({ length: 12 }, (_, k) => (fin(r[k]) ? r[k] : null)),
        total: isCur ? (usd0 ? ix.ytdu : ix.ytd) : annual(ix, y, usd0), partial: isCur ? ix.cur_partial_month : null };
    });
    const medM = [], upM = [];
    for (let k = 1; k <= 12; k++) { medM.push(K.median(v.months[k])); upM.push(K.hit(v.months[k])); }
    const rows = rowsSel.concat([
      { kind: 'median', label: 'Median', vals: medM, total: K.median(v.yr) },
      { kind: 'up', label: 'Up %', vals: upM, total: K.hit(v.yr) }]);
    const curEnd = dl.pathEnd.get(cy);
    /* the box holds the plot AND the table: 10 top + plot + 24 axis + 18 a row + 4 */
    const spec = { type: 'seasonals', h: 300, boxH: 10 + 300 + 24 + rows.length * 18 + 4, lines, ctx, median, rows, today: fin(curEnd) && curEnd >= 0 ? curEnd : null,
      medLabel: P.yf !== 'all' ? yfShort() : 'Median', aria: `${ix.name}: each year from 1 January, with monthly returns` };
    /* one line of plain reading: this year's months against the typical month */
    let note = '';
    const cur = rowsSel.find(r => r.cur);
    if (cur) {
      const done = cur.vals.map((x, k) => ({ x, k })).filter(o => fin(o.x) && o.k + 1 !== cur.partial);
      const beat = done.filter(o => fin(medM[o.k]) && o.x > medM[o.k]).length;
      const best = done.slice().sort((a, b) => b.x - a.x)[0], worst = done.slice().sort((a, b) => a.x - b.x)[0];
      if (done.length) note = `<b>${cy} so far:</b> ${beat} of ${done.length} finished months beat the median month for ${MON[0]}–${MON[done.length - 1]}`
        + (best ? `; best ${MONL[best.k]} ${pct(best.x, 1)}, worst ${MONL[worst.k]} ${pct(worst.x, 1)}` : '')
        + `; year to date ${pct(cur.total, 1)} against a median full year of ${pct(K.median(v.yr), 1)}.`;
    }
    return hd + ctl + `<div class="se-card"><div class="se-card-h"><b>${E(ix.flag || '')} ${E(ix.name)} — each year from 1 January</b><span class="muted">${usd ? 'US dollars' : E(ix.ccy)} · median rows: ${E(yrsText(v))}</span></div>`
      + chartBox(spec, 'se-seas') + (note ? `<div class="se-foot">${note}</div>` : '') + `</div>`;
  }

  /* ---------------- page: Months ---------------- */
  function pageMonths() {
    const ix = IX(), v = V(ix);
    const tests = matrixBoard();
    const cols = periodCols();
    const fT = tests[ix.id] || [];
    const prof = P.period === 'months' ? 12 : P.period === 'quarters' ? 4 : 4;
    const pc = cols.slice(0, prof);
    const mm = P.metric === 'mean' ? 'mean' : 'median';
    const bars = pc.map(c => metricVal(c, v, mm));
    const tips = pc.map((c, i) => {
      const xs = c.vals(v), T = fT[i];
      return `${ix.short || ix.name} · ${c.long}\nMedian ${pct(K.median(xs), 2)} · average ${pct(K.mean(xs), 2)}\nUp in ${ofYears(K.test(xs))}\nWorst ${pct(K.minOf(xs), 1)} · best ${pct(K.maxOf(xs), 1)}`
        + (T ? `\nvs rest of year ${pts(T.mean, 2)} · ${LAB[T.lab || 'few'][0]} (p ${pS(T.p)}, q ${pS(T.q)})` : '');
    });
    const sub = pc.map(c => 'up ' + hitS(K.hit(c.vals(v))));
    const vols = pc.map(c => K.mean(c.vol(v)));
    const profile = `<div class="se-grid2 se-g64"><div class="se-card"><div class="se-card-h"><b>${E(ix.flag || '')} ${E(ix.name)} — ${mm} return by ${P.period === 'months' ? 'month' : P.period === 'quarters' ? 'quarter' : 'half'}</b><span class="muted">${E(yrsText(v))}</span></div>`
      + chartBox({ type: 'bars', h: 230, cats: pc.map(c => c.label), vals: bars, sub, labs: pc.map((c, i) => (fT[i] && (!c.pair || fT[i].mean > 0) ? fT[i].lab : null)), tips, fmt: x => sgn(x, 1), unit: '%', aria: 'Return by period' })
      + `<div class="se-foot">Bars: ${mm} return. Under each bar: share of years it was up. ● / ◐ above a bar: the period beats or trails the rest of the year by more than chance (rule on the Method page).</div></div>`
      + `<div class="se-card"><div class="se-card-h"><b>Volatility by ${P.period === 'months' ? 'month' : 'period'}</b><span class="muted">annualised, local currency</span></div>`
      + chartBox({ type: 'bars', h: 230, cats: pc.map(c => c.label), vals: vols, color: 'var(--amber)', fmt: x => num(x, 0), labels: 'all', labelMin: 30, unit: '',
        ref: { v: K.mean(vols), label: 'average ' + num(K.mean(vols), 0) }, tips: pc.map((c, i) => `${c.long}: average annualised volatility ${num(vols[i], 1)}%`), aria: 'Volatility by period' })
      + `<div class="se-foot">Higher bar = rougher ride. A month can be volatile without being down — October is the usual example.</div></div></div>`;
    const ctl = `<div class="se-ctl2"><span class="se-ctl"><span class="se-lab">Period</span>${[['months', 'Months'], ['quarters', 'Quarters'], ['halves', 'Halves']].map(([k, l]) => `<button type="button" class="se-chip${P.period === k ? ' on' : ''}" data-se-set="period" data-se-val="${k}">${l}</button>`).join('')}</span>`
      + `<span class="se-ctl"><span class="se-lab">Show</span>${METRICS.map(m => `<button type="button" class="se-chip${P.metric === m[0] ? ' on' : ''}" data-se-set="metric" data-se-val="${m[0]}" data-tip="${E(m[2])}">${m[1]}</button>`).join('')}</span></div>`;
    return head('Months, quarters and halves — every index', 'Each cell is one index’s figure for one period over the window; ● holds up, ◐ leans (tested as “this period minus the rest of the same year”). Click a cell for every year behind it.',
      `<p><b>Reading across a row</b> gives one market’s calendar; <b>reading down a column</b> asks whether a month behaves the same way everywhere. The shading is the number, faintly — green up, red down.</p><p><b>Why “vs rest of year”?</b> Markets rise on average, so most months are positive. The seasonal question is whether a month does better or worse than the same year’s other months. That difference, one number per year, is what the labels test.</p><p><b>How many false alarms to expect:</b> this matrix runs ${Object.keys(tests).length * cols.filter(c => c.test).length} tests. At a plain 5% threshold about ${Math.round(Object.keys(tests).length * cols.filter(c => c.test).length * 0.05)} would “pass” by luck; the ● label corrects for that.</p>`)
      + profile + ctl + matrixHtml(tests, cols) + cellDetail(tests, cols);
  }
  function matrixHtml(tests, cols) {
    const ixs = visible();
    const m = P.metric;
    let rows = ixs.map(ix => {
      const v = V(ix);
      return { ix, v, vals: cols.map(c => metricVal(c, v, m)), T: tests[ix.id] || [] };
    });
    const sc = P.sort && P.sort.period === P.period && P.sort.metric === m ? P.sort : null;
    if (sc) rows.sort((a, b) => ((fin(b.vals[sc.col]) ? b.vals[sc.col] : -1e9) - (fin(a.vals[sc.col]) ? a.vals[sc.col] : -1e9)) * (sc.dir === 'asc' ? -1 : 1));
    const regs = REGIONS;
    const regPop = SE.regOpen ? `<div class="se-pop" data-se-pop="1">${regs.map(r => `<label><input type="checkbox" data-se-reg="${E(r)}"${P.regions[r] !== false ? ' checked' : ''}> ${E(r)}</label>`).join('')}</div>` : '';
    const hdr = `<tr><th class="se-ixh"><button type="button" class="se-thbtn" data-se-regbtn="1" data-tip="Filter by region (tick boxes).">Index ▾</button>${regPop}</th>`
      + cols.map((c, i) => `<th><button type="button" class="se-thbtn${sc && sc.col === i ? ' on' : ''}" data-se-sort="${i}" data-tip="${E(c.long + ' — click to rank the indexes by this column')}">${E(c.label)}${sc && sc.col === i ? (sc.dir === 'asc' ? ' ▲' : ' ▼') : ''}</button></th>`).join('') + '</tr>';
    let body = '', lastReg = null;
    for (const r of rows) {
      if (!sc && r.ix.region !== lastReg) { body += `<tr class="se-reg"><td colspan="${cols.length + 1}">${E(r.ix.region)}</td></tr>`; lastReg = r.ix.region; }
      const me = r.ix.id === P.ix;
      body += `<tr class="${me ? 'se-me' : ''}"><td class="se-ixc"><button type="button" class="se-ixbtn" data-se-ix="${E(r.ix.id)}" data-tip="${E(`${r.ix.name} (${r.ix.country}) · ${r.ix.sym} · ${r.v.ys.length} years in this view · ${r.ix.ret === 'total' ? 'total-return index (dividends in)' : 'price index'}${r.ix.note ? ' · ' + r.ix.note : ''}`)}">${E(r.ix.flag || '')} ${E(r.ix.short || r.ix.name)}</button><span class="se-n">${r.v.ys.length}y</span></td>`
        + cols.map((c, i) => {
          const T = r.T[i], x = r.vals[i];
          let lab = T && T.lab;
          if (c.pair && T && (lab === 'hold' || lab === 'lean')) lab = T.mean > 0 ? lab : null;
          const sel = P.cell && P.cell.ix === r.ix.id && P.cell.col === c.id;
          return `<td class="se-cell${sel ? ' se-sel' : ''}" style="${metricWash(m, x, P.period)}" data-se-cell="${E(r.ix.id)}|${E(c.id)}">${metricFmt(m, x)}${glyph(lab)}</td>`;
        }).join('') + '</tr>';
    }
    const med = cols.map((c, i) => K.median(rows.map(r => r.vals[i])));
    const cnt = cols.map((c, i) => rows.filter(r => r.T[i] && (r.T[i].lab === 'hold')).length);
    const up = cols.map((c, i) => rows.filter(r => fin(r.vals[i]) && (m === 'hit' ? r.vals[i] > 50 : r.vals[i] > 0)).length);
    const foot = `<tr class="se-ft"><td>Median of indexes</td>${med.map(x => `<td style="${metricWash(m, x, P.period)}">${metricFmt(m, x)}</td>`).join('')}</tr>`
      + `<tr class="se-ft"><td>${m === 'vol' ? 'Indexes' : 'Indexes above zero'}</td>${up.map(x => `<td>${m === 'vol' ? rows.length : x + '/' + rows.length}</td>`).join('')}</tr>`
      + `<tr class="se-ft"><td>● holds up</td>${cnt.map((x, i) => `<td>${cols[i].test ? x : ''}</td>`).join('')}</tr>`;
    return `<div class="se-mwrap"><table class="se-matrix"><thead>${hdr}</thead><tbody>${body}</tbody><tfoot>${foot}</tfoot></table></div>`;
  }
  function cellDetail(tests, cols) {
    if (!P.cell) return `<div class="se-hint">Click any cell for the year-by-year evidence behind it.</div>`;
    const ix = SE.byId[P.cell.ix];
    const ci = cols.findIndex(c => c.id === P.cell.col);
    if (!ix || ci < 0) return '';
    const c = cols[ci], v = V(ix), xs = c.vals(v), T = (tests[ix.id] || [])[ci];
    const raw = K.test(xs), ex = c.ex(v);
    const order = v.ys.map((y, i) => ({ y, x: xs[i] })).filter(o => fin(o.x)).sort((a, b) => a.x - b.x);
    const worst = order.slice(0, 3), best = order.slice(-3).reverse();
    const decades = {};
    v.ys.forEach((y, i) => { if (fin(xs[i])) { const d = Math.floor(y / 10) * 10; (decades[d] || (decades[d] = [])).push(xs[i]); } });
    const decTxt = Object.keys(decades).sort().map(d => `${d}s ${pct(K.mean(decades[d]), 1)} (${decades[d].length}y)`).join(' · ');
    const spec = { type: 'bars', h: 210, cats: v.ys.map(String), vals: xs, labels: 'auto', catMin: 34, fmt: x => sgn(x, 1), unit: '%',
      tips: v.ys.map((y, i) => `${y}: ${c.long} ${pct(xs[i], 2)}${fin(ex[i]) ? `\nvs the rest of that year ${pts(ex[i], 2)}` : ''}`),
      ref: fin(raw.median) ? { v: raw.median, label: 'median ' + pct(raw.median, 1) } : null, aria: 'Every year' };
    return `<div class="se-card se-detail" id="se-detail"><div class="se-card-h"><b>${E(ix.flag || '')} ${E(ix.name)} · ${E(c.long)} · every year</b>`
      + `<span>${T ? pill(T.lab) : ''}<button type="button" class="se-x" data-se-close="1" aria-label="Close">×</button></span></div>`
      + chartBox(spec)
      + `<div class="se-dgrid"><div><div class="se-dk">The period itself</div><div>${statsLine(raw)}</div></div>`
      + (T ? `<div><div class="se-dk">Versus the rest of the same year (what the label tests)</div><div>${statsLine(T, 'pts')}</div></div>` : '')
      + `<div><div class="se-dk">Worst years</div><div>${worst.map(o => `${o.y} ${pct(o.x, 1)}`).join(' · ')}</div></div>`
      + `<div><div class="se-dk">Best years</div><div>${best.map(o => `${o.y} ${pct(o.x, 1)}`).join(' · ')}</div></div>`
      + `<div><div class="se-dk">By decade (average)</div><div>${decTxt}</div></div></div></div>`;
  }

  /* ---------------- page: Year path ---------------- */
  function pageYearPath() {
    const ix = IX(), v = V(ix);
    const H = SE.data.horizons || [];
    const ft = fwdTests(ix, v);
    const allV = V(ix, { allYears: true }), ftAll = fwdTests(ix, allV);
    const filtered = P.yf !== 'all';
    const hyChips = [2008, 2020, 2022, SE.data.last_full_year].filter((y, i, a) => a.indexOf(y) === i && y >= ix.y0)
      .map(y => `<button type="button" class="se-chip${P.hy === y ? ' on' : ''}" data-se-hy="${y}">${y}</button>`).join('');
    const yrSel = `<select class="se-sel" data-se-sel="hy" aria-label="Overlay a year"><option value="">any year…</option>${allV.ys.slice().reverse().map(y => `<option value="${y}"${P.hy === y ? ' selected' : ''}>${y}</option>`).join('')}</select>`;
    const pathCard = `<div class="se-card"><div class="se-card-h"><b>${E(ix.flag || '')} ${E(ix.name)} — the year so far against ${E(yrsText(v))}</b>`
      + `<span class="se-ctl"><span class="se-lab">Band</span><button type="button" class="se-chip${P.band !== '10' ? ' on' : ''}" data-se-set="band" data-se-val="25">middle 50%</button><button type="button" class="se-chip${P.band === '10' ? ' on' : ''}" data-se-set="band" data-se-val="10">middle 80%</button></span></div>`
      + pathChart(ix, 330, { hy: P.hy })
      + `<div class="se-foot"><span class="se-ctl"><span class="se-lab">Overlay a year</span>${hyChips}${yrSel}${P.hy ? `<button type="button" class="se-chip" data-se-hy="">clear</button>` : ''}</span></div></div>`;
    const rowsHtml = H.map((h, i) => {
      const T = ft[i], A = ftAll[i];
      return `<tr><td><b>${E(h.label)}</b></td><td style="${wash(T.raw.median, h.k === '1w' ? 2 : 6)}">${pct(T.raw.median, 1)}</td><td>${pct(T.raw.mean, 1)}</td><td>${hitS(T.raw.hit)}</td><td>${pct(K.minOf(T.raw.vals), 1)}</td><td>${pct(K.maxOf(T.raw.vals), 1)}</td><td>${T.raw.n}</td><td>${pct(T.base, 1)}</td><td>${pill(T.lab)}</td>`
        + (filtered ? `<td class="se-sep">${pct(A.raw.median, 1)}</td><td>${hitS(A.raw.hit)}</td><td>${A.raw.n}</td>` : '') + '</tr>';
    }).join('');
    const fwdTbl = `<div class="se-card"><div class="se-card-h"><b>From ${E(fmtAnchor(ix.anchor))} in each past year</b><span class="muted">${E(ix.short || ix.name)} · ${E(yrsText(v))}</span></div>`
      + `<div class="se-mwrap"><table class="se-tbl"><thead><tr><th>Horizon</th><th>Median</th><th>Average</th><th>Up</th><th>Worst</th><th>Best</th><th>Years</th><th data-tip="What the index returns over a stretch this long in an ordinary year: the window’s compound annual rate, scaled to the horizon.">Typical</th><th data-tip="Tested as the from-today return minus the typical return, one number per year, with the six horizons as one family.">Evidence</th>`
      + (filtered ? `<th class="se-sep">All years: median</th><th>Up</th><th>Years</th>` : '') + `</tr></thead><tbody>${rowsHtml}</tbody></table></div>`
      + `<div class="se-foot">Each past year is entered on its last session on or before ${E(fmtAnchor(ix.anchor))} and held for the horizon (1 week = 5 sessions, 1 month = 21, 3 months = 63, 6 months = 126, 12 months = 252). History, not a forecast.</div></div>`;
    return head('Year path — the typical year, this year, and what followed today’s date', 'The orange line is the median path through the year; the band is where the middle of the years ran; blue is this year. Below: what came next from this date, for this index and for all of them.',
      '<p>Each past year is rebased to 0% at the previous year-end close and followed day by day. On every calendar day we take the median across years (orange) and the spread (the band). A year inside the band is an ordinary year; this year’s line outside it is unusual for the date, in either direction.</p><p>Use the <b>Years</b> filter in the toolbar to redraw the path for a subset — US midterm years, after a down year, and so on — and compare it with all years.</p>')
      + pathCard + fwdTbl + fromTodayMatrix();
  }
  function fromTodayMatrix() {
    const H = SE.data.horizons || [];
    let rows = visible().map(ix => {
      const v = V(ix);
      return { ix, v, T: H.map((h, i) => K.test(v.fwd[i])) };
    });
    const fs = P.fsort;
    if (fs != null && H[fs]) rows.sort((a, b) => (fin(b.T[fs].median) ? b.T[fs].median : -1e9) - (fin(a.T[fs].median) ? a.T[fs].median : -1e9));
    let body = '', lastReg = null;
    for (const r of rows) {
      if (fs == null && r.ix.region !== lastReg) { body += `<tr class="se-reg"><td colspan="${H.length + 2}">${E(r.ix.region)}</td></tr>`; lastReg = r.ix.region; }
      const ytd = USD() && r.ix.mu ? r.ix.ytdu : r.ix.ytd;
      body += `<tr class="${r.ix.id === P.ix ? 'se-me' : ''}"><td class="se-ixc"><button type="button" class="se-ixbtn" data-se-ix="${E(r.ix.id)}">${E(r.ix.flag || '')} ${E(r.ix.short || r.ix.name)}</button><span class="se-n">from ${E(fmtAnchor(r.ix.anchor))}</span></td>`
        + `<td style="${wash(ytd, 20)}">${pct(ytd, 1)}</td>`
        + r.T.map((T, i) => `<td class="se-cell2" style="${wash(T.median, H[i].k === '1w' ? 2 : H[i].k === '1m' ? 4 : 8)}" data-tip="${E(`${r.ix.name} · ${H[i].label} from ${fmtAnchor(r.ix.anchor)}\nmedian ${pct(T.median, 2)} · average ${pct(T.mean, 2)}\nup in ${ofYears(T)}\nworst ${pct(K.minOf(T.vals), 1)} · best ${pct(K.maxOf(T.vals), 1)}`)}" data-tip-pre="">${pct(T.median, 1)}<span class="se-up">${hitS(T.hit)}</span></td>`).join('') + '</tr>';
    }
    return `<div class="se-sec"><div class="se-sec-h"><h3>From today’s date, every index</h3><p>Median return after this calendar date in past years, with the share of years that were up beside it. ${P.ccy === 'usd' ? 'In US dollars.' : 'In local currency.'} Click a column to rank.</p></div>`
      + `<div class="se-mwrap"><table class="se-matrix se-fwd"><thead><tr><th class="se-ixh">Index</th><th>${SE.data.cur_year} so far</th>${H.map((h, i) => `<th><button type="button" class="se-thbtn${fs === i ? ' on' : ''}" data-se-fsort="${i}">${E(h.label)}${fs === i ? ' ▼' : ''}</button></th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div></div>`;
  }

  /* ---------------- page: Halves & quarters ---------------- */
  function pageHalves() {
    const ix = IX(), v = V(ix);
    const hh = K.test(diff(v.h1, v.h2)), sm = K.test(diff(v.winter, v.summer));
    K.family([hh, sm]);
    const hd = diff(v.h2, v.h1), sd = diff(v.winter, v.summer);
    const col2 = (a, b) => (x) => (x >= 0 ? a : b);
    const hhChart = chartBox({ type: 'bars', h: 210, cats: v.ys.map(String), vals: hd, labels: 'auto', catMin: 34, fmt: x => sgn(x, 0),
      color: col2('var(--cvc-violet, #6d4fe0)', 'var(--accent)'), unit: '',
      tips: v.ys.map((y, i) => `${y}\nH1 (Jan–Jun) ${pct(v.h1[i], 1)}\nH2 (Jul–Dec) ${pct(v.h2[i], 1)}\nH2 − H1 ${pts(hd[i], 1)}`), aria: 'H2 minus H1 by year' });
    const smChart = chartBox({ type: 'bars', h: 210, cats: v.ys.map(String), vals: sd, labels: 'auto', catMin: 34, fmt: x => sgn(x, 0),
      color: col2('var(--accent)', 'var(--cvc-orange, #d9701a)'), unit: '',
      tips: v.ys.map((y, i) => `Nov ${y - 1} – Apr ${y}: ${pct(v.winter[i], 1)}\nMay – Oct ${y}: ${pct(v.summer[i], 1)}\nWinter − summer ${pts(sd[i], 1)}`), aria: 'Winter minus summer by year' });
    const pts1 = v.ys.map((y, i) => (fin(v.h1[i]) && fin(v.h2[i]) ? { x: v.h1[i], y: v.h2[i], tip: `${y}\nH1 ${pct(v.h1[i], 1)} → H2 ${pct(v.h2[i], 1)}`, lab: Math.abs(v.h1[i]) > 15 || Math.abs(v.h2[i]) > 15 ? String(y) : '' } : null)).filter(Boolean);
    const r = corr(pts1.map(p => p.x), pts1.map(p => p.y));
    const scat = chartBox({ type: 'scatter', h: 250, pts: pts1, xlab: 'H1 return', ylab: 'H2 return', aria: 'H1 vs H2' });
    const half = `<div class="se-grid2 se-g64"><div class="se-card"><div class="se-card-h"><b>Second half minus first half, every year</b>${pill(K.verdict(hh, hh.q))}</div>`
      + legend([{ c: 'var(--cvc-violet, #6d4fe0)', t: 'H2 (Jul–Dec) won' }, { c: 'var(--accent)', t: 'H1 (Jan–Jun) won' }]) + hhChart
      + `<div class="se-foot">H1 beat H2 in ${ofYears(hh)}; on average H1 − H2 = ${pts(hh.mean, 1)} (median ${pts(hh.median, 1)}). ${statsLine(hh, 'pts')}.</div></div>`
      + `<div class="se-card"><div class="se-card-h"><b>Does a good first half predict the second?</b><span class="muted">correlation ${fin(r.r) ? r.r.toFixed(2) : '—'} (p ${pS(r.p)})</span></div>${scat}`
      + `<div class="se-foot">One dot per year. ${fin(r.r) ? (Math.abs(r.r) < 0.2 || r.p > 0.1 ? 'No usable link: H1 says almost nothing about H2.' : r.r > 0 ? 'Good first halves tended to be followed by good second halves.' : 'Good first halves tended to be followed by weaker second halves.') : ''}</div></div></div>`;
    const sim = `<div class="se-card"><div class="se-card-h"><b>Sell in May: Nov–Apr minus the May–Oct that follows, every year</b>${pill(K.verdict(sm, sm.q))}</div>`
      + legend([{ c: 'var(--accent)', t: 'Nov–Apr (winter) won' }, { c: 'var(--cvc-orange, #d9701a)', t: 'May–Oct (summer) won' }]) + smChart
      + `<div class="se-foot">The “Halloween” halves, the version of the H1/H2 idea with the documented history (Bouman & Jacobsen found it in 36 of 37 markets). Winter beat summer in ${ofYears(sm)}; average gap ${pts(sm.mean, 1)}. ${statsLine(sm, 'pts')}.</div></div>`;
    return head('Halves & quarters', 'Calendar halves and the “Sell in May” halves year by year, the quarters, the US presidential cycle, and simple calendar rules against buy-and-hold.',
      '<p>Bars show the gap between the two halves each year, so a run of same-coloured bars is a pattern and a mix is noise. The label above each chart applies the face’s evidence rule to that gap.</p>')
      + half + sim + `<div class="se-grid2">${quarterTable(ix, v)}${cycleGrid(ix)}</div>` + strategyCard(ix, v);
  }
  function corr(a, b) {
    const n = a.length;
    if (n < 4) return { r: null, p: null };
    const ma = K.mean(a), mb = K.mean(b);
    let sab = 0, saa = 0, sbb = 0;
    for (let i = 0; i < n; i++) { sab += (a[i] - ma) * (b[i] - mb); saa += (a[i] - ma) ** 2; sbb += (b[i] - mb) ** 2; }
    const r = saa > 0 && sbb > 0 ? sab / Math.sqrt(saa * sbb) : null;
    const t = fin(r) && Math.abs(r) < 1 ? r * Math.sqrt((n - 2) / (1 - r * r)) : null;
    return { r, p: fin(t) ? K.pT(t, n - 2) : null };
  }
  function quarterTable(ix, v) {
    const tests = [1, 2, 3, 4].map(i => K.test(v.qex[i]));
    K.family(tests);
    const rows = [1, 2, 3, 4].map(i => {
      const T = K.test(v.q[i]), X = tests[i - 1];
      return `<tr><td><b>Q${i}</b> <span class="muted">${['Jan–Mar', 'Apr–Jun', 'Jul–Sep', 'Oct–Dec'][i - 1]}</span></td><td style="${wash(T.median, 6)}">${pct(T.median, 1)}</td><td>${pct(T.mean, 1)}</td><td>${hitS(T.hit)}</td><td>${pct(K.minOf(T.vals), 1)}</td><td>${pct(K.maxOf(T.vals), 1)}</td><td>${pts(X.mean, 1)}</td><td>${pill(X.lab)}</td></tr>`;
    }).join('');
    return `<div class="se-card"><div class="se-card-h"><b>Quarters</b><span class="muted">${E(ix.short || ix.name)} · ${E(yrsText(v))}</span></div><div class="se-mwrap"><table class="se-tbl"><thead><tr><th>Quarter</th><th>Median</th><th>Average</th><th>Up</th><th>Worst</th><th>Best</th><th data-tip="The quarter minus the average of the same year’s other three quarters.">vs rest</th><th>Evidence</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  }
  function cycleGrid(ix) {
    const usd = USD() && !!ix.mu;
    const span = winSpan(ix);
    const kinds = [[1, 'Post-election'], [2, 'Midterm'], [3, 'Pre-election'], [0, 'Election']];
    const cy = SE.data.cur_year, curQ = Math.ceil((Number(String(ix.anchor || '1-1').split('-')[0]) || 1) / 3);
    let body = '';
    for (const [mod, name] of kinds) {
      const ys = [];
      for (let y = span[0]; y <= span[1]; y++) if (((y % 4) + 4) % 4 === mod) ys.push(y);
      const qs = [1, 2, 3, 4].map(i => ys.map(y => { const r = mRow(ix, y, usd); return r ? K.comp(r.slice(3 * i - 3, 3 * i)) : null; }));
      const yrs = ys.map(y => annual(ix, y, usd));
      const isCur = ((cy % 4) + 4) % 4 === mod;
      body += `<tr class="${isCur ? 'se-me' : ''}"><td><b>${name}</b><span class="se-n">${ys.filter(y => fin(annual(ix, y, usd))).length}y</span></td>`
        + qs.map((a, i) => {
          const T = K.test(a), here = isCur && i + 1 === curQ;
          return `<td class="${here ? 'se-here' : ''}" style="${wash(T.median, 6)}" data-tip="${E(`${name} years, Q${i + 1}: median ${pct(T.median, 2)}, average ${pct(T.mean, 2)}, up in ${ofYears(T)}${here ? '\nThis is where ' + cy + ' is now.' : ''}`)}">${pct(T.median, 1)}<span class="se-up">${hitS(T.hit)}</span></td>`;
        }).join('')
        + (() => { const T = K.test(yrs); return `<td style="${wash(T.median, 15)}">${pct(T.median, 1)}<span class="se-up">${hitS(T.hit)}</span></td>`; })() + '</tr>';
    }
    return `<div class="se-card"><div class="se-card-h"><b>US presidential cycle</b><span class="muted">${E(ix.short || ix.name)} · ${span[0]}–${span[1]} · median, with % of years up</span></div>`
      + `<div class="se-mwrap"><table class="se-tbl se-cyc"><thead><tr><th>Year of the term</th><th>Q1</th><th>Q2</th><th>Q3</th><th>Q4</th><th>Year</th></tr></thead><tbody>${body}</tbody></table></div>`
      + `<div class="se-foot">The outlined cell is where ${cy} sits now (a ${usCycle(cy)} year). Only about ${Math.round((span[1] - span[0] + 1) / 4)} years per row in this window — use Full for more.</div></div>`;
  }
  function strategyCard(ix, v0) {
    const usd = USD() && !!ix.mu;
    const span = winSpan(ix);
    const ys = [];
    for (let y = span[0]; y <= span[1]; y++) ys.push(y);
    const rules = [
      { id: 'bh', label: 'Buy & hold', on: () => true, color: 'var(--text)' },
      { id: 'sim', label: 'Nov–Apr only', on: k => k >= 11 || k <= 4, color: 'var(--accent)' },
      { id: 'h2', label: 'H2 only', on: k => k >= 7, color: 'var(--cvc-violet, #6d4fe0)' },
      { id: 'nosep', label: 'Skip September', on: k => k !== 9, color: 'var(--cvc-orange, #d9701a)' },
    ];
    const xs = [], full = [];
    const curves = rules.map(() => [1]);
    xs.push(''); full.push('start of ' + ys[0]);
    const yearly = rules.map(() => []);
    let ok = true;
    for (const y of ys) {
      const r = mRow(ix, y, usd);
      if (!full12(r)) { ok = false; continue; }
      rules.forEach((rl, j) => {
        let g = 1;
        for (let k = 1; k <= 12; k++) {
          const last = curves[j][curves[j].length - 1];
          const nv = rl.on(k) ? last * (1 + r[k - 1] / 100) : last;
          curves[j].push(nv);
          if (rl.on(k)) g *= 1 + r[k - 1] / 100;
        }
        yearly[j].push((g - 1) * 100);
      });
      for (let k = 1; k <= 12; k++) { xs.push(k === 6 ? String(y) : ''); full.push(`end of ${MON[k - 1]} ${y}`); }
    }
    const nY = yearly[0].length;
    if (nY < 3) return '';
    const stat = (j) => {
      const c = curves[j];
      let peak = c[0], mdd = 0;
      for (const x of c) { if (x > peak) peak = x; mdd = Math.min(mdd, x / peak - 1); }
      const cg = (Math.pow(c[c.length - 1], 1 / nY) - 1) * 100;
      const inMk = rules[j].id === 'bh' ? 12 : [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].filter(k => rules[j].on(k)).length;
      const beat = yearly[j].filter((x, i) => x > yearly[0][i]).length;
      return { cg, mdd: mdd * 100, inMk, beat, end: c[c.length - 1] };
    };
    const S = rules.map((r, j) => stat(j));
    const series = rules.map((r, j) => ({ label: r.label, vals: curves[j], color: r.color, w: j === 0 ? 2 : 1.75 }));
    const chart = chartBox({ type: 'lines', h: 260, xs, full, series, aria: 'Calendar rules vs buy and hold' });
    const rowsH = rules.map((r, j) => `<tr><td><i class="se-sw" style="background:${r.color}"></i><b>${E(r.label)}</b></td><td>${pct(S[j].cg, 1)}</td><td>${pct(S[j].mdd, 0)}</td><td>${Math.round(S[j].inMk / 12 * 100)}%</td><td>${fin(S[j].cg) ? pct(S[j].cg / (S[j].inMk / 12), 1) : '—'}</td><td>${j === 0 ? '—' : S[j].beat + ' of ' + nY}</td><td>×${S[j].end.toFixed(S[j].end >= 10 ? 0 : 2)}</td></tr>`).join('');
    return `<div class="se-card"><div class="se-card-h"><b>Simple calendar rules vs buy-and-hold</b><span class="muted">${E(ix.short || ix.name)} · ${ys[0]}–${ys[ys.length - 1]}${ok ? '' : ' (years with a missing month skipped)'}</span></div>`
      + `${chart}<div class="se-mwrap"><table class="se-tbl se-strat"><thead><tr><th>Rule</th><th data-tip="Compound annual growth over the window.">CAGR</th><th data-tip="Worst fall from a month-end peak to a later month-end trough.">Max drop</th><th>Time in market</th><th data-tip="CAGR divided by the share of time invested: what each year actually in the market earned.">Per year invested</th><th>Years beating B&amp;H</th><th>Growth of 1</th></tr></thead><tbody>${rowsH}</tbody></table>`
      + `<div class="se-foot">Out of the market = cash earning 0%; no costs, taxes or dividends (price index${ix.ret === 'total' ? ' — this one is a total-return index, dividends are in' : ''}). The Years filter does not apply here: a rule runs through every year. “Skip September” is chosen with hindsight — September is on the list because it is known to be weak — so its edge is in-sample by construction; check it on the 10Y window and on other indexes before trusting it. A rule that keeps most of the return with less time and a smaller drop is the one worth a look; none of this is a recommendation.</div></div></div>`;
  }

  /* ---------------- page: Weeks & days ---------------- */
  function pageDays() {
    const ix = IX();
    const Pk = SE.packs[ix.id];
    if (!Pk || Pk === 'error') {
      pack(ix.id);
      return head('Weeks & days', 'Week of the year, turn of the month, day of the week and the holiday windows — from daily closes.', '')
        + `<div class="se-wait" style="height:200px">${Pk === 'error' ? 'Daily history for this index failed to load.' : 'Loading daily history…'}</div>`;
    }
    const usd = USD() && !!Pk.cu;
    const dl = K.daily(Pk, usd);
    const v = V(ix);
    const yset = new Set(v.ys);
    /* week of the year */
    const byW = {};
    const byYW = new Map();
    for (const w of dl.weeks) {
      if (!yset.has(w.y)) continue;
      (byW[w.w] || (byW[w.w] = [])).push(w);
      const m = byYW.get(w.y) || {}; m[w.w] = w.r; byYW.set(w.y, m);
    }
    const wkN = Object.keys(byW).map(Number).filter(w => w <= 52).sort((a, b) => a - b);
    const wTests = wkN.map(w => {
      const xs = v.ys.map(y => {
        const m = byYW.get(y);
        if (!m || !fin(m[w])) return null;
        const others = Object.keys(m).filter(k => Number(k) !== w).map(k => m[k]).filter(fin);
        return others.length ? m[w] - K.mean(others) : null;
      });
      return K.test(xs);
    });
    K.family(wTests);
    const curWk = K.isoWeek(K.parseDay(ix.last || SE.data.as_of))[1];
    const wv = wkN.map(w => (P.wm === 'median' ? K.median(byW[w].map(o => o.r)) : K.mean(byW[w].map(o => o.r))));
    const wTips = wkN.map((w, i) => {
      const a = byW[w].map(o => o.r), T = wTests[i];
      return `Week ${w}${w === curWk ? ' (this week)' : ''}\n${P.wm === 'median' ? 'Median' : 'Average'} ${pct(wv[i], 2)} · up in ${ofYears(K.test(a))}\nvs the year’s other weeks ${pts(T.mean, 2)} · ${LAB[T.lab][0]}\nworst ${pct(K.minOf(a), 1)} (${(byW[w].find(o => o.r === K.minOf(a)) || {}).y || ''}) · best ${pct(K.maxOf(a), 1)}`;
    });
    const next = [];
    for (let k = 0; k < 4; k++) {
      const w = ((curWk - 1 + k) % 52) + 1, i = wkN.indexOf(w);
      if (i >= 0) next.push(`<span class="se-wk"><b>W${w}</b> ${pct(wv[i], 2)} <span class="muted">up ${hitS(K.hit(byW[w].map(o => o.r)))}</span>${glyph(wTests[i].lab)}</span>`);
    }
    const weekCard = `<div class="se-card"><div class="se-card-h"><b>Week of the year — ${P.wm === 'median' ? 'median' : 'average'} return</b><span class="se-ctl"><button type="button" class="se-chip${P.wm !== 'median' ? ' on' : ''}" data-se-set="wm" data-se-val="mean">Average</button><button type="button" class="se-chip${P.wm === 'median' ? ' on' : ''}" data-se-set="wm" data-se-val="median">Median</button></span></div>`
      + chartBox({ type: 'bars', h: 230, cats: wkN.map(w => (w % 4 === 1 ? 'W' + w : '')), vals: wv, labs: wTests.map(T => T.lab), hl: wkN.map(w => w === curWk), tips: wTips, labels: 'auto', fmt: x => sgn(x, 1), unit: '%', catMin: 1, aria: 'Week of year' })
      + `<div class="se-foot"><b>This week and the next three:</b> ${next.join(' ')} · ${wTests.filter(T => T.lab === 'hold').length} of ${wTests.length} weeks hold up after the correction for ${wTests.length} tests — expect weekly patterns to be mostly noise.</div></div>`;
    /* turn of the month */
    const OFF = [-5, -4, -3, -2, -1, 1, 2, 3, 4, 5];
    const offT = OFF.map(k => K.test(v.ys.map(y => (dl.per[y] ? dl.per[y].offX[k] : null))));
    K.family(offT);
    const offM = OFF.map(k => K.mean(v.ys.map(y => (dl.per[y] ? dl.per[y].offM[k] : null))));
    const midM = K.mean(v.ys.map(y => (dl.per[y] ? dl.per[y].offM[0] : null)));
    const tomT = K.test(v.ys.map(y => (dl.per[y] ? dl.per[y].tom : null)));
    /* share of the total return earned on TOM days */
    let tomSum = 0, allSum = 0, tomN = 0, allN = 0;
    for (let i = 1; i < Pk.n; i++) {
      if (!yset.has(Pk.Y[i]) || !fin(dl.r[i])) continue;
      const lr = Math.log(1 + dl.r[i] / 100);
      allSum += lr; allN++;
      if (dl.tom[i]) { tomSum += lr; tomN++; }
    }
    const share = allSum > 0 ? 100 * tomSum / allSum : null;
    const shareTxt = !fin(share) ? '' : share > 100
      ? `, and earned <b>more than all</b> of the window’s net gain (the other sessions lost ground in total) from about ${Math.round(100 * tomN / Math.max(1, allN))}% of the sessions`
      : `, and earned <b>${Math.round(share)}%</b> of all the gains in this window from about ${Math.round(100 * tomN / Math.max(1, allN))}% of the sessions`;
    const tomCard = `<div class="se-card"><div class="se-card-h"><b>Turn of the month — average return per session</b>${pill(K.verdict(tomT, tomT.p))}</div>`
      + chartBox({ type: 'bars', h: 210, cats: OFF.map(k => (k < 0 ? 'T' + k : 'T+' + k)), vals: offM, labs: offT.map(T => T.lab), hl: OFF.map(k => k === -1 || (k >= 1 && k <= 3)),
        tips: OFF.map((k, i) => `${k < 0 ? (k === -1 ? 'Last session of the month' : Math.abs(k) + ' sessions before month-end') : (k === 1 ? 'First session of the month' : 'Session ' + k + ' of the month')}\naverage ${sgn(offM[i], 3)}% per session\nvs other sessions ${sgn(offT[i].mean, 3)}% · ${LAB[offT[i].lab][0]}`),
        labels: 'all', labelMin: 30, fmt: x => sgn(x, 2), unit: '%', ref: fin(midM) ? { v: midM, label: 'mid-month ' + sgn(midM, 2) + '%' } : null, aria: 'Turn of month' })
      + `<div class="se-foot">Outlined: the classic turn-of-month window (last session + first three). Those sessions beat the rest by ${sgn(tomT.mean, 3)}% a day in ${ofYears(tomT)}${shareTxt}.</div></div>`;
    /* day of the week */
    const dT = [1, 2, 3, 4, 5].map(w => K.test(v.ys.map(y => (dl.per[y] ? dl.per[y].dowX[w] : null))));
    K.family(dT);
    const dM = [1, 2, 3, 4, 5].map((w, i) => K.mean(v.ys.map(y => (dl.per[y] ? dl.per[y].dowM[i] : null))));
    const dowCard = `<div class="se-card"><div class="se-card-h"><b>Day of the week — average return per session</b><span class="muted">${E(yrsText(v))}</span></div>`
      + chartBox({ type: 'bars', h: 210, cats: [1, 2, 3, 4, 5].map(w => DOW[w]), vals: dM, labs: dT.map(T => T.lab), labels: 'all', fmt: x => sgn(x, 3), unit: '%',
        tips: [1, 2, 3, 4, 5].map((w, i) => `${DOW[w]}: average ${sgn(dM[i], 3)}% per session\nvs other weekdays ${sgn(dT[i].mean, 3)}% (better in ${ofYears(dT[i])}) · ${LAB[dT[i].lab][0]}`), aria: 'Day of week' })
      + `<div class="se-foot">The old “Monday effect” (weak Mondays) was strong before the 1990s; check whether it survives in the window you picked.</div></div>`;
    /* special windows */
    const sb = typical(ix, 7);
    const santaT = K.test(v.santa.map(x => (fin(x) && fin(sb) ? x - sb : null))), santaR = K.test(v.santa);
    const janb = claimTest(CLAIMS.find(c => c.id === 'janb'), v), f5 = claimTest(CLAIMS.find(c => c.id === 'f5'), v);
    const ph = K.test(v.ph);
    const fam = [santaT, janb, f5, ph];
    K.family(fam);
    const sp = (k, T, val, sub, tip) => `<div class="se-ncard" data-tip="${E(tip)}"><div class="se-ncard-h"><b>${k}</b>${pill(T.lab)}</div><div class="se-ncard-v">${val}</div><div class="se-ncard-s">${sub}</div></div>`;
    const spec = `<div class="se-card"><div class="se-card-h"><b>Holiday and January windows</b><span class="muted">local currency</span></div><div class="se-sgrid">`
      + sp('Santa Claus rally', santaT, `${pct(santaR.median, 2)}<span> median · up ${ofYears(santaR)}</span>`, `last 5 sessions of Dec + first 2 of Jan; typical 7 sessions ${pct(sb, 2)}`, `Santa rally: ${statsLine(santaR)}. Minus a typical 7-session return: ${statsLine(santaT, 'pts')}`)
      + sp('January barometer', janb, `${pct(janb.ma, 1)}<span> vs ${pct(janb.mb, 1)}</span>`, `Feb–Dec after an up January (${janb.na} yrs, up ${hitS(janb.hitA)}) vs a down one (${janb.nb} yrs, up ${hitS(janb.hitB)})`, `Welch t ${num(janb.t, 2)}, p ${pS(janb.p)}`)
      + sp('First five days', f5, `${pct(f5.ma, 1)}<span> vs ${pct(f5.mb, 1)}</span>`, `rest of year after an up first week (${f5.na} yrs) vs a down one (${f5.nb} yrs)`, `Welch t ${num(f5.t, 2)}, p ${pS(f5.p)}`)
      + sp('Pre-holiday sessions', ph, `${sgn(ph.mean, 3)}%<span> a day vs other sessions</span>`, `better in ${ofYears(ph)}; a pre-holiday session is one followed by a weekday the market was shut`, statsLine(ph, '%/d'))
      + `</div></div>`;
    return head('Weeks & days', 'Finer calendar timing from daily closes: week of the year, turn of the month, weekday, and the holiday and January windows.',
      '<p>Short windows have far more noise than months: a week moves ±2% for no reason at all, so with 30 years only a large, steady pattern can clear the bar. The ● / ◐ labels apply the same rule, with each chart as one family of tests.</p><p><b>Turn of the month</b> is the best-documented of these (Lakonishok & Smidt 1988; McConnell & Xu 2008): pension and salary flows arrive around month-end.</p>')
      + weekCard + `<div class="se-grid2">${tomCard}${dowCard}</div>` + spec;
  }

  /* ---------------- page: Calendar ---------------- */
  function pageCalendar() {
    const ix = IX(), usd = USD() && !!ix.mu;
    const span = winSpan(ix), cy = SE.data.cur_year;
    const ys = [];
    for (let y = span[1]; y >= span[0]; y--) ys.push(y);
    const v = V(ix);
    const partial = ix.cur_partial_month;
    const cur = mRow(ix, cy, usd);
    const rowH = (y, r, isCur) => {
      const a = isCur ? (USD() && ix.mu ? ix.ytdu : ix.ytd) : annual(ix, y, usd);
      const dd = rowOf(ix, usd && ix.yddu ? 'yddu' : 'ydd', y);
      const pass = yfPass(ix, y, usd);
      return `<tr class="${isCur ? 'se-me' : ''}${pass ? '' : ' se-dim'}"><td><button type="button" class="se-ixbtn" data-se-hy="${y}" data-tip="Overlay ${y} on the year path">${y}</button></td>`
        + (r || []).map((x, k) => `<td style="${wash(x, 6)}"${isCur && partial === k + 1 ? ' class="se-part" data-tip="Month to date"' : ''}>${fin(x) ? sgn(x, 1) : ''}</td>`).join('')
        + `<td class="se-sep" style="${wash(a, 25)}"><b>${pct(a, 1)}</b></td><td>${pct(dd, 1)}</td></tr>`;
    };
    let body = cur ? rowH(cy, cur, true) : '';
    for (const y of ys) body += rowH(y, mRow(ix, y, usd), false);
    const foot = ['Median', 'Average', 'Up %', 'Worst', 'Best'].map((lab, j) => {
      lab += P.yf !== 'all' && j === 0 ? ' (filtered)' : '';
      const f = [K.median, K.mean, K.hit, K.minOf, K.maxOf][j];
      const ms = [];
      for (let k = 1; k <= 12; k++) ms.push(f(v.months[k]));
      const yr = f(v.yr), dd = f(v.ydd);
      const fm = j === 2 ? hitS : x => sgn(x, 1);
      return `<tr class="se-ft"><td>${lab}</td>${ms.map(x => `<td style="${j === 2 ? wash(fin(x) ? x - 50 : null, 30) : wash(x, 6)}">${fm(x)}</td>`).join('')}<td class="se-sep">${fm(yr)}</td><td>${j === 2 ? '' : fm(dd)}</td></tr>`;
    }).join('');
    const grid = `<div class="se-mwrap"><table class="se-matrix se-cal"><thead><tr><th>Year</th>${MON.map(m => `<th>${m}</th>`).join('')}<th class="se-sep">Year</th><th data-tip="Worst fall from a high to a later low inside the calendar year, measured from the previous year-end close.">Max drop</th></tr></thead><tbody>${body}</tbody><tfoot>${foot}</tfoot></table></div>`;
    const yrsAsc = ys.slice().reverse().concat(cur ? [cy] : []);
    const ret = yrsAsc.map(y => (y === cy ? (USD() && ix.mu ? ix.ytdu : ix.ytd) : annual(ix, y, usd)));
    const dd = yrsAsc.map(y => rowOf(ix, usd && ix.yddu ? 'yddu' : 'ydd', y));
    const medDD = K.median(dd.slice(0, cur ? -1 : undefined));
    const upYears = ret.slice(0, cur ? -1 : undefined).filter(x => fin(x) && x > 0).length;
    const ddChart = `<div class="se-card"><div class="se-card-h"><b>Each year’s return beside its worst drop inside the year</b><span class="muted">${E(ix.short || ix.name)}</span></div>`
      + legend([{ c: 'var(--bull)', t: 'Calendar-year return (up)' }, { c: 'var(--bear)', t: 'Return (down) / worst drop inside the year (dots)' }, { c: 'var(--cvc-orange, #d9701a)', t: 'Median drop', line: 1 }])
      + chartBox({ type: 'dd', h: 250, years: yrsAsc, ret, dd, medDD, partial: cur ? cy : null, aria: 'Annual return vs intra-year drop' })
      + `<div class="se-foot">The median year saw a ${pct(medDD, 1)} drop from a high at some point — and ${upYears} of ${ret.length - (cur ? 1 : 0)} years still finished up. A mid-year fall of that size is ordinary, not a signal.</div></div>`;
    return head('Calendar — every month of every year', 'The raw evidence behind every other page. Greyed rows are outside the Years filter. Click a year to overlay it on the year path.', '')
      + ddChart + `<div class="se-card"><div class="se-card-h"><b>${E(ix.flag || '')} ${E(ix.name)} · monthly returns ${usd ? 'in US dollars' : 'in ' + E(ix.ccy)}</b><span class="muted">${span[0]}–${cy}</span></div>${grid}</div>`;
  }

  /* ---------------- page: Method ---------------- */
  function pageMethod() {
    const ix = IX(), v = V(ix);
    const T = K.test(v.mex[10]);
    const tests = matrixBoard(), nT = Object.keys(tests).length * periodCols().filter(c => c.test).length;
    const rows = ordered().map(x => `<tr><td>${E(x.flag || '')} ${E(x.name)}</td><td>${E(x.country)}</td><td><code>${E(x.sym)}</code></td><td>${E(x.ccy)}</td><td>${x.ret === 'total' ? 'total return' : 'price'}</td><td>${E(x.daily_start || '')}</td><td>${E(x.usd_start || (x.ccy === 'USD' ? '—' : 'n/a'))}</td><td>${winSpan(x)[0]}–${winSpan(x)[1]}</td><td class="se-note">${E(x.note || '')}</td></tr>`).join('');
    return head('Method — how the labels are decided', 'One rule for every label on the face, the number of tests behind each screen, the data and its limits.', '')
      + `<div class="se-grid2"><div class="se-card se-prose"><h4>The rule</h4>`
      + `<p>Every pattern becomes <b>one number per year</b>. For a month that number is the month’s return minus the average of the same year’s other eleven months — the seasonal part, with the year’s general drift removed. For “H1 beats H2” it is H1 minus H2. For the January barometer it is the rest-of-year return, split into years January rose and years it fell.</p>`
      + `<p>Then three checks, all of which must pass for <b>● Holds up</b>:</p><ol><li><b>Bigger than chance</b> — a t-test on the average, then the Benjamini–Hochberg correction for the number of tests on the screen (false-discovery rate 10%).</li><li><b>Stable</b> — the first half of the years and the second half point the same way.</li><li><b>Not one outlier</b> — the median agrees in sign with the average.</li></ol>`
      + `<p><b>◐ Leans</b> = significant at 10% before the correction and stable. Everything else is <b>Noise</b>; under 8 years is <b>Too few</b>.</p>`
      + `<h4>Worked example</h4><p>${E(ix.name)}, October, ${E(yrsText(v))}: ${T.n} Octobers. October minus the year’s other months averaged <b>${pts(T.mean, 2)}</b> (median ${pts(T.median, 2)}), standard deviation ${num(T.sd, 2)} pts, so t = ${num(T.mean, 2)} ÷ (${num(T.sd, 2)} ÷ √${T.n}) = <b>${num(T.t, 2)}</b> and p = ${pS(T.p)}. Early half ${pts(T.early, 2)}, late half ${pts(T.late, 2)}. Label: <b>${LAB[K.verdict(T, T.p)][0]}</b> before the correction.</p>`
      + `<h4>How many false alarms to expect</h4><p>The Months matrix runs <b>${nT}</b> tests in this view; at a plain 5% threshold about <b>${Math.round(nT * 0.05)}</b> would pass by luck alone. The Summary runs ${CLAIMS.length} claims × ${visible().length} indexes = ${CLAIMS.length * visible().length}. That is why a single striking cell is not evidence — a pattern that holds across markets and across both halves of the years is.</p>`
      + `<p>Markets move together, so agreement across indexes is not independent evidence: the S&P 500, the Dow and the Nasdaq are largely the same bet.</p></div>`
      + `<div class="se-card se-prose"><h4>Definitions</h4><ul><li><b>Monthly return</b>: last close of the month ÷ last close of the previous month − 1.</li><li><b>Halves</b>: H1 = Jan–Jun, H2 = Jul–Dec, compounded from the months. “Sell in May”: Nov–Apr vs the May–Oct that follows.</li><li><b>Volatility</b>: standard deviation of daily moves inside the month × √252.</li><li><b>From today</b>: each past year is entered on its last session on or before today’s date and held 5 / 21 / 63 / 126 / 252 sessions, or to the year’s last session.</li><li><b>Typical</b>: the window’s compound annual rate scaled to the horizon.</li><li><b>Turn of month</b>: last session of a month + first three of the next.</li><li><b>Santa rally</b>: last five sessions of December + first two of January.</li><li><b>Pre-holiday</b>: a session followed by a weekday with no session.</li><li><b>Max drop</b>: worst fall from a high to a later low inside the year, from the prior year-end.</li><li><b>USD view</b>: index level converted at the day’s exchange rate; daily-pattern claims stay in local currency.</li></ul>`
      + `<h4>Caveats</h4><ul><li>Price indexes leave out dividends (2–4% a year, spread fairly evenly, so seasonality is barely affected). The DAX is a total-return index — its level includes dividends.</li><li>30 years means 30 Octobers. Only an effect of about 1.5 percentage points a month could clear the bar; smaller patterns can be real and still read Noise here.</li><li>Patterns that become famous tend to fade once traded. Compare 10Y with 30Y and Full.</li><li>Early index history can be back-calculated before an index launched; notes below.</li><li>History, not a forecast; no costs or taxes in the rule tests.</li></ul></div></div>`
      + `<div class="se-card"><div class="se-card-h"><b>The data</b><span class="muted">TradingView daily closes · as of ${E(fmtDate(SE.data.as_of))}</span></div>`
      + ((SE.data.dropped || []).length ? `<div class="se-foot" style="margin:0 0 6px">Left out: ${(SE.data.dropped || []).map(d => `<b>${E(d.name)}</b> (${E(d.sym)}) — ${E(d.why)}`).join(' · ')}</div>` : '')
      + `<div class="se-mwrap"><table class="se-tbl se-data"><thead><tr><th>Index</th><th>Country</th><th>Symbol</th><th>Ccy</th><th>Type</th><th>Daily from</th><th>USD from</th><th>${E(P.win)} window</th><th>Note</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  }

  /* ---------------- frame ---------------- */
  function pageOf() {
    let id = null;
    try { if (typeof state !== 'undefined' && state && state.macroPage) id = state.macroPage[FACE]; } catch (e) { /* no app */ }
    return PAGES.some(p => p[0] === id) ? id : 'summary';
  }
  function goPage(id) {
    if (!PAGES.some(p => p[0] === id)) return;
    try { if (typeof state !== 'undefined' && state) (state.macroPage || (state.macroPage = {}))[FACE] = id; } catch (e) { /* no app */ }
    try { if (typeof syncViewHash === 'function') syncViewHash(); } catch (e) { /* file:// */ }
    rerender();
    try { const pg = document.querySelector('#custom-top .se-page'); if (pg && pg.getBoundingClientRect().top < 0) pg.scrollIntoView({ block: 'start' }); } catch (e) { /* cosmetic */ }
  }
  function toolbar() {
    const ix = IX();
    const quick = ['spx', 'ixic', 'nifty'].filter(id => SE.byId[id]);
    const groups = REGIONS.map(r => {
      const xs = ordered().filter(x => x.region === r);
      return xs.length ? `<optgroup label="${E(r)}">${xs.map(x => `<option value="${E(x.id)}"${x.id === P.ix ? ' selected' : ''}>${E(x.flag || '')} ${E(x.name)}</option>`).join('')}</optgroup>` : '';
    }).join('');
    const v = V(ix);
    const span = winSpan(ix);
    return `<div class="se-bar">`
      + `<span class="se-ctl"><span class="se-lab">Index</span>${quick.map(id => `<button type="button" class="se-chip${P.ix === id ? ' on' : ''}" data-se-ix="${id}">${E(SE.byId[id].flag || '')} ${E(SE.byId[id].short || SE.byId[id].name)}</button>`).join('')}`
      + `<select class="se-sel" data-se-sel="ix" aria-label="Index">${groups}</select></span>`
      + `<span class="se-ctl"><span class="se-lab">Window</span>${WINS.map(w => `<button type="button" class="se-chip${P.win === w[0] ? ' on' : ''}" data-se-set="win" data-se-val="${w[0]}" data-tip="${E(w[1])}">${w[0]}</button>`).join('')}</span>`
      + `<span class="se-ctl"><span class="se-lab">Currency</span><button type="button" class="se-chip${P.ccy !== 'usd' ? ' on' : ''}" data-se-set="ccy" data-se-val="local" data-tip="Each index in its own currency.">Local</button><button type="button" class="se-chip${P.ccy === 'usd' ? ' on' : ''}" data-se-set="ccy" data-se-val="usd" data-tip="Every index converted to US dollars at each day’s exchange rate — what a dollar-based (or most non-local) investor actually got.">USD</button></span>`
      + `<span class="se-ctl"><span class="se-lab">Years</span><select class="se-sel" data-se-sel="yf" aria-label="Year filter">${YF.map(f => `<option value="${f[0]}"${P.yf === f[0] ? ' selected' : ''}>${E(f[1])}</option>`).join('')}</select></span>`
      + `<span class="se-asof" data-tip="${E(`Statistics use complete calendar years only (${span[0]}–${span[1]} for ${ix.name}); ${SE.data.cur_year} is drawn against them, never counted in them.`)}">${span[0]}–${span[1]} · ${v.ys.length} yrs · as of ${E(fmtDate(SE.data.as_of))}</span></div>`;
  }
  function tabs(page) {
    return `<nav class="se-tabs" role="tablist" aria-label="Seasonality pages">${PAGES.map(p => `<button type="button" role="tab" aria-selected="${p[0] === page}" class="se-tab${p[0] === page ? ' on' : ''}" data-se-go="${p[0]}" data-tip="${E(p[2])}">${E(p[1])}</button>`).join('')}</nav>`;
  }
  const PAGEFN = { summary: pageSummary, seasonals: pageSeasonals, months: pageMonths, path: pageYearPath, halves: pageHalves, days: pageDays, calendar: pageCalendar, method: pageMethod };
  function seasonTop() {
    bind();
    if (!K) return '<div class="se-page"><div class="se-wait">The seasonality kit did not load.</div></div>';
    if (SE.data === undefined) { load(); return `<section class="se-page">${tabs(pageOf())}<div class="se-wait" style="height:240px">Loading 30 years of index history…</div></section>`; }
    if (SE.data === null) return `<section class="se-page">${tabs(pageOf())}<div class="se-warn">The seasonality data (data/seasonality/index.json) is not available yet — it is built by pipeline/build_seasonality.py.</div></section>`;
    const page = pageOf();
    SE.specs = {}; SE.seq = 0; SE.memo.clear();
    let body;
    try { body = PAGEFN[page](); } catch (e) { warn('page ' + page + ' failed', e); body = `<div class="se-warn">This page failed to draw (${E(e && e.message)}). The other pages still work.</div>`; }
    requestAnimationFrame(() => {
      paintCharts();
      if (SE.scrollDetail) { SE.scrollDetail = false; const d = document.getElementById('se-detail'); if (d) d.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
    });
    return `<section class="se-page" data-se-page="${E(page)}">${tabs(page)}${toolbar()}<div class="se-body">${body}</div></section>`;
  }

  /* ---------------- events (delegated once) ---------------- */
  function set(k, v) { P[k] = v; save(); rerender(); }
  function bind() {
    if (SE.bound) return;
    SE.bound = true;
    document.addEventListener('click', e => {
      const t = e.target;
      if (!t || !t.closest || !t.closest('.se-page')) {
        if (SE.regOpen && !(t && t.closest && t.closest('[data-se-pop]'))) { SE.regOpen = false; if (curFace() === FACE) rerender(); }
        return;
      }
      if (t.closest('[data-se-pop]') || t.closest('select')) return;
      const sm = t.closest('.se-how > summary');
      if (sm) {
        const k = sm.parentElement && sm.parentElement.dataset.seKey;
        if (k) { if (sm.parentElement.open) SE.open.delete(k); else SE.open.add(k); }   // click fires before the native toggle
        return;
      }
      const wasOpen = SE.regOpen;
      if (SE.regOpen && !t.closest('[data-se-regbtn]')) SE.regOpen = false;
      let el;
      if ((el = t.closest('[data-se-ix]'))) { e.preventDefault(); P.ix = el.dataset.seIx; save(); rerender(); return; }
      if ((el = t.closest('[data-se-go]'))) { e.preventDefault(); goPage(el.dataset.seGo); return; }
      if ((el = t.closest('[data-se-set]'))) { e.preventDefault(); set(el.dataset.seSet, el.dataset.seVal); return; }
      if ((el = t.closest('[data-se-sy]'))) { e.preventDefault(); const yy = parseInt(el.dataset.seSy, 10); if (fin(yy) && syToggle(yy)) { save(); rerender(); } return; }
      if ((el = t.closest('[data-se-spre]'))) { e.preventDefault(); syPreset(el.dataset.seSpre, IX()); save(); rerender(); return; }
      if ((el = t.closest('[data-se-hy]'))) {
        e.preventDefault();
        const y = parseInt(el.dataset.seHy, 10);
        P.hy = fin(y) ? y : null;
        if (el.closest('.se-cal')) { goPage('path'); return; }
        rerender(); return;
      }
      if ((el = t.closest('[data-se-sort]'))) {
        e.preventDefault();
        const col = parseInt(el.dataset.seSort, 10), cur = P.sort;
        if (cur && cur.col === col && cur.period === P.period && cur.metric === P.metric) P.sort = cur.dir === 'desc' ? Object.assign({}, cur, { dir: 'asc' }) : null;
        else P.sort = { col, dir: 'desc', period: P.period, metric: P.metric };
        save(); rerender(); return;
      }
      if ((el = t.closest('[data-se-fsort]'))) { e.preventDefault(); const i = parseInt(el.dataset.seFsort, 10); P.fsort = P.fsort === i ? null : i; save(); rerender(); return; }
      if ((el = t.closest('[data-se-regbtn]'))) { e.preventDefault(); SE.regOpen = !SE.regOpen; rerender(); return; }
      if ((el = t.closest('[data-se-cell]'))) {
        const [id, col] = el.dataset.seCell.split('|');
        P.cell = P.cell && P.cell.ix === id && P.cell.col === col ? null : { ix: id, col };
        SE.scrollDetail = !!P.cell;
        rerender(); return;
      }
      if (t.closest('[data-se-close]')) { P.cell = null; rerender(); return; }
      if (wasOpen && !SE.regOpen) rerender();
    });
    document.addEventListener('change', e => {
      const t = e.target;
      if (!t || !t.closest) return;
      const s = t.closest('[data-se-sel]');
      if (s) {
        const k = s.dataset.seSel;
        if (k === 'hy') { const y = parseInt(s.value, 10); P.hy = fin(y) ? y : null; rerender(); return; }
        if (k === 'sy') { const y = parseInt(s.value, 10); if (fin(y)) { syToggle(y); save(); } rerender(); return; }
        if (k === 'ix') { P.ix = s.value; save(); rerender(); return; }
        if (k === 'yf') { P.yf = s.value; save(); rerender(); return; }
      }
      const r = t.closest('[data-se-reg]');
      if (r) {
        P.regions[r.dataset.seReg] = !!r.checked;
        if (!Object.keys(P.regions).some(k => P.regions[k])) P.regions[r.dataset.seReg] = true;   // never an empty board
        save(); rerender();
      }
    });
    window.addEventListener('hashchange', () => setTimeout(() => {
      try {
        if (curFace() !== FACE) return;
        const el = document.querySelector('#custom-top .se-page');
        if (el && el.dataset.sePage !== pageOf()) rerender();
      } catch (e) { /* ignore */ }
    }, 0));
  }

  window.seasonTop = seasonTop;
  window.SeasonalityFace = { SE, P, V, claimBoard, matrixBoard, fwdTests, pathStats, CLAIMS, PAGES, load, pages: PAGEFN, draw: DRAW,
    setData: d => { SE.data = d; SE.byId = {}; for (const ix of d.indexes) SE.byId[ix.id] = ix; SE.memo.clear(); } };
})();
