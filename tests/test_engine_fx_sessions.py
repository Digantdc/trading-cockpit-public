"""Locks down engine_fx's session dating and hole handling (GAP_ANALYSIS R1-R3,
AUDIT_fx H1/H2/H3/M1). Offline: no websocket, scanner or parquet reads.

  * session_date: a TV FX daily bar opens ~22:00 UTC the evening before its
    session; bar-open + 8h lands on the session day.
  * last_settled_session: the newest weekday whose bar has closed.
  * chg_sessions: change over n SESSIONS on the weekday calendar; blank (with
    a reason) when either end has no print, never spanning a hole.
  * _guarded_level: TW02Y 1.66 -> 4.50 re-point is refused by the step rule
    and, past its 60-session window, by the 2Y-5Y curve check.
"""
import datetime as dt
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import engine_fx  # noqa: E402


def utc(*a):
    return dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()


class SessionDating(unittest.TestCase):
    def test_bar_open_eve_maps_to_session(self):
        # bar for Thu 2026-09-24 opens Wed 22:00 UTC
        self.assertEqual(engine_fx.session_date(utc(2026, 9, 23, 22, 0)),
                         pd.Timestamp("2026-09-24"))
        # Monday's bar opens Sunday 21:00 UTC (US summer time)
        self.assertEqual(engine_fx.session_date(utc(2026, 9, 20, 21, 0)),
                         pd.Timestamp("2026-09-21"))

    def test_last_settled_session(self):
        # 06:20 SGT Thu 09-24 = 22:20 UTC Wed: Wed 09-23 has just settled
        self.assertEqual(engine_fx.last_settled_session(utc(2026, 9, 23, 22, 20)),
                         pd.Timestamp("2026-09-23"))
        # 17:00 SGT Fri 09-25: Fri in progress, Thu settled
        self.assertEqual(engine_fx.last_settled_session(utc(2026, 9, 25, 9, 0)),
                         pd.Timestamp("2026-09-24"))
        # Sunday: Friday is the newest settled session
        self.assertEqual(engine_fx.last_settled_session(utc(2026, 9, 27, 12, 0)),
                         pd.Timestamp("2026-09-25"))


class SessionChanges(unittest.TestCase):
    def setUp(self):
        cal = pd.bdate_range("2026-08-03", "2026-09-24")
        self.s = pd.Series(np.linspace(100, 110, len(cal)), index=cal)

    def test_one_session(self):
        v, why = engine_fx.chg_sessions(self.s, 1)
        exp = round((self.s.iloc[-1] / self.s.iloc[-2] - 1) * 100, 2)
        self.assertAlmostEqual(v, exp, places=2)
        self.assertIsNone(why)

    def test_hole_at_start_blanks_short_window(self):
        s = self.s.copy()
        s.iloc[-2] = np.nan                       # 09-23 missing
        v, why = engine_fx.chg_sessions(s, 1)
        self.assertIsNone(v)                      # never spans the hole
        self.assertIn("2026-09-23", why)

    def test_stale_end(self):
        s = self.s.copy()
        s.iloc[-1] = np.nan
        v, why = engine_fx.chg_sessions(s, 5)
        self.assertIsNone(v)
        self.assertEqual(why, "stale")

    def test_long_window_snaps_back(self):
        s = self.s.copy()
        s.iloc[-22] = np.nan                      # exact 21-session start missing
        v, why = engine_fx.chg_sessions(s, 21, snap=3)
        exp = round((s.iloc[-1] / s.iloc[-23] - 1) * 100, 2)
        self.assertAlmostEqual(v, exp, places=2)
        self.assertIsNone(why)

    def test_session_frame_finds_holes(self):
        cal = pd.bdate_range("2026-09-01", "2026-09-24")
        wide = pd.DataFrame({"USD": 1.0, "SGD": 1.28, "INR": 95.0}, index=cal)
        wide = wide.drop(pd.Timestamp("2026-09-10"))          # whole session absent
        wide.loc[pd.Timestamp("2026-09-14"), "INR"] = np.nan  # one leg absent
        obs, holes = engine_fx.session_frame(wide)
        self.assertEqual(holes, [pd.Timestamp("2026-09-10")])
        self.assertEqual(len(obs), len(cal))
        self.assertTrue(np.isnan(obs.loc["2026-09-10", "USD"]))


class YieldGuard(unittest.TestCase):
    def _curve(self, n=400):
        idx = pd.bdate_range(end="2026-09-23", periods=n)
        two = pd.Series(1.65 + 0.02 * np.sin(np.arange(n) / 9), index=idx)
        five = two + 0.14
        return two, five

    def test_step_refused(self):
        two, five = self._curve()
        two.loc[pd.Timestamp("2026-09-24")] = 4.50
        five.loc[pd.Timestamp("2026-09-24")] = 1.84
        lvl, asof, note = engine_fx._guarded_level(two, five)
        self.assertLess(lvl, 2.0)
        self.assertEqual(asof, pd.Timestamp("2026-09-23"))
        self.assertIsNotNone(note)

    def test_curve_check_after_step_window(self):
        # the bad level has persisted > 60 sessions, so the step rule no longer
        # sees it; the curve check still refuses it
        two, five = self._curve(500)
        bad = two.index[-80:]
        two.loc[bad] = 4.5
        lvl, asof, note = engine_fx._guarded_level(two, five)
        self.assertLess(lvl, 2.0)
        self.assertLess(asof, bad[0])
        self.assertIn("curve check", note)

    def test_clean_curve_untouched(self):
        two, five = self._curve()
        lvl, asof, note = engine_fx._guarded_level(two, five)
        self.assertAlmostEqual(lvl, float(two.iloc[-1]))
        self.assertIsNone(note)


if __name__ == "__main__":
    unittest.main()
