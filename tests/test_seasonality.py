"""tests/test_seasonality.py -- Macro > Seasonality data (lane season-data, 2026-10-23).

Locks down the definitions in pipeline/seasonality_stats.py on tiny hand-built series (the
browser reimplements them, so they are the contract), the build's pure helpers (store
upsert, bar finality, FX splice + as-of translation, packs, JSON contract), and real-data
anchors from data/seasonality_history.parquet: S&P 500 monthly returns of Oct-1987,
Oct-2008, Mar/Apr/Nov-2020, and a close-for-close cross-check against
data/xasset_history.parquet. Real-data tests skip when the store is not seeded. No network.

    python3 -m pytest -q tests/test_seasonality.py
    python3 -m unittest tests.test_seasonality -v
"""
import datetime as dt
import json
import math
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import build_seasonality as B  # noqa: E402
import seasonality_stats as SS  # noqa: E402

STORE = ROOT / "data" / "seasonality_history.parquet"
XASSET = ROOT / "data" / "xasset_history.parquet"
INDEX = ROOT / "web" / "data" / "seasonality" / "index.json"


def bdays(start, end):
    return pd.bdate_range(start, end).values.astype("datetime64[D]")


def closes_from_returns(r, c0=1000.0):
    """Closes whose session returns are exactly r[1:] (r[0] ignored)."""
    c = [c0]
    for x in r[1:]:
        c.append(c[-1] * (1.0 + x))
    return np.array(c)


def idx_of(dates, s):
    return int(np.nonzero(SS.as_dates(dates) == np.datetime64(s))[0][0])


class DailyStartTests(unittest.TestCase):
    def test_monthly_era_then_daily(self):
        monthly = pd.date_range("1930-01-31", "1959-12-31", freq="ME").values.astype("datetime64[D]")
        daily = bdays("1960-01-04", "2025-12-31")
        d = np.r_[monthly, daily]
        self.assertEqual(SS.first_daily_year(d, 2025), 1960)
        self.assertEqual(SS.start_year(d, 2025), 1960)

    def test_cap_at_1950(self):
        d = bdays("1940-01-02", "2025-12-31")
        self.assertEqual(SS.first_daily_year(d, 2025), 1940)
        self.assertEqual(SS.start_year(d, 2025), 1950)

    def test_short_year_restarts_the_clock(self):
        d = bdays("1990-01-02", "2025-12-31")
        thin = (d >= np.datetime64("2005-01-01")) & (d <= np.datetime64("2005-12-31"))
        keep = ~thin | (np.arange(len(d)) % 3 != 0)       # 2005 keeps ~2/3 of 260 -> ~173
        d = d[keep]
        self.assertEqual(SS.first_daily_year(d, 2025), 2006)
        self.assertEqual(SS.first_daily_year(d, 2025, min_sessions=150), 1990)

    def test_partial_first_year_is_kept_when_it_has_200(self):
        d = bdays("1971-02-05", "2025-12-31")              # Nasdaq-style launch on 5 Feb
        self.assertEqual(SS.start_year(d, 2025), 1971)

    def test_last_full_year_short_means_none(self):
        d = bdays("2000-01-03", "2025-06-30")
        self.assertIsNone(SS.first_daily_year(d, 2025))


