"""pipeline/ipo_src_in.py — India lane (NSE issues + bid details, InvestorGain live GMP) on saved fixtures.

REAL FUNCTIONS UNDER TEST: nse_item_to_row / parse_nse_list (list JSON -> ROW), parse_nse_detail,
issue_split, apply_detail (band, lot, fresh/OFS, books), parse_gmp_cell, parse_date_cell, short_date,
updated_on_iso, parse_name_cell, parse_investorgain (the server-rendered GMP table), norm_name,
merge / attach_tracker / ig_to_row (name + symbol matching), gmp_block, build_trends,
gmp_history_payload, parse_nse_past, registry_from_past, _CookieOpen (Akamai cookie replay) and
fetch() end to end with a fake Http. No network.

Fixtures (tests/fixtures/ipo/), all live replies of 2026-10-13 unless marked:
  in_nse_upcoming.json, in_nse_current.json, in_nse_detail_hdfire.json   06:18 IST, before bidding opened
  in_nse_current_bids.json        12:35 IST, bidding day 1 (numbers arrive as "1.8420492E7" strings)
  in_nse_past_issues.json         22 of the 1,475 rows of /api/public-past-issues (EQ, BE, SME, debt
                                  series, REIT/InvIT, "-" listing dates, a 2016 row)
  in_investorgain_live_gmp.html   06:15 IST page trimmed to the table (16 of 50 rows: U and L statuses)
  in_investorgain_open_rows.html  12:35 IST page: header + 3 rows, two with status O (open)
  in_nse_detail_hdfire_bids.json  13:11 IST, bidding day 1: the first REAL category book (activeCat rows)
  in_nse_detail_loanfront_sme.json  13:11 IST, an SME issue: category sizes are "0", times "0.00" while
                                  bids exist — only the demand graph carries the 0.07x of the whole issue
  in_nse_detail_synthetic_closed.json   SYNTHETIC (says so inside): the live reply's shape with a
                                        closed book; NSE showed no closed issue on the probe day
Tracker tables built by ig_table() below are SYNTHETIC too (same markup) and exist for cases the live
page did not show that day: a negative GMP, a cell with no figure, a closed issue, a duplicate name.
"""
import email.message
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_src_in as m  # noqa: E402

ic.FX_LIVE = False

FIX = Path(__file__).resolve().parent / "fixtures" / "ipo"
TODAY = "2026-10-13"
FETCHED = "2026-10-13T06:20:00+08:00"


def _load(name):
    return json.loads((FIX / name).read_text("utf-8"))


UPCOMING = _load("in_nse_upcoming.json")
CURRENT = _load("in_nse_current.json")
DET_HD = _load("in_nse_detail_hdfire.json")
DET_CLOSED = _load("in_nse_detail_synthetic_closed.json")
DET_HD_BIDS = _load("in_nse_detail_hdfire_bids.json")
DET_SME = _load("in_nse_detail_loanfront_sme.json")
CURRENT_BIDS = _load("in_nse_current_bids.json")
PAST = _load("in_nse_past_issues.json")
IG_HTML = (FIX / "in_investorgain_live_gmp.html").read_text("utf-8")
IG_OPEN_HTML = (FIX / "in_investorgain_open_rows.html").read_text("utf-8")

IG_HEAD = ["Name", "GMP", "Rating", "Sub", "Price (₹)", "IPO Size", "Lot", "Open", "Close", "BoA Dt",
           "Listing", "Updated-On", "Anchor"]


def ig_table(*rows):
    """SYNTHETIC tracker page in the live markup: each row = 13 cell strings (name cell may be HTML)."""
    out = ["<html><body><table id='reportTable'><thead><tr>"]
    out += [f"<th>{h}</th>" for h in IG_HEAD]
    out.append("</tr></thead><tbody>")
    for cells in rows:
        out.append("<tr>" + "".join(f'<td><div class="mono-num">{c}</div></td>' for c in cells) + "</tr>")
    out.append("</tbody></table></body></html>")
    return "".join(out)


def ig_name(name, badge="IPO", letter="U", slug="x"):
    return (f'<a href="/gmp/{slug}-ipo/1/" title="{name}">{name}</a> '
            f'<span class="badge rounded-pill bg-secondary">{badge}</span>'
            f'<span class="badge rounded-pill bg-warning">{letter}</span>')


def by_id(rows):
    return {r["id"]: r for r in rows}


class FakeHttp:
    """Stands in for ipo_common.Http: answers by URL substring and records every call."""

    def __init__(self, routes, fetched_at=FETCHED):
        self.routes = routes
        self.calls = []
        self.fetched_at = fetched_at

    def get(self, url, headers=None, params=None, timeout=25, cache=None, ttl_h=None, encoding=None):
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        self.calls.append(url)
        for needle, reply in self.routes:
            if needle in url:
                if callable(reply):
                    reply = reply(url, sum(1 for c in self.calls if needle in c))
                if isinstance(reply, Exception):
                    raise reply
                status, body = reply
                if not isinstance(body, (bytes, str)):
                    body = json.dumps(body)
                if isinstance(body, str):
                    body = body.encode("utf-8")
                return ic.Resp(status, body, url, {"Content-Type": "text/plain; charset=utf-8"},
                               fetched_at=self.fetched_at)
        return ic.Resp(404, b"", url, fetched_at=self.fetched_at)

    def n(self, needle):
        return sum(1 for c in self.calls if needle in c)


def routes(ig=None, upcoming=None, current=None, past=None, detail=None, home=None):
    def _detail(url, _n):
        return (200, DET_HD) if "symbol=HDFIRE" in url else (404, "")
    return [
        ("investorgain.com", ig if ig is not None else (200, IG_HTML)),
        ("/market-data/all-upcoming-issues-ipo", home if home is not None else (200, "<html>ok</html>")),
        ("/api/all-upcoming-issues", upcoming if upcoming is not None else (200, UPCOMING)),
        ("/api/ipo-current-issue", current if current is not None else (200, CURRENT)),
        ("/api/public-past-issues", past if past is not None else (200, PAST)),
        ("/api/ipo-detail", detail if detail is not None else _detail),
        ("https://www.nseindia.com/", (403, "Access Denied")),
    ]


class _TmpData(unittest.TestCase):
    """Every test that may touch data/ipo runs against a temp dir."""

    def setUp(self):
        self._old = ic.IPO_DIR
        self.tmp = Path(tempfile.mkdtemp(prefix="ipo_in_"))
        ic.set_data_dir(self.tmp)
        m.LAST_RUN.clear()

    def tearDown(self):
        ic.set_data_dir(self._old)
        shutil.rmtree(self.tmp, ignore_errors=True)


