"""Locks down the scoring engine shared by all four track-record logs (the
docstring at pipeline/engine_picks.py:9 says it outright: "reusing
engine_ibd.score_entry exactly like engine_paper does, so the W1-W4 / alpha /
MFE-MAE columns line up with the IBD and Paper tabs"). The rule, restated at
engine_picks.py:823-825 and engine_ibd.py:9-17:

  * Entry is the CLOSE of the first session ON OR AFTER the pick date (never
    before -- that would be lookahead into a price nobody could have acted on).
  * W1-W4 = 5 / 10 / 15 / 20 TRADING sessions after entry
    (pipeline/engine_ibd.py:40, HORIZONS = {"w1":5,"w2":10,"w3":15,"w4":20}).
  * An unelapsed horizon is BLANK (None), never zero -- "a blank-versus-zero
    regression here would silently invent a track record" by counting a call
    that hasn't finished yet as a realized 0% / a loss.
  * Alpha subtracts the benchmark OVER THE IDENTICAL WINDOW (entry -> the
    same target date), not the benchmark's return over some other window.

REAL FUNCTIONS UNDER TEST: `pipeline/engine_ibd.score_entry` (per-call, the
row engine) and `pipeline/engine_ibd.scoreboard` (per-log, the aggregate
engine) -- both plain, side-effect-free functions on plain data, no OHLCV
parquet or network required.

Fixture for score_entry: a single synthetic name, close = 100 + i on trading
day i (a flat +$1.00/session drift), against a benchmark spy = 100 + 0.5*i
(flat +$0.50/session). Every number below is exact by construction:
  entry_close = 100.0
  ret_w1=(105/100-1)*100=5.0  ret_w2=10.0  ret_w3=15.0  ret_w4=20.0
  spy_ret_w1=(102.5/100-1)*100=2.5  spy_ret_w2=5.0  spy_ret_w3=7.5  spy_ret_w4=10.0
  alpha_wN = ret_wN - spy_ret_wN = 2.5, 5.0, 7.5, 10.0
"""
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "pipeline"))

import pandas as pd  # noqa: E402

import engine_ibd as ibd  # noqa: E402


def _make_df(n, start):
    dates = pd.bdate_range(start=start, periods=n)
    close = pd.Series([100.0 + i for i in range(n)])
    return pd.DataFrame({
        "date": dates, "open": close, "high": close, "low": close,
        "close": close, "volume": pd.Series([1_000_000.0] * n),
    })


def _make_spy(n, start):
    dates = pd.bdate_range(start=start, periods=n)
    return pd.Series([100.0 + 0.5 * i for i in range(n)], index=dates)


class ScoreEntryRow(unittest.TestCase):
    """pipeline/engine_ibd.score_entry -- the per-call row engine."""

    def test_entry_is_close_of_first_session_on_or_after_pick_date(self):
        """Pick date falls on a Saturday, 2026-01-10, sitting between two
        real trading sessions (Fri 2026-01-09 and Mon 2026-01-12) inside a
        40-session fixture. Entry must snap FORWARD to Monday's close
        (=100+6=106.0 at position 6), never back to Friday's (105.0)."""
        n, start = 40, "2026-01-02"
        df = _make_df(n, start)
        spy = _make_spy(n, start)
        cal = pd.DatetimeIndex(df["date"])
        entry = {"symbol": "T", "section": "bases", "email_date": "2026-01-10"}
        email = {"action_date": "2026-01-10"}

        row = ibd.score_entry(entry, email, df, spy, cal)

        self.assertEqual(row["entry_date"], "2026-01-12")
        self.assertAlmostEqual(row["entry_close"], 106.0, places=6)

    def test_horizons_are_5_10_15_20_sessions_with_identical_window_alpha(self):
        """25-bar fixture, entry at bar 0. All four horizons have elapsed by
        the end of the series, so every ret_/alpha_ should be populated and
        match the hand computation in the module docstring exactly."""
        n, start = 25, "2026-01-02"
        df = _make_df(n, start)
        spy = _make_spy(n, start)
        cal = pd.DatetimeIndex(df["date"])
        entry = {"symbol": "T", "section": "bases", "email_date": str(df["date"].iloc[0].date())}
        email = {"action_date": str(df["date"].iloc[0].date())}

        row = ibd.score_entry(entry, email, df, spy, cal)

        self.assertEqual(ibd.HORIZONS, {"w1": 5, "w2": 10, "w3": 15, "w4": 20})
        self.assertAlmostEqual(row["ret_w1"], 5.0, places=6)
        self.assertAlmostEqual(row["ret_w2"], 10.0, places=6)
        self.assertAlmostEqual(row["ret_w3"], 15.0, places=6)
        self.assertAlmostEqual(row["ret_w4"], 20.0, places=6)

        # alpha = the stock's return MINUS the benchmark's return over the
        # SAME window (entry -> the wN target date) -- not the benchmark's
        # return over any other window. Recomputed here independently, from
        # the raw spy series, rather than trusting any other field on `row`.
        spy_dates = pd.Series(spy.index)
        entry_spy = spy.iloc[0]
        for key, n_sessions, expected_alpha in (
            ("w1", 5, 2.5), ("w2", 10, 5.0), ("w3", 15, 7.5), ("w4", 20, 10.0),
        ):
            target_spy = spy.loc[spy_dates.iloc[n_sessions]]
            same_window_spy_ret = (target_spy / entry_spy - 1.0) * 100.0
            with self.subTest(key=key):
                self.assertAlmostEqual(same_window_spy_ret, n_sessions * 0.5, places=6)
                self.assertAlmostEqual(row[f"alpha_{key}"], expected_alpha, places=6)
                self.assertAlmostEqual(row[f"alpha_{key}"],
                                        row[f"ret_{key}"] - same_window_spy_ret, places=6)

    def test_unelapsed_horizon_is_none_not_zero(self):
        """12-bar fixture: only W1 (5) and W2 (10) have elapsed; W3 (15) and
        W4 (20) have not. Those two MUST be None -- not 0.0, not 0, not
        NaN-as-float. A regression that fabricates a number here (even 0)
        would silently invent part of the track record for a call that
        hasn't finished."""
        n, start = 12, "2026-01-02"
        df = _make_df(n, start)
        spy = _make_spy(n, start)
        cal = pd.DatetimeIndex(df["date"])
        entry = {"symbol": "T", "section": "bases", "email_date": str(df["date"].iloc[0].date())}
        email = {"action_date": str(df["date"].iloc[0].date())}

        row = ibd.score_entry(entry, email, df, spy, cal)

        self.assertIsNotNone(row["ret_w1"])
        self.assertIsNotNone(row["ret_w2"])
        self.assertIsNone(row["ret_w3"])
        self.assertIsNone(row["ret_w4"])
        self.assertIsNone(row["alpha_w3"])
        self.assertIsNone(row["alpha_w4"])


