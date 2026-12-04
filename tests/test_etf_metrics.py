"""Locks down pipeline/etf_metrics.py -- the ETFs tab's returns / risk / trend engine (2026-11-03).

REAL FUNCTIONS UNDER TEST: anchor_date, anchor_row, window_anchor, month_complete, month_end_rows,
ffill2d, max_drawdown, ann_geo, capture_ratios, rsi_last, load_divs, fix_exdiv_lag, guard_dq and
compute() end to end. NOT run() / validate() / underlying_metrics() (file I/O, scanner calls, and the
underlying section the main session owns). Every frame is built in memory: no network, no reads of
data/etf/*; the only file read is a temp scan.json written by the load_divs test.

Hand computation ------------------------------------------------------------------------------
  Calendar = Mon-Fri sessions 2022-01-03 .. 2026-11-06 (no holidays); as_of 2026-11-02, a Monday.
  Window anchor = last session on/before the calendar date; (n) = sessions from anchor to as_of:
    1D 2026-10-30 (1)   1W 10-26 (5)   2W 10-19 (10)   3W 10-12 (15)   1M 10-02 Fri (21)
    3M 08-02 Sun -> 07-31 (66)   6M 05-02 Sat -> 05-01 (131)   YTD 2025-12-31 Wed (218)
    1Y 2025-11-02 Sun -> 10-31 (261)   2Y 2024-11-02 Sat -> 11-01 (521)   3Y 2023-11-02 Thu (782)
    5Y/10Y/15Y anchors fall before the first session -> NULL for every fund.
  GROW  TR x1.001 a session, price x1.0008: r1m = 1.001^21 - 1 = 2.1211%, r1y = 1.001^261 - 1,
        a3y = 1.001^(782/3) - 1, mom = 1.001^(252-21) - 1, p1y = l52 = 1.0008^261 - 1, h52 = 0,
        rsi = 100 (never falls), ma50 = 50 * 1.0008^49 * 0.0008 / (1.0008^50 - 1) - 1 (geometric mean
        of the last 50 closes), bars after the as_of are x10 and must be ignored.
  NEWB  first bar 2026-06-15, 100 sessions before the as_of: 1M/3M anchor DATES (10-02, 08-02) are
        after it -> filled; the 6M anchor date 05-02 is before it -> NULL (never a partial window),
        as are YTD, 1Y+, asl (< 1 year), vol1y, mom, mdd1y; rsl = 1.001^100 - 1.
  ONAN  starts ON the 1M anchor 10-02 -> r1m = 1.001^21 - 1;  AFTR starts 10-05 -> r1m NULL.
  GAPP  no bars 09-30, 10-01, 10-02 (+ one off-calendar Saturday print) -> the 1M anchor carries 09-29's
        close: r1m = 1.001^24 - 1.  ZERO prints 0 / -1 on 10-02 = missing -> r1m = 1.001^22 - 1.
  STAL  last bar 10-23, 6 sessions behind -> no metrics, listed stale;  FRSH 10-26, 5 behind -> kept
        (forward filled: r1d = r1w = 0).
  TWIN  = SPY's TR -> beta 1, corr 1, up/down capture 1, rs 0;  LEV2 = 2 x SPY daily -> beta 2, corr 1.
  DIVY  price 50 -> 49.5 on ex-date 10-29, TR == price (TradingView lag), dividend $0.50:
        f = 1 - 0.5/50 = 0.99 scales TR before 10-29 to 49.5 -> r1w = 0 (was -1%), p1w stays -1%.
        DIVA: TradingView already back-adjusted (TR 49.5 throughout) -> counted "applied", untouched.
  GLCH  100 flat with a one-day 200 print on 09-15 -> dq [["2026-09-15", 1.0, -0.5]], flagged never
        fixed (mdd1y -50%).  DRAW 100 -> 120 (04-01) -> 90 (07-01) -> 110 (09-01): mdd1y = -25%,
        cdd = 110/120 - 1, h52 = 110/120 - 1, l52 = 110/90 - 1, r1y = +10%.
  Wilder RSI(14): 7 x (+1, -1) seeds au = ad = 0.5 -> 50; then +2: au = (0.5*13+2)/14, ad = 6.5/14
        -> 100 - 100 * 6.5/15 = 56.667.
  guard_dq: 100 -> 200 -> 101 = jump undone to +1% net -> flag [d, 1.0, -0.495]; 100 -> 450 -> 150 =
        +350% (>= +300%) -> flag; 100 -> 4 -> 50 = -96% (<= -95%) -> flag; 100 -> 155 -> 139.5 (+55%, -10%)
        and 100 -> 155 -> 116.25 (+55%, -25%: reverses by half in log terms, but nets +16.25%) -> no flag.
"""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import etf_metrics as em  # noqa: E402

TS = pd.Timestamp


def sessions(start, end, drop=()):
    """Mon-Fri session calendar as the datetime64 array compute() passes to window_anchor."""
    c = pd.bdate_range(start, end)
    return c[~c.isin(pd.DatetimeIndex(drop))].values


