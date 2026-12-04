"""Unit tests for cockpit/tvscan.py's cache key/hit logic and pure helpers.
No network: fetch_quote/fetch_fundamentals/fetch_top (the only functions
that touch scanner.tradingview.com) are always stubbed or patched out here —
the real call is exercised separately by the task's real-run requirement,
not by this suite."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cockpit import tvscan  # noqa: E402


class ResolveMarketTests(unittest.TestCase):
    def test_region_name_case_insensitive(self):
        self.assertEqual(tvscan.resolve_market("US"), "america")
        self.assertEqual(tvscan.resolve_market("india"), "india")
        self.assertEqual(tvscan.resolve_market("INDIA"), "india")

    def test_multi_word_region_name(self):
        self.assertEqual(tvscan.resolve_market("Hong Kong"), "hongkong")

    def test_direct_slug_passthrough(self):
        self.assertEqual(tvscan.resolve_market("america"), "america")
        self.assertEqual(tvscan.resolve_market("hongkong"), "hongkong")

    def test_unknown_market_raises(self):
        with self.assertRaises(ValueError) as ctx:
            tvscan.resolve_market("Wakanda")
        self.assertIn("unknown market", str(ctx.exception))


class MakeArgsKeyTests(unittest.TestCase):
    def test_joins_in_order(self):
        self.assertEqual(tvscan.make_args_key(["AAPL", "MSFT"]), "AAPL|MSFT")

    def test_order_sensitive(self):
        self.assertNotEqual(tvscan.make_args_key(["AAPL", "MSFT"]), tvscan.make_args_key(["MSFT", "AAPL"]))

    def test_stringifies_non_strings(self):
        self.assertEqual(tvscan.make_args_key(["us", "market_cap_basic", 10]), "us|market_cap_basic|10")


class SessionDateTests(unittest.TestCase):
    def test_uses_calendar_date_of_now(self):
        self.assertEqual(tvscan.session_date(datetime(2026, 9, 25, 23, 59)), "2026-09-25")

    def test_defaults_to_today_when_omitted(self):
        self.assertEqual(tvscan.session_date(), datetime.now().date().isoformat())


class CacheRoundTripTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "cache.sqlite"
        self.conn = tvscan.open_cache(self.db_path)
        self.addCleanup(self.conn.close)

    def test_miss_returns_none(self):
        self.assertIsNone(tvscan.cache_get(self.conn, "quote", "AAPL", "2026-09-25"))

    def test_set_then_get_round_trips(self):
        rows = [{"tv": "AAPL", "close": 230.5}]
        tvscan.cache_set(self.conn, "quote", "AAPL", "2026-09-25", rows)
        self.assertEqual(tvscan.cache_get(self.conn, "quote", "AAPL", "2026-09-25"), rows)

    def test_different_session_date_is_a_miss(self):
        tvscan.cache_set(self.conn, "quote", "AAPL", "2026-09-25", [{"tv": "AAPL"}])
        self.assertIsNone(tvscan.cache_get(self.conn, "quote", "AAPL", "2026-09-26"))

    def test_different_args_key_does_not_collide(self):
        tvscan.cache_set(self.conn, "quote", "AAPL", "2026-09-25", [{"tv": "AAPL"}])
        self.assertIsNone(tvscan.cache_get(self.conn, "quote", "MSFT", "2026-09-25"))

    def test_different_preset_does_not_collide(self):
        tvscan.cache_set(self.conn, "quote", "AAPL", "2026-09-25", [{"tv": "AAPL", "kind": "quote"}])
        tvscan.cache_set(self.conn, "fundamentals", "AAPL", "2026-09-25", [{"tv": "AAPL", "kind": "fund"}])
        self.assertEqual(tvscan.cache_get(self.conn, "quote", "AAPL", "2026-09-25")[0]["kind"], "quote")
        self.assertEqual(tvscan.cache_get(self.conn, "fundamentals", "AAPL", "2026-09-25")[0]["kind"], "fund")

    def test_set_twice_overwrites(self):
        tvscan.cache_set(self.conn, "quote", "AAPL", "2026-09-25", [{"v": 1}])
        tvscan.cache_set(self.conn, "quote", "AAPL", "2026-09-25", [{"v": 2}])
        self.assertEqual(tvscan.cache_get(self.conn, "quote", "AAPL", "2026-09-25"), [{"v": 2}])


class GetOrFetchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.conn = tvscan.open_cache(Path(self._tmp.name) / "cache.sqlite")
        self.addCleanup(self.conn.close)
        self.calls = 0

    def _fetch(self):
        self.calls += 1
        return [{"tv": "AAPL", "call": self.calls}]

    def test_miss_calls_fetch_once_and_persists(self):
        rows, source = tvscan.get_or_fetch(self.conn, "quote", "AAPL", "2026-09-25", self._fetch)
        self.assertEqual(source, "live")
        self.assertEqual(self.calls, 1)
        self.assertEqual(tvscan.cache_get(self.conn, "quote", "AAPL", "2026-09-25"), rows)

    def test_hit_never_calls_fetch(self):
        tvscan.cache_set(self.conn, "quote", "AAPL", "2026-09-25", [{"tv": "AAPL", "call": 0}])
        rows, source = tvscan.get_or_fetch(self.conn, "quote", "AAPL", "2026-09-25", self._fetch)
        self.assertEqual(source, "cache")
        self.assertEqual(self.calls, 0)
        self.assertEqual(rows, [{"tv": "AAPL", "call": 0}])

    def test_refresh_calls_fetch_even_on_a_hit(self):
        tvscan.cache_set(self.conn, "quote", "AAPL", "2026-09-25", [{"tv": "AAPL", "call": 0}])
        rows, source = tvscan.get_or_fetch(self.conn, "quote", "AAPL", "2026-09-25", self._fetch, refresh=True)
        self.assertEqual(source, "live")
        self.assertEqual(self.calls, 1)
        self.assertEqual(rows[0]["call"], 1)
        # and the refreshed value is what a later plain get now sees
        self.assertEqual(tvscan.cache_get(self.conn, "quote", "AAPL", "2026-09-25"), rows)

    def test_second_invocation_is_a_hit_after_a_first_miss(self):
        r1, s1 = tvscan.get_or_fetch(self.conn, "top", "us|market_cap_basic|5", "2026-09-25", self._fetch)
        r2, s2 = tvscan.get_or_fetch(self.conn, "top", "us|market_cap_basic|5", "2026-09-25", self._fetch)
        self.assertEqual((s1, s2), ("live", "cache"))
        self.assertEqual(self.calls, 1)          # exactly one request across both invocations
        self.assertEqual(r1, r2)


class PrintRowsTests(unittest.TestCase):
    def test_empty_prints_placeholder(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            tvscan._print_rows([])
        self.assertIn("no rows", buf.getvalue())

    def test_prints_a_header_and_one_line_per_row(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            tvscan._print_rows([{"tv": "AAPL", "close": 230.5}, {"tv": "MSFT", "close": 500.1}])
        lines = [l for l in buf.getvalue().splitlines() if l.strip()]
        self.assertEqual(len(lines), 3)          # header + 2 rows
        self.assertIn("AAPL", lines[1])
        self.assertIn("MSFT", lines[2])


class MainCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_patch = patch.object(tvscan, "DEFAULT_DB", Path(self._tmp.name) / "cache.sqlite")
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)

    def test_unknown_preset_exits_nonzero(self):
        with self.assertRaises(SystemExit):
            tvscan.main(["bogus", "AAPL"])

    def test_top_wrong_arg_count_returns_2(self):
        self.assertEqual(tvscan.main(["top", "us"]), 2)

    def test_top_unknown_market_returns_2(self):
        self.assertEqual(tvscan.main(["top", "Wakanda", "market_cap_basic"]), 2)

    def test_top_non_integer_n_returns_2(self):
        self.assertEqual(tvscan.main(["top", "us", "market_cap_basic", "ten"]), 2)

    def test_quote_hits_network_once_then_serves_from_cache(self):
        calls = {"n": 0}

        def stub(symbols):
            calls["n"] += 1
            return [{"tv": s, "close": 1.0} for s in symbols]

        with patch.object(tvscan, "fetch_quote", side_effect=stub):
            buf1 = io.StringIO()
            with redirect_stdout(buf1):
                rc1 = tvscan.main(["quote", "AAPL"])
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = tvscan.main(["quote", "AAPL"])

        self.assertEqual((rc1, rc2), (0, 0))
        self.assertEqual(calls["n"], 1)          # second call was a cache hit — no second network call
        self.assertIn("source=live", buf1.getvalue())
        self.assertIn("source=cache", buf2.getvalue())

    def test_refresh_forces_a_second_network_call(self):
        calls = {"n": 0}

        def stub(symbols):
            calls["n"] += 1
            return [{"tv": s, "close": float(calls["n"])} for s in symbols]

        with patch.object(tvscan, "fetch_quote", side_effect=stub):
            tvscan.main(["quote", "AAPL"])
            tvscan.main(["quote", "AAPL", "--refresh"])

        self.assertEqual(calls["n"], 2)

    def test_printed_rows_are_capped_at_max_rows_even_when_more_are_cached(self):
        many = [{"tv": f"T{i}", "close": i} for i in range(50)]

        with patch.object(tvscan, "fetch_top", return_value=many):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = tvscan.main(["top", "us", "market_cap_basic", "30"])

        self.assertEqual(rc, 0)
        printed_data_lines = [l for l in buf.getvalue().splitlines() if l.startswith("T")]
        self.assertEqual(len(printed_data_lines), tvscan.MAX_ROWS)
        # but the full 50 rows a fetch actually returned are what got cached
        conn = tvscan.open_cache(tvscan.DEFAULT_DB)
        try:
            cached = tvscan.cache_get(conn, "top", tvscan.make_args_key(["us", "market_cap_basic", 30]),
                                       tvscan.session_date())
        finally:
            conn.close()
        self.assertEqual(len(cached), 50)


if __name__ == "__main__":
    unittest.main()
