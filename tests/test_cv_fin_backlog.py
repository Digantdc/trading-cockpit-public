"""Locks down: Backlog merged into Financials (lane fin-backlog, 2026-11-28 PM — owner: "possible to merge Backlog in
Financials too?").

Backlog (RPO = signed revenue not yet delivered) is a view of the Financials tab, like the quarter read:
Summary · Statements · Quality tests · Guidance · Backlog · Quarter read. The chip shows only for a company with backlog
data (company_backlog.js blgHasData: true / false / undefined while backlog.json loads) and carries the amount the old tab
button showed (blgAmtText); a Backlog card (blgKpi) replaces Next report on the verdict row; the view shows #cv-blg /
#cv-blg-more right under the chip line and every other view hides them; CV.fsub = 'backlog' opens it. company.js routes
the old tab: no 'backlog' in CV_SECS, CV_SEC_ALIAS.backlog = ['financials', 'backlog'], #cv-blg in the Financials pane
after #cv-edd, blgRender on Financials, cvNormSec() for direct CV.sec = 'backlog' | 'earnings' assignments.

Pins:
  * syntax of the touched scripts (node --check);
  * the static routing contract in company.js;
  * company.js's real hash / alias functions in a node vm: #…&sec=backlog → Financials + fsub 'backlog'; a direct
    CV.sec = 'backlog' becomes Financials in cvHashFor; the earnings alias still works;
  * the real company_fin.js + company_backlog.js in a node vm with stub DOM elements and a synthetic pack: availability
    before / after the pack lands, the chip and its amount, the card replacing Next report (and not for a company without
    backlog), every kind of backlog (SEC, short-cycle, curated tally, buyer side, only in other backlogs), the wish from
    CV.fsub, the view switch showing / hiding #cv-blg, and the old layout (#cv-blg outside the pane) left untouched;
    nothing prints undefined / NaN.
No network; the node parts are skipped when node is not installed.

  python3 -m pytest -q tests/test_cv_fin_backlog.py
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'
NODE = shutil.which('node')
TOUCHED_JS = ['company.js', 'company_fin.js', 'company_backlog.js', 'company_cmp_backlog.js']

PACK = {
    'latest_end': '2026-11-01', 'n': 3, 'n_live': 3, 'alias': {}, 'groups': {},
    'rows': {
        'BIG': {'ccy': 'USD', 'k': {'rpo': 664000.0, 'cov': 9.251, 'yoy': 0.4584, 'qoq': 0.0408, 'b2b': 2.344, 'add': 26000.0,
                                    'ttm': 71776.0, 'stale': False, 'end': '2026-08-31', 'rank': 3}},
        'NVD': {'ccy': 'USD', 'k': {'rpo': 3200.0, 'cov': 0.011, 'yoy': 0.6842, 'qoq': 0.2308, 'b2b': 1.006, 'add': 600.0,
                                    'ttm': 302969.0, 'stale': False, 'end': '2026-07-26', 'rank': 154}},
        'OLD': {'ccy': 'USD', 'k': {'rpo': 21333.0, 'cov': 40.266, 'stale': True, 'end': '2025-12-31'}},
        'STL': {'ccy': 'USD', 'k': {'rpo': 900.0, 'cov': 2.0, 'stale': True, 'end': '2024-12-31'}},
    },
    'cur': {
        'NVD': {'name': 'NVIDIA Corporation', 'sym': 'NVD', 'total_bn': 29.0, 'measure': 'cloud capacity commitments',
                'as_of': '2026-07-26', 'side': 'buyer', 'customers': []},
        'BUY': {'name': 'Meta Platforms Inc Class A', 'sym': 'BUY', 'total_bn': 628.3, 'measure': 'purchase commitments',
                'as_of': '2026-06-30', 'side': 'buyer', 'customers': []},
        'OLD': {'name': 'Nebius Group N.V.', 'sym': 'OLD', 'total_bn': 37.49, 'measure': 'RPO', 'as_of': '2026-06-30',
                'side': 'seller', 'top_share': 0.464, 'customers': [{'name': 'Microsoft', 'bn': 17.4, 'type': 'bigtech'}]},
    },
    'cp': {'Microsoft': {'sym': 'CUS', 'type': 'bigtech', 'rating': 'AAA', 'ig': True}},
}

HARNESS = r"""
const vm = require('vm'), fs = require('fs'), path = require('path');
const [WEB, packPath] = process.argv.slice(2);
const D = JSON.parse(fs.readFileSync(packPath, 'utf8'));
const store = {}, errs = [];
let fetches = 0;
/* stub elements: #cv-blg sits in the Financials pane when inFin */
const mk = (id, inFin) => ({ id, hidden: id === 'cv-blg', innerHTML: '', dataset: {}, onclick: null,
  closest: q => (inFin && q === '[data-cvpane="financials"]' ? {} : null),
  querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, after() {} });