# --------------------------------------------------------------------------- calendar anchors
class AnchorDate(unittest.TestCase):
    def test_every_window_spec(self):
        a = "2026-11-02"
        self.assertEqual(em.anchor_date(a, ("days", 7)), TS("2026-10-26"))
        self.assertEqual(em.anchor_date(a, ("days", 14)), TS("2026-10-19"))
        self.assertEqual(em.anchor_date(a, ("days", 21)), TS("2026-10-12"))
        self.assertEqual(em.anchor_date(a, ("months", 1)), TS("2026-10-02"))
        self.assertEqual(em.anchor_date(a, ("months", 3)), TS("2026-08-02"))
        self.assertEqual(em.anchor_date(a, ("months", 6)), TS("2026-05-02"))
        self.assertEqual(em.anchor_date(a, ("ytd", 0)), TS("2025-12-31"))
        self.assertEqual(em.anchor_date(a, ("years", 1)), TS("2025-11-02"))
        self.assertEqual(em.anchor_date(a, ("years", 15)), TS("2011-11-02"))
        self.assertIsNone(em.anchor_date(a, ("prev", 1)))

    def test_month_end_and_leap_day_clamp(self):
        self.assertEqual(em.anchor_date("2026-03-31", ("months", 1)), TS("2026-02-28"))
        self.assertEqual(em.anchor_date("2026-05-31", ("months", 3)), TS("2026-02-28"))
        self.assertEqual(em.anchor_date("2028-02-29", ("years", 1)), TS("2027-02-28"))
        self.assertEqual(em.anchor_date("2026-01-02", ("ytd", 0)), TS("2025-12-31"))


class AnchorRow(unittest.TestCase):
    def setUp(self):
        self.cal = sessions("2026-10-01", "2026-10-30")

    def test_on_a_session_is_that_session(self):
        r = em.anchor_row(self.cal, "2026-10-02")
        self.assertEqual(TS(self.cal[r]), TS("2026-10-02"))

    def test_weekend_rolls_back_to_friday(self):
        self.assertEqual(TS(self.cal[em.anchor_row(self.cal, "2026-10-04")]), TS("2026-10-02"))

    def test_before_the_calendar_is_minus_one_after_is_last(self):
        self.assertEqual(em.anchor_row(self.cal, "2026-09-30"), -1)
        self.assertEqual(em.anchor_row(self.cal, "2027-01-01"), len(self.cal) - 1)


class WindowAnchor(unittest.TestCase):
    def anchor(self, cal, spec, t=None):
        t = len(cal) - 1 if t is None else t
        r, d = em.window_anchor(cal, t, spec)
        return (None if r < 0 else TS(cal[r])), d

    def test_1m_on_a_session(self):
        cal = sessions("2025-10-01", "2026-11-02")
        self.assertEqual(self.anchor(cal, ("months", 1)), (TS("2026-10-02"), TS("2026-10-02")))

    def test_1m_anchor_on_a_holiday_takes_the_session_before(self):
        cal = sessions("2025-10-01", "2026-11-02", drop=["2026-10-02"])
        row_date, cal_date = self.anchor(cal, ("months", 1))
        self.assertEqual(row_date, TS("2026-10-01"))
        self.assertEqual(cal_date, TS("2026-10-02"))   # the CALENDAR date is what launch dates compare to

    def test_weekly_windows(self):
        cal = sessions("2025-10-01", "2026-11-02")
        self.assertEqual(self.anchor(cal, ("days", 7))[0], TS("2026-10-26"))
        self.assertEqual(self.anchor(cal, ("days", 14))[0], TS("2026-10-19"))
        self.assertEqual(self.anchor(cal, ("days", 21))[0], TS("2026-10-12"))
        cal = sessions("2025-10-01", "2026-11-02", drop=["2026-10-12"])
        self.assertEqual(self.anchor(cal, ("days", 21))[0], TS("2026-10-09"))

    def test_weekend_anchors_and_ytd(self):
        cal = sessions("2025-06-02", "2026-11-02")
        self.assertEqual(self.anchor(cal, ("months", 3))[0], TS("2026-07-31"))   # 08-02 is a Sunday
        self.assertEqual(self.anchor(cal, ("months", 6))[0], TS("2026-05-01"))   # 05-02 is a Saturday
        self.assertEqual(self.anchor(cal, ("years", 1))[0], TS("2025-10-31"))    # 2025-11-02 is a Sunday
        self.assertEqual(self.anchor(cal, ("ytd", 0))[0], TS("2025-12-31"))

    def test_as_of_is_row_t_not_the_calendar_end(self):
        cal = sessions("2025-10-01", "2026-11-02")
        t = int(np.nonzero(cal == np.datetime64("2026-10-30"))[0][0])
        self.assertEqual(self.anchor(cal, ("days", 7), t)[0], TS("2026-10-23"))

    def test_prev_session(self):
        cal = sessions("2026-10-26", "2026-11-02")
        self.assertEqual(em.window_anchor(cal, len(cal) - 1, ("prev", 1)), (len(cal) - 2, TS("2026-10-30")))
        self.assertEqual(em.window_anchor(cal, 0, ("prev", 1)), (-1, None))

    def test_calendar_too_short_gives_minus_one(self):
        cal = sessions("2026-06-01", "2026-11-02")
        r, d = em.window_anchor(cal, len(cal) - 1, ("years", 1))
        self.assertEqual(r, -1)
        self.assertEqual(d, TS("2025-11-02"))


