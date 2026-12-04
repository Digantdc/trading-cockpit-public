"""Offline tests for the Commodities insight lane (baserates/commodities.py +
engine_commodities_insights.py). No network, no IBKR; the block test reads the
staged file when it exists."""
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import insights_lib as L  # noqa: E402
import baserates as BR  # noqa: E402
from baserates import commodities as CM  # noqa: E402


class TestRollFree(unittest.TestCase):
    def test_roll_day_uses_new_contract_base(self):
        # old contract 100 -> 101; roll day: the new contract (prior close 90) settles 91.
        # Additive back-adjustment = 90 - 101 = -11 on history before the roll.
        idx = pd.bdate_range("2024-01-01", periods=4)
        unadj = pd.Series([100.0, 101.0, 91.0, 92.0], idx)
        adj = pd.Series([89.0, 90.0, 91.0, 92.0], idx)
        r = CM.roll_free(adj, unadj)
        self.assertAlmostEqual(r.iloc[0], 1 / 100)      # old contract 100 -> 101
        self.assertAlmostEqual(r.iloc[1], 1 / 90)       # roll day: new contract 90 -> 91 (no roll gap)
        self.assertAlmostEqual(r.iloc[2], 1 / 91)

    def test_negative_adjusted_level_never_divided(self):
        idx = pd.bdate_range("2024-01-01", periods=3)
        unadj = pd.Series([20.0, 21.0, 20.0], idx)
        adj = pd.Series([-40.0, -39.0, -40.0], idx)
        r = CM.roll_free(adj, unadj)
        self.assertTrue(np.all(np.abs(r.values) < 0.06))


class TestRules(unittest.TestCase):
    def test_ids_prefixed_unique_and_hashable(self):
        ids = [r["id"] for r in CM.RULES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(i.startswith("cm_") for i in ids))
        for r in CM.RULES:
            self.assertEqual(len(BR.hash_rule(r)), 40)

    def test_ovx_signals_move_to_next_session(self):
        for k in ("cm_ovx_xle", "cm_ovx_spy", "cm_ovx_xle_vm", "cm_ovx_omc", "cm_ovx_nifty"):
            self.assertEqual(CM.RULE[k]["params"]["align"], "next", k)

    def test_last_full_week(self):
        self.assertEqual(str(CM.last_full_week("2026-09-25").date()), "2026-09-18")  # Friday -> previous Friday
        self.assertEqual(str(CM.last_full_week("2026-09-26").date()), "2026-09-25")  # Saturday -> that Friday


class TestBlock(unittest.TestCase):
    OUT = ROOT / "data" / "insights" / "commodities.json"

    @unittest.skipUnless((ROOT / "data" / "insights" / "commodities.json").exists(), "block not built")
    def test_block_contract(self):
        b = json.loads(self.OUT.read_text())
        if b["status"] == "failed":
            self.skipTest("engine failed: " + str(b.get("error")))
        self.assertEqual(L.validate_face_block(b, "commodities"), [])
        self.assertIsNone(b["verdict"]["label"])  # no VALIDATED forecasting term -> state line
        self.assertTrue(b["verdict"]["equity_line"].startswith("For your equities:"))
        self.assertNotIn("1.4", b["verdict"]["equity_line"])
        for f in b["findings"]:
            self.assertLessEqual(len(f["title"].split()), 8, f["title"])
            self.assertTrue(f["implication"].startswith("For your equities:"))
        for t in b["tables"]:
            if t["id"] == "cm_transmission_owner":
                self.assertTrue(t["private"])
                self.assertTrue(all(r.get("private") for r in t["rows"]))
            for c in t["columns"]:
                self.assertNotRegex(c["label"].lower(), "fair|upside|target price|consensus")
        for r in b["recs"]:
            if any(f in r["finding_ids"] for f in ("cm_f_transmission",)) and "Of your names" in r["text"]:
                self.assertTrue(r["private"])
        pub = L.strip_private(b)
        self.assertFalse(any(t["id"] == "cm_transmission_owner" for t in pub["tables"]))


if __name__ == "__main__":
    unittest.main()
