/* macro_charts.js — a CHARTS view beside the table on three Macro faces: ▦ Market × sector · 🌐 Countries · 🏦 Bonds.
   Owner 2026-10-25: "possible to also show 2D interactive graph (like on Charts in Competitor Analysis) for Market ×
   Sector, Countries, Bonds page on Macro. The goal is to have a visual read on these tabs to easily compare the Macro
   of the countries."

   WHAT A READER GETS. Each face's header gains a View chip — Table • · Charts — remembered per face (the table stays
   the primary view: owner rule 2026-10-23). Charts is a grid of panels drawn exactly like Competitor Analysis ▸ Charts
   (company_compare.css's cmp-* classes): one question per panel, one dot per market, both axes editable (↺ default
   puts them back), dashed crosshairs at the median market (▦: the world figure), the four corners named for what they
   mean, the corner better on both axes tinted green and the worse one red (each axis in its own direction), values
   past a 2×IQR fence parked on the edge as arrows, and a one-line READ above every chart naming the markets in its
   corners, with the numbers. Hover a market and it lights up in every panel; click it to pick it — the same pick list
   as the tables' ☐ boxes (state.rotCtrySel), so a pick is coloured in the charts and pinned in the table.
     🌐 Countries: the panels follow the face's FAMILY chips. Summary = six headline questions; Macro = growth,
        inflation, rates, balances and debt; Performance / Fundamentals / Capital = the company side. Macro dots carry
        a TAIL from where the market stood 12 months ago (24 on yearly prints) — direction of travel.
     ▦ Market × sector: a full-width STRIP on the face's own Metric picker (every sector a row, every market a dot,
        the world figure ticked), then scatter panels for one sector (or all) — or, Dots: Sectors, one market's
        sectors with a tail from the world's same sector.
     🏦 Bonds: each market's corporate bond market — the market's doubt, the home 10-year, the rating mix, price,
        duration and the stock market's earnings yield, all against what its credit costs; one sector or all.

   PANEL CHOICE is measured, not guessed (lane macro-charts-evidence, 2026-10-25: coverage, rank correlation, corner
   occupancy and data faults of every candidate pair; state/LANE_macro-charts-evidence.md). Pairs with no structure or
   a coverage artefact (ROIC−WACC vs P/E, EPS growth vs P/E, debt/cap vs spread, local vs US$ returns) are not
   defaults; every metric stays on the axis menus.

   NUMBERS. Nothing is estimated here: country_macro.json (macroData), countries_board.json (cbData — the 🌐 table's
   own company rows), macro_grid.json (mgData — the ▦ grid, every metric, stat × tape, own / world mix, by sector) and
   bonds_by_symbol.json (bondsData) are read the way the tables read them. Arithmetic only: earnings yield = 100 ÷
   forward P/E; a market's bond yield = Σ(yield to worst × face) ÷ Σ face over its priced families; where a market
   stood H ago = today − its change over H (basis points ÷ 100 on the curve).
   DATA GUARDS. A dot resting on few companies (< 5 for a market, < 3 for a market × sector cell; < 3 priced bond
   families) is drawn faded and left out of the medians and the reads. A tail is drawn only where the change ends at
   the print on screen, judged per market from its as-of and the change's basis date (tolerance by print rhythm:
   monthly 20 days, quarterly 45, annual 200, decision-day policy rates 100, daily 60; a column built on other series —
   the real 10Y, the real policy rate — also needs each leg anchored). Found 2026-10-25: country_macro's history ran one
   or two monthly prints behind the live level; fetch_country_macro.py now appends the live print before taking any
   change (v5), and this check stays as the guard if that ever regresses. With the toolbar off its defaults (another $/day gate,
   search, watchlist, column filters) the company dots stay on the nightly default cut and the footer says so.

   HOOK-IN, zero edits to app.js: wraps rotCountryHtml (🌐 and ▦ both paint through it) and TABS.mbonds.customTop,
   adding the View chips to the face's header and an empty slot where the table starts; the slot mounts after the
   caller has written the HTML. Ship switch PUBLIC_ON: true = live on the public site (owner said publish 2026-10-26);
   false = localhost only (off localhost the script returns before installing anything). One global: MCH (QA hooks). */
