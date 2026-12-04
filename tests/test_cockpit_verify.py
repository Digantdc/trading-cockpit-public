"""Unit tests for cockpit/verify.py's pure parts: tab discovery from an
index.html snippet, target/host validation, and pass/fail evaluation of a
results list. None of this launches Chrome — the CDP-driving half (_run,
_check_tab, CDP) is exercised by the real `python3 -m cockpit.verify` run
against the live localhost:8799 server instead, per the task brief.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cockpit import verify  # noqa: E402


class DiscoverTabsTests(unittest.TestCase):
    def test_extracts_data_tab_values_in_order(self):
        html = (
            '<button class="nav-item" data-tab="home">Home</button>'
            '<button class="nav-item" data-tab="msectors">Macro</button>'
            '<button class="nav-item" data-tab="rotation">Markets</button>'
        )
        self.assertEqual(verify.discover_tabs(html), ["home", "msectors", "rotation"])

    def test_dedupes_repeated_data_tab_values(self):
        html = ('<button data-tab="mrm">Model Hub</button>'
                '<div data-tab="mrm">also mrm, e.g. a querySelectorAll target</div>')
        self.assertEqual(verify.discover_tabs(html), ["mrm"])

    def test_no_matches_returns_empty_list(self):
        self.assertEqual(verify.discover_tabs("<html><body>nothing here</body></html>"), [])

    def test_ignores_unrelated_data_attributes(self):
        html = '<button data-tip="not a tab" data-dash="cockpit">x</button><button data-tab="gap">Gaps</button>'
        self.assertEqual(verify.discover_tabs(html), ["gap"])

    def test_real_index_html_has_the_expected_tabs(self):
        # Regression: if index.html's nav structure changes shape, this should
        # fail loudly rather than silently discovering zero tabs.
        html = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")
        tabs = verify.discover_tabs(html)
        self.assertGreaterEqual(len(tabs), 10)
        for expected in ("home", "rotation", "highlow", "mrm"):
            self.assertIn(expected, tabs)


class BuildTargetsTests(unittest.TestCase):
    def test_appends_company_pseudo_tab(self):
        targets = verify.build_targets(["home", "rotation"])
        self.assertEqual(targets, [("home", "home"), ("rotation", "rotation"), ("company", "company=AAPL")])

    def test_only_filters_and_preserves_order(self):
        targets = verify.build_targets(["home", "rotation", "mrm"], only={"mrm", "company"})
        self.assertEqual(targets, [("mrm", "mrm"), ("company", "company=AAPL")])

    def test_only_with_unknown_name_is_silently_dropped(self):
        targets = verify.build_targets(["home"], only={"not-a-real-tab"})
        self.assertEqual(targets, [])

    def test_empty_tab_list_still_yields_company(self):
        self.assertEqual(verify.build_targets([]), [("company", "company=AAPL")])


class ValidateBaseTests(unittest.TestCase):
    def test_accepts_localhost_with_scheme(self):
        self.assertEqual(verify.validate_base("http://localhost:8799"), "http://localhost:8799")

    def test_accepts_localhost_without_scheme(self):
        self.assertEqual(verify.validate_base("localhost:8799"), "http://localhost:8799")

    def test_accepts_loopback_ip(self):
        self.assertEqual(verify.validate_base("127.0.0.1:8799"), "http://127.0.0.1:8799")

    def test_accepts_the_public_site_over_https(self):
        self.assertEqual(verify.validate_base("https://markets.digantdc.com"), "https://markets.digantdc.com")

    def test_rejects_an_arbitrary_host(self):
        with self.assertRaises(ValueError):
            verify.validate_base("http://evil.example.com")

    def test_rejects_localhost_on_the_wrong_port(self):
        with self.assertRaises(ValueError):
            verify.validate_base("http://localhost:9999")

    def test_rejects_a_path_appended_to_an_allowed_host(self):
        # netloc-only allow-list: a path doesn't change the host, but this
        # documents that validate_base strips it rather than being fooled by it.
        self.assertEqual(verify.validate_base("http://localhost:8799/some/path"), "http://localhost:8799")


class EvaluateTests(unittest.TestCase):
    def test_all_good_passes_with_no_problems(self):
        results = [
            {"tab": "home", "rows": 50, "errors": [], "known_empty": False},
            {"tab": "rotation", "rows": 500, "errors": [], "known_empty": False},
        ]
        passed, problems = verify.evaluate(results)
        self.assertTrue(passed)
        self.assertEqual(problems, [])

    def test_console_errors_fail_even_with_rows(self):
        results = [{"tab": "options", "rows": 10, "errors": ["TypeError: x is undefined"], "known_empty": False}]
        passed, problems = verify.evaluate(results)
        self.assertFalse(passed)
        self.assertIn("options", problems[0])
        self.assertIn("1 console error", problems[0])

    def test_zero_rows_known_empty_still_passes(self):
        results = [{"tab": "paper", "rows": 0, "errors": [], "known_empty": True}]
        passed, problems = verify.evaluate(results)
        self.assertTrue(passed)
        self.assertEqual(problems, [])

    def test_zero_rows_not_known_empty_fails(self):
        results = [{"tab": "swing", "rows": 0, "errors": [], "known_empty": False}]
        passed, problems = verify.evaluate(results)
        self.assertFalse(passed)
        self.assertIn("swing", problems[0])
        self.assertIn("not known-empty", problems[0])

    def test_multiple_failures_are_all_reported(self):
        results = [
            {"tab": "a", "rows": 0, "errors": [], "known_empty": False},
            {"tab": "b", "rows": 5, "errors": ["e1", "e2"], "known_empty": False},
            {"tab": "c", "rows": 5, "errors": [], "known_empty": False},
        ]
        passed, problems = verify.evaluate(results)
        self.assertFalse(passed)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("a:" in p for p in problems))
        self.assertTrue(any("b: 2 console error" in p for p in problems))

    def test_missing_keys_default_safely(self):
        # A minimal dict (as produced by the global-timeout shortcut in _run)
        # must not raise even without a 'known_empty' key.
        passed, problems = verify.evaluate([{"tab": "x", "rows": 0, "errors": ["timeout"]}])
        self.assertFalse(passed)


if __name__ == "__main__":
    unittest.main()
