"""Locks down: the Competitor Analysis revamp, lane peers (2026-11-28).

One comparison matrix on Peers: the Charts tab's head-to-head table became the Peers matrix's Summary face
(company_compare.js cmpH2hTableHtml), with a verdict line + per-group scorecard on top (cmpScoreHtml, also small on
the Overview verdict) and row options shared by every face (cmpH2hOptsHtml: Group by market, Medians only,
All | Pinned). Charts keeps one line pointing at Peers. The company header shows in full on Overview only; other
tabs get a slim band in the sticky bar (company.js cvBandHtml / cvHdSync) and the page footer is one line.

Pins:
  * syntax of every lane file (node --check);
  * the static contract: no cmpH2hHtml left, the Charts shell points at Peers, Summary is the first face, the main
    session's Earnings -> Financials alias survives, the band lives in the sticky bar, the new CSS uses tokens only;
  * the real company_compare.js in a node vm with stubbed cockpit helpers: a subject best on every metric scores
    100 and ranks #1 of 8; a two-peer set says it has no score (and the small Overview card stays empty); Group by
    market closes each country of two or more peers with a median row; Pinned only keeps the subject + its pins;
    nothing prints undefined / NaN.
No network; the node parts are skipped when node is not installed.

  python3 -m pytest -q tests/test_cv_revamp_peers.py
  python3 -m unittest discover -s tests -p test_cv_revamp_peers.py -v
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
LANE_JS = ['company.js', 'company_compare.js', 'peer_views.js', 'company_charts.js']

HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const store = {};
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmtNum = (v, d = 1) => (typeof v === 'number' && isFinite(v) ? v.toFixed(d) : '—');
const COLS = {
  perf: [{ key: 'symbol', label: 'Symbol', identity: true }, { key: 'name', label: 'Name', identity: true }, { key: 'close', label: 'Close' },
    { key: 'mcap', label: 'Mkt Cap' }, { key: 'ff_wt', label: 'Wt %' }, { key: 'ff_wt_sec', label: 'Wt % Sec' },
    { key: 'r_1m', label: '1M' }, { key: 'r_3m', label: '3M' }, { key: 'mom_score', label: 'Momentum' }, { key: 'atr_pct', label: 'ATR %' }],
  fund: [{ key: 'rev_g', label: 'Rev G' }, { key: 'op_margin', label: 'Op margin' }, { key: 'fwd_pe', label: 'Fwd P/E' }, { key: 'pe', label: 'P/E' }],
  cap: [{ key: 'roic_spread', label: 'ROIC-WACC' }, { key: 'hurdle', label: 'Hurdle' }],
  bonds: [{ key: 'bd_gs_w', label: 'Spread' }],
};
const DIR = { r_1m: 1, r_3m: 1, mom_score: 1, atr_pct: -1, rev_g: 1, op_margin: 1, fwd_pe: -1, pe: -1, roic_spread: 1, hurdle: -1, bd_gs_w: -1, mcap: 1, ff_wt: 1, ff_wt_sec: 1 };
const row = (symbol, region, k) => ({ symbol, name: symbol + ' Corp', region, sector: 'Information Technology', close: 10 + k, mcap: 1e9 * (10 - k),
  ff_wt: 1 - k / 10, ff_wt_sec: 2 - k / 10, r_1m: 10 - k, r_3m: 20 - k, mom_score: 90 - k, atr_pct: 2 + k, rev_g: 30 - k, op_margin: 40 - k,
  fwd_pe: 10 + k, pe: 12 + k, roic_spread: 15 - k, hurdle: -5 + k, req_cagr: 5, roe: 25 - k, pb: 2 + k / 10, bd_gs_w: 60 + 10 * k, bd_official_l: 'A' });
const S = row('SUBJ', 'United States', 0);
const peers = [row('US1', 'United States', 1), row('US2', 'United States', 2), row('US3', 'United States', 3), row('US4', 'United States', 4),
  row('JP1', 'Japan', 5), row('JP2', 'Japan', 6), row('DE1', 'Germany', 7)];
const IDX = new Map([S, ...peers].map(r => [r.symbol, r]));
const sb = {
  console, Map, Set, JSON, Math, Number, String, Array, Object, RegExp, isFinite, Promise,
  document: { addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] }, window: {}, CSS: { escape: s => s },
  cvSafe: (fn, d) => { try { const v = fn(); return v === undefined ? d : v; } catch (e) { return d; } },
  cvFin: v => typeof v === 'number' && isFinite(v),
  cvMedian: a => { if (!a.length) return null; const s = a.slice().sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; },
  cvLsGet: k => (k in store ? store[k] : null), cvLsSet: (k, v) => { if (v == null) delete store[k]; else store[k] = String(v); },
  cvIndex: () => IDX, cvVm: () => ({}), cvBd: r => r, bdRank: l => ({ AAA: 1, AA: 3, A: 6, BBB: 9, BB: 12 })[l],
  cvFaceArray: f => COLS[f] || [], cvCol: (f, k) => (COLS[f] || []).find(c => c.key === k) || null,
  cvStatable: c => !['symbol', 'name', 'close'].includes(c.key), cvDir: c => DIR[c.key] || 0,
  cvVal: (c, r) => { const v = r[c.key]; return typeof v === 'number' && isFinite(v) ? v : null; },
  cvMedHtml: (c, v) => fmtNum(v, 1), cvCell: (f, k, r) => esc(r[k]),
  cvPlain: h => String(h == null ? '' : h).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim(),
  CV_RATING: new Set(['bd_official_l', 'bd_implied_l']),
  CV_SC_DERIVED: { _cv_del: { get: r => (r.req_cagr - r.hurdle) }, _cv_notch: { fmt: v => String(v) } },
  CV_FACES: [['sum', 'Summary'], ['perf', 'Performance'], ['fund', 'Fundamentals'], ['cap', 'Capital'], ['bonds', 'Bonds'], ['val', 'Models']],
  CV: { el: null }, cvQ: () => null, cvLensSel: () => 'auto', cvShortName: n => n, cvCutLabel: c => c,
  dispSym: s => s, isNil: v => v === null || v === undefined, fmtNum, fmtSigned: (v, d) => (v > 0 ? '+' : '') + fmtNum(v, d),
  fmtInt: v => String(Math.round(v)), tipShort: s => s, heatStyle: v => 'background:rgba(0,0,0,' + (typeof v === 'number' ? v.toFixed(2) : '0') + ')',
};
vm.createContext(sb);
vm.runInContext(fs.readFileSync(process.argv[process.argv.length - 1], 'utf8'), sb, { filename: 'company_compare.js' });
sb.__S = S; sb.__P = { S, rows: peers, cut: 'riv' }; sb.__P2 = { S, rows: peers.slice(0, 2), cut: 'riv' };
const run = code => vm.runInContext(code, sb);
const out = {};
out.score = run('cmpScoreHtml(__S, __P, "peers", "sum")');
out.scoreOv = run('cmpScoreHtml(__S, __P, "ov")');
out.opts = run('cmpH2hOptsHtml(__S, __P, "sum")');
out.table = run('cmpH2hTableHtml(__S, __P)');
out.legend = run('cmpH2hLegendHtml()');
out.few = run('cmpScoreHtml(__S, __P2, "peers", "sum")');
out.fewOv = run('cmpScoreHtml(__S, __P2, "ov")');
store['company-pins:SUBJ'] = JSON.stringify(['JP1']);
store['company-h2h-view'] = JSON.stringify({ rows: 'pins', byMkt: true });
run('CMP.h2h = null; cmpEnsure(__S, __P, true)');
out.pinTable = run('cmpH2hTableHtml(__S, __P)');
out.pinOpts = run('cmpH2hOptsHtml(__S, __P, "perf")');
process.stdout.write(JSON.stringify(out));
"""


