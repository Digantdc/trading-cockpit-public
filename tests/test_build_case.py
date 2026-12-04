"""pipeline/build_case.py + the Case sub-tab front end (web/company_case.js + .css) — brief state/briefs/case-tab.md.

No network. Every build runs in a temp dir from the real case file (state/case/ANT.json) and a synthetic TradingView row
pinned to the 2026-11-27 close ($91.88, mcap $1,228.1B), so the reference numbers hold whatever today's price is:
EV ~$1,435.7B, fully diluted ~18.288B, the price needs ~$84.8B of 2030 free cash (~$282.8B revenue at 30%), reads bear
Demanding, base Undemanding -34%, bull Undemanding -65%; at end-2027 (the house case date) every case reads Demanding.
Then static guards on the front end (syntax, hooks, classes, theme tokens, links, language, index.html tags) and the
node render suite tests/company_case_render.test.js (every page renders; the browser math equals --grid on all 192
choices; >=30% of the words sit behind taps; show/hide and fetch-on-show)."""
import copy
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
import build_case as bc  # noqa: E402

CASE = os.path.join(ROOT, "state", "case", "ANT.json")
NODE = shutil.which("node")
CLOSE, MCAP, DATE = 91.88, 1228.1e9, "2026-11-27"
REF_VERDICT = ("At $91.88 the price needs ~$85B of free cash in 2030 (≈$283B revenue at a 30% margin, ~37% a year from the "
               "$81B run-rate). Base delivers $128B → Undemanding (−34%); a stall burns $200B by 2030 → Demanding.")


def _case():
    with open(CASE, encoding="utf-8") as f:
        return json.load(f)


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


