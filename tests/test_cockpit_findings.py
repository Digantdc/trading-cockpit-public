"""Tests for cockpit/findings.py — the docs/findings.jsonl query layer.

REAL FUNCTIONS UNDER TEST: load, search, validate, facts_main. The validator
and loader tests run against the REAL docs/findings.jsonl (read-only, no
mocking) so a broken hand-edit of the real data fails this suite, not just a
manual check. Filtering-logic tests use a small synthetic row list so they
don't depend on today's data. No network, no writes.
"""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cockpit import findings  # noqa: E402


class ValidateRealFileTests(unittest.TestCase):
    """The real docs/findings.jsonl must always pass its own validator."""

    def test_real_file_is_valid(self):
        errors = findings.validate()
        self.assertEqual(errors, [], msg="\n".join(errors))

    def test_real_file_has_25_to_40_rows(self):
        rows = findings.load()
        self.assertGreaterEqual(len(rows), 25)
        self.assertLessEqual(len(rows), 40)

    def test_real_file_covers_every_verdict(self):
        rows = findings.load()
        seen = {r["verdict"] for r in rows}
        self.assertEqual(seen, findings.VERDICTS)

    def test_real_file_ids_are_unique(self):
        rows = findings.load()
        ids = [r["id"] for r in rows]
        self.assertEqual(len(ids), len(set(ids)))


class ValidateSyntheticTests(unittest.TestCase):
    """validate() against small hand-built files, isolated from the real one."""

    def _write(self, tmpdir, text):
        p = Path(tmpdir) / "f.jsonl"
        p.write_text(text, encoding="utf-8")
        return p

    def test_missing_file(self):
        errors = findings.validate(Path(tempfile.gettempdir()) / "does-not-exist-cockpit-findings.jsonl")
        self.assertEqual(len(errors), 1)
        self.assertIn("not found", errors[0])

    def test_bad_json_line(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, '{"id": "x", not json}\n')
            errors = findings.validate(p)
            self.assertTrue(any("invalid JSON" in e for e in errors))

    def test_missing_keys(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, json.dumps({"id": "x", "claim": "c"}) + "\n")
            errors = findings.validate(p)
            self.assertTrue(any("missing keys" in e for e in errors))

    def test_bad_verdict(self):
        with tempfile.TemporaryDirectory() as d:
            row = {k: "x" for k in findings.REQUIRED_KEYS}
            row["topics"] = ["a"]
            row["verdict"] = "maybe"
            p = self._write(d, json.dumps(row) + "\n")
            errors = findings.validate(p)
            self.assertTrue(any("not in" in e for e in errors))

    def test_topics_must_be_list(self):
        with tempfile.TemporaryDirectory() as d:
            row = {k: "x" for k in findings.REQUIRED_KEYS}
            row["topics"] = "not-a-list"
            row["verdict"] = "validated"
            p = self._write(d, json.dumps(row) + "\n")
            errors = findings.validate(p)
            self.assertTrue(any("topics must be a list" in e for e in errors))

    def test_duplicate_id(self):
        with tempfile.TemporaryDirectory() as d:
            row = {k: "x" for k in findings.REQUIRED_KEYS}
            row["topics"] = ["a"]
            row["verdict"] = "validated"
            text = json.dumps(row) + "\n" + json.dumps(row) + "\n"
            p = self._write(d, text)
            errors = findings.validate(p)
            self.assertTrue(any("duplicate id" in e for e in errors))

    def test_valid_file_has_no_errors(self):
        with tempfile.TemporaryDirectory() as d:
            row = {
                "id": "t1", "topics": ["gap"], "claim": "c", "metric": "m",
                "value": 1, "n": 1, "window": "w", "test": "t",
                "verdict": "validated", "date": "2026-01-01", "source": "s",
            }
            p = self._write(d, json.dumps(row) + "\n")
            self.assertEqual(findings.validate(p), [])

    def test_empty_file_reports_no_data_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, "\n\n")
            errors = findings.validate(p)
            self.assertTrue(any("no data rows" in e for e in errors))


class SearchTests(unittest.TestCase):
    """search()/_matches() against a small synthetic row set, so the
    filtering LOGIC is what's tested, not today's data."""

    def setUp(self):
        self.rows = [
            {"id": "a", "topics": ["gap", "technical-analysis"], "claim": "Gap down reversal band",
             "metric": "m1", "value": 1, "n": 1, "window": "w", "test": "t",
             "verdict": "validated", "date": "2026-08-15", "source": "s"},
            {"id": "b", "topics": ["gap"], "claim": "Gap up fade no edge",
             "metric": "m2", "value": 2, "n": 1, "window": "w", "test": "t",
             "verdict": "rejected", "date": "2026-08-16", "source": "s"},
            {"id": "c", "topics": ["options", "iv"], "claim": "IV crush recovers",
             "metric": "m3", "value": 3, "n": 1, "window": "w", "test": "t",
             "verdict": "descriptive", "date": "2026-06-30", "source": "s"},
        ]

    def test_no_filter_returns_all_newest_first(self):
        out = findings.search(rows=self.rows)
        self.assertEqual([r["id"] for r in out], ["b", "a", "c"])

    def test_word_filter_matches_topic_and_claim(self):
        out = findings.search(["gap"], rows=self.rows)
        self.assertEqual({r["id"] for r in out}, {"a", "b"})

    def test_word_filter_is_and_and_case_insensitive(self):
        out = findings.search(["GAP", "down"], rows=self.rows)
        self.assertEqual([r["id"] for r in out], ["a"])

    def test_verdict_filter(self):
        out = findings.search(verdict="validated", rows=self.rows)
        self.assertEqual([r["id"] for r in out], ["a"])

    def test_word_and_verdict_combined(self):
        out = findings.search(["gap"], verdict="rejected", rows=self.rows)
        self.assertEqual([r["id"] for r in out], ["b"])

    def test_no_match_returns_empty(self):
        out = findings.search(["nonexistent-word-xyz"], rows=self.rows)
        self.assertEqual(out, [])


class FactsMainTests(unittest.TestCase):
    """facts_main against the REAL data file (read-only), stdout captured."""

    def _run(self, args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = findings.facts_main(args)
        return rc, buf.getvalue()

    def test_facts_gap_returns_zero_and_prints_rows(self):
        rc, out = self._run(["gap"])
        self.assertEqual(rc, 0)
        self.assertIn("gap", out.lower())

    def test_facts_verdict_validated_only_shows_validated(self):
        rc, out = self._run(["--verdict", "validated"])
        self.assertEqual(rc, 0)
        for line in out.splitlines():
            if line.startswith("["):
                self.assertIn("validated", line)

    def test_facts_caps_at_15_unless_all(self):
        rc, out = self._run([])
        self.assertEqual(rc, 0)
        n_rows = sum(1 for line in out.splitlines() if line.startswith("["))
        self.assertLessEqual(n_rows, 15)

    def test_facts_all_lifts_the_cap(self):
        rc, out = self._run(["--all"])
        self.assertEqual(rc, 0)
        n_rows = sum(1 for line in out.splitlines() if line.startswith("["))
        self.assertEqual(n_rows, len(findings.load()))

    def test_facts_no_match_still_exits_zero(self):
        rc, out = self._run(["zzz-nonexistent-xyz"])
        self.assertEqual(rc, 0)
        self.assertIn("no findings match", out)

    def test_facts_bad_verdict_choice_exits_nonzero(self):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            rc = findings.facts_main(["--verdict", "bogus"])
        self.assertNotEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
