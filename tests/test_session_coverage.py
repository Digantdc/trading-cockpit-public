"""Locks down: pipeline/coverage_check.py -- the per-session coverage gate the
close run gained after the 2026-07-16 incident.

INCIDENT. The nightly did not run on the evening of 2026-07-16, so the US
close for that session was never written. The 614 US names (and all 15
benchmarks) whose history predates the 2026-08-02 universe expansion have no
07-16 bar; the names seeded on 08-02 got it from the websocket history. The
store therefore showed 2,973 US symbols on 07-16 against ~3,575 on the
sessions either side -- 83% of the trailing median -- and benchmarks.parquet
had NO row for the day at all. Nothing noticed for seven weeks, while every
wide-pivot engine's rolling windows (SMA200, 252-day vol, breadth) went NaN
across the hole; growth-model's Moonshot regime gate read breadth 0.44 instead
of ~0.62 for the 2026-07-31 and 2026-08-31 cohorts.

REAL FUNCTIONS UNDER TEST: coverage_check.is_us_symbol, .us_sessions,
.session_counts, .thin_sessions (and qa_checks.c15_session_coverage on a
temp report). Fixtures are hand-built frames on the real rule-based NYSE
session calendar (market_calendar, offline); no parquet, no network.

Hand computation ------------------------------------------------------------
  Baseline: 20 sessions at 3,575 symbols -> median 3,575.
  Incident session at 2,973 -> 2973 / 3575 = 0.8316 < 0.90 -> THIN.
  A session at 3,217 -> 0.89986 -> thin; at 3,218 -> 0.90014 -> clean (strict).
  A session with NO rows -> count 0 -> ratio 0.0 -> THIN (absent != skipped).
  45 sessions ending 2026-08-14 start 2026-06-11 (August 3-14 = 10, July = 22
  with 07-03 the observed Independence Day, June 11,12,15-18,22-26,29,30 = 13
  with 06-19 Juneteenth closed), so 2026-07-16 sits at index 13 + 11 - 1 = 23
  -- past the 20-session baseline, i.e. checked.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import coverage_check as cc            # noqa: E402
import qa_checks                       # noqa: E402

END = "2026-08-14"
INCIDENT = pd.Timestamp("2026-07-16")
FULL, THIN = 3575, 2973


def frame(sessions, per_session):
    """Long symbol/date frame: per_session(session) -> list of symbols."""
    rows = []
    for s in sessions:
        syms = per_session(s)
        rows.append(pd.DataFrame({"symbol": syms, "date": [s] * len(syms)}))
    return pd.concat(rows, ignore_index=True)


class UsSymbolRule(unittest.TestCase):
    def test_us_symbol_rule(self):
        for s in ("AAPL", "BRK-B", "SPCX", "A"):
            self.assertTrue(cc.is_us_symbol(s), s)
        for s in ("7203.T", "0005.HK", "RELIANCE.NS", "SHOP.TO", "^VIX", "^GSPC", "005930.KS"):
            self.assertFalse(cc.is_us_symbol(s), s)


class SessionCalendar(unittest.TestCase):
    def test_us_sessions_skip_weekends_and_holidays(self):
        got = [str(d.date()) for d in cc.us_sessions("2026-07-06", 3)]
        # 07-03 (Fri) is the observed Independence Day, 07-04/05 the weekend
        self.assertEqual(got, ["2026-07-01", "2026-07-02", "2026-07-06"])

    def test_window_places_the_incident_past_the_baseline(self):
        sessions = cc.us_sessions(END, 25 + 20)
        self.assertEqual(str(sessions[0].date()), "2026-06-11")
        self.assertEqual(sessions.index(INCIDENT), 23)


class ThinSessions(unittest.TestCase):
    def setUp(self):
        self.sessions = cc.us_sessions(END, 45)
        self.us = [f"U{i:04d}" for i in range(FULL)]

    def test_incident_session_is_flagged_at_83_percent(self):
        bars = frame(self.sessions, lambda s: self.us[:THIN] if s == INCIDENT else self.us)
        counts = cc.session_counts(bars, self.sessions)
        self.assertEqual(int(counts[INCIDENT]), THIN)
        thin = cc.thin_sessions(counts)
        self.assertEqual([t["session"] for t in thin], ["2026-07-16"])
        self.assertEqual(thin[0]["count"], THIN)
        self.assertEqual(thin[0]["baseline_median"], FULL)
        self.assertAlmostEqual(thin[0]["ratio"], 0.8316, places=4)

    def test_absent_session_counts_as_zero_not_skipped(self):
        bench = [f"B{i}" for i in range(15)]
        sessions = [s for s in self.sessions]
        bars = frame([s for s in sessions if s != INCIDENT], lambda s: bench)
        counts = cc.session_counts(bars, sessions, us_only=False)
        self.assertEqual(int(counts[INCIDENT]), 0)
        self.assertEqual(len(counts), 45)
        thin = cc.thin_sessions(counts)
        self.assertEqual([(t["session"], t["count"], t["ratio"]) for t in thin],
                         [("2026-07-16", 0, 0.0)])

    def test_floor_is_strict_at_90_percent(self):
        s_thin, s_clean = self.sessions[30], self.sessions[35]
        bars = frame(self.sessions, lambda s: self.us[:3217] if s == s_thin
                     else (self.us[:3218] if s == s_clean else self.us))
        thin = cc.thin_sessions(cc.session_counts(bars, self.sessions))
        self.assertEqual([t["session"] for t in thin], [str(s_thin.date())])

    def test_first_lookback_sessions_only_feed_the_baseline(self):
        early = self.sessions[5]
        bars = frame(self.sessions, lambda s: self.us[:100] if s == early else self.us)
        counts = cc.session_counts(bars, self.sessions)
        self.assertEqual(int(counts[early]), 100)
        self.assertEqual(cc.thin_sessions(counts), [])

    def test_growing_universe_is_not_a_false_positive(self):
        bars = frame(self.sessions, lambda s: self.us[:3000 + 14 * self.sessions.index(s)])
        self.assertEqual(cc.thin_sessions(cc.session_counts(bars, self.sessions)), [])

    def test_non_us_rows_do_not_mask_a_thin_us_session(self):
        asia = [f"{7000 + i}.T" for i in range(7000)]
        bars = frame(self.sessions, lambda s: (self.us[:THIN] if s == INCIDENT else self.us) + asia)
        us_only = cc.thin_sessions(cc.session_counts(bars, self.sessions, us_only=True))
        pooled = cc.thin_sessions(cc.session_counts(bars, self.sessions, us_only=False))
        self.assertEqual([t["session"] for t in us_only], ["2026-07-16"])
        self.assertEqual(pooled, [])          # (2973+7000)/(3575+7000) = 0.943: the hole hides


class QaTableRow(unittest.TestCase):
    """qa_checks C15 reads coverage_check's report and turns thin into AMBER."""

    def _run(self, payload):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "coverage_report.json")
            if payload is not None:
                with open(p, "w") as fh:
                    json.dump(payload, fh)
            rep = qa_checks.Report()
            qa_checks.c15_session_coverage(rep, path=p)
            return rep.checks

    def test_thin_store_is_amber_clean_store_is_ok(self):
        checks = self._run({"sessions_checked": 25, "lookback": 20, "floor": 0.9,
                            "end_session": "2026-08-14", "stores": {
                                "ohlcv": {"path": "/x/ohlcv.parquet", "thin": [
                                    {"session": "2026-07-16", "count": 2973,
                                     "baseline_median": 3575.0, "ratio": 0.8316}]},
                                "benchmarks": {"path": "/x/benchmarks.parquet", "thin": []}}})
        sev = {(c["dataset"], c["severity"]) for c in checks}
        self.assertIn(("ohlcv.parquet", "AMBER"), sev)
        self.assertIn(("(summary)", "OK"), sev)
        amber = next(c for c in checks if c["severity"] == "AMBER")
        self.assertIn("2026-07-16", amber["verdict"])
        self.assertIn("2973", amber["verdict"])

    def test_missing_report_is_informational_not_red(self):
        checks = self._run(None)
        self.assertEqual([c["severity"] for c in checks], ["OK"])
        self.assertIn("not run", checks[0]["verdict"])


if __name__ == "__main__":
    unittest.main()