(function () {
  'use strict';
  if (window.MCH) return;
  const PUBLIC_ON = true;
  const LOCAL = /^(127\.0\.0\.1|localhost)$/.test(location.hostname);
  if (!(PUBLIC_ON || LOCAL)) return;

  /* ═════════════ helpers ═════════════ */
  const fin = v => typeof v === 'number' && isFinite(v);
  const E = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const UN = s => String(s).replace(/&(amp|lt|gt|quot|#39);/g, (m, k) => ({ amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'" }[k]));
  const MINUS = '\u2212';
  const sgn = (v, dp) => (v > 0 ? '+' : v < 0 ? MINUS : '') + Math.abs(v).toFixed(dp);
  const median = a => {
    const b = a.filter(fin).sort((x, y) => x - y), n = b.length;
    return n ? (n % 2 ? b[(n - 1) / 2] : (b[n / 2 - 1] + b[n / 2]) / 2) : null;
  };
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const monthOf = d => { const m = /^(\d{4})-(\d{2})/.exec(String(d || '')); return m ? MON[+m[2] - 1] + ' ' + m[1] : ''; };
  const dayMs = d => Date.parse(String(d).slice(0, 10) + 'T00:00:00Z');
  const plusMonths = (d, m) => { const t = new Date(dayMs(d)); t.setUTCMonth(t.getUTCMonth() + m); return t.getTime(); };
  const cssq = s => String(s).replace(/["\\]/g, '\\$&');
  const warn = (where, e) => { try { console.warn('macro charts · ' + where, e); } catch (x) { /* no console */ } };
  const MEM = new Map();
  function pref(k, v) {
    if (v === undefined) {
      try { const s = localStorage.getItem(k); if (s != null) return s; } catch (e) { /* storage blocked */ }
      return MEM.has(k) ? MEM.get(k) : null;
    }
    MEM.set(k, v);
    try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, String(v)); } catch (e) { /* memory only */ }
    return v;
  }
  function prefJ(k, v) {
    if (v === undefined) { try { return JSON.parse(pref(k) || 'null'); } catch (e) { return null; } }
    pref(k, JSON.stringify(v));
    return v;
  }
  /* app.js globals, read at call time — its let / const live in the shared global scope, not on window */
  const ST = () => (typeof state !== 'undefined' ? state : null);
  const MG = () => (typeof mgData !== 'undefined' ? mgData : undefined);
  const CB = () => (typeof cbData !== 'undefined' ? cbData : undefined);
  const MAC = () => (typeof macroData !== 'undefined' ? macroData : undefined);
  const BND = () => (typeof bondsData !== 'undefined' ? bondsData : undefined);
  const regOf = m => (typeof regionOfMarket === 'function' ? regionOfMarket(m) : m);
  const codeOf = r => (typeof marketOfRegion === 'function' ? marketOfRegion(r) : r);
  const SHORT = { US: 'US', 'United States': 'US', 'Hong Kong': 'HK', UK: 'UK', 'United Kingdom': 'UK',
    Switzerland: 'Swiss', Netherlands: 'Neth', Singapore: 'SG', Australia: 'Aus' };
  const fullName = m => { const r = regOf(m); return (typeof REGION_LABELS !== 'undefined' && REGION_LABELS[r]) || r || m; };
  const shortName = m => SHORT[m] || SHORT[regOf(m)] || regOf(m);
  const readName = m => (m === 'US' || m === 'UK' ? m : fullName(m));
  const SEC_SHORT = {
    'Communication Services': 'Comm. services', 'Consumer Discretionary': 'Cons. discretionary', 'Consumer Staples': 'Cons. staples',
    'Information Technology': 'Info tech', 'Health Care': 'Health care', 'Real Estate': 'Real estate', 'Power & Utilities': 'Power & utilities',
    'Construction & Infra': 'Construction', 'Transport & Logistics': 'Transport', 'Metal & Mining': 'Metals & mining',
  };
  const secShort = s => SEC_SHORT[s] || s;
  /* the strip's row labels on a phone: its label gutter is ~86 px there */
  const SEC_NARROW = { 'Cons. discretionary': 'Cons. disc.', 'Cons. staples': 'Staples', 'Comm. services': 'Comm. svcs' };
  const PIN = ['var(--cmp-p1)', 'var(--cmp-p2)', 'var(--cmp-p3)', 'var(--cmp-p4)', 'var(--cmp-p5)'];
  const pinCol = i => (i < 0 ? null : (PIN[i] || 'var(--accent)'));
  function fmtMoney(v) {
    if (!fin(v)) return '—';
    const a = Math.abs(v);
    const s = a >= 1e12 ? (a / 1e12).toFixed(a >= 1e13 ? 1 : 2) + 'T' : a >= 1e9 ? (a / 1e9).toFixed(a >= 1e11 ? 0 : 1) + 'B'
      : a >= 1e6 ? (a / 1e6).toFixed(0) + 'M' : a.toFixed(0);
    return (v < 0 ? MINUS : '') + '$' + s;
  }
  const FMT = {
    x1: v => v.toFixed(1) + '×', sx1: v => sgn(v, 1) + '×', pct0: v => v.toFixed(0) + '%', pct1: v => v.toFixed(1) + '%',
    pct2: v => v.toFixed(2) + '%', spct1: v => sgn(v, 1) + '%', pp1: v => sgn(v, 1) + 'pp', bar: v => v.toFixed(0) + '%',
    int: v => Math.round(v).toLocaleString('en-US'), money: fmtMoney,
  };
  const fmtBy = code => { const f = FMT[code] || (v => v.toFixed(1)); return v => (fin(v) ? f(v) : '—'); };
  /* a difference of two values in a format: multiples stay ×, percentages become points */
  const diffBy = code => v => (!fin(v) ? '—' : (code === 'x1' || code === 'sx1') ? sgn(v, 1) + '×'
    : (code === 'int') ? sgn(v, 0) : (code === 'money') ? (v < 0 ? MINUS : '+') + fmtMoney(Math.abs(v)) : sgn(v, 1) + 'pp');

  /* ═════════════ picks: the tables' ☐ list, shared ═════════════ */
  const picks = () => { const st = ST(); return (st && Array.isArray(st.rotCtrySel)) ? st.rotCtrySel.slice() : []; };
  function savePicks(cur) {
    const st = ST();
    if (!st) return;
    st.rotCtrySel = cur;
    if (!cur.length) st.rotCtryOnly = false;
    try {
      localStorage.setItem('dash-rotctrysel', JSON.stringify(cur));
      localStorage.setItem('dash-rotctryonly', st.rotCtryOnly ? '1' : '0');
    } catch (e) { /* memory only */ }
    rerender();
  }
  function togglePick(m) {
    const cur = picks(), i = cur.indexOf(m);
    if (i >= 0) cur.splice(i, 1); else cur.push(m);
    savePicks(cur);
  }
  function rerender() { if (typeof render === 'function') { try { render(); } catch (e) { warn('render', e); } } }

  /* ═════════════ data loads ═════════════ */
  const LOADERS = {
    macro: [MAC, () => (typeof loadCountryMacro === 'function' ? loadCountryMacro : null)],
    grid: [MG, () => (typeof loadMacroGrid === 'function' ? loadMacroGrid : null)],
    board: [CB, () => (typeof loadCountriesBoard === 'function' ? loadCountriesBoard : null)],
    bonds: [BND, () => (typeof loadBonds === 'function' ? loadBonds : null)],
  };
  const pending = new Set();
  function need(what) {
    const [get, fnOf] = LOADERS[what];
    if (get() !== undefined) return true;
    if (pending.has(what)) return false;
    const fn = fnOf();
    if (!fn) return false;
    pending.add(what);
    Promise.resolve().then(() => fn()).catch(e => warn('load ' + what, e))
      .then(() => { pending.delete(what); remountAll(); });
    return false;
  }

  /* ═════════════ the company cut: the toggles the tables obey ═════════════ */
  const gridKey = () => (typeof ctryGridKey === 'function' ? ctryGridKey('fund') : ((ST() || {}).rotCtryGridM || 'med_fwd_pe'));
  const famNow = () => (typeof ctryFamily === 'function' ? ctryFamily() : ((ST() || {}).ctryFamily || 'summary'));
  function eqCut(face) {
    const st = ST() || {}, M = MG();
    const wt = typeof secWeighted === 'function' ? secWeighted() : st.secAgg !== 'med';
    const stat = wt ? 'wt' : 'med', tape = st.rotBoardFull ? 'full' : 'filtered';
    const sec = (face === 'countries' && st.rotCtrySec && M && M.sectors && M.sectors.indexOf(st.rotCtrySec) >= 0) ? st.rotCtrySec : '';
    const mix = sec ? 'own' : (st.rotCtryMix === 'world' ? 'world' : 'own');
    let usd = false;
    if (st.rotCtryCcy === 'usd') {
      if (face === 'countries') usd = famNow() === 'perf';
      else if (face === 'sectors') { const k = gridKey(), m = M && (M.metrics || []).find(x => x.key === k); usd = !!(m && m.group === 'Performance'); }
    }
    return { stat, tape, mix, sec, usd };
  }
  function gridOf(k, cut, usd) {
    const M = MG();
    if (!M || !M.grid) return null;
    const pick = o => (((o || {})[cut.stat] || {})[cut.tape] || {})[k] || null;
    return (usd && pick(M.usd)) || pick(M.grid);
  }
  /* the toolbar at the files' defaults (mgFastCtx's filter test; the boards ignore the region filter and shortlist) */
  function toolbarDefault() {
    const st = ST();
    if (!st) return true;
    const f = st.filters || {};
    const dv = typeof DEFAULT_VAL !== 'undefined' ? DEFAULT_VAL : 50000000;
    const val = f.val == null ? dv : Number(f.val);
    if (val !== dv || (f.search || '').trim() || f.wl || f.signal || f.gics || f.stack || f.dir || f.status || Number(f.rvol) > 0) return false;
    const cf = st.colFilters && st.colFilters.rotation;
    return !(cf && Object.keys(cf).length);
  }

  /* ═════════════ metrics ═════════════
     A metric = {key, label, short, fmt(v), diff(v), dir (+1 higher is better, −1 lower is better, 0 neither), val(id),
     optional: from(id, H) + lagged(id, H) (tails), n(id) + thin(id) (sample size), world / own (reference values),
     asof(id), stale(id), cadence}. */
  const MACRO_LONG = {
    gdp_yy: 'Real GDP growth (YoY)', gdp_qq: 'GDP growth (QoQ)', ip_yy: 'Industrial production (YoY)', retail_yy: 'Retail sales (YoY)',
    gdp_pc: 'GDP per head (US$)', gdp_usd_tn: 'GDP (US$ tn)', cpi_yy: 'Inflation (CPI YoY)', core_cpi_yy: 'Core inflation (YoY)',
    ppi_yy: 'Producer prices (YoY)', policy: 'Policy rate', real_policy: 'Real policy rate (policy − CPI)', c_02Y: '2-year yield',
    c_10Y: '10-year yield', real_10y: 'Real 10-year yield (10Y − CPI)', slope_10_2: 'Curve slope (10Y − 2Y)',
    slope_30_10: 'Curve slope (30Y − 10Y)', lending_rate: 'Bank lending rate', unemp: 'Unemployment', youth_unemp: 'Youth unemployment',
    wage_yy: 'Wage growth (YoY)', govt_debt_gdp: 'Government debt / GDP', budget_gdp: 'Budget balance / GDP',
    govt_spend_gdp: 'Government spending / GDP', hh_debt_gdp: 'Household debt / GDP', private_debt_gdp: 'Private debt / GDP',
    ext_debt_gdp: 'External debt / GDP', ca_gdp: 'Current account / GDP', cons_conf: 'Consumer confidence (z vs own history)',
    bus_conf: 'Business confidence (z vs own history)', m2_yy: 'Money supply M2 (YoY)', bot_usd_bn: 'Trade balance (US$ bn)', tot: 'Terms of trade',
  };
  const MACRO_SHORT = {
    gdp_yy: 'GDP growth', gdp_qq: 'GDP QoQ', ip_yy: 'Ind. production', retail_yy: 'Retail sales', gdp_pc: 'GDP/head', gdp_usd_tn: 'GDP',
    cpi_yy: 'CPI', core_cpi_yy: 'Core CPI', ppi_yy: 'PPI', policy: 'Policy rate', real_policy: 'Real policy', c_02Y: '2Y', c_10Y: '10Y',
    real_10y: 'Real 10Y', slope_10_2: '10Y − 2Y', slope_30_10: '30Y − 10Y', lending_rate: 'Lending rate', unemp: 'Unemployment',
    youth_unemp: 'Youth unemp.', wage_yy: 'Wages', govt_debt_gdp: 'Govt debt', budget_gdp: 'Budget', govt_spend_gdp: 'Govt spending',
    hh_debt_gdp: 'Household debt', private_debt_gdp: 'Private debt', ext_debt_gdp: 'External debt', ca_gdp: 'Current account',
    cons_conf: 'Consumers', bus_conf: 'Business', m2_yy: 'M2', bot_usd_bn: 'Trade balance', tot: 'Terms of trade',
  };
  const SIGNED_MACRO = new Set(['budget_gdp', 'ca_gdp', 'real_policy', 'real_10y', 'gdp_qq', 'cons_conf', 'bus_conf']);
  const CURVE_BP = new Set(['slope_10_2', 'slope_30_10']);           // small % levels, read in basis points
  /* columns built on other series' histories: their own dates cannot show a lag in a leg, so a tail needs every leg
     anchored on its print (the real 10Y is daily, but its CPI leg is monthly) */
  const TAIL_LEGS = { real_10y: ['cpi_yy'], real_policy: ['cpi_yy', 'policy'] };
  /* how far the change's basis may sit before (print − H) while the change still ends at the print: a monthly print
     one month late is a lag; a policy rate prints only on decision days, so its newest print a year back can be two
     or three months before that date and still be the rate then in force */
  const TAIL_TOL = { daily: 60, monthly: 20, quarterly: 45, annual: 200, step: 100 };
  const STEP_KEYS = new Set(['policy', 'real_policy', 'lending_rate']);
  const H_MONTHS = { '12M': 12, '24M': 24, '36M': 36, '48M': 48, '60M': 60 };
  const STALE_DAYS = { daily: 10, weekly: 21, monthly: 120, quarterly: 220, annual: 550 };
  function macroMetric(key) {
    const M = MAC();
    if (!M || !M.markets) return null;
    const sm = (M.series_meta || {})[key];
    if (!sm && !MACRO_LONG[key]) return null;
    const meta = sm || {}, mk = M.markets, unit = meta.unit || '%', bp = CURVE_BP.has(key);
    const dp = (/^c_\d/.test(key) || key === 'real_10y') ? 2 : 1;
    const fmt = v => {
      if (!fin(v)) return '—';
      if (bp) return sgn(v * 100, 0) + ' bp';
      if (unit === '%') return (SIGNED_MACRO.has(key) ? sgn(v, dp) : v.toFixed(dp)) + '%';
      if (unit === 'z') return sgn(v, 2);
      if (unit === 'USD bn') return (v < 0 ? MINUS : '') + '$' + Math.abs(v).toFixed(0) + 'bn';
      if (unit === 'USD tn') return '$' + v.toFixed(2) + 'tn';
      if (unit === 'USD') return '$' + Math.round(v).toLocaleString('en-US');
      return v.toFixed(1);
    };
    const rec = id => mk[id] || mk[codeOf(id)] || null;
    const val = id => { const r = rec(id); if (!r || r[key + '_suspect']) return null; const v = r[key]; return fin(v) ? v : null; };
    const asof = id => { const r = rec(id), a = r && r[key + '_asof']; return a ? String(a).slice(0, 10) : null; };
    const basis = (id, H) => { const r = rec(id), b = r && r[key + '_chg_basis']; return (b && b[H]) ? String(b[H]).slice(0, 10) : null; };
    const chg = (id, H) => { const r = rec(id), c = r && r[key + '_chg'], v = c && c[H]; return (fin(v) && fin(val(id))) ? v : null; };
    const cu = meta.chg_unit || (bp ? 'bp' : 'pp');
    /* does the change over H END at the print on screen? 'ok' | 'lag' (the history stops a print or two short) |
       'none' (no history that far back) */
    /* a daily series counts its window in sessions, so its basis drifts a few weeks over 24 months without lagging */
    const tol = STEP_KEYS.has(key) ? TAIL_TOL.step : (TAIL_TOL[meta.cadence] || 20);
    const legs = (TAIL_LEGS[key] || []).map(k => (k === key ? null : macroMetric(k))).filter(Boolean);
    const tailState = (id, H) => {
      const a = asof(id), b = basis(id, H);
      if (!a || !b || !H_MONTHS[H]) return 'none';
      if ((dayMs(a) - plusMonths(b, H_MONTHS[H])) / 864e5 > tol) return 'lag';
      for (const l of legs) { const s = l.tailState(id, H); if (s !== 'ok') return s; }
      return 'ok';
    };
    const from = (id, H) => {
      if (!H_MONTHS[H]) return null;
      const v = val(id), c = chg(id, H);
      if (!fin(v) || !fin(c) || tailState(id, H) !== 'ok') return null;
      if (cu === 'bp') return v - c / 100;
      if (cu === '%') return (1 + c / 100) > 0 ? v / (1 + c / 100) : null;   // a level's relative change
      return v - c;                                                          // pp, z, US$ bn: same units as the level
    };
    const lim = STALE_DAYS[meta.cadence] || 400;
    const today = Date.now();
    const stale = id => { const a = asof(id); if (!a) return false; const d = (today - dayMs(a)) / 864e5; return d > lim || d < -3; };
    const dir = meta.good_direction === 'up' ? 1 : meta.good_direction === 'down' ? -1 : 0;
    return {
      key, src: 'macro', label: MACRO_LONG[key] || meta.label || key, short: MACRO_SHORT[key] || meta.label || key, fmt, dir, val,
      chg, from, tailState, asof, basis, stale, cadence: meta.cadence || '', chgUnit: cu, tailable: true,
      diff: v => (!fin(v) ? '—' : bp ? sgn(v * 100, 0) + ' bp' : unit === 'z' ? sgn(v, 2) : sgn(v, 1) + (unit === '%' ? 'pp' : '')),
    };
  }
  /* the change itself as a metric: d:<key> over the face's Δ horizon */
  function changeMetric(key, H) {
    const b = macroMetric(key);
    if (!b) return null;
    const cu = b.chgUnit;
    const fmt = v => (!fin(v) ? '—' : cu === 'bp' ? sgn(v, 0) + ' bp' : cu === '%' ? sgn(v, 1) + '%' : cu === 'z' ? sgn(v, 2) : sgn(v, 1) + 'pp');
    return { key: 'd:' + key, src: 'macro', label: 'Change in ' + b.label.charAt(0).toLowerCase() + b.label.slice(1) + ' over ' + H,
      short: 'Δ' + b.short + ' ' + H, fmt, dir: b.dir, val: id => b.chg(id, H), asof: b.asof, stale: b.stale, cadence: b.cadence, diff: fmt };
  }
  const EQ_LONG = {
    med_fwd_pe: 'Forward P/E', med_pe: 'P/E (trailing)', med_pb: 'Price / book', med_ev_s: 'EV / sales', med_fcf_yield: 'Free-cash-flow yield',
    med_rev_g: 'Revenue growth', med_eps_g: 'EPS growth', med_op_margin: 'Operating margin', med_roic: 'Return on capital (ROIC, else ROE)',
    med_nd_ebitda: 'Net debt / EBITDA', pct_margin_exp: 'Share with expanding margins', pct_rev_accel: 'Share with accelerating revenue',
    pct_beat_both: 'Share beating on sales and EPS', pct_profitable: 'Share profitable', typ_gap_pe: 'Typical company P/E − market P/E',
    med_roic_spread: 'ROIC − WACC', med_perp_g: 'Perpetual growth priced in', med_hurdle: 'Hurdle (growth needed − delivered)',
    med_roic_cap: 'ROIC', med_req_cagr: 'Growth the price needs (Req g)', med_wacc: 'Cost of capital (WACC)', med_implied_x: 'Exit multiple priced in',
    med_ev_ebitda: 'EV / EBITDA', med_x_vs_now: 'Re-rating priced in', pct_demanding: 'Share priced demandingly',
    pct_must_accelerate: 'Share that must accelerate', pct_burns: 'Share burning cash', med_accruals: 'Accruals',
    pct_accrual_pos: 'Share with positive accruals', med_fdep: 'Fundamental dependence', pct_lowconf: 'Share low-confidence',
    med_capex_int: 'Capex intensity', med_cod_eff: 'Cost of debt', med_1w: '1-week return', med_1m: '1-month return', med_3m: '3-month return',
    med_6m: '6-month return', med_ytd: 'Year-to-date return', med_1y: '1-year return', breadth50: 'Breadth (share above the 50-day average)',
    cap: 'Market cap (US$)', cap_share: 'Weight in its own market', cap_gdp: 'Market cap / GDP', rev_gdp: 'Revenue / GDP', n: 'Companies',
  };
  const eqDir = meta => (meta.group === 'Size & weight' ? 0 : meta.low_good ? -1 : 1);
  /* one market's company figure off the ▦ grid: the All-sectors column (own / world mix) or one sector's cell */
  function gridMetric(key, cut, usdForce) {
    const M = MG();
    if (!M || !M.metrics) return null;
    const meta = M.metrics.find(m => m.key === key);
    if (!meta) return null;
    const usd = meta.group === 'Performance' && (usdForce === undefined ? cut.usd : !!usdForce);
    const G = gridOf(key, cut, usd);
    if (!G) return null;
    const codes = M.markets.map(m => m.code), si = cut.sec ? M.sectors.indexOf(cut.sec) : -1;
    const tot = (G.tot && G.tot[cut.mix === 'world' ? 'world' : 'own']) || [];
    const val = id => {
      const mi = codes.indexOf(id);
      if (mi < 0) return null;
      const v = si >= 0 ? ((G.v || [])[mi] || [])[si] : tot[mi];
      return fin(v) ? v : null;
    };
    const nArr = si >= 0 ? (((M.cells || {}).n || {})[cut.tape] || []) : ((((M.mkt || {})[cut.tape]) || {}).n || []);
    const n = id => { const mi = codes.indexOf(id); if (mi < 0) return null; const v = si >= 0 ? (nArr[mi] || [])[si] : nArr[mi]; return fin(v) ? v : null; };
    const minN = si >= 0 ? 3 : 5;
    const world = si >= 0 ? (G.world || [])[si] : G.corner;
    const asOf = meta.group === 'Capital' ? M.as_of_val : meta.group === 'Fundamentals' ? M.as_of_fund : M.as_of;
    return { key, src: 'eq', label: (EQ_LONG[key] || meta.label) + (usd ? ' (US$)' : ''), short: meta.label + (usd ? ' US$' : ''),
      fmt: fmtBy(meta.fmt), diff: diffBy(meta.fmt), dir: eqDir(meta), val, n, minN, thin: id => { const k = n(id); return fin(k) && k < minN; },
      thinWord: 'companies', world: fin(world) ? world : null, asOf, group: meta.group };
  }
  /* 🌐: the board's own rows for the Fundamentals and Capital keys (what the table prints); returns and one-sector
     boards read the grid, exactly as the board's fast path does */
  function boardMetric(key, cut, usdForce) {
    const g = gridMetric(key, cut, usdForce), C = CB();
    if (!g || cut.sec || !C || !C.board || !C.faces) return g;
    const face = ['fund', 'cap'].find(f => (C.faces[f] || []).indexOf(key) >= 0);
    if (!face) return g;
    const list = (((C.board[face] || {})[cut.stat] || {})[cut.tape]) || [];
    if (!list.length) return g;
    const by = new Map(list.map(r => [r.market, r])), mixK = cut.mix === 'world' ? 'world' : 'own';
    const val = id => { const r = by.get(id), o = r && r[mixK], v = o && o[key]; return fin(v) ? v : null; };
    const n = id => { const r = by.get(id); return (r && fin(r.n)) ? r.n : null; };
    return Object.assign({}, g, { val, n, minN: 5, thin: id => { const k = n(id); return fin(k) && k < 5; } });
  }
  function eyOf(pe) {
    if (!pe) return null;
    const inv = v => (fin(v) && v > 0 ? 100 / v : null);
    return { key: 'ey', src: 'eq', label: 'Earnings yield (100 ÷ forward P/E)', short: 'Earnings yield', fmt: v => (fin(v) ? v.toFixed(1) + '%' : '—'),
      diff: v => (fin(v) ? sgn(v, 1) + 'pp' : '—'), dir: 0, val: id => inv(pe.val(id)), n: pe.n, minN: pe.minN, thin: pe.thin,
      thinWord: pe.thinWord, world: inv(pe.world), asOf: pe.asOf };
  }
  const BOND_META = {
    wt_gs: ['Credit spread, weighted (bp over the bond’s own currency curve)', 'Spread', v => v.toFixed(0) + ' bp', -1, 'bp'],
    med_gs: ['Median family spread (bp)', 'Med spread', v => v.toFixed(0) + ' bp', -1, 'bp'],
    gov10: ['Home government 10-year yield', 'Home 10Y', v => v.toFixed(2) + '%', -1, 'pp'],
    ytw: ['Bond yield to worst (weighted by face)', 'Bond yield', v => v.toFixed(2) + '%', 0, 'pp'],
    pct_ig: ['Investment grade (% of rated families)', '% IG', v => v.toFixed(0) + '%', 1, 'pp'],
    pct_harsher: ['Priced 2+ notches below their rating (% of families)', '% doubted', v => v.toFixed(1) + '%', -1, 'pp'],
    med_gap: ['Market vs agencies, median notches (+ = market harsher)', 'Med gap', v => sgn(v, 1), -1, 'notch'],
    dist_share: ['Distressed share of debt (≥1,000 bp or ≥10% yield)', 'Distressed', v => v.toFixed(1) + '%', -1, 'pp'],
    dn100: ['Downgrades per 100 families, last 90 days', 'Downgrades', v => v.toFixed(1), -1, ''],
    up100: ['Upgrades per 100 families, last 90 days', 'Upgrades', v => v.toFixed(1), 1, ''],
    debt_cap: ['Bond debt / equity cap (screener reach, not leverage)', 'Debt/Cap', v => v.toFixed(1) + '%', 0, 'pp'],
    wt_dur: ['Duration (years, weighted)', 'Duration', v => v.toFixed(1) + 'y', 0, 'y'],
    wt_dts: ['Duration × spread (DTS, bp·years)', 'DTS', v => v.toFixed(0), -1, ''],
    wt_px: ['Price (% of par, weighted)', 'Price', v => v.toFixed(1), 0, ''],
    out: ['Bonds outstanding (US$)', 'Debt', fmtMoney, 0, ''],
    priced: ['Priced bond families', 'Priced', v => Math.round(v).toLocaleString('en-US'), 0, ''],
  };
  function bondMetric(key, B) {
    const meta = BOND_META[key];
    if (!meta) return null;
    const row = B.row, agg = B.agg;
    const gov = id => { const r = B.macro && (B.macro[id] || B.macro[codeOf(id)]); return (r && !r.c_10Y_suspect && fin(r.c_10Y)) ? r.c_10Y : null; };
    let val;
    if (key === 'gov10') val = gov;
    else if (key === 'ytw') val = id => { const a = agg.get(id); return (a && a.wo > 0) ? a.yw / a.wo : null; };
    else if (key === 'priced') val = id => { const a = agg.get(id); return a ? a.priced : null; };
    else if (key === 'dn100') val = id => { const s = row(id); return (s && s.n > 0 && fin(s.down_90)) ? 100 * s.down_90 / s.n : null; };
    else if (key === 'up100') val = id => { const s = row(id); return (s && s.n > 0 && fin(s.up_90)) ? 100 * s.up_90 / s.n : null; };
    else if (key === 'debt_cap') val = id => { const s = row(id), c = B.cap(id); return (B.all && s && fin(s.out) && c > 0) ? 100 * s.out / c : null; };
    else val = id => { const s = row(id), v = s && s[key]; return fin(v) ? v : null; };
    const u = meta[4];
    const n = id => { const a = agg.get(id); return a ? a.priced : null; };
    return { key, src: 'bond', label: meta[0], short: meta[1], fmt: v => (fin(v) ? meta[2](v) : '—'), dir: meta[3], val,
      n: key === 'gov10' ? null : n, minN: 3, thin: key === 'gov10' ? null : (id => { const k = n(id); return fin(k) && k < 3; }), thinWord: 'priced bond families',
      diff: v => (!fin(v) ? '—' : u === 'bp' ? sgn(v, 0) + ' bp' : u === 'pp' ? sgn(v, 1) + 'pp' : sgn(v, 1)) };
  }
  /* a market's (and optionally one sector's) priced count and face-weighted yield to worst, over the bond rows */
  const AGG = new WeakMap();
  function bondAgg(B, sec) {
    let per = AGG.get(B);
    if (!per) AGG.set(B, per = new Map());
    if (per.has(sec)) return per.get(sec);
    const acc = new Map(), rows = (B.rows && typeof B.rows === 'object') ? Object.values(B.rows) : [];
    for (const r of rows) {
      if (!r || !r.market || (sec !== 'All sectors' && r.sector !== sec)) continue;
      const id = codeOf(r.market);
      let a = acc.get(id);
      if (!a) acc.set(id, a = { yw: 0, wo: 0, priced: 0, fams: 0 });
      a.fams++;
      if (fin(r.gs_w)) a.priced++;
      if (fin(r.ytw_w) && fin(r.out) && r.out > 0) { a.yw += r.ytw_w * r.out; a.wo += r.out; }
    }
    per.set(sec, acc);
    return acc;
  }

  /* ═════════════ the panels (defaults measured: state/LANE_macro-charts-evidence.md) ═════════════ */
  const GRP = {
    econ: ['Economy', 'g-fund'], rates: ['Rates & balances', 'g-bonds'], mkts: ['Stocks', 'g-perf'], cap: ['Capital', 'g-cap'],
    grid: ['Grid', 'g-perf'], credit: ['Credit', 'g-bonds'], ratings: ['Ratings', 'g-cap'], risk: ['Risk', 'g-fund'],
  };
  const C_PANELS = {
    regime: { g: 'econ', t: 'Growth vs inflation', sub: 'which economies run hot, which stall', x: 'gdp_yy', y: 'cpi_yy',
      q: { br: 'Goldilocks', tr: 'Overheating', tl: 'Stagflation', bl: 'Cooling' } },
    real: { g: 'rates', t: 'Inflation vs the policy rate', sub: 'above the line the central bank holds its rate above inflation', x: 'cpi_yy', y: 'policy',
      diag: true, gap: 'real policy rate', zones: { tl: ['Rate above inflation · tight', 'flat'], br: ['Rate below inflation · loose', 'flat'] } },
    real10: { g: 'rates', t: 'Inflation vs the 10-year', sub: 'above the line bond buyers earn more than inflation: a positive real yield', x: 'cpi_yy', y: 'c_10Y',
      diag: true, gap: 'real 10Y', zones: { tl: ['Positive real yield', 'flat'], br: ['Negative real yield', 'flat'] } },
    rg: { g: 'rates', t: 'Real yield vs real growth', sub: 'r − g: above the line the debt grows faster than the economy unless the budget is in surplus', x: 'gdp_yy', y: 'real_10y',
      diag: true, gap: 'r − g', zones: { tl: ['r > g · debt snowballs', 'bad'], br: ['r < g · growth erodes debt', 'good'] } },
    twin: { g: 'rates', t: 'Budget vs current account', sub: 'the twin balances: does the country save or borrow, at home and abroad?', x: 'budget_gdp', y: 'ca_gdp',
      cross: { x: 0, y: 0 }, q: { tr: 'Twin surpluses', bl: 'Twin deficits', tl: 'Borrows at home, saves abroad', br: 'Saves at home, borrows abroad' } },
    extcost: { g: 'rates', t: 'Current account vs the 10-year', sub: 'countries that save abroad tend to borrow cheaply at home', x: 'ca_gdp', y: 'c_10Y',
      q: { br: 'Saver, cheap money', tl: 'Borrower, dear money', tr: 'Saver, still dear', bl: 'Borrower, still cheap' } },
    debt: { g: 'rates', t: 'Debt vs the cost of borrowing', sub: 'what the state owes against what lenders charge it for ten years', x: 'govt_debt_gdp', y: 'c_10Y',
      q: { bl: 'Light debt, cheap', tr: 'Heavy debt, dear', br: 'Heavy debt, still cheap', tl: 'Light debt, dear' } },
    house: { g: 'rates', t: 'Who carries the debt', sub: 'the state or the households', x: 'govt_debt_gdp', y: 'hh_debt_gdp',
      q: { bl: 'Both light', tr: 'Both heavy', tl: 'Households carry it', br: 'The state carries it' } },
    erp: { g: 'mkts', t: 'Stocks vs bonds', sub: 'earnings yield (100 ÷ forward P/E) against the 10-year: above the line stocks out-yield bonds', x: 'c_10Y', y: 'ey',
      diag: true, gap: 'earnings yield − 10Y', zones: { tl: ['Stocks out-yield bonds', 'flat'], br: ['Bonds out-yield stocks', 'flat'] } },
    trend: { g: 'mkts', t: 'Trend vs the latest month', sub: 'which markets lead, which fade', x: 'med_6m', y: 'med_1m',
      q: { tr: 'Leading', tl: 'Recovering', br: 'Fading', bl: 'Lagging' } },
    breadth: { g: 'mkts', t: 'Breadth vs return', sub: 'is the move broad, or carried by a few names?', x: 'breadth50', y: 'med_3m',
      q: { tr: 'Broad advance', tl: 'Narrow leadership', bl: 'Broad decline', br: 'Breadth turning up' } },
    pb: { g: 'mkts', t: 'Return on capital vs price-to-book', sub: 'what is paid for each unit of book, against what that book earns', x: 'med_roic', y: 'med_pb',
      q: { br: 'High return, cheap book', tr: 'Quality priced in', bl: 'Cheap for a reason', tl: 'Paying up for low return' } },
    margin: { g: 'mkts', t: 'Margins vs returns on capital', sub: 'do fat margins turn into high returns?', x: 'med_op_margin', y: 'med_roic',
      q: { tr: 'Rich & efficient', bl: 'Thin & weak', tl: 'Capital-light', br: 'Capital-heavy' } },
    margexp: { g: 'mkts', t: 'Revenue vs earnings growth', sub: 'above the line earnings grow faster than sales: margins are widening', x: 'med_rev_g', y: 'med_eps_g',
      diag: true, gap: 'EPS − revenue growth', zones: { tl: ['Margins widening', 'good'], br: ['Margins narrowing', 'bad'] } },
    hurdle: { g: 'cap', t: 'Growth needed vs growth delivered', sub: 'above the line the price needs revenue growth to speed up', x: 'med_rev_g', y: 'med_req_cagr',
      diag: true, gap: 'needed − delivered', zones: { tl: ['Needs acceleration', 'bad'], br: ['Allows a slowdown', 'good'] } },
  };
  const C_FAMILY = {
    summary: ['regime', 'real', 'real10', 'twin', 'extcost', 'erp'],
    macro: ['regime', 'real', 'real10', 'rg', 'twin', 'extcost', 'debt', 'house'],
    perf: ['trend', 'breadth', 'erp'],
    fund: ['pb', 'margin', 'margexp', 'erp'],
    cap: ['hurdle', 'pb', 'erp'],
  };
  const FAM_WORD = { summary: 'Summary', macro: 'Macro', perf: 'Performance', fund: 'Fundamentals', cap: 'Capital' };
  const S_PANELS = [
    { id: 'strip', kind: 'strip', g: 'grid', t: 'Every sector, every market', sub: 'one row per sector, one dot per market, a tick at the world figure' },
    Object.assign({ id: 'margin' }, C_PANELS.margin),
    Object.assign({ id: 'pb' }, C_PANELS.pb),
    Object.assign({ id: 'trend' }, C_PANELS.trend),
    Object.assign({ id: 'margexp' }, C_PANELS.margexp),
    Object.assign({ id: 'hurdle' }, C_PANELS.hurdle),
  ];
  const B_PANELS = [
    { id: 'doubt', g: 'ratings', t: 'Market doubt vs spread', sub: 'the share of families priced two notches below their rating, against what the market charges', x: 'pct_harsher', y: 'wt_gs',
      q: { bl: 'Trusted & tight', tr: 'Doubted & wide', br: 'Doubted, still tight', tl: 'Wide, not doubted' } },
    { id: 'sov', g: 'credit', t: 'Home 10-year vs credit spread', sub: 'spreads are over each bond’s own currency curve (US$ or €), so a high home 10-year with a wide spread is a country premium', x: 'gov10', y: 'wt_gs',
      q: { bl: 'Cheap money', tr: 'Dear on both', tl: 'Low rates, wide credit', br: 'High rates, tight credit' } },
    { id: 'quality', g: 'credit', t: 'Rating mix vs spread', sub: 'is each market’s spread fair for the quality of its issuers?', x: 'pct_ig', y: 'wt_gs',
      q: { br: 'High grade, tight', tl: 'Low grade, wide', tr: 'Wide for its grade', bl: 'Tight for its grade' } },
    { id: 'price', g: 'risk', t: 'Price vs spread', sub: 'below par on a tight spread is rates; below par on a wide one is credit', x: 'wt_gs', y: 'wt_px',
      q: { tl: 'Near par, tight', bl: 'Below par on rates', br: 'Below par on credit', tr: 'Near par, wide' } },
    { id: 'yield', g: 'risk', t: 'Bond yield vs stock earnings yield', sub: 'what the companies’ bonds pay against what their shares earn: above the line the stocks yield more', x: 'ytw', y: 'ey',
      diag: true, gap: 'earnings yield − bond yield', zones: { tl: ['Stocks out-yield credit', 'flat'], br: ['Credit out-yields stocks', 'flat'] } },
    { id: 'risk', g: 'risk', t: 'Duration vs spread', sub: 'rate risk against credit risk', x: 'wt_dur', y: 'wt_gs',
      q: { bl: 'Short & tight', tr: 'Long & wide', tl: 'Short but wide', br: 'Long but tight' } },
  ];
  const C_OPTIONS = [
    ['Growth', ['gdp_yy', 'gdp_qq', 'ip_yy', 'retail_yy', 'gdp_pc']],
    ['Prices', ['cpi_yy', 'core_cpi_yy', 'ppi_yy']],
    ['Rates & curve', ['policy', 'real_policy', 'c_02Y', 'c_10Y', 'real_10y', 'slope_10_2', 'slope_30_10', 'lending_rate']],
    ['Labour', ['unemp', 'youth_unemp', 'wage_yy']],
    ['Debt & balances', ['govt_debt_gdp', 'budget_gdp', 'govt_spend_gdp', 'hh_debt_gdp', 'private_debt_gdp', 'ext_debt_gdp', 'ca_gdp']],
    ['Mood & money', ['cons_conf', 'bus_conf', 'm2_yy']],
    ['Change over the Δ horizon', ['d:c_10Y', 'd:c_02Y', 'd:policy', 'd:cpi_yy', 'd:gdp_yy', 'd:unemp', 'd:slope_10_2']],
    ['Stocks: valuation', ['med_fwd_pe', 'med_pe', 'med_pb', 'med_ev_ebitda', 'ey', 'med_fcf_yield']],
    ['Stocks: growth & quality', ['med_eps_g', 'med_rev_g', 'med_op_margin', 'med_roic', 'med_roic_spread', 'med_wacc', 'med_req_cagr', 'med_nd_ebitda', 'pct_profitable']],
    ['Stocks: returns', ['med_1m', 'med_3m', 'med_6m', 'med_ytd', 'med_1y', 'breadth50']],
    ['Size', ['cap_gdp']],
  ];
  const B_OPTIONS = [
    ['Spreads & yields', ['wt_gs', 'med_gs', 'gov10', 'ytw', 'ey']],
    ['Ratings', ['pct_ig', 'pct_harsher', 'med_gap', 'dn100', 'up100', 'dist_share']],
    ['Risk & size', ['wt_dur', 'wt_dts', 'wt_px', 'debt_cap', 'out', 'priced']],
  ];

  /* ═════════════ models: one per face ═════════════ */
  const CTX = { countries: { markets: [] }, sectors: { markets: [] } };
  const axesKey = face => 'mch.axes.' + face;
  function axesOf(P, model) {
    const a = (prefJ(axesKey(model.face)) || {})[P.id];
    const ok = k => !!(k && model.metric(k));
    return { x: a && ok(a.x) ? a.x : P.x, y: a && ok(a.y) ? a.y : P.y };
  }
  function memo(fn) {
    const c = new Map();
    return k => { if (!c.has(k)) { let v = null; try { v = fn(k); } catch (e) { warn('metric ' + k, e); } c.set(k, v); } return c.get(k); };
  }
  /* the table's bloc / size filters carry over; its "Only picked" does not — two dots make no chart, and the picks are
     already coloured in every panel */
  const onlyPicked = () => !!((ST() || {}).rotCtryOnly && picks().length);
  function shownMarkets(face, all) {
    if (onlyPicked()) return all;
    const got = (CTX[face] && CTX[face].markets) || [];
    const set = new Set(all);
    const s = got.filter(m => set.has(m));
    return s.length ? s : all;
  }
  const ONLY_NOTE = '“Only picked” trims the table; the charts keep every market, with your picks in colour.';
  const tailsOn = () => pref('mch.tails') !== '0';

  function countriesModel() {
    need('macro'); need('grid'); need('board');
    const M = MAC();
    if (M === undefined) return { wait: 'Loading the country macro feed…' };
    if (!M || !M.markets) return { wait: 'country_macro.json is missing or failed to load, so there is nothing to plot.' };
    const st = ST() || {};
    const fam = C_FAMILY[famNow()] ? famNow() : 'summary';
    const H = st.macroHorizon || '1M';
    const cut = eqCut('countries');
    const ids = shownMarkets('countries', Object.keys(M.markets));
    const gdp = id => { const r = M.markets[id]; return (r && fin(r.gdp_usd)) ? r.gdp_usd : 0; };
    const metric = memo(k => {
      if (k === 'ey') return eyOf(boardMetric('med_fwd_pe', cut));
      if (k.startsWith('d:')) return changeMetric(k.slice(2), H);
      return macroMetric(k) || boardMetric(k, cut);
    });
    const notes = [];
    if (MG() === undefined) notes.push('Loading the company figures…');
    if (MG() && !toolbarDefault()) notes.push('<span class="w">Company figures are the nightly default cut (≥ $50M/day, every listing): the table follows your toolbar, these dots do not.</span>');
    if (cut.sec) notes.push('Company figures: ' + E(cut.sec) + ' only.');
    if (cut.usd) notes.push('Returns in US$ (China’s are not restated: the board has no CNY cross).');
    if (onlyPicked()) notes.push(ONLY_NOTE);
    return {
      face: 'countries', unit: 'markets', metric, refMode: 'median', H, cut, tails: tailsOn(), canTail: true,
      dots: ids.map(id => ({ id, name: fullName(id), short: shortName(id), w: gdp(id) })),
      panels: C_FAMILY[fam].map(id => Object.assign({ id }, C_PANELS[id])),
      options: C_OPTIONS,
      what: `${FAM_WORD[fam]} <em>· ${C_FAMILY[fam].length} questions · the Family chips above switch the set</em>`,
      notes,
      foot: 'Corners: green = better than the median market on both axes, red = worse on both, each axis in its own direction '
        + '(lower is better for inflation, debt, yields and multiples). Dashed lines = the median market; ▸ = past the axis edge; '
        + 'faded dots rest on fewer than five companies.',
      how: 'Every dot is one market. Macro values are the latest print from the TradingView ECONOMICS feed and the sovereign curve; each '
        + 'panel’s note gives the print month, and a dashed ring marks a print older than its usual cadence (or dated in the future, i.e. a '
        + 'forecast). Tails run from where the market stood 12 months ago (24 for yearly prints such as debt and the budget) to today, and are '
        + 'drawn only where the change history reaches the print on screen. Company figures (P/E, returns, ROIC) are the board’s own '
        + 'aggregates on its Stat, Tape and Mix chips. Click a market to pick it: it is coloured in every chart and pinned at the top of the table.',
    };
  }

  function sectorsModel() {
    need('grid');
    const M = MG();
    if (M === undefined) return { wait: 'Loading the market × sector grid…' };
    if (!M || !M.grid) return { wait: 'macro_grid.json is missing or failed to load, so there is nothing to plot.' };
    const cut = eqCut('sectors');
    const codes = M.markets.map(m => m.code);
    const ids = shownMarkets('sectors', codes);
    const capOf = id => { const mi = codes.indexOf(id), c = M.mkt && M.mkt[cut.tape] && M.mkt[cut.tape].cap; return (c && fin(c[mi])) ? c[mi] : 0; };
    const dotsMode = pref('mch.dots') === 'secs' ? 'secs' : 'mkts';
    let sec = pref('mch.sec') || '';
    if (sec && M.sectors.indexOf(sec) < 0) sec = '';
    const P0 = picks();
    let mkt = pref('mch.mkt') || P0.find(m => codes.indexOf(m) >= 0) || 'US';
    if (codes.indexOf(mkt) < 0) mkt = codes[0];
    let metric, dots, refMode;
    if (dotsMode === 'secs') {
      const mi = codes.indexOf(mkt);
      const cellN = ((((M.cells || {}).n || {})[cut.tape]) || [])[mi] || [];
      metric = memo(k => {
        const meta = (M.metrics || []).find(m => m.key === k);
        if (!meta) return null;
        const G = gridOf(k, cut, cut.usd && meta.group === 'Performance');
        if (!G) return null;
        const si = s => M.sectors.indexOf(s);
        const own = ((G.tot || {})[cut.mix === 'world' ? 'world' : 'own'] || [])[mi];
        const n = s => { const v = cellN[si(s)]; return fin(v) ? v : null; };
        return { key: k, src: 'eq', label: EQ_LONG[k] || meta.label, short: meta.label, fmt: fmtBy(meta.fmt), diff: diffBy(meta.fmt), dir: eqDir(meta),
          val: s => { const v = ((G.v || [])[mi] || [])[si(s)]; return fin(v) ? v : null; },
          from: s => { const v = (G.world || [])[si(s)]; return fin(v) ? v : null; },
          n, minN: 3, thin: s => { const v = n(s); return fin(v) && v < 3; }, thinWord: 'companies',
          own: fin(own) ? own : null, world: fin(G.corner) ? G.corner : null };
      });
      dots = M.sectors.map((s, si) => ({ id: s, name: s, short: secShort(s), self: true, w: fin(cellN[si]) ? cellN[si] : 0 }))
        .filter(d => d.id !== 'Other' && d.w > 0);
      refMode = 'own';
    } else {
      const scut = Object.assign({}, cut, { sec });
      metric = memo(k => (k === 'ey' ? eyOf(gridMetric('med_fwd_pe', scut)) : gridMetric(k, scut)));
      dots = ids.map(id => ({ id, name: fullName(id), short: shortName(id), w: capOf(id) }));
      refMode = 'world';
    }
    const notes = [];
    if (!toolbarDefault()) notes.push('<span class="w">These charts read the nightly default cut (≥ $50M/day, every listing): the grid follows your toolbar, the dots do not.</span>');
    if (cut.tape === 'filtered' && (sec || dotsMode === 'secs')) notes.push('Many market × sector cells rest on one or two companies on the filtered tape (faded): the Tape chip’s Full tape fills them out.');
    if (onlyPicked()) notes.push(ONLY_NOTE);
    return {
      face: 'sectors', unit: dotsMode === 'secs' ? 'sectors' : 'markets', dots, metric, refMode, cut, dotsMode, sec, mkt, codes,
      secOpts: M.sectors.filter(s => s !== 'Other'), tails: tailsOn(), canTail: dotsMode === 'secs', minDots: 5,
      panels: S_PANELS.map(P => Object.assign({}, P)),
      options: ['Size & weight', 'Fundamentals', 'Capital', 'Performance'].map(g => [g, (M.metrics || []).filter(m => m.group === g).map(m => m.key)]),
      what: dotsMode === 'secs' ? `${E(fullName(mkt))}’s sectors <em>· tails from the world’s same sector</em>` : `${sec ? E(sec) : 'All sectors'} <em>· one dot per market</em>`,
      notes,
      foot: (dotsMode === 'secs'
        ? `Dots are ${E(fullName(mkt))}’s sectors; dashed lines = ${E(fullName(mkt))} overall; tails start at the world’s figure for the same sector, so a long tail is a big country effect. `
        : 'Dashed lines, and the ticks on the strip, = the world figure for the same sector (every market pooled). ')
        + 'Corners: green = better than that reference on both axes, red = worse on both; ▸ = past the axis edge; faded dots rest on few companies.',
      how: 'The strip reads the Metric picker above (and its vs World mode): one row per sector, one dot per market, so a row that spreads wide is '
        + 'an industry where the country matters. The scatter panels compare markets inside ONE sector (pick it in the bar; All sectors = each market '
        + 'overall on the Mix chip) or — Dots: Sectors — one market’s own sectors. Every figure is the grid’s own cell, on its Stat and Tape chips.',
    };
  }

  function bondsModel() {
    need('bonds'); need('macro'); need('grid'); need('board');
    const B = BND();
    if (B === undefined) return { wait: 'Loading bonds…' };
    if (!B || !Array.isArray(B.sectors)) return { wait: 'The bonds feed (bonds_by_symbol.json) is missing, so there is nothing to plot.' };
    const st = ST() || {};
    const rows = B.sectors;
    const secs = [...new Set(rows.filter(s => s.total !== true && s.market !== 'All').map(s => s.sector))]
      .filter(s => rows.filter(r => r.total !== true && r.sector === s && r.market !== 'All').length >= 5).sort();
    let bsec = pref('mch.bsec') || 'All sectors';
    if (bsec !== 'All sectors' && secs.indexOf(bsec) < 0) bsec = 'All sectors';
    const allSec = bsec === 'All sectors';
    const mine = rows.filter(s => s.market !== 'All' && (allSec ? s.total === true : (s.total !== true && s.sector === bsec)));
    const byId = new Map(mine.map(s => [codeOf(s.market), s]));
    const rot = st.data && st.data.rotation;
    const regs = (rot && rot !== 'error' && rot.regions) || null;
    const capOf = id => { if (!regs) return null; const e = regs[regOf(id)] || regs[id] || regs[fullName(id)]; return (e && fin(e.cap)) ? e.cap : null; };
    const macro = MAC() && MAC().markets;
    const agg = bondAgg(B, bsec);
    const ctx = { row: id => byId.get(id) || null, cap: capOf, macro, all: allSec, agg };
    const cut = eqCut('bonds'), M = MG();
    const gics = !!(M && M.sectors && M.sectors.indexOf(bsec) >= 0);
    /* the earnings yield: the 🌐 board's own market figure for All sectors (the same number the Countries charts plot),
       the ▦ grid's cell for one GICS sector, nothing for the bond feed's non-GICS sectors */
    const metric = memo(k => {
      if (k === 'ey') {
        const ecut = Object.assign({}, cut, { sec: allSec ? '' : bsec, mix: 'own' });
        return allSec ? eyOf(boardMetric('med_fwd_pe', ecut)) : gics ? eyOf(gridMetric('med_fwd_pe', ecut)) : null;
      }
      return bondMetric(k, ctx);
    });
    const priced = [], unpriced = [];
    for (const [id, s] of byId) (fin(s.wt_gs) ? priced : unpriced).push(id);
    const notes = [];
    if (unpriced.length) notes.push(`${E(unpriced.map(readName).join(', '))} left out: no priced bond spread${allSec && unpriced.indexOf('Taiwan') >= 0 ? ' (Taiwan’s three families are unpriced convertibles)' : ''}.`);
    const asOf = B.meta && B.meta.as_of;
    return {
      face: 'bonds', unit: 'markets', metric, refMode: 'median', bsec, secs, tails: false, canTail: false,
      dots: priced.map(id => ({ id, name: fullName(id), short: shortName(id), w: (byId.get(id) || {}).out || 0 })),
      panels: B_PANELS.map(P => Object.assign({}, P)),
      options: B_OPTIONS,
      what: `${allSec ? 'All sectors' : E(bsec)} <em>· ${priced.length} markets${asOf ? ' · bonds as of ' + E(String(asOf).slice(0, 10)) : ''}</em>`,
      notes,
      foot: 'Corners: green = better than the median market on both axes, red = worse on both (lower is better for spreads, doubt and '
        + 'distress). Dashed lines = the median market; ▸ = past the axis edge; faded dots rest on fewer than three priced bond families.',
      how: 'Every dot is one market’s corporate bond market, as the table rows are: spreads and prices weighted by face outstanding, '
        + 'medians across bond families. Spreads are TradingView’s g-spread over each bond’s OWN currency curve (US$ or €), not over the home '
        + 'government, so the home 10-year shows the country premium beside it. The bond yield is the face-weighted yield to worst of the '
        + 'priced families; the earnings yield is 100 ÷ the market’s forward P/E (All sectors, or the same GICS sector).',
    };
  }
  function buildModel(face) {
    const m = face === 'countries' ? countriesModel() : face === 'sectors' ? sectorsModel() : bondsModel();
    if (!m.wait) { m.picks = picks(); m.face = face; }
    return m;
  }

  /* ═════════════ drawing: shared scale helpers ═════════════ */
  function fence(vals, keep) {
    const t = vals.filter(fin).sort((a, b) => a - b);
    if (!t.length) return [0, 1];
    const n = t.length;
    let lo = t[0], hi = t[n - 1];
    if (n >= 6) {
      const q1 = t[Math.floor((n - 1) * 0.25)], q3 = t[Math.ceil((n - 1) * 0.75)], iqr = q3 - q1;
      if (iqr > 0) { lo = Math.max(lo, q1 - 2 * iqr); hi = Math.min(hi, q3 + 2 * iqr); }
    }
    for (const k of keep || []) if (fin(k)) { if (k < lo) lo = k; if (k > hi) hi = k; }
    if (!(hi > lo)) { const d = Math.abs(lo) * 0.1 || 1; lo -= d; hi += d; }
    const pad = (hi - lo) * 0.07;
    return [lo - pad, hi + pad];
  }
  function ticks(lo, hi, n) {
    const span = hi - lo;
    if (!(span > 0)) return [lo];
    const raw = span / Math.max(1, n), mag = Math.pow(10, Math.floor(Math.log10(raw))), e = raw / mag;
    const step = (e >= 7.5 ? 10 : e >= 3.5 ? 5 : e >= 1.5 ? 2 : 1) * mag;
    const out = [];
    for (let t = Math.ceil(lo / step) * step; t <= hi + step * 1e-9; t += step) out.push(Math.abs(t) < step * 1e-9 ? 0 : +t.toPrecision(12));
    return out;
  }
  const svgOpen = (W, H, label) => `<svg class="cmp-svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${E(label)}">`;

  /* ═════════════ the scatter panel ═════════════ */
  function drawScatter(plot, P, mx, my, model, dflt) {
    const W = plot.clientWidth;
    if (!W) return null;
    const H = W < 420 ? 232 : 252;
    const P0 = model.picks, notes = [];
    const pts = [], miss = [];
    /* tails: macro × macro on 🌐 (12 months; 24 when an axis prints yearly), world → market on ▦ sectors */
    const tailH = model.face === 'countries' ? ([mx, my].some(m => m.cadence === 'annual') ? '24M' : '12M') : null;
    const wantTails = model.tails && model.canTail && !!(mx.from && my.from) && (model.face !== 'countries' || (mx.tailable && my.tailable));
    let nLag = 0, nNone = 0;
    const lagAx = new Set();
    for (const d of model.dots) {
      const x = mx.val(d.id), y = my.val(d.id);
      if (!fin(x) || !fin(y)) { miss.push(d); continue; }
      const p = { id: d.id, name: d.name, short: d.short, w: d.w || 0, x, y, pin: d.self ? -1 : P0.indexOf(d.id), self: !!d.self };
      if (wantTails) {
        const x0 = mx.from(d.id, tailH), y0 = my.from(d.id, tailH);
        if (fin(x0) && fin(y0)) { if (x0 !== x || y0 !== y) { p.x0 = x0; p.y0 = y0; } }
        else if (model.face === 'countries') {
          const sx = mx.tailState ? mx.tailState(d.id, tailH) : 'ok', sy = my.tailState ? my.tailState(d.id, tailH) : 'ok';
          if (sx === 'lag' || sy === 'lag') { nLag++; if (sx === 'lag') lagAx.add(mx.short); if (sy === 'lag') lagAx.add(my.short); }
          else if (sx === 'none' || sy === 'none') nNone++;
        }
      }
      p.stale = !!((mx.stale && mx.stale(d.id)) || (my.stale && my.stale(d.id)));
      p.thin = !!((mx.thin && mx.thin(d.id)) || (my.thin && my.thin(d.id)));
      const nn = (my.n && my.n(d.id)) != null ? my.n(d.id) : (mx.n ? mx.n(d.id) : null);
      p.n = fin(nn) ? nn : null;
      pts.push(p);
    }
    if (miss.length) {
      const nm = miss.slice(0, 5).map(d => d.short).join(', ') + (miss.length > 5 ? '…' : '');
      notes.push(`${miss.length} of ${model.dots.length} ${model.unit} lack a value (${nm})`);
    }
    const minDots = model.minDots || 3;
    if (pts.length < minDots) {
      const what = model.unit === 'sectors' ? 'sector' : 'market';
      return { empty: pts.length
        ? `Only ${pts.length} ${what}${pts.length === 1 ? '' : 's'} report both ${my.short} and ${mx.short} here${model.face === 'sectors' && model.sec ? ': try All sectors, or the Full tape' : ''}.`
        : `No ${model.unit} here report both ${my.short} and ${mx.short}.`, notes };
    }
    const solid = pts.filter(p => !p.thin), base = solid.length >= 3 ? solid : pts;
    const diag = !!(dflt && P.diag);
    const cross = dflt ? (P.cross || {}) : {};
    const refOf = (m, ax) => (fin(cross[ax]) ? cross[ax]
      : (model.refMode === 'world' && fin(m.world)) ? m.world
        : (model.refMode === 'own' && fin(m.own)) ? m.own : median(base.map(p => p[ax])));
    const rx = refOf(mx, 'x'), ry = refOf(my, 'y');
    const refWord = fin(cross.x) ? 'zero' : model.refMode === 'world' ? 'world' : model.refMode === 'own' ? fullName(model.mkt) + ' overall' : 'median';
    const xs = pts.map(p => p.x).concat(pts.filter(p => fin(p.x0)).map(p => p.x0));
    const ys = pts.map(p => p.y).concat(pts.filter(p => fin(p.y0)).map(p => p.y0));
    const keepPts = pts.filter(p => p.pin >= 0);
    let dx, dy;
    if (diag) { dx = dy = fence(xs.concat(ys), keepPts.map(p => p.x).concat(keepPts.map(p => p.y))); }
    else { dx = fence(xs, keepPts.map(p => p.x).concat(fin(rx) ? [rx] : [])); dy = fence(ys, keepPts.map(p => p.y).concat(fin(ry) ? [ry] : [])); }
    const L = 52, R = W - 12, T = 8, B = H - 22;
    const X = v => L + (v - dx[0]) / (dx[1] - dx[0]) * (R - L);
    const Y = v => B - (v - dy[0]) / (dy[1] - dy[0]) * (B - T);
    let g = '';
    const corners = { tl: [L + 6, T + 12, 'start'], tr: [R - 6, T + 12, 'end'], bl: [L + 6, B - 6, 'start'], br: [R - 6, B - 6, 'end'] };
    const capBoxes = [];
    const corner = (k, s, cls) => {
      const [x, y, a] = corners[k], w = s.length * 6.5 + 6;   // 9px bold capitals with .07em tracking
      g += `<text x="${x}" y="${y}" text-anchor="${a}" class="cmp-ql ${cls}">${E(s.toUpperCase())}</text>`;
      const x0 = a === 'start' ? x : x - w;
      capBoxes.push({ x0, x1: x0 + w, y0: y - 10, y1: y + 3 });
    };
    const inX = v => fin(v) && v > dx[0] && v < dx[1], inY = v => fin(v) && v > dy[0] && v < dy[1];
    let good = null, bad = null, labels = null;
    if (diag) {
      const z = P.zones || null, up = z ? z.tl[1] : null;
      if (up === 'good' || up === 'bad') {
        g += `<path d="M${L} ${T}L${L} ${B}L${R} ${T}Z" class="${up === 'good' ? 'cmp-qg' : 'cmp-qb'}"/><path d="M${R} ${B}L${L} ${B}L${R} ${T}Z" class="${up === 'good' ? 'cmp-qb' : 'cmp-qg'}"/>`;
      }
      g += `<line x1="${L}" y1="${B}" x2="${R}" y2="${T}" class="cmp-diag"/>`;
      if (z) { corner('tl', z.tl[0], z.tl[1]); corner('br', z.br[0], z.br[1]); }
    } else if (inX(rx) && inY(ry)) {
      const qx = X(rx), qy = Y(ry), gx = mx.dir, gy = my.dir;
      good = gx && gy ? (gy > 0 ? 't' : 'b') + (gx > 0 ? 'r' : 'l') : null;
      bad = good ? (good[0] === 't' ? 'b' : 't') + (good[1] === 'r' ? 'l' : 'r') : null;
      const rect = (k, cls) => {
        const x0 = k[1] === 'l' ? L : qx, x1 = k[1] === 'l' ? qx : R, y0 = k[0] === 't' ? T : qy, y1 = k[0] === 't' ? qy : B;
        g += `<rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${Math.max(0, x1 - x0).toFixed(1)}" height="${Math.max(0, y1 - y0).toFixed(1)}" class="${cls}"/>`;
      };
      if (good) { rect(good, 'cmp-qg'); rect(bad, 'cmp-qb'); }
      labels = dflt && P.q ? P.q : (good ? { [good]: 'better on both', [bad]: 'worse on both' } : null);
      if (labels) for (const k of ['tl', 'tr', 'bl', 'br']) if (labels[k]) corner(k, labels[k], k === good ? 'good' : k === bad ? 'bad' : 'flat');
    }
    const yt = ticks(dy[0], dy[1], 5);
    for (const t of yt) {
      if (t < dy[0] || t > dy[1]) continue;
      g += `<line x1="${L}" x2="${R}" y1="${Y(t).toFixed(1)}" y2="${Y(t).toFixed(1)}" class="cmp-grid"/><text x="${L - 6}" y="${(Y(t) + 3).toFixed(1)}" class="cmp-tick" text-anchor="end">${E(my.fmt(t))}</text>`;
    }
    const xt = ticks(dx[0], dx[1], Math.max(3, Math.min(7, Math.floor((R - L) / 70))));
    for (const t of xt) {
      if (t < dx[0] || t > dx[1]) continue;
      g += `<line x1="${X(t).toFixed(1)}" x2="${X(t).toFixed(1)}" y1="${T}" y2="${B}" class="cmp-grid v"/><text x="${X(t).toFixed(1)}" y="${H - 7}" class="cmp-tick" text-anchor="middle">${E(mx.fmt(t))}</text>`;
    }
    if (dy[0] < 0 && dy[1] > 0) g += `<line x1="${L}" x2="${R}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" class="cmp-zero"/>`;
    if (dx[0] < 0 && dx[1] > 0) g += `<line x1="${X(0).toFixed(1)}" x2="${X(0).toFixed(1)}" y1="${T}" y2="${B}" class="cmp-zero"/>`;
    if (!diag) {
      if (inX(rx)) g += `<line x1="${X(rx).toFixed(1)}" x2="${X(rx).toFixed(1)}" y1="${T}" y2="${B}" class="cmp-med"/>`;
      if (inY(ry)) g += `<line x1="${L}" x2="${R}" y1="${Y(ry).toFixed(1)}" y2="${Y(ry).toFixed(1)}" class="cmp-med"/>`;
    }
    g += `<rect x="${L}" y="${T}" width="${R - L}" height="${B - T}" class="cmp-frame"/>`;
    /* points, clamped to the frame (an arrow when beyond it) */
    const cx = v => Math.max(dx[0], Math.min(dx[1], v)), cy = v => Math.max(dy[0], Math.min(dy[1], v));
    let clipped = 0;
    for (const p of pts) {
      p.px = X(cx(p.x)); p.py = Y(cy(p.y));
      p.clip = (p.x > dx[1] ? 'r' : p.x < dx[0] ? 'l' : '') + (p.y > dy[1] ? 't' : p.y < dy[0] ? 'b' : '');
      if (p.clip) clipped++;
      p.r = p.pin >= 0 ? 5.4 : p.self ? 5 : 4.2;
      p.col = p.pin >= 0 ? pinCol(p.pin) : p.self ? 'var(--accent)' : null;
    }
    if (clipped) notes.push(`${clipped} beyond the axis (▸ on the edge)`);
    const st = p => (p.col ? ` style="--c:${p.col}"` : '');
    const mk = p => ` data-mk="${E(p.id)}"`;
    const thinC = p => (p.thin ? ' mch-thin' : '');
    let nTail = 0;
    for (const p of pts) {                                   // tails first, under every dot
      if (!fin(p.x0)) continue;
      const x0 = X(cx(p.x0)), y0 = Y(cy(p.y0));
      if (Math.hypot(x0 - p.px, y0 - p.py) < 2) continue;
      nTail++;
      const cls = (p.pin >= 0 ? ' pin' : '') + thinC(p);
      g += `<line x1="${x0.toFixed(1)}" y1="${y0.toFixed(1)}" x2="${p.px.toFixed(1)}" y2="${p.py.toFixed(1)}" class="mch-tail${cls}"${mk(p)}${st(p)}/>`
        + `<circle cx="${x0.toFixed(1)}" cy="${y0.toFixed(1)}" r="2.1" class="mch-tail0${cls}"${mk(p)}${st(p)}/>`;
    }
    const order = [...pts.filter(p => p.pin < 0 && !p.self), ...pts.filter(p => p.self), ...pts.filter(p => p.pin >= 0)];
    let nStale = 0, nThin = 0;
    for (const p of order) {
      const cls = (p.pin >= 0 ? 'pin' : p.self ? 'self' : 'peer') + (p.stale ? ' mch-stale' : '') + thinC(p);
      if (p.stale) nStale++;
      if (p.thin) nThin++;
      if (p.clip) {
        const d = p.clip.includes('r') ? [1, 0] : p.clip.includes('l') ? [-1, 0] : p.clip.includes('t') ? [0, -1] : [0, 1];
        const s = p.r + 1.5, x = p.px, y = p.py;
        const tri = d[0] ? `M${x + d[0] * s} ${y}L${x - d[0] * s * 0.6} ${y - s * 0.8}L${x - d[0] * s * 0.6} ${y + s * 0.8}Z`
          : `M${x} ${y + d[1] * s}L${x - s * 0.8} ${y - d[1] * s * 0.6}L${x + s * 0.8} ${y - d[1] * s * 0.6}Z`;
        g += `<path d="${tri}" class="cmp-dot ${cls}"${mk(p)}${st(p)}/>`;
      } else {
        g += `<circle cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="${p.r}" class="cmp-dot ${cls}"${mk(p)}${st(p)}/>`;
      }
    }
    if (nStale) notes.push(`${nStale} on an old or forward-dated print (dashed ring)`);
    if (nThin) {
      const tw = (my.thin && my.thinWord) || (mx.thin && mx.thinWord) || 'companies', mn = (my.thin && my.minN) || (mx.thin && mx.minN) || 5;
      notes.push(`${nThin} faded: fewer than ${mn} ${tw}`);
    }
    /* labels: greedy right, left, above, below; picks first, then the biggest */
    const placed = [...capBoxes, ...pts.map(p => ({ x0: p.px - p.r - 1, x1: p.px + p.r + 1, y0: p.py - p.r - 1, y1: p.py + p.r + 1 }))];
    const hit = b => placed.some(q => b.x0 < q.x1 && b.x1 > q.x0 && b.y0 < q.y1 && b.y1 > q.y0);
    const lorder = [...pts.filter(p => p.pin >= 0), ...pts.filter(p => p.pin < 0 && !p.thin).sort((a, b) => b.w - a.w), ...pts.filter(p => p.pin < 0 && p.thin)];
    for (const p of lorder) {
      const s = p.short, strong = p.pin >= 0;
      const w = s.length * (strong ? 6.2 : 5.5) + 2, h = 10, r = p.r + 3;
      const cls = (strong ? 'pin' : p.self ? 'self' : 'peer') + thinC(p);
      let done = false;
      const spots = [[p.px + r, p.py + 3.5, 'start'], [p.px - r, p.py + 3.5, 'end'], [p.px, p.py - r - 1, 'middle'], [p.px, p.py + r + 8, 'middle'],
        [p.px + r - 2, p.py - r, 'start'], [p.px - r + 2, p.py - r, 'end'], [p.px + r - 2, p.py + r + 7, 'start'], [p.px - r + 2, p.py + r + 7, 'end']];
      for (const [x, y, a] of spots) {
        const bx = a === 'start' ? x : a === 'end' ? x - w : x - w / 2, b = { x0: bx, x1: bx + w, y0: y - h + 2, y1: y + 2 };
        if (b.x0 < L - 2 || b.x1 > W - 1 || b.y0 < 0 || b.y1 > B + 1 || hit(b)) continue;
        g += `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${a}" class="cmp-lab ${cls}"${mk(p)}${st(p)}>${E(s)}</text>`;
        placed.push(b); done = true; break;
      }
      if (!done && strong) g += `<text x="${(p.px + r).toFixed(1)}" y="${(p.py + 3.5).toFixed(1)}" class="cmp-lab pin"${mk(p)}${st(p)}>${E(s)}</text>`;
    }
    plot.innerHTML = svgOpen(W, H, my.label + ' against ' + mx.label) + g + '</svg>';
    /* the note: print months for the macro axes, and what the tails mean */
    const printMonth = m => { if (!m.asof) return ''; const ms = pts.map(p => m.asof(p.id)).filter(Boolean).sort(); return ms.length ? monthOf(ms[Math.floor((ms.length - 1) / 2)]) : ''; };
    const pm = [[my, printMonth(my)], [mx, printMonth(mx)]].filter(([m, s]) => s && m.cadence && m.cadence !== 'daily');
    if (pm.length) notes.push('prints: ' + pm.map(([m, s]) => `${m.short} ${s}`).join(', '));
    if (nTail) notes.push(model.unit === 'sectors' ? 'tails: from the world’s same sector' : `tails: from ${tailH === '24M' ? '24' : '12'} months ago`);
    if (nLag) {
      const nm = [...lagAx];
      notes.push(`no tail for ${nLag === pts.length ? 'any market' : nLag}: the ${nm.join(' and ')} ${nm.length > 1 ? 'histories stop' : 'history stops'} a print or two before the one shown`);
    }
    if (nNone) notes.push(`no tail for ${nNone}: no history that far back`);
    const ctx = { pts, mx, my, rx, ry, diag, refWord, model, P, dflt, tailH };
    plot._pts = pts;
    plot._tip = p => tipScatter(p, ctx);
    return { read: readScatter(ctx, good, bad, labels, dx, dy), notes };
  }

  /* the one-line read: the markets in the corners that matter, with the numbers (faded dots never named) */
  function nameHtml(p) {
    const n = p.self ? p.short : readName(p.id);
    return p.pin >= 0 ? `<span class="p" style="--c:${pinCol(p.pin)}">${E(n)}</span>` : E(n);
  }
  function readScatter(c, good, bad, labels, dx, dy) {
    const { mx, my, rx, ry, diag, P } = c;
    const pts = c.pts.filter(p => !p.thin || p.pin >= 0);
    if (diag) {
      const z = (P.zones || {});
      const gap = p => p.y - p.x;
      const up = pts.filter(p => gap(p) > 0).sort((a, b) => gap(b) - gap(a));
      const dn = pts.filter(p => gap(p) < 0).sort((a, b) => gap(a) - gap(b));
      const df = my.diff || mx.diff || (v => sgn(v, 1));
      /* named examples: picks first, then the widest gaps among the dots ON the chart (a value parked past the axis
         edge is usually a base effect, and the note already counts it); the count in brackets includes every dot */
      const named = a => [...a.filter(p => p.pin >= 0), ...a.filter(p => p.pin < 0 && !p.clip)].slice(0, 3);
      const list = a => named(a).map(p => `${nameHtml(p)} ${E(df(gap(p)))}`).join(', ') + (a.length > 3 ? ` +${a.length - Math.min(3, named(a).length)}` : '');
      const cls = k => (z[k] && z[k][1] === 'good' ? 'g' : z[k] && z[k][1] === 'bad' ? 'r' : 'k');
      const lab = (k, d) => E((z[k] && z[k][0]) || d);
      return `<span class="${cls('tl')}">${lab('tl', 'Above the line')}</span> (${up.length}): ${up.length ? list(up) : 'none'}`
        + ` · <span class="${cls('br')}">${lab('br', 'Below')}</span> (${dn.length}): ${dn.length ? list(dn) : 'none'}`;
    }
    if (!fin(rx) || !fin(ry)) return '';
    const sx = (dx[1] - dx[0]) || 1, sy = (dy[1] - dy[0]) || 1;
    const corner = p => (p.y >= ry ? 't' : 'b') + (p.x >= rx ? 'r' : 'l');
    const far = p => Math.hypot((p.x - rx) / sx, (p.y - ry) / sy);
    const q = labels || {};
    let show = good && bad ? [good, bad] : ['tr', 'bl', 'tl', 'br'].filter(k => q[k]);
    if (!good) show = show.map(k => [k, pts.filter(p => corner(p) === k).length]).sort((a, b) => b[1] - a[1]).slice(0, 2).map(a => a[0]);
    if (!show.length) return '';
    return show.map(k => {
      const m = pts.filter(p => corner(p) === k).sort((a, b) => (b.pin >= 0) - (a.pin >= 0) || far(b) - far(a));
      const cls = k === good ? 'g' : k === bad ? 'r' : 'k';
      const lab = q[k] ? q[k].charAt(0).toUpperCase() + q[k].slice(1) : k;
      return `<span class="${cls}">${E(lab)}</span> (${m.length}): ${m.length ? m.slice(0, 3).map(nameHtml).join(', ') + (m.length > 3 ? ` +${m.length - 3}` : '') : 'none'}`;
    }).join(' · ');
  }
  function rankOf(pts, p, ax, dir) {
    const v = p[ax], vs = pts.map(q => q[ax]).filter(fin);
    const better = dir < 0 ? vs.filter(u => u < v).length : vs.filter(u => u > v).length;
    return { rank: better + 1, n: vs.length };
  }
  function tipScatter(p, c) {
    const { pts, mx, my, rx, ry, diag, refWord, model, tailH } = c;
    const rk = (m, ax) => {
      if (!m.dir) { const r = rankOf(pts, p, ax, 1); return ` <em>${r.rank === 1 ? 'highest' : '#' + r.rank + ' highest'} of ${r.n}</em>`; }
      const r = rankOf(pts, p, ax, m.dir); return ` <em>rank ${r.rank}/${r.n}</em>`;
    };
    const ref = (m, v) => (fin(v) && !diag ? ` <em>${E(refWord)} ${E(m.fmt(v))}</em>` : '');
    const col = p.col || 'var(--muted)';
    let h = `<b style="--c:${col}"><i></i>${E(p.self ? p.name : p.name)}${p.self && model.mkt ? ` <span>${E(fullName(model.mkt))}</span>` : ''}</b>`
      + `<div class="r"><span>${E(my.short)}</span><span>${E(my.fmt(p.y))}${rk(my, 'y')}${ref(my, ry)}</span></div>`
      + `<div class="r"><span>${E(mx.short)}</span><span>${E(mx.fmt(p.x))}${rk(mx, 'x')}${ref(mx, rx)}</span></div>`;
    if (diag) h += `<div class="r"><span>${E(c.P.gap || 'gap')}</span><span>${E((my.diff || mx.diff)(p.y - p.x))}</span></div>`;
    if (fin(p.x0)) {
      const when = model.unit === 'sectors' ? 'world, same sector' : (tailH === '24M' ? '24 months ago' : '12 months ago');
      h += `<div class="r"><span>${E(when)}</span><span>${E(my.short)} ${E(my.fmt(p.y0))} · ${E(mx.short)} ${E(mx.fmt(p.x0))}</span></div>`;
    }
    const pr = [my, mx].filter(m => m.asof && m.cadence && m.cadence !== 'daily').map(m => { const a = m.asof(p.id); return a ? `${m.short} ${monthOf(a)}` : ''; }).filter(Boolean);
    if (pr.length) h += `<div class="r"><span>print</span><span>${E(pr.join(' · '))}${p.stale ? ' <em>old or forward-dated</em>' : ''}</span></div>`;
    if (fin(p.n)) h += `<div class="r"><span>based on</span><span>${p.n.toLocaleString('en-US')} ${E((my.n ? my.thinWord : mx.thinWord) || 'companies')}${p.thin ? ' <em>thin</em>' : ''}</span></div>`;
    const pickWord = model.face === 'bonds' ? 'click to pick: coloured in every chart (the Countries table pins it too)'
      : 'click to pick: coloured in every chart, pinned in the table';
    h += `<div class="h">${p.self ? 'click to compare markets in this sector' : p.pin >= 0 ? 'picked · click to unpick' : pickWord}</div>`;
    return h;
  }

  /* ═════════════ the ▦ strip: one row per sector, one dot per market ═════════════ */
  function stripData(model) {
    const M = MG();
    if (!M || !M.metrics) return null;
    const k = gridKey(), meta = M.metrics.find(m => m.key === k);
    if (!meta) return null;
    const cut = model.cut;
    const G = gridOf(k, cut, cut.usd && meta.group === 'Performance');
    if (!G) return null;
    const codes = M.markets.map(m => m.code);
    const vs = (ST() || {}).rotCtryGridV === 'vs';
    const mixK = cut.mix === 'world' ? 'world' : 'own';
    const ids = model.dotsMode === 'secs' ? shownMarkets('sectors', codes) : model.dots.map(d => d.id);
    const cellN = (((M.cells || {}).n || {})[cut.tape]) || [], mktN = ((((M.mkt || {})[cut.tape]) || {}).n) || [];
    const mk = (label, getV, getN, minN, ref, sec) => {
      const vals = [];
      for (const id of ids) {
        const mi = codes.indexOf(id), raw = mi < 0 ? null : getV(mi);
        if (!fin(raw)) continue;
        const n = mi < 0 ? null : getN(mi);
        vals.push({ id, raw, v: vs && fin(ref) ? raw - ref : raw, n: fin(n) ? n : null, thin: fin(n) && n < minN });
      }
      return { label, sec, ref: fin(ref) ? (vs ? 0 : ref) : null, refRaw: fin(ref) ? ref : null, vals };
    };
    const rows = [mk('All sectors', mi => ((G.tot || {})[mixK] || [])[mi], mi => mktN[mi], 5, G.corner, '')];
    const order = Array.isArray(G.order) ? G.order : M.sectors.map((s, i) => i);
    for (const si of order) {
      const sec = M.sectors[si];
      if (!sec || sec === 'Other') continue;
      const r = mk(secShort(sec), mi => ((G.v || [])[mi] || [])[si], mi => (cellN[mi] || [])[si], 3, (G.world || [])[si], sec);
      if (r.vals.length) rows.push(r);
    }
    return { rows, key: k, label: EQ_LONG[k] || meta.label, short: meta.label, fmt: vs ? diffBy(meta.fmt) : fmtBy(meta.fmt), rawFmt: fmtBy(meta.fmt),
      dir: eqDir(meta), vs, mode: (ST() || {}).rotCtryGridV || 'val' };
  }
  function drawStrip(plot, model) {
    const W = plot.clientWidth;
    if (!W) return null;
    const S = stripData(model);
    if (!S || !S.rows.length) return { empty: 'The grid has no figures for this metric yet.' };
    const P0 = model.picks;
    const rowH = W < 520 ? 22 : 24, T = 4, Bm = 24;
    const L = Math.round(Math.min(136, Math.max(86, W * 0.19))), R = 14;
    const H = T + S.rows.length * rowH + Bm;
    const all = [], keep = [];
    for (const r of S.rows) { for (const o of r.vals) { if (!o.thin) all.push(o.v); if (P0.indexOf(o.id) >= 0) keep.push(o.v); } if (fin(r.ref)) keep.push(r.ref); }
    const dx = fence(all.length ? all : S.rows.flatMap(r => r.vals.map(o => o.v)), keep);
    const X = v => L + (v - dx[0]) / (dx[1] - dx[0]) * (W - L - R);
    const cx = v => Math.max(dx[0], Math.min(dx[1], v));
    let g = '';
    const xt = ticks(dx[0], dx[1], Math.max(3, Math.min(9, Math.floor((W - L - R) / 80))));
    const yb = T + S.rows.length * rowH;
    for (const t of xt) {
      if (t < dx[0] || t > dx[1]) continue;
      g += `<line x1="${X(t).toFixed(1)}" x2="${X(t).toFixed(1)}" y1="${T}" y2="${yb}" class="cmp-grid v"/><text x="${X(t).toFixed(1)}" y="${H - 8}" class="cmp-tick" text-anchor="middle">${E(S.fmt(t))}</text>`;
    }
    if (dx[0] < 0 && dx[1] > 0) g += `<line x1="${X(0).toFixed(1)}" x2="${X(0).toFixed(1)}" y1="${T}" y2="${yb}" class="cmp-zero"/>`;
    const pts = [], placed = [];
    const hit = b => placed.some(q => b.x0 < q.x1 && b.x1 > q.x0 && b.y0 < q.y1 && b.y1 > q.y0);
    let clipped = 0, nThin = 0;
    S.rows.forEach((r, i) => {
      const y = T + i * rowH + rowH / 2, all1 = !r.sec;
      const lab = W < 520 ? (SEC_NARROW[r.label] || r.label) : r.label;
      g += `<text x="${L - 10}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" class="mch-rowlab${all1 ? ' all' : ''}">${E(lab)}</text>`
        + `<line x1="${L}" x2="${W - R}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" class="mch-row${all1 ? ' all' : ''}"/>`;
      if (fin(r.ref) && r.ref >= dx[0] && r.ref <= dx[1]) g += `<line x1="${X(r.ref).toFixed(1)}" x2="${X(r.ref).toFixed(1)}" y1="${(y - rowH * 0.36).toFixed(1)}" y2="${(y + rowH * 0.36).toFixed(1)}" class="mch-wtick"/>`;
      const rowPts = r.vals.map(o => {
        const pin = P0.indexOf(o.id);
        const p = { id: o.id, name: fullName(o.id), short: shortName(o.id), v: o.v, raw: o.raw, n: o.n, thin: o.thin, row: r, px: X(cx(o.v)), py: y, pin,
          r: pin >= 0 ? 5 : 3.6, clip: o.v > dx[1] ? 'r' : o.v < dx[0] ? 'l' : '' };
        if (p.clip) clipped++;
        if (p.thin) nThin++;
        return p;
      });
      for (const p of [...rowPts.filter(q => q.pin < 0), ...rowPts.filter(q => q.pin >= 0)]) {
        const col = p.pin >= 0 ? pinCol(p.pin) : null, st = col ? ` style="--c:${col}"` : '';
        const cls = (p.pin >= 0 ? 'pin' : 'peer') + (p.thin ? ' mch-thin' : '');
        if (p.clip) {
          const d = p.clip === 'r' ? 1 : -1, s = p.r + 1.5;
          g += `<path d="M${p.px + d * s} ${p.py}L${p.px - d * s * 0.6} ${p.py - s * 0.8}L${p.px - d * s * 0.6} ${p.py + s * 0.8}Z" class="cmp-dot ${cls}" data-mk="${E(p.id)}"${st}/>`;
        } else {
          g += `<circle cx="${p.px.toFixed(1)}" cy="${p.py.toFixed(1)}" r="${p.r}" class="cmp-dot ${cls}" data-mk="${E(p.id)}"${st}/>`;
        }
        pts.push(p);
      }
      for (const p of rowPts.filter(q => q.pin >= 0)) {          // picks: labelled above their dot, else below, else not
        const w = p.short.length * 6 + 2;
        for (const up of [true, false]) {
          const y = up ? p.py - p.r - 2 : p.py + p.r + 9;
          const b = { x0: p.px - w / 2, x1: p.px + w / 2, y0: y - 9, y1: y + 1 };
          if (b.x0 < L - 4 || b.x1 > W || b.y0 < 0 || hit(b)) continue;
          g += `<text x="${p.px.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="middle" class="cmp-lab pin" data-mk="${E(p.id)}" style="--c:${pinCol(p.pin)}">${E(p.short)}</text>`;
          placed.push(b);
          break;
        }
      }
      const solid = rowPts.filter(q => !q.thin);
      if (solid.length >= 3) {                                     // the two ends of each row, in muted text
        const srt = solid.slice().sort((a, b) => a.v - b.v), lo = srt[0], hi = srt[srt.length - 1];
        for (const [p, a] of [[lo, 'end'], [hi, 'start']]) {
          if (p.pin >= 0) continue;
          const w = p.short.length * 5.2 + 2, x = a === 'end' ? p.px - p.r - 3 : p.px + p.r + 3;
          const b = { x0: a === 'end' ? x - w : x, x1: a === 'end' ? x : x + w, y0: p.py - 5, y1: p.py + 5 };
          if (b.x0 < L - 2 || b.x1 > W - 1 || hit(b)) continue;
          g += `<text x="${x.toFixed(1)}" y="${(p.py + 3).toFixed(1)}" text-anchor="${a}" class="mch-ext" data-mk="${E(p.id)}">${E(p.short)}</text>`;
          placed.push(b);
        }
      }
    });
    plot.innerHTML = svgOpen(W, H, S.label + ' by sector and market') + g + '</svg>';
    plot._pts = pts;
    plot._tip = p => tipStrip(p, S);
    const notes = [];
    if (clipped) notes.push(`${clipped} beyond the axis (▸ on the edge)`);
    if (nThin) notes.push(`${nThin} faded: cells on fewer than 3 companies (a market overall: 5)`);
    if (S.mode === 'rank') notes.push('Rank mode: the strip draws the values');
    return { read: readStrip(S, model), notes };
  }
  function readStrip(S, model) {
    const rows = S.rows.filter(r => r.sec && r.vals.filter(o => !o.thin).length >= 3);
    if (!rows.length) return '';
    const dir = S.dir || 1;
    const best = new Map(), worst = new Map();
    for (const r of rows) {
      const srt = r.vals.filter(o => !o.thin).sort((a, b) => (dir < 0 ? a.raw - b.raw : b.raw - a.raw));
      const b = srt[0].id, w = srt[srt.length - 1].id;
      best.set(b, (best.get(b) || 0) + 1);
      worst.set(w, (worst.get(w) || 0) + 1);
    }
    const top = mp => [...mp.entries()].sort((a, b) => b[1] - a[1]).slice(0, 2);
    const nm = id => { const i = model.picks.indexOf(id), s = E(readName(id)); return i >= 0 ? `<span class="p" style="--c:${pinCol(i)}">${s}</span>` : s; };
    const lst = mp => top(mp).map(([id, n]) => `${nm(id)} (${n} of ${rows.length})`).join(', ');
    const word = dir < 0 ? ['Lowest', 'highest'] : ['Highest', 'lowest'];
    let s = `<span class="${S.dir ? 'g' : 'k'}">${word[0]}</span> ${E(S.short)} in the most sectors: ${lst(best)} · <span class="${S.dir ? 'r' : 'k'}">${word[1]}</span>: ${lst(worst)}`;
    const P0 = model.picks.filter(id => rows.some(r => r.vals.some(o => o.id === id)));
    if (P0.length) {
      const id = P0[0];
      let below = 0, n = 0;
      for (const r of rows) { const o = r.vals.find(q => q.id === id); if (o && fin(r.refRaw)) { n++; if (o.raw < r.refRaw) below++; } }
      if (n) s += ` · ${nm(id)} below the world in ${below} of ${n} sectors`;
    }
    return s;
  }
  function tipStrip(p, S) {
    const r = p.row, vals = r.vals.map(o => o.raw), dir = S.dir || 1;
    const better = dir < 0 ? vals.filter(u => u < p.raw).length : vals.filter(u => u > p.raw).length;
    const col = p.pin >= 0 ? pinCol(p.pin) : 'var(--muted)';
    return `<b style="--c:${col}"><i></i>${E(p.name)} <span>${E(r.sec || 'All sectors')}</span></b>`
      + `<div class="r"><span>${E(S.short)}</span><span>${E(S.rawFmt(p.raw))}${fin(r.refRaw) ? ` <em>world ${E(S.rawFmt(r.refRaw))}</em>` : ''}</span></div>`
      + (S.vs && fin(r.refRaw) ? `<div class="r"><span>vs world</span><span>${E(S.fmt(p.v))}</span></div>` : '')
      + `<div class="r"><span>rank in the row</span><span>${better + 1} of ${vals.length}${S.dir ? (dir < 0 ? ' <em>lowest first</em>' : ' <em>highest first</em>') : ''}</span></div>`
      + (fin(p.n) ? `<div class="r"><span>based on</span><span>${p.n.toLocaleString('en-US')} companies${p.thin ? ' <em>thin</em>' : ''}</span></div>` : '')
      + `<div class="h">${p.pin >= 0 ? 'picked · click to unpick' : 'click to pick: coloured in every chart, pinned in the table'}</div>`;
  }

  /* ═════════════ shell, bar and panels ═════════════ */
  function optsHtml(model, cur) {
    const lab = k => { const m = model.metric(k); return m ? m.label : null; };
    let have = false;
    const groups = model.options.map(([g, keys]) => {
      const o = keys.map(k => { const l = lab(k); if (!l) return ''; if (k === cur) have = true; return `<option value="${E(k)}"${k === cur ? ' selected' : ''}>${E(l)}</option>`; }).join('');
      return o ? `<optgroup label="${E(g)}">${o}</optgroup>` : '';
    }).join('');
    const extra = !have && lab(cur) ? `<option value="${E(cur)}" selected>${E(lab(cur))}</option>` : '';
    return extra + groups;
  }
  function panelHtml(P, model) {
    const [glab, gcls] = GRP[P.g] || ['', ''];
    if (P.kind === 'strip') {
      const S = stripData(model);
      const sub = S ? `${S.label}${S.vs ? ' minus the world figure' : ''}: ${P.sub}` : P.sub;
      return `<figure class="cmp-panel mch-panel mch-wide ${gcls}" data-mch-p="${P.id}"><figcaption><span class="cmp-g">${E(glab)}</span><b>${E(P.t)}</b>`
        + `<span class="cmp-sub">${E(sub)} · the Metric picker above changes it</span></figcaption>`
        + '<p class="mch-read" data-mch-read></p><div class="cmp-plot mch-plot mch-strip" data-mch-plot></div><div class="cmp-note" data-mch-note></div></figure>';
    }
    const ax = axesOf(P, model), dflt = ax.x === P.x && ax.y === P.y;
    const mx = model.metric(ax.x), my = model.metric(ax.y);
    const title = dflt ? P.t : `${my ? my.short : ax.y} vs ${mx ? mx.short : ax.x}`;
    return `<figure class="cmp-panel mch-panel ${gcls}" data-mch-p="${P.id}">`
      + `<figcaption><span class="cmp-g">${E(glab)}</span><b>${E(title)}</b>`
      + `<button type="button" class="cmp-reset" data-mch-reset="${P.id}"${dflt ? ' hidden' : ''} data-tip="Back to this chart’s own axes">↺ default</button>`
      + (dflt && P.sub ? `<span class="cmp-sub">${E(P.sub)}</span>` : '') + '</figcaption>'
      + '<p class="mch-read" data-mch-read></p>'
      + `<div class="cmp-ax cmp-ay"><span class="a">▲</span><select data-mch-ax="y" data-mch-pid="${P.id}" aria-label="Y axis">${optsHtml(model, ax.y)}</select></div>`
      + '<div class="cmp-plot mch-plot" data-mch-plot></div>'
      + `<div class="cmp-ax cmp-axx"><select data-mch-ax="x" data-mch-pid="${P.id}" aria-label="X axis">${optsHtml(model, ax.x)}</select><span class="a">▶</span></div>`
      + '<div class="cmp-note" data-mch-note></div></figure>';
  }
  function barHtml(model) {
    let h = `<span class="mch-what">${model.what}</span>`;
    if (model.face === 'sectors') {
      const chip = (k, l, tip) => `<button type="button" class="cmp-chip${model.dotsMode === k ? ' on' : ''}" data-mch-dots="${k}" data-tip="${E(tip)}">${l}</button>`;
      h += '<span class="mch-sep"></span><span class="lab">Dots</span>'
        + chip('mkts', 'Markets •', 'One dot per market inside the sector you pick: the grid read down a column')
        + chip('secs', 'Sectors', 'One dot per sector of the market you pick, each with a tail from the world’s same sector: the grid read along a row');
      if (model.dotsMode === 'secs') {
        h += `<select class="cmp-add" data-mch-mkt aria-label="Market">${model.codes.map(c => `<option value="${E(c)}"${c === model.mkt ? ' selected' : ''}>${E(fullName(c))}</option>`).join('')}</select>`;
      } else {
        h += `<select class="cmp-add" data-mch-sec aria-label="Sector"><option value=""${model.sec ? '' : ' selected'}>All sectors</option>`
          + model.secOpts.map(s => `<option value="${E(s)}"${s === model.sec ? ' selected' : ''}>${E(s)}</option>`).join('') + '</select>';
      }
    }
    if (model.face === 'bonds' && model.secs && model.secs.length) {
      h += '<span class="mch-sep"></span>'
        + `<select class="cmp-add" data-mch-bsec aria-label="Bond sector"><option value="All sectors"${model.bsec === 'All sectors' ? ' selected' : ''}>All sectors</option>`
        + model.secs.map(s => `<option value="${E(s)}"${s === model.bsec ? ' selected' : ''}>${E(s)}</option>`).join('') + '</select>';
    }
    const P0 = model.picks;
    const known = (model.face === 'sectors' && model.dotsMode === 'secs') ? model.codes : model.dots.map(d => d.id);
    h += '<span class="mch-sep"></span><span class="lab">Compare</span>';
    const unTip = model.face === 'bonds' ? 'Unpick (the same picks as the Countries and Market × sector tables)' : 'Unpick: also unpins it in the table';
    h += P0.map((m, i) => `<span class="cmp-pin" data-mk="${E(m)}" style="--c:${pinCol(i)}"><i></i><b>${E(readName(m))}</b>`
      + `<button type="button" data-mch-unpick="${E(m)}" aria-label="Unpick ${E(fullName(m))}" data-tip="${E(unTip)}">✕</button></span>`).join('');
    const free = known.filter(m => P0.indexOf(m) < 0);
    if (free.length) {
      h += '<select class="cmp-add" data-mch-add aria-label="Pick a market to compare"><option value="" selected>+ pick a market…</option>'
        + free.map(m => `<option value="${E(m)}">${E(fullName(m))}</option>`).join('') + '</select>';
    }
    if (P0.length) h += '<button type="button" class="cmp-clear" data-mch-clear>clear picks</button>';
    if (model.canTail) {
      const tip = model.face === 'countries'
        ? 'A faint line from where each market stood 12 months ago (24 for yearly prints such as debt and the budget) to today, on the macro panels. Drawn only where the change history reaches the print on screen.'
        : 'A faint line from the world’s figure for the same sector to this market’s, so a long tail is a big country effect.';
      h += `<button type="button" class="cmp-chip${model.tails ? ' on' : ''}" data-mch-tails data-tip="${E(tip)}">Tails</button>`;
    }
    h += '<span class="cmp-hint">hover a market to find it in every chart · click a dot to pick it</span>';
    return h;
  }
  function shellHtml(model) {
    const notes = (model.notes || []).filter(Boolean);
    return `<div class="mch" data-mch-root="${model.face}">`
      + `<div class="cmp-pinbar mch-bar">${barHtml(model)}</div>`
      + `<div class="cmp-grid mch-grid">${model.panels.map(P => panelHtml(P, model)).join('')}</div>`
      + '<div class="cmp-tip" hidden></div>'
      + `<div class="mch-foot">${notes.length ? notes.join(' ') + ' ' : ''}${model.foot} `
      + `<details><summary>How to read</summary><div>${E(model.how)}</div></details></div></div>`;
  }
  function drawPanel(root, fig) {
    const model = root._model, id = fig.getAttribute('data-mch-p');
    const P = model.panels.find(q => q.id === id);
    if (!P) return;
    const plot = fig.querySelector('[data-mch-plot]'), read = fig.querySelector('[data-mch-read]'), note = fig.querySelector('[data-mch-note]');
    let out = null;
    try {
      if (P.kind === 'strip') out = drawStrip(plot, model);
      else {
        const ax = axesOf(P, model), mx = model.metric(ax.x), my = model.metric(ax.y);
        if (!mx || !my) {
          const waiting = (MG() === undefined || CB() === undefined || MAC() === undefined);
          out = { empty: waiting ? 'Loading…' : `${(!mx ? ax.x : ax.y)} has no figures for this selection.` };
        } else out = drawScatter(plot, P, mx, my, model, ax.x === P.x && ax.y === P.y);
      }
    } catch (e) { warn('panel ' + id, e); out = { empty: 'This chart failed to draw: ' + (e && e.message || e) }; }
    if (!out) return;                                         // no width yet: the observer redraws it
    if (out.empty) { plot.innerHTML = `<p class="mch-empty">${E(out.empty)}</p>`; plot._pts = []; }
    if (read) read.innerHTML = out.read || '';
    if (note) note.textContent = (out.notes || []).join(' · ');
    wirePlot(plot, root);
  }
  function drawAll(root) {
    if (!root || !root.isConnected) return;
    root._w = root.clientWidth;
    hideTip(root);
    root.querySelectorAll('.mch-panel').forEach(fig => drawPanel(root, fig));
    if (root._hov) { const h = root._hov; root._hov = null; setHov(root, h); }
  }

  /* ═════════════ interaction ═════════════ */
  function nearest(plot, e) {
    const pts = plot._pts || [];
    const svg = plot.querySelector('svg');
    if (!pts.length || !svg) return null;
    const rc = svg.getBoundingClientRect();
    const vb = svg.viewBox && svg.viewBox.baseVal, k = (vb && vb.width && rc.width) ? vb.width / rc.width : 1;
    const x = (e.clientX - rc.left) * k, y = (e.clientY - rc.top) * k;
    let best = null, bd = Infinity;
    for (const p of pts) { const d = Math.hypot(p.px - x, p.py - y); if (d < bd) { bd = d; best = p; } }
    return best && bd <= Math.max(11, (best.r || 4) + 7) ? best : null;
  }
  function setHov(root, id) {
    if (root._hov === id) return;
    root._hov = id;
    root.classList.toggle('hovering', !!id);
    root.querySelectorAll('.hl').forEach(e => e.classList.remove('hl'));
    if (id) root.querySelectorAll(`[data-mk="${cssq(id)}"]`).forEach(e => e.classList.add('hl'));
  }
  function showTip(root, e, html) {
    const t = root.querySelector(':scope > .cmp-tip');
    if (!t) return;
    t.innerHTML = html;
    t.hidden = false;
    const rc = root.getBoundingClientRect(), w = t.offsetWidth, h = t.offsetHeight;
    let x = e.clientX - rc.left + 16, y = e.clientY - rc.top + 14;
    if (x + w > rc.width - 4) x = e.clientX - rc.left - w - 16;
    if (y + h > rc.height - 4) y = e.clientY - rc.top - h - 14;
    t.style.left = Math.max(0, x) + 'px';
    t.style.top = Math.max(0, y) + 'px';
  }
  function hideTip(root) { const t = root && root.querySelector(':scope > .cmp-tip'); if (t) t.hidden = true; }
  function wirePlot(plot, root) {
    if (plot._mchWired) return;
    plot._mchWired = true;
    plot.addEventListener('mousemove', e => {
      const p = nearest(plot, e);
      setHov(root, p ? p.id : null);
      if (p && plot._tip) showTip(root, e, plot._tip(p)); else hideTip(root);
    });
    plot.addEventListener('mouseleave', () => { setHov(root, null); hideTip(root); });
    plot.addEventListener('click', e => {
      const p = nearest(plot, e);
      if (!p) return;
      if (p.self && root._model.face === 'sectors') {          // a sector dot: compare every market inside that sector
        pref('mch.dots', 'mkts'); pref('mch.sec', p.id); remountRoot(root);
        return;
      }
      togglePick(p.id);
    });
  }

  /* ═════════════ mounting ═════════════ */
  const ROOTS = new Set();
  const LAST_H = {};                                          // face -> the mounted charts' height (see decorate)
  const RO =typeof ResizeObserver === 'function' ? new ResizeObserver(list => {
    for (const en of list) {
      const root = en.target, w = root.clientWidth;
      if (!w || (root._w && Math.abs(root._w - w) < 2)) continue;
      clearTimeout(root._rt);
      root._rt = setTimeout(() => drawAll(root), 60);
    }
  }) : null;
  function prune() { for (const r of ROOTS) if (!r.isConnected) { if (RO) RO.unobserve(r); ROOTS.delete(r); } }
  let mounted = 0;
  function mount(slot) {
    const face = slot.getAttribute('data-mch-face');
    const board = slot.closest('.rot-board');
    if (!board || !board.classList.contains('mch-on')) { slot.innerHTML = ''; return; }
    let model;
    try { model = buildModel(face); } catch (e) { warn('model ' + face, e); slot.innerHTML = `<p class="mch-empty">The charts could not be built: ${E(e && e.message || e)}</p>`; return; }
    if (model.wait) { slot.innerHTML = `<p class="mch-empty">${E(model.wait)}</p>`; return; }
    slot.innerHTML = shellHtml(model);
    const root = slot.querySelector('.mch');
    root._model = model;
    prune();
    ROOTS.add(root);
    if (RO) RO.observe(root);
    drawAll(root);
    slot.style.minHeight = '';
    if (slot.offsetHeight > 200) LAST_H[face] = slot.offsetHeight;
    mounted++;
  }
  function remountRoot(root) { const slot = root && root.closest('.mch-slot'); if (slot) mount(slot); }
  /* page repaints arrive in bursts while the envelopes load (17 in one load, measured 2026-10-25): every new slot and
     every data arrival queues here, and one flush 24 ms after the last request mounts what is still on the page */
  const DUE = new Set();
  let flushT = 0;
  function queueMount(slot) {
    DUE.add(slot);
    clearTimeout(flushT);
    flushT = setTimeout(flushMounts, 24);
  }
  function flushMounts() {
    flushT = 0;
    const list = [...DUE];
    DUE.clear();
    for (const slot of list) {
      if (!slot.isConnected) continue;
      const b = slot.closest('.rot-board');
      if (b && b.classList.contains('mch-on')) mount(slot);
    }
  }
  function remountAll() { document.querySelectorAll('.mch-slot[data-mch-face]').forEach(queueMount); }
  let queued = false;
  function scan() {
    queued = false;
    document.querySelectorAll('.mch-slot[data-mch-face]').forEach(slot => {
      if (slot._mchSeen) return;
      slot._mchSeen = true;
      queueMount(slot);
    });
  }
  function soon() {
    if (queued) return;
    queued = true;
    Promise.resolve().then(scan);
    setTimeout(scan, 80);
  }

  /* ═════════════ the hook: View chips + slot in the face's HTML ═════════════ */
  const viewOf = face => (pref('mch.view.' + face) === 'charts' ? 'charts' : 'table');
  function viewGroupHtml(face, on) {
    const b = (k, lbl, tip) => `<button type="button" class="ctry-mix${(k === 'charts') === on ? ' active' : ''}" data-mch-view="${k}" data-mch-face="${face}" data-tip="${E(tip)}">${lbl}</button>`;
    return `<span class="ctlg mch-viewg${on ? ' ctlg-on' : ''}"><span class="ctlg-lab">View</span>`
      + b('table', 'Table •', 'The table: the primary view, exactly as it was')
      + b('charts', 'Charts', 'Quadrant charts like Competitor Analysis ▸ Charts: one dot per market, hover a market to find it in every chart, click to pick it')
      + '</span>';
  }
  /* the markets the TABLE lists (its ☐ cells only: the Δ verdict chips above it carry data-cpick too, for markets the
     table may be hiding) */
  function capture(face, html) {
    const seen = new Set(), out = [], re = /class="rot-sec ctry-pick-cell[^"]*" data-cpick="([^"]*)"/g;
    let m;
    while ((m = re.exec(html))) { const v = UN(m[1]); if (v && !seen.has(v)) { seen.add(v); out.push(v); } }
    CTX[face] = { markets: out, at: Date.now() };
  }
  function decorate(html, face) {
    if (typeof html !== 'string' || html.indexOf('mch-viewg') >= 0) return html;
    const on = viewOf(face) === 'charts';
    const ri = html.indexOf('<div class="rot-board');
    if (ri < 0) return html;
    const ci = html.indexOf('"', ri + 12);
    if (ci < 0) return html;
    html = html.slice(0, ci) + ` mch-f-${face}${on ? ' mch-on' : ''}` + html.slice(ci);
    const ti = html.indexOf('<div class="block-title">', ri);
    if (ti >= 0) {
      const te = html.indexOf('</div>', ti), tg = html.indexOf('<span class="ctry-toggle">', ti);
      if (tg > 0 && te > 0 && tg < te) {
        const at = tg + '<span class="ctry-toggle">'.length;
        html = html.slice(0, at) + viewGroupHtml(face, on) + html.slice(at);
      } else if (te > 0) {
        html = html.slice(0, te) + `<span class="ctry-toggle">${viewGroupHtml(face, on)}</span>` + html.slice(te);
      }
    }
    const anchor = face === 'sectors' ? '<div class="ctry-viz-scroll">' : '<div class="ctry-tablewrap">';
    const ai = html.indexOf(anchor);
    if (ai >= 0) {
      /* the charts mount a microtask after the caller writes this HTML; until then the slot holds their last height, so
         a repaint (a pick, a chip) never shortens the page and the browser never clamps the reader's scroll */
      const keep = on && LAST_H[face] ? ` style="min-height:${LAST_H[face]}px"` : '';
      html = html.slice(0, ai) + `<div class="mch-slot" data-mch-face="${face}"${keep}></div>` + html.slice(ai);
      soon();
    }
    return html;
  }
  function install() {
    const o = window.rotCountryHtml;
    if (typeof o === 'function' && !o._mch) {
      const w = function () {
        const html = o.apply(this, arguments);
        try {
          const f = typeof curMacroFace === 'function' ? curMacroFace() : null;
          if (f !== 'countries' && f !== 'sectors') return html;
          capture(f, html);
          return decorate(html, f);
        } catch (e) { warn('countries / sectors hook', e); return html; }
      };
      w._mch = true; w._orig = o;
      window.rotCountryHtml = w;
    }
    try {
      const T = typeof TABS !== 'undefined' ? TABS.mbonds : null, cur = T && T.customTop;
      if (typeof cur === 'function' && !cur._mch) {
        const w = function () {
          const html = cur.apply(this, arguments);
          try {
            if ((typeof curMacroFace === 'function' ? curMacroFace() : null) !== 'bonds') return html;
            return decorate(html, 'bonds');
          } catch (e) { warn('bonds hook', e); return html; }
        };
        w._mch = true; w._orig = cur;
        T.customTop = w;
      }
    } catch (e) { warn('bonds install', e); }
  }

  /* ═════════════ delegated events (own attributes only) ═════════════ */
  function setView(face, view, btn) {
    pref('mch.view.' + face, view);
    const board = btn && btn.closest('.rot-board');
    if (!board) { rerender(); return; }
    board.classList.toggle('mch-on', view === 'charts');
    board.querySelectorAll('.mch-viewg [data-mch-view]').forEach(b => b.classList.toggle('active', b.getAttribute('data-mch-view') === view));
    const grp = board.querySelector('.mch-viewg');
    if (grp) grp.classList.toggle('ctlg-on', view === 'charts');
    const slot = board.querySelector('.mch-slot');
    if (slot) { if (view === 'charts') mount(slot); else slot.innerHTML = ''; }
    else if (view === 'charts') rerender();
  }
  document.addEventListener('click', e => {
    const t = e.target;
    if (!t || !t.closest) return;
    const v = t.closest('[data-mch-view]');
    if (v) { e.preventDefault(); setView(v.getAttribute('data-mch-face'), v.getAttribute('data-mch-view'), v); return; }
    const root = t.closest('.mch');
    if (!root) return;
    const un = t.closest('[data-mch-unpick]');
    if (un) { togglePick(un.getAttribute('data-mch-unpick')); return; }
    if (t.closest('[data-mch-clear]')) { savePicks([]); return; }
    if (t.closest('[data-mch-tails]')) { pref('mch.tails', tailsOn() ? '0' : '1'); remountRoot(root); return; }
    const dm = t.closest('[data-mch-dots]');
    if (dm) { pref('mch.dots', dm.getAttribute('data-mch-dots')); remountRoot(root); return; }
    const rs = t.closest('[data-mch-reset]');
    if (rs) {
      const face = root._model.face, a = prefJ(axesKey(face)) || {};
      delete a[rs.getAttribute('data-mch-reset')];
      prefJ(axesKey(face), a);
      remountRoot(root);
    }
  });
  document.addEventListener('change', e => {
    const t = e.target;
    if (!t || !t.closest) return;
    const root = t.closest('.mch');
    if (!root) return;
    if (t.matches('[data-mch-ax]')) {
      const face = root._model.face, id = t.getAttribute('data-mch-pid'), P = root._model.panels.find(q => q.id === id);
      if (!P) return;
      const a = prefJ(axesKey(face)) || {}, cur = axesOf(P, root._model);
      cur[t.getAttribute('data-mch-ax')] = t.value;
      if (cur.x === P.x && cur.y === P.y) delete a[id]; else a[id] = cur;
      prefJ(axesKey(face), a);
      remountRoot(root);
    } else if (t.matches('[data-mch-add]')) {
      if (t.value) { const cur = picks(); if (cur.indexOf(t.value) < 0) { cur.push(t.value); savePicks(cur); } }
    } else if (t.matches('[data-mch-sec]')) { pref('mch.sec', t.value); remountRoot(root); }
    else if (t.matches('[data-mch-mkt]')) { pref('mch.mkt', t.value); remountRoot(root); }
    else if (t.matches('[data-mch-bsec]')) { pref('mch.bsec', t.value); remountRoot(root); }
  });
  /* hovering a pick chip lights that market up in every chart */
  document.addEventListener('mouseover', e => {
    const t = e.target, chip = t && t.closest && t.closest('.mch-bar [data-mk]');
    if (chip) { const root = chip.closest('.mch'); if (root) setHov(root, chip.getAttribute('data-mk')); }
  });
  document.addEventListener('mouseout', e => {
    const t = e.target, chip = t && t.closest && t.closest('.mch-bar [data-mk]');
    if (chip && !(e.relatedTarget && chip.contains(e.relatedTarget))) { const root = chip.closest('.mch'); if (root) setHov(root, null); }
  });

  install();
  /* a face already on screen when this file ran: paint it again so its header carries the View chips */
  try {
    const f = typeof curMacroFace === 'function' ? curMacroFace() : null;
    if ((f === 'countries' || f === 'sectors' || f === 'bonds') && document.querySelector('#custom-top .rot-board') && !document.querySelector('.mch-viewg')) rerender();
  } catch (e) { warn('first paint', e); }
  window.MCH = {
    version: 2, live: true, mounted: () => mounted,
    model: face => buildModel(face), rescan: scan, remount: remountAll,
    _panels: { countries: C_PANELS, families: C_FAMILY, sectors: S_PANELS, bonds: B_PANELS },
  };
})();
