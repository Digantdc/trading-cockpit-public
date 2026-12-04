"""Tests for pipeline/build_macro_grid.py — the precomputed Macro ▦ grid.

No network: a small synthetic tape is written to a temp dir. The parity test runs web/app.js's
own grid path in Node (pipeline/macro_grid_oracle.js) over the same synthetic files and requires
every printed cell to match; it is skipped when node is not installed.
"""
import json
import math
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'pipeline'))
import build_macro_grid as B  # noqa: E402

SECTORS = ['Information Technology', 'Financials', 'Industrials', 'Real Estate']
MARKETS = [('United States', 'US'), ('Japan', 'Japan'), ('India', 'India')]


def _synthetic(dirpath: Path, seed=7):
    rnd = random.Random(seed)
    rot, fund, val = [], {}, {}
    i = 0
    for region, mkt in MARKETS:
        for sec in SECTORS:
            for j in range(9 if sec != 'Real Estate' else 4):      # a thin cell (< 5 names)
                i += 1
                sym = f'S{i:03d}'
                mcap = rnd.choice([None] + [rnd.uniform(2e8, 4e11)] * 12)
                rot.append({
                    'symbol': sym, 'name': sym, 'region': region, 'sector': sec, 'sector_raw': sec,
                    'mcap': mcap, 'mcap_ff': (mcap * rnd.uniform(0.4, 1.0)) if mcap else None,
                    'avg_val20': rnd.choice([2e6, 3e7, 8e7, 4e8]),
                    'r_1w': rnd.uniform(-6, 6), 'r_1m': rnd.choice([None, rnd.uniform(-15, 20)]),
                    'r_3m': rnd.uniform(-30, 40), 'r_6m': rnd.uniform(-40, 60),
                    'ytd': rnd.uniform(-40, 70), 'r_1y': rnd.choice([None, rnd.uniform(-50, 120)]),
                    'above50': rnd.choice([True, False, None]), 'above200': rnd.choice([True, False]),
                })
                if mcap is None:
                    continue
                roe_basis = sec in ('Financials', 'Real Estate')
                f = {'market': mkt, 'mcap': mcap, 'ps': rnd.uniform(0.3, 12),
                     'pb': rnd.uniform(0.4, 9), 'op_margin': rnd.uniform(-10, 40),
                     'fcf_yield': rnd.uniform(-4, 9), 'rev_g': rnd.uniform(-20, 60),
                     'ni_g': rnd.uniform(-90, 300), 'eps_g': rnd.uniform(-90, 300),
                     'roe': rnd.uniform(-5, 30), 'ret_basis': 'ROE' if roe_basis else 'ROIC',
                     'upside': rnd.uniform(-20, 40), 'shy': rnd.uniform(0, 8),
                     'opm_delta': rnd.uniform(-5, 5), 'rev_accel': rnd.uniform(-10, 10),
                     'nd_ebitda': rnd.uniform(-1, 5)}
                if rnd.random() < 0.8:
                    f['pe'] = rnd.choice([rnd.uniform(4, 60), 0.9])          # a floor-biting multiple
                if rnd.random() < 0.75:
                    f['fwd_pe'] = rnd.uniform(4, 80)
                if not roe_basis:
                    f['roic'] = round(rnd.uniform(-8, 45), 2)
                    f['ev_s'] = rnd.uniform(0.2, 15)
                if rnd.random() < 0.6:
                    f['eps_surp'] = rnd.uniform(-20, 20)
                    f['rev_surp'] = rnd.uniform(-5, 5)
                fund[sym] = f
                v = {'market': mkt, 'gbar': 0.04, 'wacc': rnd.uniform(0.06, 0.12),
                     'accruals': rnd.uniform(-8, 6), 'cod_eff': rnd.uniform(2, 9),
                     'capex_int': rnd.uniform(1, 20), 'dso': rnd.uniform(20, 90)}
                if 'roic' in f:
                    v['roic'] = f['roic'] + 0.004
                    v['roic_spread'] = v['roic'] - v['wacc'] * 100
                if rnd.random() < 0.85:
                    rev = mcap / f['ps'] / 1e6
                    v.update({'dcf_rev': rev, 'dcf_fcf': rev * rnd.uniform(-0.05, 0.25),
                              'dcf_ebit': rev * rnd.uniform(-0.05, 0.35),
                              'dcf_ebitda': rev * rnd.uniform(0.02, 0.45),
                              'dcf_ev': rev * rnd.uniform(0.5, 9), 'dcf_g0': rnd.uniform(-10, 40)})
                if rnd.random() < 0.6:
                    v.update({'implied_x': rnd.uniform(3, 40), 'ev_ebitda_now': rnd.uniform(3, 30),
                              'implied_g': rnd.uniform(-0.02, 0.09), 'fdep': rnd.uniform(0.1, 0.9),
                              'req_g0': rnd.uniform(-10, 40), 'req_cagr': rnd.uniform(-8, 30),
                              'hurdle': rnd.uniform(-20, 20),
                              'vdict': rnd.choice(['demanding', 'terminal_bet', 'priced_low', None]),
                              'lowconf': rnd.choice([True, None])})
                    v['x_vs_now'] = v['implied_x'] - v['ev_ebitda_now']
                val[sym] = {k: x for k, x in v.items() if x is not None}
    # one cross-listed duplicate (cut) and one share-class split line (scaled)
    rot[1]['symbol'] = 'DUPX'
    fund['DUPX'] = fund.pop('S002', fund.get('S002', {'market': 'US'}))
    split_sym = rot[40]['symbol']
    dirpath.mkdir(parents=True, exist_ok=True)
    w = lambda name, obj: (dirpath / name).write_text(json.dumps(obj))
    w('rotation.json', {'as_of': '2030-01-02', 'rows': rot})
    w('fundamentals.json', {'as_of': '2030-01-02', 'rows': fund})
    w('valuation.json', {'as_of': '2030-01-02', 'rows': val, 'constants': {
        'US': {'tax': 0.21, 'terminal_bar': 0.0438}, 'Japan': {'tax': 0.3, 'terminal_bar': 0.012},
        'India': {'tax': 0.2517, 'terminal_bar': 0.0621}}})
    w('dup_lines.json', {'as_of': '2030-01-02', 'symbols': {'DUPX': 'Japan'},
                         'split': {split_sym: {'w_cap': 0.3, 'w_lvl': 0.36, 'twin': [], 'home': 'Japan'}}})
    w('gdp.json', {'as_of': '2030', 'markets': {'US': {'gdp_usd': 3.0e13}, 'Japan': {'gdp_usd': 4.4e12},
                                                'India': {'gdp_usd': 3.9e12}}})
    w('fx.json', {'as_of': '2030-01-02', 'rows': [
        {'base': 'USD', 'quote': 'JPY', 'chg5d': 0.4, 'chg1m': -1.2, 'chg3m': 2.0, 'chg6m': 3.1, 'ytd': -0.5},
        {'base': 'USD', 'quote': 'INR', 'chg5d': -0.2, 'chg1m': 0.8, 'chg3m': 1.1, 'chg6m': None, 'ytd': 2.2}]})


