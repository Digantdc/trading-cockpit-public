/* company_fin.js — Competitor Analysis ▸ FINANCIALS sub-tab (2026-10-01).

   The company's own statements over time, verdict first: a one-line health read and six tiles (revenue
   growth, EPS growth, margins, free cash flow, balance sheet, shareholder returns — each with a 12-quarter
   sparkline), six charts, the three statement tables in a Quarterly · Annual · Trailing-12-month view, the
   latest quarter beside the latest fiscal year with every line the source carries, and an Outlook card:
   what the company itself guided (web/data/company_guidance.json, written from official releases) beside
   what the Street expects (TradingView estimates, labelled as such).

   Data: one shard of web/data/fin/ (pipeline/fetch_financials.py — TradingView's statement-history arrays,
   16 quarters / 6 fiscal years / 8 TTM points, newest first), fetched the first time the tab opens for a
   company in that shard; nothing else on the cockpit loads these files. Amounts are stored in the reporting
   currency with the units-per-USD rate, so the USD toggle needs no second fetch. Since 2026-11-11 a company
   TradingView stopped serving keeps a record (new line / last record / SEC filings — finStatusHtml says which)
   and fin/_none.json says why the rest have none (finNoneText).

   Classic script loaded BEFORE company.js (like company_compare.js); it reads CV, cvQ, cvSafe, cvMedian,
   fmtNum, esc, dispSym and DATA_DIR by name at call time. Global names: FIN (state), fin* functions,
   FIN_* constants. company.js calls finRender(S, peers) from cvRepaintPeers and finRedraw() from cvShowPane.

   2026-11-28 revamp — ONE tab for Financials + Earnings (state/briefs/cv-revamp.md): a verdict line and a row of up to
   eight cards (revenue, EPS, margin, free cash flow, balance sheet, growth quality, the last quarter, the next report),
   one chip line with the period toggle on its right, then the view — Summary (charts three across, the rank among peers,
   guidance, top quality flags, last report) · Statements (revenue → cash, the three statements) · Quality tests ·
   Guidance · Quarter read — this company only; the market-wide Earnings season and Gap board are boards of company.js's
   All companies tab (registered by company_earnings.js). Views with no data for the company are hidden. This file
   owns the switch (FIN.tab · finTab · finGo); company_earnings.js paints the earnings views into #cv-edd-more (its
   #cv-edd card stays hidden) and calls finHeadRefresh() when its data lands; one footer (#cv-fin-foot) ends the pane.
   An old Earnings link arrives as CV.fsub = 'earnings' (company.js) and opens the quarter read (else the tests).

   2026-11-28 PM — Backlog is a view too (owner: "possible to merge Backlog in Financials too?"): Summary · Statements ·
   Quality tests · Guidance · Backlog · Quarter read. company.js puts #cv-blg in this pane after the earnings box;
   company_backlog.js paints it (its own chip line becomes the view's sub-row), says whether the company has backlog
   data (blgHasData: the chip shows only then, with the amount the old tab button carried, blgAmtText) and gives the
   verdict row a Backlog card (blgKpi) in place of Next report. The Backlog view hides this file's view body and footer;
   every other view hides #cv-blg. CV.fsub = 'backlog' (an old #…&sec=backlog link, a Largest backlogs row) opens it.

   2026-11-28 short statements (owner: "shorten them"): Statements shows ONE statement at a time on a small chip row —
   Income (the revenue → cash waterfall beside its table) · Balance sheet (two columns) · Cash flow (shareholder returns on
   its line above) — default Income, the pick kept in localStorage (FIN_LS_STM); finLatestHtml returns the three cards
   apart, finStmHtml picks one (finStm), a verdict card names the statement it opens (data-finstm).

   2026-11-28 night — Bonds & debt is a view too (owner: "Move Bonds to Financials section"): the old Bonds tab's two cards,
   one at a time on a small chip row — Bonds (ratings, rating history, bond vs stock, the issuer curve, every bond) · Debt &
   loans (loans and facilities from SEC filings) — the pick kept in localStorage (FIN_LS_BND). company.js puts both in
   #cv-bnd after #cv-blg and this file shows the wrapper on that view only. The chip shows when either card has data,
   with the official rating as its badge (amber below investment grade), else the bond count. CV.fsub = 'bonds' (an old
   #…&sec=bonds link, the Overview Credit card) opens the Bonds card. */
'use strict';

const FIN = {
  S: null, P: null, d: null, sym: null,     // subject row, peer set, the company's record, its symbol
  shards: {}, pend: {},                     // shard cache and in-flight shard fetches
  view: null, usd: false,                   // 'q' | 'y' | 't'; USD toggle
  idx: null, idxP: null,                    // fin/_index.json (as_of)
  stub: null, noneP: null,                  // fin/_none.json: why a company has no record (2026-11-11)
  guide: null, guideP: null,                // company_guidance.json
  tips: {},                                 // panel id -> tooltip builder (column index -> html)
  specs: {},                                // panel id -> chart spec (drawn at the panel's real width)
  ro: null, roW: 0,                         // ResizeObserver over the chart grid, last drawn width
  /* 2026-11-28 one tab: the view on the chip line, a one-shot wish from a link (old Earnings link, a Season or Gap board
     row: a list of views, first available wins), the view painted, whose earnings part is painted, and the pieces the
     head slots are refreshed from when the earnings / growth-quality data lands */
  tab: null, want: null, loaded: false, painted: null, eddFor: '', sideFor: '', inPaint: false, m: null, vd: null, pj: null,
  stm: null,                                // the Statements sub-view picked this visit: 'inc' | 'bs' | 'cf' (null = the stored pick)
  bnd: null,                                // the Bonds & debt card picked this visit: 'bnd' | 'dbt' (null = the stored pick)
};
const FIN_LS_VIEW = 'company-fin-view2', FIN_LS_USD = 'company-fin-usd', FIN_LS_CMP = 'company-fin-cmp';   // v2 key (2026-10-01): Annual is the default; a stored choice still wins
const FIN_SHOW_Q = 12, FIN_SHOW_Y = 6;
const FIN_MON = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const FIN_SYM = {
  USD: '$', EUR: '€', GBP: '£', JPY: '¥', CNY: 'CN¥', HKD: 'HK$', INR: '₹', KRW: '₩', TWD: 'NT$', SGD: 'S$',
  CAD: 'C$', AUD: 'A$', NZD: 'NZ$', CHF: 'CHF ', SEK: 'SEK ', NOK: 'NOK ', DKK: 'DKK ', PLN: 'PLN ', CZK: 'CZK ',
  HUF: 'HUF ', ZAR: 'R', BRL: 'R$', MXN: 'MX$', ILS: '₪', THB: '฿', IDR: 'Rp', MYR: 'RM', PHP: '₱', VND: '₫',
  TRY: '₺', RUB: '₽', SAR: 'SAR ', AED: 'AED ', GBX: 'p',
};
const FIN_COL = {
  a: 'var(--accent)', b: 'var(--fin-s3, #1baf7a)', c: 'var(--fin-s2, #eb6834)', ln: 'var(--amber)',
  good: 'var(--bull)', bad: 'var(--bear)', muted: 'var(--muted)',
};
const finNum = v => typeof v === 'number' && isFinite(v);
const finAt = (arr, i) => (Array.isArray(arr) && i >= 0 && i < arr.length && finNum(arr[i])) ? arr[i] : null;
const finFirst = (...vs) => { for (const v of vs) if (finNum(v)) return v; return null; };

