"""Locks down pipeline/ipo_src_hk.py — the Hong Kong IPO lane (AAStocks IPO Plus + HKEXnews).

REAL FUNCTIONS UNDER TEST: parse_upcoming, parse_greymarket, parse_listed, parse_hkexnews,
parse_allotment_widget, hkexnews_updated, merge_rows, fetch (fake Http), code5/ticker_of/row_id/board_of,
doc_date, sector_of, _entry_fee, _status_by_dates, _age_days. No network: fixtures under tests/fixtures/ipo/hk_* are the
live pages fetched 2026-10-13 08:42 HKT, trimmed to the IPO tables; *_fixed.html are the same two AAStocks
tables fetched again at 14:59 HKT, after the offer price was fixed at 35.3; *_post.html and
hk_allot_widget_sample.json are SYNTHETIC (labelled in the files) and exist to prove that the
grey-market PRICE columns and unknown widget keys are handled without being stored.

Hand computation ------------------------------------------------------------
  Transsion 02636: band 35.3-38.8, lot 100 -> entry fee 38.8 x 100 x 1.010085 = 3,919.13 (AAStocks shows
  3,919.13). Close 2026-10-12, grey/allot 10-14, list 10-15 -> today 10-12 open · 10-13 closed ·
  10-14 allotted · 10-15 listed.  ESWIN 01256: Market Cap(B) 32.62-35.04 HKD bn, midpoint 33.83 bn /
  7.8 = 4,337,179,487 USD; issue 1.55 x lot 2,000 x 1.010085 = 3,131.26.
  Price-fixing day: the grey page says "fx at 10/13" on 10-13 -> status must stay closed (no price yet,
  allotment 10-14); the shared ladder would call a dates.priced of 10-13 "allotted", so the day lives in
  status_native. HKEXnews document days come from the PDF URL: Transsion prospectus .../2026/1007/... ->
  approved 10-07 (= open once the 10-12 close is known: Wed, Thu, Fri, Mon-noon = the 3.5-day offer);
  ESWIN allotment .../2026/1008/... -> allot 10-08, one day before its 10-09 listing. Stale rule on 10-13:
  Forms Syntron newest doc 09-14 = 29 days, EKH 07-08 = 97 days, both > 21 -> dropped by fetch();
  ESWIN 10-08 = 5 days -> kept when it is HKEXnews-only.
  Collapsed band (14:59 pages): Offer Price "35.3", Entry Fee still 3,919.13 -> 3,919.13 / 100 / 1.010085 =
  38.800 > 35.3 -> issue 35.3, top 38.8, bottom unknown; the morning snapshot (35.3-38.8) refills the bottom.
  Fixed-price offer: price 380, lot 100, fee 38,383.23 = 380 x 100 x 1.010085 -> top 380.0 = price -> lo = hi.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_src_hk as hk  # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo"
TODAY = "2026-10-13"


def fx(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def dump(rows) -> str:
    return json.dumps(rows, ensure_ascii=False)


class Base(unittest.TestCase):
    def setUp(self):
        self._real_dir = ic.IPO_DIR                    # snapshots / raw cache go to a temp dir, never data/ipo
        self._tmp = tempfile.TemporaryDirectory()
        ic.set_data_dir(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(ic.set_data_dir, self._real_dir)
        hk.last_run.update(skipped=0, feeds={}, errors=[], allot_widget_keys=None,
                           doc_newest={}, stale_dropped=[], old_dropped=0)
        hk.last_run.pop("skip_reasons", None)


# --------------------------------------------------------------------------- AAStocks upcoming
class TestUpcoming(Base):
    def test_transsion_row_fields(self):
        rows = hk.parse_upcoming(fx("hk_aastocks_upcoming.html"), TODAY)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["id"], r["ticker"], r["name"]), ("hk:02636", "2636", "Transsion"))
        self.assertEqual((r["market"], r["cc"], r["exchange"], r["board"], r["currency"]),
                         ("Hong Kong", "HK", "HKEX", "main", "HKD"))
        self.assertEqual(r["tv_symbol"], "HKEX:2636")
        self.assertEqual((r["price_lo"], r["price_hi"], r["issue_price"]), (35.3, 38.8, None))
        self.assertEqual((r["lot_size"], r["lot_cost_lc"]), (100, 3919.13))
        self.assertEqual(r["dates"]["close"], "2026-10-12")
        self.assertEqual(r["dates"]["grey"], "2026-10-14")
        self.assertEqual(r["dates"]["allot"], "2026-10-14")       # FINI: results on the grey-market day
        self.assertEqual(r["dates"]["list"], "2026-10-15")
        self.assertEqual(r["date_precision"], "day")
        self.assertEqual((r["industry"], r["sector"]), ("Smartphone", "Information Technology"))
        self.assertEqual(r["sources"], ["aastocks"])
        self.assertTrue(r["urls"]["tracker"].startswith("https://www.aastocks.com/en/stocks/market/ipo/upcomingipo/company-summary?symbol=02636"))
        self.assertIsNone(r["urls"]["official"])
        self.assertIsNone(r["listing"])
        self.assertFalse(r["is_spac"])
        self.assertEqual(ic.validate_row(r), [])

    def test_status_by_date_ladder(self):
        html = fx("hk_aastocks_upcoming.html")
        expect = {"2026-10-10": "open", "2026-10-12": "open", "2026-10-13": "closed",
                  "2026-10-14": "allotted", "2026-10-15": "listed", "2026-10-20": "listed"}
        for today, status in expect.items():
            r = hk.parse_upcoming(html, today)[0]
            self.assertEqual(r["status"], status, today)
            # derive_status (build_ipo's pass) must agree or keep it, never regress it
            self.assertEqual(ic.derive_status(dict(r), today), status, today)
        self.assertEqual(hk.parse_upcoming(html, "2026-10-12")[0]["status_native"], "Application open")
        self.assertEqual(hk.parse_upcoming(html, "2026-10-14")[0]["status_native"], "Allotment results")


    def test_band_collapsed_after_price_fixing(self):
        r = hk.parse_upcoming(fx("hk_aastocks_upcoming_fixed.html"), TODAY)[0]
        self.assertEqual(r["id"], "hk:02636")
        self.assertEqual((r["price_lo"], r["price_hi"], r["issue_price"]), (None, 38.8, 35.3))
        self.assertEqual((r["lot_size"], r["lot_cost_lc"], r["status"]), (100, 3919.13, "closed"))
        self.assertEqual(hk._fee_top(3919.13, 100), 38.8)
        self.assertEqual(hk._fee_top(3131.26, 5000), 0.62)
        self.assertIsNone(hk._fee_top(None, 100))
        self.assertIsNone(hk._fee_top(3919.13, 0))
        self.assertEqual(ic.validate_row(r), [])

    def test_fixed_price_offer_keeps_one_price_and_no_issue_price(self):
        html = """<table><tr><td>Name/Code</td><td>Industry</td><td>Offer Price</td><td>Lot Size</td>
        <td>Entry Fee</td><td>Closing Date</td><td>Grey Market Date</td><td>Listing Date</td></tr>
        <tr><td><a href="/x?symbol=01377">DTECH</a><br/>01377.HK</td><td>Semiconductor</td><td>380</td>
        <td>100</td><td>38,383.23</td><td>2026/10/20</td><td>2026/10/22</td><td>2026/10/23</td></tr></table>"""
        r = hk.parse_upcoming(html, TODAY)[0]
        self.assertEqual((r["price_lo"], r["price_hi"], r["issue_price"]), (380.0, 380.0, None))
        self.assertEqual((r["lot_cost_lc"], r["sector"]), (38383.23, "Information Technology"))


# --------------------------------------------------------------------------- AAStocks grey market
class TestGreyMarket(Base):
    def test_price_fixed_row(self):
        r = hk.parse_greymarket(fx("hk_aastocks_greymarket_fixed.html"), TODAY)[0]
        self.assertEqual((r["id"], r["issue_price"]), ("hk:02636", 35.3))
        self.assertEqual((r["status"], r["status_native"]), ("closed", "Application closed"))
        self.assertIsNone(r["demand"])                             # still N/A before the allotment day
        self.assertEqual((r["price_lo"], r["price_hi"], r["dates"]["priced"]), (None, None, None))

    def test_pre_session_numbers_pending(self):
        rows = hk.parse_greymarket(fx("hk_aastocks_greymarket.html"), TODAY)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["id"], "hk:02636")
        self.assertIsNone(r["issue_price"])                        # "fx at 10/13" = price not fixed yet
        self.assertIsNone(r["dates"]["priced"])                    # the fixing day is NOT a ladder date ...
        self.assertEqual((r["status"], r["status_native"]),        # ... it is spelled in the native status
                         ("closed", "Application closed · price fixing 2026-10-13"))
        self.assertEqual((r["dates"]["grey"], r["dates"]["list"]), ("2026-10-14", "2026-10-15"))
        self.assertIsNone(r["demand"])                             # N/A everywhere -> no demand block
        self.assertEqual(ic.validate_row(r), [])

    def test_fixing_day_is_not_allotted_by_the_shared_ladder(self):
        html = fx("hk_aastocks_greymarket.html")
        # build_ipo re-derives status with ipo_common: on the fixing day it must still be "closed"
        for today, status in {"2026-10-13": "closed", "2026-10-14": "allotted", "2026-10-15": "listed"}.items():
            r = hk.parse_greymarket(html, today)[0]
            self.assertEqual(r["status"], status, today)
            self.assertEqual(ic.derive_status(dict(r), today), status, today)
        self.assertEqual(ic.next_event(hk.parse_greymarket(html, TODAY)[0], TODAY),
                         {"what": "allot", "date": "2026-10-14"})
        # once past the fixing stage the note is dropped
        self.assertEqual(hk.parse_greymarket(html, "2026-10-14")[0]["status_native"], "Allotment results")

    def test_post_session_numbers_only_never_the_price(self):
        rows = hk.parse_greymarket(fx("hk_aastocks_greymarket_post.html"), TODAY)
        self.assertEqual(len(rows), 2)
        self.assertEqual(hk.last_run["skipped"], 1)                # footnote row without a code
        t = rows[0]
        self.assertEqual(t["issue_price"], 38.8)
        self.assertEqual(t["demand"]["oversub_x"], 1842.5)
        self.assertEqual(t["demand"]["one_lot_success_pct"], 6.5)
        self.assertEqual(t["demand"]["applied_lots_for_one"], 25)
        self.assertEqual(t["demand"]["source"], "AAStocks")
        self.assertEqual(t["status"], "closed")
        self.assertIsNone(t["listing"])
        s = dump(rows)
        for forbidden in ("45.6", "17.526"):                       # grey-market price and its % change
            self.assertNotIn(forbidden, s)
        f = rows[1]
        self.assertEqual((f["id"], f["ticker"]), ("hk:06700", "6700"))
        self.assertIsNone(f["dates"]["priced"])
        self.assertEqual(f["status_native"], "Application closed · price fixing 2026-10-16")
        self.assertEqual(t["status_native"], "Application closed")   # price already fixed -> no note
        self.assertEqual(f["sector"], "Information Technology")
        self.assertIsNone(f["demand"])
        for r in rows:
            self.assertEqual(ic.validate_row(r), [])


# --------------------------------------------------------------------------- AAStocks listed
class TestListed(Base):
    def test_rows_and_eswin(self):
        rows = hk.parse_listed(fx("hk_aastocks_listed.html"), TODAY, hkd_per_usd=7.8)
        self.assertEqual(len(rows), 20)                           # 21 body rows minus the footnote row
        self.assertEqual(hk.last_run["skipped"], 1)                # the pager wrapper row is layout, not a skip
        self.assertEqual(hk.last_run["skip_reasons"], ["listed: no code/name (footnote row?)"])
        self.assertTrue(all(r["status"] == "listed" for r in rows))
        self.assertTrue(all(r["board"] == "main" and r["price_lo"] is None for r in rows))
        self.assertEqual(rows[0]["tv_symbol"], "HKEX:1256")
        self.assertTrue(all(r["listing"] is None for r in rows))  # post-listing prices come from TradingView
        e = rows[0]
        self.assertEqual((e["id"], e["ticker"], e["name"]), ("hk:01256", "1256", "ESWIN COMPUTING"))
        self.assertEqual(e["dates"]["list"], "2026-10-09")
        self.assertEqual((e["lot_size"], e["issue_price"], e["lot_cost_lc"]), (2000, 1.55, 3131.26))
        self.assertAlmostEqual(e["mcap_usd"], (32.62 + 35.04) / 2 * 1e9 / 7.8, delta=1)
        self.assertEqual(e["demand"]["oversub_x"], 8.1)
        self.assertEqual(e["demand"]["one_lot_success_pct"], 10.0)
        self.assertEqual(e["demand"]["applied_lots_for_one"], 15)
        self.assertEqual(e["sector"], "Information Technology")   # from the name ("COMPUTING")
        # "Last" 1.500, "% Chg. on Debut" -0.970%, "Acc. % Chg." -3.226% must not land anywhere
        s = dump(rows)
        for forbidden in ("1.5,", "-0.97", "-3.226", "265.68", "79.779", "105.8"):
            self.assertNotIn(forbidden, s, forbidden)
        cam = next(r for r in rows if r["id"] == "hk:06802")
        self.assertEqual(cam["demand"]["oversub_x"], 3545.9)
        self.assertIsNone(cam["demand"]["applied_lots_for_one"])  # "N/A"
        self.assertIsNone(cam["mcap_usd"])
        shein = next(r for r in rows if r["id"] == "hk:00625")
        self.assertEqual((shein["name"], shein["ticker"], shein["is_spac"]), ("SHEIN-W", "625", False))
        self.assertEqual(next(r for r in rows if r["id"] == "hk:00537")["ticker"], "537")
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])

    def test_without_fx_rate_mcap_stays_null(self):
        rows = hk.parse_listed(fx("hk_aastocks_listed.html"), TODAY)
        self.assertTrue(all(r["mcap_usd"] is None for r in rows))
        self.assertEqual(rows[0]["issue_price"], 1.55)


# --------------------------------------------------------------------------- HKEXnews
class TestHkexnews(Base):
    def test_main_board_table(self):
        html = fx("hk_hkexnews_main.html")
        rows = hk.parse_hkexnews(html, "main")
        self.assertEqual([r["id"] for r in rows], ["hk:02636", "hk:01256", "hk:06700", "hk:02523"])
        tr = rows[0]
        self.assertEqual(tr["name"], "Shenzhen Transsion Holdings Co., Ltd.")   # trailing <br/> dropped
        self.assertEqual(tr["ticker"], "2636")
        self.assertEqual((tr["status"], tr["status_native"]), ("approved", "Prospectus published"))
        self.assertEqual(tr["urls"]["official"],
                         "https://www1.hkexnews.hk/listedco/listconews/sehk/2026/1007/2026100700007.pdf")
        self.assertEqual((tr["board"], tr["date_precision"], tr["sources"]), ("main", "tbd", ["hkexnews"]))
        self.assertEqual((tr["dates"]["approved"], tr["dates"]["open"], tr["dates"]["allot"]),
                         ("2026-10-07", None, None))               # prospectus day; no open without a close
        self.assertEqual(ic.derive_status(dict(tr), TODAY), "approved")
        es = rows[1]
        self.assertEqual((es["status"], es["status_native"]), ("allotted", "Allotment results published"))
        self.assertTrue(es["urls"]["official"].endswith("/2026/1008/2026100801417.pdf"))
        self.assertEqual((es["dates"]["approved"], es["dates"]["allot"]), (None, "2026-10-08"))
        self.assertEqual(hk.last_run["doc_newest"], {"hk:02636": "2026-10-07", "hk:01256": "2026-10-08",
                                                     "hk:06700": "2026-09-14", "hk:02523": "2026-07-08"})
        ekh = rows[3]
        self.assertEqual(ekh["name"], "EKH LIMITED")
        self.assertTrue(ekh["urls"]["official"].endswith("/2026/0630/2026063000027.pdf"))  # first prospectus link
        self.assertEqual(hk.hkexnews_updated(html), "2026-10-09")
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])

    def test_gem_no_record_row_is_skipped(self):
        rows = hk.parse_hkexnews(fx("hk_hkexnews_gem.html"), "gem")
        self.assertEqual(rows, [])
        self.assertEqual(hk.last_run["skipped"], 1)

    def test_allotment_widget(self):
        self.assertEqual(hk.parse_allotment_widget(fx("hk_allot_widget_empty.json")), [])
        self.assertEqual(hk.parse_allotment_widget("not json"), [])
        items = hk.parse_allotment_widget(fx("hk_allot_widget_sample.json"))
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["code"], "02636")
        self.assertEqual(items[0]["url"], "https://www.hkexnews.hk/listedco/listconews/sehk/2026/1014/2026101400011.pdf")
        self.assertEqual(items[1]["code"], "06700")
        self.assertTrue(items[1]["url"].startswith("https://www1.hkexnews.hk/"))
        self.assertIsNone(items[2]["code"])
        self.assertEqual(hk.last_run["allot_widget_keys"], ["date", "stockCode", "stockName", "url"])


# --------------------------------------------------------------------------- helpers
class TestHelpers(Base):
    def test_code_normalisation(self):
        self.assertEqual(hk.code5("02636.HK"), "02636")
        self.assertEqual(hk.code5("2636"), "02636")
        self.assertEqual(hk.code5("ESWIN COMPUTING | 01256.HKSink Below Listing Price"), "01256")
        self.assertEqual(hk.code5("/en/stocks/quote/detail-quote.aspx?symbol=00625"), "00625")
        self.assertIsNone(hk.code5("No record is available"))
        self.assertEqual(hk.ticker_of("02636"), "2636")
        self.assertEqual(hk.ticker_of("00625.HK"), "625")
        self.assertEqual(hk.row_id("2636"), "hk:02636")
        self.assertIsNone(hk.row_id(None))
        self.assertEqual(ic.tv_symbol("HKEX", "02636"), "HKEX:2636")   # the symbol _base_row writes
        self.assertEqual((hk.board_of("08123"), hk.board_of("8123.HK"), hk.board_of("02636"), hk.board_of(None)),
                         ("gem", "gem", "main", "main"))

    def test_doc_date_and_age(self):
        self.assertEqual(hk.doc_date("https://www1.hkexnews.hk/listedco/listconews/sehk/2026/1007/2026100700007.pdf"),
                         "2026-10-07")
        self.assertEqual(hk.doc_date("/listedco/listconews/gem/2026/0707/2026070701835.pdf"), "2026-07-07")
        self.assertIsNone(hk.doc_date("https://www2.hkexnews.hk/New-Listings/New-Listing-Information/Main-Board"))
        self.assertIsNone(hk.doc_date("https://x/sehk/2026/1345/2026134500001.pdf"))    # month 13 is not a date
        self.assertIsNone(hk.doc_date(None))
        self.assertEqual(hk._age_days("2026-09-14", "2026-10-13"), 29)
        self.assertEqual(hk._age_days("2026-10-15", "2026-10-13"), -2)
        self.assertIsNone(hk._age_days(None, "2026-10-13"))

    def test_gem_code_gets_gem_board(self):
        html = """<table><tr><td>Name/Code</td><td>Industry</td><td>Offer Price</td><td>Lot Size</td>
        <td>Entry Fee</td><td>Closing Date</td><td>Grey Market Date</td><td>Listing Date</td></tr>
        <tr><td><a href="/x?symbol=08123">Small Co</a><br/>08123.HK</td><td>Software</td><td>0.5-0.62</td>
        <td>5,000</td><td>3,131.26</td><td>2026/10/20</td><td>2026/10/22</td><td>2026/10/23</td></tr></table>"""
        r = hk.parse_upcoming(html, TODAY)[0]
        self.assertEqual((r["id"], r["board"], r["ticker"], r["tv_symbol"]), ("hk:08123", "gem", "8123", "HKEX:8123"))
        self.assertEqual((r["status"], r["lot_cost_lc"], r["price_hi"]), ("open", 3131.26, 0.62))
        self.assertEqual(hk._entry_fee(0.62, 5000), 3131.26)           # 0.62 x 5,000 x 1.010085 = 3,131.2635
        self.assertEqual(ic.validate_row(r), [])

    def test_entry_fee_and_dates(self):
        self.assertEqual(hk._entry_fee(38.8, 100), 3919.13)
        self.assertIsNone(hk._entry_fee(None, 100))
        self.assertEqual(hk._hk_date("2026/10/12"), "2026-10-12")
        self.assertEqual(hk._hk_date("fx at 10/13", "2026"), "2026-10-13")
        self.assertIsNone(hk._hk_date("fx at 10/13"))                   # no reference year -> None
        self.assertIsNone(hk._hk_date("N/A", "2026"))

    def test_sector_of(self):
        self.assertEqual(hk.sector_of("Smartphone"), "Information Technology")
        self.assertEqual(hk.sector_of("Electronic Components"), "Information Technology")
        self.assertEqual(hk.sector_of("Property Development"), "Real Estate")
        self.assertEqual(hk.sector_of(None, "RA MATERIALS"), "Materials")
        self.assertEqual(hk.sector_of(None, "MECH-MIND ROBOT"), "Industrials")
        self.assertEqual(hk.sector_of(None, "KINWONG"), "Other")
        self.assertEqual(hk.sector_of(None, None), "Other")
        self.assertTrue(hk._is_spac("Aquila Acquisition Corp-Z"))
        self.assertFalse(hk._is_spac("SHEIN-W"))

    def test_source_contract(self):
        for src in hk.SOURCES:
            self.assertEqual(set(src), {"id", "name", "url", "kind", "markets"})
            self.assertIn(src["kind"], ("official", "exchange_calendar", "tracker", "market_implied"))
            self.assertEqual(src["markets"], ["Hong Kong"])
        self.assertEqual(hk.SOURCE["id"], "aastocks")
        self.assertEqual(hk.SOURCE_HKEXNEWS["id"], "hkexnews")
        self.assertIn("1.010085", hk.NOTES["lot_cost_lc"])             # the entry-fee tip names the fees
        self.assertIn("not stored", hk.NOTES["grey"])

    def test_malformed_rows_are_skipped_not_raised(self):
        html = """<table><tr><td>Name/Code</td><td>Industry</td><td>Offer Price</td><td>Lot Size</td>
        <td>Entry Fee</td><td>Closing Date</td><td>Grey Market Date</td><td>Listing Date</td></tr>
        <tr><td>garbage without code</td></tr>
        <tr><td><a href="/x?symbol=01234">Good Co</a><br/>01234.HK</td><td>Banks</td><td>abc</td><td>?</td>
        <td></td><td>not a date</td><td></td><td>2026/11/02</td></tr>
        <tr><td>09999.HK</td></tr></table>"""
        rows = hk.parse_upcoming(html, TODAY)
        self.assertEqual(len(rows), 1)                 # garbage row and the code-only row are skipped
        self.assertEqual(hk.last_run["skipped"], 2)
        g = rows[0]
        self.assertEqual((g["id"], g["sector"], g["price_lo"], g["lot_size"]), ("hk:01234", "Financials", None, None))
        self.assertEqual(g["dates"]["list"], "2026-11-02")
        self.assertEqual(g["status"], "open")
        self.assertEqual(ic.validate_row(g), [])
        self.assertEqual(hk.parse_upcoming("<html><body>no tables</body></html>", TODAY), [])
        self.assertEqual(hk.parse_listed("", TODAY), [])
        self.assertEqual(hk.parse_hkexnews("<table><tr><td>Other</td></tr></table>"), [])


# --------------------------------------------------------------------------- merge + fetch
class TestMergeAndFetch(Base):
    def test_merge_precedence(self):
        rows = (hk.parse_upcoming(fx("hk_aastocks_upcoming.html"), TODAY)
                + hk.parse_greymarket(fx("hk_aastocks_greymarket.html"), TODAY)
                + hk.parse_hkexnews(fx("hk_hkexnews_main.html"), "main"))
        merged = hk.merge_rows(rows)
        ids = [r["id"] for r in merged]
        self.assertEqual(ids, ["hk:02636", "hk:01256", "hk:06700", "hk:02523"])
        t = merged[0]
        self.assertEqual(t["name"], "Shenzhen Transsion Holdings Co., Ltd.")   # official beats tracker
        self.assertEqual(sorted(t["sources"]), ["aastocks", "hkexnews"])
        self.assertEqual(t["status"], "closed")                              # most advanced wins
        self.assertEqual(t["status_native"], "Application closed · price fixing 2026-10-13")  # tie -> more detail
        self.assertEqual(t["dates"]["close"], "2026-10-12")                  # union of dates
        self.assertIsNone(t["dates"]["priced"])
        self.assertEqual((t["dates"]["approved"], t["dates"]["open"]), ("2026-10-07", "2026-10-07"))
        self.assertEqual(ic.derive_status(dict(t), TODAY), "closed")         # build_ipo's pass agrees
        self.assertIsNone(merged[2]["dates"]["open"])                        # Forms Syntron: no close -> no open
        self.assertEqual((t["price_lo"], t["price_hi"], t["lot_cost_lc"]), (35.3, 38.8, 3919.13))
        self.assertTrue(t["urls"]["official"].endswith("2026100700007.pdf"))
        self.assertIn("aastocks.com", t["urls"]["tracker"])
        self.assertEqual(t["industry"], "Smartphone")
        self.assertEqual(ic.validate_row(t), [])

    def test_merge_listed_beats_allotted(self):
        rows = (hk.parse_hkexnews(fx("hk_hkexnews_main.html"), "main")
                + hk.parse_listed(fx("hk_aastocks_listed.html"), TODAY, 7.8))
        es = next(r for r in hk.merge_rows(rows) if r["id"] == "hk:01256")
        self.assertEqual(es["status"], "listed")
        self.assertEqual(es["name"], "Beijing ESWIN Computing Technology Co., Ltd.")
        self.assertTrue(es["urls"]["official"].endswith("2026100801417.pdf"))
        self.assertEqual(es["demand"]["oversub_x"], 8.1)
        self.assertEqual(es["date_precision"], "day")
        self.assertEqual((es["dates"]["allot"], es["dates"]["list"]), ("2026-10-08", "2026-10-09"))  # official allot day

    def test_carry_band_guards(self):
        def row(code, **kw):
            return hk._base_row(code, "X", status="listed", sources=["aastocks"], **kw)
        prev = [row("02636", price_lo=35.3, price_hi=38.8), row("01256", price_lo=1.55, price_hi=1.55),
                row("06802", price_lo=50.0, price_hi=60.0), row("03228", price_lo=60.0, price_hi=70.0)]
        cur = [row("02636", issue_price=35.3),                 # listed page: no band at all -> refilled
               row("01256", issue_price=1.55),                 # previous "band" was one price -> nothing to carry
               row("06802", price_hi=58.85, issue_price=58.85),  # today's top differs from the old top -> untouched
               row("03228", issue_price=80.0),                 # issue price outside the old band -> untouched
               row("09999", issue_price=10.0)]                 # not in the previous snapshot
        self.assertEqual(hk.carry_band(cur, prev), 1)
        self.assertEqual([(r["price_lo"], r["price_hi"]) for r in cur],
                         [(35.3, 38.8), (None, None), (None, 58.85), (None, None), (None, None)])
        low = [row("02636", issue_price=31.77)]                # exactly 10% under the bottom: allowed in HK
        self.assertEqual(hk.carry_band(low, prev), 1)
        self.assertEqual(hk.carry_band([row("02636", issue_price=31.0)], prev), 0)
        self.assertEqual(hk.carry_band(cur, None), 0)
        self.assertEqual(hk._prev_rows(), [])                   # empty temp data dir

    def test_merge_official_board_wins(self):
        a = hk._base_row("02636", "Transsion", status="open", sources=["aastocks"])
        b = hk._base_row("02636", "Shenzhen Transsion Holdings Co., Ltd.", board="gem", status="approved",
                         sources=["hkexnews"])
        m = hk.merge_rows([a, b])[0]
        self.assertEqual((m["board"], m["status"], m["name"]), ("gem", "open", "Shenzhen Transsion Holdings Co., Ltd."))
        a = hk._base_row("02636", "Transsion", status="closed", dates={"allot": "2026-10-14", "close": "2026-10-12"},
                         sources=["aastocks"])
        b = hk._base_row("02636", "Transsion Holdings", status="allotted", dates={"allot": "2026-10-13"},
                         sources=["hkexnews"])
        m = hk.merge_rows([a, b])[0]                                   # official allotment day beats the grey-date guess
        self.assertEqual((m["dates"]["allot"], m["dates"]["close"], m["status"]), ("2026-10-13", "2026-10-12", "allotted"))

    def test_fetch_with_fake_http(self):
        pages = {
            hk.URL_UPCOMING: fx("hk_aastocks_upcoming.html"), hk.URL_GREY: fx("hk_aastocks_greymarket.html"),
            hk.URL_LISTED: fx("hk_aastocks_listed.html"), hk.URL_HKEX_MAIN: fx("hk_hkexnews_main.html"),
            hk.URL_HKEX_GEM: fx("hk_hkexnews_gem.html"), hk.URL_HKEX_ALLOT: fx("hk_allot_widget_sample.json"),
        }

        class FakeHttp:
            def __init__(self, fail=()):
                self.fail, self.calls = set(fail), []

            def get(self, url, **kw):
                self.calls.append(url)
                if url in self.fail:
                    return ic.Resp(500, b"", url)
                return ic.Resp(200, pages[url].encode("utf-8"), url)

        http = FakeHttp()
        rows = hk.fetch(http, TODAY)
        self.assertEqual(len(http.calls), 6)
        self.assertEqual(len(rows), 21)                       # 1 upcoming/grey + 20 listed; 2 stale HKEXnews-only dropped
        self.assertEqual(len(hk.last_run["stale_dropped"]), 2)
        self.assertTrue(hk.last_run["stale_dropped"][0].startswith("hk:06700 Shenzhen Forms Syntron"))
        self.assertIn("newest doc 2026-07-08", hk.last_run["stale_dropped"][1])   # EKH: the later announcement
        self.assertEqual(hk.last_run["old_dropped"], 0)       # oldest listing 2026-07-09 = 96 days <= 120
        self.assertEqual(hk.last_run["feeds"]["aastocks_listed"]["rows"], 20)
        self.assertEqual(hk.last_run["feeds"]["hkexnews_allot_widget"]["rows"], 3)
        t = next(r for r in rows if r["id"] == "hk:02636")
        self.assertEqual(t["status"], "closed")
        self.assertEqual(t["next_event"], {"what": "allot", "date": "2026-10-14"})
        self.assertTrue(t["urls"]["official"].endswith("2026101400011.pdf"))   # widget allotment PDF wins
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])
            self.assertIsNone(r["listing"])
            for bad in ("fair_value", "upside", "consensus", "rating"):
                self.assertNotIn(bad, r)
        self.assertEqual(hk.last_run["band_carried"], 0)      # no previous snapshot in the temp data dir
        # afternoon pages (price fixed) + this morning's snapshot -> the band's bottom comes back
        morning = [dict(r) for r in rows]
        self.assertEqual((morning[0]["price_lo"], morning[0]["price_hi"]), (35.3, 38.8))
        ic.write_snapshot(hk.SOURCE["id"], morning, "ok")
        pages[hk.URL_UPCOMING] = fx("hk_aastocks_upcoming_fixed.html")
        pages[hk.URL_GREY] = fx("hk_aastocks_greymarket_fixed.html")
        t = hk.fetch(FakeHttp(), TODAY)[0]
        self.assertEqual((t["id"], t["price_lo"], t["price_hi"], t["issue_price"]), ("hk:02636", 35.3, 38.8, 35.3))
        self.assertEqual((t["status"], t["status_native"], hk.last_run["band_carried"]), ("closed", "Application closed", 1))
        self.assertEqual(ic.validate_row(t), [])
        pages[hk.URL_UPCOMING] = fx("hk_aastocks_upcoming.html")
        pages[hk.URL_GREY] = fx("hk_aastocks_greymarket.html")
        # one feed down -> the rest still arrive and the failure is recorded
        http = FakeHttp(fail={hk.URL_LISTED})
        rows = hk.fetch(http, TODAY)
        self.assertEqual([r["id"] for r in rows], ["hk:02636", "hk:01256"])   # ESWIN: HKEXnews-only, doc 5 days old
        self.assertEqual((rows[1]["status"], rows[1]["sources"]), ("allotted", ["hkexnews"]))
        self.assertEqual(hk.last_run["feeds"]["aastocks_listed"]["status"], "failed")
        self.assertEqual(hk.last_run["feeds"]["aastocks_upcoming"]["status"], "ok")
        # 121 days after the oldest listings (2026-07-09 + 121 = 11-07) they age out of the listed window
        rows = hk.fetch(FakeHttp(), "2026-11-07")
        self.assertEqual(hk.last_run["old_dropped"], 2)       # RIGOL + DTECH (07-09); 07-10 listings = 120 d stay
        self.assertNotIn("hk:01377", [r["id"] for r in rows])
        self.assertIn("hk:02249", [r["id"] for r in rows])
        # every feed down -> IpoFetchError (fetch_ipo keeps the previous snapshot)
        with self.assertRaises(ic.IpoFetchError):
            hk.fetch(FakeHttp(fail=set(pages)), TODAY)


class TestYearlessDates(Base):
    """'fx at 10/13' carries no year: it is the one nearest the row's listing date, also across New Year."""

    def test_nearest_year_to_the_listing_date(self):
        self.assertEqual(hk._hk_date("fx at 10/13", "2026-10-15"), "2026-10-13")
        self.assertEqual(hk._hk_date("fx at 12/30", "2027-01-05"), "2026-12-30")    # was 2027-12-30
        self.assertEqual(hk._hk_date("fx at 01/02", "2026-12-31"), "2027-01-02")
        self.assertEqual(hk._hk_date("fx at 10/13", "2026"), "2026-10-13")          # a bare year still works
        self.assertEqual(hk._hk_date("2026/10/12", "2031-01-01"), "2026-10-12")     # a full date ignores the reference

    def test_no_reference_or_no_such_day_gives_none(self):
        self.assertIsNone(hk._hk_date("fx at 10/13"))
        self.assertIsNone(hk._hk_date("fx at 2/30", "2026-03-05"))                  # was the string "2026-02-30"
        self.assertIsNone(hk._hk_date("fx at 13/40", "2026-10-15"))
        self.assertIsNone(hk._hk_date("N/A", "2026-10-15"))
        self.assertIsNone(hk._hk_date(None, "2026-10-15"))

    def test_grey_page_price_fixing_day_across_new_year(self):
        html = """<table><tr><td>Name/Code</td><td>Industry</td><td>Listing Price</td><td>Over-sub. Rate</td>
        <td>One Lot Success Rate</td><td>Applied lots for 1 lot</td><td>Grey Market Date</td><td>Listing Date</td></tr>
        <tr><td><a href="/x?symbol=06700">Year End Co</a><br/>06700.HK</td><td>Software</td><td>fx at 12/30</td>
        <td>N/A</td><td>N/A</td><td>N/A</td><td>2027/01/04</td><td>2027/01/05</td></tr></table>"""
        rows = hk.parse_greymarket(html, "2026-12-31")
        self.assertEqual(len(rows), 1)
        self.assertIn("price fixing 2026-12-30", rows[0]["status_native"])
        self.assertEqual(rows[0]["dates"]["list"], "2027-01-05")
        self.assertIsNone(rows[0]["dates"]["priced"])                               # never on the shared ladder


if __name__ == "__main__":
    unittest.main()
