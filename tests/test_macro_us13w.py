"""Locks down the macro.json contract other engines read, plus the 2026-09-25
gauges data fixes (macro-insights engagement, LANE_fix_gauges.md).

INCIDENTS ENCODED
1. engine_option_models.risk_free_rate() (engine_option_models.py:64) takes the
   risk-free rate from the macro.json row whose symbol is "US13W". The Gauges
   rework removes and renames rows (the ^NSEI duplicate went on 09-25); if
   US13W ever disappears the options engine silently prices with r = 0.
2. IBKR answers -1.0 for "no data"; ibkr_source stored it as a VIX3M/VVIX close
   (VVIX 1M change +90 pts). Only a positive print may pass.
3. Rows were dated on the host/UTC clock, so a run after 00:00 UTC put day D's
   close on D+1 and lost D. TradingView daily bars are dated on the trade date
   (epoch + 6h) and live futures/yield quotes on the CME-style trade date.

Offline: reads the checked-in feed file and pure functions only; no network,
no IBKR (index_closes is exercised with a stub ib_async module).
"""
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import engine_macro      # noqa: E402
import engine_option_models  # noqa: E402
import ibkr_source       # noqa: E402

MACRO_JSON = ROOT / "web" / "data" / "macro.json"


class TestUS13WContract(unittest.TestCase):
    def test_engine_still_defines_us13w(self):
        syms = {sym for _t, sym, *_ in engine_macro.INSTRUMENTS}
        self.assertIn("US13W", syms)

    def test_feed_has_us13w_row_with_sane_yield(self):
        rows = json.loads(MACRO_JSON.read_text())["rows"]
        us13 = [r for r in rows if r.get("symbol") == "US13W"]
        self.assertEqual(len(us13), 1, "macro.json must carry exactly one US13W row")
        self.assertTrue(0 <= float(us13[0]["last"]) < 25)

    def test_option_models_reads_us13w_not_fallback(self):
        r, src = engine_option_models.risk_free_rate()
        self.assertEqual(src, "US13W")
        self.assertGreater(r, 0)

    def test_no_duplicate_nifty_row(self):
        syms = [r["symbol"] for r in json.loads(MACRO_JSON.read_text())["rows"]]
        self.assertNotIn("NSEI", syms)
        self.assertEqual(syms.count("NIFTY"), 1)


class TestIbkrSentinel(unittest.TestCase):
    def _run(self, last, close):
        tk = types.SimpleNamespace(last=last, close=close,
                                   contract=types.SimpleNamespace(symbol="VVIX"))

        class FakeIB:
            RequestTimeout = 0
            def connect(self, *a, **k): pass
            def reqMarketDataType(self, *a): pass
            def qualifyContracts(self, *a): pass
            def reqTickers(self, *a): return [tk]
            def isConnected(self): return False

        fake = types.SimpleNamespace(IB=FakeIB, Index=lambda *a: object())
        with mock.patch.dict(sys.modules, {"ib_async": fake}):
            return ibkr_source.index_closes([("VVIX", "CBOE")])

    def test_minus_one_rejected(self):
        self.assertEqual(self._run(-1.0, -1.0), {})

    def test_falls_back_to_positive_close(self):
        self.assertEqual(self._run(-1.0, 90.57), {"VVIX": 90.57})

    def test_nan_last_uses_close(self):
        self.assertEqual(self._run(float("nan"), 18.43), {"VVIX": 18.43})


