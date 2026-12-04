"""Locks down: the Competitor Analysis revamp, lane fin (2026-11-28) — ONE Financials tab (Financials + Earnings).

A verdict line + up to eight cards (revenue, EPS, margin, free cash flow, balance sheet, growth quality, the last quarter,
the next report; shareholder returns fills a gap), one chip line with the period toggle on its right, and the views
Summary · Statements · Quality tests · Guidance · Quarter read — this company only. Views with no data for the company are
hidden; an old Earnings link (CV.fsub = 'earnings') opens the quarter read, else the tests. The market-wide Earnings season
and Gap board are boards of company.js's All companies tab (window.CV_BOARDS, registered by company_earnings.js).

Pins:
  * syntax of every lane file (node --check);
  * the static contract: the view list is this company only, company_fin.js reads and clears CV.fsub,
    the earnings module paints into #cv-edd-more through eddPaintUni when company_fin.js is loaded, the old
    cv-n-earnings badge is only touched behind a guard, the new CSS uses theme tokens only;
  * the real company_fin.js + company_earnings.js + earnings_gaps.js in a node vm with stubbed cockpit helpers and
    synthetic records: which views a full / thin / record-less / still-loading company gets, the fallback from a stored
    view the company lacks, a pending wish (old link, Season row) resolving, the eight cards, the verdict line, flags
    red-first, the Summary cards, the one footer with the deep dive's sources, the quarter read's own chip row hiding
    empty pages, The quarter carrying the one-line flags summary instead of the grid, the two boards registered with
    their highlight; nothing prints undefined / NaN;
  * 2026-11-28 short statements (owner: "shorten them"): Statements shows one statement at a time on a chip row
    Income · Balance sheet · Cash flow — default Income, the pick remembered in localStorage, junk falls back, a statement
    the company lacks has no chip; Income carries the revenue → cash waterfall (once), the balance sheet runs as two
    tables, Cash flow carries the shareholder-returns line; the three sub-views together hold every table row the old
    single view held; verdict cards name their statement (free cash flow → Cash flow, net cash / debt and a bank's total
    assets → Balance sheet) and a click picks it; the infographics anchors (.fin-wf + .fin-wf-cap, .fin-flow-note) stay.
No network; the node parts are skipped when node is not installed.

  python3 -m pytest -q tests/test_cv_revamp_fin.py
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'
NODE = shutil.which('node')
LANE_JS = ['company_fin.js', 'company_earnings.js', 'ig_company.js']

HARNESS = r"""
const vm = require('vm'), fs = require('fs'), path = require('path');
const WEB = process.argv[2];
const store = {}, errs = [];
const ctx = {
  console: { log() {}, warn() {}, info() {}, error: (...a) => errs.push(a.map(x => (x && x.stack) || String(x)).join(' ')) },
  TextEncoder, Map, Set, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, Error, isFinite, parseFloat, parseInt, setTimeout, clearTimeout,
  localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
  esc: s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
  fmtNum: (v, d = 1) => (typeof v === 'number' && isFinite(v) ? v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) : '—'),
  dispSym: s => s, DATA_DIR: 'data/',
  cvMedian: a => { const v = a.filter(x => typeof x === 'number').sort((x, y) => x - y), n = v.length; return n ? (n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2) : null; },
  cvQ: () => null,
  CV: { S: null, fsub: null, el: null },
  CV_CUTS: [['riv', 'Competitors'], ['comp', 'Sector co-movers']],
  fetch: () => Promise.reject(new Error('no network in tests')),
  requestAnimationFrame: () => 0,
  window: { addEventListener() {} },
};
vm.createContext(ctx);
for (const f of ['company_fin.js', 'company_earnings.js', 'earnings_gaps.js']) vm.runInContext(fs.readFileSync(path.join(WEB, f), 'utf8'), ctx, { filename: f });
ctx.__store = store;
const out = vm.runInContext(String.raw`(() => {
  const R = {};
  const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
  const sc = (a, k) => a.map(x => x * k);
  const qrev = sc([120, 110, 100, 95, 90, 85, 80, 76, 72, 70, 68, 66, 64], 1e9), yrev = sc([420, 330, 280, 240, 200, 170], 1e9);
  const rec = (extra) => Object.assign({
    cur: 'USD', usd: 1, fy: 2025, fym: 12, fye: '2025-12-31', fpc: '2026-Q3', qe: '2026-09-30',
    ql: ['Sep-26', 'Jun-26', 'Mar-26', 'Dec-25', 'Sep-25', 'Jun-25', 'Mar-25', 'Dec-24', 'Sep-24', 'Jun-24', 'Mar-24', 'Dec-23', 'Sep-23'],
    qf: ['Q3 FY26', 'Q2 FY26', 'Q1 FY26', 'Q4 FY25', 'Q3 FY25', 'Q2 FY25', 'Q1 FY25', 'Q4 FY24', 'Q3 FY24', 'Q2 FY24', 'Q1 FY24', 'Q4 FY23', 'Q3 FY23'],
    yl: [2025, 2024, 2023, 2022, 2021, 2020],
    q: { rev: qrev, ni: sc(qrev, 0.4), gp: sc(qrev, 0.7), ebitda: sc(qrev, 0.5), eps: sc(qrev, 0.4 / 2.4e9), fcf: sc(qrev, 0.3), capex: sc(qrev, -0.1), ta: sc(qrev, 5), debt: sc(qrev, 0.5) },
    y: { rev: yrev, ni: sc(yrev, 0.38), gp: sc(yrev, 0.69), ebitda: sc(yrev, 0.5), eps: sc(yrev, 0.38 / 2.4e9), fcf: sc(yrev, 0.3), capex: sc(yrev, -0.1), ta: sc(yrev, 1.4), debt: sc(yrev, 0.15), dps: [1.0, 0.9, 0.8, 0.7, 0.6, 0.5] },
    s: { fq: { oi: 50e9, cash: 80e9, ca: 150e9, cl: 60e9, tl: 200e9, eq: 400e9, ltd: 40e9, std: 10e9, cr: 2.5, roe: 30, roa: 15, ocf: 45e9, icf: -20e9, fincf: -15e9, div: -3e9, dps: 0.25, shd: 2.4e9 },
      fy: { oi: 170e9, cash: 70e9, ca: 140e9, cl: 55e9, tl: 190e9, eq: 380e9, ltd: 40e9, std: 9e9, cr: 2.4, roe: 28, ocf: 160e9, icf: -70e9, fincf: -60e9, div: -11e9, emp: 30000 },
      ttm: { bb: -20e9, div: -12e9, dps: 1.0 } },
    est: { rev_lq: 115e9, eps_lq: 19, rev_surp: 4.3, eps_surp: 5.2, rev_nq: 130e9, eps_nq: 21, rev_ny: 480e9, eps_ny: 80 },
    rel: '2026-10-29', nxt: day(30), nxt_t: 10,
  }, extra || {});
  const Q = {
    q: { label: 'Q3 FY2026', end: '2026-09-30', report: '2026-10-29' },
    verdict: { grade: 'strong', thesis: 'intact', one: 'Revenue beat its own range.', thesis_why: 'Demand holds.', tone: 'confident', tone_shift: 'same', takeaways: ['Revenue up'], watch: [] },
    headline: [{ k: 'Revenue', v: 120, unit: '$B', basis: 'GAAP', yoy: 33, vs_guide: 'beat', guide: '$110-115B' }],
    flags: [{ id: 'one_offs', r: 'a', note: 'recurring items' }, { id: 'concentration', r: 'r', note: 'one customer is 40% of sales' }],
    tv: { fin: {}, rx: { d1: 2.1, typ: 4.0, typ_n: 12, gap: 1.0, d5: 3.0, vol_x: 1.8, date: '2026-10-30' }, q: { accruals: 1.2, accruals_p: 60 }, flags: [] },
    guidance: { items: [{ metric: 'Revenue', period: 'Q4 FY26', prior: '—', new: '$125-130B', dir: 'new' }] },
    kpis: [{ k: 'Seats', unit: 'M', vals: [{ p: 'Q2', v: 10 }, { p: 'Q3', v: 12 }] }],
    segments: [], said: [], qa: [], topics: [], speakers: [], targets: [], milestones: [], contracts: [],
    risks: [{ what: 'Supply', sev: 'h', prob: 'm', trend: 'up', evidence: 'lead times' }], scenarios: { cases: [] },
    sources: [{ id: 1, t: 'Release', u: 'https://example.com/r', d: '2026-10-29' }], links: { release: 'https://example.com/r' }, conf: 'h',
  };
  const P = { s: 'AAA', name: 'Aaa Inc', as_of: '2026-11-10', quarters: [Q] };
  const BAD = /undefined|NaN|\[object Object\]/;
  const order = html => [...html.matchAll(/data-fintab="([a-z]+)"/g)].map(m => m[1]);
  const cards = html => (html.match(/class="fin-kpi fin-kc/g) || []).length;

  /* ── A. statements + deep dive + growth-quality tests + guidance ── */
  FIN.S = { symbol: 'AAA', sector: 'Information Technology', region: 'United States', rev_g: 20, eps_g: 30, op_margin: 40, fcf_margin: 25, nd_ebitda: -0.5 };
  CV.S = FIN.S;
  FIN.d = rec(); FIN.loaded = true; FIN.tab = 'sum';
  FIN.guide = { rows: { AAA: { asof: '2026-07-20', kind: 'press release', conf: 'h', src: 'https://example.com/g', items: [{ m: 'Revenue', p: 'Q4 2026', lo: 125e9, hi: 130e9, u: 'USD', t: '$125-130B' }] } } };
  EDD.idx = { season: [{ s: 'AAA', grade: 'strong', name: 'Aaa Inc', grp: 'AI compute', ql: 'Q3 2026', end: '2026-09-30', rep: '2026-10-29', as_of: '2026-11-10', thesis: 'intact', tone: 'confident', shift: 'same', one: 'Revenue beat its own range.', gd: { raised: 1 }, rev: { yoy: 33 }, surp: { rev: 4.3, eps: 5.2 }, rx: { d1: 2.1, typ: 4 }, fl: { r: 1, a: 1, g: 9, n: 1 }, dn: { h: 0, m: 1, l: 0 }, defl: 0.1, asked: 10, conf: 'h' }], n: 1, rxl: {}, uni: ['AAA'], due: {}, next: {}, as_of: '2026-11-13' };
  EDD.co.AAA = P; EDD.S = FIN.S; EDD.qi = 0;
  EGP.idx = egpPrep({ cols: ['s', 'n', 'sec', 'mc', 'v', 'r', 'a', 'end', 'g_rev', 'rec', 'inv', 'cash', 'mkt'],
    rows: [['AAA', 'Aaa', 'Information Technology', 100, 'watch', 1, 1, '2026-09-30', 33, 'r', 'a', 'g', 'US']],
    tests: [{ id: 'rec', label: 'Receivables vs sales', why: 'w1' }, { id: 'inv', label: 'Inventory vs sales', why: 'w2' }, { id: 'cash', label: 'Cash vs profit', why: 'w3' }],
    verdicts: { watch: 'Watch' }, n: 1 });
  EGP.b[egpShard('AAA')] = { AAA: { t: { rec: ['r', 70, 50, 25, 'Receivable days 70 vs 50'], inv: ['a', 90, 80, 10, 'Inventory days 90 vs 80'], cash: ['g', 1.2, null, null, 'fine'] } } };
  R.A_avail = finAvail();
  R.A_tab = finTab();
  FIN.want = ['read', 'qual'];
  R.A_want = finTab(); R.A_wantCleared = FIN.want === null; R.A_tabAfter = FIN.tab;
  const chips = finChipsHtml('read');
  R.A_chips = order(chips); R.A_noSep = !chips.includes('fin-sep');
  const BD = window.CV_BOARDS || [];
  R.A_boards = BD.map(b => [b.id, b.label, b.order, typeof b.render, typeof b.redraw, b.count()]);
  const bs = eddBoardHtml('season', FIN.S), bg = eddBoardHtml('gapb', FIN.S);
  R.A_boardSeason = { me: bs.includes('tr[data-edd-row="AAA"]'), sea: bs.includes('edd-sea'), bad: BAD.test(bs) };
  R.A_boardGap = { me: bg.includes('tr[data-egp-row="AAA"]'), brd: bg.includes('egp-brd'), bad: BAD.test(bg) };
  R.A_meEsc = eddMeStyle('season', 'A"B');
  const m = finMetrics('y'), vd = finVerdict(m);
  const strip = finStripHtml(m);
  R.A_cards = cards(strip); R.A_stripBad = BAD.test(strip);
  R.A_stripHas = ['Revenue growth', 'Growth quality', 'Last quarter', 'Next report'].filter(k => strip.includes(k));
  R.A_line = finVerdictLine(vd);
  const F = finQualFlags(finGq(), finEd());
  R.A_flags = F.list.map(f => f.s + ':' + f.lab);
  FIN.pj = finProjections('y');
  const sq = finSumQualHtml(), sl = finSumLastHtml(), sg = finSumGuideHtml(FIN.pj), ft = finFootHtml();
  R.A_sumQual = { has: ['Receivables vs sales', 'Concentration', 'all tests'].filter(k => sq.includes(k)), bad: BAD.test(sq) };
  R.A_sumLast = { has: ['beat', 'typical earnings move', 'quarter read'].filter(k => sl.includes(k)), bad: BAD.test(sl) };
  R.A_sumGuide = { has: ['Revenue', 'Guidance'].filter(k => sg.includes(k)), bad: BAD.test(sg) };
  R.A_foot = { has: ['id="edd-srcs"', 'Deep-dive sources (1)', 'Quality tests.', 'Statements.', 'Company guidance.'].filter(k => ft.includes(k)), bad: BAD.test(ft) };
  const nav = eddReadNavHtml(P, Q, 'sum');
  R.A_readPages = [...nav.matchAll(/data-edd-pg="([a-z]+)"/g)].map(x => x[1]);
  const qsum = eddSummaryHtml(FIN.S, P, Q), qnum = eddNumbersHtml(FIN.S, P, Q);
  R.A_quarter = { flline: qsum.includes('edd-flline'), grid: qsum.includes('edd-flgrid'), bad: BAD.test(qsum) };
  R.A_numbers = { revchart: qnum.includes('edd-revchart'), guide: qnum.includes('edd-guide'), quality: qnum.includes('edd-quality'), kpis: qnum.includes('edd-kpis') };
  const qp = eddQualParts(FIN.S, Q).filter(Boolean).join('');
  R.A_qual = { flags: qp.includes('edd-flags'), quality: qp.includes('edd-quality'), side: qp.includes('edd-2col'), egp: qp.includes('egp-root') };
  R.A_peer = finPeerLineHtml(FIN.S, { cut: 'riv', rows: [{ rev_g: 10, eps_g: 5, op_margin: 20, fcf_margin: 10, nd_ebitda: 1 }, { rev_g: 15, eps_g: 8, op_margin: 25, fcf_margin: 12, nd_ebitda: 2 }, { rev_g: 5, eps_g: 3, op_margin: 15, fcf_margin: 8, nd_ebitda: 0.5 }] });

  /* ── B. thin company: statements only — no deep dive, not tested, no guidance, no Street figures ── */
  FIN.S = { symbol: 'BBB', sector: 'Industrials', region: 'Australia' }; CV.S = FIN.S; EDD.S = FIN.S;
  FIN.d = rec({ est: {} }); FIN.loaded = true; FIN.guide = { rows: {} }; FIN.tab = 'read';
  R.B_avail = finAvail();
  R.B_tab = finTab();
  R.B_chips = order(finChipsHtml(finTab()));
  const mb = finMetrics('y'), sb = finStripHtml(mb);
  R.B_cards = cards(sb); R.B_ret = sb.includes('Dividend per share'); R.B_bad = BAD.test(sb);
  R.B_sumQual = finSumQualHtml(); R.B_sumGuide = finSumGuideHtml(finProjections('y'));
  R.B_foot = { quality: finFootHtml().includes('Quality tests.'), status: finFootHtml().includes('Quarter read.') };

  /* ── C. no record at all; D. still loading ── */
  FIN.d = null; FIN.loaded = true; FIN.tab = 'sum';
  R.C_avail = finAvail(); R.C_tab = finTab();
  FIN.loaded = false;
  R.D_sum = finAvail().sum === undefined; R.D_tab = finTab();

  /* ── E. an old Earnings link: the page it last showed, else the quarter read ── */
  __store['edd.pg.v1'] = 'gaps'; R.E_gaps = finWantFromEdd();
  __store['edd.pg.v1'] = 'season'; R.E_season = finWantFromEdd();
  __store['edd.pg.v1'] = 'gapb'; R.E_gapb = finWantFromEdd();
  delete __store['edd.pg.v1']; R.E_none = finWantFromEdd();
  CV.fsub = 'earnings'; R.E_take = finTakeFsub(); R.E_cleared = CV.fsub === null; R.E_want = FIN.want;
  FIN.want = null; FIN.tab = 'season'; FIN.S = { symbol: 'AAA', sector: 'Information Technology' }; FIN.d = rec(); FIN.loaded = true;
  R.E_savedBoard = finTab();                                         // a saved board page falls back to Summary

  /* ── G. a bank reads on return on equity and assets ── */
  FIN.S = { symbol: 'CCC', sector: 'Financials' }; FIN.d = rec(); FIN.loaded = true; FIN.want = null;
  const sg2 = finStripHtml(finMetrics('y'));
  R.G_book = sg2.includes('Return on equity') && sg2.includes('Total assets'); R.G_bad = BAD.test(sg2);

  /* ── H. short statements (2026-11-28): one statement per sub-view on a chip row, the pick remembered ── */
  FIN.S = { symbol: 'AAA', sector: 'Information Technology', region: 'United States' }; CV.S = FIN.S;
  FIN.d = rec(); FIN.loaded = true; FIN.want = null; FIN.cmp = 'prev'; FIN.stm = null;
  delete __store['company-fin-stm'];
  const mh = finMetrics('y');
  const stmOf = s => { FIN.stm = s; return finStmHtml('y', mh); };
  const chipsOf = html => [...html.matchAll(/data-finstm="([a-z]+)"/g)].map(x => x[1]);
  const onOf = html => (html.match(/data-finstm="([a-z]+)" class="on"/) || [])[1] || null;
  const h0 = finStmHtml('y', mh);
  R.H_default = onOf(h0); R.H_chips = chipsOf(h0);
  const hi = stmOf('inc'), hb = stmOf('bs'), hc = stmOf('cf');
  const FLOW = 'class="fin-panel fin-flow"', OWNS = '>What it owns<';   // markup, not the chips' hover text
  R.H_inc = { two: hi.includes('fin-sv fin-sv-inc fin-two'), flow: hi.includes(FLOW), inc: hi.includes('fin-stmt fin-st-inc'), bs: hi.includes('fin-st-bs') || hi.includes(OWNS), cf: hi.includes('fin-st-cf'), ret: hi.includes('fin-retline'), on: onOf(hi) };
  R.H_bs = { br2: hb.includes('class="fin-br2"'), tables: (hb.match(/<table class="fin-br">/g) || []).length, owns: hb.includes(OWNS), debt: hb.includes('>Debt → net debt<'), flow: hb.includes(FLOW), on: onOf(hb) };
  R.H_cf = { ret: hc.includes('fin-retline'), cf: hc.includes('fin-stmt fin-st-cf'), flow: hc.includes(FLOW), owns: hc.includes(OWNS), on: onOf(hc) };
  const LH = finLatestHtml(), nrow = h => (h.match(/<tr class="k-/g) || []).length;
  R.H_rows = [nrow(hi) + nrow(hb) + nrow(hc), nrow(LH.inc) + nrow(LH.bs) + nrow(LH.cf)];
  R.H_flowOnce = [hi.includes('fin-flow-r'), (hb + hc).includes('fin-flow-r')];
  R.H_netDebtOnce = ((hi + hb + hc).match(/>Net debt</g) || []).length;
  R.H_bad = [hi, hb, hc].some(h => BAD.test(h));
  R.H_ig = { wfcap: /<div class="fin-wf"[^>]*>[\s\S]*?<\/div><div class="fin-wf-cap">/.test(hi), flownote: hi.includes('fin-note fin-flow-note') };
  FIN.stm = null; __store['company-fin-stm'] = 'cf'; R.H_stored = onOf(finStmHtml('y', mh));
  __store['company-fin-stm'] = 'zz'; R.H_junk = onOf(finStmHtml('y', mh));
  delete __store['company-fin-stm'];
  finStmGo('bs'); R.H_go = [FIN.stm, __store['company-fin-stm'] || null, FIN.tab];
  finStmGo('cf', true); R.H_keep = [FIN.stm, __store['company-fin-stm'] || null];
  finStmGo('nope'); R.H_nope = FIN.stm;
  const shh = finStripHtml(mh);
  R.H_cards = [/data-finstm="cf"[^>]*><div class="k">Free cash flow</.test(shh), /data-finstm="bs"[^>]*><div class="k">Net (cash|debt)</.test(shh)];
  FIN.tab = 'sum'; delete __store['company-fin-stm'];
  const fake = ds => ({ preventDefault() {}, target: { closest: q => ((q === '[data-fintab]' && ds.fintab) || (q === '[data-finstm]' && ds.finstm) ? { dataset: ds } : null) } });
  finOnClick(fake({ fintab: 'stm', finstm: 'cf' })); R.H_cardClick = [FIN.tab, FIN.stm, __store['company-fin-stm'] || null];
  finOnClick(fake({ finstm: 'inc' })); R.H_chipClick = [FIN.stm, __store['company-fin-stm'] || null];
  /* a company without balance-sheet lines: no chip; a stored Balance sheet gives way and stays stored */
  FIN.S = { symbol: 'NBS', sector: 'Industrials' }; CV.S = FIN.S;
  FIN.d = rec({ s: { fq: { oi: 50e9, ocf: 45e9, icf: -20e9, fincf: -15e9 }, fy: { oi: 170e9 }, ttm: {} } });
  FIN.d.q = { rev: FIN.d.q.rev, ni: FIN.d.q.ni, fcf: FIN.d.q.fcf, capex: FIN.d.q.capex }; FIN.d.y = { rev: FIN.d.y.rev, ni: FIN.d.y.ni };
  FIN.stm = null; __store['company-fin-stm'] = 'bs';
  const hn = finStmHtml('y', finMetrics('y'));
  R.H_noBs = { chips: chipsOf(hn), on: onOf(hn), stored: __store['company-fin-stm'], bad: BAD.test(hn) };
  /* a bank: no waterfall — its income card alone, read + graphic beside the table */
  FIN.S = { symbol: 'CCC', sector: 'Financials' }; CV.S = FIN.S; FIN.d = rec(); FIN.stm = 'inc';
  const hk = finStmHtml('y', finMetrics('y'));
  R.H_bank = { two: hk.includes('fin-two'), flow: hk.includes('class="fin-panel fin-flow"'), lr: hk.includes('fin-stmt fin-st-inc fin-lr'), bad: BAD.test(hk) };
  R.H_bankCard = /data-finstm="bs"[^>]*><div class="k">Total assets</.test(finStripHtml(finMetrics('y')));
  delete __store['company-fin-stm']; FIN.stm = null;
  return R;
})()`, ctx);
process.stdout.write(JSON.stringify({ out, errs }));
"""


@unittest.skipUnless(NODE, 'node not installed')
class LaneSyntaxTest(unittest.TestCase):
    def test_node_check(self):
        for f in LANE_JS:
            r = subprocess.run([NODE, '--check', str(WEB / f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f'{f}: {r.stderr[:400]}')


class StaticContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fin = (WEB / 'company_fin.js').read_text(encoding='utf-8')
        cls.edd = (WEB / 'company_earnings.js').read_text(encoding='utf-8')
        cls.fcss = (WEB / 'company_fin.css').read_text(encoding='utf-8')
        cls.ecss = (WEB / 'company_earnings.css').read_text(encoding='utf-8')

    def test_view_list_company_only(self):
        m = re.search(r"const FIN_TABS = (\[.*?\]);", self.fin)
        self.assertTrue(m, 'FIN_TABS missing')
        ids = re.findall(r"\['([a-z]+)', '", m.group(1))
        # the market-wide boards moved to All companies; Backlog joined as a view (2026-11-28 PM, tests/test_cv_fin_backlog.py)
        # Bonds & debt joined the same way (2026-11-28 night, tests/test_cv_fin_bonds.py)
        self.assertEqual(ids, ['sum', 'stm', 'qual', 'guide', 'backlog', 'bonds', 'read'])

    def test_old_earnings_link_is_read_and_cleared(self):
        self.assertIn("CV.fsub !== 'earnings'", self.fin)
        self.assertIn('CV.fsub = null;', self.fin)
        self.assertIn('finTakeFsub()', self.fin.split('function finRender(S, P) {')[1].split('\n}\n')[0])
        self.assertIn('finTakeFsub()', self.fin.split('function finRedraw() {')[1].split('\n}\n')[0])

    def test_earnings_paints_into_the_one_tab(self):
        self.assertIn('if (eddUni()) { eddPaintUni(box, S); return; }', self.edd)
        self.assertIn("if (pg === 'gapb' || pg === 'season') { eddOpenBoard(pg); return; }", self.edd)
        self.assertIn('window.CV_BOARDS.push(', self.edd)
        self.assertIn("document.addEventListener('click', eddBoardNav, true)", self.edd)
        # eddBoardNav must run before earnings_gaps.js's own capture handler: company_earnings.js loads first
        html = (WEB / 'index.html').read_text(encoding='utf-8')
        self.assertLess(html.index('company_earnings.js'), html.index('earnings_gaps.js'))
        self.assertIn('function eddShowTab()', self.edd)
        self.assertIn("typeof eddShowTab === 'function'", self.fin)
        # the Earnings tab button is gone: its badge is only touched behind a guard
        for line in self.edd.splitlines():
            if 'cv-n-earnings' in line:
                self.assertIn('getElementById', line)
        self.assertIn("if (nchip)", self.edd)

    def test_new_css_uses_tokens(self):
        for css, marker in ((self.fcss, '2026-11-28 revamp'), (self.ecss, '2026-11-28 one tab')):
            self.assertIn(marker, css)
            block = re.sub(r'/\*.*?\*/', '', css.split(marker, 1)[1], flags=re.S)
            self.assertEqual(re.findall(r'#[0-9a-fA-F]{3,8}\b', block), [], 'hard-coded hex colour in the new CSS')
            self.assertEqual(re.findall(r'\brgba?\(', block), [], 'hard-coded rgb() colour in the new CSS')

    def test_js_css_pair_consistent(self):
        # deploys publish whatever is on disk: every class the one-tab code paints must already have its rule
        for c in ['fin-vline', 'fin-basis', 'fin-kpis8', 'fin-kc', 'fin-nav', 'fin-tabs', 'fin-g3', 'fin-peerline',
                  'fin-sumrow', 'fin-mini', 'fin-go', 'fo-mini', 'fin-none', 'fin-qv', 'fin-fl', 'fin-flm', 'fin-ok', 'fin-dd',
                  'fin-rxl', 'fin-retline', 'fin-retspk', 'fin-foot']:
            self.assertIn(c, self.fin, c)
            self.assertIn('.' + c, self.fcss, f'company_fin.js paints .{c} but company_fin.css has no rule')
        for c in ['edd-rnav', 'edd-rtabs', 'edd-rmeta', 'edd-flline', 'edd-1l', 'edd-srcd', 'edd-board']:
            self.assertIn(c, self.edd, c)
            self.assertIn('.' + c, self.ecss, f'company_earnings.js paints .{c} but company_earnings.css has no rule')

    def test_short_statements_contract(self):
        m = re.search(r"const FIN_STMS = (\[.*?\]);", self.fin)
        self.assertTrue(m, 'FIN_STMS missing')
        self.assertEqual(re.findall(r"\['([a-z]+)', '", m.group(1)), ['inc', 'bs', 'cf'])
        self.assertIn("const FIN_LS_STM = 'company-fin-stm';", self.fin)
        # verdict cards name the statement they open
        self.assertIn("tab: 'stm', stm: 'cf',", self.fin)
        self.assertIn("tab: 'stm', stm: 'bs',", self.fin)
        self.assertIn('data-finstm="${o.stm}"', self.fin)
        # infographics.js anchors: the income waterfall's caption right after it, the waterfall's "How to read" note
        self.assertIn('<div class="fin-wf" style="--n:${cols.length}">${body}</div>${cap ? `<div class="fin-wf-cap">', self.fin)
        self.assertIn("finMore('fin-flow-how', 'How to read'", self.fin)
        self.assertIn('class="fin-note fin-flow-note"', self.fin)
        # each statement card is built once and shown in exactly one sub-view
        body = self.fin.split('function finStmHtml(view, m) {')[1].split('\n}\n')[0]
        self.assertEqual(body.count('finFlowPanelHtml('), 1)
        self.assertEqual(body.count('finLatestHtml('), 1)
        mark = '2026-11-28 short statements'
        self.assertIn(mark, self.fcss)
        block = re.sub(r'/\*.*?\*/', '', self.fcss.split(mark, 1)[1], flags=re.S)
        self.assertEqual(re.findall(r'#[0-9a-fA-F]{3,8}\b', block), [])
        self.assertEqual(re.findall(r'\brgba?\(', block), [])
        # the waterfall beside the income table must not span both grid columns (.fin-panel.fin-flow{grid-column:1/-1})
        self.assertIn('.fin-sv>.fin-panel.fin-flow{grid-column:auto', block)

    def test_short_statements_js_css_pair(self):
        for c in ['fin-snav', 'fin-stabs', 'fin-sv', 'fin-sv-inc', 'fin-sv-cf', 'fin-two', 'fin-br2', 'fin-st-l', 'fin-st-r',
                  'fin-lr', 'fin-hint']:                                  # fin-sv-bs / fin-st-* are hooks without rules of their own
            self.assertIn(c, self.fin, c)
            self.assertIn('.' + c, self.fcss, f'company_fin.js paints .{c} but company_fin.css has no rule')

    def test_no_valuation_language_in_new_copy(self):
        bad = re.findall(r'(?i)\b(price target|fair value|undervalued|overvalued|buy rating|sell rating)\b', self.fin)
        self.assertEqual(bad, [])


@unittest.skipUnless(NODE, 'node not installed')
class OneTabVmTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run([NODE, '-', str(WEB)], input=HARNESS, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise AssertionError(f'harness failed: {r.stderr[:1500]}')
        data = json.loads(r.stdout)
        cls.R, cls.errs = data['out'], data['errs']

    def test_no_console_errors(self):
        self.assertEqual(self.errs, [])

    def test_full_company_gets_every_view(self):
        R = self.R
        # no company_backlog.js / #cv-blg and no #cv-bnd in this harness: no Backlog or Bonds & debt view
        # (tests/test_cv_fin_backlog.py and tests/test_cv_fin_bonds.py cover them)
        self.assertEqual(R['A_avail'], {'sum': True, 'stm': True, 'read': True, 'guide': True, 'qual': True, 'backlog': False, 'bonds': False})
        self.assertEqual(R['A_tab'], 'sum')
        self.assertEqual(R['A_chips'], ['sum', 'stm', 'qual', 'guide', 'read'])
        self.assertTrue(R['A_noSep'])

    def test_boards_registered(self):
        R = self.R
        self.assertEqual(R['A_boards'], [['season', 'Earnings season', 10, 'function', 'function', '1'],
                                         ['gapb', 'Gap board', 20, 'function', 'function', '1']])
        self.assertEqual(R['A_boardSeason'], {'me': True, 'sea': True, 'bad': False})
        self.assertEqual(R['A_boardGap'], {'me': True, 'brd': True, 'bad': False})
        self.assertIn('data-edd-row="A\\"B"', R['A_meEsc'])            # a quote in a symbol cannot break out of the selector

    def test_pending_wish_resolves(self):
        self.assertEqual(self.R['A_want'], 'read')
        self.assertTrue(self.R['A_wantCleared'])
        self.assertEqual(self.R['A_tabAfter'], 'read')

    def test_eight_cards_and_verdict_line(self):
        R = self.R
        self.assertEqual(R['A_cards'], 8)
        self.assertFalse(R['A_stripBad'])
        self.assertEqual(R['A_stripHas'], ['Revenue growth', 'Growth quality', 'Last quarter', 'Next report'])
        self.assertIn('growth quality on watch', R['A_line'])
        self.assertIn('strong last quarter', R['A_line'])
        self.assertTrue(R['A_line'].endswith('.'))

    def test_flags_red_first(self):
        flags = self.R['A_flags']
        self.assertTrue(flags and flags[0].startswith('r:'))
        seen_a = False
        for f in flags:
            if f.startswith('a:'):
                seen_a = True
            self.assertFalse(seen_a and f.startswith('r:'), flags)
        self.assertIn('r:Receivables vs sales', flags)
        self.assertIn('r:Concentration', flags)

    def test_summary_cards_and_footer(self):
        R = self.R
        self.assertEqual(R['A_sumQual']['has'], ['Receivables vs sales', 'Concentration', 'all tests'])
        self.assertEqual(R['A_sumLast']['has'], ['beat', 'typical earnings move', 'quarter read'])
        self.assertEqual(R['A_sumGuide']['has'], ['Revenue', 'Guidance'])
        self.assertEqual(R['A_foot']['has'], ['id="edd-srcs"', 'Deep-dive sources (1)', 'Quality tests.', 'Statements.', 'Company guidance.'])
        for k in ('A_sumQual', 'A_sumLast', 'A_sumGuide', 'A_foot'):
            self.assertFalse(R[k]['bad'], k)
        self.assertIn('Competitors, TTM', R['A_peer'])

    def test_quarter_read_pages(self):
        R = self.R
        self.assertEqual(R['A_readPages'], ['sum', 'num', 'risk'])       # no quotes / Q&A, no targets: those pages hide
        self.assertEqual(R['A_quarter'], {'flline': True, 'grid': False, 'bad': False})
        self.assertEqual(R['A_numbers'], {'revchart': False, 'guide': False, 'quality': False, 'kpis': True})
        self.assertEqual(R['A_qual'], {'flags': True, 'quality': True, 'side': False, 'egp': True})   # the tests, then the scorecard, then the ranks

    def test_thin_company_hides_empty_views(self):
        R = self.R
        self.assertEqual({k: R['B_avail'][k] for k in ('sum', 'stm', 'read', 'guide', 'qual')},
                         {'sum': True, 'stm': True, 'read': False, 'guide': False, 'qual': False})
        self.assertEqual(R['B_tab'], 'sum')                                # stored 'read' falls back
        self.assertEqual(R['B_chips'], ['sum', 'stm'])
        self.assertLessEqual(R['B_cards'], 8)
        self.assertTrue(R['B_ret'])
        self.assertFalse(R['B_bad'])
        self.assertEqual(R['B_sumQual'], '')
        self.assertEqual(R['B_sumGuide'], '')
        self.assertEqual(R['B_foot'], {'quality': False, 'status': True})

    def test_no_record_and_loading(self):
        R = self.R
        self.assertFalse(R['C_avail']['sum'])
        self.assertEqual(R['C_tab'], 'none')
        self.assertTrue(R['D_sum'])
        self.assertEqual(R['D_tab'], 'sum')

    def test_old_link_mapping(self):
        R = self.R
        self.assertEqual(R['E_gaps'], ['qual', 'read'])
        self.assertEqual(R['E_season'], ['read', 'qual'])             # a saved board page falls back to this company
        self.assertEqual(R['E_gapb'], ['read', 'qual'])
        self.assertEqual(R['E_savedBoard'], 'sum')
        self.assertEqual(R['E_none'], ['read', 'qual'])
        self.assertTrue(R['E_take'])
        self.assertTrue(R['E_cleared'])
        self.assertEqual(R['E_want'], ['read', 'qual'])

    def test_bank_cards(self):
        self.assertTrue(self.R['G_book'])
        self.assertFalse(self.R['G_bad'])

    def test_short_statements_one_per_view(self):
        R = self.R
        self.assertEqual(R['H_default'], 'inc')
        self.assertEqual(R['H_chips'], ['inc', 'bs', 'cf'])
        self.assertEqual(R['H_inc'], {'two': True, 'flow': True, 'inc': True, 'bs': False, 'cf': False, 'ret': False, 'on': 'inc'})
        self.assertEqual(R['H_bs'], {'br2': True, 'tables': 2, 'owns': True, 'debt': True, 'flow': False, 'on': 'bs'})
        self.assertEqual(R['H_cf'], {'ret': True, 'cf': True, 'flow': False, 'owns': False, 'on': 'cf'})
        self.assertFalse(R['H_bad'])

    def test_short_statements_keep_every_row_once(self):
        R = self.R
        a, b = R['H_rows']
        self.assertEqual(a, b)                                           # every table row of the three cards, none twice
        self.assertGreater(b, 30)
        self.assertEqual(R['H_flowOnce'], [True, False])                 # the waterfall only on Income
        self.assertEqual(R['H_netDebtOnce'], 1)
        self.assertEqual(R['H_ig'], {'wfcap': True, 'flownote': True})

    def test_short_statements_pick_is_remembered(self):
        R = self.R
        self.assertEqual(R['H_stored'], 'cf')
        self.assertEqual(R['H_junk'], 'inc')
        self.assertEqual(R['H_go'], ['bs', 'bs', 'stm'])
        self.assertEqual(R['H_keep'], ['cf', 'bs'])                      # keep = this visit only, the stored pick stays
        self.assertEqual(R['H_nope'], 'cf')

    def test_short_statements_cards_and_clicks(self):
        R = self.R
        self.assertEqual(R['H_cards'], [True, True])
        self.assertTrue(R['H_bankCard'])
        self.assertEqual(R['H_cardClick'], ['stm', 'cf', 'cf'])
        self.assertEqual(R['H_chipClick'], ['inc', 'inc'])

    def test_short_statements_missing_statement_and_bank(self):
        R = self.R
        self.assertEqual(R['H_noBs'], {'chips': ['inc', 'cf'], 'on': 'inc', 'stored': 'bs', 'bad': False})
        self.assertEqual(R['H_bank'], {'two': False, 'flow': False, 'lr': True, 'bad': False})


if __name__ == '__main__':
    unittest.main()