# ============================================================================ NSE list JSON -> ROW
class TestNseListMapping(unittest.TestCase):
    def test_upcoming_fixture_maps_every_contract_field(self):
        rows, skipped = m.parse_nse_list(UPCOMING, TODAY)
        self.assertEqual((len(rows), skipped), (3, 0))
        hd, fu, rv = rows
        self.assertEqual((hd["id"], hd["ticker"], hd["tv_symbol"]), ("in:HDFIRE", "HDFIRE", "NSE:HDFIRE"))
        self.assertEqual((hd["market"], hd["cc"], hd["exchange"], hd["board"], hd["currency"]),
                         ("India", "IN", "NSE", "main", "INR"))
        self.assertEqual((hd["status"], hd["status_native"]), ("open", "Active"))
        self.assertEqual((fu["status"], fu["status_native"]), ("approved", "Forthcoming"))
        self.assertEqual((fu["price_lo"], fu["price_hi"]), (275.0, 289.0))        # "Rs.275 to Rs.289"
        self.assertEqual((fu["dates"]["open"], fu["dates"]["close"]), ("2026-10-14", "2026-10-16"))
        self.assertEqual(fu["date_precision"], "day")
        self.assertEqual(fu["shares_offered"], 25527272)
        self.assertEqual(fu["deal_size_lc"], 25527272 * 289.0)
        self.assertIsNone(fu["lot_size"])                     # mainboard list rows carry no lot
        self.assertIsNone(fu["issue_price"])                  # a band is not an issue price
        self.assertEqual(fu["sources"], ["nse"])
        self.assertIn("symbol=FUSIONCX&series=EQ&type=Forthcoming", fu["urls"]["official"])
        self.assertIn("type=Active", hd["urls"]["official"])
        self.assertIsNone(fu["urls"]["tracker"])
        self.assertIsNone(fu["gmp"])                          # NSE never gives a GMP
        self.assertEqual((rv["board"], rv["lot_size"], rv["lot_cost_lc"]), ("sme", 1200, 1200 * 112.0))
        self.assertEqual(rv["sector"], "Industrials")         # keyword map on "Engineering Services"
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])

    def test_current_fixture_sme_issue_is_an_nse_issue_and_empty_book(self):
        rows, skipped = m.parse_nse_list(CURRENT, TODAY, asof=FETCHED)
        self.assertEqual((len(rows), skipped), (2, 0))
        hd, vv = rows
        self.assertIsNone(hd["sub"])                          # 0 shares bid, 0.00 times: no figure yet
        self.assertEqual(CURRENT[1]["isBse"], "1")            # the flag is not the listing venue (NSE Emerge issue)
        self.assertEqual((vv["id"], vv["exchange"], vv["board"]), ("in:LOANFRONT", "NSE", "sme"))
        self.assertEqual(vv["tv_symbol"], "NSE:LOANFRONT")
        self.assertEqual(vv["shares_offered"], 5596000)       # noOfSharesOffered stands in for issueSize
        self.assertEqual((vv["price_lo"], vv["price_hi"], vv["deal_size_lc"]), (None, None, None))
        self.assertEqual(vv["status"], "open")

    def test_total_bid_row_becomes_subscription_with_asof(self):
        item = dict(CURRENT[0], noOfTime="3.41", noOfsharesBid="62814000.0", noOfSharesOffered="18420492")
        row = m.nse_item_to_row(item, TODAY, asof=FETCHED)
        self.assertEqual(row["sub"], {"total": 3.41, "qib": None, "nii": None, "retail": None,
                                      "asof": FETCHED, "source": "NSE", "book": "nse_only"})

    def test_live_bids_fixture_scientific_notation_and_sme_book(self):
        rows, skipped = m.parse_nse_list(CURRENT_BIDS, TODAY, asof="2026-10-13T15:05:45+08:00")
        self.assertEqual((len(rows), skipped), (2, 0))
        hd, vv = rows
        self.assertEqual(hd["sub"], {"total": 1.15, "qib": None, "nii": None, "retail": None,   # "1.1476…"
                                     "asof": "2026-10-13T15:05:45+08:00", "source": "NSE", "book": "nse_only"})
        self.assertEqual(hd["shares_offered"], 18420492)       # issueSize, not the "1.8420492E7" echo
        self.assertEqual((vv["sub"]["total"], vv["exchange"], vv["shares_offered"]), (0.06, "NSE", 5596000))
        for r in rows:
            self.assertEqual(ic.validate_row(r), [])

    def test_bad_records_are_skipped_and_counted_never_raised(self):
        payload = {"data": [None, {}, "junk", {"symbol": ""}, UPCOMING[1],
                            {"companyName": "No Dates Limited", "series": "EQ", "status": "Forthcoming",
                             "issuePrice": "to be announced", "issueSize": "abc"}]}
        rows, skipped = m.parse_nse_list(payload, TODAY)
        self.assertEqual(skipped, 4)
        self.assertEqual([r["id"] for r in rows], ["in:FUSIONCX", "in:no-dates"])
        nd = rows[1]
        self.assertEqual((nd["date_precision"], nd["price_hi"], nd["shares_offered"]), ("tbd", None, None))
        self.assertEqual(ic.validate_row(nd), [])
        self.assertEqual(m.parse_nse_list(None, TODAY), ([], 0))

    def test_status_vocabulary(self):
        cases = {"Active": "open", "Forthcoming": "approved", "Closed": "closed", "Withdrawn": "withdrawn",
                 "Postponed": "postponed", "Listed": "listed", "": None, None: None, "???": None}
        for native, want in cases.items():
            self.assertEqual(m._nse_status(native), want, native)

    def test_a_past_close_date_advances_a_stale_active_status(self):
        row = m.nse_item_to_row(dict(UPCOMING[0]), "2026-10-17")
        self.assertEqual(row["status"], "closed")             # derive_status: close 15-Oct < today


# ============================================================================ NSE detail
class TestNseDetail(unittest.TestCase):
    def test_live_detail_band_lot_face_value_managers(self):
        det = m.parse_nse_detail(DET_HD, fetched_at=FETCHED)
        self.assertEqual((det["price_lo"], det["price_hi"]), (258.0, 271.0))   # "Rs. 258 to Rs. 271 per …"
        self.assertEqual(det["lot_size"], 55)                                  # "55 Equity Shares and in …"
        self.assertEqual(det["face_value"], 5.0)
        self.assertEqual((det["open"], det["close"]), ("2026-10-13", "2026-10-15"))
        self.assertEqual(det["lead_managers"], ["Ambit Private Limited", "Anand Rathi Advisors Limited",
                                                "IIFL Capital Services Limited"])
        self.assertEqual(det["rhp_url"], "https://nsearchives.nseindia.com/content/ipo/RHP_HDFIRE.zip")
        self.assertEqual(det["issue_shares"], 26284500)       # the anchor aside in brackets is ignored
        self.assertEqual(det["fresh_pct"], 0.0)               # offer for sale only
        self.assertIsNone(det["sub"])                         # "Updated as on null", all zero

    def test_apply_detail_lifts_shares_to_the_full_issue(self):
        row = m.parse_nse_list(UPCOMING, TODAY)[0][0]
        self.assertEqual(row["shares_offered"], 18420492)     # list figure = issue minus anchor portion
        m.apply_detail(row, m.parse_nse_detail(DET_HD))
        self.assertEqual(row["shares_offered"], 26284500)
        self.assertEqual(row["deal_size_lc"], 26284500 * 271.0)
        self.assertEqual((row["lot_size"], row["lot_cost_lc"]), (55, 55 * 271.0))
        self.assertEqual(row["fresh_pct"], 0.0)
        self.assertEqual(len(row["lead_managers"]), 3)
        self.assertEqual(ic.validate_row(row), [])

    def test_consolidated_book_wins_and_sub_rows_are_ignored(self):
        det = m.parse_nse_detail(DET_CLOSED)                  # SYNTHETIC fixture
        self.assertEqual(det["sub"], {"total": 92.27, "qib": 182.76, "nii": 93.08, "retail": 40.21,
                                      "asof": "2026-09-29T19:00:00+05:30", "source": "NSE",
                                      "book": "consolidated"})
        self.assertEqual(det["fresh_pct"], 36.23)
        self.assertEqual(det["issue_shares"], 7352941 + 12941176)

    def test_real_day_one_book_by_category(self):
        det = m.parse_nse_detail(DET_HD_BIDS, fetched_at=FETCHED)     # live reply, 13:09 IST on day 1
        # NSE's own rows: QIB 21,340 / 5,242,672 = 0.004x, NII 4.83x, Retail 2.13x, Total 2.10x
        self.assertEqual(det["sub"], {"total": 2.1, "qib": 0.0, "nii": 4.83, "retail": 2.13,
                                      "asof": "2026-10-13T13:09:00+05:30", "source": "NSE",
                                      "book": "consolidated"})

    def test_sme_book_without_category_sizes_is_not_zero_times(self):
        # live SME reply: every category prints offered "0" and times "0.00" although 368,000 shares
        # are bid; 0.00x would be a wrong figure. Only the demand graph has the issue-level multiple.
        det = m.parse_nse_detail(DET_SME, fetched_at=FETCHED)
        self.assertEqual(det["sub"], {"total": 0.07, "qib": None, "nii": None, "retail": None,
                                      "asof": "2026-10-13T13:06:00+05:30", "source": "NSE",
                                      "book": "consolidated"})
        self.assertEqual((det["price_lo"], det["price_hi"], det["lot_size"]), (51.0, 54.0, 2000))
        self.assertEqual(det["fresh_pct"], 100.0)

    def test_zero_category_size_is_a_blank_not_a_ratio(self):
        rows = [{"category": "Qualified Institutional Buyers(QIBs)", "noOfShareOffered": "0",
                 "noOfSharesBid": "0", "noOfTotalMeant": "0.00", "srNo": "1"},
                {"category": "Non Institutional Investors", "noOfShareOffered": "0",
                 "noOfSharesBid": "28000", "noOfTotalMeant": "0.00", "srNo": "2"},
                {"category": "Retail Individual Investors(RIIs)", "noOfShareOffered": "5000",
                 "noOfSharesBid": "0", "noOfTotalMeant": "0.00", "srNo": "3"}]
        sub = m._sub_from_rows(rows, ("noOfShareOffered",), ("noOfSharesBid",), ("noOfTotalMeant",))
        self.assertEqual(sub, {"total": None, "qib": None, "nii": None, "retail": 0.0})   # a real 0.00x stays

    def test_nse_only_book_is_the_fallback_and_takes_the_fetch_time(self):
        d = {k: v for k, v in DET_CLOSED.items() if k != "activeCat"}
        sub = m.parse_nse_detail(d, fetched_at=FETCHED)["sub"]
        self.assertEqual((sub["total"], sub["qib"], sub["nii"], sub["retail"]), (61.86, 115.71, 58.12, 32.4))
        self.assertEqual((sub["book"], sub["asof"], sub["source"]), ("nse_only", FETCHED, "NSE"))

    def test_multiple_is_bids_over_offer_when_the_times_field_is_blank(self):
        d = {"activeCat": {"updateTime": "Updated as on 14-Oct-2026 13:00:00", "dataList": [
            {"category": "Qualified Institutional Buyers(QIBs)", "noOfShareOffered": "1000",
             "noOfSharesBid": "2500", "noOfTotalMeant": "", "srNo": "1"},
            {"category": "Total", "noOfShareOffered": "4000", "noOfSharesBid": "3000", "noOfTotalMeant": "",
             "srNo": None}]}}
        sub = m.parse_nse_detail(d)["sub"]
        self.assertEqual((sub["qib"], sub["total"], sub["nii"]), (2.5, 0.75, None))
        self.assertEqual(sub["asof"], "2026-10-14T13:00:00+05:30")

    def test_lot_regex_variants(self):
        for value, want in (("Bid Lot = 55", 55), ("55 Equity Shares and in multiples thereof", 55),
                            ("Lot size: 1,200 shares", 1200), ("1200", 1200)):
            d = {"issueInfo": {"dataList": [{"title": "Bid Lot", "value": value}]}}
            self.assertEqual(m.parse_nse_detail(d)["lot_size"], want, value)

    def test_garbage_detail_never_raises(self):
        for junk in (None, [], "x", {"issueInfo": None}, {"issueInfo": {"dataList": [None, 3, {}]}},
                     {"bidDetails": "no", "activeCat": []}):
            det = m.parse_nse_detail(junk)
            self.assertIsNone(det["sub"])
            self.assertIsNone(det["price_hi"])


