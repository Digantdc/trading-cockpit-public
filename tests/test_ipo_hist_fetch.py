"""pipeline/ipo_hist_fetch.py — the history orchestrator (no network: fake modules via an importer).

REAL FUNCTIONS UNDER TEST: load_module (missing module / import error / no fetch() are skips, never
fatal), run_market (checkpoint written per market at once, merged into the previous one — tonight wins,
old fields fill blanks, rows only the checkpoint has are kept; --replace; invalid rows dropped; a failing
or empty module keeps the checkpoint and records the failure), main() (--only, --recent N -> the window,
--offline sets the archive-only flag, --status, --strict exit code).
"""
import io
import shutil
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402
import ipo_hist_fetch as f  # noqa: E402

ic.FX_LIVE = False


def _row(cc="JP", code="480A", day="2025-12-25", **kw):
    r = dict(id=f"{cc.lower()}:{code}", cc=cc, market=ic.CC_MARKET[cc], ticker=code, name=f"Co {code}",
             list_date=day, currency=ic.CC_CCY[cc])
    r.update(kw)
    return r


def _module(rows=None, exc=None, seen=None):
    m = types.ModuleType("fake")
    m.SOURCE = {"id": "fake", "label": "Fake exchange", "url": "https://x.test", "market": "Japan"}

    def fetch(since, until, budget):
        if seen is not None:
            seen.append((since, until, budget))
        if exc:
            raise exc
        return [dict(r) for r in (rows or [])]
    m.fetch = fetch
    m.LAST_INFO = {"requests": 3}
    return m


def _importer(mods):
    def imp(name):
        cc = name.rsplit("_", 1)[-1]
        v = mods.get(cc)
        if v is None:
            e = ModuleNotFoundError(f"No module named {name!r}")
            e.name = name
            raise e
        if isinstance(v, Exception):
            raise v
        return v
    return imp


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._old = (hc.HIST_DIR, hc.OFFLINE)
        hc.set_dirs(self.tmp)
        self.log = []

    def tearDown(self):
        hc.set_dirs(self._old[0])
        hc.OFFLINE = self._old[1]
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestLoad(Base):
    def test_missing_module_is_a_skip_with_a_reason(self):
        mod, why = f.load_module("kr", _importer({}))
        self.assertIsNone(mod)
        self.assertEqual(why, "module not written yet")

    def test_import_error_and_no_fetch_are_skips(self):
        self.assertIn("import error", f.load_module("tw", _importer({"tw": SyntaxError("bad")}))[1])
        self.assertEqual(f.load_module("cn", _importer({"cn": types.ModuleType("x")}))[1], "module has no fetch()")
        # a module whose OWN import fails on a missing dependency is an import error, not 'not written'
        dep = ModuleNotFoundError("No module named 'lxml'")
        dep.name = "lxml"
        self.assertIn("import error", f.load_module("in", _importer({"in": dep}))[1])


