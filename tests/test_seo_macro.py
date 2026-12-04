"""Tests for pipeline/seo_macro.py — the Macro tab's faces as crawlable pages.

Offline (reads the local web/data files only). Structural invariants and helper arithmetic, never today's numbers, so the
suite does not go stale with the nightly. Run: python3 -m pytest -q tests/test_seo_macro.py
"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import seo_macro as M  # noqa: E402

DATA = ROOT / "web" / "data"
NEEDS_DATA = unittest.skipUnless((DATA / "macro_insights.json").exists() and (DATA / "fx.json").exists(),
                                 "web/data feeds are not present")

# the contract with the app: public path -> the Macro route the page stands for
ROUTES = {
    "/macro/": "#macro/gauges",
    "/macro/gauges/": "#macro/gauges", "/macro/gauges/board/": "#macro/gauges/board", "/macro/gauges/evidence/": "#macro/gauges/evidence",
    "/macro/fx/": "#macro/fx", "/macro/fx/board/": "#macro/fx/board", "/macro/fx/pairs/": "#macro/fx/pairs",
    "/macro/fx/evidence/": "#macro/fx/evidence",
    "/macro/commodities/": "#macro/commodities", "/macro/commodities/board/": "#macro/commodities/board",
    "/macro/commodities/stocks/": "#macro/commodities/stocks", "/macro/commodities/evidence/": "#macro/commodities/evidence",
    "/macro/crypto/": "#macro/crypto", "/macro/crypto/board/": "#macro/crypto/board", "/macro/crypto/stocks/": "#macro/crypto/stocks",
    "/macro/crypto/evidence/": "#macro/crypto/evidence",
    "/macro/bonds/": "#macro/bonds",
}


@NEEDS_DATA
class TestPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pg = M.pages({"MSTR", "COIN", "JPM"})

    def test_every_page_is_built_and_within_budget(self):
        self.assertEqual(set(self.pg), set(ROUTES))
        self.assertLessEqual(len(self.pg), 20)

    def test_route_meta_equals_primary_button(self):
        for path, route in ROUTES.items():
            doc = self.pg[path]
            self.assertIn('<meta name="app-route" content="%s">' % route, doc, path)
            self.assertIn('<a class="btn pri" href="/%s">' % route, doc, path)

    def test_built_in_checks_pass(self):
        self.assertEqual(M.check(self.pg), [])

    def test_titles_unique_and_short_descriptions_have_numbers(self):
        titles = [re.search(r"<title>(.*?)</title>", d).group(1) for d in self.pg.values()]
        self.assertEqual(len(set(titles)), len(titles))
        self.assertTrue(all(len(t) <= 65 for t in titles))
        for path, doc in self.pg.items():
            desc = re.search(r'<meta name="description" content="(.*?)">', doc).group(1)
            self.assertLessEqual(len(desc.replace("&amp;", "&")), 160, path)
            self.assertRegex(desc, r"\d", path)

    def test_stock_links_only_for_known_symbols(self):
        crypto = self.pg["/macro/crypto/stocks/"]
        self.assertIn('href="/stock/mstr/"', crypto)
        self.assertIn('href="/stock/coin/"', crypto)
        self.assertNotIn('href="/stock/mara/"', crypto)               # not in the set passed above
        none = M.pages(set())
        self.assertNotIn('href="/stock/', none["/macro/crypto/stocks/"])

    def test_no_bare_ampersands_or_internal_paths(self):
        for path, doc in self.pg.items():
            body = re.sub(r'<script type="application/ld\+json">.*?</script>', "", doc, flags=re.S)
            self.assertIsNone(re.search(r"&(?!(?:amp|lt|gt|quot|#\d+|#x[0-9a-fA-F]+);)", body), path)
            main = re.sub(r"<[^>]+>", " ", doc.split("<main")[1].split("</main>")[0])
            self.assertIsNone(re.search(r"\b(web|data)/[\w.]+\.(json|parquet)|\.parquet|/Users", main), path)


class TestPublicFeed(unittest.TestCase):
    def test_public_drops_private_objects_and_applies_to(self):
        doc = {"faces": {"x": {"tables": [{"id": "a", "private": True}, {"id": "b", "rows": [{"v": 1, "private": True}, {"v": 2}]}],
                               "recs": [{"text": "t", "applies_to": ["WL_01"], "private": False}]}}}
        out = M._public(doc)
        self.assertEqual([t["id"] for t in out["faces"]["x"]["tables"]], ["b"])
        self.assertEqual(out["faces"]["x"]["tables"][0]["rows"], [{"v": 2}])
        self.assertNotIn("applies_to", out["faces"]["x"]["recs"][0])


class TestHelpers(unittest.TestCase):
    def test_percentile_ordinals_follow_the_feed_prose(self):
        self.assertEqual(M.ordn(98.5), "98th")          # the feed rounds half-even; the app's JS rounds half-up
        self.assertEqual(M.ordn(55.9), "56th")
        self.assertEqual(M.ordn(99.7), ">99th")
        self.assertEqual(M.ordn(0.2), "<1st")

    def test_evidence_units_follow_the_metric(self):
        self.assertEqual(M.ev_val({"metric": "rate_diff"}, 0.088), "+8.8 pp")
        self.assertEqual(M.ev_val({"metric": "mean_diff"}, 0.0119), "+1.19%")
        self.assertEqual(M.ev_val({"metric": "beta"}, -0.0119), "-0.012")
        self.assertEqual(M.ev_val({"metric": "mean_diff", "target": "share minus 68.27%"}, 0.0513), "+5.1 pp")
        self.assertEqual(M.ev_range({"metric": "rate_diff", "ci": [0.014, 0.1712]}), "+1.4 pp to +17.1 pp")

    def test_halves_agree_only_when_both_share_the_sign(self):
        self.assertEqual(M.ev_halves({"diff": 0.1, "split_half": [0.2, 0.05]}), "agree")
        self.assertEqual(M.ev_halves({"diff": 0.1, "split_half": [0.2, -0.05]}), "disagree")
        self.assertIsNone(M.ev_halves({"diff": 0.1, "split_half": [None, 0.1]}))

    def test_currency_inversion_and_board_average_leave_the_pegs_out(self):
        self.assertAlmostEqual(M._inv(2.83), -2.752, places=2)           # USD/CAD +2.83% is CAD -2.75% against the dollar
        codes = ["AAA", "BBB", "HKD", "DKK", "CNH"]
        m = {"AAA": {"BBB": {"chg": {"1M": 2.0}}, "HKD": {"chg": {"1M": 50.0}}, "DKK": {"chg": {"1M": 50.0}}, "CNH": {"chg": {"1M": 50.0}}}}
        out = M._vs_board(m, codes, "1M")
        self.assertEqual(out["AAA"], {"avg": 2.0, "up": 1, "n": 1})

    def test_text_sanitiser_drops_owner_and_advice_sentences(self):
        txt = "The dollar rose 1.0%. For your equities: keep your stop. S$ buys 6% more rupees. Hedging costs you that much a year."
        out = M.keep_sentences(txt)
        self.assertIn("The dollar rose 1.0%.", out)
        self.assertNotIn("your", out)
        self.assertNotIn("buys", out)
        self.assertNotIn("costs you", out)
        self.assertEqual(M.clean_text("a -> b >= 5"), "a → b ≥ 5")

    def test_title_and_description_fit_rules(self):
        self.assertEqual(M.fit_title("Short"), "Short | Trading Cockpit")
        self.assertLessEqual(len(M.fit_title("X" * 80)), 65)
        self.assertLessEqual(len(M.fit_desc("word " * 60)), 160)
        self.assertEqual(M.fit_desc("A 1 sentence.", ("long " * 50, "ok 2.")), "A 1 sentence. ok 2.")

    def test_rule_names(self):
        self.assertEqual(M.rule_head({"rule": "Range-cone calibration (INR): the band contains the move"}), "Range-cone calibration (INR)")
        long_rule = ("3 or more of the six flags on at the US close → TVC:SPX closes at least 5% below that day's close within the next 21 sessions; "
                     "compared with a day in the same trailing volatility tercile of the target.")
        self.assertEqual(M.rule_head({"rule": long_rule}), "3 or more of the six flags on at the US close")
        self.assertEqual(M.rule_head({"rule": "Short rule → outcome."}), "Short rule → outcome")
        self.assertEqual(M.amp("S&P 500 &amp; more"), "S&amp;P 500 &amp; more")


@NEEDS_DATA
class TestDegradation(unittest.TestCase):
    def test_missing_feeds_skip_pages_and_leave_no_dead_links(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "fx.json").write_text((DATA / "fx.json").read_text(encoding="utf-8"), encoding="utf-8")
        old, M.WEB = M.WEB, tmp
        try:
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                out = M.pages(None)
        finally:
            M.WEB = old
        self.assertEqual(set(out), {"/macro/fx/board/", "/macro/fx/pairs/"})
        for doc in out.values():
            for href in re.findall(r'href="(/macro/[^"]*)"', doc):
                self.assertIn(href, out)

    def test_a_page_with_a_missing_value_is_left_out_rather_than_published_with_none(self):
        self.assertIsNotNone(M._BAD_TEXT.search("price None today"))
        self.assertIsNone(M._BAD_TEXT.search("none of them; Nonexistent"))


if __name__ == "__main__":
    unittest.main()
