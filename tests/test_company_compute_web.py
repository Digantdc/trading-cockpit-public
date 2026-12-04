"""Static guards + render suite for the AI compute sub-tab front end (web/company_compute.js + .css) and its hooks.

No network, no browser: the JS parses, every class it styles has a rule, colours come from theme tokens, the covered
list mirrors the ledger, external links carry rel="noopener", no valuation language, and the company.js / index.html
hooks are in place exactly once (other sessions edit those files). Then runs tests/company_compute_render.test.js
under node against web/data/compute.json when it is built (skipped when node is not installed). ComputeLabTest covers
web/compute_lab.js (Build 1 GW yourself + Inside a gigawatt) and runs tests/compute_lab_render.test.js."""
import json
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
NODE = shutil.which("node")


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


class ComputeJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("web", "company_compute.js")
        cls.css = _read("web", "company_compute.css")

    @unittest.skipUnless(NODE, "node is not installed")
    def test_syntax(self):
        p = subprocess.run([NODE, "--check", os.path.join(WEB, "company_compute.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_hook_functions(self):
        for fn in ("function aicRender(", "function aicRedraw(", "function aicPageHtml(", "function aicBtn("):
            self.assertIn(fn, self.js)
        self.assertIn("compute.json", self.js)
        self.assertIn('[data-cvsec="compute"]', self.js)

    def test_covered_mirrors_ledger(self):
        led = json.loads(_read("state", "compute", "ledger.json"))
        m = re.search(r"const AIC_COVERED = (\[[^\]]*\])", self.js)
        self.assertIsNotNone(m)
        self.assertEqual(json.loads(m.group(1).replace("'", '"')), led["covered"])
        self.assertIn("const AIC_FAIR_HI = 0.35;", self.js)

    def test_every_class_has_a_rule(self):
        code = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S)
        toks = {t for t in re.findall(r"(?<![\w-])aic-[a-z0-9-]+", code) if not t.endswith("-")}
        data = {m[5:] for m in re.findall(r"data-aic-[a-z0-9-]+", self.js)}
        ids = set(re.findall(r'id="(aic-[a-z0-9-]+)', self.js)) | {"aic-mx", "aic-cm"}           # id prefixes (aic-mx-<id>, aic-cm-<id>)
        rules = set(re.findall(r"\.(aic-[a-z0-9-]+)", self.css))
        missing = sorted(t for t in toks - data - ids if t not in rules and f"aic-{t}" not in data)
        self.assertEqual(missing, [], f"classes used by company_compute.js with no rule in company_compute.css: {missing}")
        for suffix in ("floor", "dlv", "imp", "plan"):                                              # aic-nl-${cls}
            self.assertIn(f".aic-nl-{suffix}", self.css)
        for suffix in ("neg", "pos", "oth", "tot", "end"):                                          # aic-wf-${kind}
            self.assertIn(f"aic-wf-{suffix}", self.css)

    def test_colours_are_theme_tokens(self):
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", re.sub(r"#cv-aic\b", "", css)), [], "hard-coded hex colour")
        self.assertEqual(re.findall(r"\brgba?\(|\bhsla?\(", css), [], "hard-coded rgb()/hsl() colour")
        self.assertNotRegex(css, r"(?<![-\w])(white|black)(?![-\w])", "named colour")

    def test_external_links_and_language(self):
        for a in re.findall(r"<a [^>]*target=\"_blank\"[^>]*>", self.js):
            self.assertIn('rel="noopener"', a)
        low = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S).lower()
        for w in ("fair value", "price target", "target price", "upside", "consensus"):
            self.assertNotIn(w, low, w)

    def test_downloads_row(self):
        """2026-11-24 (brief compute-downloads-seo): ⬇ Report · ⬇ Model · Read the full analysis → on every covered view."""
        self.assertIn("function aicDlHtml(", self.js)
        self.assertIn("${aicDlHtml(D)}", self.js)                        # inside aicTopHtml: neocloud, hyperscaler and Nvidia views
        self.assertIn(' download="', self.js)
        self.assertIn("Read the full analysis →", self.js)
        self.assertIn("/^downloads\\/[\\w.-]+$/", self.js)                 # same-site files only
        html = _read("web", "index.html")
        self.assertGreaterEqual(int(re.search(r"company_compute\.js\?v=(\d+)", html).group(1)), 2, "bump company_compute.js ?v=")
        self.assertGreaterEqual(int(re.search(r"company_compute\.css\?v=(\d+)", html).group(1)), 2, "bump company_compute.css ?v=")

    def test_read_rule_stated_in_how_to_read(self):
        self.assertIn("At or below 0 = <b>Undemanding</b>", self.js)
        self.assertIn("today’s capacity", self.js)
        self.assertIn("with growth plan", self.js)


class HooksTest(unittest.TestCase):
    def test_company_js_hooks_once(self):
        js = _read("web", "company.js")
        self.assertEqual(js.count("['compute', 'AI compute']"), 1)
        self.assertEqual(js.count('id="cv-aic"'), 1)
        self.assertEqual(js.count("${pane('compute')}"), 1)
        self.assertEqual(js.count("typeof aicRender === 'function'"), 1)
        self.assertEqual(js.count("typeof aicRedraw === 'function'"), 1)
        self.assertEqual(js.count('id="cv-cmp"'), 1, "the Charts pane keeps cv-cmp; AI compute uses cv-aic")

    def test_index_tags_once_and_before_company_js(self):
        html = _read("web", "index.html")
        self.assertEqual(len(re.findall(r'<script defer src="company_compute\.js\?v=\d+"></script>', html)), 1)
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="company_compute\.css\?v=\d+">', html)), 1)
        self.assertLess(html.index("company_compute.js?v="), html.index('src="company.js?v='))
        v = int(re.search(r'src="company\.js\?v=(\d+)"', html).group(1))
        self.assertGreaterEqual(v, 55, "company.js cache-buster not bumped for the AI compute hooks")

    def test_run_close_refresh_hook(self):
        sh = _read("run_close_refresh.sh")
        self.assertEqual(sh.count("pipeline/build_compute_econ.py"), 1)
        self.assertLess(sh.index("pipeline/build_backlog.py"), sh.index("pipeline/build_compute_econ.py"))
        self.assertIn('build_compute_econ.py || echo "WARN: build_compute_econ failed"', sh)


@unittest.skipUnless(NODE, "node is not installed")
class RenderSuiteTest(unittest.TestCase):
    def test_render_suite(self):
        p = subprocess.run([NODE, os.path.join(ROOT, "tests", "company_compute_render.test.js")], capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class ComputeLabTest(unittest.TestCase):
    """web/compute_lab.js + .css — Build 1 GW yourself and the "Inside a gigawatt" drill-down (2026-11-27,
    brief state/briefs/compute-components.md): static guards, then tests/compute_lab_render.test.js under node."""

    @classmethod
    def setUpClass(cls):
        cls.js = _read("web", "compute_lab.js")
        cls.css = _read("web", "compute_lab.css")

    @unittest.skipUnless(NODE, "node is not installed")
    def test_syntax(self):
        p = subprocess.run([NODE, "--check", os.path.join(WEB, "compute_lab.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_hooks(self):
        for fn in ("function labPaint(", "function labWf(", "function labOutHtml(", "function labDdHtml(", "function labStripHtml(",
                   "function labPlayersHtml(", "function labSpark(", "function labVals("):
            self.assertIn(fn, self.js)
        self.assertIn('typeof labPaint === \'function\'', _read("web", "company_compute.js"))
        for t in ('aria-expanded="', 'aria-controls="lab-dd"', "data-lab-close", "data-lab-reset", "data-cvgo=", "Escape",
                  "Where each dollar of the build goes", "D.components", "gpu_prices"):
            self.assertIn(t, self.js, t)

    def test_every_class_has_a_rule(self):
        code = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S)
        toks = {t for t in re.findall(r"(?<![\w-])lab-[a-z0-9-]+", code) if not t.endswith("-")}
        data = {m[5:] for m in re.findall(r"data-lab-[a-z0-9-]+", code)}
        ids = set(re.findall(r'id="(lab-[a-z0-9-]+)', code)) | {"lab-jump"}
        rules = set(re.findall(r"\.(lab-[a-z0-9-]+)", self.css))
        bar_kinds = {"lab-" + k for k in ()}
        missing = sorted(t for t in toks - ids - bar_kinds if t not in rules and t[4:] not in data and t not in data)
        self.assertEqual(missing, [], f"classes used by compute_lab.js with no rule in compute_lab.css: {missing}")
        for k in ("hw", "inf", "neg", "pos", "net", "tot"):                                       # lab-bar ${kind}
            self.assertRegex(self.css, r"\.lab-bar[^{]*\." + k + r"\b", k)
        for k in ("inf", "on", "sm"):                                                             # lab-seg ${kind}
            self.assertRegex(self.css, r"\.lab-seg[^{]*\." + k + r"\b", k)

    def test_colours_are_theme_tokens(self):
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", css), [], "hard-coded hex colour")
        self.assertEqual(re.findall(r"\brgba?\(|\bhsla?\(", css), [], "hard-coded rgb()/hsl() colour")
        self.assertNotRegex(css, r"(?<![-\w])(white|black)(?![-\w])", "named colour")
        self.assertIn("max-width: 520px", css)                                                    # phone layout

    def test_external_links_and_language(self):
        for a in re.findall(r"<a [^>]*target=\"_blank\"[^>]*>", self.js):
            self.assertIn('rel="noopener"', a)
        low = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S).lower()
        for w in ("fair value", "price target", "target price", "upside", "consensus", "yahoo"):
            self.assertNotIn(w, low, w)
        self.assertNotRegex(low, r"\b(buy|sell)\b")

    def test_cache_busters_bumped(self):
        html = _read("web", "index.html")
        self.assertGreaterEqual(int(re.search(r"compute_lab\.js\?v=(\d+)", html).group(1)), 3, "bump compute_lab.js ?v=")
        self.assertGreaterEqual(int(re.search(r"compute_lab\.css\?v=(\d+)", html).group(1)), 2, "bump compute_lab.css ?v=")
        self.assertEqual(len(re.findall(r'<script defer src="compute_lab\.js\?v=\d+"></script>', html)), 1)
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="compute_lab\.css\?v=\d+">', html)), 1)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_render_suite(self):
        p = subprocess.run([NODE, os.path.join(ROOT, "tests", "compute_lab_render.test.js")], capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
