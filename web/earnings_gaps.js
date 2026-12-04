/* earnings_gaps.js — Competitor Analysis ▸ Earnings ▸ Growth quality + Gap board (2026-11-27, state/GAPS_STATE.md).
   "Is the growth real or artificial?" Twelve tests on each company's own balance sheet against its sales (US: SEC
   10-Q/10-K; Japan, Taiwan, Korea, Hong Kong since 2026-11-28: TradingView statements, 6 of the 12):
   receivables, unbilled revenue, inventory, customer financing, payables, cash vs profit, deferred revenue, goodwill,
   off-balance commitments, bad-debt reserve, profit lagging sales.
   Data: web/data/gaps/index.json (columnar board) + web/data/gaps/b/<xx>.json (64 buckets, FNV-1a(symbol) & 63),
   built by pipeline/build_growth_gaps.py (the main session owns it).
   Hooks in company_earnings.js, every one typeof-guarded so the Earnings tab works without this file:
   EDD_PAGES 'gaps' / 'gapb' · eddPgOk → egpOn · eddPagesNav → egpNav · eddPaint → egpPageHtml / egpBoardHtml ·
   eddRedraw → egpRedraw · eddBoardHtml → egpSetMe (the open company on the All companies Gap board).
   Events are delegated from document (capture) and scoped to .egp-root.
   Gate: the two pages show only on a local dev host, with ?gaps=1, or when EGP_PUBLIC_ON and the index is a full
   (not offline) build. No fair values, targets or buy/sell wording anywhere. */
'use strict';

const EGP_PUBLIC_ON = true;    // flipped 2026-11-28 after the full SEC pull (2,084 companies; index.offline false)

const EGP = { idxP: null, idx: undefined, b: {}, bP: {}, R: null, brd: null, navWait: false, qT: 0, me: null, meS: null, meR: null, fold: {} };
const EGP_LS = 'egp.board.v1';
const EGP_HOST = (() => { try { return String(location.hostname || ''); } catch (e) { return ''; } })();
const EGP_LOCAL = /^(127\.0\.0\.1|localhost|\[::1\])$/.test(EGP_HOST) || /\.(localhost|test)$/.test(EGP_HOST);
const EGP_QS = (() => { try { return /[?&]gaps=1(?:&|$)/.test(String(location.search || '')); } catch (e) { return false; } })();
function egpOn() {
  if (EGP_LOCAL || EGP_QS) return true;
  if (!EGP_PUBLIC_ON) return false;
  if (EGP.idx === undefined) {                       // the public gate waits on the index: start it once and repaint when it lands
    if (!EGP.navWait) { EGP.navWait = true; egpLoadIdx().then(() => { if (egpOn()) egpRepaint(null); }); }
    return false;                                    // (2026-11-28: Financials ▸ Quality tests never called egpNav, so it stayed blank)
  }
  return !!EGP.idx && EGP.idx.offline !== true;
}
const egpWants = () => EGP_LOCAL || EGP_QS || EGP_PUBLIC_ON;      // may this page fetch the index at all

const EGP_T = ['rec', 'unb', 'inv', 'vfin', 'pay', 'cash', 'dref', 'gw', 'obs', 'alw', 'mgn', 'capx'];
const EGP_SHORT = { rec: 'Receivables', unb: 'Unbilled revenue', inv: 'Inventory', vfin: 'Customer financing', pay: 'Payables', cash: 'Cash vs profit', dref: 'Deferred revenue', gw: 'Goodwill', obs: 'Commitments', alw: 'Bad-debt reserve', mgn: 'Gross margin', capx: 'Capex funding' };
const EGP_ST = { r: ['red flag', 0], a: ['watch', 1], g: ['clean', 2], n: ['not applicable', 3] };
const EGP_V = { real: ['Backed by cash', 'chip-green'], watch: ['Watch', 'chip-amber'], stretched: ['Stretched', 'chip-red'], artificial: ['Balance-sheet growth', 'chip-red egp-vx'] };
const EGP_VORD = ['real', 'watch', 'stretched', 'artificial'];
const EGP_U = { rec: 'days', unb: 'of quarterly sales', inv: 'days', vfin: 'of 12-month sales', pay: 'days', cash: 'net income', dref: 'y/y', gw: 'of assets', obs: 'of 12-month sales', alw: 'of receivables', mgn: 'gross margin', capx: 'of capex paid by operating cash' };
const EGP_SERLAB = { rec: 'receivable days: (receivables + unbilled) ÷ sales × 91', unb: 'unbilled ÷ quarterly sales', inv: 'inventory days: inventory ÷ cost of sales × 91', vfin: 'customer financing ÷ 12-month sales', pay: 'payable days: payables ÷ cost of sales × 91', cash: '12-month operating cash ÷ 12-month net income', dref: 'deferred revenue ÷ quarterly sales', gw: '(goodwill + intangibles) ÷ total assets', obs: 'commitments ÷ 12-month sales', alw: 'bad-debt reserve ÷ gross receivables', mgn: 'gross margin', capx: '12-month operating cash ÷ 12-month capex' };
const EGP_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/* ---------- helpers ---------- */
const egpX = s => (typeof eddX === 'function' ? eddX(s) : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const egpF = v => typeof v === 'number' && isFinite(v);
const egpA = x => (Array.isArray(x) ? x : []);
const egpO = x => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
const egpSym = s => (typeof eddSym === 'function' ? eddSym(s) : s);
const egpShortName = n => (typeof eddShort === 'function' ? eddShort(n) : String(n || ''));
const egpInIdx = s => (typeof eddInIdx === 'function' ? !!egpTry(() => eddInIdx(s), false) : false);
function egpTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('Growth quality', e); return dflt; } }
function egpSg(v, d = 0) { return egpF(v) ? (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(d) : '—'; }
function egpGrowth(g) { if (!egpF(g)) return '—'; return g >= 100 ? '×' + (1 + g / 100).toFixed(1) : egpSg(g, Math.abs(g) < 10 ? 1 : 0) + '%'; }
function egpUsdM(v) {                              // a $M figure: 22918 → $22.9B
  if (!egpF(v)) return '—';
  const a = Math.abs(v), s = v < 0 ? '−' : '';
  return a >= 1e6 ? `${s}$${(a / 1e6).toFixed(1)}T` : a >= 1000 ? `${s}$${(a / 1000).toFixed(a >= 1e5 ? 0 : 1)}B` : `${s}$${a.toFixed(a >= 100 ? 0 : 1)}M`;
}
function egpMc(b) { if (!egpF(b)) return '—'; if (b < 0.1) return '<$0.1B'; return b >= 1000 ? '$' + (b / 1000).toFixed(1) + 'T' : '$' + b.toFixed(b >= 10 ? 0 : 1) + 'B'; }
function egpYm(d) { const m = /^(\d{4})-(\d\d)/.exec(String(d || '')); return m ? [+m[1], +m[2]] : null; }
const egpMon = d => { const x = egpYm(d); return x ? EGP_MON[x[1] - 1] : ''; };
const egpMonY = d => { const x = egpYm(d); return x ? `${EGP_MON[x[1] - 1]} ${x[0]}` : ''; };
const egpMonYY = d => { const x = egpYm(d); return x ? `${EGP_MON[x[1] - 1]} ${String(x[0]).slice(2)}` : ''; };
function egpDate(d) { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(d || '')); return m ? `${+m[3]} ${EGP_MON[+m[2] - 1]} ${m[1]}` : egpX(d || ''); }
function egpList(a) { return a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1]; }
const egpChip = (lab, cls, tip) => `<span class="chip ${cls || 'chip-grey'}"${tip ? ` data-tip="${egpX(tip)}"` : ''}>${lab}</span>`;
function egpVL(v) { const ix = EGP.idx; return (ix && ix.verdicts[v]) || (EGP_V[v] || [v || '—'])[0]; }
function egpTL(id) { const t = EGP.idx && EGP.idx.tests.find(x => x.id === id); return (t && t.label) || EGP_SHORT[id] || id; }
function egpFold(label, inner, key) {
  return typeof IG === 'object' && IG && typeof IG.fold === 'function' ? IG.fold(label, inner, key, 'egp-fold')
    : `<details class="egp-fold"><summary>${label}</summary><div>${inner}</div></details>`;
}
const egpSkel = line => `<div class="egp-root"><div class="cv-skel">${line}</div></div>`;

