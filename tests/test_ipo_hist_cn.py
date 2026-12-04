"""pipeline/ipo_hist_cn.py on saved Eastmoney replies (tests/fixtures/ipo_history/cn_*.json). No network.

Fixtures (real replies of 2026-10-16 to the listing-day-filtered RPTA_APP_IPOAPPLY query, records
selected, every column kept except BALLOT_NUM / ISSUE_WAY_EXPLAIN cut to 40 characters):
  cn_hist_p1.json  003031 (SZSE main, first row of 2021), 920344 (Beijing, NEEQ select tier, Jan 2021),
                   an SSE main-board 60xxxx row, 688032 (STAR)
  cn_hist_p2.json  688032 again (the page overlap the old one-key sort produced), a 301xxx ChiNext row,
                   920196 (Beijing, listed on the fetch day: no first-day change yet)
  cn_hist_empty.json  the reply past the last page (success=false, code 9201), from tests/fixtures/ipo.
"""
import email.message
import json
import sys
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic     # noqa: E402
import ipo_hist_cn as m     # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo_history"
P1, P2, EMPTY = ((FIX / n).read_bytes() for n in ("cn_hist_p1.json", "cn_hist_p2.json", "cn_hist_empty.json"))


def fx7(ccy, day):
    return 7.0


class FakeResp:
    def __init__(self, body, status=200):
        self._b, self.status = body, status
        self.headers = email.message.Message()

    def read(self):
        return self._b

    def getcode(self):
        return self.status

    def info(self):
        return self.headers

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_http(routes):
    calls = []

    def urlopen(req, timeout=None, context=None):
        calls.append(req.full_url)
        for sub, body in routes:
            if sub in req.full_url:
                return FakeResp(body)
        raise urllib.error.HTTPError(req.full_url, 404, "nf", email.message.Message(), None)
    return ic.Http(min_gap_s=0, retries=0, urlopen=urlopen, sleep=lambda s: None), calls


def records():
    recs = []
    for body in (P1, P2):
        r, meta = m.parse_page(body)
        assert meta["ok"]
        recs += r
    return recs


class TestParse(unittest.TestCase):
    def setUp(self):
        self.stats = {}
        self.rows = m.parse_records(records(), "2021-01-01", "2026-10-16", fx=fx7, uni={}, stats=self.stats)
        self.by = {r["ticker"]: r for r in self.rows}

    def test_one_row_per_code_and_contract_keys(self):
        self.assertEqual(len(self.rows), 6)
        self.assertEqual(self.stats.get("duplicates"), 1)              # 688032 on both pages
        for r in self.rows:
            self.assertEqual(tuple(r), m.COLS)
            self.assertEqual(r["id"], "cn:" + r["ticker"])
            for k in ("last", "last_asof", "since_ret", "trading", "deal_size_usd"):
                self.assertIsNone(r[k])
            self.assertEqual((r["market"], r["cc"], r["currency"]), ("China", "CN", "CNY"))

    def test_board_exchange_and_tv_symbol(self):
        self.assertEqual((self.by["003031"]["exchange"], self.by["003031"]["board"]), ("SZSE", "main"))
        self.assertEqual(self.by["003031"]["tv_symbol"], "SZSE:003031")
        self.assertEqual((self.by["688032"]["exchange"], self.by["688032"]["board"]), ("SSE", "star"))
        self.assertEqual(self.by["688032"]["tv_symbol"], "SSE:688032")
        chinext = next(r for t, r in self.by.items() if t.startswith("301"))
        self.assertEqual((chinext["exchange"], chinext["board"]), ("SZSE", "chinext"))
        sse = next(r for t, r in self.by.items() if t.startswith("60"))
        self.assertEqual((sse["exchange"], sse["board"]), ("SSE", "main"))
        for bj in ("920344", "920196"):
            self.assertEqual((self.by[bj]["exchange"], self.by[bj]["board"]), ("BJSE", "sme"))
            self.assertIsNone(self.by[bj]["tv_symbol"])                # TradingView carries no Beijing listings

    def test_day1_is_a_fraction_from_the_source(self):
        r = self.by["003031"]
        self.assertAlmostEqual(r["day1_ret"], 0.4401, places=4)        # LD_CLOSE_CHANGE 44.0079 %
        self.assertEqual(r["day1_src"], "exchange")
        self.assertIsNone(self.by["920196"]["day1_ret"])               # listed on the fetch day
        self.assertIsNone(self.by["920196"]["day1_src"])
        for r in self.rows:
            if r["day1_ret"] is not None:
                self.assertLess(abs(r["day1_ret"]), 20)                 # never a percent

    def test_deal_size_and_market_cap_units(self):
        r = self.by["003031"]
        self.assertEqual(r["issue_price"], 15.27)
        self.assertAlmostEqual(r["deal_size_lc"], 4.072e8, places=0)    # TOTAL_RAISE_FUNDS 4.072 亿元
        self.assertAlmostEqual(r["mcap_usd"], 15.27 * 106666667 / 7.0, delta=1)
        bj = self.by["920344"]                                          # no raise column on Beijing rows
        self.assertAlmostEqual(bj["deal_size_lc"], 25 * 1131 * 1e4, places=0)
        self.assertIsNone(bj["mcap_usd"])

    def test_sector_and_lead_managers(self):
        r = self.by["003031"]
        self.assertEqual(r["sector"], "Information Technology")        # CSRC 39
        self.assertEqual(r["lead_managers"], ["中航证券有限公司"])
        for r in self.rows:
            self.assertIn(r["sector"], ic.SECTORS)
            self.assertFalse(r["is_spac"])

    def test_date_range_filter(self):
        rows = m.parse_records(records(), "2021-06-01", "2026-10-15", fx=fx7, uni={})
        days = [r["list_date"] for r in rows]
        self.assertTrue(all("2021-06-01" <= d <= "2026-10-15" for d in days))
        self.assertNotIn("003031", [r["ticker"] for r in rows])
        self.assertNotIn("920196", [r["ticker"] for r in rows])

    def test_name_en_from_the_universe(self):
        rows = m.parse_records(records(), "2021-01-01", "2026-10-16", fx=fx7,
                               uni={"003031": {"name": "Hebei Sinopack", "sector": None, "industry": None}})
        self.assertEqual(next(r for r in rows if r["ticker"] == "003031")["name_en"], "Hebei Sinopack")

    def test_unknown_column_rejected(self):
        with self.assertRaises(TypeError):
            m.new_hist_row(fair_value=1)


