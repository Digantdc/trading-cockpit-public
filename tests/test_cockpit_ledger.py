"""Locks down cockpit/ledger.py — the run/stage history sqlite the runner
writes and `cockpit.ledger`/ops_status read back. Every Ledger in this file
is opened against a per-test temp-dir sqlite file (db_path=...), never
state/ledger.sqlite.

REAL FUNCTIONS UNDER TEST: Ledger (start/end run+stage, last_runs,
stages_for_run, missed_runs) and the pure expected_fire_times helper.
"""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cockpit import ledger as ledger_mod  # noqa: E402
from cockpit.ledger import Ledger, expected_fire_times  # noqa: E402

SGT = ZoneInfo("Asia/Singapore")


class LedgerTestCase(unittest.TestCase):
    """Base class: every Ledger lives in a per-test temp dir."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "ledger.sqlite"
        self.led = Ledger(db_path=self.db_path)
        self.addCleanup(self.led.close)


class RunRoundTripTests(LedgerTestCase):
    def test_start_run_creates_running_row(self):
        run_id = self.led.start_run("close", trigger="manual")
        rows = self.led.last_runs("close", n=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["run_id"], run_id)
        self.assertEqual(rows[0]["status"], "running")
        self.assertIsNone(rows[0]["ended"])
        self.assertIsNone(rows[0]["rc"])
        self.assertEqual(rows[0]["trigger"], "manual")

    def test_end_run_sets_ended_rc_status(self):
        run_id = self.led.start_run("close")
        self.led.end_run(run_id, rc=0, status="ok")
        rows = self.led.last_runs("close", n=1)
        self.assertEqual(rows[0]["rc"], 0)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertIsNotNone(rows[0]["ended"])

    def test_last_runs_isolates_by_group(self):
        self.led.start_run("close")
        self.led.start_run("options")
        self.assertEqual(len(self.led.last_runs("close", n=10)), 1)
        self.assertEqual(len(self.led.last_runs("options", n=10)), 1)
        self.assertEqual(self.led.last_runs("gap", n=10), [])

    def test_last_runs_orders_desc_and_respects_n(self):
        stamps = [
            "2026-01-01T00:00:00+08:00",
            "2026-01-01T01:00:00+08:00",
            "2026-01-01T02:00:00+08:00",
        ]
        run_ids = []
        with mock.patch.object(ledger_mod, "_now_iso", side_effect=stamps):
            for _ in stamps:
                run_ids.append(self.led.start_run("close"))
        rows = self.led.last_runs("close", n=2)
        self.assertEqual([r["run_id"] for r in rows], [run_ids[2], run_ids[1]])


class StageRoundTripTests(LedgerTestCase):
    def test_start_end_stage_round_trip(self):
        run_id = self.led.start_run("close")
        self.led.start_stage(run_id, "fetch_indices")
        self.led.end_stage(run_id, "fetch_indices", rc=0, status="ok", log_path="logs/x.log")
        rows = self.led.stages_for_run(run_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["stage_id"], "fetch_indices")
        self.assertEqual(rows[0]["rc"], 0)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(rows[0]["log_path"], "logs/x.log")
        self.assertEqual(rows[0]["attempt"], 1)

    def test_retries_produce_separate_attempt_rows(self):
        run_id = self.led.start_run("close")
        self.led.start_stage(run_id, "fetch_indices", attempt=1)
        self.led.end_stage(run_id, "fetch_indices", rc=1, status="failed", attempt=1)
        self.led.start_stage(run_id, "fetch_indices", attempt=2)
        self.led.end_stage(run_id, "fetch_indices", rc=0, status="ok", attempt=2)
        rows = self.led.stages_for_run(run_id)
        self.assertEqual(len(rows), 2)
        statuses = {r["attempt"]: r["status"] for r in rows}
        self.assertEqual(statuses, {1: "failed", 2: "ok"})

    def test_stages_for_run_empty_for_unknown_run(self):
        self.assertEqual(self.led.stages_for_run("no-such-run"), [])


class ExpectedFireTimesTests(unittest.TestCase):
    """Pure function — no ledger/db access. `wd` is always derived from the
    chosen date via the SAME (weekday()+1)%7 rule the implementation uses,
    so these tests never depend on which real weekday 2026-01-05 falls on."""

    def test_matches_only_configured_weekday_and_time(self):
        since = datetime(2026, 1, 5, 0, 0, tzinfo=SGT)
        until = datetime(2026, 1, 5, 23, 59, tzinfo=SGT)
        wd = (since.weekday() + 1) % 7
        schedule = [{"tz": "Asia/Singapore", "weekdays": [wd], "times": ["06:15"]}]
        out = expected_fire_times(schedule, since, until)
        self.assertEqual(out, [datetime(2026, 1, 5, 6, 15, tzinfo=SGT)])

    def test_excludes_other_weekdays(self):
        since = datetime(2026, 1, 5, 0, 0, tzinfo=SGT)
        until = datetime(2026, 1, 5, 23, 59, tzinfo=SGT)
        wd = (since.weekday() + 1) % 7
        other_wd = (wd + 1) % 7
        schedule = [{"tz": "Asia/Singapore", "weekdays": [other_wd], "times": ["06:15"]}]
        self.assertEqual(expected_fire_times(schedule, since, until), [])

    def test_multiple_times_same_day_sorted(self):
        since = datetime(2026, 1, 5, 0, 0, tzinfo=SGT)
        until = datetime(2026, 1, 5, 23, 59, tzinfo=SGT)
        wd = (since.weekday() + 1) % 7
        schedule = [{"tz": "Asia/Singapore", "weekdays": [wd], "times": ["08:15", "06:15", "07:15"]}]
        out = expected_fire_times(schedule, since, until)
        self.assertEqual([d.strftime("%H:%M") for d in out], ["06:15", "07:15", "08:15"])

    def test_empty_schedule_returns_empty(self):
        since = datetime(2026, 1, 5, tzinfo=SGT)
        until = datetime(2026, 1, 6, tzinfo=SGT)
        self.assertEqual(expected_fire_times([], since, until), [])

    def test_spans_multiple_days(self):
        since = datetime(2026, 1, 5, 0, 0, tzinfo=SGT)
        until = datetime(2026, 1, 12, 23, 59, tzinfo=SGT)  # exactly one week later, same weekday
        wd = (since.weekday() + 1) % 7
        schedule = [{"tz": "Asia/Singapore", "weekdays": [wd], "times": ["06:15"]}]
        out = expected_fire_times(schedule, since, until)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0].date(), since.date())
        self.assertEqual((out[1].date() - out[0].date()).days, 7)


class MissedRunsTests(LedgerTestCase):
    def _schedule(self, since):
        wd = (since.weekday() + 1) % 7
        return [{"tz": "Asia/Singapore", "weekdays": [wd], "times": ["06:15"]}]

    def test_missed_when_no_run_recorded(self):
        since = datetime(2026, 1, 5, 0, 0, tzinfo=SGT)
        until = datetime(2026, 1, 5, 23, 59, tzinfo=SGT)
        missed = self.led.missed_runs("close", self._schedule(since), since=since, until=until)
        self.assertEqual(missed, [datetime(2026, 1, 5, 6, 15, tzinfo=SGT).isoformat()])

    def test_not_missed_when_run_within_tolerance(self):
        since = datetime(2026, 1, 5, 0, 0, tzinfo=SGT)
        until = datetime(2026, 1, 5, 23, 59, tzinfo=SGT)
        fire = datetime(2026, 1, 5, 6, 15, tzinfo=SGT)
        actual_start = (fire + timedelta(minutes=20)).isoformat(timespec="seconds")
        with mock.patch.object(ledger_mod, "_now_iso", return_value=actual_start):
            self.led.start_run("close")
        missed = self.led.missed_runs("close", self._schedule(since), since=since, until=until,
                                      tolerance_minutes=45)
        self.assertEqual(missed, [])

    def test_missed_when_run_outside_tolerance(self):
        since = datetime(2026, 1, 5, 0, 0, tzinfo=SGT)
        until = datetime(2026, 1, 5, 23, 59, tzinfo=SGT)
        fire = datetime(2026, 1, 5, 6, 15, tzinfo=SGT)
        actual_start = (fire + timedelta(hours=3)).isoformat(timespec="seconds")
        with mock.patch.object(ledger_mod, "_now_iso", return_value=actual_start):
            self.led.start_run("close")
        missed = self.led.missed_runs("close", self._schedule(since), since=since, until=until,
                                      tolerance_minutes=45)
        self.assertEqual(missed, [fire.isoformat()])

    def test_no_schedule_returns_empty(self):
        since = datetime(2026, 1, 5, tzinfo=SGT)
        self.assertEqual(self.led.missed_runs("optionswatch", [], since=since), [])

    def test_other_groups_runs_do_not_count_toward_missed(self):
        since = datetime(2026, 1, 5, 0, 0, tzinfo=SGT)
        until = datetime(2026, 1, 5, 23, 59, tzinfo=SGT)
        fire_iso = datetime(2026, 1, 5, 6, 15, tzinfo=SGT).isoformat(timespec="seconds")
        with mock.patch.object(ledger_mod, "_now_iso", return_value=fire_iso):
            self.led.start_run("options")  # a different group's run at the exact fire time
        missed = self.led.missed_runs("close", self._schedule(since), since=since, until=until)
        self.assertEqual(missed, [datetime(2026, 1, 5, 6, 15, tzinfo=SGT).isoformat()])


if __name__ == "__main__":
    unittest.main()
