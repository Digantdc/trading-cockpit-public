"""Locks down the IS_FY switch (fetch_fundamentals.IS_FY, 2026-10-06).

TradingView nulls EVERY _ttm income-statement column at once on a company whose
newest period it has indexed but not populated (the semi-annual reporters after
their H1 roll: BME:YATO, GGC, MCM; Stellantis; TF1), while the FY twins stay
populated. The 2026-10-02 close shipped Spain with P/S, P/E, margins and payout
blank on 19 of 96 names (QA C3 RED, ps@Spain 3% -> 20% null). The fix takes the
WHOLE income statement from the last FY when — and only when — the TTM
statement is absent and the FY one is fresh, and flags the row is_basis="FY".

What must hold (hand-built fixture, no network):
  * a TTM row is untouched (P/E is TradingView's, accel/opm_delta computed);
  * an FY row gets P/S = cap / FY revenue, P/E = close / diluted FY EPS,
    EV/S = EV / FY revenue, FY margins/payout/R&D, and is_basis = "FY";
  * an FY row NEVER gets rev_accel / opm_delta (TTM minus FY would be a
    fabricated 0.0) nor rev_prev_u (the sector growth aggregate is strict TTM);
  * a loss year leaves P/E null, exactly as price_earnings_ttm does;
  * a stale FY (older than IS_FY_MAX_AGE_D) is NOT used;
  * a TTM loss-maker (TV nulls its P/E) is NOT back-filled from a profitable FY;
  * both fetchers request the FY twins (COLS) and fetch_valuation shares the
    switch (asset turnover on an FY row is FY revenue / assets).
Run: python3 -m pytest -q tests/test_is_fy_fallback.py
"""
import sys
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "pipeline"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import fetch_fundamentals as ff  # noqa: E402
import fetch_valuation as fv  # noqa: E402

DAY = 86400
NOW = time.time()
FRESH = NOW - 200 * DAY            # an FY that closed ~6.5 months ago
STALE = NOW - 800 * DAY            # two years ago: the next FY is long overdue

ROWS = [
    # 0: a normal TTM reporter
    dict(close=10, market_cap_basic=1000, enterprise_value_current=1100,
         total_revenue_ttm=100, net_income_ttm=10, ebit_ttm=15, ebitda_ttm=20,
         price_earnings_ttm=20, operating_margin_ttm=15, gross_margin_ttm=40,
         dividend_payout_ratio_ttm=30, enterprise_value_to_revenue_ttm=11,
         total_revenue_yoy_growth_ttm=10, total_revenue_yoy_growth_fy=8,
         total_revenue_fy=90, net_income_fy=9, oper_income_fy=12,
         operating_margin_fy=12, gross_margin_fy=38,
         dividend_payout_ratio_fy=33, earnings_per_share_diluted_fy=1.0,
         fiscal_period_end_fy=FRESH),
    # 1: TTM statement absent, fresh FY present -> FY basis
    dict(close=30, market_cap_basic=3000, enterprise_value_current=3200,
         total_revenue_fy=200, net_income_fy=20, oper_income_fy=30,
         ebitda_fy=40, gross_margin_fy=50, operating_margin_fy=15,
         dividend_payout_ratio_fy=25, research_and_dev_ratio_fy=5,
         earnings_per_share_diluted_fy=2.0, total_revenue_yoy_growth_fy=5,
         fiscal_period_end_fy=FRESH),
    # 2: FY basis, but the FY was a loss year
    dict(close=5, market_cap_basic=500, total_revenue_fy=100,
         net_income_fy=-10, earnings_per_share_diluted_fy=-1.0,
         operating_margin_fy=-4, fiscal_period_end_fy=FRESH),
    # 3: TTM absent and the FY is stale -> no fallback
    dict(close=5, market_cap_basic=500, total_revenue_fy=100,
         net_income_fy=10, earnings_per_share_diluted_fy=1.0,
         operating_margin_fy=9, fiscal_period_end_fy=STALE),
    # 4: TTM loss-maker (TV nulls its P/E) with a profitable last FY
    dict(close=10, market_cap_basic=1000, total_revenue_ttm=100,
         net_income_ttm=-5, operating_margin_ttm=-3, total_revenue_fy=120,
         net_income_fy=30, earnings_per_share_diluted_fy=3.0,
         operating_margin_fy=20, fiscal_period_end_fy=FRESH),
]


def _frame(cols):
    df = pd.DataFrame({c: [None] * len(ROWS) for c in cols})
    for i, r in enumerate(ROWS):
        for k, v in r.items():
            df.loc[i, k] = v
    return df


