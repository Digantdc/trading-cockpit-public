"""pipeline/ipo_src_tw.py on saved TWSE OpenAPI / TPEx ESB replies (tests/fixtures/ipo/tw_*.json,
fetched 2026-10-13 and trimmed). No network: fetch() is driven through a fake Http that serves the
fixtures by URL. Covers ROC date conversion, the applylistingLocal column shift, status mapping,
the 120/180-day windows, the ESB join, premium arithmetic, TWT88U confirmation, dedupe, malformed
rows, the fetch failure policy and the §5 contract (validate_row, no post-listing price written).
v1.1: the company-profile files (tw_profile_{L,O,R}.json — the real t187ap03 replies of 2026-10-13
cut to the rows the fixtures use and to the keys the parser reads) -> sector, industry label and
English short name; when a file is read and when it is not."""
import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic   # noqa: E402
import ipo_src_tw as tw   # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo"
TODAY = "2026-10-13"


def fixture(name: str) -> str:
    return (FIX / name).read_text("utf-8")


NEWLISTING = fixture("tw_newlisting.json")
APPLY = fixture("tw_applylistingLocal.json")
TWT88U = fixture("tw_TWT88U.json")
ESB = fixture("tw_esb.json")
PROFILE_L = fixture("tw_profile_L.json")
PROFILE_O = fixture("tw_profile_O.json")
PROFILE_R = fixture("tw_profile_R.json")
PROFILE_URLS = {tw.URL_PROFILE_ESB, tw.URL_PROFILE_TWSE, tw.URL_PROFILE_TPEX}
BY_URL = {tw.URL_NEWLISTING: NEWLISTING, tw.URL_APPLY: APPLY, tw.URL_TWT88U: TWT88U, tw.URL_ESB: ESB,
          tw.URL_PROFILE_TWSE: PROFILE_L, tw.URL_PROFILE_TPEX: PROFILE_O, tw.URL_PROFILE_ESB: PROFILE_R}


class FakeHttp:
    """Serves the fixtures by URL; `fail` = {url: status} forces an HTTP error reply."""

    def __init__(self, fail=None, body=None):
        self.fail = fail or {}
        self.body = body or {}
        self.n_requests = 0
        self.calls = []

    def get(self, url, headers=None, params=None, timeout=25, cache=None, ttl_h=None, encoding=None):
        self.n_requests += 1
        self.calls.append((url, cache))
        if url in self.fail:
            return ic.Resp(self.fail[url], b"error", url)
        text = self.body.get(url, BY_URL[url])
        return ic.Resp(200, text.encode("utf-8"), url)


def by_code(rows):
    return {r["ticker"]: r for r in rows}


class TestRocDates(unittest.TestCase):
    def test_roc_forms(self):
        self.assertEqual(tw.roc_date("1150525"), "2026-05-25")
        self.assertEqual(tw.roc_date("115/05/25"), "2026-05-25")
        self.assertEqual(tw.roc_date("115.5.25"), "2026-05-25")
        self.assertEqual(tw.roc_date("0890615"), "2000-06-15")      # pre-ROC-100 zero-padded year
        self.assertEqual(tw.roc_date(" 1151012 "), "2026-10-12")

    def test_non_roc_and_blanks(self):
        self.assertEqual(tw.roc_date("20260728"), "2026-07-28")     # ESB ApplyingDate is Gregorian
        self.assertEqual(tw.roc_date("2026-07-28"), "2026-07-28")
        self.assertIsNone(tw.roc_date(""))
        self.assertIsNone(tw.roc_date(None))
        self.assertIsNone(tw.roc_date("1151345"))                   # month 13
        self.assertIsNone(tw.roc_date("—"))

    def test_esb_asof(self):
        self.assertEqual(tw._esb_asof("1151012", "163005"), "2026-10-12T16:30:05+08:00")
        self.assertEqual(tw._esb_asof("1151012", ""), "2026-10-12T00:00:00+08:00")
        self.assertIsNone(tw._esb_asof("", "163005"))


class TestRealign(unittest.TestCase):
    def test_shifted_row_is_realigned(self):
        raw = json.loads(APPLY)[0]
        self.assertEqual(raw["Code"], "1")                          # the feed's running index
        r = tw.realign_apply_row(raw)
        self.assertEqual(r["Code"], "7909")
        self.assertEqual(r["Company"], "鈺祥")
        self.assertEqual(r["ApplicationDate"], "1151006")
        self.assertEqual(r["Chairman"], "莊士杰")
        self.assertEqual(r["AmountofCapital"], "705927")
        self.assertEqual(r["Underwriter"], "凱基")
        self.assertEqual(r["ListingDate"], "")                      # FSC column is dropped by the feed

    def test_realigned_trading_day_matches_newlisting(self):
        # 7855 和運租車 appears in both feeds: the shifted last slot is the first trading day
        shifted = next(r for r in json.loads(APPLY) if r["Company"] == "7855")
        nl = next(r for r in json.loads(NEWLISTING) if r["Code"] == "7855")
        r = tw.realign_apply_row(shifted)
        self.assertEqual(r["ApprovedListingDate"], nl["ApprovedListingDate"])
        self.assertEqual(r["ApprovedDate"], nl["ApprovedDate"])
        self.assertEqual(r["CommitteeDate"], nl["CommitteeDate"])

    def test_unshifted_row_untouched(self):
        rec = json.loads(NEWLISTING)[0]
        r = tw.realign_apply_row(rec)
        self.assertEqual(r["Code"], "7812")
        self.assertEqual(r["Company"], "稜研科技*-創")
        self.assertEqual(r["AmountofCapital"], "1511526")           # key whitespace normalised


