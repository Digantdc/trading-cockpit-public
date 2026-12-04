"""pipeline/ipo_hist_us.py — Nasdaq IPO calendar history, on recorded responses (no network).

REAL FUNCTIONS UNDER TEST: board_of (venue tiers), row_of / parse_month on a trimmed copy of the real
2021-03 calendar (tests/fixtures/ipo_history/us_nasdaq_2021-03.json: 12 of 152 priced deals — every
venue, SPAC units, a de-SPAC'd unit whose name Nasdaq rewrote), dedupe across months, and fetch() with a
fake Http: one request per month, archive reuse, a failing month skipped, the window filter, and the
all-months-failed error.
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402
import ipo_hist_us as us  # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo_history"
MAR = json.loads((FIX / "us_nasdaq_2021-03.json").read_text())
APR = json.loads((FIX / "us_nasdaq_2021-04.json").read_text())


class TestParse(unittest.TestCase):
    def setUp(self):
        self.rows = {r["id"]: r for r in us.parse_month(MAR)}

    def test_every_priced_row_becomes_a_valid_row(self):
        self.assertEqual(len(self.rows), 12)
        for r in self.rows.values():
            self.assertEqual(hc.validate_row(r), [], r["id"])

    def test_fields(self):
        r = self.rows["us:COUR"]
        self.assertEqual(r["name"], "Coursera, Inc.")
        self.assertEqual(r["exchange"], "NYSE")
        self.assertEqual(r["board"], "main")
        self.assertEqual(r["tv_symbol"], "NYSE:COUR")
        self.assertEqual(r["list_date"], "2021-03-31")
        self.assertEqual(r["issue_price"], 33.0)
        self.assertEqual(r["deal_size_lc"], r["deal_size_usd"])
        self.assertGreater(r["deal_size_lc"], 5e8)
        self.assertFalse(r["is_spac"])
        self.assertEqual(r["currency"], "USD")
        self.assertIsNone(r["day1_ret"])            # the calendar prints no day-1 move

    def test_venue_tiers(self):
        self.assertEqual(self.rows["us:ACHL"]["board"], "global select")
        self.assertEqual(self.rows["us:HYW"]["board"], "global")
        self.assertEqual(self.rows["us:WMPN"]["board"], "capital")
        self.assertEqual(self.rows["us:GROY"]["exchange"], "AMEX")
        self.assertEqual(self.rows["us:GROY"]["board"], "american")
        self.assertEqual(self.rows["us:GROY"]["tv_symbol"], "AMEX:GROY")
        self.assertEqual(us.board_of("NYSE Arca"), "arca")
        self.assertEqual(us.board_of("NYSE American"), "american")
        self.assertIsNone(us.board_of(""))

    def test_spacs_flagged_by_name_and_unit_shape(self):
        self.assertTrue(self.rows["us:MBTCU"]["is_spac"])                 # 'Nocturne Acquisition Corp'
        self.assertEqual(self.rows["us:MBTCU"]["sector"], "Financials")
        self.assertTrue(self.rows["us:LCAHU"]["is_spac"])                 # a $10 unit, renamed by Nasdaq
        self.assertFalse(self.rows["us:ALHC"]["is_spac"])
        # a $10.00 deal with neither a unit ticker nor a SPAC-like name stays unflagged: HYW was an operating
        # company's ADS offering; the cost is a SPAC like 'two' (TWOA, NYSE, no unit line) going unflagged
        self.assertFalse(self.rows["us:HYW"]["is_spac"])
        self.assertFalse(self.rows["us:TWOA"]["is_spac"])

    def test_malformed_rows_are_skipped_and_counted(self):
        bad = {"data": {"priced": {"rows": [{"companyName": "", "pricedDate": "3/2/2021"},
                                            {"companyName": "X Inc", "pricedDate": None},
                                            "junk", MAR["data"]["priced"]["rows"][0]]}}}
        info = {}
        got = us.parse_month(bad, info)
        self.assertEqual(len(got), 1)
        self.assertEqual(info["skipped"], 2)
        self.assertEqual(us.parse_month({"data": None}), [])

    def test_dedupe_one_deal_printed_in_two_months(self):
        a = us.parse_month(MAR)[0]
        b = dict(a, list_date=a["list_date"], board=None)
        self.assertEqual(len(us.dedupe([a, b])), 1)


class _Http:
    def __init__(self, payloads):
        self.payloads, self.calls = payloads, []

    def get(self, url, headers=None, params=None, encoding=None, **kw):
        m = (params or {}).get("date")
        self.calls.append(m)
        p = self.payloads.get(m)
        if p is None:
            return ic.Resp(500, b"", url)
        return ic.Resp(200, json.dumps(p).encode(), url, {"Content-Type": "application/json"})


class TestFetch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._old = hc.HIST_DIR
        hc.set_dirs(self.tmp)

    def tearDown(self):
        hc.set_dirs(self._old)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_one_request_per_month_then_the_archive(self):
        self.addCleanup(setattr, us, "DIRECT_MIN_USD", us.DIRECT_MIN_USD)
        us.DIRECT_MIN_USD = float("inf")                                  # calendar months only here
        http = _Http({"2021-03": MAR, "2021-04": APR})
        rows = us.fetch("2021-03-01", "2021-04-30", 10, http=http)
        self.assertEqual(http.calls, ["2021-03", "2021-04"])
        self.assertEqual(len(rows), 15)
        self.assertEqual(us.LAST_INFO["months_ok"], 2)
        self.assertEqual(us.LAST_INFO["requests"], 2)
        again = us.fetch("2021-03-01", "2021-04-30", 10, http=http)       # past months archived forever
        self.assertEqual(len(http.calls), 2)
        self.assertEqual(len(again), 15)

    def test_failed_month_skipped_and_window_applied(self):
        http = _Http({"2021-03": MAR})
        rows = us.fetch("2021-03-15", "2021-04-30", 10, http=http)
        self.assertTrue(all(r["list_date"] >= "2021-03-15" for r in rows))
        self.assertLess(len(rows), 12)
        self.assertEqual(len(us.LAST_INFO["months_failed"]), 1)

    def test_nothing_answered_raises(self):
        with self.assertRaises(ic.IpoFetchError):
            us.fetch("2021-03-01", "2021-04-30", 10, http=_Http({}))

    def test_source_contract(self):
        self.assertEqual(set(us.SOURCE), {"id", "label", "url", "market"})
        self.assertEqual(us.SOURCE["market"], "United States")



class TestDirectListing(unittest.TestCase):
    COIN = {"SharesOffered": 114850769.0, "ShareholderSharesOffered": 114850769.0, "LockupPeriodNumberofDays": "--"}
    RIVN = {"SharesOffered": 153000000.0, "ShareholderSharesOffered": "--", "LockupPeriodNumberofDays": "180"}

    def test_overview_tells_a_direct_listing_from_an_offering(self):
        self.assertTrue(us.is_direct(self.COIN))                          # every share a holder's, no lock-up
        self.assertFalse(us.is_direct(self.RIVN))                         # new shares, 180-day lock-up
        self.assertFalse(us.is_direct(dict(self.COIN, LockupPeriodNumberofDays="180")))
        self.assertIsNone(us.is_direct({"SharesOffered": "--"}))
        self.assertIsNone(us.is_direct(None))

    def test_flag_direct_drops_the_size_of_large_direct_listings_only(self):
        class H:
            calls = []
            def get(self, url, headers=None, params=None, **kw):
                H.calls.append(params.get("dealId"))
                po = TestDirectListing.COIN if params.get("dealId") == "d1" else TestDirectListing.RIVN
                return ic.Resp(200, json.dumps({"data": {"poOverview": po}}).encode(), url, {"Content-Type": "application/json"})
        tmp = Path(tempfile.mkdtemp())
        old = hc.HIST_DIR
        hc.set_dirs(tmp)
        self.addCleanup(hc.set_dirs, old)
        self.addCleanup(shutil.rmtree, tmp, True)
        rows = [dict(ticker="COIN", _deal_id="d1", deal_size_usd=28.7e9, deal_size_lc=28.7e9, is_spac=False),
                dict(ticker="RIVN", _deal_id="d2", deal_size_usd=11.9e9, deal_size_lc=11.9e9, is_spac=False),
                dict(ticker="SMAL", _deal_id="d3", deal_size_usd=50e6, deal_size_lc=50e6, is_spac=False),
                dict(ticker="SPAC", _deal_id="d4", deal_size_usd=900e6, deal_size_lc=900e6, is_spac=True)]
        info = {}
        us.flag_direct(rows, H(), info)
        self.assertEqual(H.calls, ["d1", "d2"])                          # small deals and SPACs are not asked
        self.assertTrue(rows[0]["is_direct"])
        self.assertIsNone(rows[0]["deal_size_usd"])
        self.assertNotIn("is_direct", rows[1])
        self.assertEqual(rows[1]["deal_size_usd"], 11.9e9)
        self.assertEqual(info["direct"], ["COIN"])

if __name__ == "__main__":
    unittest.main()
