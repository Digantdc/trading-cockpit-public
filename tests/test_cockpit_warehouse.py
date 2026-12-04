"""Unit tests for cockpit/warehouse.py (lane B-B / P3BB).

Synthetic temp root only -- tiny in-memory-sized parquet (written via duckdb's
own write_parquet, no pyarrow dependency needed) and small JSON boards, no
network, no real data/ or web/data files touched. Four areas, one TestCase
group each:

  BoardFrameTests / NestedFieldTests   -- flattening (board_frame is a pure
                                           function, no filesystem needed)
  ListTablesTests                      -- relative-path view resolution
                                           (proves refresh(root=tmp) reads
                                           THIS root's parquet, not the real
                                           736 MB ohlcv.parquet)
  RunQueryTests / CLIEntryPointTests   -- limit pushed into SQL + formatting
  ResolveTests / SymReportTests        -- ticker resolution across boards

A shared BaseWarehouseTest builds one small fixture root per subclass
(setUpClass) with one symbol pair (AAPL, MSFT) across every view + a subset
of boards, and restores the process cwd afterwards (refresh()/_connect() both
os.chdir() into the given root to resolve views.sql's relative paths).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cockpit import warehouse  # noqa: E402

_REPO_VIEWS_SQL = Path(__file__).resolve().parent.parent / "warehouse" / "views.sql"


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


def _write_parquet(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(data)                      # noqa: F841 (read by name below)
    duckdb.sql("SELECT * FROM df").write_parquet(str(path))


# ---------------------------------------------------------------------------
# board_frame -- pure-function flattening, no filesystem at all
# ---------------------------------------------------------------------------
class BoardFrameTests(unittest.TestCase):
    def test_row_list_shape(self):
        payload = {"as_of": "2026-01-01", "rows": [
            {"symbol": "AAA", "region": "United States", "close": 1.0},
            {"symbol": "BBB", "region": "United States", "close": 2.0},
        ]}
        df = warehouse.board_frame(payload)
        self.assertEqual(len(df), 2)
        self.assertEqual(sorted(df["symbol"]), ["AAA", "BBB"])

    def test_row_dict_by_symbol_shape(self):
        payload = {"rows": {"AAA": {"pe": 10, "market": "US"},
                             "BBB": {"pe": 20, "market": "IN"}}}
        df = warehouse.board_frame(payload)
        self.assertEqual(len(df), 2)
        self.assertEqual(set(df["symbol"]), {"AAA", "BBB"})
        self.assertIn("market", df.columns)

    def test_columnar_cols_rows_shape(self):
        payload = {"cols": ["symbol", "x"], "rows": [["AAA", 1], ["BBB", 2]]}
        df = warehouse.board_frame(payload)
        self.assertEqual(len(df), 2)
        self.assertEqual(list(df["x"]), [1, 2])

    def test_country_macro_markets_dict_shape(self):
        payload = {"as_of": "x", "markets": {"US": {"gdp_yoy": 1}, "IN": {"gdp_yoy": 2}}}
        df = warehouse.board_frame(payload)
        self.assertEqual(len(df), 2)
        self.assertEqual(set(df["market"]), {"US", "IN"})

    def test_nested_list_and_dict_fields_are_dropped(self):
        payload = {"rows": {"AAA": {"out": 1.0, "bonds": [{"a": 1}], "actions": {"x": 1}}}}
        df = warehouse.board_frame(payload)
        self.assertNotIn("bonds", df.columns)
        self.assertNotIn("actions", df.columns)
        self.assertIn("out", df.columns)

    def test_non_dict_payload_returns_empty(self):
        self.assertTrue(warehouse.board_frame([1, 2, 3]).empty)

    def test_empty_rows_returns_empty(self):
        self.assertTrue(warehouse.board_frame({"as_of": "x", "rows": []}).empty)


# ---------------------------------------------------------------------------
# ticker resolution -- pure functions, no filesystem
# ---------------------------------------------------------------------------
class ResolveTests(unittest.TestCase):
    def test_bare_ticker_uppercased(self):
        self.assertEqual(warehouse._resolve("aapl"), ("AAPL", "AAPL"))

    def test_exchange_prefix_stripped_for_bare(self):
        self.assertEqual(warehouse._resolve("NASDAQ:aapl"), ("NASDAQ:AAPL", "AAPL"))

    def test_dotted_suffix_stripped_for_bare(self):
        self.assertEqual(warehouse._resolve("reliance.ns"), ("RELIANCE.NS", "RELIANCE"))

    def test_region_for_maps_us_alias_only(self):
        self.assertEqual(warehouse._region_for("US"), "United States")
        self.assertEqual(warehouse._region_for("usa"), "United States")
        self.assertEqual(warehouse._region_for("Hong Kong"), "Hong Kong")
        self.assertIsNone(warehouse._region_for(None))


# ---------------------------------------------------------------------------
# shared fixture: one small synthetic root, every view + a subset of boards
# ---------------------------------------------------------------------------
class BaseWarehouseTest(unittest.TestCase):
    """Not itself a test case with test_ methods -- subclasses get their own
    setUpClass fixture root so each TestCase class is isolated from the rest."""

    @classmethod
    def setUpClass(cls):
        cls._orig_cwd = os.getcwd()
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmpdir.name)
        cls._build_fixture(cls.root)

    @classmethod
    def tearDownClass(cls):
        os.chdir(cls._orig_cwd)
        cls._tmpdir.cleanup()

    @staticmethod
    def _build_fixture(root: Path):
        # the real views.sql (an ALLOWED file, so it's the one actually under
        # test) -- copied in so refresh(root=...) resolves its relative paths
        # against this fixture's own tiny data/ instead of the repo's.
        (root / "warehouse").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO_VIEWS_SQL, root / "warehouse" / "views.sql")

        # -- parquet-backed views (data/*.parquet) --------------------------
        _write_parquet(root / "data" / "ohlcv.parquet", {
            "symbol": ["AAPL"] * 5 + ["MSFT"] * 3,
            "date": ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05",
                     "2026-01-01", "2026-01-02", "2026-01-03"],
            "open": [1.0] * 8, "high": [1.0] * 8, "low": [1.0] * 8,
            "close": [100.0, 101.0, 102.0, 103.0, 104.0, 200.0, 201.0, 202.0],
            "volume": [1000] * 8,
        })
        _write_parquet(root / "data" / "benchmarks.parquet", {
            "symbol": ["SPY", "SPY"], "date": ["2026-01-01", "2026-01-02"],
            "open": [400.0, 400.0], "high": [401.0, 402.0], "low": [399.0, 400.0],
            "close": [400.0, 401.0], "volume": [1, 1],
        })
        _write_parquet(root / "data" / "valuation_history.parquet", {
            "symbol": ["AAPL"], "date": ["2026-01-05"], "wacc": [0.09],
            "roic": [0.40], "roic_spread": [0.31],
        })
        _write_parquet(root / "data" / "iv_history.parquet", {
            "symbol": ["AAPL"], "date": ["2026-01-05"], "iv": [0.25], "hv": [0.20],
        })
        _write_parquet(root / "data" / "macro_history.parquet", {
            "symbol": ["ECONOMICS:USGDP"], "date": ["2026-01-01"], "close": [1.0],
        })
        _write_parquet(root / "data" / "fx_series.parquet", {
            "symbol": ["INR"], "date": ["2026-01-01"], "value": [83.0],
        })
        _write_parquet(root / "data" / "fx_pairs_ohlc.parquet", {
            "symbol": ["USDINR"], "date": ["2026-01-01"], "open": [83.0],
            "high": [83.0], "low": [83.0], "close": [83.0], "volume": [1],
        })
        _write_parquet(root / "data" / "short_interest.parquet", {
            "symbol": ["AAPL"], "si": [1.2], "si_prev": [1.1],
            "shares_out": [15_000_000_000], "settle": ["2026-01-15"],
        })
        _write_parquet(root / "data" / "rv_forecast.parquet", {
            "symbol": ["AAPL"], "asof": ["2026-01-05"], "horizon": [20],
            "forecast": [0.22], "model": ["m1"],
        })
        _write_parquet(root / "data" / "chain_history" / "2026-01-05.parquet", {
            "date": ["2026-01-05"], "symbol": ["AAPL"], "expiry": ["2026-02-20"],
            "dte": [15], "strike": [150.0], "right": ["C"], "bid": [1.0], "ask": [1.1],
            "mid": [1.05], "last": [1.05], "iv": [0.3], "oi": [100], "volume": [10],
            "delta": [0.5], "spot": [150.0],
        })
        _write_parquet(root / "data" / "india_options_chains" / "2026-01-05.parquet", {
            "pull_date": ["2026-01-05"], "root": ["RELIANCE"], "contract": ["RELIANCE-X"],
            "expiration": ["2026-02-20"], "strike": [2500.0], "option-type": ["CE"],
            "bid": [1.0], "ask": [1.1], "iv": [0.3], "delta": [0.5], "gamma": [0.1],
            "theta": [-0.1], "vega": [0.2], "theoPrice": [1.05],
        })
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "data" / "universe.csv").write_text(
            "symbol,name,sector,industry,earnings_date,lists,region,earn_est\n"
            "AAPL,Apple Inc,Technology,Hardware,2026-01-29,WL_00,United States,\n"
            "MSFT,Microsoft Corp,Technology,Software,2026-01-28,WL_00,United States,\n"
        )

        # -- board JSONs (web/data/*.json) ----------------------------------
        _write_json(root / "web" / "data" / "rotation.json", {
            "as_of": "2026-01-05", "rows": [
                {"symbol": "AAPL", "name": "Apple Inc", "region": "United States",
                 "sector": "Technology", "close": 104.0, "r_1m": 0.05, "r_1w": 0.01,
                 "r_3m": 0.10, "r_6m": 0.20, "r_1y": 0.30, "ytd": 0.15,
                 "mom_bucket": "Leader"},
                {"symbol": "MSFT", "name": "Microsoft Corp", "region": "United States",
                 "sector": "Technology", "close": 202.0, "r_1m": 0.02, "r_1w": 0.005,
                 "r_3m": 0.04, "r_6m": 0.08, "r_1y": 0.12, "ytd": 0.06,
                 "mom_bucket": "Neutral"},
            ]})
        _write_json(root / "web" / "data" / "fundamentals.json", {
            "as_of": "2026-01-05", "rows": {
                "AAPL": {"market": "US", "pe": 30.0, "roic": 0.40},
                "MSFT": {"market": "US", "pe": 35.0, "roic": 0.30},
            }})
        _write_json(root / "web" / "data" / "valuation.json", {
            "as_of": "2026-01-05", "rows": {
                "AAPL": {"market": "US", "wacc": 0.09, "roic": 0.40, "roic_spread": 0.31,
                         "req_g0": 0.05, "hurdle": 0.09},
            }})
        _write_json(root / "web" / "data" / "valuation_models.json", {
            "as_of": "2026-01-05", "rows": {
                "AAPL": {"market": "US", "route": "quality", "lens_auto": "epv"},
            }})
        _write_json(root / "web" / "data" / "options.json", {
            "as_of": "2026-01-05", "rows": [
                {"symbol": "AAPL", "iv_rank": 40.0, "iv_pctile": 45.0, "iv30": 0.25},
            ]})
        _write_json(root / "web" / "data" / "attribution.json", {
            "as_of": "2026-01-05", "rows": [
                {"symbol": "AAPL", "market": "US", "resid_1m": 0.01, "beta_mkt": 1.1},
            ]})
        _write_json(root / "web" / "data" / "company_bonds.json", {
            "rows": {
                "AAPL": {"official_l": "AA+", "implied_l": "AA", "ytw_w": 4.5,
                         "dur_w": 7.0, "n": 5, "out": 15000.0, "bonds": [{"cusip": "X"}]},
            }})
        _write_json(root / "web" / "data" / "run_status.json", {
            "state": "done", "rc": 0,
            "dates": {"rotation": "2026-01-05", "fundamentals": "2026-01-05"},
        })
        _write_json(root / "web" / "data" / "country_macro.json", {
            "as_of": "2026-01-05T00:00:00+00:00",
            "markets": {"US": {"gdp_yoy": 2.5}, "IN": {"gdp_yoy": 6.0}},
        })
        # oi / gap / highlow deliberately absent -- proves BOARDS entries
        # missing on disk are silently skipped, not an error.


# ---------------------------------------------------------------------------
# relative-path view resolution + board flattening end-to-end
# ---------------------------------------------------------------------------
class ListTablesTests(BaseWarehouseTest):
    def test_refresh_stats_and_idempotency(self):
        stats1 = warehouse.refresh(root=self.root)
        self.assertTrue((self.root / "data" / "warehouse.duckdb").exists())
        self.assertGreater(stats1["bytes"], 0)
        self.assertEqual(stats1["boards"], 9)   # 9 of 12 BOARDS present in the fixture
        self.assertLess(stats1["elapsed_s"], 30)
        stats2 = warehouse.refresh(root=self.root)   # idempotent: safe to call again
        self.assertEqual(stats2["boards"], 9)

    def test_views_and_boards_present_with_this_roots_row_counts(self):
        warehouse.refresh(root=self.root)
        df = warehouse.list_tables(root=self.root)
        names = set(df["name"])
        for v in ("ohlcv", "benchmarks", "valuation_history", "iv_history", "macro_history",
                  "fx_series", "fx_pairs_ohlc", "short_interest", "rv_forecast",
                  "chain_history", "india_options_chains", "universe"):
            self.assertIn(v, names, f"missing view: {v}")
        for b in ("board_rotation", "board_fundamentals", "board_valuation",
                  "board_valuation_models", "board_options", "board_attribution",
                  "board_run_status", "board_run_status_dates", "board_company_bonds",
                  "board_country_macro"):
            self.assertIn(b, names, f"missing board table: {b}")
        self.assertNotIn("board_oi", names)     # not written in this fixture

        # proves views.sql's relative paths resolved against THIS root, not the
        # real repo's 736 MB / 34.9M-row ohlcv.parquet
        self.assertEqual(int(df.loc[df["name"] == "ohlcv", "rows"].iloc[0]), 8)
        self.assertEqual(int(df.loc[df["name"] == "board_rotation", "rows"].iloc[0]), 2)
        self.assertEqual(int(df.loc[df["name"] == "india_options_chains", "rows"].iloc[0]), 1)

    def test_india_options_chains_hyphenated_column_survives(self):
        warehouse.refresh(root=self.root)
        shown, total, _ = warehouse.run_query(
            'SELECT "option-type" FROM india_options_chains', limit=5, root=self.root)
        self.assertEqual(total, 1)
        self.assertEqual(shown.iloc[0]["option-type"], "CE")


# ---------------------------------------------------------------------------
# run_query -- limit pushed into SQL, meta-queries, CSV/table formatting
# ---------------------------------------------------------------------------
class RunQueryTests(BaseWarehouseTest):
    def test_limit_pushed_into_sql_for_select(self):
        warehouse.refresh(root=self.root)
        shown, total, elapsed_ms = warehouse.run_query(
            "SELECT * FROM ohlcv ORDER BY symbol, date", limit=3, root=self.root)
        self.assertEqual(len(shown), 3)     # capped even though 8 rows exist
        self.assertEqual(total, 8)          # true count still reported
        self.assertGreaterEqual(elapsed_ms, 0)

    def test_with_query_is_wrapped_too(self):
        sql = "WITH t AS (SELECT * FROM ohlcv) SELECT * FROM t ORDER BY close DESC"
        shown, total, _ = warehouse.run_query(sql, limit=2, root=self.root)
        self.assertEqual(len(shown), 2)
        self.assertEqual(total, 8)
        self.assertEqual(list(shown["close"]), [202.0, 201.0])

    def test_meta_query_runs_as_is_not_wrapped(self):
        shown, total, _ = warehouse.run_query("DESCRIBE ohlcv", limit=1, root=self.root)
        self.assertGreaterEqual(total, 1)
        self.assertLessEqual(len(shown), 1)   # still capped via df.head(cap)

    def test_default_limit_used_when_non_positive(self):
        shown, _, _ = warehouse.run_query("SELECT * FROM ohlcv", limit=0, root=self.root)
        self.assertEqual(len(shown), 8)       # under the default cap of 50

    def test_read_only_connection_rejects_writes(self):
        with self.assertRaises(duckdb.Error):
            warehouse.run_query("CREATE TABLE should_fail AS SELECT 1", root=self.root)


class CLIEntryPointTests(BaseWarehouseTest):
    def test_q_main_csv_output(self):
        buf = io.StringIO()
        with mock.patch.object(warehouse, "_REAL_ROOT", self.root):
            with contextlib.redirect_stdout(buf):
                rc = warehouse.q_main(
                    ["SELECT symbol FROM ohlcv WHERE symbol = 'AAPL'", "--limit", "1", "--csv"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("symbol", out)   # CSV header
        self.assertIn("AAPL", out)

    def test_q_main_table_output_notes_truncation(self):
        buf = io.StringIO()
        with mock.patch.object(warehouse, "_REAL_ROOT", self.root):
            with contextlib.redirect_stdout(buf):
                rc = warehouse.q_main(["SELECT * FROM ohlcv", "--limit", "3"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("showing 3", out)
        self.assertIn("8 row", out)

    def test_q_main_bad_sql_returns_nonzero(self):
        with mock.patch.object(warehouse, "_REAL_ROOT", self.root):
            with contextlib.redirect_stdout(io.StringIO()), \
                 contextlib.redirect_stderr(io.StringIO()) as err:
                rc = warehouse.q_main(["SELECT * FROM table_does_not_exist"])
        self.assertEqual(rc, 1)
        self.assertIn("q:", err.getvalue())

    def test_tables_main(self):
        warehouse.refresh(root=self.root)
        buf = io.StringIO()
        with mock.patch.object(warehouse, "_REAL_ROOT", self.root):
            with contextlib.redirect_stdout(buf):
                rc = warehouse.tables_main([])
        self.assertEqual(rc, 0)
        self.assertIn("ohlcv", buf.getvalue())

    def test_refresh_main(self):
        buf = io.StringIO()
        with mock.patch.object(warehouse, "_REAL_ROOT", self.root):
            with contextlib.redirect_stdout(buf):
                rc = warehouse.refresh_main([])
        self.assertEqual(rc, 0)
        self.assertIn("refreshed", buf.getvalue())

    def test_main_dispatch_unknown_command(self):
        with contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()):
            rc = warehouse.main(["bogus-command"])
        self.assertEqual(rc, 2)

    def test_main_help_flag(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = warehouse.main(["-h"])
        self.assertEqual(rc, 0)
        self.assertIn("usage", buf.getvalue())


# ---------------------------------------------------------------------------
# ticker resolution end-to-end -- sym_report across boards
# ---------------------------------------------------------------------------
class SymReportTests(BaseWarehouseTest):
    def test_resolves_bare_ticker_across_all_boards(self):
        warehouse.refresh(root=self.root)
        lines = warehouse.sym_report("AAPL", root=self.root)
        joined = "\n".join(lines)
        self.assertTrue(lines[0].startswith("AAPL"))
        for label in ("Price/Perf", "Fundamentals", "Capital", "Valuation",
                      "Options", "Short Int", "Attribution", "Bonds"):
            self.assertIn(label, joined)

    def test_exchange_prefix_and_lowercase_resolve_the_same(self):
        warehouse.refresh(root=self.root)
        a = warehouse.sym_report("NASDAQ:aapl", root=self.root)
        b = warehouse.sym_report("aapl", root=self.root)
        self.assertEqual(a[0], b[0])

    def test_market_filter_and_boards_with_no_row_are_omitted(self):
        warehouse.refresh(root=self.root)
        lines = warehouse.sym_report("MSFT", market="US", root=self.root)
        joined = "\n".join(lines)
        self.assertTrue(lines[0].startswith("MSFT"))
        self.assertIn("Price/Perf", joined)
        self.assertIn("Fundamentals", joined)
        # MSFT has no row in valuation/valuation_models/options/attribution/company_bonds
        for label in ("Capital", "Valuation", "Options", "Attribution", "Bonds"):
            self.assertNotIn(label, joined)

    def test_unknown_ticker_reports_no_match(self):
        warehouse.refresh(root=self.root)
        lines = warehouse.sym_report("ZZZZ_NOPE", root=self.root)
        self.assertEqual(len(lines), 1)
        self.assertIn("no match", lines[0])

    def test_sym_main_cli(self):
        warehouse.refresh(root=self.root)
        buf = io.StringIO()
        with mock.patch.object(warehouse, "_REAL_ROOT", self.root):
            with contextlib.redirect_stdout(buf):
                rc = warehouse.sym_main(["AAPL"])
        self.assertEqual(rc, 0)
        self.assertIn("AAPL", buf.getvalue())


# ---------------------------------------------------------------------------
# small formatting helpers -- pure functions
# ---------------------------------------------------------------------------
class FormatHelperTests(unittest.TestCase):
    def test_fmt_val_thousands_and_decimals(self):
        self.assertEqual(warehouse._fmt_val(1234.5), "1,234.50")
        self.assertEqual(warehouse._fmt_val(3.14159), "3.14")
        self.assertIsNone(warehouse._fmt_val(None))
        self.assertIsNone(warehouse._fmt_val(float("nan")))
        self.assertEqual(warehouse._fmt_val("US"), "US")

    def test_row_line_omits_blank_fields(self):
        line = warehouse._row_line("Fundamentals", {"pe": 30.0, "roic": None},
                                    ["pe", "roic", "missing_field"])
        self.assertEqual(line, "Fundamentals pe=30.00")

    def test_row_line_none_row_returns_none(self):
        self.assertIsNone(warehouse._row_line("X", None, ["a"]))

    def test_print_table_empty(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            warehouse._print_table(pd.DataFrame())
        self.assertIn("no rows", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