class TestNewlisting(unittest.TestCase):
    def setUp(self):
        tw.STATS.clear()
        self.rows = tw.parse_newlisting(NEWLISTING, TODAY)
        self.m = by_code(self.rows)

    def test_window_and_mapping(self):
        self.assertEqual(sorted(self.m), ["2237", "6947", "7689", "7812", "7835", "7855"])
        r = self.m["7812"]
        self.assertEqual(r["id"], "tw:7812")
        self.assertEqual(r["status"], "listed")
        self.assertEqual(r["dates"]["filed"], "2026-05-25")
        self.assertEqual(r["dates"]["approved"], "2026-07-21")      # exchange board approval
        self.assertEqual(r["dates"]["list"], "2026-09-22")          # ApprovedListingDate = first trading day
        self.assertEqual((r["market"], r["cc"], r["exchange"], r["currency"]), ("Taiwan", "TW", "TWSE", "TWD"))
        self.assertEqual(r["board"], "growth")                      # 創新板 Innovation Board
        self.assertEqual(r["sector"], "Other")
        self.assertEqual((r["price_lo"], r["price_hi"], r["issue_price"]), (60.0, 60.0, 60.0))
        self.assertEqual((r["lot_size"], r["lot_cost_lc"]), (1000, 60000.0))
        self.assertEqual(r["lead_managers"], ["台新"])
        self.assertEqual(r["sources"], ["twse"])
        self.assertEqual(r["date_precision"], "day")
        self.assertIsNone(r["tv_symbol"])                           # left to build_ipo
        self.assertIsNone(r["listing"])                             # no post-listing price from this source
        self.assertEqual(self.m["7855"]["board"], "main")

    def test_transfers_and_old_rows_skipped(self):
        self.assertNotIn("5236", self.m)                            # 櫃轉市 transfer from TPEx, not an IPO
        self.assertNotIn("5907", self.m)                            # 2012 listing (FSC date populated)
        self.assertGreaterEqual(tw.STATS["skipped_transfer"], 2)    # 5236 + a 轉投控 conversion
        self.assertGreaterEqual(tw.STATS["skipped_old_listing"], 3)

    def test_future_trading_day_is_approved(self):
        rows = tw.parse_newlisting(NEWLISTING, "2026-09-01")
        r = by_code(rows)["7812"]
        self.assertEqual(r["status"], "approved")
        self.assertTrue(r["status_native"].startswith("預定上市"))
        self.assertEqual(r["next_event"], {"what": "list", "date": "2026-09-22"})


class TestApplylisting(unittest.TestCase):
    def setUp(self):
        tw.STATS.clear()
        self.m = by_code(tw.parse_applylisting(APPLY, TODAY))

    def test_status_mapping(self):
        self.assertEqual(self.m["7909"]["status"], "filed")                     # application only
        self.assertEqual(self.m["7909"]["status_native"], "申請上市")
        self.assertEqual(self.m["7909"]["dates"]["filed"], "2026-10-06")
        self.assertEqual(self.m["4537"]["status"], "filed")                     # committee reviewed, no approval
        self.assertEqual(self.m["4537"]["status_native"], "上市審議委員會已審議")
        self.assertEqual(self.m["7883"]["status"], "approved")                  # board approved + agreement
        self.assertEqual(self.m["7883"]["dates"]["approved"], "2026-09-15")
        self.assertEqual(self.m["7883"]["status_native"], "上市契約報請備查")
        self.assertIsNone(self.m["7883"]["dates"]["list"])
        self.assertIsNone(self.m["7883"]["issue_price"])                        # not yet priced
        self.assertEqual(self.m["7883"]["urls"]["official"], tw.URL_APPLY)

    def test_listed_and_skips(self):
        self.assertEqual(self.m["7855"]["status"], "listed")                    # realigned trading day
        self.assertEqual(self.m["7855"]["dates"]["list"], "2026-08-11")
        self.assertNotIn("8908", self.m)                                        # 櫃轉市 transfer
        self.assertNotIn("1729", self.m)                                        # year-2000 row
        self.assertNotIn("5236", self.m)
        self.assertGreaterEqual(len(self.m), 15)


class TestTwt88uAndEsb(unittest.TestCase):
    def test_parse_twt88u(self):
        tw.STATS.clear()
        t = tw.parse_twt88u(TWT88U)
        self.assertEqual(list(t), ["7689"])
        self.assertEqual(t["7689"]["list"], "2026-07-28")
        self.assertEqual(t["7689"]["issue_price"], 180.53)
        self.assertEqual(t["7689"]["over_allot_k"], 680.0)
        self.assertNotIn("TradingPrice", json.dumps(t))             # broker prints never kept

    def test_parse_esb(self):
        tw.STATS.clear()
        q = tw.parse_esb(ESB)
        self.assertEqual(q["7909"]["prev_avg"], 706.75)
        self.assertEqual(q["7909"]["avg"], 688.99)
        self.assertEqual(q["7909"]["asof"], "2026-10-12T16:30:05+08:00")
        self.assertEqual(q["7909"]["applying_status"], "a")
        self.assertEqual(q["7909"]["applying_date"], "2026-10-06")
        self.assertEqual(q["2249"]["applying_status"], "E")
        self.assertEqual(q["2249"]["applying_date"], "2026-07-28")
        self.assertEqual(q["1260"]["applying_status"], "")

    def test_premium_arithmetic(self):
        q = {"prev_avg": 110.0, "avg": 108.0, "asof": "2026-10-12T16:30:05+08:00"}
        p = tw.pre_price_from_esb(q, 100.0)
        self.assertEqual((p["value"], p["prem_pct"]), (110.0, 10.0))
        self.assertEqual(p["source"], "TPEx ESB")
        self.assertEqual(p["url"], tw.URL_ESB_PAGE)
        self.assertEqual(tw.pre_price_from_esb(q, 125.0)["prem_pct"], -12.0)
        self.assertIsNone(tw.pre_price_from_esb(q, None)["prem_pct"])          # price unknown -> no premium
        self.assertEqual(tw.pre_price_from_esb({"prev_avg": None, "avg": 108.0}, 100.0)["value"], 108.0)
        self.assertIsNone(tw.pre_price_from_esb({"prev_avg": None, "avg": None}, 100.0))
        self.assertIsNone(tw.pre_price_from_esb({}, 100.0))


