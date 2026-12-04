"""Tests for pipeline/engine_surface_chains.py (lane p2-strikes). No network."""
import datetime as dt
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pipeline"))
import engine_surface_chains as E  # noqa: E402


def _ymd(d):
    return int(d.strftime("%Y%m%d"))


def _bs(right, F, K, sig, T):
    """Undiscounted Black-76 (the solver's own convention: r = 0, spot = forward)."""
    N = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))  # noqa: E731
    d1 = (math.log(F / K) + 0.5 * sig * sig * T) / (sig * math.sqrt(T))
    d2 = d1 - sig * math.sqrt(T)
    c = F * N(d1) - K * N(d2)
    return c if right == "C" else c - F + K


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.as_of = dt.date(2026, 10, 22)
        d, exps = self.as_of, []
        for k in range(1, 15):                       # weeklies (Fridays) ~3 months
            exps.append(_ymd(dt.date(2026, 10, 23) + dt.timedelta(weeks=k - 1)))
        exps += [_ymd(dt.date(2027, 1, 15)), _ymd(dt.date(2027, 3, 19)), _ymd(dt.date(2027, 6, 17)),
                 _ymd(dt.date(2027, 9, 17)), _ymd(dt.date(2027, 12, 17))]
        self.exps = sorted(set(exps))
        self.d = d

    def test_surface_plan_shape(self):
        plan = E.plan_surface(self.exps, self.as_of)
        dtes = [(E._d(e) - self.as_of).days for e in plan]
        self.assertTrue(6 <= len(plan) <= 8, dtes)
        self.assertEqual(dtes, sorted(dtes))
        self.assertGreaterEqual(dtes[0], 7)                       # nearest weekly >= 7d
        self.assertIn(20261120, plan)                             # Nov monthly
        self.assertIn(20261218, plan)                             # Dec monthly
        self.assertIn(20270115, plan)                             # Jan monthly (85d)
        self.assertTrue(any(140 <= x <= 210 for x in dtes))       # ~6 months
        self.assertTrue(any(300 <= x <= 430 for x in dtes))       # ~1 year

    def test_nothing_listed_past_a_week(self):
        self.assertEqual(E.plan_surface([20261023, 20261026], self.as_of), [])

    def test_monthlies_only_name_tops_up(self):
        exps = [20261120, 20261218, 20270115, 20270219]
        plan = E.plan_surface(exps, self.as_of)
        self.assertEqual(plan, exps)                              # all <= 120d, fewer than 6 listed

    def test_holiday_thursday_is_monthly(self):
        # 2026-06-18 Thu (Juneteenth Friday): monthly when no Friday listed that week
        self.assertTrue(E.is_monthly(20260618, {20260618}))
        self.assertFalse(E.is_monthly(20260618, {20260618, 20260619}))
        self.assertTrue(E.is_monthly(20261120, set()))
        self.assertFalse(E.is_monthly(20261127, set()))

    def test_cap_at_eight(self):
        exps = [_ymd(self.as_of + dt.timedelta(days=k)) for k in range(7, 400, 3)]
        plan = E.plan_surface(exps, self.as_of)
        self.assertLessEqual(len(plan), 8)
        self.assertEqual(plan[0], exps[0])


class AssembleTests(unittest.TestCase):
    def _raw(self, sig=0.30, S=100.0, exp=20261218, session="2026-10-22"):
        T = max((E._d(exp) - dt.date.fromisoformat(session)).days, 0.5) / 365.0
        rows = []
        for K in range(60, 146, 5):
            for right, ot in (("C", "call"), ("P", "put")):
                p = _bs(right, S, float(K), sig, T)
                if p < 0.05:
                    continue
                rows.append({"symbol": "XYZ", "root": "XYZ", "expiration": exp, "strike": float(K),
                             "option-type": ot, "bid": p * 0.98, "ask": p * 1.02, "iv": sig,
                             "bid_iv": sig - 0.01, "ask_iv": sig + 0.01, "delta": 0.5, "theoPrice": p})
        return pd.DataFrame(rows)

    def test_parity_ivs_recover_the_input_vol(self):
        out = E.assemble(self._raw(), {"XYZ": 100.0}, "2026-10-22")
        self.assertEqual(list(out.columns), E.COLS)
        v = out.dropna(subset=["iv"])
        self.assertGreater(len(v), 20)
        self.assertLess((v["iv"] - 0.30).abs().max(), 0.01)
        self.assertTrue((v["iv_src"] == "tv_parity").all())
        self.assertTrue((out["src"] == "tv").all())
        self.assertTrue(out["oi"].isna().all() and out["last"].isna().all())
        self.assertEqual(out["expiry"].iloc[0], "2026-12-18")
        self.assertEqual(int(out["dte"].iloc[0]), 57)
        self.assertTrue(((out["strike"] >= 60) & (out["strike"] <= 145)).all())

    def test_keep_band_drops_far_strikes(self):
        raw = self._raw()
        raw = pd.concat([raw, raw.iloc[:1].assign(strike=300.0)], ignore_index=True)
        out = E.assemble(raw, {"XYZ": 100.0}, "2026-10-22")
        self.assertLessEqual(out["strike"].max(), 145.0)

    def test_one_sided_market_has_no_iv(self):
        raw = self._raw()
        raw["bid"] = 0.0
        out = E.assemble(raw, {"XYZ": 100.0}, "2026-10-22")
        self.assertTrue(out["iv"].isna().all())