/* ═════════════════════════════ data ═════════════════════════════ */
function finShard(sym) {                   // FNV-1a 32-bit of the UTF-8 symbol, low byte as 2 hex (= fetch_financials.shard_of)
  let h = 0x811c9dc5;
  const bytes = new TextEncoder().encode(String(sym));
  for (const b of bytes) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return (h & 0xff).toString(16).padStart(2, '0');
}
function finLoad(sym) {
  const k = finShard(sym);
  if (FIN.shards[k]) return Promise.resolve(FIN.shards[k][sym] || null);
  if (!FIN.pend[k]) {
    FIN.pend[k] = fetch(DATA_DIR + 'fin/' + k + '.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : r.status === 404 ? {} : Promise.reject(new Error('HTTP ' + r.status))))
      .then(x => { FIN.shards[k] = (x && typeof x === 'object') ? x : {}; return FIN.shards[k]; },
        () => { delete FIN.pend[k]; return {}; });                  // a failed download is not kept: the next open retries
  }
  return FIN.pend[k].then(sh => sh[sym] || null);
}
function finLoadGuide() {
  if (FIN.guideP) return FIN.guideP;
  FIN.guideP = fetch(DATA_DIR + 'company_guidance.json', { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(x => { FIN.guide = (x && x.rows) ? x : { rows: {} }; return FIN.guide; });
  return FIN.guideP;
}
function finLoadIndex() {
  if (FIN.idxP) return FIN.idxP;
  FIN.idxP = fetch(DATA_DIR + 'fin/_index.json', { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(x => { FIN.idx = x || null; return FIN.idx; });
  return FIN.idxP;
}
function finLoadNone() {                   // only fetched when a company's shard has no record
  if (FIN.noneP) return FIN.noneP;
  FIN.noneP = fetch(DATA_DIR + 'fin/_none.json', { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(x => (x && x.rows) || {});
  return FIN.noneP;
}
function finLs(k, dflt) { try { const v = localStorage.getItem(k); return v === null ? dflt : v; } catch (e) { return dflt; } }
function finLsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } }

/* ═════════════════════════════ entry points (called by company.js) ═════════════════════════════ */
function finRender(S, P) {
  const box = cvQ('cv-fin');
  if (!box || !S) return;
  FIN.P = P || null;
  finUnify();
  const fsub = finTakeFsub();                                        // an old Earnings link: open the earnings view
  if (FIN.S && FIN.S.symbol === S.symbol && FIN.sym === S.symbol && FIN.loaded && box.querySelector('.fin-nav')) {
    FIN.S = S;                                                       // same company: only the peer line can change
    if (fsub) { finPaint(); return; }
    const pl = box.querySelector('.fin-peerline-slot');
    if (pl) pl.innerHTML = finSafe(() => finPeerLineHtml(S, FIN.P), '');
    box.querySelectorAll('.fo-rx').forEach(rx => { rx.innerHTML = finSafe(finReactionRows, ''); });
    finHeadRefresh();                                                // the last-quarter card reads the reaction against the peers
    return;
  }
  if (!FIN.S || FIN.S.symbol !== S.symbol) {                         // a new company: a Season / Gap board row asks for its view
    const np = typeof EDD === 'object' && EDD ? EDD.nextPg : null;
    if (!fsub) FIN.want = !np ? null : np === 'gaps' ? ['qual'] : ['read'];   // a Gap board row → the tests, a Season row → the quarter read
  }
  FIN.S = S; FIN.sym = S.symbol; FIN.d = null; FIN.tips = {}; FIN.loaded = false; FIN.painted = null; FIN.eddFor = '';
  if (FIN.tab === null) FIN.tab = finLs(FIN_LS_TAB, 'sum');
  box.innerHTML = '<h3 class="fin-h3">Financials</h3><div class="cv-skel">Loading the statements…</div>';
  const ft = cvQ('cv-fin-foot'); if (ft) ft.innerHTML = '';         // the last company's footer
  FIN.usd = finLs(FIN_LS_USD, '0') === '1';
  FIN.cmp = finLs(FIN_LS_CMP, 'prev');                              // waterfall comparison: none | prev | yoy
  Promise.all([finLoad(S.symbol), finLoadGuide(), finLoadIndex()])
    .then(([d]) => (d ? [d, null] : finLoadNone().then(n => [null, n[S.symbol] || null])))
    .then(([d, stub]) => {
      if (!CV.S || CV.S.symbol !== S.symbol) return;                // the user moved on while it loaded
      FIN.d = d || null;
      FIN.stub = stub;
      FIN.loaded = true;
      finPaint();
    });
}
/* a folded "+ How to read" / "+ Sources" block; its open state survives repaints (period / currency switches) */
const FIN_MORE = {};
function finMore(key, label, body) {
  return `<details class="cv-more" data-more="${esc(key)}"${FIN_MORE[key] ? ' open' : ''}><summary>${label}</summary><div class="cv-more-b">${body}</div></details>`;
}
if (typeof document !== 'undefined') document.addEventListener('toggle', e => { const t = e.target; if (t && t.dataset && t.dataset.more) FIN_MORE[t.dataset.more] = t.open; }, true);
function finSafe(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('financials', e); return dflt; } }

/* ═════════════════════════════ formatting ═════════════════════════════ */
function finCcy() { const d = FIN.d; if (!d) return ''; return (FIN.usd && finNum(d.usd) && d.usd > 0 && d.cur !== 'USD') ? 'USD' : (d.cur || ''); }
function finFx() { const d = FIN.d; return (FIN.usd && d && finNum(d.usd) && d.usd > 0 && d.cur !== 'USD') ? 1 / d.usd : 1; }
function finSymOf(ccy) { return FIN_SYM[ccy] !== undefined ? FIN_SYM[ccy] : (ccy ? ccy + ' ' : ''); }
function finMoney(v, ccy) {                 // v is already in the display currency; ccy '' = no symbol
  if (!finNum(v)) return '—';
  const sy = finSymOf(ccy === undefined ? finCcy() : ccy), a = Math.abs(v), sg = v < 0 ? '−' : '';
  let s;
  if (a >= 1e12) s = fmtNum(a / 1e12, 2) + 'T';
  else if (a >= 1e9) s = fmtNum(a / 1e9, a >= 1e11 ? 0 : 1) + 'B';
  else if (a >= 1e6) s = fmtNum(a / 1e6, a >= 1e8 ? 0 : 1) + 'M';
  else if (a >= 1e3) s = fmtNum(a / 1e3, 1) + 'K';
  else s = fmtNum(a, 0);
  return sg + sy + s;
}
function finAmt(v) { return finMoney(finNum(v) ? v * finFx() : null); }
function finPs(v, ccy) {
  if (!finNum(v)) return '—';
  const x = ccy === undefined ? v * finFx() : v, sy = finSymOf(ccy === undefined ? finCcy() : ccy), a = Math.abs(x);
  return (x < 0 ? '−' : '') + sy + fmtNum(a, a >= 1000 ? 0 : a >= 100 ? 1 : 2);
}
function finPct(v, dp = 1, signed = false) { if (!finNum(v)) return '—'; return (v < 0 ? '−' : (signed && v > 0 ? '+' : '')) + fmtNum(Math.abs(v), dp) + '%'; }
function finPp(v) { if (!finNum(v)) return '—'; return (v < 0 ? '−' : '+') + fmtNum(Math.abs(v), 1) + 'pp'; }
function finX(v, dp = 1) { return finNum(v) ? ((v < 0 ? '−' : '') + fmtNum(Math.abs(v), dp) + '×') : '—'; }
function finDate(iso) {
  if (!iso || !/^\d{4}-\d{2}-\d{2}/.test(iso)) return '—';
  return `${Number(iso.slice(8, 10))} ${FIN_MON[Number(iso.slice(5, 7))]} ${iso.slice(0, 4)}`;
}
function finG(a, b) { return (finNum(a) && finNum(b) && b > 0) ? (a / b - 1) * 100 : null; }       // growth off a non-positive base is not a number
function finCagr(a, b, yrs) { return (finNum(a) && finNum(b) && a > 0 && b > 0 && yrs > 0) ? (Math.pow(a / b, 1 / yrs) - 1) * 100 : null; }
function finMargin(a, b) { return (finNum(a) && finNum(b) && b > 0) ? a / b * 100 : null; }
function finCls(v, dir = 1) { return !finNum(v) ? '' : (v * dir > 0 ? 'good' : v * dir < 0 ? 'bad' : ''); }
function finIsBook() {
  const S = FIN.S, d = FIN.d;
  if (typeof cmpIsBook === 'function' && S && finSafe(() => cmpIsBook(S), false)) return true;
  return /financ/i.test(String((S && S.sector) || '')) || /^finance$/i.test(String((d && d.sector) || ''));
}

/* ═════════════════════════════ series ═════════════════════════════ */
function finHasQ() { const d = FIN.d; return !!(d && d.q && d.q.rev && d.q.rev.filter(finNum).length >= 2); }
function finView() {
  const v = FIN.view || finLs(FIN_LS_VIEW, 'y');
  if (v === 'q' && !finHasQ()) return 'y';
  if (v === 't' && !(finHasQ() || (FIN.d && FIN.d.t && FIN.d.t.rev))) return 'y';
  return (v === 'q' || v === 'y' || v === 't') ? v : 'y';
}
function finTtm(key) {                       // newest-first; flows summed over 4 quarters, balance lines point-in-time
  const d = FIN.d; if (!d) return null;
  const q = d.q && d.q[key];
  if (q && q.length >= 4 && finHasQ()) {
    const out = [];
    for (let i = 0; i + 3 < q.length; i++) {
      if (key === 'ta' || key === 'debt') { out.push(finAt(q, i)); continue; }
      const w = [q[i], q[i + 1], q[i + 2], q[i + 3]];
      out.push(w.every(finNum) ? w.reduce((a, b) => a + b, 0) : null);
    }
    if (out.some(finNum)) return out;
  }
  return (d.t && d.t[key]) ? d.t[key] : null;
}
function finSer(view, key) {
  const d = FIN.d; if (!d) return null;
  if (view === 'q') return (d.q && d.q[key]) || null;
  if (view === 'y') return (d.y && d.y[key]) || null;
  return finTtm(key);
}
function finShow(view) { return view === 'q' ? FIN_SHOW_Q : view === 'y' ? FIN_SHOW_Y : (finHasQ() ? FIN_SHOW_Q + 1 : 8); }
function finFyEnd(y) {
  const d = FIN.d;
  if (!d || !d.fye || !finNum(d.fy) || !finNum(y)) return '';
  const endYear = Number(d.fye.slice(0, 4)) + (y - d.fy);
  return FIN_MON[d.fym || 12] + '-' + String(endYear).slice(2);
}
function finLabels(view) {                   // newest-first {l: main label, f: sub label}
  const d = FIN.d;
  if (view === 'q') return { l: d.ql || [], f: d.qf || [] };
  if (view === 'y') return { l: (d.yl || []).map(y => 'FY' + String(y).slice(2)), f: (d.yl || []).map(y => finFyEnd(y)) };
  if (finHasQ()) return { l: (d.ql || []).map(x => 'to ' + x), f: (d.qf || []).map(() => 'TTM') };
  const n = (d.t && d.t.rev) ? d.t.rev.length : 8;
  return { l: Array.from({ length: n }, (_, i) => (i === 0 ? 'latest' : `−${i}`)), f: Array.from({ length: n }, () => 'TTM') };
}
function finYoY(view, key) { const s = finSer(view, key); if (!s) return null; const step = view === 'y' ? 1 : 4; return s.map((v, i) => finG(v, finAt(s, i + step))); }
function finQoQ(key) { const s = finSer('q', key); if (!s) return null; return s.map((v, i) => finG(v, finAt(s, i + 1))); }
function finNextQ() {
  const d = FIN.d;
  if (!d || !d.qe) return { l: 'next period', f: '' };
  let m = Number(d.qe.slice(5, 7)) + 3, y = Number(d.qe.slice(0, 4));
  if (m > 12) { m -= 12; y += 1; }
  const l = FIN_MON[m] + '-' + String(y).slice(2);
  let f = '';
  if (d.fym && finNum(d.fy) && d.fye) {
    const q = ((((m - d.fym) % 12) + 12) % 12) / 3 || 4;
    const fyEndYear = m <= d.fym ? y : y + 1;
    f = `Q${q} FY${String(d.fy + (fyEndYear - Number(d.fye.slice(0, 4)))).slice(2)}`;
  }
  return { l, f };
}

/* ═════════════════════════════ the numbers behind the verdict ═════════════════════════════
   Everything here follows the period picked on the tab: Quarterly reads the last quarter against the same
   quarter a year ago, Annual the last fiscal year against the one before, Trailing 12 months the latest
   TTM against the TTM a year earlier. Flows (free cash flow, capex) are TTM in the quarterly views and the
   fiscal year in the annual view; balance-sheet lines are the matching period-end. */
function finBasis(view) {
  const d = FIN.d, yl = (d && d.yl) || [], ql = (d && d.ql) || [], qf = (d && d.qf) || [];
  const fy = i => (yl.length > i ? `FY${String(yl[i]).slice(2)}` : null);
  if (view === 'y') return { per: 'last fiscal year', short: fy(0) && fy(1) ? `${fy(0)} vs ${fy(1)}` : 'FY vs prior FY', unit: 'years', lab: fy(0) || 'last FY', series: 'by fiscal year' };
  if (view === 't') {
    const hasQ = finHasQ();
    return { per: 'trailing 12 months', short: hasQ && ql.length > 4 ? `12 months to ${ql[0]} vs to ${ql[4]}` : 'TTM vs a year earlier', unit: 'TTM periods', lab: hasQ && ql.length ? `12 months to ${ql[0]}` : 'TTM', series: 'trailing 12 months' };
  }
  const q0 = ql[0], q4 = ql[4];
  return { per: 'last quarter', short: q0 && q4 ? `${q0} quarter vs ${q4}${qf[0] ? ` (${qf[0]} vs ${qf[4] || ''})` : ''}` : 'YoY, last quarter', unit: 'quarters', lab: q0 ? `${q0} quarter` : 'last quarter', series: 'by quarter' };
}
function finMetrics(view) {
  const d = FIN.d, hasQ = finHasQ(), Y = d.y || {}, Q = d.q || {};
  const S = k => finSer(view, k);                                  // newest-first, per the view
  const step = view === 'y' ? 1 : (hasQ ? 4 : 2);                  // one year back in that series
  const m = { view, hasQ, step, basis: finBasis(view) };
  m.rev0 = finAt(S('rev'), 0); m.ni0 = finAt(S('ni'), 0); m.eps0 = finAt(S('eps'), 0);
  m.revYoY = finG(m.rev0, finAt(S('rev'), step));
  m.revQoQ = view === 'q' ? finG(m.rev0, finAt(Q.rev, 1)) : null;
  m.revCagr3 = finCagr(finAt(Y.rev, 0), finAt(Y.rev, 3), 3);
  m.niYoY = finG(m.ni0, finAt(S('ni'), step));
  m.epsYoY = finG(m.eps0, finAt(S('eps'), step));
  m.epsCagr3 = finCagr(finAt(Y.eps, 0), finAt(Y.eps, 3), 3);
  m.gm = finMargin(finAt(S('gp'), 0), m.rev0); m.gm1 = finMargin(finAt(S('gp'), step), finAt(S('rev'), step));
  m.em = finMargin(finAt(S('ebitda'), 0), m.rev0); m.em1 = finMargin(finAt(S('ebitda'), step), finAt(S('rev'), step));
  m.nm = finMargin(m.ni0, m.rev0); m.nm1 = finMargin(finAt(S('ni'), step), finAt(S('rev'), step));
  m.ttmEps = finAt(finTtm('eps'), 0);
  /* flows: fiscal year in the annual view, TTM otherwise (India files no quarterly cash flow → FY, and said so) */
  const flowFrom = (src, basis) => {
    m.cfBasis = basis;
    m.fRev = finAt(src('rev'), 0); m.fNi = finAt(src('ni'), 0); m.fFcf = finAt(src('fcf'), 0); m.fEbitda = finAt(src('ebitda'), 0);
    const c = finAt(src('capex'), 0); m.fCapex = finNum(c) ? Math.abs(c) : null;
  };
  if (view === 'y') flowFrom(k => Y[k], 'FY');
  else {
    flowFrom(k => finTtm(k), 'TTM');
    if (!finNum(m.fFcf) && finNum(finAt(Y.fcf, 0))) flowFrom(k => Y[k], 'FY');
    if (!finNum(m.fEbitda)) m.fEbitda = finAt(Y.ebitda, 0);
  }
  m.fcfMargin = finMargin(m.fFcf, m.fRev);
  m.fcfConv = (finNum(m.fFcf) && finNum(m.fNi) && m.fNi > 0) ? m.fFcf / m.fNi : null;
  m.capexPct = finMargin(m.fCapex, m.fRev);
  /* balance sheet: the matching period-end */
  const fq = (d.s && d.s.fq) || {}, fy = (d.s && d.s.fy) || {}, tt = (d.s && d.s.ttm) || {};
  const bsQ = view !== 'y' && (finNum(finAt(Q.debt, 0)) || finNum(fq.debt) || finNum(fq.nd));
  const sc = bsQ ? fq : fy, arrs = bsQ ? Q : Y;
  m.bsBasis = bsQ ? 'Q' : 'FY';
  m.debt = finFirst(finAt(arrs.debt, 0), sc.debt, finAt(Q.debt, 0), fq.debt, finAt(Y.debt, 0), fy.debt);
  m.ta = finFirst(finAt(arrs.ta, 0), sc.ta, finAt(Q.ta, 0), fq.ta, finAt(Y.ta, 0), fy.ta);
  m.cash = finFirst(sc.cash, sc.cashe, fq.cash, fy.cash);
  m.nd = finFirst(sc.nd, fq.nd, fy.nd, (finNum(m.debt) && finNum(m.cash)) ? m.debt - m.cash : null);
  m.ndEbitda = (finNum(m.nd) && finNum(m.fEbitda) && m.fEbitda > 0) ? m.nd / m.fEbitda : finFirst(sc.nde, fq.nde, fy.nde);
  m.debtAssets = finMargin(m.debt, m.ta);
  m.cr = finFirst(sc.cr, fq.cr, fy.cr); m.eq = finFirst(sc.eq, fq.eq, fy.eq); m.eqAssets = finMargin(m.eq, m.ta);
  m.roe = finFirst(sc.roe, fq.roe, fy.roe); m.roa = finFirst(sc.roa, fq.roa);
  m.taYoY = finG(finAt(S('ta'), 0), finAt(S('ta'), step));
  m.ebitdaNeg = finNum(m.fEbitda) && m.fEbitda <= 0;
  /* shareholder returns: fiscal-year lines */
  m.divFy = finNum(fy.div) ? Math.abs(fy.div) : null;
  m.bb = finNum(tt.bb) ? -tt.bb : null;                            // TradingView: net issuance; negative = buybacks
  m.dps = finFirst(finAt(Y.dps, 0), fy.dps); m.dpsPrev = finAt(Y.dps, 1); m.dpsTtm = finFirst(tt.dps);
  m.dpsG = finG(m.dps, m.dpsPrev);
  const epsFy = finAt(Y.eps, 0);
  m.payout = (finNum(m.dps) && finNum(epsFy) && epsFy > 0) ? m.dps / epsFy * 100 : null;
  /* consistency over the shown series */
  const yoy = (finYoY(view, 'rev') || []).slice(0, finShow(view)).filter(finNum);
  m.upQ = yoy.filter(v => v > 0).length; m.nQ = yoy.length;
  return m;
}
function finVerdict(m) {
  const book = finIsBook(), good = [], bad = [], words = [], nums = [], B = m.basis;
  const g = m.revYoY;
  if (finNum(g)) {
    const w = g >= 20 ? 'growing fast' : g >= 8 ? 'growing' : g >= 0 ? 'growing slowly' : g >= -8 ? 'flat to shrinking' : 'shrinking';
    words.push(w); (g >= 8 ? good : g < 0 ? bad : []).push('growth');
    nums.push(`revenue <b>${finPct(g, 1, true)}</b> (${B.short})${finNum(m.revCagr3) ? `, 3-yr CAGR ${finPct(m.revCagr3, 1, true)}` : ''}`);
  } else words.push('growth not measurable');
  if (finNum(m.epsYoY)) nums.push(`EPS <b>${finPct(m.epsYoY, 0, true)}</b>`);
  else if (finNum(m.eps0) && m.eps0 <= 0) { nums.push('<b>loss-making</b>'); bad.push('loss'); }
  if (!book) {
    if (finNum(m.nm) && finNum(m.nm1)) {
      const dpp = m.nm - m.nm1;
      const w = dpp >= 2 ? 'margins expanding' : dpp <= -2 ? 'margins compressing' : 'margins stable';
      words.push(w); (dpp >= 2 ? good : dpp <= -2 ? bad : []).push('margin');
      nums.push(`net margin <b>${finPct(m.nm, 1)}</b> (${finPp(dpp)} vs a year earlier)`);
    } else if (finNum(m.nm)) nums.push(`net margin <b>${finPct(m.nm, 1)}</b>`);
    if (finNum(m.fcfConv)) {
      const w = m.fcfConv >= 0.8 ? 'earnings cash-backed' : m.fcfConv >= 0.3 ? 'earnings partly cash-backed' : 'earnings not cash-backed';
      words.push(w); (m.fcfConv >= 0.8 ? good : m.fcfConv < 0.3 ? bad : []).push('cash');
      nums.push(`free cash flow <b>${finX(m.fcfConv, 2)}</b> net income (${m.cfBasis === 'FY' ? (m.view === 'y' ? B.lab : 'last FY') : 'TTM'})`);
    } else if (finNum(m.fFcf) && m.fFcf < 0) { words.push('burning cash'); bad.push('cash'); nums.push(`free cash flow <b>${finAmt(m.fFcf)}</b> ${m.cfBasis}`); }
    if (finNum(m.nd) && m.nd <= 0) { words.push('net cash'); good.push('bs'); nums.push(`net cash <b>${finAmt(-m.nd)}</b>`); }
    else if (finNum(m.ndEbitda) && !m.ebitdaNeg) {
      const w = m.ndEbitda < 1.5 ? 'light debt' : m.ndEbitda <= 3 ? 'moderate debt' : 'stretched balance sheet';
      words.push(w); (m.ndEbitda < 1.5 ? good : m.ndEbitda > 3 ? bad : []).push('bs');
      nums.push(`net debt <b>${finX(m.ndEbitda, 1)}</b> EBITDA`);
    } else if (finNum(m.debtAssets)) nums.push(`debt <b>${finPct(m.debtAssets, 0)}</b> of assets`);
  } else {
    if (finNum(m.roe)) { words.push(m.roe >= 15 ? 'high return on equity' : m.roe >= 8 ? 'adequate return on equity' : 'thin return on equity'); (m.roe >= 15 ? good : m.roe < 8 ? bad : []).push('roe'); nums.push(`ROE <b>${finPct(m.roe, 1)}</b>`); }
    if (finNum(m.eqAssets)) nums.push(`equity <b>${finPct(m.eqAssets, 1)}</b> of assets`);
    if (finNum(m.taYoY)) nums.push(`assets <b>${finPct(m.taYoY, 1, true)}</b> (${B.short})`);
  }
  if (finNum(m.upQ) && m.nQ >= 3) nums.push(`revenue up year on year in <b>${m.upQ} of ${m.nQ}</b> ${B.unit}`);
  const tone = good.length >= bad.length + 2 ? 'good' : bad.length >= good.length + 2 ? 'bad' : (good.length || bad.length) ? 'mixed' : '';
  const hl = words.length ? words[0].charAt(0).toUpperCase() + words[0].slice(1) + (words.length > 1 ? ', ' + words.slice(1).join(', ') : '') + '.' : 'Statement history only.';
  return { tone, hl, hl2: nums.join(' · ') + (nums.length ? '.' : ''), book };
}

/* ═════════════════════════════ small pieces ═════════════════════════════ */
function finSpark(vals, kind, cls) {         // vals newest-first → drawn oldest→newest, up to 13
  cls = cls || 'spark';
  const v = (vals || []).slice(0, 13).reverse();
  const nums = v.filter(finNum);
  if (nums.length < 2) return '';
  const W = 120, H = 30, n = v.length;
  let mn = Math.min(0, ...nums), mx = Math.max(0, ...nums);
  if (mx === mn) mx = mn + 1;
  const y = x => H - 2 - (x - mn) / (mx - mn) * (H - 4);
  if (kind === 'line') {
    let dd = '', ok = false;
    v.forEach((x, i) => {
      if (!finNum(x)) { ok = false; return; }
      const px = 2 + i * (W - 4) / Math.max(1, n - 1);
      dd += (ok ? ' L' : ' M') + px.toFixed(1) + ' ' + y(x).toFixed(1); ok = true;
    });
    return `<svg class="${cls}" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><line class="zero" x1="0" x2="${W}" y1="${y(0).toFixed(1)}" y2="${y(0).toFixed(1)}"/><path class="ln" vector-effect="non-scaling-stroke" d="${dd.trim()}"/></svg>`;
  }
  const bw = (W - 2) / n;
  return `<svg class="${cls}" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${v.map((x, i) => (finNum(x)
    ? `<rect class="bar${x < 0 ? ' neg' : ''}${i === n - 1 ? ' last' : ''}" x="${(1 + i * bw).toFixed(1)}" y="${y(Math.max(0, x)).toFixed(1)}" width="${Math.max(1, bw - 1.5).toFixed(1)}" height="${Math.max(0.6, Math.abs(y(0) - y(x))).toFixed(1)}"/>` : '')).join('')}</svg>`;
}
function finPeerLineHtml(S, P) {
  if (!P || !P.rows || P.rows.length < 2) return '';
  const rows = [S, ...P.rows];
  const defs = [['rev_g', 'Revenue growth', 1, v => finPct(v, 1, true)], ['eps_g', 'EPS growth', 1, v => finPct(v, 0, true)],
    ['op_margin', 'Operating margin', 1, v => finPct(v, 1)], ['fcf_margin', 'FCF margin', 1, v => finPct(v, 1)],
    ['nd_ebitda', 'Net debt / EBITDA', -1, v => finX(v, 1)]];
  const bits = [];
  for (const [k, lab, dir, fmt] of defs) {
    const vals = rows.map(r => r[k]).filter(finNum), v = S[k];
    if (!finNum(v) || vals.length < 3) continue;
    const rank = vals.filter(x => (dir > 0 ? x > v : x < v)).length + 1, n = vals.length, med = cvMedian(vals);
    const tone = rank <= Math.ceil(n / 3) ? 'good' : rank > Math.ceil(2 * n / 3) ? 'bad' : '';
    bits.push(`<span class="pi" data-tip="${esc(`${lab}: ${fmt(v)} against a peer median of ${fmt(med)} — rank ${rank} of ${n} among the subject and its peers with a value; ${dir > 0 ? 'higher' : 'lower'} is better`)}">${esc(lab)} <span class="rk ${tone}">#${rank}/${n}</span><span class="muted">${fmt(v)} vs ${fmt(med)}</span></span>`);
  }
  if (!bits.length) return '';
  const cut = typeof CV_CUTS !== 'undefined' && Array.isArray(CV_CUTS) ? CV_CUTS.find(c => c[0] === (P.cut || 'riv')) : null;
  const set = cut ? cut[1] : P.cut === 'route' ? 'Business model' : 'Peer set';
  return `<div class="fin-peerline"><b>vs peers</b><span class="muted pl-set" data-tip="TTM figures from the Fundamentals face, ranked within the peer set picked on the Peers tab">${esc(set)}, TTM</span>${bits.join('')}</div>`;
}

/* ═════════════════════════════ charts ═════════════════════════════ */
function finTicks(min, max, n) {
  const span = max - min;
  if (!(span > 0)) return [min];
  const raw = span / n, p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p;
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
  const out = [];
  for (let t = Math.ceil(min / step - 1e-9) * step; t <= max + 1e-9; t += step) out.push(Math.abs(t) < 1e-9 ? 0 : t);
  return out;
}
const finAxisMoney = v => finMoney(v, '').replace(/\.0+([TBMK])$/, '$1');
const finAxisPct = v => finPct(v, Math.abs(v) < 10 && v !== 0 ? 1 : 0);
function finChartSvg(id, spec, width) {
  const W = Math.max(320, Math.round(width || 640)), n = spec.labels.length;
  const H = spec.h || (W >= 560 ? 240 : 205);                      // 2026-11-28: the Summary draws them three across
  if (!n) return '';
  const bars = (spec.bars || []).filter(b => b.v.some(finNum) || (b.rng && b.rng.some(Boolean)));
  let lines = (spec.lines || []).filter(l => l.v.some(finNum));
  if (!bars.length && !lines.length) return '';
  /* estimate slots (2026-10-23, replace the statement table's amber columns): the last spec.proj periods are the Street's
     estimate (hollow dashed bar) and the company's guidance (amber range marker) — the time axis simply continues */
  const pj = Math.max(0, n - (spec.proj || 0));
  /* ONE axis (2026-10-20): a growth / margin series that shares a panel with bars is printed as a row of figures under
     the bars instead of a line on a second scale — the line used to cross the bars and land on their value labels */
  const strips = bars.length ? lines : [];
  if (bars.length) lines = [];
  const endLab = lines.length > 1 || (lines.length === 1 && n > 6);    // lines-only panels label each line at its end
  const mL = 56, mR = lines.length && endLab ? 50 : 16, mT = 18, pw = W - mL - mR, slot = pw / n;
  const mB = (spec.sub && slot >= 56) ? 42 : 30, stripH = strips.length ? strips.length * 16 + 6 : 0, ph = H - mT - mB - stripH;
  let bmin = 0, bmax = 0;
  bars.forEach(b => { b.v.forEach(v => { if (finNum(v)) { bmin = Math.min(bmin, v); bmax = Math.max(bmax, v); } }); (b.rng || []).forEach(r => { if (r) { bmin = Math.min(bmin, r.lo); bmax = Math.max(bmax, r.hi); } }); });
  if (!bars.length) { bmin = 0; bmax = 1; }
  if (bmax === bmin) bmax = bmin + 1;
  const bpad = (bmax - bmin) * 0.12; bmax += bpad; if (bmin < 0) bmin -= bpad;
  const by = v => mT + (bmax - v) / (bmax - bmin) * ph;
  let lmin = Infinity, lmax = -Infinity;
  lines.forEach(l => { l.v.forEach(v => { if (finNum(v)) { lmin = Math.min(lmin, v); lmax = Math.max(lmax, v); } }); (l.rng || []).forEach(r => { if (r) { lmin = Math.min(lmin, r.lo); lmax = Math.max(lmax, r.hi); } }); });
  if (lines.length) {
    if (lmin === lmax) { lmin -= 1; lmax += 1; }
    if (spec.lineZero !== false) { lmin = Math.min(lmin, 0); lmax = Math.max(lmax, 0); }
    const lp = (lmax - lmin) * 0.12; lmin -= lp; lmax += lp;
  }
  const ly = v => mT + (lmax - v) / (lmax - lmin) * ph;
  const useL = !bars.length, yOf = useL ? ly : by;
  const gw = slot * (bars.length ? 0.72 : 0.9), bw = gw / Math.max(1, bars.length);
  const x0 = i => mL + slot * i + (slot - gw) / 2;
  let g = '';
  const ticks = finTicks(useL ? lmin : bmin, useL ? lmax : bmax, 4), fmtL = spec.fmtAxis || (useL ? finAxisPct : finAxisMoney);
  ticks.forEach(t => { const y = yOf(t); if (y < mT - 1 || y > mT + ph + 1) return; g += `<line class="grid" x1="${mL}" x2="${W - mR}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}"/><text class="ax r" x="${mL - 6}" y="${(y + 3.5).toFixed(1)}">${esc(fmtL(t))}</text>`; });
  if ((useL ? lmin : bmin) < 0) g += `<line class="zero" x1="${mL}" x2="${W - mR}" y1="${yOf(0).toFixed(1)}" y2="${yOf(0).toFixed(1)}"/>`;
  if (pj < n) {
    const xs = (mL + slot * pj).toFixed(1), y2 = (mT + ph + stripH).toFixed(1);
    g = `<rect class="pjbg" x="${xs}" y="${mT - 6}" width="${(slot * (n - pj)).toFixed(1)}" height="${(ph + stripH + 6).toFixed(1)}"/>` + g
      + `<line class="pjsep" x1="${xs}" x2="${xs}" y1="${mT - 6}" y2="${y2}"/>`;
  }
  /* company guidance: an amber I-beam over the slot (a single figure is one wide tick) */
  const beam = (xc, ya, yb, cw) => `<path class="rng" d="M${(xc - cw / 2).toFixed(1)} ${ya.toFixed(1)}h${cw.toFixed(1)}${yb - ya > 1 ? `M${xc.toFixed(1)} ${ya.toFixed(1)}V${yb.toFixed(1)}M${(xc - cw / 2).toFixed(1)} ${yb.toFixed(1)}h${cw.toFixed(1)}` : ''}"/>`;
  /* bars: square at the baseline, 3px rounded at the data end, a 2px gap between neighbours */
  const barD = (x, y, w, h, up) => {
    const r = Math.min(3, w / 2, h);
    if (r < 0.8) return `M${x.toFixed(1)} ${y.toFixed(1)}h${w.toFixed(1)}v${h.toFixed(1)}h${(-w).toFixed(1)}Z`;
    const X = x.toFixed(1), Y = y.toFixed(1), R = x + w, B = y + h;
    return up ? `M${X} ${B.toFixed(1)}V${(y + r).toFixed(1)}Q${X} ${Y} ${(x + r).toFixed(1)} ${Y}H${(R - r).toFixed(1)}Q${R.toFixed(1)} ${Y} ${R.toFixed(1)} ${(y + r).toFixed(1)}V${B.toFixed(1)}Z`
      : `M${X} ${Y}V${(B - r).toFixed(1)}Q${X} ${B.toFixed(1)} ${(x + r).toFixed(1)} ${B.toFixed(1)}H${(R - r).toFixed(1)}Q${R.toFixed(1)} ${B.toFixed(1)} ${R.toFixed(1)} ${(B - r).toFixed(1)}V${Y}Z`;
  };
  let b = '';
  bars.forEach((s, k) => s.v.forEach((v, i) => {
    if (!finNum(v)) return;
    const x = x0(i) + bw * k, y1 = by(Math.max(0, v)), y2 = by(Math.min(0, v)), col = v < 0 && s.neg ? s.neg : s.color;
    b += `<path class="bar${v < 0 ? ' neg' : ''}${i >= pj ? ' pj' : ''}" d="${barD(x, y1, Math.max(1, bw - 2), Math.max(0.8, y2 - y1), v >= 0)}" style="fill:${i >= pj ? `color-mix(in srgb, ${col} 30%, transparent)` : col}"/>`;
  }));
  bars.forEach((s, k) => (s.rng || []).forEach((r, i) => {
    if (r) b += beam(x0(i) + bw * k + Math.max(1, bw - 2) / 2, by(r.hi), by(r.lo), Math.max(6, Math.min(16, bw * 0.7)));
  }));
  /* value labels just outside the bar end (above a gain, below a loss) — every bar when the slot fits the text,
     every other one when it nearly does, otherwise the latest only */
  if (bars.length) {
    /* thinned from the right end (the estimate when there is one) by the widest label: ~6.4 px a character at 10.5 px */
    const s = bars[0], fmtB = spec.fmtBar || finAxisMoney;
    const wB = Math.max(0, ...s.v.filter(finNum).map(v => fmtB(v).length)) * 6.4 + 4, step = wB <= slot ? 1 : wB <= 2 * slot ? 2 : wB <= 3 * slot ? 3 : n;
    for (let i = n - 1; i >= 0; i -= step) {
      const v = finAt(s.v, i), r = s.rng ? s.rng[i] : null;
      if (!finNum(v) && !r) continue;
      const txt = finNum(v) ? fmtB(v) : (r.hi > r.lo ? `${fmtB(r.lo)}–${fmtB(r.hi)}` : fmtB(r.lo));
      const up = finNum(v) ? v >= 0 : r.hi >= 0, top = Math.max(finNum(v) ? v : -Infinity, r ? r.hi : -Infinity), bot = Math.min(finNum(v) ? v : Infinity, r ? r.lo : Infinity);
      const x = x0(i) + bw / 2, yy = up ? by(top) - 5 : by(bot) + 12;
      b += `<text class="lab${i === pj - 1 ? ' last' : ''}${i >= pj ? ' pj' : ''}" x="${x.toFixed(1)}" y="${yy.toFixed(1)}">${esc(txt)}</text>`;
    }
  }
  /* the row(s) of figures under the bars: growth / margin per period, signed and coloured by sign */
  let st = '';
  strips.forEach((s, k) => {
    /* compact text: growth past +300% as a multiple, below −100% (profit turned to loss) as "loss"; thinned to every other
       period when the widest label would not fit its slot */
    const yoyS = /yoy|growth/i.test(s.name || '');
    const fmtS = s.fmt || (x => (yoyS && x >= 300 ? `${fmtNum(1 + x / 100, x >= 900 ? 0 : 1)}×` : yoyS && x < -100 ? 'loss'
      : x < -999 ? '<−999%' : finPct(x, Math.abs(x) < 10 && slot >= 44 ? 1 : 0, !!s.sign)));
    const txts = s.v.map(v => (finNum(v) ? fmtS(v) : ''));
    const wMax = Math.max(...txts.map(t => t.length)) * 8;     // measured: "+23%" is 31.6 px at 10.5 px semibold
    const yy = mT + ph + 6 + k * 16 + 10, every = wMax <= slot - 3 ? 1 : wMax <= 2 * slot - 3 ? 2 : wMax <= 3 * slot - 3 ? 3 : 4;
    st += `<rect class="stbg" x="${mL}" y="${(yy - 11).toFixed(1)}" width="${pw}" height="15" rx="3"/>`;
    st += `<text class="ax r st-n" x="${mL - 6}" y="${yy.toFixed(1)}">${esc(s.short || String(s.name).replace(/\s*%$/, '').replace(' / ', '/'))}</text>`;
    s.v.forEach((v, i) => {
      if (!finNum(v) || (n - 1 - i) % every) return;
      st += `<text class="st${s.sign ? (v > 0 ? ' pos' : v < 0 ? ' neg' : '') : ''}${i === pj - 1 ? ' last' : ''}${i >= pj ? ' pj' : ''}" x="${(x0(i) + gw / 2).toFixed(1)}" y="${yy.toFixed(1)}">${esc(txts[i])}</text>`;
    });
  });
  /* lines-only panels (margins): 2px lines, small dots; end labels in text colour beside a colour key, pushed apart */
  let l = '';
  const ends = [];
  lines.forEach(s => {
    let dd = '', ok = false, pts = '', li = -1, pd = '';
    s.v.forEach((v, i) => {
      if (!finNum(v)) { ok = false; return; }
      const x = x0(i) + gw / 2, y = ly(v);
      if (i >= pj) {                 // estimate: dashed on from the latest actual, hollow dot
        const pv = finAt(s.v, i - 1);
        if (finNum(pv)) pd += `M${(x0(i - 1) + gw / 2).toFixed(1)} ${ly(pv).toFixed(1)} L${x.toFixed(1)} ${y.toFixed(1)}`;
        pts += `<circle class="dot pj" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3" style="fill:var(--panel);stroke:${s.color}"/>`;
        return;
      }
      dd += (ok ? ' L' : ' M') + x.toFixed(1) + ' ' + y.toFixed(1); ok = true; li = i;
      pts += `<circle class="dot" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2.6" style="fill:${s.color}"/>`;
    });
    (s.rng || []).forEach((r, i) => { if (r) pts += beam(x0(i) + gw / 2, ly(r.hi), ly(r.lo), 12); });
    l += `<path class="ln" d="${dd.trim()}" style="stroke:${s.color}${s.dash ? ';stroke-dasharray:4 3' : ''}"/>` + (pd ? `<path class="ln pj" d="${pd}" style="stroke:${s.color}"/>` : '') + pts;
    if (s.label === false || li < 0) return;
    if (endLab) { ends.push({ y: ly(s.v[li]), x: x0(li) + gw / 2, v: s.v[li], c: s.color, f: s.fmt }); return; }
    s.v.forEach((v, i) => { if (finNum(v)) l += `<text class="lab pt${i === li ? ' last' : ''}${i >= pj ? ' pj' : ''}" x="${(x0(i) + gw / 2).toFixed(1)}" y="${(ly(v) - 7).toFixed(1)}">${esc((s.fmt || finAxisPct)(v))}</text>`; });
  });
  if (ends.length) {
    ends.sort((a, c) => a.y - c.y);
    for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 13) ends[i].y = ends[i - 1].y + 13;   // at least one text height apart
    const over = ends[ends.length - 1].y - (mT + ph);
    if (over > 0) ends.forEach(e => { e.y -= over; });
    ends.forEach(e => {
      l += `<rect x="${(e.x + 7).toFixed(1)}" y="${(e.y - 4).toFixed(1)}" width="8" height="8" rx="2" style="fill:${e.c}"/>`
        + `<text class="lab end" x="${(e.x + 18).toFixed(1)}" y="${(e.y + 3.5).toFixed(1)}">${esc((e.f || (v => finPct(v, Math.abs(v) < 10 ? 1 : 0)))(e.v))}</text>`;
    });
  }
  let xl = '';
  const wX = Math.max(...spec.labels.map(t => String(t || '').length)) * 6 + 6;   // every period name when there is room for it (~6 px a character at 11 px)
  const every = wX <= slot ? 1 : wX <= 2 * slot ? 2 : wX <= 3 * slot ? 3 : 4;
  const showSub = !!spec.sub && slot >= 56, xy = mT + ph + stripH;   // the fiscal label fits only on wide panels (the tooltip always has it)
  spec.labels.forEach((t, i) => {
    if ((n - 1 - i) % every !== 0) return;
    const x = x0(i) + gw / 2, pc = i >= pj ? ' pj' : '';
    xl += `<text class="ax x${i === pj - 1 ? ' last' : ''}${pc}" x="${x.toFixed(1)}" y="${(xy + 15).toFixed(1)}">${esc(t)}</text>`;
    if (showSub && spec.sub[i]) xl += `<text class="ax x sub${pc}" x="${x.toFixed(1)}" y="${(xy + 28).toFixed(1)}">${esc(spec.sub[i])}</text>`;
  });
  let hits = '';
  for (let i = 0; i < n; i++) hits += `<rect class="hit" data-i="${i}" x="${(mL + slot * i).toFixed(1)}" y="${mT}" width="${slot.toFixed(1)}" height="${ph + stripH}"/>`;
  return `<svg class="fin-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" data-fin-chart="${id}" role="img" aria-label="${esc(spec.aria || '')}">${g}${b}${st}${l}${xl}${hits}</svg>`;
}
/* the panels are inserted empty and drawn once their width is known; redrawn when the grid resizes */
function finDrawCharts(force) {
  const box = cvQ('cv-fin');
  if (!box) return;
  const grid = box.querySelector('.fin-grid');
  if (!grid) return;
  const w = grid.clientWidth;
  if (!force && w && Math.abs(w - FIN.roW) < 8) return;
  FIN.roW = w;
  grid.querySelectorAll('.fin-box[data-fin-panel]').forEach(el => {
    const sp = FIN.specs[el.dataset.finPanel];
    if (!sp) return;
    const pw = el.clientWidth || (w ? Math.min(w, 640) : 640);
    el.innerHTML = finChartSvg(el.dataset.finPanel, sp, pw);
  });
  if (!FIN.ro && typeof ResizeObserver === 'function') {
    FIN.ro = new ResizeObserver(() => { if (FIN.roRaf) return; FIN.roRaf = requestAnimationFrame(() => { FIN.roRaf = 0; finSafe(() => finDrawCharts(false), null); }); });
  }
  if (FIN.ro) { try { FIN.ro.disconnect(); FIN.ro.observe(grid); } catch (e) { /* older engines */ } }
}
function finPanel(id, title, sub, spec, legend, note) {
  const bars = (spec.bars || []).filter(b => b.v.some(finNum)), lines = (spec.lines || []).filter(l => l.v.some(finNum));
  if (!spec.labels.length || (!bars.length && !lines.length)) return '';
  FIN.specs[id] = spec;
  const leg = (legend || []).map(([name, color, kind]) => (kind === 'ln' && bars.length   // with bars, the series is the row of figures under them (one axis)
    ? `<span><i class="st">±%</i>${esc(name.replace(/\s*\(right axis\)/, ''))}: row under the bars</span>`
    : `<span><i class="${kind === 'ln' ? 'ln' : ''}" style="background:${color}"></i>${esc(name)}</span>`)).join('')
    + (spec.proj && [...bars, ...lines].some(s => s.v.slice(-spec.proj).some(finNum)) ? `<span><i class="pj${bars.length ? '' : ' dt'}"></i>${bars.length ? 'Street estimate' : 'estimate'} (${esc(spec.labels[spec.labels.length - 1])})</span>` : '')
    + (spec.proj && [...bars, ...lines].some(s => s.rng && s.rng.some(Boolean)) ? '<span><i class="gr"></i>company guidance range</span>' : '');
  return `<section class="fin-panel"><h4>${esc(title)}${sub ? ` <span class="muted">${esc(sub)}</span>` : ''}</h4><div class="fin-box" data-fin-panel="${id}"></div>${leg ? `<div class="fin-leg">${leg}</div>` : ''}${note ? `<p class="fin-note">${note}</p>` : ''}</section>`;
}
/* ═════ revenue → cash waterfall (2026-10-20): how the top line becomes profit, then cash, then what the cash did ═════
   One period, the one the picker shows. Subtotals are statement lines; the steps between them are differences, so the
   bars always add up even where a line is missing (the step then names everything it spans). Steps after free cash
   flow come from the cash-flow statement and end at the change in cash; net cash (a balance on one day) is a note.
   2026-10-26: EBITDA is a memo line, never a step. Companies book depreciation in different places — miners, cloud,
   utilities and railroads inside cost of sales, most others inside running costs — so a chain gross profit → EBITDA →
   operating profit netted depreciation against running costs (AU showed "+$1.1B R&D, selling & admin"). The chain now
   runs gross profit → R&D (reported) → selling, admin & other → operating profit, which holds wherever depreciation sits. */
const FIN_WF_SUB = {
  rev: ['Revenue', 'Everything customers paid for the period'],
  gp: ['Gross profit', 'Revenue minus the direct cost of what was sold'],
  ebitda: ['EBITDA', 'Earnings before interest, tax, depreciation and amortisation: operating profit before the non-cash write-down of past investment'],
  oi: ['Operating profit (EBIT)', 'Profit from the business itself, before interest and tax'],
  pt: ['Profit before tax', 'Operating profit after interest and one-off gains or losses'],
  ni: ['Net income', 'What is left for shareholders after every cost, interest and tax'],
  ocf: ['Operating cash flow', 'Cash the business actually brought in from operating, rather than the accounting profit'],
  fcf: ['Free cash flow', 'Operating cash flow minus capex: cash free to pay dividends, buy back shares, repay debt or keep'],
};
const FIN_WF_STEP = {
  'rev>gp': ['Cost of sales', 'What it cost to make or buy what was sold'],
  'gp>oi': ['R&D, selling, admin & other', 'Running costs between gross profit and operating profit: research, sales and marketing, head office and other operating items, including any depreciation booked there'],
  'oi>pt': ['Interest & other', 'Interest paid minus interest earned, plus one-off gains and losses'],
  'pt>ni': ['Tax', 'Income tax (and any minority interests)'],
  'oi>ni': ['Interest, tax & other', 'Interest paid minus interest earned, income tax, one-off gains and losses'],
  'ni>ocf': ['Non-cash items & working capital', 'Adds back depreciation and share-based pay; subtracts cash tied up in inventory and unpaid customer bills (adds it back when they shrink)'],
  'ocf>fcf': ['Capex', 'Cash spent on new plant, equipment and software'],
};
const FIN_WF_ORDER = ['rev', 'gp', 'oi', 'pt', 'ni', 'ocf', 'fcf'];
const FIN_WF_GAIN = 'Other operating income (net)';   // an operating step that adds: other operating income outweighs the costs
const FIN_WF_GAIN_TIP = 'Operating profit is above what gross profit less the reported costs leaves: other operating income (gains on sales, grants, insurance and the like) outweighs these costs';
function finWfStep(a, b) {
  if (FIN_WF_STEP[a + '>' + b]) return FIN_WF_STEP[a + '>' + b];
  const i = FIN_WF_ORDER.indexOf(a), j = FIN_WF_ORDER.indexOf(b), names = [], tips = [];
  for (let k = i; k < j; k++) { const st = FIN_WF_STEP[FIN_WF_ORDER[k] + '>' + FIN_WF_ORDER[k + 1]]; if (st) { names.push(st[0]); tips.push(st[1]); } }
  return [names.join(' + ') || 'Other', tips.join('. ')];
}
/* the waterfall's comparison period (2026-10-23, owner: "recent quarter in normal colours, previous quarter shaded"):
   quarters compare with the previous quarter or the same quarter a year ago, a fiscal year with the one before, TTM with
   the 12 months a year earlier (a TTM one quarter back shares three quarters with it). Only the history lines exist for
   it (revenue, gross profit, EBITDA, net income, FCF, capex → operating cash flow = FCF + capex). */
function finFlowCmp(view) {
  const c = FIN.cmp || 'prev';
  if (c === 'none') return null;
  const lag = view === 'q' ? (c === 'yoy' ? 4 : 1) : view === 'y' ? 1 : 4;
  const L = finLabels(view), rev = finSer(view, 'rev');
  if (!finNum(finAt(rev, lag))) return null;
  return { lag, lab: view === 't' ? `12 months ${L.l[lag]}` : (L.l[lag] || ''), sub: L.f[lag] || '' };   // TTM labels already read "to Jun-25"
}
function finFlow(view) {
  const d = FIN.d, s = d.s || {}, tt = s.ttm || {};
  const C = finFlowCmp(view), P = C ? k => finAt(finSer(view, k), C.lag) : null;
  const pv = C ? { rev: P('rev'), gp: P('gp'), ebitda: P('ebitda'), ni: P('ni'), fcf: P('fcf') } : null;
  if (pv && finNum(pv.fcf) && finNum(P('capex'))) pv.ocf = pv.fcf + Math.abs(P('capex'));
  const sc = view === 'q' ? (s.fq || {}) : view === 'y' ? (s.fy || {}) : tt;
  const A = k => finAt(finSer(view, k), 0);
  const v = { rev: A('rev'), gp: A('gp'), ebitda: A('ebitda'), oi: finFirst(sc.oi, sc.ebit), ni: A('ni'), ocf: finFirst(sc.ocf), fcf: A('fcf') };
  if (view === 't' && finNum(tt.ptm) && finNum(v.rev)) v.pt = tt.ptm / 100 * v.rev;
  const keys = FIN_WF_ORDER.filter(k => finNum(v[k]));
  if (!finNum(v.rev) || v.rev <= 0 || !finNum(v.ni) || keys.length < 3) return null;
  const rd = finNum(sc.rd) && sc.rd !== 0 ? Math.abs(sc.rd) : null;      // reported R&D (TradingView serves it as a negative cost)
  const ebOver = finNum(v.ebitda) && finNum(v.gp) && v.ebitda > v.gp ? v.ebitda - v.gp : null;   // depreciation that must sit in cost of sales
  const pl = [];
  keys.forEach((k, i) => {
    if (i) {
      const p = keys[i - 1], ok = pv && finNum(pv[p]) && finNum(pv[k]);
      let [sl, stip] = finWfStep(p, k);
      if (p === 'rev' && k === 'gp' && ebOver) stip += `. Includes at least ${finAmt(ebOver)} of depreciation: EBITDA is above gross profit, so that much depreciation must be booked here`;
      if (p === 'gp' && k === 'oi' && rd) {          // R&D as reported, then everything else between the two profit lines (no history: no shaded bars)
        pl.push({ kind: 'step', l: 'R&D', tip: 'Research and development, as reported', a: v.gp, b: v.gp - rd, pa: null, pb: null });
        const left = v.oi - (v.gp - rd);
        if (Math.abs(left) > 1e-9) pl.push({ kind: 'step', l: left > 0 ? FIN_WF_GAIN : 'Selling, admin & other', a: v.gp - rd, b: v.oi, pa: null, pb: null,
          tip: left > 0 ? FIN_WF_GAIN_TIP : 'Gross profit − R&D − operating profit: sales and marketing, head office and other operating items, including any depreciation booked there' });
      } else if (v[k] !== v[p]) {
        if (p === 'gp' && k === 'oi' && v.oi > v.gp) { sl = FIN_WF_GAIN; stip = FIN_WF_GAIN_TIP; }
        pl.push({ kind: 'step', l: sl, tip: stip, a: v[p], b: v[k], pa: ok ? pv[p] : null, pb: ok ? pv[k] : null });
      }
    }
    pl.push({ kind: 'tot', l: FIN_WF_SUB[k][0], tip: FIN_WF_SUB[k][1], a: 0, b: v[k], pct: k === 'rev' ? null : v[k] / v.rev * 100,
      pa: 0, pb: pv && finNum(pv[k]) ? pv[k] : null, ppct: pv && finNum(pv[k]) && k !== 'rev' && pv.rev > 0 ? pv[k] / pv.rev * 100 : null });
    if (k === 'oi' && finNum(v.ebitda) && v.ebitda >= v.oi)        // EBITDA for reference, beside the chain (bad data with EBITDA < EBIT: left out)
      pl.push({ kind: 'memo', l: 'EBITDA (for reference)', a: 0, b: v.ebitda, pct: v.ebitda / v.rev * 100,
        tip: `Operating profit + depreciation & amortisation (${finAmt(v.ebitda - v.oi)}). Shown for reference, not as a step: companies book depreciation inside cost of sales or inside running costs, so it has no single place in the chain${ebOver ? `. Here at least ${finAmt(ebOver)} of it sits in cost of sales` : ''}`,
        pa: 0, pb: pv && finNum(pv.ebitda) ? pv.ebitda : null, ppct: pv && finNum(pv.ebitda) && pv.rev > 0 ? pv.ebitda / pv.rev * 100 : null });
  });
  let cash = null;
  if (finNum(v.fcf) && finNum(v.ocf) && finNum(sc.icf) && finNum(sc.fincf)) {
    const capex = v.ocf - v.fcf, hasDiv = finNum(sc.div), div = hasDiv ? sc.div : 0;   // outflows negative
    const bbOk = finNum(tt.bb) && (view === 't' || (view === 'y' && !!d.qe && d.qe === d.fye));   // buybacks exist as a 12-month total only
    const bb = bbOk ? tt.bb : 0;                                    // TradingView: net issuance, negative = buybacks
    const rows = [{ kind: 'tot', l: 'Free cash flow', tip: FIN_WF_SUB.fcf[1], a: 0, b: v.fcf, pa: 0, pb: pv && finNum(pv.fcf) ? pv.fcf : null }];
    let run = v.fcf;
    const step = (l, tip, dv) => { if (!finNum(dv) || Math.abs(dv) < 1e-9) return; rows.push({ kind: 'step', l, tip, a: run, b: run + dv }); run += dv; };
    step('Dividends', 'Cash paid to shareholders as dividends', div);
    step(bb <= 0 ? 'Share buybacks (net)' : 'Shares issued (net)', 'Cash spent buying back shares, minus cash raised by issuing new ones', bb);
    step('Investments & acquisitions (net)', 'Investing cash flow apart from capex: acquisitions, stakes in ventures, buying or selling investments. Short-term investments bought still count as cash in net cash', sc.icf + capex);
    const fold = [...(hasDiv ? [] : ['dividends']), ...(bbOk ? [] : ['buybacks']), 'debt & other financing'];
    const fl = fold.join(', ');
    step(fl[0].toUpperCase() + fl.slice(1), 'Borrowing minus repayments' + (bbOk ? '' : ', share buybacks') + (hasDiv ? '' : ', dividends') + ', plus smaller items such as tax paid on employee share awards', sc.fincf - div - bb);
    rows.push({ kind: 'tot', l: 'Change in cash', tip: 'Operating + investing + financing cash flow for the period, before currency effects', a: 0, b: run });
    cash = { rows, bbOk, bbTtm: finNum(tt.bb) };
  }
  return { pl, cash, C, pv };
}
function finWfRows(rows, C) {
  let lo = 0, hi = 0;
  rows.forEach(r => { lo = Math.min(lo, r.a, r.b); hi = Math.max(hi, r.a, r.b); if (C && finNum(r.pb)) { lo = Math.min(lo, r.pa, r.pb); hi = Math.max(hi, r.pa, r.pb); } });
  const span = (hi - lo) || 1, pos = x => (x - lo) / span * 100;
  const zero = lo < 0 ? `<b class="z" style="left:${pos(0).toFixed(2)}%"></b>` : '';
  return rows.map(r => {
    const T = r.kind === 'tot' || r.kind === 'memo', mm = r.kind === 'memo' ? ' memo' : '';   // memo: a reference total beside the chain (outline bar)
    const a = Math.min(r.a, r.b), b = Math.max(r.a, r.b), dv = r.b - r.a;
    const cls = T ? (r.b < 0 ? 'tot neg' : 'tot') + mm : (dv < 0 ? 'dn' : 'up');
    const val = T ? `<b>${finAmt(r.b)}</b>${finNum(r.pct) ? `<span class="pc">${finPct(r.pct, 0)}</span>` : ''}` : (dv < 0 ? '−' : '+') + finAmt(Math.abs(dv));
    let gh = '', ch = '', tip = r.l + ': ' + (r.tip || '');
    if (C) {
      const has = finNum(r.pa) && finNum(r.pb);
      if (has) {
        const pa = Math.min(r.pa, r.pb), pb = Math.max(r.pa, r.pb), pd = r.pb - r.pa;
        const pcls = T ? (r.pb < 0 ? 'tot neg' : 'tot') + mm : (pd < 0 ? 'dn' : 'up');
        gh = `<i class="gh ${pcls}" style="left:${pos(pa).toFixed(2)}%;width:${Math.max(0.4, pos(pb) - pos(pa)).toFixed(2)}%"></i>`;
        /* totals: growth of the amount (green/red); steps: how much bigger or smaller the step got (neutral — a cost can rise for good reasons) */
        const now = T ? r.b : Math.abs(dv), then = T ? r.pb : Math.abs(pd), g = finG(now, then);
        const gs = finNum(g) ? (g >= 300 ? `${fmtNum(1 + g / 100, g >= 900 ? 0 : 1)}×` : finPct(g, Math.abs(g) < 10 ? 1 : 0, true)) : `${now - then < 0 ? '−' : '+'}${finAmt(Math.abs(now - then))}`;
        ch = `<span class="c ${T ? finCls(finNum(g) ? g : now - then) : 'nt'}">${gs}</span>`;
        tip += `\n${C.lab}${C.sub ? ` (${C.sub})` : ''}: ${T ? finAmt(r.pb) + (finNum(r.ppct) ? ` = ${finPct(r.ppct, 1)} of revenue` : '') : (pd < 0 ? '−' : '+') + finAmt(Math.abs(pd))}`
          + (T && finNum(r.pct) && finNum(r.ppct) ? `\nShare of revenue ${finPp(r.pct - r.ppct)} (now ${finPct(r.pct, 1)})` : '');
      } else {
        ch = '<span class="c na">—</span>';
        tip += `\n${C.lab}: no history for this line on TradingView`;
      }
    }
    return `<div class="fin-flow-r ${r.kind}${C ? ' cmp' : ''}" title="${esc(tip)}"><span class="l">${esc(r.l)}</span><span class="t">${zero}<i class="${cls}" style="left:${pos(a).toFixed(2)}%;width:${Math.max(0.4, pos(b) - pos(a)).toFixed(2)}%"></i>${gh}</span><span class="n">${val}</span>${ch}</div>`;
  }).join('');
}
function finFlowPanelHtml(view) {
  if (finIsBook()) return '';
  const f = finFlow(view);
  if (!f) return '';
  const d = FIN.d, B = finBasis(view), L = finLabels(view), m = finMetrics(view);
  const when = view === 'y' ? `${B.lab}${L.f[0] ? ` · year to ${L.f[0]}` : ''}` : view === 'q' ? `${B.lab}${L.f[0] ? ` · ${L.f[0]}` : ''}` : B.lab;
  const per = view === 'y' ? 'year' : view === 'q' ? 'quarter' : '12 months';
  const notes = [], how = [], C = f.C;     // notes: one visible line of facts · how: the explanations, folded
  how.push('<p><b>Gross profit → operating profit</b> uses the costs as reported: R&amp;D where the company reports it, then selling, admin and other operating items. A green step there means other operating income (gains on sales and the like) outweighed those costs.</p>');
  if (f.pl.some(r => r.kind === 'memo')) how.push('<p><b>EBITDA</b> (operating profit + depreciation &amp; amortisation) is the outline bar, shown for reference rather than as a step: miners, cloud companies, utilities and railroads book most depreciation inside cost of sales, others inside running costs, so it has no single place in the chain.</p>');
  /* the period follows the tab's toggle on the chip line (2026-11-28); the comparison is this panel's own */
  const cur = FIN.cmp || 'prev', Lq = finLabels(view);
  const cb = (view === 'q' ? [['none', 'No comparison'], ['prev', `vs ${Lq.l[1] || 'previous quarter'}`, 'the previous quarter'], ['yoy', `vs ${Lq.l[4] || 'a year ago'}`, 'the same quarter a year ago — no seasonal swing']]
    : [['none', 'No comparison'], [view === 't' ? 'yoy' : 'prev', view === 't' ? 'vs a year earlier' : `vs ${Lq.l[1] || 'previous year'}`, view === 't' ? 'the 12 months to a year earlier' : 'the fiscal year before']])
    .map(([id, lab, tip]) => `<button type="button" data-fincmp="${id}" class="${(id === 'none' ? cur === 'none' : view === 'q' ? cur === id : cur !== 'none') ? 'on' : ''}"${tip ? ` title="Compare with ${esc(tip)}"` : ''}>${esc(lab)}</button>`).join('');
  const key = C ? `<div class="fin-flow-key"><span><i class="k1"></i>${esc(B.lab)}</span><span><i class="k2"></i>${esc(C.lab)} (shaded)</span><span><b>±%</b> change on ${esc(C.lab)}</span></div>` : '';
  if (C && view === 'q' && C.lag === 1) {          // a seasonal business swings quarter to quarter every year: say so
    const r0 = finG(finAt(finSer('q', 'rev'), 0), finAt(finSer('q', 'rev'), 1)), r4 = finG(finAt(finSer('q', 'rev'), 4), finAt(finSer('q', 'rev'), 5));
    if (finNum(r4) && Math.abs(r4) >= 8) notes.push(`<b>Seasonal:</b> revenue ${finPct(r0, 0, true)} on the quarter, but ${finPct(r4, 0, true)} in the same quarter a year ago — compare “vs ${esc(Lq.l[4] || 'a year ago')}”.`);
  }
  if (C) how.push(`<p><b>Shaded bars</b> are ${esc(C.lab)}, on the same scale; the right column is the change on it. TradingView keeps history only for revenue, gross profit, EBITDA, net income, free cash flow and capex (operating cash flow then = FCF + capex), so the other lines show “—”.</p>`);
  if (f.cash) {
    const end = m.bsBasis === 'FY' ? (view === 'y' && L.f[0] ? `${B.lab} end (${L.f[0]})` : 'fiscal year end') : `${(d.ql && d.ql[0]) || 'quarter'} end`;
    if (finNum(m.cash) && finNum(m.debt)) {
      const nc = m.cash - m.debt;
      notes.push(`At ${esc(end)}: net ${nc >= 0 ? 'cash' : 'debt'} <b>${finAmt(Math.abs(nc))}</b> (cash ${finAmt(m.cash)} − debt ${finAmt(m.debt)}).`);
      how.push(`<p><b>Free cash flow is what the ${per} produced; net cash is a balance on one day</b> (cash minus debt at the period end), so the two need not match.</p>`);
    }
    const ds = view === 'y' ? (d.y && d.y.debt) : (d.q && d.q.debt), lag = view === 't' ? 4 : 1;
    const d0 = finAt(ds, 0), d1 = finAt(ds, lag);
    if (finNum(d0) && finNum(d1) && Math.abs(d0 - d1) > 0.01 * Math.abs(finAt(finSer(view, 'rev'), 0) || 0)) {   // ignore moves under 1% of revenue
      notes.push(`Debt ${d0 < d1 ? '−' : '+'}${finAmt(Math.abs(d0 - d1))} over the ${per}.`);
      how.push(`<p><b>Borrowing or repaying</b> moves cash and debt by the same amount, so it changes cash but not net cash.</p>`);
    }
    if (!f.cash.bbOk && f.cash.bbTtm) how.push('<p><b>Buybacks</b> are reported only as a 12-month total, so this view keeps them inside financing; the Trailing 12m view splits them out.</p>');
  } else notes.push(`No cash-flow statement for this ${per} on TradingView, so the waterfall stops at net income.`);
  return `<section class="fin-panel fin-flow"><div class="fin-flow-top"><h4 data-tip="${esc(`From revenue to cash, ${when}${C ? ` vs ${C.lab}` : ''} — hover a line for what it means`)}">From revenue to cash <span class="muted">${esc(when)}${C ? ` vs ${esc(C.lab)}` : ''}<span class="fin-hint"> · hover a line for what it means</span></span></h4>
    <div class="fin-ctls"><div class="fin-ctl" role="tablist" aria-label="compare with">${cb}</div></div></div>${key}
    <div class="fin-flow-cols"><div class="fin-flow-sec"><div class="fin-flow-h">Revenue → profit → free cash flow <span class="muted">· % of revenue</span></div>${finWfRows(f.pl, C)}</div>
    ${f.cash ? `<div class="fin-flow-sec"><div class="fin-flow-h">Free cash flow → change in cash <span class="muted">· what the cash was used for</span></div>${finWfRows(f.cash.rows, C)}</div>` : ''}</div>
    ${notes.length || how.length ? `<div class="fin-note fin-flow-note">${notes.length ? `<span>${notes.join(' ')}</span>` : ''}${how.length ? finMore('fin-flow-how', 'How to read', how.join('')) : ''}</div>` : ''}</section>`;
}
function finPanelsHtml(view) {
  const d = FIN.d, book = finIsBook(), lab = finLabels(view), n = Math.min(finShow(view), (finSer(view, 'rev') || lab.l).length);
  const fx = finFx();
  const take = arr => { if (!arr) return null; const o = []; for (let i = n - 1; i >= 0; i--) o.push(finAt(arr, i)); return o; };   // oldest → newest (numbers)
  const takeS = arr => { const o = []; for (let i = n - 1; i >= 0; i--) o.push((arr && arr[i]) ? String(arr[i]) : ''); return o; }; // oldest → newest (labels)
  const scaled = arr => { const t = take(arr); return t ? t.map(v => (finNum(v) ? v * fx : null)) : null; };
  const labels = takeS(lab.l), sub = (view === 'q' || view === 'y') ? takeS(lab.f) : null;
  const per = view === 'q' ? 'by quarter' : view === 'y' ? 'by fiscal year' : 'trailing 12 months, by quarter-end';
  const ccy = finCcy();
  FIN.specs = {};
  const rev = scaled(finSer(view, 'rev')), ni = scaled(finSer(view, 'ni')), eps = scaled(finSer(view, 'eps')), gp = scaled(finSer(view, 'gp')),
    ebitda = scaled(finSer(view, 'ebitda')), fcf = scaled(finSer(view, 'fcf')), capexRaw = scaled(finSer(view, 'capex')), ta = scaled(finSer(view, 'ta')), debt = scaled(finSer(view, 'debt'));
  const capex = capexRaw ? capexRaw.map(v => (finNum(v) ? Math.abs(v) : null)) : null;
  const yoy = k => { const a = finYoY(view, k); return take(a); };
  const ratio = (a, b) => (a && b) ? a.map((v, i) => finMargin(v, b[i])) : null;
  /* the next period (2026-10-23, owner: the statement table repeated these charts, only its estimate columns were new):
     the Street's estimate and the company's guidance become one more slot at the right of each chart they fit */
  const PJ = finSafe(() => finProjections(view), null);
  FIN.pj = PJ;
  const pst = PJ && PJ.cols.find(c => c.kind === 'street'), pgd = PJ && PJ.cols.find(c => c.kind === 'guide');
  const pS = k => (pst && pst.vals[k] ? pst.vals[k].lo * fx : null);
  const pG = (k, raw) => (pgd && pgd.vals[k] ? { lo: pgd.vals[k].lo * (raw ? 1 : fx), hi: pgd.vals[k].hi * (raw ? 1 : fx) } : null);
  const pMid = (s, r) => (finNum(s) ? s : r ? (r.lo + r.hi) / 2 : null);
  const pBase = k => { const b = PJ && PJ.base ? PJ.base(k) : null; return finNum(b) ? b * fx : null; };
  const pLab = view === 't' ? 'Next 12m' : `${PJ && PJ.head ? PJ.head : 'next'}E`;
  const pHead = PJ ? `${PJ.head || ''}${PJ.sub ? ` · ${PJ.sub}` : ''}` : '';
  const ext = (arr, v, has) => (has && arr ? [...arr, finNum(v) ? v : null] : arr);
  const rngs = (r, has) => (has && r ? [...Array(n).fill(null), r] : null);
  const axis = has => (has ? { labels: [...labels, pLab], sub: sub ? [...sub, pst ? 'Street est.' : 'guidance'] : null, proj: 1 } : { labels, sub });
  FIN.tips = {};
  const fmtR = (x, fmt) => (typeof x === 'object' ? (x.hi > x.lo ? `${fmt(x.lo)}–${fmt(x.hi)}` : fmt(x.lo)) : fmt(x));
  /* rows: [name, values oldest → newest, fmt]; pRows: the same for the estimate slot, [name, value or {lo, hi}, fmt] */
  const tipOf = (id, rows, pRows) => {
    FIN.tips[id] = i => {
      if (i >= n) return `<b>${esc(pHead)}</b> <span class="muted">estimate</span><br>${(pRows || []).filter(([, x]) => x && (typeof x === 'object' || finNum(x))).map(([name, x, fmt]) => `${esc(name)}: <b>${fmtR(x, fmt)}</b>`).join('<br>') || '—'}`;
      return `<b>${esc(labels[i])}${sub && sub[i] ? ` · ${esc(sub[i])}` : ''}</b><br>${rows.map(([name, arr, fmt]) => (arr && finNum(arr[i]) ? `${esc(name)}: <b>${fmt(arr[i])}</b>` : null)).filter(Boolean).join('<br>') || '—'}`;
    };
  };
  const money = v => finMoney(v, ccy), sPct = v => finPct(v, 1, true), p1 = v => finPct(v, 1);
  const P = [];
  /* banks / insurers: the Street's revenue is net (net interest income + fees) while the reported line is gross (JPM FY26E
     $209B against $280B reported = a false −25%), so no revenue estimate there; EPS and net income share a basis */
  const rS = book ? null : pS('rev'), rG = book ? null : pG('rev'), rM = pMid(rS, rG);
  if (rev) {
    const has = !!PJ && (finNum(rS) || !!rG), gP = finG(rM, pBase('rev')), g = ext(yoy('rev'), gP, has);
    tipOf('rev', [['Revenue', rev, money], ['YoY', g, sPct]], [['Revenue, Street', rS, money], ['Revenue, company guidance', rG, money], [`Growth implied, ${PJ ? PJ.baseLab : ''}`, gP, sPct]]);
    P.push(finPanel('rev', 'Revenue', per, { ...axis(has), bars: [{ name: 'Revenue', v: ext(rev, rS, has), color: FIN_COL.a, rng: rngs(rG, has) }], lines: [{ name: 'YoY %', v: g, color: FIN_COL.ln, sign: true }], aria: 'Revenue with year-on-year growth' },
      [['Revenue', FIN_COL.a], ['YoY growth (right axis)', FIN_COL.ln, 'ln']]));
  }
  if (ni) {
    const s = pS('ni'), r = pG('ni'), has = !!PJ && (finNum(s) || !!r), nmP = finMargin(pMid(s, r), rM);
    const nm = ratio(ni, rev);
    tipOf('ni', [['Net income', ni, money], ['Net margin', nm, p1]], [['Net income, Street', s, money], ['Net income, company guidance', r, money], ['Net margin implied', nmP, p1]]);
    P.push(finPanel('ni', 'Net income', per, { ...axis(has), bars: [{ name: 'Net income', v: ext(ni, s, has), color: FIN_COL.a, neg: FIN_COL.bad, rng: rngs(r, has) }], lines: nm ? [{ name: 'Net margin', v: ext(nm, nmP, has), color: FIN_COL.ln, sign: true }] : [], aria: 'Net income with net margin' },
      [['Net income', FIN_COL.a], ['Net margin (right axis)', FIN_COL.ln, 'ln']]));
  }
  if (eps) {
    const s = pS('eps'), r = pG('eps'), has = !!PJ && (finNum(s) || !!r), gP = finG(pMid(s, r), pBase('eps'));
    const g = ext(yoy('eps'), gP, has), ps = v => finPs(v, ccy);
    tipOf('eps', [['EPS (diluted)', eps, ps], ['YoY', g, v => finPct(v, 0, true)]], [['EPS, Street', s, ps], ['EPS, company guidance', r, ps], [`Growth implied, ${PJ ? PJ.baseLab : ''}`, gP, sPct]]);
    P.push(finPanel('eps', 'Earnings per share', per + ', diluted', { ...axis(has), bars: [{ name: 'EPS', v: ext(eps, s, has), color: FIN_COL.a, neg: FIN_COL.bad, rng: rngs(r, has) }], lines: [{ name: 'YoY %', v: g, color: FIN_COL.ln, sign: true }], fmtBar: ps, fmtAxis: v => finPs(v, ''), aria: 'Diluted EPS with year-on-year growth' },
      [['EPS', FIN_COL.a], ['YoY growth (right axis)', FIN_COL.ln, 'ln']]));
  }
  if (!book && rev && (gp || ebitda || ni)) {
    const gm = ratio(gp, rev), em = ratio(ebitda, rev), nm = ratio(ni, rev);
    const gmG = pG('gm', true), emP = finMargin(pS('ebitda'), rS), nmP = finMargin(pMid(pS('ni'), pG('ni')), rM);
    const has = !!PJ && (!!(gm && gmG) || !!(em && finNum(emP)) || !!(nm && finNum(nmP)));
    tipOf('mg', [['Gross margin', gm, p1], ['EBITDA margin', em, p1], ['Net margin', nm, p1]], [['Gross margin, company guidance', gmG, p1], ['EBITDA margin implied', emP, p1], ['Net margin implied', nmP, p1]]);
    const lines = [];
    if (gm) lines.push({ name: 'Gross', v: ext(gm, pMid(null, gmG), has), color: FIN_COL.a, rng: rngs(gmG && gmG.hi > gmG.lo ? gmG : null, has) });
    if (em) lines.push({ name: 'EBITDA', v: ext(em, emP, has), color: FIN_COL.c });
    if (nm) lines.push({ name: 'Net', v: ext(nm, nmP, has), color: FIN_COL.b });
    P.push(finPanel('mg', 'Margins', per + ', % of revenue', { ...axis(has), bars: [], lines, lineZero: false, aria: 'Gross, EBITDA and net margins' },
      lines.map(l => [l.name + ' margin', l.color, 'ln'])));
  }
  if (!book && (fcf || capex)) {
    const sF = pS('fcf'), rF = pG('fcf'), sC = pS('capex'), rC = pG('capex');
    const has = !!PJ && (finNum(sF) || !!rF || finNum(sC) || !!rC), fmP = finMargin(pMid(sF, rF), rM);
    const fm = ratio(fcf, rev);
    tipOf('cf', [['Free cash flow', fcf, money], ['Capex', capex, money], ['FCF margin', fm, p1]], [['Free cash flow, Street', sF, money], ['Free cash flow, company guidance', rF, money], ['Capex, Street', sC, money], ['Capex, company guidance', rC, money], ['FCF margin implied', fmP, p1]]);
    const bars = [];
    if (fcf) bars.push({ name: 'Free cash flow', v: ext(fcf, sF, has), color: FIN_COL.a, neg: FIN_COL.bad, rng: rngs(rF, has) });
    if (capex) bars.push({ name: 'Capex', v: ext(capex, sC, has), color: FIN_COL.c, rng: rngs(rC, has) });
    P.push(finPanel('cf', 'Free cash flow vs capex', per, { ...axis(has), bars, lines: fm ? [{ name: 'FCF margin', v: ext(fm, fmP, has), color: FIN_COL.ln, sign: true }] : [], aria: 'Free cash flow and capital expenditure' },
      [...(fcf ? [['Free cash flow', FIN_COL.a]] : []), ...(capex ? [['Capex (spent)', FIN_COL.c]] : []), ...(fm ? [['FCF margin (right axis)', FIN_COL.ln, 'ln']] : [])]));
  }
  if (ta || debt) {
    const da = ratio(debt, ta);
    tipOf('bs', [['Total assets', ta, money], ['Total debt', debt, money], ['Debt / assets', da, p1]]);
    const bars = [];
    if (ta) bars.push({ name: 'Total assets', v: ta, color: FIN_COL.a });
    if (debt) bars.push({ name: 'Total debt', v: debt, color: FIN_COL.c });
    P.push(finPanel('bs', 'Balance sheet', view === 'y' ? 'fiscal year-ends' : 'quarter-ends', { labels, sub, bars, lines: da ? [{ name: 'Debt / assets', v: da, color: FIN_COL.ln }] : [], aria: 'Total assets and total debt' },
      [...(ta ? [['Total assets', FIN_COL.a]] : []), ...(debt ? [['Total debt', FIN_COL.c]] : []), ...(da ? [['Debt / assets (right axis)', FIN_COL.ln, 'ln']] : [])]));
  }
  if (book && d.y && (d.y.dps || d.y.eps)) {
    const yl = finLabels('y'), ny = Math.min(FIN_SHOW_Y, (d.y.eps || d.y.dps).length);
    const tk = arr => { if (!arr) return null; const o = []; for (let i = ny - 1; i >= 0; i--) o.push(finNum(finAt(arr, i)) ? finAt(arr, i) * fx : null); return o; };
    const L = [], Sb = []; for (let i = ny - 1; i >= 0; i--) { L.push(yl.l[i] || ''); Sb.push(yl.f[i] || ''); }
    const e = tk(d.y.eps), p = tk(d.y.dps);
    FIN.tips.dv = i => `<b>${esc(L[i])} · ${esc(Sb[i])}</b><br>${e && finNum(e[i]) ? `EPS: <b>${finPs(e[i], ccy)}</b><br>` : ''}${p && finNum(p[i]) ? `DPS: <b>${finPs(p[i], ccy)}</b>` : ''}`;
    const bars = [];
    if (e) bars.push({ name: 'EPS', v: e, color: FIN_COL.a, neg: FIN_COL.bad });
    if (p) bars.push({ name: 'DPS', v: p, color: FIN_COL.c });
    P.push(finPanel('dv', 'Earnings and dividends per share', 'fiscal years', { labels: L, sub: Sb, bars, lines: [], fmtBar: v => finPs(v, ccy), fmtAxis: v => finPs(v, ''), aria: 'EPS and dividends per share by fiscal year' },
      [['EPS', FIN_COL.a], ['Dividend per share', FIN_COL.c]]));
  }
  return P.join('');                                    // revenue → cash moved to the Statements view (2026-11-28)
}

/* ═════ projections: what the Street expects and what the company guided for the NEXT period ═════
   drawn as one more slot at the right of each chart (2026-10-23; until then amber columns in a statement table that
   repeated the charts), so the time axis simply continues. placed = guided items drawn there. */
function finGuideKind(p) {
  const t = String(p || '').toLowerCase();
  if (/\bq[1-4]\b|quarter|\bh[12]\b|half/.test(t)) return 'q';
  if (/fy|fiscal|full[- ]year|year|annual|^\s*(cy)?\s*20\d\d\s*$/.test(t)) return 'y';
  return 'other';
}
function finGuideRow(m) {
  const t = String(m || '').toLowerCase();
  if (/growth/.test(t) && /revenue|sales/.test(t)) return 'revg';
  if (/gross margin/.test(t)) return 'gm';
  if (/ebitda/.test(t) && !/margin/.test(t)) return 'ebitda';
  if (/\beps\b|earnings per share/.test(t)) return 'eps';
  if (/net income|net profit|net earnings/.test(t) && !/margin/.test(t)) return 'ni';
  if (/free cash flow/.test(t)) return 'fcf';
  if (/capex|capital expenditure/.test(t)) return 'capex';
  if (/revenue|net sales|^sales\b|turnover/.test(t) && !/margin|cost|%|per share|growth/.test(t)) return 'rev';
  return null;
}
function finProjections(view) {
  const d = FIN.d, est = d.est || {}, Q = d.q || {}, Y = d.y || {}, cur = d.cur;
  const g = FIN.guide && FIN.guide.rows && FIN.S ? FIN.guide.rows[FIN.S.symbol] : null;
  const out = { cols: [], extras: [], g, view, placed: new Set() };
  const amount = { rev: 1, ebitda: 1, ni: 1, fcf: 1, capex: 1 };
  let street = null, head = '', sub = '';
  if (view === 'q') {
    const nq = finNextQ(); head = nq.l; sub = nq.f;
    street = { rev: est.rev_nq, eps: est.eps_nq };
    out.base = k => finAt(Q[k], 3); out.baseLab = 'YoY'; out.prev = k => finAt(Q[k], 0);
  } else if (view === 'y') {
    head = finNum(d.fy) ? `FY${String(d.fy + 1).slice(2)}` : 'next FY'; sub = finNum(d.fy) ? finFyEnd(d.fy + 1) : '';
    street = { rev: est.rev_ny, eps: est.eps_ny, ebitda: est.ebitda_fy, ni: est.ni_fy, fcf: est.fcf_fy, capex: finNum(est.capex_fy) ? Math.abs(est.capex_fy) : null };
    out.base = k => finAt(Y[k], 0); out.baseLab = finNum(d.fy) ? `vs FY${String(d.fy).slice(2)}` : 'vs last FY';
  } else {
    head = 'Next 12 months'; sub = d.ql && d.ql[0] ? `from ${d.ql[0]}` : '';
    street = { rev: est.rev_ntm, eps: est.eps_ntm };
    out.base = k => finAt(finTtm(k), 0); out.baseLab = 'vs latest TTM';
  }
  out.head = head; out.sub = sub;
  if (street && Object.values(street).some(finNum)) out.cols.push({ kind: 'street', head, sub: `${sub ? sub + ' · ' : ''}Street estimate`, vals: Object.fromEntries(Object.entries(street).filter(([, v]) => finNum(v)).map(([k, v]) => [k, { lo: v, hi: v }])) });
  if (g && !g.none && g.items && g.items.length) {
    const vals = {};
    for (const it of g.items) {
      const k = finGuideKind(it.p), row = finGuideRow(it.m);
      const lo = finNum(it.lo) ? it.lo : null, hi = finNum(it.hi) ? it.hi : null;
      const unitOk = row && ((row === 'gm' && it.u === '%') || (row === 'revg' && it.u === '%') || (row === 'eps' && (it.u === 'EPS' || it.u === cur)) || (amount[row] && it.u === cur));
      const W = (view !== 't' && k === view && unitOk && !finGuideAdj(it, row) && (lo !== null || hi !== null)) ? finSafe(() => finGuidePer(it, g), null) : null;
      if (!(W && W.per === view && W.mode === 'next')) { out.extras.push(it); continue; }   // only the NEXT period's guide sits in the column
      let L = lo !== null ? lo : hi, H = hi !== null ? hi : lo;
      if (row === 'revg') { const b = out.base('rev'); if (!finNum(b)) { out.extras.push(it); continue; } L = b * (1 + L / 100); H = b * (1 + H / 100); }
      const key = row === 'revg' ? 'rev' : row;
      if (!vals[key]) { vals[key] = { lo: Math.min(L, H), hi: Math.max(L, H), t: it.t, m: it.m }; out.placed.add(it); }
    }
    if (Object.keys(vals).length) out.cols.push({ kind: 'guide', head, sub: `${sub ? sub + ' · ' : ''}Company guidance`, vals });
  }
  return out;
}
/* ═════ Outlook (2026-10-20): every guided item as a table row — the guided value, the comparable actual, both as bars from
   zero, and the change it implies (or, once that period has reported, where the actual landed against the range); last quarter
   against the Street and the next report date as two small cards beside it. Replaces the text strip. ═════ */
function finGuideExtra(it) {                    // only the words that QUALIFY the number ("excluding…", "FX headwind", "north of"); the full text is on hover
  if (!(finNum(it.lo) || finNum(it.hi))) return '';
  const q = /exclud|includ|headwind|tailwind|assum|except|\bex-|gaap|adjusted|constant currency|organic|at least|north of|in excess|more than|above|below|minimum|maximum|up to|\bflat\b|low end|high end|one-time|charge|tariff|\bfx\b|currency|reiterat|raised|lowered|narrow/i;
  return String(it.t || '').split(/;\s*|,\s+(?=[a-z])/i).map(x => x.trim()).filter(x => x && q.test(x)).join('; ');
}
/* which period a guided item is for, on this company's calendar: the NEXT quarter / fiscal year (it may sit in the table's
   guidance column) or the latest one already reported (guidance older than the last release); null = neither (H2, two years out…) */
function finGuideAdj(it, row) {                // adjusted / non-GAAP: a different basis from TradingView's reported lines (revenue and capex rarely differ)
  return row !== 'rev' && row !== 'revg' && row !== 'capex' && /adjusted|non-?gaap|\bcore\b|underlying|normali[sz]ed|pro forma|excluding/i.test(String(it.m || ''));
}
function finGuidePer(it, g) {
  const d = FIN.d, p = String(it.p || ''), kind = finGuideKind(p);
  const stale = !!(g && g.asof && d.rel && (Date.parse(d.rel) - Date.parse(g.asof)) > 3 * 864e5);
  if (kind === 'q') {
    if (!finHasQ() || !d.qe) return null;
    const qNo = x => Number((String(x || '').match(/Q\s*([1-4])/i) || [])[1]);
    const mon = (p.toLowerCase().match(/\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b/) || [])[1];
    const mo = mon ? 'janfebmaraprmayjunjulaugsepoctnovdec'.indexOf(mon) / 3 + 1 : 0;     // "September 2026 quarter"
    const qn = qNo(p), lqm = Number(d.qe.slice(5, 7)), nqm = (lqm + 2) % 12 + 1;
    if (!qn && !mo) return null;
    const hit = (q, m) => (qn ? qn === q : mo === m);
    if (!stale && hit(qNo(finNextQ().f), nqm)) return { per: 'q', mode: 'next' };
    if (stale && hit(qNo(d.qf && d.qf[0]), lqm)) return { per: 'q', mode: 'done' };
    return null;
  }
  if (kind === 'y') {
    const m = p.match(/20(\d\d)/) || p.match(/fy\s*'?(\d\d)\b/i);
    if (!m || !finNum(d.fy) || !d.fye) return null;
    const tv = d.fy + (2000 + Number(m[1]) - Number(d.fye.slice(0, 4)));    // the company's "FY2026" = the year ENDING in 2026
    return tv === d.fy + 1 ? { per: 'y', mode: 'next' } : tv === d.fy ? { per: 'y', mode: 'done' } : null;
  }
  return null;
}
/* the actual the guided item compares with: next period → the same period a year earlier (FY → last FY);
   a period that has since reported (guidance older than the last release) → that period's actual */
function finGuideRef(it, g) {
  const d = FIN.d, Q = d.q || {}, Y = d.y || {}, fq = (d.s && d.s.fq) || {}, fy = (d.s && d.s.fy) || {};
  const tl = String(it.m || '').toLowerCase();
  let row = finGuideRow(it.m);
  if (!row) row = /operating margin/.test(tl) ? 'om' : /total (costs and )?expenses/.test(tl) ? 'opex' : (/operating (income|profit)/.test(tl) && !/margin/.test(tl)) ? 'oi' : null;
  if (!row || finGuideAdj(it, row)) return null;
  const u = String(it.u || ''), pctRow = row === 'gm' || row === 'om' || row === 'revg';
  if ((finNum(it.lo) || finNum(it.hi)) && !(pctRow ? u === '%' : row === 'eps' ? (u === 'EPS' || u === d.cur) : u === d.cur)) return null;
  const W = finGuidePer(it, g);
  if (!W) return null;
  const fyLab = y => (d.fym && d.fym !== 12 ? `FY to ${finFyEnd(y)}` : `FY${String(y).slice(2)}`);
  const per = W.per, mode = W.mode;
  let i, lab, glab;
  if (per === 'q') { if (mode === 'next') { if (!d.ql[3]) return null; i = 3; lab = d.ql[3]; glab = finNextQ().l; } else { i = 0; lab = glab = d.ql[0]; } }
  else { i = 0; lab = fyLab(d.fy); glab = mode === 'next' ? fyLab(d.fy + 1) : lab; }
  const S = (k, j) => (k === 'oi' ? (j === 0 ? (per === 'q' ? fq.oi : fy.oi) : null) : finAt((per === 'q' ? Q : Y)[k], j));
  const val = j => {
    if (row === 'rev' || row === 'revg') return S('rev', j);
    if (row === 'gm') return finMargin(S('gp', j), S('rev', j));
    if (row === 'om') return finMargin(S('oi', j), S('rev', j));
    if (row === 'opex') { const r = S('rev', j), o = S('oi', j); return finNum(r) && finNum(o) ? r - o : null; }
    if (row === 'capex') { const c = S('capex', j); return finNum(c) ? Math.abs(c) : null; }
    return S(row, j);
  };
  const ref = val(i);
  if (!finNum(ref)) return null;
  let lo = finNum(it.lo) ? it.lo : (finNum(it.hi) ? it.hi : null), hi = finNum(it.hi) ? it.hi : lo;
  if (row === 'revg' && lo !== null) {                           // guided growth → the revenue it implies, off the year-ago base
    const base = mode === 'next' ? ref : val(per === 'q' ? 4 : 1);
    if (!finNum(base) || base <= 0) return null;
    lo = base * (1 + lo / 100); hi = base * (1 + hi / 100);
  }
  if (lo !== null && lo > hi) [lo, hi] = [hi, lo];
  return { row, mode, ref, lab, glab, lo, hi, unit: (row === 'gm' || row === 'om') ? 'pct' : row === 'eps' ? 'ps' : 'amt', cost: row === 'capex' || row === 'opex' };
}
function finGuideChip(R) {
  if (!finNum(R.lo)) return '';
  const tone = v => (R.cost || !finNum(v) ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '');
  if (R.mode === 'next') {
    if (R.unit === 'pct') { const a = R.lo - R.ref, b = R.hi - R.ref; return `<span class="fo-chip ${tone(a + b)}">${finPp(a)}${b - a > 0.05 ? ` to ${finPp(b)}` : ''} vs ${esc(R.lab)}</span>`; }
    const a = finG(R.lo, R.ref), b = finG(R.hi, R.ref);
    if (!finNum(a)) return '';
    const f = v => finPct(v, Math.abs(v) < 10 ? 1 : 0, true);
    return `<span class="fo-chip ${tone(a + b)}">${f(a)}${Math.abs(b - a) > 0.4 ? ` to ${f(b)}` : ''} vs ${esc(R.lab)}</span>`;
  }
  const tol = R.unit === 'pct' ? 0.05 : Math.abs(R.hi) * 0.002;
  const pos = R.ref > R.hi + tol ? 1 : R.ref < R.lo - tol ? -1 : 0;
  return `<span class="fo-chip ${tone(pos)}">actual ${pos > 0 ? 'above' : pos < 0 ? 'below' : 'within'} the range</span>`;
}
function finGuideBars(R) {                     // actual vs guided, bars from zero on the row's own scale; the numbers sit in the cells beside
  const vals = [R.ref, R.lo, R.hi].filter(finNum);
  if (vals.some(v => v < 0)) return '';
  const mx = Math.max(...vals) || 1, w = v => Math.max(0.8, v / mx * 100).toFixed(1);
  const act = `<span class="t" title="${esc(R.lab)} actual"><i class="act" style="width:${w(R.ref)}%"></i></span>`;
  const gd = !finNum(R.lo) ? '' : `<span class="t" title="${esc(R.glab)} ${R.row === 'revg' ? 'implied' : 'guided'}"><i class="gd" style="width:${w(R.lo)}%"></i>${R.hi > R.lo ? `<i class="rg" style="left:${w(R.lo)}%;width:${((R.hi - R.lo) / mx * 100).toFixed(1)}%"></i>` : ''}</span>`;
  return `<div class="fo-bars">${R.mode === 'done' ? gd + act : act + gd}</div>`;
}
/* the share price around the last report (2026-10-23, owner): from the last close BEFORE the report day to the first
   close AFTER it — a two-session window, so it holds whether the company reported before the open or after the close
   (the scanner does not say which) — and on to the 5th session after the report day. Peers = median of the Competitor
   Analysis peer set over the same days, so a market-wide move is not read as a verdict on the quarter. Closes: the
   page's 126-session spark series (cvSpark); a report older than that window shows nothing. */
function finReaction() {
  const d = FIN.d, S = FIN.S, sp = typeof cvSpark === 'function' ? cvSpark() : null;
  if (!d || !d.rel || !S || !sp || !Array.isArray(sp.dates) || !sp.series) return null;
  const D = sp.dates, me = sp.series[S.symbol];
  if (!Array.isArray(me)) return null;
  let b = -1;
  for (let i = 0; i < D.length && D[i] < d.rel; i++) b = i;
  const a = D.findIndex(x => x > d.rel);
  if (b < 0 || a < 0) return null;
  const w = Math.min(a + 4, D.length - 1);
  const ret = (s, i, j) => (Array.isArray(s) && finNum(s[i]) && finNum(s[j]) && s[i] > 0 ? (s[j] / s[i] - 1) * 100 : null);
  const ps = (FIN.P && FIN.P.rows ? FIN.P.rows : []).filter(r => r && r.symbol !== S.symbol).map(r => sp.series[r.symbol]).filter(Array.isArray);
  const med = (i, j) => {
    const v = ps.map(s => ret(s, i, j)).filter(finNum).sort((x, y) => x - y), k = v.length;
    return k >= 2 ? (k % 2 ? v[(k - 1) / 2] : (v[k / 2 - 1] + v[k / 2]) / 2) : null;
  };
  return { d1: ret(me, b, a), p1: med(b, a), wk: ret(me, b, w), pw: med(b, w), n: w - a + 1, base: D[b], a: D[a], we: D[w], np: ps.length };
}
function finReactionRows() {
  const R = finReaction();
  if (!R || !finNum(R.d1)) return '';
  const row = (lab, v, pv, tip) => {
    if (!finNum(v)) return '';
    const x = finNum(pv) ? v - pv : null;
    return `<div class="fo-sr" title="${esc(tip)}"><span class="l">${lab}</span><b class="${finCls(v)}">${finPct(v, 1, true)}</b>`
      + `<span class="e">${finNum(pv) ? `peers ${finPct(pv, 1, true)}` : ''}</span>`
      + (finNum(x) ? `<span class="fo-chip ${finCls(x)}">${x < 0 ? '−' : '+'}${fmtNum(Math.abs(x), 1)} pts</span>` : '<span></span>') + '</div>';
  };
  const peerTip = R.np >= 2 ? ` Peers: median of ${R.np} companies in the peer set over the same days; the chip is the gap to them.` : '';
  const wkLab = R.n >= 5 ? '1 week' : `${R.n} days`;
  return `<div class="fo-rxh">Share price after the ${finDate(FIN.d.rel)} report</div>`
    + row('Reaction', R.d1, R.p1, `Close ${finDate(R.base)} (last before the report) → close ${finDate(R.a)} (first after it). Two sessions, so it covers a release before the open or after the close.${peerTip}`)
    + (R.we > R.a ? row(wkLab, R.wk, R.pw, `Close ${finDate(R.base)} → close ${finDate(R.we)}, ${R.n} sessions after the report${R.n < 5 ? ' (so far)' : ''}: did the reaction hold, fade or extend?${peerTip}`) : '');
}
/* last quarter against the Street: revenue and EPS, actual vs estimate, beat / miss (Summary card + Guidance view) */
function finStreetRows() {
  const d = FIN.d, est = d.est || {}, Q = d.q || {}, fx = finFx(), ccy = finCcy();
  if (!finHasQ() || !(finNum(est.rev_lq) || finNum(est.eps_lq))) return '';
  const money = v => (finNum(v) ? finMoney(v * fx, ccy) : '—'), ps = v => (finNum(v) ? finPs(v * fx, ccy) : '—');
  const line = (name, a, e, s, fmt) => {
    if (!finNum(e)) return '';
    const gg = finNum(s) ? s : finG(a, e), aS = finNum(s) ? e + Math.abs(e) * s / 100 : a;   // TradingView's surprise is on the Street's basis (often adjusted EPS)
    const off = finNum(a) && finNum(aS) && Math.abs(aS - a) > Math.abs(a) * 0.01;
    return `<div class="fo-sr"><span class="l">${name}</span><b${off ? ` title="Street basis (e.g. adjusted); reported ${esc(fmt(a))}"` : ''}>${fmt(aS)}${off ? '<sup>*</sup>' : ''}</b><span class="e">vs ${fmt(e)}</span>${finNum(gg) ? `<span class="fo-chip ${finCls(gg)}">${finPct(gg, 1, true)} ${gg > 0 ? 'beat' : gg < 0 ? 'miss' : 'in line'}</span>` : '<span></span>'}</div>`;
  };
  return line('Revenue', finAt(Q.rev, 0), est.rev_lq, est.rev_surp, money) + line('EPS', finAt(Q.eps, 0), est.eps_lq, est.eps_surp, ps);
}
/* one entry per guided item: the guided value as html, the comparable actual (R) and its formatter */
function finGuideData(P) {
  const d = FIN.d, g = P.g, fx = finFx(), ccy = finCcy();
  const money = v => (finNum(v) ? finMoney(v * fx, ccy) : '—'), ps = v => (finNum(v) ? finPs(v * fx, ccy) : '—');
  const items = g && !g.none && g.items ? g.items : [];
  return items.map(it => {
    const R = finSafe(() => finGuideRef(it, g), null), num = finNum(it.lo) || finNum(it.hi);
    const lo = finNum(it.lo) ? it.lo : it.hi, hi = finNum(it.hi) ? it.hi : lo;
    const fmt = R ? (R.unit === 'pct' ? (v => finPct(v, Number.isInteger(lo) && Number.isInteger(hi) && v === Math.round(v) ? 0 : 1)) : R.unit === 'ps' ? ps : money) : null;
    let v;
    if (!num) v = `<span class="txt">${esc(it.t || '—')}</span>`;
    else if (R && R.row !== 'revg') v = R.hi > R.lo ? `${fmt(R.lo)}–${fmt(R.hi)}` : fmt(R.lo);
    else if (it.u === d.cur) v = hi > lo ? `${money(lo)}–${money(hi)}` : money(lo);
    else if (it.u === 'EPS') v = hi > lo ? `${ps(lo)}–${ps(hi)}` : ps(lo);
    else v = finGuideRangeHtml(it) || esc(it.t || '—');
    if (R && R.row === 'revg' && finNum(R.lo)) v += `<span class="sm">≈ ${R.hi > R.lo ? `${money(R.lo)}–${money(R.hi)}` : money(R.lo)} revenue</span>`;
    return { it, R, fmt, v, extra: finGuideExtra(it), placed: !!(P.placed && P.placed.has(it)) };
  });
}
/* where the guidance comes from, or that there is none */
function finGuideMeta(P) {
  const d = FIN.d, g = P.g, items = g && !g.none && g.items ? g.items : [];
  const stale = !!(g && g.asof && d.rel && (Date.parse(d.rel) - Date.parse(g.asof)) > 3 * 864e5);
  const src = g && g.src ? ` · <a href="${esc(g.src)}" target="_blank" rel="noopener">source ↗</a>` : '';
  if (items.length) return `company guidance from the ${esc(g.kind || 'statement')} of ${finDate(g.asof)}${g.period ? ` (after ${esc(g.period)})` : ''}${src}<span class="fin-pill conf-${esc(g.conf || 'm')}">${g.conf === 'h' ? 'read on the official page' : g.conf === 'l' ? 'verify — thin' : 'secondary report'}</span>${stale ? `<span class="fin-pill conf-l">issued before the ${finDate(d.rel)} report</span>` : ''}`;
  if (g && g.none) return `the company gives no guidance${g.note ? ` (${esc(g.note)})` : ''}${g.asof ? `; checked against the ${esc(g.kind || 'release')} of ${finDate(g.asof)}` : ''}${src}`;
  return `no company guidance on file for ${esc(dispSym(FIN.S.symbol))} yet — the charts’ amber slot carries the Street estimate only`;
}
/* the Guidance view: one row per guided item (what was guided · the comparable actual · both as bars · the change it
   implies), last quarter against the Street and the next report as two small cards beside it */
function finOutlookHtml(P) {
  const d = FIN.d, g = P.g, side = [];
  const street = finStreetRows();
  if (street) side.push(`<div class="fo-card"><div class="fo-k"><span>Last quarter vs the Street</span><span class="fo-per">${esc(d.ql[0])}${d.qf && d.qf[0] ? ` · ${esc(d.qf[0])}` : ''}</span></div>${street}<div class="fo-rx">${finSafe(finReactionRows, '')}</div></div>`);
  else if (d.rel) side.push(`<div class="fo-card fo-rxcard"><div class="fo-k"><span>Last report</span><span class="fo-per">${finDate(d.rel)}</span></div><div class="fo-rx">${finSafe(finReactionRows, '')}</div></div>`);
  if (d.nxt) {
    const t0 = new Date(); t0.setHours(0, 0, 0, 0);
    const days = Math.round((new Date(d.nxt + 'T00:00:00') - t0) / 864e5);
    const when = days > 1 ? `in ${days} days` : days === 1 ? 'tomorrow' : days === 0 ? 'today' : 'date passed — figures not in yet';
    side.push(`<div class="fo-card"><div class="fo-k"><span>Next report</span><span class="fo-per">${d.nxt_t === 11 || d.nxt_t === 13 ? 'confirmed' : 'projected date'}</span></div><div class="fo-v">${finDate(d.nxt)} <span class="fo-when">${when}</span></div>${d.rel ? `<div class="fo-t">last reported ${finDate(d.rel)}</div>` : ''}</div>`);
  }
  const rows = finGuideData(P).map(r => {
    const onC = r.placed ? '<span class="fo-on" title="Also drawn as the amber range on the Summary charts">on the Summary chart</span>' : '';
    return `<tr><td class="m"><b>${esc(r.it.m)}</b>${r.it.p ? `<span class="fo-per">${esc(r.it.p)}</span>` : ''}${onC}</td>`
      + `<td class="v"${r.it.t ? ` title="${esc(r.it.t)}"` : ''}>${r.v}${r.extra ? `<span class="sm">${esc(r.extra)}</span>` : ''}</td>`
      + `<td class="a">${r.R ? `${r.fmt(r.R.ref)}<span class="sm">${esc(r.R.lab)} actual</span>` : '<span class="dash">—</span>'}</td>`
      + `<td class="b">${r.R ? finGuideBars(r.R) : ''}</td>`
      + `<td class="c">${r.R ? finGuideChip(r.R) : ''}</td></tr>`;
  });
  const head = `<h4>Outlook <span class="muted">— ${finGuideMeta(P)}</span></h4>`;
  const items = g && !g.none && g.items ? g.items : [];
  const note = items.length && g.note ? `<p class="fo-note"><b>Note</b> ${esc(g.note)}</p>` : '';
  if (!rows.length) return `<section class="fin-ol">${head}${side.length ? `<div class="fo-side only">${side.join('')}</div>` : ''}${note}</section>`;
  const tbl = `<div class="fo-tw"><table class="fo-tbl"><tr><th>Guided item</th><th>Guided</th><th>Comparable actual</th><th class="b"><i class="k act"></i>actual <i class="k gd"></i>guided</th><th>What it implies</th></tr>${rows.join('')}</table></div>`;
  return `<section class="fin-ol">${head}<div class="fo-lay">${side.length ? `<div class="fo-side">${side.join('')}</div>` : ''}<div class="fo-main">${tbl}${note}</div></div></section>`;
}
/* a waterfall in % of the base: rows = [{name, v, kind:'tot'|'step'|'end', tip}]; a step's v > 0 is a cost (bar drops), v < 0 a gain.
   Pure HTML/CSS (no viewBox) so the text stays native-size at any panel width; the dashed link carries the running level to the next bar. */
function finWaterfallHtml(rows, base, money, cap) {
  if (!finNum(base) || base <= 0 || !rows || rows.length < 3) return '';
  const pc = v => v / base * 100;
  let lvl = 0, lo = 0, hi = 0; const cols = [];
  for (const r of rows) {
    if (!finNum(r.v)) continue;
    const a = r.kind === 'step' ? lvl : 0, b = r.kind === 'step' ? lvl - r.v : r.v;
    lvl = b; cols.push({ ...r, a: pc(a), b: pc(b), end: pc(lvl) });
    lo = Math.min(lo, pc(a), pc(b)); hi = Math.max(hi, pc(a), pc(b));
  }
  if (cols.length < 3) return '';
  const span = (hi - lo) || 1, pos = p => (p - lo) / span * 100;
  const zero = lo < 0 ? `<i class="zero" style="--z:${pos(0).toFixed(1)}%"></i>` : '';   /* --a/--h/--e/--z: the CSS maps them to bottom/height (columns) or left/width (rows on narrow screens) */
  const body = cols.map((c, i) => {
    const bot = pos(Math.min(c.a, c.b)), h = Math.max(0.8, pos(Math.max(c.a, c.b)) - bot);
    const share = c.kind === 'step' ? pc(c.v) : c.b, neg = c.v < 0;
    const cls = c.kind === 'step' ? (neg ? 'gain' : 'out') : c.kind === 'end' ? (neg ? 'neg' : 'end') : 'tot';
    const sign = c.kind === 'step' ? (neg ? '+' : '−') : (neg ? '−' : '');
    const lnk = i < cols.length - 1 ? `<i class="lnk" style="--e:${pos(c.end).toFixed(1)}%"></i>` : '';
    const shTxt = finPct(Math.abs(share), Math.abs(share) < 1 ? 1 : 0);   /* a tiny step still shows its size (+0.2%), never "+0%" */
    const tip = `${c.name}: ${sign}${money(Math.abs(c.v))} = ${sign}${shTxt} of revenue${c.tip && c.tip !== c.name ? ` (${c.tip})` : ''}`;
    return `<div class="col ${cls}" title="${esc(tip)}"><span class="v"><b>${sign}${shTxt}</b><em>${sign}${money(Math.abs(c.v))}</em></span><span class="plot">${zero}<i class="bar" style="--a:${bot.toFixed(1)}%;--h:${h.toFixed(1)}%"></i>${lnk}</span><span class="n">${esc(c.name)}</span></div>`;
  }).join('');
  return `<div class="fin-wf" style="--n:${cols.length}">${body}</div>${cap ? `<div class="fin-wf-cap">${cap}</div>` : ''}`;
}
function finLatestHtml() {
  const d = FIN.d, book = finIsBook(), fx = finFx(), ccy = finCcy(), fq = (d.s && d.s.fq) || {}, fy = (d.s && d.s.fy) || {}, tt = (d.s && d.s.ttm) || {};
  const Q = d.q || {}, Y = d.y || {}, hasQ = finHasQ();
  const q = k => finFirst(finAt(Q[k], 0), fq[k]), y = k => finFirst(finAt(Y[k], 0), fy[k]);
  const qLab = hasQ ? `${d.ql[0]}${d.qf && d.qf[0] ? ` · ${d.qf[0]}` : ''}` : (d.qe ? `${FIN_MON[Number(d.qe.slice(5, 7))]}-${d.qe.slice(2, 4)}` : 'latest period'), yLab = finNum(d.fy) ? `FY${String(d.fy).slice(2)}${finFyEnd(d.fy) ? ` · ${finFyEnd(d.fy)}` : ''}` : 'last fiscal year';
  const money = v => (finNum(v) ? finMoney(v * fx, ccy) : '—'), ps = v => (finNum(v) ? finPs(v * fx, ccy) : '—'), pct = v => finPct(v, 1);
  const pctOf = (v, base) => (finNum(v) && finNum(base) && base > 0 ? v / base * 100 : null);
  const sym100 = finSymOf(ccy) || '';
  /* ── income statement: the read sentence and the share-of-revenue waterfall ── */
  const qr = q('rev'), yr = y('rev');
  const fun = (rows) => `<div class="fin-funnel">${rows.filter(r => finNum(r[1])).map(([name, v, base, cls]) => { const sh = pctOf(v, base); return `<div class="row ${cls || ''}"><span class="n">${esc(name)}</span><span class="b"><i style="width:${(finNum(sh) ? Math.max(0, Math.min(100, sh)) : 0).toFixed(1)}%"></i></span><span class="v">${money(v)}${finNum(sh) ? `<em>${finPct(sh, 0)}</em>` : ''}</span></div>`; }).join('')}</div>`;
  const incRead = () => {
    if (!finNum(qr) || qr <= 0) return '';
    const gm = pctOf(q('gp'), qr), om = pctOf(fq.oi, qr), nm = pctOf(q('ni'), qr), rd = pctOf(Math.abs(fq.rd ?? NaN), qr);
    const parts = [];
    if (finNum(gm) && !book) parts.push(`<b>${finPct(gm, 0)}</b> is gross profit`);
    if (finNum(om)) parts.push(`<b>${finPct(om, 0)}</b> operating income`);
    if (finNum(nm)) parts.push(`<b>${finPct(nm, 0)}</b> net income`);
    if (!parts.length) return '';
    return `<p class="read">Of every ${esc(sym100)}100 of revenue in ${esc(d.ql && d.ql[0] ? d.ql[0] : 'the latest quarter')}, ${parts.join(', ')}${finNum(rd) && rd > 0 ? `; R&D takes ${finPct(rd, 0)}` : ''}.${finNum(nm) && finNum(pctOf(finAt(Q.ni, 4), finAt(Q.rev, 4))) ? ` A year earlier the bottom line kept ${finPct(pctOf(finAt(Q.ni, 4), finAt(Q.rev, 4)), 0)}.` : ''}</p>`;
  };
  /* one income chain per column; the waterfall draws the quarter's, the bridge table both. TradingView serves no
     cost-of-sales / interest / tax lines, so each cost step is the gap between two reported profit lines. */
  const IV = [
    { rev: qr, gp: book ? null : q('gp'), eb: book ? null : q('ebitda'), oi: fq.oi, ni: q('ni'), rd: finNum(fq.rd) ? Math.abs(fq.rd) : null },
    { rev: yr, gp: book ? null : y('gp'), eb: book ? null : y('ebitda'), oi: fy.oi, ni: y('ni'), rd: finNum(fy.rd) ? Math.abs(fy.rd) : null },
  ];
  /* 2026-10-26: EBITDA is a memo row under operating income, never a step. Depreciation sits in cost of revenue for some
     companies (miners, cloud, utilities, railroads) and in running costs for others, so gross profit → EBITDA → operating
     income mislabelled the costs (MSFT's quarter showed "Selling, admin & other (net gain)"). Every step is now a reported
     line or the gap between two reported lines, which holds wherever depreciation sits. */
  const anchors = [['rev', 'Revenue']];
  if (IV.some(c => finNum(c.gp))) anchors.push(['gp', 'Gross profit']);
  if (IV.some(c => finNum(c.oi))) anchors.push(['oi', 'Operating income']);
  anchors.push(['ni', 'Net income']);
  const GAIN = 'Other operating income (net)', GAIN_TIP = 'operating income is above what gross profit less the reported costs leaves: other operating income (gains on sales, grants and the like) outweighs these costs';
  const daIn = IV.map(c => (finNum(c.eb) && finNum(c.gp) && c.eb > c.gp ? c.eb - c.gp : null));   // depreciation that must sit in cost of revenue
  const daNote = [qLab, yLab].map((l, j) => (finNum(daIn[j]) ? `${l}: at least ${money(daIn[j])}` : '')).filter(Boolean).join(' · ');
  const STEP = { 'rev>gp': ['Cost of revenue', `revenue − gross profit: the cost of making what was sold${daNote ? `. Includes depreciation (EBITDA is above gross profit, so it must be booked here): ${daNote}` : ''}`],
    'gp>oi': ['Operating expenses', 'gross profit − operating income: R&D, selling, admin and other running costs, including any depreciation booked there'],
    'oi>ni': ['Interest, tax & other', 'operating income − net income: interest paid and earned, income tax, one-off items, minority interests'],
    'rev>oi': [book ? 'Operating costs & provisions' : 'Operating costs', 'revenue − operating income'],
    'gp>ni': ['Operating costs, interest & tax', 'gross profit − net income'], 'rev>ni': ['All costs', 'revenue − net income'] };
  /* rows: {name, tip, kind 'top'|'step'|'sub'|'end'|'memo', v: [quarter, year]} — a step is signed (− = cost, + = gain) */
  const incRows = [{ name: 'Revenue', tip: 'Total revenue', kind: 'top', key: 'rev', v: IV.map(c => c.rev) }];
  const gap = (a, b) => IV.map(c => (finNum(c[a]) && finNum(c[b]) ? c[b] - c[a] : null));
  const allGain = A => A.some(finNum) && A.every(v => !finNum(v) || v > 0);   // the table names a step a gain only when it adds in every column
  for (let i = 1; i < anchors.length; i++) {
    const [pk] = anchors[i - 1], [nk, nn] = anchors[i], key = `${pk}>${nk}`, [sn, st] = STEP[key] || ['Costs', ''];
    if (key === 'gp>oi' && IV.some(c => finNum(c.rd) && c.rd > 0)) {
      incRows.push({ name: 'R&D expense', tip: 'research & development (reported)', kind: 'step', v: IV.map(c => (finNum(c.rd) && finNum(c[pk]) && finNum(c[nk]) ? -c.rd : null)) });
      const left = IV.map(c => (finNum(c[pk]) && finNum(c[nk]) ? c[nk] - c[pk] + (finNum(c.rd) ? c.rd : 0) : null));
      incRows.push({ name: allGain(left) ? GAIN : 'Selling, admin & other', gain: GAIN, kind: 'step', v: left,
        tip: allGain(left) ? GAIN_TIP : 'gross profit − R&D − operating income: selling, admin and other operating items, including any depreciation booked there' });
    } else {
      const g = gap(pk, nk), opGain = key === 'gp>oi' && allGain(g);
      incRows.push({ name: opGain ? GAIN : sn, gain: key === 'gp>oi' ? GAIN : null, tip: opGain ? GAIN_TIP : st, kind: 'step', v: g });
    }
    incRows.push({ name: nn, tip: nn, kind: i === anchors.length - 1 ? 'end' : 'sub', key: nk, v: IV.map(c => c[nk]) });
    if (nk === 'oi') {                         // EBITDA for reference (bad data with EBITDA < operating income: left out); the waterfall carries it in its caption
      const ebv = IV.map(c => (finNum(c.eb) && (!finNum(c.oi) || c.eb >= c.oi) ? c.eb : null));
      if (ebv.some(finNum)) incRows.push({ name: 'EBITDA (for reference)', key: 'eb', kind: 'memo', v: ebv,
        tip: 'operating income + depreciation & amortisation. Shown for reference, not as a step: companies book depreciation inside cost of revenue or inside running costs, so it has no single place in the chain' });
    }
  }
  const wfRows = () => {                                             // the quarter's chain as waterfall rows (costs positive, gains negative)
    if (!finNum(qr) || qr <= 0 || !finNum(IV[0].ni)) return [];
    const out = [], tiny = qr * 5e-4;
    incRows.forEach(r => {
      const v = r.v[0];
      if (!finNum(v) || r.kind === 'memo') return;
      if (r.kind === 'step') { if (Math.abs(v) > tiny) out.push({ name: v > 0 ? (r.gain || `${r.name} (net gain)`) : r.name, v: -v, kind: 'step', tip: v > 0 && r.gain ? GAIN_TIP : r.tip }); }
      else out.push({ name: r.name, v, kind: r.kind === 'end' ? 'end' : 'tot', tip: r.tip });
    });
    return out;
  };
  const eb0 = IV[0].eb, oi0 = IV[0].oi;                               // EBITDA for reference, one line above the caption
  const ebMemo = finNum(eb0) && finNum(qr) && qr > 0 && (!finNum(oi0) || eb0 >= oi0)
    ? `<span class="fin-wf-memo" title="${esc('Operating income + depreciation & amortisation. Shown for reference, not as a bar: companies book depreciation inside cost of revenue or inside running costs, so it has no single place in the chain')}">EBITDA (for reference) <b>${money(eb0)}</b> = ${finPct(eb0 / qr * 100, 0)} of revenue${finNum(oi0) ? ` · operating income + ${money(eb0 - oi0)} depreciation &amp; amortisation` : ''}</span>` : '';
  const incGfx = finWaterfallHtml(wfRows(), qr, money, `${ebMemo}Share of ${esc(qLab)} revenue, read left to right · hover a bar for its formula${finMore('fin-wf', 'How the steps are built', `<p>Revenue less the cost of making what was sold = <b>gross profit</b>; less R&amp;D (where the company reports it) and selling, admin and other running costs = <b>operating income</b>; less interest, tax and other items = <b>net income</b>. A green bar between gross profit and operating income means other operating income (gains on sales and the like) outweighed those costs.</p><p><b>EBITDA</b> (operating income + depreciation &amp; amortisation) is shown for reference, not as a bar: miners, cloud companies, utilities and railroads book most depreciation inside cost of revenue, others inside running costs, so it has no single place in the chain.</p><p>TradingView reports R&amp;D and the profit lines but not the other costs, so each other cost bar is the gap between two of them.</p>`)}`);
  /* ── balance sheet: how the assets are funded ── */
  const ta = q('ta'), ca = fq.ca, cash = finFirst(fq.cash, fq.cashe), cl = fq.cl, debt = q('debt'), ltd = fq.ltd, tl = fq.tl, eq = fq.eq;
  const stack = (segs, base) => { const ok = segs.filter(x => finNum(x[1]) && x[1] > 0); if (!ok.length || !finNum(base) || base <= 0) return ''; return `<div class="fin-stack">${ok.map(([name, v, c]) => `<i class="${c}" style="width:${Math.min(100, v / base * 100).toFixed(1)}%" title="${esc(name)} ${money(v)} · ${finPct(v / base * 100, 0)}"></i>`).join('')}</div><div class="fin-stack-leg">${ok.map(([name, v, c]) => `<span><i class="${c}"></i>${esc(name)} <b>${finPct(v / base * 100, 0)}</b></span>`).join('')}</div>`; };
  let bsGfx = '', bsRead = '';
  if (finNum(ta) && ta > 0) {
    const otherCur = (finNum(ca) && finNum(cash)) ? Math.max(0, ca - cash) : null, nonCur = finNum(ca) ? Math.max(0, ta - ca) : null;
    const otherLiab = (finNum(tl) && finNum(cl) && finNum(ltd)) ? Math.max(0, tl - cl - ltd) : (finNum(tl) && finNum(cl) ? Math.max(0, tl - cl) : null);
    bsGfx = `<div class="fin-stackrow"><span class="n">Assets</span><div class="sb">${stack([['Cash & investments', cash, 'c1'], ['Other current assets', otherCur, 'c2'], ['Long-term assets', nonCur, 'c3']], ta)}</div></div>`
      + `<div class="fin-stackrow"><span class="n">Funded by</span><div class="sb">${stack([['Current liabilities', cl, 'c4'], ['Long-term debt', ltd, 'c5'], ['Other liabilities', otherLiab, 'c6'], ['Shareholders’ equity', eq, 'c7']], ta)}</div></div>`;
    const bits = [];
    if (finNum(eq)) bits.push(`equity funds <b>${finPct(eq / ta * 100, 0)}</b> of the assets`);
    if (finNum(cash) && finNum(debt)) bits.push(`debt ${money(debt)} − cash ${money(cash)} = ${debt - cash <= 0 ? 'net cash' : 'net debt'} <b>${money(Math.abs(debt - cash))}</b>`);
    if (finNum(fq.cr)) bits.push(`current ratio <b>${finX(fq.cr, 2)}</b>${fq.cr < 1 ? ' (short-term obligations exceed short-term assets)' : ''}`);
    if (finNum(fq.roe)) bits.push(`return on equity <b>${finPct(fq.roe, 1)}</b>`);
    if (bits.length) bsRead = `<p class="read">At ${esc(d.ql && d.ql[0] ? d.ql[0] : 'the latest quarter-end')}: ${bits.join('; ')}.</p>`;
  }
  /* ── cash flow: where the operating cash went ── */
  const useQ = finNum(fq.ocf), ocf = useQ ? fq.ocf : fy.ocf, cfLab = useQ ? (d.ql && d.ql[0] ? d.ql[0] : 'the latest quarter') : (finNum(d.fy) ? `FY${String(d.fy).slice(2)}` : 'the last fiscal year');
  const cCapex = useQ ? finFirst(finAt(Q.capex, 0), fq.capex) : finFirst(finAt(Y.capex, 0), fy.capex), cFcf = useQ ? q('fcf') : y('fcf'), cDiv = useQ ? fq.div : fy.div;
  const capexAbs = finNum(cCapex) ? Math.abs(cCapex) : null, divAbs = finNum(cDiv) ? Math.abs(cDiv) : null;
  let cfGfx = '', cfRead = '';
  if (finNum(ocf) && ocf > 0) {
    cfGfx = fun([['Operating cash flow', ocf, ocf], ['Capex', capexAbs, ocf, 'out'], ['Free cash flow', cFcf, ocf, 'tot'], ['Dividends paid', divAbs, ocf, 'out']]);
    const bits = [`operating cash flow <b>${money(ocf)}</b> in ${esc(cfLab)}`];
    if (finNum(capexAbs)) bits.push(`capex took <b>${finPct(capexAbs / ocf * 100, 0)}</b> of it`);
    if (finNum(cFcf)) bits.push(`leaving free cash flow <b>${money(cFcf)}</b>${cFcf < 0 ? ' (cash burn)' : ''}`);
    if (finNum(divAbs) && divAbs > 0) bits.push(`dividends <b>${money(divAbs)}</b>${finNum(cFcf) && cFcf > 0 ? ` = ${finPct(divAbs / cFcf * 100, 0)} of free cash flow` : ''}`);
    if (finNum(tt.bb) && tt.bb !== 0) bits.push(`${tt.bb < 0 ? 'net buybacks' : 'net share issuance'} <b>${money(Math.abs(tt.bb))}</b> over the last 12 months`);
    cfRead = `<p class="read">${bits.join('; ')}.</p>`;
  }

  /* ═════ the three statements as arithmetic (owner, 2026-10-20: "how did net debt come in, what does the % mean, what was
     added or subtracted?"). Every row is a reported line or the gap between two of them: steps carry their sign (+ / −),
     results an "=", so each block adds up on screen. Two columns (latest quarter · latest fiscal year), each with the
     amount, its share of the statement's base (named in the header) and the change on a year earlier. ═════ */
  const sub2 = (A, B) => [0, 1].map(j => (finNum(A[j]) && finNum(B[j]) ? A[j] - B[j] : null));
  const neg = A => A.map(v => (finNum(v) ? -Math.abs(v) : null));
  const yoy2 = k => [finG(finAt(Q[k], 0), finAt(Q[k], 4)), finG(finAt(Y[k], 0), finAt(Y[k], 1))];
  const chip = (g, plain) => {
    if (!finNum(g)) return '';
    const big = Math.abs(g) >= 300, txt = big ? `${fmtNum(1 + g / 100, 1)}×` : finPct(g, 0, true);
    return `<span class="yoy ${plain ? '' : g > 0 ? 'pos' : g < 0 ? 'neg' : ''}" title="${finPct(g, 0, true)} on a year earlier${big ? ` = ${fmtNum(1 + g / 100, 1)} times the year-ago figure` : ''}">${txt}</span>`;
  };
  const bridge = (base, rows) => {
    rows = rows.filter(r => r.sec || r.v.some(finNum));
    if (!rows.some(r => !r.sec)) return '';
    const head = `<thead>${[3, 2, 1].map(k => `<tr class="bh1 w${k}"><th colspan="2"></th>${[qLab, yLab].map(c => `<th colspan="${k}">${esc(c)}</th>`).join('')}</tr>`).join('')}`   // one period-header row per layout: the narrow card hides the vs-a-year-ago, then the % column
      + `<tr class="bh2"><th colspan="2"></th>${[0, 1].map(() => `<th>amount</th><th class="p">${esc(base.lab)}</th><th class="c">vs a year ago</th>`).join('')}</tr></thead>`;
    let has = false;                                                   // a block's first figure is a starting value, never an "="
    const body = rows.map(r => {
      if (r.sec) { has = false; return `<tr class="sec"><td colspan="8">${esc(r.sec)}</td></tr>`; }
      if (!has && (r.kind === 'sub' || r.kind === 'end' || r.kind === 'step')) r = { ...r, kind: 'top', op: r.op === '÷' ? r.op : '' };
      has = true;
      const cells = [0, 1].map(j => {
        const v = r.v[j];
        if (!finNum(v)) return '<td class="a dash">—</td><td class="p"></td><td class="c"></td>';
        const signed = r.kind === 'step', f = r.fmt || money, txt = signed && v > 0 ? '+' + f(v) : f(v);
        const b = base.v[j], sh = r.share === false || !finNum(b) || b <= 0 ? null : v / b * 100;
        const tag = r.tag ? r.tag(v) : '';
        return `<td class="a${!signed && v < 0 && r.redNeg !== false ? ' neg' : ''}">${txt}${tag ? `<span class="tag">${tag}</span>` : ''}</td>`
          + `<td class="p">${finNum(sh) ? finPct(sh, Math.abs(sh) < 1 && sh !== 0 ? 1 : 0, signed) : ''}</td><td class="c">${r.g ? chip(r.g[j], r.plainChip) : ''}</td>`;
      }).join('');
      const op = r.op || (r.kind === 'sub' || r.kind === 'end' ? '=' : '');
      return `<tr class="k-${r.kind || 'line'}"><td class="op">${op}</td><td class="n" title="${esc([r.name, r.f, r.tip].filter(Boolean).join(' — '))}">${esc(r.name)}${r.f ? `<span class="f">${esc(r.f)}</span>` : ''}</td>${cells}</tr>`;   // one line; the whole label, formula and meaning on hover
    }).join('');
    return `<table class="fin-br">${head}<tbody>${body}</tbody></table>`;
  };
  /* income: revenue → … → net income → EPS */
  const histG = { rev: yoy2('rev'), gp: yoy2('gp'), eb: yoy2('ebitda'), ni: yoy2('ni') };
  const incB = incRows.map(r => ({ ...r, g: r.key && histG[r.key] }));
  const shQ = finNum(fq.shd) ? fq.shd : null, shY = (finNum(y('ni')) && finNum(y('eps')) && y('eps') > 0 && y('ni') > 0) ? y('ni') / y('eps') : null;
  if (finNum(q('eps')) || finNum(y('eps'))) {
    incB.push({ op: '÷', name: 'Diluted shares', tip: 'weighted diluted share count (the fiscal-year figure is net income ÷ EPS)', kind: 'line', share: false, fmt: v => finMoney(v, ''), v: [shQ, shY] });
    incB.push({ name: 'EPS (diluted)', tip: `net income ÷ diluted shares${finNum(fq.epsb) ? ` · basic EPS ${ps(fq.epsb)} for the quarter` : ''}`, kind: 'end', share: false, fmt: ps, v: [q('eps'), y('eps')], g: yoy2('eps') });
  }
  const incTbl = bridge({ lab: '% of revenue', v: [qr, yr] }, incB);
  /* balance sheet: what it owns = how it is funded; debt − cash = net debt; ratios with their formula */
  const B = [
    { cash: finFirst(fq.cash, fq.cashe), ca: fq.ca, ta: q('ta'), gw: fq.gw, cl: fq.cl, tl: fq.tl, eq: fq.eq, std: fq.std, ltd: fq.ltd, debt: q('debt') },
    { cash: fy.cash, ca: fy.ca, ta: y('ta'), gw: null, cl: fy.cl, tl: fy.tl, eq: fy.eq, std: fy.std, ltd: fy.ltd, debt: y('debt') },
  ];
  const b = k => B.map(c => (finNum(c[k]) ? c[k] : null));
  const minority = sub2(sub2(b('ta'), b('tl')), b('eq')), showMin = [0, 1].some(j => finNum(minority[j]) && finNum(B[j].ta) && Math.abs(minority[j]) > 0.005 * B[j].ta);
  const leases = sub2(sub2(b('debt'), b('std')), b('ltd')), showLease = [0, 1].some(j => finNum(leases[j]) && finNum(B[j].debt) && Math.abs(leases[j]) > 0.01 * Math.abs(B[j].debt) && Math.abs(leases[j]) > 0);
  const nd = sub2(b('debt'), b('cash'));
  const bsB = [
    { sec: 'What it owns' },
    { name: 'Cash & short-term investments', kind: 'top', v: b('cash') },
    { name: 'Other current assets', tip: 'current assets − cash: receivables, inventory and the like', kind: 'step', v: sub2(b('ca'), b('cash')) },
    { name: 'Current assets', tip: 'assets that turn into cash within a year', kind: 'sub', v: b('ca') },
    { name: 'Long-term assets', tip: 'total assets − current assets: property and plant, intangibles, goodwill, long-term investments', kind: 'step', v: sub2(b('ta'), b('ca')) },
    { name: 'of which goodwill', tip: 'the premium paid for past acquisitions; part of long-term assets', kind: 'memo', v: b('gw').map(v => (v > 0 ? v : null)) },
    { name: 'Total assets', kind: 'end', v: b('ta'), g: yoy2('ta'), plainChip: true },
    { sec: 'How it is funded' },
    { name: 'Current liabilities', tip: 'due within a year: suppliers, short-term debt, accrued costs', kind: 'top', v: b('cl') },
    { name: 'Long-term liabilities', tip: 'total liabilities − current liabilities: long-term debt, leases, pensions, deferred tax', kind: 'step', v: sub2(b('tl'), b('cl')) },
    { name: 'Total liabilities', kind: 'sub', v: b('tl') },
    { name: 'Shareholders’ equity', tip: 'what belongs to shareholders = assets − liabilities', kind: 'step', v: b('eq') },
    ...(showMin ? [{ name: 'Minority interests & other', tip: 'total assets − liabilities − shareholders’ equity', kind: 'step', v: minority }] : []),
    { name: 'Total funding = total assets', kind: 'end', v: b('ta') },
    { sec: 'Debt → net debt' },
    { name: 'Short-term debt', tip: 'borrowing due within a year (inside current liabilities)', kind: 'top', v: b('std') },
    { name: 'Long-term debt', tip: 'borrowing due after a year (inside long-term liabilities)', kind: 'step', v: b('ltd') },
    ...(showLease ? [{ name: 'Leases & other debt', tip: 'total debt − short-term − long-term debt (TradingView’s total includes them)', kind: 'step', v: leases }] : []),
    { name: 'Total debt', kind: 'sub', v: b('debt'), g: yoy2('debt'), plainChip: true },
    { name: 'Cash & short-term investments', tip: 'cash on hand, netted against the debt', kind: 'step', v: neg(b('cash')) },
    { name: 'Net debt', tip: 'total debt − cash; below zero the company holds more cash than debt (net cash)', kind: 'end', redNeg: false, v: nd, tag: v => (v < 0 ? 'net cash' : '') },
    { sec: 'Ratios' },
    { name: 'Current ratio', f: 'current assets ÷ current liabilities', kind: 'line', share: false, fmt: v => finX(v, 2), v: [fq.cr, fy.cr].map(v => (finNum(v) ? v : null)) },
    { name: 'Debt / equity', f: 'total debt ÷ shareholders’ equity', kind: 'line', share: false, fmt: v => finX(v, 2), v: [fq.de, fy.de].map(v => (finNum(v) ? v : null)) },
    { name: 'Return on equity', f: '12-month net income ÷ equity', kind: 'line', share: false, fmt: pct, v: [fq.roe, fy.roe].map(v => (finNum(v) ? v : null)) },
    { name: 'Return on assets', f: '12-month net income ÷ total assets', kind: 'line', share: false, fmt: pct, v: [fq.roa, null].map(v => (finNum(v) ? v : null)) },
  ];
  /* two tables side by side (2026-11-28 short statements): what it owns + how it is funded | debt → net debt + ratios;
     each block still adds up on its own (a block's first figure is a starting value, never an "=") */
  const iDebt = bsB.findIndex(r => r.sec === 'Debt → net debt'), bsBase = { lab: '% of assets', v: b('ta') };
  const bsT1 = bridge(bsBase, iDebt > 0 ? bsB.slice(0, iDebt) : bsB), bsT2 = iDebt > 0 ? bridge(bsBase, bsB.slice(iDebt)) : '';
  const bsTbl = bsT1 && bsT2 ? `<div class="fin-br2">${bsT1}${bsT2}</div>` : (bsT1 || bsT2);
  /* cash flow: operating cash → free cash flow → change in cash (every step from the cash-flow statement) */
  const C = [
    { ocf: fq.ocf, capex: finFirst(finAt(Q.capex, 0), fq.capex), div: fq.div, icf: fq.icf, fin: fq.fincf, fcf: q('fcf') },
    { ocf: fy.ocf, capex: finFirst(finAt(Y.capex, 0), fy.capex), div: fy.div, icf: fy.icf, fin: fy.fincf, fcf: y('fcf') },
  ];
  const cv = f => C.map(c => { const v = f(c); return finNum(v) ? v : null; });
  const ab = v => (finNum(v) ? Math.abs(v) : null);
  const cfB = [
    { name: 'Operating cash flow', tip: 'cash the business itself brought in', kind: 'top', v: cv(c => c.ocf) },
    { name: 'Capex', tip: 'spent on property, plant & equipment', kind: 'step', v: cv(c => (finNum(c.capex) ? -Math.abs(c.capex) : null)) },
    { name: 'Free cash flow', tip: 'operating cash flow − capex', kind: 'sub', v: cv(c => (finNum(c.ocf) && finNum(c.capex) ? c.ocf - Math.abs(c.capex) : c.fcf)), g: yoy2('fcf') },
    { name: 'Dividends paid', kind: 'step', v: cv(c => (finNum(c.div) ? -Math.abs(c.div) : null)) },
    { name: 'Other investing', tip: 'investing cash flow excluding capex: acquisitions, buying and selling investments', kind: 'step', v: cv(c => (finNum(c.icf) && finNum(c.capex) ? c.icf + Math.abs(c.capex) : null)) },
    { name: 'Debt, buybacks & other financing', tip: `financing cash flow excluding dividends: borrowing raised or repaid, share buybacks and issuance${finNum(tt.bb) ? `; net buybacks over the last 12 months ${money(-tt.bb)}` : ''}`, kind: 'step',
      v: cv(c => (finNum(c.fin) ? c.fin + (ab(c.div) || 0) : null)) },
    { name: 'Change in cash', tip: 'operating + investing + financing cash flow (before currency effects)', kind: 'end', v: cv(c => (finNum(c.ocf) && finNum(c.icf) && finNum(c.fin) ? c.ocf + c.icf + c.fin : null)) },
    { sec: 'Memo' },
    { name: 'Net buybacks, last 12 months', tip: 'shares bought back less shares issued, over the 12 months to the latest quarter', kind: 'line', share: false, v: [finNum(tt.bb) ? -tt.bb : null, null] },
    { name: 'Dividend per share', kind: 'line', share: false, fmt: ps, v: [fq.dps, y('dps')].map(v => (finNum(v) ? v : null)) },
    { name: 'Employees', kind: 'line', share: false, fmt: v => fmtNum(v, 0), v: [null, finNum(fy.emp) ? fy.emp : null] },
  ];
  const cfTbl = bridge({ lab: '% of op. cash flow', v: cv(c => c.ocf) }, cfB);
  const tip1 = (html, tag) => html.replace(`<p class="${tag}">`, `<p class="${tag}" data-tip="${esc(finPlain(html))}">`);   // one-line paragraphs keep their whole text on hover (2026-11-28)
  /* one card per statement, each its own sub-view (2026-11-28 short statements): the read and its graphic (.fin-st-l), then
     the table (.fin-st-r); a card alone in its view sets the two side by side (company_fin.css). '' = no table. */
  const card = (key, title, sub, read, gfx, tbl, note) => {
    if (!tbl) return '';
    const l = (read ? tip1(read, 'read') : '') + (gfx || '');
    return `<section class="fin-stmt fin-st-${key}${l ? ' fin-lr' : ''}"><h4>${title} <span class="muted">— ${sub}</span></h4>${l ? `<div class="fin-st-l">${l}</div>` : ''}<div class="fin-st-r">${tbl}</div>${note ? tip1(`<p class="fin-note">${note}</p>`, 'fin-note') : ''}</section>`;
  };
  const how = 'Hover a line for what it holds. TradingView reports totals and subtotals; the lines between them are the gaps, so each block adds up.';
  return {
    inc: card('inc', 'Income statement', 'latest quarter · latest fiscal year', incRead(), incGfx, incTbl, how),
    bs: card('bs', 'Balance sheet', 'at the latest quarter-end · at the last fiscal year-end', bsRead, bsGfx, bsTbl, ''),
    cf: card('cf', 'Cash flow', 'latest quarter · latest fiscal year', cfRead, cfGfx, cfTbl, book ? 'Cash-flow lines are of limited meaning for banks and insurers; the Capital face reads them on a book basis.' : ''),
  };
}
/* ═════════════════════════════ outlook ═════════════════════════════ */
function finGuideRangeHtml(it) {
  const u = String(it.u || ''), lo = it.lo, hi = it.hi;
  if (!finNum(lo) && !finNum(hi)) return '';
  const pdp = (!finNum(lo) || Number.isInteger(lo)) && (!finNum(hi) || Number.isInteger(hi)) ? 0 : 1;
  const f = v => (u === '%' ? finPct(v, pdp) : u === 'EPS' ? finPs(v, FIN.d && FIN.d.cur ? FIN.d.cur : '') : u === 'x' ? finX(v, 1) : u === 'units' || u === 'other' ? fmtNum(v, 0) : finMoney(v, u));
  if (finNum(lo) && finNum(hi) && Math.abs(hi - lo) > 1e-9) return `${f(lo)}–${f(hi)}`;
  return f(finNum(lo) ? lo : hi);
}
/* ═════════════════════════════ one tab: Financials + Earnings (2026-11-28 revamp) ═════════════════════════════
   The chip line replaces the old period buttons and the Earnings tab's page buttons. Summary / Statements / Guidance
   are painted here; Quality tests / Quarter read by company_earnings.js into #cv-edd-more (Guidance adds the deep
   dive's prior → new table there); Backlog by company_backlog.js into #cv-blg / #cv-blg-more (2026-11-28 PM). A view
   with no data for the company is not shown. A saved view that is gone (the
   old Season / Gap board pages moved to the All companies tab, 2026-11-28 PM) falls back to Summary. */
const FIN_LS_TAB = 'company-fin-tab';
const FIN_TABS = [['sum', 'Summary'], ['stm', 'Statements'], ['qual', 'Quality tests'], ['guide', 'Guidance'], ['backlog', 'Backlog'], ['bonds', 'Bonds & debt'], ['read', 'Quarter read']];
const FIN_TAB_TIP = {
  sum: 'The statements at a glance: six trend charts, the rank among peers, the company’s guidance, the top quality flags and the last report',
  stm: 'The three statements as arithmetic, one at a time — Income (with the revenue → cash waterfall) · Balance sheet · Cash flow (with shareholder returns) — latest quarter beside the latest fiscal year',
  qual: 'Is the growth real? Balance-sheet tests against sales, the forensic red-flag scorecard and quality-of-earnings ranks',
  read: 'The latest quarter read closely from the release, call and filing: the verdict, what was stressed and played down, KPIs, management, targets, contracts, risks and cases',
  guide: 'What the company guided against the comparable actual, and how its guidance moved (prior → new)',
  backlog: 'Backlog: revenue signed under contract but not yet delivered (RPO) — how big, how many years of sales it covers, whether orders outrun deliveries, who it is with; Peer backlogs puts the peer set side by side',
  bonds: 'Bonds & debt: the bond family (agency and market-implied ratings, rating history, bond vs stock, the issuer curve, every bond) and Debt & loans (term loans, revolvers, vendor and project financing from SEC filings), one card at a time',
};
const FIN_GRADE_TONE = { strong: 'good', solid: 'good', mixed: 'warn', weak: 'bad', poor: 'bad' };
const FIN_GQ_TONE = { real: 'good', watch: 'warn', stretched: 'bad', artificial: 'bad' };
const FIN_CHIP = { good: 'chip-green', warn: 'chip-amber', bad: 'chip-red' };
const finPlain = s => String(s == null ? '' : s).replace(/<[^>]+>/g, '').replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&');

/* the Earnings module for this company — ok = known (its index and the deep dive, if any, have loaded) */
function finEd() {
  const S = FIN.S;
  if (typeof EDD !== 'object' || !EDD || !S || typeof eddKeyFor !== 'function') return { ok: true, idx: null };
  if (EDD.idx === undefined) return { ok: false, idx: null };
  if (!EDD.idx) return { ok: true, idx: null };
  const key = finSafe(() => eddKeyFor(S), null);
  if (!key) return { ok: true, idx: EDD.idx, key: null };
  if (EDD.co[key] === undefined) return { ok: false, idx: EDD.idx, key };
  const P = EDD.co[key] || null;
  return { ok: true, idx: EDD.idx, key, P, Q: P ? P.quarters[0] : null };
}
/* the growth-quality tests (earnings_gaps.js) for this company — R undefined while its bucket loads */
function finGq() {
  const S = FIN.S;
  if (typeof EGP !== 'object' || !EGP || typeof egpOn !== 'function' || typeof egpKeyFor !== 'function' || !S) return { ok: true, on: false };
  if (typeof egpWants === 'function' && !egpWants()) return { ok: true, on: false };
  if (EGP.idx === undefined) return { ok: false, on: true };
  if (!EGP.idx || !egpOn()) return { ok: true, on: false };
  const key = finSafe(() => egpKeyFor(S), null), m = key ? EGP.idx.by.get(key) || null : null;
  const bk = key && typeof egpShard === 'function' ? EGP.b[egpShard(key)] : null;
  return { ok: true, on: true, idx: EGP.idx, key, m, R: !key ? null : bk === undefined ? undefined : ((bk && bk[key]) || null) };
}
/* which views have data for this company: true · false · undefined (still loading) */
function finAvail() {
  const S = FIN.S, d = FIN.d, E = finEd(), G = finGq(), A = {};
  A.sum = d ? true : FIN.loaded ? false : undefined;
  A.stm = A.sum;
  A.read = E.ok ? !!E.P : undefined;
  const g = FIN.guide && FIN.guide.rows && S ? FIN.guide.rows[S.symbol] : null, eg = E.Q && E.Q.guidance;
  const gN = (d && g && !g.none && Array.isArray(g.items) ? g.items.length : 0) + (eg && Array.isArray(eg.items) ? eg.items.length : 0);
  A.guide = gN || (eg && (eg.gist || (Array.isArray(eg.record) && eg.record.length))) ? true : (E.ok && FIN.loaded) ? false : undefined;
  const Q = E.Q, rx = E.idx && E.idx.rxl && S ? E.idx.rxl[S.symbol] : null;
  const fl = Q && ((Q.flags || []).length || (Q.tv && (Q.tv.flags || []).length));
  const qr = (Q && Q.tv && Q.tv.q) || (rx && rx.q);
  A.qual = G.key || fl || qr ? true : (G.ok && E.ok) ? false : undefined;
  A.backlog = finBlgHas();
  A.bonds = finBndHas();
  return A;
}
/* the view to show: a pending wish first (held while its data loads), else the picked view, else the first with data */
function finTab() {
  const A = finAvail();
  if (FIN.want) {
    for (const w of FIN.want) {
      if (A[w] === undefined) return w;
      if (A[w]) { FIN.tab = w; break; }
    }
    FIN.want = null;
  }
  let t = FIN_TABS.some(x => x[0] === FIN.tab) ? FIN.tab : 'sum';
  if (A[t] === false) t = ['sum', 'read', 'qual', 'guide', 'backlog', 'bonds'].find(x => A[x]) || (A.sum === undefined ? 'sum' : 'none');
  return t;
}
/* an old Earnings link (company.js sets CV.fsub = 'earnings'): the page it last showed, else the quarter read */
function finWantFromEdd() {
  let pg = null;
  try { pg = localStorage.getItem(typeof EDD_LS === 'string' ? EDD_LS : 'edd.pg.v1'); } catch (e) { /* private mode */ }
  return pg === 'gaps' ? ['qual', 'read'] : ['read', 'qual'];      // a saved Season / Gap board page falls back to this company
}
function finTakeFsub() {
  if (typeof CV !== 'object' || !CV || (CV.fsub !== 'earnings' && CV.fsub !== 'backlog' && CV.fsub !== 'bonds')) return false;
  const f = CV.fsub;
  CV.fsub = null;
  FIN.want = f === 'backlog' ? ['backlog'] : f === 'bonds' ? ['bonds'] : finWantFromEdd();   // an old Backlog link / a Largest backlogs row: the Backlog view
  if (f === 'bonds') FIN.bnd = 'bnd';                               // an old Bonds link, the Overview Credit card: the bond family first
  return true;
}
/* the Earnings card's own header and page buttons give way to this tab's chip line */
function finUnify() {
  const e = cvQ('cv-edd');
  if (e && !e.hidden) e.hidden = true;
}
/* the growth-quality index and this company's bucket feed the cards: loaded once per company, head refreshed on arrival */
function finLoadSide() {
  const S = FIN.S, sym = S && S.symbol;
  if (!sym || FIN.sideFor === sym || typeof egpLoadIdx !== 'function') return;
  if (typeof egpWants === 'function' && !egpWants()) return;
  FIN.sideFor = sym;
  egpLoadIdx().then(() => {
    if (!FIN.S || FIN.S.symbol !== sym) return;
    const G = finGq();
    finHeadRefresh();
    if (G.key && G.R === undefined && typeof egpLoadB === 'function') egpLoadB(G.key).then(() => { if (FIN.S && FIN.S.symbol === sym) finHeadRefresh(); });
  });
}
/* switch view (chip, card, a link inside a view); keep = do not remember it as the picked view */
function finGo(tab, keep) {
  if (!FIN_TABS.some(x => x[0] === tab) || !FIN.S) return;
  FIN.tab = tab; FIN.want = null;
  if (!keep) finLsSet(FIN_LS_TAB, tab);
  finPaint();
  finNavInView();
}
/* after a switch the chip line stays on screen (the page scrolls inside the company layer) */
function finNavInView() {
  const el = typeof CV === 'object' && CV ? CV.el : null, box = cvQ('cv-fin'), nav = box && box.querySelector('.fin-nav');
  if (!el || !nav) return;
  const bar = el.querySelector('.cv-top'), y = nav.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - (bar ? bar.offsetHeight : 0) - 6;
  if (el.scrollTop > y) el.scrollTop = Math.max(0, y);
}
/* the flagged tests, red first: balance-sheet tests (growth quality) + the deep dive's forensic scorecard */
function finQualFlags(G, E) {
  const F = { list: [], nB: 0, rB: 0, aB: 0, nF: 0, rF: 0, aF: 0 };
  if (G.m && G.idx) {
    for (const t of G.idx.tests) {
      const s = G.m.st[t.id];
      if (!s || s === 'n') continue;
      F.nB++;
      if (s !== 'r' && s !== 'a') continue;
      if (s === 'r') F.rB++; else F.aB++;
      const x = G.R && G.R.t ? G.R.t[t.id] : null;
      F.list.push({ s, lab: t.label, note: (x && x[4]) || t.why || '', kind: 'balance-sheet test' });
    }
  }
  if (E.Q && typeof eddFlagMap === 'function' && typeof EDD_FLAGS !== 'undefined') {
    const m = finSafe(() => eddFlagMap(E.Q), {}), W = { r: 3, a: 2, g: 1, n: 0 };
    for (const [id, lab, def] of EDD_FLAGS) {
      const x = m[id];
      if (!x) continue;
      const rr = x.res && x.res.r, cc = x.comp && x.comp.r, w = (W[cc] || 0) > (W[rr] || 0) ? cc : rr;
      if (!w || w === 'n') continue;
      F.nF++;
      if (w !== 'r' && w !== 'a') continue;
      if (w === 'r') F.rF++; else F.aF++;
      F.list.push({ s: w, lab, note: (w === cc && x.comp ? x.comp.note : x.res && x.res.note) || def || '', kind: 'forensic test' });
    }
  }
  F.list.sort((p, q) => (p.s === q.s ? 0 : p.s === 'r' ? -1 : 1));
  F.nT = F.nB + F.nF; F.r = F.rB + F.rF; F.a = F.aB + F.aF;
  return F;
}
function finTabCounts() {
  const E = finEd(), G = finGq(), c = {}, F = finQualFlags(G, E);
  if (F.r) c.qual = { t: F.r, cls: 'r', tip: `${F.r} red flag${F.r === 1 ? '' : 's'}` };
  else if (F.a) c.qual = { t: F.a, cls: 'a', tip: `${F.a} on watch` };
  const v = E.Q && E.Q.verdict;
  if (v && v.grade) c.read = { t: v.grade, cls: FIN_GRADE_TONE[v.grade] || '' };
  const g = FIN.guide && FIN.guide.rows && FIN.S ? FIN.guide.rows[FIN.S.symbol] : null;
  const gn = (FIN.d && g && !g.none && Array.isArray(g.items) ? g.items.length : 0) || (E.Q && E.Q.guidance && Array.isArray(E.Q.guidance.items) ? E.Q.guidance.items.length : 0);
  if (gn) c.guide = { t: gn };
  const ba = finBlgHas() && typeof blgAmtText === 'function' ? finSafe(() => blgAmtText(FIN.S.symbol), '') : '';   // the amount the old Backlog tab carried
  if (ba) { const K = finBlgCard(); c.backlog = { t: ba, tip: K ? `${K.k} ${K.v}${K.s ? ' · ' + K.s : ''}` : ba }; }
  const bc = finBndBadge();                                         // the official rating, else the bond count the old Bonds tab carried
  if (bc) c.bonds = bc;
  if (c.read && E.idx && E.idx.as_of) c.read.tip = `deep dives to ${finDate(E.idx.as_of)}`;
  return c;
}
function finChipsHtml(tab) {
  const A = finAvail(), C = finTabCounts();
  return FIN_TABS.map(([id, lab]) => {
    if (!A[id] && id !== tab) return '';                              // no data for this company (or still loading): not shown
    const n = C[id];
    return `<button type="button" role="tab" data-fintab="${id}" class="${id === tab ? 'on' : ''}" aria-selected="${id === tab}" data-tip="${esc(FIN_TAB_TIP[id] + (n && n.tip ? ` · ${n.tip}` : ''))}">${lab}${n ? `<span class="n${n.cls ? ' ' + n.cls : ''}">${esc(String(n.t))}</span>` : ''}</button>`;
  }).join('');
}
function finNavHtml(tab, view) {
  return `<div class="fin-nav"><div class="cmp-seg fin-tabs" role="tablist" aria-label="Financials views">${finChipsHtml(tab)}</div>${FIN.d ? `<div class="fin-ctls">${finCtlsHtml(view)}</div>` : ''}</div>`;
}
/* the one verdict line: the statements' story, then what the tests and the last quarter add */
function finVerdictLine(vd) {
  const G = finGq(), E = finEd(), d = FIN.d, tail = [];
  if (G.m) tail.push({ real: 'growth backed by cash', watch: `growth quality on watch (${G.m.r} red, ${G.m.a} watch)`, stretched: 'growth stretched by the balance sheet', artificial: 'growth carried by the balance sheet' }[G.m.v] || '');
  const v = E.Q && E.Q.verdict;
  if (v && v.grade) tail.push(`${/^[aeiou]/.test(v.grade) ? 'an' : 'a'} ${v.grade} last quarter${v.thesis ? `, thesis ${v.thesis}` : ''}`);
  else if (d && finHasQ() && d.est && finNum(d.est.rev_surp) && Math.abs(d.est.rev_surp) >= 0.5 && Math.abs(d.est.rev_surp) <= 300) tail.push(`last quarter ${d.est.rev_surp > 0 ? 'beat' : 'missed'} the Street on revenue`);
  const t = tail.filter(Boolean);
  return vd.hl.replace(/\.$/, '') + (t.length ? ' — ' + t.join('; ') : '') + '.';
}
/* a strip card: {k label, v big value, cls tone, s one-line sub, tip hover text, tab view it opens, stm the statement it
   opens on Statements} — all plain text */
function finCard(o) {
  if (!o) return '';
  const go = o.tab ? ` data-fintab="${o.tab}"${o.stm ? ` data-finstm="${o.stm}"` : ''} role="button" tabindex="0"` : '';
  return `<div class="fin-kpi fin-kc${o.tab ? ' go' : ''}"${go}${o.tip ? ` data-tip="${esc(o.tip)}"` : ''}><div class="k">${esc(o.k)}</div><div class="v ${o.cls || ''}">${esc(o.v)}</div><div class="s">${o.s ? esc(o.s) : '&nbsp;'}</div></div>`;
}
function finQualCard(G, E) {
  const F = finQualFlags(G, E);
  if (G.m) {
    const lab = (G.idx.verdicts && G.idx.verdicts[G.m.v]) || G.m.v || '—';
    const flagged = F.list.filter(f => f.kind === 'balance-sheet test').map(f => f.lab);
    return { k: 'Growth quality', v: lab, cls: (FIN_GQ_TONE[G.m.v] || '') + ' txt', s: `${G.m.r} red · ${G.m.a} watch of ${F.nB} tests`, tab: 'qual',
      tip: `Is the growth carried by cash or by the balance sheet? ${lab}: ${G.m.r} red flag${G.m.r === 1 ? '' : 's'} and ${G.m.a} on watch, of the ${F.nB} balance-sheet tests that apply${G.m.end ? ` (balance sheet at ${finDate(G.m.end)})` : ''}.${flagged.length ? ` Flagged: ${flagged.join(', ')}.` : ''}${finNum(G.m.g_rev) ? ` Sales ${finPct(G.m.g_rev, 0, true)} year on year.` : ''}${F.nF ? ` The deep dive's forensic scorecard: ${F.rF} red, ${F.aF} watch.` : ''} Click for the tests.` };
  }
  if (F.nF) return { k: 'Red flags', v: `${F.rF} red · ${F.aF} watch`, cls: (F.rF ? 'bad' : F.aF ? 'warn' : 'good') + ' txt', s: `of ${F.nF} forensic tests`, tab: 'qual',
    tip: `The deep dive's forensic scorecard (researched, and computed from TradingView data): ${F.rF} red, ${F.aF} on watch, of ${F.nF} tests that apply. Click for the tests.` };
  if (!G.ok) return { k: 'Growth quality', v: '…', cls: 'txt', s: 'loading the tests' };
  return null;
}
function finLastCard(E) {
  const d = FIN.d, est = (d && d.est) || {};
  if (!d) return null;
  const v = E.Q && E.Q.verdict;
  if (v && v.grade) {
    const HL = Array.isArray(E.Q.headline) ? E.Q.headline : [];
    const rv = HL.find(h => /^(total\s+|net\s+)?(revenues?|net sales|sales)$/i.test(String(h.k || '').trim())) || HL.find(h => /revenue|net sales/i.test(h.k || '') && h.basis !== 'KPI');
    const vg = rv && rv.vs_guide && rv.vs_guide !== 'none' ? (rv.vs_guide === 'inline' ? 'in line with guide' : rv.vs_guide === 'beat' ? 'beat guide' : 'missed guide') : '';
    const st = finNum(est.rev_surp) && Math.abs(est.rev_surp) <= 300 ? `Street ${finPct(est.rev_surp, 1, true)}` : '';
    const ql = E.Q.q && E.Q.q.label ? String(E.Q.q.label).replace(/FY20(\d\d)/, 'FY$1') : '';
    return { k: `Last quarter${ql ? ' · ' + ql : ''}`, v: v.grade.charAt(0).toUpperCase() + v.grade.slice(1), cls: (FIN_GRADE_TONE[v.grade] || '') + ' txt', s: [vg, st].filter(Boolean).join(' · ') || (v.thesis ? `thesis ${v.thesis}` : ''), tab: 'read',
      tip: `${ql ? ql + ': ' : ''}${v.one || ''}${v.thesis ? ` Thesis ${v.thesis}${v.thesis_why ? ' — ' + v.thesis_why : ''}.` : ''}${rv && rv.guide ? ` Revenue against the company's own guide (${rv.guide}): ${rv.vs_guide === 'inline' ? 'in line' : rv.vs_guide}.` : ''}${st ? ` TradingView's consensus surprise on revenue: ${finPct(est.rev_surp, 1, true)}.` : ''} Click for the quarter read.` };
  }
  const q = finHasQ() ? `${d.ql[0]}${d.qf && d.qf[0] ? ' (' + d.qf[0] + ')' : ''}` : 'the last period';
  if (finHasQ() && finNum(est.rev_surp) && Math.abs(est.rev_surp) <= 300) {
    const eps = finNum(est.eps_surp) && Math.abs(est.eps_surp) <= 300 ? est.eps_surp : null;
    return { k: 'Last qtr vs Street', v: finPct(est.rev_surp, 1, true), cls: finCls(est.rev_surp), s: `revenue${finNum(eps) ? ` · EPS ${finPct(eps, 1, true)}` : ''}`,
      tip: `${q}${d.rel ? `, reported ${finDate(d.rel)}` : ''}: revenue ${finPct(est.rev_surp, 1, true)} against the Street estimate${finNum(eps) ? `, EPS ${finPct(eps, 1, true)}` : ''} (TradingView consensus; EPS often on an adjusted basis).` };
  }
  const R = finReaction();
  if (R && finNum(R.d1)) return { k: 'Report reaction', v: finPct(R.d1, 1, true), cls: finCls(R.d1), s: finNum(R.p1) ? `peers ${finPct(R.p1, 1, true)}` : `after ${finDate(d.rel)}`,
    tip: `Share price from the last close before the ${finDate(d.rel)} report to the first close after it${finNum(R.p1) ? `; the peer median moved ${finPct(R.p1, 1, true)}` : ''}.` };
  return null;
}
/* ── Backlog view (2026-11-28 PM, owner: "possible to merge Backlog in Financials too?") ──
   company.js puts #cv-blg (company_backlog.js paints it and #cv-blg-more) in this pane after the earnings box; until it
   does (finBlgEl null) the view does not exist here and the old Backlog tab carries it. */
function finBlgEl() {
  const b = cvQ('cv-blg');
  return b && b.closest && b.closest('[data-cvpane="financials"]') ? b : null;
}
/* does the company have backlog data: true · false · undefined while backlog.json loads (company_backlog.js blgHasData;
   its load redraws the chips through finHeadRefresh) */
function finBlgHas() {
  const S = FIN.S;
  if (!S || !finBlgEl() || typeof blgHasData !== 'function') return false;
  try { return blgHasData(S.symbol); } catch (e) { console.error('financials', e); return false; }
}
/* the Backlog card (blgKpi: amount + coverage / book-to-bill): on the verdict row in place of Next report — the days to the
   report are in the slim header band; a company without backlog keeps Next report */
function finBlgCard() {
  const S = FIN.S;
  if (!S || !finBlgEl() || typeof blgKpi !== 'function') return null;
  const o = finSafe(() => blgKpi(S.symbol), null);
  return o && o.v ? Object.assign({}, o, { tab: 'backlog' }) : null;
}
/* only the Backlog view shows #cv-blg and #cv-blg-more; charts drawn while they were hidden had no width */
function finBlgShow(on) {
  const b = finBlgEl();
  if (!b) return;
  const m = cvQ('cv-blg-more'), was = !b.hidden;
  b.hidden = !on;
  if (m) m.hidden = !on;
  if (on && !was && typeof blgRedraw === 'function') requestAnimationFrame(() => finSafe(() => blgRedraw(), null));
}
/* ── Bonds & debt view (2026-11-28 night, owner: "Move Bonds to Financials section") ──
   company.js puts #cv-bnd in this pane after the backlog box: the bond family card #cv-bonds (company.js cvPaintBondsBlock,
   painted once company_bonds.json lands) and the Debt & loans card #cv-debt (company_debt.js). Until it does (finBndEl
   null) the view does not exist here. One card at a time on a small chip row, like the statements; the pick is kept in
   localStorage (FIN_LS_BND) and a card the company lacks gives way to the other. */
const FIN_LS_BND = 'company-fin-bnd';
const FIN_BNDS = [['bnd', 'Bonds'], ['dbt', 'Debt & loans']];
const FIN_BND_TIP = {
  bnd: 'The bond family: S&P, Moody’s, Fitch and the market-implied rating, how far above junk, rating history, bond vs stock, the issuer curve and every bond, nearest maturity first',
  dbt: 'What it owes beyond its traded bonds, from SEC filings and a sourced ledger: term loans and DDTLs, revolvers, vendor and project financing, securitisations — size, drawn, rate, maturity and who is on the hook',
};
function finBndEl() {
  const b = cvQ('cv-bnd');
  return b && b.closest && b.closest('[data-cvpane="financials"]') ? b : null;
}
/* the company's bond family (company.js; whichever of its lines it is filed under): a row · null (none) · undefined while
   company_bonds.json loads (cvPaintBondsBlock refreshes the head when it lands) */
function finBndFam() {
  const S = FIN.S;
  if (!S || typeof CV !== 'object' || !CV || typeof cvCbRow !== 'function') return null;
  if (CV.cb === undefined) return undefined;
  const bl = typeof cvBondLine === 'function' ? finSafe(() => cvBondLine(S), S.symbol) : S.symbol;
  return cvCbRow(bl) || null;
}
/* a Debt & loans record (company_debt.js): true · false · undefined while the debt pack loads (its load refreshes the head) */
function finDbtHas() {
  const S = FIN.S;
  if (!S || typeof DBT !== 'object' || !DBT || typeof dbtRender !== 'function') return false;
  if (DBT.S && DBT.S.symbol === S.symbol && DBT.rec !== undefined) return !!DBT.rec;
  if (DBT.idx === undefined) return undefined;
  return !!(DBT.idx && DBT.idx.b && Object.prototype.hasOwnProperty.call(DBT.idx.b, S.symbol));
}
function finBndEach() { const f = finBndFam(); return { bnd: f === undefined ? undefined : !!f, dbt: finDbtHas() }; }
/* is there a Bonds & debt view for this company: true · false · undefined (still loading) */
function finBndHas() {
  if (!finBndEl()) return false;
  const h = finBndEach();
  if (h.bnd || h.dbt) return true;
  return h.bnd === undefined || h.dbt === undefined ? undefined : false;
}
/* the card to show: this visit's pick, else the stored one, else Bonds; one the company lacks gives way */
function finBnd(has) {
  let s = FIN.bnd || finLs(FIN_LS_BND, 'bnd');
  if (!FIN_BNDS.some(x => x[0] === s)) s = 'bnd';
  if (has && has[s] === false) s = FIN_BNDS.map(x => x[0]).find(k => has[k]) || s;
  return s;
}
function finBndNavHtml() {
  const has = finBndEach(), cur = finBnd(has);
  return `<div class="fin-snav"><div class="cmp-seg fin-stabs" role="tablist" aria-label="Bonds and debt">${FIN_BNDS.filter(([id]) => has[id] || id === cur).map(([id, lab]) => `<button type="button" role="tab" data-finbnd="${id}" class="${id === cur ? 'on' : ''}" aria-selected="${id === cur}" data-tip="${esc(FIN_BND_TIP[id])}">${esc(lab)}</button>`).join('')}</div></div>`;
}
/* only the Bonds & debt view shows #cv-bnd, and inside it only the picked card (company_charts.js redraws a chart whose box
   gets its width back, so the bond charts drawn while hidden come back at full size) */
function finBndShow(on) {
  const w = finBndEl();
  if (!w) return;
  w.hidden = !on;
  if (!on) return;
  const cur = finBnd(finBndEach()), b = cvQ('cv-bonds'), d = cvQ('cv-debt');
  if (b) b.hidden = cur !== 'bnd';
  if (d) d.hidden = cur !== 'dbt';
}
/* the chip's badge: the official rating (amber below investment grade), else the bond count, else none */
function finBndBadge() {
  const r = finBndFam();
  if (!r) return null;
  const n = finNum(r.n_all) ? r.n_all : finNum(r.n) ? r.n : (Array.isArray(r.bonds) ? r.bonds.length : 0);
  const rated = !!r.official_l && r.official != null && r.official !== 500;
  const tip = [rated ? `rated ${r.official_l}${r.implied_l && r.implied_l !== r.official_l ? `, spreads say ${r.implied_l}` : ''}` : 'no agency rating', n ? `${n} bond${n === 1 ? '' : 's'}` : ''].filter(Boolean).join(' · ');
  if (rated) return { t: r.official_l, cls: finNum(r.junk_dist) && r.junk_dist <= 0 ? 'a' : '', tip };
  return n ? { t: n, tip } : null;
}
/* a card chip: switch and remember; only the row and the cards change, so nothing above them moves */
function finBndGo(id) {
  if (!FIN_BNDS.some(x => x[0] === id) || !FIN.S) return;
  FIN.bnd = id; finLsSet(FIN_LS_BND, id);
  const box = cvQ('cv-fin'), w = box && FIN.painted === 'bonds' ? box.querySelector('.fin-v-bonds') : null;
  if (!w) { finGo('bonds'); return; }
  w.innerHTML = finBndNavHtml();
  finBndShow(true);
}
function finNextCard() {
  const d = FIN.d;
  if (!d || !d.nxt) return null;
  const t0 = new Date(); t0.setHours(0, 0, 0, 0);
  const days = Math.round((new Date(d.nxt + 'T00:00:00') - t0) / 864e5);
  if (!isFinite(days) || days < -60) return null;                   // a kept record's date long gone
  const when = days > 1 ? `in ${days} days` : days === 1 ? 'tomorrow' : days === 0 ? 'today' : 'figures not in yet';
  const conf = d.nxt_t === 11 || d.nxt_t === 13;
  return { k: 'Next report', v: finDate(d.nxt), cls: 'txt', s: `${when} · ${conf ? 'confirmed' : 'projected'}`,
    tip: `Next report ${finDate(d.nxt)} — ${conf ? 'date confirmed' : 'projected date, not yet confirmed by the company'}${d.rel ? `; last reported ${finDate(d.rel)}` : ''}.` };
}
/* shareholder returns: the Statements line, and a card when the strip has room */
function finReturnsBits(m) {
  const d = FIN.d, bits = [], LY = finLabels('y').l, tt = (d.s && d.s.ttm) || {};
  const hasD = finNum(m.dps) && m.dps > 0;
  if (hasD) bits.push(`dividend per share <b>${finPs(m.dps)}</b> ${esc(LY[0] || 'last FY')}${finNum(m.dpsG) ? ` (${finPct(m.dpsG, 0, true)} vs prior FY)` : ''}`);
  if (finNum(m.dpsTtm) && m.dpsTtm > 0) bits.push(`TTM <b>${finPs(m.dpsTtm)}</b>`);
  if (finNum(m.payout)) bits.push(`payout <b>${finPct(m.payout, 0)}</b> of EPS`);
  if (finNum(m.divFy)) bits.push(`dividends paid <b>${finAmt(m.divFy)}</b> last FY`);
  const divT = finNum(tt.div) ? Math.abs(tt.div) : null;
  if (!hasD && finNum(divT) && divT > 0) bits.push(`dividends <b>${finAmt(divT)}</b> TTM`);
  if (finNum(m.bb) && m.bb !== 0) bits.push(`${m.bb > 0 ? 'net buybacks' : 'net share issuance'} <b>${finAmt(Math.abs(m.bb))}</b> TTM`);
  const fcfT = finFirst(finAt(finTtm('fcf'), 0), m.cfBasis === 'TTM' ? m.fFcf : null), back = Math.max(0, finNum(m.bb) ? m.bb : 0) + (divT || 0);
  if (finNum(fcfT) && fcfT > 0 && back > 0) bits.push(`<b>${finPct(back / fcfT * 100, 0)}</b> of 12-month free cash flow (${finAmt(fcfT)}) returned`);
  return bits;
}
function finReturnsLine(m) {
  const Y = (FIN.d && FIN.d.y) || {}, LY = finLabels('y').l, bits = finReturnsBits(m);
  const dps = (Y.dps || []).slice(0, 6), has = dps.filter(v => finNum(v) && v > 0).length >= 2;
  const hist = has ? dps.map((v, i) => (finNum(v) ? `${LY[i] || ''} ${finPs(v)}` : null)).filter(Boolean).reverse().join(' · ') : '';
  const spk = has ? `<span class="fin-retspk" data-tip="${esc('Dividend per share by fiscal year: ' + hist)}">${finSpark(Y.dps, 'bar')}</span>` : '';
  return `<p class="fin-retline"><b>Shareholder returns</b>${spk}<span>${bits.length ? bits.join(' · ') : 'no dividend, no buyback recorded'}</span></p>`;
}
function finRetCard(m) {
  const LY = finLabels('y').l, hasD = finNum(m.dps) && m.dps > 0, hasB = finNum(m.bb) && m.bb > 0;
  return { k: hasD ? 'Dividend per share' : hasB ? 'Net buybacks' : 'Shareholder returns', v: hasD ? finPs(m.dps) : hasB ? finAmt(m.bb) : 'none', cls: hasD || hasB ? '' : 'txt',
    s: hasD ? `${LY[0] || 'last FY'}${finNum(m.payout) ? ` · payout ${finPct(m.payout, 0)}` : ''}` : hasB ? 'trailing 12 months' : 'no dividend or buyback', tab: 'stm', stm: 'cf',
    tip: finPlain(finReturnsBits(m).join(' · ')) || 'No dividend and no buyback recorded.' };
}
/* up to eight cards in one row: the statements' story (follows the period toggle), then the tests, the last quarter and
   the next report; shareholder returns fills a gap when one of the last three has no data */
function finStripHtml(m) {
  const d = FIN.d, book = finIsBook(), B = m.basis, view = m.view, G = finGq(), E = finEd(), C = [];
  C.push({ k: 'Revenue growth', v: finPct(m.revYoY, 1, true), cls: finCls(m.revYoY), s: `${finAmt(m.rev0)}${finNum(m.revCagr3) ? ` · 3-yr ${finPct(m.revCagr3, 0, true)}/yr` : ''}`,
    tip: `Revenue, ${B.short}: ${finPct(m.revYoY, 1, true)}. ${B.lab}: ${finAmt(m.rev0)}.${view === 'q' && finNum(m.revQoQ) ? ` On the previous quarter: ${finPct(m.revQoQ, 1, true)}.` : ''}${finNum(m.revCagr3) ? ` 3-year CAGR (fiscal years): ${finPct(m.revCagr3, 1, true)}.` : ''}${m.nQ >= 3 ? ` Up year on year in ${m.upQ} of the last ${m.nQ} ${B.unit}.` : ''}` });
  const loss = finNum(m.eps0) && m.eps0 <= 0;
  C.push({ k: 'EPS growth', v: finNum(m.epsYoY) ? finPct(m.epsYoY, 0, true) : loss ? 'loss' : '—', cls: finCls(m.epsYoY) || (loss ? 'bad' : ''), s: `EPS ${finPs(m.eps0)}${finNum(m.epsCagr3) ? ` · 3-yr ${finPct(m.epsCagr3, 0, true)}/yr` : ''}`,
    tip: `Diluted EPS, ${B.short}: ${finNum(m.epsYoY) ? finPct(m.epsYoY, 1, true) : loss ? 'a loss' : 'not measurable'}. ${B.lab}: ${finPs(m.eps0)}${view !== 't' && finNum(m.ttmEps) ? `; trailing 12 months ${finPs(m.ttmEps)}` : ''}.${finNum(m.epsCagr3) ? ` 3-year CAGR: ${finPct(m.epsCagr3, 1, true)}.` : ''}` });
  if (!book) {
    C.push({ k: 'Net margin', v: finPct(m.nm, 1), cls: finCls(finNum(m.nm) && finNum(m.nm1) ? m.nm - m.nm1 : null), s: `${finNum(m.nm1) ? `${finPp(m.nm - m.nm1)} y/y · ` : ''}gross ${finPct(m.gm, 0)}`,
      tip: `Net margin, ${B.lab}: ${finPct(m.nm, 1)}${finNum(m.nm1) ? ` (${finPp(m.nm - m.nm1)} on a year earlier)` : ''}; gross margin ${finPct(m.gm, 1)}; EBITDA margin ${finPct(m.em, 1)}.` });
    const fcfLab = m.cfBasis === 'FY' ? (view === 'y' ? B.lab : 'last fiscal year (no quarterly cash flow filed)') : `12 months to ${d.ql && d.ql[0] ? d.ql[0] : 'the last quarter'}`;
    C.push({ k: 'Free cash flow', v: finAmt(m.fFcf), cls: finCls(m.fFcf), s: [finNum(m.fcfConv) ? `${finX(m.fcfConv, 2)} net income` : '', finNum(m.fcfMargin) ? `${finPct(m.fcfMargin, 0)} margin` : ''].filter(Boolean).join(' · '), tab: 'stm', stm: 'cf',
      tip: `Free cash flow, ${fcfLab}: ${finAmt(m.fFcf)}. FCF margin ${finPct(m.fcfMargin, 1)}; ${finX(m.fcfConv, 2)} net income; capex ${finPct(m.capexPct, 1)} of revenue. Click for the cash flow.` });
    const net = finNum(m.nd) && m.nd < 0, bsLab = m.bsBasis === 'FY' ? `at ${view === 'y' ? B.lab : 'fiscal year'} end` : `at ${d.ql && d.ql[0] ? d.ql[0] : 'last quarter'} end`;
    C.push({ k: net ? 'Net cash' : 'Net debt', v: finAmt(finNum(m.nd) ? Math.abs(m.nd) : null), cls: finNum(m.nd) ? (m.nd <= 0 ? 'good' : (finNum(m.ndEbitda) && m.ndEbitda > 3 ? 'bad' : '')) : '',
      s: `${!net && !m.ebitdaNeg && finNum(m.ndEbitda) ? `${finX(m.ndEbitda, 1)} EBITDA · ` : ''}debt ${finPct(m.debtAssets, 0)} of assets`, tab: 'stm', stm: 'bs',
      tip: `${bsLab.charAt(0).toUpperCase() + bsLab.slice(1)}: cash ${finAmt(m.cash)}, debt ${finAmt(m.debt)}${finNum(m.nd) ? ` → ${net ? 'net cash' : 'net debt'} ${finAmt(Math.abs(m.nd))}` : ''}.${!m.ebitdaNeg && finNum(m.ndEbitda) ? ` Net debt ${finX(m.ndEbitda, 1)} EBITDA.` : ''} Debt ${finPct(m.debtAssets, 0)} of assets; current ratio ${finX(m.cr, 2)}. Click for the balance sheet.` });
  } else {
    C.push({ k: 'Return on equity', v: finPct(m.roe, 1), cls: finNum(m.roe) ? (m.roe >= 15 ? 'good' : m.roe < 8 ? 'bad' : '') : '', s: `ROA ${finPct(m.roa, 2)} · net margin ${finPct(m.nm, 0)}`,
      tip: `Return on equity ${finPct(m.roe, 1)}; return on assets ${finPct(m.roa, 2)}; net margin ${finPct(m.nm, 1)} (${B.lab}).` });
    C.push({ k: 'Total assets', v: finAmt(m.ta), cls: finCls(m.taYoY), s: `${finPct(m.taYoY, 1, true)} · equity ${finPct(m.eqAssets, 0)}`, tab: 'stm', stm: 'bs',
      tip: `Total assets at ${B.lab} end: ${finAmt(m.ta)} (${finPct(m.taYoY, 1, true)}, ${B.short}); equity ${finPct(m.eqAssets, 1)} of assets; book value ${finAmt(m.eq)}.` });
    C.push({ k: 'Net income', v: finAmt(m.ni0), cls: finCls(m.niYoY), s: `${finPct(m.niYoY, 0, true)} ${B.short}`, tip: `Net income, ${B.lab}: ${finAmt(m.ni0)} (${finPct(m.niYoY, 1, true)}, ${B.short}).` });
  }
  const tail = [finQualCard(G, E), finLastCard(E), finBlgCard() || finNextCard()].filter(Boolean);
  if (C.length + tail.length < 8) C.push(finRetCard(m));
  return [...C, ...tail].slice(0, 8).map(finCard).join('');
}
function finVerdictHtml(vd, m) {
  return `<section class="fin-verdict ${vd.tone}"><div class="fin-vline"><p class="fin-hl" data-tip="${esc(finPlain(vd.hl2))}">${esc(finVerdictLine(vd))}</p><span class="fin-basis" data-tip="The verdict and the first cards follow the period picked on the right of the chip line">${esc(m.basis.short)}</span></div><div class="fin-kpis8">${finStripHtml(m)}</div></section>`;
}
/* ── Summary: charts three across, the rank among peers, then guidance · quality flags · last report ── */
function finSumHtml(view) {
  const charts = finSafe(() => finPanelsHtml(view), '');
  const P = FIN.pj || { cols: [], extras: [], g: null, placed: new Set() };
  return `${charts ? `<div class="fin-grid fin-g3">${charts}</div>` : ''}<div class="fin-peerline-slot">${finSafe(() => finPeerLineHtml(FIN.S, FIN.P), '')}</div>`
    + `<div class="fin-sumrow"><div class="fin-gslot">${finSafe(() => finSumGuideHtml(P), '')}</div><div class="fin-qslot">${finSafe(finSumQualHtml, '')}</div><div class="fin-lslot">${finSafe(finSumLastHtml, '')}</div></div>`;
}
function finSumGuideHtml(P) {
  const g = P.g, rows = finGuideData(P), n = rows.length;
  let body = '', meta = '', go = '';
  if (n) {
    meta = `${esc(g.kind || 'statement')} of ${finDate(g.asof)}`;
    go = `<a class="fin-go" href="#" data-fintab="guide">${n > 5 ? `all ${n}` : 'in full'} →</a>`;
    body = `<table class="fo-tbl fo-mini"><tbody>${rows.slice(0, 5).map(r => `<tr${r.it.t ? ` data-tip="${esc(r.it.t)}"` : ''}><td class="m"><b>${esc(r.it.m)}</b>${r.it.p ? `<span class="fo-per">${esc(r.it.p)}</span>` : ''}</td><td class="v">${r.v}</td><td class="c">${r.R ? finGuideChip(r.R) : ''}</td></tr>`).join('')}</tbody></table>`;
  } else {
    const E = finEd(), gd = E.Q && E.Q.guidance, it = gd && Array.isArray(gd.items) ? gd.items : [];
    if (it.length) {
      const DIR = typeof EDD_DIR === 'object' && EDD_DIR ? EDD_DIR : {};
      meta = 'from the deep dive';
      go = '<a class="fin-go" href="#" data-fintab="guide">in full →</a>';
      body = `<table class="fo-tbl fo-mini"><tbody>${it.slice(0, 5).map(x => { const dd = DIR[x.dir] || [x.dir || '—', 'chip-grey']; return `<tr${x.note ? ` data-tip="${esc(x.note)}"` : ''}><td class="m"><b>${esc(x.metric || '')}</b>${x.period ? `<span class="fo-per">${esc(x.period)}</span>` : ''}</td><td class="v">${esc(x.new || '—')}${x.prior ? `<span class="sm">was ${esc(x.prior)}</span>` : ''}</td><td class="c"><span class="chip ${dd[1]}">${esc(dd[0])}</span></td></tr>`; }).join('')}</tbody></table>`;
    } else if (g && g.none) body = `<p class="fin-none">The company gives no guidance${g.note ? ` — ${esc(g.note)}` : ''}.</p>`;
    else return '';
  }
  return `<section class="fin-mini fin-gmini"><h4>Guidance${meta ? ` <span class="muted">${meta}</span>` : ''}${go}</h4>${body}</section>`;
}
function finSumQualHtml() {
  const G = finGq(), E = finEd();
  const F = finQualFlags(G, E);
  if (!F.nT) return !G.ok ? '<section class="fin-mini fin-qmini"><h4>Quality flags</h4><div class="cv-skel">Loading the growth-quality tests…</div></section>' : '';
  const V = G.m ? FIN_GQ_TONE[G.m.v] || '' : '', lab = G.m ? (G.idx.verdicts && G.idx.verdicts[G.m.v]) || G.m.v : '';
  const vline = G.m ? `<p class="fin-qv"><span class="chip ${FIN_CHIP[V] || 'chip-grey'}">${esc(lab)}</span><span class="muted">${finNum(G.m.g_rev) ? `sales ${finPct(G.m.g_rev, 0, true)} y/y` : ''}${G.m.end ? ` · balance sheet at ${finDate(G.m.end)}` : ''}</span></p>` : '';
  const li = F.list.slice(0, 4).map(f => `<li class="${f.s}" data-tip="${esc(`${f.lab} (${f.kind}, ${f.s === 'r' ? 'red flag' : 'watch'}): ${f.note}`)}"><i class="d ${f.s}"></i><b>${esc(f.lab)}</b><span class="nt">${esc(f.note)}</span></li>`).join('');
  const more = F.list.length > 4 ? `<p class="fin-flm">+${F.list.length - 4} more on Quality tests</p>` : '';
  const sub = `${F.r} red · ${F.a} watch of ${F.nT} test${F.nT === 1 ? '' : 's'}${G.ok ? '' : ' · loading'}`;
  return `<section class="fin-mini fin-qmini"><h4>Quality flags <span class="muted">${sub}</span><a class="fin-go" href="#" data-fintab="qual">all tests →</a></h4>${vline}${li ? `<ul class="fin-fl">${li}</ul>${more}` : '<p class="fin-ok">Every test that applies is clean.</p>'}</section>`;
}
/* the day-1 move against the stock's usual earnings move, gap, 5-day, volume (the deep dive's or the index's reaction) */
function finRxLine(E) {
  const S = FIN.S, rx = (E.Q && E.Q.tv && E.Q.tv.rx) || (E.idx && E.idx.rxl && S ? E.idx.rxl[S.symbol] : null);
  if (!rx || !finNum(rx.d1)) return '';
  const bits = [];
  if (finNum(rx.typ)) bits.push(`typical earnings move ±${fmtNum(rx.typ, 1)}%${Math.abs(rx.d1) > rx.typ ? ' (this one bigger)' : ''}`);
  if (finNum(rx.gap)) bits.push(`gap ${finPct(rx.gap, 1, true)}`);
  if (finNum(rx.d5)) bits.push(`5-day ${finPct(rx.d5, 1, true)}`);
  if (finNum(rx.vol_x)) bits.push(`volume ${fmtNum(rx.vol_x, 1)}×`);
  if (!bits.length) return '';
  return `<p class="fin-rxl" data-tip="${esc(`Day 1 (close before the report → close on the reaction day${rx.date ? `, ${finDate(rx.date)}` : ''}): ${finPct(rx.d1, 1, true)}. Typical = the median absolute day-1 move over the previous ${rx.typ_n || ''} reports. Gap = the reaction-day open against the close before; 5-day = to the fifth session; volume against the 20 sessions before.${finNum(rx.since) ? ` Since the report${rx.since_d ? ` (to ${finDate(rx.since_d)})` : ''}: ${finPct(rx.since, 1, true)}.` : ''}${finNum(rx.spy) ? ` SPY that day ${finPct(rx.spy, 1, true)}.` : ''}`)}">${bits.join(' · ')}</p>`;
}
function finSumLastHtml() {
  const d = FIN.d, E = finEd();
  if (!d) return '';
  const street = finSafe(finStreetRows, ''), v = E.Q && E.Q.verdict, react = finSafe(finReactionRows, ''), rx = finSafe(() => finRxLine(E), '');
  const T = v && v.grade ? FIN_GRADE_TONE[v.grade] : '';
  const dd = v && v.one ? `<p class="fin-dd" data-tip="${esc(v.one + (v.thesis ? ` Thesis ${v.thesis}${v.thesis_why ? ' — ' + v.thesis_why : ''}.` : ''))}"><span class="chip ${FIN_CHIP[T] || 'chip-grey'}">${esc(v.grade || '')}</span>${esc(v.one)}</p>` : '';
  if (!street && !dd && !react && !rx && !d.rel) return '';
  const per = finHasQ() ? `${d.ql[0]}${d.qf && d.qf[0] ? ' · ' + d.qf[0] : ''}` : '';
  return `<section class="fin-mini fin-lmini"><h4>Last report <span class="muted">${esc(per)}${d.rel ? `${per ? ' · ' : ''}${finDate(d.rel)}` : ''}</span>${E.P ? '<a class="fin-go" href="#" data-fintab="read">quarter read →</a>' : ''}</h4>${dd}${street ? `<div class="fo-st">${street}</div>` : ''}<div class="fo-rx">${react}</div>${rx}</section>`;
}
/* ── Statements (2026-11-28 short statements, owner: "shorten them"): ONE statement at a time on a small chip row —
   Income (the revenue → cash waterfall beside its table) · Balance sheet (two columns) · Cash flow (shareholder returns
   on its line above). Default Income; the pick is remembered (localStorage), and a verdict card opens its own statement
   (free cash flow and returns → Cash flow; net cash / debt and a bank's total assets → Balance sheet). A statement with no
   lines for the company has no chip, and a stored pick it lacks gives way to the first with data. Each number lives in
   exactly one sub-view, so nothing repeats and nothing is dropped. ── */
const FIN_LS_STM = 'company-fin-stm';
const FIN_STMS = [['inc', 'Income'], ['bs', 'Balance sheet'], ['cf', 'Cash flow']];
const FIN_STM_TIP = {
  inc: 'Revenue → costs → profit → EPS, latest quarter beside the latest fiscal year, with the revenue → cash waterfall for the period picked on the right',
  bs: 'What it owns and how it is funded, debt → net debt and the ratios, at the latest quarter-end beside the last fiscal year-end',
  cf: 'Operating cash → capex → free cash flow → what the cash was used for, with dividends and buybacks',
};
function finStmOk(id) { return FIN_STMS.some(x => x[0] === id); }
function finStmPick(id) { if (finStmOk(id)) { FIN.stm = id; finLsSet(FIN_LS_STM, id); } }
/* the statement to show: this visit's pick, else the stored one, else Income; one the company lacks gives way */
function finStm(has) {
  let s = FIN.stm || finLs(FIN_LS_STM, 'inc');
  if (!finStmOk(s)) s = 'inc';
  if (has && !has[s]) s = FIN_STMS.map(x => x[0]).find(k => has[k]) || s;
  return s;
}
function finStmNavHtml(cur, has) {
  return `<div class="fin-snav"><div class="cmp-seg fin-stabs" role="tablist" aria-label="Statements">${FIN_STMS.filter(([id]) => has[id]).map(([id, lab]) => `<button type="button" role="tab" data-finstm="${id}" class="${id === cur ? 'on' : ''}" aria-selected="${id === cur}" data-tip="${esc(FIN_STM_TIP[id])}">${lab}</button>`).join('')}</div></div>`;
}
function finStmHtml(view, m) {
  const L = finSafe(() => finLatestHtml(), null) || { inc: '', bs: '', cf: '' };
  const flow = finSafe(() => finFlowPanelHtml(view), '');
  const ret = m ? finSafe(() => finReturnsLine(m), '') : '', retHas = m ? finSafe(() => finReturnsBits(m).length > 0, false) : false;
  const has = { inc: !!(L.inc || flow), bs: !!L.bs, cf: !!(L.cf || retHas) };
  if (!has.inc && !has.bs && !has.cf) return `${ret}<p class="fin-empty">No income, balance-sheet or cash-flow lines for this company yet.</p>`;
  const cur = finStm(has);
  const sv = cur === 'inc' ? `<div class="fin-sv fin-sv-inc${L.inc && flow ? ' fin-two' : ''}">${L.inc}${flow}</div>`
    : cur === 'bs' ? `<div class="fin-sv fin-sv-bs">${L.bs}</div>`
      : `<div class="fin-sv fin-sv-cf">${ret}${L.cf}</div>`;
  return finStmNavHtml(cur, has) + sv;
}
/* a sub-chip: switch, remember, and keep the chip row where it was under the pointer (the page scrolls inside the layer) */
function finStmGo(id, keep) {
  if (!finStmOk(id) || !FIN.S) return;
  if (keep) FIN.stm = id; else finStmPick(id);
  const box = cvQ('cv-fin'), el = typeof CV === 'object' && CV ? CV.el : null;
  if (!box || FIN.painted !== 'stm') { finGo('stm', keep); return; }
  const nav = box.querySelector('.fin-snav'), y0 = nav ? nav.getBoundingClientRect().top : null;
  finPaint();
  const nn = y0 !== null && el ? box.querySelector('.fin-snav') : null;
  if (nn) el.scrollTop += nn.getBoundingClientRect().top - y0;
}
/* ── Guidance: the full outlook (the deep dive's prior → new follows from company_earnings.js) ── */
function finGuideViewHtml(view) {
  FIN.pj = finSafe(() => finProjections(view), null);
  return `<div class="fin-olwrap">${finSafe(() => finOutlookHtml(FIN.pj || { cols: [], extras: [], g: null, placed: new Set() }), '')}</div>`;
}
/* the earnings / growth-quality data landed (or the peers): refresh the head slots, or repaint if the view must change */
function finHeadRefresh() {
  const box = cvQ('cv-fin');
  if (FIN.inPaint || !box || !FIN.S || !FIN.loaded || !box.querySelector('.fin-nav')) return;
  const tab = finTab();
  if (tab !== FIN.painted) { finPaint(); return; }
  if (FIN.m && FIN.vd) {
    const k = box.querySelector('.fin-kpis8');
    if (k) k.innerHTML = finSafe(() => finStripHtml(FIN.m), '');
    const hl = box.querySelector('.fin-vline .fin-hl');
    if (hl) hl.textContent = finSafe(() => finVerdictLine(FIN.vd), hl.textContent);
  }
  const ch = box.querySelector('.fin-tabs');
  if (ch) ch.innerHTML = finChipsHtml(tab);
  if (tab === 'sum') {
    const q = box.querySelector('.fin-qslot'), l = box.querySelector('.fin-lslot'), g = box.querySelector('.fin-gslot');
    if (q) q.innerHTML = finSafe(finSumQualHtml, '');
    if (l) l.innerHTML = finSafe(finSumLastHtml, '');
    if (g) g.innerHTML = finSafe(() => finSumGuideHtml(FIN.pj || { cols: [], extras: [], g: null, placed: new Set() }), '');
  }
  if (tab === 'bonds') {                                             // the bonds or the debt pack landed: the card row and the pick
    const w = box.querySelector('.fin-v-bonds');
    if (w) w.innerHTML = finSafe(finBndNavHtml, '');
    finBndShow(true);
  }
  finFootPaint();
  finTabBadge();
}
/* one footer for the whole tab: where every number comes from */
function finFootHtml() {
  const d = FIN.d, S = FIN.S, E = finEd(), G = finGq(), parts = [], sub = [];
  if (d) {
    const isSec = d.src === 'sec', asOf = isSec ? (d.rel || '') : d.kept ? d.kept : (FIN.idx && FIN.idx.as_of ? FIN.idx.as_of : '');
    const lead = isSec
      ? `The company’s SEC filings (XBRL company facts${d.rel ? `, last filed ${finDate(d.rel)}` : ''}), used because TradingView no longer serves this company. Quarters are the three-month figures as filed; the fourth quarter is the full year minus the first three, and cash-flow quarters are differences of the year-to-date figures. No Street estimates.`
      : `TradingView statement history${asOf ? `, as of ${finDate(asOf)}` : ''}${d.via ? ` — the statements of ${esc(dispSym(d.via))}, the line this company now trades on` : ''} (9 lines carry history: revenue, gross profit, EBITDA, net income, diluted EPS, free cash flow, capex, total assets, total debt; the other lines are the latest period only).`;
    parts.push(`<p><b>Statements.</b> ${lead} Fiscal labels follow TradingView’s convention — the calendar year that holds most of the fiscal year, so Toyota’s April-2025 to March-2026 year is FY25 — and every quarter also shows its calendar month. Growth is not computed off a negative base. In the charts, the amber slot at the right is the next period: the dashed bar or hollow dot is the Street consensus served by TradingView, the amber range the company’s own guidance where its period and unit fit; growth and margins there are implied by those figures. Half-yearly reporters have no quarterly series.</p>`);
    sub.push(`${isSec ? 'SEC filings' : 'TradingView statements'}${asOf ? ` · ${finDate(asOf)}` : ''}`);
    const g = FIN.guide && FIN.guide.rows ? FIN.guide.rows[S.symbol] : null;
    if (g && (g.items || g.none)) parts.push(`<p><b>Company guidance.</b> ${finGuideMeta({ g })}${g.note && g.items ? ` — ${esc(g.note)}` : ''}.</p>`);
  }
  if (G.idx && G.key) {
    parts.push(`<p><b>Quality tests.</b> ${esc(G.idx.src || 'Balance-sheet tests against sales')}${G.idx.as_of ? `, to ${finDate(G.idx.as_of)}` : ''}.${G.key && G.key !== S.symbol ? ` Tested under ${finCoLink(G.key)}, another line of this company.` : ''}</p>`);
  }
  if (E.P) {
    const Q = (typeof eddQ === 'function' && finSafe(eddQ, null)) || E.Q;
    parts.push(`<p><b>Quarter read.</b> A deep dive written from the company’s release, call transcript and filings (to ${finDate(E.P.as_of)}); every claim carries a numbered source chip, and figures marked TradingView are ours and refresh nightly.${E.key !== S.symbol ? ` Researched under ${finCoLink(E.key)}, another line of this company.` : ''} Checked for valuation and rating language; not investment advice.</p>`);
    if (Q && typeof eddSourcesList === 'function') parts.push(finSafe(() => eddSourcesList(Q), ''));
    sub.push(`deep dive ${finDate(E.P.as_of)}`);
  } else if (E.idx && typeof eddStatus === 'function') {
    const st = finSafe(() => eddStatus(S), null);
    if (st) parts.push(`<p><b>Quarter read.</b> ${esc(st.line)}</p>`);
  }
  if (!parts.length) return '';
  return finMore('fin-src', `Notes &amp; sources<span class="cv-more-s">${esc(sub.join(' · '))}</span>`, parts.join(''));
}
function finFootPaint() {
  const box = cvQ('cv-fin');
  if (!box || !FIN.S || !box.parentElement) return;
  let f = cvQ('cv-fin-foot');
  if (!f) { f = document.createElement('div'); f.id = 'cv-fin-foot'; f.className = 'fin-foot'; }
  const e = cvQ('cv-edd'), m = e && e.nextElementSibling && e.nextElementSibling.id === 'cv-edd-more' ? e.nextElementSibling : null;   // the boards' wrappers share that id
  const last = m || e || box;
  if (last.nextElementSibling !== f) last.after(f);
  f.innerHTML = FIN.loaded ? finSafe(finFootHtml, '') : '';
  f.hidden = (FIN.painted === 'backlog' && !!finBlgEl()) || (FIN.painted === 'bonds' && !!finBndEl());   // both keep their own notes ("How to read …")
}
/* the count on the Financials tab button: the deep dive's grade for the last quarter (it used to sit on Earnings) */
function finTabBadge() {
  const nb = cvQ('cv-n-financials');
  if (!nb) return;
  const E = finEd(), v = E.Q && E.Q.verdict;
  nb.textContent = v && v.grade ? v.grade : '';
}
/* ═════════════════════════════ page ═════════════════════════════ */
function finHeadMeta() {                     // the next report date is a card in the strip (2026-11-28)
  const d = FIN.d, bits = [];
  bits.push(`reports in <b>${esc(d.cur || '?')}</b>${finCcy() !== d.cur ? ` (shown in USD at ${fmtNum(d.usd, d.usd < 5 ? 4 : 2)} ${esc(d.cur)} per USD)` : ''}`);
  if (d.fym) bits.push(`fiscal year ends <b>${FIN_MON[d.fym]}</b>`);
  if (finHasQ()) bits.push(`last quarter <b>${esc(d.ql[0])}</b>${d.qf && d.qf[0] ? ` (${esc(d.qf[0])})` : ''}${d.rel ? `, reported ${finDate(d.rel)}` : ''}`);
  else if (d.fpc && /H[12]/.test(d.fpc)) bits.push('<b>reports half-yearly</b> — annual and trailing-12-month figures only');
  else if (finNum(d.fy)) bits.push(`last fiscal year <b>FY${String(d.fy).slice(2)}</b>${finFyEnd(d.fy) ? ` (${finFyEnd(d.fy)})` : ''}`);
  return bits.join(' · ');
}
function finCtlsHtml(view) {
  const d = FIN.d, hasQ = finHasQ();
  const vb = [['q', 'Quarterly', !hasQ, 'Quarter by quarter: the cards read the last quarter against the same quarter a year ago'],
    ['y', 'Annual', false, 'Fiscal years: the cards read the last fiscal year against the one before'],
    ['t', 'TTM', !(hasQ || (d.t && d.t.rev)), 'Trailing 12 months: the cards read the latest 12 months against the 12 months a year earlier']];
  const views = `<div class="fin-ctl" role="tablist" aria-label="period">${vb.map(([id, lab, off, tip]) => `<button type="button" data-finview="${id}" class="${view === id ? 'on' : ''}" ${off ? 'disabled title="not reported quarterly"' : `data-tip="${esc(tip)}"`}>${lab}</button>`).join('')}</div>`;
  const cur = (d.cur && d.cur !== 'USD' && finNum(d.usd) && d.usd > 0) ? `<div class="fin-ctl" role="tablist" aria-label="currency"><button type="button" data-finusd="0" class="${FIN.usd ? '' : 'on'}">${esc(d.cur)}</button><button type="button" data-finusd="1" class="${FIN.usd ? 'on' : ''}">USD</button></div>` : '';
  return views + cur;
}
/* 2026-11-11: companies TradingView no longer serves (delisted, merged, moved to a new code) keep a record —
   the same company's new line (via), the last TradingView record (kept) or its SEC filings (src sec) — and a
   one-line note says which; names with nothing at all get a stub from fin/_none.json saying why. */
function finCoLink(sym) {
  return `<a href="#company=${encodeURIComponent(sym)}" data-cvgo="${esc(sym)}">${esc(dispSym(sym))}</a>`;
}
function finSuccText(o) {                  // "It now trades as SKYD (merged into …)."
  if (!o || !o.succ) return '';
  return ` ${o.via ? 'The company now trades as' : 'See'} ${finCoLink(o.succ)}${o.succ_why ? ` (${esc(o.succ_why)})` : ''}.`;
}
function finNoneText(S, st) {
  const nm = esc(dispSym(S.symbol));
  if (st && st.none === 'gone') {
    return `${nm} stopped trading on ${finDate(st.last)}, and TradingView no longer serves its statements.${finSuccText(st)}`;
  }
  if (st && st.none === 'new') {
    return `${nm} listed on ${finDate(st.first)}; TradingView has no reported statements for it yet. They appear here after its first report.${finSuccText(st)}`;
  }
  return `No statement history for ${nm} on TradingView's scanner — usual for funds, SPACs, holding shells and very recent listings.${finSuccText(st)}`;
}
function finStatusHtml() {
  const d = FIN.d;
  if (!d) return '';
  const stop = d.last ? `stopped trading on ${finDate(d.last)}` : '';
  let t = '';
  if (d.via) {
    t = `This line ${stop || 'no longer trades'}. The company now trades as ${finCoLink(d.via)}${d.succ_why ? ` (${esc(d.succ_why)})` : ''} — these are that line’s statements.`;
  } else if (d.src === 'sec') {
    t = `${stop ? `${esc(dispSym(FIN.S.symbol))} ${stop}. ` : ''}TradingView does not serve its statements, so these come from its SEC filings${d.form ? ` (last ${esc(d.form)}${d.rel ? `, filed ${finDate(d.rel)}` : ''})` : ''}. No Street estimates.${finSuccText(d)}`;
  } else if (d.kept) {
    t = stop
      ? `${esc(dispSym(FIN.S.symbol))} ${stop} and TradingView no longer serves its statements — this is the last record it published (saved ${finDate(d.kept)}).${finSuccText(d)}`
      : `TradingView did not serve this company’s statements on the latest run — showing the last record we hold, from ${finDate(d.kept)}.${finSuccText(d)}`;
  }
  return t ? `<p class="fin-status">${t}</p>` : '';
}
function finPaint() {
  const box = cvQ('cv-fin'), S = FIN.S, d = FIN.d;
  if (!box || !S) return;
  finUnify();
  finLoadSide();
  FIN.inPaint = true;
  try {
    const tab = finTab(), view = finView();
    FIN.painted = tab;
    const m = d ? finSafe(() => finMetrics(view), null) : null;
    const vd = m ? finSafe(() => finVerdict(m), null) : null;
    FIN.m = m; FIN.vd = vd; FIN.specs = {}; FIN.tips = {}; FIN.pj = null;
    let body = '';
    if (d && tab === 'sum') body = finSafe(() => finSumHtml(view), '');
    else if (d && tab === 'stm') body = finSafe(() => finStmHtml(view, m), '');
    else if (d && tab === 'guide') body = finSafe(() => finGuideViewHtml(view), '');
    else if (tab === 'bonds') body = finSafe(finBndNavHtml, '');     // the card row; the cards themselves are #cv-bnd's
    const top = `<div class="fin-top"><h3 class="fin-h3">Financials${d ? ` <span class="muted">${finSafe(finHeadMeta, '')}</span>` : ''}</h3></div>`;
    box.innerHTML = `${top}${finSafe(finStatusHtml, '')}${d ? '' : `<p class="fin-empty">${finNoneText(S, FIN.stub)}</p>`}`
      + `${vd ? finSafe(() => finVerdictHtml(vd, m), '') : ''}${finNavHtml(tab, view)}${body ? `<div class="fin-wrap fin-v-${tab}">${body}</div>` : ''}<div class="fin-tip" aria-hidden="true"></div>`;
    box.onclick = finOnClick;
    box.onkeydown = finOnKey;
    box.onmousemove = finOnMove;
    box.onmouseleave = finHideTip;
    finTabBadge();
    finBlgShow(tab === 'backlog');                                    // #cv-blg under the chip line on the Backlog view only
    finBndShow(tab === 'bonds');                                      // #cv-bnd (one card of it) on the Bonds & debt view only
    const ek = S.symbol + '|' + tab;                                  // the earnings part: only when the company or the view changed
    if (FIN.eddFor !== ek) { FIN.eddFor = ek; if (typeof eddShowTab === 'function') finSafe(() => eddShowTab(), null); }
  } finally { FIN.inPaint = false; }
  finFootPaint();
  if (FIN.painted === 'sum') finSafe(() => finDrawCharts(true), null);
}
function finRedraw() {                     // the pane was shown: its boxes had no width while hidden; an old Earnings link may wait
  if (finTakeFsub() && FIN.loaded && FIN.S) { finPaint(); finNavInView(); return; }
  finSafe(() => finDrawCharts(true), null);
}
function finOnClick(e) {
  const tb = e.target && e.target.closest ? e.target.closest('[data-fintab]') : null;
  if (tb) { e.preventDefault(); finStmPick(tb.dataset.finstm); finGo(tb.dataset.fintab); return; }   // a card may name its statement
  const sb = e.target && e.target.closest ? e.target.closest('[data-finstm]') : null;
  if (sb) { e.preventDefault(); finStmGo(sb.dataset.finstm); return; }
  const bb = e.target && e.target.closest ? e.target.closest('[data-finbnd]') : null;
  if (bb) { e.preventDefault(); finBndGo(bb.dataset.finbnd); return; }
  const t = e.target && e.target.closest ? e.target.closest('[data-finview],[data-finusd],[data-fincmp]') : null;
  if (!t || t.disabled) return;
  if (t.dataset.finview) { FIN.view = t.dataset.finview; finLsSet(FIN_LS_VIEW, FIN.view); }
  if (t.dataset.finusd !== undefined) { FIN.usd = t.dataset.finusd === '1'; finLsSet(FIN_LS_USD, FIN.usd ? '1' : '0'); }
  if (t.dataset.fincmp) { FIN.cmp = t.dataset.fincmp; finLsSet(FIN_LS_CMP, FIN.cmp); }
  const el = typeof CV === 'object' && CV ? CV.el : null;
  const fl = t.closest('.fin-flow'), y0 = fl ? fl.getBoundingClientRect().top : null;
  finPaint();
  if (y0 !== null && el) {                            // the whole tab repainted: put the waterfall back under the pointer
    const nf = cvQ('cv-fin') && cvQ('cv-fin').querySelector('.fin-flow');
    if (nf) el.scrollTop += nf.getBoundingClientRect().top - y0;
  }
}
function finOnKey(e) {                     // a card that opens a view works from the keyboard too
  if (e.key !== 'Enter' && e.key !== ' ') return;
  const c = e.target && e.target.closest ? e.target.closest('.fin-kc[data-fintab]') : null;
  if (!c) return;
  e.preventDefault();
  finStmPick(c.dataset.finstm);
  finGo(c.dataset.fintab);
}
function finOnMove(e) {
  const hit = e.target && e.target.classList && e.target.classList.contains('hit') ? e.target : null;
  const box = cvQ('cv-fin'), tip = box && box.querySelector('.fin-tip');
  if (!hit || !tip) { if (tip) tip.style.display = 'none'; return; }
  const svg = hit.closest('svg'), id = svg && svg.dataset.finChart, fn = id && FIN.tips[id];
  if (!fn) { tip.style.display = 'none'; return; }
  const i = Number(hit.dataset.i);
  tip.innerHTML = finSafe(() => fn(i), '');
  svg.querySelectorAll('.bar.hot').forEach(r => r.classList.remove('hot'));
  const r = box.getBoundingClientRect();
  tip.style.display = 'block';
  let x = e.clientX - r.left + 14, y = e.clientY - r.top + 14;
  const tw = tip.offsetWidth, th = tip.offsetHeight;
  if (x + tw > r.width - 8) x = e.clientX - r.left - tw - 10;
  if (y + th > r.height - 4) y = e.clientY - r.top - th - 10;
  tip.style.left = Math.max(4, x) + 'px'; tip.style.top = Math.max(4, y) + 'px';
}
function finHideTip() { const box = cvQ('cv-fin'), tip = box && box.querySelector('.fin-tip'); if (tip) tip.style.display = 'none'; }
