"""Static guards + render suite for the 360° sub-tab front end (web/company_dossier.js + .css) and its hooks.

No network, no browser: reads the files and checks the contracts a browser run would otherwise catch late — the JS
parses, the six pages are listed, the board is registered, every styled class has a rule, colours come from theme
variables, external links carry rel="noopener", no valuation language, no regex lookbehind, the bucket rule reads
meta.nb, and the company.js / index.html hooks are in place exactly once (other sessions edit those files), with the
360° tab second after Overview and the script before company.js. Then runs tests/company_dossier_render.test.js under
node (every page on the fixture, synthetic edge records and the real web/data/dossier build) — skipped without node."""
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
NODE = shutil.which("node")


def _read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


class DossierJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("company_dossier.js")
        cls.css = _read("company_dossier.css")

    @unittest.skipUnless(NODE, "node is not installed")
    def test_syntax(self):
        p = subprocess.run([NODE, "--check", os.path.join(WEB, "company_dossier.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_pages_and_entry_points(self):
        self.assertIn("const DOS_PAGES = [['sum', 'Summary'], ['A', 'How it makes money'], ['B', 'Quality'], ['C', 'Obligations'], "
                      "['D', 'The market’s bet'], ['E', 'Risks & triggers']];", self.js)
        for fn in ("function dosRender(", "function dosRedraw(", "function dosSummaryHtml(", "function dosGroupHtml(", "function dosLensCard(",
                   "function dosFanSvg(", "function dosLadder(", "function dosFundHtml(", "function dosRiskGrid(", "function dosBoardRender("):
            self.assertIn(fn, self.js)
        for lid in ("L01", "L02", "L03", "L04", "L05", "L06", "L07", "L08", "L09", "L10", "L11", "L12", "L13", "L14"):
            self.assertIn(f"function dos{lid}(", self.js)

    def test_board_registered(self):
        self.assertIn("window.CV_BOARDS = window.CV_BOARDS || [];", self.js)
        self.assertIn("{ id: 'dossier', label: '360° coverage', order: 80, count: dosBoardCount, render: dosBoardRender, redraw: dosBoardRedraw }", self.js)
        self.assertIn('data-cvboard="dossier"', self.js)            # the no-record note links to the board
        self.assertIn("CV.sec = 'dossier'", self.js)                # a board row opens that company on its 360° tab

    def test_bucket_rule_reads_nb(self):
        body = self.js.split("function dosBucket(", 1)[1].split("\n", 1)[0]
        self.assertIn("(n - 1)", body)
        self.assertNotRegex(body, r"&\s*(0xff|255)\b")
        self.assertIn("(DOS.meta || DOS.idx || {}).nb", self.js)

    def test_every_class_has_a_rule(self):
        code = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S)
        toks = set(re.findall(r"(?<![\w-])dos-[a-z0-9-]+", code))
        data = {m[5:] for m in re.findall(r"data-dos-[a-z0-9-]+", self.js)}
        ids = set(re.findall(r'id="(dos-[a-z0-9-]+)', self.js)) | set(re.findall(r"dosEl\('(dos-[a-z0-9-]+)", self.js))
        rules = set(re.findall(r"\.(dos-[a-z0-9-]+)", self.css))
        missing = sorted(t for t in toks - data - ids if not t.endswith("-") and t not in rules)
        self.assertEqual(missing, [], f"classes used by company_dossier.js with no rule in company_dossier.css: {missing}")
        for pre, vals in {"dos-st-": "r rs a p n", "dos-cv-": "r rs a p n", "dos-c-": "g r a b n o", "dos-tc-": "g a r n", "dos-tag-": "r g e p",
                          "dos-fl-": "hist flat trend street bear base bull", "dos-case-": "bear base bull flat trend street", "dos-ri-": "g r a b n",
                          "dos-rgc-": "h m l u", "dos-tile-": "r rs a p n"}.items():
            for v in vals.split():
                self.assertIn("." + pre + v, self.css, f"dynamic class {pre}{v} has no rule")

    def test_colours_are_theme_variables(self):
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        css = re.sub(r"var\(--cvc-[a-z-]+,\s*(?:[^()]|\([^()]*\))*\)", "var(--cvc)", css)   # the fixed-orange family keeps its fallback
        css = re.sub(r"#cv-dos(-more|-board)?\b", "", css)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", css), [], "hard-coded hex colour outside a --cvc-* fallback")
        self.assertEqual(re.findall(r"\brgba?\(", css), [], "hard-coded rgb() colour")
        self.assertNotRegex(self.js, r"style=\"[^\"]*#[0-9a-fA-F]{3,6}", "inline style with a hex colour")

    def test_dark_mode_and_phone(self):
        self.assertIn("@media (max-width: 560px)", self.css)
        self.assertIn("white-space: normal", self.css)              # tap labels wrap on phones (site buttons do not by default)
        self.assertNotIn("prefers-color-scheme", self.css)           # the site themes by [data-theme]; tokens carry both modes

    def test_external_links_noopener(self):
        for m in re.finditer(r'<a [^>]*target="_blank"[^>]*>', self.js):     # the link markup (a click-handler selector is not a link)
            self.assertIn('rel="noopener"', m.group(0), m.group(0)[:120])
        self.assertIn("dosSafeUrl", self.js)

    def test_no_valuation_language(self):
        code = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S)
        bad = re.findall(r"(?i)fair[ -]value|price[ -]target|target[ -]price|undervalued|overvalued|%\s*upside|upside to\b|\bPT\s", code)
        self.assertEqual(bad, [], bad)

    def test_no_regex_lookbehind(self):
        self.assertNotIn("(?<=", self.js)
        self.assertNotIn("(?<!", self.js)

    def test_research_lists_fold_not_drop(self):
        # lists from several modules: the lane / Case items show (≤ 6), the rest fold under "+ n more (Build-out, EDD, …)"
        for fn in ("function dosSplit(", "function dosMoreFold(", "function dosCapList(", "function dosMissing("):
            self.assertIn(fn, self.js)
        self.assertIn("m === 'lane' || m === 'case'", self.js)
        self.assertIn("More from the research", self.js)             # any text a picture did not print still reaches the page


class DossierHooksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.co = _read("company.js")
        cls.html = _read("index.html")

    def test_company_js_hooks(self):
        m = re.search(r"const CV_SECS = (\[.*?\]);", self.co)
        ids = re.findall(r"\['([a-z]+)', '", m.group(1))
        self.assertEqual(ids[:2], ["overview", "dossier"], "the 360° tab sits second, right after Overview")
        self.assertEqual(self.co.count("['dossier', '360°']"), 1)
        self.assertEqual(self.co.count("${pane('dossier')}"), 1)
        self.assertEqual(self.co.count('id="cv-dos"'), 1)
        self.assertEqual(self.co.count("cvScoped(() => dosRender(S, CV.peers))"), 1)
        self.assertEqual(self.co.count("CV.sec === 'dossier' && typeof dosRender === 'function'"), 1)
        self.assertEqual(self.co.count("cvSafe(() => dosRedraw())"), 1)
        self.assertLess(self.co.index("${pane('overview')}"), self.co.index("${pane('dossier')}"))
        self.assertLess(self.co.index("${pane('dossier')}"), self.co.index("${pane('financials')}"))
        # the Moves hooks beside them are untouched
        self.assertEqual(self.co.count("mvRender(S, CV.peers)"), 1)
        self.assertEqual(self.co.count("cvSafe(() => mvRedraw())"), 1)

    def test_index_html_tags_and_cache_busters(self):
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="company_dossier\.css\?v=\d+">', self.html)), 1)
        self.assertEqual(len(re.findall(r'<script defer src="company_dossier\.js\?v=\d+"></script>', self.html)), 1)
        self.assertLess(self.html.index("company_dossier.js"), self.html.index('src="company.js'))
        v = int(re.search(r'<script defer src="company\.js\?v=(\d+)"', self.html).group(1))
        self.assertGreaterEqual(v, 62, "company.js ?v= must be bumped past 61 for the 360° hooks")


@unittest.skipUnless(NODE, "node is not installed")
class DossierRenderSuite(unittest.TestCase):
    def test_render_suite(self):
        p = subprocess.run([NODE, os.path.join(ROOT, "tests", "company_dossier_render.test.js")], cwd=ROOT,
                           capture_output=True, text=True, timeout=600, env=dict(os.environ))
        self.assertEqual(p.returncode, 0, (p.stdout[-6000:] + "\n" + p.stderr[-6000:]).strip())
        self.assertIn("company_dossier_render: PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
