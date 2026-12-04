"""AI takeoff board (web/ai_takeoff.js, window.CV_BOARDS id 'takeoff'): registration, tags, data shape and content rules.
The model numbers themselves are checked by ai_takeoff_model.py --check (bottleneck-beneficiary-model repo, research/B27)."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'web' / 'ai_takeoff.js'
STUB = ("const window={addEventListener(){}};const document={};" "%s;console.log(JSON.stringify(window.CV_BOARDS.map("
        "b=>[b.id,b.label,b.order,typeof b.render,typeof b.redraw])))")


class AiTakeoffBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = JS.read_text(encoding='utf-8')
        cls.css = (ROOT / 'web' / 'ai_takeoff.css').read_text(encoding='utf-8')
        cls.body = cls.js.split('*/', 1)[1]                          # everything after the header comment

    def block(self, tag):
        return json.loads(re.search(r'/\*' + tag + r'\*/(.*?)/\*end\*/', self.js, re.S).group(1))

    def test_index_loads_each_file_once(self):
        idx = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertEqual(len(re.findall(r'<script defer src="ai_takeoff\.js\?v=\d+">', idx)), 1)
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="ai_takeoff\.css\?v=\d+">', idx)), 1)

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_registers_one_board(self):
        out = subprocess.run(['node', '-e', STUB % self.js], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr[:400])
        self.assertEqual(json.loads(out.stdout), [['takeoff', 'AI takeoff', 62, 'function', 'function']])

    def test_layers_are_complete(self):
        layers = self.block('layers')
        self.assertEqual([x['id'] for x in layers], ['T%d' % i for i in range(1, 9)])
        for x in layers:
            with self.subTest(layer=x['id']):
                self.assertEqual(len(x['base']), 10)
                self.assertEqual(x['base'], sorted(x['base'], reverse=True))      # shortages only ease in the baseline
                self.assertTrue(x['supply'] and x['why'] and x['orders'] and x['co'])
                self.assertLessEqual(sum(x['lng']), 100)
        for rows in self.block('tests').values():
            self.assertTrue(all(0 <= r[1] <= 100 for r in rows))

    def test_every_note_source_is_defined(self):
        links = dict(re.findall(r"^    (\w+): \['[^']+', '(https://[^']+)'\]", self.js, re.M))
        used = set()
        for grp in re.findall(r"^      \[((?:'\w+', )*'\w+')\]\],?$", self.js, re.M):
            used |= set(re.findall(r"'(\w+)'", grp))
        self.assertGreater(len(used), 25)
        self.assertEqual(used - set(links), set())

    def test_suppliers_open_on_overview(self):                      # the other boards set CV.sec before cvGo too
        fn = self.js.split('function openCo', 1)[1].split('function onClick', 1)[0]
        self.assertLess(fn.index("CV.sec = 'overview'"), fn.index('cvGo(sym)'))
        self.assertIn('e.stopPropagation()', fn)

    def test_content_rules(self):
        self.assertNotRegex(self.body, r'\bRSI\b')                  # on this site RSI is the chart indicator
        banned = r'(?i)goldman|morgan stanley|jpmorgan|nomura|citigroup|barclays|jefferies|wells fargo|\bubs\b|/Users/|fair value|price target'
        self.assertNotRegex(self.body, banned)
        self.assertNotRegex(self.css, r'#[0-9a-fA-F]{3,8}\b')       # colours come from the site's tokens, so every skin reads


if __name__ == '__main__':
    unittest.main()
