"""Scorecard comparison matrix (Model Hub, lane C2 2026-10-07): the pure logic behind the matrix, run under node.

Pins: the address grammar (view · column set · filter slugs, old links still read), the comparator number read
from a record's "vs", the bar geometry per metric family, the two-word not-measurable reasons, and the three
column sets. The functions are lifted verbatim out of web/mrm6_pages.js and web/mrm6_core.js, so the test
breaks if they change shape. No network; skipped when node is not installed.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / 'web'
NODE = shutil.which('node')


def _block(src, start):
    """the text from `start` to the end of its top-level block (a line that is just '}' or '};')"""
    i = src.index(start)
    m = re.compile(r'^\};?$', re.M).search(src, i)
    return src[i:m.end()]


def _run(js):
    pages = (WEB / 'mrm6_pages.js').read_text(encoding='utf-8')
    core = (WEB / 'mrm6_core.js').read_text(encoding='utf-8')
    prelude = '\n'.join([
        "const isNil = v => v === null || v === undefined;",
        "const fmtInt = n => String(Math.round(Number(n)));",
        _block(core, 'const H6 = {'),
        _block(pages, 'const H6_SC = {'),
        _block(pages, 'function h6ScOk('),
        _block(pages, 'function h6ScFromSlugs('),
        _block(pages, 'function h6ScVsNum('),
        _block(pages, 'function h6ScBarVal('),
        _block(pages, 'function h6ScWhy2('),
    ])
    out = subprocess.run([NODE, '-e', prelude + '\nconsole.log(JSON.stringify((() => {' + js + '})()));'],
                         capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, 'node is not installed')
class ScorecardMatrixTest(unittest.TestCase):
    def test_files_parse(self):
        for f in ('mrm6_pages.js', 'mrm6_core.js', 'mrm6_model.js'):
            r = subprocess.run([NODE, '--check', str(WEB / f)], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, f + ': ' + r.stderr[-500:])

    def test_address_grammar(self):
        got = _run("""
          const p = s => { const o = h6ScFromSlugs(s); return [o.view, o.cols, o.f]; };
          return { none: p(''), cards: p('cards+ranker'), table: p('table+profile+t2'), old: p('ranker+t2+live'),
                   all: p('all+descriptive'), junk: p('bogus+constructor+toString'), rating: p('notvalidated+runs-weekly+list+pins+beat') };""")
        self.assertEqual(got['none'], ['table', 'compare', {}])                     # the matrix is the default
        self.assertEqual(got['cards'], ['cards', 'compare', {'cls': 'ranker'}])
        self.assertEqual(got['table'], ['table', 'profile', {'tier': 't2'}])
        self.assertEqual(got['old'], ['table', 'compare', {'cls': 'ranker', 'tier': 't2', 'live': 'live'}])
        self.assertEqual(got['all'], ['table', 'all', {'cls': 'descriptive'}])
        self.assertEqual(got['junk'], ['table', 'compare', {}])                     # prototype names are not classes
        self.assertEqual(got['rating'], ['table', 'compare', {'rating': 'notvalidated', 'runs': 'weekly', 'list': True, 'pins': True, 'live': 'beat'}])

    def test_column_sets_follow_the_brief(self):
        got = _run('return H6_SC.SETS;')
        self.assertEqual(got['compare'], ['id', 'name', 'rating', 'tier', 'runs', 'horizon', 'm1', 'm2', 'm3', 'live', 'beat', 'churn', 'matured', 'state', 'asof'])
        self.assertEqual(got['profile'], ['id', 'name', 'class', 'method', 'features', 'inputs', 'period', 'oos', 'universe', 'horizon', 'tier', 'rating'])
        self.assertEqual(set(got['all']), set(got['compare']) | set(got['profile']))
        self.assertEqual(_run('return H6_SC.PHONE;'), ['id', 'name', 'rating', 'm1', 'live'])

    def test_comparator_number(self):
        got = _run("return ['12-1 momentum +0.0071', 'decile 1 51.8%', 'vol-only 29.49%, base 13.46%', 'all-liquid −0.11', "
                   "'ATR-matched base', '0 (exact)', 2.43, null].map(h6ScVsNum);")
        self.assertEqual(got, [0.0071, 51.8, 13.46, -0.11, None, None, 2.43, None])

    def test_bar_geometry(self):
        got = _run("""
          const b = r => { const x = h6ScBarVal(Object.assign({ measurable: true }, r)); return x && [x.kind, Math.round(x.d * 1e4) / 1e4, x.better, x.fam]; };
          return [b({ key: 'rank_ic', value: -0.0266, unit: '' }), b({ key: 'excess_h', value: 47.4, unit: 'bp' }),
                  b({ key: 'auc', value: 0.7981, unit: '' }), b({ key: 'loss_ratio', value: 0.7449, unit: 'x' }),
                  b({ key: 'precision_k', value: 71.02, unit: '%', vs: 36.97 }), b({ key: 'precision_k', value: 1.31, unit: 'x', vs: 'ATR-matched base' }),
                  b({ key: 'precision_k', value: 17.9, unit: '%', vs: 'no number here' }), b({ key: 'cells_surviving', value: 2, unit: '', of: 75 }),
                  b({ key: 'coverage_pct', value: 59, unit: '%' }), b({ key: 'rank_ic', value: null, unit: '', measurable: false })];""")
        self.assertEqual(got[0], ['div', -0.0266, 1, ''])
        self.assertEqual(got[1], ['div', 0.474, 1, 'pp'])                          # bp read as pp
        self.assertEqual(got[2], ['div', 0.2981, 1, ''])                           # from the coin flip
        self.assertEqual(got[3], ['div', -0.2551, -1, 'x'])                        # under 1.0 is better
        self.assertEqual(got[4][0:1] + got[4][2:], ['div', 1, 'lift'])
        self.assertAlmostEqual(got[4][1], 0.9419, places=3)                        # log2(71.02 / 36.97)
        self.assertAlmostEqual(got[5][1], 0.3896, places=3)                        # a lift is its own ratio
        self.assertIsNone(got[6])                                                  # no comparator number: no bar
        self.assertEqual(got[7], ['prop', 0.0267, 1, 'share'])                     # 2 of 75 cells
        self.assertEqual(got[8], ['prop', 0.59, 1, 'share'])
        self.assertIsNone(got[9])

    def test_two_word_reasons(self):
        got = _run("return ['structures never ranked vs P&L', '0 of 7 structures tested vs P&L', 'no forward P&L test', "
                   "'rule screen; IC not measured', 'no SPY-relative figure recorded', 'no multiplicity correction', "
                   "'≈0 (within ~1pp)', 'range −1.9 to +1.3pp', 'passes tol 1e-4; not logged', 'no error stat (2-name check)', "
                   "'something else entirely here', ''].map(r => h6ScWhy2(r));")
        self.assertEqual(got, ['never ranked', 'not tested', 'not tested', 'rule screen', 'not recorded', 'uncorrected',
                               '≈ 0', 'mixed', 'not logged', 'no statistic', 'something else…', 'not declared'])
        for w in got:
            self.assertLessEqual(len(w.replace('…', '').split()), 2, w)


if __name__ == '__main__':
    unittest.main()
