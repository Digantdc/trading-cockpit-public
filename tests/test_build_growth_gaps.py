"""Unit tests for pipeline/build_growth_gaps.py — the eleven gap tests and the verdict, on synthetic quarters.

No network: run_tests() takes the aligned series directly."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pipeline"))
import build_growth_gaps as g  # noqa: E402

ENDS = ["2025-07-31", "2025-10-31", "2026-01-31", "2026-04-30", "2026-07-31"]


def tvq_from(rev, cogs, ni, ocf):
    out = {}
    for i, e in enumerate(ENDS):
        t = dt.date.fromisoformat(e)
        out[(t.year, t.month)] = {"rev": rev[i], "cogs": cogs[i], "ni": ni[i], "ocf": ocf[i], "capex": None, "debt": None}
    # three older quarters so the year-ago trailing sums exist
    for k, (y, m) in enumerate([(2025, 4), (2025, 1), (2024, 10)]):
        out[(y, m)] = {"rev": rev[0], "cogs": cogs[0], "ni": ni[0], "ocf": ocf[0], "capex": None, "debt": None}
    return out


def series(**kw):
    n = len(ENDS)
    base = {k: [None] * n for k in g.SERIES + ["fr"]}
    for k, v in kw.items():
        base[k] = v
    return base


class GapTests(unittest.TestCase):
    def setUp(self):
        self.rev = [100, 110, 120, 130, 150.0]            # +50% YoY
        self.cogs = [80, 88, 96, 104, 120.0]
        self.ni = [10, 10, 10, 10, 10.0]
        self.ocf = [12, 12, 12, 12, 12.0]
        self.tvq = tvq_from(self.rev, self.cogs, self.ni, self.ocf)

    def run_(self, sector="Information Technology", **kw):
        ser = series(rev=self.rev, cogs=self.cogs, ni=self.ni, ocf=self.ocf, **kw)
        return g.run_tests(ENDS, ser, self.tvq, sector)[0]

    def test_clean_growth(self):
        t = self.run_(ar=[50, 55, 60, 65, 75.0], inv=[40, 44, 48, 52, 60.0], ta=[500] * 5)
        self.assertEqual(t["rec"][0], "g")
        self.assertEqual(t["inv"][0], "g")
        self.assertEqual(t["cash"][0], "g")

    def test_receivables_outrun_sales(self):
        t = self.run_(ar=[50, 60, 80, 100, 130.0])         # +160% vs sales +50%, DSO 45 → 79
        self.assertEqual(t["rec"][0], "r")

    def test_inventory_build(self):
        t = self.run_(inv=[40, 60, 90, 120, 160.0])        # ×4 vs sales +50%
        self.assertEqual(t["inv"][0], "r")

    def test_vendor_financing_and_lender_exemption(self):
        fr = [20, 30, 45, 60, 80.0]                         # 80 / trailing sales 510 = 16%, +300%
        self.assertEqual(self.run_(fr=fr)["vfin"][0], "r")
        self.assertEqual(self.run_(sector="Financials", fr=fr)["vfin"][0], "n")

    def test_cash_vs_profit(self):
        self.ocf = [3, 3, 3, 3, 3.0]
        self.tvq = tvq_from(self.rev, self.cogs, self.ni, self.ocf)
        self.assertEqual(self.run_()["cash"][0], "r")      # 0.3× of net income

    def test_profit_lags_sales(self):
        self.cogs = [80, 95, 110, 125, 145.0]               # GP 20 → 5 while sales +50%
        self.tvq = tvq_from(self.rev, self.cogs, self.ni, self.ocf)
        self.assertEqual(self.run_()["mgn"][0], "r")

    def test_missing_data_is_not_applicable(self):
        t = self.run_()
        for k in ("rec", "inv", "vfin", "pay", "gw", "obs", "alw"):
            self.assertEqual(t[k][0], "n", k)

    def test_capex_funded_by_debt(self):
        # capex 40/quarter vs operating cash 12/quarter; debt +200 over the year
        for ym in self.tvq:
            self.tvq[ym]["capex"] = 40.0
            self.tvq[ym]["debt"] = 100.0
        t0 = self.run_()                                   # no debt series aligned → cover < 1 → watch
        self.assertEqual(t0["capx"][0], "a")
        t = self.run_(debt=[100, 150, 200, 250, 300.0])
        self.assertEqual(t["capx"][0], "r")
        for ym in self.tvq:
            self.tvq[ym]["capex"] = 1.0                    # light capex: not applicable
        self.assertEqual(self.run_()["capx"][0], "n")

    def test_verdict_ladder(self):
        mk = lambda st: {k: [s, None, None, None, ""] for k, s in zip(g.TEST_IDS, st)}
        self.assertEqual(g.verdict(mk(["g"] * 12))[0], "real")
        self.assertEqual(g.verdict(mk(["a", "a"] + ["g"] * 9))[0], "watch")
        self.assertEqual(g.verdict(mk(["r", "a", "a"] + ["g"] * 8))[0], "stretched")
        self.assertEqual(g.verdict(mk(["r", "r", "r"] + ["g"] * 8))[0], "artificial")
        self.assertEqual(g.verdict(mk(["g", "g"] + ["n"] * 9))[0], "thin")

    def test_quarter_instants(self):
        p = g.quarter_instants(dt.date(2026, 11, 27))
        self.assertEqual(p[-1][0], "CY2026Q3I")
        self.assertEqual(len(p), g.N_Q)

    def test_bucket_matches_js_mask(self):
        self.assertEqual(len(g.bucket_of("DELL")), 2)
        self.assertLess(int(g.bucket_of("DELL"), 16), 64)


class AsiaTests(unittest.TestCase):
    """run_tests_tv: TradingView fin-shard rows (newest first) + the turnover scan, no SEC"""

    def rec(self, fcf, capex=None, debt=None):
        n = 8
        return {"usd": 30.0, "ql": ["Sep-26", "Jun-26", "Mar-26", "Dec-25", "Sep-25", "Jun-25", "Mar-25", "Dec-24", "Sep-24"],
                "q": {"rev": [150.0] * 4 + [100.0] * 5, "gp": [30.0] * 4 + [20.0] * 5, "ni": [10.0] * 9,
                      "fcf": fcf, "capex": capex or [1.0] * 9, "ta": [500.0] * 9, "debt": debt or [100.0] * 9}}

    def test_working_capital_build(self):
        scan = {"receivables_turnover_fq": 365 / 45, "receivables_turnover_fy": 365 / 23,   # 23 → 45 days
                "invent_turnover_current": 365 / 72, "invent_turnover_fy": 365 / 47}        # 47 → 72 days
        t, ctx, ends = g.run_tests_tv(self.rec([-8.0] * 9), scan, "Information Technology")
        self.assertEqual(t["rec"][0], "r")
        self.assertEqual(t["inv"][0], "a")
        self.assertEqual(t["cash"][0], "r")                 # operating cash −7 a quarter vs profit 10
        self.assertEqual(t["vfin"][0], "n")                 # needs the filings
        self.assertEqual(ctx["src"], "tv")
        self.assertEqual(ctx["basis"], "q")
        self.assertEqual(ends[-1], "2026-09-30")
        self.assertEqual(g.verdict(t)[0], "artificial")

    def test_clean_and_annual_fallback(self):
        t, ctx, _ = g.run_tests_tv(self.rec([11.0] * 9), {}, "Industrials")
        self.assertEqual(t["cash"][0], "g")
        r = self.rec([11.0] * 9)
        r["q"] = {"rev": [150.0, 140.0]}                    # half-year reporter: no 5 quarters → fiscal years
        r["y"] = {"rev": [600.0, 400.0], "gp": [120.0, 80.0], "ni": [40.0, 30.0], "fcf": [44.0, 30.0], "capex": [4.0, 3.0]}
        r["yl"], r["fym"] = [2025, 2024], 12
        t, ctx, ends = g.run_tests_tv(r, {}, "Industrials")
        self.assertEqual(ctx["basis"], "y")
        self.assertEqual(ends, ["2024-12-31", "2025-12-31"])
        self.assertEqual(t["cash"][0], "g")


if __name__ == "__main__":
    unittest.main()
