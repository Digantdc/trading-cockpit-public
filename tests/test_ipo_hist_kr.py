"""pipeline/ipo_hist_kr.py on saved KRX KIND and 38.co.kr replies (tests/fixtures/ipo_history/kr_*.html). No network.

Fixtures (real replies of 2026-10-16, rows selected, every cell kept):
  kr_kind_listing_2021.html  KIND 신규상장기업현황 fragment (UTF-8) for 2021: 핑거 (KOSDAQ IPO), 씨이랩 / 엠로 / 툴젠
                             (KONEX -> KOSDAQ moves WITH an offering), PI첨단소재 (KOSDAQ -> KOSPI move, no offering),
                             신한서부티엔디리츠 (KOSPI REIT), 케이티비네트워크, 하나금융20호스팩 (SPAC, delisted since),
                             예스피치 (KONEX, no offering price)
  kr_38_nw_hist_p1.html      38.co.kr ?o=nw&page=1 (EUC-KR): LG에너지솔루션 (2022, no KIND row), 하나금융스팩20호,
                             케이티비네트워크, 신한서부티엔디리츠, 툴젠 (newest first)
  kr_38_nw_hist_p2.html      page 2: 엠로, 씨이랩, 핑거, 지놈앤컴퍼니 (2020-12, older than the 2021 window)
"""
import email.message
import json
import sys
import unittest
import urllib.parse
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic          # noqa: E402
import ipo_hist_common as hc     # noqa: E402
import ipo_hist_kr as m          # noqa: E402
import ipo_src_kr as kr          # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo_history"
KIND = (FIX / "kr_kind_listing_2021.html").read_bytes()
NW1 = (FIX / "kr_38_nw_hist_p1.html").read_bytes()
NW2 = (FIX / "kr_38_nw_hist_p2.html").read_bytes()
EMPTY_KIND = "<table><tbody></tbody></table>".encode()


def fx1000(ccy, day):
    return 1000.0


def problems(row):
    """ipo_hist_common.validate_row as ipo_hist_fetch.clean_rows applies it: rows go through hc.new_row first,
    which adds the contract keys the module's own COLS lacks (is_direct, added for the US lane)."""
    return hc.validate_row(hc.new_row(**{k: v for k, v in row.items() if k in hc.COLS}))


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
    """routes: [(url substring, bytes | callable(req) -> bytes)]. Returns (Http, URLs asked, POST bodies)."""
    calls, posts = [], []

    def urlopen(req, timeout=None, context=None):
        calls.append(req.full_url)
        if req.data is not None:
            posts.append(dict(urllib.parse.parse_qsl(req.data.decode("utf-8"), keep_blank_values=True)))
        for sub, body in routes:
            if sub in req.full_url:
                return FakeResp(body(req) if callable(body) else body)
        raise urllib.error.HTTPError(req.full_url, 404, "nf", email.message.Message(), None)
    return ic.Http(min_gap_s=0, retries=0, urlopen=urlopen, sleep=lambda s: None), calls, posts


def kind_rows():
    return m.parse_kind_listings(KIND.decode("utf-8"))


def nw_rows():
    return m.parse_38_nw(NW1.decode("euc-kr")) + m.parse_38_nw(NW2.decode("euc-kr"))


def assemble(since="2021-01-01", until="2021-12-31", nw=None, stats=None, uni=None, reg=None):
    return m.assemble(kind_rows(), nw_rows() if nw is None else nw, since, until, fx=fx1000,
                      uni={} if uni is None else uni, reg={} if reg is None else reg, stats=stats)


