"""pipeline/ipo_src_us.py — United States IPO source (Nasdaq calendar + NYSE IPO Center + SEC EDGAR).

REAL FUNCTIONS UNDER TEST: parse_nasdaq_calendar / nasdaq_status (four tables, range and bucket
parsing, slipped dates, malformed rows), dedupe (two months, withdrawn-then-re-filed), parse_nyse_calendar
/ nyse_status / merge_nyse / nyse_to_row (bucket -> GICS, range, proceeds, bookrunners, range_pos,
week / TBA dates, withdrawn / postponed), parse_nasdaq_overview / apply_overview (lock-up, CIK, mcap),
parse_form_idx / apply_sec_filings (424B4 confirms pricing, RW withdraws, S-1/F-1 add filed rows),
parse_submissions (SIC -> sector, SPAC detection), finalize, and fetch() end to end with a fake Http.
No network: the fixtures under tests/fixtures/ipo/us_* are trimmed copies of the live responses fetched
2026-10-12/13 (Nasdaq calendar 2026-09 + 2026-10 + an empty month, two /overview payloads, the NYSE
calendar, SEC form.20261009.idx cut to 77 lines with one broken row, two submissions JSONs).
"""
import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
import urllib.parse
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_src_us as us  # noqa: E402

ic.FX_LIVE = False

FIX = Path(__file__).resolve().parent / "fixtures" / "ipo"
TODAY = "2026-10-13"


def _load(name):
    return json.loads((FIX / name).read_text("utf-8"))


CAL_OCT = _load("us_nasdaq_cal_2026-10.json")
CAL_SEP = _load("us_nasdaq_cal_2026-09.json")
CAL_EMPTY = _load("us_nasdaq_cal_empty.json")
OV_CTY = _load("us_nasdaq_overview_cty.json")
OV_RTSN = _load("us_nasdaq_overview_rtsn.json")
NYSE = _load("us_nyse_calendar.json")
IDX = (FIX / "us_form.20261009.idx").read_text("latin-1")
SUB_ALLN = _load("us_sec_submissions_alln.json")
SUB_CTY = _load("us_sec_submissions_cty.json")


def _by_ticker(rows):
    return {r["ticker"]: r for r in rows if r.get("ticker")}


def _by_name(rows):
    return {us.norm_name(r["name"]): r for r in rows}


def _nasdaq_rows(today=TODAY):
    rows = us.parse_nasdaq_calendar(CAL_OCT, today) + us.parse_nasdaq_calendar(CAL_SEP, today)
    return us.dedupe(rows)


def _calendar_rows(today=TODAY):
    return us.merge_nyse(_nasdaq_rows(today), us.parse_nyse_calendar(NYSE), today)


def _cal(priced=None, upcoming=None, filed=None, withdrawn=None):
    """A minimal calendar envelope in the live shape."""
    return {"data": {"priced": {"rows": priced}, "upcoming": {"upcomingTable": {"rows": upcoming}},
                     "filed": {"rows": filed}, "withdrawn": {"rows": withdrawn}}}


# ============================================================================ helpers
class TestHelpers(unittest.TestCase):
    def test_source_contract(self):
        for k in ("id", "name", "url", "kind", "markets"):
            self.assertIn(k, us.SOURCE)
        self.assertEqual(us.SOURCE["id"], "nasdaq")
        self.assertEqual(us.SOURCE["markets"], ["United States"])
        self.assertEqual([s["id"] for s in us.SUB_SOURCES], ["nasdaq", "nyse", "sec"])
        self.assertEqual([s["kind"] for s in us.SUB_SOURCES], ["exchange_calendar", "exchange_calendar", "official"])

    def test_norm_name_equates_calendar_and_edgar_spellings(self):
        self.assertEqual(us.norm_name("CITY THERAPEUTICS, INC."), us.norm_name("City Therapeutics, Inc"))
        self.assertEqual(us.norm_name("Simwon America Corp."), us.norm_name("Simwon America Corp"))
        self.assertEqual(us.norm_name("PBT Land & Minerals, Inc."), "pbt land and minerals")
        self.assertEqual(us.norm_name(None), "")

    def test_expected_date_day_week_tba(self):
        self.assertEqual(us.expected_date("10/14/2026"), ("2026-10-14", "day"))
        self.assertEqual(us.expected_date("w/k of 10/19/2026"), ("2026-10-19", "week"))
        self.assertEqual(us.expected_date("Week of Oct 19, 2026"), ("2026-10-19", "week"))
        self.assertEqual(us.expected_date("TBA"), (None, "tbd"))
        self.assertEqual(us.expected_date(None), (None, "tbd"))
        self.assertEqual(us.expected_date("soon"), (None, "tbd"))

    def test_months_and_business_days(self):
        self.assertEqual(us._months("2026-10-13"), ["2026-10", "2026-09"])
        self.assertEqual(us._months("2027-01-02"), ["2027-01", "2026-12"])
        # Tuesday 13 Oct -> Mon 12, Fri 9, Thu 8, Wed 7, Tue 6 (the weekend is skipped)
        self.assertEqual(us._business_days("2026-10-13", 5),
                         ["20261012", "20261009", "20261008", "20261007", "20261006"])

    def test_spac_detection_by_name(self):
        for name in ("Pine Tree Acquisition Corp.", "Elevation Acquisition Group Inc.",
                     "Lower Cross Acquisitions Corp", "Oceanhawk Acquisition II Corp.",
                     "SPACCircle Acquisition Corp.", "Football Manager SPAC Inc.", "POP GLOBAL ACQUISITION Ltd"):
            self.assertTrue(us._spac_name(name), name)
        for name in ("SpaceX Corp", "SPACE LABS INC", "Oura Inc.", "Simwon America Corp.", None, ""):
            self.assertFalse(us._spac_name(name), name)

    def test_board_is_inside_the_spec_enum(self):
        self.assertEqual([us._board(e) for e in ("NASDAQ", "NYSE", "AMEX", None, "OTC")],
                         ["main", "main", "main", None, None])

    def test_band_deal_is_shares_times_midpoint(self):
        self.assertEqual(us._band_deal(9722222, 17.0, 19.0), 174999996.0)
        self.assertIsNone(us._band_deal(None, 17.0, 19.0))
        self.assertIsNone(us._band_deal(1000, None, 19.0))

    def test_sec_filing_url(self):
        self.assertEqual(us._sec_filing_url("edgar/data/2002988/0001213900-26-108587.txt"),
                         "https://www.sec.gov/Archives/edgar/data/2002988/000121390026108587/"
                         "0001213900-26-108587-index.htm")
        self.assertIsNone(us._sec_filing_url("nonsense"))


