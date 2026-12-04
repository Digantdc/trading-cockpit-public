"""Locks down M-026 (earnings-move + IV-crush model, lane E2b): the implied-move formulas, the losses and the
date-clustered inference, BH, the point-in-time panel row builder (no look-ahead: an event never sees its own move),
the NYSE reaction-session calendar used for upcoming reports, target selection for --score, the confidence rule, and
the production prediction path on a tiny synthetic fit (missing IV, unknown session). Synthetic data only; no network,
no files read.  Run: python3 -m pytest -q tests/test_model_earnings_move.py
"""
import math
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "models" / "M-026" / "code"))

import m026_common as C  # noqa: E402
import m026_models as M  # noqa: E402
import m026_panel as P  # noqa: E402
import m026_score as S  # noqa: E402

D1 = np.timedelta64(1, "D")


class TestFormulas(unittest.TestCase):
    def test_implied_move_brief(self):
        self.assertAlmostEqual(float(C.implied_move_brief(40.0, 1)), math.sqrt(2 / math.pi) * 40 * math.sqrt(1 / 365),
                               places=9)
        # dte below one day is floored at one day
        self.assertAlmostEqual(float(C.implied_move_brief(40.0, 0)), float(C.implied_move_brief(40.0, 1)))

    def test_implied_move_excess(self):
        # no run-up: the excess variance is floored at the diffusion move over dte days (== B1)
        self.assertAlmostEqual(float(C.implied_move_excess(40.0, 40.0, 1)), float(C.implied_move_brief(40.0, 1)))
        # a run-up carries event variance: iv^2*30 - pre^2*29
        ev = (60.0 ** 2 * 30 - 40.0 ** 2 * 29) / 365
        self.assertAlmostEqual(float(C.implied_move_excess(60.0, 40.0, 1)), math.sqrt(2 / math.pi) * math.sqrt(ev))

    def test_halfnormal_quantiles(self):
        s = 2.0
        point = s * math.sqrt(2 / math.pi)              # E|N(0, s^2)|
        self.assertAlmostEqual(float(C.halfnormal_q(point, 0.5)), 0.6744897501960817 * s)
        self.assertLess(float(C.halfnormal_q(point, 0.25)), float(C.halfnormal_q(point, 0.75)))

    def test_mae_optimal_scale(self):
        x = np.array([1.0, 2.0, 3.0, 4.0])
        self.assertAlmostEqual(C.mae_optimal_scale(2 * x, x), 2.0)

    def test_log_round_trip(self):
        y = np.array([0.0, 0.5, 3.9, 25.0])
        np.testing.assert_allclose(C.from_log(C.to_log(y)), y, atol=1e-12)


class TestLossesAndInference(unittest.TestCase):
    def test_pinball(self):
        self.assertAlmostEqual(float(C.pinball(5.0, 3.0, 0.25)), 0.5)       # under-forecast: q*u
        self.assertAlmostEqual(float(C.pinball(1.0, 3.0, 0.25)), 1.5)       # over-forecast: (1-q)*|u|
        self.assertAlmostEqual(float(C.pinball3(2.0, 1.0, 2.0, 3.0)), (0.25 + 0 + 0.25) / 3)

    def test_coverage(self):
        self.assertAlmostEqual(C.coverage([1, 2, 3, 4], [0, 0, 0, 0], [2.5, 2.5, 2.5, 2.5]), 0.5)

    def test_cluster_mean_test_matches_hand_cr1(self):
        d = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        cl = np.array([1, 1, 2, 2, 3, 3])
        r = C.cluster_mean_test(d, cl)
        m = d.mean()
        s = np.array([(1 - m) + (2 - m), (3 - m) + (4 - m), (5 - m) + (6 - m)])
        se = math.sqrt((s ** 2).sum() / 36 * 3 / 2)
        self.assertEqual(r["G"], 3)
        self.assertAlmostEqual(r["se"], se)
        self.assertAlmostEqual(r["t"], m / se)

    def test_bh(self):
        p = np.array([0.01, 0.04, 0.03, 0.005, np.nan])
        a = C.bh_adjust(p)
        np.testing.assert_allclose(a[:4], [0.02, 0.04, 0.04, 0.02])
        self.assertTrue(np.isnan(a[4]))

    def test_block_bootstrap_identical_losses(self):
        l = np.arange(1.0, 41.0)
        lo, hi = C.block_bootstrap_rel(l, l, np.repeat(np.arange(10), 4), n_draws=200)
        self.assertAlmostEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.0)

    def test_size_bucket(self):
        self.assertEqual(C.size_bucket(3e11), "mega")
        self.assertEqual(C.size_bucket(5e10), "large")
        self.assertEqual(C.size_bucket(3e9), "mid")
        self.assertEqual(C.size_bucket(1e8), "small")
        self.assertIsNone(C.size_bucket(None))
        self.assertIsNone(C.size_bucket(-1))

    def test_jsonable(self):
        self.assertEqual(C.jsonable({"a": float("nan"), "b": np.float64(1.23456789), "c": [np.int64(3)]}),
                         {"a": None, "b": 1.234568, "c": [3]})