class MonthEnds(unittest.TestCase):
    def test_month_complete(self):
        self.assertTrue(em.month_complete("2026-10-30"))    # Fri; next weekday is Mon 11-02
        self.assertTrue(em.month_complete("2026-08-31"))    # Mon; next weekday is Tue 09-01
        self.assertFalse(em.month_complete("2026-10-29"))
        self.assertFalse(em.month_complete("2026-11-02"))

    def test_rows_of_complete_months_only(self):
        cal = sessions("2026-07-01", "2026-11-02")
        dates = lambda t: [str(TS(cal[r]).date()) for r in em.month_end_rows(cal, t)]  # noqa: E731
        want = ["2026-07-31", "2026-08-31", "2026-09-30", "2026-10-30"]
        self.assertEqual(dates(len(cal) - 1), want)            # November is incomplete: dropped
        t30 = int(np.nonzero(cal == np.datetime64("2026-10-30"))[0][0])
        self.assertEqual(dates(t30), want)                     # 10-30 closes October
        self.assertEqual(dates(t30 - 1), want[:3])             # on 10-29 October is still open


# --------------------------------------------------------------------------- array helpers
class ArrayHelpers(unittest.TestCase):
    def test_ffill2d_in_place_leading_nans_stay(self):
        n = np.nan
        a = np.array([[n, 1, n], [2, n, n], [n, n, 5], [n, 3, n]], dtype=float)
        out = em.ffill2d(a, block=2)                           # block 2 splits the 3 columns
        self.assertIs(out, a)
        np.testing.assert_array_equal(a[:, 0], [n, 2, 2, 2])
        np.testing.assert_array_equal(a[:, 1], [1, 1, 1, 3])
        np.testing.assert_array_equal(a[:, 2], [n, n, 5, 5])

    def test_max_drawdown(self):
        x = np.array([[100, 1], [120, 2], [90, 3], [130, 4], [65, 5]], dtype=float)
        np.testing.assert_allclose(em.max_drawdown(x), [-0.5, 0.0])   # 65 / 130 - 1
        lead = np.array([[np.nan], [100.0], [50.0]])
        np.testing.assert_allclose(em.max_drawdown(lead), [-0.5])
        self.assertTrue(np.isnan(em.max_drawdown(np.empty((0, 2)))).all())

    def test_ann_geo(self):
        self.assertAlmostEqual(em.ann_geo(np.array([0.1, -0.1])), 0.99 ** 6 - 1, places=12)
        self.assertAlmostEqual(em.ann_geo(np.full(12, 0.01)), 1.01 ** 12 - 1, places=12)
        two = em.ann_geo(np.array([[0.01, 0.02]] * 12), axis=0)
        np.testing.assert_allclose(two, [1.01 ** 12 - 1, 1.02 ** 12 - 1])

    def test_capture_ratios(self):
        rb = np.array([0.01] * 12 + [-0.01] * 12)
        rf = np.column_stack([rb, [0.02] * 12 + [-0.005] * 12])
        up, dn = em.capture_ratios(rf, rb)
        np.testing.assert_allclose(up, [1.0, (1.02 ** 12 - 1) / (1.01 ** 12 - 1)])
        np.testing.assert_allclose(dn, [1.0, (0.995 ** 12 - 1) / (0.99 ** 12 - 1)])
        up, dn = em.capture_ratios(rf[:12], rb[:12])           # no down months
        np.testing.assert_allclose(up, [1.0, (1.02 ** 12 - 1) / (1.01 ** 12 - 1)])
        self.assertTrue(np.isnan(dn).all())

    def test_rsi_last(self):
        rising = np.arange(100.0, 130.0)
        falling = rising[::-1].copy()
        wilder = np.array([100.0, 101.0] * 7 + [100.0, 102.0])  # 7 x (+1, -1), then +2
        short = np.r_[np.full(16, np.nan), np.arange(14.0) + 1]   # 13 changes < 14: no RSI yet
        late = np.r_[np.full(15, np.nan), np.arange(15.0) + 1]    # 14 changes after a NaN lead-in
        P = np.column_stack([rising, falling, np.r_[np.full(14, np.nan), wilder], short, late])
        rsi = em.rsi_last(P)
        self.assertEqual(rsi[0], 100.0)
        self.assertEqual(rsi[1], 0.0)
        self.assertAlmostEqual(rsi[2], 100 - 100 * 6.5 / 15, places=10)   # 56.667
        self.assertTrue(np.isnan(rsi[3]))
        self.assertEqual(rsi[4], 100.0)
        self.assertAlmostEqual(em.rsi_last(wilder[:15, None])[0], 50.0, places=10)


