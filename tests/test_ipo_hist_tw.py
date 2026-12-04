"""pipeline/ipo_hist_tw.py on saved TWSE / TPEx replies (tests/fixtures/ipo_history/tw_*.json). No network.

Fixtures (real replies of 2026-10-16, rows selected, every column kept):
  tw_public_{2021,2024,2025}.json   公開申購公告 (lottery tranche, ROC dates): IPOs of both exchanges next to rows that
                                    are NOT IPOs (上市增資 cash calls, 中央登錄公債), a pulled 取消申購 tranche (立誠) and a
                                    December-2021 deal that lists in January 2022 (洋基工程)
  tw_auction_{2021,2024,2025}.json  競價拍賣公告 (auction tranche): the same deals + a convertible bond, two failed (Y)
                                    auctions (森崴能源 / 三商家購, re-run later), 第一上市 / 第一上櫃 foreign primary
                                    listings (-KY) and one Innovation-Board IPO (暉盛, 創新板)
  tw_newlisting_hist.json           TWSE OpenAPI /company/newlisting: first trading days, Notes; holds 凌陽創新's later
                                    櫃轉市 (TPEx -> TWSE move, 2026) and 聯嘉投控's 轉投控上市 (holding-company swap)
  tw_tpex_applicants_hist.json      TPEx OpenAPI applicant companies (ListingDate, OfferingPrice)
  tw_profile_L_hist.json / tw_profile_O_hist.json   company profiles (English short name, 產業別 code)
Years with no fixture (2020, 2022, 2023, 2026) are an empty table in the fake.
"""
import copy
import email.message
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic          # noqa: E402
import ipo_hist_common as hc     # noqa: E402
import ipo_hist_tw as m          # noqa: E402
import ipo_src_tw as tw          # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo_history"
EMPTY_TABLE = b'{"stat": "OK", "fields": [], "data": []}'
YEARS = (2021, 2024, 2025)


def _raw(name):
    return (FIX / name).read_bytes()


def _json(name):
    return json.loads(_raw(name))


PUBLIC = {y: _json(f"tw_public_{y}.json") for y in YEARS}
AUCTION = {y: _json(f"tw_auction_{y}.json") for y in YEARS}
NEWLISTING = _json("tw_newlisting_hist.json")
TPEX_APPLICANTS = _json("tw_tpex_applicants_hist.json")
PROFILES = {**tw.parse_profiles(_json("tw_profile_L_hist.json"), "L"), **tw.parse_profiles(_json("tw_profile_O_hist.json"), "O")}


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
    calls = []

    def urlopen(req, timeout=None, context=None):
        calls.append(req.full_url)
        for sub, body in routes:
            if sub in req.full_url:
                return FakeResp(body)
        raise urllib.error.HTTPError(req.full_url, 404, "nf", email.message.Message(), None)
    return ic.Http(min_gap_s=0, retries=0, urlopen=urlopen, sleep=lambda s: None), calls


def routes(skip=()):
    r = []
    for y in range(2020, 2027):
        r.append((f"publicForm?date={y}", _raw(f"tw_public_{y}.json") if y in YEARS else EMPTY_TABLE))
        r.append((f"auction?date={y}", _raw(f"tw_auction_{y}.json") if y in YEARS else EMPTY_TABLE))
    r += [("company/newlisting", _raw("tw_newlisting_hist.json")),
          ("tpex_esb_applicant_companies", _raw("tw_tpex_applicants_hist.json")),
          ("opendata/t187ap03_L", _raw("tw_profile_L_hist.json")),
          ("mopsfin_t187ap03_O", _raw("tw_profile_O_hist.json"))]
    return [x for x in r if not any(s in x[0] for s in skip)]


def tranches(years=YEARS):
    pub, au = [], []
    for y in years:
        pub += m.parse_public(PUBLIC[y])
        au += m.parse_auction(AUCTION[y])
    return pub, au


def feeds(newlisting=None):
    return m.parse_listing_feeds(NEWLISTING if newlisting is None else newlisting, TPEX_APPLICANTS)


