"""pipeline/ipo_kind.py + pipeline/ipo_us_overview.py — listing kinds and Nasdaq deal terms (no network).

REAL FUNCTIONS UNDER TEST: kind_of (curated decisions first; FPO names; SPAC; direct; A+H twin dated both ways —
a twin with no IPO row since 2021 listed before, a twin that listed later never makes THIS row the second
listing, a same-week dual listing is two IPOs; Japan's no-offering TSE listings; REIT/InvIT; plain IPO),
line_to_id, KindContext.load (dup_lines split + fallback, joins injected), candidates (cross-listings left to a
human), build_ipo_history.apply_kinds (counts, never fails without its inputs), ipo_hist_common.validate_row
(kind enum), ipo_us_overview.extract (number / date parsing, '--' as unknown) and targets (non-SPAC since 2021,
biggest deal first).
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import build_ipo_history as bih  # noqa: E402
import ipo_hist_common as hc  # noqa: E402
import ipo_kind as k  # noqa: E402
import ipo_us_overview as uo  # noqa: E402


def r(id_, cc, day, **kw):
    out = dict(id=id_, cc=cc, list_date=day, name=kw.pop("name", f"Co {id_}"), name_en=None, is_spac=False,
               is_reit=False, is_direct=False, issue_price=10.0, deal_size_usd=100e6, tv_symbol=None, ticker=None)
    out.update(kw)
    return out


def ctx(rows, twins=None, cross=None, lines=None):
    c = k.KindContext(twins=twins or {}, line_of=lines or {}, cross=cross or {})
    for x in rows:
        c.list_date_of[x["id"].split("@")[0]] = x["list_date"]
    return c


class TestKind(unittest.TestCase):
    def test_simple_kinds(self):
        self.assertEqual(k.kind_of(r("in:IDEAFPO", "IN", "2024-04-25", name="Vodafone Idea Limited - FPO"))[0],
                         "fpo")
        self.assertEqual(k.kind_of(r("us:S", "US", "2021-02-01", is_spac=True))[0], "spac")
        self.assertEqual(k.kind_of(r("us:COIN", "US", "2021-04-14", is_direct=True))[0], "direct")
        self.assertEqual(k.kind_of(r("in:R", "IN", "2023-01-01", is_reit=True))[0], "reit_invit")
        self.assertEqual(k.kind_of(r("us:N", "US", "2023-01-01"))[0], "ipo")
        self.assertNotEqual(k.kind_of(r("in:X", "IN", "2024-01-01", name="Saffron FPOrtunity Ltd"))[0], "fpo")

    def test_curated_wins(self):
        self.assertEqual(k.kind_of(r("us:SKHY", "US", "2026-07-10"))[0], "second_listing")
        self.assertEqual(k.kind_of(r("hk:09888", "HK", "2021-03-23"))[0], "second_listing")
        self.assertEqual(k.kind_of(r("us:TUYA", "US", "2021-03-18"))[0], "ipo")

    def test_twin_listed_before_2021_makes_this_a_second_listing(self):
        rows = [r("hk:03750", "HK", "2025-05-20")]
        c = ctx(rows, twins={"3750.HK": ["300750.SZ"]}, lines={"hk:03750": "3750.HK"})
        kind, why = k.kind_of(rows[0], c)
        self.assertEqual(kind, "second_listing")
        self.assertIn("300750.SZ", why)

    def test_twin_dated_both_ways(self):
        a = r("cn:688630", "CN", "2021-04-01")
        h = r("hk:09630", "HK", "2026-06-26")
        tw = {"688630.SS": ["9630.HK"], "9630.HK": ["688630.SS"]}
        c = ctx([a, h], twins=tw, lines={"cn:688630": "688630.SS", "hk:09630": "9630.HK"})
        self.assertEqual(k.kind_of(a, c)[0], "ipo")                      # the A-share came first
        self.assertEqual(k.kind_of(h, c)[0], "second_listing")

    def test_same_week_dual_listing_is_two_ipos(self):
        a = r("cn:600001", "CN", "2024-05-02")
        h = r("hk:00001", "HK", "2024-05-06")
        tw = {"600001.SS": ["0001.HK"], "0001.HK": ["600001.SS"]}
        c = ctx([a, h], twins=tw, lines={"cn:600001": "600001.SS", "hk:00001": "0001.HK"})
        self.assertEqual((k.kind_of(a, c)[0], k.kind_of(h, c)[0]), ("ipo", "ipo"))

    def test_japan_listing_without_an_offering(self):
        self.assertEqual(k.kind_of(r("jp:5461", "JP", "2022-12-28", issue_price=None, deal_size_usd=None))[0],
                         "second_listing")
        self.assertEqual(k.kind_of(r("jp:9999", "JP", "2022-12-28"))[0], "ipo")

    def test_line_to_id(self):
        self.assertEqual(k.line_to_id("0941.HK"), "hk:00941")
        self.assertEqual(k.line_to_id("600941.SS"), "cn:600941")
        self.assertEqual(k.line_to_id("000333.SZ"), "cn:000333")
        self.assertIsNone(k.line_to_id("AAPL"))

    def test_context_load_and_candidates(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            dup = tmp / "dup.json"
            dup.write_text(json.dumps({"symbols": {"ABCD": "France"},
                                       "split": {"3750.HK": {"twin": ["300750.SZ"]}},
                                       "fallback": [{"h": "6160.HK", "a": "688235.SS"}]}))
            rows = [r("hk:03750", "HK", "2025-05-20", tv_symbol="HKEX:3750"),
                    r("cn:688235", "CN", "2021-12-15", tv_symbol="SSE:688235", ticker="688235"),
                    r("us:ABCD", "US", "2022-01-05", tv_symbol="NASDAQ:ABCD")]
            c = k.KindContext.load(rows, sym_by_tv={"HKEX:3750": "3750.HK", "NASDAQ:ABCD": "ABCD"}, dup_path=dup)
            self.assertEqual(c.line_of["cn:688235"], "688235.SS")            # from the row's own code
            self.assertEqual(k.kind_of(rows[0], c)[0], "second_listing")
            self.assertEqual(k.kind_of(rows[1], c)[0], "second_listing")      # BeOne: HK twin before 2021
            self.assertEqual(k.kind_of(rows[2], c)[0], "ipo")                 # cross-listing: NOT automatic
            self.assertEqual(k.candidates(rows, c), ["us:ABCD (ABCD, kept France)"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_apply_kinds_counts_and_validate_row(self):
        rows = [r("us:A", "US", "2021-01-04"), r("us:B", "US", "2021-01-05", is_spac=True)]
        counts, cands = bih.apply_kinds(rows, ctx(rows))
        self.assertEqual(counts, {"ipo": 1, "spac": 1})
        self.assertEqual(cands, [])
        row = hc.new_row(id="us:A", cc="US", name="A", list_date="2021-01-04", kind="spac")
        self.assertEqual(hc.validate_row(row), [])
        row["kind"] = "weird"
        self.assertTrue(any("bad kind" in p for p in hc.validate_row(row)))
        self.assertEqual(hc.COLS[-1], "kind")                                  # appended last: additive


class TestLiveTwins(unittest.TestCase):
    def test_a_symbol_less_live_row_matching_a_priced_row_is_dropped(self):
        hist = [dict(id="kr:n2316", cc="KR", list_date="2026-10-20", issue_price=90500.0,
                     deal_size_lc=201091000000, tv_symbol="KRX:0158S0")]
        live = [dict(id="kr:kind-20260129000215", cc="KR", list_date="2026-10-20", issue_price=90500,
                     deal_size_lc=201091000000, tv_symbol=None),
                dict(id="kr:n2316", cc="KR", list_date="2026-10-20", issue_price=90500,
                     deal_size_lc=201091000000, tv_symbol="KRX:0158S0"),
                dict(id="kr:kind-other", cc="KR", list_date="2026-10-20", issue_price=12000,
                     deal_size_lc=5e9, tv_symbol=None)]                 # a different deal the same day stays
        self.assertEqual([x["id"] for x in bih.drop_live_twins(hist, live)], ["kr:n2316", "kr:kind-other"])
        merged, added = bih.join_live(hist, live)
        self.assertEqual(sorted(x["id"] for x in merged), ["kr:kind-other", "kr:n2316"])


class TestOverview(unittest.TestCase):
    PO = {"SharesOutstanding": {"value": "3,458,439,345"}, "SharesOffered": {"value": 289150555.0},
          "ShareholderSharesOffered": {"value": "--"}, "SharesOverAllotment": {"value": "43,372,583"},
          "LockupPeriodNumberofDays": {"value": "180"}, "LockupPeriodExpirationDate": {"value": "06/07/2022"},
          "QuietPeriodExpirationDate": {"value": "01/18/2022"}, "ProposedSharePrice": {"value": "$9.00"},
          "DollarValueOfSharesOffered": {"value": "$2,602,354,995"}, "DealStatus": {"value": "Priced"},
          "DealId": {"value": "1010055-100948"}}

    def test_extract(self):
        e = uo.extract(self.PO)
        self.assertEqual(e["shares_out"], 3458439345)
        self.assertEqual(e["shares_offered"], 289150555)
        self.assertIsNone(e["holder_shares"])
        self.assertEqual(e["overallot"], 43372583)
        self.assertEqual((e["lockup_days"], e["lockup_end"], e["quiet_end"]), (180, "2022-06-07", "2022-01-18"))
        self.assertEqual((e["price"], e["offer_usd"]), (9.0, 2602354995))
        self.assertIsNone(uo.extract(None))
        self.assertIsNone(uo._day("13/45/2022"))

    def test_targets(self):
        rows = [{"id": "us:A", "_deal_id": "1", "list_date": "2021-03-01", "deal_size_usd": 1e8},
                {"id": "us:B", "_deal_id": "2", "list_date": "2022-03-01", "deal_size_usd": 5e9},
                {"id": "us:S", "_deal_id": "3", "list_date": "2022-03-01", "deal_size_usd": 9e9, "is_spac": True},
                {"id": "us:O", "_deal_id": "4", "list_date": "2020-12-01", "deal_size_usd": 9e9},
                {"id": "us:N", "_deal_id": None, "list_date": "2022-03-01"}]
        self.assertEqual([x["id"] for x in uo.targets(rows)], ["us:B", "us:A"])


if __name__ == "__main__":
    unittest.main()