# --------------------------------------------------------------------------- scanner dividends
class LoadDivs(unittest.TestCase):
    def test_parses_and_filters_rows(self):
        rows = {
            "AMEX:AAA": {"dividend_ex_date_recent": 1761912000, "dividend_amount_recent": 0.5},  # 10-31 12:00Z
            "AMEX:FFF": {"dividend_ex_date_recent": 1761955199, "dividend_amount_recent": 1},    # 10-31 23:59:59Z
            "AMEX:BBB": {"dividend_ex_date_recent": True, "dividend_amount_recent": 0.5},        # bool
            "AMEX:CCC": {"dividend_ex_date_recent": 1761912000, "dividend_amount_recent": 0},    # no amount
            "AMEX:DDD": None,
            "AMEX:EEE": {"dividend_ex_date_recent": "1761912000", "dividend_amount_recent": 0.5},  # string
            "AMEX:GGG": {"dividend_ex_date_recent": 1761912000, "dividend_amount_recent": False},
        }
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "scan.json"
            p.write_text(json.dumps({"rows": rows}), encoding="utf-8")
            got = em.load_divs(p)
            self.assertEqual(got, {"AMEX:AAA": (TS("2025-10-31"), 0.5), "AMEX:FFF": (TS("2025-10-31"), 1.0)})
            p.write_text("{not json", encoding="utf-8")
            self.assertEqual(em.load_divs(p), {})
            p.write_text(json.dumps({"as_of": "2026-11-02"}), encoding="utf-8")
            self.assertEqual(em.load_divs(p), {})
            self.assertEqual(em.load_divs(Path(d) / "missing.json"), {})


# --------------------------------------------------------------------------- long frames for the repairs
D6 = pd.bdate_range("2026-10-26", "2026-11-02")      # Mon 10-26 .. Mon 11-02: 6 sessions
EX = TS("2026-10-30")                                 # the 5th of them


def long_frame(*funds):
    """[(tr, px, dates), ...] -> the (code, date)-sorted long frame fix_exdiv_lag / guard_dq take."""
    parts = []
    for c, (tr, px, dates) in enumerate(funds):
        dates = pd.DatetimeIndex(dates)
        parts.append(pd.DataFrame({"code": np.full(len(dates), c, dtype=np.int32),
                                   "date": dates.values.astype("datetime64[ns]"),
                                   "tr": np.asarray(tr, dtype=float), "px": np.asarray(px, dtype=float)}))
    return pd.concat(parts, ignore_index=True)


class FixExdivLag(unittest.TestCase):
    FLAT = [100, 100, 100, 100, 98, 98]

    def test_lagging_series_gets_the_dividend_back(self):
        df = long_frame((self.FLAT, self.FLAT, D6))           # tr == px: TradingView has not applied it
        self.assertAlmostEqual(df.tr[4] / df.tr[3] - 1, -0.02)
        out = em.fix_exdiv_lag(df, {"LAG": (EX, 2.0)}, {"LAG": 0})
        self.assertEqual(out, {"adjusted": {"LAG": ["2026-10-30", 2.0, 0.98]}, "applied": 0, "unusable": 0})
        np.testing.assert_allclose(df.tr, [98.0] * 6)          # every bar before the ex-date x 0.98
        self.assertAlmostEqual(df.tr[4] / df.tr[3] - 1, 0.0)   # ex-date TR = price drop + dividend
        np.testing.assert_array_equal(df.px, self.FLAT)        # price series untouched

    def test_factor_convention_with_a_market_move(self):
        px = [100, 101, 102, 100, 97, 97.5]
        df = long_frame((px, px, D6))
        em.fix_exdiv_lag(df, {"LAG": (EX, 2.0)}, {"LAG": 0})
        np.testing.assert_allclose(df.tr[:4], np.array(px[:4]) * 0.98)
        self.assertAlmostEqual(df.tr[4] / df.tr[3] - 1, 97 / (100 - 2) - 1)   # P_E / (P_E-1 - D) - 1
        np.testing.assert_allclose(df.tr[4:], px[4:])

    def test_already_applied_by_tradingview_is_left_alone(self):
        tr = [98.0] * 6                                       # ratio tr/px 0.98 -> 1.0 across the ex-date
        df = long_frame((self.FLAT, self.FLAT, D6), (tr, self.FLAT, D6))
        out = em.fix_exdiv_lag(df, {"LAG": (EX, 2.0), "DONE": (EX, 2.0)}, {"LAG": 0, "DONE": 1})
        self.assertEqual(out["applied"], 1)
        self.assertEqual(list(out["adjusted"]), ["LAG"])
        np.testing.assert_allclose(df.tr[6:], tr)              # DONE unchanged
        np.testing.assert_allclose(df.tr[:6], [98.0] * 6)      # LAG repaired, only its own rows

    def test_implausible_dividend_or_bad_bar_is_unusable(self):
        df = long_frame((self.FLAT, self.FLAT, D6))
        out = em.fix_exdiv_lag(df, {"LAG": (EX, 60.0)}, {"LAG": 0})   # 60% of the price
        self.assertEqual(out, {"adjusted": {}, "applied": 0, "unusable": 1})
        np.testing.assert_array_equal(df.tr, self.FLAT)
        px = [100, 100, 100, np.nan, 98, 98]
        df = long_frame((px, px, D6))
        self.assertEqual(em.fix_exdiv_lag(df, {"LAG": (EX, 2.0)}, {"LAG": 0})["unusable"], 1)

    def test_only_the_last_five_bars(self):
        d10 = pd.bdate_range("2026-10-20", "2026-11-02")       # 10 sessions; the last 5 start 10-27
        for ex, repaired in (("2026-10-27", True), ("2026-10-26", False), ("2026-10-22", False)):
            px = np.where(d10 < TS(ex), 100.0, 98.0)
            df = long_frame((px, px, d10))
            out = em.fix_exdiv_lag(df, {"F": (TS(ex), 2.0)}, {"F": 0})
            self.assertEqual(bool(out["adjusted"]), repaired, ex)
            if not repaired:
                self.assertEqual(out, {"adjusted": {}, "applied": 0, "unusable": 0})   # skipped, not counted
                np.testing.assert_array_equal(df.tr, px)

    def test_skips_future_first_bar_unknown_and_one_bar_funds(self):
        df = long_frame((self.FLAT, self.FLAT, D6), ([5.0], [5.0], D6[:1]))
        divs = {"F": (TS("2026-11-05"), 2.0), "G": (TS("2026-10-26"), 2.0), "NOPE": (EX, 1.0)}
        out = em.fix_exdiv_lag(df, divs, {"F": 0, "ONE": 1})
        self.assertEqual(out, {"adjusted": {}, "applied": 0, "unusable": 0})
        out = em.fix_exdiv_lag(df, {"ONE": (D6[0], 1.0)}, {"F": 0, "ONE": 1})
        self.assertEqual(out, {"adjusted": {}, "applied": 0, "unusable": 0})
        out = em.fix_exdiv_lag(df, {"G": (D6[0], 2.0)}, {"G": 0, "ONE": 1})   # ex-date = first bar
        self.assertEqual(out, {"adjusted": {}, "applied": 0, "unusable": 0})
        self.assertEqual(em.fix_exdiv_lag(df, {}, {"F": 0}), {"adjusted": {}, "applied": 0, "unusable": 0})