def assemble(since="2021-01-01", until="2026-10-16", pub=None, au=None, listings=None, profiles=None, uni=None,
             stats=None):
    p, a = tranches()
    return m.assemble(p if pub is None else pub, a if au is None else au, feeds() if listings is None else listings,
                      PROFILES if profiles is None else profiles, since, until, uni={} if uni is None else uni,
                      stats=stats)


class TestParseTables(unittest.TestCase):
    def test_table_records_strip_field_names(self):
        recs = m.table_records(PUBLIC[2021])
        self.assertEqual(len(recs), 7)
        self.assertIn("取消公開抽籤", recs[0])                              # the feed's field is '取消公開抽籤 ' (trailing blank)
        self.assertEqual(recs[1]["證券代號"], "6691")
        self.assertEqual(m.table_records(b"not json"), [])
        self.assertEqual(m.table_records({"stat": "no data"}), [])
        self.assertEqual(m.table_records(_raw("tw_public_2021.json"))[1]["證券名稱"], "洋基工程")   # raw bytes too

    def test_public_keeps_initial_listings_only(self):
        codes = {r["code"] for r in m.parse_public(PUBLIC[2021])}
        self.assertEqual(codes, {"6691", "2945", "6806", "5236", "6712"})
        self.assertNotIn("6414", codes)                                  # 上市增資: a cash call, not an IPO
        self.assertNotIn("A101MA", codes)                                # 中央登錄公債: government bond
        self.assertEqual({r["code"] for r in m.parse_public(PUBLIC[2025])}, {"7717", "7749", "6597", "7715"})
        self.assertNotIn("6806", {r["code"] for r in m.parse_public(PUBLIC[2025])})   # its 2025 row is 上市增資

    def test_public_row_roc_date_price_amount(self):
        r = next(x for x in m.parse_public(PUBLIC[2021]) if x["code"] == "5236")
        self.assertEqual((r["exchange"], r["board"], r["kind"]), ("TPEX", "main", "初上櫃"))
        self.assertEqual(r["list_date"], "2021-07-29")                   # 110/07/29
        self.assertEqual((r["price"], r["amount"], r["lead"]), (160.0, 254_880_000.0, "福邦"))
        self.assertFalse(r["cancelled"])

    def test_public_cancelled_tranche_is_flagged_and_prices_fall_back(self):
        rows = [x for x in m.parse_public(PUBLIC[2025]) if x["code"] == "6597"]
        self.assertEqual(len(rows), 2)
        pulled = next(x for x in rows if x["cancelled"])
        live = next(x for x in rows if not x["cancelled"])
        self.assertEqual((pulled["price"], pulled["amount"]), (110.0, 74_690_000.0))   # 實際承銷價 '---': the 承銷價
        self.assertEqual((live["price"], live["list_date"]), (86.57, "2025-05-08"))

    def test_foreign_primary_listings_are_ipos(self):
        by = {r["code"]: r for r in m.parse_public(PUBLIC[2025])}
        self.assertEqual((by["7749"]["kind"], by["7749"]["exchange"]), ("第一上市公司初上市", "TWSE"))
        self.assertEqual((by["7717"]["kind"], by["7717"]["exchange"]), ("第一上櫃公司初上櫃", "TPEX"))
        au = {r["code"]: r for r in m.parse_auction(AUCTION[2024])}
        self.assertEqual((au["6962"]["kind"], au["6962"]["exchange"]), ("第一上市初上市", "TWSE"))

    def test_auction_rows_exchange_failed_auctions_and_bonds(self):
        rows = m.parse_auction(AUCTION[2021])
        self.assertEqual(len(rows), 7)                                   # 5 deals, 2 of them with a failed first auction
        self.assertNotIn("45662", {r["code"] for r in rows})
        self.assertEqual({r["code"]: r["exchange"] for r in rows},
                         {"2756": "TPEX", "6691": "TWSE", "2945": "TWSE", "6806": "TWSE", "5236": "TPEX"})
        failed = [r for r in rows if r["cancelled"]]
        self.assertEqual(sorted(r["code"] for r in failed), ["2945", "6806"])    # 流標 rows ('Y', amount 0)
        self.assertTrue(all(r["amount"] is None for r in failed))
        live = next(r for r in rows if r["code"] == "6691")
        self.assertEqual((live["amount"], live["price"], live["list_date"]), (1_284_774_490.0, 180.0, "2022-01-03"))

    def test_innovation_board_is_the_growth_board(self):
        r = next(x for x in m.parse_auction(AUCTION[2025]) if x["code"] == "7730")
        self.assertEqual((r["exchange"], r["board"]), ("TWSE", "growth"))
        self.assertEqual(r["price"], 72.0)                               # the 2025 header says 實際承銷價格(元)
        self.assertEqual({x["board"] for x in m.parse_auction(AUCTION[2025]) if x["code"] != "7730"}, {"main"})

    def test_listing_feeds_hold_both_exchanges(self):
        f = feeds()
        self.assertEqual(f["6691"], [{"list_date": "2022-01-03", "note": "", "exchange": "TWSE", "price": 180.0}])
        self.assertEqual({(x["exchange"], x["list_date"], x["note"]) for x in f["5236"]},
                         {("TWSE", "2026-07-16", "櫃轉市"), ("TPEX", "2021-07-29", "")})
        self.assertIn("轉投控", f["3717"][0]["note"])
        self.assertEqual(f["6597"][0]["price"], 86.57)                   # TPEx OfferingPrice