class TestIssueSplit(unittest.TestCase):
    def test_share_counts_amounts_and_single_leg_issues(self):
        both = ("Initial Public offer comprising of Fresh Issue of up to 7,352,941 Equity Shares aggregating "
                "up to Rs. 200 crore and Offer for Sale of up to 12,941,176 Equity Shares aggregating up to "
                "Rs. 352 crore")
        s = m.issue_split(both)
        self.assertEqual((s["shares"], s["fresh_pct"]), (20294117, 36.23))
        amounts = ("Fresh Issue aggregating up to Rs. 500 crore and Offer for Sale of up to 1,000,000 Equity "
                   "Shares aggregating up to Rs. 352.18 crore")
        s = m.issue_split(amounts)                            # one leg has no share count -> rupees
        self.assertEqual((s["shares"], s["fresh_pct"]), (None, 58.67))
        s = m.issue_split("Fresh Issue of 50,00,000 Equity Shares of face value of Rs. 10 each")
        self.assertEqual((s["shares"], s["fresh_pct"]), (5000000, 100.0))    # Indian comma grouping
        s = m.issue_split("Initial Public Offer of 10,362,000 Equity Shares of face value Rs. 10 each")
        self.assertEqual((s["shares"], s["fresh_pct"]), (10362000, None))    # neither word: unknown split
        for empty in (None, "", "Fresh issue and offer for sale"):
            self.assertIsNone(m.issue_split(empty)["fresh_pct"], empty)
        self.assertEqual(m.fresh_pct_from_text(both), 36.23)


# ============================================================================ tracker cell parsers
class TestGmpCell(unittest.TestCase):
    def test_brief_example_cell(self):
        g = m.parse_gmp_cell("₹ 385 (55.00%) 270 ↓ / 385 ↑")
        self.assertEqual(g, {"value": 385.0, "pct": 55.0, "lo": 270.0, "hi": 385.0, "quoted": True})

    def test_negative_premium_ascii_and_unicode_minus(self):
        g = m.parse_gmp_cell("₹ -5 (-1.85%) -8 ↓ / 12 ↑")
        self.assertEqual((g["value"], g["pct"], g["lo"], g["hi"]), (-5.0, -1.85, -8.0, 12.0))
        g = m.parse_gmp_cell("₹ −12 (−4.40%) −12 ↓ / 3 ↑")
        self.assertEqual((g["value"], g["pct"], g["lo"]), (-12.0, -4.4, -12.0))

    def test_cells_without_a_figure_give_no_value(self):
        for cell in ("—", "", "-", "--", None, "n/a", "₹ — (—%)"):
            g = m.parse_gmp_cell(cell)
            self.assertIsNone(g["value"], cell)
            self.assertFalse(g["quoted"], cell)

    def test_double_dash_with_a_zero_percent_is_the_sites_zero(self):
        g = m.parse_gmp_cell("₹ -- (0.00%) 0 ↓ / 37 ↑")       # Runwal Enterprises on the live page
        self.assertEqual((g["value"], g["pct"], g["hi"], g["quoted"]), (0.0, 0.0, 37.0, False))

    def test_decimals_thousands_and_a_missing_percent(self):
        g = m.parse_gmp_cell("₹1.5 (1.83%) 1.50 ↓ / 15 ↑")
        self.assertEqual((g["value"], g["pct"], g["lo"], g["hi"]), (1.5, 1.83, 1.5, 15.0))
        self.assertEqual(m.parse_gmp_cell("₹ 1,250 (12.5%)")["value"], 1250.0)
        g = m.parse_gmp_cell("₹ 182 (-%) 148 ↓ / 182 ↑")       # Jio Platforms: no price yet, so no %
        self.assertEqual((g["value"], g["pct"], g["lo"], g["hi"]), (182.0, None, 148.0, 182.0))


class TestTrackerDates(unittest.TestCase):
    def test_updated_on_to_iso_ist(self):
        self.assertEqual(m.updated_on_iso("12-Oct 15:37", TODAY), "2026-10-12T15:37:00+05:30")
        self.assertEqual(m.updated_on_iso("12-Oct 9:37", TODAY), "2026-10-12T09:37:00+05:30")
        self.assertIsNone(m.updated_on_iso("", TODAY))
        self.assertIsNone(m.updated_on_iso(None, TODAY))
        self.assertIsNone(m.updated_on_iso("garbage", TODAY))

    def test_updated_on_picks_the_year_nearest_to_today(self):
        self.assertEqual(m.updated_on_iso("30-Dec 22:10", "2027-01-02"), "2026-12-30T22:10:00+05:30")
        self.assertEqual(m.updated_on_iso("2-Jan 09:00", "2026-12-30"), "2027-01-02T09:00:00+05:30")

    def test_date_cells_with_and_without_a_gmp_annotation(self):
        self.assertEqual(m.parse_date_cell("15-Oct", TODAY), ("2026-10-15", None))
        self.assertEqual(m.parse_date_cell("5-Oct GMP: 7", TODAY), ("2026-10-05", 7.0))
        self.assertEqual(m.parse_date_cell("12-Oct GMP: -3.5", TODAY), ("2026-10-12", -3.5))
        self.assertEqual(m.parse_date_cell("", TODAY), (None, None))
        self.assertEqual(m.parse_date_cell("31-Feb", TODAY), (None, None))
        self.assertEqual(m.short_date("16-Oct-2026", TODAY), "2026-10-16")


class TestTrackerTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recs, cls.skipped = m.parse_investorgain(IG_HTML, TODAY)
        cls.by = {r["name"]: r for r in cls.recs}

    def test_every_data_row_parses_and_the_repeated_header_is_not_a_row(self):
        self.assertEqual((len(self.recs), self.skipped), (16, 0))
        self.assertNotIn("Name", " ".join(self.by))
        self.assertEqual(self.recs[0]["name"], "Jio Platforms")

    def test_upcoming_mainboard_row(self):
        t = self.by["Tonbo Imaging India"]
        self.assertEqual((t["board"], t["exchange"], t["status_letter"], t["status"], t["status_native"]),
                         ("main", "NSE", "U", "approved", "Upcoming"))
        self.assertEqual((t["gmp_value"], t["gmp_pct"], t["gmp_lo"], t["gmp_hi"]), (425.0, 60.71, 270.0, 425.0))
        self.assertEqual((t["price"], t["size_lc"], t["lot"]), (700.0, 8521800000.0, 21))   # "₹852.18 Cr"
        self.assertEqual(t["dates"], {"open": "2026-10-15", "close": "2026-10-19", "allot": "2026-10-21",
                                      "list": "2026-10-23"})
        self.assertEqual(t["asof"], "2026-10-12T23:37:00+05:30")
        self.assertIs(t["anchor"], True)
        self.assertEqual(t["url"], "https://www.investorgain.com/gmp/tonbo-imaging-india-ipo/2369/")
        self.assertEqual(t["norm"], "tonbo imaging")

    def test_pre_filing_row_with_blank_dates_is_filed(self):
        j = self.by["Jio Platforms"]
        self.assertEqual((j["status_letter"], j["status"]), ("U", "filed"))
        self.assertEqual(j["dates"], {"open": None, "close": None, "allot": None, "list": None})
        self.assertEqual((j["gmp_value"], j["gmp_pct"], j["price"], j["size_lc"], j["lot"]),
                         (182.0, None, None, None, None))

    def test_sme_badges_set_board_and_exchange(self):
        self.assertEqual((self.by["Shellz India"]["board"], self.by["Shellz India"]["exchange"]), ("sme", "BSE"))
        rv = self.by["Ravita Engineering Services"]
        self.assertEqual((rv["board"], rv["exchange"], rv["lot"]), ("sme", "NSE", 1200))   # "1,200"

    def test_listed_rows_behind_cloudflare_email_obfuscation(self):
        rk = self.by["R.K.Fashion Accessories"]               # "L@80.00" arrives as a __cf_email__ link
        self.assertEqual((rk["status_letter"], rk["status"], rk["board"]), ("L", "listed", "sme"))
        self.assertEqual((rk["sub_x"], rk["gmp_value"], rk["anchor"]), (2.7, 1.5, False))
        self.assertEqual(rk["date_gmps"], {"2026-10-05": 7.0, "2026-10-07": 1.5, "2026-10-12": 1.5})
        self.assertEqual(rk["asof"], "2026-10-12T09:37:00+05:30")
        hs = self.by["Himalayan Solar"]                       # plain "L@85 (-17.48%)" in the name cell
        self.assertEqual((hs["status"], hs["gmp_value"], hs["gmp_quoted"], hs["price"]), ("listed", 0.0, False, 103.0))
        self.assertEqual(sum(1 for r in self.recs if r["status"] == "listed"), 8)

    def test_open_status_rows_from_the_midday_page(self):
        recs, skipped = m.parse_investorgain(IG_OPEN_HTML, TODAY)
        self.assertEqual(([r["name"] for r in recs], skipped),
                         (["Fusion CX", "HD Fire Protect", "Vaibhav Vyapaar"], 0))
        fu, hd, vv = recs
        self.assertEqual((fu["status_letter"], fu["status"]), ("U", "approved"))
        self.assertEqual((hd["status_letter"], hd["status"], hd["status_native"]), ("O", "open", "Open"))
        self.assertEqual((hd["gmp_value"], hd["gmp_pct"], hd["asof"]), (86.0, 31.73, "2026-10-13T09:02:00+05:30"))
        self.assertEqual((vv["status"], vv["gmp_value"], vv["gmp_quoted"], vv["board"]), ("open", 0.0, False, "sme"))

    def test_no_rating_and_no_listing_print_leave_the_parser(self):
        for r in self.recs:
            self.assertNotIn("rating", r)                     # the fire column is never read
            self.assertNotIn("listing", r)
            self.assertNotIn("@", r["name"])
        self.assertNotIn(85.0, [v for v in self.by["Himalayan Solar"].values() if isinstance(v, float)])

    def test_synthetic_negative_dash_closed_and_broken_rows(self):
        html = ig_table(
            [ig_name("Weak Deal", letter="O"), "&#8377;<b>-5</b> (-1.85%)<br><small><b>-8 ↓ / 12 ↑</b></small>",
             "x", "0.42x", "270", "&#8377;120.50 Cr", "55", "12-Oct", "14-Oct", "15-Oct", "19-Oct",
             "13-Oct 10:05", "✅"],
            [ig_name("No Quote Co", badge="BSE SME", letter="CT"), "—", "x", "-", "90", "&#8377;18.00 Cr",
             "1,600", "9-Oct", "13-Oct", "14-Oct", "16-Oct", "", "❌"],
            ["only", "two"],
            [ig_name("", letter="U"), "&#8377;<b>4</b> (1%)", "", "", "", "", "", "", "", "", "", "", ""],
            [ig_name("Shut Book", letter="C"), "&#8377;<b>30</b> (10.00%)", "x", "45.1x", "300", "", "49",
             "6-Oct", "8-Oct", "9-Oct", "14-Oct", "12-Oct 21:00", ""])
        recs, skipped = m.parse_investorgain(html, TODAY)
        self.assertEqual(([r["name"] for r in recs], skipped), (["Weak Deal", "No Quote Co", "Shut Book"], 1))
        weak, noq, shut = recs
        self.assertEqual((weak["gmp_value"], weak["gmp_pct"], weak["status"], weak["sub_x"]), (-5.0, -1.85, "open", 0.42))
        self.assertEqual((noq["gmp_value"], noq["status"], noq["asof"], noq["anchor"]), (None, "open", None, False))
        self.assertEqual((noq["board"], noq["exchange"], noq["status_native"]), ("sme", "BSE", "Closing Today"))
        self.assertEqual((shut["status"], shut["size_lc"], shut["anchor"]), ("closed", None, None))

    def test_pages_without_the_table_give_nothing(self):
        for junk in ("", None, "<html><body>blocked</body></html>",
                     "<table><tr><th>Company</th><th>Price</th></tr><tr><td>a</td><td>1</td></tr></table>"):
            self.assertEqual(m.parse_investorgain(junk, TODAY), ([], 0))


