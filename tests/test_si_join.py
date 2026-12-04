"""Locks down: pipeline/si_join.py -- FINRA short interest on the Markets tape
(rotation.json si_pct / si_dtc / si_decile / si_date), lane C1 2026-10-13.

REAL FUNCTIONS UNDER TEST: si_join.load, .measures, .decile_cuts, .decile_of,
.attach. Parquet goes to a temp dir; no network, no web/data reads.

Hand computation ------------------------------------------------------------
  si 5,240,309 / shares_out 281,929,000 x 100 = 1.8587...  -> si_pct 1.86
  si 5,240,309 / ADV20 1,500,000.4             = 3.4935...  -> si_dtc 3.5
  Population 0.1, 0.2, ..., 20.0 (200 values, step 0.1): the 90th percentile
  (linear) sits at position 0.9 x 199 = 179.1 -> 18.0 + 0.1 x 0.1 = 18.01, so
  18.0 is D9 and 18.1 is D10; 0.1 is D1; a value equal to a cut is the LOWER
  decile.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import si_join  # noqa: E402

US = si_join.US_REGION


def _rec(sym, region=US, avv=1e6, val=1e8, **kw):
    r = {"symbol": sym, "region": region, "_avv": avv,
         "avg_vol20": None if avv is None else round(avv), "avg_val20": val}
    r.update(kw)
    return r


class LoadTests(unittest.TestCase):
    def test_latest_settlement_per_symbol_and_missing_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "si.parquet")
            pd.DataFrame({
                "symbol": ["AAA", "AAA", "BBB", "CCC"],
                "si": [100, 200, 300, 400],
                "si_prev": [1, 2, 3, 4],
                "shares_out": [1000.0, 1000.0, float("nan"), 4000.0],
                "settle": ["2026-09-30", "2026-09-15", "2026-09-30", "2026-09-15"],
            }).to_parquet(p, index=False)
            m = si_join.load(p)
            self.assertEqual(m["AAA"], (100.0, 1000.0, "2026-09-30"))   # newer row wins
            self.assertEqual(m["BBB"], (300.0, None, "2026-09-30"))     # NaN shares -> None
            self.assertEqual(m["CCC"][2], "2026-09-15")
            self.assertEqual(si_join.load(os.path.join(td, "absent.parquet")), {})


class MeasureTests(unittest.TestCase):
    def test_matches_engine_swing_arithmetic(self):
        si, so, avv = 5240309, 281929000.0, 1500000.4
        pct, dtc = si_join.measures(float(si), so, avv)
        self.assertEqual(round(pct, 2), round(si / so * 100, 2))
        self.assertEqual(round(pct, 2), 1.86)
        self.assertEqual(round(dtc, 1), 3.5)
        self.assertEqual(si_join.measures(10.0, None, 0.0), (None, None))
        self.assertEqual(si_join.measures(0.0, 5.0, 2.0), (0.0, 0.0))

    def test_cuts_and_lower_decile_on_ties(self):
        vals = [round(0.1 * k, 1) for k in range(1, 201)]
        cuts = si_join.decile_cuts(vals)
        self.assertEqual(len(cuts), 9)
        self.assertAlmostEqual(cuts[-1], 18.01, places=6)
        self.assertEqual(si_join.decile_of(18.0, cuts), 9)
        self.assertEqual(si_join.decile_of(18.1, cuts), 10)
        self.assertEqual(si_join.decile_of(0.1, cuts), 1)
        self.assertEqual(si_join.decile_of(cuts[4], cuts), 5)        # on a cut -> lower
        self.assertIsNone(si_join.decile_cuts(vals[:50]))           # under MIN_RANKED


class AttachTests(unittest.TestCase):
    def _tape(self):
        si_map, recs = {}, []
        for k in range(1, 201):                       # 200 gated US names, dtc 0.1..20.0
            s = f"G{k:03d}"
            si_map[s] = (k * 1e5, 1e8, "2026-09-30")
            recs.append(_rec(s, avv=1e6, val=1e8))
        # thin US name far above every cut: must NOT move the cuts, but is placed
        si_map["THIN"] = (5e7, 1e8, "2026-09-30")
        recs.append(_rec("THIN", avv=1e6, val=1e6))
        # stale settlement, liquid: placed against the cuts, not part of them
        si_map["OLD"] = (9e7, None, "2026-09-15")
        recs.append(_rec("OLD", avv=1e6, val=1e9))
        recs.append(_rec("NOSI"))                     # US, no FINRA row
        recs.append(_rec("NOADV", avv=None, val=None))
        si_map["NOADV"] = (1e5, 1e6, "2026-09-30")
        recs.append(_rec("7203.T", region="Japan"))   # non-US: never touched
        si_map["7203.T"] = (1e5, 1e6, "2026-09-30")
        return si_map, recs

    def test_us_only_absent_not_null(self):
        si_map, recs = self._tape()
        info = si_join.attach(recs, si_map=si_map)
        by = {r["symbol"]: r for r in recs}
        for k in si_join.COLS:
            self.assertNotIn(k, by["7203.T"])
            self.assertNotIn(k, by["NOSI"])
        self.assertEqual(by["NOADV"]["si_pct"], 10.0)
        self.assertEqual(by["NOADV"]["si_date"], "2026-09-30")
        self.assertNotIn("si_dtc", by["NOADV"])
        self.assertNotIn("si_decile", by["NOADV"])
        self.assertIn("_avv", by["G001"])            # scratch is the caller's to pop
        self.assertEqual(info["n_us"], 204)
        self.assertEqual(info["n_dtc"], 202)
        self.assertEqual(info["n_ranked"], 200)

    def test_cuts_come_from_gated_newest_rows_only(self):
        si_map, recs = self._tape()
        info = si_join.attach(recs, si_map=si_map)
        by = {r["symbol"]: r for r in recs}
        self.assertEqual(info["cuts"][-1], 18.01)    # THIN (50.0) / OLD (90.0) excluded
        self.assertEqual(by["G001"]["si_decile"], 1)
        self.assertEqual(by["G180"]["si_decile"], 9)
        self.assertEqual(by["G181"]["si_decile"], 10)
        self.assertEqual(by["THIN"]["si_dtc"], 50.0)
        self.assertEqual(by["THIN"]["si_decile"], 10)
        self.assertEqual(by["OLD"]["si_decile"], 10)
        self.assertEqual(by["OLD"]["si_date"], "2026-09-15")
        counts = [sum(1 for r in recs if r.get("si_decile") == d and r["symbol"][0] == "G")
                  for d in range(1, 11)]
        self.assertEqual(counts, [20] * 10)

    def test_too_few_ranked_gives_no_decile(self):
        si_map = {f"S{k}": (k * 1e5, 1e8, "2026-09-30") for k in range(1, 21)}
        recs = [_rec(f"S{k}") for k in range(1, 21)]
        info = si_join.attach(recs, si_map=si_map)
        self.assertIsNone(info["cuts"])
        self.assertTrue(all("si_decile" not in r and "si_dtc" in r for r in recs))

    def test_falls_back_to_published_adv(self):
        recs = [{"symbol": "X", "region": US, "avg_vol20": 2000000, "avg_val20": 1e8}]
        si_join.attach(recs, si_map={"X": (7e6, None, "2026-09-30")})
        self.assertEqual(recs[0]["si_dtc"], 3.5)

    def test_failure_leaves_records_untouched(self):
        si_map, recs = self._tape()
        si_map["G150"] = ("not", "a", "tuple-of-numbers", "x")   # unpack fails mid-scan
        before = [dict(r) for r in recs]
        with self.assertRaises(Exception):
            si_join.attach(recs, si_map=si_map)
        self.assertEqual(recs, before)


if __name__ == "__main__":
    unittest.main()