class TestAssemble(unittest.TestCase):
    def setUp(self):
        self.stats = {}
        self.rows = assemble(stats=self.stats)
        self.by = {r["ticker"]: r for r in self.rows}

    def test_contract_every_row_validates(self):
        self.assertEqual(len(self.rows), 12)
        self.assertEqual(len({r["id"] for r in self.rows}), 12)
        for r in self.rows:
            self.assertEqual(tuple(r), m.COLS)
            self.assertTrue(set(r) <= set(hc.COLS))                      # every key is a contract column
            self.assertEqual(problems(r), [], r["id"])
            self.assertEqual(r["id"], "tw:" + r["ticker"])
            self.assertEqual((r["market"], r["cc"], r["currency"]), ("Taiwan", "TW", "TWD"))
            self.assertFalse(r["is_spac"])
            self.assertFalse(r["is_reit"])
            for k in ("day1_ret", "day1_src", "last", "last_asof", "since_ret", "trading", "mcap_usd",
                      "deal_size_usd"):
                self.assertIsNone(r[k], k)                               # no official first-day price here
        days = [(r["list_date"], r["ticker"]) for r in self.rows]
        self.assertEqual(days, sorted(days))

    def test_one_row_fully_checked_yankey(self):
        r = self.by["6691"]
        self.assertEqual(r["id"], "tw:6691")
        self.assertEqual(r["tv_symbol"], "TWSE:6691")
        self.assertEqual((r["name"], r["name_en"]), ("洋基工程", "YANKEY"))
        self.assertEqual((r["exchange"], r["board"]), ("TWSE", "main"))
        self.assertEqual(r["list_date"], "2022-01-03")                   # a December 2021 deal listed in January
        self.assertEqual(r["issue_price"], 180.0)
        self.assertEqual(r["deal_size_lc"], 1_284_774_490.0 + 262_440_000.0)   # auction + lottery tranche
        self.assertEqual(r["lead_managers"], ["富邦"])
        self.assertEqual((r["sector"], r["industry"]), ("Information Technology", "Other Electronic"))

    def test_exchange_and_tv_symbol_spelling(self):
        for code in ("6691", "2945", "6806", "6962", "7749", "7730"):
            self.assertEqual((self.by[code]["exchange"], self.by[code]["tv_symbol"]), ("TWSE", "TWSE:" + code), code)
        for code in ("5236", "6712", "2756", "7715", "6597", "7717"):
            self.assertEqual((self.by[code]["exchange"], self.by[code]["tv_symbol"]), ("TPEX", "TPEX:" + code), code)

    def test_board_main_and_growth(self):
        self.assertEqual(self.by["7730"]["board"], "growth")             # 創新板, TWSE
        self.assertEqual(self.by["7730"]["exchange"], "TWSE")
        self.assertEqual({r["board"] for r in self.rows if r["ticker"] != "7730"}, {"main"})

    def test_issue_price_is_the_lottery_price_not_the_auction_average(self):
        self.assertEqual(self.by["5236"]["issue_price"], 160.0)          # auction weighted average was 201.5
        self.assertEqual(self.by["6597"]["issue_price"], 86.57)
        self.assertEqual(self.by["2756"]["issue_price"], 78.8)           # auction-only deal: the 承銷價格

    def test_deal_size_adds_both_tranches(self):
        self.assertEqual(self.by["5236"]["deal_size_lc"], 254_880_000.0 + 734_253_620.0)
        self.assertEqual(self.by["6962"]["deal_size_lc"], 325_130_000.0 + 1_693_216_530.0)
        self.assertEqual(self.by["6712"]["deal_size_lc"], 152_490_000.0)        # lottery only
        self.assertEqual(self.by["2756"]["deal_size_lc"], 125_257_260.0)        # auction only
        self.assertEqual(self.by["7730"]["deal_size_lc"], 187_556_850.0)

    def test_pulled_tranches_never_count(self):
        self.assertEqual(self.stats["cancelled_tranches"], 4)            # 2 failed auctions + 立誠's pulled lottery + auction
        r = self.by["6597"]
        self.assertEqual(r["list_date"], "2025-05-08")                   # not the pulled April date
        self.assertEqual(r["deal_size_lc"], 58_781_030.0 + 217_821_590.0)
        self.assertEqual(self.by["6806"]["list_date"], "2021-11-15")     # not the failed auction's 2021-10-27
        self.assertEqual(self.by["6806"]["deal_size_lc"], 465_102_000.0 + 1_240_212_820.0)

    def test_a_second_live_tranche_is_ignored(self):
        pub, au = tranches()
        extra = dict(next(x for x in pub if x["code"] == "6712"))
        stats = {}
        rows = {r["ticker"]: r for r in assemble(pub=pub + [extra], au=au, stats=stats)}
        self.assertEqual(stats["second_tranche_ignored"], 1)
        self.assertEqual(rows["6712"]["deal_size_lc"], 152_490_000.0)    # not doubled

    def test_cash_calls_bonds_and_converts_are_not_rows(self):
        for code in ("6414", "A101MA", "45662"):
            self.assertNotIn(code, self.by)
        self.assertEqual(sum(1 for r in self.rows if r["ticker"] == "6806"), 1)   # its 2025 上市增資 adds no row

    def test_transfers_the_real_feed_keeps_the_tpex_ipo_of_a_company_that_moved_later(self):
        r = self.by["5236"]                                              # 初上櫃 2021-07, 櫃轉市 in 2026
        self.assertEqual((r["exchange"], r["list_date"]), ("TPEX", "2021-07-29"))
        self.assertNotIn("transfer_dropped", self.stats)
        self.assertNotIn("3717", self.by)                                # 轉投控上市: no offering, in no table

    def test_transfer_note_on_the_listing_day_drops_the_row(self):
        nl = copy.deepcopy(NEWLISTING)
        row = next(x for x in nl if x["Code"] == "5236")
        row["ApprovedListingDate"] = "1100729"                           # the 櫃轉市 row dated the IPO's own day
        stats = {}
        rows = {r["ticker"]: r for r in assemble(listings=feeds(nl), stats=stats)}
        self.assertNotIn("5236", rows)
        self.assertEqual(stats["transfer_dropped"], 1)
        self.assertEqual(len(rows), 11)                                  # nothing else disappears

    def test_each_transfer_wording_is_a_transfer(self):
        for note in ("櫃轉市", "轉投控上市", "轉金控", "於當日下市，轉投控上市", "換股"):
            nl = copy.deepcopy(NEWLISTING)
            row = next(x for x in nl if x["Code"] == "2945")
            row["Note"] = note
            stats = {}
            rows = {r["ticker"] for r in assemble(listings=feeds(nl), stats=stats)}
            self.assertNotIn("2945", rows, note)
            self.assertEqual(stats["transfer_dropped"], 1, note)

    def test_ordinary_listing_notes_do_not_drop(self):
        self.assertIn("7749", self.by)                                   # Note '科技事業'
        self.assertIn("7730", self.by)                                   # Note '創新板'
        self.assertNotIn("transfer_dropped", self.stats)

    def test_listing_day_comes_from_the_exchange_feed_when_it_is_the_same_deal(self):
        pub, au = tranches()
        shifted = [dict(x, list_date="2024-11-29") if x["code"] == "6962" else x for x in pub]
        shifted_au = [dict(x, list_date="2024-11-29") if x["code"] == "6962" else x for x in au]
        rows = {r["ticker"]: r for r in assemble(pub=shifted, au=shifted_au)}
        self.assertEqual(rows["6962"]["list_date"], "2024-11-26")        # the newlisting row, 3 days off
        far = [dict(x, list_date="2024-12-20") if x["code"] == "6962" else x for x in pub]
        far_au = [dict(x, list_date="2024-12-20") if x["code"] == "6962" else x for x in au]
        rows = {r["ticker"]: r for r in assemble(pub=far, au=far_au)}
        self.assertEqual(rows["6962"]["list_date"], "2024-12-20")        # 24 days off: another event, ignored

    def test_a_deal_with_no_listing_day_anywhere_is_skipped(self):
        pub, au = tranches()
        stats = {}
        rows = assemble(pub=[dict(x, list_date=None) for x in pub if x["code"] == "6712"], au=[], listings={}, stats=stats)
        self.assertEqual(rows, [])
        self.assertEqual(stats["no_list_date"], 1)

    def test_date_window_filter(self):
        stats = {}
        rows = assemble(since="2022-01-01", until="2025-06-30", stats=stats)
        self.assertEqual([r["ticker"] for r in rows], ["6691", "2756", "6962", "7715", "6597", "7749"])
        self.assertTrue(all("2022-01-01" <= r["list_date"] <= "2025-06-30" for r in rows))
        self.assertEqual(stats["out_of_range"], 6)
        rows = assemble(since="2025-05-08", until="2025-05-08")          # both bounds inclusive
        self.assertEqual([r["ticker"] for r in rows], ["6597"])

    def test_sector_from_the_industry_code_else_the_universe(self):
        self.assertEqual(self.by["6806"]["sector"], "Other")             # no profile in the fixtures
        self.assertIsNone(self.by["6806"]["name_en"])
        uni = {"6806": {"name": "Sinoc Energy", "sector": "Utilities", "industry": "Energy Services"}}
        rows = {r["ticker"]: r for r in assemble(uni=uni)}
        self.assertEqual((rows["6806"]["sector"], rows["6806"]["name_en"], rows["6806"]["industry"]),
                         ("Utilities", "Sinoc Energy", "Energy Services"))
        self.assertEqual(rows["6691"]["sector"], "Information Technology")   # the profile still wins where it exists
        for r in self.rows:
            self.assertIn(r["sector"], ic.SECTORS)

    def test_unknown_column_rejected(self):
        with self.assertRaises(TypeError):
            m.new_hist_row(fair_value=1)


