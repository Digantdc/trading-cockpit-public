"""Tip cards (web/tip_cards.js + .css): the hover-brief cards shared by all three sites.
Reads local files only — no network, no server.

    python3 -m pytest -q tests/test_tip_cards.py
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # sp500-dashboard
SITES = {
    # site web dir: (expected data-host, expected data-briefs or None)
    ROOT / "web": (None, None),
    ROOT.parent / "bonds-dashboard" / "web": ("#tip", ".verdict > h1, section.about p, section.about li, section.about dl"),
    ROOT.parent / "sg-nation-tracker" / "web": ("own", ".verdict > p, .sub, .card > .note, .src > div:not(:last-child)"),
}
SOURCE = ROOT / "web"


class TestTipCards(unittest.TestCase):
    def test_sibling_copies_match_the_source(self):
        """The Cockpit's copy is the source; a sibling copy edited in place would drift silently."""
        for web in SITES:
            if web == SOURCE or not web.exists():
                continue
            for name in ("tip_cards.js", "tip_cards.css"):
                self.assertEqual((web / name).read_bytes(), (SOURCE / name).read_bytes(),
                                 f"{web.parent.name}/web/{name} differs from sp500-dashboard/web/{name} — copy it over")

    def test_every_site_loads_both_files_with_its_host(self):
        for web, (host, briefs) in SITES.items():
            if not web.exists():
                continue
            html = (web / "index.html").read_text(encoding="utf8")
            self.assertRegex(html, r'<link rel="stylesheet" href="tip_cards\.css\?v=\d+">', web)
            tag = re.search(r'<script (?:defer )?src="tip_cards\.js\?v=\d+"(.*?)></script>', html)   # attrs may hold '>'
            self.assertIsNotNone(tag, f"{web}: no tip_cards.js script tag")
            attrs = tag.group(1)
            if host is None:
                self.assertNotIn("data-host", attrs)
            else:
                self.assertIn(f'data-host="{host}"', attrs)
            if briefs:
                self.assertIn(f'data-briefs="{briefs}"', attrs)
            # after the app's own script, so its tooltip owner exists when the card hooks in
            app = html.find('src="app.js')
            self.assertGreater(html.find('src="tip_cards.js'), app, f"{web}: tip_cards.js must load after app.js")

    def test_hand_cards_have_unique_fingerprints(self):
        js = (SOURCE / "tip_cards.js").read_text(encoding="utf8")
        fps = re.findall(r"\{ fp: '([^']+)'", js)
        self.assertGreater(len(fps), 20)
        self.assertEqual(len(fps), len(set(fps)), "two hand cards share an fp — the second can never match")
        for a in fps:                                    # an fp that is a prefix of another shadows it if listed first
            for b in fps:
                if a != b and b.startswith(a):
                    self.assertLess(fps.index(b), fps.index(a), f"'{a}' would shadow '{b}' — list the longer one first")

    def test_css_uses_only_aliased_or_shared_tokens(self):
        """Bonds and Nation have no --border/--bull/--bear/--grey-chip-bg/--accent-soft: those must go
        through the --tc-* aliases (which fall back to the siblings' names), never be used bare."""
        css = (SOURCE / "tip_cards.css").read_text(encoding="utf8")
        alias_block = css[css.index(":is(#tipbox, #tip, #tc-box, .tcb-grid, .tcb-sub) {"):css.index("}", css.index(":is(#tipbox, #tip, #tc-box, .tcb-grid, .tcb-sub) {"))]
        rest = css.replace(alias_block, "")
        for tok in ("--border", "--bull", "--bear", "--grey-chip-bg", "--accent-soft"):
            self.assertNotIn(f"var({tok}", rest, f"{tok} used outside the alias block")


if __name__ == "__main__":
    unittest.main()
