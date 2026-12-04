"""pipeline/ipo_src_jp.py — JPX (Tokyo Stock Exchange) new-listings source, on a saved fixture.

REAL FUNCTIONS UNDER TEST: parse_table (two-<tr> pairing), parse_listing_date, parse_range,
parse_price, parse_shares_k (over-allotment stripping), parse_segment, record_to_row, parse_index
(technical-listing filter, 120-day window, malformed rows), page_updated, fetch (If-Modified-Since,
304 -> archived copy, HTTP error -> IpoFetchError) with a fake Http. No network: the fixture
tests/fixtures/ipo/jp_new_listings.html is a trimmed copy of the live page fetched 2026-10-13
(14 of 47 listings: approved / priced-not-listed / listed / technical "**" / direct-listing
footnote-9 price / PO "-" / "(OA246)" only / OA larger than the secondary / out-of-window dates).
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_src_jp as jp  # noqa: E402

ic.FX_LIVE = False

FIX = Path(__file__).resolve().parent / "fixtures" / "ipo" / "jp_new_listings.html"
HTML = FIX.read_text("utf-8")
TODAY = "2026-10-13"


def _by_id(rows):
    return {r["id"]: r for r in rows}


class TestPairing(unittest.TestCase):
    def test_two_tr_per_listing_are_paired_in_order(self):
        info = {}
        recs = jp.parse_table(HTML, info)
        self.assertEqual(len(recs), 14)
        self.assertEqual(info["pairing_skipped"], 0)
        self.assertEqual([r["code"] for r in recs][:4], ["660A", "658A", "648A", "640A"])
        r = recs[0]                                             # RECEPTIONIST: row A + row B merged
        self.assertEqual(r["name"], "RECEPTIONIST,Inc.")
        self.assertFalse(r["technical"])
        self.assertEqual(r["list_text"], "Nov. 10, 2026 (Oct. 06, 2026)")
        self.assertEqual(r["range_text"], "-")
        self.assertEqual(r["po_text"], "50")
        self.assertEqual(r["unit_text"], "100")
        self.assertEqual(r["segment"], "Growth")                  # from row B
        self.assertEqual(r["price_text"], "-")
        self.assertEqual(r["secondary_text"], "1,416.2(OA219.9)")
        self.assertEqual(r["outline_url"], "https://www.jpx.co.jp/english/listing/stocks/new/"
                                           "vk0khi000002jk3h-att/11RECEPTIONIST-OutlineEN.pdf")
        self.assertEqual(r["site_url"], "https://receptionist.co.jp/")
        tech = [x for x in recs if x["code"] == "640A"][0]       # "ASNOVA Companies Inc. **"
        self.assertTrue(tech["technical"])
        self.assertEqual(tech["name"], "ASNOVA Companies Inc.")

    def test_malformed_rows_are_skipped_not_raised(self):
        good_a = ('<tr><td>Nov. 10, 2026 (Oct. 06, 2026)</td><td><a href="https://x.jp/">Good Co.</a></td>'
                  '<td><span id="700A"></span>700A</td><td><a href="/a.pdf">pdf</a></td><td>-</td>'
                  '<td>1,000-1,100</td><td>100</td><td>100</td></tr>')
        good_b = '<tr><td>Growth</td><td>-</td><td>-</td><td>1,100</td><td>200(OA45)</td><td>-</td></tr>'
        orphan_a = good_a.replace("700A", "701A").replace("Good Co.", "Orphan Co.")
        bad_code_a = good_a.replace("700A", "ZZ!!").replace("Good Co.", "Bad Code Co.")
        junk_a = good_a.replace("700A", "702A").replace("Nov. 10, 2026 (Oct. 06, 2026)", "garbage") \
            .replace("1,000-1,100", "abc").replace("<td>100</td><td>100</td>", "<td>?</td><td>-</td>")
        junk_b = '<tr><td>Standard</td><td>-</td><td>-</td><td>n/a</td><td>(OA)</td><td>-</td></tr>'
        html = ('<table class="widetable"><thead><tr><th>h</th></tr></thead><tbody>'
                + good_a + good_b + orphan_a + bad_code_a + good_b + junk_a + junk_b
                + '<tr><td>stray</td></tr></tbody></table>')
        rows = jp.parse_index(html, TODAY)
        ids = [r["id"] for r in rows]
        self.assertIn("jp:700A", ids)
        self.assertIn("jp:702A", ids)                             # junk values -> nulls, row kept
        self.assertNotIn("jp:701A", ids)
        self.assertEqual(len(rows), 2)
        self.assertEqual(jp.LAST_INFO["pairing_skipped"], 2)      # orphan row A + stray 1-cell row
        self.assertEqual(jp.LAST_INFO["skipped"], 1)              # bad code
        junk = _by_id(rows)["jp:702A"]
        self.assertEqual(junk["status"], "approved")              # no dates, no price -> approved
        self.assertEqual(junk["date_precision"], "tbd")
        self.assertIsNone(junk["dates"]["list"])
        self.assertIsNone(junk["price_lo"])
        self.assertIsNone(junk["shares_offered"])
        self.assertIsNone(junk["lot_size"])
        self.assertIsNone(junk["lot_cost_lc"])
        self.assertEqual(ic.validate_row(junk), [])
        self.assertEqual(jp.parse_index("<html><body>no table</body></html>", TODAY), [])
        self.assertEqual(jp.LAST_INFO["listings"], 0)


class TestFieldParsers(unittest.TestCase):
    def test_listing_date_and_approval_date(self):
        self.assertEqual(jp.parse_listing_date("Nov. 10, 2026 (Oct. 06, 2026)"),
                         ("2026-11-10", "2026-10-06", "day"))
        self.assertEqual(jp.parse_listing_date("Nov. 10, 2026 (Oct. 06, 2026)")[2], "day")
        # JPX prints a ~one-week window until the day is fixed -> first day, precision week
        self.assertEqual(jp.parse_listing_date("Dec. 17 - 23, 2026 (Nov. 12, 2026)"),
                         ("2026-12-17", "2026-11-12", "week"))
        self.assertEqual(jp.parse_listing_date("Dec. 17, 2026 - Jan. 05, 2027 (Nov. 12, 2026)"),
                         ("2026-12-17", "2026-11-12", "week"))
        self.assertEqual(jp.parse_listing_date("TBD (Nov. 12, 2026)"), (None, "2026-11-12", "tbd"))
        self.assertEqual(jp.parse_listing_date("Nov. 10, 2026"), ("2026-11-10", None, "day"))
        self.assertEqual(jp.parse_listing_date(""), (None, None, "tbd"))

    def test_range_and_price(self):
        self.assertEqual(jp.parse_range("1,390-1,480"), (1390.0, 1480.0))
        self.assertEqual(jp.parse_range("1,230～1,330"), (1230.0, 1330.0))     # full-width tilde
        self.assertEqual(jp.parse_range("1,230〜1,330"), (1230.0, 1330.0))
        self.assertEqual(jp.parse_range("-"), (None, None))
        self.assertEqual(jp.parse_range(""), (None, None))
        self.assertEqual(jp.parse_price("1,480"), (1480.0, False))
        self.assertEqual(jp.parse_price("200 ⁽⁹⁾"), (200.0, True))          # footnote 9 = reference price
        self.assertEqual(jp.parse_price("200 (9)"), (200.0, True))
        self.assertEqual(jp.parse_price("-"), (None, False))

    def test_over_allotment_stripping(self):
        self.assertEqual(jp.parse_shares_k("1,416.2(OA219.9)"), (1416.2, 219.9))
        self.assertEqual(jp.parse_shares_k("74,100.8(OA11,115)"), (74100.8, 11115.0))
        self.assertEqual(jp.parse_shares_k("8,051.5(OA1,611)"), (8051.5, 1611.0))
        self.assertEqual(jp.parse_shares_k("(OA246)"), (0.0, 246.0))          # OA-only secondary
        self.assertEqual(jp.parse_shares_k("2,244.6"), (2244.6, None))         # public offering cell
        self.assertEqual(jp.parse_shares_k("-"), (None, None))
        self.assertEqual(jp.parse_shares_k(""), (None, None))

    def test_segment_and_page_stamp(self):
        self.assertEqual(jp.parse_segment("Growth"), "growth")
        self.assertEqual(jp.parse_segment(" Prime "), "prime")
        self.assertEqual(jp.parse_segment("Standard"), "standard")
        self.assertIsNone(jp.parse_segment("TOKYO PRO Market"))
        self.assertIsNone(jp.parse_segment("-"))
        self.assertEqual(jp.page_updated(HTML), "2026-10-06")
        self.assertIsNone(jp.page_updated("<p>nothing</p>"))


class TestRows(unittest.TestCase):
    def setUp(self):
        self.rows = jp.parse_index(HTML, TODAY)
        self.by = _by_id(self.rows)

    def test_shares_exclude_over_allotment(self):
        r = self.by["jp:660A"]                                   # PO 50k + secondary 1,416.2k; OA 219.9k on top
        self.assertEqual(r["shares_offered"], 1_466_200)
        self.assertFalse(r["shares_incl_shoe"])
        self.assertEqual(r["fresh_pct"], 3.41)
        o = self.by["jp:619A"]                                   # OLIVER: PO "-" -> pure secondary
        self.assertEqual(o["shares_offered"], 74_100_800)
        self.assertEqual(o["fresh_pct"], 0.0)
        g = self.by["jp:581A"]                                   # GO: 36,936.9(OA3,546)
        self.assertEqual(g["shares_offered"], 36_936_900)
        # out-of-window listings still parse correctly when the window is widened
        wide = _by_id(jp.parse_index(HTML, TODAY, keep_days=10_000))
        v = wide["jp:542A"]                                      # Vitabrid: PO 1,640 / "(OA246)"
        self.assertEqual(v["shares_offered"], 1_640_000)
        self.assertEqual(v["fresh_pct"], 100.0)
        i = wide["jp:504A"]                                      # Innovacell: 725.3(OA1,368.7) — OA > secondary
        self.assertEqual(i["shares_offered"], 9_125_300)
        self.assertEqual(i["fresh_pct"], 92.05)

    def test_status_by_date_and_price(self):
        self.assertEqual(self.by["jp:660A"]["status"], "approved")   # listing 2026-11-10, no price
        self.assertEqual(self.by["jp:660A"]["status_native"], "Listing approved")
        self.assertEqual(self.by["jp:648A"]["status"], "closed")     # priced 1,480, lists 2026-10-15
        self.assertEqual(self.by["jp:648A"]["status_native"], "Offering price set")
        self.assertEqual(self.by["jp:634A"]["status"], "listed")     # listed 2026-09-25
        self.assertEqual(self.by["jp:634A"]["status_native"], "Listed")
        # the clock moves: LECRE lists on the 15th; on the 15th itself it counts as listed
        later = _by_id(jp.parse_index(HTML, "2026-10-15"))
        self.assertEqual(later["jp:648A"]["status"], "listed")
        earlier = _by_id(jp.parse_index(HTML, "2026-09-20"))
        self.assertEqual(earlier["jp:634A"]["status"], "closed")     # priced but not yet listed
        self.assertEqual(earlier["jp:660A"]["status"], "approved")
        for r in self.rows:
            self.assertIn(r["status"], ic.STATUSES)

    def test_dates_precision_and_next_event(self):
        r = self.by["jp:660A"]
        self.assertEqual(r["dates"]["approved"], "2026-10-06")
        self.assertEqual(r["dates"]["list"], "2026-11-10")
        self.assertEqual(r["date_precision"], "day")
        self.assertEqual(r["next_event"], {"what": "list", "date": "2026-11-10"})
        self.assertIsNone(r["dates"]["open"])                        # JPX publishes no book-building dates
        self.assertIsNone(r["dates"]["priced"])
        self.assertIsNone(self.by["jp:634A"]["next_event"])          # already listed
        self.assertEqual(self.by["jp:648A"]["dates"], {
            "filed": None, "approved": "2026-09-08", "open": None, "close": None, "priced": None,
            "allot": None, "grey": None, "list": "2026-10-15", "lockup": None})

    def test_range_price_and_unit_times_price(self):
        r = self.by["jp:648A"]                                   # LECRE 1,390-1,480 -> 1,480, unit 100
        self.assertEqual((r["price_lo"], r["price_hi"], r["issue_price"]), (1390.0, 1480.0, 1480.0))
        self.assertEqual(r["range_pos"], "within")
        self.assertEqual(r["lot_size"], 100)
        self.assertEqual(r["lot_cost_lc"], 148_000.0)              # unit × issue price
        self.assertEqual(r["deal_size_lc"], 3_340_000 * 1480.0)   # (500 + 2,840)k × 1,480
        self.assertEqual(r["currency"], "JPY")
        self.assertIsNone(r["deal_size_usd"])                      # FX is build_ipo's job
        self.assertIsNone(r["size_bucket"])
        a = self.by["jp:660A"]                                   # no range, no price -> no lot cost yet
        self.assertIsNone(a["lot_cost_lc"])
        self.assertIsNone(a["deal_size_lc"])
        self.assertIsNone(a["range_pos"])
        wide = _by_id(jp.parse_index(HTML, TODAY, keep_days=10_000))
        jph = wide["jp:520A"]                                    # J-Pharma 840-900 priced at 880
        self.assertEqual((jph["price_lo"], jph["price_hi"], jph["issue_price"]), (840.0, 900.0, 880.0))
        self.assertEqual(jph["range_pos"], "within")
        self.assertEqual(jph["lot_cost_lc"], 88_000.0)
        # range set, not yet priced -> lot cost = unit × top of range, deal size at the midpoint (synthetic record)
        rec = {"list_text": "Nov. 20, 2026 (Oct. 20, 2026)", "name": "Band Co.", "code": "7777",
               "technical": False, "range_text": "1,230～1,330", "po_text": "100", "unit_text": "100",
               "segment": "Growth", "price_text": "-", "secondary_text": "300(OA60)",
               "outline_url": "https://www.jpx.co.jp/x.pdf"}
        row = jp.record_to_row(rec, TODAY)
        self.assertEqual(row["status"], "approved")
        self.assertEqual(row["status_native"], "Indicated range set (book-building)")
        self.assertEqual(row["lot_cost_lc"], 133_000.0)
        self.assertEqual(row["deal_size_lc"], 400_000 * 1280.0)     # spec §4: band midpoint until priced
        self.assertEqual(row["tv_symbol"], "TSE:7777")

    def test_technical_listings_skipped_and_direct_listing_kept(self):
        self.assertNotIn("jp:640A", self.by)                     # ASNOVA ** (holding-company reorg)
        self.assertNotIn("jp:641A", self.by)                     # NOK Group **
        self.assertEqual(jp.LAST_INFO["technical"], 3)          # 640A, 641A, 575A
        with_tech = _by_id(jp.parse_index(HTML, TODAY, include_technical=True))
        self.assertIn("jp:640A", with_tech)
        self.assertEqual(with_tech["jp:640A"]["status_native"], "Technical listing (no offering)")
        self.assertEqual(with_tech["jp:640A"]["board"], "growth")
        self.assertEqual(with_tech["jp:641A"]["board"], "prime")
        self.assertIsNone(with_tech["jp:640A"]["issue_price"])
        c = self.by["jp:646A"]                                   # Crasus Chemical: footnote-9 price
        self.assertEqual(c["status"], "listed")
        self.assertEqual(c["issue_price"], 200.0)
        self.assertIn("trade reference price", c["status_native"])
        self.assertIsNone(c["shares_offered"])                   # nothing was offered
        self.assertIsNone(c["deal_size_lc"])
        self.assertEqual(c["lot_cost_lc"], 20_000.0)
        self.assertEqual(c["board"], "standard")

    def test_keep_window_120_days_plus_future(self):
        ids = set(self.by)
        self.assertIn("jp:581A", ids)                            # listed 2026-06-16 = 119 d ago -> kept
        self.assertNotIn("jp:542A", ids)                         # 2026-04-02 -> dropped
        self.assertNotIn("jp:520A", ids)                         # 2026-03-25
        self.assertNotIn("jp:504A", ids)                         # 2026-02-24
        self.assertEqual(jp.LAST_INFO["dropped_old"], 3)
        self.assertEqual(jp.LAST_INFO["listings"], 14)
        self.assertEqual(jp.LAST_INFO["kept"], 8)
        self.assertEqual(len(self.rows), 8)
        self.assertEqual(len(jp.parse_index(HTML, "2026-10-16")), 7)   # GO Inc. falls out on day 121
        future_only = [r for r in self.rows if r["dates"]["list"] and r["dates"]["list"] > TODAY]
        self.assertEqual(sorted(r["id"] for r in future_only), ["jp:648A", "jp:658A", "jp:660A"])

    def test_contract_and_constant_fields(self):
        for r in self.rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])
            self.assertEqual(r["market"], "Japan")
            self.assertEqual(r["cc"], "JP")
            self.assertEqual(r["exchange"], "TSE")
            self.assertEqual(r["currency"], "JPY")
            self.assertEqual(r["sector"], "Other")
            self.assertEqual(r["sources"], ["jpx"])
            self.assertEqual(r["ticker"], r["id"].split(":")[1])
            self.assertEqual(r["tv_symbol"], "TSE:" + r["ticker"])
            self.assertIn(r["board"], ("prime", "standard", "growth"))
            self.assertTrue(r["urls"]["official"].endswith(".pdf"), r["urls"]["official"])
            self.assertTrue(r["urls"]["official"].startswith("https://www.jpx.co.jp/"))
            self.assertIsNone(r["urls"]["tracker"])
            self.assertFalse(r["is_spac"])
            self.assertFalse(r["is_reit"])
            self.assertIsNone(r["gmp"])
            self.assertIsNone(r["sub"])
            self.assertIsNone(r["listing"])                      # post-listing prices come from TradingView only
            for bad in ("fair_value", "upside", "consensus", "rating"):
                self.assertNotIn(bad, r)
        json.dumps(self.rows)                                    # serialisable as-is
        self.assertEqual(jp.SOURCE["id"], "jpx")
        self.assertEqual(jp.SOURCE["kind"], "official")
        self.assertEqual(jp.SOURCE["markets"], ["Japan"])
        self.assertEqual(set(jp.SOURCE), {"id", "name", "url", "kind", "markets"})


# --------------------------------------------------------------------------- fetch() with a fake Http
class _FakeHttp:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def get(self, url, headers=None, params=None, timeout=25, cache=None, ttl_h=None, encoding=None):
        self.calls.append({"url": url, "headers": dict(headers or {}), "cache": cache})
        status, data = self.replies.pop(0)
        return ic.Resp(status, data, url, {"Content-Type": "text/html", "Last-Modified": "Tue, 06 Oct 2026 07:00:32 GMT"})


class TestFetch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ipo_jp_"))
        self.prev = ic.IPO_DIR
        ic.set_data_dir(self.tmp)

    def tearDown(self):
        ic.set_data_dir(self.prev)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _archive(self, day="20261012"):
        d = ic.RAW_DIR / "jpx" / day
        d.mkdir(parents=True)
        (d / "new_index.html").write_bytes(HTML.encode("utf-8"))
        (d / "new_index.html.meta.json").write_text(json.dumps({
            "url": jp.URL, "status": 200, "fetched_at": "2026-10-12T06:15:00+08:00",
            "headers": {"Last-Modified": "Tue, 06 Oct 2026 07:00:32 GMT"}}), "utf-8")

    def test_first_fetch_sends_no_conditional_header_and_parses(self):
        http = _FakeHttp([(200, HTML.encode("utf-8"))])
        rows = jp.fetch(http, TODAY)
        self.assertEqual(len(rows), 8)
        call = http.calls[0]
        self.assertEqual(call["url"], jp.URL)
        self.assertEqual(call["cache"], ("jpx", "new_index", "html"))
        self.assertNotIn("If-Modified-Since", call["headers"])
        self.assertEqual(call["headers"]["User-Agent"], ic.UA_BROWSER)
        self.assertTrue(jp.LAST_INFO["http"].startswith("200"))

    def test_if_modified_since_from_archive_and_304_uses_archived_copy(self):
        self._archive()
        http = _FakeHttp([(304, b"")])
        rows = jp.fetch(http, TODAY)
        self.assertEqual(http.calls[0]["headers"]["If-Modified-Since"], "Tue, 06 Oct 2026 07:00:32 GMT")
        self.assertEqual(len(rows), 8)
        self.assertEqual(len(http.calls), 1)
        self.assertIn("304", jp.LAST_INFO["http"])
        self.assertEqual(_by_id(rows)["jp:648A"]["issue_price"], 1480.0)

    def test_newest_archive_wins(self):
        self._archive("20261001")
        self._archive("20261012")
        p, meta = jp._newest_cached()
        self.assertEqual(p.parent.name, "20261012")
        self.assertEqual(meta["headers"]["Last-Modified"], "Tue, 06 Oct 2026 07:00:32 GMT")

    def test_http_error_and_html_drift_raise_so_snapshot_is_kept(self):
        with self.assertRaises(ic.IpoFetchError):
            jp.fetch(_FakeHttp([(403, b"forbidden")]), TODAY)
        with self.assertRaises(ic.IpoFetchError):
            jp.fetch(_FakeHttp([(200, b"<html><body><p>moved</p></body></html>")]), TODAY)
        with self.assertRaises(ic.IpoFetchError):
            jp.fetch(_FakeHttp([(500, b"")]), TODAY)


class TestListingWindow(unittest.TestCase):
    """JPX prints "Oct. 12 - 18" until the day is fixed: the first day of that window is not the listing."""

    REC = {"code": "777A", "name": "Window KK", "list_text": "Oct. 12 - 18, 2026 (Sep. 08, 2026)",
           "range_text": "1,000-1,200", "price_text": "1,200", "po_text": "1,000", "secondary_text": "500(OA225)",
           "unit_text": "100", "segment": "Growth"}

    def test_a_window_lists_on_its_last_day_not_its_first(self):
        for day, want in (("2026-10-11", "closed"), ("2026-10-12", "closed"), ("2026-10-15", "closed"),
                          ("2026-10-17", "closed"), ("2026-10-18", "listed"), ("2026-10-25", "listed")):
            r = jp.record_to_row(self.REC, day)
            self.assertEqual((r["status"], r["date_precision"], r["dates"]["list"]), (want, "week", "2026-10-12"), day)
            self.assertEqual(ic.validate_row(r), [])
        unpriced = dict(self.REC, price_text="-")
        self.assertEqual(jp.record_to_row(unpriced, "2026-10-14")["status"], "approved")

    def test_a_fixed_day_still_lists_on_the_day(self):
        rec = dict(self.REC, list_text="Oct. 12, 2026 (Sep. 08, 2026)")
        self.assertEqual(jp.record_to_row(rec, "2026-10-11")["status"], "closed")
        self.assertEqual(jp.record_to_row(rec, "2026-10-12")["status"], "listed")
        self.assertEqual(jp.record_to_row(rec, "2026-10-12")["date_precision"], "day")

    def test_a_window_across_new_year(self):
        self.assertEqual(jp.parse_listing_date("Dec. 28, 2026 - Jan. 5, 2027 (Nov. 20, 2026)"),
                         ("2026-12-28", "2026-11-20", "week"))
        self.assertEqual(jp.parse_listing_date("Dec. 17 - 23, 2026 (Nov. 12, 2026)"),
                         ("2026-12-17", "2026-11-12", "week"))


if __name__ == "__main__":
    unittest.main()
