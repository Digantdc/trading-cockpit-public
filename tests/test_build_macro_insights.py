"""Offline tests for the Macro insight assembler (pipeline/build_macro_insights.py),
the weekly basetable runner's guard (pipeline/measure_macro_baserates.py) and the
public sanitiser step in build_public.sh. No network, no engines run: staged blocks
come from macro_insights/fixture_macro_insights.json in a temp dir."""
import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import build_macro_insights as B  # noqa: E402
import insights_lib as L  # noqa: E402

FIX = json.loads((ROOT / "macro_insights" / "fixture_macro_insights.json").read_text())


def _stage(tmp: Path, faces: dict) -> Path:
    st = tmp / "insights"
    st.mkdir()
    for f, b in faces.items():
        (st / f"{f}.json").write_text(json.dumps(b))
    return st


def _bt(faces: dict, relabel: dict | None = None) -> dict:
    ev = {}
    for b in faces.values():
        for k, e in (b.get("evidence") or {}).items():
            ev[k] = dict(e)
            if relabel and k in relabel:
                ev[k]["label"] = relabel[k]
    return {"schema": 1, "measured_at": "2026-09-25T00:00:00Z", "n_tests_bh": len(ev), "evidence": ev}


class TestAssemble(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.faces = copy.deepcopy(FIX["faces"])
        for b in self.faces.values():
            b["status"] = "ok"

    def build(self, faces, bt=None, prev=None, max_bytes=B.MAX_BYTES):
        st = _stage(self.tmp, faces) if not (self.tmp / "insights").exists() else self.tmp / "insights"
        btp = self.tmp / "bt.json"
        btp.write_text(json.dumps(bt if bt is not None else _bt(faces)))
        prevp = self.tmp / "prev.json"
        if prev is not None:
            prevp.write_text(json.dumps(prev))
        return B.build(run_engines=False, prev_path=prevp, stage=st, bt_path=btp, max_bytes=max_bytes)

    def test_contract_and_backdrop(self):
        feed, rep = self.build(self.faces)
        self.assertEqual(rep["errors"], [])
        self.assertEqual([r["face"] for r in feed["backdrop"]], list(B.FACES))
        g = next(r for r in feed["backdrop"] if r["face"] == "gauges")
        self.assertEqual(g["label"], "CALM, BUT NARROW")
        self.assertEqual(g["href"], "#macro/gauges")
        for r in feed["backdrop"]:
            self.assertIn(r["tone"], ("neutral", "amber"))
            if r["face"] != "gauges":
                self.assertIsNone(r["label"])  # no VALIDATED term -> neutral state line
        self.assertEqual(feed["as_of"], min(b["as_of"] for b in self.faces.values()))

    def test_basetable_relabel_drops_verdict_word(self):
        bt = _bt(self.faces, relabel={"g_flags_dip21": "PROVISIONAL"})
        feed, rep = self.build(self.faces, bt=bt)
        g = feed["faces"]["gauges"]
        self.assertEqual(g["evidence"]["g_flags_dip21"]["label"], "PROVISIONAL")
        self.assertIsNone(g["verdict"]["label"])
        self.assertEqual(g["verdict"]["tone"], "amber")
        self.assertEqual(rep["relabels"]["gauges"], [("g_flags_dip21", "VALIDATED", "PROVISIONAL")])
        self.assertEqual(rep["errors"], [])

    def test_hash_mismatch_keeps_engine_label(self):
        bt = _bt(self.faces, relabel={"g_flags_dip21": "NULL"})
        bt["evidence"]["g_flags_dip21"]["rule_hash"] = "0" * 40
        feed, _ = self.build(self.faces, bt=bt)
        e = feed["faces"]["gauges"]["evidence"]["g_flags_dip21"]
        self.assertEqual(e["label"], "VALIDATED")

    def test_failed_engine_keeps_last_good_as_stale(self):
        prev, _ = self.build(self.faces)
        faces = copy.deepcopy(self.faces)
        faces["gauges"] = {"face": "gauges", "status": "failed", "error": "boom", "as_of": None}
        for f, b in faces.items():
            (self.tmp / "insights" / f"{f}.json").write_text(json.dumps(b))
        feed, rep = self.build(faces, prev=prev)
        g = feed["faces"]["gauges"]
        self.assertEqual(g["status"], "stale")
        self.assertIn("engine", g["stale"])
        self.assertEqual(rep["kept_last_good"], ["gauges"])
        bd = next(r for r in feed["backdrop"] if r["face"] == "gauges")
        self.assertEqual(bd["tone"], "amber")
        self.assertTrue(bd["line"].startswith("Stale:"))
        self.assertEqual(feed["faces"]["fx"]["status"], "ok")  # others untouched
        self.assertEqual(rep["errors"], [])

    def test_changed_and_same_session_merge(self):
        prev, _ = self.build(self.faces)
        faces = copy.deepcopy(self.faces)
        faces["gauges"]["verdict"]["count"] = 3
        prev["faces"]["gauges"]["verdict"]["count"] = 1
        prev["changed"]["gauges"] = [{"what": "risk flags on", "from": 2, "to": 1,
                                      "since": faces["gauges"]["as_of"]}]
        ch = B.compute_changed(prev, faces)["gauges"]
        rf = [c for c in ch if c["what"] == "risk flags on"]
        self.assertEqual(rf, [{"what": "risk flags on", "from": 2, "to": 3, "since": faces["gauges"]["as_of"]}])
        faces["gauges"]["verdict"]["count"] = 2  # revert to the session's starting value -> dropped
        ch = B.compute_changed(prev, faces)["gauges"]
        self.assertFalse([c for c in ch if c["what"] == "risk flags on"])

    def test_chip_crossing_p90(self):
        prev = {"faces": {"fx": {"as_of": "2026-09-23", "chips": [{"id": "c", "label": "C", "pctl": 85.0}]}},
                "changed": {}}
        cur = {"fx": {"as_of": "2026-09-24", "chips": [{"id": "c", "label": "C", "pctl": 93.0}]}}
        ch = B.compute_changed(prev, cur)["fx"]
        self.assertEqual(ch[0]["what"], "chip C")
        self.assertEqual((ch[0]["from"], ch[0]["to"]), ("85th pct", "93th pct"))

    def test_budget_slimming_keeps_contract(self):
        faces = copy.deepcopy(self.faces)
        for i in range(60):  # pad with unreferenced rows
            e = copy.deepcopy(faces["gauges"]["evidence"]["g_flags_dip21"])
            e["label"] = "DESCRIPTIVE"
            faces["gauges"]["evidence"][f"g_pad_{i}"] = e
        (self.tmp / "insights").exists() or _stage(self.tmp, faces)
        for f, b in faces.items():
            (self.tmp / "insights" / f"{f}.json").write_text(json.dumps(b))
        feed, rep = self.build(faces, max_bytes=20 * 1024)
        self.assertLessEqual(rep["bytes"], 20 * 1024)
        self.assertGreaterEqual(rep["slim_level"], 3)
        self.assertNotIn("g_pad_0", feed["faces"]["gauges"]["evidence"])
        self.assertEqual(L.validate_feed(feed, 20 * 1024), [])

    def test_ledger_lines(self):
        feed, rep = self.build(self.faces)
        rows = B.ledger_lines(feed["faces"], rep["run_at"])
        self.assertEqual([r["face"] for r in rows], list(B.FACES))
        g = rows[0]
        self.assertEqual(g["label"], "CALM, BUT NARROW")
        self.assertEqual(g["terms"][0]["ev_label"], "VALIDATED")


class TestPublicSanitiser(unittest.TestCase):
    def test_private_and_applies_to_removed(self):
        src = (ROOT / "build_public.sh").read_text()
        m = re.search(r'# 2b-iii\. MACRO INSIGHTS.*?python3 - "\$OUT/data/macro_insights\.json" <<\'PY\'\n(.*?)\nPY\n',
                      src, re.S)
        self.assertIsNotNone(m, "build_public.sh step 2b-iii not found")
        tmp = Path(tempfile.mkdtemp())
        (tmp / "s.py").write_text(m.group(1))
        feed = copy.deepcopy(FIX)
        feed["faces"]["crypto"]["owner"] = {"private": True, "names": ["X"]}
        p = tmp / "mi.json"
        p.write_text(json.dumps(feed))
        subprocess.run([sys.executable, str(tmp / "s.py"), str(p)], check=True, capture_output=True)
        out = json.loads(p.read_text())
        s = json.dumps(out)
        self.assertNotIn('"private": true', s)
        self.assertNotIn("applies_to", s)
        self.assertNotIn("owner", out["faces"]["crypto"])
        self.assertTrue(out["public"])
        self.assertEqual(len(out["faces"]["fx"]["recs"]), 0)       # the fixture's fx rec is private
        self.assertEqual(len(out["faces"]["gauges"]["recs"]), 1)   # public rec kept


class TestWeeklyGuard(unittest.TestCase):
    def test_guard_skips_fresh_complete_table(self):
        import baserates as BR
        import measure_macro_baserates as M
        tmp = Path(tempfile.mkdtemp()) / "bt.json"
        self.assertTrue(M.due(BR, tmp, ["fx"], 6)[0])  # no table yet
        mod = __import__("baserates.fx", fromlist=["RULES"])
        now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ev = {r["id"]: {"face": "fx", "rule_hash": BR.hash_rule(r), "label": "NULL"} for r in mod.RULES}
        tmp.write_text(json.dumps({"schema": 1, "measured_at": now, "evidence": ev}))
        self.assertFalse(M.due(BR, tmp, ["fx"], 6)[0])
        ev.pop(mod.RULES[0]["id"])
        tmp.write_text(json.dumps({"schema": 1, "measured_at": now, "evidence": ev}))
        self.assertTrue(M.due(BR, tmp, ["fx"], 6)[0])  # a rule not measured under its current hash


if __name__ == "__main__":
    unittest.main()