class TestAssemble(unittest.TestCase):
    def setUp(self):
        tw.STATS.clear()
        self.listed = tw.parse_newlisting(NEWLISTING, TODAY)
        self.pipeline = tw.parse_applylisting(APPLY, TODAY)
        self.t88 = tw.parse_twt88u(TWT88U)
        self.esb = tw.parse_esb(ESB)
        self.rows = tw.assemble(self.listed, self.pipeline, self.t88, self.esb, TODAY)
        self.m = by_code(self.rows)

    def test_dedupe_and_counts(self):
        self.assertEqual(len(self.rows), len(self.m))               # one row per code
        self.assertEqual(tw.STATS["merged_duplicates"], 3)         # 6947, 7689, 7855 are in both feeds
        self.assertEqual(sum(1 for r in self.rows if r["status"] == "listed"), 6)
        self.assertEqual(tw.STATS["esb_only_rows"], 28)
        self.assertEqual(tw.STATS["esb_join_hits"], 13)             # TWSE pipeline names still on the ESB
        self.assertEqual(len(self.rows), 47)
        self.assertTrue(all(r["sources"] == ["twse"] for r in self.rows))

    def test_repeated_feed_rows_collapse(self):
        # a feed that repeats a record (or both feeds carrying it) still yields one row per code,
        # newlisting wins and the pipeline copy only fills gaps
        tw.STATS.clear()
        rows = tw.assemble(self.listed, self.pipeline + self.pipeline, None, None, TODAY)
        self.assertEqual(len(rows), len({r["ticker"] for r in rows}))
        self.assertEqual(len(rows), 19)
        self.assertEqual(tw.STATS["merged_duplicates"], 3 + len(self.pipeline))
        r = by_code(rows)["7855"]
        self.assertEqual((r["status"], r["urls"]["official"]), ("listed", tw.URL_NEWLISTING))
        self.assertEqual(r["lead_managers"], ["台新"])               # not doubled by the merge

    def test_esb_join(self):
        r = self.m["7909"]
        self.assertEqual(r["pre_price"]["value"], 706.75)
        self.assertIsNone(r["pre_price"]["prem_pct"])               # no underwriting price yet
        self.assertEqual(r["pre_price"]["asof"], "2026-10-12T16:30:05+08:00")
        self.assertEqual(r["pre_price"]["source"], "TPEx ESB")
        self.assertEqual(r["exchange"], "TWSE")
        self.assertEqual(r["board"], "main")                        # TWSE applicant keeps its target board
        self.assertIsNone(self.m["7812"]["pre_price"])              # listed names have left the ESB

    def test_premium_when_price_known(self):
        pipeline = tw.parse_applylisting(APPLY, TODAY)
        row = by_code(pipeline)["7883"]
        row["issue_price"] = row["price_lo"] = row["price_hi"] = 240.0   # as TWSE will publish before listing
        rows = tw.assemble([], pipeline, None, self.esb, TODAY)
        p = by_code(rows)["7883"]["pre_price"]
        self.assertEqual(p["value"], 264.94)
        self.assertEqual(p["prem_pct"], round((264.94 / 240.0 - 1) * 100, 2))   # +10.39

    def test_esb_only_rows(self):
        a, e, b = self.m["7427"], self.m["2249"], self.m["7762"]
        self.assertEqual((a["exchange"], a["board"], a["status"]), ("TPEX", "emerging", "filed"))
        self.assertEqual(a["dates"]["filed"], "2026-09-15")
        self.assertTrue(a["status_native"].startswith("興櫃 · 申請上櫃 (A)"))
        self.assertEqual(a["pre_price"]["value"], 66.56)
        self.assertEqual((e["status"], e["dates"]["approved"]), ("approved", "2026-07-28"))
        self.assertEqual((b["status"], b["date_precision"]), ("filed", "tbd"))
        self.assertIsNone(b["dates"]["filed"])                      # committee date is not an application date
        self.assertEqual(self.m["6959"]["exchange"], "TWSE")        # lowercase e = TWSE-bound
        self.assertNotIn("6798", self.m)                            # unknown code 'k' skipped
        self.assertNotIn("1260", self.m)                            # plain ESB name, no application
        self.assertEqual(tw.STATS["skipped_esb_unknown_status"], 4)

    def test_twt88u_fills_price_and_date(self):
        recs = json.loads(NEWLISTING)
        for rec in recs:
            if rec["Code"] == "7689":
                rec["UnderwritingPrice"], rec["ApprovedListingDate"] = "", "1150728"
        listed = tw.parse_newlisting(recs, TODAY)
        self.assertIsNone(by_code(listed)["7689"]["issue_price"])
        rows = tw.assemble(listed, [], self.t88, None, TODAY)
        r = by_code(rows)["7689"]
        self.assertEqual((r["issue_price"], r["lot_cost_lc"]), (180.53, 180530.0))
        self.assertEqual(r["dates"]["list"], "2026-07-28")
        self.assertEqual(r["status"], "listed")

    def test_contract(self):
        for r in self.rows:
            self.assertEqual(ic.validate_row(r), [], r["id"])
            self.assertRegex(r["id"], r"^tw:\d{4}[0-9A-Z]{0,2}$")
            self.assertEqual(r["sector"], "Other")
            self.assertIsNone(r["listing"])                         # post-listing prices only from TradingView
            self.assertIsNone(r["deal_size_usd"])                   # left to build_ipo
            for bad in ("fair_value", "upside", "consensus", "rating", "target"):
                self.assertNotIn(bad, r)


