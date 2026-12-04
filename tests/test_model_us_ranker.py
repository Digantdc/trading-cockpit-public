"""M-027 (US sector-routed ranker) tests — synthetic data only, no network, no real panel needed.

Run: python3 -m pytest -q tests/test_model_us_ranker.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "models" / "M-027" / "code"))

import m027_common as C  # noqa: E402
import m027_panel as P  # noqa: E402


def synth_panel(n_per_sector=22, seed=0, signal=0.25):
    """Monthly 2012-01..2025-08 panel shaped like artifacts/panel.parquet; VAL sub-features carry the signal."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2012-01-31", "2025-08-31", freq="ME")
    syms, sec, bank = [], [], []
    for s in C.SECTORS:
        for i in range(n_per_sector):
            syms.append(f"{s[:3].upper()}{i}")
            sec.append(s)
            bank.append(s == "Financials" and i % 2 == 0)
    base = pd.DataFrame({"symbol": syms, "sector": sec, "is_bank": bank})
    rows = []
    for d in dates:
        f = base.copy()
        f["date"] = d
        rows.append(f)
    u = pd.concat(rows, ignore_index=True)
    n = len(u)
    u["route"] = [C.route_of(s, b) for s, b in zip(u.sector, u.is_bank)]
    for c in ("tbm", "nep7", "div_y", "y2", "hurdle", "ebit_ev", "roa", "gpa", "accr", "sh_chg", "vol_252",
              "mom_12_1", "ey"):
        u[c] = rng.standard_normal(n)
    latent = (u.tbm + u.nep7 + u.div_y + u.y2 - u.hurdle + u.ebit_ev) / 6.0
    u["fwd_252"] = signal * latent + rng.standard_normal(n)
    u["fwd_126"] = 0.5 * signal * latent + rng.standard_normal(n)
    u["delisted"] = False
    u.loc[u.symbol.str.endswith("7"), "delisted"] = True
    for h, cfg in C.HORIZONS.items():
        med = u.groupby(["date", "sector"])[cfg["col"]].transform("median")
        u[f"exc_{h}"] = u[cfg["col"]] - med
        u[f"exs_{h}"] = u[cfg["col"]] - 0.05
    u["m001_p"] = np.where(u.date >= "2020-01-01", rng.random(n), np.nan)
    u["rand"] = u.symbol.map({s: v for s, v in zip(syms, rng.standard_normal(len(syms)))})
    for k, (col, sign) in C.SUB.items():
        by = ("date", "sector") if k in ("mom", "ep") else ("date", "sector", "route")
        u[f"r_{k}"] = C.within_rank(u, col, by=by, sign=sign)
    return P.add_components(u)


