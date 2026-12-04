"""Locks down fetch_commodities' contract logic (GAP_ANALYSIS R5, AUDIT_commodities
D1-D7). Offline: no scanner, no websocket, no parquet.

  * parse_expiry: the scanner's `expiration` is YYYYMMDD, not epoch seconds.
  * complete_bars: the in-progress Globex bar (NG -3.91% at 18:36 ET) is dropped;
    bar date = UTC open + 6h.
  * pick_legs: one front (max OI), OI floor on later legs, 12-month leg for
    seasonal roots.
  * spread: day-count annualisation, +/-50 cap, short_gap flag, flat band.
  * roll_free_changes: never a % change of the back-adjusted level; the roll
    day uses the new contract's prior close.
"""
import datetime as dt
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import fetch_commodities as F  # noqa: E402


def leg(name, ym, oi, expiry=None):
    return {"name": name, "ym": ym, "open_interest": oi, "expiry": expiry}


class Expiry(unittest.TestCase):
    def test_yyyymmdd(self):
        self.assertEqual(F.parse_expiry(20260928), dt.date(2026, 9, 28))
        self.assertEqual(F.parse_expiry("20261229"), dt.date(2026, 12, 29))

    def test_garbage(self):
        self.assertIsNone(F.parse_expiry(None))
        self.assertIsNone(F.parse_expiry(1789))


class SettledBars(unittest.TestCase):
    def _pulled(self):
        # CME bars open 18:00 ET the evening before = 22:00 UTC (EDT)
        ts = [dt.datetime(2026, 9, 22, 22, tzinfo=dt.timezone.utc),   # session 09-23
              dt.datetime(2026, 9, 23, 22, tzinfo=dt.timezone.utc),   # session 09-24
              dt.datetime(2026, 9, 24, 22, tzinfo=dt.timezone.utc)]   # session 09-25 (live)
        bars = {int(t.timestamp()): [int(t.timestamp()), 1, 1, 1, c, 1]
                for t, c in zip(ts, [3.023, 3.297, 3.168])}
        return {"bars": F._bars_frame(bars),
                "info": {"session": "1800-1700", "timezone": "America/New_York"}}

    def test_bar_dates(self):
        idx = [d.date() for d in self._pulled()["bars"].index]
        self.assertEqual(idx, [dt.date(2026, 9, 23), dt.date(2026, 9, 24), dt.date(2026, 9, 25)])

    def test_next_session_print_dropped(self):
        now = dt.datetime(2026, 9, 24, 22, 36, tzinfo=dt.timezone.utc)   # 18:36 ET
        s, had_live = F.complete_bars(self._pulled(), now)
        self.assertTrue(had_live)
        self.assertEqual(s.index[-1].date(), dt.date(2026, 9, 24))
        self.assertAlmostEqual(float(s["close"].iloc[-1]), 3.297)
        self.assertAlmostEqual(100 * (3.297 / 3.023 - 1), 9.06, places=2)

    def test_before_session_end_keeps_prior(self):
        now = dt.datetime(2026, 9, 24, 20, 0, tzinfo=dt.timezone.utc)    # 16:00 ET
        s, _ = F.complete_bars(self._pulled(), now)
        self.assertEqual(s.index[-1].date(), dt.date(2026, 9, 23))


class Legs(unittest.TestCase):
    def test_oi_floor_skips_serial_month(self):
        dated = [leg("GCZ2026", (2026, 12), 320000), leg("GCF2027", (2027, 1), 576),
                 leg("GCG2027", (2027, 2), 60000), leg("GCJ2027", (2027, 4), 15000)]
        front, nexts, cmp_leg, kind = F.pick_legs("GC", dated)
        self.assertEqual(front["name"], "GCZ2026")
        self.assertEqual([r["name"] for r in nexts], ["GCG2027", "GCJ2027"])
        self.assertEqual(cmp_leg["name"], "GCG2027")
        self.assertEqual(kind, "front-next")

    def test_front_is_max_oi_not_expiring(self):
        dated = [leg("NGV2026", (2026, 10), 24000), leg("NGX2026", (2026, 11), 451000),
                 leg("NGZ2026", (2026, 12), 150000), leg("NGX2027", (2027, 11), 20000)]
        front, _, cmp_leg, kind = F.pick_legs("NG", dated)
        self.assertEqual(front["name"], "NGX2026")
        self.assertEqual(cmp_leg["name"], "NGX2027")
        self.assertEqual(kind, "12-month")


