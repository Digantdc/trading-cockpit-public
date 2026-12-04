"""pipeline/build_labs.py — the AI models sub-tab's data (web/data/labs.json).

No network: every test builds from the real research export (state/labs/labs.json) or small fixtures, with synthetic
TradingView rows pinned to the 2026-11-27 market caps, so the checks hold whatever today's prices are:
schema and the 350 KB cap, the covered ticker -> lab map (and the JS copy of it), blend = (3 x input + output) / 4,
decline fits (>= 4 points over >= 1.5 years, log-linear), live market caps, the header tiles, citations resolved to
lane keys, the lineup joins, value / run-rate, no fair-value keys, keep-last-good on a bad input, and the node render
suite on the built file."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import build_labs as bl  # noqa: E402

SRC = os.path.join(ROOT, "state", "labs", "labs.json")
NODE = shutil.which("node")
MCAP_2026_11_27 = {"ANT": (1228127106626.0, 91.88, "United States"), "GOOGL": (3349039139769.0, 274.96, "United States"),
                   "GOOG": (3344306225492.0, 272.44, "United States"), "META": (1607773411920.0, 628.96, "United States"),
                   "SPCX": (1814294308606.0, 133.59, "United States"), "MSFT": (3659999823751.0, 492.85, "United States"),
                   "AMZN": (2747834468794.0, 254.12, "United States"), "BABA": (209442266318.0, 89.68, "United States"),
                   "9988.HK": (224168067808.0, 88.3, "Hong Kong"), "2513.HK": (21607278748.0, 347.4, "Hong Kong"),
                   "0100.HK": (4950387472.0, 110.1, "Hong Kong")}
CCY = {"United States": "USD", "Hong Kong": "HKD"}


def _src():
    with open(SRC, encoding="utf-8") as f:
        return json.load(f)


def _rot():
    return {s: {"symbol": s, "mcap": m, "close": c, "region": r, "r_1d": 1.0, "name": s} for s, (m, c, r) in MCAP_2026_11_27.items()}


def _walk(o, fn, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            fn(k, v, path + "." + k)
            _walk(v, fn, path + "." + k)
    elif isinstance(o, list):
        for i, x in enumerate(o):
            _walk(x, fn, f"{path}[{i}]")


def _fixture():
    """a tiny labs-v1 export: one lab, a frontier tier halving every year for four years"""
    pts = [[2022.5 + i, 16.0 / 2 ** i, f"M{i}", 8.0 / 2 ** i, 40.0 / 2 ** i] for i in range(4)]
    for p in pts:
        p[1] = round((3 * p[3] + p[4]) / 4, 4)
    return {
        "schema": "labs-v1", "as_of": "2026-11-30",
        "labs": [{"id": "lab", "name": "Lab", "tickers": ["LAB"], "status": "public", "note": ""}],
        "covered": {"LAB": "lab"}, "cover_note": {},
        "models": [{"id": "lab/m0", "lab": "lab", "model": "M0", "tier": "frontier", "kind": "chat", "open": False, "released": "2022-07-01",
                    "retired": None, "ctx_k": 200, "note": "drop me", "lane": "L2a", "src": ["L2a:1"],
                    "prices": [{"from": "2022-07", "in": 8.0, "out": 40.0, "blend": 99.0, "tag": "R", "src": ["L2a:1"], "note": "first"},
                               {"from": "2023-07", "in": 4.0, "out": 20.0, "blend": None, "tag": "R", "src": [], "note": "a cut " + "x" * 300}],
                    "hosted": [{"host": "H", "date": "2026-11-30", "in": 1.0, "out": 2.0, "src": [2]}], "long_ctx": [], "series_ok": True}],
        "lineup_now": [{"id": "lab/m0", "lab": "lab", "model": "M0", "tier": "frontier", "open": False, "released": "2022-07-01",
                        "in": 4.0, "out": 20.0, "cr": None, "batch": None, "blend": 8.0, "ctx_k": 200, "launch_blend": 16.0, "tag": "R"}],
        "series": {"lab": {"frontier": pts, "small": pts[:3]}},
        "gen_changes": [], "vs_ago": [],
        "decline": [{"lab": "lab", "tier": "frontier", "pct_per_year": 10.0, "n": 4, "span": [2022.5, 2025.5]},
                    {"lab": "lab", "tier": "small", "pct_per_year": -50.0, "n": 3, "span": [2022.5, 2024.5]}],
        "capability": {"version": "v5", "rows": [], "gap_series": [{"date": "2026-01", "gap": 5, "src": [3]}]},
        "outlook": {"years": [2026], "studies": [{"who": "x", "src": [4]}], "hardware": [], "demand": []},
        "plans": [{"lab": "lab", "plan": "Pro", "usd_mo": 20.0, "value_lo": 2.0, "value_hi": 5.0, "limits": [{"scope": "chat", "src": [1]}],
                   "history": [{"date": "2026-01-01", "change": "more", "effect": "more", "src": [9]}], "src": []},
                  {"lab": "lab", "plan": "Old", "usd_mo": 10.0, "value_lo": 9.0, "value_hi": 50.0, "retired": "2025-01-01", "limits": [], "history": []}],
        "plan_events": [{"date": "2026-01-01", "lab": "Lab", "what": "x", "effect": "more", "src": [1]}],
        "fin": {"rows": [{"lab": "lab", "run_rate": [10, "2026-10", "R"], "value": ["market (live)", "R"]}], "usage_share": [{"source": "M", "shares": {"Lab": 1.0}, "src": [5]}],
                "token_statements": []},
        "verdicts": {"lab": "x"},
        "sources": {"L2a:1": {"id": 1, "t": "Lab pricing", "u": "https://example.com/p", "d": "2026-11-29", "kind": "official", "q": "long quote"},
                    "L2a:2": {"id": 2, "t": "Host page", "u": "https://example.com/h", "d": "2026-11-29", "kind": "data", "verified": False},
                    "L2a:7": {"id": 7, "t": "Never cited", "u": "https://example.com/n", "d": ""},
                    "L4:1": {"id": 1, "t": "Plans page", "u": "javascript:alert(1)", "d": ""},
                    "L5:5": {"id": 5, "t": "Survey", "u": "https://example.com/s", "d": ""}},
        "gaps": [],
    }


class RealBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = _src()
        cls.out, cls.warn = bl.build(cls.doc, _rot(), CCY, "2026-11-27")

    def test_schema_and_size(self):
        o = self.out
        for k in bl.REQUIRED + ("mkt", "kpis", "built"):
            self.assertIn(k, o)
        self.assertEqual(o["schema"], "labs-v1")
        n = len(bl.dumps(o).encode("utf-8"))
        self.assertLessEqual(n, bl.MAX_BYTES, f"labs.json {n:,} bytes")
        self.assertGreater(len(o["models"]), 100)
        self.assertTrue(all("note" not in m and "lane" not in m and "api_id" not in m and "_lane" not in m for m in o["models"]))
        self.assertTrue(all("note" not in m["prices"][0] for m in o["models"]), "first-price notes are dropped")
        json.loads(bl.dumps(o))                                       # valid JSON, no NaN

    def test_covered_map_and_js_copy(self):
        cov = self.out["covered"]
        self.assertEqual(set(cov), {"ANT", "GOOGL", "GOOG", "META", "SPCX", "MSFT", "AMZN", "BABA", "9988.HK", "2513.HK", "0100.HK"})
        ids = {L["id"] for L in self.out["labs"]}
        self.assertTrue(set(cov.values()) <= ids)
        self.assertEqual(cov["MSFT"], "openai")
        self.assertEqual(cov["AMZN"], "anthropic")
        with open(os.path.join(ROOT, "web", "company_ai.js"), encoding="utf-8") as f:
            js = f.read()
        m = re.search(r"const AIM_COVERED = \[([^\]]*)\]", js)
        self.assertIsNotNone(m)
        self.assertEqual(set(re.findall(r"'([^']+)'", m.group(1))), set(cov), "company_ai.js AIM_COVERED = labs.json covered")
        self.assertIn("const AIM_LIVE = true;", js, "launched 2026-11-30 after the main session's check")

    def test_blend_math(self):
        def ok(p, where):
            if p.get("in") is None or p.get("out") is None:
                return
            want = (3 * p["in"] + p["out"]) / 4
            self.assertAlmostEqual(p["blend"], want, delta=max(0.005, 0.005 * want), msg=where)
        for m in self.out["models"]:
            for p in m["prices"]:
                ok(p, m["id"])
        for x in self.out["lineup_now"]:
            ok(x, x["id"])
        for lab, tiers in self.out["series"].items():
            for tier, pts in tiers.items():
                for p in pts:
                    ok({"in": p[3], "out": p[4], "blend": p[1]}, f"{lab}/{tier} {p[2]}")
        self.assertEqual(bl.blend(8, 40), 16.0)
        self.assertEqual(bl.blend(0.1, 0.5), 0.2)
        self.assertIsNone(bl.blend(None, 1))

    def test_declines_follow_the_rule(self):
        for d in self.out["decline"]:
            pts = self.out["series"][d["lab"]][d["tier"]]
            self.assertGreaterEqual(len(pts), 4)
            self.assertGreaterEqual(pts[-1][0] - pts[0][0], 1.5)
            self.assertAlmostEqual(d["pct_per_year"], bl.loglin([(p[0], p[1]) for p in pts]), places=6)
        keys = {(d["lab"], d["tier"]) for d in self.out["decline"]}
        self.assertIn(("anthropic", "frontier"), keys)
        self.assertNotIn(("meta", "frontier"), keys, "Meta's frontier tier spans under 1.5 years")

    def test_market_caps(self):
        mk = self.out["mkt"]
        self.assertEqual(mk["ANT"]["mcap_b"], 1228.1)
        self.assertEqual(mk["ANT"]["ccy"], "USD")
        self.assertEqual(mk["2513.HK"]["ccy"], "HKD")
        self.assertEqual(mk["0100.HK"]["mcap_b"], 5.0)
        self.assertEqual(self.out["mkt_as_of"], "2026-11-27")
        self.assertFalse(self.out["built"]["mkt_stale"])

    def test_kpis(self):
        k = self.out["kpis"]["anthropic"]
        self.assertEqual((k["flag"]["model"], k["flag"]["in"], k["flag"]["out"]), ("Claude Fable 5.2", 8.0, 40.0))
        self.assertEqual(k["flag_prev"]["model"], "Claude Fable 5.1")
        self.assertAlmostEqual(k["flag_prev"]["pct"], -20.0)
        self.assertEqual(k["cheap"]["model"], "Claude Haiku 5.5")
        self.assertEqual(k["trend"]["pct_per_year"], next(d["pct_per_year"] for d in self.out["decline"] if d["lab"] == "anthropic" and d["tier"] == "frontier"))
        self.assertEqual(k["vs_y1"]["model"], "Claude Opus 4.5")
        o = self.out["kpis"]["openai"]
        self.assertEqual(o["flag"]["model"], "GPT-6.2 Astra")
        caps = [v["cap"] for v in self.out["kpis"].values() if "cap" in v]
        best = min(caps, key=lambda c: c["rank"])
        self.assertEqual(best["rank"], 1)
        self.assertEqual(best["ppd"], max(c["ppd"] for c in caps))
        for lab, v in self.out["kpis"].items():
            if "plan" in v:
                plan = next(p for p in self.out["plans"] if p["lab"] == lab and p["plan"] == v["plan"]["plan"])
                self.assertFalse(plan.get("retired"), f"{lab}: the best plan must be on sale")

    def test_citations_resolved(self):
        srcs = self.out["sources"]
        cited = set()

        def fn(k, v, path):
            if k == "src":
                self.assertIsInstance(v, list, path)
                for x in v:
                    self.assertIsInstance(x, str, f"{path}: an integer citation survived")
                    self.assertIn(x, srcs, f"{path}: {x} has no source record")
                    cited.add(x)
        _walk({k: v for k, v in self.out.items() if k != "sources"}, fn)
        self.assertEqual(set(srcs), cited, "sources keep only what something cites")
        self.assertTrue(any(k.startswith("L4:") for k in cited), "plan limits and history cite L4")
        self.assertTrue(any(k.startswith("L5:") for k in cited), "usage shares cite L5")
        for s in srcs.values():
            self.assertLessEqual(set(s), {"t", "u", "d", "v"})
            self.assertTrue(s["u"] == "" or s["u"].startswith("http"))

    def test_lineup_joins(self):
        by = {x["model"]: x for x in self.out["lineup_now"]}
        self.assertEqual(by["Claude Opus 5.5"]["aa"], 59, "best of the Max (59) and Low (35) runs")
        self.assertEqual(by["Claude Opus 5.5"]["aa_n"], 2)
        self.assertEqual(by["Claude Fable 5.2"]["prev"], "Claude Fable 5.1")
        self.assertAlmostEqual(by["Claude Fable 5.2"]["prev_pct"], -20.0)
        self.assertTrue(bl.aa_match(bl.aa_key("Muse Wonder Full (Max)"), bl.aa_key("Muse Wonder")))
        self.assertFalse(bl.aa_match(bl.aa_key("GPT-5"), bl.aa_key("GPT-5.2 pro")), "a version suffix is another model")
        self.assertFalse(bl.aa_match("", "x"))

    def test_value_over_run_rate(self):
        rows = {r["lab"]: r for r in self.out["fin"]["rows"]}
        self.assertEqual(rows["openai"]["value_rr"], 25.0)
        self.assertEqual(rows["anthropic"]["value_b"][0], 1228.1, "a listed lab is valued at its live market cap")
        self.assertAlmostEqual(rows["anthropic"]["value_rr"], round(1228.1 / 81, 1))
        self.assertNotIn("value_rr", rows["google"], "a segment has no value of its own")

    def test_no_fair_value_keys(self):
        bad = [k for k in bl._all_keys(self.out) if bl.FORBIDDEN_KEYS.search(k)]
        self.assertEqual(bad, [])
        doc = _fixture()
        doc["fin"]["rows"][0]["fair_value"] = 1
        with self.assertRaises(ValueError):
            bl.build(doc, {}, {}, None)


class FixtureTest(unittest.TestCase):
    def test_loglin(self):
        self.assertEqual(bl.loglin([(2020 + i, 100 / 2 ** i) for i in range(5)]), -50.0)
        self.assertEqual(bl.loglin([(2020 + i, 10 * 1.1 ** i) for i in range(4)]), 10.0)
        self.assertIsNone(bl.loglin([(2020, 1), (2021, 2)]), "a fit needs three points")
        self.assertIsNone(bl.loglin([(2020, 1), (2020, 2), (2020, 3)]), "all on one date: no slope")

    def test_fixture_build(self):
        out, warn = bl.build(_fixture(), {"LAB": {"symbol": "LAB", "mcap": 50e9, "close": 10.0, "region": "United States"}}, CCY, "2026-11-27")
        p0, p1 = out["models"][0]["prices"]
        self.assertEqual(p0["blend"], 16.0, "a wrong blend is recomputed")
        self.assertEqual(p1["blend"], 8.0, "a missing blend is filled")
        self.assertNotIn("note", p0)
        self.assertLessEqual(len(p1["note"]), bl.NOTE_MAX)
        self.assertTrue(any("recomputed" in w for w in warn))
        self.assertEqual(out["built"]["blends_fixed"], 2)
        d = {(x["lab"], x["tier"]): x for x in out["decline"]}
        self.assertEqual(d[("lab", "frontier")]["pct_per_year"], -50.0, "a drifted fit is replaced by the re-fit")
        self.assertNotIn(("lab", "small"), d, "three points is too few: the entry is dropped")
        self.assertTrue(any("re-fit" in w for w in warn) and any("dropped" in w for w in warn))
        self.assertEqual(out["models"][0]["hosted"][0]["src"], ["L2a:2"], "a host's integer citation takes the model's lane")
        self.assertEqual(out["plans"][0]["limits"][0]["src"], ["L4:1"])
        self.assertEqual(out["plans"][0]["history"][0]["src"], [], "an unknown key is dropped")
        self.assertEqual(out["fin"]["usage_share"][0]["src"], ["L5:5"])
        self.assertEqual(out["built"]["src_lost"].get("L6"), 2, "capability and outlook cite L6, absent from this export")
        self.assertNotIn("L2a:7", out["sources"], "an uncited source is dropped")
        self.assertEqual(out["sources"]["L4:1"]["u"], "", "a non-http url is blanked")
        self.assertIs(out["sources"]["L2a:2"]["v"], False, "a lead seen only in search results keeps its flag")
        self.assertNotIn("q", out["sources"]["L2a:1"])
        self.assertEqual(out["kpis"]["lab"]["plan"]["plan"], "Pro", "a retired plan never wins best plan value")
        self.assertEqual(out["fin"]["rows"][0]["value_b"], [50.0, "R"])
        self.assertEqual(out["fin"]["rows"][0]["value_rr"], 5.0)

    def test_validation_errors(self):
        for mutate in (lambda d: d.update(schema="labs-v0"), lambda d: d.pop("plans"), lambda d: d["covered"].update(X="nope"),
                       lambda d: d.update(labs=[{"id": "a"}, {"id": "a"}])):
            doc = _fixture()
            mutate(doc)
            with self.assertRaises(ValueError):
                bl.build(doc, {}, {}, None)

    def test_rotation_missing_keeps_last_caps(self):
        last = {"mkt": {"LAB": {"mcap_b": 42.0, "close": 1.0, "ccy": "USD", "r_1d": 0.0, "name": "LAB"}}, "mkt_as_of": "2026-11-20"}
        out, _ = bl.build(_fixture(), {}, {}, None, last)
        self.assertEqual(out["mkt"]["LAB"]["mcap_b"], 42.0)
        self.assertEqual(out["mkt_as_of"], "2026-11-20")
        self.assertTrue(out["built"]["mkt_stale"])


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "labs.json")
        self.rot = os.path.join(self.tmp, "rotation.json")
        with open(self.rot, "w", encoding="utf-8") as f:
            json.dump({"as_of": "2026-11-27", "rows": list(_rot().values()), "fx": {"United States": {"ccy": "USD"}, "Hong Kong": {"ccy": "HKD"}}}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_write_check_and_keep_last_good(self):
        self.assertEqual(bl.main(["--src", SRC, "--rotation", self.rot, "--out", self.out, "--check"]), 0)
        self.assertFalse(os.path.exists(self.out), "--check writes nothing")
        self.assertEqual(bl.main(["--src", SRC, "--rotation", self.rot, "--out", self.out]), 0)
        with open(self.out, encoding="utf-8") as f:
            good = f.read()
        self.assertLessEqual(len(good.encode("utf-8")), bl.MAX_BYTES)
        self.assertEqual(oct(os.stat(self.out).st_mode & 0o777), "0o644")
        bad = os.path.join(self.tmp, "bad.json")
        with open(bad, "w") as f:
            f.write("{ not json")
        self.assertEqual(bl.main(["--src", bad, "--rotation", self.rot, "--out", self.out]), 1)
        broken = os.path.join(self.tmp, "broken.json")
        with open(broken, "w") as f:
            json.dump({"schema": "labs-v1"}, f)
        self.assertEqual(bl.main(["--src", broken, "--rotation", self.rot, "--out", self.out]), 1)
        with open(self.out, encoding="utf-8") as f:
            self.assertEqual(f.read(), good, "a bad research file keeps the last good labs.json")
        self.assertEqual(bl.main(["--src", SRC, "--rotation", os.path.join(self.tmp, "missing.json"), "--out", self.out]), 0)
        with open(self.out, encoding="utf-8") as f:
            again = json.load(f)
        self.assertEqual(again["mkt"]["ANT"]["mcap_b"], 1228.1, "no rotation.json: the last good market caps carry over")
        self.assertTrue(again["built"]["mkt_stale"])

    @unittest.skipUnless(NODE, "node is not installed")
    def test_render_suite_on_the_built_file(self):
        self.assertEqual(bl.main(["--src", SRC, "--rotation", self.rot, "--out", self.out]), 0)
        p = subprocess.run([NODE, os.path.join(ROOT, "tests", "company_ai_render.test.js")], capture_output=True, text=True,
                           timeout=180, env=dict(os.environ, LABS_JSON=self.out))
        self.assertEqual(p.returncode, 0, p.stdout[-3000:] + p.stderr[-2000:])
        self.assertIn("company_ai_render: PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
