"""Locks down cockpit/atlas.py + cockpit/query.py (the token-saving "atlas" --
PLATFORM_BACKEND_STATE.md M2 -- built so a Claude session looks a tab/column/
function/data-file/script up in a handful of small JSON reads instead of
grepping web/app.js (1.6MB) or python/jq-ing web/data/*.json directly).

Four things are checked, matching the lane spec:
  1. JS and Python top-level function/const/class RANGE EXTRACTION on small
     synthetic snippets (not the real files -- exact expected line numbers
     computed by hand, including the auto-detected-indent case an IIFE-
     wrapped file like company_charts.js needs).
  2. A files.json-style ENTRY for a small temp JSON/parquet file (the schema
     summarizer + the writer/reader mention lookup), not the real repo.
  3. query.search() finds a SYNTHETIC function in a hand-built fake atlas --
     no repo dependency, pure function.
  4. `cockpit.atlas.build()` completes on the REAL repo in under 60s and
     produces all 6 files it promises (5 "outputs" per the spec numbering,
     where CODEMAP.md rides along as items 1/2's Markdown twin).

No network; the only slow-ish test is #4, and it is the real acceptance
check the lane spec asks for.
"""
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import cockpit.atlas as atlas   # noqa: E402
import cockpit.query as query   # noqa: E402


def _write(dir_path: Path, name: str, text: str) -> Path:
    p = dir_path / name
    p.write_text(text, encoding="utf-8")
    return p


class JsTopLevelExtractionTests(unittest.TestCase):
    """extract_js_top_level() on a small synthetic snippet -- the file-level
    (indent 0) case most of app.js/home.js/company.js/briefing.js use."""

    def test_function_const_arrow_and_class_ranges(self):
        lines = [
            "function alpha() {",             # 1
            "  return 1;",                     # 2
            "}",                               # 3
            "",                                # 4
            "const beta = (x) => {",           # 5
            "  return x + 1;",                 # 6
            "};",                               # 7
            "",                                # 8
            "const GAMMA_DATA = { a: 1 };",    # 9  plain data const, not callable
            "",                                # 10
            "class Delta {",                   # 11
            "  constructor() {}",               # 12
            "}",                                # 13
        ]
        snippet = "\n".join(lines) + "\n"   # real files end with a trailing newline
        items = atlas.extract_js_top_level(snippet)
        by_name = {it["name"]: it for it in items}

        self.assertEqual(set(by_name), {"alpha", "beta", "GAMMA_DATA", "Delta"})

        self.assertEqual(by_name["alpha"], {"kind": "function", "name": "alpha",
                                             "start": 1, "end": 4, "callable": True})
        self.assertEqual(by_name["beta"]["kind"], "const")
        self.assertEqual((by_name["beta"]["start"], by_name["beta"]["end"]), (5, 8))
        self.assertTrue(by_name["beta"]["callable"], "const beta = (x) => {...} must be flagged callable")
        self.assertFalse(by_name["GAMMA_DATA"]["callable"], "plain data const must NOT be flagged callable")
        self.assertEqual((by_name["GAMMA_DATA"]["start"], by_name["GAMMA_DATA"]["end"]), (9, 10))
        self.assertEqual(by_name["Delta"]["kind"], "class")
        self.assertEqual((by_name["Delta"]["start"], by_name["Delta"]["end"]), (11, 13),
                          "last item's end must be real EOF (13), not 14 from the trailing newline")

    def test_iife_wrapped_file_auto_detects_indent_2(self):
        """company_charts.js / bf_tabs.js wrap everything in one
        `(function () { ... })();` IIFE, so their real top level sits at
        2-space indent, not column 0. Nothing hardcodes that -- the base
        indent is the shallowest indent any function/const/class match is
        found at, so this must come out to 2 on its own."""
        lines = [
            "(function () {",                  # 1  anonymous -- must NOT be picked up
            "  'use strict';",                 # 2
            "  const NS = 'x';",               # 3  indent 2, not callable
            "  function helper() {",           # 4  indent 2
            "    return NS;",                  # 5
            "  }",                             # 6
            "  const util = v => v + 1;",      # 7  indent 2, callable
            "})();",                           # 8
        ]
        snippet = "\n".join(lines) + "\n"
        items = atlas.extract_js_top_level(snippet)
        by_name = {it["name"]: it for it in items}
        self.assertEqual(set(by_name), {"NS", "helper", "util"})
        self.assertEqual((by_name["NS"]["start"], by_name["NS"]["end"]), (3, 3))
        self.assertEqual((by_name["helper"]["start"], by_name["helper"]["end"]), (4, 6))
        self.assertEqual((by_name["util"]["start"], by_name["util"]["end"]), (7, 8))
        self.assertTrue(by_name["util"]["callable"])
        self.assertFalse(by_name["NS"]["callable"])

    def test_empty_file_returns_no_items(self):
        self.assertEqual(atlas.extract_js_top_level("// just a comment\n"), [])


