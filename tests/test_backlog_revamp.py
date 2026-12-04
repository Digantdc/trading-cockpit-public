"""Static guards for the 2026-11-28 Competitor Analysis revamp of the Backlog tab (lane cv-revamp-backlog).

No browser, no network: reads web/company_backlog.{js,css} and web/company_cmp_backlog.{js,css} as text and, when
node is on PATH, syntax-checks the scripts. Run: python3 -m pytest -q tests/test_backlog_revamp.py
"""
import os
import re
import shutil
import subprocess
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')
MARK = '/* ---------- 2026-11-28 Competitor Analysis revamp'


def _read(name):
    with open(os.path.join(WEB, name), encoding='utf-8') as f:
        return f.read()


def _fn(src, name):
    """Body of a top-level `function name(` up to the next top-level function/const/comment line."""
    m = re.search(r'^function %s\(.*?(?=^(?:function |const |/\* -{5,}))' % re.escape(name), src, re.S | re.M)
    return m.group(0) if m else ''


class BacklogRevamp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read('company_backlog.js')
        cls.css = _read('company_backlog.css')
        cls.bc = _read('company_cmp_backlog.js')
        cls.bcss = _read('company_cmp_backlog.css')

    def test_verdict_is_one_line_with_full_read_fold(self):
        body = _fn(self.js, 'blgVerdictHtml')
        self.assertTrue(body)
        self.assertIn('blgVLine(', body)
        self.assertIn("blgMore('read', 'Full read'", body)      # every sentence of the old paragraph stays reachable
        self.assertNotIn('cmp-call', body)                       # the old multi-line callout is gone
        self.assertIn('white-space: nowrap', self.css[self.css.index('.blg-vl .t'):][:200])

    def test_kpi_cards_capped_at_eight_rest_folded(self):
        self.assertIn("return blgCards(C, 8, 'kpi');", self.js)
        cards = _fn(self.js, 'blgCards')
        self.assertIn('more measure', cards)
        # the tier pills moved onto the cards: visibility, growth, concentration, credit
        tiles = _fn(self.js, 'blgTilesHtml')
        for t in ('blgTierVis', 'blgTierGrow', 'blgTierConc', 'blgTierCredit'):
            self.assertIn(t, tiles, t)

    def test_tables_do_not_reuse_the_tooltip_class(self):
        # .blg-tt is the chart tooltip (position:absolute); the compact tables are .blg-tb
        self.assertNotIn('<table class="blg-tt', self.js)
        self.assertIn('<table class="blg-tb', self.js)
        tail = self.css[self.css.index(MARK):]
        self.assertNotIn('.blg-tt', tail)
        self.assertRegex(tail, r'\.blg-tb \{[^}]*table-layout: fixed')
        self.assertRegex(self.css, r'\.blg-tt \{ position: absolute')

    def test_prose_lists_became_tables(self):
        for gone in ('<h4>Owners in the cap table</h4>', '<h4>Backstops, guarantees, prepays</h4>',
                     'Stakes it holds in its own customers</h4>', '<h4>Stakes ${blgX(exp.name)} holds</h4>',
                     '<h4>Backstops ${blgX(exp.name)} gives</h4>'):
            self.assertNotIn(gone, self.js, gone)
        cust = _fn(self.js, 'blgCustomersHtml')
        self.assertIn("blgTable('cust'", cust)
        self.assertIn("blgTable('prt'", cust)
        exp = _fn(self.js, 'blgExposureHtml')
        self.assertIn("blgTable('exp'", exp)
        self.assertIn("blgTable('ties'", exp)                  # stakes + backstops given: one table, a type column
        self.assertIn('blgRoleChip', exp)

    def test_long_terms_one_line_click_to_open(self):
        trm = _fn(self.js, 'blgTrm')
        self.assertIn('class="blg-trm"', trm)
        self.assertIn('data-tip=', trm)
        self.assertIn('blgToggleTrm', self.js)
        self.assertIn("closest('[data-blg-all]')", self.js)
        self.assertRegex(self.css, r'\.blg-tb tr\.open \.blg-trm \{[^}]*white-space: normal')

    def test_chart_grid_holds_backlog_over_time(self):
        conv = _fn(self.js, 'blgConvHtml')
        self.assertIn('blgChartCardHtml(row, cur', conv)
        self.assertIn('blg-cgrid', conv)
        self.assertIn("blgCards(C, 8, 'conv', 'blg-mini')", conv)
        self.assertIn("blgMore('conv', 'Full read'", conv)
        paint = _fn(self.js, 'blgPaint')
        self.assertNotIn('blgChartCardHtml', paint)            # no longer its own full-width card

    def test_how_to_read_keeps_the_infographics_contract(self):
        # ig_company.js (co-blg-how) reads details.blg-how > summary and > dl
        how = _fn(self.js, 'blgHowHtml')
        self.assertRegex(how, r'<details class="cv-card blg-how"><summary>')
        self.assertIn('<dl>', how)

    def test_every_page_opens_with_a_verdict_line(self):
        paint = _fn(self.js, 'blgPaint')
        for fn in ('blgVerdictHtml', 'blgPeersHeadHtml'):
            self.assertIn(fn, paint, fn)
        self.assertIn('class="blg-bar"', paint)                 # one line of chrome: page chips + as-of
        # 2026-11-28 PM: Same megawatts and Largest backlogs are All companies boards (tests/test_backlog_boards.py);
        # they still open with their verdict line + KPI cards, painted by the board, not by the Backlog tab
        boards = self.js[self.js.index('const BLG_BRD = {'):]
        for fn in ('blgMwHeadHtml', 'blgTopHeadHtml'):
            self.assertNotIn(fn, paint, fn)
            self.assertIn(fn, boards[:600], fn)

    def test_fold_state_and_row_expansion_survive_repaints(self):
        self.assertIn('dataset.blgmore', self.js)
        self.assertIn('all: new Set()', self.js)
        self.assertIn('BLG.all = new Set();', self.js)          # reset when another company opens

    def test_new_css_uses_tokens_only(self):
        tail = self.css[self.css.index(MARK):]
        self.assertIsNone(re.search(r'#[0-9a-fA-F]{3,8}\b', tail), 'hard-coded hex colour in the revamp block')
        self.assertIsNone(re.search(r'\brgba?\(', tail), 'hard-coded rgb colour in the revamp block')

    def test_panel_verdict_one_line(self):
        self.assertIn('<p class="bc-verdict" tabindex="0" data-tip=', self.bc)
        self.assertIn("vv.classList.toggle('open')", self.bc)
        self.assertRegex(self.bcss, r'\.bc-verdict \{[^}]*text-overflow: ellipsis')

    def test_shared_helpers_other_modules_use_are_kept(self):
        # peer_views.js, ig_company.js and others call these
        for fn in ('blgBn', 'blgSym', 'blgCur', 'blgLoc', 'blgM', 'blgSec', 'blgYrs', 'blgX2'):
            self.assertRegex(self.js, r'(const %s =|function %s\()' % (fn, fn), fn)
        for cls in ('.blg-head', '.blg-scroll', '.blg-legend', '.blg-cchip', '.blg-src', '.blg-stack', '.cmp-seg.blg-pages'):
            self.assertIn(cls, self.css, cls)

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_syntax(self):
        for name in ('company_backlog.js', 'company_cmp_backlog.js'):
            r = subprocess.run(['node', '--check', os.path.join(WEB, name)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, name + ': ' + r.stderr[-400:])


if __name__ == '__main__':
    unittest.main()
