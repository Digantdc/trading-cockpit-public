"""Tests for pipeline/build_face_shards.py — slim per-face feeds of fundamentals.json / valuation.json.

No network. The synthetic tests build from a tiny tape and fake web/ sources in a temp dir. The
real-data tests derive the shards from the live web/data full files INTO A TEMP DIR (web/data is
never written) and prove field-for-field equality on every row; they skip when the files are absent.

Run: python3 -m pytest -q tests/test_build_face_shards.py
"""
import hashlib
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'pipeline'))
import build_face_shards as B  # noqa: E402

QUIET = (lambda *a, **k: None)

APP_JS = """
// a comment naming nothing useful
function fyMark(r, kind, v) { return kind.split('+').filter(k => r[k + '_basis'] === 'FY'); }
const cols = [C('fwd_pe', 'Fwd P/E', '', { heatPct: 'fwd_pe_p' }), C('pe', 'P/E', '', { heatPct: 'pe_p' })];
function mergeFundamentals(row, f) { row.ret_val = f.roic == null ? f.roe : f.roic; return row.market; }
const capCols = ['vdict', 'hurdle', 'wacc', 'implied_x', 'roic_spread'];
"""
COMPANY_JS = "function cmpFacts(S) { return S.rev_emp > 0 ? S.rev_emp : null; }\n"
INDEX_HTML = "<html><script>const tip = r => r.fcf_margin;</script></html>\n"


def _fund():
    rows = {}
    for i, sym in enumerate(['NVDA', 'AAPL', '7203.T']):
        r = {'fwd_pe': 20.5 + i, 'pe': 30.0, 'ps': 5.25, 'roic': 40.1 - i, 'roe': 50.0,
             'rev_emp': 1e6 * (i + 1), 'fcf_margin': 12.5, 'rule40': 55.0, 'tgt_disp': 3.3,
             'bs_basis': 'Q', 'cf_basis': 'TTM', 'market': 'US' if i < 2 else 'Japan',
             'fwd_pe_p': 40 + i, 'fwd_pe_g': 41 + i, 'pe_p': 60, 'pe_g': 61, 'dup': 0.0}
        if i == 1:
            r['is_basis'] = 'FY'                      # sparse key, mid-row
            r['flag'] = True                          # a bool stays a bool
        rows[sym] = r
    return {'as_of': '2026-10-15', 'fetched_at': '2026-10-15T22:47:48+00:00',
            'markets': {'US': 2, 'Japan': 1}, 'method': 'One scanner call per market — test',
            'n': 3, 'sectors': ['Tech'], 'fx': {'Japan': {'ccy': 'JPY', 'usd': 0.0066}}, 'rows': rows}


def _val():
    rows = {}
    for i, sym in enumerate(['AAPL', 'NVDA', '7203.T']):         # NOT the fundamentals order
        rows[sym] = {'vdict': 'demanding' if i else None, 'hurdle': 1.5 * i, 'wacc': 0.09,
                     'implied_x': 22.0, 'roic_spread': 3.0, 'req_cagr': 9.0, 'implied_g': 0.03,
                     'fdep': 0.4, 'ev_ebitda_now': 18.0, 'accruals': -2.0, 'roic': 40.123456,
                     'coe': 0.1, 'roic_t': 12.0, 'cod_basis': 'InterestExpense', 'bs_basis': 'Q',
                     'market': 'US'}
    return {'as_of': '2026-10-15', 'fetched_at': '2026-10-15T22:52:13+00:00', 'region': 'All markets',
            'constants': {'US': {'rf': 0.05}}, 'rf': 0.05, 'proj_years_max': 7, 'n': 3, 'rows': rows}


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='face_shards_'))
        self.data, self.web, self.out = self.tmp / 'data', self.tmp / 'web', self.tmp / 'out'
        self.data.mkdir()
        self.web.mkdir()
        (self.web / 'app.js').write_text(APP_JS)
        (self.web / 'company.js').write_text(COMPANY_JS)
        (self.web / 'index.html').write_text(INDEX_HTML)
        (self.data / 'fundamentals.json').write_text(json.dumps(_fund(), separators=(',', ':')))
        (self.data / 'valuation.json').write_text(json.dumps(_val(), separators=(',', ':')))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self, **kw):
        return B.build(self.data, self.out, self.web, write=True, log=QUIET, **kw)

    def shard(self, name):
        return json.loads((self.out / name).read_bytes())