# ============================================================================ name matching + merge
class TestNameMatching(unittest.TestCase):
    def test_normalised_names(self):
        same = [("Tonbo Imaging India Limited", "Tonbo Imaging India IPO", "tonbo imaging"),
                ("HD Fire Protect Limited", "HD Fire Protect Ltd.", "hd fire protect"),
                ("Orient Cables (India) Limited", "Orient Cables", "orient cables"),
                ("R K Fashion Accessories Limited", "R.K.Fashion Accessories", "r k fashion accessories"),
                ("M&B Engineering Ltd", "M and B  Engineering  Limited", "m and b engineering"),
                ("The Indian Hotels Company Limited", "Indian Hotels", "indian hotels")]
        for a, b, want in same:
            self.assertEqual((m.norm_name(a), m.norm_name(b)), (want, want))
        self.assertEqual((m.norm_name(None), m.norm_name("  ")), ("", ""))

    def test_fuzzy_prefix_match_is_guarded(self):
        def row(name, open_d=None):
            return {"name": name, "dates": {"open": open_d}}
        rows = {m.norm_name(n): row(n, d) for n, d in (
            ("Tonbo Imaging Technologies Limited", "2026-10-15"), ("Zetwerk Manufacturing Businesses Limited", None),
            ("Acme India Industries Limited", None), ("Acme Universal Safezone Limited", None))}
        self.assertEqual(m._fuzzy_match("tonbo imaging", rows)["name"], "Tonbo Imaging Technologies Limited")
        self.assertEqual(m._fuzzy_match("zetwerk", rows)["name"], "Zetwerk Manufacturing Businesses Limited")
        self.assertIsNone(m._fuzzy_match("tonbo imaging", rows, {"dates": {"open": "2026-11-02"}}))   # other day
        self.assertIsNotNone(m._fuzzy_match("tonbo imaging", rows, {"dates": {"open": "2026-10-15"}}))
        rows["zetwerk manufacturing businesses"]["board"] = "main"
        self.assertIsNone(m._fuzzy_match("zetwerk", rows, {"board": "sme"}))       # other board
        self.assertIsNone(m._fuzzy_match("acme", rows))                           # 4 letters, 2 candidates
        self.assertIsNone(m._fuzzy_match("tonbo retail", rows))
        self.assertIsNone(m._fuzzy_match("", rows))

    def test_merge_attaches_tracker_rows_to_nse_rows_by_name(self):
        nse, _ = m.parse_nse_list(UPCOMING, TODAY)
        recs, _ = m.parse_investorgain(IG_HTML, TODAY)
        rows = m.merge(nse, recs, TODAY, m.build_trends(recs, TODAY, history=[]), {})
        self.assertEqual(len(rows), 3 + 13)                   # 3 matched, 13 tracker-only
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        b = by_id(rows)
        hd = b["in:HDFIRE"]
        self.assertEqual(hd["sources"], ["nse", "investorgain"])
        self.assertEqual((hd["status"], hd["status_native"]), ("open", "Active"))   # tracker's "U" loses
        self.assertEqual((hd["dates"]["allot"], hd["dates"]["list"]), ("2026-10-16", "2026-10-21"))
        self.assertEqual(hd["next_event"], {"what": "close", "date": "2026-10-15"})
        self.assertEqual(hd["deal_size_lc"], 7123100000.0)    # ex-anchor list figure -> tracker's ₹712.31 Cr
        g = hd["gmp"]
        self.assertEqual((g["value"], g["pct"], g["est_list_price"]), (86.0, 31.73, 357.0))   # 271 + 86
        self.assertEqual((g["source"], g["asof"]), ("InvestorGain", "2026-10-12T23:37:00+05:30"))
        self.assertEqual(g["url"], "https://www.investorgain.com/gmp/hd-fire-protect-ipo/1902/")
        self.assertEqual(hd["urls"]["tracker"], g["url"])
        fu = b["in:FUSIONCX"]
        self.assertEqual((fu["lot_size"], fu["lot_cost_lc"]), (51, 51 * 289.0))    # lot from the tracker
        self.assertEqual((fu["shares_offered"], fu["deal_size_lc"]), (25527272, 7020000000.0))   # stated ₹702 Cr,
        #                                     not 25,527,272 × 289 = ₹738 Cr (share count struck at the floor)
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])

    def test_tracker_only_rows_pre_filing_upcoming_and_listed(self):
        recs, _ = m.parse_investorgain(IG_HTML, TODAY)
        b = by_id(m.merge([], recs, TODAY, {}, {}))
        jio = b["in:jio-platforms"]
        self.assertEqual((jio["status"], jio["date_precision"], jio["ticker"], jio["tv_symbol"]),
                         ("filed", "tbd", None, None))
        self.assertEqual((jio["gmp"]["value"], jio["gmp"]["pct"], jio["gmp"]["est_list_price"]), (182.0, None, None))
        self.assertEqual(jio["sources"], ["investorgain"])
        self.assertIsNone(jio["urls"]["official"])
        tonbo = b["in:tonbo-imaging"]
        self.assertEqual((tonbo["status"], tonbo["price_hi"], tonbo["price_lo"], tonbo["issue_price"]),
                         ("approved", 700.0, None, None))
        self.assertEqual((tonbo["lot_cost_lc"], tonbo["deal_size_lc"]), (21 * 700.0, 8521800000.0))
        self.assertEqual(tonbo["next_event"], {"what": "open", "date": "2026-10-15"})
        oc = b["in:orient-cables"]
        self.assertEqual((oc["status"], oc["issue_price"], oc["dates"]["list"]), ("listed", 272.0, "2026-10-05"))
        self.assertEqual(oc["sub"], {"total": 97.28, "qib": None, "nii": None, "retail": None,
                                     "asof": "2026-10-05T09:37:00+05:30", "source": "InvestorGain"})
        self.assertIsNone(oc["listing"])                      # the tracker's "L@…" print is never stored
        self.assertEqual((b["in:shellz"]["exchange"], b["in:shellz"]["board"]), ("BSE", "sme"))

    def test_issue_price_follows_the_status_the_dates_imply(self):
        html = ig_table([ig_name("Late Flip", letter="C"), "&#8377;<b>10</b> (10.00%)", "x", "5.2x", "100", "", "120",
                         "1-Oct", "5-Oct", "6-Oct", "9-Oct", "8-Oct 20:00", ""])
        recs, _ = m.parse_investorgain(html, TODAY)
        row = m.merge([], recs, TODAY, {}, {})[0]             # tracker still says C, listing day has passed
        self.assertEqual((row["status"], row["status_native"], row["issue_price"]), ("listed", "Closed", 100.0))
        self.assertEqual((row["gmp"]["est_list_price"], row["next_event"]), (110.0, None))
        early = m.merge([], recs, "2026-10-05", {}, {})[0]    # on the closing day: closed, price not final
        self.assertEqual((early["status"], early["issue_price"], early["price_hi"]), ("closed", None, 100.0))
        self.assertEqual(early["next_event"], {"what": "close", "date": "2026-10-05"})

    def test_symbol_match_through_the_registry_when_names_differ(self):
        nse, _ = m.parse_nse_list(CURRENT, TODAY)             # "Vaibhav Vyapaar Limited" = LOANFRONT
        html = ig_table([ig_name("LoanFront", badge="BSE SME", letter="O"), "&#8377;<b>6</b> (11.11%)", "x",
                         "1.2x", "54", "&#8377;42.10 Cr", "2,000", "13-Oct", "15-Oct", "16-Oct", "21-Oct",
                         "13-Oct 09:10", "✅"])
        recs, _ = m.parse_investorgain(html, TODAY)
        reg = {"loanfront": {"symbol": "LOANFRONT"}}
        rows = m.merge(nse, recs, TODAY, {}, reg)
        self.assertEqual(len(rows), 2)                        # attached, not appended
        vv = by_id(rows)["in:LOANFRONT"]
        self.assertEqual((vv["gmp"]["value"], vv["gmp"]["pct"], vv["gmp"]["est_list_price"]), (6.0, 11.11, 60.0))
        self.assertEqual((vv["price_hi"], vv["lot_size"], vv["lot_cost_lc"]), (54.0, 2000, 108000.0))
        self.assertEqual(vv["sub"]["source"], "InvestorGain")  # NSE gave no book: the tracker's, labelled

    def test_a_name_listed_twice_is_used_once_and_exchange_conflict_is_noted(self):
        m.LAST_RUN.clear()
        nse, _ = m.parse_nse_list(CURRENT, TODAY)
        row = [ig_name("Vaibhav Vyapaar", badge="BSE SME", letter="O"), "&#8377;<b>2</b> (3.70%)", "", "", "54",
               "", "2,000", "13-Oct", "15-Oct", "", "", "13-Oct 09:10", ""]
        recs, _ = m.parse_investorgain(ig_table(row, row), TODAY)
        rows = m.merge(nse, recs, TODAY, {}, {})
        self.assertEqual(len(rows), 2)
        self.assertEqual(by_id(rows)["in:LOANFRONT"]["exchange"], "NSE")           # an issue on NSE's list is NSE's
        notes = " | ".join(m.LAST_RUN.get("notes", []))
        self.assertIn("tracker badge says BSE SME (NSE kept)", notes)
        self.assertIn("twice", notes)
        m.LAST_RUN.clear()                                    # the live case: badge "NSE SME" — no conflict at all
        agree = [ig_name("Vaibhav Vyapaar", badge="NSE SME", letter="O")] + row[1:]
        rows = m.merge(m.parse_nse_list(CURRENT, TODAY)[0], m.parse_investorgain(ig_table(agree), TODAY)[0], TODAY, {}, {})
        self.assertEqual((by_id(rows)["in:LOANFRONT"]["exchange"], by_id(rows)["in:LOANFRONT"]["tv_symbol"]),
                         ("NSE", "NSE:LOANFRONT"))
        self.assertFalse([n for n in m.LAST_RUN.get("notes", []) if "exchange" in n])


