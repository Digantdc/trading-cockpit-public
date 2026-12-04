"""Unit tests for cockpit/tokens.py: IET math, message.id dedupe, tool-result
categorisation and since/week grouping — all on synthetic JSONL written to a
temp directory. No network, no real ~/.claude/projects read (PROJECTS_DIR is
never referenced directly; run() takes an explicit directory)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cockpit import tokens  # noqa: E402


def usage(input_tokens=0, output_tokens=0, cache_creation_input_tokens=0, cache_read_input_tokens=0):
    return {"input_tokens": input_tokens, "output_tokens": output_tokens,
            "cache_creation_input_tokens": cache_creation_input_tokens,
            "cache_read_input_tokens": cache_read_input_tokens}


def assistant(mid, ts, session_id, is_sidechain=False, use=None, tool_uses=()):
    content = []
    for tid, name, tinput in tool_uses:
        content.append({"type": "tool_use", "id": tid, "name": name, "input": tinput})
    return {"type": "assistant", "timestamp": ts, "sessionId": session_id,
            "isSidechain": is_sidechain,
            "message": {"id": mid, "usage": use or usage(), "content": content}}


def tool_result(tid, ts, session_id, is_sidechain=False):
    return {"type": "user", "timestamp": ts, "sessionId": session_id,
            "isSidechain": is_sidechain,
            "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}}


def write_jsonl(path: Path, records):
    with path.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")


class IetMathTests(unittest.TestCase):
    def test_formula(self):
        u = usage(input_tokens=100, output_tokens=10, cache_creation_input_tokens=20, cache_read_input_tokens=50)
        # 100 + 1.25*20 + 0.1*50 + 5*10 = 100 + 25 + 5 + 50 = 180
        self.assertAlmostEqual(tokens.iet(u), 180.0)

    def test_missing_fields_default_to_zero(self):
        self.assertEqual(tokens.iet({}), 0.0)

    def test_non_numeric_fields_do_not_raise(self):
        self.assertEqual(tokens.iet({"input_tokens": None, "output_tokens": "x"}), 0.0)

    def test_output_dominates(self):
        self.assertEqual(tokens.iet(usage(output_tokens=1)), 5.0)
        self.assertEqual(tokens.iet(usage(cache_read_input_tokens=1)), 0.1)


class IsoWeekTests(unittest.TestCase):
    def test_matches_stdlib_isocalendar(self):
        d = date(2026, 7, 1)
        y, w, _ = d.isocalendar()
        expected = f"{y}-W{w:02d}"
        self.assertEqual(tokens.iso_week("2026-07-01T10:00:00.000Z"), expected)

    def test_none_on_empty(self):
        self.assertIsNone(tokens.iso_week(""))
        self.assertIsNone(tokens.iso_week(None))

    def test_none_on_garbage(self):
        self.assertIsNone(tokens.iso_week("not-a-timestamp"))


class CategorizeTests(unittest.TestCase):
    def test_cockpit_cli_beats_status_and_pipeline(self):
        # Contains both "status" and "bin/cockpit" — cockpit CLI must win
        # (it is checked first, precisely so adoption isn't undercounted).
        cat = tokens.categorize("Bash", {"command": "bin/cockpit status"})
        self.assertEqual(cat, tokens.CAT_COCKPIT_CLI)

    def test_module_invocation_form_also_counts(self):
        cat = tokens.categorize("Bash", {"command": "python3 -m cockpit.verify --base localhost:8799"})
        self.assertEqual(cat, tokens.CAT_COCKPIT_CLI)

    def test_app_js_navigation(self):
        cat = tokens.categorize("Read", {"file_path": "/repo/web/app.js"})
        self.assertEqual(cat, tokens.CAT_APP_JS)

    def test_data_file_inspection(self):
        cat = tokens.categorize("Grep", {"pattern": "foo", "path": "web/data/home.json"})
        self.assertEqual(cat, tokens.CAT_DATA_FILE)

    def test_web_research(self):
        self.assertEqual(tokens.categorize("WebSearch", {"query": "x"}), tokens.CAT_WEB_RESEARCH)
        self.assertEqual(tokens.categorize("WebFetch", {"url": "https://x"}), tokens.CAT_WEB_RESEARCH)

    def test_mcp(self):
        cat = tokens.categorize("mcp__ibkr__get_portfolio", {})
        self.assertEqual(cat, tokens.CAT_MCP)

    def test_agent_launch(self):
        self.assertEqual(tokens.categorize("Agent", {"description": "x"}), tokens.CAT_AGENT)
        self.assertEqual(tokens.categorize("Task", {"description": "x"}), tokens.CAT_AGENT)

    def test_pipeline_run(self):
        cat = tokens.categorize("Bash", {"command": "python3 pipeline/engine_gap.py"})
        self.assertEqual(cat, tokens.CAT_PIPELINE)

    def test_status_check(self):
        cat = tokens.categorize("Bash", {"command": "launchctl list | grep digant"})
        self.assertEqual(cat, tokens.CAT_STATUS)

    def test_other_exploration_fallback(self):
        cat = tokens.categorize("Read", {"file_path": "README.md"})
        self.assertEqual(cat, tokens.CAT_OTHER)


class ProcessFileEndToEndTests(unittest.TestCase):
    """One synthetic session file exercising dedupe, main/subagent split,
    per-session/per-week grouping and category counts together."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _write(self, name, records):
        write_jsonl(self.dir / name, records)

    def test_dedupes_by_message_id(self):
        u = usage(input_tokens=100, output_tokens=10, cache_creation_input_tokens=20, cache_read_input_tokens=50)
        recs = [
            assistant("m1", "2026-07-01T10:00:00.000Z", "sess1", use=u),
            assistant("m1", "2026-07-01T10:00:00.500Z", "sess1", use=u),  # duplicate id, streamed re-write
        ]
        self._write("sess1.jsonl", recs)
        agg, _ = tokens.run(self.dir)
        self.assertEqual(agg.main["n"], 1)          # counted once, not twice
        self.assertAlmostEqual(agg.main["iet"], 180.0)
        self.assertEqual(agg.main["input"], 100)

    def test_main_vs_subagent_split(self):
        recs = [
            assistant("m1", "2026-07-01T10:00:00.000Z", "sess1", is_sidechain=False, use=usage(input_tokens=10)),
            assistant("m2", "2026-07-01T10:01:00.000Z", "sess1", is_sidechain=True, use=usage(input_tokens=1000)),
        ]
        self._write("sess1.jsonl", recs)
        agg, _ = tokens.run(self.dir)
        self.assertEqual(agg.main["n"], 1)
        self.assertEqual(agg.subagent["n"], 1)
        self.assertEqual(agg.main["input"], 10)
        self.assertEqual(agg.subagent["input"], 1000)

    def test_tool_result_categorised_via_paired_tool_use(self):
        recs = [
            assistant("m1", "2026-07-01T10:00:00.000Z", "sess1",
                       tool_uses=[("t1", "Bash", {"command": "bin/cockpit status"}),
                                  ("t2", "Read", {"file_path": "web/app.js"})]),
            tool_result("t1", "2026-07-01T10:00:01.000Z", "sess1"),
            tool_result("t2", "2026-07-01T10:00:02.000Z", "sess1"),
        ]
        self._write("sess1.jsonl", recs)
        agg, _ = tokens.run(self.dir)
        self.assertEqual(agg.tool_categories[tokens.CAT_COCKPIT_CLI], 1)
        self.assertEqual(agg.tool_categories[tokens.CAT_APP_JS], 1)

    def test_duplicate_tool_result_counted_once(self):
        recs = [
            assistant("m1", "2026-07-01T10:00:00.000Z", "sess1",
                       tool_uses=[("t1", "Bash", {"command": "bin/cockpit status"})]),
            tool_result("t1", "2026-07-01T10:00:01.000Z", "sess1"),
            tool_result("t1", "2026-07-01T10:00:01.500Z", "sess1"),  # duplicate, same tool_use_id
        ]
        self._write("sess1.jsonl", recs)
        agg, _ = tokens.run(self.dir)
        self.assertEqual(agg.tool_categories[tokens.CAT_COCKPIT_CLI], 1)

    def test_per_session_totals_combine_main_and_subagent(self):
        recs = [
            assistant("m1", "2026-07-01T10:00:00.000Z", "sessA", is_sidechain=False, use=usage(input_tokens=10)),
            assistant("m2", "2026-07-01T10:01:00.000Z", "sessA", is_sidechain=True, use=usage(input_tokens=20)),
            assistant("m3", "2026-07-01T10:02:00.000Z", "sessB", is_sidechain=False, use=usage(input_tokens=1)),
        ]
        self._write("sess1.jsonl", recs)
        agg, _ = tokens.run(self.dir)
        by_id = dict(agg.per_session)
        self.assertAlmostEqual(by_id["sessA"]["iet"], 30.0)
        self.assertAlmostEqual(by_id["sessA"]["main_iet"], 10.0)
        self.assertAlmostEqual(by_id["sessA"]["subagent_iet"], 20.0)
        self.assertAlmostEqual(by_id["sessB"]["iet"], 1.0)
        top = agg.top_sessions(1)
        self.assertEqual(top[0][0], "sessA")   # ranked above sessB

    def test_per_week_groups_across_files_and_counts_unique_sessions(self):
        wk1 = "2026-07-01T10:00:00.000Z"    # week A
        wk2 = "2026-07-09T10:00:00.000Z"    # a different ISO week
        recs = [
            assistant("m1", wk1, "sessA", use=usage(input_tokens=10)),
            assistant("m2", wk1, "sessB", use=usage(input_tokens=10)),
            assistant("m3", wk2, "sessA", use=usage(input_tokens=10)),
        ]
        self._write("sess1.jsonl", recs)
        agg, _ = tokens.run(self.dir)
        table = dict(agg.weekly_table())
        week1 = tokens.iso_week(wk1)
        week2 = tokens.iso_week(wk2)
        self.assertNotEqual(week1, week2)
        self.assertEqual(table[week1]["n_sessions"], 2)   # sessA + sessB
        self.assertEqual(table[week2]["n_sessions"], 1)   # sessA again

    def test_since_filters_out_earlier_records(self):
        recs = [
            assistant("m1", "2026-06-01T10:00:00.000Z", "sess1", use=usage(input_tokens=999)),
            assistant("m2", "2026-07-15T10:00:00.000Z", "sess1", use=usage(input_tokens=1)),
        ]
        self._write("sess1.jsonl", recs)
        agg, _ = tokens.run(self.dir, since="2026-07-01")
        self.assertEqual(agg.main["n"], 1)
        self.assertEqual(agg.main["input"], 1)

    def test_journal_style_lines_are_skipped_without_raising(self):
        # Real workflow journal.jsonl lines have no "message"/"usage" at all.
        path = self.dir / "wf_journal.jsonl"
        with path.open("w", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "started", "key": "abc", "agentId": "xyz"}) + "\n")
        agg, _ = tokens.run(self.dir)
        self.assertEqual(agg.main["n"], 0)
        self.assertEqual(agg.files_scanned, 1)

    def test_blank_and_malformed_lines_are_skipped(self):
        path = self.dir / "sess1.jsonl"
        with path.open("w", encoding="utf-8") as fh:
            fh.write("\n")
            fh.write("{not valid json\n")
            fh.write(json.dumps(assistant("m1", "2026-07-01T10:00:00.000Z", "sess1",
                                           use=usage(input_tokens=5))) + "\n")
        agg, _ = tokens.run(self.dir)
        self.assertEqual(agg.main["n"], 1)
        self.assertEqual(agg.main["input"], 5)

    def test_nested_subagent_file_is_discovered_and_marked_subagent(self):
        sub_dir = self.dir / "sess1" / "subagents"
        sub_dir.mkdir(parents=True)
        write_jsonl(sub_dir / "agent-abc.jsonl", [
            assistant("m1", "2026-07-01T10:00:00.000Z", "sess1", is_sidechain=True, use=usage(input_tokens=7)),
        ])
        agg, _ = tokens.run(self.dir)
        self.assertEqual(agg.subagent["n"], 1)
        self.assertEqual(agg.subagent["input"], 7)


class FileMayHaveSinceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "f.jsonl"
        self.path.write_text("{}\n")

    def test_none_since_always_true(self):
        self.assertTrue(tokens._file_may_have_since(self.path, None))

    def test_old_mtime_before_since_is_skipped(self):
        old = datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp()
        os.utime(self.path, (old, old))
        since_dt = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertFalse(tokens._file_may_have_since(self.path, since_dt))

    def test_recent_mtime_after_since_is_kept(self):
        since_dt = datetime(2020, 1, 1, tzinfo=timezone.utc)
        self.assertTrue(tokens._file_may_have_since(self.path, since_dt))


class MainCliTests(unittest.TestCase):
    def test_bad_since_format_returns_2(self):
        rc = tokens.main(["--since", "not-a-date"])
        self.assertEqual(rc, 2)

    def test_missing_projects_dir_returns_2(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "does-not-exist"
            with patch.object(tokens, "PROJECTS_DIR", missing):
                rc = tokens.main([])
        self.assertEqual(rc, 2)

    def test_runs_end_to_end_against_a_temp_projects_dir(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            write_jsonl(d / "sess1.jsonl", [
                assistant("m1", "2026-07-01T10:00:00.000Z", "sess1", use=usage(input_tokens=5),
                          tool_uses=[("t1", "Bash", {"command": "bin/cockpit brief"})]),
                tool_result("t1", "2026-07-01T10:00:01.000Z", "sess1"),
            ])
            with patch.object(tokens, "PROJECTS_DIR", d):
                rc = tokens.main([])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