class MonthlyTests(unittest.TestCase):
    def setUp(self):
        self.d = bdays("2019-12-02", "2020-03-10")
        self.c = 100.0 + np.arange(len(self.d), dtype=float)   # strictly rising

    def last_close(self, y, k):
        sel = [i for i, x in enumerate(self.d) if str(x).startswith(f"{y:04d}-{k:02d}")]
        return self.c[sel[-1]]

    def test_month_end_over_month_end(self):
        m = SS.monthly_returns(self.d, self.c, 2019, 2020, cur_month=3)
        self.assertEqual(len(m), 2)
        self.assertTrue(all(v is None for v in m[0][:11]))     # 2019: only Dec has data, no Nov close
        self.assertIsNone(m[0][11])                             # Dec 2019 needs Nov 2019 -> None
        jan = (self.last_close(2020, 1) / self.last_close(2019, 12) - 1) * 100
        feb = (self.last_close(2020, 2) / self.last_close(2020, 1) - 1) * 100
        self.assertAlmostEqual(m[1][0], jan, places=10)
        self.assertAlmostEqual(m[1][1], feb, places=10)

    def test_current_month_is_month_to_date_and_future_is_none(self):
        m = SS.monthly_returns(self.d, self.c, 2019, 2020, cur_month=3)
        mtd = (self.c[-1] / self.last_close(2020, 2) - 1) * 100
        self.assertAlmostEqual(m[1][2], mtd, places=10)
        self.assertTrue(all(v is None for v in m[1][3:]))

    def test_month_without_sessions_breaks_both_months(self):
        keep = ~((self.d >= np.datetime64("2020-01-01")) & (self.d <= np.datetime64("2020-01-31")))
        m = SS.monthly_returns(self.d[keep], self.c[keep], 2020, 2020, cur_month=3)
        self.assertIsNone(m[0][0])     # January has no session
        self.assertIsNone(m[0][1])     # February has no previous month-end close

    def test_vol_needs_ten_returns_and_annualises(self):
        d = bdays("2021-01-01", "2021-03-31")
        r = np.array([0.0] + [0.01 if i % 2 else -0.01 for i in range(1, len(d))])
        c = closes_from_returns(r)
        v = SS.monthly_vol(d, c, 2021, 2021, cur_month=3)[0]
        jan = r[1:np.sum(d < np.datetime64("2021-02-01"))]
        self.assertAlmostEqual(v[0], float(np.std(jan, ddof=1) * math.sqrt(252) * 100), places=9)
        short = d[(d < np.datetime64("2021-02-01")) | (d >= np.datetime64("2021-02-20"))]
        v2 = SS.monthly_vol(short, closes_from_returns(r[:len(short)]), 2021, 2021, cur_month=3)[0]
        self.assertIsNone(v2[1])       # Feb keeps only 5 sessions -> None
        self.assertIsNone(v[3])        # April is after cur_month


class DrawdownTests(unittest.TestCase):
    def test_prior_year_end_is_the_first_peak(self):
        d = SS.as_dates(["2020-12-31", "2021-01-04", "2021-01-05", "2021-01-06", "2021-01-07"])
        c = np.array([130.0, 110.0, 99.0, 120.0, 108.0])
        ydd = SS.year_drawdowns(d, c, 2020, 2021)
        self.assertAlmostEqual(ydd[0], 0.0)                          # one session in 2020
        self.assertAlmostEqual(ydd[1], (99.0 / 130.0 - 1) * 100)      # peak is last year's close

    def test_first_year_has_no_prior_close(self):
        d = SS.as_dates(["2021-01-04", "2021-01-05", "2021-01-06", "2021-01-07"])
        c = np.array([110.0, 99.0, 120.0, 108.0])
        self.assertAlmostEqual(SS.year_drawdowns(d, c, 2021, 2021)[0], -10.0)

    def test_never_positive_and_none_without_sessions(self):
        d = SS.as_dates(["2021-01-04", "2021-01-05", "2023-01-03"])
        out = SS.year_drawdowns(d, np.array([1.0, 2.0, 3.0]), 2021, 2023)
        self.assertEqual(out[0], 0.0)
        self.assertIsNone(out[1])