class TestSessionDating(unittest.TestCase):
    def _utc(self, s):
        return pd.Timestamp(s, tz="UTC").timestamp()

    def test_tv_bar_trade_dates(self):
        d = engine_macro.tv_session_date
        self.assertEqual(d(self._utc("2026-09-23 22:00")).date().isoformat(), "2026-09-24")  # CME
        self.assertEqual(d(self._utc("2026-09-23 23:00")).date().isoformat(), "2026-09-24")  # TVC yield
        self.assertEqual(d(self._utc("2026-09-24 13:30")).date().isoformat(), "2026-09-24")  # NY cash
        self.assertEqual(d(self._utc("2026-09-24 00:00")).date().isoformat(), "2026-09-24")  # BTC UTC

    def test_trade_day_and_settled_boundary(self):
        ny = lambda s: pd.Timestamp(s, tz="America/New_York")  # noqa: E731
        # 06:15 SGT = 18:15 ET: the new CME session is the next day's
        self.assertEqual(engine_macro.trade_day(ny("2026-09-24 18:15")).date().isoformat(), "2026-09-25")
        # Friday evening: the quote is still Friday's; Friday has settled -> Monday is live
        self.assertEqual(engine_macro.trade_day(ny("2026-09-25 18:15")).date().isoformat(), "2026-09-25")
        self.assertEqual(engine_macro.live_day("cme", ny("2026-09-25 18:15")).date().isoformat(), "2026-09-28")
        # mid-Asia (01:00 ET): the 09-24 CME session is the last settled one
        self.assertEqual(engine_macro.live_day("cme", ny("2026-09-25 01:00")).date().isoformat(), "2026-09-25")


class TestSourcesAndWindows(unittest.TestCase):
    def test_every_us_gauge_has_a_tradingview_source(self):
        # a stray comment once swallowed ^IXIC/^RUT out of TV_MAP (killed 09-25 run)
        for t, _s, _l, cls, _u in engine_macro.INSTRUMENTS:
            if t.startswith(("NSE:", "BSE:")):
                continue
            self.assertTrue(engine_macro.TV_MAP.get(t) or engine_macro.TV_LINK_EXTRA.get(t), t)
        self.assertEqual(engine_macro.TV_MAP["^DJI"], "DJ:DJI")
        self.assertEqual(engine_macro.TV_LINK_EXTRA["^VIX3M"], "CBOE:VIX3M")
        self.assertEqual(engine_macro.SETTLED_ONLY["BTC-USD"][0], "INDEX:BTCUSD")

    def test_btc_windows_are_calendar_days(self):
        idx = pd.date_range("2026-01-01", periods=120, freq="D")
        s = pd.Series(range(100, 220), index=idx, dtype=float)
        r = engine_macro.stats_row(s, "BTC", "Bitcoin", "Crypto", "%", every_day=True)
        self.assertAlmostEqual(r["chg1d"], round((219 / 218 - 1) * 100, 2))
        self.assertAlmostEqual(r["chg5d"], round((219 / 212 - 1) * 100, 2))   # 7 days
        self.assertAlmostEqual(r["chg1m"], round((219 / 189 - 1) * 100, 2))   # 30 days

    def test_settled_cash_row_takes_the_bar_not_the_overnight_quote(self):
        """Outside NY hours the cash session has settled: its TV bar overwrites the
        scanner stamp (CBOE:VIX's 05:00 ET quote is the next session's overnight
        print) and a bar dated after it is ignored."""
        d0, d1, d2 = pd.Timestamp("2026-09-23"), pd.Timestamp("2026-09-24"), pd.Timestamp("2026-09-25")
        base = pd.date_range("2026-08-01", "2026-09-22", freq="B")
        close = pd.DataFrame({"^VIX": 15.0}, index=base)
        close.loc[d0, "^VIX"] = 15.18
        close.loc[d1, "^VIX"] = 15.38           # overnight quote stamped on the settled day
        bars = pd.DataFrame({"symbol": "CBOE:VIX", "date": [d0, d1, d2],
                             "close": [15.18, 15.67, 15.34]})
        with mock.patch.object(engine_macro, "pull_bars", return_value=bars), \
                mock.patch.object(engine_macro, "TV_BARS", 30):
            out, _ = engine_macro.tv_bar_layer(close.copy(), d2, {"^VIX": d2}, {"^VIX": d1})
        self.assertEqual(float(out.at[d1, "^VIX"]), 15.67)
        self.assertTrue(d2 not in out.index or pd.isna(out.at[d2, "^VIX"]))


if __name__ == "__main__":
    unittest.main()
