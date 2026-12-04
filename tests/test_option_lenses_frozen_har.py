"""M-006 v1.2 (decision D-004): the nightly HAR-RV path runs the FROZEN validated coefficients.

No network, no real data: synthetic OHLC bars go to a temp parquet and every path the
engine touches (OHLCV parquet, coef history, experiment dir, output JSON) is patched.

    python3 -m pytest -q tests/test_option_lenses_frozen_har.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import config                          # noqa: E402
import engine_option_lenses as E       # noqa: E402

SYMS = [f"S{i}" for i in range(6)]
END = pd.Timestamp("2026-10-23")


def _bars(sym, n, seed):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end=END, periods=n)
    t = np.arange(n)
    ann = 0.30 * (1.0 + 0.5 * np.sin(t / 50.0 + seed))
    r = rng.standard_normal(n) * ann / np.sqrt(252)
    close = 100.0 * np.exp(np.cumsum(r))
    gap = rng.standard_normal(n) * 0.004
    open_ = close * np.exp(gap)
    hi = np.maximum(open_, close) * 1.006
    lo = np.minimum(open_, close) * 0.994
    return pd.DataFrame({"symbol": sym, "date": dates, "open": open_, "high": hi,
                         "low": lo, "close": close})


class FrozenHar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        frames = [_bars(s, 1000, i) for i, s in enumerate(SYMS)] + [_bars("SHORT", 15, 99)]
        pd.concat(frames, ignore_index=True).to_parquet(d / "ohlcv.parquet", index=False)
        cls.d = d
        cls.patches = [mock.patch.object(config, "OHLCV_PARQUET", d / "ohlcv.parquet"),
                       mock.patch.object(E, "HAR_HISTORY", d / "coef_history.jsonl"),
                       mock.patch.object(E, "EXPERIMENT_DIR", d / "experiments"),
                       mock.patch.object(E, "OUT", d / "option_lenses.json")]
        for p in cls.patches:
            p.start()

    @classmethod
    def tearDownClass(cls):
        for p in cls.patches:
            p.stop()
        cls.tmp.cleanup()

    def test_nightly_path_never_fits(self):
        """No least-squares call anywhere on the nightly path."""
        with mock.patch.object(np.linalg, "lstsq", side_effect=AssertionError("refit on nightly path")):
            out, diag = E.har_forecast(set(SYMS))
        self.assertEqual(diag["coef_source"], "frozen")
        self.assertEqual(diag["har_mode"], "frozen")
        self.assertIsNone(diag["refit_coef"])
        self.assertEqual(diag["model_version"], "v1.2")
        self.assertEqual([diag["coef"][k] for k in E.COEF_KEYS], E.FROZEN_HAR["coef"])
        self.assertTrue(diag["coef_version"].startswith("frozen-2024-08-14-"))
        self.assertEqual(set(out), set(SYMS))          # SHORT has < 20 returns: no forecast
        self.assertTrue(all(v["rv_fcst_basis"] == "HAR-RV frozen" for v in out.values()))

    def test_forecast_is_frozen_vector_on_close_to_close_rv(self):
        out, _ = E.har_forecast(set(SYMS))
        df = pd.read_parquet(self.d / "ohlcv.parquet")
        g = df[df["symbol"] == "S2"].sort_values("date")
        lr = np.log(g["close"] / g["close"].shift(1)).to_numpy()
        rv = [np.sqrt(np.mean(lr[-n:] ** 2) * 252) * 100 for n in E.HAR_LAGS]
        expect = float(np.clip(np.dot(E.FROZEN_HAR["coef"], [1.0] + rv), *E.FCST_CLIP))
        self.assertAlmostEqual(out["S2"]["rv_fcst"], expect, places=6)
        for k, v in zip(("rv1", "rv5", "rv22"), rv):
            self.assertAlmostEqual(out["S2"][k], v, places=6)

    def test_oos_monitor_scores_only_after_fit_window(self):
        _, diag = E.har_forecast(set(SYMS))
        mon = diag["oos_monitor"]
        self.assertIsNotNone(mon)
        since = mon["since_fit_end"]
        self.assertGreaterEqual(since["window"][0], E.FROZEN_HAR["fit_window"][1])
        self.assertEqual(set(since["table"]), {"frozen", "ewma94", "naive_rv20"})
        n = {v["n"] for v in since["table"].values()}
        self.assertEqual(len(n), 1)                    # one common sample for every candidate
        for v in since["table"].values():
            self.assertTrue(np.isfinite(v["qlike"]) and v["qlike"] >= 0)
        self.assertLessEqual(mon["last_252"]["n_dates"], 252)

    def test_history_line_appended(self):
        p = self.d / "coef_history.jsonl"
        before = p.read_text().count("\n") if p.exists() else 0
        E.har_forecast(set(SYMS))
        lines = p.read_text().splitlines()
        self.assertEqual(len(lines), before + 1)
        last = json.loads(lines[-1])
        self.assertEqual(last["coef_source"], "frozen")
        self.assertIsNone(last["refit_coef"])
        self.assertIn("since_fit_end", last["oos_monitor"])

    def test_experiment_refits_but_writes_only_its_own_file(self):
        res = E.har_refit_experiment(set(SYMS), write=True)
        self.assertIn("refit", res["holdout"])
        self.assertIn("frozen", res["holdout"])
        self.assertIsNotNone(res.get("refit_coef"))
        self.assertTrue(Path(res["written"]).exists())
        self.assertEqual(Path(res["written"]).parent, self.d / "experiments")
        self.assertFalse((self.d / "option_lenses.json").exists())

    def test_main_experiment_flag_never_writes_output(self):
        opts = {"as_of": "2026-10-23", "rows": [{"symbol": s, "iv30": 35.0} for s in SYMS]}
        with mock.patch.object(E, "_load_json",
                               side_effect=lambda p: opts if "options.json" in str(p) else None):
            rc = E.main(["--har-refit-experiment"])
        self.assertEqual(rc, 0)
        self.assertFalse((self.d / "option_lenses.json").exists())


if __name__ == "__main__":
    unittest.main()
