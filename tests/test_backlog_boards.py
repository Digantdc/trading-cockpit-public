"""Guards for the 2026-11-28 PM move of Largest backlogs and Same megawatts from the Backlog tab's chip line to
Competitor Analysis > All companies (window.CV_BOARDS, contract in state/briefs/cv-revamp.md; lane cv-boards-backlog).

No browser, no network. Static checks read web/company_backlog.js and web/company_cmp_backlog.js as text; when node is
on PATH the boards are rendered in a vm with stub globals against a small synthetic pack (and, when present, the local
web/data/backlog.json). Run: python3 -m pytest -q tests/test_backlog_boards.py
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
PACK = os.path.join(WEB, 'data', 'backlog.json')


def _read(name):
    with open(os.path.join(WEB, name), encoding='utf-8') as f:
        return f.read()


def _fn(src, name):
    m = re.search(r'^function %s\(.*?(?=^(?:function |const |/\* -{5,}|if \(typeof window))' % re.escape(name), src, re.S | re.M)
    return m.group(0) if m else ''


# a vm harness: loads company_backlog.js with stub globals, renders the two boards, prints one JSON report
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [jsPath, packPath, ranked, inCampus] = process.argv.slice(1);
const D = JSON.parse(fs.readFileSync(packPath, 'utf8'));
const errors = [], out = {};
const mkEl = () => ({ dataset: {}, innerHTML: '', _l: [], addEventListener(t, f) { this._l.push([t, f]); } });
const ctx = { console: { log() {}, error: (...a) => errors.push(a.map(String).join(' ')) },
  document: { addEventListener() {}, getElementById() { return null; } },
  fetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve(D) }),
  requestAnimationFrame: () => 0, setTimeout, Promise };
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(jsPath, 'utf8') + '\n;globalThis.__T = { BLG, blgLoad, BLG_PAGES };', ctx);
const T = ctx.__T, B = ctx.window.CV_BOARDS || [];
out.boards = B.map(b => ({ id: b.id, label: b.label, order: b.order, render: typeof b.render, count: typeof b.count }));
out.pages = T.BLG_PAGES.map(p => p[0]);
const by = id => B.find(b => b.id === id);
const S = sym => (sym ? { symbol: sym, name: sym + ' Inc.' } : null);
(async () => {
  const el0 = mkEl();
  by('backlogs').render(el0, S(ranked));
  out.before = el0.innerHTML;
  await T.blgLoad(); await new Promise(r => setTimeout(r, 5));
  out.after = el0.innerHTML;
  out.r = {};
  for (const sym of [ranked, inCampus, 'ZZZ_NONE', '']) {
    for (const b of B) {
      const el = mkEl();
      b.render(el, S(sym));
      ctx.CV = { S: S(sym), el: null };
      out.r[(sym || 'null') + ':' + b.id] = { html: el.innerHTML, count: b.count(), listeners: el._l.length };
    }
  }
  /* a click on another company's row sets the Backlog tab before company.js's own handler calls cvGo */
  const el = mkEl();
  by('backlogs').render(el, S(ranked));
  ctx.CV = { sec: 'market', S: S(ranked), el: null };
  const a = { dataset: { cvgo: 'X' } };
  const ev = { target: { closest: q => (q === '[data-cvgo]' ? a : null) } };
  el.contains = () => true;
  for (const [t, f] of el._l) if (t === 'click') f(ev);
  out.secAfterClick = ctx.CV.sec;
  /* 2026-11-28 PM: once company.js has put #cv-blg in the Financials pane, the row lands on Financials ▸ Backlog */
  ctx.document.getElementById = id => (id === 'cv-blg' ? { closest: q => (q === '[data-cvpane="financials"]' ? {} : null) } : null);
  ctx.CV = { sec: 'market', fsub: null, S: S(ranked), el: null };
  for (const [t, f] of el._l) if (t === 'click') f(ev);
  out.secInFin = [ctx.CV.sec, ctx.CV.fsub];
  out.errors = errors;
  process.stdout.write(JSON.stringify(out));
})();
"""