def synthetic_symbol():
    """120 business days, flat at 100 with ordinary noise; a +10% reaction after event 1 and -5% after event 2."""
    d = pd.bdate_range("2024-01-02", periods=120).to_numpy().astype("datetime64[D]")
    rng = np.random.default_rng(0)
    r = rng.normal(0, 0.01, len(d))
    c = 100 * np.cumprod(1 + r)
    c[71:] *= 1.10 / (1 + r[71])              # day-71 return = +10% exactly
    c[100:] *= 0.95 / (1 + r[100]) / (1.0)     # day-100 return = -5% exactly (relative to day 99)
    o = c.copy()
    v = np.full(len(d), 1e6)
    evs = pd.DataFrame({"event_date": pd.to_datetime([d[70], d[100]]),
                        "reaction_date": pd.to_datetime([d[71], d[100]]),
                        "session": ["after_close", "before_open"], "fiscal_period": ["2024-Q1", "2024-Q4"],
                        "report_date": pd.to_datetime([d[70], d[100]])})
    iv = np.full(len(d), 40.0)
    iv[100] = 30.0
    return d, (d, o, c, v), evs, (d, iv, np.full(len(d), 25.0))


class TestPanelRows(unittest.TestCase):
    def setUp(self):
        self.d, self.bars, self.evs, self.iv = synthetic_symbol()
        self.rows = P.symbol_rows("XYZ", self.bars, self.evs, self.d, np.zeros(len(self.d)), self.iv,
                                  "Information Technology", 5e9)

    def test_targets(self):
        r1, r2 = self.rows
        self.assertAlmostEqual(r1["y_move"], 10.0, places=6)
        self.assertAlmostEqual(r2["y_move"], 5.0, places=6)
        self.assertEqual(r1["tm1"], self.d[70])                  # after_close: T-1 is the report day itself
        self.assertEqual(r2["tm1"], self.d[99])                  # before_open: T-1 is the prior session
        self.assertAlmostEqual(r2["y_crush"], 30.0 / 40.0)
        self.assertEqual(r2["dte"], float((self.d[100] - self.d[99]) / D1))

    def test_no_look_ahead_in_history(self):
        r1, r2 = self.rows
        self.assertEqual(r1["n_prev"], 0)
        self.assertTrue(np.isnan(r1["prev_med8"]))
        self.assertEqual(r2["n_prev"], 1)
        self.assertAlmostEqual(r2["prev_med8"], 10.0, places=6)  # sees event 1 only, never its own move
        self.assertTrue(np.isnan(r2["b2_q50"]))                  # B2 needs >= 4 previous events
        self.assertEqual(r2["days_since_last"], float((self.d[100] - self.d[70]) / D1))
        self.assertTrue(r2["is_q4"])

    def test_iv_block(self):
        r2 = self.rows[1]
        self.assertEqual(r2["iv"], 40.0)
        self.assertEqual(r2["iv_pre"], 40.0)
        self.assertAlmostEqual(r2["B1x"], float(C.implied_move_excess(40.0, 40.0, r2["dte"])))

    def test_upcoming_row(self):
        up = {"event_date": self.d[-1] + 10 * D1, "reaction_date": self.d[-1] + 11 * D1, "session": "before_open",
              "report_date": self.d[-1] + 10 * D1, "fiscal_period": None, "as_of": self.d[-1] + 2 * D1}
        rows = P.symbol_rows("XYZ", self.bars, self.evs, self.d, np.zeros(len(self.d)), self.iv, "?", 5e9, upcoming=up)
        u = [r for r in rows if r["upcoming"]][0]
        self.assertEqual(u["tm1"], self.d[-1])                   # features at the last bar <= as_of
        self.assertEqual(u["n_prev"], 2)
        self.assertAlmostEqual(u["prev_med8"], 7.5, places=6)
        self.assertEqual(u["dte"], 11.0)                          # measured from the feature bar (the IV date)
        self.assertNotIn("y_move", u)

    def test_iv_fallback_only_for_upcoming(self):
        d, iv, hv = self.iv
        iv2 = iv.copy()
        iv2[-1] = np.nan                                          # live IV lags the bars by a session
        keep = np.isfinite(iv2)
        up = {"event_date": self.d[-1] + 5 * D1, "reaction_date": self.d[-1] + 6 * D1, "session": "before_open",
              "report_date": self.d[-1] + 5 * D1, "fiscal_period": None, "as_of": self.d[-1]}
        rows = P.symbol_rows("XYZ", self.bars, self.evs, self.d, np.zeros(len(self.d)),
                             (d[keep], iv2[keep], hv[keep]), "?", 5e9, upcoming=up)
        u = [r for r in rows if r["upcoming"]][0]
        self.assertEqual(u["iv"], 40.0)
        self.assertEqual(u["iv_date"], self.d[-2])