class TestProfiles(unittest.TestCase):
    def test_parse_profiles_three_files(self):
        tw.STATS.clear()
        L, O, R = (tw.parse_profiles(PROFILE_L, "L"), tw.parse_profiles(PROFILE_O, "O"),
                   tw.parse_profiles(PROFILE_R, "R"))
        self.assertEqual((len(L), len(O), len(R)), (20, 6, 44))
        self.assertEqual(L["2330"], {"en": "TSMC", "ind": "24", "name": "台積電", "file": "L"})
        self.assertEqual(L["7812"], {"en": "TMYTEK", "ind": "27", "name": "稜研科技*-創", "file": "L"})
        self.assertEqual(O["1240"], {"en": "MORNSUN", "ind": "33", "name": "茂生農經", "file": "O"})
        self.assertEqual(R["7729"], {"en": "SBI", "ind": "22", "name": "仲恩生醫", "file": "R"})
        self.assertFalse(set(L) & set(O) | set(L) & set(R) | set(O) & set(R))      # a code sits in one file
        with self.assertRaises(ValueError):
            tw.parse_profiles("[]", "X")

    def test_parse_profiles_malformed(self):
        tw.STATS.clear()
        recs = [{"公司代號": "2330", "公司簡稱": "台積電", "英文簡稱": "  TSMC\u3000", "產業別": "24"},
                {"公司代號": "", "公司簡稱": "x"}, "junk", {"公司代號": "12345678", "英文簡稱": "LONG"},
                {"公司代號": "7999", "公司簡稱": "無英文", "英文簡稱": "－", "產業別": "5"},
                {"公司代號": "7998", "公司簡稱": "空白", "英文簡稱": None, "產業別": ""}]
        got = tw.parse_profiles(recs, "L")
        self.assertEqual(sorted(got), ["2330", "7998", "7999"])
        self.assertEqual(got["2330"]["en"], "TSMC")
        self.assertEqual(got["7999"], {"en": None, "ind": "05", "name": "無英文", "file": "L"})    # "－" is no name
        self.assertEqual(got["7998"], {"en": None, "ind": None, "name": "空白", "file": "L"})
        self.assertEqual(tw.STATS["skipped_malformed"], 2)
        self.assertEqual(tw.parse_profiles("not json", "R"), {})
        self.assertEqual(tw.parse_profiles({"data": []}, "O"), {})

    def test_industry_code_table(self):
        self.assertEqual(tw.industry_of("24"), ("Semiconductor", "Information Technology"))
        self.assertEqual(tw.industry_of("22"), ("Biotechnology and Medical Care", "Health Care"))
        self.assertEqual(tw.industry_of("17"), ("Finance and Insurance", "Financials"))
        self.assertEqual(tw.industry_of("23"), ("Oil, Gas and Electricity", "Utilities"))
        self.assertEqual(tw.industry_of("32"), ("Cultural and Creative", "Communication Services"))
        self.assertEqual(tw.industry_of("2"), ("Food", "Consumer Staples"))          # un-padded code
        for unknown in ("20", "91", "80", "99", "", None, "ab"):
            self.assertEqual(tw.industry_of(unknown), (None, "Other"), repr(unknown))
        # every code maps onto the Cockpit's sector vocabulary, and every code seen in the live
        # files on 2026-10-13 is in the table (91 = depositary receipts, on purpose not)
        self.assertTrue(all(v[2] in ic.SECTORS and v[0] and v[1] for v in tw.TW_INDUSTRY.values()))
        live = ("01 02 03 04 05 06 08 09 10 11 12 14 15 16 17 18 20 21 22 23 24 25 26 27 28 29 30 31 32 33 "
                "35 36 37 38").split()
        self.assertEqual([c for c in live if c not in tw.TW_INDUSTRY], [])
        # no Taiwan code is an Energy code; 14 建材營造 was the only Real Estate one and is declined
        self.assertEqual({v[2] for v in tw.TW_INDUSTRY.values()} - {"Other"},
                         set(ic.GICS11) - {"Energy", "Real Estate"})

    def test_codes_of_several_sectors_keep_their_label_and_read_other(self):
        # verification pass 2026-10-13: one code, several GICS sectors -> "Other", never the modal guess
        want = {"07": "Chemical, Biotechnology and Medical Care", "08": "Glass and Ceramics", "11": "Rubber",
                "14": "Building Material and Construction", "18": "Trading and Consumers' Goods",
                "19": "General", "35": "Green Energy and Environmental Services",
                "36": "Digital and Cloud Services"}
        for code, label in want.items():
            self.assertEqual(tw.industry_of(code), (label, "Other"), code)
            self.assertEqual(tw.sector_for(code, "某某建設", "Some Co"), "Other", code)
        rows = [ic.new_row(id="tw:8454", name="富邦媒", ticker="8454", market="Taiwan", cc="TW", status="filed")]
        table = {"codes": {"8454": {"en": "momo.com", "ind": "36", "name": "富邦媒", "file": "L"}}}
        self.assertEqual(tw.apply_profiles(rows, table), 1)
        self.assertEqual((rows[0]["sector"], rows[0]["industry"], rows[0]["name_en"]),
                         ("Other", "Digital and Cloud Services", "momo.com"))   # the label is still shown

    def test_a_short_symbol_is_not_a_display_name(self):
        """Verification pass: 17 of the 47 rows of 2026-10-13 carried a 2-4 letter 英文簡稱 as their
        display name — "GS" for 登豐, "AMC", "SBI", "ASM", "HLC" read as other companies' tickers (TPEx's
        own field name for it is "Symbol"). Only a short name that reads as a name is written."""
        for sym in ("GS", "AMC", "SBI", "ASM", "HLC", "TLW", "LEX", "QBIC", "HYEC", "iemc", "H2U", "RAC", "GST", ""):
            self.assertFalse(ic.reads_as_name(sym), sym)
        for name in ("TAHO Pharma", "ASRockInd", "Nytex", "TMYTEK", "Hong-Wei", "YE SIANG", "DADA Broadband", "A B"):
            self.assertTrue(ic.reads_as_name(name), name)
        mk = lambda code, name, **kw: ic.new_row(id=f"tw:{code}", name=name, ticker=code, market="Taiwan",   # noqa: E731
                                                 cc="TW", status="filed", **kw)
        rows = [mk("7872", "登豐"), mk("6467", "泰合"), mk("3595", "山太士", name_en="AMC"),
                mk("7706", "宏碁創達", name_en="Kept Name")]
        table = {"codes": {"7872": {"en": "GS", "ind": "24", "name": "登豐", "file": "R"},
                           "6467": {"en": "TAHO Pharma", "ind": "22", "name": "泰合", "file": "R"},
                           "3595": {"en": "AMC", "ind": "26", "name": "山太士", "file": "R"},
                           "7706": {"en": "ASM", "ind": "20", "name": "宏碁創達", "file": "R"}}}
        tw.apply_profiles(rows, table)
        self.assertEqual([r["name_en"] for r in rows], [None, "TAHO Pharma", None, "Kept Name"])
        self.assertEqual([r["sector"] for r in rows],                # the sector and the label are untouched by it
                         ["Information Technology", "Health Care", "Information Technology", "Other"])
        self.assertTrue(all(ic.validate_row(r) == [] for r in rows))

    def test_network_operators_in_code_27_are_communication_services(self):
        # 27 通信網路 = network equipment (IT) and the operators; the company's own name settles it
        self.assertEqual(tw.sector_for("27", "大鵬科CLMX", "CLIMAX"), "Information Technology")
        self.assertEqual(tw.sector_for("27", "稜研科技*-創", "TMYTEK"), "Information Technology")
        self.assertEqual(tw.sector_for("27"), "Information Technology")
        self.assertEqual(tw.sector_for("27", "大大寬頻", "DADA Broadband"), "Communication Services")
        self.assertEqual(tw.sector_for("27", "中華電", "CHT"), "Information Technology")   # no hint in either name
        self.assertEqual(tw.sector_for("27", "某某電信", None), "Communication Services")
        self.assertEqual(tw.sector_for("27", None, "Formosa Telecom"), "Communication Services")
        # the name hint is only read for code 27
        self.assertEqual(tw.sector_for("24", "寬頻半導體", "Broadband Semi"), "Information Technology")
        self.assertEqual(tw.sector_for("22", "有線生醫", None), "Health Care")
        self.assertEqual(tw.sector_for(None, "大大寬頻", None), "Other")
        rows = [ic.new_row(id="tw:7901", name="大大寬頻", ticker="7901", market="Taiwan", cc="TW", status="filed")]
        table = {"codes": {"7901": {"en": "DADA Broadband", "ind": "27", "name": "大大寬頻", "file": "R"}}}
        tw.apply_profiles(rows, table)
        self.assertEqual((rows[0]["sector"], rows[0]["industry"]),
                         ("Communication Services", "Communications and Internet"))

    def test_apply_profiles_only_touches_known_codes(self):
        tw.STATS.clear()
        table = {"codes": tw.parse_profiles(PROFILE_R, "R")}
        rows = [ic.new_row(id="tw:7909", name="鈺祥", ticker="7909", market="Taiwan", cc="TW", status="filed"),
                ic.new_row(id="tw:9999", name="未知", ticker="9999", market="Taiwan", cc="TW", status="filed",
                           sector="Health Care", industry="kept", name_en="Kept Co"),
                ic.new_row(id="tw:7706", name="宏碁創達", ticker="7706", market="Taiwan", cc="TW", status="filed")]
        self.assertEqual(tw.apply_profiles(rows, table), 2)
        self.assertEqual((rows[0]["sector"], rows[0]["industry"], rows[0]["name_en"]),
                         ("Information Technology", "Semiconductor", "YE SIANG"))
        self.assertEqual((rows[1]["sector"], rows[1]["industry"], rows[1]["name_en"]),
                         ("Health Care", "kept", "Kept Co"))
        # "ASM" is a symbol, not a display name: left for build_ipo (TradingView: Acer Synergy Manpower Corp.)
        self.assertEqual((rows[2]["sector"], rows[2]["industry"], rows[2]["name_en"]), ("Other", None, None))
        self.assertEqual((tw.STATS["profile_hits"], tw.STATS["profile_misses"]), (2, 1))
        self.assertEqual(tw.apply_profiles(rows, None), 0)