class TestParsePages(unittest.TestCase):
    def setUp(self):
        self.kind = {k["name"]: k for k in kind_rows()}
        self.nw = {x["name"]: x for x in nw_rows()}

    def test_kind_rows_boards_and_amounts(self):
        self.assertEqual(len(self.kind), 9)
        self.assertEqual({n: k["board"] for n, k in self.kind.items()},
                         {"하나금융20호스팩": "kosdaq", "케이티비네트워크": "kosdaq", "예스피치": "konex",
                          "툴젠": "kosdaq", "신한서부티엔디리츠": "kospi", "엠로": "kosdaq",
                          "PI첨단소재": "kospi", "씨이랩": "kosdaq", "핑거": "kosdaq"})     # 유가증권 / 코스닥 / 코넥스
        f = self.kind["핑거"]
        self.assertEqual((f["list_date"], f["list_type"], f["issue_price"]), ("2021-01-29", "신규상장", 16000.0))
        self.assertEqual(f["deal_size_lc"], 20_800_000_000)              # 공모금액 20,800,000 천원
        self.assertEqual(f["shares"], 8839014.0)
        self.assertEqual(f["lead_managers"], ["대신증권"])
        self.assertEqual(f["industry"], "소프트웨어 개발 및 공급업")
        self.assertEqual(f["isur_cd"], "16373")
        self.assertFalse(f["delisted"])

    def test_kind_flags_delisted_and_missing_offering(self):
        self.assertTrue(self.kind["하나금융20호스팩"]["delisted"])         # 상장폐지 icon: kept, so the year is complete
        self.assertIsNone(self.kind["예스피치"]["issue_price"])          # KONEX listing without an offering
        self.assertIsNone(self.kind["예스피치"]["deal_size_lc"])
        self.assertEqual(self.kind["툴젠"]["list_type"], "이전상장")

    def test_38_rows_codes_and_first_day_prices(self):
        self.assertEqual(len(m.parse_38_nw(NW1.decode("euc-kr"))), 5)
        self.assertEqual(len(m.parse_38_nw(NW2.decode("euc-kr"))), 4)
        f = self.nw["핑거"]
        self.assertEqual((f["no"], f["code"], f["list_date"]), ("1619", "163730", "2021-01-29"))
        self.assertEqual((f["issue_price"], f["open"], f["close1"]), (16000.0, 32000.0, 29100.0))
        self.assertFalse(f["pending"])
        self.assertEqual(self.nw["LG에너지솔루션 (유가)"]["code"], "373220")

    def test_38_page_without_the_table_is_counted(self):
        stats = {}
        self.assertEqual(m.parse_38_nw("<html>maintenance</html>", stats), [])
        self.assertEqual(stats["nw_table_missing"], 1)

    def test_display_name_drops_market_and_former_name_suffixes(self):
        self.assertEqual(m.display_name("LG에너지솔루션 (유가)"), "LG에너지솔루션")
        self.assertEqual(m.display_name("디티에스(구.동양티에스)"), "디티에스")
        self.assertEqual(m.display_name("핑거"), "핑거")

    def test_names_match_across_the_two_sources(self):
        self.assertTrue(m._names_match("핑거", "핑거 (유가)"))
        self.assertTrue(m._names_match("하나금융20호스팩", "하나금융스팩20호"))          # same SPAC, series 20
        self.assertTrue(m._names_match("에이치엠씨제7호스팩", "에이치엠씨아이비스팩7호"))
        self.assertFalse(m._names_match("에이치엠씨제7호스팩", "에이치엠씨아이비스팩8호"))  # another series
        self.assertFalse(m._names_match("핑거", "씨이랩"))

    def test_is_ipo_counts_a_move_only_with_an_offering(self):
        self.assertTrue(m.is_ipo(self.kind["핑거"]))
        self.assertTrue(m.is_ipo(self.kind["툴젠"]))                      # KONEX -> KOSDAQ with 공모가 + 공모금액
        self.assertTrue(m.is_ipo(self.kind["예스피치"]))                  # 신규상장 needs no price
        self.assertFalse(m.is_ipo(self.kind["PI첨단소재"]))               # KOSDAQ -> KOSPI, nothing sold
        self.assertFalse(m.is_ipo(dict(self.kind["툴젠"], deal_size_lc=None)))