# ============================================================================ GMP block, history, trend
class TestGmpBlockAndTrend(unittest.TestCase):
    def test_gmp_block_fields_and_honesty(self):
        rec = {"gmp_value": 85.0, "gmp_pct": 99.9, "price": 289.0, "asof": "2026-10-12T15:37:00+05:30",
               "url": None, "gmp_quoted": True, "gmp_lo": 60.0, "gmp_hi": 90.0}
        g = m.gmp_block(rec, 289.0, [{"d": "2026-10-12", "v": 85.0}])
        self.assertEqual((g["value"], g["pct"], g["est_list_price"]), (85.0, 29.41, 374.0))   # 85 / 289
        self.assertEqual((g["source"], g["url"], g["asof"]), ("InvestorGain", m.IG_URL, rec["asof"]))
        self.assertEqual(g["trend"], [{"d": "2026-10-12", "v": 85.0}])
        neg = m.gmp_block(dict(rec, gmp_value=-5.0), 270.0, None)
        self.assertEqual((neg["pct"], neg["est_list_price"], neg["trend"]), (-1.85, 265.0, []))
        self.assertIsNone(m.gmp_block(dict(rec, gmp_value=None), 289.0, None))    # never invented
        self.assertRegex(m.gmp_block(dict(rec, asof=None), 289.0, None)["asof"], r"^\d{4}-\d\d-\d\dT.*\+05:30$")
        for bad in ("fair_value", "upside", "consensus", "rating", "target"):
            self.assertNotIn(bad, g)

    def test_blank_updated_on_takes_the_fetch_time(self):
        html = ig_table([ig_name("Stamp Less", letter="O"), "&#8377;<b>12</b> (10.00%)", "x", "", "120", "", "100",
                         "12-Oct", "14-Oct", "", "", "", ""])
        recs, _ = m.parse_investorgain(html, TODAY, fetched_at=FETCHED)
        self.assertEqual(recs[0]["asof"], FETCHED)
        row = m.merge([], recs, TODAY, {}, {})[0]
        self.assertEqual((row["gmp"]["asof"], row["gmp"]["value"], row["gmp"]["est_list_price"]), (FETCHED, 12.0, 132.0))

    def test_rows_the_table_has_no_gmp_for_get_none(self):
        html = ig_table([ig_name("No Quote Co", letter="O"), "—", "x", "-", "90", "&#8377;18.00 Cr", "1,600",
                         "9-Oct", "13-Oct", "14-Oct", "16-Oct", "", ""])
        recs, _ = m.parse_investorgain(html, TODAY)
        row = m.merge([], recs, TODAY, m.build_trends(recs, TODAY, history=[]), {})[0]
        self.assertIsNone(row["gmp"])
        self.assertEqual(m.gmp_history_payload(recs, TODAY)["items"], {})

    def test_history_payload_keeps_one_entry_per_quoted_name(self):
        recs, _ = m.parse_investorgain(IG_HTML, TODAY)
        p = m.gmp_history_payload(recs, TODAY)
        self.assertEqual((p["date"], p["source"], len(p["items"])), (TODAY, "investorgain", 16))
        self.assertEqual(p["items"]["tonbo imaging"], {"name": "Tonbo Imaging India", "value": 425.0, "pct": 60.71,
                                                       "price": 700.0, "status": "U",
                                                       "asof": "2026-10-12T23:37:00+05:30",
                                                       "quotes": {"2026-10-12": 425.0}})

    def test_a_second_run_the_same_day_keeps_the_earlier_quote_day(self):
        recs, _ = m.parse_investorgain(IG_HTML, TODAY)                 # 06:15 run: quotes of 12-Oct
        morning = m.gmp_history_payload(recs, TODAY)
        noon, _ = m.parse_investorgain(IG_OPEN_HTML, TODAY)            # 12:35 run: quotes of 13-Oct
        merged = m.gmp_history_payload(noon, TODAY, prev=morning)
        self.assertEqual(merged["items"]["hd fire protect"]["quotes"], {"2026-10-12": 86.0, "2026-10-13": 86.0})
        self.assertEqual(sorted(merged["items"]), ["fusion cx", "hd fire protect", "vaibhav vyapaar"])
        legacy = {"items": {"fusion cx": {"value": 25.0, "asof": "2026-10-11T22:00:00+05:30"}}}   # file without quotes
        self.assertEqual(m.gmp_history_payload(noon, TODAY, prev=legacy)["items"]["fusion cx"]["quotes"],
                         {"2026-10-11": 25.0, "2026-10-13": 19.0})
        t = m.build_trends(noon, TODAY, history=[(TODAY, merged)])["hd fire protect"]
        self.assertEqual(t, [{"d": "2026-10-12", "v": 86.0}, {"d": "2026-10-13", "v": 86.0}])

    def test_trend_is_dated_by_quote_day_oldest_first(self):
        def day(d, v, asof):
            return (d, {"items": {"tonbo imaging": {"value": v, "asof": asof}}})
        hist = [day("2026-10-10", 380, "2026-10-09T22:40:00+05:30"), day("2026-10-11", 400, "2026-10-10T23:10:00+05:30"),
                day("2026-10-12", 400, "2026-10-10T23:10:00+05:30"),       # tracker did not touch the row
                day("2026-10-13", 410, None)]                              # no stamp: the file's day
        rec = {"norm": "tonbo imaging", "gmp_value": 425.0, "asof": "2026-10-12T23:37:00+05:30", "date_gmps": {}}
        t = m.build_trends([rec], TODAY, history=hist)["tonbo imaging"]
        self.assertEqual(t, [{"d": "2026-10-09", "v": 380.0}, {"d": "2026-10-10", "v": 400.0},
                             {"d": "2026-10-12", "v": 425.0}, {"d": "2026-10-13", "v": 410.0}])

    def test_trend_caps_at_14_points_and_drops_future_days(self):
        hist = [(f"2026-09-{d:02d}", {"items": {"x co": {"value": d, "asof": f"2026-09-{d:02d}T21:00:00+05:30"}}})
                for d in range(1, 31)]
        hist.append(("2026-10-20", {"items": {"x co": {"value": 999, "asof": "2026-10-20T10:00:00+05:30"}}}))
        rec = {"norm": "x co", "gmp_value": 50.0, "asof": "2026-10-13T09:00:00+05:30", "date_gmps": {}}
        t = m.build_trends([rec], TODAY, history=hist)["x co"]
        self.assertEqual(len(t), 14)
        self.assertEqual((t[0], t[-1]), ({"d": "2026-09-18", "v": 18.0}, {"d": TODAY, "v": 50.0}))
        self.assertEqual([p["d"] for p in t], sorted(p["d"] for p in t))

    def test_table_annotations_fill_days_without_a_file_but_never_override_one(self):
        rec = {"norm": "r k", "gmp_value": 1.5, "asof": "2026-10-12T09:37:00+05:30",
               "date_gmps": {"2026-10-05": 7.0, "2026-10-07": 1.5, "2026-10-12": 9.0}}
        hist = [("2026-10-08", {"items": {"r k": {"value": 3.0, "asof": "2026-10-07T20:00:00+05:30"}}}),
                ("bad", None), ("2026-10-09", {"items": {"r k": "junk", "other": {"value": None}}})]
        t = m.build_trends([rec], TODAY, history=hist)["r k"]
        self.assertEqual(t, [{"d": "2026-10-05", "v": 7.0}, {"d": "2026-10-07", "v": 3.0},
                             {"d": "2026-10-12", "v": 1.5}])


