"""Static guards for the infographics kit (web/infographics.js + .css) and its index.html hooks.

No network, no browser: reads the files and checks the contracts a browser run would otherwise catch late —
every ig- class has a rule, colours come from skin tokens, reference marks use --cvc-orange, the passes stay
gated while the owner reviews the style, the kit edits no shared file, and index.html still loads it."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")


def _read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


class InfographicsCssTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("infographics.js")
        cls.css = _read("infographics.css")

    def test_every_class_has_a_rule(self):
        toks = set(re.findall(r"(?<![\w-])ig-[a-z0-9-]+", self.js))
        data = {"ig-key"}                                    # data-ig-key attribute, not a class
        hooks = {"ig-fin-read", "ig-fin-steps", "ig-macro", "ig-pin-bar"}   # figure/fold wrappers = lookup hooks, unstyled on purpose
        tone = {"ig-" + t for t in ("acc", "ref", "warn", "")} # tone modifiers that may legitimately go unstyled
        rules = set(re.findall(r"\.(ig-[a-z0-9-]+)", self.css))
        missing = sorted(t for t in toks - data - tone - hooks if t not in rules and t != "ig-")
        self.assertEqual(missing, [], f"classes used by infographics.js with no rule in infographics.css: {missing}")

    def test_colours_are_theme_variables(self):
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        css = re.sub(r"var\(--cvc-[a-z-]+,\s*(?:[^()]|\([^()]*\))*\)", "var(--cvc)", css)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", css), [], "hard-coded hex colour outside a --cvc-* fallback")
        self.assertEqual(re.findall(r"\brgba?\(", css), [], "hard-coded rgb() colour outside a --cvc-* fallback")

    def test_text_is_never_dimmed_with_opacity(self):
        # readable.css rule: de-emphasis by ink, never opacity on text. Only bar shapes (<i>) may carry opacity.
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)):
            if "opacity" in body:
                self.assertRegex(sel.strip(), r"\bi(\.|$|\s|,)", f"opacity on a non-bar selector: {sel.strip()}")

    def test_reference_marks_are_orange(self):
        for sel in (".ig-mark{", ".ig-bref{"):
            rule = self.css[self.css.index(sel):self.css.index("}", self.css.index(sel))]
            self.assertIn("--cvc-orange", rule, f"{sel} must use --cvc-orange (never a grey beside the accent)")

    def test_phone_layout_exists(self):
        self.assertIn("@media (max-width:640px)", self.css)

    def test_no_valuation_language(self):
        bad = re.findall(r"(?i)\b(price target|fair value|undervalued|overvalued|upside|consensus)\b", self.js)
        self.assertEqual(bad, [])


class InfographicsGateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("infographics.js")

    def test_public_gate_present(self):
        m = re.search(r"var PUBLIC_ON = (true|false);", self.js)
        self.assertIsNotNone(m, "PUBLIC_ON gate missing")
        self.assertIn("127\\.0\\.0\\.1|localhost", self.js)

    def test_pilot_passes_registered(self):
        for name in ("fin-steps", "fin-read", "macro-grid", "guide-markets"):
            self.assertIn(f"IG.pass('{name}'", self.js)

    def test_passes_escape_page_text(self):
        # every pass builds HTML from page text; nothing read from the DOM may be concatenated unescaped
        self.assertNotRegex(self.js, r"'\s*\+\s*txt\(", "txt(...) concatenated into HTML without esc()")

    def test_hook_in_only(self):
        # the kit must not reach into shared modules' internals by rewriting them
        self.assertNotIn("company.js", re.sub(r"/\*.*?\*/", "", self.js, flags=re.S))
        self.assertNotRegex(self.js, r"\bfunction\s+(finMore|renderGuide|cvVerdictHtml)\b")


class InfographicsHooksTest(unittest.TestCase):
    def test_index_html_loads_kit_once(self):
        html = _read("index.html")
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="infographics\.css\?v=\d+">', html)), 1)
        self.assertEqual(len(re.findall(r'<script defer src="infographics\.js\?v=\d+"></script>', html)), 1)
        # after guide_cards.js: the Markets pass reads the folded Guide
        self.assertLess(html.index("guide_cards.js"), html.index("infographics.js"))


if __name__ == "__main__":
    unittest.main()
