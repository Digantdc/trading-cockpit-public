"""SEC commitments (pipeline/build_commitments.py): what US filers owe and are owed, by year.

    python3 -m pytest -q tests/test_build_commitments.py
"""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import build_commitments as C  # noqa: E402

TODAY = dt.date(2026, 11, 30)
OP = "LesseeOperatingLeaseLiabilityPayments"


def table(F, prefix, cik, end, total=None, rem=None, ys=(), later=None):
    names = ["NextTwelveMonths", "YearTwo", "YearThree", "YearFour", "YearFive"]
    if total is not None:
        C._put(F, prefix + "Due", cik, end, total)
    if rem is not None:
        C._put(F, prefix + "RemainderOfFiscalYear", cik, end, rem)
    for n, v in zip(names, ys):
        if v is not None:
            C._put(F, prefix + "Due" + n, cik, end, v)
    if later is not None:
        C._put(F, prefix + "DueAfterYearFive", cik, end, later)
    return F


class Schedules(unittest.TestCase):
    def rec(self, F):
        return C.schedule(F, C.SCHED["oplease"], 1, TODAY)

    def test_rows_that_add_up_are_kept_as_filed(self):
        F = table({}, OP, 1, "2026-09-30", 100e6, 10e6, [30e6, 20e6, 15e6, 10e6, 5e6], 10e6)
        r, why = self.rec(F)
        self.assertIsNone(why)
        self.assertEqual((r["v"], r["s"]["rem"], r["s"]["y"], r["s"]["later"]), (100.0, 10.0, [30.0, 20.0, 15.0, 10.0, 5.0], 10.0))

    def test_rows_that_do_not_add_up_keep_only_the_total(self):
        F = table({}, OP, 1, "2025-12-31", 808e6, None, [100e6, 100e6, 100e6, 100e6, 100e6], 84e6)
        r, why = self.rec(F)
        self.assertEqual(r, {"v": 808.0, "end": "2025-12-31"})
        self.assertIn("add up to 584M, the total is 808M", why)

    def test_without_a_total_the_rows_must_reach_thereafter(self):
        self.assertIsNone(self.rec(table({}, OP, 1, "2026-03-01", None, None, [10e6, 10e6, 10e6]))[0])
        r, _ = self.rec(table({}, OP, 1, "2026-03-01", None, None, [10e6, 10e6, 10e6, 5e6, 5e6], 60e6))
        self.assertEqual(r["v"], 100.0)

    def test_the_newest_total_goes_with_the_newest_schedule_that_adds_up(self):
        F = table({}, OP, 1, "2025-12-31", 100e6, None, [40e6, 30e6, 20e6, 5e6, 5e6], 0)
        C._put(F, OP + "Due", 1, "2026-09-30", 110e6)             # the 10-Q tags only the total
        r, _ = self.rec(F)
        self.assertEqual((r["v"], r["end"], r["s"]["end"]), (110.0, "2026-09-30", "2025-12-31"))

    def test_old_facts_and_negative_values_are_ignored(self):
        F = table({}, OP, 1, "2024-12-31", 100e6, None, [50e6, 50e6])
        self.assertEqual(self.rec(F), (None, None))
        C._put(F, OP + "Due", 1, "2026-09-30", -5e6)
        self.assertEqual(self.rec(F), (None, None))


class CrossCheck(unittest.TestCase):
    def test_agreement_is_measured_only_on_facts_both_sources_have(self):
        facts = {"T": {1: {"2026-09-30": 100.0, "2025-12-31": 90.0}}}
        chk = C.verify({"T": {1: {"2026-09-30": 100.2}}}, facts, {1})
        self.assertEqual((chk["n"], chk["equal"], chk["share"]), (1, 1, 1.0))
        self.assertEqual(C.verify({"T": {1: {"2026-09-30": 150.0}}}, facts, {1})["share"], 0.0)

    def run_build(self, frames, facts):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "commitments.json"
            out.write_text(json.dumps({"as_of": "yesterday", "co": {"OLD": {}}}))
            with mock.patch.object(C, "load_cik_map", lambda e: {"AAA": 1}), \
                    mock.patch.object(C, "load_universe", lambda: {"AAA": {}}), \
                    mock.patch.object(C, "fetch", lambda *a, **k: (frames, [])), \
                    mock.patch.object(C, "from_facts", lambda **k: (facts, {1})):
                rc = C.build(offline=True, out=out, log=lambda *a: None)
            return rc, json.loads(out.read_text())

    def test_a_bad_pull_keeps_yesterdays_file(self):
        ends = [f"20{y:02d}-12-31" for y in range(25, 26)] + ["2026-03-31", "2026-06-30", "2026-09-30"]
        facts = {t: {1: {e: 100.0 for e in ends}} for t in C.ALL_TAGS[:20]}
        bad = {t: {1: {e: 777.0 for e in ends}} for t in C.ALL_TAGS[:20]}
        rc, kept = self.run_build(bad, facts)
        self.assertEqual((rc, kept["as_of"]), (3, "yesterday"))
        rc, new = self.run_build(facts, facts)
        self.assertEqual(rc, 0)
        self.assertEqual(new["check"]["share"], 1.0)


class Privacy(unittest.TestCase):
    def test_the_contact_comes_only_from_the_environment(self):
        src = (ROOT / "pipeline" / "build_commitments.py").read_text(encoding="utf-8")
        self.assertNotIn("sec_ua", src)
        self.assertNotIn("read_text()", src.split("def build(")[0])           # nothing opens env.sh before the build
        self.assertNotIn('"env.sh"', src)

    def test_without_a_contact_no_request_is_made(self):
        seen = {}

        class FakeEdgar:
            def __init__(self, **kw):
                seen.update(kw)
                self.stats, self.offline = {}, kw.get("offline")

            def cached(self, rel, age):
                return None

            def get_json(self, *a, **k):
                raise AssertionError("a request was attempted")

        with mock.patch.dict(C.os.environ, {"SEC_CONTACT": ""}), mock.patch.object(C, "Edgar", FakeEdgar), \
                mock.patch.object(C, "load_cik_map", lambda e: {}), mock.patch.object(C, "load_universe", lambda: {}), \
                mock.patch.object(C, "from_facts", lambda **k: ({}, set())), tempfile.TemporaryDirectory() as d:
            self.assertEqual(C.build(out=Path(d) / "x.json", log=lambda *a: None), 0)
        self.assertTrue(seen["offline"])
        self.assertNotIn("@", seen["ua"])


class RealFilers(unittest.TestCase):
    """the cached companyfacts files: the tags really exist and the tables really add up"""

    @unittest.skipUnless(C.FACTS.is_dir(), "no companyfacts cache on this machine")
    def test_most_filed_lease_tables_add_up(self):
        F, ciks = C.from_facts(today=TODAY)
        got = [C.schedule(F, C.SCHED["oplease"], cik, TODAY)[0] for cik in ciks]
        got = [r for r in got if r]
        self.assertGreater(len(got), 40)
        self.assertGreater(sum("s" in r for r in got) / len(got), 0.9)


if __name__ == "__main__":
    unittest.main()