class FundamentalsIsFy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = ff.derive(_frame(ff.COLS), "US")

    def v(self, i, col):
        x = self.out.loc[i, col]
        return None if x is None or (isinstance(x, float) and np.isnan(x)) else x

    def test_scan_requests_the_fy_twins(self):
        for _, ttm, fy in ff.IS_FY:
            self.assertIn(ttm, ff.COLS)
            self.assertIn(fy, ff.COLS)
        self.assertIn("earnings_per_share_diluted_fy", ff.COLS)
        self.assertEqual(len(ff.COLS), len(set(ff.COLS)))
        self.assertIn("is_basis", ff.ROW_FIELDS)

    def test_ttm_row_untouched(self):
        self.assertIsNone(self.v(0, "is_basis"))
        self.assertAlmostEqual(self.v(0, "pe"), 20)
        self.assertAlmostEqual(self.v(0, "ps"), 10)
        self.assertAlmostEqual(self.v(0, "op_margin"), 15)
        self.assertAlmostEqual(self.v(0, "payout"), 30)
        self.assertAlmostEqual(self.v(0, "opm_delta"), 3)
        self.assertAlmostEqual(self.v(0, "rev_accel"), 2)
        self.assertAlmostEqual(self.v(0, "rev_prev_u"), 100 / 1.1)

    def test_fy_row_takes_the_whole_fy_statement(self):
        self.assertEqual(self.v(1, "is_basis"), "FY")
        self.assertAlmostEqual(self.v(1, "ps"), 3000 / 200)
        self.assertAlmostEqual(self.v(1, "pe"), 30 / 2.0)
        self.assertAlmostEqual(self.v(1, "ev_s"), 3200 / 200)
        self.assertAlmostEqual(self.v(1, "ebit_ev"), 100 * 30 / 3200)
        self.assertAlmostEqual(self.v(1, "op_margin"), 15)
        self.assertAlmostEqual(self.v(1, "gross_margin"), 50)
        self.assertAlmostEqual(self.v(1, "payout"), 25)
        self.assertAlmostEqual(self.v(1, "rnd"), 5)
        self.assertAlmostEqual(self.v(1, "rev_u"), 200)
        self.assertAlmostEqual(self.v(1, "ni_u"), 20)

    def test_fy_row_never_fabricates_time_deltas_or_prior_levels(self):
        for col in ("rev_accel", "opm_delta", "rev_prev_u", "ni_prev_u"):
            self.assertIsNone(self.v(1, col), col)

    def test_fy_loss_year_leaves_pe_null(self):
        self.assertEqual(self.v(2, "is_basis"), "FY")
        self.assertIsNone(self.v(2, "pe"))
        self.assertAlmostEqual(self.v(2, "ps"), 5)

    def test_stale_fy_is_not_used(self):
        self.assertIsNone(self.v(3, "is_basis"))
        self.assertIsNone(self.v(3, "ps"))
        self.assertIsNone(self.v(3, "pe"))
        self.assertIsNone(self.v(3, "op_margin"))

    def test_ttm_loss_maker_is_not_backfilled_from_fy(self):
        self.assertIsNone(self.v(4, "is_basis"))
        self.assertIsNone(self.v(4, "pe"))
        self.assertAlmostEqual(self.v(4, "ps"), 10)
        self.assertAlmostEqual(self.v(4, "op_margin"), -3)


class ValuationIsFy(unittest.TestCase):
    def test_cols_carry_the_fy_twins_once(self):
        for col in ("total_revenue_fy", "net_income_fy", "oper_income_fy",
                    "ebitda_fy", "fiscal_period_end_fy",
                    "total_revenue_yoy_growth_fy"):
            self.assertIn(col, fv.COLS)
        self.assertEqual(len(fv.COLS), len(set(fv.COLS)))
        self.assertIn("is_basis", fv.ROW_FIELDS)

    def test_fy_row_prices_off_the_fy_statement(self):
        df = _frame(fv.COLS)
        df.loc[1, "total_assets_fy"] = 400
        df.loc[0, "total_assets"] = 500
        df["_sym"] = [f"T{i}" for i in range(len(ROWS))]
        d = fv.derive(df, {}, {}, 0.04, "US")
        self.assertEqual(d.loc[1, "is_basis"], "FY")
        self.assertAlmostEqual(d.loc[1, "revenue"], 200)
        self.assertAlmostEqual(d.loc[1, "ebit"], 30)
        self.assertAlmostEqual(d.loc[1, "asset_turn"], 200 / 400)
        # the FY row's growth is its FY growth; the TTM row keeps TTM growth
        self.assertAlmostEqual(d.loc[1, "rev_g"], 5)
        self.assertAlmostEqual(d.loc[0, "rev_g"], 10)
        self.assertTrue(d.loc[0, "is_basis"] is None
                        or pd.isna(d.loc[0, "is_basis"]))
        self.assertAlmostEqual(d.loc[0, "asset_turn"], 100 / 500)


if __name__ == "__main__":
    unittest.main()