# ============================================================================ (a) Nasdaq calendar
class TestNasdaqCalendar(unittest.TestCase):
    def setUp(self):
        self.run = us._new_run()
        self.rows = us.parse_nasdaq_calendar(CAL_OCT, TODAY, self.run)
        self.t = _by_ticker(self.rows)

    def test_four_tables_become_rows(self):
        self.assertEqual(len(self.rows), 25)                       # 5 priced + 2 upcoming + 16 filed + 2 withdrawn
        self.assertEqual(Counter(r["status"] for r in self.rows),
                         Counter({"listed": 5, "approved": 2, "filed": 16, "withdrawn": 2}))
        self.assertEqual(self.run["skipped"], 0)
        self.assertEqual(len(us.parse_nasdaq_calendar(CAL_SEP, TODAY)), 62)   # 11 + 0 + 42 + 9

    def test_empty_month_and_garbage_never_raise(self):
        run = us._new_run()
        self.assertEqual(us.parse_nasdaq_calendar(CAL_EMPTY, TODAY, run), [])
        self.assertEqual(run["skipped"], 0)
        for junk in (None, {}, {"data": None}, {"data": {"priced": "x"}}, "{not json", [1, 2]):
            self.assertEqual(us.parse_nasdaq_calendar(junk, TODAY, run), [], junk)

    def test_status_mapping(self):
        self.assertEqual(us.nasdaq_status("priced", "2026-10-09", "2026-10-13"), ("listed", "Priced"))
        self.assertEqual(us.nasdaq_status("priced", "2026-10-13", "2026-10-13"), ("closed", "Priced"))
        self.assertEqual(us.nasdaq_status("priced", None, "2026-10-13"), ("closed", "Priced"))
        self.assertEqual(us.nasdaq_status("upcoming", None, TODAY), ("approved", "Upcoming"))
        self.assertEqual(us.nasdaq_status("filed", None, TODAY), ("filed", "Filed"))
        self.assertEqual(us.nasdaq_status("withdrawn", None, TODAY), ("withdrawn", "Withdrawn"))

    def test_priced_row(self):
        r = self.t["RTSN"]
        self.assertEqual((r["id"], r["name"]), ("us:RTSN", "Retension Pharmaceuticals, Inc."))
        self.assertEqual((r["market"], r["cc"], r["currency"]), ("United States", "US", "USD"))
        self.assertEqual((r["exchange"], r["board"], r["tv_symbol"]), ("NASDAQ", "main", "NASDAQ:RTSN"))
        self.assertEqual((r["status"], r["status_native"], r["date_precision"]), ("listed", "Priced", "day"))
        self.assertEqual((r["dates"]["priced"], r["dates"]["list"]), ("2026-10-09", "2026-10-09"))
        self.assertEqual((r["issue_price"], r["price_lo"], r["price_hi"]), (12.0, None, None))
        self.assertEqual((r["shares_offered"], r["deal_size_lc"], r["deal_size_usd"], r["size_bucket"]),
                         (3750000, 45000000.0, 45000000.0, "micro"))
        self.assertEqual(r["sources"], ["nasdaq"])
        self.assertIn("dealId=1278671-119418", r["urls"]["official"])
        self.assertIsNone(r["listing"])                            # post-listing prices are TradingView's job

    def test_priced_today_stays_closed(self):
        r = _by_ticker(us.parse_nasdaq_calendar(CAL_OCT, "2026-10-09"))["RTSN"]
        self.assertEqual(r["status"], "closed")
        self.assertEqual((r["dates"]["priced"], r["dates"]["list"]), ("2026-10-09", None))

    def test_priced_without_price_keeps_nulls(self):
        r = _by_ticker(us.parse_nasdaq_calendar(CAL_SEP, TODAY))["RZAI"]      # proposedSharePrice null, value ""
        self.assertEqual((r["issue_price"], r["deal_size_lc"], r["size_bucket"]), (None, None, None))
        self.assertEqual((r["status"], r["shares_offered"]), ("listed", 13878565))

    def test_size_buckets(self):
        sep = _by_ticker(us.parse_nasdaq_calendar(CAL_SEP, TODAY))
        self.assertEqual(self.t["CHWM"]["size_bucket"], "micro")           # $3.5M
        self.assertEqual(self.t["PORTU"]["size_bucket"], "small")          # $200M
        self.assertEqual(sep["ACCV"]["size_bucket"], "mid")                # $540M
        self.assertEqual(sep["OURA"]["size_bucket"], "large")              # $2.53B registered
        self.assertEqual(sep["YHTE"]["deal_size_lc"], 43125000.0)          # "$43,125,000.00"

    def test_upcoming_row_range_and_band_midpoint_size(self):
        r = self.t["CTY"]
        self.assertEqual((r["status"], r["status_native"], r["date_precision"]), ("approved", "Upcoming", "day"))
        self.assertEqual((r["price_lo"], r["price_hi"], r["issue_price"]), (17.0, 19.0, None))
        self.assertEqual(r["dates"]["priced"], "2026-10-16")
        self.assertIsNone(r["dates"]["list"])
        # the feed quotes $212,430,545 = band top x shares incl. shoe; the row carries shares x midpoint
        self.assertEqual((r["shares_offered"], r["deal_size_lc"], r["size_bucket"]), (9722222, 174999996.0, "small"))
        self.assertEqual(self.t["IAM"]["dates"]["priced"], "2026-10-15")

    def test_slipped_expected_date_is_dropped_not_faked(self):
        ok = _by_ticker(us.parse_nasdaq_calendar(CAL_OCT, "2026-10-17"))["CTY"]     # one day of grace (SGT vs ET)
        self.assertEqual((ok["dates"]["priced"], ok["date_precision"]), ("2026-10-16", "day"))
        late = _by_ticker(us.parse_nasdaq_calendar(CAL_OCT, "2026-10-20"))["CTY"]
        self.assertEqual((late["dates"]["priced"], late["date_precision"], late["status"]), (None, "tbd", "approved"))
        self.assertIn("passed", late["status_native"])

    def test_filed_row(self):
        r = self.t["BBTX"]
        self.assertEqual((r["status"], r["date_precision"], r["dates"]["filed"]), ("filed", "tbd", "2026-10-09"))
        self.assertEqual((r["deal_size_lc"], r["exchange"], r["tv_symbol"], r["board"]), (100000000.0, None, None, None))
        self.assertIsNone(self.t["FFLY"]["deal_size_lc"])          # dollarValueOfSharesOffered ""

    def test_withdrawn_row_without_ticker(self):
        r = _by_name(self.rows)["siyata ptt"]
        self.assertEqual((r["id"], r["ticker"], r["status"]), ("us:_siyata_ptt", None, "withdrawn"))
        self.assertEqual((r["status_native"], r["dates"]["filed"]), ("Withdrawn 2026-10-07", "2026-08-06"))
        self.assertEqual(r["shares_offered"], 6112327)

    def test_exchange_mapping(self):
        self.assertEqual(self.t["TRXB"]["exchange"], "NASDAQ")     # 'NASDAQ Global Select'
        self.assertEqual(self.t["CHWM"]["exchange"], "NASDAQ")     # 'NASDAQ Capital'
        self.assertEqual((self.t["PORTU"]["exchange"], self.t["PORTU"]["tv_symbol"]), ("NYSE", "NYSE:PORTU"))
        rows = us.parse_nasdaq_calendar(_cal(priced=[{
            "dealID": "1-1", "proposedTickerSymbol": "XYZ", "companyName": "Xyz Mining Corp",
            "proposedExchange": "NYSE American", "proposedSharePrice": "4.00", "sharesOffered": "1,000,000",
            "pricedDate": "10/01/2026", "dollarValueOfSharesOffered": "$4,000,000"}]), TODAY)
        self.assertEqual((rows[0]["exchange"], rows[0]["tv_symbol"], rows[0]["board"]), ("AMEX", "AMEX:XYZ", "main"))

    def test_spac_rows_flagged(self):
        self.assertTrue(self.t["PAXGU"]["is_spac"])
        self.assertTrue(self.t["TCAA"]["is_spac"])
        self.assertFalse(self.t["RTSN"]["is_spac"])
        self.assertFalse(self.t["OPAY"]["is_spac"])

    def test_malformed_rows_are_skipped_and_counted(self):
        run = us._new_run()
        payload = _cal(priced=[{"dealID": "9-9", "proposedTickerSymbol": "OK", "companyName": "Ok Corp",
                                "proposedExchange": "NYSE", "proposedSharePrice": "abc", "sharesOffered": None,
                                "pricedDate": "garbage", "dollarValueOfSharesOffered": None},
                               {"dealID": "9-8", "companyName": "   "}, "not-a-dict", None],
                       filed=[{"companyName": None}])
        rows = us.parse_nasdaq_calendar(payload, TODAY, run)
        self.assertEqual([r["name"] for r in rows], ["Ok Corp"])
        self.assertEqual(run["skipped"], 2)                        # blank name + null name (non-dicts dropped silently)
        r = rows[0]
        self.assertEqual((r["status"], r["issue_price"], r["dates"]["priced"], r["date_precision"]),
                         ("closed", None, None, "tbd"))
        self.assertEqual(ic.validate_row(us.strip_private([r])[0]), [])