class TestCalendarAndTargets(unittest.TestCase):
    def setUp(self):
        self.sess = pd.bdate_range("2026-01-02", "2026-10-16").to_numpy().astype("datetime64[D]")
        self.cal = S.Cal(self.sess)

    def test_reaction_sessions(self):
        self.assertEqual(self.cal.reaction(np.datetime64("2026-10-16"), "after_close"), np.datetime64("2026-10-19"))
        self.assertEqual(self.cal.reaction(np.datetime64("2026-11-25"), "after_close"), np.datetime64("2026-11-27"))
        self.assertEqual(self.cal.reaction(np.datetime64("2026-11-26"), "before_open"), np.datetime64("2026-11-27"))
        self.assertEqual(self.cal.before(np.datetime64("2026-11-27")), np.datetime64("2026-11-25"))

    def _ledger(self):
        rows = []
        for k, day in enumerate(("2026-01-20", "2026-04-20", "2026-07-20")):
            rows.append({"symbol": "CCC", "event_date": day, "reaction_date": str(np.datetime64(day) + 1),
                         "session": "after_close", "status": "reported", "primary": True, "source": "edgar_8k",
                         "fiscal_period": f"2026-Q{k + 1}", "estimated": False, "report_date": day})
        rows.append({"symbol": "BBB", "event_date": "2026-10-28", "reaction_date": "2026-10-28", "session": "before_open",
                     "status": "expected", "primary": True, "source": "tv", "fiscal_period": "2026-Q3",
                     "estimated": False, "report_date": "2026-10-28"})
        rows.append({"symbol": "EEE", "event_date": "2027-01-20", "reaction_date": None, "session": None,
                     "status": "expected", "primary": True, "source": "tv", "fiscal_period": "2026-Q4",
                     "estimated": False, "report_date": "2027-01-20"})
        L = pd.DataFrame(rows)
        for k in ("event_date", "reaction_date", "report_date"):
            L[k] = pd.to_datetime(L[k])
        return L

    def test_build_targets(self):
        L = self._ledger()
        ev, _ = P.ledger_events(L)
        uni = pd.DataFrame({"symbol": ["AAA", "BBB", "CCC", "DDD", "EEE", "X.NS"],
                            "region": ["US", "US", "US", "US", "US", "India"],
                            "earnings_date": [None, None, "2026-11-10", None, None, None],
                            "earn_est": [None, None, "1", None, None, None]})
        cal_rows = [{"s": "AAA", "d": "2026-10-20", "w": "amc", "b": "tv", "ws": 1.0},
                    {"s": "X.NS", "d": "2026-10-20", "b": "tv"},
                    {"s": "DDD", "d": "2026-10-16", "w": "bmo", "b": "tv"}]
        opt_rows = [{"symbol": "BBB"}, {"symbol": "CCC"}, {"symbol": "EEE"}]
        t, skipped = S.build_targets(np.datetime64("2026-10-16"), L, ev, uni, cal_rows, opt_rows, self.cal)
        got = {r.symbol: r for r in t.itertuples(index=False)}
        self.assertEqual(set(got), {"AAA", "BBB", "CCC"})
        self.assertEqual(got["AAA"].reaction_date, pd.Timestamp("2026-10-21"))
        self.assertEqual(got["BBB"].session, "before_open")
        self.assertEqual(got["CCC"].session, "after_close")
        self.assertEqual(got["CCC"].session_basis, "usual_last8")
        self.assertEqual(got["CCC"].date_basis, "tv_est")
        reasons = {s["symbol"]: s["reason"] for s in skipped}
        self.assertIn("non-US", reasons["X.NS"])
        self.assertEqual(reasons["DDD"], "reaction already priced")

    def test_confidence(self):
        self.assertEqual(S._confidence(10, "calendar_usual", 1.0, "tv", True)[0], "high")
        self.assertEqual(S._confidence(5, "calendar_usual", 1.0, "tv", True)[0], "medium")
        lvl, flags = S._confidence(10, "assumed", None, "tv", True)
        self.assertEqual(lvl, "low")
        self.assertIn("session_uncertain", flags)
        self.assertEqual(S._confidence(10, "filed", None, "filed", False)[0], "low")