class TestJoin(unittest.TestCase):
    def test_same_day_and_price_pairs_the_two_spellings_of_a_spac(self):
        pairs = {k["name"]: n for k, n in m.join(kind_rows(), nw_rows())}
        self.assertEqual(pairs["하나금융20호스팩"]["name"], "하나금융스팩20호")
        self.assertEqual(pairs["핑거"]["code"], "163730")
        self.assertIsNone(pairs["예스피치"])                              # KONEX: 38.co.kr does not list it

    def test_fallback_to_the_normalised_name_within_three_days(self):
        kind = [k for k in kind_rows() if k["name"] == "핑거"]
        nw = [dict(x, list_date="2021-02-01", issue_price=None) for x in nw_rows() if x["name"] == "핑거"]
        stats = {}
        self.assertIsNotNone(m.join(kind, nw, stats)[0][1])               # 3 days later, price missing: by name
        self.assertEqual(stats["joined"], 1)
        far = [dict(x, list_date="2021-02-02", issue_price=None) for x in nw_rows() if x["name"] == "핑거"]
        self.assertIsNone(m.join(kind, far)[0][1])                        # 4 days: not the same listing

    def test_stats(self):
        stats = {}
        pairs = m.join([k for k in kind_rows() if m.is_ipo(k)], nw_rows(), stats)
        self.assertEqual((stats["joined"], stats["kind_only"], stats["nw_only"]), (7, 1, 2))
        self.assertEqual(len(pairs), 8)