class TestFetch(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(m, "_UNIVERSE", {}),                  # not data/universe.csv
                  mock.patch.object(tw, "load_profile_table", lambda: {"files": {}, "codes": {}})):
            p.start()
            self.addCleanup(p.stop)

    def go(self, since="2021-01-01", until="2026-10-16", budget=40, rts=None):
        http, calls = fake_http(routes() if rts is None else rts)
        rows = m.fetch(since, until, budget=budget, http=http)
        return rows, http, calls

    def test_full_walk(self):
        rows, http, calls = self.go()
        self.assertEqual(len(rows), 12)
        for r in rows:
            self.assertEqual(problems(r), [], r["id"])
        self.assertEqual(len(calls), 18)                                 # 7 years x 2 tables + 2 feeds + 2 profile files
        self.assertEqual(m.LAST_RUN["years"], list(range(2020, 2027)))   # from since.year - 1
        self.assertEqual([c.split("date=")[1].split("&")[0] for c in calls[:14:2]], [str(y) for y in range(2020, 2027)])
        self.assertIn("publicForm?date=2020", calls[0])
        self.assertIn("auction?date=2020", calls[1])
        self.assertIn("company/newlisting", calls[14])
        self.assertIn("tpex_esb_applicant_companies", calls[15])
        self.assertTrue(m.LAST_RUN["complete"])
        self.assertEqual(m.LAST_RUN["profile_files_read"], ["L", "O"])
        self.assertEqual((m.LAST_RUN["rows"], m.LAST_RUN["requests"]), (12, 18))
        by = {r["ticker"]: r for r in rows}
        self.assertEqual(by["6691"]["name_en"], "YANKEY")
        self.assertEqual(by["7717"]["name_en"], "Lightel-KY")            # from the TPEx profile file

    def test_years_run_from_the_year_before_since(self):
        rows, http, calls = self.go(since="2024-06-01", until="2025-12-31")
        tables = [c for c in calls if "announcement" in c]
        self.assertEqual(len(tables), 6)                                 # 2023, 2024, 2025 x (public, auction)
        self.assertEqual({c.split("date=")[1].split("&")[0] for c in tables}, {"2023", "2024", "2025"})
        self.assertEqual([r["ticker"] for r in rows], ["6962", "7715", "6597", "7749", "7730", "7717"])

    def test_budget_is_honoured(self):
        rows, http, calls = self.go(budget=10)
        self.assertEqual(len(calls), 10)
        self.assertEqual(http.n_requests, 10)
        self.assertFalse([c for c in calls if "company/newlisting" in c])        # the feeds were refused, not sent
        self.assertTrue(any("budget" in n for n in m.LAST_RUN["notes"]))
        self.assertEqual(m.LAST_RUN["years"], [2020, 2021, 2022, 2023, 2024])
        self.assertEqual(sorted(r["ticker"] for r in rows),                # 裕山's auction (2024-12) lists 2025-01
                         ["2756", "2945", "5236", "6691", "6712", "6806", "6962", "7715"])
        for r in rows:
            self.assertEqual(problems(r), [], r["id"])

    def test_budget_counts_from_requests_already_made(self):
        http, calls = fake_http(routes())
        http.get("https://openapi.twse.com.tw/v1/company/newlisting")    # one request before fetch() starts
        m.fetch("2021-01-01", "2026-10-16", budget=3, http=http)
        self.assertEqual(http.n_requests, 4)

    def test_profile_files_are_read_only_for_codes_the_saved_table_lacks(self):
        sinoc = {"en": "Sinoc", "ind": "20", "name": "森崴能源", "file": "O"}     # synthetic: in no recorded file
        table = {"files": {}, "codes": {c: p for c, p in PROFILES.items() if p["file"] == "O"} | {"6806": sinoc}}
        with mock.patch.object(tw, "load_profile_table", lambda: table):
            rows, http, calls = self.go()
        self.assertEqual(m.LAST_RUN["profile_files_read"], ["L"])        # L finds the rest: O is not read
        self.assertEqual(len(calls), 17)
        table = {"files": {}, "codes": dict(PROFILES, **{"6806": sinoc})}
        with mock.patch.object(tw, "load_profile_table", lambda: table):
            rows, http, calls = self.go()
        self.assertEqual(m.LAST_RUN["profile_files_read"], [])
        self.assertEqual(len(calls), 16)
        self.assertEqual({r["ticker"]: r["name_en"] for r in rows}["6691"], "YANKEY")

    def test_a_missing_year_table_marks_the_run_incomplete_but_the_other_tranche_still_counts(self):
        rows, http, calls = self.go(rts=routes(skip=("publicForm?date=2024",)))
        self.assertFalse(m.LAST_RUN["complete"])
        self.assertTrue(any("public 2024" in n for n in m.LAST_RUN["notes"]))
        r = next(x for x in rows if x["ticker"] == "6962")
        self.assertEqual(r["issue_price"], 39.65)                        # from the auction table alone
        self.assertEqual(r["deal_size_lc"], 1_693_216_530.0)
        self.assertEqual(len(rows), 12)

    def test_listing_feeds_are_confirmation_only(self):
        rows, http, calls = self.go(rts=routes(skip=("tpex_esb_applicant_companies",)))
        self.assertEqual(len(rows), 12)
        self.assertTrue(any("tpex_applicants" in n for n in m.LAST_RUN["notes"]))
        self.assertTrue(m.LAST_RUN["complete"])

    def test_no_announcement_table_raises(self):
        with self.assertRaises(ic.IpoFetchError):
            self.go(rts=[("company/newlisting", _raw("tw_newlisting_hist.json"))])


if __name__ == "__main__":
    unittest.main()
