"""pipeline/ipo_hist_jp.py — JPX new-listing history, on trimmed copies of the real pages (no network).

Fixtures (tests/fixtures/ipo_history/, trimmed from the pages fetched 2026-10-16):
  jp_en_2025.html / jp_ja_2025.html   two-row layout, 5 listings incl. the technical listing 464A
                                      (EN "**", JA "*") and the back-number <select>
  jp_en_2022.html                     one-row layout (no prices): 7 listings incl. technical 5133
  jp_ja_2022.html                     the same listings in the Japanese two-row layout, with prices
REAL FUNCTIONS UNDER TEST: year_options, parse_two_row, parse_one_row, clean_ja_name, board_of,
merge_year (English names + Japanese prices joined by code, technical and no-offering listings
skipped), fetch() with a fake Http serving the fixtures (index select -> year pages, window filter).
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402
import ipo_hist_jp as jp  # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo_history"
EN25 = (FIX / "jp_en_2025.html").read_text("utf-8")
JA25 = (FIX / "jp_ja_2025.html").read_text("utf-8")
EN22 = (FIX / "jp_en_2022.html").read_text("utf-8")
JA22 = (FIX / "jp_ja_2022.html").read_text("utf-8")
TODAY = "2026-10-16"


class TestPage(unittest.TestCase):
    def test_year_options_from_the_back_number_select(self):
        y = jp.year_options(EN25)
        self.assertEqual(sorted(y), [2022, 2023, 2024, 2025, 2026])
        self.assertTrue(y[2025].endswith("/english/listing/stocks/new/00-archives-01.html"))
        self.assertTrue(y[2026].endswith("/english/listing/stocks/new/index.html"))
        self.assertTrue(jp.year_options(JA25)[2022].endswith("/listing/stocks/new/00-archives-04.html"))

    def test_layout_detection(self):
        self.assertTrue(jp.is_two_row(EN25))
        self.assertTrue(jp.is_two_row(JA22))
        self.assertFalse(jp.is_two_row(EN22))
        one = jp.parse_one_row(EN22)
        self.assertEqual(len(one), 7)
        r = one[0]
        self.assertEqual((r["code"], r["list_date"], r["approved"], r["segment"]),
                         ("9342", "2022-12-29", "2022-11-25", "Growth"))
        self.assertEqual(sum(1 for x in one if x["technical"]), 1)

    def test_clean_japanese_name(self):
        self.assertEqual(jp.clean_ja_name("（株）スマサポ 代表者インタビュー"), ("（株）スマサポ", False))
        self.assertEqual(jp.clean_ja_name("（株）ＱＰＳホールディングス *"), ("（株）ＱＰＳホールディングス", True))
        self.assertEqual(jp.clean_ja_name("（株）SBI新生銀行（※） 代表者インタビュー")[0], "（株）SBI新生銀行")

    def test_boards_old_and_new_segments(self):
        for seg, want in (("Growth", "growth"), ("Prime", "prime"), ("Standard", "standard"), ("Mothers", "mothers"),
                          ("JASDAQ Standard", "jasdaq standard"), ("1st Section", "first section"),
                          ("2nd Section", "second section"), ("TOKYO PRO Market", "pro market"),
                          ("グロース", "growth"), ("プライム", "prime"), ("マザーズ（外国株）", "mothers"),
                          ("JQスタンダード", "jasdaq standard"), ("第一部", "first section"), ("", None)):
            with self.subTest(seg):
                self.assertEqual(jp.board_of(seg), want)


class TestMerge(unittest.TestCase):
    def test_2025_english_and_japanese_two_row(self):
        info = {}
        rows = {r["id"]: r for r in jp.merge_year(EN25, JA25, TODAY, info)}
        self.assertEqual(len(rows), 4)
        self.assertNotIn("jp:464A", rows)                       # technical listing
        self.assertEqual(info["technical"], 1)
        r = rows["jp:480A"]
        self.assertEqual(r["name"], "（株）リブ・コンサルティング")
        self.assertEqual(r["name_en"], "LiB Consulting Co.,Ltd.")
        self.assertEqual(r["board"], "growth")
        self.assertEqual(r["list_date"], "2025-12-25")
        self.assertEqual(r["tv_symbol"], "TSE:480A")
        self.assertEqual(r["currency"], "JPY")
        self.assertGreater(r["issue_price"], 0)
        self.assertGreater(r["deal_size_lc"], 0)
        for x in rows.values():
            self.assertEqual(hc.validate_row(x), [], x["id"])

    def test_2022_english_names_join_japanese_prices(self):
        info = {}
        rows = {r["id"]: r for r in jp.merge_year(EN22, JA22, TODAY, info)}
        self.assertNotIn("jp:5133", rows)                       # EN "**" technical
        self.assertNotIn("jp:5461", rows)                       # Chubu Steel Plate: no offering (transfer)
        self.assertEqual(info.get("no_offering"), 1)
        r = rows["jp:9342"]
        self.assertEqual((r["name"], r["name_en"]), ("（株）スマサポ", "Sumasapo Inc."))
        self.assertEqual(r["issue_price"], 800.0)
        self.assertEqual(r["deal_size_lc"], 800.0 * (150 + 140) * 1000)   # public + secondary, OA excluded
        self.assertEqual(rows["jp:7115"]["board"], "standard")

    def test_english_only_year_keeps_rows_without_prices(self):
        rows = jp.merge_year(EN22, None, TODAY, {})
        self.assertEqual(len(rows), 6)                          # 7 minus the technical one; nothing to judge
        self.assertTrue(all(r["issue_price"] is None for r in rows))
        self.assertEqual(rows[0]["name"], rows[0]["name"].strip())


class _Http:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url, headers=None, params=None, encoding=None, **kw):
        self.calls.append(url)
        for k, v in self.pages.items():
            if url.endswith(k):
                return ic.Resp(200, v.encode("utf-8"), url, {"Content-Type": "text/html; charset=utf-8"})
        return ic.Resp(404, b"", url)


class TestFetch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._old = hc.HIST_DIR
        hc.set_dirs(self.tmp)

    def tearDown(self):
        hc.set_dirs(self._old)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fetch_walks_the_select_and_filters_the_window(self):
        pages = {"/english/listing/stocks/new/index.html": EN25, "/listing/stocks/new/index.html": JA25,
                 "/english/listing/stocks/new/00-archives-01.html": EN25,
                 "/listing/stocks/new/00-archives-01.html": JA25,
                 "/english/listing/stocks/new/00-archives-04.html": EN22,
                 "/listing/stocks/new/00-archives-04.html": JA22}
        http = _Http(pages)
        rows = jp.fetch("2022-01-01", "2025-12-31", 30, http=http)
        ids = {r["id"] for r in rows}
        self.assertIn("jp:9342", ids)
        self.assertIn("jp:480A", ids)
        self.assertEqual(jp.LAST_INFO["years"][2025]["rows"], 4)
        self.assertEqual(jp.LAST_INFO["years"][2022]["rows"], 5)
        self.assertEqual(jp.LAST_INFO["years"][2023], "no page")  # 404s: skipped, never fatal
        n = len(http.calls)
        jp.fetch("2022-01-01", "2025-12-31", 30, http=http)
        again = http.calls[n:]
        # the pages that answered are served from the raw archive; only the 404 years are asked again
        self.assertTrue(again)
        self.assertTrue(all("00-archives-02" in u or "00-archives-03" in u for u in again), again)

    def test_nothing_parsed_raises(self):
        with self.assertRaises(ic.IpoFetchError):
            jp.fetch("2022-01-01", "2022-12-31", 10, http=_Http({}))


if __name__ == "__main__":
    unittest.main()