def _synthetic():
    k = lambda rpo, yoy: {'rpo': rpo, 'stale': False, 'yoy': yoy, 'cov': 2.0, 'conv_12': 0.4, 'b2b_ttm': 1.1, 'end': '2026-09-30'}
    return {'latest_end': '2026-09-30', 'n': 3, 'n_live': 3, 'alias': {}, 'cur': {}, 'groups': {}, 'cp': {},
            'rows': {'AAA': {'ccy': 'USD', 'k': k(9000.0, 0.2)}, 'BBB': {'ccy': 'USD', 'k': k(4000.0, -0.1)},
                     'CCC': {'ccy': 'EUR', 'k': k(7000.0, 0.0)}}}


def _run(pack_path, ranked, in_campus):
    r = subprocess.run(['node', '-e', HARNESS, os.path.join(WEB, 'company_backlog.js'), pack_path, ranked, in_campus],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise AssertionError('node harness failed: ' + r.stderr[-800:])
    return json.loads(r.stdout)


class BacklogBoardsStatic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read('company_backlog.js')
        cls.bc = _read('company_cmp_backlog.js')

    def test_backlog_chip_line_is_company_page_and_peer_backlogs(self):
        self.assertIn("const BLG_PAGES = [['co', ''], ['peers', 'Peer backlogs']];", self.js)
        paint = _fn(self.js, 'blgPaint')
        self.assertTrue(paint)
        for gone in ("pg === 'mw'", "pg === 'top'", 'blgMwHtml', 'blgTopHtml', 'blgHookHtml'):
            self.assertNotIn(gone, paint, gone)
        # a remembered page that no longer exists falls back to the company page
        self.assertIn("BLG_PAGES.some(p => p[0] === BLG.pg) ? BLG.pg : 'co'", paint)

    def test_boards_registered_per_contract(self):
        self.assertIn('window.CV_BOARDS = window.CV_BOARDS || [];', self.js)
        self.assertRegex(self.js, r"\{ id: 'backlogs', label: 'Largest backlogs', order: 40, count: [^\n]*render: \(el, S\) =>")
        self.assertRegex(self.js, r"\{ id: 'megawatts', label: 'Same megawatts', order: 50, count: [^\n]*render: \(el, S\) =>")
        self.assertIn('blgHookHtml(S)', self.js[self.js.index('const BLG_BRD = {'):][:600])   # Who is on the hook moved too

    def test_links_to_the_moved_pages_open_the_boards(self):
        for name, src in (('company_backlog.js', self.js), ('company_cmp_backlog.js', self.bc)):
            self.assertNotRegex(src, r'data-blg-pg="(mw|top)"', name)
            self.assertIn('data-cvboard="megawatts"', src, name)
        self.assertIn('data-cvboard="megawatts"', _fn(self.js, 'blgMwMiniHtml'))   # "All 13 campus leases →"
        go = _fn(self.js, 'blgGoPage')
        self.assertIn('BLG_BOARD_OF[pg]', go)                       # an old 'mw' / 'top' link still lands on its board
        self.assertIn("cvOpenBoard", go)
        self.assertIn("{ top: 'backlogs', mw: 'megawatts' }", self.js)

    def test_rows_open_the_backlog_tab(self):
        bind = _fn(self.js, 'blgBrdBind')
        self.assertIn("closest('[data-cvgo]')", bind)
        self.assertIn('blgOpenSec()', bind)
        # 2026-11-28 PM: Backlog is a Financials view — a row lands on Financials ▸ Backlog (the Backlog tab before company.js moved #cv-blg)
        sec = _fn(self.js, 'blgOpenSec')
        self.assertIn("if (blgInFin()) { CV.sec = 'financials'; CV.fsub = 'backlog'; } else CV.sec = 'backlog';", sec)
        self.assertIn('data-cvsec="backlog" data-blg-co="1"', _fn(self.js, 'blgTopHtml'))   # the open company's own row
        self.assertIn('data-cvsec="backlog" data-blg-co="1"', _fn(self.js, 'blgMwTable'))

    def test_null_company_is_safe(self):
        self.assertIn('if (!S) return null;', _fn(self.js, 'blgTopRank'))
        self.assertIn('if (!S) return [];', _fn(self.js, 'blgMwMine'))
        self.assertIn('S ? blgCpName(S.symbol) : null', _fn(self.js, 'blgHookHtml'))

    def test_chip_count_never_fetches(self):
        cnt = _fn(self.js, 'blgBrdCount')
        self.assertIn("if (!BLG.d) return '';", cnt)
        self.assertNotIn('blgLoad', cnt)


@unittest.skipUnless(shutil.which('node'), 'node not installed')
class BacklogBoardsRuntime(unittest.TestCase):
    def test_synthetic_pack(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'backlog.json')
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(_synthetic(), f)
            out = _run(p, 'BBB', 'AAA')
        self.assertEqual(out['errors'], [])
        self.assertEqual(out['pages'], ['co', 'peers'])
        self.assertEqual([(b['id'], b['label'], b['order']) for b in out['boards']],
                         [('backlogs', 'Largest backlogs', 40), ('megawatts', 'Same megawatts', 50)])
        self.assertIn('cv-skel', out['before'])                     # first open: loads the pack itself
        self.assertIn('class="blg-brd blg-brd-backlogs"', out['after'])
        bb = out['r']['BBB:backlogs']
        self.assertEqual(bb['count'], '#2')                         # EUR backlogs are not ranked
        self.assertEqual(len(re.findall(r'<tr class="self', bb['html'])), 1)
        self.assertIn('data-cvgo="AAA"', bb['html'])
        self.assertIn('data-blg-co="1"', bb['html'])
        self.assertNotIn('data-cvgo="BBB"', bb['html'])
        none = out['r']['null:backlogs']
        self.assertNotIn('<tr class="self', none['html'])
        self.assertIn('2</b> companies ranked by US-dollar backlog', none['html'])
        self.assertEqual(none['count'], '')
        self.assertIn('is not ranked', out['r']['ZZZ_NONE:backlogs']['html'])
        mw = out['r']['BBB:megawatts']
        self.assertIn('No AI-campus leases on the ledger yet', mw['html'])
        self.assertEqual(mw['count'], '')
        self.assertEqual(out['secAfterClick'], 'backlog')                # #cv-blg not in the Financials pane yet: the old tab
        self.assertEqual(out['secInFin'], ['financials', 'backlog'])     # in the Financials pane: Financials ▸ Backlog
        for k, v in out['r'].items():
            self.assertNotRegex(v['html'], r'>[^<]*\b(undefined|NaN)\b', k)
            self.assertEqual(v['listeners'], 1, k)

    @unittest.skipUnless(os.path.exists(PACK), 'no local web/data/backlog.json')
    def test_local_pack(self):
        with open(PACK, encoding='utf-8') as f:
            D = json.load(f)
        ranked = max((s for s, r in D['rows'].items() if r.get('ccy') == 'USD' and not r['k'].get('stale') and r['k'].get('rpo')),
                     key=lambda s: D['rows'][s]['k']['rpo'])
        host = next((c['sym'] for c in D.get('cur', {}).values() if c.get('group') == 'campus_host' and c.get('sym')), '')
        out = _run(PACK, ranked, host)
        self.assertEqual(out['errors'], [])
        top = out['r'][ranked + ':backlogs']
        self.assertRegex(top['count'], r'^#[1-9]\d?$')              # the largest SEC backlog ranks near the top
        self.assertEqual(len(re.findall(r'<tr class="self', top['html'])), 1)
        mw = out['r']['null:megawatts']
        self.assertIn('class="blg-brd blg-brd-megawatts"', mw['html'])
        self.assertIn('Same megawatts, stacked', mw['html'])
        self.assertIn('Who is on the hook', mw['html'])
        self.assertNotIn('<tr class="self', mw['html'])
        self.assertRegex(mw['count'], r'^\d+$')
        if host:
            self.assertIn('<tr class="self', out['r'][host + ':megawatts']['html'])
        for k, v in out['r'].items():
            self.assertNotRegex(v['html'], r'>[^<]*\b(undefined|NaN)\b', k)


if __name__ == '__main__':
    unittest.main()