class TestFetch(unittest.TestCase):
    def test_walks_pages_with_filter_and_two_key_sort(self):
        http, calls = fake_http([("pageNumber=1&", P1), ("pageNumber=2&", P2)])
        rows = m.fetch("2021-01-01", "2026-10-16", budget=10, http=http)
        self.assertEqual(len(rows), 6)
        self.assertEqual(len(calls), 2)
        self.assertIn("filter=(LISTING_DATE%3E%3D'2021-01-01')(LISTING_DATE%3C%3D'2026-10-16')", calls[0])
        self.assertIn("sortColumns=LISTING_DATE,SECURITY_CODE", calls[0])
        self.assertTrue(m.LAST_RUN["complete"])

    def test_budget_is_honoured(self):
        http, calls = fake_http([("pageNumber=1&", P1), ("pageNumber=2&", P2)])
        rows = m.fetch("2021-01-01", "2026-10-16", budget=1, http=http)
        self.assertEqual(len(calls), 1)
        self.assertEqual(http.n_requests, 1)
        self.assertFalse(m.LAST_RUN["complete"])
        self.assertEqual(len(rows), 4)                                  # page 1 only

    def test_no_page_raises(self):
        http, _ = fake_http([("pageNumber=1&", EMPTY)])
        with self.assertRaises(ic.IpoFetchError):
            m.fetch("2021-01-01", "2026-10-16", budget=5, http=http)

    def test_past_the_end_reply_completes_the_walk(self):
        p1 = json.loads(P1)
        p1["result"]["pages"] = 3                                       # pretend a third page exists
        p2 = json.loads(P2)
        p2["result"]["pages"] = 3                                       # each reply restates the count
        http, calls = fake_http([("pageNumber=1&", json.dumps(p1).encode()), ("pageNumber=2&", json.dumps(p2).encode()),
                                 ("pageNumber=3&", EMPTY)])
        rows = m.fetch("2021-01-01", "2026-10-16", budget=10, http=http)
        self.assertEqual(len(calls), 3)
        self.assertTrue(m.LAST_RUN["complete"])
        self.assertEqual(len(rows), 6)


if __name__ == "__main__":
    unittest.main()