# ============================================================================ past issues + registry
class TestPastIssuesAndRegistry(unittest.TestCase):
    def test_past_issues_window_series_and_issue_price(self):
        past, skipped = m.parse_nse_past(PAST, TODAY)
        self.assertEqual(skipped, 0)
        self.assertEqual(sorted(p["symbol"] for p in past.values()), [
            "COREIN", "CUBEINVIT", "ELEVATE", "HIMALAYAN", "MOMSBELIEF", "MONEYVIEW", "NSE", "ORIENTCABL",
            "RKFAL", "RUNWALENTR", "SHAHINVEST", "SRIT", "VNL"])   # no debt series; May-2026, 2024, 2016 rows too old
        oc = past["orient cables"]
        self.assertEqual((oc["symbol"], oc["board"], oc["issue_price"], oc["list"]),
                         ("ORIENTCABL", "main", 272.0, "2026-10-05"))             # issuePrice "   272"
        self.assertEqual((oc["price_lo"], oc["price_hi"], oc["open"], oc["close"]),
                         (258.0, 272.0, "2026-09-25", "2026-09-29"))              # "25-SEP-2026"
        self.assertEqual(past["vishal nirmiti"]["board"], "main")                 # BE = mainboard, trade-for-trade
        self.assertEqual(past["r k fashion accessories"]["board"], "sme")
        nse = past["national stock exchange of"]                                  # closed, listing date "-"
        self.assertEqual((nse["list"], nse["issue_price"], nse["price_hi"], nse["close"]),
                         (None, None, 1785.0, "2026-09-21"))
        rw = past["runwal enterprises"]                                           # issue price above the band
        self.assertEqual((rw["price_lo"], rw["price_hi"], rw["issue_price"]), (290.0, 302.0, 305.0))
        wide, _ = m.parse_nse_past({"data": PAST}, TODAY, window_days=800)
        self.assertIn("vishal mega mart", wide)
        self.assertEqual((wide["bagmane prime office reit"]["board"], wide["cube highways trust"]["board"]),
                         ("main", "main"))                                        # RR / IV unit series
        self.assertEqual(m.parse_nse_past(None, TODAY), ({}, 0))
        self.assertEqual(m.parse_nse_past([None, 7, {"securityType": "EQ", "symbol": "X"}], TODAY), ({}, 3))

    def test_registry_gives_listed_tracker_rows_their_ticker_and_official_terms(self):
        past, _ = m.parse_nse_past(PAST, TODAY)
        reg = m.registry_from_past({}, past, TODAY)
        recs, _ = m.parse_investorgain(IG_HTML, TODAY)
        rows = m.merge([], recs, TODAY, {}, reg)
        b = by_id(rows)
        oc = b["in:ORIENTCABL"]
        self.assertEqual((oc["ticker"], oc["tv_symbol"], oc["exchange"]), ("ORIENTCABL", "NSE:ORIENTCABL", "NSE"))
        self.assertEqual((oc["issue_price"], oc["price_lo"], oc["price_hi"]), (272.0, 258.0, 272.0))
        self.assertEqual(oc["sources"], ["nse", "investorgain"])
        self.assertEqual(oc["name"], "Orient Cables (India) Limited")
        self.assertIn("symbol=ORIENTCABL&series=EQ", oc["urls"]["official"])
        self.assertIsNone(oc["listing"])                      # prices after listing: TradingView only
        self.assertEqual((oc["gmp"]["value"], oc["gmp"]["pct"], oc["gmp"]["est_list_price"]), (110.0, 40.44, 382.0))
        rw = b["in:RUNWALENTR"]                               # GMP is quoted over the issue price (305)
        self.assertEqual((rw["price_hi"], rw["issue_price"], rw["gmp"]["est_list_price"], rw["gmp"]["pct"]),
                         (302.0, 305.0, 305.0, 0.0))
        self.assertEqual(b["in:SHAHINVEST"]["board"], "main")
        self.assertEqual(sorted(r["ticker"] for r in rows if r["ticker"]),
                         ["HIMALAYAN", "MONEYVIEW", "ORIENTCABL", "RKFAL", "RUNWALENTR", "SHAHINVEST"])
        self.assertIsNone(b["in:paramount-syntex"]["ticker"])  # BSE SME: not in NSE's list
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])

    def test_registry_lookup_spelling_variants_ambiguity_and_date_veto(self):
        past, _ = m.parse_nse_past(PAST, TODAY)
        reg = m.registry_from_past({}, past, TODAY)
        self.assertEqual(m.reg_lookup(m.norm_name("Core Integra Consulting"), reg)["symbol"], "COREIN")   # spaces
        self.assertEqual(m.reg_lookup(m.norm_name("SRIT India"), reg)["symbol"], "SRIT")
        self.assertEqual(m.reg_lookup("runwal", reg)["symbol"], "RUNWALENTR")     # one word, ≥5 letters
        self.assertIsNone(m.reg_lookup("runwal", reg, {"dates": {"open": "2026-11-20"}}))    # other opening day
        self.assertEqual(m.reg_lookup("runwal", reg, {"dates": {"open": "2026-09-25"}, "board": "main",
                                                      "exchange": "NSE"})["symbol"], "RUNWALENTR")
        self.assertIsNone(m.reg_lookup("runwal", reg, {"board": "sme"}))          # other board
        self.assertIsNone(m.reg_lookup("himalayan", reg, {"board": "sme", "exchange": "BSE"}))   # BSE SME ≠ NSE SME
        self.assertEqual(m.reg_lookup("himalayan", reg, {"board": "sme", "exchange": "NSE"})["symbol"], "HIMALAYAN")
        self.assertEqual(m.reg_lookup("runwal enterprises", reg, {"board": "sme"})["symbol"], "RUNWALENTR")  # exact
        reg2 = dict(reg, **{"runwal developers": {"symbol": "RUNWALDEV"}})
        self.assertIsNone(m.reg_lookup("runwal", reg2))                           # two candidates
        self.assertEqual(m.reg_lookup("srit", reg)["symbol"], "SRIT")             # exact key
        self.assertIsNone(m.reg_lookup("cube", reg))                              # one word of 4 letters
        self.assertIsNone(m.reg_lookup("", reg))
        self.assertIsNone(m.reg_lookup("anything", {}))

    def test_registry_remembers_live_terms_and_forgets_idle_entries(self):
        rows, _ = m.parse_nse_list(UPCOMING, TODAY)
        rows[0]["sub"] = {"total": 2.0, "source": "NSE"}
        reg = m.update_registry({"gone co": {"symbol": "GONE", "last_seen": "2026-01-01"}}, rows, TODAY)
        self.assertNotIn("gone co", reg)                      # idle > 200 days
        self.assertEqual((reg["hd fire protect"]["symbol"], reg["hd fire protect"]["sub"]["total"]), ("HDFIRE", 2.0))
        self.assertEqual(m.reg_lookup("fusion cx", reg)["symbol"], "FUSIONCX")
        self.assertEqual(m.reg_lookup("ravita engineering", reg)["symbol"], "RAVITA")   # word-prefix
        past, _ = m.parse_nse_past(PAST, TODAY)
        reg = m.registry_from_past(reg, past, TODAY)
        self.assertEqual(reg["hd fire protect"]["price_hi"], 271.0)               # live terms untouched
        self.assertEqual((reg["orient cables"]["exchange"], reg["orient cables"]["issue_price"]), ("NSE", 272.0))