def synthetic_panel(n=800, seed=1):
    rng = np.random.default_rng(seed)
    base = rng.lognormal(0.5, 0.4, n)
    df = pd.DataFrame({
        "prev_med8": base * 2 + rng.normal(0, 0.3, n).clip(-1, 1), "prev_disp8": rng.uniform(0.2, 1.0, n),
        "n_prev": rng.integers(0, 9, n), "prev_last": base * 2, "prev_scaled8": base * 2.1, "base_vol": base,
        "pre21": rng.normal(0, 0.1, n), "days_since_last": rng.uniform(60, 120, n),
        "log_mcap_pit": rng.normal(23, 1.5, n), "log_adv63": rng.normal(17, 1, n), "mkt_rv21": rng.uniform(8, 30, n),
        "is_q4": rng.random(n) < 0.25, "sector": rng.choice(["Information Technology", "Utilities", "Financials"], n),
        "session": rng.choice(["after_close", "before_open"], n), "size": rng.choice(["mega", "large", "mid"], n),
        "iv": rng.uniform(20, 80, n), "iv_pctile": rng.random(n), "iv_hv": rng.uniform(0.8, 1.6, n),
        "iv_runup": rng.uniform(0.9, 1.5, n), "iv_pre": rng.uniform(20, 60, n), "prev_crush_med": np.nan,
        "n_prev_crush": 0})
    df["abs_pre21"] = df.pre21.abs()
    df["B1"] = C.implied_move_brief(df.iv, 1)
    df["B1x"] = C.implied_move_excess(df.iv, df.iv_pre, 1)
    df["y_move"] = np.abs(rng.normal(0, 1, n)) * base * 2.5
    df["y_crush"] = rng.uniform(0.5, 1.0, n)
    df["a_q50"] = base * 2
    return df


