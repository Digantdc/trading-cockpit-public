"""model_rv --deploy (pipeline/model_rv_deploy.py) -- M-019 nightly deploy mode.

No network and no real data files: synthetic bars are written to a temp dir and every
path the deploy touches (ohlcv/benchmarks parquet, options.json, outputs, log, monitor,
model dir) is patched to it.

    python3 -m pytest -q tests/test_model_rv_deploy.py
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import config                  # noqa: E402
import model_rv as M           # noqa: E402
import model_rv_deploy as D    # noqa: E402
import rv_promotion_monitor as R  # noqa: E402

END = pd.Timestamp("2026-10-15")
POOL_EQ = [f"P{i}" for i in range(8)]
ROW_KEYS = ["symbol", "har_5", "har_21", "har_63", "naive_21", "ewma_21", "asof", "fcst_21", "pool"]


def _bars(sym, n, seed, end=END, base_vol=0.25):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end=end, periods=n)
    t = np.arange(n)
    ann = base_vol * (1.0 + 0.6 * np.sin(t / 45.0 + seed))          # vol regimes, all > 0
    r = rng.standard_normal(n) * ann / np.sqrt(252)
    close = 100.0 * np.exp(np.cumsum(r))
    return pd.DataFrame({"symbol": sym, "date": dates, "open": close, "high": close * 1.01,
                         "low": close * 0.99, "close": close, "volume": 1e6})


class DeployFixture(unittest.TestCase):
    """Temp dir with 8 pool names + SPY (benchmarks) + 3 extension names, one of them stale."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        frames = [_bars(s, 700, i) for i, s in enumerate(POOL_EQ)]
        frames += [_bars("X0", 400, 20, base_vol=0.6), _bars("X1", 300, 21, base_vol=0.5),
                   _bars("X2", 300, 22, end=END - pd.Timedelta(days=30))]      # stale
        pd.concat(frames, ignore_index=True).to_parquet(d / "ohlcv.parquet", index=False)
        _bars("SPY", 700, 30, base_vol=0.15).to_parquet(d / "benchmarks.parquet", index=False)
        (d / "web").mkdir()
        rows = [{"symbol": s, "iv30": 30.0} for s in ("P0", "P1", "X0", "X1", "X2", "ZZZ")]
        (d / "web" / "options.json").write_text(json.dumps({"as_of": "2026-10-15", "rows": rows}))
        (d / "model").mkdir()
        cls.d = d
        cls.patches = [
            mock.patch.object(config, "OHLCV_PARQUET", d / "ohlcv.parquet"),
            mock.patch.object(config, "BENCHMARKS_PARQUET", d / "benchmarks.parquet"),
            mock.patch.object(M, "OUT_PARQUET", d / "rv_forecast.parquet"),
            mock.patch.object(M, "MODEL_DIR", d / "model"),
            mock.patch.object(D, "OUT_JSON", d / "web" / "rv_forecast.json"),
            mock.patch.object(D, "FORECAST_LOG", d / "rv_forecast_log.parquet"),
            mock.patch.object(D, "MONITOR_CSV", d / "rv_forecast_monitor.csv"),
            mock.patch.object(D, "OPTIONS_JSON", d / "web" / "options.json"),
            mock.patch.object(R, "SESSIONS_CSV", d / "rv_promotion_sessions.csv"),
            mock.patch.object(R, "STATUS_JSON", d / "rv_promotion_status.json"),
            mock.patch.object(R, "MONITOR_CSV", d / "rv_forecast_monitor.csv"),
            mock.patch.object(R, "FORECAST_LOG", d / "rv_forecast_log.parquet"),
        ]
        for p in cls.patches:
            p.start()
        cls.args = types.SimpleNamespace(n_symbols=None, symbols=",".join(POOL_EQ + ["SPY"]))
        cls.rc = D.deploy(cls.args, M=M)
        cls.env = json.loads((d / "web" / "rv_forecast.json").read_text())

    @classmethod
    def tearDownClass(cls):
        for p in cls.patches:
            p.stop()
        cls.tmp.cleanup()