/* ---------- data ---------- */
const egpDir = () => (typeof eddDir === 'function' ? eddDir() : 'data/');
function egpShard(sym) {                           // = build_growth_gaps bucket: FNV-1a(symbol) & 63
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(String(sym))) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return (h & 0x3f).toString(16).padStart(2, '0');
}
function egpPrep(d) {                              // the columnar board → row objects + a symbol map
  const cols = egpA(d.cols), byId = {};
  egpA(d.tests).forEach(t => { if (t && t.id) byId[t.id] = t; });
  const ids = Object.keys(byId).length ? egpA(d.tests).filter(t => t && t.id).map(t => t.id) : EGP_T;
  const rows = egpA(d.rows).map(a => {
    const m = {};
    cols.forEach((k, i) => { m[k] = egpA(a)[i]; });
    m.st = {};
    ids.forEach(t => { m.st[t] = typeof m[t] === 'string' && EGP_ST[m[t]] ? m[t] : 'n'; });
    m.r = +m.r || 0; m.a = +m.a || 0; m.sec = m.sec || '—'; m.mkt = m.mkt || 'US';
    m.hay = `${m.s || ''} ${m.n || ''}`.toLowerCase();
    return m;
  }).filter(m => m.s);
  return {
    as_of: d.as_of, n: egpF(d.n) ? d.n : rows.length, offline: d.offline === true, src: d.src || '', verdicts: egpO(d.verdicts), fin: Array.isArray(d.fin) ? d.fin : [],
    tests: ids.map(id => ({ id, label: (byId[id] && byId[id].label) || EGP_SHORT[id] || id, why: (byId[id] && byId[id].why) || '' })),
    rows, by: new Map(rows.map(m => [m.s, m])),
  };
}
function egpLoadIdx() {
  if (!EGP.idxP) {
    EGP.idxP = fetch(egpDir() + 'gaps/index.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => { EGP.idx = d && Array.isArray(d.rows) && Array.isArray(d.cols) ? egpTry(() => egpPrep(d), null) : null; return EGP.idx; });
  }
  return EGP.idxP;
}
function egpLoadB(sym) {
  const b = egpShard(sym);
  if (EGP.b[b] !== undefined) return Promise.resolve(EGP.b[b]);
  if (!EGP.bP[b]) {
    EGP.bP[b] = fetch(egpDir() + 'gaps/b/' + b + '.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => { EGP.b[b] = egpO(d); delete EGP.bP[b]; return EGP.b[b]; });
  }
  return EGP.bP[b];
}
function egpKeyFor(S) {                            // the tested symbol for a subject: itself, else another line of it
  const by = EGP.idx && EGP.idx.by;
  if (!by || !S) return null;
  if (by.has(S.symbol)) return S.symbol;
  const same = typeof cvSameCompany === 'function' ? egpTry(() => cvSameCompany(S), null) : null;
  let hit = null;
  if (same && same.forEach) same.forEach((kind, s) => { if (!hit && by.has(s)) hit = s; });
  return hit;
}
function egpRepaint(pg, sym) {                     // a load landed: paint the Earnings pane again if it still wants it
  if (typeof EDD !== 'object' || !EDD || !EDD.S || typeof eddPaint !== 'function') return;
  if (sym && EDD.S.symbol !== sym) return;
  if (pg && EDD.pg !== pg) return;
  egpTry(eddPaint);
}

/* ---------- quarter series (from the bucket's q / e arrays) ---------- */
const egpAt = (R, k, i) => { const a = egpO(R.q)[k]; return Array.isArray(a) && egpF(a[i]) ? a[i] : null; };
const egpDiv = (a, b, k) => (egpF(a) && egpF(b) && b > 0 ? a / b * k : null);
function egpSum(R, ks, i, req) {
  let v = 0, any = false;
  for (const k of ks) { const x = egpAt(R, k, i); if (egpF(x)) { v += x; any = true; } else if (k === req) return null; }
  return any ? v : null;
}
function egpTtm(R, k, i) {                         // 4 quarters to i, all reported and about a year apart
  const e = egpA(R.e);
  if (i < 3 || !(Date.parse(e[i]) - Date.parse(e[i - 3]) < 300 * 864e5)) return null;
  let s = 0;
  for (let j = i - 3; j <= i; j++) { const x = egpAt(R, k, j); if (!egpF(x)) return null; s += x; }
  return s;
}
const EGP_SER = {
  rec: (R, i) => egpDiv(egpSum(R, ['ar', 'ca'], i, 'ar'), egpAt(R, 'rev', i), 91.25),
  unb: (R, i) => egpDiv(egpAt(R, 'ca', i), egpAt(R, 'rev', i), 100),
  inv: (R, i) => egpDiv(egpAt(R, 'inv', i), egpAt(R, 'cogs', i), 91.25),
  vfin: (R, i) => egpDiv(egpAt(R, 'fr', i), egpTtm(R, 'rev', i), 100),
  pay: (R, i) => egpDiv(egpAt(R, 'ap', i), egpAt(R, 'cogs', i), 91.25),
  cash: (R, i) => { const o = egpTtm(R, 'ocf', i), n = egpTtm(R, 'ni', i); return egpF(o) && egpF(n) && n > 0 ? o / n : null; },
  dref: (R, i) => egpDiv(egpAt(R, 'cl', i), egpAt(R, 'rev', i), 100),
  gw: (R, i) => egpDiv(egpSum(R, ['gw', 'ia'], i), egpAt(R, 'ta', i), 100),
  obs: (R, i) => egpDiv(egpAt(R, 'po', i), egpTtm(R, 'rev', i), 100),
  alw: (R, i) => { const a = egpAt(R, 'alw', i), r = egpAt(R, 'ar', i); return egpF(a) && egpF(r) && a + r > 0 ? a / (a + r) * 100 : null; },
  mgn: (R, i) => { const r = egpAt(R, 'rev', i), c = egpAt(R, 'cogs', i); return egpF(r) && egpF(c) && r > 0 ? (r - c) / r * 100 : null; },
  capx: (R, i) => { const o = egpTtm(R, 'ocf', i), c = egpTtm(R, 'capex', i); return egpF(o) && egpF(c) && c > 0 ? o / c : null; },
};
function egpTv(id, v) {                            // a test figure in its own unit
  if (!egpF(v)) return '—';
  if (id === 'rec' || id === 'inv' || id === 'pay') return String(Math.round(v));
  if (id === 'cash' || id === 'capx') return egpSg(v, 2).replace(/^\+/, '') + '×';
  if (id === 'dref') return egpSg(v, 0) + '%';
  if (id === 'mgn') return v.toFixed(1) + '%';
  return v.toFixed(Math.abs(v) < 10 ? 1 : 0) + '%';
}
function egpIdx(R) {                               // [latest quarter, the quarter about a year before] in e[]
  const e = egpA(R.e), ctx = egpO(R.ctx);
  let i = e.indexOf(ctx.end); if (i < 0) i = e.length - 1;
  let j = ctx.yago ? e.indexOf(ctx.yago) : -1;
  if (j < 0 || j >= i) {
    const t = Date.parse(e[i]) - 364 * 864e5; let bd = 46 * 864e5; j = -1;
    e.forEach((d, k) => { const dd = Math.abs(Date.parse(d) - t); if (k < i && dd < bd) { bd = dd; j = k; } });
  }
  return [i, j];
}

/* ═══════════════════ page: Growth quality (one company) ═══════════════════ */
function egpNone(S, why) {
  const ix = EGP.idx, sym = egpSym(S.symbol), us = !S.region || S.region === 'United States';
  if (!why && ix && Array.isArray(ix.fin) && ix.fin.includes(S.symbol)) why = 'Bank, insurer or lender: these tests read a sales-led balance sheet (receivables, inventory, customer financing), which does not fit a lender';
  const asia = ['Japan', 'Taiwan', 'Korea', 'Hong Kong'].includes(S.region);
  const why2 = us ? `foreign filer or ADR, too few quarters filed${ix && ix.offline ? ', or not in this partial build yet' : ''}` : asia ? 'TradingView has too few statement periods, or fewer than 3 of the tests apply' : 'tested markets: US, Japan, Taiwan, Korea, Hong Kong';
  const head = us ? 'No US-GAAP balance sheet in SEC XBRL' : asia ? 'Not enough statement data to test' : 'This market is not tested yet';
  return `<div class="egp-root"><section class="cv-card egp-none"><p class="egp-none-h">${egpChip('not tested', 'chip-grey')} <b>${why ? egpX(why) : head}</b>${why ? '' : ` <span class="muted">(${why2})</span>`}</p>
    <p class="muted egp-none-s">${egpX(sym)} has no growth-quality read.${ix ? ` ${ix.n.toLocaleString('en-US')} companies are tested (US, Japan, Taiwan, Korea, Hong Kong) —` : ''} <a href="#" data-edd-pg="gapb">open the Gap board</a>.</p></section></div>`;
}
function egpPageHtml(S) {
  if (!S) return '';
  const sym = S.symbol;
  if (EGP.idx === undefined) { egpLoadIdx().then(() => egpRepaint('gaps', sym)); return egpSkel('Loading the growth-quality tests…'); }
  if (!EGP.idx) return egpNone(S, 'The growth-quality data could not be loaded.');
  const key = egpKeyFor(S);
  if (!key) return egpNone(S);
  const bk = EGP.b[egpShard(key)];
  const finReady = typeof EDD !== 'object' || !EDD || !EDD.fin || EDD.fin[sym] !== undefined || typeof eddLoadFin !== 'function';
  if (bk === undefined || !finReady) {
    Promise.all([egpLoadB(key), finReady ? null : eddLoadFin(sym)]).then(() => egpRepaint('gaps', sym));
    return egpSkel('Loading the balance-sheet tests…');
  }
  const R = bk[key];
  if (!R || !Array.isArray(R.e) || !R.e.length) return egpNone(S);
  EGP.R = R;
  const m = EGP.idx.by.get(key), F = typeof EDD === 'object' && EDD && EDD.fin ? EDD.fin[sym] : null;
  const hero = egpTry(() => egpHero(R), null);
  return `<div class="egp-root egp-pg">${[
    egpTry(() => egpBannerHtml(S, key, m, R, F), ''),
    hero ? egpTry(() => egpHeroHtml(R, hero), '') : '',
    egpTry(() => egpTestsHtml(R, hero ? hero.gs : null), ''),
    egpTry(() => egpIxHtml(R), ''),
    egpTry(() => egpHowHtml(m), ''),
  ].join('')}</div>`;
}

/* a. verdict banner */
function egpBannerHtml(S, key, m, R, F) {
  const ctx = egpO(R.ctx), v = R.v || (m && m.v) || 'real', V = EGP_V[v] || ['—', 'chip-grey'];
  const st = EGP.idx.tests.map(t => egpA(egpO(R.t)[t.id])[0] || 'n');
  const red = st.filter(s => s === 'r').length, amb = st.filter(s => s === 'a').length, ok = st.filter(s => s !== 'n').length;
  const gs = egpF(ctx.g_rev) ? ctx.g_rev : m ? m.g_rev : null;
  const dots = EGP.idx.tests.map((t, k) => `<i class="egp-d ${st[k]}" data-tip="${egpX(`${t.label}: ${EGP_ST[st[k]][0]}`)}"></i>`).join('');
  const qe = F && F.qe, lag = qe && ctx.end && (Date.parse(qe) - Date.parse(ctx.end)) / 864e5 > 25;
  const tvOnly = ctx.src === 'tv', mops = ctx.src === 'mops', per = ctx.basis === 'q' ? 'quarter' : 'fiscal year';
  const lagChip = mops ? egpChip(`Taiwan · MOPS filings: ${ok} of ${st.length} tests`, 'chip-grey egp-lag', 'Balances from the company\'s own quarterly report on MOPS (TW-IFRS, consolidated); 12-month cash flow, capex and debt from TradingView. Purchase commitments and the bad-debt reserve sit in the notes, not the statements') : tvOnly ? egpChip(`${ctx.mkt || 'Asia'} · TradingView statements: ${ok} of ${st.length} tests`, 'chip-grey egp-lag', 'No SEC-style XBRL filings here: receivables and inventory are read as turnover days now vs the last annual report, goodwill as a level; customer financing, unbilled revenue, payables, deferred revenue, commitments and the bad-debt reserve need the regulator\'s filings') : lag ? egpChip(`Latest release (${egpMon(qe)} quarter) not yet in a 10-Q — balance sheet as of ${egpMon(ctx.end)} quarter`, 'chip-amber egp-lag', `TradingView already has the quarter to ${egpDate(qe)}; SEC balance sheets arrive with the 10-Q, usually 2–6 weeks after the release`) : '';
  const via = key !== S.symbol ? ` · tested under <a data-cvgo="${egpX(key)}">${egpX(egpSym(key))}</a>, another line of this company` : '';
  return `<section class="cv-card cv-verdict egp-ban"><div class="egp-ban-h">
      <span class="chip ${V[1]} egp-vchip" data-tip="${egpX(egpVRule(v))}">${egpX(egpVL(v))}</span>
      ${egpChip(`Sales ${egpGrowth(gs)} y/y`, egpF(gs) && gs >= 0 ? 'chip-blue' : 'chip-grey', 'Sales growth, latest quarter against the same quarter a year earlier (TradingView)')}
      <span class="egp-cnt"><span class="egp-ds">${dots}</span><b class="${red ? 'egp-rd' : ''}">${red}</b> red · <b class="${amb ? 'egp-am' : ''}">${amb}</b> watch <span class="muted">of ${ok} test${ok === 1 ? '' : 's'}</span></span>
      ${lagChip}</div>
    <div class="muted egp-asof">${mops ? `Balance sheet at the ${egpX(egpMonY(ctx.end))} quarter end (${egpDate(ctx.end)}, ${egpX(ctx.season || '')} report on MOPS)` : tvOnly ? `TradingView statements to the ${egpX(egpMonY(ctx.end))} ${per} end (${egpDate(ctx.end)})${ctx.basis === 'y' ? ', annual figures: no quarterly cash flows reported' : ''}` : `Balance sheet at the ${egpX(egpMonY(ctx.end))} quarter end (${egpDate(ctx.end)}, latest 10-Q/10-K)`}${ctx.yago ? ` against ${egpDate(ctx.yago)}` : ''}${via}</div></section>`;
}
function egpVRule(v) {
  return ({
    real: 'Backed by cash: no red flag and at most one watch among the tests that apply',
    watch: 'Watch: one red flag, or two or more watch items',
    stretched: 'Stretched: two red flags, or one red + two watch, or four or more watch items',
    artificial: 'Balance-sheet growth: three or more red flags, or two red flags with cash vs profit among them',
  })[v] || '';
}

/* b. hero: growth vs what carries it */
const EGP_HERO = [
  { k: 'rev', lab: 'Sales', ks: ['rev'], role: 'ref' },
  { k: 'gp', lab: 'Gross profit', role: 'gp', t: ['mgn'] },
  { k: 'rec', lab: 'Receivables (+unbilled)', ks: ['ar', 'ca'], req: 'ar', role: 'asset', t: ['rec', 'unb'] },
  { k: 'inv', lab: 'Inventory', ks: ['inv'], role: 'asset', t: ['inv'] },
  { k: 'fin', lab: 'Customer financing', ks: ['fr'], role: 'asset', t: ['vfin'] },
  { k: 'pay', lab: 'Payables', ks: ['ap'], role: 'asset', t: ['pay'] },
  { k: 'gw', lab: 'Goodwill & intangibles', ks: ['gw', 'ia'], role: 'asset', t: ['gw'] },
  { k: 'dref', lab: 'Deferred revenue', ks: ['cl'], role: 'liab', t: ['dref'] },
  { k: 'rpo', lab: 'Backlog', ks: ['rpo'], role: 'liab', t: [] },
  { k: 'debt', lab: 'Debt + leases', ks: ['debt', 'oll', 'fll'], req: 'debt', role: 'asset', t: ['capx'] },
];
function egpPair(R, h, i, j) {                     // [now, a year ago] in $M, counting only items reported at both ends
  if (h.k === 'gp') {
    const r1 = egpAt(R, 'rev', i), c1 = egpAt(R, 'cogs', i), r0 = egpAt(R, 'rev', j), c0 = egpAt(R, 'cogs', j);
    return [r1, c1, r0, c0].every(egpF) ? [r1 - c1, r0 - c0] : null;
  }
  let a = 0, b = 0, any = false;
  for (const k of h.ks) {
    const x = egpAt(R, k, i), y = egpAt(R, k, j);
    if (egpF(x) && egpF(y)) { a += x; b += y; any = true; } else if (k === h.req) return null;
  }
  return any ? [a, b] : null;
}
function egpTone(h, g, gs, R) {                    // amber / red when an item outruns sales (or profit lags it), or its test says so
  let t = '';
  if (egpF(gs) && h.role === 'asset') { const d = g - gs; t = d > 30 ? 'r' : d > 15 ? 'a' : ''; }
  if (egpF(gs) && h.role === 'gp') { const d = gs - g; t = d > 30 ? 'r' : d > 15 ? 'a' : ''; }
  for (const id of h.t || []) { const s = egpA(egpO(R.t)[id])[0]; if (s === 'r') t = 'r'; else if (s === 'a' && !t) t = 'a'; }
  return t;
}
function egpHero(R) {
  const [i, j] = egpIdx(R);
  if (j < 0) return null;
  const rows = [], miss = [];
  for (const h of EGP_HERO) {
    const p = egpPair(R, h, i, j), g = p && p[1] > 0 && p[0] >= 0 ? (p[0] / p[1] - 1) * 100 : null;
    if (g === null) { if (h.k !== 'rev') miss.push(h.lab); continue; }
    rows.push({ h: h.k === 'debt' && egpO(R.ctx).src === 'tv' ? Object.assign({}, h, { lab: 'Debt' }) : h, g, now: p[0], ago: p[1] });   // TradingView debt = borrowings only
  }
  const s = rows.find(r => r.h.k === 'rev'), gs = s ? s.g : egpO(R.ctx).g_rev;
  rows.forEach(r => { r.t = r.h.role === 'ref' ? 'ref' : egpTone(r.h, r.g, gs, R); });
  return { i, j, rows, miss, gs: egpF(gs) ? gs : null };
}
function egpHeroHtml(R, H) {
  const e = egpA(R.e), rows = H.rows, gs = H.gs;
  if (!rows.length) return '';
  const vals = rows.map(r => r.g).concat(egpF(gs) ? [gs] : []);
  let hi = Math.max(10, ...vals), lo = Math.min(0, ...vals);
  hi = Math.min(hi, Math.max(150, 4 * Math.abs(gs || 0)));
  lo = Math.max(lo, -100);
  if (lo < 0) lo = Math.min(lo, -0.2 * hi);                        // room for a falling bar and its number
  const L0 = lo < 0 ? 13 : 0, R0 = 15;                                // % of the track kept free for the numbers
  const P = v => L0 + (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo) * (100 - L0 - R0), z = P(0), xs = egpF(gs) ? P(gs) : null;
  const f2 = v => v.toFixed(2);
  const rl = xs === null ? '' : `<i class="egp-hx-rl" style="left:${f2(xs)}%"></i>`;
  const sNow = (rows.find(r => r.h.k === 'rev') || {}).now;
  const bar = r => {
    const x = P(r.g), cut = r.g > hi, tone = r.t || 'nt';
    const vs = egpF(gs) && r.h.role !== 'ref' ? ` · ${Math.abs(r.g - gs) < 0.5 ? 'the same pace as sales' : `${Math.abs(r.g - gs).toFixed(0)} pp ${r.g > gs ? 'faster' : 'slower'} than sales`}` : '';
    const vq = (r.h.role === 'asset' || r.h.role === 'liab') && egpF(sNow) && sNow > 0 && egpF(r.now) ? ` · ${(r.now / sNow).toFixed(r.now / sNow >= 10 ? 0 : 1)}× the quarter's sales` : '';
    const tip = `${r.h.lab}: ${egpUsdM(r.ago)} → ${egpUsdM(r.now)} (${egpSg(r.g, 0)}% y/y)${vs}${vq}${cut ? ' · bar cut at the edge of the scale' : ''}`;
    return `<div class="egp-hx-r${r.t === 'ref' ? ' ref' : ''}" data-tip="${egpX(tip)}"><span class="egp-hx-k">${egpX(r.h.lab)}</span><span class="egp-hx-t"><i class="egp-hx-z" style="left:${f2(z)}%"></i>${rl}<i class="egp-hx-b ${tone}${cut ? ' cut' : ''}" style="left:${f2(Math.min(x, z))}%;width:${f2(Math.max(0.6, Math.abs(x - z)))}%"></i><b class="egp-hx-l ${tone}" style="${r.g < 0 ? `right:${f2(100 - x)}%` : `left:${f2(x)}%`}">${egpGrowth(r.g)}</b></span><span class="egp-hx-v"><span class="o">${egpUsdM(r.ago)} → </span><b class="${tone}">${egpUsdM(r.now)}</b></span></div>`;
  };
  const yy = d => { const x = egpYm(d); return x ? `${EGP_MON[x[1] - 1]} ’${String(x[0]).slice(2)}` : ''; };
  const hd = `<span class="egp-hx-v egp-hx-vh" data-tip="${egpX(`US$ amounts, a year ago → now. Sales and gross profit are the quarter's; the rest are balances at the quarter's end${['tv', 'mops'].includes(egpO(R.ctx).src) ? ' (converted from local currency)' : ''}`)}"><span class="o">${egpX(yy(e[H.j]))} → </span>${egpX(yy(e[H.i]))}</span>`;
  const ax = `<div class="egp-hx-r egp-hx-ax"><span class="egp-hx-k"></span><span class="egp-hx-t" aria-hidden="true">${xs === null ? '' : `<em class="egp-hx-rlab" style="left:${f2(Math.max(8, Math.min(92, xs)))}%">sales ${egpGrowth(gs)}</em>${rl}`}</span>${hd}</div>`;
  const out = rows.filter(r => r.h.role === 'asset' && r.t);
  const gp = rows.find(r => r.h.k === 'gp' && r.t), dr = rows.find(r => r.h.k === 'dref' && r.t);
  const parts = [], fast = out.filter(r => egpF(gs) && r.g > gs), slow = out.filter(r => !(egpF(gs) && r.g > gs));
  const nm = a => egpList(a.map(r => `${r.h.lab.toLowerCase().replace(' (+unbilled)', '')} ${egpGrowth(r.g)}`));
  if (fast.length) parts.push(`${nm(fast)} outgrew it`);
  if (slow.length) parts.push(`${nm(slow)} flagged by ${slow.length > 1 ? 'their tests' : 'its test'}`);
  if (gp) parts.push(`gross profit lagged (${egpGrowth(gp.g)})`);
  if (dr) parts.push(`deferred revenue ${dr.g < 0 ? 'shrank' : 'lagged'} (${egpGrowth(dr.g)})`);
  const cap = egpF(gs) ? `Sales ${egpGrowth(gs)} — ${parts.length ? parts.join('; ') : 'nothing on the balance sheet outgrew it'}.` : 'Sales growth is not available for this quarter.';
  const lg = `<div class="egp-lg"><span><i class="sw ref"></i>sales = the orange line</span><span><i class="sw nt"></i>in step</span><span><i class="sw a"></i>15–30 pp faster than sales</span><span><i class="sw r"></i>over 30 pp faster, or the test is a red flag</span></div>`;
  const miss = H.miss.length ? `<p class="muted egp-miss">Not in the data for both periods: ${egpX(H.miss.join(', ').toLowerCase())}.</p>` : '';
  return `<section class="cv-card egp-hero"><div class="blg-head"><h3>Growth vs what carries it <span class="muted">— change y/y, ${egpX(egpMonY(e[H.i]))} quarter vs ${egpX(egpMonY(e[H.j]))}</span></h3></div>
    <p class="egp-cap">${egpX(cap)}</p><div class="egp-hx" role="img" aria-label="${egpX(cap)}">${ax}${rows.map(bar).join('')}</div>${lg}${miss}</section>`;
}

/* c. test cards */
function egpSpark(R, id, st) {
  const fn = EGP_SER[id];
  if (!fn) return '';
  const e = egpA(R.e), n = e.length, s0 = Math.max(0, n - 8), pts = [];
  for (let i = s0; i < n; i++) {
    let v = egpTry(() => fn(R, i), null);
    if ((id === 'cash' || id === 'capx') && egpF(v)) v = Math.max(-3, Math.min(4, v));
    pts.push({ d: e[i], v: egpF(v) ? v : null });
  }
  const ok = pts.filter(p => egpF(p.v));
  if (ok.length < 2) return '';
  const W = 104, H = 28;
  let lo = Math.min(...ok.map(p => p.v)), hi = Math.max(...ok.map(p => p.v));
  if (hi - lo < 1e-9) { hi += 1; lo -= 1; }
  const x = k => 3 + k / (pts.length - 1) * (W - 6), y = v => 3 + (hi - v) / (hi - lo) * (H - 6);
  let seg = [], g = '';
  const flush = () => { if (seg.length > 1) g += `<polyline points="${seg.join(' ')}" class="ln"/>`; seg = []; };
  pts.forEach((p, k) => { if (egpF(p.v)) seg.push(`${x(k).toFixed(1)},${y(p.v).toFixed(1)}`); else flush(); });
  flush();
  let li = pts.length - 1; while (li >= 0 && !egpF(pts[li].v)) li--;
  g += `<circle cx="${x(li).toFixed(1)}" cy="${y(pts[li].v).toFixed(1)}" r="2.6" class="dt ${st}"/>`;
  const fv = v => (id === 'mgn' || id === 'unb' || id === 'vfin' || id === 'dref' || id === 'gw' || id === 'obs' ? v.toFixed(1) + '%' : egpTv(id, v));
  const tip = `${EGP_SERLAB[id] || ''} · ${egpMonY(ok[0].d)} ${fv(ok[0].v)} → ${egpMonY(ok[ok.length - 1].d)} ${fv(ok[ok.length - 1].v)} (${ok.length} quarters)`;
  return `<span class="egp-spk" data-tip="${egpX(tip)}"><svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true">${g}</svg></span>`;
}
function egpCardNum(id, x, gs) {
  const now = x[1], ago = x[2];
  if (!egpF(now)) return '<span class="muted">—</span>';
  if (id === 'dref') return `<b>${egpTv(id, now)}</b> <span class="u">y/y${egpF(gs) ? ` · sales ${egpGrowth(gs)}` : ''}</span>`;
  return `${egpF(ago) ? `<span class="ago">${egpTv(id, ago)}</span> → ` : ''}<b>${egpTv(id, now)}</b> <span class="u">${EGP_U[id] || ''}</span>`;
}
function egpTestsHtml(R, gs) {
  const T = egpO(R.t);
  const items = EGP.idx.tests.map(t => { const x = egpA(T[t.id]); return { t, x, s: EGP_ST[x[0]] ? x[0] : 'n' }; });
  const app = items.filter(o => o.s !== 'n').sort((a, b) => EGP_ST[a.s][1] - EGP_ST[b.s][1]);
  const na = items.filter(o => o.s === 'n');
  const card = o => `<div class="egp-t ${o.s}"><div class="egp-t-h"><i class="egp-dot ${o.s}"></i><b data-tip="${egpX(o.t.why)}">${egpX(o.t.label)}</b><span class="egp-t-s">${EGP_ST[o.s][0]}</span></div>
      <div class="egp-t-v"><span class="egp-t-n" data-tip="a year ago → now">${egpCardNum(o.t.id, o.x, gs)}</span></div>
      <div class="egp-t-b"><div class="egp-t-note">${egpX(o.x[4] || '')}</div>${egpSpark(R, o.t.id, o.s)}</div></div>`;
  const naList = na.length ? egpFold(`Not applicable (${na.length})`, `<ul class="egp-na">${na.map(o => `<li><b>${egpX(o.t.label)}</b> <span class="muted">— ${egpX(o.x[4] || 'not reported')}</span></li>`).join('')}</ul>`, 'gaps.na') : '';
  return `<section class="cv-card egp-tests"><div class="blg-head"><h3>The tests <span class="muted">— red first · numbers read a year ago → now · line = last 8 quarters</span></h3></div>
    ${app.length ? `<div class="egp-tg">${app.map(card).join('')}</div>` : '<p class="cv-note">No test applies to this filer.</p>'}${naList}</section>`;
}

/* d. balance sheet vs sales, indexed */
const EGP_IX = [['s', 'Sales', ['rev']], ['r', 'Receivables', ['ar', 'ca'], 'ar'], ['i', 'Inventory', ['inv']], ['f', 'Customer financing', ['fr']], ['p', 'Payables', ['ap']]];
function egpIxHtml() {
  return `<section class="cv-card egp-ix"><div class="blg-head"><h3>Balance sheet vs sales <span class="muted">— 8 quarters, each line = 100 at its first quarter</span></h3></div><div class="egp-ixc" id="egp-ixc"></div></section>`;
}
function egpNice(span) { const p = Math.pow(10, Math.floor(Math.log10(Math.max(span, 1e-9)))), r = span / p; return (r <= 1 ? 1 : r <= 2 ? 2 : r <= 5 ? 5 : 10) * p; }
function egpDrawIx() {
  const box = document.getElementById('egp-ixc'), R = EGP.R;
  if (!box || !R) return;
  const e = egpA(R.e), n = e.length, qs = [];
  for (let i = Math.max(0, n - 8); i < n; i++) qs.push(i);
  const ser = [];
  for (const [c, lab, ks, req] of EGP_IX) {
    const raw = qs.map(i => egpSum(R, ks, i, req));
    const b = raw.find(v => egpF(v) && v > 0);
    if (!egpF(b)) continue;
    const ix = raw.map(v => (egpF(v) ? v / b * 100 : null));
    if (ix.filter(egpF).length < 2) continue;
    let li = raw.length - 1; while (li >= 0 && !egpF(raw[li])) li--;
    ser.push({ c, lab, raw, ix, li });
  }
  if (ser.length < 2) { box.innerHTML = '<p class="cv-note">Fewer than two of sales, receivables, inventory, customer financing and payables are reported over these quarters.</p>'; return; }
  const W = Math.max(280, box.clientWidth || 600), H = 220, ml = 34, mr = 62, mt = 12, mb = 22, f1 = v => v.toFixed(1);
  const vals = ser.flatMap(s => s.ix.filter(egpF));
  let lo = Math.min(100, ...vals), hi = Math.max(100, ...vals);
  const lg = lo > 0 && hi / lo > 8;
  let ticks = [];
  if (lg) { for (let t = Math.pow(2, Math.floor(Math.log2(lo))); t <= hi * 1.001; t *= 2) if (t >= lo * 0.999) ticks.push(t); if (ticks.length > 5) ticks = ticks.filter((t, k) => k % 2 === 0 || t === 100); }
  else { const st = egpNice((hi - lo) / 4 || 10); lo = Math.floor(lo / st) * st; hi = Math.ceil(hi / st) * st; if (hi === lo) hi = lo + st; for (let t = lo; t <= hi + 1e-9; t += st) ticks.push(t); }
  const y = v => (lg ? mt + (Math.log(hi) - Math.log(Math.max(v, lo))) / (Math.log(hi) - Math.log(lo)) * (H - mt - mb) : mt + (hi - v) / (hi - lo) * (H - mt - mb));
  const x = k => ml + (qs.length === 1 ? 0 : k / (qs.length - 1) * (W - ml - mr));
  let g = '';
  ticks.forEach(t => { g += `<line x1="${ml}" x2="${W - mr}" y1="${f1(y(t))}" y2="${f1(y(t))}" class="${Math.abs(t - 100) < 1e-6 ? 'base' : 'grid'}"/><text x="${ml - 4}" y="${f1(y(t) + 3)}" class="ax" text-anchor="end">${Math.round(t)}</text>`; });
  if (!ticks.some(t => Math.abs(t - 100) < 1e-6)) g += `<line x1="${ml}" x2="${W - mr}" y1="${f1(y(100))}" y2="${f1(y(100))}" class="base"/>`;
  const every = W < 440 ? 2 : 1;
  qs.forEach((i, k) => { if ((qs.length - 1 - k) % every === 0) g += `<text x="${f1(x(k))}" y="${H - 6}" class="ax" text-anchor="middle">${egpX(egpMonYY(e[i]))}</text>`; });
  for (const s of ser) {
    let seg = [];
    const flush = () => { if (seg.length > 1) g += `<polyline points="${seg.join(' ')}" class="ln ${s.c}"/>`; seg = []; };
    s.ix.forEach((v, k) => { if (egpF(v)) seg.push(`${f1(x(k))},${f1(y(v))}`); else flush(); });
    flush();
  }
  for (const s of ser) s.ix.forEach((v, k) => { if (egpF(v)) g += `<circle cx="${f1(x(k))}" cy="${f1(y(v))}" r="${k === s.li ? 3.2 : 2.2}" class="dt ${s.c}" data-tip="${egpX(`${egpMonY(e[qs[k]])} · ${s.lab} ${egpUsdM(s.raw[k])} · index ${Math.round(v)}`)}"/>`; });
  const labs = ser.map(s => ({ s, y: y(s.ix[s.li]), x: x(s.li) })).sort((a, b) => a.y - b.y);
  for (let k = 1; k < labs.length; k++) if (labs[k].y - labs[k - 1].y < 12) labs[k].y = labs[k - 1].y + 12;
  const over = labs.length ? labs[labs.length - 1].y - (H - mb + 2) : 0;
  if (over > 0) labs.forEach(l => { l.y -= over; });
  labs.forEach(l => { g += `<text x="${f1(l.x + 6)}" y="${f1(l.y + 3.5)}" class="el ${l.s.c}">${egpX(egpUsdM(l.s.raw[l.s.li]))}</text>`; });
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Balance-sheet items against sales, indexed to 100">${g}</svg>
    <div class="egp-lg">${ser.map(s => `<span><i class="sw ${s.c}"></i>${egpX(s.lab)} <b>${Math.round(s.ix[s.li])}</b></span>`).join('')}<span class="muted">${lg ? 'log scale · ' : ''}end labels = latest value</span></div>`;
}

/* e. how to read — one visual guide on both pages (2026-11-28): steps, the gap rule on a live example, the 12 tests in
   4 families with their red-flag lines, the verdict ladder, a growth × cash map and the verdict mix by market. The rule
   lines mirror pipeline/build_growth_gaps.py run_tests() — change both together. */
const EGP_FAM = [
  ['Sales booked, cash not in yet', ['rec', 'unb', 'vfin', 'alw']],
  ['Spending ahead of demand', ['inv', 'obs', 'capx']],
  ['Cash borrowed from tomorrow', ['pay', 'dref']],
  ['Is the profit itself solid', ['cash', 'mgn', 'gw']],
];
const EGP_RULE = {
  rec: 'Red: 30 pp faster than sales and +15 days',
  unb: 'Red: 50 pp faster and ≥ 10% of a quarter\'s sales',
  vfin: 'Red: lending ≥ 10% of a year\'s sales, growing 25 pp faster',
  alw: 'Watch: reserve ratio cut 30%+ while receivables rise 20%+',
  inv: 'Red: 40 pp faster than sales and +20 days',
  obs: 'Red: off-balance purchase deals ≥ a year\'s sales and rising',
  capx: 'Red: operating cash covers < 0.8× of capex; new debt or leases fill half the hole',
  pay: 'Red: +30 days, 30 pp faster than sales, supplier finance up',
  dref: 'Watch: prepayments down 10% while sales are up 10%+',
  cash: 'Red: cash < 0.5× profit, or accruals ≥ 10% of assets · watch < 0.8×',
  mgn: 'Red: sales +10% but gross profit falling',
  gw: 'Red: goodwill +50% in a year and ≥ 40% of assets',
};
const EGP_MKS = { US: 'US', Taiwan: 'TW', Japan: 'JP', Korea: 'KR', 'Hong Kong': 'HK' };
const EGP_EX = ['MSFT', 'ORCL', 'DELL', 'NVDA', '6669.TW', 'SMCI', '3661.TW'];     // map examples, one per pattern
const EGP_VC = { real: 'var(--bull)', watch: 'var(--amber)', stretched: 'var(--cvc-orange, #e8823a)', artificial: 'var(--bear)' };
const EGP_VCHIP = { real: 'chip-green', watch: 'chip-amber', stretched: 'chip-red', artificial: 'chip-red egp-vx' };
const EGP_STEPS = {
  co: [['Verdict chip', 'Is growth backed by cash?'], ['Dots in the strip', 'Which test is red'], ['Hero chart', 'Sales vs the balance that outran it']],
  brd: [['Sort by Verdict', 'Worst first'], ['Filter Sales y/y + sector', 'Like for like'], ['Read the gap columns', 'Long bars = stuck money'], ['Click a row', 'Its Growth quality page']],
};
const EGP_LAD = [['real', '0 red, ≤ 1 watch'], ['watch', '1 red or 2 watch'], ['stretched', '2 red · 1 red + 2 watch · 4 watch'],
  ['artificial', '3 red, or 2 red incl. cash'], ['thin', '< 3 tests apply']];
const EGP_CMP = [['Same business only', 'Server builders carry stock; software firms don\'t'], ['Days and gaps, not dollars', 'Size-free: a $5B and a $500B firm line up'],
  ['Stacked reds, not one', 'Cash red + stock or receivables red = the pattern'], ['Slower sales, worse flag', 'No demand surge to explain the build'],
  ['A flag is a question', 'Does cash catch up in the next 1–2 quarters?']];

function egpGdStats() {                              // per market: verdict counts and which tests run (≥ 2% of its companies)
  const ix = EGP.idx;
  if (EGP.gd && EGP.gd.ix === ix) return EGP.gd;
  const mk = {}, run = {};
  ix.rows.forEach(m => {
    const o = mk[m.mkt] || (mk[m.mkt] = { n: 0, v: {} });
    o.n++; o.v[m.v] = (o.v[m.v] || 0) + 1;
    EGP_T.forEach(t => { if (m.st[t] && m.st[t] !== 'n') { const r = run[t] || (run[t] = {}); r[m.mkt] = (r[m.mkt] || 0) + 1; } });
  });
  const runs = {}, nT = {};
  EGP_T.forEach(t => { runs[t] = Object.keys(mk).filter(k => ((run[t] || {})[k] || 0) >= Math.max(5, 0.02 * mk[k].n)); });
  Object.keys(mk).forEach(k => { nT[k] = EGP_T.filter(t => runs[t].includes(k)).length; });
  return (EGP.gd = { ix, mk, runs, nT });
}
const egpGdMk = k => EGP_MKS[k] || k;
function egpGdTag(t, S) {
  const r = S.runs[t] || [];
  return r.length && r.length >= Object.keys(S.mk).length ? 'all markets' : r.length ? r.map(egpGdMk).join(' · ') : '—';
}
function egpGdWhy(m) {                               // the few words a map dot carries
  const red = EGP_T.filter(t => m.st[t] === 'r'), am = EGP_T.filter(t => m.st[t] === 'a');
  if (red.length >= 2) return `${red.length} reds`;
  if (red.length) return `${(EGP_SHORT[red[0]] || red[0]).toLowerCase()} red`;
  if (am.length) return `${(EGP_SHORT[am[0]] || am[0]).toLowerCase()} watch`;
  return 'clean';
}
function egpGdName(m) {
  if (m.mkt === 'US' || !m.n) return String(m.s || '');
  const w = String(m.n).split(/\s+/)[0];
  return w.charAt(0) + w.slice(1).toLowerCase();
}
function egpGdGap() {                                // the gap rule, worked on Dell's live inventory row
  const m = EGP.idx.by.get('DELL');
  if (!m || !egpF(m.g_rev) || !egpF(m.inv_gap)) return '';
  const gs = m.g_rev, gi = m.g_rev + m.inv_gap, mx = Math.max(Math.abs(gs), Math.abs(gi), 1), st = m.st.inv;
  const sg = v => `${v >= 0 ? '+' : '−'}${Math.abs(Math.round(v))}`;
  const bar = (v, c) => `<span class="gb"><i class="${c}" style="width:${(Math.abs(v) / mx * 100).toFixed(1)}%"></i></span><b>${sg(v)}%</b>`;
  const word = { r: 'red', a: 'watch', g: 'clean' }[st] || '—';
  return `<div class="egp-gd-gap"><div class="h">The one rule: gap = how fast a balance grew − how fast sales grew</div>
    <div class="gg"><span>Dell sales</span>${bar(gs, 's')}<span>Dell inventory</span>${bar(gi, st)}</div>
    <div class="ft">Gap ${sg(m.inv_gap)} pp → <b class="${{ r: 'egp-rd', a: 'egp-am' }[st] || ''}">${word}</b> · days = balance ÷ one quarter's sales (or cost) × 91 · the same quarter a year apart</div></div>`;
}
function egpGdMap(cur) {                             // growth × cash backing: the examples plus this company
  const ix = EGP.idx, W = 640, H = 282, x0 = 46, x1 = 630, y0 = 30, y1 = 240, xm = (x0 + x1) / 2, ym = (y0 + y1) / 2;
  const X = g => (g <= 25 ? x0 + (Math.max(g, -40) + 40) / 65 * (xm - x0) : xm + Math.sqrt((Math.min(g, 300) - 25) / 275) * (x1 - xm));
  const Y = c => (c >= 1 ? ym - (Math.min(c, 3) - 1) / 2 * (ym - y0) : ym + (1 - Math.max(c, -3)) / 4 * (y1 - ym));
  const cl = (v, a, b) => Math.max(a, Math.min(b, v)), f1 = v => v.toFixed(1);
  const ok = m => m && egpF(m.g_rev) && egpF(m.cash_v);
  const pts = EGP_EX.map(s => ix.by.get(s)).filter(m => ok(m) && m !== cur);
  if (ok(cur)) pts.push(cur);
  const P = [];
  pts.forEach(m => {                                 // two dots on one spot (e.g. both capped at +300%): step the later one left
    const p = { m, x: cl(X(m.g_rev), x0 + 8, x1 - 8), y: cl(Y(m.cash_v), y0 + 8, y1 - 8) };
    for (let k = 0; k < 8 && P.some(o => Math.hypot(o.x - p.x, o.y - p.y) < 12); k++) p.x -= 14;
    P.push(p);
  });
  const boxes = P.map(p => [p.x - 7, p.y - 7, p.x + 7, p.y + 7]);
  const hit = c => boxes.some(b => c[0] < b[2] && c[2] > b[0] && c[1] < b[3] && c[3] > b[1]);
  let dots = '', labs = '';
  P.forEach(p => {
    const me = p.m === cur, lab = `${egpGdName(p.m)} · ${egpGdWhy(p.m)}`, w = lab.length * 6.1 + 4, left = p.x > xm + (x1 - xm) * 0.5;
    const lx = left ? p.x - 10 : p.x + 10, bx = ly => [left ? lx - w : lx, ly - 10, left ? lx : lx + w, ly + 3];
    let ly = p.y + 4;
    for (const d of [0, 13, -13, 26, -26, 39]) { if (!hit(bx(p.y + 4 + d))) { ly = p.y + 4 + d; break; } }
    boxes.push(bx(ly));
    dots += `<circle cx="${f1(p.x)}" cy="${f1(p.y)}" r="${me ? 7 : 5.5}" style="fill:${EGP_VC[p.m.v] || 'var(--muted)'}"${me ? ' class="me"' : ''}/>`;
    labs += `<text x="${f1(lx)}" y="${f1(ly)}"${left ? ' text-anchor="end"' : ''}${me ? ' class="me"' : ''}>${egpX(lab)}</text>`;
  });
  const q = (x, y, w, h, c) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" class="${c}"/>`;
  const tt = (x, y, a, t, s) => `<text x="${x}" y="${y}"${a ? ` text-anchor="${a}"` : ''}><tspan class="qt">${t}</tspan><tspan class="qs"> · ${s}</tspan></text>`;
  const svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Sales growth against operating cash per unit of profit, split at +25% and 1×">
    ${q(x0, y0, xm - x0, ym - y0, 'q0')}${q(xm, y0, x1 - xm, ym - y0, 'q1')}${q(x0, ym, xm - x0, y1 - ym, 'q2')}${q(xm, ym, x1 - xm, y1 - ym, 'q3')}
    ${tt(x0, y0 - 10, '', 'Steady', 'slow sales, cash arrives')}${tt(x1, y0 - 10, 'end', 'Real growth', 'fast sales, cash arrives')}
    ${tt(x0, y1 + 32, '', 'Weakest', 'slow sales, no cash')}${tt(x1, y1 + 32, 'end', 'Find the gap', 'fast sales, cash missing')}
    <text x="${x0 - 5}" y="${y0 + 4}" text-anchor="end" class="tk">3×</text><text x="${x0 - 5}" y="${ym + 4}" text-anchor="end" class="tk">1×</text><text x="${x0 - 5}" y="${y1}" text-anchor="end" class="tk">−3×</text>
    <text x="${x0}" y="${y1 + 13}" class="tk">−40%</text><text x="${xm}" y="${y1 + 13}" text-anchor="middle" class="tk">+25%</text><text x="${x1}" y="${y1 + 13}" text-anchor="end" class="tk">+300%</text>
    ${dots}${labs}</svg>`;
  const miss = cur && !ok(cur) ? `<div class="egp-gd-note">${egpX(egpGdName(cur))} is not on the map: ${cur.st && cur.st.cash === 'n' ? 'no 12-month profit to turn into cash' : 'sales growth or cash flow missing'}.</div>` : '';
  const lg = ['real', 'watch', 'stretched', 'artificial'].map(v => `<span><i style="background:${EGP_VC[v]}"></i>${egpX(egpVL(v))}</span>`).join('');
  return `<div class="egp-gd-map">${svg}</div><div class="egp-gd-lg">${lg}<span class="muted">across: sales growth y/y · up: 12-month operating cash ÷ profit${cur && ok(cur) ? ' · ringed = this company' : ''}</span></div>${miss}`;
}
function egpGuideHtml(mode, cur, noMix) {          // noMix: the Gap board's By market chip carries the mix
  const ix = EGP.idx, S = egpGdStats(), why = {};
  ix.tests.forEach(t => { why[t.id] = t.why; });
  const steps = EGP_STEPS[mode] || EGP_STEPS.co;
  const stepH = `<div class="egp-gd-steps">${steps.map((s, i) => `<div><b>${i + 1} · ${s[0]}</b>${s[1]}</div>`).join('<i class="ar" aria-hidden="true">→</i>')}</div>`;
  const brdH = mode === 'brd' ? `<div class="egp-gd-note"><b>Most stretched growth</b> ranks red × 3 + watch among companies with sales +10% or more and $2B+ market cap — a ranking aid, not a rating. A column name sorts; its ▾ filters (ticks in one menu = OR, across menus = AND); the verdict cards filter too. The Board lists the first ${EGP_LIM} rows in the chosen order (Show more adds ${EGP_STEP}) and pins the open company on top when it sits further down; each row is one line — hover the company for its full name, sector and market.</div>` : '';
  const fams = `<div class="egp-gd-fams">${EGP_FAM.map(([h, ts]) => `<div class="fam"><div class="fh">${h}</div>${ts.map(t => `<div class="tr"${why[t] ? ` data-tip="${egpX(why[t])}"` : ''}><span class="tn">${egpX(EGP_SHORT[t] || t)}</span><span class="sc">${egpGdTag(t, S)}</span><span class="rl">${egpX(EGP_RULE[t] || '')}</span></div>`).join('')}</div>`).join('')}</div>`;
  const lad = `<div class="egp-gd-lad">${EGP_LAD.map(([v, r]) => `<div><span class="chip ${EGP_VCHIP[v] || 'chip-grey'}">${egpX(v === 'thin' ? 'Thin' : egpVL(v))}</span><span>${r}</span></div>`).join('')}</div>`;
  const grp = {};
  Object.keys(S.nT).forEach(k => { (grp[S.nT[k]] = grp[S.nT[k]] || []).push(egpGdMk(k)); });
  const cnt = Object.keys(grp).map(Number).sort((a, b) => b - a).map(n => `${grp[n].join(' ')} ${n}`).join(' · ');
  const cmp = `<div class="egp-gd-cmp">${EGP_CMP.concat([['Count the tests run', cnt]]).map(([h, s]) => `<div><b>${h}</b>${egpX(s)}</div>`).join('')}</div>`;
  const art = k => (S.mk[k].v.artificial || 0) / S.mk[k].n;
  const mix = `<div class="egp-gd-mk">${Object.keys(S.mk).sort((a, b) => art(b) - art(a)).map(k => {
    const o = S.mk[k];
    const seg = ['real', 'watch', 'stretched', 'artificial'].filter(v => o.v[v]).map(v => `<i style="width:${(o.v[v] / o.n * 100).toFixed(1)}%;background:${EGP_VC[v]}" data-tip="${egpX(egpVL(v))}: ${o.v[v].toLocaleString()}"></i>`).join('');
    return `<span>${egpX(k)} · ${o.n.toLocaleString()} · ${S.nT[k]} tests</span><span class="bar">${seg}</span><b>${(art(k) * 100).toFixed(1)}%</b>`;
  }).join('')}</div>`;
  const H = t => `<div class="egp-gd-h">${t}</div>`;
  return `<div class="egp-gd">
    <div>${H(mode === 'brd' ? 'Read the board in 4 steps' : 'Read a company in 3 steps')}${stepH}${brdH}</div>
    ${egpGdGap()}
    <div>${H('The 12 tests · hover a test for what it catches')}${fams}</div>
    <div>${H('Verdict = count the dots')}${lad}</div>
    <div>${H('Compare companies · where each sits, and why')}${egpGdMap(cur)}${cmp}</div>
    ${noMix ? '' : `<div>${H('Verdict mix by market · right = share flagged balance-sheet growth')}${mix}</div>`}
    <p class="egp-src">Source: ${egpX(ix.src)} · built ${egpDate(ix.as_of)}${ix.offline ? ' · partial build: some balance-sheet items are not loaded yet' : ''}</p>
  </div>`;
}
function egpHowHtml(m) { return egpFold('How to read', egpGuideHtml('co', m || null), 'gaps.how'); }

/* ═══════════════════ page: Gap board (every tested company) ═══════════════════ */
const EGP_COLS = [
  { k: 'co', lab: 'Company', kind: 'co', dd: 1, key: m => String(m.n || m.s).toLowerCase(), tip: 'Company and GICS sector — find by name, or pick sectors' },
  { k: 'v', lab: 'Verdict', kind: 'v', key: m => (m.r * 3 + m.a) * 1e5 + Math.min(egpF(m.mc) ? m.mc : 0, 99999), tip: 'Backed by cash · Watch · Stretched · Balance-sheet growth — sorted worst first: red tests × 3 + watch tests, then size' },
  { k: 'g_rev', lab: 'Sales y/y', kind: 'num', unit: '%', cap: 100, dv: true, pre: [['≥ 10%', 10, null], ['≥ 25%', 25, null], ['≥ 50%', 50, null], ['falling', null, 0]], tip: 'Sales growth, latest quarter vs a year earlier (TradingView)' },
  { k: 'rec_gap', lab: 'Rec gap', kind: 'num', unit: 'pp', cap: 60, dv: true, t: 'rec', pre: [['> 15 pp', 15, null], ['> 30 pp', 30, null], ['below 0', null, 0]], tip: 'Receivables growth minus sales growth, in percentage points: above 0 = customers owe more, faster than sales grow' },
  { k: 'inv_gap', lab: 'Inv gap', kind: 'num', unit: 'pp', cap: 60, dv: true, t: 'inv', pre: [['> 15 pp', 15, null], ['> 30 pp', 30, null], ['below 0', null, 0]], tip: 'Inventory growth minus sales growth, in percentage points: above 0 = stock piling up faster than sales' },
  { k: 'vfin_v', lab: 'Cust. financing', kind: 'num', unit: '%', cap: 30, t: 'vfin', pre: [['≥ 5%', 5, null], ['≥ 10%', 10, null], ['≥ 20%', 20, null]], tip: 'Customer financing receivables as % of 12-month sales' },
  { k: 'cash_v', lab: 'Cash / profit', kind: 'num', unit: '×', cap: 2, t: 'cash', pre: [['< 0.5×', null, 0.5], ['< 1×', null, 1], ['≥ 1×', 1, null]], tip: '12-month operating cash ÷ 12-month net income: under 1× = profit not turning into cash' },
  { k: 'gw_v', lab: 'Goodwill', kind: 'num', unit: '%', cap: 80, t: 'gw', pre: [['≥ 30%', 30, null], ['≥ 50%', 50, null]], tip: 'Goodwill + intangibles as % of total assets' },
  { k: 'obs_v', lab: 'Commitments', kind: 'num', unit: '%', cap: 50, t: 'obs', pre: [['≥ 10%', 10, null], ['≥ 25%', 25, null]], tip: 'Purchase obligations + guarantees (off the balance sheet) as % of 12-month sales' },
  { k: 'rpo_x', lab: 'Backlog', kind: 'num', unit: '×', cap: 3, pre: [['≥ 0.5×', 0.5, null], ['≥ 1×', 1, null], ['≥ 2×', 2, null]], tip: 'Backlog (remaining performance obligations) ÷ 12-month sales' },
  { k: 'capx_v', lab: 'Capex cover', kind: 'num', unit: '×', cap: 2, t: 'capx', pre: [['< 0.8×', null, 0.8], ['< 1×', null, 1], ['≥ 1×', 1, null]], tip: '12-month operating cash ÷ 12-month capex — below 1× the build costs more than operations bring in' },
  { k: 'tests', lab: 'Tests', kind: 'st', key: m => m.r * 3 + m.a, tip: 'The 12 tests in order — receivables, unbilled, inventory, customer financing, payables, cash vs profit, deferred revenue, goodwill, commitments, bad-debt reserve, gross margin, capex funding. Red flag · watch · clean · hollow = not applicable' },
  { k: 'mc', lab: 'Mkt cap', kind: 'num', unit: '$B', pre: [['≥ $1B', 1, null], ['≥ $10B', 10, null], ['≥ $100B', 100, null], ['< $1B', null, 1]], tip: 'Market capitalisation, US$' },
];
const egpCol = k => EGP_COLS.find(c => c.k === k);
const egpBlankF = () => ({ v: [], sec: [], mkt: [], q: '', num: {}, st: {} });
const EGP_LIM = 40, EGP_STEP = 100;               // Board rows shown before "Show more", and how many each click adds
const EGP_SUBS = [['brd', 'Board'], ['top', 'Most stretched'], ['mk', 'By market']];   // the board's one chip line
function egpBrd() {
  if (EGP.brd) return EGP.brd;
  let s = null;
  try { s = JSON.parse(localStorage.getItem(EGP_LS) || 'null'); } catch (e) { s = null; }
  s = egpO(s);
  const f = egpO(s.f), num = {}, st = {};
  Object.entries(egpO(f.num)).forEach(([k, v]) => { if (egpCol(k) && Array.isArray(v) && v.length === 2 && (egpF(v[0]) || egpF(v[1]))) num[k] = [egpF(v[0]) ? v[0] : null, egpF(v[1]) ? v[1] : null]; });
  Object.entries(egpO(f.st)).forEach(([k, v]) => { const a = egpA(v).filter(x => typeof x === 'string' && EGP_ST[x]); if (a.length) st[k] = a; });
  EGP.brd = {
    f: { v: egpA(f.v).filter(x => EGP_V[x]), sec: egpA(f.sec).filter(x => typeof x === 'string'), mkt: egpA(f.mkt).filter(x => typeof x === 'string'), q: typeof f.q === 'string' ? f.q : '', num: s.f ? num : { mc: [1, null] }, st },
    sort: egpCol(s.sort) ? s.sort : 'v', dir: s.dir === 1 ? 1 : -1, menu: null, lim: EGP_LIM,
    view: EGP_SUBS.some(x => x[0] === s.view) ? s.view : 'brd',
  };
  return EGP.brd;
}
function egpSave() { const B = EGP.brd; if (!B) return; try { localStorage.setItem(EGP_LS, JSON.stringify({ f: B.f, sort: B.sort, dir: B.dir, view: B.view })); } catch (e) { /* storage blocked: lasts for this visit */ } }
function egpPass(m, B, skip) {
  const f = B.f;
  if (skip !== 'v' && f.v.length && !f.v.includes(m.v)) return false;
  if (skip !== 'sec' && f.sec.length && !f.sec.includes(m.sec)) return false;
  if (skip !== 'mkt' && f.mkt.length && !f.mkt.includes(m.mkt)) return false;
  if (skip !== 'q' && f.q && !m.hay.includes(f.q.trim().toLowerCase())) return false;
  for (const k in f.num) {
    if ('num:' + k === skip) continue;
    const [lo, hi] = f.num[k], v = m[k];
    if (!egpF(v) || (lo !== null && v < lo) || (hi !== null && v >= hi)) return false;
  }
  for (const t in f.st) { if ('st:' + t !== skip && !f.st[t].includes(m.st[t] || 'n')) return false; }
  return true;
}
function egpUnitTxt(c, v) { return c.unit === '$B' ? (v >= 1000 ? `$${+(v / 1000).toFixed(1)}T` : `$${v}B`) : c.unit === 'pp' ? `${egpSg(v, 0)} pp` : c.unit === '×' ? `${v}×` : `${v}%`; }
function egpRangeTxt(c, r) {
  const [lo, hi] = r;
  return lo !== null && hi !== null ? `${egpUnitTxt(c, lo)} to ${egpUnitTxt(c, hi)}` : lo !== null ? `≥ ${egpUnitTxt(c, lo)}` : `< ${egpUnitTxt(c, hi)}`;
}
function egpColOn(c, B) {
  const f = B.f;
  return c.kind === 'co' ? !!(f.sec.length || f.mkt.length || f.q) : c.kind === 'v' ? !!f.v.length : c.kind === 'st' ? !!Object.keys(f.st).length : !!f.num[c.k];
}
function egpScore(m) { return m.r * 3 + m.a; }
function egpWorst(m, k) { return ['r', 'a'].flatMap(s => EGP.idx.tests.filter(t => m.st[t.id] === s).map(t => EGP_SHORT[t.id] || t.label)).slice(0, k); }
function egpCoChip(m, cls) {
  const nm = egpShortName(m.n || m.s);
  return egpInIdx(m.s) ? `<a data-cvgo="${egpX(m.s)}" class="egp-co${cls ? ' ' + cls : ''}"><b>${egpX(egpSym(m.s))}</b> ${egpX(nm)}</a>`
    : `<span class="egp-co off${cls ? ' ' + cls : ''}" data-tip="${egpX(m.s)} is not on the Cockpit"><b>${egpX(m.s)}</b> ${egpX(nm)}</span>`;
}
/* 2026-11-28 short board (owner: "shorten them"; was 6,900 px at 1440×900): one verdict line with "How to read" folded
   beside it · a row of KPI cards (companies under the filters, the four verdicts — they filter the Board — and the open
   company) · one chip line: Board (the matrix: the first 40 rows in the chosen order + Show more, every row one line, the
   open company pinned on top when it sits further down) · Most stretched (the ranked shortlist) · By market (the mix). */
function egpBoardHtml() {
  if (EGP.idx === undefined) { egpLoadIdx().then(() => egpRepaint('gapb')); return egpSkel('Loading the gap board…'); }
  if (!EGP.idx || !EGP.idx.rows.length) return '<div class="egp-root"><section class="cv-card"><p class="cv-note">The gap board is not built yet.</p></section></div>';
  const B = egpBrd(), base = EGP.idx.rows.filter(m => egpPass(m, B, 'v')), brd = B.view !== 'top' && B.view !== 'mk';
  const shown = brd ? egpTry(() => egpShown(B), []) : null;
  const view = B.view === 'top' ? egpTry(() => egpTopHtml(), '') : B.view === 'mk' ? egpTry(() => egpMkHtml(B), '') : egpTry(() => egpMatrixHtml(B, shown), '');
  return `<div class="egp-root egp-brd">${egpTry(() => egpVerdictHtml(B, base), '')}${egpTry(() => egpKpisHtml(B, base), '')}${egpTry(() => egpSubsHtml(B, base, shown), '')}${view}</div>`;
}
const egpNf = B => Object.keys(B.f.num).length + Object.keys(B.f.st).length + B.f.sec.length + B.f.mkt.length + (B.f.q ? 1 : 0);   // filters besides the verdict
const egpPc = (c, n) => (!n || !c ? '0%' : c / n < 0.01 ? '<1%' : Math.round(c / n * 100) + '%');
const egpPlain = h => String(h).replace(/<[^>]+>/g, '').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
function egpTopPool() {                            // Most stretched growth: sales +10% or more, $2B+, failing a test — red × 3 + watch
  const ix = EGP.idx;
  if (EGP.top && EGP.top.ix === ix) return EGP.top.list;
  const list = ix.rows.filter(m => egpF(m.g_rev) && m.g_rev >= 10 && egpF(m.mc) && m.mc >= 2 && egpScore(m) > 0)
    .sort((a, b) => egpScore(b) - egpScore(a) || (b.mc || 0) - (a.mc || 0) || a.s.localeCompare(b.s)).slice(0, 12);
  EGP.top = { ix, list };
  return list;
}
function egpMeWhy() {                              // why the open company has no row, in a few words
  const ix = EGP.idx, reg = EGP.meR;
  if (Array.isArray(ix.fin) && ix.fin.includes(EGP.meS)) return 'a lender: the tests do not fit';
  if (!reg || reg === 'United States') return 'no US-GAAP balance sheet in SEC XBRL';
  return ['Japan', 'Taiwan', 'Korea', 'Hong Kong'].includes(reg) ? 'too little statement data' : 'its market is not tested yet';
}
const egpRedTxt = m => `${m.r} red flag${m.r === 1 ? '' : 's'} · ${m.a} watch`;
/* the one verdict line: how much growth sits on balance sheets, the most stretched fast growers, the open company */
function egpVerdictHtml(B, base) {
  const ix = EGP.idx, N = base.length, art = base.filter(m => m.v === 'artificial').length, str = base.filter(m => m.v === 'stretched').length;
  const k = art ? Math.round(N / art) : 0, top = egpTopPool().slice(0, 3).map(m => `<b>${egpX(egpSym(m.s))}</b>`);
  const mm = EGP.me ? ix.by.get(EGP.me) : null;
  const me = EGP.meS ? ` · <b>${egpX(egpSym(EGP.meS))}</b>: ${mm ? `${egpX(egpVL(mm.v))} (${egpRedTxt(mm)})` : `not tested (${egpX(egpMeWhy())})`}` : '';
  const line = N
    ? `Of <b>${N.toLocaleString('en-US')}</b> ${egpNf(B) ? 'companies under the filters' : 'tested companies'}, <b>${egpPc(art, N)}</b> show ${egpX(egpVL('artificial').toLowerCase())}${k >= 2 ? ` (1 in ${k})` : ''} and <b>${egpPc(str, N)}</b> ${egpX(egpVL('stretched').toLowerCase())} growth${top.length ? ` · most stretched fast growers: ${top.join(' · ')}` : ''}${me}`
    : `No tested company passes these filters${me}`;
  const how = `<p class="egp-how-p">Every tested company (US from SEC filings; Taiwan from MOPS filings; Japan, Korea and Hong Kong from TradingView statements, 6 of 12 tests): is its growth carried by cash, or by receivables, inventory, customer financing, supplier credit or acquisitions? Click a row for that company's Growth quality page.</p>${egpGuideHtml('brd', null, true)}`;
  return `<div class="egp-vline"><p data-tip="${egpX(egpPlain(line))}">${line}</p><details class="cv-more egp-how" data-egp-fold="bhow"${EGP.fold.bhow ? ' open' : ''}><summary>How to read</summary><div class="cv-more-b">${how}</div></details></div>`;
}
/* KPI cards: companies under the filters · the four verdicts (click = only these on the Board) · the open company */
function egpKpisHtml(B, base) {
  const ix = EGP.idx, N = base.length || 1, nf = egpNf(B);
  const tested = `<div class="egp-kc" data-tip="${egpX(`${ix.n.toLocaleString('en-US')} companies tested in US, Japan, Taiwan, Korea and Hong Kong${nf ? `; ${base.length.toLocaleString('en-US')} pass the filters (the verdict filter aside)` : ''}`)}"><span class="egp-kc-n">${base.length.toLocaleString('en-US')}</span><span class="egp-kc-l">${nf ? `of ${ix.n.toLocaleString('en-US')} tested · filtered` : 'companies tested'}</span><span class="egp-kc-s">built ${egpDate(ix.as_of)}</span></div>`;
  const tiles = EGP_VORD.map(v => {
    const c = base.filter(m => m.v === v).length, on = B.f.v.length === 1 && B.f.v[0] === v, sh = c / N * 100;
    return `<button type="button" class="egp-vt v-${v}${on ? ' on' : ''}" data-egp-vt="${v}" aria-pressed="${on}" data-tip="${egpX(egpVRule(v) + ' — click to show only these on the Board')}"><span class="egp-vt-n">${c.toLocaleString('en-US')}</span><span class="egp-vt-l">${egpX(egpVL(v))}</span><span class="egp-vt-b"><i style="width:${Math.max(c ? 1.5 : 0, sh).toFixed(1)}%"></i></span><span class="egp-vt-p">${sh < 1 && c ? '<1' : Math.round(sh)}%</span></button>`;
  }).join('');
  return `<div class="egp-kpis">${tested}${tiles}${egpMeCard()}</div>`;
}
function egpMeCard() {
  if (!EGP.meS) return '';
  const sym = egpX(egpSym(EGP.meS)), m = EGP.me ? EGP.idx.by.get(EGP.me) : null;
  if (!m) return `<div class="egp-kc egp-kme" data-tip="${sym} is not on the gap board: ${egpX(egpMeWhy())}"><span class="egp-kc-n">${sym}</span><span class="egp-kc-l">not tested</span><span class="egp-kc-s">${egpX(egpMeWhy())}</span></div>`;
  const go = egpInIdx(EGP.meS), worst = egpWorst(m, 2), via = EGP.me !== EGP.meS ? ` · tested as ${egpX(egpSym(EGP.me))}` : '';
  const inner = `<span class="egp-kc-n">${sym}</span><span class="egp-kc-l"><span class="chip ${(EGP_V[m.v] || ['', 'chip-grey'])[1]}">${egpX(egpVL(m.v))}</span> ${egpRedTxt(m)}</span><span class="egp-kc-s">${worst.length ? `${egpX(worst.join(' · '))} · ` : ''}${go ? 'its Growth quality →' : 'the open company'}${via}</span>`;
  const tip = `${egpSym(EGP.meS)}: ${egpVL(m.v)} — ${egpRedTxt(m)}${m.end ? `, balance sheet ${egpDate(m.end)}` : ''}${go ? '. Click for its Growth quality page' : ''}`;
  return go ? `<a class="egp-kc egp-kme v-${egpX(m.v)}" data-cvgo="${egpX(EGP.meS)}" data-tip="${egpX(tip)}">${inner}</a>` : `<div class="egp-kc egp-kme v-${egpX(m.v)}" data-tip="${egpX(tip)}">${inner}</div>`;
}
/* one chip line under the cards; the Board's count + filter pills sit on its right */
const EGP_SUBTIP = {
  brd: 'Every tested company under the filters, one row each: a column name sorts, its ▾ filters, a row opens the company',
  top: 'Fast growers that fail a test: sales +10% or more and $2B+ market cap, ranked red tests × 3 + watch (all tested companies)',
  mk: 'The verdict mix in each market, under the filters other than Market — click a market to show only it on the Board',
};
function egpSubsHtml(B, base, shown) {
  const nb = shown ? shown.length : B.f.v.length ? base.filter(m => B.f.v.includes(m.v)).length : base.length;
  const n = { brd: nb.toLocaleString('en-US'), top: String(egpTopPool().length || ''), mk: String(new Set(EGP.idx.rows.map(m => m.mkt)).size) };
  const seg = EGP_SUBS.map(([id, lab]) => `<button type="button" role="tab" data-egp-sub="${id}" class="${B.view === id ? 'on' : ''}" aria-selected="${B.view === id}" data-tip="${egpX(EGP_SUBTIP[id])}">${lab}${n[id] ? `<span class="n">${n[id]}</span>` : ''}</button>`).join('');
  return `<div class="egp-subrow"><div class="cmp-seg egp-subs" role="tablist" aria-label="Gap board views">${seg}</div>${shown ? egpBarHtml(B, shown.length) : ''}</div>`;
}
function egpBarHtml(B, n) {
  const all = EGP.idx.rows.length, P = egpPills(B), mm = EGP.me ? EGP.idx.by.get(EGP.me) : null;
  const out = mm && !egpPass(mm, B, null) ? `<span class="egp-out" data-tip="The open company does not pass these filters — remove a pill to see its row">${egpX(egpSym(EGP.meS || mm.s))} is outside these filters</span>` : '';
  return `<div class="egp-cbar"><span class="egp-cn"><b>${n.toLocaleString('en-US')}</b>${n < all ? ` of ${all.toLocaleString('en-US')}` : ''} companies</span>${P.html}${P.n > 1 ? '<button type="button" class="egp-pill x" data-egp-unf="*">✕ Clear all</button>' : ''}${out}<span class="egp-hint">column name sorts · ▾ filters · row opens the company</span></div>`;
}
/* Most stretched: the ranked shortlist (it was beside the verdict tiles) */
function egpTopHtml() {
  const pool = egpTopPool();
  const sl = pool.length ? `<ol class="egp-sl">${pool.map((m, k) => `<li data-egp-row="${egpX(m.s)}"><span class="egp-rk">${k + 1}</span>${egpCoChip(m, 'egp-rc v-' + m.v)}<span class="egp-why" data-tip="${egpX(`${m.r} red · ${m.a} watch: ${egpWorst(m, 11).join(', ')}`)}"><b>${egpGrowth(m.g_rev)}</b> sales · ${egpX(egpWorst(m, 2).join(' · '))}</span></li>`).join('')}</ol>` : '<p class="cv-note">No company growing 10%+ with $2B+ market cap fails a test.</p>';
  return `<section class="cv-card egp-sls"><div class="blg-head"><h3>Most stretched growth <span class="muted">— sales +10% or more, $2B+ market cap, ranked red tests × 3 + watch</span></h3><span class="muted egp-asof">all tested companies · built ${egpDate(EGP.idx.as_of)}</span></div>${sl}</section>`;
}
/* By market: the verdict mix per market under the filters other than Market (it was in the How to read guide) */
function egpMkHtml(B) {
  const S = egpGdStats(), mk = {}, nt = EGP.idx.tests.length;
  EGP.idx.rows.filter(m => egpPass(m, B, 'mkt')).forEach(m => { const o = mk[m.mkt] || (mk[m.mkt] = { n: 0, v: {} }); o.n++; o.v[m.v] = (o.v[m.v] || 0) + 1; });
  const ks = Object.keys(mk).sort((a, b) => mk[b].n - mk[a].n || a.localeCompare(b)), tot = ks.reduce((s, k) => s + mk[k].n, 0);
  const rows = ks.map(k => {
    const o = mk[k], on = B.f.mkt.includes(k);
    const seg = EGP_VORD.filter(v => o.v[v]).map(v => `<i style="width:${(o.v[v] / o.n * 100).toFixed(1)}%;background:${EGP_VC[v]}" data-tip="${egpX(`${egpVL(v)}: ${o.v[v].toLocaleString('en-US')} (${egpPc(o.v[v], o.n)})`)}"></i>`).join('');
    const cell = v => { const c = o.v[v] || 0; return `<td class="egp-mkn${v === 'artificial' && c ? ' r' : ''}"><b>${c.toLocaleString('en-US')}</b> <span class="muted">${egpPc(c, o.n)}</span></td>`; };
    return `<tr data-egp-mk="${egpX(k)}" class="${on ? 'on' : ''}" data-tip="${egpX(`${on ? 'Click to drop' : 'Click to show only'} ${k} on the Board`)}"><td class="egp-mkk"><b>${egpX(k)}</b></td><td class="egp-mkn"><b>${o.n.toLocaleString('en-US')}</b></td><td class="egp-mkn">${S.nT[k] ? `${S.nT[k]} of ${nt}` : '—'}</td><td class="egp-mkb"><span class="egp-mkbar">${seg}</span></td>${EGP_VORD.map(cell).join('')}</tr>`;
  }).join('');
  const th = [['Market', ''], ['Companies', 'egp-mkn'], ['Tests run', 'egp-mkn'], ['Verdict mix', '']].concat(EGP_VORD.map(v => [egpVL(v), 'egp-mkn'])).map(([h, c]) => `<th${c ? ` class="${c}"` : ''}>${egpX(h)}</th>`).join('');
  return `<section class="cv-card egp-mks"><div class="blg-head"><h3>Verdict mix by market <span class="muted">— ${tot.toLocaleString('en-US')} companies under the filters other than Market · click a market for its Board</span></h3><span class="muted egp-asof" data-tip="A test counts as run in a market when it applies to at least 2% of its companies (and 5 or more)">tests run = apply to 2%+ of a market</span></div>
    ${rows ? `<div class="blg-scroll"><table class="egp-mkt"><thead><tr>${th}</tr></thead><tbody>${rows}</tbody></table></div>` : '<p class="cv-note">No company passes these filters — remove a filter on the Board.</p>'}</section>`;
}
function egpNumCell(c, m) {
  const v = m[c.k];
  if (!egpF(v)) return '<td class="b"><span class="muted">—</span></td>';
  const s = c.t ? m.st[c.t] : '', tone = s === 'r' ? 'r' : s === 'a' ? 'a' : c.k === 'g_rev' && v < 0 ? 'm' : '';
  let txt;
  if (c.k === 'g_rev') txt = egpSg(v, 0) + '%';
  else if (c.unit === 'pp') txt = egpSg(v, 0);
  else if (c.unit === '×') txt = (Math.abs(v) >= 100 ? '>99' : egpSg(v, Math.abs(v) >= 10 ? 0 : 2).replace(/^\+/, '')) + '×';
  else if (c.unit === '$B') txt = egpMc(v);
  else txt = v.toFixed(v < 10 ? 1 : 0) + '%';
  let bar;
  if (c.dv) { const w = Math.min(50, Math.abs(v) / c.cap * 50); bar = `<span class="egp-ib dv"><i class="z"></i><i class="b ${tone}" style="${v < 0 ? 'right' : 'left'}:50%;width:${w.toFixed(1)}%"></i></span>`; }
  else { const w = c.unit === '$B' ? Math.max(0, Math.min(100, Math.log10(Math.max(v, 0.1) * 10) / Math.log10(60000) * 100)) : Math.max(0, Math.min(100, v / c.cap * 100)); bar = `<span class="egp-ib"><i class="b ${tone}" style="width:${w.toFixed(0)}%"></i></span>`; }
  return `<td class="b"><span class="egp-num ${tone}">${egpX(txt)}</span>${bar}</td>`;
}
function egpRowHtml(m, rank) {                     // one line per company (its full name, sector and market on hover); rank = pinned
  const me = m.s === EGP.me || (typeof EDD === 'object' && EDD && EDD.S && EDD.S.symbol === m.s), go = egpInIdx(m.s), V = EGP_V[m.v] || ['—', 'chip-grey'];
  const cells = EGP_COLS.map(c => {
    if (c.kind === 'co') {
      const sub = `${m.sec}${m.mkt !== 'US' ? ` · ${m.mkt}` : ''}`;
      return `<td class="n" data-tip="${egpX(`${m.n || m.s} · ${sub}`)}">${rank ? `<span class="egp-pinr" data-tip="${egpX(`#${rank.toLocaleString('en-US')} in this order — pinned on top while it sits past the first rows`)}">#${rank.toLocaleString('en-US')}</span>` : ''}${egpCoChip(m)}<span class="muted sm egp-sec">${egpX(sub)}</span></td>`;
    }
    if (c.kind === 'v') return `<td class="vd"><span class="chip ${V[1]}" data-tip="${egpX(`${m.r} red · ${m.a} watch${m.end ? ` · balance sheet ${egpDate(m.end)}` : ''}`)}">${egpX(egpVL(m.v))}</span></td>`;
    if (c.kind === 'st') return `<td class="egp-ds">${EGP.idx.tests.map(t => { const s = m.st[t.id] || 'n'; return `<i class="egp-d ${s}" data-tip="${egpX(`${t.label}: ${EGP_ST[s][0]}`)}"></i>`; }).join('')}</td>`;
    return egpNumCell(c, m);
  }).join('');
  const cls = [go ? '' : 'off', me ? 'me' : '', rank ? 'egp-pin' : ''].filter(Boolean).join(' ');
  return `<tr data-egp-row="${egpX(m.s)}" class="${cls}">${cells}</tr>`;
}
function egpPills(B) {
  const f = B.f, out = [];
  const pill = (id, lab) => out.push(`<button type="button" class="egp-pill" data-egp-unf="${egpX(id)}" data-tip="click to remove this filter">${lab} <i>✕</i></button>`);
  if (f.v.length) pill('v', `Verdict: ${egpX(f.v.map(egpVL).join(', '))}`);
  if (f.sec.length) pill('sec', `Sector: ${egpX(f.sec.slice(0, 2).join(', ') + (f.sec.length > 2 ? ` +${f.sec.length - 2}` : ''))}`);
  if (f.mkt.length) pill('mkt', `Market: ${egpX(f.mkt.join(', '))}`);
  if (f.q) pill('q', `Name: “${egpX(f.q)}”`);
  Object.entries(f.num).forEach(([k, r]) => { const c = egpCol(k); if (c) pill('num:' + k, `${egpX(c.lab)} ${egpX(egpRangeTxt(c, r))}`); });
  Object.entries(f.st).forEach(([t, a]) => pill('st:' + t, `${egpX(EGP_SHORT[t] || t)}: ${egpX(a.map(s => EGP_ST[s][0]).join(', '))}`));
  return { html: out.join(''), n: out.length };
}
function egpShown(B) {                             // the Board's rows: every filter passed, in the chosen order
  const col = egpCol(B.sort) || EGP_COLS[1], key = col.key || (m => m[col.k]);
  const bad = x => x === null || x === undefined || (typeof x === 'number' && !isFinite(x));
  return EGP.idx.rows.filter(m => egpPass(m, B, null)).sort((a, b) => {
    const x = key(a), y = key(b), nx = bad(x), ny = bad(y);
    if (nx || ny) return nx && ny ? a.s.localeCompare(b.s) : nx ? 1 : -1;
    return (x > y ? 1 : x < y ? -1 : 0) * B.dir || (b.mc || 0) - (a.mc || 0) || a.s.localeCompare(b.s);
  });
}
function egpMatrixHtml(B, shown) {
  shown = shown || egpShown(B);
  const lim = Math.min(shown.length, B.lim || EGP_LIM);
  const th = EGP_COLS.map(c => {
    const on = egpColOn(c, B), so = B.sort === c.k, open = B.menu === c.k;
    return `<th data-col="${c.k}" class="${so ? 'on' : ''}"><span class="egp-thw"><button type="button" class="egp-thb" data-egp-sort="${c.k}" data-tip="${egpX(c.tip)}">${c.lab}${so ? `<i aria-hidden="true">${B.dir < 0 ? '▼' : '▲'}</i>` : ''}</button><button type="button" class="egp-thm${on ? ' on' : ''}${open ? ' open' : ''}" data-egp-menu="${c.k}" aria-haspopup="dialog" aria-expanded="${open}" aria-label="Filter: ${c.lab}">▾</button></span></th>`;
  }).join('');
  const mi = EGP.me ? shown.findIndex(m => m.s === EGP.me) : -1, pin = mi >= lim ? shown[mi] : null;   // the open company, when the order puts it further down
  const body = shown.length ? (pin ? egpRowHtml(pin, mi + 1) : '') + shown.slice(0, lim).map(m => egpRowHtml(m)).join('') : `<tr><td colspan="${EGP_COLS.length}" class="egp-empty">No company passes these filters — remove a pill above.</td></tr>`;
  const left = shown.length - lim, psym = pin ? egpX(egpSym(EGP.meS || pin.s)) : '';
  const note = `<span class="muted">showing ${lim.toLocaleString('en-US')} of ${shown.length.toLocaleString('en-US')}${pin ? ` · ${psym} (#${(mi + 1).toLocaleString('en-US')} in this order) pinned on top` : ''}</span>`;
  const more = left > 0 ? `<div class="egp-more"><button type="button" class="egp-pill" data-egp-lim="more" data-tip="Adds the next ${EGP_STEP} rows">Show more (${left.toLocaleString('en-US')})</button>${left > EGP_STEP ? '<button type="button" class="egp-pill x" data-egp-lim="all">Show all</button>' : ''}${note}</div>`
    : lim > EGP_LIM ? `<div class="egp-more"><button type="button" class="egp-pill x" data-egp-lim="less">Show the first ${EGP_LIM}</button><span class="muted">all ${shown.length.toLocaleString('en-US')} shown</span></div>` : '';
  const mc = B.menu && egpCol(B.menu);
  return `<section class="cv-card egp-mxs"><div class="blg-scroll"><table class="egp-mx"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>${more}${mc ? egpTry(() => egpMenuHtml(mc, B, EGP.idx.rows), '') : ''}</section>`;
}
function egpTicks(id, keys, sel, cnt, nm) {
  return keys.map(k => { const n = cnt.get(k) || 0; return `<label class="egp-cm-o${n ? '' : ' zero'}"><input type="checkbox" data-egp-tick="${id}" value="${egpX(k)}"${sel.includes(k) ? ' checked' : ''}><span>${egpX(nm ? nm(k) : k)}</span><i>${n}</i></label>`; }).join('');
}
function egpMenuHtml(c, B, all) {
  const f = B.f;
  let body = '';
  if (c.kind === 'co') {
    const pool = all.filter(m => egpPass(m, B, 'sec')), cnt = new Map(), mcnt = new Map();
    pool.forEach(m => cnt.set(m.sec, (cnt.get(m.sec) || 0) + 1));
    all.filter(m => egpPass(m, B, 'mkt')).forEach(m => mcnt.set(m.mkt, (mcnt.get(m.mkt) || 0) + 1));
    const mks = ['US', 'Japan', 'Taiwan', 'Korea', 'Hong Kong'].filter(k => all.some(m => m.mkt === k) || f.mkt.includes(k));
    const keys = [...new Set(all.map(m => m.sec).concat(f.sec))].sort((a, b) => (cnt.get(b) || 0) - (cnt.get(a) || 0) || a.localeCompare(b));
    body = `<div class="egp-cm-sec"><div class="egp-cm-lab">Name or ticker${f.q ? ' <button type="button" class="egp-cm-clr" data-egp-unf="q">clear</button>' : ''}</div><input type="search" class="egp-cm-find" data-egp-q value="${egpX(f.q)}" placeholder="find a company" aria-label="Find a company" autocomplete="off" spellcheck="false"></div>
      <div class="egp-cm-sec"><div class="egp-cm-lab">Market${f.mkt.length ? ' <button type="button" class="egp-cm-clr" data-egp-unf="mkt">clear</button>' : ''}</div><div class="egp-cm-opts">${egpTicks('mkt', mks, f.mkt, mcnt)}</div></div>
      <div class="egp-cm-sec"><div class="egp-cm-lab">Sector${f.sec.length ? ' <button type="button" class="egp-cm-clr" data-egp-unf="sec">clear</button>' : ''}</div><div class="egp-cm-opts long">${egpTicks('sec', keys, f.sec, cnt)}</div></div>`;
  } else if (c.kind === 'v') {
    const pool = all.filter(m => egpPass(m, B, 'v')), cnt = new Map();
    pool.forEach(m => cnt.set(m.v, (cnt.get(m.v) || 0) + 1));
    body = `<div class="egp-cm-sec"><div class="egp-cm-lab">Verdict${f.v.length ? ' <button type="button" class="egp-cm-clr" data-egp-unf="v">clear</button>' : ''}</div><div class="egp-cm-opts">${egpTicks('v', EGP_VORD.slice().reverse(), f.v, cnt, egpVL)}</div></div>`;
  } else if (c.kind === 'st') {
    const rows = EGP.idx.tests.map(t => {
      const pool = all.filter(m => egpPass(m, B, 'st:' + t.id)), sel = f.st[t.id] || [];
      const box = s => { const n = pool.filter(m => (m.st[t.id] || 'n') === s).length; return `<label class="egp-stb ${s}${n ? '' : ' zero'}" data-tip="${egpX(`${t.label}: ${EGP_ST[s][0]} (${n})`)}"><input type="checkbox" data-egp-st="${t.id}" value="${s}"${sel.includes(s) ? ' checked' : ''}><i class="egp-d ${s}"></i><em>${n}</em></label>`; };
      return `<div class="egp-str"><span class="egp-stl">${egpX(t.label)}${sel.length ? ` <button type="button" class="egp-cm-clr" data-egp-unf="st:${t.id}">clear</button>` : ''}</span>${['r', 'a', 'g', 'n'].map(box).join('')}</div>`;
    }).join('');
    body = `<div class="egp-cm-sec"><div class="egp-cm-lab">Show companies whose test is… <span class="muted">red · watch · clean · n/a</span></div><div class="egp-cm-opts long">${rows}</div></div>`;
  } else {
    const r = f.num[c.k] || [null, null];
    const pre = egpA(c.pre).map((p, i) => `<button type="button" class="egp-chipb${r[0] === p[1] && r[1] === p[2] ? ' on' : ''}" data-egp-pre="${c.k}:${i}">${egpX(p[0])}</button>`).join('');
    const u = c.unit === '$B' ? '$B' : c.unit;
    body = `<div class="egp-cm-sec"><div class="egp-cm-lab">Show${f.num[c.k] ? ` <button type="button" class="egp-cm-clr" data-egp-unf="num:${c.k}">clear</button>` : ''}</div><div class="egp-cm-row">${pre}</div>
      <div class="egp-cm-rng"><label>min <input type="number" step="any" data-egp-min="${c.k}" value="${r[0] === null ? '' : r[0]}" aria-label="Minimum ${egpX(c.lab)}"></label><label>max <input type="number" step="any" data-egp-max="${c.k}" value="${r[1] === null ? '' : r[1]}" aria-label="Maximum ${egpX(c.lab)}"></label><span class="muted">${egpX(u)} · max is exclusive · blank = none</span></div></div>`;
  }
  const so = B.sort === c.k;
  return `<div class="egp-cm${c.kind === 'st' ? ' egp-cm-w' : ''}" id="egp-cm" role="dialog" aria-label="Sort and filter: ${egpX(c.lab)}"><div class="egp-cm-h"><b>${egpX(c.lab)}</b><button type="button" class="egp-cm-x" data-egp-cm="close" aria-label="Close (Esc)">✕</button></div>
    <div class="egp-cm-def">${egpX(c.tip)}</div><div class="egp-cm-row"><button type="button" class="egp-chipb${so && B.dir > 0 ? ' on' : ''}" data-egp-cm="asc">↑ low → high</button><button type="button" class="egp-chipb${so && B.dir < 0 ? ' on' : ''}" data-egp-cm="desc">↓ high → low</button></div>${body}</div>`;
}
/* the column menu hangs under its header cell, inside the card but outside the table's scroll box */
function egpPlace(sec) {
  const B = EGP.brd, m = sec && sec.querySelector('#egp-cm');
  if (!m || !B || !B.menu) return;
  const th = sec.querySelector(`th[data-col="${B.menu}"]`);
  if (!th) return;
  const b = sec.getBoundingClientRect(), h = th.getBoundingClientRect();
  m.style.left = Math.max(0, Math.min(h.left - b.left, b.width - m.offsetWidth - 2)) + 'px';
  m.style.top = (h.bottom - b.top + 2) + 'px';
}
function egpBoardRepaint(focusSel, caret) {
  const root = document.querySelector('#cv-edd-more .egp-brd');
  if (!root || !EGP.idx) { egpRepaint('gapb'); return; }
  const tw = root.querySelector('.blg-scroll'), left = tw ? tw.scrollLeft : 0, ol = root.querySelector('#egp-cm .egp-cm-opts.long'), top = ol ? ol.scrollTop : 0;
  const tmp = document.createElement('div');
  tmp.innerHTML = egpTry(() => egpBoardHtml(), '');
  const nu = tmp.firstElementChild;
  if (!nu) return;
  root.replaceWith(nu);
  const tw2 = nu.querySelector('.blg-scroll'); if (tw2) tw2.scrollLeft = left;
  egpPlace(nu.querySelector('.egp-mxs'));
  const ol2 = nu.querySelector('#egp-cm .egp-cm-opts.long'); if (ol2) ol2.scrollTop = top;
  const fe = focusSel && nu.querySelector(focusSel);
  if (fe) { fe.focus({ preventScroll: true }); if (caret && typeof fe.setSelectionRange === 'function') { const n = fe.value.length; egpTry(() => fe.setSelectionRange(n, n)); } }
}

/* ═══════════════════ hooks called by company_earnings.js ═══════════════════ */
function egpNav(S, cnt, tip) {                     // fills the two page buttons' counts and tips
  if (!S || !egpWants()) return;
  if (EGP.idx === undefined && !EGP.navWait) { EGP.navWait = true; egpLoadIdx().then(() => { if (egpOn()) egpRepaint(null); }); }
  const ix = EGP.idx, sym = egpSym(S.symbol), key = ix ? egpKeyFor(S) : null, m = key ? ix.by.get(key) : null;
  cnt.gaps = m && m.r ? String(m.r) : '';
  cnt.gapb = ix ? String(ix.n) : '';
  tip.gaps = m ? `${sym}: ${egpVL(m.v)} — ${m.r} red · ${m.a} watch. Is the growth carried by cash or by the balance sheet? Twelve tests on its own statements against sales`
    : `${sym}: is the growth carried by cash or by the balance sheet? Twelve tests on the balance sheet (US, Japan, Taiwan, Korea, Hong Kong)`;
  tip.gapb = `Every tested company${ix ? ` (${ix.n.toLocaleString('en-US')})` : ''} in one matrix: which growth is backed by cash, and which by receivables, inventory, financing or acquisitions`;
}
/* the All companies tab's Gap board: which company is open (company_earnings.js eddBoardHtml calls this before painting) */
function egpSetMe(S, key) {
  const s = S && S.symbol ? S.symbol : null;
  if (EGP.brd && s !== EGP.meS) EGP.brd.lim = EGP_LIM;          // another company: back to the first rows
  EGP.meS = s; EGP.me = s ? key || null : null; EGP.meR = S && S.region ? S.region : null;
}
function egpRedraw() {
  if (typeof document === 'undefined') return;
  if (document.getElementById('egp-ixc')) egpTry(egpDrawIx);
  const sec = document.querySelector('#cv-edd-more .egp-mxs');
  if (sec) egpPlace(sec);
}

/* ═══════════════════ events (delegated, scoped to .egp-root) ═══════════════════ */
function egpOpen(sym, e, viaRow) {
  if (typeof EDD !== 'object' || !EDD) return;
  if (EDD.S && EDD.S.symbol === sym) {             // already open: just switch to its Growth quality page
    e.preventDefault(); e.stopPropagation();
    if (typeof eddGoPage === 'function') eddGoPage('gaps');
    return;
  }
  EDD.nextPg = 'gaps';
  if (viaRow && typeof cvGo === 'function') cvGo(sym);   // a chip's own [data-cvgo] is opened by the company layer
}
function egpCtl(el, B) {
  const d = el.dataset;
  if (d.egpSort) {
    const k = d.egpSort, c = egpCol(k);
    if (B.sort === k) B.dir = -B.dir; else { B.sort = k; B.dir = (c && c.dd) || -1; }
    B.menu = null; egpSave(); egpBoardRepaint(`th[data-col="${k}"] .egp-thb`); return;
  }
  if (d.egpMenu) { B.menu = B.menu === d.egpMenu ? null : d.egpMenu; egpBoardRepaint(B.menu ? '#egp-cm .egp-cm-x' : `th[data-col="${d.egpMenu}"] .egp-thm`); return; }
  if (d.egpCm) {
    if (d.egpCm === 'close') { const k = B.menu; B.menu = null; egpBoardRepaint(k ? `th[data-col="${k}"] .egp-thm` : null); return; }
    if (B.menu) { B.sort = B.menu; B.dir = d.egpCm === 'asc' ? 1 : -1; egpSave(); }
    egpBoardRepaint(`[data-egp-cm="${d.egpCm}"]`); return;
  }
  if (d.egpUnf) {
    const id = d.egpUnf, f = B.f;
    if (id === '*') B.f = egpBlankF();
    else if (id === 'v' || id === 'sec' || id === 'mkt') f[id] = [];
    else if (id === 'q') f.q = '';
    else if (id.startsWith('num:')) delete f.num[id.slice(4)];
    else if (id.startsWith('st:')) delete f.st[id.slice(3)];
    egpSave(); egpBoardRepaint(B.menu ? '#egp-cm .egp-cm-x' : null); return;
  }
  if (d.egpPre) {
    const [k, i] = d.egpPre.split(':'), c = egpCol(k), p = c && egpA(c.pre)[+i];
    if (!p) return;
    const cur = B.f.num[k];
    if (cur && cur[0] === p[1] && cur[1] === p[2]) delete B.f.num[k]; else B.f.num[k] = [p[1], p[2]];
    egpSave(); egpBoardRepaint(`[data-egp-pre="${d.egpPre}"]`); return;
  }
  if (d.egpVt) { const v = d.egpVt; B.f.v = B.f.v.length === 1 && B.f.v[0] === v ? [] : [v]; B.view = 'brd'; egpSave(); egpBoardRepaint(`[data-egp-vt="${v}"]`); return; }
  if (d.egpSub) { if (EGP_SUBS.some(x => x[0] === d.egpSub)) { B.view = d.egpSub; B.menu = null; egpSave(); egpBoardRepaint(`[data-egp-sub="${d.egpSub}"]`); } return; }
  if (d.egpMk) { const k = d.egpMk; B.f.mkt = B.f.mkt.length === 1 && B.f.mkt[0] === k ? [] : [k]; B.view = 'brd'; egpSave(); egpBoardRepaint('[data-egp-sub="brd"]'); return; }
  if (d.egpLim) {
    const w = d.egpLim, cur = B.lim || EGP_LIM;
    B.lim = w === 'all' ? Infinity : w === 'less' ? EGP_LIM : Math.max(EGP_LIM, cur) + EGP_STEP;
    egpBoardRepaint(w === 'less' ? null : '[data-egp-lim]');
    const mb = w === 'less' && document.querySelector('#cv-edd-more .egp-brd .egp-more');   // the list got shorter: keep its foot in view
    if (mb && mb.scrollIntoView) mb.scrollIntoView({ block: 'nearest' });
  }
}
function egpClick(e) {
  const t = e.target && e.target.closest ? e.target : null;
  if (!t) return;
  const B = EGP.brd, root = t.closest('.egp-root');
  const ctl = root && t.closest('[data-egp-sort], [data-egp-menu], [data-egp-cm], [data-egp-unf], [data-egp-pre], [data-egp-vt], [data-egp-sub], [data-egp-mk], [data-egp-lim]');
  if (B && B.menu && document.getElementById('egp-cm') && !t.closest('#egp-cm') && !(ctl && ctl.dataset.egpMenu)) {
    B.menu = null;                                 // a click outside the open menu closes it (a control repaints anyway)
    if (!ctl) egpBoardRepaint();
  }
  if (!root) return;
  if (ctl) { e.preventDefault(); egpCtl(ctl, B || egpBrd()); return; }
  const go = t.closest('[data-cvgo]');
  if (go) { egpOpen(go.dataset.cvgo, e, false); return; }
  const row = t.closest('tr[data-egp-row]');
  if (row && !row.classList.contains('off') && !t.closest('a, button, input, label, select')) egpOpen(row.dataset.egpRow, e, true);
}
function egpChange(e) {
  const t = e.target;
  if (!t || !t.dataset || !t.closest || !t.closest('.egp-root')) return;
  const B = egpBrd(), d = t.dataset;
  if (d.egpTick === 'v' || d.egpTick === 'sec' || d.egpTick === 'mkt') {
    const s = new Set(B.f[d.egpTick]);
    if (t.checked) s.add(t.value); else s.delete(t.value);
    B.f[d.egpTick] = [...s];
    egpSave(); egpBoardRepaint(`[data-egp-tick="${d.egpTick}"][value="${CSS.escape(t.value)}"]`); return;
  }
  if (d.egpSt) {
    const s = new Set(B.f.st[d.egpSt] || []);
    if (t.checked) s.add(t.value); else s.delete(t.value);
    if (s.size) B.f.st[d.egpSt] = [...s]; else delete B.f.st[d.egpSt];
    egpSave(); egpBoardRepaint(`[data-egp-st="${d.egpSt}"][value="${t.value}"]`); return;
  }
  const k = d.egpMin || d.egpMax;
  if (k && egpCol(k)) {
    const v = t.value === '' ? null : parseFloat(t.value), cur = (B.f.num[k] || [null, null]).slice();
    cur[d.egpMin ? 0 : 1] = egpF(v) ? v : null;
    if (cur[0] === null && cur[1] === null) delete B.f.num[k]; else B.f.num[k] = cur;
    const keep = document.activeElement === t;
    egpSave(); egpBoardRepaint(keep ? `[data-egp-${d.egpMin ? 'min' : 'max'}="${k}"]` : null);
  }
}
function egpInput(e) {
  const t = e.target;
  if (!t || !t.dataset || !('egpQ' in t.dataset) || !t.closest('.egp-root')) return;
  clearTimeout(EGP.qT);
  const v = t.value;
  EGP.qT = setTimeout(() => { const B = egpBrd(); B.f.q = v.trim() ? v : ''; egpSave(); egpBoardRepaint('[data-egp-q]', true); }, 180);
}
if (typeof document !== 'undefined') {
  document.addEventListener('click', egpClick, true);
  document.addEventListener('toggle', e => { const t = e.target; if (t && t.dataset && t.dataset.egpFold) EGP.fold[t.dataset.egpFold] = t.open; }, true);   // folds stay open across repaints
  document.addEventListener('change', egpChange);
  document.addEventListener('input', egpInput);
  document.addEventListener('keydown', e => {         // Esc closes an open board menu before the company page's own Esc (Back)
    const B = EGP.brd;
    if (e.key !== 'Escape' || !B || !B.menu || !document.getElementById('egp-cm')) return;
    e.stopPropagation(); e.preventDefault();
    const k = B.menu; B.menu = null; egpBoardRepaint(`th[data-col="${k}"] .egp-thm`);
  }, true);
}