class TestModels(unittest.TestCase):
    def test_ols_and_gbm_bands_are_ordered(self):
        df = synthetic_panel()
        for m in (M.OLSMove(), M.GBMQuant(M.MOVE_NUM, {"max_leaf_nodes": 7, "min_samples_leaf": 40, "max_iter": 30})):
            p = m.fit(df).predict(df.head(50))
            self.assertTrue(np.isfinite(p.to_numpy()).all())
            self.assertTrue((p.q25 <= p.q50).all() and (p.q50 <= p.q75).all())

    def test_scaled_implied_recovers_k(self):
        df = synthetic_panel()
        df["y_move"] = 2.0 * df["B1"]
        m = M.ScaledImplied("B1").fit(df)
        for q in C.QS:
            self.assertAlmostEqual(m.k[q], 2.0)

    def test_sector_size_fallback(self):
        df = synthetic_panel()
        m = M.SectorSizeRate(min_n=30).fit(df)
        p = m.predict(pd.DataFrame({"sector": ["Energy"], "size": ["mega"]}))
        np.testing.assert_allclose(p.iloc[0].to_numpy(), df.y_move.quantile(list(C.QS)).to_numpy())

    def test_prediction_path_end_to_end(self):
        """Tiny saved-fit bundle -> predict_frame: missing IV falls back to K0 crush and keeps the move bands."""
        df = synthetic_panel()
        fit = {"A1": M.OLSMove().fit(df), "B3": M.SectorSizeRate().fit(df), "B1k": M.ScaledImplied("B1").fit(df),
               "K0": M.RatioBand("K0").fit(df), "K1": M.RatioBand("K1").fit(df), "K2": M.RatioBand("K2").fit(df)}
        st = {"champion": "A1", "decision": {"move_status": "DESCRIPTIVE", "move_shipped": "A1",
                                             "crush_status": "DESCRIPTIVE", "crush_shipped": "K2"}}
        F = df.head(3).copy()
        F.loc[F.index[1], ["iv", "iv_pre", "B1", "B1x"]] = np.nan
        F["reaction_date"] = pd.to_datetime(["2026-10-19", "2026-10-20", "2026-11-27"])
        cal = S.Cal(pd.bdate_range("2026-01-02", "2026-10-16").to_numpy().astype("datetime64[D]"))
        out = S.predict_frame(F, {"fit": fit, "stamp": st}, cal)
        self.assertTrue(np.isfinite(out[["m_q25", "m_q50", "m_q75"]].to_numpy()).all())
        self.assertEqual(list(out.dte_t1), [3.0, 1.0, 2.0])      # Fri->Mon, Mon->Tue, Wed->Fri over Thanksgiving
        self.assertEqual(out.crush_basis.iloc[1], "K0")           # K2 needs IV; K1 without a past crush = K0
        self.assertTrue(np.isfinite(out.crush_q50).all())
        self.assertTrue(np.isnan(out.implied_k.iloc[1]))

    def test_overlay_ships_stage_a_champion(self):
        df = synthetic_panel()
        fit = {"A1": M.OLSMove().fit(df), "B3": M.SectorSizeRate().fit(df), "B1k": M.ScaledImplied("B1").fit(df),
               "S1": M.StackIV().fit(df), "K0": M.RatioBand("K0").fit(df), "K1": M.RatioBand("K1").fit(df)}
        st = {"champion": "A1", "decision": {"move_status": "FORECAST", "move_shipped": "S1",
                                             "crush_status": "DESCRIPTIVE", "crush_shipped": "K1"}}
        F = df.head(4).copy()
        F["reaction_date"] = pd.to_datetime(["2026-10-20"] * 4)
        cal = S.Cal(pd.bdate_range("2026-01-02", "2026-10-16").to_numpy().astype("datetime64[D]"))
        a = fit["A1"].predict(F)
        plain = S.predict_frame(F, {"fit": fit, "stamp": st}, cal)
        self.assertTrue((plain.move_basis == "S1").all())
        ov = S.predict_frame(F, {"fit": fit, "stamp": st}, cal, {"OV-1": {}})
        self.assertTrue((ov.move_basis == "A1 (OV-1)").all())
        np.testing.assert_allclose(ov.m_q50.to_numpy(), a.q50.to_numpy())
        self.assertTrue(np.isfinite(ov.s1_q50).all())             # the challenger is still computed and logged

    def test_active_overlays_expiry(self):
        import json
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"overlays": [{"id": "A", "status": "active", "expires": "2026-12-31"},
                                    {"id": "B", "status": "active", "expires": "2026-01-01"},
                                    {"id": "C", "status": "retired", "expires": "2027-12-31"}]}, fh)
        import datetime as dt
        got = S.active_overlays(today=dt.date(2026, 10, 19), path=fh.name)
        self.assertEqual(sorted(got), ["A"])
        self.assertEqual(S.active_overlays(path="/nonexistent/overlays.json"), {})

    def test_headline_and_ratio_basis(self):
        res = {"iv_benchmarks_common_sample": {"B1": {"MAE": 4.0}, "B1k": {"MAE": 3.0}, "B1x": {"MAE": 3.5}},
               "tests": []}
        self.assertEqual(S.ratio_basis(res), "B1k")
        self.assertEqual(S.ratio_basis({}), "B1k")
        st = {"champion": "A3", "decision": {"move_status": "DESCRIPTIVE", "move_shipped": "A3",
                                             "crush_status": "DESCRIPTIVE", "crush_shipped": "K2"}}
        h = S.headline(res, st)
        self.assertIn("DESCRIPTIVE", h)
        self.assertIn("K2", h)