class PyTopLevelExtractionTests(unittest.TestCase):
    """extract_py_module() on a small synthetic snippet: docstring first
    line, line count, and def/class ranges -- nested methods must be
    excluded (Python top level is unambiguous: column 0)."""

    def test_docstring_and_def_class_ranges(self):
        lines = [
            '"""Module doc first line.',    # 1
            "",                              # 2
            "More docs.",                    # 3
            '"""',                           # 4
            "import os",                     # 5
            "",                              # 6
            "",                              # 7
            "def foo(a, b):",                # 8
            "    return a + b",              # 9
            "",                              # 10
            "",                              # 11
            "class Bar:",                    # 12
            "    def method(self):",         # 13  nested -- must NOT appear as top-level
            "        pass",                  # 14
            "",                              # 15
            "",                              # 16
            "def baz():",                    # 17
            "    pass",                      # 18
        ]
        snippet = "\n".join(lines) + "\n"
        doc_first, line_count, items = atlas.extract_py_module(snippet)

        self.assertEqual(doc_first, "Module doc first line.")
        self.assertEqual(line_count, 18)
        self.assertEqual(items, [
            {"kind": "def", "name": "foo", "start": 8, "end": 11},
            {"kind": "class", "name": "Bar", "start": 12, "end": 16},
            {"kind": "def", "name": "baz", "start": 17, "end": 18},
        ])
        names = {it["name"] for it in items}
        self.assertNotIn("method", names, "nested def must not be treated as top-level")

    def test_shebang_then_single_line_docstring(self):
        snippet = "#!/usr/bin/env python3\n" '"""One-line doc."""\n' "def only():\n" "    pass\n"
        doc_first, line_count, items = atlas.extract_py_module(snippet)
        self.assertEqual(doc_first, "One-line doc.")
        self.assertEqual(line_count, 4)
        self.assertEqual(items, [{"kind": "def", "name": "only", "start": 3, "end": 4}])


class FilesJsonEntryTests(unittest.TestCase):
    """_json_summary / _parquet_summary / _file_entry on small temp files --
    not the real web/data/*.json (those are covered by the real-build test)."""

    def test_json_row_list_shape(self):
        with tempfile.TemporaryDirectory() as d:
            p = _write(Path(d), "rows_test.json",
                       '{"as_of": "2026-01-01", "method": "unit test", '
                       '"rows": [{"symbol": "AAA", "close": 1.0}, {"symbol": "BBB", "close": 2.0}]}')
            summary = atlas._json_summary(p)
        self.assertEqual(summary["shape"], "row_list")
        self.assertEqual(summary["row_count"], 2)
        self.assertEqual(summary["columns"], ["close", "symbol"])
        self.assertEqual(summary["as_of"], "2026-01-01")
        self.assertEqual(summary["method"], "unit test")

    def test_json_columnar_shape(self):
        with tempfile.TemporaryDirectory() as d:
            p = _write(Path(d), "cols_test.json",
                       '{"as_of": "2026-01-02", "cols": ["symbol", "x"], '
                       '"rows": [["AAA", 1], ["BBB", 2]]}')
            summary = atlas._json_summary(p)
        self.assertEqual(summary["shape"], "columnar")
        self.assertEqual(summary["columns"], ["symbol", "x"])
        self.assertEqual(summary["row_count"], 2)

    def test_json_row_dict_by_symbol_shape(self):
        """fundamentals.json / valuation.json's own shape: `rows` keyed by
        symbol instead of a list -- write_json's docstring says so outright."""
        with tempfile.TemporaryDirectory() as d:
            p = _write(Path(d), "bysym_test.json",
                       '{"rows": {"AAA": {"pe": 10}, "BBB": {"pe": 20, "pb": 3}}}')
            summary = atlas._json_summary(p)
        self.assertEqual(summary["shape"], "row_dict_by_symbol")
        self.assertEqual(summary["row_count"], 2)
        self.assertEqual(summary["columns"], ["pb", "pe"])

    def test_json_bespoke_shape_has_no_row_count(self):
        with tempfile.TemporaryDirectory() as d:
            p = _write(Path(d), "bespoke_test.json", '{"as_of": "2026-01-01", "stocks": {}, "gauges": {}}')
            summary = atlas._json_summary(p)
        self.assertEqual(summary["shape"], "bespoke")
        self.assertNotIn("row_count", summary)
        self.assertEqual(set(summary["top_keys"]), {"as_of", "stocks", "gauges"})

    def test_parquet_metadata_only(self):
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest("pyarrow not available")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "small_test.parquet"
            table = pa.table({"symbol": ["AAA", "BBB", "CCC"], "close": [1.5, 2.5, 3.5]})
            pq.write_table(table, str(p))
            summary = atlas._parquet_summary(p)
        self.assertEqual(summary["row_count"], 3)
        names = {c["name"] for c in summary["columns"]}
        self.assertEqual(names, {"symbol", "close"})

    def test_file_entry_writers_and_readers(self):
        with tempfile.TemporaryDirectory() as d:
            p = _write(Path(d), "rotation_test.json", '{"as_of": "x", "rows": []}')
            mentions = {
                "pipeline": {"engine_fake.py": "write_json(... 'rotation_test.json' ...)",
                             "unrelated.py": "no mention here"},
                "web": {"app_fake.js": "fetch(DATA_DIR + 'rotation_test.json')"},
            }
            entry = atlas._file_entry(p, mentions)
        self.assertEqual(entry["format"], "json")
        self.assertEqual(entry["writers"], ["engine_fake.py"])
        self.assertEqual(set(entry["readers"]), {"app_fake.js", "engine_fake.py"})
        self.assertEqual(entry["shape"], "row_list")
        self.assertEqual(entry["row_count"], 0)