# ============================================================================ dedupe inside the module
class TestDedupe(unittest.TestCase):
    def setUp(self):
        self.raw = us.parse_nasdaq_calendar(CAL_OCT, TODAY) + us.parse_nasdaq_calendar(CAL_SEP, TODAY)
        self.rows = us.dedupe(self.raw)
        self.t = _by_ticker(self.rows)

    def test_two_months_collapse_on_deal_id(self):
        self.assertEqual(len(self.raw), 87)
        self.assertEqual(len(self.rows), 79)
        ids = [r["id"] for r in self.rows]
        self.assertEqual(len(ids), len(set(ids)))
        names = [us.norm_name(r["name"]) for r in self.rows]
        self.assertEqual(len(names), len(set(names)))

    def test_advanced_status_wins_and_filed_date_is_donated(self):
        cty = self.t["CTY"]                                         # October upcoming + September filed
        self.assertEqual((cty["status"], cty["dates"]["filed"], cty["dates"]["priced"]),
                         ("approved", "2026-09-24", "2026-10-16"))
        self.assertEqual(cty["deal_size_lc"], 174999996.0)          # the filed row's $212M does not overwrite
        rtsn = self.t["RTSN"]                                       # October priced + September filed
        self.assertEqual((rtsn["status"], rtsn["dates"]["filed"], rtsn["dates"]["list"]),
                         ("listed", "2026-09-18", "2026-10-09"))

    def test_withdrawn_then_refiled_deal_is_live(self):
        # New Iceland Arctic: deal …-119286 filed 4 Sep, withdrawn 5 Oct; deal …-119568 (NIAAU) filed 5 Oct
        hits = [r for r in self.rows if "new iceland" in us.norm_name(r["name"])]
        self.assertEqual(len(hits), 1)
        r = hits[0]
        self.assertEqual((r["ticker"], r["status"], r["dates"]["filed"], r["deal_size_lc"]),
                         ("NIAAU", "filed", "2026-10-05", 115000000.0))
        self.assertIsNone(r["shares_offered"])                      # the dead deal's 12.5M shares are not inherited

    def test_withdrawal_wins_without_a_later_filing(self):
        filed = {"dealID": "7-1", "proposedTickerSymbol": "DEAD", "companyName": "Dead Deal Inc.",
                 "filedDate": "8/03/2026", "dollarValueOfSharesOffered": "$20,000,000"}
        gone = {"dealID": "7-1", "proposedTickerSymbol": None, "companyName": "Dead Deal Inc.",
                "sharesOffered": "2,000,000", "filedDate": "8/03/2026", "dollarValueOfSharesOffered": "",
                "withdrawDate": "10/02/2026"}
        for order in ((filed, gone), (gone, filed)):
            rows = us.parse_nasdaq_calendar(_cal(filed=[order[0]] if order[0] is filed else [filed],
                                                 withdrawn=[gone]), TODAY)
            out = us.dedupe(rows if order[0] is filed else list(reversed(rows)))
            self.assertEqual(len(out), 1)
            self.assertEqual((out[0]["status"], out[0]["ticker"], out[0]["deal_size_lc"], out[0]["shares_offered"]),
                             ("withdrawn", "DEAD", 20000000.0, 2000000))
            self.assertEqual(out[0]["id"], "us:DEAD")

    def test_refile_rule_needs_different_deal_ids_and_dates(self):
        a = us.parse_nasdaq_calendar(_cal(filed=[{"dealID": "5-2", "proposedTickerSymbol": "RFL",
                                                  "companyName": "Refile Co", "filedDate": "9/01/2026",
                                                  "dollarValueOfSharesOffered": "$10,000,000"}],
                                          withdrawn=[{"dealID": "5-1", "companyName": "Refile Co",
                                                      "filedDate": "1/05/2026", "withdrawDate": "9/20/2026"}]), TODAY)
        out = us.dedupe(a)                                          # filed 1 Sep is BEFORE the 20 Sep withdrawal
        self.assertEqual((len(out), out[0]["status"]), (1, "withdrawn"))


# ============================================================================ (b) NYSE IPO Center
class TestNyseParse(unittest.TestCase):
    def setUp(self):
        self.run = us._new_run()
        self.recs = us.parse_nyse_calendar(NYSE, self.run)
        self.s = {r["symbol"]: r for r in self.recs}

    def test_records(self):
        self.assertEqual(len(self.recs), 8)
        self.assertEqual(self.run["skipped"], 0)
        self.assertEqual(Counter(r["status"] for r in self.recs), Counter({"priced": 2, "approved": 5, "filed": 1}))

    def test_priced_record_fields(self):
        r = self.s["TRXB"]
        self.assertEqual((r["name"], r["exchange"], r["bucket"]), ("TRex Bio, Inc.", "NASDAQ", "Healthcare"))
        self.assertEqual((r["price_lo"], r["price_hi"], r["offer_px"], r["range_pos"]), (14.0, 16.0, 14.0, "within"))
        self.assertEqual((r["price_dt"], r["filed_dt"], r["expected"]), ("2026-10-08", "2026-09-18", "2026-10-08"))
        self.assertEqual((r["shares_filed"], r["shares_offered"]), (8333334, 8333334))
        self.assertEqual((r["proceeds_filed"], r["proceeds_offer"]), (143750010.0, 116666676.0))
        self.assertEqual(r["lead_managers"],
                         ["J.P. Morgan", "Evercore ISI", "Cantor Fitzgerald", "Stifel", "Wedbush"])
        self.assertIsNone(r["withdrawn_dt"])                        # the -62135596800000 sentinel is "no date"

    def test_expected_record_nulls_and_padding(self):
        r = self.s["IAM"]
        self.assertEqual((r["status"], r["expected"], r["expected_precision"]), ("approved", "2026-10-14", "day"))
        self.assertEqual((r["offer_px"], r["shares_offered"], r["proceeds_offer"], r["price_dt"]), (None, None, None, None))
        self.assertIsNone(r["range_pos"])                           # 'N/A'
        self.assertEqual(self.s["RTSN"]["lead_managers"], ["Leerink Partners", "Guggenheim", "Oppenheimer"])  # 'LEER      , …'
        self.assertEqual((self.s["MDAT"]["expected"], self.s["MDAT"]["expected_precision"]), ("2026-10-19", "week"))
        self.assertEqual((self.s["SWA"]["expected"], self.s["SWA"]["expected_precision"]), (None, "tbd"))
        self.assertEqual((self.s["BIAI"]["price_lo"], self.s["BIAI"]["price_hi"]), (7.0, 7.0))

    def test_status_mapping(self):
        self.assertEqual(us.nyse_status("Priced", "P"), ("priced", "Priced"))
        self.assertEqual(us.nyse_status("Expected", "E"), ("approved", "Expected"))
        self.assertEqual(us.nyse_status("Filed", "F"), ("filed", "Filed"))
        self.assertEqual(us.nyse_status("Withdrawn", "W")[0], "withdrawn")
        self.assertEqual(us.nyse_status("Expected", "E", "Postponed")[0], "postponed")
        self.assertEqual(us.nyse_status(None, None, None, "2026-10-01"), ("withdrawn", "Withdrawn"))
        self.assertEqual(us.nyse_status("Something new", "Z"), (None, "Something new"))

    def test_bucket_to_gics(self):
        want = {"Healthcare": "Health Care", "Technology": "Information Technology",
                "Consumer Goods": "Consumer Staples", "Consumer Services": "Consumer Discretionary",
                "Financials": "Financials", "Energy": "Energy", "Industrials": "Industrials"}
        for bucket, sector in want.items():
            self.assertEqual(ic.gics(nyse_bucket=bucket), sector, bucket)
        self.assertEqual(ic.gics(nyse_bucket="Never Seen"), "Other")

    def test_malformed_entries_skipped(self):
        run = us._new_run()
        recs = us.parse_nyse_calendar({"calendarList": [{"issuer_nm": ""}, "x", None,
                                                        {"issuer_nm": "Good Co", "symbol": "GOOD"}]}, run)
        self.assertEqual([r["name"] for r in recs], ["Good Co"])
        self.assertEqual(run["skipped"], 3)
        self.assertEqual(us.parse_nyse_calendar({"nope": 1}, run), [])
        self.assertEqual(us.parse_nyse_calendar(None, run), [])