class TestDeployEndToEnd(DeployFixture):
    def test_json_envelope_and_rows(self):
        self.assertEqual(self.rc, 0)
        e = self.env
        for k in ("as_of", "method", "rows", "run", "model_id"):
            self.assertIn(k, e)
        self.assertNotIn("meta", e)            # app.js hydrateMeta() reads `meta` as per-symbol
        self.assertEqual(e["as_of"], "2026-10-15")
        syms = [r["symbol"] for r in e["rows"]]
        self.assertEqual(len(syms), len(set(syms)))                     # one row per symbol
        self.assertEqual(sorted(syms), sorted(POOL_EQ + ["SPY", "X0", "X1"]))
        for r in e["rows"]:
            self.assertEqual(list(r.keys()), ROW_KEYS)
            for f in ("har_5", "har_21", "har_63", "naive_21", "ewma_21", "fcst_21"):
                self.assertIsNotNone(r[f], (r["symbol"], f))
                self.assertEqual(round(r[f], 1), r[f])                  # 1 dp
            self.assertEqual(r["asof"], "2026-10-15")

    def test_pool_flag_and_fcst_rule(self):
        by = {r["symbol"]: r for r in self.env["rows"]}
        for s in POOL_EQ + ["SPY"]:
            self.assertTrue(by[s]["pool"])
            self.assertEqual(by[s]["fcst_21"], by[s]["har_21"])
        for s in ("X0", "X1"):
            self.assertFalse(by[s]["pool"])
            self.assertEqual(by[s]["fcst_21"], by[s]["ewma_21"])

    def test_stale_dropped_and_coverage(self):
        run = self.env["run"]
        self.assertEqual(run["stale_dropped"], ["X2"])
        self.assertEqual(run["options_symbols"], 6)
        self.assertAlmostEqual(run["coverage_options"], 4 / 6, places=4)   # P0 P1 X0 X1
        self.assertEqual(set(run["har_fit"]), {"5", "21", "63"})

    def test_parquet_schema_and_extension(self):
        p = pd.read_parquet(self.d / "rv_forecast.parquet")
        self.assertEqual(list(p.columns), ["symbol", "asof", "horizon", "forecast", "model"])
        self.assertTrue({"X0", "X1"} <= set(p["symbol"]))
        self.assertEqual(set(p["model"]), {"naive", "ewma", "har"})

    def test_monitor_line_and_log(self):
        mon = pd.read_csv(self.d / "rv_forecast_monitor.csv")
        self.assertEqual(len(mon), 1)
        self.assertEqual(list(mon.columns), D.MONITOR_COLS)
        line = mon.iloc[0]
        self.assertEqual(line["n_dates"], D.MONITOR_WINDOW)
        self.assertIn(line["status"], ("ok", "watch", "breach"))
        self.assertEqual(line["live_share"], 0.0)                 # first run: backfill only
        self.assertAlmostEqual(line["reference_ratio"], D.REFERENCE_RATIO_FALLBACK, places=4)
        log = pd.read_parquet(self.d / "rv_forecast_log.parquet")
        self.assertEqual(list(log.columns), D.LOG_COLS)
        self.assertEqual(set(log["src"]), {"backfill", "live"})
        self.assertFalse(log.duplicated(["symbol", "asof"]).any())
        # the window ends 21 sessions before the data date: only matured targets are scored
        dates = pd.bdate_range(end=END, periods=700)
        self.assertEqual(pd.Timestamp(line["window_end"]), dates[-1 - D.MONITOR_H])

    def test_rerun_same_data_date_replaces_line(self):
        self.assertEqual(D.deploy(self.args, M=M), 0)
        mon = pd.read_csv(self.d / "rv_forecast_monitor.csv")
        self.assertEqual(len(mon), 1)
        log = pd.read_parquet(self.d / "rv_forecast_log.parquet")
        self.assertFalse(log.duplicated(["symbol", "asof"]).any())


    def test_promotion_gate_files_beside_log(self):
        """D-008: the gate writes beside the (patched) forecast log, never into data/."""
        self.assertTrue((self.d / "rv_promotion_status.json").exists())
        self.assertTrue((self.d / "rv_promotion_sessions.csv").exists())
        pr = self.env["run"]["promotion"]
        self.assertEqual(pr["decision"], "D-008")
        self.assertEqual(pr["state"], "accruing")
        self.assertEqual(pr["need"], 60)
        for r in self.env["rows"]:                        # rows carry no gate field
            self.assertEqual(sorted(r), sorted(ROW_KEYS))


class TestDeployedForecastsExtra(unittest.TestCase):
    def test_extra_never_enters_the_fit(self):
        rng_panel = []
        for i, s in enumerate(POOL_EQ):
            b = _bars(s, 650, 100 + i)
            rng_panel.append(b)
        with tempfile.TemporaryDirectory() as td:
            pq = Path(td) / "o.parquet"
            ext = _bars("E0", 300, 200, base_vol=0.8)
            pd.concat(rng_panel + [ext], ignore_index=True).to_parquet(pq, index=False)
            with mock.patch.object(config, "OHLCV_PARQUET", pq):
                panel = M.build_panel(POOL_EQ, source="ohlcv")
                extra = M.build_panel(["E0"], source="ohlcv")
        f0, f1 = {}, {}
        a = M.deployed_forecasts(panel, {}, fits_out=f0)
        b = M.deployed_forecasts(panel, {}, extra=extra, fits_out=f1)
        pd.testing.assert_frame_equal(a, b[b["symbol"] != "E0"].reset_index(drop=True))
        self.assertTrue((b["symbol"] == "E0").any())
        for h in M.HORIZONS:
            np.testing.assert_array_equal(f0[h]["beta"], f1[h]["beta"])
        pd.testing.assert_frame_equal(a, M.deployed_forecasts(panel, {}))   # full-run default