class WhereSearchTests(unittest.TestCase):
    """query.search() against a small hand-built fake atlas -- no repo
    dependency, no disk I/O, so this runs regardless of whether atlas/ has
    been built yet."""

    def _fake_atlas(self):
        return {
            "web": {
                "tabs": {
                    "widgets": {"start": 10, "end": 40, "source": "literal", "title": "Widgets",
                                "files": ["widgets.json"], "prep": None, "column_keys": ["req_g"]},
                },
                "files": {
                    "app.js": {"items": [
                        {"kind": "function", "name": "computeSyntheticThing", "start": 100, "end": 120,
                         "callable": True},
                    ]},
                },
                "column_index": {
                    "req_g": [{"line": 105, "scope": "tab:widgets"}],
                },
            },
            "pipeline": {"files": {
                "engine_widgets.py": {"docstring_first_line": "Widget engine.", "line_count": 50,
                                       "items": [{"kind": "def", "name": "build_widgets", "start": 5, "end": 20}]},
            }},
            "files": {
                "web_data": {"widgets.json": {"format": "json", "row_count": 3, "as_of": "2026-01-01",
                                               "columns": ["symbol", "req_g0"]}},
                "data_top_level": {"widget_bars.parquet": {"format": "parquet", "row_count": 9,
                                                             "columns": [{"name": "req_g0", "dtype": "double"}]}},
            },
            "jobs": {
                "run_scripts": {"run_widgets.sh": ["pipeline/engine_widgets.py"]},
                "launchd": [{"file": "com.digant.widgets.plist", "label": "com.digant.widgets",
                             "parse_error": None}],
            },
        }

    def test_finds_synthetic_function_exact_match_first(self):
        hits = query.search(self._fake_atlas(), "computeSyntheticThing")
        self.assertTrue(hits, "expected at least one hit for the synthetic function")
        self.assertEqual(hits[0]["name"], "computeSyntheticThing")
        self.assertEqual(hits[0]["kind"], "js_function")
        self.assertEqual(hits[0]["location"], "web/app.js:100-120")
        self.assertEqual(hits[0]["score"], 0)

    def test_finds_synthetic_function_by_substring(self):
        hits = query.search(self._fake_atlas(), "synthetic")
        names = [h["name"] for h in hits]
        self.assertIn("computeSyntheticThing", names)

    def test_finds_a_data_file_column_not_just_the_filename(self):
        """Regression: a term like the real repo's "req_g" (short for the
        valuation.json column `req_g0`) must be found even though it never
        appears in app.js as a C('key', ...) call (it's rendered through a
        template helper, not the standard column factory) and is not itself
        a filename -- it only shows up inside a data file's `columns` list.
        Covers both column shapes files.json can hold: a plain string
        (JSON) and a {"name","dtype"} dict (parquet)."""
        hits = query.search(self._fake_atlas(), "req_g")
        by_kind = {(h["kind"], h["location"]) for h in hits}
        self.assertIn(("data_column", "web/data/widgets.json"), by_kind)
        self.assertIn(("data_column", "data/widget_bars.parquet"), by_kind)
        names = {h["name"] for h in hits if h["kind"] == "data_column"}
        self.assertEqual(names, {"req_g0"})

    def test_is_case_insensitive(self):
        hits = query.search(self._fake_atlas(), "COMPUTESYNTHETICTHING")
        self.assertTrue(any(h["name"] == "computeSyntheticThing" for h in hits))

    def test_finds_tab_column_pyfn_and_job(self):
        atlas_data = self._fake_atlas()
        self.assertTrue(any(h["kind"] == "tab" and h["name"] == "widgets"
                             for h in query.search(atlas_data, "widgets")))
        self.assertTrue(any(h["kind"] == "column" and h["name"] == "req_g"
                             for h in query.search(atlas_data, "req_g")))
        self.assertTrue(any(h["kind"] == "py_def" and h["name"] == "build_widgets"
                             for h in query.search(atlas_data, "build_widgets")))
        self.assertTrue(any(h["kind"] == "data_file" and h["name"] == "widgets.json"
                             for h in query.search(atlas_data, "widgets.json")))

    def test_no_match_returns_empty_list(self):
        self.assertEqual(query.search(self._fake_atlas(), "zzz_nothing_matches_this_xyz"), [])

    def test_search_tolerates_missing_atlas_sections(self):
        """A partial/fake atlas (as a test might hand-build) must not raise --
        every section is optional."""
        self.assertEqual(query.search({}, "anything"), [])
        self.assertEqual(query.search({"web": {}}, "anything"), [])