const DOM = {};
const setDom = inFin => { for (const k of Object.keys(DOM)) delete DOM[k]; for (const id of ['cv-fin', 'cv-blg', 'cv-blg-more']) DOM[id] = mk(id, inFin && id !== 'cv-fin'); };
const ctx = {
  console: { log() {}, warn() {}, info() {}, error: (...a) => errs.push(a.map(x => (x && x.stack) || String(x)).join(' ')) },
  TextEncoder, Map, Set, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, Error, isFinite, parseFloat, parseInt, setTimeout, clearTimeout,
  localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
  esc: s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
  fmtNum: (v, d = 1) => (typeof v === 'number' && isFinite(v) ? v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) : '—'),
  dispSym: s => s, DATA_DIR: 'data/',
  cvMedian: () => null,
  cvQ: id => DOM[id] || null,
  document: { getElementById: id => DOM[id] || null, addEventListener() {} },
  CV: { S: null, fsub: null, el: null, sec: 'financials' },
  CV_CUTS: [['riv', 'Competitors']],
  fetch: url => { fetches++; return /backlog\.json/.test(url) ? Promise.resolve({ ok: true, json: () => Promise.resolve(D) }) : Promise.reject(new Error('no network in tests')); },
  requestAnimationFrame: () => 0,
};
ctx.window = ctx;
ctx.DOM = DOM;
vm.createContext(ctx);
for (const f of ['company_fin.js', 'company_backlog.js']) vm.runInContext(fs.readFileSync(path.join(WEB, f), 'utf8'), ctx, { filename: f });
ctx.__setDom = setDom; ctx.__fetches = () => fetches;
vm.runInContext(String.raw`globalThis.__run = async () => {
  const R = {};
  const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
  const sc = (a, k) => a.map(x => x * k);
  const qrev = sc([120, 110, 100, 95, 90, 85, 80, 76, 72, 70, 68, 66, 64], 1e9), yrev = sc([420, 330, 280, 240, 200, 170], 1e9);
  const rec = () => ({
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
  });
  const BAD = /undefined|NaN|\[object Object\]/;
  const order = html => [...html.matchAll(/data-fintab="([a-z]+)"/g)].map(m => m[1]);
  const open = sym => { FIN.S = { symbol: sym, sector: 'Information Technology', region: 'United States' }; CV.S = FIN.S; FIN.d = rec(); FIN.loaded = true; FIN.guide = { rows: {} }; FIN.want = null; };
  const strip = () => finStripHtml(finMetrics('y'));
  const cards = html => (html.match(/class="fin-kpi fin-kc/g) || []).length;

  /* ── A. Financials pane holds #cv-blg; backlog.json not loaded yet ── */
  __setDom(true);
  open('BIG'); FIN.tab = 'sum';
  R.A_avail = finAvail().backlog === undefined ? 'undefined' : finAvail().backlog;
  R.A_fetched = __fetches();                                      // asking started the load
  R.A_chips = order(finChipsHtml('sum'));
  const s0 = strip(); R.A_next = s0.includes('Next report'); R.A_card = s0.includes('>Backlog<');
  await BLG.p; await new Promise(r => setTimeout(r, 0));

  /* ── B. the pack landed ── */
  R.B_has = Object.fromEntries(['BIG', 'NVD', 'OLD', 'STL', 'BUY', 'CUS', 'KOX', ''].map(s => [s || 'none', blgHasData(s)]));
  R.B_amt = Object.fromEntries(['BIG', 'NVD', 'OLD', 'STL', 'BUY', 'CUS', 'KOX'].map(s => [s, blgAmtText(s)]));
  R.B_kpi = Object.fromEntries(['BIG', 'NVD', 'OLD', 'STL', 'BUY', 'CUS', 'KOX'].map(s => [s, blgKpi(s)]));
  R.B_bad = Object.entries(R.B_kpi).filter(([s, o]) => o && Object.values(o).some(v => BAD.test(String(v)))).map(([s]) => s);
  open('BIG');
  const chips = finChipsHtml('sum');
  R.B_chips = order(chips);
  R.B_chipAmt = /data-fintab="backlog"[^>]*>Backlog<span class="n">\$664B<\/span>/.test(chips);
  const sb = strip();
  R.B_cards = cards(sb); R.B_next = sb.includes('Next report'); R.B_card = /data-fintab="backlog"[^>]*><div class="k">Backlog<\/div><div class="v good">\$664B<\/div>/.test(sb);
  R.B_stripBad = BAD.test(sb);
  open('KOX');
  const sk = strip();
  R.K_chips = order(finChipsHtml('sum')); R.K_next = sk.includes('Next report'); R.K_card = sk.includes('data-fintab="backlog"');
  open('BUY');
  R.U_card = /<div class="k">Supplier commitments<\/div><div class="v ">\$628B<\/div>/.test(strip());

  /* ── C. CV.fsub = 'backlog' (an old link, a board row) opens the view, then clears ── */
  open('BIG'); FIN.tab = 'sum';
  CV.fsub = 'backlog'; R.C_take = finTakeFsub(); R.C_cleared = CV.fsub === null; R.C_want = FIN.want;
  R.C_tab = finTab(); R.C_wantAfter = FIN.want; R.C_tabAfter = FIN.tab;
  open('KOX'); FIN.tab = 'sum';
  CV.fsub = 'backlog'; finTakeFsub(); R.C_noBlg = finTab();
  CV.fsub = 'earnings'; R.C_earn = [finTakeFsub(), FIN.want];

  /* ── D. the view switch: #cv-blg under the chip line on Backlog only ── */
  open('NVD'); FIN.tab = 'backlog'; FIN.want = null;
  finPaint();
  R.D_blg = [FIN.painted, DOM['cv-blg'].hidden, DOM['cv-blg-more'].hidden, DOM['cv-fin'].innerHTML.includes('fin-wrap'), DOM['cv-fin'].innerHTML.includes('fin-nav')];
  FIN.tab = 'stm'; finPaint();
  R.D_stm = [FIN.painted, DOM['cv-blg'].hidden, DOM['cv-blg-more'].hidden, DOM['cv-fin'].innerHTML.includes('fin-wrap')];
  open('KOX'); FIN.tab = 'backlog'; finPaint();                    // a stored Backlog view the company lacks: Summary
  R.D_fallback = [FIN.painted, DOM['cv-blg'].hidden];

  /* ── E. the old layout: #cv-blg outside the Financials pane — Financials as before ── */
  __setDom(false);
  open('BIG'); FIN.tab = 'sum';
  R.E_avail = finAvail().backlog; R.E_chips = order(finChipsHtml('sum'));
  const se = strip(); R.E_next = se.includes('Next report'); R.E_card = se.includes('data-fintab="backlog"');
  DOM['cv-blg'].hidden = false; FIN.tab = 'stm'; finPaint(); R.E_untouched = DOM['cv-blg'].hidden === false;
  return R;
};`, ctx);
ctx.__run().then(out => process.stdout.write(JSON.stringify({ out, errs })), e => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
"""


@unittest.skipUnless(NODE, 'node not installed')
class SyntaxTest(unittest.TestCase):
    def test_node_check(self):
        for f in TOUCHED_JS:
            r = subprocess.run([NODE, '--check', str(WEB / f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f'{f}: {r.stderr[:400]}')


def _fn(src, name):
    m = re.search(r'^function %s\(.*?\n}\n' % re.escape(name), src, re.S | re.M)
    return m.group(0) if m else ''


class RoutingStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cv = (WEB / 'company.js').read_text(encoding='utf-8')

    def test_backlog_is_not_a_tab(self):
        m = re.search(r'const CV_SECS = (\[.*?\]);', self.cv)
        self.assertTrue(m)
        ids = re.findall(r"\['([a-z]+)', '", m.group(1))
        self.assertNotIn('backlog', ids)
        self.assertEqual(ids[0], 'overview')                       # 360° and Case now sit between Overview and Financials
        self.assertIn('financials', ids)
        self.assertIn("const CV_SEC_ALIAS = { earnings: ['financials', 'earnings'], backlog: ['financials', 'backlog'], bonds: ['financials', 'bonds'] };", self.cv)   # + Bonds, 2026-11-28 night (tests/test_cv_fin_bonds.py)

    def test_backlog_section_lives_in_the_financials_pane(self):
        cv = self.cv
        self.assertNotIn("${pane('backlog')}", cv)
        self.assertEqual(cv.count('id="cv-blg"'), 1)
        fin, edd, blg, charts = (cv.index("${pane('financials')}"), cv.index('id="cv-edd"'), cv.index('id="cv-blg"'), cv.index("${pane('charts')}"))
        self.assertLess(fin, edd)
        self.assertLess(edd, blg)
        self.assertLess(blg, charts)
        tag = cv[cv.rindex('<section', 0, blg):cv.index('>', blg) + 1]
        self.assertIn('hidden', tag, 'the Backlog section starts hidden: company_fin.js shows it on its Backlog view only')

    def test_early_paint_and_no_backlog_sec_checks(self):
        early = _fn(self.cv, 'cvSecEarly')
        self.assertIn("CV.sec === 'financials' && typeof blgRender === 'function'", early)
        self.assertNotIn("CV.sec === 'backlog'", self.cv)
        self.assertEqual(self.cv.count('blgRender(S, CV.peers)'), 1)   # still painted with the peers

    def test_norm_sec_runs_first(self):
        norm = _fn(self.cv, 'cvNormSec')
        self.assertIn('CV_SEC_ALIAS[CV.sec]', norm)
        for name in ('cvShowPane', 'cvSecEarly', 'cvHashFor'):
            body = _fn(self.cv, name)
            self.assertTrue(body, name)
            first = body.split('\n')[1].strip()
            self.assertEqual(first, 'cvNormSec();', f'{name} must normalise CV.sec first')


@unittest.skipUnless(NODE, 'node not installed')
class RoutingVmTest(unittest.TestCase):
    """company.js's own alias / hash functions, lifted out by name and run against a CV stub."""

    def test_aliases(self):
        cv = (WEB / 'company.js').read_text(encoding='utf-8')
        names = ['cvHashSym', 'cvHashOpts', 'cvHashFor', 'cvNormSec']
        src = []
        for k in ('CV_FACES', 'CV_CUTS', 'CV_SECS'):
            m = re.search(r'^const %s = .*?;\n' % k, cv, re.S | re.M)
            self.assertTrue(m, k)
            src.append(m.group(0))
        src.append("const CV_FACE_IDS = new Set(CV_FACES.map(f => f[0]));\nconst CV_CUT_IDS = new Set(CV_CUTS.map(c => c[0]));\n"
                   "const CV_SEC_IDS = new Set(CV_SECS.map(x => x[0]));\n")
        m = re.search(r'^const CV_SEC_ALIAS = .*?;\n', cv, re.M)
        self.assertTrue(m)
        src.append(m.group(0))
        for n in names:
            body = _fn(cv, n)
            self.assertTrue(body, n)
            src.append(body)
        js = '\n'.join(src) + r"""
const CV = { sec: 'overview', fsub: null, face: 'sum', cut: null, keep: null, board: null };
const out = {};
out.hashBacklog = cvHashOpts('#company=ORCL&sec=backlog');
out.hashEarnings = cvHashOpts('#company=ORCL&sec=earnings');
out.hashFin = cvHashOpts('#company=ORCL&sec=financials');
CV.sec = 'backlog'; out.forBacklog = [cvHashFor('ORCL'), CV.sec, CV.fsub];
CV.sec = 'earnings'; CV.fsub = null; out.forEarnings = [cvHashFor('MSFT'), CV.sec, CV.fsub];
CV.sec = 'peers'; CV.fsub = null; cvNormSec(); out.peers = [CV.sec, CV.fsub];
process.stdout.write(JSON.stringify(out));
"""
        r = subprocess.run([NODE, '-e', js], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        out = json.loads(r.stdout)
        self.assertEqual(out['hashBacklog'], {'sec': 'financials', 'fsub': 'backlog'})
        self.assertEqual(out['hashEarnings'], {'sec': 'financials', 'fsub': 'earnings'})
        self.assertEqual(out['hashFin'], {'sec': 'financials'})
        self.assertEqual(out['forBacklog'], ['#company=ORCL&sec=financials', 'financials', 'backlog'])
        self.assertEqual(out['forEarnings'], ['#company=MSFT&sec=financials', 'financials', 'earnings'])
        self.assertEqual(out['peers'], ['peers', None])


class ModuleStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fin = (WEB / 'company_fin.js').read_text(encoding='utf-8')
        cls.blg = (WEB / 'company_backlog.js').read_text(encoding='utf-8')
        cls.bcss = (WEB / 'company_backlog.css').read_text(encoding='utf-8')

    def test_fin_contract(self):
        self.assertIn("['guide', 'Guidance'], ['backlog', 'Backlog'], ['bonds', 'Bonds & debt'], ['read', 'Quarter read']", self.fin)
        self.assertIn("finBlgCard() || finNextCard()", self.fin)
        self.assertIn("CV.fsub !== 'backlog'", self.fin)
        self.assertIn("finBlgShow(tab === 'backlog');", _fn(self.fin, 'finPaint'))
        self.assertIn("f.hidden = (FIN.painted === 'backlog' && !!finBlgEl())", _fn(self.fin, 'finFootPaint'))
        # every reach into company_backlog.js is guarded (the file may not have loaded)
        for name in ('blgHasData', 'blgKpi', 'blgAmtText', 'blgRedraw'):
            self.assertIn(f"typeof {name} === 'function'" if name in ('blgAmtText', 'blgRedraw') else f"typeof {name} !== 'function'", self.fin, name)

    def test_backlog_helpers_and_guards(self):
        for fn in ('blgInFin', 'blgOpenSec', 'blgAmtText', 'blgHasData', 'blgKpi', 'blgFinSync'):
            self.assertRegex(self.blg, r'\bfunction %s\(' % fn, fn)
        self.assertIn("blgTry(blgFinSync)", self.blg)                     # the chips redraw when the pack lands
        self.assertIn("if (nchip) nchip.textContent = blgAmtText(S.symbol);", self.blg)
        self.assertIn("${blgInFin() ? '' : '<h3>Backlog</h3>'}", _fn(self.blg, 'blgRender'))
        # links and tips name the new place (comments may still say what the old tab was)
        for old in ('— Backlog tab', 'Competitor Analysis, Backlog tab', 'open its Backlog tab'):
            self.assertNotIn(old, self.blg, old)

    def test_css_frame_and_tokens(self):
        mark = '2026-11-28 PM: Backlog is a view of Financials'
        self.assertIn(mark, self.bcss)
        block = re.sub(r'/\*.*?\*/', '', self.bcss.split(mark, 1)[1], flags=re.S)
        self.assertIn('[data-cvpane="financials"] > #cv-blg {', block)
        self.assertIn('[data-cvpane="financials"] > #cv-blg[hidden]', block)
        self.assertEqual(re.findall(r'#[0-9a-fA-F]{3,8}\b', block.replace('#cv-blg', '')), [])
        self.assertEqual(re.findall(r'\brgba?\(', block), [])


@unittest.skipUnless(NODE, 'node not installed')
class FinBacklogVmTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'backlog.json'
            p.write_text(json.dumps(PACK), encoding='utf-8')
            r = subprocess.run([NODE, '-', str(WEB), str(p)], input=HARNESS, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise AssertionError(f'harness failed: {r.stderr[:1500]}')
        data = json.loads(r.stdout)
        cls.R, cls.errs = data['out'], data['errs']

    def test_no_console_errors(self):
        self.assertEqual(self.errs, [])

    def test_before_the_pack_lands(self):
        R = self.R
        self.assertEqual(R['A_avail'], 'undefined')
        self.assertGreaterEqual(R['A_fetched'], 1)
        self.assertNotIn('backlog', R['A_chips'])
        self.assertTrue(R['A_next'])
        self.assertFalse(R['A_card'])

    def test_has_data_and_amounts(self):
        R = self.R
        self.assertEqual(R['B_has'], {'BIG': True, 'NVD': True, 'OLD': True, 'STL': True, 'BUY': True, 'CUS': True, 'KOX': False, 'none': False})
        self.assertEqual(R['B_amt'], {'BIG': '$664B', 'NVD': '$3.2B', 'OLD': '$38B', 'STL': '', 'BUY': '$628B', 'CUS': '', 'KOX': ''})
        self.assertEqual(R['B_bad'], [])

    def test_kpi_per_kind(self):
        K = self.R['B_kpi']
        self.assertEqual((K['BIG']['k'], K['BIG']['v'], K['BIG']['cls']), ('Backlog', '$664B', 'good'))
        self.assertEqual(K['BIG']['s'], 'covers 9.3 yrs · B2B 2.3×')
        self.assertEqual((K['NVD']['v'], K['NVD']['cls'], K['NVD']['s']), ('$3.2B', '', 'covers ≈1 wk · B2B 1.0×'))
        self.assertIn('committed $29.0B to suppliers', K['NVD']['tip'])
        self.assertEqual((K['OLD']['k'], K['OLD']['v'], K['OLD']['s']), ('Backlog', '$38B', 'RPO · Jun 2026'))
        self.assertIn('is old', K['OLD']['tip'])
        self.assertIsNone(K['STL'])                                   # only an old SEC figure: keeps Next report
        self.assertEqual((K['BUY']['k'], K['BUY']['v'], K['BUY']['s']), ('Supplier commitments', '$628B', 'buyer side · Jun 2026'))
        self.assertEqual((K['CUS']['k'], K['CUS']['v'], K['CUS']['s']), ('In others’ backlogs', '$17.4B', 'owed to 1 supplier'))
        self.assertIsNone(K['KOX'])
        for s, o in K.items():
            if o:
                self.assertTrue(o['tip'].endswith('Click for the Backlog view.'), s)

    def test_chip_and_card(self):
        R = self.R
        self.assertEqual(R['B_chips'], ['sum', 'stm', 'backlog'])
        self.assertTrue(R['B_chipAmt'], 'the chip carries the old tab amount')
        self.assertTrue(R['B_card'], 'the Backlog card is on the verdict row')
        self.assertFalse(R['B_next'], 'it replaces Next report')
        self.assertLessEqual(R['B_cards'], 8)
        self.assertFalse(R['B_stripBad'])
        self.assertTrue(R['U_card'])

    def test_company_without_backlog(self):
        R = self.R
        self.assertEqual(R['K_chips'], ['sum', 'stm'])
        self.assertTrue(R['K_next'])
        self.assertFalse(R['K_card'])

    def test_fsub_opens_the_view(self):
        R = self.R
        self.assertTrue(R['C_take'])
        self.assertTrue(R['C_cleared'])
        self.assertEqual(R['C_want'], ['backlog'])
        self.assertEqual(R['C_tab'], 'backlog')
        self.assertIsNone(R['C_wantAfter'])
        self.assertEqual(R['C_tabAfter'], 'backlog')
        self.assertEqual(R['C_noBlg'], 'sum')
        self.assertEqual(R['C_earn'], [True, ['read', 'qual']])

    def test_view_switch(self):
        R = self.R
        self.assertEqual(R['D_blg'], ['backlog', False, False, False, True])    # view body hidden, chip line kept
        self.assertEqual(R['D_stm'], ['stm', True, True, True])
        self.assertEqual(R['D_fallback'], ['sum', True])

    def test_old_layout_untouched(self):
        R = self.R
        self.assertFalse(R['E_avail'])
        self.assertNotIn('backlog', R['E_chips'])
        self.assertTrue(R['E_next'])
        self.assertFalse(R['E_card'])
        self.assertTrue(R['E_untouched'])


if __name__ == '__main__':
    unittest.main()