class TestNyseMerge(unittest.TestCase):
    def setUp(self):
        self.rows = _calendar_rows()
        self.t = _by_ticker(self.rows)

    def test_counts_and_sources(self):
        self.assertEqual(len(self.rows), 81)                        # 79 Nasdaq + MDAT + BIAI (NYSE-only)
        self.assertEqual(Counter(tuple(r["sources"]) for r in self.rows),
                         Counter({("nasdaq",): 73, ("nasdaq", "nyse"): 6, ("nyse",): 2}))

    def test_priced_merge_by_symbol(self):
        r = self.t["RTSN"]
        self.assertEqual((r["price_lo"], r["price_hi"], r["issue_price"], r["range_pos"]), (11.0, 13.0, 12.0, "within"))
        self.assertEqual((r["sector"], r["industry"]), ("Health Care", "Healthcare"))
        self.assertEqual(r["lead_managers"], ["Leerink Partners", "Guggenheim", "Oppenheimer"])
        # NYSE price_dt = pricing evening; Nasdaq pricedDate = first trade
        self.assertEqual((r["dates"]["priced"], r["dates"]["list"], r["dates"]["filed"]),
                         ("2026-10-08", "2026-10-09", "2026-09-18"))
        self.assertEqual((r["status"], r["deal_size_lc"], r["shares_offered"]), ("listed", 45000000.0, 3750000))

    def test_upcoming_merge_keeps_nasdaq_terms(self):
        r = self.t["CTY"]                                           # NYSE spells it 'City Therapeutics, Inc.'
        self.assertEqual((r["status"], r["dates"]["priced"], r["date_precision"]), ("approved", "2026-10-16", "day"))
        self.assertEqual((r["price_lo"], r["price_hi"], r["deal_size_lc"]), (17.0, 19.0, 174999996.0))
        self.assertEqual(r["lead_managers"], ["Goldman Sachs", "Jefferies", "Stifel", "Oppenheimer"])
        self.assertEqual(r["sector"], "Health Care")
        self.assertIsNone(r["range_pos"])

    def test_filed_row_advances_to_approved_with_week_precision(self):
        r = self.t["YHTE"]                                          # Nasdaq 'filed' 30 Sep, NYSE 'Expected w/k of 10/26'
        self.assertEqual((r["status"], r["status_native"], r["date_precision"]), ("approved", "Expected", "week"))
        self.assertEqual((r["dates"]["filed"], r["dates"]["priced"]), ("2026-09-30", "2026-10-26"))
        self.assertEqual((r["exchange"], r["board"], r["tv_symbol"]), ("NASDAQ", "main", "NASDAQ:YHTE"))
        self.assertEqual((r["price_lo"], r["price_hi"], r["shares_offered"], r["deal_size_lc"], r["size_bucket"]),
                         (4.0, 6.0, 6250000, 31250000.0, "micro"))  # was the registered $43.1M
        self.assertEqual(r["sector"], "Information Technology")

    def test_filed_row_stays_filed_on_tba_and_takes_the_range(self):
        r = self.t["SWA"]
        self.assertEqual((r["status"], r["date_precision"], r["dates"]["priced"]), ("filed", "tbd", None))
        self.assertEqual((r["price_lo"], r["price_hi"], r["deal_size_lc"]), (18.0, 22.0, 50000000.0))
        self.assertEqual((r["sector"], r["industry"]), ("Consumer Staples", "Consumer Goods"))
        self.assertEqual(r["lead_managers"], ["WallachBeth Capital"])

    def test_nyse_only_record_becomes_a_row(self):
        r = self.t["MDAT"]
        self.assertEqual((r["id"], r["sources"], r["status"], r["date_precision"]), ("us:MDAT", ["nyse"], "approved", "week"))
        self.assertEqual((r["dates"]["filed"], r["dates"]["priced"]), ("2026-05-13", "2026-10-19"))
        self.assertEqual((r["price_lo"], r["price_hi"], r["shares_offered"], r["deal_size_lc"]),
                         (4.0, 5.0, 6250000, 28125000.0))
        self.assertEqual((r["exchange"], r["board"], r["tv_symbol"], r["currency"]), ("NASDAQ", "main", "NASDAQ:MDAT", "USD"))
        self.assertEqual(r["urls"]["official"], "https://www.nyse.com/ipo-center/filings")

    def test_nyse_only_priced_record(self):
        rec = dict(us.parse_nyse_calendar(NYSE)[0], symbol="SOLO", name="Solo Priced Inc.", exchange="NYSE")
        row = us.nyse_to_row(rec, TODAY)                            # priced Thu 8 Oct -> first trade Fri 9 Oct
        self.assertEqual((row["status"], row["dates"]["priced"], row["dates"]["list"]),
                         ("listed", "2026-10-08", "2026-10-09"))
        self.assertEqual((row["issue_price"], row["deal_size_lc"], row["range_pos"], row["tv_symbol"]),
                         (14.0, 116666676.0, "within", "NYSE:SOLO"))
        same_day = us.nyse_to_row(rec, "2026-10-09")                # first-trade day itself: not yet 'listed'
        self.assertEqual((same_day["status"], same_day["dates"]["list"]), ("closed", None))
        fri = us.nyse_to_row(dict(rec, price_dt="2026-10-09"), "2026-10-13")   # Friday pricing -> Monday trade
        self.assertEqual(fri["dates"]["list"], "2026-10-12")

    def test_postponed_and_withdrawn_flags(self):
        base = json.loads(json.dumps(NYSE))
        for item in base["calendarList"]:
            if item["symbol"] == "IAM":
                item["withdrawn_postponed_txt"], item["withdrawn_postponed_dt"] = "Postponed", 1791504000000
            if item["symbol"] == "SWA":
                item["deal_status_desc"], item["deal_status_flg"] = "Withdrawn", "W"
        t = _by_ticker(us.merge_nyse(_nasdaq_rows(), us.parse_nyse_calendar(base), TODAY))
        self.assertEqual(t["IAM"]["status"], "postponed")
        self.assertIn("Postponed", t["IAM"]["status_native"])
        self.assertEqual(t["SWA"]["status"], "withdrawn")
        self.assertEqual(t["RTSN"]["status"], "listed")             # untouched


# ============================================================================ (a') Nasdaq overview
class TestOverview(unittest.TestCase):
    def test_parse_upcoming_overview(self):
        ov = us.parse_nasdaq_overview(OV_CTY)
        self.assertEqual((ov["deal_id"], ov["symbol"], ov["cik"]), ("1403574-119467", "CTY", "0002143850"))
        self.assertEqual((ov["lockup"], ov["lockup_days"]), (None, 180))        # '--' until priced
        self.assertEqual((ov["shares_outstanding"], ov["shares_offered"], ov["shares_over_allotment"]),
                         (50332279, 9722222, 1458333))
        self.assertEqual((ov["exchange"], ov["price"], ov["status_native"]), ("NASDAQ", (17.0, 19.0), "Filed"))
        self.assertIn("RNA interference", ov["description"])

    def test_parse_priced_overview(self):
        ov = us.parse_nasdaq_overview(json.dumps(OV_RTSN))          # str input works too
        self.assertEqual((ov["lockup"], ov["cik"], ov["status_native"]), ("2027-04-07", "0002002988", "Priced"))
        self.assertIsNone(ov["shares_over_allotment"])              # '--'

    def test_parse_rejects_empty_payload(self):
        for junk in ({}, {"data": None}, {"data": {"poOverview": None}}):
            with self.assertRaises(ValueError):
                us.parse_nasdaq_overview(junk)

    def test_sector_from_the_description_lead_and_only_when_the_name_is_silent(self):
        # opening line of the live RZAI overview (2026-10-13); the tail stands in for the ~5,000 characters
        # that follow it in the real reply (leases, benefits, risk factors)
        lead = ("Roze AI Inc. is a holding company incorporated under the laws of British Columbia, Canada. Our "
                "operations are conducted by our wholly owned subsidiary in South Korea, Roze AI Korea Co., Ltd. ")
        tail = "It goes on. " * 40 + "We lease our office and own no real estate. Staff receive health care benefits."
        ov = {"description": lead + tail}
        self.assertEqual(ic.gics(text=ov["description"]), "Real Estate")            # the whole text misleads
        named = ic.new_row(id="us:RZAI", name="ROZE AI INC.", sector=ic.gics(text="ROZE AI INC."))
        self.assertEqual(us.apply_overview(named, ov, TODAY)["sector"], "Information Technology")
        silent = ic.new_row(id="us:YHTE", name="Primagrove Ltd", sector="Other")
        self.assertEqual(us.apply_overview(silent, ov, TODAY)["sector"], "Information Technology")   # lead: "AI"
        pharma = ic.new_row(id="us:RTSN", name="Retension Pharmaceuticals, Inc.", sector="Health Care")
        other = {"description": "We operate data centers. " + tail}
        self.assertEqual(us.apply_overview(pharma, other, TODAY)["sector"], "Health Care")            # the name stands
        nothing = ic.new_row(id="us:ZZZ", name="Zeta Inc", sector="Other")
        self.assertEqual(us.apply_overview(nothing, {"description": "Our story. " + tail}, TODAY)["sector"], "Other")

    def test_apply_fills_lockup_cik_link_and_mcap(self):
        t = _by_ticker(_calendar_rows())
        r = us.apply_overview(t["RTSN"], us.parse_nasdaq_overview(OV_RTSN), TODAY)
        self.assertEqual(r["dates"]["lockup"], "2027-04-07")
        self.assertEqual(r["mcap_usd"], 94579188.0)                 # $12.00 x 7,881,599 shares outstanding
        self.assertEqual(r["urls"]["official"], "https://www.sec.gov/edgar/browse/?CIK=2002988")
        self.assertIn("nasdaq.com", r["urls"]["tracker"])
        self.assertEqual(r["_cik"], "0002002988")
        c = us.apply_overview(t["CTY"], us.parse_nasdaq_overview(OV_CTY), TODAY)
        self.assertEqual((c["dates"]["lockup"], c["mcap_usd"]), (None, None))   # not priced: no date, no cap
        self.assertEqual(c["sector"], "Health Care")                # NYSE bucket stands

    def test_lockup_days_fallback_and_description_sector(self):
        row = us.parse_nasdaq_calendar(_cal(priced=[{
            "dealID": "3-3", "proposedTickerSymbol": "ZZZ", "companyName": "Zzz Holdings Ltd",
            "proposedExchange": "NASDAQ Capital", "proposedSharePrice": "5.00", "sharesOffered": "1,000,000",
            "pricedDate": "10/01/2026", "dollarValueOfSharesOffered": "$5,000,000"}]), TODAY)[0]
        ov = {"lockup": None, "lockup_days": 180, "cik": None, "shares_outstanding": None,
              "description": "We are a blank check company formed for the purpose of effecting a merger."}
        us.apply_overview(row, ov, TODAY)
        self.assertEqual(row["dates"]["lockup"], "2027-03-30")      # 1 Oct + 180 days
        self.assertTrue(row["is_spac"])
        self.assertEqual(row["sector"], "Financials")

    def test_overview_priority(self):
        rows = _calendar_rows()
        cands = [r for r in rows if r.get("_deal_id") and r["status"] in ("listed", "closed", "approved")]
        cands.sort(key=lambda r: us.overview_priority(r, TODAY))
        order = [r["ticker"] for r in cands]
        self.assertEqual(order[:2], ["RTSN", "TRXB"])               # newest pricings first
        self.assertLess(order.index("IAM"), order.index("CTY"))     # upcoming: soonest first
        self.assertLess(order.index("CTY"), order.index("TLACU"))   # a 1 Sep pricing waits behind upcoming deals


