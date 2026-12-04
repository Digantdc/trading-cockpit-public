"""Tests for pipeline/build_vol_surfaces.py (lane p2-strikes). No network."""
import json
import os
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pipeline"))
import build_vol_surfaces as B  # noqa: E402


def chain(sym="XYZ", S=100.0, date="2026-10-22", exps=(("2026-11-20", 29), ("2026-12-18", 57)),
          ks=range(60, 146, 5), base=0.30, skew=-0.4, src="tv_parity", shift=0.0):
    rows = []
    for e, dte in exps:
        for k in ks:
            x = np.log(k / S)
            iv = base + shift + skew * x * 0.5 + 0.3 * x * x
            for r in ("C", "P"):
                rows.append(dict(date=date, symbol=sym, expiry=e, dte=dte, strike=float(k), right=r, bid=1.0,
                                 ask=1.1, mid=1.05, last=np.nan, iv=iv, oi=np.nan, volume=np.nan, delta=np.nan,
                                 spot=S, iv_src=src, src="tv", oi_date=None))
    d = pd.DataFrame(rows)
    d["dte"] = d["dte"].astype("Int32")
    return d


class CleaningParity(unittest.TestCase):
    """The production cleaning must stay the lab's (pipeline/build_lab3d.py)."""

    def test_same_as_lab(self):
        try:
            import build_lab3d as L
        except Exception:                                   # noqa: BLE001
            self.skipTest("build_lab3d not importable")
        d = chain()
        d.loc[d.index[7], "iv"] = 1.9                       # an outlier the smile fit drops
        a, b = B._clean_chain(d), L._clean_chain(d)
        pd.testing.assert_frame_equal(a.reset_index(drop=True), b.reset_index(drop=True))
        ms, ivs = [0.8, 0.95, 1.0, 1.12], [33.0, 30.5, 30.0, 29.0]
        self.assertEqual(B._interp_row(ms, ivs), L._interp_row(ms, ivs))
        rows = [[30.0] * 13, [32.0] * 13]
        self.assertEqual(B._at30([20, 45], rows, 6), L._at30([20, 45], rows, 6))
        self.assertEqual(B.M_GRID, L.M_GRID)


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tv = os.path.join(self.td.name, "surface_chains")
        self.ib = os.path.join(self.td.name, "chain_history")
        os.makedirs(self.tv)
        os.makedirs(self.ib)

    def tearDown(self):
        self.td.cleanup()

    def test_tv_first_ibkr_fallback_and_no_prev(self):
        chain("AAA").to_parquet(os.path.join(self.tv, "2026-10-22.parquet"))
        ib = pd.concat([chain("AAA", src="chain", shift=0.05), chain("BBB", src="close", ks=range(80, 125, 5))])
        ib.drop(columns=["src", "oi_date"]).to_parquet(os.path.join(self.ib, "2026-10-22.parquet"))
        obj = B.build("auto", self.tv, self.ib)
        self.assertEqual(obj["as_of"], "2026-10-22")
        self.assertIsNone(obj["prev_as_of"])
        self.assertEqual(obj["names"]["AAA"]["src"], "tv")
        self.assertEqual(obj["names"]["BBB"]["src"], "ibkr")
        self.assertEqual(obj["src"], "tv+ibkr")
        a = obj["names"]["AAA"]
        self.assertEqual(len(a["iv"]), 2)
        self.assertTrue(all(len(r) == 13 for r in a["iv"]))
        self.assertTrue(all(v is None for r in a["chg"] for v in r))
        self.assertAlmostEqual(a["iv"][0][6], 30.0, delta=0.6)          # ATM node, % 1dp
        self.assertIsNotNone(a["read"]["atm30"])
        self.assertGreater(a["read"]["put10"], 0)                       # put skew
        b = obj["names"]["BBB"]                                          # 0.80..1.20 quoted
        self.assertIsNone(b["iv"][0][0])                                 # 0.70: never extrapolated
        self.assertIsNotNone(b["iv"][0][2])                              # 0.80
        self.assertEqual(obj["coverage"]["names_tv"], 1)
        json.dumps(obj, allow_nan=False)

    def test_change_vs_previous_tv_day(self):
        chain("AAA", date="2026-10-21").to_parquet(os.path.join(self.tv, "2026-10-21.parquet"))
        chain("AAA", shift=0.02).to_parquet(os.path.join(self.tv, "2026-10-22.parquet"))
        obj = B.build("tv", self.tv, self.ib)
        self.assertEqual(obj["prev_as_of"], "2026-10-21")
        self.assertAlmostEqual(obj["names"]["AAA"]["chg"][0][6], 2.0, delta=0.15)

    def test_pts_thinned_and_rounded(self):
        chain("AAA", ks=np.arange(60, 146, 1.0)).to_parquet(os.path.join(self.tv, "2026-10-22.parquet"))
        a = B.build("tv", self.tv, self.ib)["names"]["AAA"]
        per = {}
        for m, dte, iv in a["pts"]:
            per[dte] = per.get(dte, 0) + 1
            self.assertEqual(round(m, 3), m)
            self.assertEqual(round(iv, 1), iv)
            self.assertTrue(0.675 <= m <= 1.325)
        self.assertTrue(all(n <= len(B.PTS_NODES) for n in per.values()), per)

    def test_ibkr_wins_with_more_expiries(self):
        chain("CCC", exps=(("2026-11-20", 29),)).to_parquet(os.path.join(self.tv, "2026-10-22.parquet"))
        chain("CCC", src="close").drop(columns=["src", "oi_date"]).to_parquet(os.path.join(self.ib, "2026-10-22.parquet"))
        self.assertEqual(B.build("auto", self.tv, self.ib)["names"]["CCC"]["src"], "ibkr")

    def test_ibkr_only_when_nothing_banked(self):
        chain("BBB", src="chain").drop(columns=["src", "oi_date"]).to_parquet(os.path.join(self.ib, "2026-10-22.parquet"))
        obj = B.build("auto", self.tv, self.ib)
        self.assertEqual(obj["src"], "ibkr")
        self.assertEqual(obj["names"]["BBB"]["src"], "ibkr")

    def test_up_to_date_skip(self):
        f = os.path.join(self.tv, "2026-10-22.parquet")
        chain("AAA").to_parquet(f)
        out = os.path.join(self.td.name, "vs.json")
        self.assertFalse(B.up_to_date(out, "auto", self.tv, self.ib))
        B.write(B.build("auto", self.tv, self.ib), out)
        future = max(os.path.getmtime(B.__file__), os.path.getmtime(f)) + 10
        os.utime(out, (future, future))
        self.assertTrue(B.up_to_date(out, "auto", self.tv, self.ib))
        os.utime(f, (future + 5, future + 5))                     # a re-banked input
        self.assertFalse(B.up_to_date(out, "auto", self.tv, self.ib))

    def test_size_cap(self):
        out = os.path.join(self.td.name, "vs.json")
        old = B.MAX_BYTES
        B.MAX_BYTES = 10
        try:
            with self.assertRaises(SystemExit):
                B.write({"x": "y" * 100}, out)
            self.assertFalse(os.path.exists(out))
        finally:
            B.MAX_BYTES = old


if __name__ == "__main__":
    unittest.main()
