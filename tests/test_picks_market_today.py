"""M-011 live US list dating (2026-10-26 fix): after the bell the list is for the NEXT session.

Before the fix every 06:15 / 08:15 SGT close-job run dated the list for the session that had
just settled, freshness() read that settled bar as live and stopped (RC_LATE, exit 0): 4 US
lists in 34 sessions. No network, no panel: last_bar_date is patched.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import engine_picks as ep  # noqa: E402

SGT = "Asia/Singapore"


def at(s, tz=SGT):
    return pd.Timestamp(s, tz=tz)


def D(s):
    return pd.Timestamp(s)


class MarketTodayUS(unittest.TestCase):
    def test_close_job_runs_date_the_next_session(self):
        # Tue 06:15 SGT = Mon 18:15 EDT -> Tuesday's list
        self.assertEqual(ep.market_today("US", at("2026-10-27 06:15")), D("2026-10-27"))
        self.assertEqual(ep.market_today("US", at("2026-10-27 08:15")), D("2026-10-27"))

    def test_saturday_run_dates_monday(self):
        # Sat 08:39 SGT = Fri 20:39 EDT (the 10-24 run that logged "no pick")
        self.assertEqual(ep.market_today("US", at("2026-10-24 08:39")), D("2026-10-26"))

    def test_after_dst_ends(self):
        # 2026-11-03 06:15 SGT = Mon 17:15 EST: past 16:00 + 60 min grace
        self.assertEqual(ep.market_today("US", at("2026-11-03 06:15")), D("2026-11-03"))

    def test_holiday_rolls_forward(self):
        # Wed 2026-11-25 18:15 EST: Thursday is Thanksgiving -> Friday
        self.assertEqual(ep.market_today("US", at("2026-11-25 18:15", "America/New_York")), D("2026-11-27"))

    def test_before_the_bell_unchanged(self):
        # 21:00 SGT = 09:00 EDT the same day, the old pre-open ladder
        self.assertEqual(ep.market_today("US", at("2026-10-26 21:00")), D("2026-10-26"))
        # inside the settle grace (16:30 ET) the day has not rolled
        self.assertEqual(ep.market_today("US", at("2026-10-26 16:30", "America/New_York")), D("2026-10-26"))

    def test_india_unchanged(self):
        self.assertEqual(ep.market_today("IN", at("2026-10-27 06:15")), D("2026-10-27"))
        self.assertEqual(ep.market_today("IN", at("2026-10-27 23:00")), D("2026-10-27"))


class FreshnessWithFixedDate(unittest.TestCase):
    def gate(self, bar, now):
        with mock.patch.object(ep, "last_bar_date", return_value=D(bar)):
            return ep.freshness("US", ep.market_today("US", at(now)))[0]

    def test_settled_close_now_passes(self):
        self.assertEqual(self.gate("2026-10-26", "2026-10-27 06:15"), ep.RC_OK)    # Mon bar, Tue run
        self.assertEqual(self.gate("2026-10-23", "2026-10-24 08:39"), ep.RC_OK)    # Fri bar, Sat run

    def test_close_refresh_not_landed_is_stale(self):
        self.assertEqual(self.gate("2026-10-23", "2026-10-27 06:15"), ep.RC_STALE)

    def test_in_session_overwrite_still_too_late(self):
        # Tue 22:30 SGT = 10:30 EDT: the panel carries Tuesday's live bar
        self.assertEqual(self.gate("2026-10-27", "2026-10-27 22:30"), ep.RC_LATE)


if __name__ == "__main__":
    unittest.main()