class TestHelpers(unittest.TestCase):
    def test_within_rank_centred_and_signed(self):
        df = pd.DataFrame({"date": [1] * 4 + [2] * 2, "sector": ["a"] * 6, "x": [1.0, 2.0, 3.0, np.nan, 5.0, 4.0]})
        r = C.within_rank(df, "x")
        self.assertAlmostEqual(r.iloc[0], 0.5 / 3)
        self.assertAlmostEqual(r.iloc[2], 2.5 / 3)
        self.assertTrue(np.isnan(r.iloc[3]))
        rn = C.within_rank(df, "x", sign=-1)
        self.assertAlmostEqual(rn.iloc[0], 2.5 / 3)
        self.assertAlmostEqual(r.iloc[4], 0.75)

    def test_nw_se_iid_matches_naive_and_ar_is_wider(self):
        rng = np.random.default_rng(1)
        x = rng.standard_normal(5000)
        self.assertAlmostEqual(C.nw_se(x, 0), x.std(ddof=0) / np.sqrt(len(x)), places=6)
        ar = np.zeros(5000)
        for i in range(1, 5000):
            ar[i] = 0.9 * ar[i - 1] + rng.standard_normal()
        self.assertGreater(C.nw_se(ar, 11), 2 * ar.std() / np.sqrt(len(ar)))

    def test_summarize_reports_by_year_and_conservative_p(self):
        idx = pd.date_range("2021-01-31", periods=48, freq="ME")
        s = pd.Series(0.05 + 0.01 * np.sin(np.arange(48)), index=idx)
        out = C.summarize(s, 12)
        self.assertEqual(out["n_dates"], 48)
        self.assertEqual(sorted(out["by_year"]), [2021, 2022, 2023, 2024])
        self.assertGreaterEqual(out["p_cons"], out["p"])

    def test_short_window_is_not_measurable(self):
        idx = pd.date_range("2025-01-31", periods=8, freq="ME")
        out = C.summarize(pd.Series(np.linspace(-0.1, 0.1, 8), index=idx), 12)
        self.assertTrue(out.get("not_measurable"))
        self.assertIsNone(out["t"])
        self.assertIsNone(out["p"])

    def test_kappa_of_calibrated_t_is_near_one(self):
        import m027_calibrate as K
        rng = np.random.default_rng(3)
        k = K.kappa(list(rng.standard_normal(400)))
        self.assertAlmostEqual(k["kappa"], 1.0, delta=0.12)
        self.assertLess(abs(k["share_abs_gt_1_96"] - 0.05), 0.04)
        self.assertIsNone(K.kappa([1.0, 2.0]))

    def test_sic_and_routes(self):
        self.assertEqual(C.sic_to_gics(6022), "Financials")
        self.assertEqual(C.sic_to_gics(6798), "Real Estate")
        self.assertEqual(C.sic_to_gics(4911), "Utilities")
        self.assertEqual(C.sic_to_gics(2834), "Health Care")
        self.assertEqual(C.sic_to_gics(7372), "Information Technology")
        self.assertIsNone(C.sic_to_gics("x"))
        self.assertEqual(C.route_of("Financials", True), "bank")
        self.assertEqual(C.route_of("Financials", False), "dcf")
        self.assertEqual(C.route_of("Utilities", False), "yield")
        self.assertEqual(C.route_of("Real Estate", False), "dcf")

    def test_bh_wrapper_handles_nan(self):
        rej, q = C.bh([0.0001, np.nan, 0.5, 0.0002])
        self.assertEqual(rej.tolist(), [True, False, False, True])
        self.assertTrue(np.isnan(q[1]))


class TestPointInTime(unittest.TestCase):
    def test_fy_series_keeps_first_reported_and_needs_three_years(self):
        day = lambda s: (pd.Timestamp(s) - pd.Timestamp("1970-01-01")).days  # noqa: E731
        pf = pd.DataFrame({
            "symbol": ["A"] * 6,
            "filed": pd.to_datetime(["2015-02-01", "2016-02-01", "2016-05-01", "2017-02-01", "2018-02-01",
                                     "2018-05-01"]),
            "ni": [10.0, 20.0, 99.0, 30.0, 40.0, 41.0],      # 2016-05 restates FY2015 -> must be ignored
            "end": [day("2014-12-31"), day("2015-12-31"), day("2015-12-31"), day("2016-12-31"),
                    day("2017-12-31"), day("2017-12-31")]})
        f = P._fy_series(pf, "ni", "end", 7, "ni_n7")
        self.assertEqual(len(f), 4)
        self.assertTrue(np.isnan(f.ni_n7.iloc[1]))           # only two fiscal years known
        self.assertAlmostEqual(f.ni_n7.iloc[2], 20.0)        # median(10, 20, 30), not the restated 99
        self.assertAlmostEqual(f.ni_n7.iloc[3], 25.0)

    def test_hurdle_carry_never_uses_a_future_t0(self):
        tmp = tempfile.mkdtemp()
        try:
            h = pd.DataFrame({"symbol": ["A", "A"], "fy": [2019, 2020], "hurdle": [5.0, 7.0],
                              "t0": pd.to_datetime(["2020-06-30", "2021-06-30"])})
            path = Path(tmp) / "h.pkl"
            h.to_pickle(path)
            old = C.F_HARNESS
            C.F_HARNESS = path
            panel = pd.DataFrame({"symbol": ["A"] * 4, "date": pd.to_datetime(
                ["2020-05-29", "2020-07-31", "2021-06-30", "2022-07-29"]).astype("datetime64[ns]")})
            v, t0 = P.hurdle_join(panel)
            C.F_HARNESS = old
            self.assertTrue(np.isnan(v.iloc[0]))             # before the first evaluation date
            self.assertEqual(v.iloc[1], 5.0)
            self.assertEqual(v.iloc[2], 7.0)                 # same-day evaluation is known at that close
            self.assertTrue(np.isnan(v.iloc[3]))             # older than 365 days -> expired
        finally:
            shutil.rmtree(tmp)


