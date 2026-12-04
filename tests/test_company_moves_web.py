"""Static guards + render suite for the Moves sub-tab front end (web/company_moves.js + .css) and its hooks.

No network, no browser: reads the files and checks the contracts a browser run would otherwise catch late — the JS
parses, every page is listed, every styled class has a rule, colours come from theme variables, external links carry
rel="noopener", no valuation language, the temporary fixture switch is gone, and the company.js / index.html hooks are
in place exactly once with the cache-busters bumped (other sessions edit those files). Then runs
tests/company_moves_render.test.js under node (every page × window on edge records, the fixture and, when built, the
real web/data/moves) — skipped when node is not installed."""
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


class MovesJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("company_moves.js")
        cls.css = _read("company_moves.css")

    @unittest.skipUnless(NODE, "node is not installed")
    def test_syntax(self):
        p = subprocess.run([NODE, "--check", os.path.join(WEB, "company_moves.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_pages_listed(self):
        for pid, lab in [("sum", "Summary"), ("what", "What moved it"), ("story", "The story"), ("val", "Valuation"),
                         ("odds", "Odds & positioning")]:
            self.assertIn(f"['{pid}', '{lab}']", self.js)
        for fn in ("mvSummaryHtml", "mvWhatHtml", "mvStoryHtml", "mvValHtml", "mvOddsHtml", "mvBoardHtml", "function mvRender(", "function mvRedraw("):
            self.assertIn(fn, self.js)

    def test_movers_board_on_all_companies(self):
        # 2026-11-28 (state/briefs/cv-revamp.md addendum): Movers left the Moves chip line for the All companies tab
        pages = re.search(r"const MV_PAGES = (\[.*?\]\]);", self.js).group(1)
        self.assertNotIn("'board'", pages)
        self.assertNotIn("'Movers'", pages)
        self.assertIn("window.CV_BOARDS = window.CV_BOARDS || [];", self.js)
        self.assertIn("{ id: 'movers', label: 'Movers', order: 30, count: mvBoardCount, render: mvBoardRender, redraw: mvBoardRedraw }", self.js)
        self.assertNotIn('data-mv-pg="board"', self.js)          # company-page links to the board go through data-cvboard
        self.assertIn('data-cvboard="movers"', self.js)
        self.assertNotIn("#cv-mv-more .mv-brd", self.js)         # the board repaints inside its own host, #cv-mv-board
        self.assertIn("#cv-mv-board", self.css)

    def test_movers_board_is_short(self):
        # 2026-11-28 owner "shorten them": the board is three views on its own small chip line (default Stocks, kept in
        # this browser); Stocks opens on 50 rows with "Show 100 · all (n)" under them; each view stays under ~2 screens
        self.assertIn("const MV_BSUBS = [['stocks', 'Stocks'], ['inds', 'Industries'], ['backdrop', 'Market backdrop']];", self.js)
        self.assertIn("MV_BSUB_LS = 'mv.bsub.v1'", self.js)
        self.assertIn("const MV_BN = 50, MV_GN = 25;", self.js)
        self.assertIn("n: MV_BN, gn: MV_GN, menu: null", self.js)
        self.assertNotRegex(self.js, r"C\.n = 100\b|C\.n \+= 100|C\.gn \+= 25")       # every reset goes back to the short list
        self.assertIn('role="tablist" aria-label="Movers views"', self.js)
        self.assertIn('class="cv-chip cv-chip-sm', self.js)                           # the same small chips as the other boards' own lines
        for fn in ("function mvBsubNavHtml(", "function mvBsubGo(", "function mvShowBar(", "function mvBrdChrome(", "function mvBrdMenuSwap("):
            self.assertIn(fn, self.js)
        body = self.js.split("function mvBoardHtml(S) {", 1)[1].split("\n}\n", 1)[0]
        self.assertNotIn("mvGroupsHtml(S), backdrop", body)                           # industries and backdrop no longer stack under the stocks
        for sel in (".mv-bsub", ".mv-showbar", ".mv-gt td.mv-none"):
            self.assertIn(sel, self.css)

    def test_every_class_has_a_rule(self):
        code = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S)                       # header comments name the briefs (mv-data.md …)
        toks = set(re.findall(r"(?<![\w-])mv-[a-z0-9-]+", code))
        data = {m[5:] for m in re.findall(r"data-mv-[a-z0-9-]+", self.js)}
        ids = set(re.findall(r'id="(mv-[a-z0-9-]+)', self.js)) | set(re.findall(r"getElementById\('(mv-[a-z0-9-]+)", self.js)) \
            | set(re.findall(r"#(mv-[a-z0-9-]+)", self.js))
        hooks = set(re.findall(r'<section class="cv-card(?: [a-z-]+)* (mv-[a-z0-9-]+)', self.js))   # section wrappers = JS lookup hooks
        rules = set(re.findall(r"\.(mv-[a-z0-9-]+)", self.css))
        missing = sorted(t for t in toks - data - ids - hooks if t not in rules)
        self.assertEqual(missing, [], f"classes used by company_moves.js with no rule in company_moves.css: {missing}")

    def test_colours_are_theme_variables(self):
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        css = re.sub(r"var\(--cvc-[a-z-]+,\s*(?:[^()]|\([^()]*\))*\)", "var(--cvc)", css)   # the fixed-orange family keeps its fallback
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", css), [], "hard-coded hex colour outside a --cvc-* fallback")
        self.assertEqual(re.findall(r"\brgba?\(", css), [], "hard-coded rgb() colour outside a --cvc-* fallback")
        self.assertNotIn("#", re.sub(r"#cv-mv(-more)?\b", "", re.sub(r"var\(--cvc[^)]*\)", "", css)).replace("#mv-cm", ""), "hex colour in CSS")

    def test_external_links_noopener(self):
        for m in re.finditer(r'target="_blank"[^>]*', self.js):
            self.assertIn('rel="noopener"', m.group(0), m.group(0)[:120])

    def test_no_valuation_language(self):
        bad = re.findall(r"(?i)\b(price target|fair value|undervalued|overvalued|buy rating|sell rating|outperform|underperform|strong buy)\b", self.js)
        self.assertLessEqual(len(bad), 2, bad)   # only the disclaimers saying the page has none

    def test_no_nan_paths(self):
        # numbers reach the page through guarded formatters that print "—" for a missing value; the node render suite
        # (MovesRenderSuite) proves it on all-null and gap-filled records — here: the guards exist and are used
        self.assertIn("const mvFin = v => typeof v === 'number' && isFinite(v);", self.js)
        for fn in ("function mvPct(", "function mvNum(", "function mvSig(", "function mvPts(", "function mvVf("):
            body = self.js.split(fn, 1)[1].split("\n", 1)[0]
            self.assertIn("mvFin(", body, fn + " must guard with mvFin")
        self.assertNotIn("parseFloat(", self.js)

    def test_no_regex_lookbehind(self):
        # Safari before 16.4 cannot parse (?<= / (?<! — one such literal would stop the whole tab from loading
        self.assertNotIn("(?<=", self.js)
        self.assertNotIn("(?<!", self.js)

    def test_temp_fixture_switch_removed(self):
        self.assertNotIn("TEMP-FIXTURE", self.js)
        self.assertNotIn("MV.base", self.js)
        self.assertNotIn("state/mv/fixtures", self.js)

    def test_menu_class_not_reused(self):
        self.assertEqual(re.findall(r'<(?!div)[a-z]+ class="mv-cm[" ]', self.js), [])
        self.assertIn("div.mv-cm", self.css)


class MovesHooksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.co = _read("company.js")
        cls.html = _read("index.html")

    def test_company_js_hooks(self):
        self.assertEqual(self.co.count("['moves', 'Moves']"), 1)   # 2026-11-28: Earnings merged into Financials (no ordering check)
        self.assertEqual(self.co.count('id="cv-mv"'), 1)
        self.assertEqual(self.co.count("${pane('moves')}"), 1)
        self.assertEqual(self.co.count("mvRender(S, CV.peers)"), 1)
        self.assertEqual(self.co.count("CV.sec === 'moves' && typeof mvRender === 'function'"), 1)
        self.assertEqual(self.co.count("cvSafe(() => mvRedraw())"), 1)
        # the Movers board renders on the All companies tab (sec 'market') from window.CV_BOARDS; data-cvboard links open it
        self.assertEqual(self.co.count("['market', 'All companies']"), 1)
        self.assertIn("window.CV_BOARDS", self.co)
        self.assertIn("closest('[data-cvboard]')", self.co)
        # the Earnings hooks are untouched
        self.assertEqual(self.co.count("eddRender(S, CV.peers)"), 1)
        self.assertEqual(self.co.count('id="cv-edd"'), 1)

    def test_index_html_tags_and_cache_busters(self):
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="company_moves\.css\?v=\d+">', self.html)), 1)
        self.assertEqual(len(re.findall(r'<script defer src="company_moves\.js\?v=\d+"></script>', self.html)), 1)
        self.assertLess(self.html.index("company_moves.js"), self.html.index('src="company.js'))
        v = int(re.search(r'<script defer src="company\.js\?v=(\d+)"', self.html).group(1))
        self.assertGreaterEqual(v, 52, "company.js ?v= must be bumped past 51 for the Moves hooks")


@unittest.skipUnless(NODE, "node is not installed")
class MovesRenderSuite(unittest.TestCase):
    def test_render_suite(self):
        p = subprocess.run([NODE, os.path.join(ROOT, "tests", "company_moves_render.test.js")], cwd=ROOT,
                           capture_output=True, text=True, timeout=600, env=dict(os.environ))
        self.assertEqual(p.returncode, 0, (p.stdout[-6000:] + "\n" + p.stderr[-6000:]).strip())
        self.assertIn("company_moves_render: PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