# ============================================================================ (c) SEC EDGAR
class TestSecIdx(unittest.TestCase):
    def setUp(self):
        self.filings = us.parse_form_idx(IDX)

    def test_parse_keeps_only_ipo_forms(self):
        self.assertEqual(Counter(f["form"] for f in self.filings),
                         Counter({"424B4": 5, "S-1": 7, "S-1/A": 8, "F-1": 2, "F-1/A": 2, "RW": 1}))
        self.assertNotIn("Broken Row Without CIK Or Date", [f["name"] for f in self.filings])

    def test_parse_fields(self):
        f = next(x for x in self.filings if x["name"].startswith("Retension"))
        self.assertEqual(f, {"form": "424B4", "name": "Retension Pharmaceuticals, Inc.", "cik": "0002002988",
                             "date": "2026-10-09", "path": "edgar/data/2002988/0001213900-26-108587.txt",
                             "url": "https://www.sec.gov/Archives/edgar/data/2002988/000121390026108587/"
                                    "0001213900-26-108587-index.htm"})
        g = next(x for x in self.filings if x["form"] == "S-1/A" and x["name"].startswith("PBT"))
        self.assertEqual((g["name"], g["cik"]), ("PBT Land & Minerals, Inc.", "0002142855"))

    def test_parse_bytes_and_junk(self):
        self.assertEqual(len(us.parse_form_idx(IDX.encode("latin-1"))), 25)
        self.assertEqual(us.parse_form_idx(""), [])
        self.assertEqual(us.parse_form_idx(None), [])
        self.assertEqual(us.parse_form_idx("<html>403 Forbidden</html>\nS-1 only two fields\n"), [])
        # look-alike forms are not IPO signals
        self.assertEqual(us.parse_form_idx("S-1MEF   Foo Inc   123456   20261009   edgar/data/123456/0000000000-26-000001.txt\n"
                                           "RW WD    Foo Inc   123456   20261009   edgar/data/123456/0000000000-26-000002.txt\n"
                                           "S-11     Foo REIT  123457   20261009   edgar/data/123457/0000000000-26-000003.txt\n"), [])

    def test_apply_on_fixture_confirms_and_links(self):
        run = us._new_run()
        rows = us.apply_sec_filings(_calendar_rows(), self.filings, TODAY, None, run)
        t = _by_ticker(rows)
        self.assertEqual(len(rows), 81)                             # no lookup -> nothing invented
        for sym in ("RTSN", "TRXB"):                                # 424B4 on file, already listed
            self.assertEqual(t[sym]["status"], "listed")
            self.assertEqual(t[sym]["sources"], ["nasdaq", "nyse", "sec"])
            self.assertIn("-index.htm", t[sym]["urls"]["official"])
            self.assertIn("nasdaq.com", t[sym]["urls"]["tracker"])
        self.assertEqual(t["RTSN"]["dates"]["priced"], "2026-10-08")            # NYSE's pricing evening is kept
        self.assertEqual(t["CTY"]["sources"], ["nasdaq", "nyse", "sec"])        # S-1/A matched on the name
        self.assertEqual(t["CTY"]["_cik"], "0002143850")
        self.assertEqual(t["CTY"]["dates"]["filed"], "2026-09-24")              # an amendment never moves `filed`
        self.assertIn("sec", t["BBTX"]["sources"])
        self.assertIn("-index.htm", t["BBTX"]["urls"]["official"])
        self.assertNotIn("darkiris", _by_name(rows))                # 424B4 of a deal no calendar carries
        self.assertIn("424B4 2", run["sec"]["note"])
        self.assertIn("no-submission 10", run["sec"]["note"])

    def test_attach_ciks_by_name_only(self):
        rows = _calendar_rows()
        before = {r["id"]: (r["status"], list(r["sources"])) for r in rows}
        self.assertEqual(us.attach_ciks(rows, self.filings), 11)    # 2 priced + CTY + SWA + 5 filed + ALLNU + ELEVU
        t = _by_ticker(rows)
        self.assertEqual((t["ALLNU"]["_cik"], t["BBTX"]["_cik"], t["TRXB"]["_cik"]),
                         ("0002141983", "0002044950", "0002139097"))
        self.assertIsNone(t["IAM"]["_cik"])                         # no filing that day
        self.assertEqual({r["id"]: (r["status"], list(r["sources"])) for r in rows}, before)

    def test_424b4_prices_an_upcoming_deal(self):
        f = {"form": "424B4", "name": "CITY THERAPEUTICS, INC.", "cik": "0002143850", "date": "2026-10-15",
             "path": "edgar/data/2143850/0001104659-26-119999.txt", "url": "https://example.invalid/index.htm"}
        t = _by_ticker(us.apply_sec_filings(_calendar_rows("2026-10-16"), [f], "2026-10-16"))
        r = t["CTY"]                                                # expected 16 Oct, the prospectus landed 15 Oct
        self.assertEqual((r["status"], r["status_native"], r["date_precision"]), ("listed", "424B4 filed 2026-10-15", "day"))
        self.assertEqual((r["dates"]["priced"], r["dates"]["list"]), ("2026-10-15", "2026-10-15"))
        self.assertEqual(r["urls"]["official"], "https://example.invalid/index.htm")
        same = _by_ticker(us.apply_sec_filings(_calendar_rows("2026-10-15"), [f], "2026-10-15"))["CTY"]
        self.assertEqual((same["status"], same["dates"]["list"]), ("closed", None))   # filed today: TradingView decides

    def test_rw_withdraws_a_pipeline_row_only(self):
        fs = [{"form": "RW", "name": "Patriot Mobile Inc.", "cik": "0002148546", "date": "2026-10-12",
               "path": "", "url": None},
              {"form": "RW", "name": "TRex Bio, Inc.", "cik": "0002139097", "date": "2026-10-12", "path": "", "url": None},
              {"form": "RW", "name": "Alzamend Neuro, Inc.", "cik": "0001677077", "date": "2026-10-09", "path": "", "url": None}]
        rows = us.apply_sec_filings(_calendar_rows(), fs, TODAY)
        t = _by_ticker(rows)
        self.assertEqual((t["PTRT"]["status"], t["PTRT"]["status_native"]), ("withdrawn", "RW filed 2026-10-12"))
        self.assertEqual(t["TRXB"]["status"], "listed")             # a listed deal is never un-listed by an RW
        self.assertEqual(len(rows), 81)

    def test_new_filed_rows_need_an_unlisted_submission(self):
        subs = {s["cik"]: s for s in (us.parse_submissions(SUB_ALLN), us.parse_submissions(SUB_CTY))}
        subs["0002120528"] = {"cik": "0002120528", "name": "Kainan Holding Group Ltd", "sic": "7372",
                              "sic_desc": "SERVICES-PREPACKAGED SOFTWARE", "tickers": [], "exchanges": [],
                              "listed": False, "is_spac": False, "filed": "2026-07-01"}
        subs["0001019034"] = {"cik": "0001019034", "name": "BIO KEY INTERNATIONAL INC", "sic": "3577", "sic_desc": None,
                              "tickers": ["BKYI"], "exchanges": ["Nasdaq"], "listed": True, "is_spac": False, "filed": None}
        subs["0001840102"] = {"cik": "0001840102", "name": "SPECIFICITY, INC.", "sic": "7310", "sic_desc": None,
                              "tickers": [], "exchanges": [], "listed": False, "is_spac": False, "filed": None}
        calls = []

        def lookup(cik):
            calls.append(cik)
            if cik == "0000109657":
                raise RuntimeError("boom")                          # a lookup failure must not kill the run
            return subs.get(cik)

        run = us._new_run()
        rows = us.apply_sec_filings(_calendar_rows(), self.filings, TODAY, lookup, run)
        n = _by_name(rows)
        self.assertEqual(len(rows), 83)                             # + Kainan (F-1/A) + Specificity (S-1)
        k = n["kainan holding group"]
        self.assertEqual((k["id"], k["status"], k["status_native"], k["sources"]),
                         ("us:_kainan_holding_group", "filed", "F-1/A filed 2026-10-09", ["sec"]))
        self.assertEqual(k["dates"]["filed"], "2026-07-01")         # the first F-1, not the amendment's date
        self.assertEqual((k["sector"], k["industry"]), ("Information Technology", "Services-Prepackaged Software"))
        self.assertEqual((k["market"], k["cc"], k["currency"], k["exchange"], k["tv_symbol"]),
                         ("United States", "US", "USD", None, None))
        self.assertEqual(n["specificity"]["dates"]["filed"], "2026-10-09")       # an S-1's own date
        self.assertNotIn("bio key international", n)                # already listed -> not an IPO
        self.assertNotIn("gt biopharma", n)                         # lookup raised -> skipped, counted
        self.assertEqual(run["skipped"], 1)
        self.assertEqual(len(calls), len(set(calls)))               # one lookup per CIK
        self.assertNotIn("0002143850", calls)                       # CTY is on the calendar: no lookup needed
        self.assertIn("new 2", run["sec"]["note"])
        self.assertIn("listed-issuer 1", run["sec"]["note"])
        for r in us.finalize(rows, TODAY):
            self.assertEqual(ic.validate_row(r), [], r["id"])

    def test_sec_only_row_is_never_marked_listed(self):
        rows = [us._sec_filed_row({"form": "S-1", "name": "Shell Co Inc", "cik": "0000000042", "date": "2026-10-06",
                                   "url": "u1"}, None, TODAY)]
        f = {"form": "424B4", "name": "Shell Co Inc", "cik": "0000000042", "date": "2026-10-09", "path": "", "url": "u2"}
        r = us.apply_sec_filings(rows, [f], TODAY)[0]
        self.assertEqual((r["status"], r["dates"]["priced"], r["dates"]["list"]), ("closed", "2026-10-09", None))