@unittest.skipUnless(C.LEDGER.exists() and C.OHLCV.exists() and C.BENCH.exists(), "data files not on disk")
class TestScoreboardOnDisk(unittest.TestCase):
    """The forward scorer matures a known past release from the files on disk (read-only; output to a temp dir)."""

    def test_matures_nvda_2025_02(self):
        import tempfile
        tmp = Path(tempfile.mkdtemp())
        iss = pd.DataFrame([{"symbol": "NVDA", "report_date": "2025-02-26", "as_of": "2025-02-20",
                             "exp_move_model_pct": 6.0, "band_q25": 3.0, "band_q75": 9.0, "implied_move_cal_pct": 5.0,
                             "b3_q50": 4.0, "prev_med8": 7.85, "crush_ratio_expected": 0.8, "crush_kg": 0.85,
                             "a_q50": 6.0},
                            {"symbol": "NVDA", "report_date": "2025-02-26", "as_of": "2025-02-26",
                             "exp_move_model_pct": 7.0, "band_q25": 4.0, "band_q75": 11.0, "implied_move_cal_pct": 5.5,
                             "b3_q50": 4.0, "prev_med8": 7.85, "crush_ratio_expected": 0.8, "crush_kg": 0.85,
                             "a_q50": 7.0},
                            {"symbol": "NVDA", "report_date": "2025-02-26", "as_of": "2025-02-27",   # after T-1: ignored
                             "exp_move_model_pct": 99.0, "band_q25": 1.0, "band_q75": 100.0,
                             "implied_move_cal_pct": 5.5, "b3_q50": 4.0, "prev_med8": 7.85,
                             "crush_ratio_expected": 0.8, "crush_kg": 0.85, "a_q50": 99.0}])
        iss.to_parquet(tmp / "issued.parquet", index=False)
        old = S.ISSUED, S.SCOREBOARD
        S.ISSUED, S.SCOREBOARD = tmp / "issued.parquet", tmp / "scoreboard.json"
        try:
            out = S.scoreboard(write=False, log=lambda m: None)
        finally:
            S.ISSUED, S.SCOREBOARD = old
        self.assertEqual(out["n_matured"], 1)
        ev = out["events"][0]
        self.assertEqual(ev["reaction_date"], "2025-02-27")
        self.assertAlmostEqual(ev["y_move"], 8.478, places=2)
        self.assertEqual(ev["q50"], 7.0)                          # the last issue on or before T-1 (2025-02-26)
        self.assertAlmostEqual(out["metrics"]["model_q50"]["MAE"], abs(ev["y_move"] - 7.0), places=3)


if __name__ == "__main__":
    unittest.main()
