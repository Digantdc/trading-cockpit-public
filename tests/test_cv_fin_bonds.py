"""Locks down: Bonds merged into Financials (2026-11-28 night — owner: "Move Bonds to Financials section").

The old Bonds tab (the Debt & loans card + the bond family card) is a view of the Financials tab:
Summary · Statements · Quality tests · Guidance · Backlog · Bonds & debt · Quarter read. The view shows ONE card at a time on a
small chip row (Bonds · Debt & loans, pick kept in localStorage company-fin-bnd); the chip shows when either card has data and
carries the official rating (amber below investment grade) or, unrated, the bond count. company.js routes the old tab: no
'bonds' in CV_SECS, CV_SEC_ALIAS.bonds = ['financials', 'bonds'], #cv-bnd (holding #cv-bonds and #cv-debt) in the Financials
pane after #cv-blg, the debt card painted on Financials, the head refreshed when the bonds pack lands. The bond list folds past
the nearest 12 maturities (TSMC's 80 bonds made the view three screens tall).

  python3 -m pytest -q tests/test_cv_fin_bonds.py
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


def _lift(src, name, kind='function'):
    """The source of `function name(` or `const name =` up to its balanced closing brace (one-liners included)."""
    m = re.search(r'^%s %s\b' % (kind, re.escape(name)), src, re.M)
    if not m:
        return ''
    i = src.index('{', m.end()) if kind == 'function' else m.end()
    if kind == 'const':
        end = src.index(';\n', m.end())
        if '{' not in src[m.end():end] and '[' not in src[m.end():end]:
            return src[m.start():end + 2]
        i = min(x for x in (src.find('{', m.end()), src.find('[', m.end())) if x >= 0)
    depth, j = 0, i
    while j < len(src):
        c = src[j]
        if c in '{[':
            depth += 1
        elif c in '}]':
            depth -= 1
            if depth == 0:
                stop = src.index('\n', j)
                return src[m.start():stop + 1]
        j += 1
    return ''


class RoutingStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cv = (WEB / 'company.js').read_text(encoding='utf-8')
        cls.css = (WEB / 'company.css').read_text(encoding='utf-8')
        cls.dbt = (WEB / 'company_debt.js').read_text(encoding='utf-8')

    def test_bonds_is_not_a_tab(self):
        m = re.search(r'const CV_SECS = (\[.*?\]);', self.cv)
        ids = re.findall(r"\['([a-z]+)', '", m.group(1))
        self.assertNotIn('bonds', ids)
        self.assertEqual(ids[0], 'overview')                       # tabs added since (360°, Case, AI models) don't break this
        for t in ('financials', 'moves', 'charts', 'peers', 'product', 'compute'):
            self.assertIn(t, ids)
        self.assertEqual(ids[-1], 'market')                       # All companies stays last (cv-revamp)
        self.assertIn("bonds: ['financials', 'bonds'] };", self.cv)
        self.assertNotIn("CV.sec === 'bonds'", self.cv)

    def test_cards_live_in_the_financials_pane(self):
        cv = self.cv
        self.assertNotIn("${pane('bonds')}", cv)
        for i in ('cv-bnd', 'cv-bonds', 'cv-debt'):
            self.assertEqual(cv.count(f'id="{i}"'), 1, i)
        fin, blg, bnd, bonds, debt, charts = (cv.index("${pane('financials')}"), cv.index('id="cv-blg"'), cv.index('id="cv-bnd"'),
                                              cv.index('id="cv-bonds"'), cv.index('id="cv-debt"'), cv.index("${pane('charts')}"))
        self.assertTrue(fin < blg < bnd < bonds < debt < charts)
        after = cv[cv.index('</section>', debt) + len('</section>'):].lstrip()
        self.assertTrue(after.startswith('</div>'), 'both cards sit inside the #cv-bnd wrapper')
        tag = cv[cv.rindex('<div', 0, bnd):cv.index('>', bnd) + 1]
        self.assertIn('hidden', tag, 'the wrapper starts hidden: company_fin.js shows it on its Bonds & debt view only')

    def test_paint_hooks(self):
        early = _lift(self.cv, 'cvSecEarly')
        self.assertIn("CV.sec === 'financials' && typeof dbtRender === 'function'", early)
        self.assertIn("typeof finHeadRefresh === 'function'", _lift(self.cv, 'cvPaintBondsBlock'))
        self.assertIn('are on Financials ▸ Bonds &amp; debt →', self.cv)            # the Overview Credit card's link
        self.assertIn('data-cvsec="bonds"', _lift(self.cv, 'cvCreditSnapHtml'))   # still routed through the alias
        self.assertRegex(self.dbt, r"DBT\.rec = rec \|\| null;\n\s+dbtPaint\(\);\n\s+if \(typeof finHeadRefresh === 'function'\)")

    def test_bond_list_fold_css(self):
        self.assertIn('.cv-bondlist-wrap:not(.open) tr.cv-bl-x { display: none; }', self.css)
        self.assertIn('.cv-bl-more {', self.css)
        self.assertIn("t.closest('[data-cvbl]')", _lift(self.cv, 'cvOnLayerClick'))


class FinStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fin = (WEB / 'company_fin.js').read_text(encoding='utf-8')

    def test_view_contract(self):
        m = re.search(r"const FIN_TABS = (\[.*?\]);", self.fin)
        self.assertEqual(re.findall(r"\['([a-z]+)', '", m.group(1)), ['sum', 'stm', 'qual', 'guide', 'backlog', 'bonds', 'read'])
        self.assertIn("A.bonds = finBndHas();", _lift(self.fin, 'finAvail'))
        self.assertIn("'backlog', 'bonds'].find(x => A[x])", _lift(self.fin, 'finTab'))
        paint = _lift(self.fin, 'finPaint')
        self.assertIn("else if (tab === 'bonds') body = finSafe(finBndNavHtml, '');", paint)
        self.assertIn("finBndShow(tab === 'bonds');", paint)
        self.assertIn("(FIN.painted === 'bonds' && !!finBndEl())", _lift(self.fin, 'finFootPaint'))
        self.assertIn("closest('[data-finbnd]')", _lift(self.fin, 'finOnClick'))
        self.assertIn(".fin-v-bonds", _lift(self.fin, 'finHeadRefresh'))
        self.assertIn("c.bonds = bc", _lift(self.fin, 'finTabCounts'))
        self.assertIn('bonds:', _lift(self.fin, 'FIN_TAB_TIP', 'const'))


@unittest.skipUnless(NODE, 'node not installed')
class VmTest(unittest.TestCase):
    """The real functions, lifted by name, run in node against stubs."""

    @classmethod
    def setUpClass(cls):
        cls.cv = (WEB / 'company.js').read_text(encoding='utf-8')
        cls.fin = (WEB / 'company_fin.js').read_text(encoding='utf-8')

    def _run(self, src):
        r = subprocess.run([NODE, '-e', src], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1200:])
        return json.loads(r.stdout)

    def test_aliases(self):
        cv = self.cv
        src = [re.search(r'^const %s = .*?;\n' % k, cv, re.S | re.M).group(0) for k in ('CV_FACES', 'CV_CUTS', 'CV_SECS')]
        src.append("const CV_FACE_IDS = new Set(CV_FACES.map(f => f[0]));\nconst CV_CUT_IDS = new Set(CV_CUTS.map(c => c[0]));\n"
                   "const CV_SEC_IDS = new Set(CV_SECS.map(x => x[0]));\n")
        src.append(re.search(r'^const CV_SEC_ALIAS = .*?;\n', cv, re.M).group(0))
        src += [_lift(cv, n) for n in ('cvHashSym', 'cvHashOpts', 'cvHashFor', 'cvNormSec')]
        out = self._run('\n'.join(src) + r"""