# ============================================================================ cookie replay (Akamai)
class _Reply:
    def __init__(self, cookie=None):
        self.msg = email.message.Message()
        if cookie:
            self.msg["Set-Cookie"] = cookie

    def info(self):
        return self.msg


class TestCookieReplay(unittest.TestCase):
    def test_cookies_from_a_403_handshake_are_sent_on_the_api_call(self):
        seen = []

        def inner(req, timeout=None, context=None):
            seen.append(req.get_header("Cookie"))
            if len(seen) == 1:                                 # the page: Akamai says 403 but sets a cookie
                hdrs = email.message.Message()
                hdrs["Set-Cookie"] = "AKA_A2=A; Path=/; Domain=nseindia.com"
                raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", hdrs, None)
            return _Reply("bm_sv=xyz; Path=/; Domain=nseindia.com")

        opener = m._CookieOpen(inner)
        with self.assertRaises(urllib.error.HTTPError):
            opener(urllib.request.Request("https://www.nseindia.com/"), timeout=5)
        opener(urllib.request.Request("https://www.nseindia.com/api/ipo-current-issue"))
        opener(urllib.request.Request("https://www.nseindia.com/api/all-upcoming-issues?category=ipo"))
        self.assertEqual(seen[0], None)
        self.assertEqual(seen[1], "AKA_A2=A")
        self.assertEqual(sorted(seen[2].split("; ")), ["AKA_A2=A", "bm_sv=xyz"])
        opener.reset()
        opener(urllib.request.Request("https://www.nseindia.com/api/ipo-current-issue"))
        self.assertIsNone(seen[3])

    def test_session_restores_the_shared_opener(self):
        class H:
            _urlopen = staticmethod(lambda req, timeout=None, context=None: _Reply())
        h = H()
        orig = h._urlopen
        with m._NseSession(h) as ses:
            self.assertIsInstance(h._urlopen, m._CookieOpen)
            self.assertIsNotNone(ses.wrapper)
        self.assertIs(h._urlopen, orig)


# ============================================================================ fetch() end to end
class TestFetch(_TmpData):
    def test_contract_and_request_sequence(self):
        self.assertEqual(set(m.SOURCE), {"id", "name", "url", "kind", "markets"})
        self.assertEqual((m.SOURCE["id"], m.SOURCE["kind"], m.SOURCE["markets"]), ("nse", "official", ["India"]))
        self.assertEqual((m.TRACKER["id"], m.TRACKER["kind"]), ("investorgain", "tracker"))
        http = FakeHttp(routes())
        rows = m.fetch(http, TODAY)
        self.assertEqual([c.split("nseindia.com")[-1].split("investorgain.com")[-1] for c in http.calls], [
            "/report/live-ipo-gmp/331/", "/market-data/all-upcoming-issues-ipo",
            "/api/all-upcoming-issues?category=ipo", "/api/ipo-current-issue", "/api/public-past-issues",
            # open books first (mainboard, then SME), then the terms of the forthcoming issues
            "/api/ipo-detail?symbol=HDFIRE&series=EQ", "/api/ipo-detail?symbol=LOANFRONT&series=SME",
            "/api/ipo-detail?symbol=FUSIONCX&series=EQ", "/api/ipo-detail?symbol=RAVITA&series=SME"])
        self.assertEqual(len(rows), 4 + 12)                   # 4 NSE issues, 12 tracker-only names
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])
            self.assertEqual((r["market"], r["cc"], r["currency"]), ("India", "IN", "INR"))
            self.assertIn(r["exchange"], ("NSE", "BSE"))
            self.assertIn(r["board"], ("main", "sme"))
            self.assertIsNone(r["listing"])
            self.assertIsNone(r["deal_size_usd"])             # left to build_ipo
            if r["gmp"]:
                self.assertEqual(r["gmp"]["source"], "InvestorGain")
                self.assertTrue(r["gmp"]["asof"] and r["gmp"]["url"], r["id"])
                self.assertLessEqual(len(r["gmp"]["trend"]), 14)
                base = r["issue_price"] or r["price_hi"]
                if base:
                    self.assertEqual(r["gmp"]["est_list_price"], round(base + r["gmp"]["value"], 2))
                    self.assertEqual(r["gmp"]["pct"], ic.pct(r["gmp"]["value"], base))
            if r["lot_size"] and r["price_hi"]:
                self.assertEqual(r["lot_cost_lc"], r["lot_size"] * r["price_hi"])
        hd = by_id(rows)["in:HDFIRE"]
        self.assertEqual((hd["shares_offered"], hd["fresh_pct"], hd["lot_size"]), (26284500, 0.0, 55))
        self.assertEqual(hd["deal_size_lc"], 26284500 * 271.0)     # agrees with the tracker's ₹712.31 Cr: exact figure kept
        self.assertEqual(hd["sources"], ["nse", "investorgain"])
        self.assertEqual(by_id(rows)["in:LOANFRONT"]["tv_symbol"], "NSE:LOANFRONT")
        run = m.LAST_RUN
        self.assertEqual((run["nse"]["status"], run["nse"]["rows"], run["nse"]["details"],
                          run["nse"]["detail_failures"]), ("ok", 4, 1, 3))
        self.assertEqual((run["investorgain"]["status"], run["investorgain"]["rows"]), ("ok", 16))
        self.assertEqual((run["rows"], run["with_gmp"], run["with_ticker"], run["nse"]["past"]), (16, 16, 10, 13))
        self.assertEqual(by_id(rows)["in:MONEYVIEW"]["tv_symbol"], "NSE:MONEYVIEW")   # symbol via past issues
        self.assertIn("16 rows", m.summary_line())

    def test_history_registry_and_next_day_trend(self):
        m.fetch(FakeHttp(routes()), TODAY)
        hist_file = self.tmp / "history" / "in_gmp" / "20261013.json"
        saved = json.loads(hist_file.read_text("utf-8"))
        self.assertEqual((saved["date"], len(saved["payload"]["items"])), (TODAY, 16))
        reg = json.loads((self.tmp / "in_registry.json").read_text("utf-8"))
        self.assertEqual((reg["hd fire protect"]["symbol"], reg["hd fire protect"]["lot_size"]), ("HDFIRE", 55))
        day2 = IG_HTML.replace("<b>425</b> (60.71%)", "<b>440</b> (62.86%)").replace("12-Oct 23:37", "13-Oct 22:10")
        self.assertNotEqual(day2, IG_HTML)
        rows = m.fetch(FakeHttp(routes(ig=(200, day2)), fetched_at="2026-10-14T06:20:00+08:00"), "2026-10-14")
        g = by_id(rows)["in:tonbo-imaging"]["gmp"]
        self.assertEqual((g["value"], g["pct"], g["est_list_price"], g["asof"]),
                         (440.0, 62.86, 1140.0, "2026-10-13T22:10:00+05:30"))
        self.assertEqual(g["trend"], [{"d": "2026-10-12", "v": 425.0}, {"d": "2026-10-13", "v": 440.0}])
        self.assertTrue((self.tmp / "history" / "in_gmp" / "20261014.json").exists())

    def test_write_history_false_leaves_the_disk_alone(self):
        rows = m.fetch(FakeHttp(routes()), TODAY, write_history=False, max_details=0, use_past=False)
        self.assertEqual(len(rows), 16)
        self.assertEqual(list(self.tmp.rglob("*.json")), [])
        self.assertEqual(by_id(rows)["in:HDFIRE"]["shares_offered"], 18420492)    # no detail call was made

    def test_one_rehandshake_on_403_then_the_run_continues(self):
        def upcoming(_url, n):
            return (403, "Access Denied") if n == 1 else (200, UPCOMING)
        http = FakeHttp(routes(upcoming=upcoming))
        rows = m.fetch(http, TODAY, write_history=False, max_details=0, use_past=False)
        self.assertEqual(http.n("/api/all-upcoming-issues"), 2)
        self.assertEqual(http.calls[3], "https://www.nseindia.com/")              # retry handshake: site root
        self.assertEqual(m.LAST_RUN["nse"]["status"], "ok")
        self.assertEqual(len(rows), 16)
        self.assertTrue(any("re-handshake" in n for n in m.LAST_RUN["notes"]))

    def test_nse_down_keeps_the_tracker_rows_and_spends_one_retry_only(self):
        denied = (403, "Access Denied")
        http = FakeHttp(routes(upcoming=denied, current=denied))
        rows = m.fetch(http, TODAY, write_history=False)
        self.assertEqual(http.n("nseindia.com"), 5)           # page, list, root, list again, other list
        self.assertEqual(http.n("/api/ipo-detail") + http.n("public-past-issues"), 0)
        self.assertEqual(m.LAST_RUN["nse"]["status"], "failed")
        self.assertEqual(len(rows), 16)
        self.assertTrue(all(r["sources"] == ["investorgain"] for r in rows))
        self.assertEqual(sum(1 for r in rows if r["gmp"]), 16)

    def test_tracker_down_keeps_the_nse_rows_without_any_gmp(self):
        rows = m.fetch(FakeHttp(routes(ig=(503, "busy"))), TODAY, write_history=False, use_past=False)
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(r["gmp"] is None for r in rows))
        self.assertEqual(m.LAST_RUN["investorgain"]["error"], "HTTP 503")
        m.fetch(FakeHttp(routes(ig=ic.IpoFetchError("timed out"))), TODAY, write_history=False, use_past=False)
        self.assertIn("timed out", m.LAST_RUN["investorgain"]["error"])

    def test_both_sources_down_raises_so_the_previous_snapshot_is_kept(self):
        denied = (403, "Access Denied")
        with self.assertRaises(ic.IpoFetchError):
            m.fetch(FakeHttp(routes(ig=(200, "<html>blocked</html>"), upcoming=denied, current=denied)), TODAY)
        self.assertEqual(list(self.tmp.rglob("*.json")), [])

    def test_final_book_of_a_closed_issue_is_fetched_once_and_remembered(self):
        ic.atomic_write_json(self.tmp / "in_registry.json", {"orient cables": {
            "symbol": "ORIENTCAB", "name": "Orient Cables (India) Limited", "exchange": "NSE", "board": "main",
            "price_lo": 258.0, "price_hi": 272.0, "lot_size": 55, "last_seen": "2026-09-29"}})
        html = ig_table([ig_name("Orient Cables", letter="C"), "&#8377;<b>85</b> (31.25%)", "x", "97.28x", "272",
                         "&#8377;552.00 Cr", "55", "25-Sep", "29-Sep", "30-Sep", "5-Oct", "29-Sep 21:40", "✅"])

        def detail(url, _n):
            return (200, DET_CLOSED) if "symbol=ORIENTCAB&series=EQ" in url else (404, "")
        r = routes(ig=(200, html), upcoming=(200, []), current=(200, []), detail=detail)
        http = FakeHttp(r)
        rows = m.fetch(http, "2026-09-30", use_past=False)
        self.assertEqual(http.n("/api/ipo-detail"), 1)
        oc = by_id(rows)["in:ORIENTCAB"]
        self.assertEqual((oc["status"], oc["status_native"], oc["tv_symbol"]),
                         ("allotted", "Closed", "NSE:ORIENTCAB"))                 # 30-Sep is the BoA day
        self.assertEqual((oc["sub"]["total"], oc["sub"]["qib"], oc["sub"]["source"], oc["sub"]["book"]),
                         (92.27, 182.76, "NSE", "consolidated"))                  # not the tracker's 97.28
        self.assertEqual((oc["gmp"]["value"], oc["gmp"]["est_list_price"]), (85.0, 357.0))
        self.assertEqual(oc["next_event"], {"what": "allot", "date": "2026-09-30"})
        http2 = FakeHttp(r)
        rows2 = m.fetch(http2, "2026-10-01", use_past=False)
        self.assertEqual(http2.n("/api/ipo-detail"), 0)        # remembered: no second call
        self.assertEqual(by_id(rows2)["in:ORIENTCAB"]["sub"]["total"], 92.27)

    def _archive(self, day, sym, series, payload):
        p = self.tmp / "raw" / "nse" / day / f"detail_{sym}_{series}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload), "utf-8")

    def test_forthcoming_terms_come_from_the_raw_archive_open_books_are_always_fetched(self):
        self._archive("20261012", "FUSIONCX", "EQ", DET_HD)      # yesterday's copy, band already set
        self._archive("20261012", "HDFIRE", "EQ", DET_HD)        # an OPEN issue: its copy is never reused
        self._archive("20261001", "RAVITA", "SME", DET_HD)       # 12 days old: too old, asked again
        http = FakeHttp(routes())
        rows = by_id(m.fetch(http, TODAY, write_history=False, use_past=False))
        details = [c.split("symbol=")[1] for c in http.calls if "/api/ipo-detail" in c]
        self.assertEqual(details, ["HDFIRE&series=EQ", "LOANFRONT&series=SME", "RAVITA&series=SME"])
        fx = rows["in:FUSIONCX"]
        self.assertEqual((fx["price_lo"], fx["price_hi"]), (275.0, 289.0))    # the list's band, not the copy's
        self.assertEqual((fx["lot_size"], fx["lot_cost_lc"]), (55, 55 * 289.0))   # terms from the copy
        self.assertEqual(len(fx["lead_managers"]), 3)
        self.assertIsNone(fx["sub"])
        self.assertEqual((m.LAST_RUN["nse"]["details"], m.LAST_RUN["nse"]["details_reused"]), (1, 1))

    def test_archived_terms_rules(self):
        self.assertIsNone(m._archived_terms("FUSIONCX", "EQ", TODAY))            # nothing on file
        no_band = dict(DET_HD, issueInfo={"dataList": [{"title": "Symbol", "value": "FUSIONCX"}]})
        self._archive("20261012", "FUSIONCX", "EQ", no_band)
        self.assertIsNone(m._archived_terms("FUSIONCX", "EQ", TODAY))            # band not announced: ask again
        self._archive("20261013", "FUSIONCX", "EQ", DET_HD_BIDS)                 # today's copy, book included
        det = m._archived_terms("FUSIONCX", "EQ", TODAY)
        self.assertEqual((det["price_hi"], det["lot_size"], det["sub"]), (271.0, 55, None))
        self.assertIsNone(m._archived_terms("FUSIONCX", "EQ", "2026-10-25"))     # older than a week
        self.assertIsNone(m._archived_terms("FUSIONCX", "EQ", "2026-10-01"))     # copies from the future: ignored
        (self.tmp / "raw" / "nse" / "20261013" / "detail_FUSIONCX_EQ.json").write_text("{not json", "utf-8")
        self.assertIsNone(m._archived_terms("FUSIONCX", "EQ", TODAY))

    def test_detail_budget_caps(self):
        many = [dict(UPCOMING[1], symbol=f"EQ{i}", companyName=f"Mainboard {i} Limited") for i in range(12)]
        many += [dict(UPCOMING[2], symbol=f"SM{i}", companyName=f"Emerge {i} Limited") for i in range(9)]
        http = FakeHttp(routes(ig=(200, ig_table()), upcoming=(200, many), current=(200, [])))
        rows = m.fetch(http, TODAY, write_history=False, use_past=False)
        self.assertEqual(len(rows), 21)
        self.assertEqual(http.n("/api/ipo-detail"), m.MAX_NSE_DETAILS)
        self.assertEqual(sum(1 for c in http.calls if "series=EQ" in c), m.MAX_EQ_DETAILS)
        http = FakeHttp(routes(upcoming=(200, many), current=(200, [])))
        m.fetch(http, TODAY, write_history=False, use_past=False, max_details=2)
        self.assertEqual(http.n("/api/ipo-detail"), 2)