class TestKeyRule(_Tmp):
    def test_face_keeps_named_and_constructed_keys_only(self):
        res = self.build()
        f = res['fundamentals_face.json']
        self.assertEqual(f['keep'], ['fwd_pe', 'pe', 'roic', 'roe', 'rev_emp', 'fcf_margin', 'bs_basis',
                                     'cf_basis', 'market', 'fwd_pe_p', 'pe_p', 'is_basis'])
        self.assertEqual(sorted(f['dropped']), ['dup', 'flag', 'fwd_pe_g', 'pe_g', 'ps', 'rule40', 'tgt_disp'])
        self.assertEqual(f['reasons']['is_basis'], 'constructed')     # r[k + '_basis'], never named
        self.assertEqual(f['reasons']['rev_emp'], 'named')            # company*.js counts
        self.assertEqual(f['reasons']['fcf_margin'], 'named')         # inline <script> in index.html counts

    def test_reviewed_basis_affix_does_not_widen_valuation(self):
        v = self.build()['valuation_face.json']
        self.assertIn('cod_basis', v['dropped'])                      # '_basis' is reviewed: bs|cf|is only
        self.assertIn('bs_basis', v['keep'])
        self.assertEqual(sorted(v['dropped']), ['accruals', 'cod_basis', 'coe', 'ev_ebitda_now', 'fdep',
                                                'implied_g', 'req_cagr', 'roic_t'])

    def test_unreviewed_computed_suffix_fails_safe(self):
        (self.web / 'new.js').write_text("const g = (r, c) => r[c.key + '_g'];\n")
        f = self.build()['fundamentals_face.json']
        self.assertIn('fwd_pe_g', f['keep'])
        self.assertIn('pe_g', f['keep'])
        self.assertEqual(f['reasons']['fwd_pe_g'], 'suffix _g')

    def test_unreviewed_template_prefix_fails_safe(self):
        (self.web / 'new.js').write_text("const t = (r, k) => r[`rule${k}`] || r[`tgt_${k}`];\n")
        f = self.build()['fundamentals_face.json']
        self.assertIn('tgt_disp', f['keep'])                          # `tgt_${k}` reaches tgt_disp
        self.assertEqual(f['reasons']['tgt_disp'], 'prefix tgt_')

    def test_scan_shard_is_val_scan_keys_only(self):
        s = self.build()['valuation_scan.json']
        self.assertEqual(set(s['keep']), set(B.VAL_SCAN_KEYS))
        sh = self.shard('valuation_scan.json')
        self.assertEqual(list(sh), ['as_of', 'fetched_at', 'region', 'n', 'rows', 'shard'])
        self.assertEqual(list(sh['rows']), list(_val()['rows']))
        self.assertEqual(sh['shard']['kept'], s['keep'])


class TestShape(_Tmp):
    def test_envelope_rows_and_order_mirror_source(self):
        self.build()
        src, sh = _fund(), self.shard('fundamentals_face.json')
        self.assertEqual(list(sh), list(src) + ['shard'])
        for k in src:
            if k != 'rows':
                self.assertEqual(sh[k], src[k], k)
        self.assertEqual(list(sh['rows']), list(src['rows']))
        self.assertEqual(list(sh['rows']['AAPL']), ['fwd_pe', 'pe', 'roic', 'roe', 'rev_emp', 'fcf_margin',
                                                    'bs_basis', 'cf_basis', 'market', 'fwd_pe_p', 'pe_p',
                                                    'is_basis'])       # is_basis was inserted last in the source
        self.assertEqual(sh['shard']['of'], 'fundamentals.json')
        raw = (self.data / 'fundamentals.json').read_bytes()
        self.assertEqual(sh['shard']['src_sha1'], hashlib.sha1(raw).hexdigest())
        self.assertEqual(sh['shard']['src_bytes'], len(raw))

    def test_valuation_keeps_its_own_order_and_values(self):
        self.build()
        src, sh = _val(), self.shard('valuation_face.json')
        self.assertEqual(list(sh['rows']), ['AAPL', 'NVDA', '7203.T'])
        self.assertEqual(sh['rows']['AAPL']['roic'], 40.123456)
        self.assertIsNone(sh['rows']['AAPL']['vdict'])               # an explicit null survives
        self.assertEqual(sh['constants'], src['constants'])

    def test_projection_proof_is_type_strict(self):
        self.build()
        problems, K, fields = B.verify('face', _fund(), self.shard('fundamentals_face.json'))
        self.assertEqual(problems, [])
        self.assertGreater(fields, 30)
        bad = self.shard('fundamentals_face.json')
        bad['rows']['NVDA']['pe'] = 30                                # int where the source has 30.0
        self.assertTrue(B.verify('face', _fund(), bad)[0])
        bad = self.shard('fundamentals_face.json')
        r = bad['rows']['AAPL']
        bad['rows']['AAPL'] = dict(reversed(list(r.items())))         # same values, other key order
        self.assertTrue(B.verify('face', _fund(), bad)[0])
        bad = self.shard('fundamentals_face.json')
        del bad['rows']['7203.T']
        self.assertTrue(B.verify('face', _fund(), bad)[0])
        bad = self.shard('fundamentals_face.json')
        bad['fx'] = {}
        self.assertTrue(B.verify('face', _fund(), bad)[0])

    def test_ascii_mirrors_source(self):
        self.build()
        self.assertTrue((self.out / 'fundamentals_face.json').read_bytes().isascii())
        (self.data / 'fundamentals.json').write_text(json.dumps(_fund(), separators=(',', ':'), ensure_ascii=False))
        self.build()
        self.assertIn('—'.encode('utf-8'), (self.out / 'fundamentals_face.json').read_bytes())