class ScoreboardAggregate(unittest.TestCase):
    """pipeline/engine_ibd.scoreboard -- the per-log aggregate engine. Proves
    the blank/zero contract at the layer where it actually matters: the
    published hit-rate and median-alpha numbers a reader sees."""

    def test_scoreboard_excludes_unelapsed_calls_from_every_stat(self):
        """3 calls: two settled (+5.0/+2.5alpha, -3.0/-1.0alpha), one still
        unelapsed (None/None, exactly what score_entry emits pre-horizon).
        By hand: n=2, hit_rate=50.0 (1 of 2 > 0), median=1.0 ((5-3)/2 as the
        middle of [-3,5]), median_alpha=0.75 (middle of [-1.0,2.5])."""
        rows = [
            {"section": "bases", "call_w1": 5.0, "alpha_w1": 2.5, "sec_alpha_w1": None},
            {"section": "bases", "call_w1": -3.0, "alpha_w1": -1.0, "sec_alpha_w1": None},
            {"section": "bases", "call_w1": None, "alpha_w1": None, "sec_alpha_w1": None},
        ]
        blk = ibd.scoreboard(rows)["bases"]["w1"]

        self.assertEqual(blk["n"], 2)
        self.assertAlmostEqual(blk["hit_rate"], 50.0, places=6)
        self.assertAlmostEqual(blk["median"], 1.0, places=6)
        self.assertAlmostEqual(blk["median_alpha"], 0.75, places=6)
        self.assertAlmostEqual(blk["alpha_hit_rate"], 50.0, places=6)

    def test_a_zero_instead_of_blank_upstream_silently_shifts_the_track_record(self):
        """Same fixture as above, except the still-open 3rd call is
        (mis)represented as call_w1=0.0/alpha_w1=0.0 instead of None/None --
        exactly what "a blank-versus-zero regression" upstream would produce.
        Fed through the SAME real `scoreboard()`, the published numbers move:
        n 2->3, hit_rate 50.0->33.3, median 1.0->0.0, median_alpha 0.75->0.0.
        This is the concrete mechanism by which such a regression "silently
        invents a track record" -- an unfinished call starts counting as a
        realized loss-ish flat call in the published hit rate."""
        honest = [
            {"section": "bases", "call_w1": 5.0, "alpha_w1": 2.5},
            {"section": "bases", "call_w1": -3.0, "alpha_w1": -1.0},
            {"section": "bases", "call_w1": None, "alpha_w1": None},
        ]
        regressed = [
            {"section": "bases", "call_w1": 5.0, "alpha_w1": 2.5},
            {"section": "bases", "call_w1": -3.0, "alpha_w1": -1.0},
            {"section": "bases", "call_w1": 0.0, "alpha_w1": 0.0},
        ]
        honest_blk = ibd.scoreboard(honest)["bases"]["w1"]
        regressed_blk = ibd.scoreboard(regressed)["bases"]["w1"]

        self.assertEqual(honest_blk["n"], 2)
        self.assertEqual(regressed_blk["n"], 3)
        self.assertAlmostEqual(regressed_blk["hit_rate"], 33.3, places=1)
        self.assertAlmostEqual(regressed_blk["median"], 0.0, places=6)
        self.assertAlmostEqual(regressed_blk["median_alpha"], 0.0, places=6)

        self.assertNotEqual(honest_blk["n"], regressed_blk["n"])
        self.assertNotAlmostEqual(honest_blk["hit_rate"], regressed_blk["hit_rate"], places=1)
        self.assertNotAlmostEqual(honest_blk["median"], regressed_blk["median"], places=6)


if __name__ == "__main__":
    unittest.main()