class _TmpBuild:
    """state/case + rotation.json + out dir in a temp dir; build() runs main() and returns (rc, built ANT or None)."""

    def __init__(self, docs=None, rows=None, as_of=DATE):
        self.d = tempfile.mkdtemp(prefix="case-test-")
        self.cases, self.out = os.path.join(self.d, "case"), os.path.join(self.d, "out")
        os.makedirs(self.cases)
        for doc in (docs if docs is not None else [_case()]):
            name = doc.get("s", "BAD") if isinstance(doc, dict) else "BAD"
            with open(os.path.join(self.cases, f"{name}.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        self.rot = os.path.join(self.d, "rotation.json")
        with open(self.rot, "w", encoding="utf-8") as f:
            json.dump({"as_of": as_of, "rows": rows if rows is not None else [{"symbol": "ANT", "close": CLOSE, "mcap": MCAP}]}, f)

    def build(self, *extra):
        rc = bc.main(["--cases", self.cases, "--rotation", self.rot, "--out", self.out, *extra])
        p = os.path.join(self.out, "ANT.json")
        return rc, (json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None)

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)


class SchemaTest(unittest.TestCase):
    def test_real_case_file_is_valid(self):
        self.assertEqual(bc.validate(_case(), "ANT.json"), [])

    def test_validate_catches_problems(self):
        good = _case()
        bad = [
            (lambda d: d.update(schema="case-v0"), "schema"),
            (lambda d: d.pop("price"), "price block"),
            (lambda d: d["price"]["fd_parts"][1].pop("strike"), "treasury-method"),
            (lambda d: d["scenarios"]["cases"][0]["years"].pop(), "years must match"),
            (lambda d: d["scenarios"]["cases"][1].update(id="bear"), "unique id"),
            (lambda d: d["implied"]["defaults"].update(r=0.09), "defaults.r"),
            (lambda d: d["implied"]["choices"].update(year=[2027, 2031]), "choices.year"),
            (lambda d: d["implied"]["choices"].update(year=[2027]), "choices.year"),
            (lambda d: d["sources"][0].update(u="http://example.com"), "https://"),
            (lambda d: d["gaps"][0].update(sev=4), "gaps[0]"),
            (lambda d: d["claims"]["claims"][0].update(status="maybe"), "claims[0]"),
            (lambda d: d["unit_econ"]["kpis"][0].update(tag="X"), "kpis[0]"),
            (lambda d: d["commitments"]["buckets"][0].update(tag=None), "buckets[0]"),
            (lambda d: d["watch"][0].update(d="soon-ish!"), "watch[0]"),
            (lambda d: d["must"][0].update(k="the upside is large"), "valuation language"),
            (lambda d: d["gaps"][0].update(body="our price target is"), "valuation language"),
        ]
        for mut, want in bad:
            d = copy.deepcopy(good)
            mut(d)
            errs = bc.validate(d, "ANT.json")
            self.assertTrue(any(want in e for e in errs), f"{want!r} not reported: {errs[:3]}")

    def test_accounting_fair_value_is_allowed(self):
        d = _case()
        d["gaps"][0]["body"] = "The notes sit at fair value on the balance sheet."
        self.assertEqual(bc.validate(d, "ANT.json"), [])


class MathTest(unittest.TestCase):
    """The reference at the 2026-11-27 close (brief: the numbers the research model printed)."""

    @classmethod
    def setUpClass(cls):
        cls.doc = _case()
        dfl = cls.doc["implied"]["defaults"]
        cls.imp = bc.implied(cls.doc, CLOSE, DATE, dfl["r"], dfl["exit_mult"], dfl["fcf_margin"], dfl["shares"])
        cls.rd = bc.reads(cls.doc, cls.imp)

    def test_reference_numbers(self):
        self.assertAlmostEqual(bc.fd_shares(self.doc["price"], CLOSE), 18.2876, delta=0.0005)
        self.assertAlmostEqual(self.imp["ev"], 1435.71, delta=0.02)
        self.assertAlmostEqual(self.imp["t"], 4.09, delta=0.01)
        self.assertAlmostEqual(self.imp["fcf"], 84.83, delta=0.01)
        self.assertAlmostEqual(self.imp["rev"], 282.76, delta=0.02)
        self.assertEqual([(x["id"], x["read"], x["gap"]) for x in self.rd],
                         [("bear", "Demanding", None), ("base", "Undemanding", -34.0), ("bull", "Undemanding", -65.0)])
        self.assertEqual(bc.verdict(self.doc, CLOSE, self.imp, self.rd), REF_VERDICT)

    def test_legal_shares_and_rounding(self):
        imp = bc.implied(self.doc, CLOSE, DATE, 0.1, 25, 0.3, "legal")
        self.assertAlmostEqual(imp["ev"], 13.366642276 * CLOSE - 244.55, places=6)
        self.assertEqual(bc.rnd(2.5), 3.0)                         # half-up, not banker's
        self.assertEqual(bc.rnd(-34.5), -34.0)                     # floor(x + 0.5), as Math.round in the browser
        self.assertEqual(bc.money0(1434.4), "$1.4T")
        self.assertEqual(bc.money0(-163.8), "−$164B")
        self.assertEqual(bc.pct0(-34.0, True), "−34%")

    def test_case_date_2027_reads_demanding(self):
        imp = bc.implied(self.doc, CLOSE, DATE, 0.1, 25, 0.3, "fd", 2027)
        rd = bc.reads(self.doc, imp)
        self.assertEqual(imp["year"], 2027)
        self.assertTrue(all(x["read"] == "Demanding" for x in rd), rd)
        v = bc.verdict(self.doc, CLOSE, imp, rd)
        self.assertIn("free cash in 2027", v)
        self.assertIn("a stall burns $20B by 2027", v)            # the bear rows summed through the year, not the 2027-30 total
        self.assertTrue(v.endswith("Every case reads Demanding at end-2027: the price is a bet on 2028-30, when the compute book is filled."), v)

    def test_burned_by(self):
        bear = {c["id"]: c for c in self.doc["scenarios"]["cases"]}["bear"]
        self.assertEqual(bc.burned_by(bear, 2030), bear["cum_fcf_27_30"])
        self.assertAlmostEqual(bc.burned_by(bear, 2028), -20.2 - 44.5, places=9)

    def test_compute_book_ties_to_the_filing(self):
        """The prospectus: $451.6B due before 2031. SpaceXAI beyond its minimums and unpriced capacity sit outside it."""
        C = self.doc["commitments"]; A = C["annual"]
        self.assertEqual(C["before_2031"], 451.6)
        self.assertAlmostEqual(A["locked_q4_2026"] + sum(A["locked"]), C["before_2031"], delta=0.06)
        for i in range(4):
            self.assertAlmostEqual(sum(r["v"][i] for r in A["rows"] if not r.get("outside")), A["locked"][i], delta=0.06)

    def test_gross_margin_matches_note_8(self):
        """Cost of revenue $4,812M on revenue $33,242M; the claims check must not call it missing from the filings."""
        F = self.doc["unit_econ"]["functional"]
        self.assertAlmostEqual((1 - 4812 / 33242) * 100, F["gross_margin_pct"][3], delta=0.05)
        st = {c["id"]: c["status"] for c in self.doc["claims"]["claims"]}
        self.assertEqual([st[i] for i in (15, 17, 18, 19)], ["verified"] * 4)

    def test_year_choices(self):
        self.assertEqual(bc.year_choices(self.doc), [2027, 2030])
        d = copy.deepcopy(self.doc)
        d["implied"]["choices"]["year"] = [2028, 2030]
        self.assertEqual(bc.year_choices(d), [2028, 2030])


class BuildTest(unittest.TestCase):
    def test_build_live_block_and_index(self):
        t = _TmpBuild()
        try:
            rc, b = t.build()
            self.assertEqual(rc, 0)
            L = b["live"]
            self.assertEqual((L["price"], L["date"], L["src"]), (CLOSE, DATE, "tv"))
            self.assertAlmostEqual(L["ev_fd"], 1435.7, delta=0.05)
            self.assertAlmostEqual(L["fd_shares"], 18.288, delta=0.001)
            self.assertAlmostEqual(L["implied"]["fcf"], 84.83, delta=0.01)
            self.assertAlmostEqual(L["implied"]["rev"], 282.76, delta=0.01)
            self.assertEqual(L["verdict"], REF_VERDICT)
            self.assertAlmostEqual(L["mcap_tv"], 1228.1, delta=0.05)
            self.assertEqual(b["implied"]["choices"]["year"], [2027, 2030])
            C = L["case_date"]
            self.assertEqual(C["year"], 2027)
            self.assertEqual([x["read"] for x in C["reads"]], ["Demanding"] * 3)
            self.assertIn("Every case reads Demanding at end-2027", C["verdict"])
            idx = json.load(open(os.path.join(t.out, "index.json"), encoding="utf-8"))
            self.assertEqual(idx, {"as_of": _case()["as_of"], "covered": ["ANT"], "price_asof": DATE})
            self.assertFalse([p for p in os.listdir(t.out) if p.endswith(".tmp")], "temp files left behind")
        finally:
            t.close()

    def test_field_contract_only_adds(self):
        """Other pipelines (the 360° tab) read the built file by field name: every case-v1 field survives the build."""
        src, t = _case(), _TmpBuild()
        try:
            _, b = t.build()

            def keys(o, p=""):
                if isinstance(o, dict):
                    for k, v in o.items():
                        yield f"{p}.{k}"
                        yield from keys(v, f"{p}.{k}")
            dropped = {"claims.doc"}                                       # by design: where the checked write-up came from
            missing = sorted(k.lstrip(".") for k in set(keys(src)) - set(keys(b)) if k.lstrip(".") not in dropped)
            self.assertEqual(missing, [])
            for k in ("live", "live.case_date", "implied.choices.year"):
                self.assertIn(k, {x.lstrip(".") for x in keys(b)})
        finally:
            t.close()

    def test_publishable_masks_broker_figures(self):
        d = _case()
        d["claims"]["doc"] = "somewhere"
        d["claims"]["claims"][0]["filing"] = "Broker estimate"
        d["claims"]["claims"][0]["claim"] = "A bank models $120B in 2027"
        out = bc.publishable(d)
        self.assertNotIn("doc", out["claims"])
        self.assertEqual(out["claims"]["claims"][0]["claim"], "A bank models $… in 2027")
        self.assertTrue(out["claims"]["claims"][0]["masked"])
        self.assertEqual(d["claims"]["claims"][0]["claim"], "A bank models $120B in 2027")   # the input is not touched

    def test_malformed_case_writes_nothing(self):
        d = _case()
        d["schema"] = "nope"
        t = _TmpBuild([d])
        try:
            rc, b = t.build()
            self.assertEqual(rc, 1)
            self.assertIsNone(b)
            self.assertFalse(os.path.exists(os.path.join(t.out, "index.json")))
        finally:
            t.close()

    def test_missing_close_keeps_last_good_then_reference(self):
        t = _TmpBuild(rows=[])
        try:
            rc, b = t.build()                                      # no close and no earlier build: the reference price
            self.assertEqual(rc, 0)
            self.assertEqual((b["live"]["src"], b["live"]["price"], b["live"]["date"]), ("ref", 91.88, "2026-11-27"))
            with open(t.rot, "w", encoding="utf-8") as f:
                json.dump({"as_of": "2026-11-28", "rows": [{"symbol": "ANT", "close": 95.0, "mcap": 1.3e12}]}, f)
            rc, b = t.build()
            self.assertEqual((rc, b["live"]["price"], b["live"]["src"]), (0, 95.0, "tv"))
            with open(t.rot, "w", encoding="utf-8") as f:
                json.dump({"as_of": "2026-11-29", "rows": [{"symbol": "ANT", "close": None}]}, f)
            rc, b = t.build()                                      # the feed lost the price: the last good file stays
            self.assertEqual((rc, b["live"]["price"]), (0, 95.0))
        finally:
            t.close()

    def test_check_writes_nothing(self):
        t = _TmpBuild()
        try:
            rc, b = t.build("--check")
            self.assertEqual(rc, 0)
            self.assertIsNone(b)
        finally:
            t.close()

    def test_grid_covers_every_choice_with_the_year(self):
        t = _TmpBuild()
        try:
            _, b = t.build()
            g = bc.grid(b)
            ch = b["implied"]["choices"]
            self.assertEqual(len(g), len(ch["r"]) * len(ch["exit_mult"]) * len(ch["fcf_margin"]) * len(ch["shares"]) * len(ch["year"]))
            self.assertEqual(len(g), 192)
            self.assertEqual({e["year"] for e in g}, {2027, 2030})
            dfl = [e for e in g if (e["r"], e["exit_mult"], e["fcf_margin"], e["shares"], e["year"]) == (0.1, 25, 0.3, "fd", 2030)]
            self.assertEqual(len(dfl), 1)
            self.assertEqual(dfl[0]["verdict"], b["live"]["verdict"])
            self.assertAlmostEqual(dfl[0]["fcf"], b["live"]["implied"]["fcf"], places=2)
            ref27 = [e for e in g if (e["r"], e["exit_mult"], e["fcf_margin"], e["shares"], e["year"]) == (0.1, 25, 0.3, "fd", 2027)][0]
            self.assertEqual(ref27["verdict"], b["live"]["case_date"]["verdict"])
        finally:
            t.close()


class WebStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("web", "company_case.js")
        cls.css = _read("web", "company_case.css")

    @unittest.skipUnless(NODE, "node is not installed")
    def test_syntax(self):
        p = subprocess.run([NODE, "--check", os.path.join(ROOT, "web", "company_case.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_hooks_and_gates(self):
        for fn in ("function caseRender(", "function caseRedraw(", "function casePageHtml(", "function caseBtn(", "function caseFallback("):
            self.assertIn(fn, self.js)
        self.assertIn("const CASE_LIVE = true;", self.js)                # launched 2026-11-30 after the main session's check              # the main session flips it after verifying
        self.assertIn('[data-cvsec="case"]', self.js)
        self.assertIn("'case/index.json'", self.js)
        self.assertIn(f"const CASE_FAIR_HI = {bc.FAIR_HI};", self.js)
        self.assertIn(f"const CASE_STALL = {bc.STALL};", self.js)
        self.assertIn(f"const CASE_YEAR = {bc.CASE_YEAR};", self.js)

    def test_every_class_has_a_rule(self):
        code = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S)
        toks = {t for t in re.findall(r"(?<![\w-])case-[a-z0-9-]+", code) if not t.endswith("-")}
        data = {m[5:] for m in re.findall(r"data-case-[a-z0-9-]+", self.js)}
        ids = set(re.findall(r'id="(case-[a-z0-9-]+)', self.js)) | {"case-gap", "case-ht-book", "case-page", "case-v1"}
        composed = {"case-gc-s", "case-k", "case-sev"}                   # case-gc-s{1-3}v{1-3}, case-k{0-6}, case-sev{1-3}
        rules = set(re.findall(r"\.(case-[a-z0-9-]+)", self.css))
        missing = sorted(t for t in toks - data - ids - composed if t not in rules)
        self.assertEqual(missing, [], f"classes used by company_case.js with no rule in company_case.css: {missing}")
        for c in [f"case-k{i}" for i in range(7)] + [f"case-sev{i}" for i in (1, 2, 3)] + ["case-gc-s3v3", "case-c-bear", "case-c-base", "case-c-bull"]:
            self.assertIn("." + c, self.css)
        for st in ("ok", "cl", "su", "ov", "mr", "nf", "ln"):
            self.assertIn(f".case-st-{st}", self.css)

    def test_colours_are_theme_tokens(self):
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", re.sub(r"#cv-case\b", "", css)), [], "hard-coded hex colour")
        self.assertEqual(re.findall(r"\brgba?\(|\bhsla?\(", css), [], "hard-coded rgb()/hsl() colour")
        self.assertNotRegex(css, r"(?<![-\w])(white|black)(?![-\w])", "named colour")
        self.assertNotRegex(self.js, r"style=\"[^\"]*(?:#[0-9a-fA-F]{3,6}|rgb\()", "inline colour in the markup")

    def test_external_links_and_language(self):
        for a in re.findall(r"<a [^>]*target=\"_blank\"[^>]*>", self.js):
            self.assertIn('rel="noopener"', a)
        low = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S).lower()
        for w in ("fair value", "price target", "target price", "upside", "consensus", "intrinsic value"):
            self.assertNotIn(w, low, w)
        self.assertIn("Checked against the final prospectus; the write-up's Valuation section was paywalled and not read.", self.js)

    def test_index_tags_once_and_bumped(self):
        html = _read("web", "index.html")
        self.assertEqual(len(re.findall(r'<script defer src="company_case\.js\?v=\d+"></script>', html)), 1)
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="company_case\.css\?v=\d+">', html)), 1)
        self.assertLess(html.index("company_case.js?v="), html.index('src="company.js?v='))
        self.assertGreaterEqual(int(re.search(r"company_case\.js\?v=(\d+)", html).group(1)), 2, "bump company_case.js ?v=")
        self.assertGreaterEqual(int(re.search(r"company_case\.css\?v=(\d+)", html).group(1)), 2, "bump company_case.css ?v=")

    def test_nightly_hook_once(self):
        sh = _read("run_close_refresh.sh")
        self.assertEqual(sh.count("pipeline/build_case.py"), 1)
        self.assertLess(sh.index("pipeline/build_compute_econ.py"), sh.index("pipeline/build_case.py"))


@unittest.skipUnless(NODE, "node is not installed")
class RenderSuiteTest(unittest.TestCase):
    def test_render_suite_on_a_fresh_build(self):
        t = _TmpBuild()
        try:
            rc, _ = t.build()
            self.assertEqual(rc, 0)
            env = dict(os.environ, CASE_JSON=os.path.join(t.out, "ANT.json"), CASE_INDEX=os.path.join(t.out, "index.json"))
            p = subprocess.run([NODE, os.path.join(ROOT, "tests", "company_case_render.test.js")], capture_output=True, text=True,
                               timeout=180, env=env)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("company_case_render: PASS", p.stdout)
        finally:
            t.close()


if __name__ == "__main__":
    unittest.main()