class TestMalformed(unittest.TestCase):
    def test_bad_rows_skipped_and_counted(self):
        tw.STATS.clear()
        recs = json.loads(NEWLISTING)[:2] + [{"Code": "", "Company": "x"}, "junk", {"Code": "7812x9", "Company": "y"},
                                             {"Code": "7999", "Company": "壞日期", "ApprovedListingDate": "1159999",
                                              "ApplicationDate": "1151001", "UnderwritingPrice": "abc"}]
        rows = tw.parse_newlisting(recs, TODAY)
        self.assertEqual(sorted(r["ticker"] for r in rows), ["7812", "7855", "7999"])
        self.assertEqual(tw.STATS["skipped_malformed"], 2)
        bad = by_code(rows)["7999"]
        self.assertIsNone(bad["issue_price"])
        self.assertEqual(bad["status"], "filed")                    # unreadable trading day -> pipeline row
        self.assertEqual(tw.parse_newlisting("not json at all", TODAY), [])
        self.assertEqual(tw.parse_esb(b"\xef\xbb\xbf[]"), {})
        self.assertEqual(tw.parse_twt88u({"data": []}), {})


class TestFetch(unittest.TestCase):
    def setUp(self):                    # fetch() reads this source's previous snapshot: give it an empty dir
        self._dir = ic.IPO_DIR
        self.tmp = tempfile.mkdtemp(prefix="ipo_tw_")
        ic.set_data_dir(self.tmp)

    def tearDown(self):
        ic.set_data_dir(self._dir)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fetch_happy_path(self):
        http = FakeHttp()
        rows = tw.fetch(http, TODAY)
        self.assertEqual(http.n_requests, 6)                         # 4 feeds + 2 profile files (cold table)
        self.assertEqual(len(rows), 47)
        self.assertEqual({c[1] for c in http.calls if c[0] not in PROFILE_URLS},
                         {("twse", "newlisting", "json"), ("twse", "applylistingLocal", "json"),
                          ("twse", "TWT88U", "json"), ("twse", "tpex_esb_latest_statistics", "json")})
        # the profile files are big: read without a raw-archive copy, 興櫃 first, TPEx-listed not needed
        self.assertEqual([c for c in http.calls if c[0] in PROFILE_URLS],
                         [(tw.URL_PROFILE_ESB, None), (tw.URL_PROFILE_TWSE, None)])
        self.assertEqual(tw.STATS["rows"], 47)
        self.assertTrue(all(ic.validate_row(r) == [] for r in rows))

    def test_required_feed_failure_raises(self):
        with self.assertRaises(ic.IpoFetchError):
            tw.fetch(FakeHttp(fail={tw.URL_NEWLISTING: 503}), TODAY)
        with self.assertRaises(ic.IpoFetchError):
            tw.fetch(FakeHttp(body={tw.URL_APPLY: "<html>maintenance</html>"}), TODAY)

    def test_optional_feed_failure_tolerated(self):
        rows = tw.fetch(FakeHttp(fail={tw.URL_ESB: 500, tw.URL_TWT88U: 404, tw.URL_PROFILE_ESB: 503,
                                       tw.URL_PROFILE_TWSE: 503, tw.URL_PROFILE_TPEX: 404}), TODAY)
        self.assertEqual(len(rows), 19)                             # 6 listed + 13 TWSE pipeline, no ESB-only rows
        self.assertTrue(all(r["sector"] == "Other" and r["name_en"] is None for r in rows))   # no profile, no guess
        self.assertEqual(tw.STATS["profile_R_error"], "http 503")
        self.assertEqual(tw.STATS["profile_O_error"], "http 404")
        self.assertEqual(tw.STATS["profile_files_read"], [])
        self.assertTrue(all(r["pre_price"] is None for r in rows))
        self.assertEqual(tw.STATS["tpex_esb_latest_statistics_error"], "http 500")
        self.assertEqual(tw.STATS["TWT88U_error"], "http 404")
        self.assertEqual((tw.STATS["esb_kept_rows"], tw.STATS["esb_kept_quotes"]), (0, 0))   # no snapshot yet

    def test_tpex_down_keeps_the_esb_layer_of_the_last_fetch_for_three_days(self):
        full = tw.fetch(FakeHttp(), TODAY)                           # last night: every feed answered
        ic.write_snapshot("twse", full, "ok")
        emerging = {r["id"] for r in full if r["board"] == "emerging"}
        quoted = {r["id"]: r["pre_price"] for r in full if r["pre_price"] and r["board"] != "emerging"}
        self.assertEqual(len(emerging), 28)
        self.assertTrue(quoted)
        rows = tw.fetch(FakeHttp(fail={tw.URL_ESB: 503}), TODAY)     # tonight: TPEx's host is down
        self.assertEqual(len(rows), 47)                              # nothing vanished
        kept = [r for r in rows if r.get("_seen_at")]
        self.assertEqual({r["id"] for r in kept}, emerging)
        self.assertEqual((tw.STATS["esb_kept_rows"], tw.STATS["esb_kept_quotes"]), (28, len(quoted)))
        m = {r["id"]: r for r in rows}
        for rid, q in quoted.items():                                # same quote, its own (older) asof
            self.assertEqual((m[rid]["pre_price"]["value"], m[rid]["pre_price"]["asof"]), (q["value"], q["asof"]))
        self.assertTrue(all(ic.validate_row(r) == [] for r in rows))
        # the kept rows age from the fetch that last SAW them, however many nights TPEx stays down
        ic.write_snapshot("twse", rows, "ok")                        # tonight's snapshot (rows carry _seen_at)
        seen = kept[0]["_seen_at"]
        later = dt.datetime.fromisoformat(seen) + dt.timedelta(days=2.5)
        again = tw.keep_esb_layer([r for r in rows if not r.get("_seen_at")], ic._read_json(ic.snapshot_path("twse")),
                                  now=later)
        self.assertEqual({r["_seen_at"] for r in again if r.get("_seen_at")}, {seen})
        gone = tw.keep_esb_layer([dict(r, pre_price=None) for r in rows if not r.get("_seen_at")],
                                 ic._read_json(ic.snapshot_path("twse")), now=later + dt.timedelta(days=1))
        self.assertFalse([r for r in gone if r.get("_seen_at")])     # past 3 days: dropped
        self.assertFalse([r for r in gone if r["pre_price"]])        # and so are the kept quotes: their clock
        fresh = tw.keep_esb_layer([dict(r, pre_price=None) for r in rows if not r.get("_seen_at")],   # is kept_from,
                                  ic._read_json(ic.snapshot_path("twse")), now=later)               # not last night
        self.assertEqual({r["pre_price"]["kept_from"] for r in fresh if r["pre_price"] and not r.get("_seen_at")},
                         {seen})

    def test_offline_miss_never_resurrects_rows(self):
        full = tw.fetch(FakeHttp(), TODAY)
        ic.write_snapshot("twse", full, "ok")
        http = FakeHttp(fail={tw.URL_ESB: 404})
        http.offline = True                                          # a dev replay with no ESB copy on disk
        rows = tw.fetch(http, TODAY)
        self.assertEqual(len(rows), 19)
        self.assertFalse([r for r in rows if r.get("_seen_at")])

    def test_profiles_fill_sector_industry_and_english_name(self):
        rows = by_code(tw.fetch(FakeHttp(), TODAY))
        self.assertEqual(tw.STATS["profile_files_read"], ["R", "L"])
        self.assertEqual((tw.STATS["profile_hits"], tw.STATS["profile_misses"]), (47, 0))
        want = {   # code: (name_en, industry label, GICS-11) — read off the live files on 2026-10-13
            "7812": ("TMYTEK", "Communications and Internet", "Information Technology"),       # listed, _L
            "2237": (None, "Automobile", "Consumer Discretionary"),                            # "RAC" is a symbol
            "6947": ("Techzone", "Green Energy and Environmental Services", "Other"),          # a code of several sectors
            "7835": (None, "Digital and Cloud Services", "Other"),
            "7901": ("DADA Broadband", "Communications and Internet", "Communication Services"),  # a cable operator
            "7689": ("CLIMAX", "Communications and Internet", "Information Technology"),         # network equipment
            "7909": ("YE SIANG", "Semiconductor", "Information Technology"),                   # TWSE pipeline, _R
            "7729": (None, "Biotechnology and Medical Care", "Health Care"),                   # "SBI"
            "7883": ("FEASTOGETHER", "Tourism and Hospitality", "Consumer Discretionary"),
            "7867": (None, "Household", "Consumer Discretionary"),                             # "TLW"
            "7763": ("Johnson Fine", "Chemical", "Materials"),
            "8345": ("SUPER QIN", "Agricultural Technology", "Consumer Staples"),
            "2249": ("YOUNG SHINE", "Electric Machinery", "Industrials"),                      # 興櫃-only, _R
            "6898": ("ChainSea", "Information Service", "Information Technology"),
            "7806": ("Gin Hwa", "Food", "Consumer Staples"),
        }
        for code, (en, label, sector) in want.items():
            r = rows[code]
            self.assertEqual((r["name_en"], r["industry"], r["sector"]), (en, label, sector), code)
            self.assertRegex(r["name"], r"[\u4e00-\u9fff]")           # the native name stays the name
        # code 20 其他 says nothing: sector stays Other and no "Other" label is written
        for code in ("7855", "7706"):
            self.assertEqual((rows[code]["sector"], rows[code]["industry"]), ("Other", None), code)
            self.assertIsNone(rows[code]["name_en"])                 # "HLC", "ASM": symbols
        others = sorted(c for c, r in rows.items() if r["sector"] == "Other")
        # 41 of 47 before the profiles; 6947 (35) and 7835 (36) are declined codes — both are listed, so
        # build_ipo gives them TradingView's sector
        self.assertEqual(others, ["6947", "7706", "7835", "7855"])
        # 30 short names read as names; the 17 symbols are left for TradingView's company name in build_ipo
        named = {c: r["name_en"] for c, r in rows.items() if r["name_en"]}
        self.assertEqual(len(named), 30)
        self.assertTrue(all(ic.reads_as_name(v) for v in named.values()))
        self.assertTrue(all(ic.validate_row(r) == [] for r in rows.values()))
        self.assertTrue(all(r["sector"] in ic.SECTORS for r in rows.values()))

    def test_profile_table_is_saved_and_spares_the_next_run(self):
        tw.fetch(FakeHttp(), TODAY)
        table = ic._read_json(tw._profile_path())
        self.assertEqual(set(table["files"]), {"R", "L"})
        self.assertEqual(table["files"]["R"]["day"], TODAY)
        self.assertEqual(table["codes"]["7909"], {"en": "YE SIANG", "ind": "24", "name": "鈺祥", "file": "R"})
        self.assertEqual(table["codes"]["2330"]["en"], "TSMC")       # the whole file is kept, not only our rows
        # nothing about people or addresses is kept
        self.assertEqual({k for v in table["codes"].values() for k in v}, {"en", "ind", "name", "file"})
        again = FakeHttp()                                           # the same day: no profile request
        rows = tw.fetch(again, TODAY)
        self.assertEqual(again.n_requests, 4)
        self.assertEqual(tw.STATS["profile_files_read"], [])
        self.assertEqual(sum(1 for r in rows if r["sector"] != "Other"), 43)
        nxt = FakeHttp()                                             # three nights later, nothing new: still none
        tw.fetch(nxt, "2026-10-16")
        self.assertEqual(nxt.n_requests, 4)
        week = FakeHttp()                                            # past the 7-day TTL: the two files in use
        tw.fetch(week, "2026-10-21")
        self.assertEqual([c[0] for c in week.calls if c[0] in PROFILE_URLS],
                         [tw.URL_PROFILE_ESB, tw.URL_PROFILE_TWSE])
        self.assertEqual(ic._read_json(tw._profile_path())["files"]["L"]["day"], "2026-10-21")

    def test_unknown_code_is_looked_up_once_then_left_for_a_week(self):
        tw.fetch(FakeHttp(), TODAY)
        calls = []

        class H:
            offline = False

            def get(self, url, **kw):
                calls.append(url)
                return ic.Resp(200, BY_URL[url].encode("utf-8"), url)

        t = tw.refresh_profiles(H(), ["7909", "9999"], "2026-10-14")          # 9999: in no file
        self.assertEqual(calls, [tw.URL_PROFILE_ESB, tw.URL_PROFILE_TWSE, tw.URL_PROFILE_TPEX])
        self.assertEqual(t["misses"], {"9999": "2026-10-14"})
        self.assertEqual(t["codes"]["1240"]["en"], "MORNSUN")        # the TPEx file's full-width padding is gone
        del calls[:]
        tw.refresh_profiles(H(), ["7909", "9999"], "2026-10-14")              # same day: nothing
        tw.refresh_profiles(H(), ["7909", "9999"], "2026-10-17")              # a known miss: nothing
        self.assertEqual(calls, [])
        tw.refresh_profiles(H(), ["7909", "9999"], "2026-10-22")              # a week on: looked for again
        self.assertEqual(calls, [tw.URL_PROFILE_ESB, tw.URL_PROFILE_TWSE, tw.URL_PROFILE_TPEX])

    def test_offline_and_failures_never_touch_the_table(self):
        http = FakeHttp()
        http.offline = True
        rows = tw.fetch(http, TODAY)                                 # offline, no table: rows, no profile
        self.assertEqual(http.n_requests, 4)
        self.assertTrue(all(r["sector"] == "Other" for r in rows))
        self.assertFalse(tw._profile_path().exists())
        tw.fetch(FakeHttp(), TODAY)                                  # a good table ...
        before = tw._profile_path().read_text("utf-8")
        http = FakeHttp()
        http.offline = True                                          # ... serves an offline replay as well
        rows = tw.fetch(http, "2026-10-30")
        self.assertEqual(http.n_requests, 4)
        self.assertTrue(any(r["sector"] == "Information Technology" and r["name_en"] for r in rows))

        class Down:
            offline = False

            def get(self, url, **kw):
                raise ic.IpoFetchError("host left alone")

        t = tw.refresh_profiles(Down(), ["7909", "9999"], "2026-10-25")       # ... survives a dead host
        self.assertEqual(t["codes"]["7909"]["ind"], "24")
        self.assertEqual(tw._profile_path().read_text("utf-8"), before)
        self.assertNotIn("9999", t["misses"])                        # not looked up, so not a recorded miss
        bad = FakeHttp(body={tw.URL_PROFILE_ESB: "<html>maintenance</html>", tw.URL_PROFILE_TWSE: "[]"})
        tw.refresh_profiles(bad, ["7909"], "2026-10-25")
        self.assertEqual(tw._profile_path().read_text("utf-8"), before)
        self.assertEqual(tw.STATS["profile_R_error"], "not a JSON list")

    def test_kept_rows_from_an_older_snapshot_stay_valid(self):
        """A row saved before name_en existed (kept by the ESB layer on a TPEx outage) is not dropped."""
        full = tw.fetch(FakeHttp(), TODAY)
        for r in full:
            r.pop("name_en", None)                                   # last night's snapshot: v1 rows
        ic.write_snapshot("twse", full, "ok")
        rows = tw.fetch(FakeHttp(fail={tw.URL_ESB: 503}), TODAY)
        self.assertEqual(len(rows), 47)
        self.assertNotIn("skipped_invalid", tw.STATS)
        self.assertEqual(sum(1 for r in rows if r.get("name_en")), 30)   # and the table fills them tonight
        # a 2-4 letter symbol an older snapshot wrote as the name does not survive on a kept row
        for r in full:
            r["name_en"] = {"7872": "GS", "6467": "TAHO Pharma"}.get(r["ticker"])
        ic.write_snapshot("twse", full, "ok")
        again = {r["ticker"]: r for r in tw.fetch(FakeHttp(fail={tw.URL_ESB: 503}), TODAY)}
        self.assertEqual((again["7872"]["name_en"], again["6467"]["name_en"]), (None, "TAHO Pharma"))

    def test_source_descriptor(self):
        self.assertEqual(set(tw.SOURCE), {"id", "name", "url", "kind", "markets"})
        self.assertEqual(tw.SOURCE["id"], "twse")
        self.assertEqual(tw.SOURCE["kind"], "official")
        self.assertEqual(tw.SOURCE["markets"], ["Taiwan"])


if __name__ == "__main__":
    unittest.main()