class ForwardTests(unittest.TestCase):
    def setUp(self):
        self.d = bdays("2020-01-01", "2023-06-30")
        self.c = np.exp(np.linspace(0, 1, len(self.d))) * 100

    def test_anchor_on_a_weekend_uses_the_session_before(self):
        rows = SS.forward_returns(self.d, self.c, (10, 22), 2020, 2022)
        s = idx_of(self.d, "2022-10-21")                   # 22 Oct 2022 is a Saturday
        self.assertAlmostEqual(rows[2][0], (self.c[s + 5] / self.c[s] - 1) * 100)
        self.assertAlmostEqual(rows[2][1], (self.c[s + 21] / self.c[s] - 1) * 100)
        ye = idx_of(self.d, "2022-12-30")
        self.assertAlmostEqual(rows[2][3], (self.c[ye] / self.c[s] - 1) * 100)
        self.assertIsNone(rows[2][5])                     # 12m runs past the data

    def test_horizon_order_matches_the_contract(self):
        self.assertEqual([h["k"] for h in SS.HORIZONS], ["1w", "1m", "3m", "ye", "6m", "12m"])
        self.assertEqual([h["td"] for h in SS.HORIZONS], [5, 21, 63, None, 126, 252])

    def test_feb_29_anchor_in_a_common_year(self):
        rows = SS.forward_returns(self.d, self.c, (2, 29), 2021, 2021)
        s = idx_of(self.d, "2021-02-26")                   # 28 Feb 2021 is a Sunday
        self.assertAlmostEqual(rows[0][0], (self.c[s + 5] / self.c[s] - 1) * 100)

    def test_anchor_before_the_series_is_none(self):
        rows = SS.forward_returns(self.d[1:], self.c[1:], (1, 1), 2020, 2020)   # series starts 2 Jan
        self.assertEqual(rows[0], [None] * 6)


class FinerTimingTests(unittest.TestCase):
    def test_turn_of_month(self):
        d = bdays("2021-01-01", "2022-01-31")
        tom = SS.tom_flags(d)
        r = np.where(tom, 0.01, 0.0)
        r[0] = 0.0
        c = closes_from_returns(r)
        out = SS.tom_by_year(d, c, 2021, 2021)
        self.assertAlmostEqual(out[0], 1.0, places=9)       # +1% on TOM days, 0 elsewhere
        # the flags themselves: Jan 29 (last of Jan) and Feb 1-3 (first three of Feb)
        for s in ("2021-01-29", "2021-02-01", "2021-02-02", "2021-02-03"):
            self.assertTrue(tom[idx_of(d, s)], s)
        self.assertFalse(tom[idx_of(d, "2021-02-04")])

    def test_santa_and_first_five(self):
        d = bdays("2020-12-01", "2021-12-31")
        d = np.r_[d, bdays("2022-01-03", "2022-01-07")]
        c = np.arange(len(d), dtype=float) + 100.0
        santa = SS.santa_by_year(d, c, 2020, 2021)
        dec20 = [i for i, x in enumerate(d) if str(x).startswith("2020-12")]
        jan21 = [i for i, x in enumerate(d) if str(x).startswith("2021-01")]
        self.assertAlmostEqual(santa[0], (c[jan21[1]] / c[dec20[-5] - 1] - 1) * 100)
        f5, f5r = SS.first_five_by_year(d, c, 2020, 2021)
        self.assertIsNone(f5[0])                              # no Dec 2019
        self.assertAlmostEqual(f5[1], (c[jan21[4]] / c[dec20[-1]] - 1) * 100)
        dec21 = [i for i, x in enumerate(d) if str(x).startswith("2021-12")]
        self.assertAlmostEqual(f5r[1], (c[dec21[-1]] / c[jan21[4]] - 1) * 100)

    def test_monday(self):
        d = bdays("2021-01-04", "2021-12-31")
        wd = (d.astype(np.int64) + 3) % 7
        r = np.where(wd == 0, 0.005, 0.0)
        r[0] = 0.0
        out = SS.monday_by_year(d, closes_from_returns(r), 2021, 2021)
        self.assertAlmostEqual(out[0], 0.5, places=9)

    def test_pre_holiday(self):
        d = bdays("2021-01-04", "2021-12-31")
        holidays = [np.datetime64("2021-07-05"), np.datetime64("2021-11-25"), np.datetime64("2021-03-10")]
        d = d[~np.isin(d, holidays)]
        ph, defined = SS.preholiday_flags(d)
        flagged = {str(x) for x in d[ph]}
        self.assertEqual(flagged, {"2021-07-02", "2021-11-24", "2021-03-09"})
        self.assertFalse(defined[-1])
        r = np.where(ph, 0.01, 0.0)
        r[0] = 0.0
        out = SS.preholiday_by_year(d, closes_from_returns(r), 2021, 2021)
        self.assertAlmostEqual(out[0], 1.0, places=9)