class TestRunMarket(Base):
    def test_missing_module_keeps_going(self):
        st = f.run_market("kr", "2021-01-01", "2026-10-16", 10, importer=_importer({}), log=self.log.append)
        self.assertFalse(st["ok"])
        self.assertTrue(self.log[0].startswith("WARN kr: skipped"))
        self.assertIsNone(hc.read_checkpoint("kr"))

    def test_checkpoint_written_and_merged(self):
        imp = _importer({"jp": _module([_row(industry="IT"), _row(code="478A", day="2025-12-24")])})
        st = f.run_market("jp", "2021-01-01", "2026-10-16", 10, importer=imp, log=self.log.append)
        self.assertTrue(st["ok"])
        self.assertEqual(hc.read_checkpoint("jp")["n"], 2)
        # a recent refetch: one row changes, one row is not refetched -> kept; a blank never erases
        imp2 = _importer({"jp": _module([_row(name="LiB Consulting", industry=None)])})
        st = f.run_market("jp", "2025-12-01", "2026-10-16", 10, importer=imp2, log=self.log.append)
        ck = hc.read_checkpoint("jp")
        rows = {r["id"]: r for r in ck["rows"]}
        self.assertEqual(set(rows), {"jp:480A", "jp:478A"})
        self.assertEqual(rows["jp:480A"]["name"], "LiB Consulting")
        self.assertEqual(rows["jp:480A"]["industry"], "IT")
        self.assertEqual(ck["since"], "2021-01-01")                    # the full window survives a recent run
        self.assertEqual(ck["source"]["ok"], True)
        self.assertEqual(ck["source"]["fetched"], 1)
        self.assertIn("requests", ck["source"]["note"])

    def test_replace_drops_old_rows_inside_the_window(self):
        f.run_market("jp", "2021-01-01", "2026-10-16", 10,
                     importer=_importer({"jp": _module([_row(), _row(code="478A", day="2025-12-24")])}),
                     log=self.log.append)
        f.run_market("jp", "2025-12-01", "2026-10-16", 10, replace=True,
                     importer=_importer({"jp": _module([_row()])}), log=self.log.append)
        self.assertEqual([r["id"] for r in hc.read_checkpoint("jp")["rows"]], ["jp:480A"])

    def test_invalid_and_foreign_rows_are_dropped(self):
        rows = [_row(), _row(code="BAD", day="2025-13-01"), _row(cc="KR", code="005930")]
        st = f.run_market("jp", "2021-01-01", "2026-10-16", 10, importer=_importer({"jp": _module(rows)}),
                          log=self.log.append)
        self.assertEqual(st["dropped"], 2)
        self.assertEqual(hc.read_checkpoint("jp")["n"], 1)

    def test_failing_or_empty_module_keeps_the_checkpoint(self):
        f.run_market("jp", "2021-01-01", "2026-10-16", 10, importer=_importer({"jp": _module([_row()])}),
                     log=self.log.append)
        st = f.run_market("jp", "2021-01-01", "2026-10-16", 10,
                          importer=_importer({"jp": _module(exc=ic.IpoFetchError("host down"))}), log=self.log.append)
        self.assertFalse(st["ok"])
        ck = hc.read_checkpoint("jp")
        self.assertEqual(ck["n"], 1)
        self.assertFalse(ck["source"]["ok"])
        self.assertIn("host down", ck["source"]["error"])
        st = f.run_market("jp", "2021-01-01", "2026-10-16", 10, importer=_importer({"jp": _module([])}),
                          log=self.log.append)
        self.assertEqual(st["note"], "0 valid rows")
        self.assertEqual(hc.read_checkpoint("jp")["n"], 1)


class TestMain(Base):
    def _run(self, argv, mods):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = f.main(argv, importer=_importer(mods))      # never the real modules: no network in tests
        return code, buf.getvalue()

    def test_only_and_recent_window(self):
        seen = []
        code, out = self._run(["--only", "jp,kr", "--recent", "2", "--until", "2026-10-16"],
                              {"jp": _module([_row(day="2026-10-01")], seen=seen)})
        self.assertEqual(code, 0)
        self.assertEqual(seen, [("2026-09-01", "2026-10-16", f.DEFAULT_BUDGET["jp"])])
        self.assertIn("WARN kr: skipped", out)
        self.assertIn("WARN markets not refreshed: KR", out)
        self.assertNotIn("OK   us", out)
        self.assertNotIn("WARN us", out)

    def test_strict_exit_code_and_budget(self):
        seen = []
        code, _ = self._run(["--only", "jp,cn", "--strict", "--budget", "7"],
                            {"jp": _module([_row()], seen=seen)})
        self.assertEqual(code, 1)
        self.assertEqual(seen[0][2], 7)

    def test_offline_flag_and_status(self):
        code, out = self._run(["--only", "jp", "--offline"], {"jp": _module([_row()])})
        self.assertTrue(hc.OFFLINE)
        self.assertIn("OFFLINE", out)
        code, out = self._run(["--status"], {})
        self.assertIn("jp:     1 rows", out)
        self.assertIn("2025", out)


if __name__ == "__main__":
    unittest.main()