class TestOps(_Tmp):
    def test_idempotent_and_atomic(self):
        first = self.build()
        self.assertTrue(all(r['wrote'] for r in first.values()))
        mt = {n: (self.out / n).stat().st_mtime_ns for n in first}
        second = self.build()
        self.assertFalse(any(r['wrote'] for r in second.values()))
        self.assertEqual(mt, {n: (self.out / n).stat().st_mtime_ns for n in first})
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), sorted(first))   # no tmp left behind

    def test_full_files_are_never_touched(self):
        before = {p.name: p.read_bytes() for p in self.data.iterdir()}
        B.build(self.data, None, self.web, write=True, log=QUIET)     # out-dir defaults to data-dir
        after = {p.name: p.read_bytes() for p in self.data.iterdir() if p.name in before}
        self.assertEqual(before, after)
        self.assertTrue((self.data / 'fundamentals_face.json').is_file())

    def test_check_passes_then_catches_tamper_and_staleness(self):
        self.build()
        self.assertEqual(B.check(self.data, self.out, self.web, log=QUIET), 0)
        p = self.out / 'valuation_face.json'
        good = p.read_bytes()
        sh = json.loads(good)
        sh['rows']['NVDA']['wacc'] = 0.0901
        p.write_text(json.dumps(sh, separators=(',', ':')))
        self.assertEqual(B.check(self.data, self.out, self.web, log=QUIET), 1)
        p.write_bytes(good)
        self.assertEqual(B.check(self.data, self.out, self.web, log=QUIET), 0)
        v = _val()
        v['rows']['NVDA']['wacc'] = 0.11                              # the full file moved on
        (self.data / 'valuation.json').write_text(json.dumps(v, separators=(',', ':')))
        self.assertEqual(B.check(self.data, self.out, self.web, log=QUIET), 1)
        (self.out / 'valuation_scan.json').unlink()
        self.assertEqual(B.check(self.data, self.out, self.web, log=QUIET), 1)

    def test_check_flags_a_key_the_browser_now_reads(self):
        self.build()
        (self.web / 'new.js').write_text("const x = r => r.rule40;\n")
        self.assertEqual(B.check(self.data, self.out, self.web, log=QUIET), 1)
        self.build()
        self.assertEqual(B.check(self.data, self.out, self.web, log=QUIET), 0)

    def test_bad_inputs_are_errors_not_guesses(self):
        empty = self.tmp / 'empty_web'
        empty.mkdir()
        with self.assertRaises(B.InputError):
            B.build(self.data, self.out, empty, write=False, log=QUIET)
        (self.data / 'valuation.json').write_text('{"as_of":"x","rows":[]}')
        with self.assertRaises(B.InputError):
            B.build(self.data, self.out, self.web, write=False, log=QUIET)
        self.assertEqual(B.main(['--data-dir', str(self.data), '--out-dir', str(self.out),
                                 '--web-dir', str(self.web)]), 2)


REAL_DATA = ROOT / 'web' / 'data'
HAVE_REAL = (REAL_DATA / 'fundamentals.json').is_file() and (REAL_DATA / 'valuation.json').is_file()

# Keys the inventory (state/LANE_B2_face_shards.md) found read on merged rows — sentinels, so a
# broken token rule cannot silently ship a face without them.
FUND_SENTINELS = ['fwd_pe', 'fwd_pe_p', 'pe', 'pe_p', 'ev_s', 'ebit_ev', 'fcf_yield', 'fcf_conv', 'roic', 'roe',
                  'ret_p', 'ret_basis', 'bs_basis', 'cf_basis', 'is_basis', 'nd_ebitda', 'de', 'shy', 'rev_g',
                  'rev_accel', 'op_margin', 'opm_delta', 'eps_g', 'surprise', 'eps_surp', 'rev_surp', 'upside',
                  'rating', 'n_analysts', 'q_score', 'v_score', 'g_score', 'garp', 'f_score', 'fy1', 'mcap',
                  'mcap_ff', 'float_pct', 'pb', 'ps', 'ni_g', 'gross_margin', 'fcf_margin', 'rev_emp', 'rnd', 'market']
