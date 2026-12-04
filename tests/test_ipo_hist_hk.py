"""pipeline/ipo_hist_hk.py — HKEX New Listing Reports, on the real workbooks (no network).

Fixtures (tests/fixtures/ipo_history/, fetched 2026-10-16 from HKEXnews, unmodified):
  hk_main_2021.xlsx    Main Board NLR2021_Eng.xlsx — 97 deals, (a) HK offer / (b) international lines
  hk_gem_2024.xlsx     GEM e_newlistings2024.xlsx — 3 listings with Hang Seng industry
  hk_gem_undated.xls   GEM e_newlistings.xls — OOXML despite the name, "Year : 2022", "Nil"
  hk_index_links.html  the report links of the New Listing Information page
REAL FUNCTIONS UNDER TEST: parse_main (two-line deals, funds (a)+(b) and the repeated-total rule,
sponsors -> lead_managers, name markers, introductions skipped), parse_gem, split_name, split_sponsors,
report_links (year from each file name, the undated GEM file), fetch() with a fake Http.
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402
import ipo_hist_hk as hk  # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo_history"
MAIN21 = (FIX / "hk_main_2021.xlsx").read_bytes()
GEM24 = (FIX / "hk_gem_2024.xlsx").read_bytes()
GEMU = (FIX / "hk_gem_undated.xls").read_bytes()
LINKS = (FIX / "hk_index_links.html").read_text("utf-8")


class TestMain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info = {}
        cls.rows = {r["id"]: r for r in hk.parse_main(MAIN21, cls.info)}

    def test_counts(self):
        self.assertEqual(len(self.rows), 95)                       # 97 deals, 2 by introduction
        self.assertEqual(self.info["introductions"], 2)
        for r in self.rows.values():
            self.assertEqual(hc.validate_row(r), [], r["id"])
            self.assertTrue(r["list_date"].startswith("2021"))

    def test_two_line_funds_are_summed(self):
        r = self.rows["hk:01855"]
        self.assertEqual(r["deal_size_lc"], 41_252_000 + 96_248_000)
        self.assertEqual(r["issue_price"], 2.0)
        self.assertEqual(r["ticker"], "1855")
        self.assertEqual(r["tv_symbol"], "HKEX:1855")
        self.assertEqual(r["board"], "main")
        self.assertEqual(r["currency"], "HKD")

    def test_a_total_repeated_on_both_lines_counts_once(self):
        r = self.rows["hk:09600"]                                  # Newlink: 100M shares x HK$4.36
        self.assertEqual(r["deal_size_lc"], 436_000_000)
        self.assertEqual(r["list_date"], "2021-01-06")

    def test_markers_and_sponsors(self):
        k = next(r for r in self.rows.values() if r["name"] == "Kuaishou Technology")
        self.assertEqual(k["_hk_flags"], ["W"])
        self.assertEqual(len(k["lead_managers"]), 3)
        self.assertIn("Morgan Stanley Asia Limited", k["lead_managers"])
        b = next(r for r in self.rows.values() if r["name"].startswith("Suzhou Basecare"))
        self.assertEqual(set(b["_hk_flags"]), {"B", "H"})
        self.assertEqual(b["sector"], "Health Care")

    def test_split_helpers(self):
        self.assertEqual(hk.split_name("Shanghai Biren Technology Co., Ltd.- H shares"),
                         ("Shanghai Biren Technology Co., Ltd.", {"H"}))
        self.assertEqual(hk.split_name("XPeng Inc. - W  "), ("XPeng Inc.", {"W"}))
        self.assertEqual(hk.split_name("Trip.com Group Limited - S")[1], {"S"})
        self.assertEqual(hk.split_sponsors("China International Capital Corporation\nHong Kong Securities Limited / "
                                           "\nPing An of China Capital \n(Hong Kong) Company Limited / \nBOCI Asia "
                                           "Limited\n"),
                         ["China International Capital Corporation Hong Kong Securities Limited",
                          "Ping An of China Capital (Hong Kong) Company Limited", "BOCI Asia Limited"])
        self.assertEqual(hk.split_sponsors("Goldman Sachs (Asia) L.L.C.\nMorgan Stanley Asia Limited"),
                         ["Goldman Sachs (Asia) L.L.C.", "Morgan Stanley Asia Limited"])
        self.assertEqual(hk.split_sponsors(None), [])


class TestGem(unittest.TestCase):
    def test_gem_2024(self):
        rows = hk.parse_gem(GEM24)
        self.assertEqual(len(rows), 3)
        r = rows[0]
        self.assertEqual((r["id"], r["board"], r["list_date"], r["issue_price"], r["deal_size_lc"]),
                         ("hk:08529", "gem", "2024-06-03", 0.5, 68_750_000))
        self.assertEqual(r["industry"], "Information Technology - Semiconductors")
        self.assertEqual(r["sector"], "Information Technology")
        for x in rows:
            self.assertEqual(hc.validate_row(x), [], x["id"])

    def test_undated_file_reads_as_2022_with_no_rows(self):
        self.assertEqual(hk.parse_gem(GEMU), [])
        self.assertEqual(hk._year_of(hk._workbook_rows(GEMU)), 2022)

    def test_not_a_workbook_raises(self):
        with self.assertRaises(Exception):
            hk.parse_main(b"<html>not xlsx</html>")


class TestLinks(unittest.TestCase):
    def test_report_links(self):
        l = hk.report_links(LINKS)
        self.assertTrue(l["main"][2021].endswith("/Main/NLR2021_Eng.xlsx"))
        self.assertTrue(l["main"][2026].endswith("/Main/NLR2026_Eng.xlsx"))
        self.assertTrue(l["gem"][2024].endswith("/GEM/e_newlistings2024.xlsx"))
        self.assertTrue(l["gem"][2021].endswith("/GEM/e_newlistings21.xls"))
        self.assertTrue(l["gem"]["undated"].endswith("/GEM/e_newlistings.xls"))
        self.assertTrue(l["gem"][1999].endswith("e_newlistings99.xls"))
        self.assertNotIn(2022, l["gem"])


class _Http:
    def __init__(self, files):
        self.files, self.calls = files, []

    def get(self, url, headers=None, params=None, encoding=None, **kw):
        self.calls.append(url)
        for k, v in self.files.items():
            if url.endswith(k):
                data = v if isinstance(v, bytes) else v.encode("utf-8")
                return ic.Resp(200, data, url, {})
        return ic.Resp(404, b"", url)


class TestFetch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._old = hc.HIST_DIR
        hc.set_dirs(self.tmp)

    def tearDown(self):
        hc.set_dirs(self._old)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fetch_reads_the_linked_reports_and_skips_failures(self):
        http = _Http({"Main-Board?sc_lang=en": LINKS, "NLR2021_Eng.xlsx": MAIN21, "e_newlistings.xls": GEMU,
                      "e_newlistings21.xls": GEMU})
        rows = hk.fetch("2021-01-01", "2022-12-31", 20, http=http)
        self.assertEqual(len(rows), 95)
        self.assertTrue(any("main 2022" in e for e in hk.LAST_INFO["errors"]))   # 404 -> skipped, logged
        self.assertEqual(hk.LAST_INFO["files"]["gem_undated_year"], 2022)
        n = len(http.calls)
        hk.fetch("2021-01-01", "2022-12-31", 20, http=http)
        self.assertNotIn(True, [u.endswith("NLR2021_Eng.xlsx") for u in http.calls[n:]])   # archived forever

    def test_nothing_parsed_raises(self):
        with self.assertRaises(ic.IpoFetchError):
            hk.fetch("2021-01-01", "2021-12-31", 10, http=_Http({}))


if __name__ == "__main__":
    unittest.main()