class TestAssemble(unittest.TestCase):
    def setUp(self):
        self.stats = {}
        self.rows = assemble(stats=self.stats)
        self.by = {r["name"]: r for r in self.rows}

    def test_contract_every_row_validates(self):
        self.assertEqual(len(self.rows), 8)                              # 9 KIND rows - the PI첨단소재 move
        self.assertEqual(len({r["id"] for r in self.rows}), 8)
        for r in self.rows:
            self.assertEqual(tuple(r), m.COLS)
            self.assertTrue(set(r) <= set(hc.COLS))                      # every key is a contract column
            self.assertEqual(problems(r), [], r["id"])
            self.assertEqual((r["market"], r["cc"], r["exchange"], r["currency"]), ("Korea", "KR", "KRX", "KRW"))
            for k in ("last", "last_asof", "since_ret", "trading", "deal_size_usd"):
                self.assertIsNone(r[k], k)
        days = [(r["list_date"], r["id"]) for r in self.rows]
        self.assertEqual(days, sorted(days))
        self.assertEqual(self.stats["moves_dropped"], 1)

    def test_one_row_fully_checked_finger(self):
        r = self.by["핑거"]
        self.assertEqual(r["id"], "kr:n1619")                            # the 38 deal number: the live feed's id
        self.assertEqual(r["ticker"], "163730")
        self.assertEqual(r["tv_symbol"], "KRX:163730")
        self.assertEqual((r["market"], r["exchange"], r["board"]), ("Korea", "KRX", "kosdaq"))
        self.assertEqual(r["list_date"], "2021-01-29")
        self.assertEqual(r["currency"], "KRW")
        self.assertEqual(r["issue_price"], 16000.0)
        self.assertEqual(r["deal_size_lc"], 20_800_000_000)
        self.assertEqual(r["mcap_usd"], 16000 * 8839014 / 1000.0)        # 공모가 x 최초상장주식수 / KRW per USD
        self.assertEqual(r["sector"], "Information Technology")
        self.assertEqual(r["industry"], "소프트웨어 개발 및 공급업")
        self.assertEqual(r["lead_managers"], ["대신증권"])
        self.assertEqual(r["day1_ret"], 0.8188)                          # 29,100 / 16,000 - 1, a fraction not 81.88
        self.assertEqual(r["day1_src"], "exchange")
        self.assertFalse(r["is_spac"])
        self.assertFalse(r["is_reit"])

    def test_day1_is_a_fraction_and_negative_when_it_closed_below_the_offer(self):
        self.assertEqual(self.by["툴젠"]["day1_ret"], 0.3014)             # 91,100 / 70,000 - 1
        self.assertEqual(self.by["케이티비네트워크"]["day1_ret"], -0.0776)
        self.assertEqual(self.by["신한서부티엔디리츠"]["day1_ret"], -0.017)
        for r in self.rows:
            if r["day1_ret"] is None:
                self.assertIsNone(r["day1_src"], r["id"])
            else:
                self.assertEqual(r["day1_src"], "exchange", r["id"])
                self.assertLess(abs(r["day1_ret"]), 20)                  # never a percent

    def test_board_mapping_kospi_kosdaq_konex(self):
        self.assertEqual(self.by["신한서부티엔디리츠"]["board"], "kospi")
        self.assertEqual(self.by["핑거"]["board"], "kosdaq")
        self.assertEqual(self.by["엠로"]["board"], "kosdaq")              # now on KOSDAQ after the move
        self.assertEqual(self.by["예스피치"]["board"], "konex")           # the history contract names it, not None

    def test_konex_listing_keeps_the_kind_spine(self):
        r = self.by["예스피치"]                                            # 38.co.kr has no KONEX listings
        self.assertEqual(r["id"], "kr:name-" + kr.norm_name("예스피치"))
        self.assertIsNone(r["ticker"])
        self.assertIsNone(r["tv_symbol"])
        self.assertIsNone(r["issue_price"])
        self.assertIsNone(r["mcap_usd"])                                 # no offering price: no market cap
        self.assertEqual((r["day1_ret"], r["day1_src"]), (None, None))
        self.assertEqual(self.stats["kind_only"], 1)

    def test_spac_flag_and_sector(self):
        r = self.by["하나금융20호스팩"]
        self.assertTrue(r["is_spac"])                                    # 스팩
        self.assertEqual(r["sector"], "Financials")
        self.assertEqual(r["board"], "kosdaq")
        self.assertEqual((r["issue_price"], r["deal_size_lc"]), (2000.0, 6_000_000_000))
        self.assertEqual(r["day1_ret"], 0.0675)                          # joined to '하나금융스팩20호' on day + price
        self.assertEqual({n for n, x in self.by.items() if x["is_spac"]}, {"하나금융20호스팩"})

    def test_spac_in_the_38_name_alone_still_flags(self):
        k = dict(next(k for k in kind_rows() if k["name"] == "핑거"), name="하나금융20호")
        row = m.to_row(k, {"no": "1", "name": "하나금융스팩20호", "code": "400560", "close1": None, "issue_price": 16000.0},
                       fx=fx1000, uni={}, reg={})
        self.assertTrue(row["is_spac"])
        self.assertEqual(row["sector"], "Financials")

    def test_reit_flag_and_sector(self):
        r = self.by["신한서부티엔디리츠"]
        self.assertTrue(r["is_reit"])
        self.assertEqual(r["sector"], "Real Estate")
        self.assertEqual({n for n, x in self.by.items() if x["is_reit"]}, {"신한서부티엔디리츠"})
        k = dict(next(k for k in kind_rows() if k["name"] == "핑거"), name="코크렙인프라투융자")
        self.assertEqual(m.to_row(k, None, fx=fx1000, uni={}, reg={})["sector"], "Financials")   # infra funds

    def test_moves_with_an_offering_are_ipos_moves_without_are_dropped(self):
        for name in ("툴젠", "엠로"):
            self.assertIn(name, self.by)
            self.assertEqual(self.by[name]["board"], "kosdaq")
        self.assertNotIn("PI첨단소재", self.by)
        self.assertEqual(self.by["엠로"]["day1_ret"], 0.2522)

    def test_a_38_row_with_no_kind_row_is_not_added(self):
        self.assertEqual(self.stats["nw_only"], 2)
        self.assertFalse([r for r in self.rows if "LG" in r["name"] or "지놈" in r["name"]])

    def test_date_window_filter(self):
        rows = assemble(since="2021-06-01", until="2021-12-15")
        self.assertEqual({r["name"] for r in rows}, {"엠로", "툴젠", "신한서부티엔디리츠", "예스피치"})
        self.assertTrue(all("2021-06-01" <= r["list_date"] <= "2021-12-15" for r in rows))
        rows = assemble(since="2021-12-10", until="2021-12-10")           # both bounds inclusive
        self.assertEqual({r["name"] for r in rows}, {"툴젠", "신한서부티엔디리츠"})

    def test_a_listing_whose_first_close_is_not_out_yet_has_no_day1(self):
        text = NW2.decode("euc-kr").replace("29,100", "예정")             # 핑거's 첫날종가 cell
        nw = m.parse_38_nw(NW1.decode("euc-kr")) + m.parse_38_nw(text)
        self.assertTrue(next(x for x in nw if x["name"] == "핑거")["pending"])
        rows = {r["name"]: r for r in assemble(nw=nw)}
        self.assertIsNone(rows["핑거"]["day1_ret"])
        self.assertTrue(rows["핑거"]["id"].startswith("kr:name-"))        # unjoined: the name id, no ticker
        self.assertIsNone(rows["핑거"]["ticker"])

    def test_name_en_and_sector_fall_back_to_the_universe_and_registry(self):
        uni = {"199800": {"name": "ToolGen", "sector": "Health Care", "industry": None}}
        reg = {kr.norm_name("엠로"): {"name_en": "Emro", "industry": "소프트웨어 개발 및 공급업"}}
        rows = {r["name"]: r for r in assemble(uni=uni, reg=reg)}
        self.assertEqual(rows["툴젠"]["name_en"], "ToolGen")
        self.assertEqual(rows["툴젠"]["sector"], "Health Care")           # KIND class is 'Other': universe sector used
        self.assertEqual(rows["엠로"]["name_en"], "Emro")
        self.assertEqual(self.by["툴젠"]["sector"], "Other")
        self.assertIsNone(self.by["툴젠"]["name_en"])

    def test_unknown_column_rejected(self):
        with self.assertRaises(TypeError):
            m.new_hist_row(fair_value=1)


