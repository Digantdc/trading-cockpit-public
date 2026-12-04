"""Static guards for the macro + home infographics lane (web/ig_macro.js + web/ig_macro.css).

No network, no browser: reads the files and checks the contracts a browser run would otherwise catch late —
every ig- class used has a rule (here or in the kit css), colours are skin tokens, reference marks are orange,
text is never dimmed with opacity, the lane's passes are registered, page text reaches HTML only through
IG.esc, the file is hook-in only, and index.html loads it after the kit."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")

PASSES = ("macro-board-how", "macro-fx-board", "macro-fx-money", "macro-flags", "macro-charts-how", "season-how",
          "curve-pair", "guide-macro", "home-routine", "home-world", "home-heat", "home-edge", "home-track")


def _read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


def _strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


class IgMacroCssTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("ig_macro.js")
        cls.css = _read("ig_macro.css")
        cls.kit = _read("infographics.css")

    def test_every_class_has_a_rule(self):
        code = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S)
        toks = set(re.findall(r"(?<![\w-])ig-[a-z0-9-]+", code))
        data = {"ig-key"}                                                   # data-ig-key attribute, not a class
        tone = {"ig-" + t for t in ("acc", "ref", "warn", "", "posl", "negl", "pos", "neg")}  # kit tone modifiers
        hooks = {"ig-mac", "ig-mac-g", "ig-mac-one", "ig-mac-sc", "ig-mac-rt"}   # wrappers / lookup hooks
        hooks |= {"ig-mac-s", "ig-mac-s-"}                                  # prefixes completed in code: ig-mac-s0…2, ig-mac-s-pos…
        rules = set(re.findall(r"\.(ig-[a-z0-9-]+)", self.css + self.kit))
        missing = sorted(t for t in toks - data - tone - hooks if t not in rules and t != "ig-")
        self.assertEqual(missing, [], f"classes used by ig_macro.js with no rule in ig_macro.css or the kit: {missing}")

    def test_colours_are_theme_variables(self):
        css = _strip_comments(self.css)
        css = re.sub(r"var\(--cvc-[a-z-]+,\s*(?:[^()]|\([^()]*\))*\)", "var(--cvc)", css)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", css), [], "hard-coded hex colour outside a --cvc-* fallback")
        self.assertEqual(re.findall(r"\brgba?\(", css), [], "hard-coded rgb() colour outside a --cvc-* fallback")

    def test_no_colour_literals_in_js(self):
        code = re.sub(r"/\*.*?\*/", "", self.js, flags=re.S)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{6}\b", code), [], "colour literal in ig_macro.js: use a css class")

    def test_text_is_never_dimmed_with_opacity(self):
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", _strip_comments(self.css)):
            self.assertNotIn("opacity", body, f"opacity in {sel.strip()} — de-emphasise with ink, never opacity")

    def test_reference_marks_are_orange(self):
        for sel in (".ig-mac-hbref{", ".ig-mac-csvg .ig-mac-med{", ".ig-mac-csvg .ig-mac-wt{"):
            i = self.css.index(sel)
            self.assertIn("--cvc-orange", self.css[i:self.css.index("}", i)], f"{sel} must use --cvc-orange")

    def test_outside_labels_sit_on_panel(self):
        # labels positioned outside a coloured parent carry the panel background (readable on every skin)
        for sel in (".ig-mac-d em{", ".ig-mac-hbt b{", ".ig-mac-hbref em{"):
            i = self.css.index(sel)
            self.assertIn("background:var(--panel)", self.css[i:self.css.index("}", i)], sel)

    def test_phone_layout_exists(self):
        self.assertIn("@media (max-width:640px)", self.css)

    def test_no_valuation_language(self):
        bad = re.findall(r"(?i)\b(price target|fair value|undervalued|overvalued|upside|consensus)\b", self.js)
        self.assertEqual(bad, [])


class IgMacroPassesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("ig_macro.js")
        cls.code = re.sub(r"/\*.*?\*/", "", cls.js, flags=re.S)

    def test_passes_registered(self):
        for name in PASSES:
            self.assertIn(f"IG.pass('{name}'", self.js)

    def test_pass_names_unique_across_lanes(self):
        names = {}
        for f in os.listdir(WEB):
            if f == "infographics.js" or (f.startswith("ig_") and f.endswith(".js")):
                for n in re.findall(r"IG\.pass\('([^']+)'", _read(f)):
                    names.setdefault(n, []).append(f)
        dup = {n: fs for n, fs in names.items() if len(fs) > 1}
        self.assertEqual(dup, {}, f"pass names registered twice: {dup}")

    def test_passes_escape_page_text(self):
        # page text read with txt() never lands in HTML unescaped
        self.assertNotRegex(self.code, r"'\s*\+\s*txt\(", "txt(...) concatenated into HTML without esc()")
        self.assertNotRegex(self.code, r"\+\s*txt\([^)]*\)\s*\+\s*'", "txt(...) concatenated into HTML without esc()")
        self.assertNotRegex(self.code, r"\+\s*\w+\.textContent\s*\+", "textContent concatenated into HTML without esc()")

    def test_hook_in_only(self):
        # reads what tabs render; never redefines a tab module's functions or fetches data
        self.assertNotRegex(self.code, r"\bfunction\s+(renderHome2|h2Guide|macroFaceTop|ycRead|shellHtml)\b")
        self.assertNotRegex(self.code, r"\bfetch\(|XMLHttpRequest|dfetch\(")
        self.assertNotIn("localStorage", self.code)

    def test_guide_pass_survives_rerenders(self):
        # #metric-guide outlives renders: the pass must return false and key on a child marker
        i = self.code.index("IG.pass('guide-macro'")
        body = self.code[i:self.code.index("IG.pass(", i + 10)]
        self.assertIn("return false;", body)
        self.assertIn("data-sig", body)

    def test_never_shows_personal_book(self):
        # the Home track-record pass must not read the local-only Paper book tile
        i = self.code.index("IG.pass('home-track'")
        self.assertNotRegex(self.code[i:], r"Paper book")

    def test_guarded_by_kit(self):
        self.assertIn("if (!IG || !IG.pass) return;", self.js)


class IgMacroHooksTest(unittest.TestCase):
    def test_index_html_loads_lane_after_kit(self):
        html = _read("index.html")
        self.assertEqual(len(re.findall(r'<script defer src="ig_macro\.js\?v=\d+"></script>', html)), 1)
        self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="ig_macro\.css\?v=\d+">', html)), 1)
        self.assertLess(html.index('src="infographics.js'), html.index('src="ig_macro.js'))
        self.assertLess(html.index('href="infographics.css'), html.index('href="ig_macro.css'))


if __name__ == "__main__":
    unittest.main()
