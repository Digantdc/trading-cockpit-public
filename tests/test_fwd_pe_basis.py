"""Forward P/E basis per market (2026-10-30, fetch_fundamentals.FWD_NTM_MARKETS).

In a listed market Fwd P/E is close / next-twelve-months consensus EPS and the row
carries fwd_basis "12M"; a name there with no twelve-month figure keeps close /
next-FY EPS (no flag); a negative twelve-month figure is a forecast loss and stays
blank rather than falling back to a positive FY. Every other market is unchanged:
close / next-FY EPS, no flag.
"""
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "pipeline"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import fetch_fundamentals as ff  # noqa: E402
import markets  # noqa: E402

ROWS = [
    # 0: both figures -> twelve months in a listed market (40 / 2.0 = 20x)
    dict(close=40, market_cap_basic=4000, earnings_per_share_forecast_next_fy=1.6,
         eps_estimate_ntm=2.0),
    # 1: no twelve-month figure -> next-FY fallback, unflagged (40 / 2.0 = 20x)
    dict(close=40, market_cap_basic=4000, earnings_per_share_forecast_next_fy=2.0),
    # 2: twelve-month LOSS with a profitable FY -> blank, never the FY
    dict(close=10, market_cap_basic=1000, earnings_per_share_forecast_next_fy=1.0,
         eps_estimate_ntm=-0.5),
    # 3: loss this FY, profit over the next twelve months (10 / 0.5 = 20x)
    dict(close=10, market_cap_basic=1000, earnings_per_share_forecast_next_fy=-0.2,
         eps_estimate_ntm=0.5),
]


def _frame(cols):
    df = pd.DataFrame({c: [None] * len(ROWS) for c in cols})
    for i, r in enumerate(ROWS):
        for k, v in r.items():
            df.loc[i, k] = v
    return df


def _v(out, i, col):
    x = out.loc[i, col]
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else x


class FwdPeBasis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        listed = sorted(ff.FWD_NTM_MARKETS)[0]
        other = next(m for m in markets.MARKETS
                     if m not in ff.FWD_NTM_MARKETS and not markets.MARKETS[m].get("minor_unit"))
        cls.listed, cls.other = listed, other
        cls.a = ff.derive(_frame(ff.COLS), listed)
        cls.b = ff.derive(_frame(ff.COLS), other)

    def test_listed_markets_are_real_market_keys(self):
        self.assertTrue(ff.FWD_NTM_MARKETS)
        self.assertTrue(set(ff.FWD_NTM_MARKETS) <= set(markets.MARKETS))

    def test_scan_and_ship(self):
        self.assertIn("eps_estimate_ntm", ff.COLS)
        self.assertIn("fwd_basis", ff.ROW_FIELDS)
        self.assertEqual(len(ff.COLS), len(set(ff.COLS)))

    def test_listed_market_uses_twelve_months(self):
        self.assertAlmostEqual(_v(self.a, 0, "fwd_pe"), 20.0)
        self.assertEqual(_v(self.a, 0, "fwd_basis"), "12M")

    def test_missing_twelve_months_falls_back_to_next_fy(self):
        self.assertAlmostEqual(_v(self.a, 1, "fwd_pe"), 20.0)
        self.assertIsNone(_v(self.a, 1, "fwd_basis"))

    def test_twelve_month_loss_stays_blank(self):
        self.assertIsNone(_v(self.a, 2, "fwd_pe"))
        self.assertIsNone(_v(self.a, 2, "fwd_basis"))

    def test_profit_ahead_of_a_loss_year_is_priced(self):
        self.assertAlmostEqual(_v(self.a, 3, "fwd_pe"), 20.0)
        self.assertEqual(_v(self.a, 3, "fwd_basis"), "12M")

    def test_other_markets_unchanged(self):
        self.assertAlmostEqual(_v(self.b, 0, "fwd_pe"), 25.0)      # 40 / 1.6, next FY
        self.assertIsNone(_v(self.b, 0, "fwd_basis"))
        self.assertIsNone(_v(self.b, 3, "fwd_pe"))                 # FY loss -> blank, as before

    def test_forward_earnings_follow_the_same_eps(self):
        # fwd_earn_u = shares x the EPS behind fwd_pe, so cap / fwd_pe reproduces it
        r = self.a.loc[0]
        if np.isfinite(r["fwd_earn_u"]) and np.isfinite(r["mcap_u"]):
            self.assertAlmostEqual(r["fwd_earn_u"], r["mcap_u"] / r["fwd_pe"], places=6)


if __name__ == "__main__":
    unittest.main()
