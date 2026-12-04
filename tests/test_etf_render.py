"""Runs tests/etf_render.test.js — the ETFs tab's render + behaviour suite (web/etf.js + web/etf.css) — under node.

The suite itself loads etf.js in a node vm beside the real web/briefing.js and stubbed app.js globals, on the edge fixtures
(tests/fixtures/etf) and on the real build in web/data when it is there (ETF_NO_LIVE=1 skips that). No network.
Skipped when node is not installed.
"""
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / 'tests' / 'etf_render.test.js'
NODE = shutil.which('node')


@unittest.skipUnless(NODE, 'node is not installed')
class EtfRenderSuite(unittest.TestCase):
    def test_etf_render_suite(self):
        p = subprocess.run([NODE, str(SUITE)], cwd=str(ROOT), capture_output=True, text=True, timeout=600, env=dict(os.environ))
        self.assertEqual(p.returncode, 0, (p.stdout[-6000:] + '\n' + p.stderr[-6000:]).strip())
        self.assertIn('etf_render: PASS', p.stdout)


if __name__ == '__main__':
    unittest.main()