class TestFetch(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(m, "_UNIVERSE", {}),                  # not data/universe.csv
                  mock.patch.object(m, "registry", lambda: {}),           # not data/ipo/kr_registry.json
                  mock.patch.dict(m._FX, {"KRW": ([], [])})):             # not data/fx_series.parquet
            p.start()
            self.addCleanup(p.stop)

    ROUTES = [("kind.krx.co.kr/listinvstg/listingcompany.do", KIND), ("o=nw&page=1", NW1), ("o=nw&page=2", NW2)]

    def go(self, since="2021-01-01", until="2021-12-31", budget=10, rts=None):
        http, calls, posts = fake_http(self.ROUTES if rts is None else rts)
        rows = m.fetch(since, until, budget=budget, http=http)
        return rows, http, calls, posts

    def test_one_kind_post_per_year_then_38_pages_until_older_than_since(self):
        rows, http, calls, posts = self.go()
        self.assertEqual(len(rows), 8)
        self.assertEqual(len(calls), 3)                                  # KIND + page 1 + page 2 (2020-12 row: stop)
        self.assertIn("kind.krx.co.kr", calls[0])
        self.assertTrue(calls[1].endswith("o=nw&page=1") and calls[2].endswith("o=nw&page=2"))
        self.assertEqual(len(posts), 1)
        self.assertEqual((posts[0]["fromDate"], posts[0]["toDate"]), ("2021-01-01", "2021-12-31"))
        self.assertEqual(posts[0]["listTypeArrStr"], "01|02|")           # 신규상장 + 이전상장
        self.assertEqual(posts[0]["currentPageSize"], "3000")
        for r in rows:
            self.assertEqual(problems(r), [], r["id"])
        self.assertTrue(m.LAST_RUN["complete"])
        self.assertEqual((m.LAST_RUN["kind_years"], m.LAST_RUN["nw_pages"]), ([2021], 2))
        self.assertEqual((m.LAST_RUN["rows"], m.LAST_RUN["requests"]), (8, 3))
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["핑거"]["day1_ret"], 0.8188)
        self.assertEqual(by["핑거"]["mcap_usd"], round(16000 * 8839014 / ic.FX_FALLBACK["KRW"]))

    def test_one_post_per_calendar_year_with_clipped_dates(self):
        def by_year(req):
            return KIND if b"fromDate=2021" in req.data else EMPTY_KIND
        rts = [("kind.krx.co.kr", by_year), ("o=nw&page=1", NW1), ("o=nw&page=2", NW2)]
        rows, http, calls, posts = self.go(since="2021-01-01", until="2022-06-30", rts=rts)
        self.assertEqual([(p["fromDate"], p["toDate"]) for p in posts],
                         [("2021-01-01", "2021-12-31"), ("2022-01-01", "2022-06-30")])
        self.assertEqual(m.LAST_RUN["kind_years"], [2021, 2022])
        self.assertEqual(len(rows), 8)

    def test_walk_stops_at_the_first_page_older_than_since(self):
        rows, http, calls, posts = self.go(since="2022-01-01", until="2022-12-31")
        self.assertEqual(len(calls), 2)                                  # page 1 already ends in 2021-12: no page 2
        self.assertEqual(m.LAST_RUN["nw_pages"], 1)
        self.assertEqual(rows, [])                                       # the fake KIND reply holds 2021 rows only

    def test_budget_is_honoured_partial_first_day_data(self):
        rows, http, calls, posts = self.go(budget=2)                     # the KIND post + 38 page 1
        self.assertEqual(len(calls), 2)
        self.assertEqual(http.n_requests, 2)
        self.assertFalse(m.LAST_RUN["complete"])
        self.assertTrue(any("budget" in n for n in m.LAST_RUN["notes"]))
        self.assertEqual(len(rows), 8)                                   # KIND is the spine: every listing is kept
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["툴젠"]["day1_ret"], 0.3014)                  # on page 1
        self.assertIsNone(by["핑거"]["day1_ret"])                         # on page 2: not fetched
        self.assertTrue(by["핑거"]["id"].startswith("kr:name-"))
        self.assertEqual(m.LAST_RUN["nw_pages"], 1)

    def test_budget_of_one_gives_the_kind_rows_alone(self):
        rows, http, calls, posts = self.go(budget=1)
        self.assertEqual((len(calls), http.n_requests), (1, 1))
        self.assertEqual(len(rows), 8)
        self.assertFalse(m.LAST_RUN["complete"])
        self.assertTrue(all(r["day1_ret"] is None and r["ticker"] is None for r in rows))

    def test_budget_counts_from_requests_already_made(self):
        http, calls, posts = fake_http(self.ROUTES)
        http.get("https://kind.krx.co.kr/listinvstg/listingcompany.do")      # one request before fetch() starts
        m.fetch("2021-01-01", "2021-12-31", budget=2, http=http)
        self.assertEqual(http.n_requests, 3)                             # 1 earlier + the budget of 2

    def test_38_sibling_shares_the_remaining_budget(self):
        real = ic.Http(max_requests=10)                                  # default urlopen: no request is made here
        real.n_requests = 4
        sub = m._sibling_38(real)
        self.assertIsNot(sub, real)
        self.assertEqual(sub.max_requests, 6)
        self.assertIs(sub._urlopen, kr._legacy_urlopen)                  # SECLEVEL-1 TLS opener for 38.co.kr
        fake, _, _ = fake_http([])
        self.assertIs(m._sibling_38(fake), fake)                         # an injected opener is left alone

    def test_kind_not_answering_raises(self):
        with self.assertRaises(ic.IpoFetchError):
            self.go(rts=[("o=nw&page=1", NW1)])

    def test_38_down_still_gives_the_kind_rows(self):
        rows, http, calls, posts = self.go(rts=[("kind.krx.co.kr", KIND)])
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(r["day1_ret"] is None for r in rows))
        self.assertTrue(any("38 nw page 1" in n for n in m.LAST_RUN["notes"]))

    def test_38_down_marks_the_run_incomplete(self):
        self.go(rts=[("kind.krx.co.kr", KIND)])
        self.assertFalse(m.LAST_RUN["complete"])


if __name__ == "__main__":
    unittest.main()
