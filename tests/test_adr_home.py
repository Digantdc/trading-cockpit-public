"""Which home listing is the same company as a US line (pipeline/adr_home.py + adr_home.json).

Pins the wrong-company matches found on 2026-11-30 (market value or one shared word was enough):
    python3 -m pytest -q tests/test_adr_home.py
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import adr_home as A  # noqa: E402


def row(name, mcap, region):
    return {"name": name, "mcap": mcap, "region": region}


class ReviewedList(unittest.TestCase):
    def test_each_home_is_used_once_and_never_by_a_us_line(self):
        p = A.load()
        self.assertGreater(len(p), 250)
        self.assertEqual(len(set(p.values())), len(p))
        for us, home in p.items():
            self.assertNotIn(".", us.replace(".U", ""))
            self.assertIn(".", home, (us, home))

    def test_known_pairs(self):
        p = A.load()
        for us, home in {"TSM": "2330.TW", "KB": "105560.KS", "NOK": "NOKIA.HE", "KEP": "015760.KS", "NTES": "9999.HK",
                         "IMOS": "8150.TW", "EQX": "EQX.TO", "CNQ": "CNQ.TO", "DB": "DBK.DE", "GDS": "9698.HK"}.items():
            self.assertEqual(p.get(us), home)


class NameRule(unittest.TestCase):
    def test_different_companies_never_match(self):
        for a, b in (("Equinox Gold Corp.", "Keyera Corp."), ("ChipMOS Technologies, Inc.", "Foxtron Vehicle Technologies"),
                     ("Netease Inc Sponsored ADR", "NONGFU SPRING"), ("Korea Electric Power Corporation", "KOREA ZINC"),
                     ("Canadian Natural Resources Limited", "Canadian Imperial Bank of Commerce"),
                     ("Deutsche Bank Aktiengesellschaft", "Deutsche Boerse AG"),
                     ("Charter Communications, Inc.", "Zoom Communications, Inc."),
                     ("Beijing BDStar Navigation Co.", "Biocytogen Pharmaceuticals (Beijing) Co."),
                     ("China Everbright Water Limited", "China Sunsine Chemical Holdings Ltd."),
                     ("Heiwa Real Estate Co., Ltd.", "Heiwa Real Estate REIT Inc."),
                     ("Barrick Mining Corporation", "Wheaton Precious Metals Corp"),
                     ("Alamos Gold Inc.", "Equinox Gold Corp."), ("B2Gold Corp.", "Triple Flag Precious Metals Corp.")):
            self.assertFalse(A.same_company(a, b), (a, b))

    def test_same_company_under_different_names(self):
        for a, b in (("HDFC Bank Limited Sponsored ADR", "HDFC Bank Limited"), ("Infosys Limited Sponsored ADR", "Infosys Limited"),
                     ("JAPAN AIRLINES CO LTD", "Japan Airlines Co., Ltd. Bond-Type Cumulative Pfd Registered Shs Series 1"),
                     ("Swiss Life Holding AG TEMP", "Swiss Life Holding AG"),
                     ("Canadian Natural Resources Limited", "Canadian Natural Resources Ltd")):
            self.assertTrue(A.same_company(a, b), (a, b))


class Matching(unittest.TestCase):
    def test_market_value_alone_never_matches(self):
        rows = {"EQX": row("Equinox Gold Corp.", 100, "United States"), "KEY.TO": row("Keyera Corp.", 100, "Canada")}
        self.assertEqual(A.pairs({"EQX": "Canada"}, rows), {})       # its reviewed home is not carried here: no guess

    def test_a_reviewed_pair_survives_price_drift_but_not_a_unit_error(self):
        rows = {"GDS": row("GDS Holdings", 100, "United States"), "9698.HK": row("GDS Holdings Ltd.", 111, "Hong Kong")}
        self.assertEqual(A.pairs({"GDS": "Hong Kong"}, rows), {"GDS": "9698.HK"})
        rows["9698.HK"]["mcap"] = 780                               # HKD read as USD
        notes = []
        self.assertEqual(A.pairs({"GDS": "Hong Kong"}, rows, report=notes), {})
        self.assertIn("GDS->9698.HK", notes[0])

    def test_an_unreviewed_name_match_is_used_and_reported(self):
        rows = {"ZZZQ": row("Zedquark Robotics Inc.", 100, "United States"),
                "ZQ.L": row("Zedquark Robotics PLC", 102, "United Kingdom"),
                "AB.L": row("Abacus Holdings PLC", 100, "United Kingdom")}
        notes = []
        self.assertEqual(A.pairs({"ZZZQ": "United Kingdom"}, rows, report=notes), {"ZZZQ": "ZQ.L"})
        self.assertIn("not reviewed", notes[0])


class BuildersUseIt(unittest.TestCase):
    def test_every_builder_that_pairs_listings_imports_adr_home(self):
        for f in ("build_backlog.py", "build_dossier.py", "seo_pages.py"):
            self.assertIn("import adr_home", (ROOT / "pipeline" / f).read_text(encoding="utf-8"), f)

    def test_the_list_says_how_to_add_a_pair(self):
        self.assertIn("after reading both names", json.loads(A.MAP.read_text(encoding="utf-8"))["note"])


if __name__ == "__main__":
    unittest.main()