class IbkrJoinTests(unittest.TestCase):
    def test_oi_join_and_agreement(self):
        with tempfile.TemporaryDirectory() as td:
            old = E.IBKR_DIR
            E.IBKR_DIR = Path(td)
            try:
                tv = E.assemble(AssembleTests()._raw(), {"XYZ": 100.0}, "2026-10-22")
                ib = tv[["symbol", "expiry", "strike", "right", "spot"]].copy()
                ib["oi"], ib["iv"], ib["bid"], ib["ask"], ib["iv_src"] = 50.0, 0.31, None, None, "close"
                ib.iloc[:3].to_parquet(Path(td) / "2026-10-21.parquet")      # an earlier day only
                out, day, n = E.join_oi(tv, "2026-10-22")
                self.assertEqual((day, n), ("2026-10-21", 3))
                self.assertEqual(list(out.columns), E.COLS)
                self.assertEqual(out["oi"].notna().sum(), 3)
                self.assertEqual(E.ibkr_agreement(tv, "2026-10-22")["n"], 0)  # same session only
                ib.to_parquet(Path(td) / "2026-10-22.parquet")
                a = E.ibkr_agreement(tv, "2026-10-22")
                self.assertGreaterEqual(a["n"], 8)
                self.assertAlmostEqual(a["median_pts"], -1.0, delta=0.6)
            finally:
                E.IBKR_DIR = old


class PullTests(unittest.TestCase):
    def test_short_names_reasked_and_checkpointed(self):
        calls = []

        def scan(und, pairs):
            calls.append(pairs)
            roots = {r for r, _e in pairs}
            if len(roots) > 1:                       # chunks: answer for AAA only
                roots = {"AAA"}
            return pd.DataFrame([{"root": r, "expiration": e, "strike": 10.0, "bid": 1, "ask": 1.1,
                                  "iv": .3, "bid_iv": .29, "ask_iv": .31, "delta": .5, "gamma": 0,
                                  "theta": 0, "vega": 0, "rho": 0, "theoPrice": 1.05,
                                  "option-type": "call"} for r, e in pairs if r in roots])

        plan = {s: {"tv": f"NYSE:{s}", "root": s, "pull": [20261120, 20261218]} for s in ("AAA", "BBB")}
        with tempfile.TemporaryDirectory() as td:
            ck = Path(td) / "checkpoint.json"
            out = E.pull(plan, scan, ckpt_path=ck, chunk=2, pause=0, sleep=lambda s: None)
            self.assertTrue(ck.exists())
        self.assertEqual(sorted(out["symbol"].unique()), ["AAA", "BBB"])
        self.assertEqual(len(out), 4)


class ClockTests(unittest.TestCase):
    def test_pre_open_window(self):
        self.assertTrue(E.pre_open(pd.Timestamp("2026-10-23 09:00")))      # Friday pre-open
        self.assertFalse(E.pre_open(pd.Timestamp("2026-10-23 20:00")))     # after the close
        self.assertFalse(E.pre_open(pd.Timestamp("2026-10-24 08:00")))     # Saturday
        self.assertFalse(E.pre_open(pd.Timestamp("2026-10-23 10:00")))     # open (intraday gate covers it)


if __name__ == "__main__":
    unittest.main()
