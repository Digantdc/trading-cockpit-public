"""M-028 inventory + G1 gate (models/M-028/code/inventory.py). Synthetic frames only: no network, no live stores."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

DASH = Path(__file__).resolve().parents[1]
CODE = DASH / "models" / "M-028" / "code"
DOCS = DASH / "models" / "M-028" / "docs"
sys.path.insert(0, str(CODE))
import inventory as I  # noqa: E402
import universe as U  # noqa: E402


def bdays(start, end):
    return pd.bdate_range(start, end)


def frame(symbol, dates, store="xasset", close=None):
    close = np.linspace(100, 200, len(dates)) if close is None else close
    return pd.DataFrame({"symbol": symbol, "date": pd.DatetimeIndex(dates), "close": close, "store": store})


class TestPureStats(unittest.TestCase):
    def test_gap_list_finds_hole(self):
        d = bdays("2020-01-01", "2020-03-31").append(bdays("2020-05-11", "2020-06-30"))
        g = I.gap_list(d, 31)
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0][0], pd.Timestamp("2020-03-31"))
        self.assertEqual(g[0][1], pd.Timestamp("2020-05-11"))
        self.assertEqual(g[0][2], 41)

    def test_contiguous_start_is_after_last_hole(self):
        d = bdays("2000-01-03", "2001-01-01").append(bdays("2001-06-01", "2026-10-16"))
        self.assertEqual(I.contiguous_start(d), pd.Timestamp("2001-06-01"))
        self.assertEqual(I.contiguous_start(bdays("2010-01-04", "2010-02-01")), pd.Timestamp("2010-01-04"))
        self.assertIsNone(I.contiguous_start([]))

    def test_target_span_overlap_and_usd(self):
        idx = bdays("2000-01-03", "2026-10-16")
        fx = bdays("2010-01-04", "2026-10-15")
        s, e, y = I.target_span(idx, fx)
        self.assertEqual((s, e), (pd.Timestamp("2010-01-04"), pd.Timestamp("2026-10-15")))
        self.assertAlmostEqual(y, 16.8, places=1)
        s, e, y = I.target_span(idx, None)            # already USD
        self.assertEqual(s, pd.Timestamp("2000-01-03"))
        self.assertEqual(I.target_span(idx, []), (None, None, 0.0))   # leg required but missing

    def test_hole_in_fx_leg_cuts_span(self):
        idx = bdays("2000-01-03", "2026-10-16")
        fx = bdays("2000-01-03", "2014-12-31").append(bdays("2015-03-02", "2026-10-16"))
        s, _, y = I.target_span(idx, fx)
        self.assertEqual(s, pd.Timestamp("2015-03-02"))
        self.assertLess(y, 15)

    def test_start_kind(self):
        self.assertEqual(I.start_kind(2600, "macro"), "cap")
        self.assertEqual(I.start_kind(9010, "xasset"), "cap")
        self.assertEqual(I.start_kind(2455, "macro"), "vendor")
        self.assertEqual(I.start_kind(9847, "xasset"), "vendor")
        self.assertEqual(I.start_kind(1900, "fx_series"), "engine_fx window")

    def test_series_stats_periodic_gap_and_stale(self):
        d = pd.date_range("2000-01-31", "2010-12-31", freq="ME")
        d = d[(d < "2005-01-01") | (d > "2005-06-30")]          # 7-month hole
        st = I.series_stats(frame("ECONOMICS:XXIRYY", d, "macro"), pd.Timestamp("2026-10-16"), periodic=True)
        self.assertEqual(st["n_gaps"], 1)
        self.assertGreater(st["max_gap"]["days"], 180)
        self.assertTrue(st["stale"])
        fresh = I.series_stats(frame("ECONOMICS:YYIRYY", pd.date_range("2000-01-31", "2026-08-31", freq="ME"), "macro"),
                               pd.Timestamp("2026-10-16"), periodic=True)
        self.assertFalse(fresh["stale"])


class TestGate(unittest.TestCase):
    def rows(self, n_short, etf_rescued=0):
        out = []
        for k in range(22):
            short = k < n_short
            out.append({"market": f"M{k}", "span_years": 10.0 if short else 20.0,
                        "etf_years": 20.0 if (short and k < etf_rescued) else 0.0})
        return out

    def test_twelve_short_stops(self):
        g = I.gate(self.rows(12))
        self.assertEqual(g["verdict"], "STOP")
        self.assertEqual(g["n_short_strict"], 12)

    def test_eleven_short_passes(self):
        self.assertEqual(I.gate(self.rows(11))["verdict"], "PASS")

    def test_etf_proxy_can_rescue(self):
        g = I.gate(self.rows(13, etf_rescued=2))
        self.assertEqual(g["verdict"], "PASS")
        self.assertEqual((g["n_short_strict"], g["n_short_with_etf_proxy"]), (13, 11))


class TestBuild(unittest.TestCase):
    def long(self):
        deep = bdays("1995-01-02", "2026-10-16")
        short = bdays("2016-05-02", "2026-10-16")
        parts = [frame("TVC:SPX", deep), frame("TVC:NI225", deep), frame("FX_IDC:USDJPY", deep),
                 frame("FTSE:UKX", short, "macro"), frame("FX_IDC:GBPUSD", deep),
                 frame("SSE:000300", bdays("2005-08-19", "2026-10-16")), frame("SSE:000001", deep),
                 frame("FX_IDC:USDCNY", deep)]
        return pd.concat(parts, ignore_index=True)

    def test_rows_spans_and_gate(self):
        inv = I.build(self.long())
        self.assertEqual(inv["as_of"], "2026-10-16")           # from the US composite, not the newest row
        rows = {r["market"]: r for r in inv["rows"]}
        self.assertEqual(len(rows), 22)
        self.assertGreater(rows["US"]["span_years"], 30)
        self.assertGreater(rows["Japan"]["span_years"], 30)
        self.assertLess(rows["UK"]["span_years"], 11)
        self.assertEqual(rows["UK"]["idx_stats"]["start_kind"], "vendor")
        self.assertEqual(rows["China"]["idx"], "SSE:000300")    # preferred candidate already >= 15 y
        self.assertEqual(inv["gate"]["verdict"], "STOP")
        md = I.render_md(inv)
        self.assertIn("| UK |", md)
        self.assertIn("STOP", md)

    def test_forecast_dated_rows_do_not_move_as_of(self):
        lg = pd.concat([self.long(), frame("ECONOMICS:NLGBP", [pd.Timestamp("2026-12-31")], "macro")])
        self.assertEqual(I.build(lg)["as_of"], "2026-10-16")


class TestLoadersAndChecks(unittest.TestCase):
    def test_load_stores_schemas(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            d = bdays("2020-01-01", "2020-03-31")
            pd.DataFrame({"symbol": "TVC:SPX", "session_date": d, "close": 1.0, "source": "tv_ws"}).to_parquet(td / "xasset_history.parquet")
            pd.DataFrame({"date": d, "symbol": "FTSE:UKX", "close": 2.0}).to_parquet(td / "macro_history.parquet")
            pd.DataFrame({"symbol": "GBP", "date": d, "value": 0.8}).to_parquet(td / "fx_series.parquet")
            ex = td / "extra.parquet"
            pd.DataFrame({"symbol": "FX_IDC:USDCAD", "date": d, "open": 1, "high": 1, "low": 1, "close": 1.3,
                          "volume": 0}).to_parquet(ex)
            lg = I.load_stores([ex], data_dir=td)
            self.assertEqual(set(lg.symbol), {"TVC:SPX", "FTSE:UKX", "FXS:GBP", "FX_IDC:USDCAD"})
            self.assertEqual(set(lg.store), {"xasset", "macro", "fx_series", "extra0:extra.parquet"})

    def test_fx_leg_check_flags_bad_day(self):
        d = bdays("2019-06-03", "2026-10-16")
        rate = pd.Series(1.1 + 0.05 * np.sin(np.arange(len(d)) / 50), index=d)
        bad = rate.copy()
        bad.iloc[400] *= 0.91                                    # one bad print, like BXY 2022-09-30
        lg = pd.concat([frame("FX_IDC:EURUSD", d, close=bad.values), frame("FXS:EUR", d, "fx_series", close=(1 / rate).values)])
        out = I.fx_leg_check(lg)
        self.assertEqual(out["FX_IDC:EURUSD"]["n_bad_days"], 1)
        self.assertTrue(out["FX_IDC:EURUSD"]["ok"])

    def test_overlap_check(self):
        d = bdays("2020-01-01", "2020-06-30")
        lg = pd.concat([frame("TVC:NI225", d, "xasset"), frame("TVC:NI225", d, "macro")])
        r = I.overlap_check(lg)["TVC:NI225"]
        self.assertEqual(r["max_rel_diff"], 0.0)


class TestUniverseAndPlan(unittest.TestCase):
    def test_22_markets_match_world_cap(self):
        self.assertEqual(len(U.MARKETS), 22)
        wc = DASH / "web" / "data" / "world_cap.json"
        if wc.exists():
            self.assertEqual(set(U.MARKET_NAMES), set(json.loads(wc.read_text())["by_exchange"]))
        for m in U.MARKETS:
            self.assertTrue(m["idx"])
            self.assertEqual(bool(m["fx"]), m["market"] != "US")
            for s, o in m["fx"]:
                self.assertIn(o, ("usd_per_ccy", "ccy_per_usd"))

    def test_pull_lists(self):
        syms = [l.strip() for p in sorted(DOCS.glob("pull_phase*.txt")) for l in p.read_text().splitlines() if l.strip()]
        self.assertEqual(len(syms), len(set(syms)))
        self.assertLessEqual(len(syms), 80)                      # one seed_xasset_history run
        self.assertTrue(all(":" in s for s in syms))
        self.assertNotIn("TVC:NO02Y", syms)                      # not served by TradingView
        add = json.loads((DOCS / "xasset_symbols_addendum.json").read_text())["symbols"]
        self.assertTrue(set(add) <= set(syms))
        self.assertTrue(all(v["faces"] == ["models"] for v in add.values()))
        self.assertFalse(any(k.startswith("ECONOMICS:") for k in add))


if __name__ == "__main__":
    unittest.main()