class Spread(unittest.TestCase):
    def test_seasonal_12m(self):
        f = leg("NGX2026", (2026, 11), 1, dt.date(2026, 10, 28))
        c = leg("NGX2027", (2027, 11), 1, dt.date(2027, 10, 27))
        sp = F.spread(3.37, f, 3.579, c)
        self.assertEqual(sp["state"], "contango")
        self.assertAlmostEqual(sp["basis_pct"], 6.202, places=2)
        self.assertAlmostEqual(sp["roll_yield_annualized_pct"], -5.86, places=1)
        self.assertIsNone(sp["roll_flag"])

    def test_cap_and_short_gap(self):
        f = leg("NGX2026", (2026, 11), 1, dt.date(2026, 10, 28))
        c = leg("NGZ2026", (2026, 12), 1, dt.date(2026, 11, 24))
        sp = F.spread(3.37, f, 3.70, c)           # winter premium, one month
        self.assertEqual(sp["roll_flag"], "capped")
        self.assertEqual(sp["roll_yield_annualized_pct"], -50.0)
        self.assertLess(sp["roll_yield_raw_pct"], -100)
        c2 = leg("CLZ2026", (2026, 12), 1, dt.date(2026, 11, 19))
        f2 = leg("CLX2026", (2026, 11), 1, dt.date(2026, 10, 20))
        sp2 = F.spread(94.61, f2, 90.90, c2)
        self.assertEqual(sp2["roll_flag"], "short_gap")
        self.assertEqual(sp2["state"], "backwardation")

    def test_flat(self):
        f = leg("ZCZ2026", (2026, 12), 1, dt.date(2026, 12, 14))
        c = leg("ZCZ2027", (2027, 12), 1, dt.date(2027, 12, 14))
        self.assertEqual(F.spread(527.5, f, 527.25, c)["state"], "flat")


class RollFree(unittest.TestCase):
    def test_backadjusted_negative_level_and_roll_day(self):
        idx = pd.to_datetime(["2026-09-17", "2026-09-22", "2026-09-23", "2026-09-24"])
        # contract A 100 -> 101, roll on 09-23 into B (A 102 / B 90 on 09-22 basis),
        # B 90 -> 91.8 (+2%) -> 93.636 (+2%).  Additive back-adjustment offset -12
        # makes the old adjusted levels tiny/negative-prone; % of them is meaningless.
        un = pd.DataFrame({"close": [100.0, 102.0, 91.8, 93.636]}, index=idx)
        adj = pd.DataFrame({"close": [88.0, 90.0, 91.8, 93.636]}, index=idx)
        out, note = F.roll_free_changes(adj, un, idx[-1])
        self.assertAlmostEqual(out["chg_1d"], 2.0, places=2)
        # 09-17 -> 09-24: A +2% then B +2% +2%
        self.assertAlmostEqual(out["chg_1w"], round(100 * (1.02 ** 3 - 1), 2), places=2)
        self.assertIsNone(note)

    def test_requires_end_session(self):
        idx = pd.to_datetime(["2026-09-22", "2026-09-23"])
        df = pd.DataFrame({"close": [1.0, 1.1]}, index=idx)
        out, _ = F.roll_free_changes(df, df, pd.Timestamp("2026-09-24"))
        self.assertIsNone(out)


if __name__ == "__main__":
    unittest.main()
