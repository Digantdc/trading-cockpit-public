"""Sibling skins (Bonds & Credit, Nation Tracker): generator checks, the dark-twin transform and output
freshness. Reads local files only — no network, no server.

    python3 -m pytest -q tests/test_sibling_skins.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skins"))
import build_sibling_skins as bss  # noqa: E402


class TestSiblingSkins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.built, cls.failures = bss.build_all_siblings()

    def test_all_generator_checks_pass(self):
        self.assertEqual(self.failures, [])

    def test_both_sites_every_skin_two_modes(self):
        self.assertEqual(set(self.built), {"bonds", "nation"})
        for b in self.built.values():
            self.assertEqual([e["meta"]["id"] for e in b["skins"]] if "meta" in b["skins"][0] else len(b["skins"]),
                             [x["id"] for x in bss.bs.SKINS] if "meta" in b["skins"][0] else len(bss.bs.SKINS))
            for e in b["skins"]:
                self.assertEqual(set(e["modes"]), {"light", "dark"})

    def test_polarity_token_never_set(self):
        for b in self.built.values():
            for e in b["skins"]:
                for m in e["modes"].values():
                    self.assertNotIn("is-light", m["tokens"])
                    self.assertNotIn("is-light", m["cockpit"])

    def test_twin_selector(self):
        mode, twin = bss.twin_selector(':where(:root[data-skin="matrix"][data-theme="dark"]) .brand')
        self.assertEqual(mode, "dark")
        self.assertEqual(twin, ':where(:root[data-skin="matrix"]:not([data-theme="light"])) .brand')
        self.assertEqual(bss.twin_selector('.sk-tile[data-skin="x"][data-theme="dark"]'), (None, None))
        self.assertEqual(bss.twin_selector(':root[data-skin="x"] .a'), (None, None))
        self.assertEqual(bss.twin_selector(':root:has(.a)[data-theme="dark"] .b')[1], ':root:has(.a):not([data-theme="light"]) .b')
        self.assertEqual(bss.twin_selector(':root[data-skin="x"]:not([data-theme="light"]) .a'), (None, None))
        with self.assertRaises(ValueError):          # a theme form the transform does not know must not pass silently
            bss.twin_selector('html[data-theme="dark"] .b')

    def test_add_twins_keeps_rule_and_adds_media_copy(self):
        nodes, n = bss.add_twins(bss.css_parse(':root[data-skin="a"][data-theme="dark"], .x { color: red; }'))
        self.assertEqual(n, 1)
        out = bss.css_dump(nodes)
        self.assertIn(':root[data-skin="a"][data-theme="dark"], .x {', out)
        self.assertIn('@media (prefers-color-scheme: dark) {\n  :root[data-skin="a"]:not([data-theme="light"]) {', out)

    def test_parser_braces_strings_and_nesting(self):
        css = '@media (x) { a { b: c; } } @keyframes k { to { opacity: 0; } } /* c } */ d { content: "}{"; }'
        nodes = bss.css_parse(css)
        self.assertEqual([nd[0] for nd in nodes], ["block", "raw", "comment", "rule"])
        self.assertEqual(len(bss.css_parse(bss.css_dump(nodes))), 4)
        with self.assertRaises(ValueError):
            bss.css_parse("a { b: c; ")

    def test_every_dark_root_rule_in_the_output_has_its_twin(self):
        for site, b in self.built.items():
            css, stats = bss.site_css(site, b)
            rules = list(bss.walk_rules(bss.css_parse(css)))
            dark = [r for r in rules if any(bss.twin_selector(s)[0] == "dark" for s in bss.split_selectors(r[1]))]
            twins = [r for r in rules if ':not([data-theme="light"])' in r[1]]
            self.assertEqual(len(dark), len(twins), site)
            self.assertEqual(len(dark), stats["twins"], site)

    def test_written_outputs_are_current(self):
        self.assertEqual(bss.staleness(self.built), [], "run: python3 skins/build_sibling_skins.py build")


if __name__ == "__main__":
    unittest.main()