class Formatting(unittest.TestCase):
    def test_js_round_is_icu_half_expand_on_shortest_decimal(self):
        self.assertEqual(B.fmt_num(15.95, 1), '16.0')      # toFixed would say 15.9
        self.assertEqual(B.fmt_num(1.005, 2), '1.01')
        self.assertEqual(B.fmt_num(-15.95, 1), '-16.0')
        self.assertEqual(B.fmt_cell(0.004, 'spct1'), '+0.0%')
        self.assertEqual(B.fmt_cell(3.2e10, 'money'), '$32.0B')
        self.assertEqual(B.fmt_cell(None, 'x1'), '—')

    def test_storage_rounding_never_changes_the_print(self):
        for x in (15.9499, 15.95, 0.004, -0.004, 25.44999, 99.995):
            r = B._round(x, 3, 'spct1')
            self.assertEqual(B.fmt_cell(r, 'spct1'), B.fmt_cell(x, 'spct1'), x)


class Aggregation(unittest.TestCase):
    def test_harmonic_combine_for_price_multiples(self):
        self.assertAlmostEqual(B.ctry_combine([(10, 1), (20, 1)], 'med_fwd_pe', True), 2 / 0.15)
        self.assertAlmostEqual(B.ctry_combine([(10, 1), (20, 1)], 'med_roic', True), 15)
        self.assertAlmostEqual(B.ctry_combine([(10, 1), (20, 3)], 'med_fwd_pe', False), 17.5)
        self.assertIsNone(B.ctry_combine([(None, 1), (5, 0)], 'med_pe', True))

    def test_weighted_pe_is_sum_cap_over_sum_earnings(self):
        rows = [{'symbol': f'X{i}', 'region': 'Japan', 'sector_raw': 'Industrials',
                 'sector': 'Industrials', 'mcap': c, 'pe': pe}
                for i, (c, pe) in enumerate([(100, 10), (200, 20), (300, 15), (50, 12), (80, 30)])]
        x = B.live_secs(rows, {}, {})[0]
        caps, pes = [100, 200, 300, 50, 80], [10, 20, 15, 12, 30]
        self.assertAlmostEqual(x['wt_pe'], sum(caps) / sum(c / p for c, p in zip(caps, pes)))
        self.assertEqual(x['med_pe'], 15)
        self.assertEqual(x['n'], 5)

    def test_winsor_floor_bounds_a_tiny_multiple(self):
        pes = [10, 12, 14, 16, 0.5]                    # median 12 -> floor 1.5
        rows = [{'symbol': f'X{i}', 'region': 'Japan', 'sector_raw': 'Energy', 'mcap': 100.0, 'pe': p}
                for i, p in enumerate(pes)]
        x = B.live_secs(rows, {}, {})[0]
        self.assertAlmostEqual(x['wt_pe'], 500 / sum(100 / max(p, 1.5) for p in pes))

    def test_scale_split_follows_app_js(self):
        r = {'mcap': 100.0, 'mcap_ff': 80.0, 'ps': 2.0, 'ev_s': 3.0, 'fcf_yield': 5.0,
             'implied_x': 12.0, 'ev_ebitda_now': 9.0, 'x_vs_now': 3.0, 'fdep': 0.4, 'pe': 15.0}
        o = B.scale_split(r, {'w_cap': 0.2, 'w_lvl': 0.25})
        k = 0.2 / 0.25
        f = 1 + 2.0 * (k - 1) / 3.0
        self.assertAlmostEqual(o['mcap'], 20.0)
        self.assertAlmostEqual(o['ps'], 2.0 * k)
        self.assertAlmostEqual(o['fcf_yield'], 5.0 / k)
        self.assertAlmostEqual(o['ev_s'], 3.0 + 2.0 * (k - 1))
        self.assertAlmostEqual(o['ev_ebitda_now'], 9.0 * f)
        self.assertAlmostEqual(o['implied_x'], 12.0 * (f - 0.4) / 0.6)
        self.assertAlmostEqual(o['x_vs_now'], o['implied_x'] - o['ev_ebitda_now'])
        self.assertEqual(o['pe'], 15.0)                # a line's own price ratio is left alone


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='mgrid_'))
        _synthetic(cls.tmp / 'data')
        cls.out, cls.board, cls.info = B.build(cls.tmp / 'data')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_schema(self):
        o = self.out
        self.assertEqual(o['schema'], 'macro_grid/1')
        self.assertEqual(o['as_of'], '2030-01-02')
        self.assertEqual(len(o['metrics']), 45)     # 5 size + 15 fund + 18 capital + 7 perf
        caps = [c or 0 for c in o['mkt']['full']['cap']]
        self.assertEqual(caps, sorted(caps, reverse=True))   # markets[] run largest covered cap first
        self.assertEqual(set(o['grid']), {'wt', 'med'})
        self.assertEqual(set(o['grid']['wt']), {'filtered', 'full'})
        self.assertEqual(set(o['usd']['wt']['full']), {'med_1w', 'med_1m', 'med_3m', 'med_6m', 'med_ytd', 'med_1y'})
        G = o['grid']['wt']['full']['med_fwd_pe']
        self.assertEqual(len(G['v']), len(o['markets']))
        self.assertEqual(len(G['v'][0]), len(o['sectors']))
        self.assertEqual(sorted(G['order']), list(range(len(o['sectors']))))
        json.dumps(o, allow_nan=False)
        json.dumps(self.board, allow_nan=False)

    def test_filtered_tape_applies_the_gate_and_drops_duplicates(self):
        nf = sum(x or 0 for row in self.out['cells']['n']['filtered'] for x in row)
        nfull = sum(x or 0 for row in self.out['cells']['n']['full'] for x in row)
        rot = json.loads((self.tmp / 'data' / 'rotation.json').read_text())['rows']
        self.assertEqual(nfull, len(rot) - 1)                         # DUPX cut
        self.assertEqual(nf, sum(1 for r in rot if r['avg_val20'] >= 5e7 and r['symbol'] != 'DUPX'))

    def test_mix_moves_only_the_total_column(self):
        G = self.out['grid']['wt']['full']['med_roic']
        self.assertNotEqual(G['tot']['own'], G['tot']['world'])
        self.assertIn('world', G)

    def test_main_writes_both_files_atomically(self):
        outdir = self.tmp / 'out'
        outdir.mkdir()
        rc = B.main(['--data-dir', str(self.tmp / 'data'), '--out-dir', str(outdir)])
        self.assertEqual(rc, 0)
        g = json.loads((outdir / 'macro_grid.json').read_text())
        self.assertEqual(g['schema'], 'macro_grid/1')
        self.assertTrue((outdir / 'countries_board.json').exists())
        self.assertFalse(any(p.name.endswith('.tmp') for p in outdir.iterdir()))

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_every_printed_cell_matches_app_js(self):
        """The real web/app.js, run in Node over the same synthetic files, prints the same text
        in every cell of every grid (Value, vs World, Rank) and the same board rows."""
        orc_path = self.tmp / 'oracle.json'
        import subprocess
        res = subprocess.run(['node', str(ROOT / 'pipeline' / 'macro_grid_oracle.js'),
                              '--app', str(ROOT / 'web' / 'app.js'), '--data', str(self.tmp / 'data'),
                              '--out', str(orc_path), '--modes', 'val,vs,rank', '--board'],
                             capture_output=True, text=True, timeout=300)
        self.assertEqual(res.returncode, 0, res.stderr[-2000:])
        orc = json.loads(orc_path.read_text())
        n, bad, ex = B.compare_with_oracle(self.out, orc)
        self.assertGreater(n, 1000)
        self.assertEqual(bad, 0, ex)
        n2, bad2, ex2 = B.compare_modes(self.out, orc)
        self.assertGreater(n2, 1000)
        self.assertEqual(bad2, 0, ex2)
        n3, bad3, ex3 = B.compare_board(self.board, orc['board'])
        self.assertGreater(n3, 500)
        self.assertEqual(bad3, 0, ex3)


if __name__ == '__main__':
    unittest.main()
