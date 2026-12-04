"""Offline tests for the 2026-09-25 verifier fixes to the Macro insight layer:
- the assembler carries the in-sample disclosure (sample_note) and slim level 4
  blanks method/measured_at only on NULL rows listed solely under 'Tested, no edge';
- the gauges engine's 3+-flag action wording is gated on the materiality flag;
- the crypto engine no longer extends the QQQ/IWM null to India/Asia or states the
  beta x -10% illustration in the past tense.
No network, no data files beyond the committed fixture."""
import copy
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import build_macro_insights as B  # noqa: E402
import insights_lib as L  # noqa: E402

FIX = json.loads((ROOT / "macro_insights" / "fixture_macro_insights.json").read_text())


class TestAssemblerFix(unittest.TestCase):
    def test_sample_note_text(self):
        self.assertIn("in-sample", B.SAMPLE_NOTE)
        self.assertIn(B.LEDGER_START, B.SAMPLE_NOTE)

    def test_level4_blanks_only_tested_only_null_rows(self):
        faces = copy.deepcopy(FIX["faces"])
        for face, b in faces.items():
            strong = B.referenced_ids(b, skip=("evidence", "tested_null"))
            out = B.slim_block(b, 4)
            self.assertEqual(L.validate_face_block(out, face), [], face)
            for k, e in out["evidence"].items():
                src = b["evidence"][k]
                if src.get("label") == "NULL" and k not in strong:
                    self.assertIsNone(e.get("method"), k)
                    self.assertIsNone(e.get("measured_at"), k)
                    self.assertIn("method", e)  # key kept for the schema
                elif src.get("method") is not None:
                    self.assertIsNotNone(e.get("method"), k)


class TestWordingGates(unittest.TestCase):
    def test_gauges_stagger_is_materiality_gated(self):
        src = (ROOT / "pipeline" / "engine_gauges_insights.py").read_text()
        # every 'stagger' action sentence must sit in a branch chosen by a material flag
        for m in re.finditer(r"[Ss]tagger (new )?entries", src):
            window = src[max(0, m.start() - 900): m.start() + 400]
            self.assertRegex(window, r"get\(\"material\"\)", src[m.start() - 80: m.start() + 60])
        self.assertIn("flag we tested has predicted 3-month returns", src)
        self.assertNotIn("no flag has predicted 3-month returns", src)

    def test_crypto_scope_and_tense(self):
        src = (ROOT / "pipeline" / "engine_crypto_insights.py").read_text()
        self.assertNotIn("by extension", src)
        self.assertNotIn("has typically meant", src)
        self.assertNotIn("drop has meant", src)
        self.assertIn("not separately tested", src)


if __name__ == "__main__":
    unittest.main()
