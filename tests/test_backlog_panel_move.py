"""Static guards for the 2026-10-23 move of the counterparty panel from Charts ▸ Backlog to Backlog ▸ Peer backlogs.

No browser, no network: reads web/company_cmp_backlog.js and web/company_backlog.js as text and, when node is on PATH,
syntax-checks them.
"""
import os
import re
import shutil
import subprocess
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')


def _read(name):
    with open(os.path.join(WEB, name), encoding='utf-8') as f:
        return f.read()


class BacklogPanelMove(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bc = _read('company_cmp_backlog.js')
        cls.blg = _read('company_backlog.js')

    def test_charts_hooks_gone(self):
        # no wrap of the Charts tab's render/redraw, no "Backlog" chip in its group filter
        self.assertNotRegex(self.bc, r'\bcmpRender\s*=')
        self.assertNotRegex(self.bc, r'\bcmpDrawAll\s*=')
        self.assertNotIn('data-cmp-grp="blg"', self.bc)
        self.assertNotIn("cvQ('cmp-grid')", self.bc)

    def test_panel_entry_points(self):
        for fn in ('bcPrep', 'bcScope', 'bcShellHtml', 'bcMountIn', 'bcRedraw'):
            self.assertRegex(self.bc, r'\bfunction %s\(' % fn, fn)
        self.assertIn('id="blg-bc"', self.bc)

    def test_peer_page_mounts_panel_and_keeps_fallback(self):
        m = re.search(r"if \(pg === 'peers'\) after = \[(.+?)\];", self.blg)
        self.assertIsNotNone(m)
        line = m.group(1)
        self.assertIn('blgPeersHtml', line)
        self.assertIn('bcShellHtml', line)
        self.assertIn('blgBoardHtml', line)        # fallback when company_cmp_backlog.js did not load
        self.assertIn('blgFundsFor', line)
        self.assertLess(line.index('blgPeersHtml'), line.index('bcShellHtml'))
        self.assertIn("bcMountIn(document.getElementById('blg-bc'))", self.blg)

    def test_funds_follow_the_panel_set(self):
        self.assertRegex(self.blg, r'function blgFundsHtml\(S, exp, sc, why\)')
        self.assertIn('function blgFundsSync()', self.blg)
        self.assertIn('blgFundsSync', self.bc)

    def test_redraw_on_resize_and_reshow(self):
        self.assertIn('function blgDrawBc()', self.blg)
        self.assertGreaterEqual(self.blg.count('blgTry(blgDrawBc)'), 2)   # ResizeObserver + blgRedraw

    def test_no_charts_backlog_wording(self):
        for name, src in (('company_cmp_backlog.js', self.bc), ('company_backlog.js', self.blg)):
            self.assertNotRegex(src, r'Charts\s*(▸|>)\s*Backlog\b', name)

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_syntax(self):
        for name in ('company_cmp_backlog.js', 'company_backlog.js'):
            r = subprocess.run(['node', '--check', os.path.join(WEB, name)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, name + ': ' + r.stderr[-400:])


if __name__ == '__main__':
    unittest.main()