VAL_SENTINELS = ['vdict', 'roic_spread', 'roic_spread_p', 'implied_x', 'implied_x_p', 'ev_ebitda_now', 'x_vs_now',
                 'req_cagr', 'req_g0', 'gbar', 'g0_thin', 'hurdle', 'hurdle_basis', 'rev_vol_hi', 'implied_g',
                 'g_unbounded', 'fdep', 'lowconf', 'wacc', 'wacc_alt', 'beta1', 'beta5', 'beta_dis', 'accruals',
                 'ocf_ebitda', 'goodwill_pct', 'equity_assets', 'dso', 'dio', 'cod_eff', 'cod_eff_p', 'cod_spread',
                 'cod_marg', 'cod_pending', 'cod_timing', 'cod_drift', 'debt_raised_pct', 'capex_int', 'asset_turn',
                 'dcf_rev', 'dcf_ok', 'dcf_ev', 'dcf_fcf', 'dcf_ebit', 'dcf_ebitda', 'dcf_g0', 'mcap_u',
                 'fcf_sbc_yield', 'roic', 'market', 'bs_basis', 'cf_basis', 'is_basis']


@unittest.skipUnless(HAVE_REAL, 'web/data full files not present')
class TestRealData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='face_shards_real_'))
        t0 = time.time()
        cls.res = B.build(REAL_DATA, cls.tmp, ROOT / 'web', write=True, log=QUIET)
        cls.seconds = time.time() - t0

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_every_shard_is_an_exact_projection_of_its_full_file(self):
        for name, r in self.res.items():
            shard = json.loads((self.tmp / name).read_bytes())
            problems, K, fields = B.verify(r['kind'], r['src_env'], shard)
            self.assertEqual(problems, [], name)
            self.assertEqual(K, r['keep'], name)
            self.assertEqual(len(shard['rows']), len(r['src_env']['rows']), name)
            self.assertGreater(fields, 50_000, name)

    def test_faces_hold_every_key_the_inventory_found(self):
        self.assertEqual([k for k in FUND_SENTINELS if k not in self.res['fundamentals_face.json']['keep']], [])
        self.assertEqual([k for k in VAL_SENTINELS if k not in self.res['valuation_face.json']['keep']], [])
        self.assertEqual(sorted(self.res['valuation_scan.json']['keep']), sorted(B.VAL_SCAN_KEYS))

    def test_shards_are_smaller_and_fast(self):
        for name, r in self.res.items():
            self.assertLess(len(r['data']), len(r['src_raw']), name)
        self.assertLess(len(self.res['valuation_scan.json']['data']), 4_000_000)
        self.assertLess(self.seconds, 60)                              # brief: < 20 s; ~2 s measured

    def test_scan_shard_covers_every_key_the_fold_overwrites(self):
        """mergeValuation Object.assigns onto the scanner rows, so any valuation key the host rows
        ALREADY carry is overwritten today; the scan shard must carry it or the switch changes it."""
        import re
        app = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8', errors='replace')
        files = re.findall(r"withCapital: true,\s*\n\s*file: '([^']+)'", app)
        self.assertEqual(len(files), app.count('withCapital: true'), 'a withCapital tab without file: next to it')
        vkeys = set(B.row_keys(self.res['valuation_scan.json']['src_env']['rows']))
        seen = 0
        for f in files:
            p = REAL_DATA / f
            if not p.is_file():
                continue
            env = json.loads(p.read_bytes())
            rows, cols = env.get('rows') or [], env.get('cols')
            host = set(cols) if isinstance(cols, list) else {k for r in rows if isinstance(r, dict) for k in r}
            meta = env.get('meta')
            if isinstance(meta, dict):
                host |= {k for m in meta.values() if isinstance(m, dict) for k in m}
            self.assertEqual(sorted((host & vkeys) - set(B.VAL_SCAN_KEYS)), [], f)
            seen += 1
        self.assertGreater(seen, 0)

    def test_on_disk_shards_are_current_when_present(self):
        for name, r in self.res.items():
            p = REAL_DATA / name
            if not p.is_file():
                continue
            shard = json.loads(p.read_bytes())
            if shard.get('shard', {}).get('src_sha1') != hashlib.sha1(r['src_raw']).hexdigest() \
                    or B.row_keys(shard.get('rows') or {}) != r['keep']:
                self.skipTest(f'{name} is stale against its full file or web/ — run pipeline/build_face_shards.py')
            problems, K, _ = B.verify(r['kind'], r['src_env'], shard)
            self.assertEqual(problems, [], name)


if __name__ == '__main__':
    unittest.main()
