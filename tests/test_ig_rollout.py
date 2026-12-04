"""Static guards for the infographics rollout lanes (2026-11-20): web/ig_company|macro|tabs.{js,css} on the Cockpit,
ig_bonds on Bonds & Credit, ig_nation on the Nation Tracker, and the byte-identical kit copies on both sibling sites.

No network, no browser. The kit itself is covered by tests/test_infographics_web.py."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESTATE = os.path.dirname(ROOT)
COCKPIT = os.path.join(ROOT, "web")
SIBLINGS = {"bonds": os.path.join(ESTATE, "bonds-dashboard", "web"), "nation": os.path.join(ESTATE, "sg-nation-tracker", "web")}
LANES = [(COCKPIT, "ig_company"), (COCKPIT, "ig_macro"), (COCKPIT, "ig_tabs"),
         (SIBLINGS["bonds"], "ig_bonds"), (SIBLINGS["nation"], "ig_nation")]


def _read(d, name):
    with open(os.path.join(d, name), encoding="utf-8") as f:
        return f.read()


def _css_rules(css):
    return re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S))


class LaneFilesTest(unittest.TestCase):
    def test_lane_files_exist_and_register_passes(self):
        for d, n in LANES:
            js = _read(d, n + ".js")
            self.assertGreaterEqual(len(re.findall(r"IG\.pass\('", js)), 1, f"{n}.js registers no pass")
            self.assertIn("window.IG", js, f"{n}.js does not build on the kit")

    def test_colours_are_tokens(self):
        for d, n in LANES:
            css = re.sub(r"/\*.*?\*/", "", _read(d, n + ".css"), flags=re.S)
            css = re.sub(r"var\(--cvc-[a-z-]+,\s*(?:[^()]|\([^()]*\))*\)", "var(--cvc)", css)
            self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", css), [], f"{n}.css hard-coded hex colour")
            self.assertEqual(re.findall(r"\brgba?\(", css), [], f"{n}.css hard-coded rgb() colour")

    def test_text_never_dimmed_with_opacity(self):
        for d, n in LANES:
            for sel, body in _css_rules(_read(d, n + ".css")):
                if re.search(r"(?<![-\w])opacity\s*:", body):
                    self.assertTrue(re.search(r"(\bi\b|::?before|::?after|svg|rect|path|line|circle|\.ig-[a-z-]*(bar|fill|seg|tick|span|dot|band|gh))", sel.strip()),
                                    f"{n}.css: opacity on what looks like a text selector: {sel.strip()}")

    def test_scoped_to_ig_classes(self):
        # lane CSS styles its own pictures only — never the host tab's classes
        for d, n in LANES:
            for sel, _ in _css_rules(_read(d, n + ".css")):
                if sel.strip().startswith("@"):
                    continue
                for part in sel.split(","):
                    p = part.strip()
                    if p and not p.startswith(("@", "from", "to")) and not re.match(r"^\d+%$", p):
                        self.assertTrue(re.search(r"\.ig[a-z]*-", p), f"{n}.css selector without an ig*- class: {p}")

    def test_no_valuation_language(self):
        for d, n in LANES:
            bad = re.findall(r"(?i)\b(price target|fair value|undervalued|overvalued|consensus target)\b", _read(d, n + ".js"))
            self.assertEqual(bad, [], f"{n}.js valuation language: {bad}")

    def test_no_private_book(self):
        for d, n in LANES:
            js = re.sub(r"/\*.*?\*/", "", _read(d, n + ".js"), flags=re.S)   # comments may say "never the book"
            for k in ("book.json", "_local.json", "positions"):
                self.assertFalse(k in js, f"{n}.js references private holdings data ({k})")


class PromotedPatternsTest(unittest.TestCase):
    # 2026-11-21: dbars · ci · split · vlist · vpair moved from ig_tabs.js into the kit; lanes call IG.*, never a copy
    def test_kit_exports_patterns(self):
        js = _read(COCKPIT, "infographics.js")
        for n in ("dbars", "ci", "split", "vlist", "vpair"):
            self.assertIn(f"{n}: {n}", js, f"kit does not export {n}")
        css = _read(COCKPIT, "infographics.css")
        for c in (".ig-db{", ".ig-ci{", ".ig-sp{", ".ig-vl{", ".ig-pane.ig-held", ".ig-bt b.ig-bl{"):
            self.assertIn(c, css, f"kit css lacks {c}")

    def test_lanes_do_not_redefine_patterns(self):
        for d, n in LANES:
            js = _read(d, n + ".js")
            for f in ("dbars", "ci", "vlist", "vpair", "split"):
                self.assertIsNone(re.search(rf"function {f}\(", js), f"{n}.js redefines kit pattern {f}")
        self.assertNotRegex(_read(COCKPIT, "ig_tabs.css"), r"\.ig-t-(db|ci|st[a-z]|vl)", "ig_tabs.css still styles moved patterns")

    def test_nation_home_pass(self):
        js = _read(SIBLINGS["nation"], "ig_nation.js")
        self.assertIn("IG.pass('nation-home', '#main > .kpis + h2'", js)

    def test_bonds_home_pass(self):
        # 2026-11-21: the Bonds root page draws its own pictures (it drew none until the About guide was opened)
        js = _read(SIBLINGS["bonds"], "ig_bonds.js")
        self.assertIn("IG.pass('bonds-home', '#main > .kpis'", js)
        self.assertIn("matches('section.verdict')", js)

    def test_dbars_axis_fits_a_phone(self):
        # the two axis words shared one narrow grid cell on phones and overlapped
        css = _read(COCKPIT, "infographics.css")
        phone = css[css.index("@media (max-width:640px)"):]
        self.assertIn(".ig-dbax{display:flex", phone)


class KitCopiesTest(unittest.TestCase):
    def test_sibling_kit_copies_identical(self):
        for site, d in SIBLINGS.items():
            for f in ("infographics.js", "infographics.css"):
                self.assertEqual(_read(d, f), _read(COCKPIT, f), f"{site}/{f} drifted from the Cockpit kit")


class HooksTest(unittest.TestCase):
    def test_cockpit_index_loads_lanes_after_kit(self):
        html = _read(COCKPIT, "index.html")
        kit = html.index('src="infographics.js')
        for n in ("ig_company", "ig_macro", "ig_tabs"):
            self.assertEqual(len(re.findall(rf'src="{n}\.js\?v=\d+"', html)), 1)
            self.assertEqual(len(re.findall(rf'href="{n}\.css\?v=\d+"', html)), 1)
            self.assertLess(kit, html.index(f'src="{n}.js'))

    def test_sibling_index_loads_kit_then_pass(self):
        for (site, d), n in zip(SIBLINGS.items(), ("ig_bonds", "ig_nation")):
            html = _read(d, "index.html")
            self.assertEqual(len(re.findall(r'src="infographics\.js\?v=\d+"', html)), 1, site)
            self.assertEqual(len(re.findall(rf'src="{n}\.js\?v=\d+"', html)), 1, site)
            self.assertLess(html.index("tip_cards.js"), html.index('src="infographics.js'))
            self.assertLess(html.index('src="infographics.js'), html.index(f'src="{n}.js'))


if __name__ == "__main__":
    unittest.main()
