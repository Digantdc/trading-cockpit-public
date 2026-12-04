"""Static guards + render suite for the sector landscapes front end (web/company_landscape.js + .css) and its hooks.

No network, no browser: the JS parses; every name it defines is prefixed and no other module uses the prefix; colours
are theme tokens and reference lines are --cvc-orange; the sector is data, so no company, layer, sector or unit of any
built landscape appears in the code; the read bands match the builders; external links carry rel="noopener"; no
valuation language; and the company.js / index.html hooks are in place exactly once (other sessions edit those files).
Then runs tests/company_landscape_render.test.js under node on the built files (skipped without node or a build)."""
import glob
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


def _code(js):
    """The JS without its comments (a // inside a string or a regex, such as https://, is kept)."""
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return re.sub(r"(?m)(^|[;{}(),\s])//(?!/)[^\n]*$", r"\1", js)


def _acts_on(key):
    """Code that compares with, looks up or reads a name ('x' as a label in a sentence or a list is fine)."""
    k = re.escape(key)
    return rf"""[=!]==?\s*['"]{k}['"]|\w\)?\[['"]{k}['"]\]|(?:cells|facts)\)?\.{k}\b|case ['"]{k}['"]|includes\(['"]{k}['"]\)"""


class LandscapeJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("web", "company_landscape.js")
        cls.css = _read("web", "company_landscape.css")
        cls.code = _code(cls.js)
        cls.rules = re.sub(r"/\*.*?\*/", "", cls.css, flags=re.S)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_syntax(self):
        p = subprocess.run([NODE, "--check", os.path.join(WEB, "company_landscape.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_hooks_and_live_switch(self):
        for fn in ("function lscRender(", "function lscRedraw(", "function lscBoardRender(", "function lscBoardRedraw("):
            self.assertEqual(self.js.count(fn), 1, fn)
        self.assertEqual(len(re.findall(r"^const LSC_LIVE = (?:true|false);", self.js, re.M)), 1, "one switch the main session flips")
        self.assertIn("const lscLive = () => LSC_LIVE || LSC.dev;", self.js)
        self.assertIn("cv.dev", self.js)
        self.assertIn("window.CV_BOOT_HASH", self.js, "dev, sector and page survive company.js rewriting the address")
        self.assertIn("id: 'sectors', label: 'Sector landscapes', order: 55", self.js)

    def test_pages_in_the_briefs_order(self):
        ids = re.findall(r"^  \['([a-z]+)', '", self.js[self.js.index("const LSC_PAGES = ["):self.js.index("const LSC_PIDS")], re.M)
        self.assertEqual(ids, ["map", "money", "pays", "market", "compare", "value", "why", "debates", "dates", "report"])
        modes = re.findall(r"^  \['([a-z]+)', '([^']+)'", self.js[self.js.index("const LSC_MODES = ["):self.js.index("const LSC_PAGES")], re.M)
        self.assertEqual([m[1] for m in modes], ["Everything", "Competitors", "Money links", "Size", "Off high"])

    def test_read_bands_match_the_builders(self):
        self.assertIn("The price needs up to 35% more than is delivered", self.js)
        self.assertIn("The price needs more than 35% above what is delivered", self.js)
        self.assertRegex(_read("pipeline", "build_compute_econ.py"), r"FAIR_HI\s*=\s*0\.35")
        for word in ("Undemanding", "Fair", "Demanding"):
            self.assertRegex(self.js, rf"\n  {word}: \['chip-(?:green|grey|red)'")

    def test_kinds_match_the_builder(self):
        m = re.search(r"^KINDS = \(([^)]*)\)", _read("pipeline", "build_landscape.py"), re.M)
        kinds = re.findall(r'"([a-z]+)"', m.group(1))
        block = self.js[self.js.index("const LSC_KIND = {"):self.js.index("const LSC_MODES = [")]
        got = dict(re.findall(r"^  ([a-z]+): \{ w: '[a-z]+', n: '[a-z]+', m: ([01])", block, re.M))
        self.assertEqual(sorted(got), sorted(kinds))
        self.assertEqual({k for k, v in got.items() if v == "0"}, {"backstop", "investment"}, "guarantees and stakes are never contract money")

    def test_every_name_is_prefixed_and_unique(self):
        names = re.findall(r"^(?:async )?function ([A-Za-z_$][\w$]*)", self.code, re.M) + re.findall(r"^(?:const|let|var) ([A-Za-z_$][\w$]*)", self.code, re.M)
        self.assertGreater(len(names), 120)
        self.assertEqual([n for n in names if not re.match(r"(lsc|LSC)", n)], [])
        self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [], "defined twice")
        for path in glob.glob(os.path.join(WEB, "*.js")) + glob.glob(os.path.join(WEB, "*.css")):
            base = os.path.basename(path)
            if base.startswith("company_landscape."):
                continue
            with open(path, encoding="utf-8") as f:
                txt = f.read()
            clash = re.findall(r"(?:function|const|let|var) ((?:lsc|LSC_)[A-Z_]\w*|LSC\b)|(\.lsc-[a-z])", txt)
            self.assertEqual(clash, [], f"{base} uses the lsc prefix")

    def test_every_styled_class_is_prefixed(self):
        own = set(re.findall(r"\.([a-zA-Z][\w-]*)", re.sub(r"\{[^}]*\}", "{}", self.rules)))
        shared = {"cv-subnav", "cv-page", "muted", "open", "on", "me", "rv", "ct", "dim", "out", "in", "nil", "b", "k", "s", "e", "l", "hi", "up", "held", "est", "ref", "base", "alt", "md", "sm", "num", "txt",
                  "neg", "pos", "bear", "bull", "mid", "hs", "nd", "pk", "pn", "mine", "onein", "oneout", "ig-flow", "ig-st", "ig-v", "ig-op"}
        self.assertEqual(sorted(c for c in own if not c.startswith("lsc-") and c not in shared), [])
        for sel in re.findall(r"(?:^|\})\s*([^{}@]+)\{", self.rules):
            for one in sel.split(","):
                self.assertRegex(one, r"lsc-|\[data-cvsec=\"landscape\"\]|#cv-lsc|^\s*(?:from|to)\s*$|^\s*\d+%", f"a rule that could touch other pages: {one.strip()!r}")

    def test_colours_are_theme_tokens(self):
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", re.sub(r"#cv-lscp?\b", "", self.rules)), [], "hard-coded hex colour")
        self.assertEqual(re.findall(r"\brgba?\(|\bhsla?\(", self.rules), [], "hard-coded rgb()/hsl() colour")
        self.assertNotRegex(self.rules, r"(?<![-\w])(white|black|red|green|blue|grey|gray|orange)(?![-\w])", "named colour")
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{6}\b", self.code), [], "hard-coded colour in the JS")
        self.assertIn("--lsc-ref: var(--cvc-orange, var(--amber));", self.rules)
        for sel in (".lsc-rf", ".lsc-ln.ref", ".lsc-xh, .lsc-now"):
            body = re.search(re.escape(sel) + r" \{([^}]*)\}", self.rules)
            self.assertIsNotNone(body, sel)
            self.assertIn("--lsc-ref", body.group(1), f"{sel}: reference lines are --cvc-orange")
        self.assertNotRegex(self.rules, r"(?<![\w-])opacity:\s*(?:0?\.\d+)", "text is never dimmed with opacity")
        hues = re.findall(r"\.lsc-u(\d) \{ --lc: var\((--seg-[a-z]+)\); \}", self.rules)
        self.assertEqual([h[0] for h in hues], list("012345678"))
        self.assertEqual(len({h[1] for h in hues}), 9, "each layer hue is a different token")

    def test_the_sector_is_data(self):
        """No company, layer, sector or unit of any built landscape is written in the code or the styles."""
        files = sorted(f for f in glob.glob(os.path.join(WEB, "data", "landscape", "*.json")) if not f.endswith(".report.json"))
        if not files:
            self.skipTest("no landscape is built")
        text = self.code + self.rules
        builder = _read("pipeline", "build_landscape.py")       # words the contract itself defines ('live', 'mw' …) may be written in code
        contract = {w for name in ("FROMS", "FMTS", "KINDS", "LIVE_KEYS", "READ_KEYS")
                    for w in re.findall(r'"([a-z0-9_]+)"', re.search(rf"^{name} = \(([^)]*)\)", builder, re.M).group(1))}
        self.assertIn("off_high", contract)
        for path in files:
            with open(path, encoding="utf-8") as f:
                D = json.load(f)
            words = {D["id"], D["label"], D["title"]}
            for L in D["layers"]:                  # ('private' alone is also the plain word printed for an unlisted company)
                self.assertNotRegex(text, rf"""[=!]==?\s*['"]{re.escape(L['id'])}['"]|case ['"]{re.escape(L['id'])}['"]|\[['"]{re.escape(L['id'])}['"]\]|lay\.get\(['"]""", f"code decides something by layer id {L['id']}")
            words |= {L["label"] for L in D["layers"]} | {f"'{L['id']}'" for L in D["layers"] if L["id"] != "private"} 
            words |= {c["name"] for c in D["companies"]} | {f"'{c['id']}'" for c in D["companies"]} | {f"'{c['sym']}'" for c in D["companies"] if c.get("sym")}
            words |= {(D.get("reads") or {}).get("unit") or D["id"]}
            for key in {c["k"] for L in D["layers"] for c in L["cols"] if c["from"] == "fact"} - contract:     # used as code ('x', .x), not as a word
                self.assertNotRegex(self.code, _acts_on(key), f"code decides something by the sector's own column {key}")
            hit = sorted(w for w in words if w and re.search(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", text))
            self.assertEqual(hit, [], f"{os.path.basename(path)}: written into the code")
        self.assertNotRegex(text, r"(?i)neocloud|landlord|hyperscal|\bGPU|gigawatt|megawatt|\bDRAM\b|\bNAND\b|wafer")
        self.assertLessEqual(len(re.findall(r"(?<![\w/])MW\b", self.code)), 4, "MW belongs only to the contract's own mw field and format")

    def test_the_column_check_can_fail(self):
        for bad in ("c.cells['leased_mw']", "col.k === 'leased_mw'", "lscObj(c.facts).leased_mw", "case 'leased_mw':", "keys.includes('leased_mw')"):
            self.assertRegex(bad, _acts_on("leased_mw"), bad)
        for fine in ("value: ['round', 'last closed private round']", "tip: 'the last closed round'"):
            self.assertNotRegex(fine, _acts_on("round"), fine)

    def test_external_links_and_language(self):
        for a in re.findall(r"<a [^>]*target=\"_blank\"[^>]*>", self.js):
            self.assertIn('rel="noopener"', a)
        self.assertIn("""const lscSafeUrl = u => (/^https?:\\/\\/[^\\s<>"']+$/i.test""", self.js)
        self.assertIn(r"/^downloads\/[\w.-]+$/", self.js, "same-site downloads only")
        self.assertNotRegex(self.code, r"(?i)fair value|price target|target price|\bupside\b|\bconsensus\b|intrinsic value|undervalued|overvalued|\b(buy|sell) rating")
        self.assertNotRegex(self.code, r"\b(?:alert|confirm|prompt)\(", "no dialogs")
        self.assertNotRegex(self.code, r"\beval\(|new Function|document\.write|insertAdjacentHTML")
        self.assertNotIn("(?<=", self.js, "Safari before 16.4 has no regex lookbehind")
        self.assertNotIn("(?<!", self.js)

    def test_fetches_are_the_three_files(self):
        self.assertEqual(self.code.count("fetch("), 1, "one loader, so nothing is read by accident")
        self.assertEqual(sorted(re.findall(r"lscFetch\([`']([^`']+)[`']", self.code)),
                         ["landscape/${encodeURIComponent(sid)}.json", "landscape/${encodeURIComponent(sid)}.report.json", "landscapes.json"])
        body = self.code[self.code.index("function lscRender("):self.code.index("function lscTabDone(")]
        self.assertNotIn("lscLoadReport", body, "the report file is read on the board only")
        self.assertIn("lscAfterPaint(go)", body)

    def test_phone_and_motion_rules(self):
        phone = self.rules[self.rules.index("@media (max-width: 720px)"):]
        self.assertIn("min-height: 32px", phone, "tap targets")
        self.assertIn(".lsc-mapc .lsc-mr, .lsc-cmp { grid-template-columns: minmax(0, 1fr)", phone, "layers stack")
        self.assertIn("overflow-x: auto", self.rules, "wide tables scroll inside their own box")
        self.assertIn("prefers-reduced-motion", self.rules)

    def test_company_js_hooks_once(self):
        js = _read("web", "company.js")
        for s in ("['landscape', 'Landscape']", '<section class="cv-card" id="cv-lsc" hidden></section>', 'id="cv-lscp"', "${pane('landscape')}",
                  "try { lscRender(S); }", "lscRedraw()))"):
            self.assertEqual(js.count(s), 1, s)
        self.assertLess(js.index('id="cv-biz"'), js.index('id="cv-lsc"'), "the card sits under Business")
        self.assertLess(js.index('id="cv-lsc"'), js.index('id="cv-verdict"'))
        secs = re.search(r"const CV_SECS = (\[\[.*?\]\]);", js).group(1)
        self.assertLess(secs.index("'peers'"), secs.index("'landscape'"), "the tab comes after Peers")

    def test_index_tags_once_and_before_company_js(self):
        html = _read("web", "index.html")
        css, js = re.findall(r'href="company_landscape\.css\?v=\d+"', html), re.findall(r'<script defer src="company_landscape\.js\?v=\d+"></script>', html)
        self.assertEqual((len(css), len(js)), (1, 1))
        self.assertLess(html.index("company_landscape.js?v="), html.index('src="company.js?v='))

    @unittest.skipUnless(NODE, "node is not installed")
    def test_render_suite(self):
        if not os.path.exists(os.path.join(WEB, "data", "landscapes.json")) and not os.environ.get("LSC_CORE"):
            self.skipTest("no landscape is built (run pipeline/build_landscape.py)")
        p = subprocess.run([NODE, os.path.join(ROOT, "tests", "company_landscape_render.test.js")], capture_output=True, text=True, timeout=300)
        if p.returncode == 3:
            self.skipTest(p.stdout.strip())
        self.assertEqual(p.returncode, 0, (p.stderr or p.stdout)[-6000:])
        self.assertIn("company_landscape_render: PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
