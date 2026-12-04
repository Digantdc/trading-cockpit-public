"""Short boards (2026-11-28, owner: "shorten them") — the two market-wide boards on the All companies tab.

Earnings season (web/company_earnings.js): every matrix row one line, the first EDD_SEA_LIM (30) rows + "Show all n", the open
company's row pinned on top when the order puts it further down, the two top lists one line an entry, Read-across and
Coming up side by side, past reports dropped from Coming up.
Gap board (web/earnings_gaps.js): one verdict line (How to read folded in a details.cv-more), KPI cards (tested · the four
verdicts · the open company), one chip line Board · Most stretched · By market, Board rows one line, the first EGP_LIM (40)
rows + "Show more (n)", the open company pinned on top.

No network; the render checks run the three modules in a node vm and are skipped when node is not installed.

  python3 -m pytest -q tests/test_short_boards.py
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


def _read(name):
    return (WEB / name).read_text(encoding='utf-8')


def _fn(js, name):
    """the source of one top-level function (up to the next top-level function/const)"""
    i = js.index('\nfunction ' + name + '(')
    m = re.search(r'\n(?:function |const |/\* )', js[i + 1:])
    return js[i:i + 1 + (m.start() if m else len(js))]


class ShortBoardsStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edd, cls.ecss = _read('company_earnings.js'), _read('company_earnings.css')
        cls.egp, cls.gcss = _read('earnings_gaps.js'), _read('earnings_gaps.css')

    def test_limits(self):
        self.assertIn('const EDD_SEA_LIM = 30;', self.edd)
        self.assertIn('const EGP_LIM = 40, EGP_STEP = 100;', self.egp)
        self.assertIn("const EGP_SUBS = [['brd', 'Board'], ['top', 'Most stretched'], ['mk', 'By market']];", self.egp)

    def test_rows_have_no_second_line(self):
        sea = _fn(self.edd, 'eddSeaMatrixHtml')
        gap = _fn(self.egp, 'egpRowHtml')
        for src in (sea, gap):
            self.assertNotIn('<div class="muted sm">', src, 'a matrix cell still carries a second line')
            self.assertNotIn('<div class="sm">', src)
        self.assertIn('data-edd-all="1"', sea)
        self.assertIn('Show more (', _fn(self.egp, 'egpMatrixHtml'))

    def test_new_classes_have_rules(self):
        for c in ('edd-pin', 'edd-pinr', 'edd-smore', 'edd-bot', 'edd-fmore', 'edd-grp'):
            self.assertRegex(self.ecss, r'\.' + c + r'\b', c)
        for c in ('egp-vline', 'egp-how', 'egp-how-p', 'egp-kpis', 'egp-kc', 'egp-kc-n', 'egp-kc-l', 'egp-kc-s', 'egp-kme', 'egp-subrow',
                  'egp-subs', 'egp-out', 'egp-sec', 'egp-pin', 'egp-pinr', 'egp-mks', 'egp-mkt', 'egp-mkk', 'egp-mkn', 'egp-mkb', 'egp-mkbar'):
            self.assertRegex(self.gcss, r'\.' + c + r'\b', c)

    def test_one_line_css(self):
        self.assertIn('#cv-edd-more .edd-mx td { padding: 3px 6px 3px 0; white-space: nowrap; }', self.ecss)
        self.assertIn('#cv-edd-more .edd-short li { padding: 2px 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }', self.ecss)
        self.assertIn('.egp-mx td { padding: 4px 8px 4px 0; border-top: 1px solid var(--border); vertical-align: middle; white-space: nowrap; }', self.gcss)

    def test_hooks_guarded(self):
        self.assertEqual(self.edd.count("if (typeof egpSetMe === 'function') eddTry(() => egpSetMe(S, key));"), 1)
        self.assertRegex(self.egp, r'\nfunction egpSetMe\(S, key\) \{')
        self.assertIn("[data-egp-sub], [data-egp-mk], [data-egp-lim]", self.egp)
        self.assertIn("[data-edd-unf], [data-edd-all]", self.edd)

    def test_explanations_folded(self):
        v = _fn(self.egp, 'egpVerdictHtml')
        self.assertIn('<details class="cv-more egp-how" data-egp-fold="bhow"', v)
        self.assertIn("egpGuideHtml('brd', null, true)", v)              # the mix lives on the By market chip, not twice


HARNESS = r"""
const vm = require('vm'), fs = require('fs'), path = require('path');
const WEB = process.argv[2], store = {}, errs = [];
const ctx = {
  console: { log() {}, warn() {}, info() {}, error: (...a) => errs.push(a.map(x => (x && x.stack) || String(x)).join(' ')) },
  TextEncoder, Map, Set, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, Error, isFinite, parseFloat, parseInt, setTimeout, clearTimeout, Infinity,
  localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
  esc: s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
  fmtNum: (v, d = 1) => (typeof v === 'number' && isFinite(v) ? v.toFixed(d) : '—'),
  dispSym: s => s, DATA_DIR: 'data/', cvQ: () => null, CV: { S: null, fsub: null, el: null }, CV_CUTS: [],
  fetch: () => Promise.reject(new Error('no network in tests')), requestAnimationFrame: () => 0, window: { addEventListener() {} },
};
vm.createContext(ctx);
for (const f of ['company_fin.js', 'company_earnings.js', 'earnings_gaps.js']) vm.runInContext(fs.readFileSync(path.join(WEB, f), 'utf8'), ctx, { filename: f });
const out = vm.runInContext(String.raw`(() => {
  const R = {}, BAD = /undefined|NaN|\[object Object\]/, cnt = (h, re) => (h.match(re) || []).length;
  const grades = ['strong', 'solid', 'mixed', 'weak', 'poor'], th = ['strengthened', 'intact', 'weakened', 'broken'], sea = [];
  for (let i = 0; i < 66; i++) { const s = 'S' + String(i).padStart(2, '0'); sea.push({ s, name: s + ' Holdings Inc', grade: grades[i % 5], thesis: th[i % 4], grp: 'Group ' + (i % 4), ql: 'Q3 2026', end: '2026-09-30', rep: '2026-11-0' + (1 + i % 9), tone: 'steady', shift: 'same', one: 'one line', gd: { raised: i % 3, cut: i % 2 }, rev: { yoy: i - 20, vs: 'beat' }, surp: { rev: 1, eps: 2 }, rx: { d1: i % 7 - 3, typ: 4 }, fl: { r: i % 3, a: 2, g: 5 }, dn: { h: i % 2, m: 1, l: 0 }, defl: 0.1, risk: { what: 'a long top risk', sev: 'h', prob: 'm' }, conf: 'h' }); }
  const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
  EDD.idx = { season: sea, n: 66, as_of: '2026-11-13', groups: [],
    reads: [{ sym: 'S01', name: 'S01 Inc', pos: 5, neg: 1, mixed: 2, by: Array.from({ length: 9 }, (_, k) => ({ from: 'R' + k, dir: 'pos', read: 'said things' })) }],
    upcoming: [{ date: day(-5), s: 'OLD', name: 'Old Co' }, { date: day(3), s: 'NEW', name: 'New Co' }] };
  const vs = ['real', 'watch', 'stretched', 'artificial'], rows = [];
  for (let i = 0; i < 300; i++) { const v = vs[i % 4]; rows.push(['G' + i, 'Gee ' + i + ' Corp', 'Information Technology', 5 + i, v, v === 'artificial' ? 3 : v === 'stretched' ? 2 : v === 'watch' ? 1 : 0, 1, '2026-09-30', 30 - i % 50, 'r', 'a', 'g', i % 5 ? 'US' : 'Korea']); }
  EGP.idx = egpPrep({ cols: ['s', 'n', 'sec', 'mc', 'v', 'r', 'a', 'end', 'g_rev', 'rec', 'inv', 'cash', 'mkt'], rows, n: 300, as_of: '2026-11-28', fin: ['BANK'],
    tests: [{ id: 'rec', label: 'Receivables' }, { id: 'inv', label: 'Inventory' }, { id: 'cash', label: 'Cash vs profit' }],
    verdicts: { artificial: 'Balance-sheet growth', real: 'Backed by cash', stretched: 'Stretched', watch: 'Watch' } });
  // Season: default order is grade, best first — S64 (poor) sits far down, S00 (strong) near the top
  for (const [tag, S] of [['none', null], ['far', { symbol: 'S64' }], ['near', { symbol: 'S00' }]]) {
    const h = eddBoardHtml('season', S);
    R['sea_' + tag] = { rows: cnt(h, /<tr data-edd-row=/g), pin: cnt(h, /<tr data-edd-row="[^"]+" class="[^"]*edd-pin/g), firstPinned: /<tbody><tr data-edd-row="S64" class="edd-pin"/.test(h),
      showAll: h.includes('Show all 66'), bad: BAD.test(h), bot: h.includes('edd-2col edd-bot'), old: h.includes('Old Co'), neu: h.includes('New Co'), plus: h.includes('>+3</span>'), lis: cnt(h, /<li data-edd-row=/g) };
  }
  EDD.sea.all = true; const ha = eddSeaMatrixHtml(eddSeaModel()); R.sea_all = { rows: cnt(ha, /<tr data-edd-row=/g), back: ha.includes('Show the first 30') };
  eddBoardHtml('season', { symbol: 'S10' }); R.sea_resetAll = !!EDD.sea.all;
  // Gap board: default order verdict worst first, then size — G3 (artificial, small) sits past row 40
  for (const [tag, S] of [['none', null], ['far', { symbol: 'G3', region: 'United States' }], ['bank', { symbol: 'BANK', region: 'United States' }]]) {
    const h = eddBoardHtml('gapb', S);
    R['gap_' + tag] = { rows: cnt(h, /<tr data-egp-row=/g), pin: cnt(h, /class="[^"]*egp-pin"/g), more: (h.match(/Show more \(([\d,]+)\)/) || [])[1] || null, kme: cnt(h, /egp-kme/g),
      vt: cnt(h, /class="egp-vt /g), subs: cnt(h, /data-egp-sub=/g), fold: h.includes('<details class="cv-more egp-how"'), old2col: h.includes('egp-2col'), bad: BAD.test(h),
      me: S ? h.includes('tr[data-egp-row="' + S.symbol + '"]') : null, notTested: h.includes('not tested') };
  }
  const B = EGP.brd;
  B.view = 'top'; const ht = egpBoardHtml(); R.gap_top = { li: cnt(ht, /<li data-egp-row=/g), table: ht.includes('egp-mx'), bad: BAD.test(ht) };
  B.view = 'mk'; const hm = egpBoardHtml(); R.gap_mk = { rows: cnt(hm, /<tr data-egp-mk=/g), bad: BAD.test(hm) };
  B.view = 'brd'; B.lim = 140; R.gap_lim = cnt(egpBoardHtml(), /<tr data-egp-row=/g);
  egpSetMe({ symbol: 'G7' }, 'G7'); R.gap_resetLim = B.lim;
  return R;
})()`, ctx);
console.log(JSON.stringify(Object.assign(out, { errs })));
"""


@unittest.skipUnless(NODE, 'node not installed')
class ShortBoardsRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run([NODE, '-', str(WEB)], input=HARNESS, capture_output=True, text=True, timeout=60)
        if p.returncode != 0:
            raise AssertionError(p.stderr[-2000:])
        cls.R = json.loads(p.stdout.strip().splitlines()[-1])

    def test_no_errors(self):
        self.assertEqual(self.R['errs'], [])
        for k, v in self.R.items():
            if isinstance(v, dict) and 'bad' in v:
                self.assertFalse(v['bad'], f'{k}: undefined/NaN in the markup')

    def test_season_first_30_and_show_all(self):
        R = self.R
        self.assertEqual(R['sea_none']['rows'], 30)
        self.assertTrue(R['sea_none']['showAll'])
        self.assertEqual(R['sea_all'], {'rows': 66, 'back': True})
        self.assertFalse(R['sea_resetAll'], 'another company should bring the matrix back to its first rows')

    def test_season_pins_the_open_company(self):
        R = self.R
        self.assertEqual((R['sea_far']['rows'], R['sea_far']['pin']), (31, 1))
        self.assertTrue(R['sea_far']['firstPinned'])
        self.assertEqual((R['sea_near']['rows'], R['sea_near']['pin']), (30, 0))
        self.assertEqual(R['sea_none']['pin'], 0)

    def test_season_lists_and_bottom(self):
        s = self.R['sea_none']
        self.assertEqual(s['lis'], 10)                   # Strongest 5 + Most to worry about 5
        self.assertTrue(s['bot'])                        # Read-across + Coming up side by side
        self.assertTrue(s['plus'])                       # 9 reporters: 6 chips + "+3"
        self.assertFalse(s['old'])                       # a report already out is not "coming up"
        self.assertTrue(s['neu'])

    def test_gap_board_lead_and_chips(self):
        g = self.R['gap_none']
        self.assertEqual((g['vt'], g['subs']), (4, 3))
        self.assertTrue(g['fold'])
        self.assertFalse(g['old2col'])
        self.assertEqual(g['kme'], 0)                    # no company open: no company card
        self.assertEqual((g['rows'], g['more']), (40, '260'))

    def test_gap_board_pins_the_open_company(self):
        g = self.R['gap_far']
        self.assertEqual((g['rows'], g['pin'], g['kme']), (41, 1, 1))
        self.assertTrue(g['me'])
        b = self.R['gap_bank']
        self.assertEqual((b['rows'], b['pin'], b['kme']), (40, 0, 1))
        self.assertTrue(b['notTested'])

    def test_gap_board_views_and_more(self):
        R = self.R
        self.assertEqual(R['gap_top'], {'li': 12, 'table': False, 'bad': False})
        self.assertEqual(R['gap_mk']['rows'], 2)
        self.assertEqual(R['gap_lim'], 140)
        self.assertEqual(R['gap_resetLim'], 40)


if __name__ == '__main__':
    unittest.main()