class TestYearlessDatesAroundNewYear(unittest.TestCase):
    """InvestorGain prints '15-Oct' with no year: the year is the one that lands nearest to today."""

    def test_an_issue_that_straddles_new_year(self):
        today = "2026-12-29"                                        # opens this year, lists next year
        self.assertEqual(m.short_date("30-Dec", today), "2026-12-30")
        self.assertEqual(m.short_date("1-Jan", today), "2027-01-01")
        self.assertEqual(m.short_date("6-Jan GMP: 12", today), "2027-01-06")
        today = "2027-01-03"                                        # the same issue seen after midnight
        self.assertEqual(m.short_date("30-Dec", today), "2026-12-30")
        self.assertEqual(m.short_date("1-Jan", today), "2027-01-01")
        self.assertEqual(m.parse_date_cell("28-Dec GMP: 40", today), ("2026-12-28", 40.0))

    def test_a_listing_four_months_back_stays_in_the_past(self):
        self.assertEqual(m.short_date("20-Oct", "2027-02-10"), "2026-10-20")     # not October 2027
        self.assertEqual(m.short_date("15-Mar", "2026-12-20"), "2027-03-15")     # an issue pencilled in ahead

    def test_an_explicit_year_always_wins_and_impossible_days_are_none(self):
        self.assertEqual(m.short_date("16-Oct-2025", "2026-10-13"), "2025-10-16")
        self.assertIsNone(m.short_date("31-Feb", "2026-12-30"))
        self.assertIsNone(m.short_date("31-Feb-2026", "2026-12-30"))
        self.assertEqual(m.short_date("29-Feb", "2028-01-10"), "2028-02-29")     # only in a leap year
        self.assertIsNone(m.short_date("TBA", "2026-10-13"))

    def test_a_row_built_over_new_year_gets_a_coherent_ladder(self):
        rec = {"name": "Year End Tech", "norm": "year end tech", "url": None, "board": "main", "exchange": "NSE",
               "status_letter": "O", "status_native": "Open", "status": "open", "gmp_value": 10.0, "gmp_pct": None,
               "gmp_lo": None, "gmp_hi": None, "gmp_quoted": True, "sub_x": None, "price": 100.0, "size_lc": 5e9,
               "lot": 150, "date_gmps": {}, "asof": "2026-12-30T09:00:00+05:30", "anchor": None,
               "dates": {k: m.short_date(v, "2026-12-30") for k, v in
                         (("open", "29-Dec"), ("close", "31-Dec"), ("allot", "1-Jan"), ("list", "5-Jan"))}}
        row = m.ig_to_row(rec, "2026-12-30")
        d = row["dates"]
        self.assertEqual((d["open"], d["close"], d["allot"], d["list"]),
                         ("2026-12-29", "2026-12-31", "2027-01-01", "2027-01-05"))
        self.assertEqual(row["status"], "open")
        self.assertEqual(ic.validate_row(row), [])
        self.assertEqual(m.ig_to_row(rec, "2027-01-02")["status"], "allotted")


if __name__ == "__main__":
    unittest.main()