class TestValidationSynthetic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import m027_validate as V
        cls.V = V
        cls.tmp = Path(tempfile.mkdtemp())
        cls.old_art, cls.old_cfg = C.ART, dict(C.GBM_CFG)
        C.ART = cls.tmp
        C.GBM_CFG.update(max_iter=15, min_samples_leaf=200)
        synth_panel().to_parquet(cls.tmp / "panel.parquet", index=False)
        (cls.tmp / "SPEC.md5").write_text(V.md5(C.MODEL_DIR / "SPEC.md"))
        V.main()
        cls.R = json.loads((cls.tmp / "results.json").read_text())

    @classmethod
    def tearDownClass(cls):
        C.ART = cls.old_art
        C.GBM_CFG.clear()
        C.GBM_CFG.update(cls.old_cfg)
        shutil.rmtree(cls.tmp)

    def test_cutoffs_purge_one_horizon(self):
        self.assertEqual(self.V.cutoff(2021, "12m"), pd.Timestamp("2019-12-31"))
        self.assertEqual(self.V.cutoff(2021, "6m"), pd.Timestamp("2020-06-30"))

    def test_families_have_the_registered_size(self):
        fam = self.R["families"]
        self.assertEqual(len(fam["ic"]), 9 * 12 * 2)
        self.assertEqual(len(fam["paired"]), 5 * 3 * 2)

    def test_signal_found_and_placebo_silent(self):
        h = self.R["horizons"]["12m"]["variants"]
        self.assertGreater(h["V_EQ"]["test"]["ic"]["mean"], 0.02)
        self.assertGreater(h["V_ROUTE"]["test"]["ic"]["mean"], h["P_RAND"]["test"]["ic"]["mean"])
        self.assertEqual(self.R["decision"]["placebo_passes"], [])
        self.assertIn(self.R["decision"]["rating"], ("NOT FIT", "FIT WITH CONDITIONS"))

    def test_fold_scores_stay_inside_their_test_year(self):
        for f in (self.tmp / "folds").glob("*.parquet"):
            y = int(f.stem.split("_")[-1])
            d = pd.read_parquet(f)
            self.assertTrue((pd.to_datetime(d.date).dt.year == y).all(), f.name)

    def test_tables_written(self):
        self.assertTrue((self.tmp / "results_tables.md").exists())


class TestScore(unittest.TestCase):
    def test_reprice_and_rows(self):
        import m027_score as S
        u = synth_panel(n_per_sector=25)
        last = u[u.date == u.date.max()].copy()
        last["mcap"] = 1e9
        for c in ("ltd", "std", "cash", "ebitda_n5", "gp_ttm", "ebit_ttm"):
            last[c] = 1e8
        snap = last[["symbol", "sector", "industry" if "industry" in last else "sector", "route", "is_bank", "mcap",
                     "ltd", "std", "cash", "tbm", "nep7", "div_y", "ey", "ebitda_n5", "gp_ttm", "ebit_ttm", "roa",
                     "gpa", "accr", "sh_chg"]].loc[:, lambda x: ~x.columns.duplicated()].copy()
        snap["tbm"] = 0.5
        bf = pd.DataFrame({"last_date": pd.Timestamp("2026-10-16"), "close_now": 20.0, "close_then": 10.0,
                           "vol_252": np.linspace(0.2, 0.6, len(snap)), "mom_12_1": 0.1, "dv63": 5e6},
                          index=snap.symbol.values)
        out = S.build_rows(snap, bf, pd.Series({snap.symbol.iloc[0]: 3.0}))
        self.assertTrue(np.allclose(out.tbm, 0.25))          # price doubled -> TBV/price halves
        self.assertTrue(((out.rank_pct >= 0) & (out.rank_pct <= 100)).all())
        row = out.iloc[0]
        comps = S.contributions(row)
        self.assertLessEqual(len(comps), 5)
        self.assertTrue(all(0 <= c[1] <= 100 for c in comps))

    def test_check_doc_flags_problems(self):
        import m027_score as S
        good = {"rows": [{"symbol": "A", "rank_pct": 50.0, "components": [["vol", 90]]}]}
        self.assertEqual(S.check_doc(good), [])
        bad = {"rows": [{"symbol": "A", "rank_pct": 150.0, "components": []},
                        {"symbol": "A", "rank_pct": 10.0, "components": []}]}
        self.assertEqual(len(S.check_doc(bad)), 2)


if __name__ == "__main__":
    unittest.main()