def _read(name):
    return (WEB / name).read_text(encoding='utf-8')


@unittest.skipUnless(NODE, 'node is not installed')
class LaneSyntax(unittest.TestCase):
    def test_node_check_every_lane_file(self):
        for f in LANE_JS:
            r = subprocess.run([NODE, '--check', str(WEB / f)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, f'{f}: {r.stderr[:400]}')


class StaticContract(unittest.TestCase):
    def test_head_to_head_left_charts(self):
        cmp = _read('company_compare.js')
        self.assertNotIn('cmpH2hHtml', cmp, 'the old Charts-only head-to-head builder must be gone')
        shell = cmp[cmp.index('function cmpShellHtml'):cmp.index('function cmpPinbarHtml')]
        self.assertIn('Full peer table on Peers', shell)
        self.assertIn('data-cvsec="peers" data-cvface-to="sum"', shell)
        self.assertNotIn('id="cmp-h2h"', shell)
        for fn in ('function cmpEnsure', 'function cmpH2hTableHtml', 'function cmpScoreHtml', 'function cmpH2hOptsHtml', 'function cmpH2hLegendHtml'):
            self.assertIn(fn, cmp)
        # the h2h controls must answer inside the Peers card too
        self.assertIn("t.closest('#cv-cmp, #cv-peers')", cmp)

    def test_company_js_contract(self):
        cv = _read('company.js')
        self.assertRegex(cv, r"const CV_FACES = \[\['sum', 'Summary'\], \['perf', 'Performance'\]")
        self.assertIn("face: 'sum'", cv)
        self.assertIn("CV.face !== 'sum'", cv, 'the default face is left out of the hash')
        self.assertIn("CV_SEC_ALIAS = { earnings: ['financials', 'earnings'], backlog: ['financials', 'backlog'], bonds: ['financials', 'bonds'] }", cv,
                      "the main session's Earnings -> Financials routing (+ Backlog -> Financials, 2026-11-28 PM)")
        top = cv[cv.index('function cvTopHtml'):cv.index('function cvPageHtml')]
        self.assertIn('cvBandHtml(S)', top, 'the band sits inside the sticky .cv-top, so scroll maths that measure it include it')
        pane = cv[cv.index('function cvShowPane'):cv.index('function cvOnLayerClick')]
        self.assertLess(pane.index('cvHdSync()'), pane.index('offsetTop'), 'header shown/hidden before the pane is measured')
        self.assertIn('function cvHdToggle', cv)
        self.assertIn("CV.hdOpen = cvLsGet(CV_LS_HD) === '1'", cv)

    def test_new_css_uses_tokens_only(self):
        blocks = [
            _read('company.css').split('2026-11-28 revamp (lane peers)', 1)[1],
            _read('company_compare.css').split('the scorecard (2026-11-28 revamp)', 1)[1],
        ]
        for b in blocks:
            self.assertIsNone(re.search(r'#[0-9a-fA-F]{3,8}\b', b), 'hard-coded colour in the revamp CSS')
        self.assertIn('top: var(--cv-toph, 42px)', _read('company_compare.css'))
        self.assertIn('.cv-page:not(.cv-hdfull) > #cv-ov', _read('company.css'))


@unittest.skipUnless(NODE, 'node is not installed')
class PeersMatrixRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run([NODE, '-e', HARNESS, str(WEB / 'company_compare.js')], capture_output=True, text=True, timeout=120)
        if r.returncode:
            raise AssertionError('harness failed: ' + r.stderr[:2000])
        cls.out = json.loads(r.stdout)

    def test_no_bad_tokens(self):
        for k, v in self.out.items():
            self.assertIsNone(re.search(r'undefined|NaN|\[object Object\]', v), f'{k} leaks a bad token')

    def test_scorecard_best_everywhere(self):
        s = self.out['score']
        self.assertIn('beats <b class="up">100%</b> of its peers', s)
        self.assertIn('#1 of 8', s)
        self.assertEqual(s.count('class="cmp-sc '), 5, 'Overall + four groups')
        self.assertIn('data-cvface="sum"', s)
        self.assertRegex(s, r'class="cmp-sc up on"')          # Summary is the face on screen
        ov = self.out['scoreOv']
        self.assertIn('cmp-score sm', ov)
        self.assertIn('data-cvsec="peers" data-cvface-to="perf"', ov, 'an Overview cell opens Peers on that face')

    def test_too_few_peers(self):
        self.assertIn('has no peer score', self.out['few'])
        self.assertEqual(self.out['fewOv'], '', 'the Overview card shows nothing rather than an empty scorecard')

    def test_group_by_market(self):
        t = self.out['table']
        self.assertEqual(t.count('<tr class="gmed'), 2, 'United States (4 peers) and Japan (2) close with a median; Germany (1) does not')
        self.assertIn('data-h2h-foldm="Japan"', t)
        self.assertIn('<span class="ct">Germany</span>', t, 'a one-company country names itself in the company cell')
        self.assertEqual(t.count('data-s="'), 8)
        o = self.out['opts']
        self.assertIn('Group by market', o)
        self.assertIn('Medians only', o)
        self.assertIn('All 8', o)

    def test_pinned_only(self):
        t = self.out['pinTable']
        self.assertEqual(sorted(re.findall(r'data-s="([^"]+)"', t)), ['JP1', 'SUBJ'])
        self.assertNotIn('<tr class="gmed', t, 'a pinned short list stays flat')
        self.assertIn('Pinned 1', self.out['pinOpts'])


if __name__ == '__main__':
    unittest.main()