class StatsTests(unittest.TestCase):
    def test_describe_small_sample(self):
        mean, med, hit, n, t, p = SS.describe([1.0, 2.0, 3.0, 4.0, None])
        self.assertEqual((mean, med, hit, n), (2.5, 2.5, 100.0, 4))
        sd = math.sqrt(((1.5 ** 2) * 2 + (0.5 ** 2) * 2) / 3)
        self.assertAlmostEqual(t, 2.5 / (sd / 2), places=12)
        self.assertAlmostEqual(p, 0.0304662917, places=9)    # 2 * scipy.stats.t.sf(3.8730, 3)

    def test_describe_edges(self):
        self.assertEqual(SS.describe([]), [None, None, None, 0, None, None])
        mean, med, hit, n, t, p = SS.describe([2.0, 2.0])
        self.assertIsNone(t)                                  # zero dispersion
        self.assertEqual(SS.describe([-1.0])[2], 0.0)

    def test_t_p_value_matches_scipy(self):
        try:
            from scipy import stats
        except ImportError:
            self.skipTest("scipy not installed")
        for t, df in ((0.0, 5), (0.5, 3), (1.96, 29), (-2.7, 12), (4.2, 60), (12.0, 7), (0.01, 1)):
            self.assertAlmostEqual(SS.t_two_sided_p(t, df), 2 * stats.t.sf(abs(t), df), places=10)

    def test_month_excess_halves_and_winter_summer(self):
        rows = [[1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2],
                [12, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
                [None, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]]
        ex = SS.month_excess(rows, 2000, [2000, 2001, 2002])
        self.assertEqual(len(ex[1]), 2)                       # 2002 is incomplete
        self.assertAlmostEqual(ex[1][1], 12.0)
        self.assertAlmostEqual(ex[2][1], -12.0 / 11)
        hh = SS.halves_diff(rows, 2000, [2000, 2001, 2002])
        self.assertAlmostEqual(hh[0], (1.01 ** 6 - 1) * 100 - (1.02 ** 6 - 1) * 100)
        self.assertAlmostEqual(hh[1], 12.0)
        ws = SS.winter_summer_diff(rows, 2000, [2000, 2001])
        self.assertEqual(len(ws), 1)                           # 2000 has no Nov/Dec 1999
        self.assertAlmostEqual(ws[0], (1.02 * 1.02 * 1.12 - 1) * 100 - 0.0)

    def test_ref_block_shapes(self):
        rows = [[float(k - 6) for k in range(1, 13)] for _ in range(5)]
        ref = SS.ref_block(rows, 2020, [2020, 2024])
        self.assertEqual(len(ref["month"]), 12)
        self.assertEqual(len(ref["month"][0]), 5)
        self.assertEqual(len(ref["mex"][0]), 6)
        self.assertEqual(len(ref["h1h2"]), 6)
        self.assertEqual(ref["month"][0][3], 5)


class FillerAndPackTests(unittest.TestCase):
    def test_flat_fillers_dropped_only_at_high_levels(self):
        d = bdays("2021-01-04", "2021-01-13")
        c = np.array([1000.0, 1000.0, 1010.0, 1010.0, 1010.0, 1020.0, 30.0, 30.0])
        dd, cc, n = SS.drop_flat_fillers(d, c)
        self.assertEqual(n, 3)
        self.assertEqual(cc.tolist(), [1000.0, 1010.0, 1020.0, 30.0, 30.0])
        self.assertEqual(str(dd[1]), "2021-01-06")

    def test_monthly_returns_unchanged_by_filler_removal(self):
        d = bdays("2021-01-01", "2021-06-30")
        rng = np.random.default_rng(7)
        c = 5000 * np.cumprod(1 + rng.normal(0, 0.01, len(d)))
        c[20] = c[19]                                         # a filler at a month end
        c[21] = c[20]
        dd, cc, _ = SS.drop_flat_fillers(d, c)
        self.assertEqual(SS.monthly_returns(d, c, 2021, 2021, 6), SS.monthly_returns(dd, cc, 2021, 2021, 6))

    def test_pack_scale_and_round_trip(self):
        c = np.array([16.66, 17.1, 2000.5])
        s = SS.pack_scale(c)
        self.assertEqual(s, 1000)
        self.assertEqual(SS.pack_scale([50000.0]), 1)
        q = SS.quantize(c, s)
        enc = SS.delta_encode(q)
        self.assertEqual(enc[0], 16660)
        self.assertTrue(np.array_equal(SS.delta_decode(enc, s), q / s))
        self.assertLess(np.max(np.abs(SS.delta_decode(enc, s) / c - 1)), 1e-4)
        d = SS.as_dates(["2020-01-02", "2020-01-03", "2020-01-06"])
        gaps = SS.day_gaps(d)
        self.assertEqual(gaps, [0, 1, 3])
        self.assertTrue(np.array_equal(SS.gaps_to_dates("2020-01-02", gaps), d))


class UsdTests(unittest.TestCase):
    def test_legacy_splice_at_fixed_rate(self):
        fd = SS.as_dates(["1998-12-30", "1998-12-31", "1999-01-04", "1999-01-05"])
        fc = np.array([1.10, 1.11, 1.18, 1.17])
        ld = SS.as_dates(["1998-12-30", "1998-12-31", "1999-01-04"])
        lc = np.array([1.70, 1.68, 1.66])
        d, c = SS.splice_legacy(fd, fc, ld, lc, 1.95583)
        self.assertEqual([str(x) for x in d], ["1998-12-30", "1998-12-31", "1999-01-04", "1999-01-05"])
        self.assertAlmostEqual(c[0], 1.95583 / 1.70)
        self.assertAlmostEqual(c[1], 1.95583 / 1.68)
        self.assertEqual(c[2:].tolist(), [1.18, 1.17])

    def test_as_of_translation_inverse_and_direct(self):
        d = SS.as_dates(["2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07"])
        c = np.array([100.0, 101.0, 102.0, 103.0])
        fd = SS.as_dates(["2020-01-01", "2020-01-03", "2020-01-07"])
        fc = np.array([2.0, 4.0, 5.0])
        iu, usd, stale = SS.usd_closes(d, c, fd, fc, inv=True)
        self.assertEqual(iu, 0)
        self.assertEqual(usd.tolist(), [50.0, 101.0 / 4, 102.0 / 4, 103.0 / 5])
        self.assertEqual(stale.tolist(), [1, 0, 3, 0])
        iu, usd, _ = SS.usd_closes(d, c, fd, fc, inv=False, fx_start="2020-01-03")
        self.assertEqual(iu, 1)                               # FX before fx_start is ignored
        self.assertEqual(usd.tolist(), [404.0, 408.0, 515.0])
        iu, usd, _ = SS.usd_closes(d, c, SS.as_dates(["2021-01-01"]), [1.0], inv=True)
        self.assertIsNone(iu)


class StoreTests(unittest.TestCase):
    def test_upsert_replaces_the_fresh_window_only(self):
        st = pd.DataFrame({"symbol": ["A"] * 5 + ["B"],
                           "date": pd.to_datetime(["2021-01-04", "2021-01-05", "2021-01-06", "2021-01-07",
                                                   "2021-01-08", "2021-01-04"]),
                           "close": [1.0, 2.0, 3.0, 4.0, 5.0, 9.0]})
        fr = pd.DataFrame({"symbol": ["A"] * 3,
                           "date": pd.to_datetime(["2021-01-06", "2021-01-08", "2021-01-11"]),
                           "close": [3.5, 5.0, 6.0]})
        out, notes = B.upsert(st, fr)
        a = out[out.symbol == "A"]
        self.assertEqual([str(x.date()) for x in a.date],
                         ["2021-01-04", "2021-01-05", "2021-01-06", "2021-01-08", "2021-01-11"])
        self.assertEqual(a.close.tolist(), [1.0, 2.0, 3.5, 5.0, 6.0])
        self.assertEqual(out[out.symbol == "B"].close.tolist(), [9.0])
        self.assertTrue(any("no longer served" in n for n in notes))
        self.assertTrue(any("revised" in n for n in notes))

    def test_bar_finality(self):
        def ts(s):
            return dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp()
        bars = {ts("2026-10-21T13:30"): [ts("2026-10-21T13:30"), 1, 1, 1, 100.0, 0],
                ts("2026-10-22T13:30"): [ts("2026-10-22T13:30"), 1, 1, 1, 101.0, 0]}
        mid = dt.datetime(2026, 10, 22, 18, 0, tzinfo=dt.timezone.utc)      # 14:00 New York
        late = dt.datetime(2026, 10, 22, 21, 0, tzinfo=dt.timezone.utc)     # 17:00 New York
        f = pd.Timestamp("2026-10-22 18:00")
        rows = B.rows_from_bars("TVC:SPX", bars, "index", "America/New_York", f, now=mid)
        self.assertEqual([str(x.date()) for x in rows.date], ["2026-10-21"])
        rows = B.rows_from_bars("TVC:SPX", bars, "index", "America/New_York", f, now=late)
        self.assertEqual([str(x.date()) for x in rows.date], ["2026-10-21", "2026-10-22"])
        fx = {ts("2026-10-21T21:00"): [ts("2026-10-21T21:00"), 1, 1, 1, 88.0, 0]}   # session 10-22
        self.assertEqual(len(B.rows_from_bars("FX_IDC:USDINR", fx, "fx", None, pd.Timestamp("2026-10-22 12:00"))), 0)
        r = B.rows_from_bars("FX_IDC:USDINR", fx, "fx", None, pd.Timestamp("2026-10-22 21:30"))
        self.assertEqual([str(x.date()) for x in r.date], ["2026-10-22"])

    def test_compact_json(self):
        self.assertEqual(B.dumps({"a": [1.0, -0.0, 2.5, None]}), '{"a":[1,0,2.5,null]}')
        self.assertEqual(B._r(-0.0001, 2), 0.0)
        self.assertIsNone(B._r(float("nan"), 2))


@unittest.skipUnless(STORE.exists(), "data/seasonality_history.parquet not seeded")
class RealDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = pd.read_parquet(STORE)

    def series(self, sym):
        g = self.store[self.store.symbol == sym].sort_values("date")
        return g.date.values.astype("datetime64[D]"), g.close.values.astype(float)

    def test_sp500_monthly_anchors(self):
        d, c = self.series("TVC:SPX")
        d, c, _ = SS.drop_flat_fillers(d, c)
        keep = d >= np.datetime64("1950-01-01")
        m = SS.monthly_returns(d[keep], c[keep], 1950, 2025)
        for (y, k), want in {(1987, 10): -21.8, (2008, 10): -16.9, (2020, 3): -12.5,
                             (2020, 4): 12.7, (2020, 11): 10.8}.items():
            self.assertAlmostEqual(m[y - 1950][k - 1], want, delta=0.15, msg=f"{y}-{k:02d}")

    def test_store_has_no_duplicates_or_bad_closes(self):
        self.assertFalse(self.store.duplicated(["symbol", "date"]).any())
        self.assertTrue((self.store.close > 0).all())

    @unittest.skipUnless(XASSET.exists(), "data/xasset_history.parquet missing")
    def test_closes_match_xasset_history(self):
        syms = list(self.store.symbol.unique())
        x = pd.read_parquet(XASSET, columns=["symbol", "session_date", "close", "final"],
                            filters=[("symbol", "in", syms)])
        x = x[x.final.astype(bool)].rename(columns={"session_date": "date"})
        j = self.store.merge(x[["symbol", "date", "close"]], on=["symbol", "date"], suffixes=("", "_x"))
        self.assertGreater(j.symbol.nunique(), 5)
        rel = (j.close / j.close_x - 1).abs()
        worst = j.loc[rel.idxmax()]
        self.assertLessEqual(rel.max(), 1e-4, f"{worst.symbol} {worst.date.date()}")


@unittest.skipUnless(INDEX.exists(), "web/data/seasonality/index.json not built")
class OutputContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.obj = json.loads(INDEX.read_text())

    def test_contract(self):
        self.assertEqual(B.validate_index(self.obj), [])
        self.assertEqual(self.obj["schema"], 1)
        self.assertEqual(self.obj["horizons"], SS.HORIZONS)
        self.assertEqual(self.obj["ref"]["window"], [self.obj["cur_year"] - 30, self.obj["last_full_year"]])
        for e in self.obj["indexes"]:
            self.assertIn(e["region"], ("Americas", "Europe", "Asia-Pacific"))
            self.assertIn(e["ret"], ("price", "total"))
            self.assertGreaterEqual(self.obj["last_full_year"] - e["y0"] + 1, SS.MIN_FULL_YEARS)
            self.assertEqual(e["mu"] is None, e["ccy"] == "USD", e["id"])

    def test_sizes(self):
        self.assertLessEqual(INDEX.stat().st_size, B.INDEX_TARGET_KB * 1024)
        for e in self.obj["indexes"]:
            self.assertLessEqual((INDEX.parent / e["pack"]).stat().st_size, B.PACK_TARGET_KB * 1024, e["id"])

    def test_packs_reproduce_the_published_numbers(self):
        """The browser recomputes from the packs: Python on the decoded pack must give the
        published arrays exactly (after the contract's rounding)."""
        cy, lfy = self.obj["cur_year"], self.obj["last_full_year"]
        cm = int(self.obj["as_of"][5:7])
        for e in self.obj["indexes"]:
            if e["id"] not in ("spx", "nifty", "dax", "kospi"):
                continue
            p = json.loads((INDEX.parent / e["pack"]).read_text())
            d = SS.gaps_to_dates(p["t0"], p["dt"])
            c = SS.delta_decode(p["c"], p["s"])
            self.assertEqual(str(d[0]), e["daily_start"])
            self.assertEqual(str(d[-1]), e["last"])
            self.assertEqual(B._rows(SS.monthly_returns(d, c, e["y0"], cy, cm), 2), e["m"], e["id"])
            self.assertEqual(B._vals(SS.year_drawdowns(d, c, e["y0"], cy), 2), e["ydd"], e["id"])
            self.assertEqual(B._vals(SS.tom_by_year(d, c, e["y0"], lfy, False), 3), e["tom"], e["id"])
            fwd = SS.forward_returns(d, c, tuple(int(x) for x in e["anchor"].split("-")), e["y0"], lfy)
            self.assertEqual(B._rows(fwd, 2), e["fwd"], e["id"])
            if p["cu"] is not None:
                du = d[p["iu"]:]
                cu = SS.delta_decode(p["cu"], p["su"])
                self.assertEqual(str(du[0]), e["usd_start"])
                self.assertEqual(B._rows(SS.monthly_returns(du, cu, e["y0"], cy, cm), 2), e["mu"], e["id"])
            ref = {k: ([B._ref_round(x) for x in v] if k in ("month", "mex") else B._ref_round(v))
                   for k, v in SS.ref_block(e["m"], e["y0"], self.obj["ref"]["window"]).items()}
            self.assertEqual(ref, self.obj["ref"]["by"][e["id"]], e["id"])


if __name__ == "__main__":
    unittest.main()
