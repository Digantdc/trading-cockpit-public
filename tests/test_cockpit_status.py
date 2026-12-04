"""Unit tests for cockpit/ops_status.py (lane P2/T1b).

No network, no launchctl: subprocess is mocked where a function shells out,
and filesystem-facing helpers are exercised through temp fixture files. The
four areas the lane spec calls out explicitly each get their own TestCase:
next-fire computation, QA summary parsing, stale counting, and the logs
--errors/--n cap at 60 lines. A few cheap bonus cases cover the other pure
parsers (launchctl, markdown open-items, wrangler expiry) since they're pure
functions and cost little to pin down.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cockpit import ops_status as ops  # noqa: E402


# ---------------------------------------------------------------------------
# next_fire — weekday handling, SGT, single dict vs list-of-dicts
# ---------------------------------------------------------------------------
class NextFireTests(unittest.TestCase):
    # 2026-09-25 is a Friday (confirmed against the live system clock).
    FRIDAY_NOON = datetime(2026, 9, 25, 12, 54, tzinfo=ops.SGT)
    FRIDAY_NIGHT = datetime(2026, 9, 25, 22, 0, tzinfo=ops.SGT)

    def test_weekday_list_fires_later_today(self):
        # gap-style: Mon-Fri 21:00; it's Friday noon, so today's 21:00 is next.
        intervals = [{"Weekday": wd, "Hour": 21, "Minute": 0} for wd in range(1, 6)]
        nf = ops.next_fire(intervals, self.FRIDAY_NOON)
        self.assertEqual(nf, datetime(2026, 9, 25, 21, 0, tzinfo=ops.SGT))

    def test_weekday_list_rolls_to_next_monday(self):
        # Same schedule, but it's already past 21:00 Friday -> next is Monday.
        intervals = [{"Weekday": wd, "Hour": 21, "Minute": 0} for wd in range(1, 6)]
        nf = ops.next_fire(intervals, self.FRIDAY_NIGHT)
        self.assertEqual(nf, datetime(2026, 9, 28, 21, 0, tzinfo=ops.SGT))

    def test_missing_weekday_key_means_every_day(self):
        # close-style: two daily times, no Weekday key at all.
        intervals = [{"Hour": 6, "Minute": 15}, {"Hour": 8, "Minute": 15}]
        nf = ops.next_fire(intervals, self.FRIDAY_NOON)
        # both already passed today -> tomorrow's earliest (06:15)
        self.assertEqual(nf, datetime(2026, 9, 26, 6, 15, tzinfo=ops.SGT))

    def test_sunday_weekday_zero_is_normalised(self):
        # backup-style: single dict, Weekday 0 == Sunday (launchd convention).
        interval = {"Weekday": 0, "Hour": 14, "Minute": 0}
        nf = ops.next_fire(interval, self.FRIDAY_NOON)
        self.assertEqual(nf, datetime(2026, 9, 27, 14, 0, tzinfo=ops.SGT))  # the following Sunday

    def test_single_dict_and_list_are_equivalent(self):
        as_dict = {"Weekday": 1, "Hour": 9, "Minute": 0}
        as_list = [as_dict]
        self.assertEqual(ops.next_fire(as_dict, self.FRIDAY_NOON),
                          ops.next_fire(as_list, self.FRIDAY_NOON))

    def test_empty_or_none_returns_none(self):
        self.assertIsNone(ops.next_fire(None, self.FRIDAY_NOON))
        self.assertIsNone(ops.next_fire([], self.FRIDAY_NOON))
        self.assertIsNone(ops.next_fire({}, self.FRIDAY_NOON))


# ---------------------------------------------------------------------------
# summarize_qa — red/amber/ok + top-3 RED checks
# ---------------------------------------------------------------------------
class QaSummaryTests(unittest.TestCase):
    def test_counts_and_top_red_in_file_order(self):
        report = {
            "as_of": "2026-09-25",
            "summary": {"red": 2, "amber": 1, "ok": 5, "checks_run": 8},
            "checks": [
                {"id": "C1", "severity": "OK", "dataset": "x"},
                {"id": "C2", "severity": "RED", "dataset": "options.json"},
                {"id": "C9", "severity": "AMBER", "dataset": "y"},
                {"id": "C3", "severity": "RED", "dataset": "valuation.json"},
            ],
        }
        q = ops.summarize_qa(report)
        self.assertEqual((q["red"], q["amber"], q["ok"], q["checks_run"]), (2, 1, 5, 8))
        self.assertEqual([c["id"] for c in q["top_red"]], ["C2", "C3"])
        self.assertEqual(q["as_of"], "2026-09-25")

    def test_top_red_capped_at_three(self):
        checks = [{"id": f"C{i}", "severity": "RED", "dataset": "d"} for i in range(10)]
        report = {"summary": {"red": 10, "amber": 0, "ok": 0, "checks_run": 10}, "checks": checks}
        q = ops.summarize_qa(report)
        self.assertEqual([c["id"] for c in q["top_red"]], ["C0", "C1", "C2"])

    def test_missing_fields_default_safely(self):
        q = ops.summarize_qa({})
        self.assertEqual((q["red"], q["amber"], q["ok"], q["top_red"]), (0, 0, 0, []))
        self.assertIsNone(ops.summarize_qa(None)["as_of"])


# ---------------------------------------------------------------------------
# count_stale — dataset-freshness map -> (stale, oldest, newest)
# ---------------------------------------------------------------------------
class StaleCountTests(unittest.TestCase):
    def test_counts_entries_behind_latest(self):
        dates = {"a": "2026-09-25", "b": "2026-09-24", "c": "2026-09-15", "d": "2026-09-25"}
        stale, oldest, newest = ops.count_stale(dates, "2026-09-25")
        self.assertEqual(stale, 2)
        self.assertEqual(oldest, "2026-09-15")
        self.assertEqual(newest, "2026-09-25")

    def test_nothing_stale_when_all_current(self):
        dates = {"a": "2026-09-25", "b": "2026-09-25"}
        stale, _, _ = ops.count_stale(dates, "2026-09-25")
        self.assertEqual(stale, 0)

    def test_empty_dates(self):
        self.assertEqual(ops.count_stale({}, "2026-09-25"), (0, None, None))

    def test_no_latest_flags_nothing(self):
        # matches dataset_dates()'s own contract: latest="" only before any
        # session-setting file exists, in which case nothing is "behind" yet.
        stale, oldest, newest = ops.count_stale({"a": "2026-09-01"}, "")
        self.assertEqual(stale, 0)
        self.assertEqual((oldest, newest), ("2026-09-01", "2026-09-01"))


# ---------------------------------------------------------------------------
# filter_log_lines — the `logs` command's --errors / --n / 60-line cap
# ---------------------------------------------------------------------------
class FilterLogLinesTests(unittest.TestCase):
    def test_n_is_respected_under_the_cap(self):
        lines = [f"line {i}" for i in range(100)]
        out = ops.filter_log_lines(lines, errors_only=False, n=10)
        self.assertEqual(out, [f"line {i}" for i in range(90, 100)])

    def test_never_exceeds_60_even_when_n_is_huge(self):
        lines = [f"line {i}" for i in range(500)]
        out = ops.filter_log_lines(lines, errors_only=False, n=10_000)
        self.assertEqual(len(out), 60)
        self.assertEqual(out[0], "line 440")
        self.assertEqual(out[-1], "line 499")

    def test_errors_only_filters_then_caps(self):
        lines = ["ok"] * 100 + ["2026-09-25 ERROR boom"] * 3 + ["ok again"] * 5
        out = ops.filter_log_lines(lines, errors_only=True, n=40)
        self.assertEqual(len(out), 3)
        self.assertTrue(all("ERROR" in ln for ln in out))

    def test_errors_only_matches_platform_vocabulary(self):
        lines = ["fine", "ABORT: gateway not ready", "Traceback (most recent call last):",
                 "WARN: something", "still fine", "GATEWAY DOWN (…)"]
        out = ops.filter_log_lines(lines, errors_only=True, n=40)
        self.assertEqual(len(out), 4)

    def test_errors_only_none_found_returns_empty(self):
        out = ops.filter_log_lines(["all good", "still good"], errors_only=True, n=40)
        self.assertEqual(out, [])

    def test_zero_n_returns_empty(self):
        self.assertEqual(ops.filter_log_lines(["a", "b"], n=0), [])


# ---------------------------------------------------------------------------
# Bonus: other pure parsers (launchctl, markdown open-items, wrangler expiry)
# ---------------------------------------------------------------------------
class ParseLaunchctlListTests(unittest.TestCase):
    def test_parses_pid_status_label_columns(self):
        text = (
            "PID\tStatus\tLabel\n"
            "12345\t0\tcom.digant.sp500dashboard.web\n"
            "-\t1\tcom.digant.sp500dashboard.options\n"
        )
        out = ops.parse_launchctl_list(text)
        self.assertEqual(out["com.digant.sp500dashboard.options"], {"pid": "-", "status": "1"})
        self.assertEqual(out["com.digant.sp500dashboard.web"]["pid"], "12345")
        self.assertNotIn("PID", out)

    def test_ignores_malformed_lines(self):
        self.assertEqual(ops.parse_launchctl_list("not\tenough\ncols\there\ttoo\tmany\tcols"), {})
        self.assertEqual(ops.parse_launchctl_list(""), {})


class MarkdownParsingTests(unittest.TestCase):
    STATE_MD = """# PLATFORM_BACKEND_STATE