class TestSubmissions(unittest.TestCase):
    def test_spac_by_sic(self):
        s = us.parse_submissions(SUB_ALLN)
        self.assertEqual((s["cik"], s["name"], s["sic"], s["sic_desc"]),
                         ("0002141983", "Allarity Acquisition Corp.", "6770", "Blank Checks"))
        self.assertTrue(s["is_spac"])
        self.assertFalse(s["listed"])                               # exchanges [null] = not listed yet
        self.assertEqual((s["tickers"], s["filed"]), (["ALLN"], "2026-09-10"))   # S-1 10 Sep; DRS 23 Jun ignored

    def test_operating_company(self):
        s = us.parse_submissions(json.dumps(SUB_CTY))
        self.assertEqual((s["sic"], s["is_spac"], s["listed"], s["filed"]), ("2834", False, False, "2026-09-24"))
        self.assertEqual(ic.gics(sic=s["sic"]), "Health Care")

    def test_listed_issuer_and_bad_payload(self):
        listed = us.parse_submissions(dict(SUB_CTY, exchanges=["Nasdaq"], filings={"recent": {}}))
        self.assertTrue(listed["listed"])
        self.assertIsNone(listed["filed"])
        self.assertTrue(us.parse_submissions({"cik": "1", "name": "Plain Name Inc", "sic": 6770})["is_spac"])
        self.assertTrue(us.parse_submissions({"cik": "1", "name": "Foo Acquisition Corp", "sic": "1000"})["is_spac"])
        for junk in ({}, [], {"name": "no cik"}, "{}"):
            with self.assertRaises(ValueError):
                us.parse_submissions(junk)

    def test_apply_submission_sets_sector_spac_and_link(self):
        t = _by_ticker(_nasdaq_rows())
        elev = t["ELEVU"]                                           # 'Elevation Acquisition Group Inc.'
        us._apply_submission(elev, dict(us.parse_submissions(SUB_ALLN), tickers=[]))
        self.assertEqual((elev["sector"], elev["is_spac"], elev["industry"]), ("Financials", True, "Blank Checks"))
        ptrt = t["PTRT"]                                            # 'Patriot Mobile Inc.' — keywords say Other
        self.assertEqual(ptrt["sector"], "Other")
        us._apply_submission(ptrt, {"cik": "0002148546", "sic": "4812", "sic_desc": "RADIOTELEPHONE COMMUNICATIONS",
                                    "tickers": [], "is_spac": False})
        self.assertEqual((ptrt["sector"], ptrt["industry"], ptrt["_cik"]),
                         (ic.gics(sic="4812"), "Radiotelephone Communications", "0002148546"))
        self.assertNotEqual(ptrt["sector"], "Other")
        rtsn = _by_ticker(_calendar_rows())["RTSN"]                 # the NYSE bucket outranks SIC
        us._apply_submission(rtsn, {"cik": "0002002988", "sic": "7372", "sic_desc": "X", "tickers": [], "is_spac": False})
        self.assertEqual(rtsn["sector"], "Health Care")


# ============================================================================ finalize + fetch
class TestFinalize(unittest.TestCase):
    def test_contract_and_private_keys(self):
        rows = us.finalize(_calendar_rows(), TODAY)
        self.assertEqual(len(rows), 81)
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])
            self.assertFalse([k for k in r if k.startswith("_")])
            self.assertIsNone(r["listing"])
            self.assertIsNone(r["gmp"])
            self.assertEqual((r["market"], r["cc"], r["currency"]), ("United States", "US", "USD"))
            self.assertIn(r["board"], ("main", None))
            if r["is_spac"]:
                self.assertEqual(r["sector"], "Financials", r["name"])
        self.assertEqual(sum(r["is_spac"] for r in rows), 28)
        n = _by_name(rows)                                          # name keywords never out-vote the SPAC flag
        self.assertEqual(n[us.norm_name("Frazier Life Sciences Acquisition Corp. II")]["sector"], "Financials")
        self.assertEqual(n[us.norm_name("Orion180 Insurance Group Inc.")]["is_spac"], False)
        # Nasdaq's priced table carries two names with no share price (RZAI, TRBG): labelled, never guessed
        t = _by_ticker(rows)
        for sym in ("RZAI", "TRBG"):
            self.assertEqual((t[sym]["status"], t[sym]["issue_price"], t[sym]["deal_size_lc"]), ("listed", None, None))
            self.assertIn("no offer price", t[sym]["status_native"])
        self.assertEqual(t["RTSN"]["status_native"], "Priced")

    def test_prune_by_age(self):
        later = us.finalize(_calendar_rows("2027-03-01"), "2027-03-01")
        st = Counter(r["status"] for r in later)
        self.assertEqual(st["listed"], 0)                           # every pricing is > 120 days old by then
        self.assertEqual(st["withdrawn"], 0)                        # every withdrawal is > 60 days old
        self.assertGreater(st["filed"], 40)                         # the pipeline stays
        dec = Counter(r["status"] for r in us.finalize(_calendar_rows("2026-11-20"), "2026-11-20"))
        self.assertEqual(dec["listed"], 16)
        self.assertEqual(dec["withdrawn"], 2)                       # withdrawn on/after 21 Sep: Siyata, Holtec


