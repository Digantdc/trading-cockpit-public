"""M-019 promotion gate (decision D-008) -- pipeline/rv_promotion_monitor.py.

No network and no real data files: synthetic as-issued logs and realised targets in a temp dir.

    python3 -m pytest -q tests/test_rv_promotion_monitor.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import model_rv as M                 # noqa: E402
import rv_promotion_monitor as R     # noqa: E402

POOL = [f"P{i}" for i in range(120)]
EXT = [f"X{i}" for i in range(30)]


def _sessions(n, start="2026-10-15"):
    return list(pd.bdate_range(start, periods=n))


def _log_and_targets(dates, fcst_err=0.05, naive_err=0.25, seed=0, late_syms=(), thin=None):
    """One on-time issue per (symbol, date): the run of date d issues on d+1. fcst_21 is the
    truth times (1 + fcst_err*noise), naive_21 the truth times (1 + naive_err*noise)."""
    rng = np.random.default_rng(seed)
    rows, tg = [], []
    for d in dates:
        issued = (d + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        for s in POOL + EXT:
            truth = 30.0 * (1 + 0.3 * rng.random())
            f = truth * np.exp(fcst_err * rng.standard_normal())
            nv = truth * np.exp(naive_err * rng.standard_normal())
            pool = s in POOL
            rows.append({"symbol": s, "asof": d, "har_21": f if pool else np.nan, "naive_21": nv,
                         "ewma_21": f, "fcst_21": f, "pool": pool, "src": "live", "issued": issued})
            tg.append({"symbol": s, "asof": d, "actual": truth})
    log = pd.DataFrame(rows)
    if late_syms:
        # those symbols' rows on the first date were re-issued by the run of the SECOND date
        later = (dates[1] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        m = (log["asof"] == dates[0]) & log["symbol"].isin(late_syms)
        log.loc[m, "issued"] = later
        log.loc[m, "fcst_21"] = 999.0                    # a late number must never be scored
    if thin is not None:
        log = pd.concat([log, pd.DataFrame([{"symbol": "P0", "asof": thin, "har_21": 20.0,
                                             "naive_21": 20.0, "ewma_21": 20.0, "fcst_21": 20.0,
                                             "pool": True, "src": "live",
                                             "issued": "2026-10-30"}])], ignore_index=True)
    return log, pd.DataFrame(tg)


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.paths = {"sessions_path": d / "s.csv", "status_path": d / "st.json",
                      "monitor_path": d / "mon.csv"}
        pd.DataFrame({"status": ["ok"] * 5}).to_csv(d / "mon.csv", index=False)

    def tearDown(self):
        self.tmp.cleanup()

    def run_gate(self, log, tg, data_asof):
        return R.update(log, tg, data_asof, M, **self.paths)

    def test_append_only_and_idempotent(self):
        dates = _sessions(3)
        log, tg = _log_and_targets(dates)
        st = self.run_gate(log, tg, dates[-1] + pd.Timedelta(days=60))
        self.assertEqual(st["rows_added"], 6)              # 3 issued + 3 matured
        before = self.paths["sessions_path"].read_bytes()
        st2 = self.run_gate(log, tg, dates[-1] + pd.Timedelta(days=60))
        self.assertEqual(st2["rows_added"], 0)
        self.assertEqual(self.paths["sessions_path"].read_bytes(), before)
        # a new session appends, earlier bytes stay a prefix
        dates4 = _sessions(4)
        log4, tg4 = _log_and_targets(dates4)
        self.run_gate(log4, tg4, dates4[-1] + pd.Timedelta(days=60))
        self.assertTrue(self.paths["sessions_path"].read_bytes().startswith(before))

    def test_not_matured_until_targets_close(self):
        dates = _sessions(2)
        log, tg = _log_and_targets(dates)
        st = self.run_gate(log, tg.iloc[0:0], dates[-1])       # nothing has matured
        self.assertEqual(st["matured_counted"], 0)
        s = R.read_sessions(self.paths["sessions_path"])
        self.assertEqual(sorted(s["event"].unique()), ["issued"])
        st = self.run_gate(log, tg, dates[-1] + pd.Timedelta(days=40))
        self.assertEqual(st["matured_counted"], 2)

    def test_late_reissue_and_thin_session_excluded(self):
        dates = _sessions(3)
        log, tg = _log_and_targets(dates, late_syms=("P1", "P2"), thin=pd.Timestamp("2026-10-01"))
        self.run_gate(log, tg, dates[-1] + pd.Timedelta(days=60))
        s = R.read_sessions(self.paths["sessions_path"])
        m0 = s[(s["event"] == "matured") & (s["asof"] == dates[0].strftime("%Y-%m-%d"))].iloc[0]
        self.assertEqual(int(m0["n_late"]), 2)
        self.assertEqual(int(m0["n_scored"]), len(POOL) + len(EXT) - 2)
        self.assertLess(float(m0["mean_fcst"]), 100.0)          # the 999 re-issue never scored
        thin = s[s["asof"] == "2026-10-01"]
        self.assertTrue((thin["counted"].astype(str) == "False").all())

    def test_qlike_math(self):
        dates = _sessions(1)
        log, tg = _log_and_targets(dates)
        self.run_gate(log, tg, dates[-1] + pd.Timedelta(days=60))
        s = R.read_sessions(self.paths["sessions_path"])
        m = s[s["event"] == "matured"].iloc[0]
        j = log.merge(tg, on=["symbol", "asof"])
        a, f, n = j["actual"].to_numpy(), j["fcst_21"].to_numpy(), j["naive_21"].to_numpy()
        q = lambda x, y: np.mean((x / y) ** 2 - np.log((x / y) ** 2) - 1)
        self.assertAlmostEqual(float(m["qlike_fcst"]), q(a, f), places=5)
        self.assertAlmostEqual(float(m["qlike_naive"]), q(a, n), places=5)
        self.assertAlmostEqual(float(m["loss_diff"]), q(a, n) - q(a, f), places=5)

    def test_gate_eligible_on_first_60_only(self):
        dates = _sessions(70)
        log, tg = _log_and_targets(dates)
        st = self.run_gate(log, tg, dates[-1] + pd.Timedelta(days=60))
        self.assertEqual(st["matured_counted"], 70)
        ev = st["gate"]["evaluations"]
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["at"], 60)
        self.assertEqual(ev[0]["summary"]["n_sessions"], 60)   # the first 60, not all 70
        self.assertEqual(ev[0]["summary"]["window"][0], dates[0].strftime("%Y-%m-%d"))
        self.assertEqual(st["gate"]["state"], "eligible")
        self.assertTrue(all(ev[0]["checks"].values()))
        self.assertLess(ev[0]["summary"]["dm"]["p_fcst_better"], 0.05)

    def test_gate_fails_when_naive_wins(self):
        dates = _sessions(60)
        log, tg = _log_and_targets(dates, fcst_err=0.30, naive_err=0.05)
        st = self.run_gate(log, tg, dates[-1] + pd.Timedelta(days=60))
        self.assertEqual(st["gate"]["state"], "fail")
        self.assertGreater(st["gate"]["evaluations"][0]["summary"]["ratio_fcst_naive"], 1.0)

    def test_recent_breach_blocks_eligibility(self):
        pd.DataFrame({"status": ["ok"] * 4 + ["breach"]}).to_csv(self.paths["monitor_path"], index=False)
        dates = _sessions(60)
        log, tg = _log_and_targets(dates)
        st = self.run_gate(log, tg, dates[-1] + pd.Timedelta(days=60))
        self.assertEqual(st["gate"]["state"], "extend")
        self.assertFalse(st["gate"]["evaluations"][0]["checks"]["d_no_recent_breach"])

    def test_accruing_status_and_series(self):
        dates = _sessions(5)
        log, tg = _log_and_targets(dates)
        st = self.run_gate(log, tg, dates[-1] + pd.Timedelta(days=60))
        self.assertEqual(st["gate"]["state"], "accruing")
        self.assertEqual(st["progress"], "5 / 60 matured live sessions")
        self.assertEqual(list(st["series"]["matured_live_sessions"].values())[-1], 5)
        self.assertEqual(len(st["series"]["session_qlike_ratio"]), 5)
        self.assertEqual(st["series"]["issued_live_sessions"][dates[-1].strftime("%Y-%m-%d")], 5)
        json.loads(self.paths["status_path"].read_text())        # valid JSON, no NaN

    def test_projection_uses_nyse_calendar(self):
        p = R.projected_dates(["2026-10-15", "2026-10-16", "2026-10-19", "2026-10-20",
                               "2026-10-21", "2026-10-22", "2026-10-23"])
        # 53 more sessions after 2026-10-23 skipping Thanksgiving, Christmas, New Year
        self.assertEqual(p["session_60_asof"], "2027-01-11")
        self.assertEqual(p["session_60_matures"], "2027-02-10")

    def test_dm_sign(self):
        d = np.r_[np.full(40, 0.05), np.full(20, 0.03)] + np.linspace(-0.01, 0.01, 60)
        r = R._dm_one_sided(d, M)
        self.assertGreater(r["dm_stat"], 0)
        self.assertLess(r["p_fcst_better"], 0.05)
        self.assertGreater(r["p_naive_better"], 0.95)


if __name__ == "__main__":
    unittest.main()