# --------------------------------------------------------------------------- data-quality flags
D5 = pd.bdate_range("2026-09-14", periods=5)          # the jump bar is index 2 = 2026-09-16


def dq(px, tr=None):
    return em.guard_dq(long_frame((px if tr is None else tr, px, D5)))


class GuardDq(unittest.TestCase):
    def test_jump_undone_next_day_is_flagged(self):
        self.assertEqual(dq([100, 100, 200, 101, 101]), {0: [["2026-09-16", 1.0, -0.495]]})

    def test_net_two_day_move_threshold_is_5pct(self):
        self.assertEqual(dq([100, 100, 200, 104, 104]), {0: [["2026-09-16", 1.0, -0.48]]})   # nets +4%
        self.assertEqual(dq([100, 100, 200, 106, 106]), {})                                  # nets +6%

    def test_impossible_one_day_moves_are_flagged(self):
        self.assertEqual(dq([100, 100, 450, 150, 150]), {0: [["2026-09-16", 3.5, -0.6667]]})   # +350%
        self.assertEqual(dq([100, 100, 4, 50, 50]), {0: [["2026-09-16", -0.96, 11.5]]})       # -96%

    def test_real_crisis_days_are_not_flagged(self):
        self.assertEqual(dq([100, 100, 155, 139.5, 139.5]), {})    # 3x fund +55% then -10%
        self.assertEqual(dq([100, 100, 155, 116.25, 116.25]), {})  # +55% / -25%: half reversed, nets +16%
        self.assertEqual(dq([100, 100, 40, 80, 80]), {})           # -60% / +100%: nets -20%
        self.assertEqual(dq([100, 100, 120, 101, 101]), {})        # undone, but only a 20% move

    def test_fund_boundaries_and_last_bar(self):
        a = ([100, 100, 100, 100, 200], [100, 100, 100, 100, 200], D5)   # jump on its last bar
        b = ([300, 100, 100, 100, 100], [300, 100, 100, 100, 100], D5)   # starts far from a's close
        self.assertEqual(em.guard_dq(long_frame(a, b)), {})

    def test_px_wins_on_a_shared_date_tr_alone_counts_and_dates_sort(self):
        both = dq([100, 100, 200, 101, 101], tr=[100, 100, 300, 102, 102])
        self.assertEqual(both, {0: [["2026-09-16", 1.0, -0.495]]})      # one entry, the px move
        self.assertEqual(dq([100] * 5, tr=[100, 100, 200, 100, 100]), {0: [["2026-09-16", 1.0, -0.5]]})
        d8 = pd.bdate_range("2026-09-14", periods=8)
        px = [100, 100, 100, 100, 100, 200, 100, 100]                    # px glitch on 09-21
        tr = [100, 100, 200, 100, 100, 200, 100, 100]                    # + tr-only glitch on 09-16
        got = em.guard_dq(long_frame((tr, px, d8)))
        self.assertEqual([e[0] for e in got[0]], ["2026-09-16", "2026-09-21"])

    def test_empty_frame(self):
        empty = pd.DataFrame({"code": np.array([], dtype=np.int32), "date": np.array([], dtype="datetime64[ns]"),
                              "tr": np.array([], dtype=float), "px": np.array([], dtype=float)})
        self.assertEqual(em.guard_dq(empty), {})


# --------------------------------------------------------------------------- compute() end to end
CAL = pd.bdate_range("2022-01-03", "2026-11-06")      # 4 sessions past the as_of must be ignored
AS_OF = "2026-11-02"
T = int(CAL.get_loc(TS(AS_OF)))                       # 1260
G, GP, C = 1.001, 1.0008, 1.0002