class TestPieces(unittest.TestCase):
    def test_status_thresholds(self):
        self.assertEqual(D._status(0.80, 0.745), "ok")
        self.assertEqual(D._status(0.845, 0.745), "ok")
        self.assertEqual(D._status(0.90, 0.745), "watch")
        self.assertEqual(D._status(1.00, 0.745), "breach")
        self.assertEqual(D._status(float("nan"), 0.745), "n/a")

    def test_monitor_line_math(self):
        dates = pd.bdate_range("2026-01-01", periods=5)
        log = pd.DataFrame({"symbol": "A", "asof": dates, "har_21": 20.0, "naive_21": 40.0,
                            "ewma_21": 20.0, "fcst_21": 20.0, "pool": True, "src": "live",
                            "issued": "x"})
        tg = pd.DataFrame({"symbol": "A", "asof": dates, "actual": 20.0})
        line = D.monitor_line(log, tg, 0.745, 1.0, dates[-1], M, window=3)
        self.assertEqual(line["n_dates"], 3)
        self.assertEqual(line["window_start"], dates[2].strftime("%Y-%m-%d"))
        self.assertEqual(line["qlike_har"], 0.0)
        expect_naive = float(np.mean(M.qlike(np.array([20.0]), np.array([40.0]))))
        self.assertAlmostEqual(line["qlike_naive"], round(expect_naive, 5))
        self.assertEqual(line["ratio_har_naive"], 0.0)
        self.assertEqual(line["status"], "ok")
        self.assertEqual(line["ext_n"], 0)
        self.assertIsNone(D.monitor_line(log, tg.assign(actual=np.nan), 0.745, 1.0, dates[-1], M))

    def test_latest_rows_alignment_and_stale(self):
        rows = []
        for sym, last in (("A", "2026-10-15"), ("B", "2026-09-01")):
            for day in (pd.Timestamp(last) - pd.Timedelta(days=1), pd.Timestamp(last)):
                for model in ("naive", "ewma", "har"):
                    for h in (5, 21, 63):
                        if sym == "A" and model == "har" and day == pd.Timestamp(last):
                            continue              # HAR missing on A's latest date
                        rows.append({"symbol": sym, "asof": day, "horizon": h,
                                     "forecast": 10.0 + h, "model": model})
        out, stale = D.latest_rows(pd.DataFrame(rows), {"A"}, "2026-10-15")
        self.assertEqual(stale, ["B"])
        a = out.set_index("symbol").loc["A"]
        self.assertEqual(a["asof"], pd.Timestamp("2026-10-15"))
        self.assertTrue(np.isnan(a["har_21"]) and np.isnan(a["fcst_21"]))   # never mixes dates
        self.assertEqual(a["naive_21"], 31.0)

    def test_options_symbols_formats(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "o.json"
            p.write_text(json.dumps({"rows": [{"symbol": "B"}, {"symbol": "A"}, {"x": 1}]}))
            self.assertEqual(D.options_symbols(p), ["A", "B"])
            p.write_text(json.dumps({"cols": ["x", "symbol"], "rows": [[1, "C"], {"symbol": "D"}]}))
            self.assertEqual(D.options_symbols(p), ["C", "D"])
            self.assertEqual(D.options_symbols(Path(td) / "missing.json"), [])

    def test_stamp_deploy_idempotent(self):
        card = {"status": "validated-not-deployed", "version": "v1",
                "versions": [{"v": "v1", "date": "2026-09-04", "summary": "x"}],
                "development": {"limitations": ["No monitoring/drift plan designed yet.", "keep"],
                                "performance": {"scoreboard": [
                                    {"horizon": 21, "model": "har", "qlike_ratio_to_naive": 0.7}]}},
                "validation": {"conditions": [{"id": "C1", "status": "open"}],
                               "summary": {"must_not": ["Deploy any model here without also "
                                                        "designing the monitoring plan (none exists yet).",
                                                        "other"],
                                           "top_findings": ["... (status=validated-not-deployed)."]}}}
        D.stamp_deploy(card)
        D.stamp_deploy(card)
        self.assertEqual(card["status"], D.CARD_STATUS)
        self.assertEqual([v["v"] for v in card["versions"]], ["v1", "v1.1", D.CARD_VERSION])
        self.assertEqual(card["versions"][1]["date"], D.DEPLOY_DATE)
        self.assertEqual(card["versions"][-1]["date"], D.PROMOTION_DATE)
        self.assertIn("promotion", card["monitoring"])
        self.assertEqual(len(card["monitoring_series"]), 3)
        self.assertEqual([c["id"] for c in card["validation"]["conditions"]], ["C1", "C4"])
        self.assertEqual(card["monitoring"]["reference_ratio"], 0.7)
        self.assertLessEqual(len(card["classification"]["rationale"]), 240)
        lim = card["development"]["limitations"]
        self.assertEqual(lim[0], "keep")
        self.assertEqual(len(lim), 5)
        self.assertEqual(len(card["validation"]["summary"]["must_not"]), 2)
        self.assertEqual(len(card["validation"]["summary"]["top_findings"]), 1)
        self.assertTrue(card["validation"]["conditions"][0]["status"].startswith("open"))


if __name__ == "__main__":
    unittest.main()
