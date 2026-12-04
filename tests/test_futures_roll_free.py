"""futures_roll_free: roll-day correction of the Gauges board's continuous-futures changes.
No network: the TradingView pull is injected."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import futures_roll_free as R  # noqa: E402


def _cl_case():
    """The 2026-10-16 CL1! roll: CLX 97.97 (10-15) -> CLZ 99.02 (10-16); CLZ's 10-15
    settle 96.50 (TradingView back-adjusted level on 10-15)."""
    d = pd.to_datetime(["2026-10-09", "2026-10-12", "2026-10-13", "2026-10-14",
                        "2026-10-15", "2026-10-16"])
    un = pd.Series([91.85, 93.74, 94.14, 95.09, 97.97, 99.02], index=d)
    adj = pd.Series([90.38, 92.27, 92.67, 93.62, 96.50, 99.02], index=d)
    return un, adj


def _row(s, unit="%"):
    pct = lambda n: (round((s.iloc[-1] / s.iloc[-1 - n] - 1) * 100, 2)  # noqa: E731
                     if len(s) > n else None)
    return {"symbol": "CL", "unit": unit, "tv": "NYMEX:CL1!", "chg1d": pct(1),
            "chg5d": pct(5), "chg1m": None, "chg3m": None, "ytd": None}


class RollFreeTest(unittest.TestCase):
    def test_roll_day_detected_once(self):
        un, adj = _cl_case()
        f = R.roll_factors(un, adj)
        self.assertEqual(list(f.index), [pd.Timestamp("2026-10-16")])
        self.assertAlmostEqual(f.iloc[0], (99.02 / 96.50) / (99.02 / 97.97), places=9)

    def test_cl_matches_commodities_face(self):
        un, adj = _cl_case()
        row = _row(un)
        self.assertEqual(row["chg1d"], 1.07)                  # the RED value
        used = R.adjust_row(row, un, pull=lambda tv: (un, adj), log=lambda *_: None)
        self.assertEqual(used, [pd.Timestamp("2026-10-16")])
        self.assertEqual(row["chg1d"], 2.61)                  # CLZ 96.50 -> 99.02
        # 5 sessions: CLX 91.85 -> 97.97, then CLZ 96.50 -> 99.02 (Commodities 1W 9.45)
        self.assertEqual(row["chg5d"], round(((97.97 / 91.85) * (99.02 / 96.50) - 1) * 100, 2))

    def test_no_roll_no_change(self):
        un, _ = _cl_case()
        adj = un - 1.25                                       # constant offset = no roll
        row = _row(un)
        before = dict(row)
        self.assertEqual(R.adjust_row(row, un, pull=lambda tv: (un, adj),
                                      log=lambda *_: None), [])
        self.assertEqual(row, before)

    def test_roll_outside_window_ignored(self):
        un, adj = _cl_case()
        s = un[un.index <= "2026-10-15"]                      # board ends before the roll
        row = _row(s)
        before = dict(row)
        R.adjust_row(row, s, pull=lambda tv: (un, adj), log=lambda *_: None)
        self.assertEqual(row, before)

    def test_skips_points_rows_non_futures_and_failed_pulls(self):
        un, adj = _cl_case()
        pts = _row(un, unit="pts")
        self.assertEqual(R.adjust_row(dict(pts), un, pull=lambda tv: (un, adj),
                                      log=lambda *_: None), [])
        spot = dict(_row(un), tv="AMEX:SPY")
        self.assertEqual(R.adjust_row(spot, un, pull=lambda tv: (un, adj),
                                      log=lambda *_: None), [])
        row = _row(un)
        before = dict(row)
        self.assertEqual(R.adjust_row(row, un, pull=lambda tv: (None, None),
                                      log=lambda *_: None), [])
        self.assertEqual(row, before)

    def test_ytd_window(self):
        d = pd.to_datetime(["2025-12-30", "2025-12-31", "2026-01-02", "2026-01-05"])
        un = pd.Series([100.0, 101.0, 99.0, 100.0], index=d)
        adj = pd.Series([102.0, 103.0, 99.0, 100.0], index=d)  # roll on 01-02 (+2 gap)
        row = {"symbol": "X", "unit": "%", "tv": "CME:X1!", "chg1d": 1.01,
               "chg5d": None, "chg1m": None, "chg3m": None, "ytd": round((100 / 101 - 1) * 100, 2)}
        R.adjust_row(row, un, pull=lambda tv: (un, adj), log=lambda *_: None)
        # same-contract: new contract 103 -> 99 is not the move; base is 103 - 0 = 103
        # ytd = (99/103) * (100/99) - 1
        self.assertEqual(row["ytd"], round(((99 / 103) * (100 / 99) - 1) * 100, 2))
        self.assertEqual(row["chg1d"], 1.01)                  # 01-05 is not a roll day


if __name__ == "__main__":
    unittest.main()
