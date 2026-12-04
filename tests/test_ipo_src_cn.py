"""pipeline/ipo_src_cn.py on saved Eastmoney data-centre replies (tests/fixtures/ipo/cn_*.json, fetched
2026-10-13). No network: fetch() is driven through a fake Http that serves the fixtures by URL.

Fixtures: cn_ipoapply_p1.json / _p2.json = 12 of the 50 live records of page 1 / page 2, every one of
the 151 columns kept verbatim except BALLOT_NUM and ISSUE_WAY_EXPLAIN (cut to 40 characters);
cn_ipoapply_empty.json = the live reply past the last page (success=false, code 9201).

Covers code -> exchange/board, numeric and date cleaning, the unit conversions (万股, 亿元, %), status
from the dates ladder at several "todays", the -120/+60-day window, CSRC industry -> GICS, the keyword
fallback, malformed records, de-duplication, the fetch failure policy and the §5 contract (validate_row,
no tracker price written anywhere)."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic    # noqa: E402
import ipo_src_cn as cn    # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo"
TODAY = "2026-10-13"
FX = 7.2                    # CNY per USD used by the parse tests (explicit, not looked up)


def fixture(name: str) -> str:
    return (FIX / name).read_text("utf-8")


P1, P2, EMPTY = fixture("cn_ipoapply_p1.json"), fixture("cn_ipoapply_p2.json"), fixture("cn_ipoapply_empty.json")
URL1, URL2 = cn.API_URL.format(page=1), cn.API_URL.format(page=2)
BY_URL = {URL1: P1, URL2: P2}


def records(text: str = P1) -> list[dict]:
    return copy.deepcopy(json.loads(text)["result"]["data"])


def rec_of(code: str) -> dict:
    return next(r for r in records(P1) + records(P2) if r["SECURITY_CODE"] == code)


def rows_at(today: str = TODAY, text=None) -> dict:
    cn.STATS.clear()
    recs = records(P1) + records(P2) if text is None else records(text)
    return {r["ticker"]: r for r in cn.parse_records(recs, today, FX)}


class FakeHttp:
    """Serves the fixtures by URL; `fail` = {url: status} forces an HTTP error; `body` overrides a reply;
    `boom` = {url} raises IpoFetchError (transport failure)."""

    def __init__(self, fail=None, body=None, boom=None):
        self.fail, self.body, self.boom = fail or {}, body or {}, boom or set()
        self.n_requests = 0
        self.calls = []

    def get(self, url, headers=None, params=None, timeout=25, cache=None, ttl_h=None, encoding=None):
        self.n_requests += 1
        self.calls.append({"url": url, "headers": headers or {}, "cache": cache, "ttl_h": ttl_h})
        if url in self.boom:
            raise ic.IpoFetchError(f"GET {url}: timeout")
        if url in self.fail:
            return ic.Resp(self.fail[url], b"error", url)
        return ic.Resp(200, self.body.get(url, BY_URL[url]).encode("utf-8"), url)


class TestExchangeBoard(unittest.TestCase):
    def test_code_prefix_decides(self):
        cases = {
            "600519": ("SSE", "main"), "601091": ("SSE", "main"), "603448": ("SSE", "main"),
            "605001": ("SSE", "main"), "688825": ("SSE", "star"), "689009": ("SSE", "star"),
            "000001": ("SZSE", "main"), "001381": ("SZSE", "main"), "002594": ("SZSE", "main"),
            "003816": ("SZSE", "main"), "300750": ("SZSE", "chinext"), "301660": ("SZSE", "chinext"),
            "302132": ("SZSE", "chinext"), "920285": ("BJSE", "sme"), "830799": ("BJSE", "sme"),
            "873122": ("BJSE", "sme"), "430047": ("BJSE", "sme"),
        }
        for code, want in cases.items():
            self.assertEqual(cn.exchange_board(code), want, code)

    def test_unknown_prefix_falls_back_to_suffix_and_text(self):
        self.assertEqual(cn.exchange_board("787001", "787001.SH", "上交所科创板"), ("SSE", "star"))
        self.assertEqual(cn.exchange_board("200011", "200011.SZ", "深交所主板"), ("SZSE", "main"))
        self.assertEqual(cn.exchange_board("123456", "123456.BJ", ""), ("BJSE", "sme"))
        self.assertEqual(cn.exchange_board("123456", None, "深圳证券交易所 创业板注册制"), ("SZSE", "chinext"))
        self.assertEqual(cn.exchange_board("900901", "900901", ""), (None, None))     # B-share, no hint
        self.assertEqual(cn.exchange_board("", None, None), (None, None))
        self.assertEqual(cn.exchange_board("ABCDEF", "ABCDEF.XX", "火星"), (None, None))

    def test_fixture_rows_carry_exchange_board_and_tv_symbol(self):
        rows = rows_at()
        want = {"001381": ("SZSE", "main", "SZSE:001381"), "301660": ("SZSE", "chinext", "SZSE:301660"),
                "601091": ("SSE", "main", "SSE:601091"), "688825": ("SSE", "star", "SSE:688825"),
                "920157": ("BJSE", "sme", None)}
        for code, (exch, board, tv) in want.items():
            r = rows[code]
            self.assertEqual((r["exchange"], r["board"], r["tv_symbol"]), (exch, board, tv), code)
            self.assertEqual((r["market"], r["cc"], r["currency"]), ("China", "CN", "CNY"))
            self.assertEqual(r["id"], f"cn:{code}")

    def test_beijing_never_gets_a_bombay_symbol(self):
        for r in rows_at().values():
            self.assertNotEqual(r["exchange"], "BSE")       # "BSE" is Bombay everywhere else in the pipeline
            if r["exchange"] == "BJSE":
                self.assertIsNone(r["tv_symbol"])
                self.assertIsNone(ic.tv_symbol(r["exchange"], r["ticker"]))     # nor can a later step build one
            else:
                self.assertEqual(r["tv_symbol"], f"{r['exchange']}:{r['ticker']}")


class TestCleaning(unittest.TestCase):
    def test_clean_num(self):
        self.assertEqual(cn.clean_num(12.01), 12.01)
        self.assertEqual(cn.clean_num(7), 7.0)
        self.assertEqual(cn.clean_num("1,234.5"), 1234.5)
        self.assertEqual(cn.clean_num(" 500 "), 500.0)
        self.assertEqual(cn.clean_num("0.0163%"), 0.0163)
        for junk in (None, "", "-", "—", "N/A", True, False, float("nan"), float("inf"), "abc", [], {}):
            self.assertIsNone(cn.clean_num(junk), repr(junk))

    def test_pos_num_treats_zero_as_unknown(self):
        self.assertIsNone(cn.pos_num(0))            # PREDICT_ISSUE_PRICE = 0 means "not set"
        self.assertIsNone(cn.pos_num("0.00"))
        self.assertIsNone(cn.pos_num(-3))
        self.assertEqual(cn.pos_num("26.88"), 26.88)

    def test_day(self):
        self.assertEqual(cn.day("2026-10-19 00:00:00"), "2026-10-19")
        self.assertEqual(cn.day("2026-10-19"), "2026-10-19")
        self.assertEqual(cn.day("2026/10/19"), "2026-10-19")
        for junk in (None, "", "2026-13-40 00:00:00", "待定", 0):
            self.assertIsNone(cn.day(junk), repr(junk))

    def test_security_code(self):
        self.assertEqual(cn.security_code({"SECURITY_CODE": "001381"}), "001381")
        self.assertEqual(cn.security_code({"SECURITY_CODE": 1381}), "001381")          # number lost its zeros
        self.assertEqual(cn.security_code({"SECURITY_CODE": None, "SECUCODE": "920285.BJ"}), "920285")
        self.assertIsNone(cn.security_code({"SECURITY_CODE": "12AB", "SECUCODE": "x"}))
        self.assertIsNone(cn.security_code({}))

    def test_units_shares_raise_lot(self):
        rows = rows_at()
        r = rows["301718"]                                # 通则康威: 3,645 万股 at 26.88, raise 9.79776 亿元
        self.assertEqual(r["shares_offered"], 36_450_000)
        self.assertEqual(r["issue_price"], 26.88)
        self.assertEqual((r["price_lo"], r["price_hi"]), (26.88, 26.88))     # no band: fixed-price idiom
        self.assertAlmostEqual(r["deal_size_lc"], 979_776_000.0, places=2)
        self.assertAlmostEqual(r["deal_size_lc"], r["issue_price"] * r["shares_offered"], delta=1.0)
        self.assertEqual((r["lot_size"], r["lot_cost_lc"]), (500, 13440.0))
        self.assertIs(r["shares_incl_shoe"], False)
        big = rows["688825"]                              # 长鑫科技: 668,808.8608 万股, 579.188473 亿元
        self.assertEqual(big["shares_offered"], 6_688_088_608)
        self.assertAlmostEqual(big["deal_size_lc"], 57_918_847_300.0, places=2)

    def test_beijing_deal_size_is_price_times_shares(self):
        r = rows_at()["920285"]                           # 远大健科: no TOTAL_RAISE_FUNDS on Beijing rows
        self.assertIsNone(rec_of("920285")["TOTAL_RAISE_FUNDS"])
        self.assertEqual(r["shares_offered"], 18_000_000)
        self.assertAlmostEqual(r["deal_size_lc"], 365_400_000.0, places=2)
        self.assertEqual((r["lot_size"], r["lot_cost_lc"]), (100, 2030.0))
        self.assertEqual(r["lead_managers"], [])

    def test_unpriced_deal_uses_the_planned_raise_and_says_so(self):
        r = rows_at()["001381"]                           # 皇冠新材: subscription 10-19, price not set
        self.assertIsNone(r["issue_price"])
        self.assertIsNone(r["price_lo"])
        self.assertIsNone(r["lot_cost_lc"])
        self.assertIsNone(r["mcap_usd"])
        self.assertEqual(r["shares_offered"], 56_304_768)
        self.assertAlmostEqual(r["deal_size_lc"], 918_681_300.0, places=2)
        self.assertIn("price not set", r["status_native"])
        self.assertIn("planned raise", r["status_native"])
        self.assertIsNone(r["demand"])

    def test_market_cap_needs_a_rate_and_post_issue_shares(self):
        r = rows_at()["301660"]                           # 12.01 × 2,878,237,397 shares / 7.2
        self.assertEqual(r["mcap_usd"], round(12.01 * 2_878_237_397 / FX, 0))
        cn.STATS.clear()
        no_fx = {x["ticker"]: x for x in cn.parse_records(records(P1), TODAY)}
        self.assertIsNone(no_fx["301660"]["mcap_usd"])
        self.assertIsNone(rows_at()["920157"]["mcap_usd"])                   # Beijing: no TOTAL_SHARES

    def test_lead_managers_split(self):
        self.assertEqual(rows_at()["301660"]["lead_managers"], ["广发证券股份有限公司", "国泰海通证券股份有限公司"])
        self.assertEqual(cn._lead_managers("甲证券，乙证券;甲证券、 丙证券 "), ["甲证券", "乙证券", "丙证券"])
        self.assertEqual(cn._lead_managers(None), [])


class TestDemand(unittest.TestCase):
    def test_lottery_and_multiples(self):
        d = rows_at()["301718"]["demand"]
        self.assertEqual(d["source"], "Eastmoney")
        self.assertAlmostEqual(d["lottery_rate_pct"], 0.01629, places=5)
        self.assertEqual(d["public_competition_x"], 6138.69)
        self.assertEqual(d["inst_competition_x"], 5427.97)                  # 询价累计报价倍数
        self.assertAlmostEqual(100 / d["lottery_rate_pct"], d["public_competition_x"], delta=1.0)
        self.assertIsNone(d["oversub_x"])
        self.assertIsNone(d["one_lot_success_pct"])
        self.assertIsNone(d["lockup_commit_pct"])

    def test_beijing_row_has_no_institutional_multiple_unless_inquiry_priced(self):
        self.assertIsNone(rows_at()["920157"]["demand"]["inst_competition_x"])   # 直接定价
        self.assertEqual(rows_at()["920072"]["demand"]["inst_competition_x"], 857.51)   # 询价 (…_BJ column)

    def test_none_before_the_subscription(self):
        self.assertIsNone(cn.demand_of({"ONLINE_ISSUE_LWR": None, "ONLINE_ES_MULTIPLE": 0}))
        self.assertEqual(cn.demand_of({"OFFLINE_VAS_MULTIPLE": "4680.24"})["inst_competition_x"], 4680.24)


class TestStatusByDates(unittest.TestCase):
    def test_statuses_on_the_fetch_day(self):
        rows = rows_at(TODAY)
        want = {"001381": "approved",      # subscription 10-19
                "920285": "approved",      # subscription 10-14
                "920296": "closed",        # subscribed 10-12, result 10-15
                "301718": "allotted",      # subscribed 10-09, lottery numbers 10-13 (today)
                "920196": "allotted",      # result 10-08, listing day not announced
                "301660": "listed",        # lists today
                "920157": "listed"}
        for code, status in want.items():
            self.assertEqual(rows[code]["status"], status, code)
            self.assertIn(rows[code]["status"], ic.STATUSES)
        self.assertEqual(cn.STATS["by_status"], {"approved": 2, "closed": 1, "allotted": 2, "listed": 14})

    def test_one_deal_walks_the_ladder(self):
        # 远大健科 920285: subscription 2026-10-14, result notice 2026-10-19, no listing day yet
        seq = {"2026-10-13": "approved", "2026-10-14": "open", "2026-10-15": "closed",
               "2026-10-18": "closed", "2026-10-19": "allotted", "2026-11-20": "allotted"}
        for today, status in seq.items():
            self.assertEqual(rows_at(today)["920285"]["status"], status, today)

    def test_listing_day_flips_to_listed(self):
        self.assertEqual(rows_at("2026-10-12")["301660"]["status"], "allotted")
        self.assertEqual(rows_at("2026-10-13")["301660"]["status"], "listed")
        rec = rec_of("920285")
        rec["LISTING_DATE"] = "2026-10-27 00:00:00"
        cn.STATS.clear()
        self.assertEqual(cn.record_to_row(rec, "2026-10-26")["status"], "allotted")
        self.assertEqual(cn.record_to_row(rec, "2026-10-27")["status"], "listed")

    def test_dates_and_native_label_and_next_event(self):
        r = rows_at()["920285"]
        self.assertEqual(r["dates"]["open"], "2026-10-14")
        self.assertEqual(r["dates"]["close"], "2026-10-14")            # one-day online subscription
        self.assertEqual(r["dates"]["allot"], "2026-10-19")
        self.assertIsNone(r["dates"]["list"])
        self.assertIsNone(r["dates"]["approved"])                       # REVIEW_DATE is not mapped
        self.assertEqual(r["date_precision"], "day")
        self.assertEqual(r["next_event"], {"what": "open", "date": "2026-10-14"})
        self.assertTrue(r["status_native"].startswith("待申购"))
        self.assertTrue(rows_at("2026-10-14")["920285"]["status_native"].startswith("申购中"))
        self.assertTrue(rows_at()["301660"]["status_native"].startswith("已上市"))
        self.assertEqual(rows_at()["920196"]["next_event"], None)       # result out, listing day unknown

    def test_lottery_day_before_subscription_is_dropped(self):
        rec = rec_of("920285")
        rec["BALLOT_NUM_DATE"] = "2026-10-01 00:00:00"
        rec["RESULT_NOTICE_DATE"] = None
        row = cn.record_to_row(rec, "2026-10-13")
        self.assertIsNone(row["dates"]["allot"])
        self.assertEqual(row["status"], "approved")


class TestWindow(unittest.TestCase):
    def test_window_bounds(self):
        self.assertEqual(cn.window(TODAY), ("2026-06-15", "2026-12-12"))
        self.assertTrue(cn.in_window(("2026-06-15", None), TODAY))
        self.assertFalse(cn.in_window(("2026-06-14", None), TODAY))
        self.assertTrue(cn.in_window(("2026-06-01", "2026-06-15"), TODAY))     # listing day rescues it
        self.assertTrue(cn.in_window(("2026-12-12",), TODAY))
        self.assertFalse(cn.in_window(("2026-12-13",), TODAY))
        self.assertFalse(cn.in_window((None, None), TODAY))

    def test_page_two_rows_are_cut_at_120_days(self):
        rows = rows_at(TODAY, P2)
        self.assertEqual(sorted(rows), ["001248", "001399", "301583", "688797", "920072", "920126", "920238"])
        self.assertEqual(rows["920072"]["dates"]["open"], "2026-06-15")        # first day of the window
        self.assertEqual(rows["688797"]["dates"]["open"], "2026-06-12")        # kept by its listing day
        self.assertEqual(rows["920126"]["dates"]["list"], "2026-06-15")
        self.assertEqual(cn.STATS["out_of_window"], 5)
        self.assertEqual(cn.STATS["records"], 12)

    def test_far_future_subscription_is_outside(self):
        rec = rec_of("001381")
        rec["APPLY_DATE"] = "2027-01-05 00:00:00"
        cn.STATS.clear()
        self.assertEqual(cn.parse_records([rec], TODAY), [])
        self.assertEqual(cn.STATS["out_of_window"], 1)

    def test_needs_next_page(self):
        self.assertEqual(cn.oldest_apply_day(records(P1)), "2026-07-16")
        self.assertTrue(cn.needs_next_page(records(P1), TODAY))                # 07-16 is inside the window
        self.assertFalse(cn.needs_next_page(records(P1), "2027-01-15"))        # window starts 2026-09-17
        self.assertTrue(cn.needs_next_page([], TODAY))


class TestSector(unittest.TestCase):
    def test_csrc_class_maps_to_gics(self):
        rows = rows_at()
        want = {"301660": ("Information Technology", "Computers, communications & electronic equipment"),
                "001246": ("Materials", "Non-ferrous metal smelting & rolling"),
                "601091": ("Industrials", "General-purpose machinery"),
                "688801": ("Information Technology", "Software & IT services"),
                "603448": ("Consumer Discretionary", "Automobiles & parts"),
                "001248": ("Utilities", "Electricity & heat supply")}
        for code, (sector, industry) in want.items():
            self.assertEqual((rows[code]["sector"], rows[code]["industry"]), (sector, industry), code)

    def test_every_csrc_class_is_a_valid_sector(self):
        self.assertEqual(len(cn.CSRC_INDUSTRY), 90)
        for code, (zh, en, sector) in cn.CSRC_INDUSTRY.items():
            self.assertIn(sector, ic.SECTORS, code)
            self.assertTrue(zh and en)

    def test_name_lookup_and_unknown_class(self):
        self.assertEqual(cn.sector_industry({"INDUSTRY_NAME": "医药制造业"}), ("Health Care", "Pharmaceuticals"))
        self.assertEqual(cn.sector_industry({"INDUSTRY_CODE": 27}), ("Health Care", "Pharmaceuticals"))
        self.assertEqual(cn.sector_industry({"INDUSTRY_CODE": "C27"}), ("Other", None))
        self.assertEqual(cn.sector_industry({"INDUSTRY_NAME": "新型储能电池制造"}), ("Industrials", "新型储能电池制造"))
        self.assertEqual(cn.sector_industry({"INDUSTRY_NAME": "Pharmaceutical manufacturing"}),
                         ("Health Care", "Pharmaceutical manufacturing"))
        self.assertEqual(cn.sector_industry({}), ("Other", None))

    def test_keyword_fallback_on_main_business(self):
        rows = rows_at()
        self.assertEqual((rows["920196"]["sector"], rows["920196"]["industry"]), ("Consumer Staples", None))  # 乳制品
        self.assertEqual(rows["920157"]["sector"], "Information Technology")       # 光连接产品
        self.assertEqual(rows["920072"]["sector"], "Health Care")                  # 放疗定位装置
        self.assertEqual(rows["001381"]["sector"], "Materials")                    # 功能性新材料
        cases = {"汽车铝合金精密压铸件的研发、生产和销售": "Consumer Discretionary",
                 "微纳米高端复合材料制备设备及自动化生产线的研发": "Industrials",
                 "塑料及纸制食品容器的研发、生产和销售": "Materials",
                 "系统级芯片(SoC)的集成电路设计": "Information Technology",
                 "精密零部件的研发设计": "Other", "": "Other", None: "Other"}
        for text, sector in cases.items():
            self.assertEqual(cn.sector_from_text(text), sector, text)

    def test_only_the_first_clause_is_read(self):
        # "提供电子…" contains 供电 and the customer list names 医药: neither may decide the sector
        self.assertEqual(cn.sector_from_text("高性能热固性复合材料的研发、生产和销售,同时提供电子行业洁净室工程服务"),
                         "Materials")
        self.assertEqual(cn.sector_from_text("精密零部件的制造，产品广泛用于医药、汽车行业"), "Other")

    def test_keyword_rules_against_the_csrc_class(self):
        """Honest yardstick: on the fixture rows that DO carry a CSRC class, the keyword rules must agree
        with the table or abstain on most of them (they were tuned on this very sample)."""
        recs = [r for r in records(P1) + records(P2) if r.get("INDUSTRY_CODE")]
        agree = abstain = 0
        for r in recs:
            guess = cn.sector_from_text(r["MAIN_BUSINESS"])
            agree += guess == cn.CSRC_INDUSTRY[r["INDUSTRY_CODE"]][2]
            abstain += guess == "Other"
        self.assertGreaterEqual(len(recs), 10)
        self.assertGreaterEqual(agree + abstain, len(recs) - 2)
        self.assertGreaterEqual(agree, len(recs) // 2)


class TestNames(unittest.TestCase):
    def test_listing_day_prefix_is_not_in_the_name(self):
        self.assertEqual(rec_of("301660")["SECURITY_NAME"], "N粤芯-U")
        self.assertEqual(rows_at()["301660"]["name"], "粤芯半导体")

    def test_prefix_strip_without_an_abbreviation(self):
        self.assertEqual(cn._name({"SECURITY_NAME": "N粤芯-U", "SECURITY_NAME_ABBR": None}), "粤芯-U")
        self.assertEqual(cn._name({"SECURITY_NAME": "C长鑫"}), "长鑫")
        self.assertEqual(cn._name({"SECURITY_NAME": "NEW科技"}), "NEW科技")       # Latin after N: a real name
        self.assertEqual(cn._name({"SECURITY_NAME": " 宇特光电 "}), "宇特光电")


class TestMalformed(unittest.TestCase):
    def setUp(self):
        cn.STATS.clear()

    def test_bad_records_are_skipped_and_counted(self):
        good = rec_of("301718")
        no_code = dict(good, SECURITY_CODE="", SECUCODE="")
        no_dates = dict(rec_of("920285"), APPLY_DATE=None, LISTING_DATE="not a date")
        no_name = dict(rec_of("920296"), SECURITY_NAME="", SECURITY_NAME_ABBR=None)
        b_share = dict(rec_of("001246"), SECURITY_CODE="900901", SECUCODE="900901", MARKET=None,
                       MARKET_TYPE_NEW=None, TRADE_MARKET=None)
        rows = cn.parse_records([good, no_code, "junk", None, 42, no_dates, no_name, b_share], TODAY, FX)
        self.assertEqual([r["ticker"] for r in rows], ["301718"])
        self.assertEqual(cn.STATS["records"], 8)
        self.assertEqual(cn.STATS["skipped_bad_code"], 1)
        self.assertEqual(cn.STATS["skipped_not_a_record"], 3)
        self.assertEqual(cn.STATS["skipped_no_dates"], 1)
        self.assertEqual(cn.STATS["skipped_no_name"], 1)
        self.assertEqual(cn.STATS["skipped_unknown_exchange"], 1)
        self.assertEqual(cn.STATS["rows"], 1)

    def test_garbage_values_become_none_not_errors(self):
        rec = dict(rec_of("301718"), ISSUE_PRICE="-", ISSUE_NUM="n/a", TOTAL_ISSUE_NUM=None, TOTAL_RAISE_FUNDS="",
                   ONLINE_ISSUE_LWR="abc", ONLINE_ES_MULTIPLE=None, INITIAL_MULTIPLE=[], OFFLINE_VAS_MULTIPLE={},
                   EACHBALLOT_SHARES="五百", TOTAL_SHARES=float("nan"), UNDERWRITER_ORG=None,
                   PREDICT_RAISE_FUNDS="0", BALLOT_NUM_DATE="soon", INDUSTRY_CODE=None, INDUSTRY_NAME=None)
        row = cn.parse_records([rec], TODAY, FX)[0]
        for k in ("issue_price", "price_lo", "price_hi", "shares_offered", "deal_size_lc", "lot_size",
                  "lot_cost_lc", "mcap_usd", "demand"):
            self.assertIsNone(row[k], k)
        self.assertEqual(row["status"], "closed")                    # subscribed 10-09, no result day
        self.assertEqual(ic.validate_row(row), [])

    def test_numeric_strings_are_cleaned(self):
        rec = dict(rec_of("301718"), ISSUE_PRICE="26.88", ISSUE_NUM="3,645", TOTAL_RAISE_FUNDS="9.79776",
                   EACHBALLOT_SHARES=500.0, ONLINE_ISSUE_LWR="0.0162901214", TOTAL_SHARES="145,769,200")
        row = cn.parse_records([rec], TODAY, FX)[0]
        self.assertEqual(row["issue_price"], 26.88)
        self.assertEqual(row["shares_offered"], 36_450_000)
        self.assertIsInstance(row["shares_offered"], int)
        self.assertIsInstance(row["lot_size"], int)
        self.assertAlmostEqual(row["deal_size_lc"], 979_776_000.0, places=2)
        self.assertEqual(row["mcap_usd"], round(26.88 * 145_769_200 / FX, 0))
        self.assertAlmostEqual(row["demand"]["lottery_rate_pct"], 0.01629, places=5)

    def test_an_exception_inside_one_record_never_sinks_the_page(self):
        real = cn.sector_industry

        def flaky(rec):
            if rec.get("SECURITY_CODE") == "920285":
                raise RuntimeError("boom")
            return real(rec)

        cn.sector_industry = flaky
        try:
            rows = cn.parse_records(records(P1), TODAY, FX)
        finally:
            cn.sector_industry = real
        self.assertEqual(len(rows), 11)
        self.assertNotIn("920285", [r["ticker"] for r in rows])
        self.assertEqual(cn.STATS["malformed"], 1)
        self.assertIn("RuntimeError", cn.STATS["errors"][0])

    def test_duplicates_keep_the_first(self):
        recs = records(P1)
        rows = cn.parse_records(recs + [copy.deepcopy(recs[3])], TODAY, FX)
        self.assertEqual(len(rows), 12)
        self.assertEqual(len({r["id"] for r in rows}), 12)
        self.assertEqual(cn.STATS["duplicates"], 1)


class TestParsePage(unittest.TestCase):
    def test_live_envelope(self):
        recs, meta = cn.parse_page(P1)
        self.assertEqual(len(recs), 12)
        self.assertEqual(meta, {"ok": True, "pages": 113, "count": 5641, "code": 0, "message": "ok"})
        self.assertEqual(len(recs[0]), 151)                          # every live column kept in the fixture
        for col in ("SECURITY_CODE", "SECUCODE", "SECURITY_NAME_ABBR", "APPLY_DATE", "LISTING_DATE",
                    "BALLOT_NUM_DATE", "ISSUE_PRICE", "ISSUE_NUM", "TOTAL_RAISE_FUNDS", "PREDICT_RAISE_FUNDS",
                    "TOTAL_SHARES", "ONLINE_ISSUE_LWR", "ONLINE_ES_MULTIPLE", "INITIAL_MULTIPLE",
                    "OFFLINE_VAS_MULTIPLE", "EACHBALLOT_SHARES", "ONLINE_APPLY_LOWER", "INDUSTRY_CODE",
                    "INDUSTRY_NAME", "MAIN_BUSINESS", "UNDERWRITER_ORG", "MARKET", "TRADE_MARKET"):
            self.assertIn(col, recs[0], col)

    def test_past_the_last_page(self):
        recs, meta = cn.parse_page(EMPTY)
        self.assertEqual(recs, [])
        self.assertFalse(meta["ok"])
        self.assertEqual((meta["code"], meta["message"]), (9201, "返回数据为空"))

    def test_bytes_bom_object_and_junk(self):
        self.assertEqual(len(cn.parse_page(("﻿" + P2).encode("utf-8"))[0]), 12)
        self.assertEqual(len(cn.parse_page(json.loads(P2))[0]), 12)
        for junk in ("<html>blocked</html>", "", "[]", "null", b"\xff\xfe", 17, None, {"result": {"data": "x"}}):
            recs, meta = cn.parse_page(junk)
            self.assertEqual(recs, [], repr(junk))
            self.assertFalse(meta["ok"], repr(junk))

    def test_parse_ipoapply_is_page_plus_records(self):
        cn.STATS.clear()
        self.assertEqual(len(cn.parse_ipoapply(P1, TODAY, FX)), 12)
        self.assertEqual(cn.parse_ipoapply(EMPTY, TODAY), [])
        self.assertEqual(cn.parse_ipoapply("garbage", TODAY), [])


class TestFetch(unittest.TestCase):
    def test_two_pages_polite_headers_and_cache(self):
        http = FakeHttp()
        rows = cn.fetch(http, TODAY)
        self.assertEqual(len(rows), 19)
        self.assertEqual(http.n_requests, 2)
        self.assertEqual([c["url"] for c in http.calls], [URL1, URL2])
        for i, c in enumerate(http.calls, 1):
            self.assertNotIn("filter=", c["url"])
            self.assertIn("pageSize=50", c["url"])
            self.assertIn("sortColumns=APPLY_DATE&sortTypes=-1", c["url"])
            self.assertEqual(c["headers"]["Referer"], "https://data.eastmoney.com/xg/xg/default.html")
            self.assertEqual(c["cache"], ("eastmoney", f"ipoapply_p{i}", "json"))
            self.assertEqual(c["ttl_h"], cn.TTL_H)
        self.assertEqual(cn.STATS["pages_fetched"], 2)
        self.assertEqual(cn.STATS["records"], 24)
        self.assertEqual(cn.STATS["out_of_window"], 5)
        self.assertEqual(cn.STATS["feed_count"], 5641)
        self.assertNotIn("window_truncated", cn.STATS)                 # page 2 reaches past the window
        self.assertEqual(cn.STATS["by_status"], {"approved": 2, "closed": 1, "allotted": 2, "listed": 14})

    def test_source_block(self):
        self.assertEqual(set(cn.SOURCE), {"id", "name", "url", "kind", "markets"})
        self.assertEqual((cn.SOURCE["id"], cn.SOURCE["kind"], cn.SOURCE["markets"]), ("eastmoney", "tracker", ["China"]))
        self.assertEqual(cn.MAX_PAGES, 2)

    def test_fetch_fills_market_cap_at_the_run_rate(self):
        rows = {r["ticker"]: r for r in cn.fetch(FakeHttp(), TODAY)}
        fx = ic.fx_per_usd("CNY")
        self.assertEqual(rows["301660"]["mcap_usd"], round(12.01 * 2_878_237_397 / fx, 0))

    def test_page_two_is_skipped_when_page_one_already_leaves_the_window(self):
        http = FakeHttp()
        rows = cn.fetch(http, "2027-01-15")                            # window opens 2026-09-17
        self.assertEqual(http.n_requests, 1)
        self.assertEqual(cn.STATS["pages_fetched"], 1)
        self.assertEqual(sorted(r["ticker"] for r in rows),
                         ["001246", "001381", "301660", "301718", "601091", "920157", "920196", "920285",
                          "920296"])                                   # 601091: subscribed 09-08, LISTED 09-17

    def test_page_two_failure_keeps_page_one(self):
        for http in (FakeHttp(fail={URL2: 503}), FakeHttp(boom={URL2}), FakeHttp(body={URL2: EMPTY}),
                     FakeHttp(body={URL2: "<html>"})):
            rows = cn.fetch(http, TODAY)
            self.assertEqual(len(rows), 12)
            self.assertEqual(cn.STATS["pages_fetched"], 1)
            self.assertIn("page2_error", cn.STATS)

    def test_page_one_failure_fails_the_source(self):
        for http in (FakeHttp(fail={URL1: 403}), FakeHttp(boom={URL1}), FakeHttp(body={URL1: EMPTY}),
                     FakeHttp(body={URL1: "<html>captcha</html>"})):
            with self.assertRaises(ic.IpoFetchError):
                cn.fetch(http, TODAY)
            self.assertEqual(http.n_requests, 1)                       # no second request after a failure

    def test_renamed_columns_fail_instead_of_emptying_the_snapshot(self):
        renamed = json.loads(P1)
        for rec in renamed["result"]["data"]:
            rec["CODE"] = rec.pop("SECURITY_CODE")
            rec.pop("SECUCODE")
        with self.assertRaises(ic.IpoFetchError) as cm:
            cn.fetch(FakeHttp(body={URL1: json.dumps(renamed), URL2: EMPTY}), TODAY)
        self.assertIn("column names changed", str(cm.exception))

    def test_everything_out_of_window_is_an_empty_ok_run(self):
        http = FakeHttp(body={URL1: P2})                               # only spring/summer deals
        self.assertEqual(cn.fetch(http, "2027-06-01"), [])
        self.assertEqual(cn.STATS["out_of_window"], 12)

    def test_truncation_flag_when_two_pages_do_not_reach_the_window_start(self):
        self.assertEqual(len(cn.fetch(FakeHttp(body={URL2: P1}), TODAY)), 12)      # page 2 as young as page 1
        self.assertTrue(cn.STATS["window_truncated"])
        self.assertEqual(cn.STATS["duplicates"], 12)


class TestContract(unittest.TestCase):
    def setUp(self):
        self.rows = cn.fetch(FakeHttp(), TODAY)

    def test_every_row_validates(self):
        self.assertEqual(len(self.rows), 19)
        for r in self.rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])
            self.assertEqual(r["sources"], ["eastmoney"])
            self.assertIn(r["board"], ("main", "star", "chinext", "sme"))      # all inside the §5 board enum
            self.assertIn(r["exchange"], ("SSE", "SZSE", "BJSE"))
            self.assertEqual(r["urls"], {"official": None, "tracker": f"https://data.eastmoney.com/xg/xg/detail/{r['ticker']}.html"})
            self.assertIs(r["is_spac"], False)
            self.assertIs(r["is_reit"], False)
        json.dumps(self.rows, ensure_ascii=False, allow_nan=False)

    def test_no_tracker_price_or_return_is_stored(self):
        """Eastmoney's OPEN_PRICE / CLOSE_PRICE / LATELY_PRICE / LD_CLOSE_CHANGE never reach a ROW:
        post-listing prices are TradingView's job (build_ipo)."""
        by_code = {r["SECURITY_CODE"]: r for r in records(P1) + records(P2)}
        for r in self.rows:
            self.assertIsNone(r["listing"], r["id"])
            self.assertIsNone(r["gmp"])
            self.assertIsNone(r["sub"])
            self.assertIsNone(r["pre_price"])
            self.assertIsNone(r["range_pos"])
            self.assertIsNone(r["deal_size_usd"])
            self.assertIsNone(r["size_bucket"])
            src = by_code[r["ticker"]]
            tracker_px = {src.get(k) for k in ("OPEN_PRICE", "CLOSE_PRICE", "LATELY_PRICE", "AVERAGE_PRICE",
                                               "LD_AVERAGE_PRICE", "LIMIT_UP_PRICE")} - {None, src.get("ISSUE_PRICE")}
            for k in ("price_lo", "price_hi", "issue_price"):
                self.assertNotIn(r[k], tracker_px, (r["id"], k))
        blob = json.dumps(self.rows, ensure_ascii=False)
        for banned in ("fair_value", "upside", "consensus", "rating", "target"):
            self.assertNotIn(banned, blob)

    def test_listed_rows_have_a_listing_day_not_after_today(self):
        for r in self.rows:
            if r["status"] == "listed":
                self.assertLessEqual(r["dates"]["list"], TODAY)
            else:
                self.assertTrue(r["dates"]["list"] is None or r["dates"]["list"] > TODAY)


if __name__ == "__main__":
    unittest.main()
