"""Crypto face: rules, beta maths and the engine block (no network; reads the local store only)."""
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import baserates as BR  # noqa: E402
import baserates.crypto as C  # noqa: E402
import engine_crypto_insights as E  # noqa: E402
import insights_lib as L  # noqa: E402

STORE = ROOT / "data" / "xasset_history.parquet"


class TestRules(unittest.TestCase):
    def test_ids_unique_prefixed_and_hashed(self):
        ids = [r["id"] for r in C.RULES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(i.startswith("cr_") for i in ids))
        self.assertTrue(all(len(BR.hash_rule(r)) == 40 for r in C.RULES))

    def test_premium_excluded_everywhere(self):
        blob = json.dumps([r["params"] for r in C.RULES])
        for s in C.EXCLUDED:
            self.assertNotIn(s, blob)

    def test_ledger_unchanged(self):
        """Every registered crypto rule still hashes to its first registration (no silent edits)."""
        led = json.loads((ROOT / "data" / "insights_rule_ledger.json").read_text())
        for r in C.RULES:
            if r["id"] in led:
                self.assertEqual(led[r["id"]]["hash"], BR.hash_rule(r), r["id"])


class TestMaths(unittest.TestCase):
    def test_regime_band(self):
        self.assertEqual(C.regime(0.8, 0.4), "BTC-led")
        self.assertEqual(C.regime(0.3, 0.5), "QQQ-led")
        self.assertEqual(C.regime(0.50, 0.45), "mixed")

    def test_beta_frame_matches_beta_stats(self):
        rng = np.random.default_rng(1)
        idx = pd.bdate_range("2024-01-01", periods=420)
        b = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.03, len(idx)))), idx)
        q = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx)))), idx)
        rb, rq = np.log(b).diff().fillna(0), np.log(q).diff().fillna(0)
        x = pd.Series(50 * np.exp(np.cumsum(1.3 * rb + 0.5 * rq + rng.normal(0, 0.01, len(idx)))), idx)
        x.iloc[100:103] = np.nan
        ref = C.beta_stats(x, b, q)
        got = E.beta_frame(pd.DataFrame({"X": x}), b, q, C)["X"]
        for k in ("beta_btc", "beta_qqq", "corr_btc", "corr_qqq"):
            self.assertAlmostEqual(ref[k], got[k], places=10)
        self.assertEqual(ref["weeks"], got["weeks"])
        self.assertGreater(got["beta_btc"], 1.0)


@unittest.skipUnless(STORE.exists(), "store not present")
class TestEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.block = E.build()

    def test_contract(self):
        self.assertEqual(L.validate_face_block(self.block, "crypto"), [])

    def test_state_line_not_verdict(self):
        v = self.block["verdict"]
        self.assertIsNone(v["label"])
        self.assertIn(v["tone"], ("neutral", "amber"))
        self.assertTrue(v["equity_line"].startswith("For your equities:"))
        self.assertIn("No validated equity-timing signal", v["text"])

    def test_private_rows_strip(self):
        pub = L.strip_private(self.block)
        self.assertFalse(any(t.get("private") for t in pub["tables"]))
        self.assertFalse(any(r.get("private") for r in pub["recs"]))
        self.assertEqual(pub["tables"][0]["id"], "cr_exposure")

    def test_recs_obey_gate(self):
        ev = self.block["evidence"]
        for r in self.block["recs"]:
            if r["text"].startswith("Context"):
                continue
            fids = r["finding_ids"]
            eids = [f["evidence_id"] for f in self.block["findings"] if f["id"] in fids]
            ok = any(ev[e]["label"] == "VALIDATED" and ev[e].get("material") for e in eids)
            null_rec = all(ev[e]["label"] == "NULL" for e in eids)  # "do not time" recs change nothing
            self.assertTrue(ok or null_rec, r["text"])


if __name__ == "__main__":
    unittest.main()
