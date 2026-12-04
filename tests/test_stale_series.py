"""Locks down: pipeline/qa_stale_series.py -- QA check C18, per-symbol
staleness and holes in ohlcv.parquet (2026-09-25).

INCIDENT. 82 US names (MNST since 08-10, TEAM 08-06, APH 09-02) had no bar for
over a week while the store's max date was current. The only coverage gates
counted symbols per session in aggregate -- 82 of 3,683 is 2%, far inside a
90% floor -- so nothing flagged it for seven weeks.

REAL FUNCTIONS UNDER TEST: qa_stale_series.assess and .c18_stale_series (on a
temp parquet, universe.csv and symbol_status.json). No network.

Hand computation ------------------------------------------------------------
  assess: 41 names in the store on 30 business days (calendar = all 30) plus
  GONE, in universe.csv with no bar at all -> 42 universe names.
  LATE ends at day index 23 -> 30 - 24 = 6 sessions behind > 5 -> stale.
  EDGE ends at index 24 -> 5 behind -> not stale (strictly more than 5).
  GONE -> stale with no bar in the window.  DEAD (delisted) -> retire list,
  not counted: 42 - 1 = 41 names.
  HOLEY: $10M/day, misses indices 25 and 26 -> 2 holes in the trailing 20.
  THIN: $1M/day with the same miss -> under the $5M liquidity bar -> no flag.
  c18: LATE ends at index 19 -> 10 behind; 1 of 40 = 2.5% < 5% -> AMBER.
  Four of 40 stale = 10% >= 5% -> RED.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import qa_stale_series as qs           # noqa: E402

D = pd.bdate_range("2026-08-03", periods=30)


def tape(spec):
    """spec: {symbol: (dates, close, volume)} -> long frame."""
    parts = [pd.DataFrame({"symbol": s, "date": d, "close": c, "volume": v})
             for s, (d, c, v) in spec.items()]
    return pd.concat(parts, ignore_index=True)


class Rep:
    def __init__(self):
        self.checks = []

    def add(self, cid, sev, dataset, market, measured, threshold, verdict):
        self.checks.append(dict(id=cid, severity=sev, market=market,
                                measured=measured, verdict=verdict))

    def ok_summary(self, cid, n, what):
        if n:
            self.add(cid, "OK", "(summary)", None, n, "-", what)


class Assess(unittest.TestCase):
    def setUp(self):
        spec = {f"S{i:02d}": (D, 10.0, 1e6) for i in range(36)}
        spec["LATE"] = (D[:24], 10.0, 1e6)
        spec["EDGE"] = (D[:25], 10.0, 1e6)
        spec["HOLEY"] = (D.delete([25, 26]), 10.0, 1e6)       # $10M/day
        spec["THIN"] = (D.delete([25, 26]), 1.0, 1e6)          # $1M/day
        spec["DEAD"] = (D[:10], 10.0, 1e6)
        self.bars = tape(spec)
        self.uni = {s: "US" for s in spec} | {"GONE": "US"}

    def test_stale_holes_and_retire(self):
        status = {"DEAD": {"status": "delisted"}}
        r = qs.assess(self.bars, self.uni.items(), status)["US"]
        self.assertEqual([s for s, *_ in r["stale"]], ["GONE", "LATE"])
        late = [x for x in r["stale"] if x[0] == "LATE"][0]
        self.assertEqual(late[2], 6)
        self.assertEqual([x[0] for x in r["retire"]], ["DEAD"])
        self.assertEqual([(s, len(d)) for s, d, _ in r["holes"]], [("HOLEY", 2)])
        self.assertEqual(r["names"], 41)                     # 42 universe - DEAD

    def test_retired_name_not_counted_stale(self):
        r = qs.assess(self.bars, self.uni.items(), {})["US"]
        self.assertIn("DEAD", [s for s, *_ in r["stale"]])

    def test_suspension_holds_only_while_the_last_bar_is_unchanged(self):
        # DEAD's last bar is D[9]; a 'suspended' record naming D[9] excludes it,
        # one naming an older bar means it traded since -> judged as stale
        held = {"DEAD": {"status": "suspended", "last_bar": str(D[9].date())}}
        moved = {"DEAD": {"status": "suspended", "last_bar": str(D[5].date())}}
        r1 = qs.assess(self.bars, self.uni.items(), held)["US"]
        r2 = qs.assess(self.bars, self.uni.items(), moved)["US"]
        self.assertEqual([x[:2] for x in r1["retire"]], [("DEAD", "suspended")])
        self.assertIn("DEAD", [s for s, *_ in r2["stale"]])


class C18(unittest.TestCase):
    def run_check(self, spec, status=None):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            tape(spec).to_parquet(tmp / "ohlcv.parquet", index=False)
            pd.DataFrame({"symbol": list(spec), "region": "US"}).to_csv(tmp / "u.csv", index=False)
            (tmp / "st.json").write_text(json.dumps(status or {}))
            rep = Rep()
            qs.c18_stale_series(rep, tmp / "ohlcv.parquet", tmp / "u.csv", tmp / "st.json",
                                today=D[-1])
            return rep.checks

    def test_few_stale_is_amber(self):
        spec = {f"S{i:02d}": (D, 10.0, 1e6) for i in range(39)} | {"LATE": (D[:20], 10.0, 1e6)}
        rows = [c for c in self.run_check(spec) if c["severity"] != "OK"]
        self.assertEqual([(c["severity"], c["measured"]) for c in rows], [("AMBER", "1 stale")])
        self.assertIn("LATE (10 sessions, last", rows[0]["verdict"])

    def test_systemic_is_red(self):
        spec = {f"S{i:02d}": (D, 10.0, 1e6) for i in range(36)}
        spec |= {f"L{i}": (D[:20], 10.0, 1e6) for i in range(4)}        # 4/40 = 10%
        sev = [c["severity"] for c in self.run_check(spec) if c["id"] == "C18"]
        self.assertEqual(sev, ["RED"])

    def test_clean_store_is_ok(self):
        spec = {f"S{i:02d}": (D, 10.0, 1e6) for i in range(40)}
        self.assertEqual([c["severity"] for c in self.run_check(spec)], ["OK"])

    def test_unreadable_store_is_amber_not_crash(self):
        rep = Rep()
        qs.c18_stale_series(rep, "/nonexistent/ohlcv.parquet")
        self.assertEqual([c["severity"] for c in rep.checks], ["AMBER"])


if __name__ == "__main__":
    unittest.main()
