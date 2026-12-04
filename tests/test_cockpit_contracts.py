"""Unit tests for cockpit/contracts.py (lane B-C).

No network. Pure-parser tests (discover_from_text, infer_type, merge_type,
detect_shape, sample_rows, diff_schema) need no filesystem at all. The
build()/check() integration tests use a temp web_dir/data_dir/out_dir trio
(never tests/contracts/ or web/data/ — those are the real, checked-in
artifacts this module produces, not test fixtures) so a run of this file
never overwrites the real contracts this repo ships.

THE ONE CASE THE LANE SPEC CALLS OUT BY NAME: check() must flag a removed
column as BREAKING (rc=1) but a newly added column as fine (rc=0) --
CheckDetectsRemovedNotAddedColumns below is the end-to-end proof of that,
built on top of the pure diff_schema tests that pin the same rule in isolation.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cockpit import contracts  # noqa: E402


# ==========================================================================
# discover_from_text -- the three call shapes, and the "/" exclusion rule
# ==========================================================================
class DiscoverFromTextTests(unittest.TestCase):
    def test_data_dir_plus_literal_call_shape(self):
        text = "fetch(DATA_DIR + 'fundamentals.json')"
        self.assertEqual(contracts.discover_from_text(text), {"fundamentals.json"})

    def test_file_key_call_shape(self):
        text = "TABS = [{name: 'Rotation', file: 'rotation.json'}]"
        self.assertEqual(contracts.discover_from_text(text), {"rotation.json"})

    def test_literal_data_slash_call_shape(self):
        text = "const url = 'data/gap.json';"
        self.assertEqual(contracts.discover_from_text(text), {"gap.json"})

    def test_all_three_shapes_combine_and_dedupe(self):
        text = (
            "fetch(DATA_DIR + 'a.json'); "
            "file: 'a.json'; "
            "'data/b.json';"
        )
        self.assertEqual(contracts.discover_from_text(text), {"a.json", "b.json"})

    def test_names_with_a_slash_are_dropped(self):
        text = "file: 'bonds_hist/AAPL.json'"
        self.assertEqual(contracts.discover_from_text(text), set())

    def test_empty_text_is_empty_set(self):
        self.assertEqual(contracts.discover_from_text(""), set())
        self.assertEqual(contracts.discover_from_text(None), set())


# ==========================================================================
# Type inference and merging
# ==========================================================================
class InferTypeTests(unittest.TestCase):
    def test_scalar_types(self):
        self.assertEqual(contracts.infer_type(None), "null")
        self.assertEqual(contracts.infer_type(True), "bool")
        self.assertEqual(contracts.infer_type(3), "int")
        self.assertEqual(contracts.infer_type(3.5), "float")
        self.assertEqual(contracts.infer_type("x"), "str")
        self.assertEqual(contracts.infer_type([1, 2]), "list")
        self.assertEqual(contracts.infer_type({"a": 1}), "dict")

    def test_bool_is_not_int_despite_python_subclassing(self):
        # bool is a subclass of int in Python -- infer_type must special-case
        # it, or every boolean column would be mistyped as "int".
        self.assertEqual(contracts.infer_type(True), "bool")
        self.assertNotEqual(contracts.infer_type(True), "int")


class MergeTypeTests(unittest.TestCase):
    def test_same_type_is_unchanged(self):
        self.assertEqual(contracts.merge_type("str", "str"), "str")

    def test_int_and_float_merge_to_number(self):
        self.assertEqual(contracts.merge_type("int", "float"), "number")
        self.assertEqual(contracts.merge_type("float", "int"), "number")

    def test_null_combines_with_a_base_type(self):
        self.assertEqual(contracts.merge_type("str", "null"), "str|null")
        self.assertEqual(contracts.merge_type("null", "str"), "str|null")

    def test_null_merge_is_idempotent(self):
        self.assertEqual(contracts.merge_type("str|null", "null"), "str|null")

    def test_unrelated_types_are_mixed(self):
        self.assertEqual(contracts.merge_type("str", "int"), "mixed")
        self.assertEqual(contracts.merge_type("list", "dict"), "mixed")


# ==========================================================================
# Shape detection and row sampling
# ==========================================================================
class DetectShapeTests(unittest.TestCase):
    def test_bare_list(self):
        shape, keys = contracts.detect_shape([{"a": 1}])
        self.assertEqual(shape, "list")
        self.assertEqual(keys, [])

    def test_columnar(self):
        shape, keys = contracts.detect_shape({"cols": ["a", "b"], "rows": [[1, 2]]})
        self.assertEqual(shape, "columnar")
        self.assertEqual(keys, ["cols", "rows"])

    def test_row_list(self):
        shape, _ = contracts.detect_shape({"rows": [{"a": 1}], "as_of": "2026-09-25"})
        self.assertEqual(shape, "row_list")

    def test_row_dict_by_symbol(self):
        shape, _ = contracts.detect_shape({"rows": {"AAPL": {"a": 1}}})
        self.assertEqual(shape, "row_dict_by_symbol")

    def test_bespoke_dict_with_neither_rows_nor_cols(self):
        shape, keys = contracts.detect_shape({"world_cap": 123, "as_of": "x"})
        self.assertEqual(shape, "bespoke")
        self.assertEqual(keys, ["as_of", "world_cap"])

    def test_scalar_is_not_a_dict_or_list(self):
        shape, keys = contracts.detect_shape(42)
        self.assertEqual(shape, "scalar")
        self.assertEqual(keys, [])


class SampleRowsTests(unittest.TestCase):
    def test_row_dict_by_symbol_samples_values_not_keys(self):
        obj = {"rows": {"AAPL": {"a": 1}, "MSFT": {"a": 2}}}
        rows = contracts.sample_rows(obj, "row_dict_by_symbol")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(isinstance(r, dict) for r in rows))

    def test_columnar_zips_cols_with_each_row(self):
        obj = {"cols": ["a", "b"], "rows": [[1, "x"], [2, "y"]]}
        rows = contracts.sample_rows(obj, "columnar")
        self.assertEqual(rows, [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}])

    def test_sample_n_caps_the_row_count(self):
        obj = {"rows": [{"a": i} for i in range(500)]}
        rows = contracts.sample_rows(obj, "row_list", sample_n=50)
        self.assertEqual(len(rows), 50)

    def test_bespoke_samples_the_object_itself(self):
        obj = {"as_of": "x", "n": 1}
        rows = contracts.sample_rows(obj, "bespoke")
        self.assertEqual(rows, [obj])


# ==========================================================================
# diff_schema -- THE rule: missing/type-changed is breaking, added is not
# ==========================================================================
class DiffSchemaTests(unittest.TestCase):
    def test_removed_column_is_breaking(self):
        contract = {"required_keys": [], "columns": {"a": "str", "b": "int"}}
        current = {"required_keys": [], "columns": {"a": "str"}}
        d = contracts.diff_schema(contract, current)
        self.assertEqual(d["missing_columns"], ["b"])
        self.assertTrue(d["breaking"])

    def test_added_column_is_fine(self):
        contract = {"required_keys": [], "columns": {"a": "str"}}
        current = {"required_keys": [], "columns": {"a": "str", "c": "int"}}
        d = contracts.diff_schema(contract, current)
        self.assertEqual(d["added_columns"], ["c"])
        self.assertFalse(d["breaking"])

    def test_removed_and_added_together_is_still_breaking(self):
        contract = {"required_keys": [], "columns": {"a": "str", "b": "int"}}
        current = {"required_keys": [], "columns": {"a": "str", "c": "int"}}
        d = contracts.diff_schema(contract, current)
        self.assertEqual(d["missing_columns"], ["b"])
        self.assertEqual(d["added_columns"], ["c"])
        self.assertTrue(d["breaking"])

    def test_type_change_is_breaking(self):
        contract = {"required_keys": [], "columns": {"a": "str"}}
        current = {"required_keys": [], "columns": {"a": "int"}}
        d = contracts.diff_schema(contract, current)
        self.assertEqual(d["type_changes"], {"a": ("str", "int")})
        self.assertTrue(d["breaking"])

    def test_missing_required_key_is_breaking_added_key_is_not(self):
        contract = {"required_keys": ["as_of", "rows"], "columns": {}}
        current = {"required_keys": ["rows", "new_key"], "columns": {}}
        d = contracts.diff_schema(contract, current)
        self.assertEqual(d["missing_keys"], ["as_of"])
        self.assertEqual(d["added_keys"], ["new_key"])
        self.assertTrue(d["breaking"])  # missing_keys alone must trip it

    def test_no_changes_is_not_breaking(self):
        contract = {"required_keys": ["rows"], "columns": {"a": "str"}}
        current = {"required_keys": ["rows"], "columns": {"a": "str"}}
        d = contracts.diff_schema(contract, current)
        self.assertFalse(d["breaking"])
        self.assertEqual(d["missing_columns"], [])
        self.assertEqual(d["added_columns"], [])


# ==========================================================================
# build() / check() integration -- temp dirs only, never the real repo files
# ==========================================================================
class BuildCheckIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.web_dir = root / "web"
        self.data_dir = root / "web" / "data"
        self.out_dir = root / "contracts_out"
        self.web_dir.mkdir(parents=True)
        self.data_dir.mkdir(parents=True)
        (self.web_dir / "app.js").write_text(
            "fetch(DATA_DIR + 'widgets.json').then(r => r.json());"
        )
        self.data_path = self.data_dir / "widgets.json"

    def _write_data(self, rows):
        self.data_path.write_text(json.dumps({"as_of": "2026-09-25", "rows": rows}))

    def _build(self):
        return contracts.build(web_dir=self.web_dir, data_dir=self.data_dir, out_dir=self.out_dir)

    def _check(self):
        return contracts.check(data_dir=self.data_dir, contracts_dir=self.out_dir)

    def test_build_discovers_and_writes_one_contract(self):
        self._write_data([{"sym": "AAA", "px": 1.5, "vol": 100}])
        written = self._build()
        self.assertIn("widgets.json", written)
        self.assertTrue((self.out_dir / "widgets.json").is_file())
        stored = json.loads((self.out_dir / "widgets.json").read_text())
        self.assertEqual(stored["columns"], {"px": "float", "sym": "str", "vol": "int"})

    def test_check_is_ok_when_nothing_changed(self):
        self._write_data([{"sym": "AAA", "px": 1.5, "vol": 100}])
        self._build()
        rc, lines = self._check()
        self.assertEqual(rc, 0)
        self.assertTrue(any("OK" in ln for ln in lines))

    def test_check_flags_a_removed_column_as_breaking(self):
        self._write_data([{"sym": "AAA", "px": 1.5, "vol": 100}])
        self._build()
        # Simulate tonight's pipeline silently dropping the "vol" column.
        self._write_data([{"sym": "AAA", "px": 1.5}])
        rc, lines = self._check()
        self.assertEqual(rc, 1, "a removed column must fail the gate")
        joined = "\n".join(lines)
        self.assertIn("BREAKING", joined)
        self.assertIn("vol", joined)

    def test_check_does_not_flag_an_added_column(self):
        self._write_data([{"sym": "AAA", "px": 1.5, "vol": 100}])
        self._build()
        # Simulate the pipeline growing a new column -- additive, never breaking.
        self._write_data([{"sym": "AAA", "px": 1.5, "vol": 100, "mkt_cap": 999.0}])
        rc, lines = self._check()
        self.assertEqual(rc, 0, "an added column alone must never fail the gate")
        joined = "\n".join(lines)
        self.assertIn("additive only", joined)
        self.assertIn("mkt_cap", joined)

    def test_check_missing_data_file_is_breaking(self):
        self._write_data([{"sym": "AAA", "px": 1.5}])
        self._build()
        self.data_path.unlink()
        rc, lines = self._check()
        self.assertEqual(rc, 1)
        self.assertTrue(any("MISSING" in ln for ln in lines))

    def test_check_with_no_contracts_dir_is_a_clean_noop(self):
        rc, lines = contracts.check(data_dir=self.data_dir, contracts_dir=self.out_dir / "does-not-exist")
        self.assertEqual(rc, 0)
        self.assertTrue(any("run `contracts build` first" in ln for ln in lines))

    def test_build_skips_a_referenced_file_that_does_not_exist_yet(self):
        # widgets.json exists, but app.js also references an optional file
        # the pipeline hasn't produced -- build() must not error on it.
        (self.web_dir / "app.js").write_text(
            "fetch(DATA_DIR + 'widgets.json'); fetch(DATA_DIR + 'not_yet_built.json');"
        )
        self._write_data([{"sym": "AAA", "px": 1.5}])
        written = self._build()
        self.assertIn("widgets.json", written)
        self.assertNotIn("not_yet_built.json", written)

    def test_build_records_a_parse_error_instead_of_crashing(self):
        self.data_path.write_text("{not valid json")
        written = self._build()
        self.assertIn("parse_error", written["widgets.json"])


if __name__ == "__main__":
    unittest.main()
