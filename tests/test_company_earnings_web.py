"""Static guards for the Earnings sub-tab front end (web/company_earnings.js + .css) and its hooks.

No network, no browser: reads the files and checks the contracts that a browser run would otherwise catch late —
every styled class has a rule, colours come from theme variables, the Season menu class is not reused, and the
company.js / index.html hooks are still in place (other sessions edit those files)."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")


def _read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


class EarningsCssTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("company_earnings.js")
        cls.css = _read("company_earnings.css")

    def test_every_class_has_a_rule(self):
        toks = set(re.findall(r"(?<![\w-])edd-[a-z0-9-]+", self.js))
        data = {m[5:] for m in re.findall(r"data-edd-[a-z0-9-]+", self.js)}
        ids = set(re.findall(r'id="(edd-[a-z0-9-]+)', self.js)) | set(re.findall(r"getElementById\('(edd-[a-z0-9-]+)", self.js)) \
            | set(re.findall(r"#(edd-[a-z0-9-]+)", self.js))
        hooks = set(re.findall(r'<section class="cv-card(?: [a-z-]+)* (edd-[a-z0-9-]+)', self.js))   # section wrappers = JS lookup hooks
        rules = set(re.findall(r"\.(edd-[a-z0-9-]+)", self.css))
        missing = sorted(t for t in toks - data - ids - hooks - {"edd-", "edd-s"} if t not in rules)
        self.assertEqual(missing, [], f"classes used by company_earnings.js with no rule in company_earnings.css: {missing}")

    def test_colours_are_theme_variables(self):
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        css = re.sub(r"var\(--cvc-[a-z-]+,\s*(?:[^()]|\([^()]*\))*\)", "var(--cvc)", css)   # the fixed-orange family keeps its fallback
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", css), [], "hard-coded hex colour outside a --cvc-* fallback")
        self.assertEqual(re.findall(r"\brgba?\(", css), [], "hard-coded rgb() colour outside a --cvc-* fallback")

    def test_menu_class_not_reused(self):
        # .edd-cm is the absolutely-positioned Season column menu; any other element carrying it floats over the page
        self.assertEqual(re.findall(r'<(?!div)[a-z]+ class="edd-cm[" ]', self.js), [])
        self.assertIn("div.edd-cm", self.css)

    def test_no_valuation_language_in_ui_copy(self):
        bad = re.findall(r"(?i)\b(price target|fair value|undervalued|overvalued|buy rating|sell rating|outperform|underperform)\b", self.js)
        # the only allowed mentions are the disclaimers saying the page has none of these
        self.assertLessEqual(len(bad), 2, bad)


class EarningsHooksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.co = _read("company.js")
        cls.html = _read("index.html")

    def test_company_js_hooks(self):
        # 2026-11-28 revamp: Earnings is no longer its own tab; it lives inside the Financials pane and old
        # &sec=earnings links land there through CV_SEC_ALIAS (CV.fsub = 'earnings')
        self.assertNotIn("['earnings', 'Earnings']", self.co)
        # 2026-11-28 PM: Backlog became a Financials view the same way (tests/test_cv_fin_backlog.py)
        self.assertIn("const CV_SEC_ALIAS = { earnings: ['financials', 'earnings'], backlog: ['financials', 'backlog'], bonds: ['financials', 'bonds'] };", self.co)   # + Bonds, 2026-11-28 night (tests/test_cv_fin_bonds.py)
        self.assertEqual(self.co.count('id="cv-edd"'), 1)
        self.assertNotIn("${pane('earnings')}", self.co)
        fin = self.co.index("${pane('financials')}")
        self.assertLess(fin, self.co.index('id="cv-edd"'))
        self.assertLess(self.co.index('id="cv-edd"'), self.co.index("${pane('charts')}"))
        self.assertEqual(self.co.count("eddRender(S, CV.peers)"), 1)
        self.assertEqual(self.co.count("CV.sec === 'financials' && typeof eddRender === 'function'"), 1)
        self.assertEqual(self.co.count("cvSafe(() => eddRedraw())"), 1)

    def test_index_html_tags(self):
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="company_earnings\.css\?v=\d+">', self.html)), 1)
        self.assertEqual(len(re.findall(r'<script defer src="company_earnings\.js\?v=\d+"></script>', self.html)), 1)
        # the Earnings script must load before company.js (same order as company_product.js)
        self.assertLess(self.html.index("company_earnings.js"), self.html.index('src="company.js'))


if __name__ == "__main__":
    unittest.main()