class FakeHttp:
    """Routes the module's URLs to the fixtures; counts requests like ipo_common.Http."""

    def __init__(self, fail_hosts=(), raise_hosts=(), idx_status=404):
        self.n_requests = 0
        self.calls = []
        self.fail_hosts, self.raise_hosts, self.idx_status = set(fail_hosts), set(raise_hosts), idx_status

    def get(self, url, headers=None, params=None, timeout=25, cache=None, ttl_h=None, encoding=None):
        self.n_requests += 1
        host = urllib.parse.urlsplit(url).hostname
        self.calls.append({"url": url, "params": dict(params or {}), "headers": dict(headers or {}), "cache": cache})
        if host in self.raise_hosts:
            raise ic.IpoFetchError(f"GET {url}: timed out")
        if host in self.fail_hosts:
            return ic.Resp(403, b"<html>denied</html>", url)

        def ok(obj):
            data = obj if isinstance(obj, bytes) else json.dumps(obj).encode("utf-8")
            return ic.Resp(200, data, url)

        if url == us.NASDAQ_CAL_URL:
            return ok({"2026-10": CAL_OCT, "2026-09": CAL_SEP}.get(params["date"], CAL_EMPTY))
        if url == us.NASDAQ_OVERVIEW_URL:
            deal = params["dealId"]
            if deal == "1403574-119467":
                return ok(OV_CTY)
            if deal == "1278671-119418":
                return ok(OV_RTSN)
            if deal == "1402904-119414":
                return ok({"data": None})                           # TRXB: an empty overview must not break the run
            return ok({"data": {"poOverview": {"DealId": {"value": deal}, "DealStatus": {"value": "Priced"}},
                                "companyInformation": None}})
        if url == us.NYSE_CAL_URL:
            return ok(NYSE)
        if host == "www.sec.gov":
            return ok(IDX.encode("latin-1")) if "form.20261009.idx" in url else ic.Resp(self.idx_status, b"", url)
        if host == "data.sec.gov":
            if url.endswith("CIK0002141983.json"):
                return ok(SUB_ALLN)
            if url.endswith("CIK0002143850.json"):
                return ok(SUB_CTY)
            return ic.Resp(404, b"", url)
        return ic.Resp(404, b"", url)


class TestFetch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ipo_us_")
        self.prev = ic.IPO_DIR
        ic.set_data_dir(self.tmp)                                   # no archived raw copies: every call is counted

    def tearDown(self):
        ic.set_data_dir(self.prev)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fetch_end_to_end(self):
        http = FakeHttp()
        rows = us.fetch(http, TODAY)
        run = us.LAST_RUN
        self.assertEqual(len(rows), 81)
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])
            self.assertFalse([k for k in r if k.startswith("_")])
            self.assertTrue(set(r["sources"]) <= {"nasdaq", "nyse", "sec"})
        t = _by_ticker(rows)
        self.assertEqual((t["RTSN"]["dates"]["lockup"], t["RTSN"]["mcap_usd"]), ("2027-04-07", 94579188.0))
        self.assertEqual(t["CTY"]["industry"], "Healthcare")
        self.assertEqual(t["TRXB"]["status"], "listed")             # its empty overview was skipped, not fatal
        self.assertTrue(t["ALLNU"]["is_spac"])
        self.assertEqual(t["ALLNU"]["industry"], "Blank Checks")    # SIC pass: CIK learned from the S-1/A line
        self.assertEqual(t["ALLNU"]["sources"], ["nasdaq", "sec"])
        self.assertEqual({k: run[k]["status"] for k in ("nasdaq", "nyse", "sec")},
                         {"nasdaq": "ok", "nyse": "ok", "sec": "ok"})
        self.assertEqual((run["overview_calls"], run["idx_days_ok"], len(run["idx_days_missing"])),
                         (us.MAX_OVERVIEW, ["20261009"], 4))
        self.assertLessEqual(run["submission_calls"], us.MAX_SUBMISSIONS)
        self.assertEqual(run["requests"], http.n_requests)
        self.assertEqual(http.n_requests, 2 + 1 + us.MAX_OVERVIEW + 5 + run["submission_calls"])
        self.assertEqual([s["status"] for s in us.source_status()], ["ok", "ok", "ok"])
        self.assertIn("requests", us.summary())

    def test_request_headers_and_params(self):
        http = FakeHttp()
        us.fetch(http, TODAY, max_overview=1, max_submissions=1, idx_days=2)
        cal = [c for c in http.calls if c["url"] == us.NASDAQ_CAL_URL]
        self.assertEqual([c["params"]["date"] for c in cal], ["2026-10", "2026-09"])
        for c in cal:
            self.assertEqual(c["headers"]["Origin"], "https://www.nasdaq.com")
            self.assertIn("nasdaq.com", c["headers"]["Referer"])
            self.assertIn("application/json", c["headers"]["Accept"])
            self.assertEqual(c["headers"]["User-Agent"], ic.UA_BROWSER)
        nyse = [c for c in http.calls if c["url"] == us.NYSE_CAL_URL]
        self.assertEqual(len(nyse), 1)
        self.assertEqual(nyse[0]["headers"]["Referer"], "https://www.nyse.com/ipo-center/filings")
        sec = [c for c in http.calls if "sec.gov" in c["url"]]
        self.assertTrue(sec)
        for c in sec:
            self.assertEqual(c["headers"]["User-Agent"], ic.UA_SEC)
        idx = [c["url"] for c in http.calls if "daily-index" in c["url"]]
        self.assertEqual(idx, ["https://www.sec.gov/Archives/edgar/daily-index/2026/QTR4/form.20261012.idx",
                               "https://www.sec.gov/Archives/edgar/daily-index/2026/QTR4/form.20261009.idx"])
        self.assertEqual(len([c for c in http.calls if c["url"] == us.NASDAQ_OVERVIEW_URL]), 1)
        self.assertEqual(len([c for c in http.calls if "data.sec.gov" in c["url"]]), 1)
        self.assertEqual(http.n_requests, 2 + 1 + 1 + 2 + 1)

    def test_sec_index_is_read_before_the_optional_overviews(self):
        def kinds(http):
            return ["idx" if "daily-index" in c["url"] else "overview" if c["url"] == us.NASDAQ_OVERVIEW_URL
                    else "sub" if "data.sec.gov" in c["url"] else "cal" for c in http.calls]
        http = FakeHttp()
        us.fetch(http, TODAY)
        k = kinds(http)
        self.assertEqual(k[:8], ["cal"] * 3 + ["idx"] * 5)          # the official feed, then the optional layers
        self.assertEqual(k[8], "overview")
        self.assertLess(max(i for i, x in enumerate(k) if x == "overview"),
                        min(i for i, x in enumerate(k) if x == "sub"))

        class Capped(FakeHttp):                                     # fetch_ipo's allowance, as ipo_common.Http enforces it
            def get(self, url, **kw):
                if self.n_requests >= 8:
                    raise ic.IpoFetchError(f"request budget of 8 exhausted (GET {url})")
                return super().get(url, **kw)
        http = Capped()
        rows = us.fetch(http, TODAY)
        self.assertEqual(kinds(http), ["cal"] * 3 + ["idx"] * 5)    # the eight requests went to the core feeds
        self.assertEqual((us.LAST_RUN["sec"]["status"], us.LAST_RUN["idx_days_ok"]), ("ok", ["20261009"]))
        self.assertEqual(len(rows), 81)
        self.assertIsNone(_by_ticker(rows)["RTSN"]["dates"]["lockup"])      # overview layer went without tonight

    def test_caps_of_zero_make_no_optional_calls(self):
        http = FakeHttp()
        rows = us.fetch(http, TODAY, max_overview=0, max_submissions=0, idx_days=0)
        self.assertEqual(http.n_requests, 3)
        self.assertEqual(len(rows), 81)
        self.assertEqual(us.LAST_RUN["sec"]["status"], "failed")    # nothing readable: reported, not raised

    def test_nasdaq_down_keeps_nyse_rows(self):
        http = FakeHttp(fail_hosts={"api.nasdaq.com"})
        rows = us.fetch(http, TODAY)
        self.assertEqual(us.LAST_RUN["nasdaq"]["status"], "failed")
        self.assertEqual(us.LAST_RUN["nyse"]["status"], "ok")
        self.assertEqual(sorted(r["ticker"] for r in rows if "nyse" in r["sources"]),
                         ["BIAI", "CTY", "IAM", "MDAT", "RTSN", "SWA", "TRXB", "YHTE"])
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])
        self.assertEqual(us.LAST_RUN["overview_calls"], 0)          # NYSE rows carry no Nasdaq dealId

    def test_transport_errors_never_raise(self):
        rows = us.fetch(FakeHttp(raise_hosts={"www.nyse.com", "www.sec.gov", "data.sec.gov"}), TODAY)
        self.assertEqual(len(rows), 79)
        self.assertEqual((us.LAST_RUN["nasdaq"]["status"], us.LAST_RUN["nyse"]["status"], us.LAST_RUN["sec"]["status"]),
                         ("ok", "failed", "failed"))
        self.assertEqual(us.fetch(FakeHttp(raise_hosts={"api.nasdaq.com", "www.nyse.com", "www.sec.gov"}), TODAY), [])

    def test_index_day_that_cannot_exist_yet_is_not_requested(self):
        utc = dt.timezone.utc
        # the 06:15 SGT run of 14 Oct is 18:15 US Eastern on the 13th: EDGAR writes that day's index ~22:00 Eastern
        nightly = dt.datetime(2026, 10, 13, 22, 15, tzinfo=utc)
        self.assertFalse(us._idx_due("20261013", nightly))
        self.assertTrue(us._idx_due("20261012", nightly))
        self.assertTrue(us._idx_due("20261013", dt.datetime(2026, 10, 14, 3, 30, tzinfo=utc)))
        http = FakeHttp()
        us.fetch(http, "2026-10-14", max_overview=0, max_submissions=0, now=nightly)
        idx = [c["url"].rsplit("form.", 1)[1] for c in http.calls if "daily-index" in c["url"]]
        self.assertEqual(idx, ["20261012.idx", "20261009.idx", "20261008.idx", "20261007.idx"])   # not 20261013
        self.assertIn("20261013:not yet published", us.LAST_RUN["idx_days_missing"])
        self.assertEqual(us.LAST_RUN["sec"]["status"], "ok")

    def test_a_holiday_index_is_given_up_after_two_different_days(self):
        utc = dt.timezone.utc

        def asked(now):
            http = FakeHttp(idx_status=403)
            us.fetch(http, TODAY, max_overview=0, max_submissions=0, idx_days=2, now=now)
            return [c["url"].rsplit("form.", 1)[1][:8] for c in http.calls if "daily-index" in c["url"]]
        self.assertEqual(asked(dt.datetime(2026, 10, 13, 22, 15, tzinfo=utc)), ["20261012", "20261009"])
        self.assertEqual(asked(dt.datetime(2026, 10, 13, 23, 50, tzinfo=utc)), ["20261012", "20261009"])  # same day: 1 refusal
        self.assertEqual(asked(dt.datetime(2026, 10, 14, 22, 15, tzinfo=utc)), ["20261012", "20261009"])
        self.assertEqual(asked(dt.datetime(2026, 10, 15, 22, 15, tzinfo=utc)), ["20261009"])               # Columbus Day: stop asking
        self.assertIn("20261012:holiday", us.LAST_RUN["idx_days_missing"])
        memo = json.loads((Path(self.tmp) / "raw" / "sec" / "idx_missing.json").read_text("utf-8"))
        self.assertEqual(memo, {"20261012": ["2026-10-13", "2026-10-14"]})

    def test_archived_copies_are_free_on_the_next_run(self):
        day = Path(self.tmp) / "raw" / "sec" / "20261012"
        day.mkdir(parents=True)
        (day / "form.20261009.idx").write_bytes(IDX.encode("latin-1"))
        (day / "CIK0002143850.json").write_text(json.dumps(SUB_CTY), "utf-8")
        ov = Path(self.tmp) / "raw" / "nasdaq" / "20261012"
        ov.mkdir(parents=True)
        (ov / "overview_1278671-119418.json").write_text(json.dumps(OV_RTSN), "utf-8")
        http = FakeHttp()
        rows = us.fetch(http, TODAY, max_overview=3)
        urls = [c["url"] + "?" + urllib.parse.urlencode(c["params"]) for c in http.calls]
        self.assertFalse([u for u in urls if "form.20261009.idx" in u])
        self.assertFalse([u for u in urls if "CIK0002143850" in u])
        self.assertFalse([u for u in urls if "dealId=1278671-119418" in u])     # priced copy with a lock-up: final
        self.assertEqual(us.LAST_RUN["overview_calls"], 3)
        self.assertEqual(_by_ticker(rows)["RTSN"]["dates"]["lockup"], "2027-04-07")
        self.assertIn("20261009", us.LAST_RUN["idx_days_ok"])