const CV = { sec: 'overview', fsub: null, face: 'sum', cut: null, keep: null, board: null };
const out = {};
out.hash = cvHashOpts('#company=KO&sec=bonds');
CV.sec = 'bonds'; out.forBonds = [cvHashFor('KO'), CV.sec, CV.fsub];
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(out['hash'], {'sec': 'financials', 'fsub': 'bonds'})
        self.assertEqual(out['forBonds'], ['#company=KO&sec=financials', 'financials', 'bonds'])

    def test_view_logic(self):
        fin = self.fin
        names = ['finBndEl', 'finBndFam', 'finDbtHas', 'finBndEach', 'finBndHas', 'finBnd', 'finBndNavHtml', 'finBndShow',
                 'finBndBadge', 'finTakeFsub']
        src = [_lift(fin, k, 'const') for k in ('FIN_LS_BND', 'FIN_BNDS', 'FIN_BND_TIP')] + [_lift(fin, n) for n in names]
        for s, n in zip(src, ['FIN_LS_BND', 'FIN_BNDS', 'FIN_BND_TIP'] + names):
            self.assertTrue(s, n)
        out = self._run(r"""
const store = {};
const localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
function finLs(k, d) { const v = localStorage.getItem(k); return v === null ? d : v; }
function finLsSet(k, v) { localStorage.setItem(k, v); }
const finNum = v => typeof v === 'number' && isFinite(v);
function finSafe(fn, d) { try { const v = fn(); return v === undefined ? d : v; } catch (e) { return d; } }
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function finWantFromEdd() { return ['read', 'qual']; }
let inPane = true;
const mk = id => ({ id, hidden: true, closest: sel => (id === 'cv-bnd' && inPane && sel === '[data-cvpane="financials"]' ? {} : null) });
const els = { 'cv-bnd': mk('cv-bnd'), 'cv-bonds': mk('cv-bonds'), 'cv-debt': mk('cv-debt') };
const cvQ = id => els[id] || null;
const FIN = { S: { symbol: 'KO' }, bnd: null, want: null };
const CV = { cb: undefined, fsub: null };
const cvCbRow = s => (CV.cb && CV.cb.rows && CV.cb.rows[s]) || null;
const cvBondLine = S => S.symbol;
const DBT = { S: null, rec: undefined, idx: undefined };
function dbtRender() {}
""" + '\n'.join(src) + r"""
const out = {};
out.loading = [finBndHas(), finBndEach()];
CV.cb = { rows: { KO: { official_l: 'A+', official: 5, implied_l: 'AA-', junk_dist: 6, n_all: 47, bonds: [] },
                  CRWV: { official_l: 'B', official: 15, implied_l: 'B', junk_dist: -4, n_all: 8 },
                  CONV: { official_l: 'NR', official: 500, n_all: 3, bonds: [1, 2, 3] } } };
out.halfKnown = finBndHas();                                    // the bonds pack is enough to say yes
DBT.idx = { b: { DEBTONLY: 3, CRWV: 1 } };
out.ko = { has: finBndHas(), each: finBndEach(), cur: finBnd(finBndEach()), badge: finBndBadge(), nav: finBndNavHtml() };
store['company-fin-bnd'] = 'dbt';
out.koStoredDebt = finBnd(finBndEach());                         // KO has no debt record: the pick gives way
FIN.S = { symbol: 'CRWV' };
out.crwv = { cur: finBnd(finBndEach()), badge: finBndBadge(), nav: finBndNavHtml() };
finBndShow(true); out.showDebt = [els['cv-bnd'].hidden, els['cv-bonds'].hidden, els['cv-debt'].hidden];
finBndShow(false); out.hide = els['cv-bnd'].hidden;
FIN.S = { symbol: 'DEBTONLY' }; DBT.S = { symbol: 'DEBTONLY' }; DBT.rec = { rows: [] };
out.debtOnly = { has: finBndHas(), cur: finBnd(finBndEach()), badge: finBndBadge() };
FIN.S = { symbol: 'CONV' }; DBT.S = null;
out.unrated = finBndBadge();
FIN.S = { symbol: 'NONE' };
out.none = finBndHas();
CV.fsub = 'bonds'; FIN.S = { symbol: 'KO' };
out.fsub = [finTakeFsub(), FIN.want, FIN.bnd, CV.fsub, finBnd(finBndEach())];
inPane = false; out.oldLayout = finBndHas();
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(out['loading'], [None, {}])             # undefined (still loading) → null / dropped in JSON
        self.assertTrue(out['halfKnown'])
        ko = out['ko']
        self.assertTrue(ko['has'])
        self.assertEqual(ko['each'], {'bnd': True, 'dbt': False})
        self.assertEqual(ko['cur'], 'bnd')
        self.assertEqual(ko['badge'], {'t': 'A+', 'cls': '', 'tip': 'rated A+, spreads say AA- · 47 bonds'})
        self.assertIn('data-finbnd="bnd"', ko['nav'])
        self.assertNotIn('data-finbnd="dbt"', ko['nav'], 'no Debt & loans chip without a debt record')
        self.assertEqual(out['koStoredDebt'], 'bnd')
        crwv = out['crwv']
        self.assertEqual(crwv['cur'], 'dbt')                     # the stored pick, and CRWV has a debt record
        self.assertEqual(crwv['badge']['cls'], 'a', 'below investment grade → amber')
        self.assertIn('Debt &amp; loans', crwv['nav'])
        self.assertEqual(out['showDebt'], [False, True, False])
        self.assertTrue(out['hide'])
        self.assertEqual(out['debtOnly'], {'has': True, 'cur': 'dbt', 'badge': None})
        self.assertEqual(out['unrated'], {'t': 3, 'tip': 'no agency rating · 3 bonds'})
        self.assertFalse(out['none'])
        self.assertEqual(out['fsub'], [True, ['bonds'], 'bnd', None, 'bnd'])
        self.assertFalse(out['oldLayout'])
        blob = json.dumps(out)
        self.assertNotIn('undefined', blob)
        self.assertNotIn('NaN', blob)

    def test_bond_list_fold(self):
        cv = self.cv
        src = [_lift(cv, 'CV_BOND_ROWS', 'const'), _lift(cv, 'cvBondListHtml')]
        self.assertTrue(all(src))
        out = self._run(r"""
const cvFin = v => typeof v === 'number' && isFinite(v);
const fmtNum = (v, d) => Number(v).toFixed(d), fmtInt = v => String(Math.round(v)), fmtMoney = v => '$' + v;
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const cvGradeSpan = s => s, cvCodeLabel = c => 'A' + c;
const CV_BOND_TIP = { conv: '', eq: '', est: '', estGs: '' }, CV_BOND_SRC = { tv: ['TV', 'TradingView'] };
""" + '\n'.join(src) + r"""
const row = i => [i + 1, 4.5, 0, 0, 99.5, 'USD', 'KO' + i, 'KO 4% ' + (2027 + i), 80, 3.2, 1e9, 5, 4, 'tv', i === 18 ? 0 : 1, 0, null, null];
const many = cvBondListHtml({ n_all: 20, bonds: Array.from({ length: 20 }, (_, i) => row(i)) });
const few = cvBondListHtml({ n_all: 15, bonds: Array.from({ length: 15 }, (_, i) => row(i)) });
process.stdout.write(JSON.stringify({
  manyRows: (many.match(/<tr[ >]/g) || []).length - 1, manyX: (many.match(/cv-bl-x/g) || []).length,
  btn: (many.match(/<button[^>]*data-cvbl="(\d+)"[^>]*>([^<]*)<\/button>/) || []).slice(1),
  unprXd: /class="muted cv-unpriced cv-bl-x"/.test(many),
  fewX: (few.match(/cv-bl-x/g) || []).length, fewBtn: /data-cvbl/.test(few) }));
""")
        self.assertEqual(out['manyRows'], 20)
        self.assertEqual(out['manyX'], 8)                        # rows 13–20 fold
        self.assertEqual(out['btn'], ['8', 'Show 8 more'])
        self.assertTrue(out['unprXd'])
        self.assertEqual(out['fewX'], 0)                         # 15 rows = 12 + 3: shown whole
        self.assertFalse(out['fewBtn'])


if __name__ == '__main__':
    unittest.main()
