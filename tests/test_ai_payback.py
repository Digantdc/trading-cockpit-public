"""AI payback board (web/ai_payback.js, window.CV_BOARDS id 'payback'): registration, data ties, model parity, content rules.
Run as a file: python3 tests/test_ai_payback.py. Refresh recipe: state/briefs/ai-payback.md."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'web' / 'ai_payback.js'
CSS = ROOT / 'web' / 'ai_payback.css'
STUB = ("const window={addEventListener(){}};const document={};%s;console.log(JSON.stringify(window.CV_BOARDS.map("
        "b=>[b.id,b.label,b.order,typeof b.render,typeof b.redraw])))")
BROKERS = re.compile(r'\b(goldman|jp ?morgan|j\.p\. morgan|morgan stanley|citi|citigroup|bank of america|bofa|evercore|ubs|barclays|'
                     r'jefferies|bernstein|mizuho|wells fargo|deutsche bank|nomura|keybanc|piper sandler|td cowen|oppenheimer|'
                     r'raymond james|wedbush|loop capital|melius|redburn|hsbc|macquarie)\b', re.I)


def crf(r, L):
    return r / (1 - (1 + r) ** -L)


def capex_path(F, g27, g28):
    s, y = list(F['hist']), F['y26'] * (1 + g27)
    s += [y * w for w in F['w']]
    for _ in range(2028, F['end'] + 1):
        y *= 1 + g28
        s += [y * w for w in F['w']]
    return s


def costs(F, P):
    C, kc, kb, out = capex_path(F, P['g27'], P['g28']), crf(P['r'], P['lc']) / 4, crf(P['r'], P['lb']) / 4, []
    for t in range(len(C)):
        tot = 0.0
        for v in range(t + 1):
            c, age = C[v] * P['ai'], t - v
            if age < P['lag']:
                tot += c * P['r'] / 4
                continue
            k = age - P['lag']
            if k < 4 * P['lc']:
                tot += c * P['s'] * kc + c * P['p'] / 4
            if k < 4 * P['lb']:
                tot += c * (1 - P['s']) * kb
        out.append(tot)
    return out


def rev(F, P, m, t):
    x = (t - F['t0']) / 4
    return P['f'] * (P['r0'] * m ** x + (P['m0'] * F['metaG'] ** x if P['meta'] else 0))


def sustained(F, P, m, cost):
    for t in range(len(cost) - 1, F['t0'] - 1, -1):
        if rev(F, P, m, t) < cost[t]:
            return None if t == len(cost) - 1 else t + 1
    return F['t0']


class AiPaybackBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = JS.read_text(encoding='utf-8')
        cls.css = CSS.read_text(encoding='utf-8')
        cls.body = cls.js.split('*/', 1)[1]                          # everything after the header comment (it states the rules)
        cls.D = json.loads(re.search(r'/\*data\*/(.*?)/\*end\*/', cls.js, re.S).group(1))
        cls.model = re.search(r'/\*model\*/(.*?)/\*endmodel\*/', cls.js, re.S).group(1)
        d = cls.D
        cls.paid = sum(x['v'] for x in d['demand'] if x['paid'])
        cls.meta = next(x for x in d['demand'] if x['id'] == 'meta')['v']
        cls.ant = next(x for x in d['demand'] if x['id'] == 'ant')['v']
        cls.cap_all = sum(c['v'] for c in d['capex'])
        cls.cap_b5 = sum(c['v'] for c in d['capex'] if c['b5'])
        cls.cloud_rev = sum(c['rev'] for c in d['clouds'])
        cls.cloud_ai = sum(c['ai'] for c in d['clouds'])
        cls.P = dict(lc=6, lb=20, s=0.65, r=0.10, p=0.035, lag=2, ai=1, g27=0.37, g28=0.15, meta=False, f=1, r0=cls.paid, m0=cls.meta)

    def test_index_loads_each_file_once(self):
        idx = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertEqual(len(re.findall(r'<script defer src="ai_payback\.js\?v=\d+">', idx)), 1)
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="ai_payback\.css\?v=\d+">', idx)), 1)

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_registers_one_board(self):
        out = subprocess.run(['node', '-e', STUB % self.js], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr[:400])
        self.assertEqual(json.loads(out.stdout), [['payback', 'AI payback', 61, 'function', 'function']])

    def test_filed_numbers(self):                                    # the numbers read from filings and releases, Jul–Sep 2026
        d = self.D
        cap = {c['label']: c['v'] for c in d['capex']}
        self.assertEqual(self.ant, 16.96)                                # 424B4: $16,956M
        self.assertEqual(d['csp_share'], 0.44)                           # 424B4: 44% of 9M-26 revenue via CSP marketplaces
        self.assertEqual(cap['Amazon'], 77.26)                           # purchases of property and equipment, Q3 (77,259)
        self.assertEqual(cap['Alphabet'], 51.4)
        self.assertEqual(cap['Microsoft'], 45.2)                         # incl. finance leases
        self.assertEqual(cap['Oracle (Jun–Aug)'], 28.5)
        self.assertEqual({c['label']: c['rev'] for c in d['clouds']}, {'AWS': 45.98, 'Azure': 33.17, 'Google Cloud': 30.71, 'Oracle cloud': 7.39})

    def test_totals_tie(self):
        d, F = self.D, self.D['fleet']
        other = next(x for x in d['demand'] if x['id'] == 'cloud')['v']
        self.assertAlmostEqual(other, round(self.cloud_ai - d['lab_rent']['v'] - d['csp_share'] * self.ant, 2), places=2)
        self.assertAlmostEqual(next(x for x in d['demand'] if x['id'] == 'xai')['v'], round(d['xai_seg']['si'] - d['xai_seg']['anthropic'], 2), places=2)
        for i in range(4):                                           # 2026 quarters = the company rows
            self.assertAlmostEqual(F['hist'][8 + i], sum(v[i] for v in F['q26'].values()), places=1)
        self.assertAlmostEqual(F['y26'], sum(F['hist'][8:12]), places=1)
        self.assertAlmostEqual(F['hist'][10], self.cap_all, places=1)    # Jul–Sep 2026 = the capex bars
        for c in d['capex']:
            key = c['label'].replace(' (Jun–Aug)', '')
            self.assertAlmostEqual(F['q26'][key][2], c['v'], places=2)
        self.assertAlmostEqual(sum(F['hist'][0:4]), F['y24'], places=0)
        self.assertAlmostEqual(sum(F['hist'][4:8]), F['y25'], places=0)
        self.assertAlmostEqual(sum(F['w']), 1.0, places=9)
        for x in d['demand'] + d['clouds']:
            if 'lo' in x:
                self.assertLessEqual(x['lo'], x.get('v', x.get('ai')))
                self.assertGreaterEqual(x['hi'], x.get('v', x.get('ai')))

    def test_check_rows_match_the_data(self):                        # the quick-math answers quote numbers the data must agree with
        a = [c['a'] for c in self.D['check']]
        self.assertIn('≈%d%% (~$%dB)' % (round(100 * self.cloud_ai / self.cloud_rev), round(self.cloud_ai)), a[3])
        self.assertIn('$%dB paid, $%dB with Meta' % (round(self.paid), round(self.paid + self.meta)), a[8])
        self.assertIn('$%dB in Jul–Sep ($%dB for the five largest)' % (round(self.cap_all), round(self.cap_b5)), a[9])
        self.assertIn('$%.1fB' % (self.cloud_rev - 7.39), a[2])

    def test_sources_and_tags(self):
        ids = {s['id'] for s in self.D['sources']}
        refs = [i for k in ('demand', 'clouds', 'capex', 'check') for x in self.D[k] for i in x.get('src', [])] + self.D['lab_rent']['src'] + self.D['xai_seg']['src']
        self.assertTrue(set(refs) <= ids, set(refs) - ids)
        self.assertEqual(sorted(ids), list(range(1, len(ids) + 1)))
        for s in self.D['sources']:
            self.assertTrue(s['u'].startswith('https://'), s['u'])
        self.assertTrue(all(x['tag'] in 'RPES' for x in self.D['demand']))
        self.assertTrue(all(c['s'] in ('ok', 'close', 'dbl', 'bad', 'soft') for c in self.D['check']))

    def test_content_rules(self):
        for name, text in (('js', self.body), ('css', self.css)):
            self.assertIsNone(BROKERS.search(text), '%s names a broker: %s' % (name, BROKERS.search(text) and BROKERS.search(text).group(0)))
            self.assertNotIn('/Users/', text)
            self.assertNotRegex(text.lower(), r'fair value|price target|target price')
        self.assertIsNone(re.search(r'#[0-9a-fA-F]{3,8}\b', self.css), 'CSS must use site tokens only')

    def test_model_python(self):
        F, P = self.D['fleet'], self.P
        out = costs(F, P)
        now = P['r0'] / out[F['t0']]
        self.assertTrue(0.6 < now < 1.0, now)                            # paid revenue covers most, not all, of the cost today
        s = [sustained(F, P, m, out) for m in (1.5, 2, 3)]
        self.assertTrue(s[2] is not None and s[1] is not None and s[2] < s[1])
        self.assertTrue(s[0] is None or s[0] > s[1])
        short = costs(F, dict(P, lc=3))
        self.assertGreater(short[F['t0']], out[F['t0']] * 1.2)         # 3-year GPUs cost much more while the fleet is young
        self.assertLess(abs(costs(F, dict(P, lc=3, g27=0.15))[-1] / costs(F, dict(P, lc=6, g27=0.15))[-1] - 1), 0.2)   # and about the same later

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_model_js_matches_python(self):
        F = self.D['fleet']
        cases = [self.P, dict(self.P, lc=3, lag=0, r=0.12, p=0.05, lb=15), dict(self.P, lc=7, lb=30, r=0.08, p=0.02, meta=True, g27=0.58, g28=-0.2, f=0.8)]
        prog = ('const D=%s;%s;const C=%s;console.log(JSON.stringify(C.map(P=>{const o=costs(P).out;'
                'return {c:o.slice(10,24),s:[1.5,2,3].map(m=>sustained(P,m,o)),n:need(P,o,19)};})));') % (json.dumps(self.D), self.model, json.dumps(cases))
        out = subprocess.run(['node', '-e', prog], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[:400])
        for P, js in zip(cases, json.loads(out.stdout)):
            py = costs(F, P)
            for a, b in zip(js['c'], py[10:24]):
                self.assertAlmostEqual(a, b, places=6)
            self.assertEqual(js['s'], [sustained(F, P, m, py) for m in (1.5, 2, 3)])


if __name__ == '__main__':
    unittest.main(verbosity=1)
