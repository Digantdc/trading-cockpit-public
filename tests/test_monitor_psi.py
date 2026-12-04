"""Locks down: pipeline/monitor_psi.py (lane D3, 2026-10-16) — the cross-model PSI monitor and the card writer.

WHY. The monitor claims three things a reader cannot check by eye: (1) its PSI IS M-001's PSI (same bins, guard, clip),
(2) the rank-input models are measured on the inputs exactly as their scorers build them, and (3) a card edit touches
nothing but the `monitoring` / `explain` keys. Each is pinned here against the real source where it lives on disk
(skipped when that repo is absent), plus the policy reading (bands, psi_breach / psi_sustained), the frozen baseline
and the published file's shape. Synthetic data only; the one file written is a temp card. No network.
"""
import ast
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import monitor_psi as M  # noqa: E402

TV = ROOT.parent
B = {"watch": 0.10, "breach": 0.25}


def _extract(path, names):
    """exec only the named top-level functions of a source file (no module side effects) and return them."""
    tree = ast.parse(open(path).read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {"np": np, "pd": pd}
    exec(compile(ast.Module(body=keep, type_ignores=[]), str(path), "exec"), ns)
    return [ns[n] for n in names]


class TestPsiIsM001s(unittest.TestCase):
    SOURCES = [TV / "growth-model" / "code" / "global" / "monitor_global.py",
               TV / "growth-model" / "code" / "exp" / "monitor_panel_v4.py"]

    def _cases(self):
        r = np.random.RandomState(7)
        yield r.normal(0, 1, 5000), r.normal(0.3, 1.2, 800)                     # continuous shift
        yield r.normal(0, 1, 5000), r.normal(0, 1, 5000)                         # no shift
        yield r.randint(0, 5, 3000).astype(float), r.randint(0, 7, 400).astype(float)   # discrete guard (< 25 values)
        a = r.normal(0, 1, 2000); a[::7] = np.nan
        yield a, r.normal(0, 1, 150)                                            # NaNs dropped
        yield r.normal(0, 1, 99), r.normal(0, 1, 500)                           # < 100 rows -> None

    def test_matches_m001_source(self):
        found = [p for p in self.SOURCES if p.exists()]
        if not found:
            self.skipTest("growth-model not on disk")
        for p in found:
            (ref_psi,) = _extract(p, ["psi"])
            for a, c in self._cases():
                mine, theirs = M.psi(a.copy(), c.copy()), ref_psi(a.copy(), c.copy())
                if theirs is None:
                    self.assertIsNone(mine)
                else:
                    self.assertAlmostEqual(mine, theirs, places=12, msg=str(p))

    def test_binary_and_frozen_agree_with_psi(self):
        ref = np.r_[np.ones(300), np.zeros(700)]; cur = np.r_[np.ones(450), np.zeros(550)]
        self.assertAlmostEqual(M.psi_binary(0.3, 1000, cur), M.psi(ref, cur), places=12)
        r = np.random.RandomState(1)
        for a, c in ((r.normal(0, 1, 4000), r.normal(0.2, 1, 600)), (r.randint(0, 6, 900).astype(float), r.randint(0, 8, 300).astype(float))):
            fz = json.loads(json.dumps(M.freeze_bins(a)))                       # survives the JSON round trip
            self.assertAlmostEqual(M.psi_frozen(fz, c), M.psi(a, c), places=5)
        self.assertIsNone(M.psi_frozen(M.freeze_bins(r.normal(0, 1, 500)), r.normal(0, 1, 50)))

    def test_bands_follow_policy(self):
        self.assertEqual(M.band(0.10, B), "ok")
        self.assertEqual(M.band(0.1001, B), "watch")
        self.assertEqual(M.band(0.25, B), "watch")
        self.assertEqual(M.band(0.2501, B), "breach")
        self.assertEqual(M.band(None, B), "not_measurable")
        pol = M.policy()
        if pol.get("psi_bands"):
            self.assertEqual(M.bands(pol), {"watch": float(pol["psi_bands"]["watch"]), "breach": float(pol["psi_bands"]["breach"])})


class TestWindowsAndDates(unittest.TestCase):
    def test_parse_window(self):
        self.assertEqual(M.parse_window("2009-01→2025-08"), (pd.Timestamp("2009-01-01"), pd.Timestamp("2025-08-31")))
        self.assertEqual(M.parse_window("2018→2026"), (pd.Timestamp("2018-01-01"), pd.Timestamp("2026-12-31")))
        self.assertEqual(M.parse_window("2016-01->2025-12"), (pd.Timestamp("2016-01-01"), pd.Timestamp("2025-12-31")))
        for bad in ("not stated", None, "2026", "2025-08→2024-01"):
            self.assertIsNone(M.parse_window(bad))

    def test_spread_and_cur_dates(self):
        d = list(pd.bdate_range("2020-01-01", "2026-10-15"))
        sp = M.spread(d, 60)
        self.assertEqual(len(sp), 60); self.assertEqual(sp[0], d[0]); self.assertEqual(sp[-1], d[-1])
        cd = M.cur_dates(d, after=pd.Timestamp("2025-12-31"))
        self.assertEqual([str(x.date()) for x in cd], ["2026-07-31", "2026-08-31", "2026-09-30", "2026-10-15"])
        self.assertEqual(M.cur_dates(d, after=pd.Timestamp("2026-09-15")), [pd.Timestamp("2026-09-30"), pd.Timestamp("2026-10-15")])


def _panel_frame(n_dates=12, n=400, seed=3, shift=0.0, start="2024-01-31"):
    r = np.random.RandomState(seed)
    rows = []
    for i, d in enumerate(pd.date_range(start, periods=n_dates, freq="ME")):
        rows.append(pd.DataFrame({
            "date": d, "symbol": [f"S{j}" for j in range(n)],
            "cont": r.normal(shift, 1, n),
            "regime": np.full(n, 10.0 + i),                                   # one value per date
            "flag": r.randint(0, 3, n).astype(float),                        # few distinct values
            "capped": np.minimum(r.randint(0, 90, n), 63).astype(float),      # ~30% tie at the cap
        }))
    return pd.concat(rows, ignore_index=True)


class TestClassifyAndRanks(unittest.TestCase):
    def test_classify(self):
        k = M.classify(_panel_frame(), ["cont", "regime", "flag", "capped"])
        self.assertEqual(k, {"cont": "cross_sectional", "regime": "regime_level", "flag": "level_like", "capped": "level_like"})

    def test_rank_inputs_match_wf_swing(self):
        src = TV / "swing-odds-model" / "code" / "wf_swing.py"
        if not src.exists():
            self.skipTest("swing-odds-model not on disk")
        cohort_level, rank_transform = _extract(src, ["cohort_level", "rank_transform"])
        rank_transform.__globals__["cohort_level"] = cohort_level
        df = _panel_frame(n_dates=40)
        df.loc[df.sample(frac=0.05, random_state=1).index, "cont"] = np.nan
        feats = ["cont", "regime", "flag"]
        ds_ = df.rename(columns={"date": "fdate"})
        theirs = rank_transform(ds_, feats)
        kinds = {"cont": "cross_sectional", "regime": "regime_level", "flag": "level_like"}
        hist = df.groupby("date")["regime"].first()
        reg = {"regime": pd.Series(M.expanding_pct(hist.values), index=hist.index)}
        mine = M.model_inputs(df, feats, kinds, "rank", reg)
        pd.testing.assert_frame_equal(mine.reset_index(drop=True).astype("float32"),
                                      theirs.reset_index(drop=True).astype("float32"), check_names=False)


class TestPolicyReading(unittest.TestCase):
    def test_panel_status(self):
        months = ["2026-07-31", "2026-08-31", "2026-09-30", "2026-10-15"]
        pan = {"months": months, "score_psi": [0.13, 0.16, 0.23, 0.06],
               "features": [{"name": "a", "kind": "cross_sectional", "psi": [0.01, 0.02, 0.01, 0.02]},
                            {"name": "lvl", "kind": "level_like", "psi": [5.0, 5.0, 5.0, 5.0]},
                            {"name": "thin", "kind": "thin_reference", "psi": [0.9, 0.9, 0.9, 0.9]}]}
        trig, status, _ = M.panel_status(pan, B)
        self.assertEqual(trig["psi_breach"]["state"], "watch"); self.assertEqual(trig["psi_breach"]["feature"], "score")
        self.assertEqual(trig["psi_sustained"]["value"], 3); self.assertEqual(trig["psi_sustained"]["state"], "breach")
        self.assertEqual(status, "watch")                     # a sustained run is the amber trigger, not a red breach
        pan["features"][0]["psi"][1] = 0.30
        self.assertEqual(M.panel_status(pan, B)[1], "breach")
        quiet = {"months": months, "score_psi": [None] * 4, "features": [{"name": "a", "kind": "cross_sectional", "psi": [0.01] * 4}]}
        self.assertEqual(M.panel_status(quiet, B)[1], "ok")
        self.assertEqual(M.panel_status({"months": months, "features": [], "score_psi": [None] * 4}, B)[1], "not_measurable")

    def test_evaluate_end_to_end(self):
        ref = _panel_frame(n_dates=24, seed=5)
        cur = _panel_frame(n_dates=3, seed=9, shift=1.5, start="2026-08-31")
        feats = ["cont", "regime", "flag", "capped"]
        m = {"features": feats, "ref": ref, "cur": cur, "basis": "raw",
             "score": lambda X: X["cont"].values * 2.0, "reference": {}, "notes": []}
        out = M.evaluate(m, B)
        self.assertEqual(out["status"], "breach")
        self.assertIn(out["worst_feature"], ("cont", "score"))
        self.assertLessEqual(len(out["psi_by_feature"]), 8)
        self.assertEqual(out["panel"]["months"], [str(d.date()) for d in sorted(cur["date"].unique())])
        self.assertEqual(out["coverage"]["regime_level"], 1)
        self.assertTrue(all(r["kind"] in ("cross_sectional", "score") for r in out["psi_by_feature"]))
        self.assertEqual({r["feature"] for r in out["outside_scope"]}, {"flag", "capped"})
        same = M.evaluate({**m, "cur": _panel_frame(n_dates=3, seed=11, start="2026-08-31")}, B)
        self.assertEqual(same["status"], "ok")


class TestFrozenBaseline(unittest.TestCase):
    def test_freeze_then_measure(self):
        r = np.random.RandomState(2)
        day1 = pd.DataFrame({"x": r.normal(0, 1, 800), "y": r.randint(0, 4, 800).astype(float)})
        first = M._frozen_eval("M-X", day1, ["x", "y"], "2026-10-15", "t", {}, B, "why")
        self.assertEqual(first["status"], "baseline")
        prev = {"models": {"M-X": first}}
        again = M._frozen_eval("M-X", day1, ["x", "y"], "2026-10-15", "t", prev, B, "why")
        self.assertEqual(again["status"], "baseline")                     # same day: never read as "no drift"
        day2 = pd.DataFrame({"x": r.normal(1.0, 1, 800), "y": r.randint(0, 4, 800).astype(float)})
        later = M._frozen_eval("M-X", day2, ["x", "y"], "2026-10-16", "t", prev, B, "why")
        self.assertEqual(later["status"], "breach"); self.assertEqual(later["worst_feature"], "x")


CARD = {"id": "M-999", "name": "Test — card", "status": "production",
        "development": {"period": {"train": "2009-01→2025-08"}, "notes": {"monitoring": "nested, not top level"}},
        "outputs": {"columns": [{"key": "a", "label": "A"}]}}


class TestCardUpsert(unittest.TestCase):
    def _card(self, d, obj=CARD, indent=2, ascii_=True):
        p = Path(d) / "MODEL_CARD.json"
        p.write_text(json.dumps(obj, indent=indent, ensure_ascii=ascii_) + "\n")
        return p

    def test_insert_then_replace_touches_nothing_else(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._card(d); before = p.read_text()
            snaps = Path(d) / "snaps"
            blocks = {"monitoring": {"psi_max": 0.064, "status": "watch", "as_of": "2026-10-06", "source": M.SOURCE},
                      "explain": {"method": "m", "as_of": "2026-09-06", "features": [{"name": "f", "importance": 1.0, "direction": M.MINUS}]}}
            r = M.upsert_card(p, blocks, snap_dir=snaps)
            after = p.read_text()
            self.assertTrue(r["changed"]); self.assertTrue(Path(r["snapshot"]).exists())
            self.assertEqual(Path(r["snapshot"]).read_text(), before)
            body = before.rstrip()[:-1].rstrip()
            self.assertTrue(after.startswith(body))                     # every byte before the insertion is unchanged
            self.assertTrue(after.endswith("\n}\n"))
            obj = json.loads(after)
            self.assertEqual({k: v for k, v in obj.items() if k not in blocks}, CARD)
            self.assertEqual(obj["explain"]["features"][0]["direction"], M.MINUS)
            self.assertNotIn("−", after)                            # an ASCII card stays ASCII (escaped)
            self.assertEqual(list(obj)[-2:], ["monitoring", "explain"])
            # refresh in place: only the monitoring value changes
            r2 = M.upsert_card(p, {"monitoring": dict(blocks["monitoring"], psi_max=0.3, status="breach")}, snap_dir=snaps)
            obj2 = json.loads(p.read_text())
            self.assertTrue(r2["changed"]); self.assertEqual(obj2["monitoring"]["status"], "breach")
            self.assertEqual(obj2["explain"], obj["explain"]); self.assertEqual(list(obj2), list(obj))
            self.assertEqual(obj2["development"]["notes"]["monitoring"], "nested, not top level")
            # idempotent: same values -> no write, no snapshot
            r3 = M.upsert_card(p, {"monitoring": obj2["monitoring"]}, snap_dir=snaps)
            self.assertFalse(r3["changed"]); self.assertIsNone(r3["snapshot"])

    def test_unicode_card_keeps_raw_unicode_and_indent(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._card(d, indent=1, ascii_=False)
            M.upsert_card(p, {"explain": {"features": [{"name": "x", "direction": M.MINUS}]}}, snap_dir=Path(d) / "s")
            txt = p.read_text()
            self.assertIn("−", txt)
            self.assertIn('\n "explain": {\n  "features": [', txt)

    def test_refuses_ambiguous_anchor(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "MODEL_CARD.json"
            p.write_text('{\n  "id": "M-998",\n  "monitoring": {"a": 1},\n  "x": {\n  "monitoring": 2\n  }\n}\n')
            with self.assertRaises(RuntimeError):
                M.upsert_card(p, {"monitoring": {"a": 2}}, snap_dir=Path(d) / "s")


class TestPublishedFile(unittest.TestCase):
    def test_model_monitor_shape(self):
        p = ROOT / "web" / "data" / "model_monitor.json"
        if not p.exists():
            self.skipTest("web/data/model_monitor.json not written yet")
        doc = json.load(open(p))
        for k in ("as_of", "bands", "models", "scope"):
            self.assertIn(k, doc)
        self.assertEqual(doc["bands"], M.bands())
        ok = {"ok", "watch", "breach", "baseline", "not_measurable", "error"}
        for mid, m in doc["models"].items():
            self.assertRegex(mid, r"^M-\d{3}$")
            for k in ("psi_max", "psi_by_feature", "null_share", "status", "reference", "scored_at"):
                self.assertIn(k, m, f"{mid} lacks {k}")
            self.assertIn(m["status"], ok)
            self.assertLessEqual(len(m["psi_by_feature"]), 8)
            if m["status"] in ("ok", "watch", "breach"):
                self.assertIsNotNone(m["psi_max"])
                if M.band(m["psi_max"], doc["bands"]) == "breach":      # the latest month is in the panel
                    self.assertEqual(m["status"], "breach")
                pan = m.get("panel") or {}
                self.assertEqual(pan.get("months", [None])[-1], m["scored_at"])


if __name__ == "__main__":
    unittest.main()