## Milestones
| M | Status | Notes |
|---|---|---|
| M0 kickoff | DONE 2026-09-25 | fine |
| M1 safety net | IN PROGRESS | |
| M2 token kit | TODO | |

## Owner steps
- [x] IB Gateway restarted (2026-09-25)
- [ ] Subscribe to the ntfy topic
- [ ] Cloudflare API token

## Next action
Do the thing. Then the other thing.
"""

    def test_open_milestones_and_owner_steps(self):
        out = ops.parse_platform_state(self.STATE_MD)
        self.assertEqual(out["milestones_open"], ["M1 safety net IN PROGRESS", "M2 token kit TODO"])
        self.assertEqual(out["owner_steps_open"],
                          ["Subscribe to the ntfy topic", "Cloudflare API token"])
        self.assertIn("Do the thing", out["next_action"])

    def test_approvals_skips_placeholder_row(self):
        text = (
            "| id | Change | Review on localhost | Switch | Status |\n"
            "|---|---|---|---|---|\n"
            "| — | (none yet) | | | |\n"
        )
        self.assertEqual(ops.parse_approvals(text), [])

    def test_approvals_real_row_keeps_status_column(self):
        text = "| A1 | new tab | localhost:8797 | flag FOO=1 | pending |\n"
        self.assertEqual(ops.parse_approvals(text), ["A1: new tab [pending]"])

    def test_wrangler_expiry_field_only(self):
        text = ('oauth_token = "should-never-be-returned"\n'
                'expiration_time = "2026-09-25T05:22:31.798Z"\n'
                'refresh_token = "also-never"\n')
        self.assertEqual(ops.wrangler_expiry_from_text(text), "2026-09-25T05:22:31.798Z")
        self.assertNotIn("should-never-be-returned", ops.wrangler_expiry_from_text(text))

    def test_wrangler_expiry_missing_field(self):
        self.assertIsNone(ops.wrangler_expiry_from_text("no such field here"))
        self.assertIsNone(ops.wrangler_expiry_from_text(""))


# ---------------------------------------------------------------------------
# Subprocess-touching helpers — subprocess.run is mocked, nothing real runs.
# ---------------------------------------------------------------------------
class SubprocessMockedTests(unittest.TestCase):
    @mock.patch("cockpit.ops_status.subprocess.run")
    def test_port_listening_true_on_lsof_output(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="COMMAND PID USER ... TCP *:4001 (LISTEN)\n", stderr="")
        self.assertTrue(ops.port_listening(4001))

    @mock.patch("cockpit.ops_status.subprocess.run")
    def test_port_listening_false_when_lsof_finds_nothing(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="")
        self.assertFalse(ops.port_listening(4001))

    @mock.patch("cockpit.ops_status.subprocess.run", side_effect=OSError("no lsof on PATH"))
    def test_port_listening_never_raises(self, _mock_run):
        self.assertIsNone(ops.port_listening(4001))

    @mock.patch("cockpit.ops_status.subprocess.run")
    def test_tail_lines_shells_out_to_tail(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(args=[], returncode=0, stdout="a\nb\nc\n", stderr="")
        out = ops.tail_lines("/some/path.log", 3)
        self.assertEqual(out, ["a", "b", "c"])
        called_argv = mock_run.call_args[0][0]
        self.assertEqual(called_argv[0], "tail")
        self.assertIn("-n", called_argv)
        self.assertIn("/some/path.log", called_argv)

    @mock.patch("cockpit.ops_status.subprocess.run", side_effect=OSError("boom"))
    def test_tail_lines_never_raises(self, _mock_run):
        self.assertEqual(ops.tail_lines("/nope", 10), [])

    @mock.patch("cockpit.ops_status.subprocess.run")
    def test_launchctl_snapshot_uses_launchctl_list(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="1\t0\tcom.digant.sp500dashboard.gap\n", stderr="")
        snap = ops.launchctl_snapshot()
        self.assertEqual(snap["com.digant.sp500dashboard.gap"]["status"], "0")
        called_argv = mock_run.call_args[0][0]
        self.assertEqual(called_argv, ["launchctl", "list"])


# ---------------------------------------------------------------------------
# summarize_tail / summarize_model_tail — the per-group log classifiers
# ---------------------------------------------------------------------------
class SummarizeTailTests(unittest.TestCase):
    def test_abort_is_red(self):
        sev, note = ops.summarize_tail(["run started", "ABORT: Gateway not ready — nothing fetched"])
        self.assertEqual(sev, "red")
        self.assertIn("ABORT", note)

    def test_done_marker_is_green(self):
        sev, _ = ops.summarize_tail(["deploying...", "=== run_gap done ==="])
        self.assertEqual(sev, "green")

    def test_warn_without_abort_is_amber(self):
        sev, _ = ops.summarize_tail(["WARN: 59 warnings this run", "finished"])
        self.assertEqual(sev, "amber")

    def test_empty_tail_is_amber_not_a_crash(self):
        sev, note = ops.summarize_tail([])
        self.assertEqual(sev, "amber")
        self.assertTrue(note)

    def test_model_tail_reads_monitor_verdict_and_rc(self):
        lines = ["2026-09-25 09:53:04 end rc=0",
                 "monitor 2026-09-24: GREEN | scored 2902 eligible 2273 outcomes {} alerts []"]
        sev, note = ops.summarize_model_tail(lines)
        self.assertEqual(sev, "green")
        self.assertIn("GREEN", note)
        self.assertIn("rc=0", note)

    def test_model_tail_nonzero_rc_forces_red_even_if_green_verdict(self):
        lines = ["monitor 2026-09-24: GREEN | outcomes {} alerts []", "end rc=1"]
        sev, _ = ops.summarize_model_tail(lines)
        self.assertEqual(sev, "red")

    def test_model_tail_handles_hh_mm_timestamp_after_monitor_global(self):
        # regression: an early regex used [^:]* and choked on the colon inside
        # "10:11" in "monitor global 2026-09-24 10:11: GREEN | ..." (m022g).
        lines = ["monitor global 2026-09-24 10:11: GREEN | Australia n=144 ...", "end rc=0"]
        sev, note = ops.summarize_model_tail(lines)
        self.assertEqual(sev, "green")
        self.assertIn("GREEN", note)

    def test_tail_prefers_signal_line_over_trailing_json_brace(self):
        # regression: cron_options.log's abort blocks end with a pretty-printed
        # JSON dict, so the literal last line is just "}" — not useful as a note.
        lines = [
            '=== options run (US session 2026-09-24) 2026-09-25 05:30:02 +08 ===',
            "ABORT: Gateway not ready — nothing fetched, live snapshot untouched",
            "  {",
            '   "verdict": "DOWN",',
            "  }",
        ]
        sev, note = ops.summarize_tail(lines)
        self.assertEqual(sev, "red")
        self.assertIn("ABORT", note)


class ReadPlistCalendarFallbackTests(unittest.TestCase):
    """The close.plist on this Mac has a literal '--' inside an XML comment
    (from a 2026-09-05 note mentioning 'run_picks.sh --market=US'), which is
    illegal XML — expat/plistlib reject it, but PlistBuddy and launchd both
    tolerate it. read_plist_calendar must fall back to PlistBuddy so next-fire
    still works against the real file, not the file as strict XML wants it."""

    def test_plistbuddy_fallback_parses_array_of_dicts(self):
        buddy_output = (
            "Array {\n"
            "    Dict {\n"
            "        Weekday = 1\n"
            "        Hour = 21\n"
            "        Minute = 0\n"
            "    }\n"
            "    Dict {\n"
            "        Weekday = 2\n"
            "        Hour = 21\n"
            "        Minute = 0\n"
            "    }\n"
            "}\n"
        )
        parsed = ops._parse_plistbuddy_calendar(buddy_output)
        self.assertEqual(parsed, [{"Weekday": 1, "Hour": 21, "Minute": 0},
                                   {"Weekday": 2, "Hour": 21, "Minute": 0}])

    def test_plistbuddy_fallback_parses_bare_dict(self):
        buddy_output = "Dict {\n    Weekday = 0\n    Hour = 14\n    Minute = 0\n}\n"
        self.assertEqual(ops._parse_plistbuddy_calendar(buddy_output),
                          [{"Weekday": 0, "Hour": 14, "Minute": 0}])

    def test_plistbuddy_does_not_exist_returns_none(self):
        self.assertIsNone(ops._parse_plistbuddy_calendar(
            'Print: Entry, ":StartCalendarInterval", Does Not Exist\n'))

    def setUp(self):
        # the real state/launchd_tz.json on this Mac would answer first
        patcher = mock.patch("cockpit.ops_status._tz_canonical", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    @mock.patch("cockpit.ops_status.read_plist",
                return_value={"StartCalendarInterval": {"Hour": 3, "Minute": 45}})
    def test_tz_sync_canonical_wins_over_rendered_plist(self, _mock_read_plist):
        with mock.patch("cockpit.ops_status._tz_canonical",
                        return_value=[{"Hour": 6, "Minute": 15}]):
            self.assertEqual(ops.read_plist_calendar("com.digant.sp500dashboard.close"),
                             [{"Hour": 6, "Minute": 15}])

    @mock.patch("cockpit.ops_status.read_plist", return_value=None)
    @mock.patch("cockpit.ops_status.subprocess.run")
    def test_falls_back_to_plistbuddy_when_plistlib_fails(self, mock_run, _mock_read_plist):
        mock_run.return_value = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout="Dict {\n    Weekday = 0\n    Hour = 14\n    Minute = 0\n}\n", stderr="")
        result = ops.read_plist_calendar("com.digant.backup.weekly")
        self.assertEqual(result, [{"Weekday": 0, "Hour": 14, "Minute": 0}])
        called_argv = mock_run.call_args[0][0]
        self.assertIn("PlistBuddy", called_argv[0])

    @mock.patch("cockpit.ops_status.read_plist",
                return_value={"StartCalendarInterval": {"Hour": 6, "Minute": 15}})
    @mock.patch("cockpit.ops_status.subprocess.run")
    def test_skips_plistbuddy_when_plistlib_succeeds(self, mock_run, _mock_read_plist):
        result = ops.read_plist_calendar("com.digant.sp500dashboard.close")
        self.assertEqual(result, {"Hour": 6, "Minute": 15})
        mock_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
