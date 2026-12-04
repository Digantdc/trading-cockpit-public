"""Static guards for Earnings ▸ Growth quality + Gap board (web/earnings_gaps.js + .css) and its hooks.

No network, no browser: reads the files and checks the contracts a browser run would otherwise catch late — every
egp- class has a rule, colours come from theme variables, the hooks in company_earnings.js and index.html are still in
place and typeof-guarded (other sessions edit those files), the public gate exists, the bucket hash matches the
builder's, and the board columns the page reads exist in the built index (when it is present)."""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")


def _read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


def _fnv_bucket(sym):
    h = 0x811C9DC5
    for b in sym.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return "%02x" % (h & 63)


class GapsCssTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("earnings_gaps.js")
        cls.css = _read("earnings_gaps.css")

    def test_every_class_has_a_rule(self):
        toks = set(re.findall(r"(?<![\w-])egp-[a-z0-9-]+", self.js))
        ids = set(re.findall(r'id="(egp-[a-z0-9-]+)', self.js)) | set(re.findall(r"getElementById\('(egp-[a-z0-9-]+)", self.js))
        rules = set(re.findall(r"\.(egp-[a-z0-9-]+)", self.css)) | set(re.findall(r"#(egp-[a-z0-9-]+)", self.css))
        missing = sorted(t for t in toks - ids if t not in rules and t != "egp-")
        self.assertEqual(missing, [], f"classes used by earnings_gaps.js with no rule in earnings_gaps.css: {missing}")

    def test_css_only_styles_own_prefix(self):
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        for sel in re.findall(r"(^|})\s*([^{}@]+)\{", css):
            for part in sel[1].split(","):
                part = part.strip()
                if not part:
                    continue
                self.assertTrue("egp-" in part, f"selector without an egp- class leaks into other tabs: {part!r}")

    def test_colours_are_theme_variables(self):
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        css = re.sub(r"var\(--cvc-[a-z-]+,\s*(?:[^()]|\([^()]*\))*\)", "var(--cvc)", css)   # the fixed-orange family keeps its fallback
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", css), [], "hard-coded hex colour outside a --cvc-* fallback")
        self.assertEqual(re.findall(r"\brgba?\(", css), [], "hard-coded rgb() colour outside a --cvc-* fallback")
        self.assertNotRegex(re.sub(r"/\*.*?\*/", "", self.js, flags=re.S), r"style=\"[^\"]*(?:#[0-9a-fA-F]{3,6}\b|rgba?\()",
                            "inline style colour in earnings_gaps.js")

    def test_menu_class_not_reused(self):
        # .egp-cm is the absolutely-positioned column menu; any other element carrying it floats over the page
        self.assertEqual(re.findall(r'<(?!div)[a-z]+ class="egp-cm[" ]', self.js), [])
        self.assertIn("div.egp-cm", self.css)

    def test_no_valuation_language_in_ui_copy(self):
        bad = re.findall(r"(?i)\b(price target|fair value|undervalued|overvalued|buy rating|sell rating|outperform|underperform|strong buy)\b", self.js)
        self.assertLessEqual(len(bad), 1, bad)   # the header comment says there are none

    def test_storage_is_guarded(self):
        js = self.js
        for m in re.finditer(r"localStorage\.(getItem|setItem)", js):
            before = js[max(0, m.start() - 80):m.start()]
            self.assertIn("try {", before, "localStorage access outside try/catch")

    def test_public_gate(self):
        self.assertRegex(self.js, r"const EGP_PUBLIC_ON = (true|false);")
        gate = re.search(r"function egpOn\(\) \{(.*?)\n\}", self.js, re.S)
        self.assertIsNotNone(gate, "egpOn() missing")
        for part in ("EGP_LOCAL", "EGP_QS", "EGP_PUBLIC_ON", "offline !== true", "egpLoadIdx()", "egpRepaint("):
            self.assertIn(part, gate.group(1))
        self.assertIn(r"[?&]gaps=1", self.js)
        self.assertIn(r"127\.0\.0\.1|localhost|\[::1\]", self.js)
        self.assertIn(r"\.(localhost|test)$", self.js)

    def test_bucket_hash_matches_builder(self):
        self.assertIn("(h & 0x3f).toString(16).padStart(2, '0')", self.js)
        self.assertIn("Math.imul(h, 0x01000193)", self.js)
        self.assertEqual(_fnv_bucket("DELL"), "12")


class GapsHooksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edd = _read("company_earnings.js")
        cls.html = _read("index.html")

    def test_pages_registered(self):
        self.assertIn("['num', 'Numbers'], ['gaps', 'Growth quality']", self.edd)
        self.assertIn("['gapb', 'Gap board'], ['season', 'Season']", self.edd)
        self.assertTrue(self.edd.startswith("/*") and "const EDD_PAGES = [['sum', 'Summary']" in self.edd, "Summary must stay first")

    def test_hooks_are_guarded(self):
        e = self.edd
        self.assertEqual(e.count("const eddPgOk = id =>"), 1)
        self.assertIn("typeof egpOn === 'function'", e)
        self.assertEqual(e.count("if (typeof egpNav === 'function') eddTry(() => egpNav(S, cnt, tip));"), 1)
        self.assertEqual(e.count("EDD_PAGES.filter(p => eddPgOk(p[0])).map("), 1)
        self.assertEqual(e.count("if (pg === 'gaps') parts = [eddTry(() => egpPageHtml(S), '')];"), 1)
        self.assertEqual(e.count("else if (pg === 'gapb') parts = [eddTry(() => egpBoardHtml(), '')];"), 1)
        self.assertEqual(e.count("if (typeof egpRedraw === 'function') eddTry(egpRedraw);"), 1)
        self.assertIn("EDD_PAGES.some(p => p[0] === EDD.pg) && eddPgOk(EDD.pg)", e)
        self.assertIn("|| !eddPgOk(pg)) return;", e)
        # the !has fallback must not bounce the two pages to Summary, and they are never disabled
        self.assertIn("if (!has && pg !== 'season' && pg !== 'gaps' && pg !== 'gapb' && !(pg === 'num' && lite)) pg = 'sum';", e)
        self.assertIn("id !== 'gaps' && id !== 'gapb' && !(id === 'num' && lite)", e)

    def test_new_file_defines_the_hooks(self):
        js = _read("earnings_gaps.js")
        for fn in ("egpOn", "egpNav", "egpPageHtml", "egpBoardHtml", "egpRedraw"):
            self.assertRegex(js, r"\nfunction " + fn + r"\(")

    def test_index_html_tags(self):
        h = self.html
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="earnings_gaps\.css\?v=\d+">', h)), 1)
        self.assertEqual(len(re.findall(r'<script defer src="earnings_gaps\.js\?v=\d+"></script>', h)), 1)
        self.assertLess(h.index("company_earnings.js"), h.index("earnings_gaps.js"))
        self.assertLess(h.index("earnings_gaps.js"), h.index('src="company.js'))


class GapsDataContractTest(unittest.TestCase):
    """The columns and bucket fields the page reads exist in the built data (skipped when it is not built)."""

    IDX = os.path.join(WEB, "data", "gaps", "index.json")

    def setUp(self):
        if not os.path.exists(self.IDX):
            self.skipTest("web/data/gaps/index.json not built")
        with open(self.IDX, encoding="utf-8") as f:
            self.ix = json.load(f)

    def test_board_columns(self):
        js = _read("earnings_gaps.js")
        cols = set(self.ix["cols"])
        need = {"s", "n", "sec", "mc", "v", "r", "a", "end", "g_rev"} | set(re.findall(r"\{ k: '([a-z_]+)', lab: '[^']+', kind: 'num'", js))
        self.assertEqual(sorted(need - cols), [])
        ids = [t["id"] for t in self.ix["tests"]]
        self.assertEqual(sorted(set(ids) - cols), [], "a test id has no status column")
        self.assertTrue(set(ids) <= set(re.findall(r"'([a-z]+)'", re.search(r"const EGP_T = \[([^\]]+)\]", js).group(1))))

    def test_bucket_shape(self):
        sym = self.ix["rows"][0][self.ix["cols"].index("s")]
        with open(os.path.join(WEB, "data", "gaps", "b", _fnv_bucket(sym) + ".json"), encoding="utf-8") as f:
            b = json.load(f)
        self.assertIn(sym, b, "first index row not in its FNV bucket")
        R = b[sym]
        for k in ("v", "ctx", "t", "e", "q"):
            self.assertIn(k, R)
        for k in ("rev", "cogs", "ni", "ocf", "ar", "ca", "inv", "fr", "ap", "gw", "ia", "ta", "cl", "rpo"):
            self.assertIn(k, R["q"])
            self.assertEqual(len(R["q"][k]), len(R["e"]))


if __name__ == "__main__":
    unittest.main()
