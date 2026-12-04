"""engine_options_india metadata build: an unanswered probe is not "not F&O" (2026-10-17).
No network: fetch_meta_one / _get are monkeypatched; META_PATH points at a temp dir."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import engine_options_india as E  # noqa: E402

AS_OF = dt.date(2026, 10, 16)
SERIES = [{"exp": 20261027, "lot": 75, "strikes": [100.0]},
          {"exp": 20261124, "lot": 75, "strikes": [100.0]}]


def _universe(syms):
    return pd.DataFrame({"region": ["India"] * len(syms)}, index=syms)


def _fno(root):
    return {"fno": True, "tvcode": root, "root": root, "exercise": "european",
            "series": SERIES}


class GetTest(unittest.TestCase):
    def test_404_is_not_fno_and_429_is_unanswered(self):
        import urllib.error
        for code, want in ((404, False), (429, None), (503, None)):
            err = urllib.error.HTTPError("u", code, "x", {}, None)
            with mock.patch.object(E.urllib.request, "urlopen", side_effect=err):
                self.assertIs(E.fetch_meta_one("ABC", 100.0, AS_OF)["fno"], want, code)
        with mock.patch.object(E.urllib.request, "urlopen", side_effect=TimeoutError()):
            self.assertIsNone(E.fetch_meta_one("ABC", 100.0, AS_OF)["fno"])

    def test_200_without_options_info_is_unanswered(self):
        with mock.patch.object(E, "_get", return_value=(200, "<html>challenge</html>")):
            self.assertIsNone(E.fetch_meta_one("ABC", 100.0, AS_OF)["fno"])


class DiscoverScan2Test(unittest.TestCase):
    def test_roots_expiries_and_absence(self):
        reply = {"totalCount": 4, "symbols": [
            {"s": "NSE:M&M261027C3900", "f": ["M&M", 20261027]},
            {"s": "NSE:M&M261124C3900", "f": ["M&M", 20261124]},
            {"s": "NSE:BAJAJ_AUTO261027C9000", "f": ["BAJAJ_AUTO", 20261027]},
            {"s": "NSE:OLD261001C1", "f": ["OLD", 20261001]}]}
        with mock.patch.object(E, "_post_json", return_value=(200, json.dumps(reply))) as pj, \
                mock.patch.object(E.time, "sleep", lambda *_: None):
            out = E.discover_scan2([("M&M", "M&M.NS"), ("BAJAJ-AUTO", "BAJAJ-AUTO.NS"),
                                    ("NOTFO", "NOTFO.NS")], AS_OF)
        self.assertEqual(out["M&M.NS"]["root"], "M&M")
        self.assertEqual([s["exp"] for s in out["M&M.NS"]["series"]], [20261027, 20261124])
        self.assertEqual(out["BAJAJ-AUTO.NS"]["root"], "BAJAJ_AUTO")
        self.assertFalse(out["NOTFO.NS"]["fno"])
        vals = pj.call_args[0][1]["index_filters"][0]["values"]
        self.assertIn("NSE:M&M", vals)
        self.assertIn("NSE:BAJAJ_AUTO", vals)

    def test_failed_or_truncated_chunk_proves_nothing(self):
        for reply in (None, json.dumps({"totalCount": 9, "symbols": []})):
            with mock.patch.object(E, "_post_json", return_value=(0 if reply is None else 200, reply)), \
                    mock.patch.object(E.time, "sleep", lambda *_: None):
                self.assertEqual(E.discover_scan2([("NOTFO", "NOTFO.NS")], AS_OF), {})


class DiscoverEmptyChunkTest(unittest.TestCase):
    def test_empty_chunk_trusted_only_when_another_chunk_answered(self):
        pos = json.dumps({"totalCount": 1, "symbols": [{"s": "x", "f": ["NIFTY", 20261027]}]})
        empty = json.dumps({"totalCount": 0})
        with mock.patch.object(E, "DISCOVER_CHUNK", 1), \
                mock.patch.object(E.time, "sleep", lambda *_: None):
            with mock.patch.object(E, "_post_json", side_effect=[(200, pos), (200, empty)]):
                out = E.discover_scan2([("NIFTY", "NIFTY"), ("NOTFO", "NOTFO.NS")], AS_OF)
            self.assertTrue(out["NIFTY"]["fno"])
            self.assertFalse(out["NOTFO.NS"]["fno"])
            with mock.patch.object(E, "_post_json", side_effect=[(200, empty), (200, empty)]):
                self.assertEqual(E.discover_scan2([("NIFTY", "NIFTY"), ("NOTFO", "NOTFO.NS")],
                                                  AS_OF), {})   # all-empty = maybe throttled


class BuildMetaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.meta_path = Path(self.tmp.name) / "india_options_meta.json"
        self.p = [mock.patch.object(E, "META_PATH", self.meta_path),
                  mock.patch.object(E, "META_STAGGER", 0),
                  mock.patch.object(E, "META_RETRY_PAUSE", 0),
                  mock.patch.object(E, "META_MIN_FNO", 1),       # tiny synthetic universes
                  mock.patch.object(E.time, "sleep", lambda *_: None),
                  # the scan2 fallback answers nothing unless a test says otherwise
                  mock.patch.object(E, "discover_scan2", return_value={})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.tmp.cleanup()

    def test_retry_recovers_throttled_probes(self):
        calls = {}

        def fake(code, spot, as_of):
            calls[code] = calls.get(code, 0) + 1
            if code == "NOTFO":
                return {"fno": False}
            if calls[code] == 1:                   # first answer throttled for all F&O
                return {"fno": None, "why": "http 429"}
            return _fno(code)
        with mock.patch.object(E, "fetch_meta_one", side_effect=fake):
            m = E.build_meta(_universe(["RELIANCE.NS", "NOTFO.NS"]), {}, AS_OF)
        s = m["symbols"]
        self.assertTrue(s["NIFTY"]["fno"] and s["BANKNIFTY"]["fno"] and s["RELIANCE.NS"]["fno"])
        self.assertFalse(s["NOTFO.NS"]["fno"])
        self.assertTrue(m["complete"])

    def test_blocked_pages_resolved_by_scan2(self):
        with mock.patch.object(E, "fetch_meta_one",
                               return_value={"fno": None, "why": "http 403"}) as fm, \
                mock.patch.object(E, "discover_scan2", side_effect=lambda left, as_of: {
                    s: (_fno(c) if c != "NOTFO" else {"fno": False}) for c, s in left}):
            m = E.build_meta(_universe([f"S{i}.NS" for i in range(40)] + ["NOTFO.NS"]),
                             {}, AS_OF)
        # breaker trips after META_BLOCK_MISS (+ in-flight), retry pass stops after
        # META_RETRY_MAX_MISS: the blocked pages are not hammered 1,137 times
        self.assertLessEqual(fm.call_count,
                             E.META_BLOCK_MISS + E.META_WORKERS + E.META_RETRY_MAX_MISS)
        self.assertGreaterEqual(fm.call_count, E.META_BLOCK_MISS + E.META_RETRY_MAX_MISS)
        self.assertTrue(m["complete"])
        self.assertTrue(m["symbols"]["NIFTY"]["fno"] and m["symbols"]["S7.NS"]["fno"])
        self.assertFalse(m["symbols"]["NOTFO.NS"]["fno"])

    def test_thin_build_is_never_complete(self):
        with mock.patch.object(E, "META_MIN_FNO", 150), \
                mock.patch.object(E, "fetch_meta_one", side_effect=lambda c, s, a: _fno(c)):
            m = E.build_meta(_universe(["RELIANCE.NS"]), {}, AS_OF)
        self.assertFalse(m["complete"])                      # 3 F&O < 150

    def test_unanswered_keeps_previous_entry_and_marks_incomplete(self):
        prev = {"NIFTY": _fno("NIFTY"), "BANKNIFTY": _fno("BANKNIFTY"),
                "RELIANCE.NS": _fno("RELIANCE")}
        self.meta_path.write_text(json.dumps({"built": "2026-10-01", "symbols": prev}))
        with mock.patch.object(E, "fetch_meta_one",
                               return_value={"fno": None, "why": "http 429"}):
            m = E.load_or_build_meta(_universe(["RELIANCE.NS", "NEW.NS"]), {}, AS_OF)
        s = m["symbols"]
        self.assertTrue(s["RELIANCE.NS"]["fno"] and s["RELIANCE.NS"]["carried"])
        self.assertTrue(s["NIFTY"]["fno"])
        self.assertFalse(s["NEW.NS"]["fno"])
        self.assertTrue(s["NEW.NS"]["unverified"])
        self.assertFalse(m["complete"])
        on_disk = json.loads(self.meta_path.read_text())
        self.assertFalse(on_disk["complete"])
        # an incomplete cache is not reused: the next run rebuilds
        with mock.patch.object(E, "build_meta", return_value={"built": "x", "symbols": {},
                                                             "complete": True}) as bm:
            E.load_or_build_meta(_universe(["RELIANCE.NS"]), {}, AS_OF)
            bm.assert_called_once()

    def test_complete_fresh_cache_is_reused(self):
        good = {"built": "2026-10-14", "complete": True,
                "symbols": {"NIFTY": _fno("NIFTY")}}
        self.meta_path.write_text(json.dumps(good))
        with mock.patch.object(E, "build_meta") as bm:
            m = E.load_or_build_meta(_universe([]), {}, AS_OF)
            bm.assert_not_called()
        self.assertEqual(m["built"], "2026-10-14")


if __name__ == "__main__":
    unittest.main()