def at(d):
    return int(CAL.get_loc(TS(d)))


def fund(sym, dates, tr, px=None):
    tr = np.asarray(tr, dtype=float)
    px = tr.copy() if px is None else np.asarray(px, dtype=float)
    return pd.DataFrame({"sym": sym, "date": pd.DatetimeIndex(dates), "tr": tr, "px": px})


def growth(dates, rate=G, base=100.0):
    return base * rate ** np.arange(len(dates))


def universe():
    i = np.arange(len(CAL), dtype=float)
    r = 0.0003 + 0.006 * np.sin(2 * np.pi * i / 50)
    r[0] = 0.0
    spy = 400.0 * np.cumprod(1 + r)
    after = np.where(i > T, 10.0, 1.0)                # a x10 print after the as_of
    gap_dates = CAL[~CAL.isin(pd.DatetimeIndex(["2026-09-30", "2026-10-01", "2026-10-02"]))]
    gap_tr = 100 * G ** np.array([at(d) for d in gap_dates], dtype=float)
    gap = pd.concat([fund("AMEX:GAPP", gap_dates, gap_tr),
                     fund("AMEX:GAPP", [TS("2026-10-03")], [100 * G ** at("2026-10-02")])])   # a Saturday
    zero_tr = 100 * G ** i
    zero_px = zero_tr.copy()
    zero_tr[at("2026-10-02")], zero_px[at("2026-10-02")] = 0.0, -1.0
    stale_dates = CAL[CAL <= "2026-10-23"]
    stale = growth(stale_dates)
    stale[at("2026-09-15")] *= 2                       # a glitch nobody should see (stale fund)
    divy_px = np.where(CAL < "2026-10-29", 50.0, 49.5)
    glitch = np.full(len(CAL), 100.0)
    glitch[at("2026-09-15")] = 200.0
    draw = np.where(CAL < "2026-04-01", 100.0, np.where(CAL < "2026-07-01", 120.0,
                                                         np.where(CAL < "2026-09-01", 90.0, 110.0)))
    parts = [
        fund("AMEX:GROW", CAL, 100 * G ** i * after, 100 * GP ** i * after),
        fund(em.BENCH, CAL, spy),
        fund(em.CASH, CAL, 100 * C ** i),
        fund("AMEX:TWIN", CAL, spy),
        fund("AMEX:LEV2", CAL, 400.0 * np.cumprod(1 + 2 * r)),
        fund("AMEX:NEWB", CAL[CAL >= "2026-06-15"], growth(CAL[CAL >= "2026-06-15"])),
        fund("AMEX:ONAN", CAL[CAL >= "2026-10-02"], growth(CAL[CAL >= "2026-10-02"])),
        fund("AMEX:AFTR", CAL[CAL >= "2026-10-05"], growth(CAL[CAL >= "2026-10-05"])),
        gap,
        fund("AMEX:ZERO", CAL, zero_tr, zero_px),
        fund("AMEX:STAL", stale_dates, stale),
        fund("AMEX:FRSH", CAL[CAL <= "2026-10-26"], growth(CAL[CAL <= "2026-10-26"])),
        fund("AMEX:DIVY", CAL, divy_px),
        fund("AMEX:DIVA", CAL, np.full(len(CAL), 49.5), divy_px),
        fund("AMEX:GLCH", CAL, glitch),
        fund("AMEX:DRAW", CAL, draw),
    ]
    return pd.concat(parts, ignore_index=True), spy


DIVS = {"AMEX:DIVY": (TS("2026-10-29"), 0.5), "AMEX:DIVA": (TS("2026-10-29"), 0.5),
        "AMEX:NOPE": (TS("2026-10-29"), 1.0), "AMEX:GROW": (TS("2026-06-01"), 0.1)}   # GROW's is too old


class ComputeEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df, cls.spy = universe()
        cls.m, cls.info, cls.weekly = em.compute(cls.df, as_of=AS_OF, divs=DIVS)

    def close(self, sym, key, want, tol=1e-6):
        got = self.m[sym][key]
        self.assertIsNotNone(got, f"{sym}.{key} is NULL")
        self.assertAlmostEqual(got, want, delta=tol, msg=f"{sym}.{key}")

    def null(self, sym, *keys):
        for k in keys:
            self.assertIsNone(self.m[sym][k], f"{sym}.{k} should be NULL")

    def test_as_of_anchors_and_counts(self):
        info = self.info
        self.assertEqual(info["as_of"], AS_OF)
        self.assertEqual(info["anchors"], {
            "1d": "2026-10-30", "1w": "2026-10-26", "2w": "2026-10-19", "3w": "2026-10-12",
            "1m": "2026-10-02", "3m": "2026-07-31", "6m": "2026-05-01", "ytd": "2025-12-31",
            "1y": "2025-10-31", "2y": "2024-11-01", "3y": "2023-11-02", "5y": None, "10y": None, "15y": None})
        self.assertEqual(info["sessions"], T + 1)
        self.assertEqual(info["window_sessions"], T + 1)
        self.assertEqual(info["dropped_offcal"], 1)            # GAPP's Saturday print
        self.assertEqual(info["n"], 15)                        # 16 funds, STAL stale
        self.assertEqual(info["bench"], em.BENCH)
        self.assertEqual(info["first"]["AMEX:NEWB"], "2026-06-15")
        self.assertEqual(info["first"]["AMEX:GROW"], "2022-01-03")

    def test_constant_growth_window_returns(self):
        for key, n in (("r1d", 1), ("r1w", 5), ("r2w", 10), ("r3w", 15), ("r1m", 21), ("r3m", 66),
                       ("r6m", 131), ("rytd", 218), ("r1y", 261), ("r2y", 521), ("r3y", 782)):
            self.close("AMEX:GROW", key, G ** n - 1)
        self.close("AMEX:GROW", "r1m", 0.021211, tol=5e-7)
        self.null("AMEX:GROW", "r5y", "r10y", "r15y", "a5y", "a10y", "a15y", "p5y", "mdd5y")
        self.close("AMEX:GROW", "a2y", G ** (521 / 2) - 1)
        self.close("AMEX:GROW", "a3y", G ** (782 / 3) - 1)
        self.close("AMEX:GROW", "rsl", G ** T - 1)
        years = (dt.date(2026, 11, 2) - dt.date(2022, 1, 3)).days / 365.25
        self.close("AMEX:GROW", "asl", G ** (T / years) - 1)
        self.close("AMEX:GROW", "p1m", GP ** 21 - 1)
        self.close("AMEX:GROW", "p1y", GP ** 261 - 1)
        self.close("AMEX:GROW", "psl", GP ** T - 1)

    def test_constant_growth_risk_and_trend(self):
        g = "AMEX:GROW"
        for k in ("mdd1y", "mdda", "cdd", "h52"):
            self.close(g, k, 0.0)
        self.close(g, "l52", GP ** 261 - 1)
        self.close(g, "ma50", 50 * GP ** 49 * (GP - 1) / (GP ** 50 - 1) - 1)
        self.close(g, "ma200", 200 * GP ** 199 * (GP - 1) / (GP ** 200 - 1) - 1)
        self.assertEqual(self.m[g]["rsi"], 100.0)
        self.close(g, "mom", G ** 231 - 1)
        self.close(g, "vol1y", 0.0)
        spy1m = self.spy[T] / self.spy[T - 21] - 1
        self.close(g, "rs1m", (G ** 21) / (1 + spy1m) - 1)

    def test_young_fund_gets_null_never_a_partial_window(self):
        n = "AMEX:NEWB"
        self.close(n, "r1m", G ** 21 - 1)
        self.close(n, "r3m", G ** 66 - 1)                      # 3M anchor date 08-02 is after 06-15
        self.null(n, "r6m", "rytd", "r1y", "r2y", "r3y", "a2y", "a3y", "p6m", "p1y",
                  "asl", "vol1y", "mom", "mdd1y", "h52", "l52", "beta1y", "upc3y", "ma200")
        self.close(n, "rsl", G ** 100 - 1)
        self.close(n, "ma50", 50 * G ** 49 * (G - 1) / (G ** 50 - 1) - 1)
        self.assertEqual(self.m[n]["rsi"], 100.0)

    def test_first_bar_on_the_anchor_counts_the_next_session_does_not(self):
        self.close("AMEX:ONAN", "r1m", G ** 21 - 1)
        self.null("AMEX:ONAN", "r3m")
        self.null("AMEX:AFTR", "r1m")
        self.close("AMEX:AFTR", "r3w", G ** 15 - 1)
        self.close("AMEX:AFTR", "r1d", G - 1)

    def test_missing_sessions_carry_the_last_close(self):
        self.close("AMEX:GAPP", "r1m", G ** 24 - 1)
        self.close("AMEX:GAPP", "r1y", G ** 261 - 1)
        self.close("AMEX:ZERO", "r1m", G ** 22 - 1)            # 0 / -1 prints are missing, not -100%
        self.close("AMEX:ZERO", "p1m", G ** 22 - 1)

    def test_stale_fund_has_no_metrics_and_is_listed(self):
        self.assertNotIn("AMEX:STAL", self.m)
        self.assertEqual(self.info["stale"], {"AMEX:STAL": "2026-10-23"})
        self.assertIn("AMEX:FRSH", self.m)                     # exactly 5 sessions behind: kept
        self.close("AMEX:FRSH", "r1d", 0.0)
        self.close("AMEX:FRSH", "r1w", 0.0)
        self.close("AMEX:FRSH", "r1m", G ** 16 - 1)            # 10-02 .. 10-26 = 16 sessions

    def test_benchmark_relatives(self):
        for k, v in (("beta1y", 1.0), ("corr1y", 1.0), ("upc3y", 1.0), ("dnc3y", 1.0),
                     ("rs1m", 0.0), ("rs3m", 0.0)):
            self.close("AMEX:TWIN", k, v)
            self.close(em.BENCH, k, v)
        self.close("AMEX:LEV2", "beta1y", 2.0, tol=1e-4)
        self.close("AMEX:LEV2", "corr1y", 1.0, tol=1e-4)
        self.close(em.BENCH, "r1m", self.spy[T] / self.spy[T - 21] - 1)
        lr = np.diff(np.log(self.spy[T - 252:T + 1]))
        self.close(em.BENCH, "vol1y", float(np.std(lr, ddof=1) * np.sqrt(252)))

    def test_cash_sharpe_and_sortino(self):
        cash3y = C ** (782 / 3) - 1                            # 5.3511% a year
        self.assertEqual(self.info["cash"]["sym"], em.CASH)
        self.assertAlmostEqual(self.info["cash"]["a3y"], cash3y, delta=1e-6)
        a3 = at("2023-11-02")
        x = self.spy[a3:T + 1]
        a3y = (x[-1] / x[0]) ** (1 / 3) - 1
        vol3 = np.std(np.diff(np.log(x)), ddof=1) * np.sqrt(252)
        self.close(em.BENCH, "shp3y", (a3y - cash3y) / vol3, tol=1e-4)
        mar = (1 + cash3y) ** (1 / 252) - 1
        down = np.sqrt(np.mean(np.minimum(x[1:] / x[:-1] - 1 - mar, 0) ** 2)) * np.sqrt(252)
        self.close(em.BENCH, "srt3y", (a3y - cash3y) / down, tol=1e-4)

    def test_exdiv_lag_repair_inside_compute(self):
        self.assertEqual(self.info["exdiv"], {"adjusted": {"AMEX:DIVY": ["2026-10-29", 0.5, 0.99]},
                                              "applied": 1, "unusable": 0})
        self.close("AMEX:DIVY", "r1w", 0.0)                    # was -1% before the repair
        self.close("AMEX:DIVY", "p1w", -0.01)
        self.close("AMEX:DIVY", "rsl", 0.0)
        self.close("AMEX:DIVA", "r1w", 0.0)
        self.close("AMEX:DIVA", "p1w", -0.01)

    def test_dq_is_flagged_never_fixed(self):
        self.assertEqual(self.info["dq"], {"AMEX:GLCH": [["2026-09-15", 1.0, -0.5]]})   # not STAL's
        self.close("AMEX:GLCH", "mdd1y", -0.5)
        self.close("AMEX:GLCH", "cdd", -0.5)
        self.close("AMEX:GLCH", "r1y", 0.0)

    def test_drawdown_path(self):
        d = "AMEX:DRAW"
        self.close(d, "r1y", 0.10)
        self.close(d, "mdd1y", -0.25)
        self.close(d, "mdda", -0.25)
        self.close(d, "cdd", 110 / 120 - 1)
        self.close(d, "h52", 110 / 120 - 1)
        self.close(d, "l52", 110 / 90 - 1)

    def test_rows_hold_every_key_as_plain_floats(self):
        for s, row in self.m.items():
            self.assertEqual(list(row), em.KEYS, s)
            for k, v in row.items():
                self.assertTrue(v is None or type(v) is float, f"{s}.{k} = {v!r}")
        json.dumps(self.m, allow_nan=False)

    def test_weekly_series(self):
        w = self.weekly
        self.assertEqual(list(w.columns), ["sym", "date", "tr", "px"])
        self.assertEqual(w["date"].max(), TS(AS_OF))
        last = lambda s: w[w["sym"] == s]["date"]  # noqa: E731
        grow = w[w["sym"] == "AMEX:GROW"].set_index("date")
        self.assertEqual(list(grow.index[-2:]), [TS("2026-10-30"), TS(AS_OF)])
        self.assertAlmostEqual(grow.loc[TS("2026-10-30"), "tr"], 100 * G ** at("2026-10-30"), places=6)
        self.assertEqual(last("AMEX:STAL").max(), TS("2026-10-23"))    # stops at its last bar
        self.assertEqual(last("AMEX:FRSH").max(), TS(AS_OF))           # not stale: carried forward
        self.assertEqual(last("AMEX:NEWB").min(), TS("2026-06-19"))    # first Friday after launch

    def test_input_order_does_not_matter(self):
        m2, info2, _ = em.compute(self.df.sample(frac=1.0, random_state=7), as_of=AS_OF, divs=DIVS)
        self.assertEqual(m2, self.m)
        self.assertEqual(info2["dq"], self.info["dq"])
        self.assertEqual(info2["exdiv"], self.info["exdiv"])


class ComputeEdges(unittest.TestCase):
    def test_without_the_benchmark(self):
        cal = pd.bdate_range("2025-06-02", AS_OF)
        df = pd.concat([fund("AMEX:AAA", cal, growth(cal)), fund("AMEX:BBB", cal[5:], growth(cal[5:]))])
        m, info, _ = em.compute(df, as_of=AS_OF)
        self.assertAlmostEqual(m["AMEX:AAA"]["r1m"], G ** 21 - 1, delta=1e-6)
        for k in ("rs1m", "rs3m", "beta1y", "corr1y", "upc3y", "shp3y"):
            self.assertIsNone(m["AMEX:AAA"][k], k)
        self.assertEqual(info["cash"], {"sym": em.CASH, "a3y": None})

    def test_as_of_before_any_bar_raises(self):
        cal = pd.bdate_range("2026-10-01", AS_OF)
        with self.assertRaises(ValueError):
            em.compute(fund(em.BENCH, cal, growth(cal)), as_of="2026-01-01")


if __name__ == "__main__":
    unittest.main()
