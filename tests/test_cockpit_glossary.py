"""Tests for cockpit/glossary.py — the docs/glossary.toml lookup layer.

REAL FUNCTIONS UNDER TEST: load, find, validate, gloss_main. The validator and
loader tests run against the REAL docs/glossary.toml (read-only, no mocking)
so a broken hand-edit fails this suite, not just a manual check. Matching
tests use a small synthetic term list so they don't depend on today's data.
No network, no writes.
"""
import io
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cockpit import glossary  # noqa: E402


class ValidateRealFileTests(unittest.TestCase):
    """The real docs/glossary.toml must always pass its own validator."""

    def test_real_file_is_valid(self):
        errors = glossary.validate()
        self.assertEqual(errors, [], msg="\n".join(errors))

    def test_real_file_has_around_40_entries(self):
        terms = glossary.load()
        self.assertGreaterEqual(len(terms), 30)
        self.assertLessEqual(len(terms), 50)

    def test_real_file_keys_are_unique(self):
        terms = glossary.load()
        keys = [t["key"] for t in terms]
        self.assertEqual(len(keys), len(set(keys)))

    def test_real_file_priority_terms_present(self):
        terms = glossary.load()
        keys = {t["key"] for t in terms}
        priority = {
            "req_g0", "hurdle", "roic", "wacc", "roic_spread", "implied_x",
            "exit_multiple", "mcap_ff", "sector_sum_sum", "iv_rank",
            "iv_pctile", "vrp", "skew", "gex", "no_measured_edge",
            "trading_session", "qa_gate",
        }
        self.assertTrue(priority.issubset(keys), msg=f"missing: {priority - keys}")


class ValidateSyntheticTests(unittest.TestCase):
    """validate() against small hand-built TOML files, isolated from the real one."""

    def _write(self, tmpdir, text):
        p = Path(tmpdir) / "g.toml"
        p.write_text(text, encoding="utf-8")
        return p

    def _valid_block(self, key="t1"):
        return (
            f'[[term]]\nkey = "{key}"\nlabel = "L"\nwhere = "W"\nplain = "P"\n'
            'example = "E"\nformula = "F"\nsource_script = "S"\ncaveats = "C"\n'
        )

    def test_missing_file(self):
        errors = glossary.validate(Path(tempfile.gettempdir()) / "does-not-exist-cockpit-glossary.toml")
        self.assertEqual(len(errors), 1)
        self.assertIn("not found", errors[0])

    def test_invalid_toml(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, "not [ valid toml =")
            errors = glossary.validate(p)
            self.assertTrue(any("invalid TOML" in e for e in errors))

    def test_no_term_array(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, 'title = "no terms here"\n')
            errors = glossary.validate(p)
            self.assertTrue(any("no top-level" in e for e in errors))

    def test_missing_keys(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, '[[term]]\nkey = "t1"\nlabel = "L"\n')
            errors = glossary.validate(p)
            self.assertTrue(any("missing keys" in e for e in errors))

    def test_empty_string_field(self):
        with tempfile.TemporaryDirectory() as d:
            block = self._valid_block().replace('plain = "P"', 'plain = ""')
            p = self._write(d, block)
            errors = glossary.validate(p)
            self.assertTrue(any("must be a non-empty string" in e for e in errors))

    def test_duplicate_key(self):
        with tempfile.TemporaryDirectory() as d:
            text = self._valid_block("dup") + "\n" + self._valid_block("dup")
            p = self._write(d, text)
            errors = glossary.validate(p)
            self.assertTrue(any("duplicate key" in e for e in errors))

    def test_valid_file_has_no_errors(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._write(d, self._valid_block())
            self.assertEqual(glossary.validate(p), [])


class FindTests(unittest.TestCase):
    """find() against a small synthetic term list, so matching LOGIC is what's
    tested, not today's data."""

    def setUp(self):
        self.terms = [
            {"key": "iv_rank", "label": "IV Rank (position in own range)"},
            {"key": "iv_pctile", "label": "IV Percentile"},
            {"key": "iv30", "label": "30-Day Implied Volatility"},
            {"key": "hurdle", "label": "Hurdle (Req g minus trailing growth)"},
        ]

    def test_exact_key_match(self):
        out = glossary.find("hurdle", terms=self.terms)
        self.assertEqual([t["key"] for t in out], ["hurdle"])

    def test_exact_match_wins_over_substring_matches(self):
        # "iv30" is also a substring-ish neighbour of other iv_ keys' labels,
        # but the exact key match must be the only result returned.
        out = glossary.find("iv30", terms=self.terms)
        self.assertEqual([t["key"] for t in out], ["iv30"])

    def test_loose_match_with_space_instead_of_underscore(self):
        out = glossary.find("iv rank", terms=self.terms)
        self.assertEqual([t["key"] for t in out], ["iv_rank"])

    def test_loose_match_is_case_insensitive(self):
        out = glossary.find("HURDLE", terms=self.terms)
        self.assertEqual([t["key"] for t in out], ["hurdle"])

    def test_ambiguous_query_returns_multiple(self):
        out = glossary.find("iv", terms=self.terms)
        self.assertEqual({t["key"] for t in out}, {"iv_rank", "iv_pctile", "iv30"})

    def test_no_match_returns_empty(self):
        out = glossary.find("nonexistent-term-xyz", terms=self.terms)
        self.assertEqual(out, [])

    def test_empty_query_returns_empty(self):
        out = glossary.find("   ", terms=self.terms)
        self.assertEqual(out, [])


class GlossMainTests(unittest.TestCase):
    """gloss_main against the REAL data file (read-only), stdout captured."""

    def _run(self, args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = glossary.gloss_main(args)
        return rc, buf.getvalue()

    def test_gloss_hurdle_exact_match(self):
        rc, out = self._run(["hurdle"])
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("hurdle --"))
        for field in ("where:", "plain:", "example:", "formula:", "source:", "caveats:"):
            self.assertIn(field, out)

    def test_gloss_iv_rank_multiword_query(self):
        rc, out = self._run(["iv", "rank"])
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("iv_rank --"))

    def test_gloss_output_is_at_most_15_lines(self):
        rc, out = self._run(["hurdle"])
        self.assertEqual(rc, 0)
        self.assertLessEqual(len(out.splitlines()), 15)

    def test_gloss_list_covers_every_term(self):
        rc, out = self._run(["--list"])
        self.assertEqual(rc, 0)
        self.assertEqual(len(out.splitlines()), len(glossary.load()))

    def test_gloss_no_match(self):
        rc, out = self._run(["zzz-nonexistent-xyz"])
        self.assertEqual(rc, 0)
        self.assertIn("no entry matches", out)

    def test_gloss_no_args_is_usage_error(self):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            rc = glossary.gloss_main([])
        self.assertNotEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