@unittest.skipUnless(sys.platform == "darwin" and (REPO_ROOT / "web" / "data").is_dir(),
                     "needs the real web/data files and ~/Library/LaunchAgents (local Mac only; skipped in CI)")
class RealRepoBuildTests(unittest.TestCase):
    """The acceptance check: build() against the ACTUAL repo, under 60s,
    producing everything it promises. This also leaves atlas/ populated for
    manual `where`/`schema` trials right after the test run."""

    def test_build_completes_under_60s_and_produces_all_outputs(self):
        t0 = time.time()
        result = atlas.build(verbose=False)
        elapsed = time.time() - t0
        self.assertLess(elapsed, 60.0, f"atlas build took {elapsed:.1f}s -- must be under 60s")

        for name in ("codemap_web.json", "codemap_pipeline.json", "files.json",
                     "jobs.json", "ATLAS.md", "CODEMAP.md"):
            p = atlas.ATLAS_DIR / name
            self.assertTrue(p.exists(), f"{name} was not written")
            self.assertGreater(p.stat().st_size, 0, f"{name} is empty")

        atlas_md_lines = (atlas.ATLAS_DIR / "ATLAS.md").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(atlas_md_lines), 300, "ATLAS.md must stay within its 300-line budget")

        # sanity: well-known, stable parts of the real repo must show up
        self.assertIn("rotation", result["web_atlas"]["tabs"], "the Markets/rotation tab must be found")
        self.assertIn("engine_rotation.py", result["pipeline_atlas"]["files"])
        self.assertIn("rotation.json", result["files_atlas"]["web_data"])
        self.assertTrue(result["jobs_atlas"]["launchd"], "expected at least one launchd job parsed")

    def test_where_and_schema_work_end_to_end_after_a_real_build(self):
        """Exercises the full on-disk path (load_atlas / load_files_atlas
        reading what the previous test just wrote), matching how `cockpit
        where` / `cockpit schema` will actually be invoked."""
        atlas.build(verbose=False)
        hits = query.search(query.load_atlas(), "rotation")
        self.assertTrue(hits, "expected `where rotation` to find something in the real atlas")

        files_atlas = query.load_files_atlas()
        found = query.resolve_file_entry(files_atlas, "rotation.json")
        self.assertIsNotNone(found, "expected rotation.json in the real files.json")
        lines = query.format_schema(*found)
        self.assertLessEqual(len(lines), 30)
        self.assertTrue(any(line.startswith("rows=") for line in lines))


if __name__ == "__main__":
    unittest.main()