class TestReviewHardening(unittest.TestCase):
    def test_edgar_state_tags_do_not_split_one_issuer_in_two(self):
        self.assertEqual(us.clean_name("Serve Robotics Inc. /DE/"), "Serve Robotics Inc.")
        self.assertEqual(us.clean_name("NON INVASIVE MONITORING SYSTEMS INC /FL/"), "NON INVASIVE MONITORING SYSTEMS INC")
        self.assertEqual(us.clean_name("ACME CORP /NEW/"), "ACME CORP")
        self.assertEqual(us.clean_name("XYZ Corp \\DE\\"), "XYZ Corp")
        self.assertEqual(us.clean_name("Either/Or Holdings"), "Either/Or Holdings")     # a slash inside a name stays
        self.assertEqual(us.clean_name("Nordic A/S"), "Nordic A/S")
        self.assertEqual(us.norm_name("CITY THERAPEUTICS INC /DE/"), us.norm_name("City Therapeutics, Inc."))
        line = ("S-1/A            CITY THERAPEUTICS INC /DE/                                    2143850     20261009    "
                "edgar/data/2143850/0001193125-26-000001.txt\n"
                "RW               Gone Robotics Corp /NV/                                       2000001     20261009    "
                "edgar/data/2000001/0001193125-26-000002.txt\n")
        filings = us.parse_form_idx(line)
        self.assertEqual([f["name"] for f in filings], ["CITY THERAPEUTICS INC", "Gone Robotics Corp"])
        cal = _cal(upcoming=[{"dealID": "1", "proposedTickerSymbol": "CTY", "companyName": "City Therapeutics, Inc.",
                              "proposedExchange": "NASDAQ Global Select", "proposedSharePrice": "17.00-19.00",
                              "sharesOffered": "9,722,222", "expectedPriceDate": "10/16/2026",
                              "dollarValueOfSharesOffered": "$212,430,545"}],
                   filed=[{"dealID": "2", "proposedTickerSymbol": "GONE", "companyName": "Gone Robotics Corp.",
                           "filedDate": "9/1/2026", "dollarValueOfSharesOffered": "$50,000,000"}])
        rows = us.dedupe(us.parse_nasdaq_calendar(cal, TODAY))
        calls = []
        rows = us.apply_sec_filings(rows, filings, TODAY, lambda cik: calls.append(cik), us._new_run())
        t = _by_ticker(rows)
        self.assertEqual(len(rows), 2)                                # no second "filed" row for the same issuer
        self.assertEqual(calls, [])                                   # and no submissions lookup spent on it
        self.assertEqual(t["CTY"]["sources"], ["nasdaq", "sec"])
        self.assertEqual((t["GONE"]["status"], t["GONE"]["status_native"]), ("withdrawn", "RW filed 2026-10-09"))

    def test_nyse_expected_day_has_the_same_grace_as_nasdaq(self):
        def rec(exp, prec="day"):
            return {"status": "approved", "native": "Expected", "expected": exp, "expected_precision": prec,
                    "filed_dt": "2026-09-01"}
        # the run's date is Singapore's: a deal expected "yesterday" there is pricing tonight in New York
        st, native, dates, prec = us._nyse_dates(rec("2026-10-12"), "2026-10-13")
        self.assertEqual((st, native, dates["priced"], prec), ("approved", "Expected", "2026-10-12", "day"))
        st, native, dates, prec = us._nyse_dates(rec("2026-10-11"), "2026-10-13")
        self.assertEqual((native, dates.get("priced"), prec), ("Expected (expected 2026-10-11 passed)", None, "tbd"))

    def test_a_week_is_kept_until_it_is_over_then_dropped(self):
        def week(today):
            rec = {"status": "approved", "native": "Expected", "expected": "2026-10-12",
                   "expected_precision": "week", "filed_dt": "2026-09-01"}
            return us._nyse_dates(rec, today)
        for day in ("2026-10-12", "2026-10-14", "2026-10-18", "2026-10-19"):
            _, native, dates, prec = week(day)
            self.assertEqual((native, dates["priced"], prec), ("Expected", "2026-10-12", "week"), day)
        _, native, dates, prec = week("2026-10-20")                    # was kept for ever as a past "Week of"
        self.assertEqual((native, dates.get("priced"), prec),
                         ("Expected (expected week of 2026-10-12 passed)", None, "tbd"))


if __name__ == "__main__":
    unittest.main()
