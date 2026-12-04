"""pipeline/ipo_src_kr.py — Korea IPO source (38.co.kr EUC-KR tracker + KRX KIND cross-check).

Fixtures under tests/fixtures/ipo/kr_*.html are REAL responses saved on 2026-10-13 and trimmed to
the data tables (EUC-KR bytes kept so the decode path is exercised). No network: fetch() runs
against a stub Http that serves those bytes.

Cases: EUC-KR decode · 청약일 range parsing ("2026.10.14~10.15", year roll) · ratio parsing
("983.98:1", "408:1") · each of the five tables on its fixture · name normalisation used for the
joins (parentheticals, SPAC spellings, truncated sidebar names) · the three-table join + KIND
precedence · status from dates · pre-listing premium · malformed rows skipped and counted ·
nothing from the tracker lands in a post-listing price field · failure handling · the TLS sibling ·
the 3-network-pages-per-run cap on 38.co.kr (raw-copy reuse across days, OTC deferral).

fetch() looks in the raw cache for reusable page copies, so every test here runs against a temp
data dir (setUpModule / _RawDir) — never the real data/ipo.

v1.1 (CompanyPages, SectorMap, DetailPage): the KRX code from the nw chart link, the sidebar's link
to each filing's page, the 기업개요 table of the two company-page layouts (kr_38_fund_*.html,
kr_38_ipo_3558.html — real pages cut to that table), 업종 -> GICS-11, and the once-ever registry with
its 8-pages-per-run cap. The older classes run with the company pages switched off
(kr.MAX_DETAIL_PAGES = 0 in setUpModule) so they keep pinning the list-page behaviour.
"""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_src_kr as kr  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ipo"
TODAY = "2026-10-13"


_REAL_IPO_DIR = ic.IPO_DIR
_TMP = None


_REAL_MAX_DETAIL = kr.MAX_DETAIL_PAGES


def setUpModule():
    global _TMP
    _TMP = tempfile.TemporaryDirectory()
    ic.set_data_dir(Path(_TMP.name) / "base")
    kr.MAX_DETAIL_PAGES = 0             # list pages only, unless a test class turns the company pages on


def tearDownModule():
    ic.set_data_dir(_REAL_IPO_DIR)
    kr.MAX_DETAIL_PAGES = _REAL_MAX_DETAIL
    _TMP.cleanup()


class _RawDir(unittest.TestCase):
    """Each test gets its own empty data dir (so an empty raw cache = a cold night)."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self._prev = ic.IPO_DIR
        ic.set_data_dir(self._td.name)

    def tearDown(self):
        ic.set_data_dir(self._prev)
        self._td.cleanup()


def _bytes(name):
    return (FIX / name).read_bytes()


def _seed_raw(key, fixture, age_h, dated=True):
    """Put a fixture into the raw cache as the copy an earlier run saved `age_h` hours ago."""
    ts = dt.datetime.now().astimezone() - dt.timedelta(hours=age_h)
    d = ic.RAW_DIR / "kr38" / ts.strftime("%Y%m%d")
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{key}.html").write_bytes(_bytes(fixture))
    if dated:
        (d / f"{key}.html.meta.json").write_text(
            json.dumps({"fetched_at": ts.isoformat(timespec="seconds"), "status": 200, "url": "u"}), "utf-8")
    return ts.isoformat(timespec="seconds")


def _text(name, enc="euc-kr"):
    return _bytes(name).decode(enc)


class FakeHttp:
    """Serves the fixtures; records calls. `fail` = set of page keys that return HTTP 500."""

    def __init__(self, fail=(), offline=False):
        self.calls = []
        self.fail = set(fail)
        self.offline = offline
        self.n_requests = 0
        self.log = []

    DETAIL = {"https://www.38.co.kr/html/fund/?o=v&no=2299": "kr_38_fund_2299.html",
              "https://www.38.co.kr/html/fund/?o=v&no=2340": "kr_38_fund_2340.html",
              "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=1&no=3558": "kr_38_ipo_3558.html"}

    def gets(self):
        """The LIST pages asked for (company pages are in details())."""
        return [c["url"].split("?o=")[-1].split("/")[-1] for c in self.calls
                if c["m"] == "GET" and not kr.detail_kind(c["url"])]

    def details(self):
        return [c["url"] for c in self.calls if c["m"] == "GET" and kr.detail_kind(c["url"])]

    def _resp(self, key, url, encoding, fname, ctype):
        self.n_requests += 1
        if key in self.fail:
            return ic.Resp(500, b"boom", url, {"Content-Type": "text/html"}, encoding=encoding)
        return ic.Resp(200, _bytes(fname), url, {"Content-Type": ctype}, encoding=encoding)

    def get(self, url, headers=None, params=None, timeout=25, cache=None, ttl_h=None, encoding=None):
        self.calls.append({"m": "GET", "url": url, "encoding": encoding, "ttl_h": ttl_h, "cache": cache})
        if kr.detail_kind(url):         # a company page: three real ones on file, the rest 404
            self.n_requests += 1
            if "detail" in self.fail or url not in self.DETAIL:
                return ic.Resp(404, b"gone", url, {"Content-Type": "text/html"}, encoding=encoding)
            return ic.Resp(200, _bytes(self.DETAIL[url]), url, {"Content-Type": "text/html; charset=euc_kr"},
                           encoding=encoding)
        if "o=k" in url:
            return self._resp("k", url, encoding, "kr_38_k.html", "text/html; charset=euc_kr")
        if "o=r1" in url:
            return self._resp("r1", url, encoding, "kr_38_r1.html", "text/html; charset=euc_kr")
        if "o=nw" in url:
            return self._resp("nw", url, encoding, "kr_38_nw.html", "text/html; charset=euc_kr")
        if "price.php" in url:
            return self._resp("otc", url, encoding, "kr_38_price.html", "text/html; charset=euc_kr")
        raise AssertionError(f"unexpected GET {url}")

    def post_form(self, url, fields, headers=None, timeout=25, cache=None, ttl_h=None, encoding=None):
        self.calls.append({"m": "POST", "url": url, "fields": fields, "cache": cache})
        return self._resp("kind", url, None, "kr_kind.html", "text/html; charset=UTF-8")


def _by_name(rows, needle):
    return next(r for r in rows if needle in r["name"])


class EucKrDecode(unittest.TestCase):
    def test_resp_with_encoding_euc_kr_decodes_hangul(self):
        raw = _bytes("kr_38_k.html")
        resp = ic.Resp(200, raw, kr.URL_K, {"Content-Type": "text/html"}, encoding="euc-kr")
        self.assertIn("종목명", resp.text)
        self.assertIn("디티에스(구.동양티에스)", resp.text)
        # the same bytes read as UTF-8 are garbage — the encoding argument is load-bearing
        self.assertNotIn("종목명", raw.decode("utf-8", "replace"))

    def test_fixtures_are_small_and_real(self):
        for f in ("kr_38_k.html", "kr_38_r1.html", "kr_38_nw.html", "kr_38_price.html", "kr_kind.html"):
            self.assertLessEqual(len(_bytes(f)), 60 * 1024, f)


class FieldParsers(unittest.TestCase):
    def test_date_range_38_style(self):
        self.assertEqual(kr._date_range("2026.10.14~10.15"), ("2026-10-14", "2026-10-15"))
        self.assertEqual(kr._date_range("2026.10.02~10.06"), ("2026-10-02", "2026-10-06"))
        self.assertEqual(kr._date_range(" 2026.11.24~11.25 "), ("2026-11-24", "2026-11-25"))

    def test_date_range_rolls_the_year_and_handles_kind_and_short_forms(self):
        self.assertEqual(kr._date_range("2026.12.30~01.02"), ("2026-12-30", "2027-01-02"))
        self.assertEqual(kr._date_range("2026-10-01 ~ 2026-10-08"), ("2026-10-01", "2026-10-08"))
        self.assertEqual(kr._date_range("2026.10.14~15"), ("2026-10-14", "2026-10-15"))
        self.assertEqual(kr._date_range("2026.10.14"), ("2026-10-14", None))
        self.assertEqual(kr._date_range("-"), (None, None))
        self.assertEqual(kr._date_range(""), (None, None))

    def test_ratio_and_pct(self):
        self.assertEqual(kr._ratio("983.98:1"), 983.98)
        self.assertEqual(kr._ratio("408:1"), 408.0)
        self.assertEqual(kr._ratio("1096.56:1"), 1096.56)
        self.assertIsNone(kr._ratio("-"))
        self.assertIsNone(kr._ratio(""))
        self.assertEqual(kr._pct("13.31%"), 13.31)
        self.assertIsNone(kr._pct("-"))

    def test_price_blanks(self):
        self.assertEqual(kr._price("18,500"), 18500.0)
        self.assertIsNone(kr._price("- "))
        self.assertIsNone(kr._price("%"))
        self.assertIsNone(kr._price("-%"))

    def test_leads_split_and_corporate_suffixes(self):
        self.assertEqual(kr._leads("대신증권,유진증권"), ["대신증권", "유진증권"])
        self.assertEqual(kr._leads("미래에셋증권 주식회사,삼성증권(주)"), ["미래에셋증권", "삼성증권"])
        self.assertEqual(kr._leads("하나증권주식회사"), ["하나증권"])
        self.assertEqual(kr._leads(""), [])

    def test_norm_name_joins_the_sources(self):
        self.assertEqual(kr.norm_name("디티에스(구.동양티에스)"), kr.norm_name("디티에스"))
        self.assertEqual(kr.norm_name("디티에스(구.동양"), kr.norm_name("디티에스"))     # truncated sidebar
        self.assertEqual(kr.norm_name("KB제34호스팩"), kr.norm_name("KB스팩34호"))
        self.assertEqual(kr.norm_name("한국제17호스팩"), kr.norm_name("한국스팩17호"))
        self.assertEqual(kr.norm_name("엔에이치스팩34호"), kr.norm_name("NH스팩34호"))
        self.assertEqual(kr.norm_name("미래에셋증권 주식회사"), kr.norm_name("미래에셋증권"))
        self.assertNotEqual(kr.norm_name("KB제34호스팩"), kr.norm_name("KB제33호스팩"))
        self.assertTrue(kr.is_spac("SK증권스팩14호"))
        self.assertTrue(kr.is_spac("한화플러스제6호기업인수목적"))
        self.assertFalse(kr.is_spac("엘리스그룹"))

    def test_board_from_kind_marker(self):
        self.assertEqual(kr._board("코스닥"), "kosdaq")
        self.assertEqual(kr._board("유가증권"), "kospi")
        self.assertIsNone(kr._board("코넥스"))
        self.assertIsNone(kr._board(""))


class ScheduleTable(unittest.TestCase):
    def setUp(self):
        self.stats = {}
        self.rows = kr.parse_schedule(_text("kr_38_k.html"), self.stats)

    def test_all_rows_parse(self):
        self.assertEqual(len(self.rows), 30)
        self.assertEqual(self.stats, {})

    def test_first_row_upcoming_without_final_price(self):
        r = self.rows[0]
        self.assertEqual(r["name"], "케이엠에프")
        self.assertEqual(r["no"], "2340")
        self.assertEqual((r["open"], r["close"]), ("2026-11-24", "2026-11-25"))
        self.assertIsNone(r["issue_price"])
        self.assertEqual((r["price_lo"], r["price_hi"]), (15000.0, 17800.0))
        self.assertIsNone(r["public_competition_x"])
        self.assertEqual(r["lead_managers"], ["IBK투자증권"])
        self.assertEqual(r["url"], "https://www.38.co.kr/html/fund/?o=v&no=2340")

    def test_closed_row_has_final_price_and_public_competition(self):
        r = next(x for x in self.rows if x["name"] == "엘리스그룹")
        self.assertEqual(r["issue_price"], 90500.0)
        self.assertEqual((r["price_lo"], r["price_hi"]), (70400.0, 90500.0))
        self.assertEqual(r["public_competition_x"], 408.0)
        self.assertEqual(r["lead_managers"], ["미래에셋증권", "삼성증권"])
        melcon = next(x for x in self.rows if x["name"].startswith("멜콘"))
        self.assertEqual(melcon["public_competition_x"], 1741.48)

    def test_spac_band_is_flat(self):
        r = next(x for x in self.rows if x["name"] == "SK증권스팩14호")
        self.assertEqual((r["price_lo"], r["price_hi"]), (2000.0, 2000.0))


class DemandTable(unittest.TestCase):
    def test_demand_forecast_rows(self):
        stats = {}
        rows = kr.parse_demand(_text("kr_38_r1.html"), stats)
        self.assertEqual(len(rows), 20)
        self.assertEqual(stats, {})
        r = rows[0]
        self.assertEqual(r["name"], "디티에스(구.동양티에스)")
        self.assertEqual(r["no"], "2326")
        self.assertEqual(r["forecast_date"], "2026-10-01")
        self.assertEqual((r["price_lo"], r["price_hi"], r["issue_price"]), (17000.0, 18500.0, 18500.0))
        self.assertEqual(r["deal_size_lc"], 41_234_000_000)          # 41,234 백만원
        self.assertEqual(r["inst_competition_x"], 983.98)
        self.assertEqual(r["lockup_commit_pct"], 13.31)
        self.assertEqual(r["lead_managers"], ["대신증권", "유진증권"])


class NewListingsTable(unittest.TestCase):
    def test_only_listing_date_and_offer_price_are_read(self):
        stats = {}
        rows = kr.parse_new_listings(_text("kr_38_nw.html"), stats)
        self.assertEqual(len(rows), 20)
        self.assertEqual(stats, {})
        pend = rows[0]
        self.assertEqual(pend["name"], "디티에스(구.동양티에스)")
        self.assertEqual(pend["list"], "2026-10-23")
        self.assertTrue(pend["pending"])
        self.assertEqual(pend["issue_price"], 18500.0)
        done = next(x for x in rows if x["name"] == "브릴스")
        self.assertEqual(done["list"], "2026-10-01")
        self.assertFalse(done["pending"])
        # the page's 현재가/시초가/첫날종가 never leave the parser
        self.assertEqual(set(done), {"no", "name", "list", "code", "issue_price", "pending", "url"})

    def test_krx_code_from_the_chart_link(self):
        rows = {x["name"]: x for x in kr.parse_new_listings(_text("kr_38_nw.html"))}
        self.assertEqual(rows["디티에스(구.동양티에스)"]["code"], "0015M0")      # not listed yet, code assigned
        self.assertEqual(rows["케이앤에스아이앤씨"]["code"], "487400")           # = 종목코드 on its own page
        self.assertEqual(sum(1 for x in rows.values() if x["code"]), 20)
        self.assertTrue(all(kr.krx_code(x["code"]) == x["code"] for x in rows.values()))
        for raw, want in (("487400", "487400"), ("0015m0", "0015M0"), (" 0103V0 ", "0103V0"), ("38006", None),
                          ("3800601", None), ("ABCDEF", None), ("48740A", None), ("", None), (None, None)):
            self.assertEqual(kr.krx_code(raw), want, repr(raw))
        # a row without the chart link simply has no code
        self.assertIsNone(kr.parse_new_listings(_text("kr_38_nw.html").replace("/chart/chart_page_new", "/x/y"))[0]["code"])


class OtcBoard(unittest.TestCase):
    def test_quotes_flags_and_asof(self):
        stats = {}
        otc = kr.parse_otc(_text("kr_38_price.html"), stats)
        self.assertEqual(otc["asof"], "2026-10-12T15:30:00+09:00")
        self.assertEqual(stats, {})
        q = {x["name"]: x for x in otc["quotes"]}
        self.assertEqual(len(q), len(otc["quotes"]))                 # de-duplicated across tables
        self.assertEqual(q["노바셀테크놀로지"]["price"], 8950.0)
        self.assertEqual(q["노바셀테크놀로지"]["flag"], "청구")
        self.assertEqual(q["노바셀테크놀로지"]["status"], "filed")
        self.assertEqual(q["노바셀테크놀로지"]["code"], "170190")
        self.assertEqual(q["무신사"]["price"], 25000.0)
        self.assertEqual(q["무신사"]["flag"], "청구")
        self.assertIsNone(q["현대카드"]["flag"])
        self.assertIsNone(q["현대카드"]["status"])


class KindFragment(unittest.TestCase):
    def test_nine_cell_rows(self):
        stats = {}
        rows = kr.parse_kind(_text("kr_kind.html", "utf-8"), stats)
        self.assertEqual(len(rows), 15)
        self.assertEqual(stats, {})
        r = rows[0]
        self.assertEqual(r["name"], "디티에스")
        self.assertEqual(r["kind_id"], "20250124000277")
        self.assertEqual(r["board"], "kosdaq")
        self.assertEqual(r["filed"], "2026-09-11")
        self.assertEqual((r["open"], r["close"]), ("2026-10-13", "2026-10-14"))
        self.assertEqual(r["pay"], "2026-10-16")
        self.assertEqual(r["issue_price"], 18500.0)
        self.assertEqual(r["deal_size_lc"], 41_235_000_000)
        self.assertEqual(r["list"], "2026-10-23")
        self.assertEqual(r["lead_managers"], ["대신증권"])
        spac = next(x for x in rows if "스팩" in x["name"])
        self.assertEqual(spac["issue_price"], 2000.0)


class Sidebar(unittest.TestCase):
    def test_recent_filings_and_approvals(self):
        sb = kr.parse_sidebar(_text("kr_38_k.html"), TODAY)
        self.assertEqual(len(sb["filed"]), 6)            # the sidebars list six names each
        self.assertEqual(len(sb["approved"]), 6)
        self.assertEqual(sb["filed"][-1], ("2026-09-22", "셀렉트스타"))
        self.assertEqual(sb["approved"][-1], ("2026-10-06", "우리투자스팩1호"))
        self.assertIn(("2026-10-08", "세미솔루션"), sb["filed"])
        self.assertIn(("2026-10-08", "씨앤엠"), sb["approved"])
        # every entry links to its own 심사청구 (key=2) / 승인 (key=1) page
        self.assertEqual(len(sb["links"]), 12)
        self.assertEqual(sb["links"]["마더스제약"], "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=1&no=3558")
        self.assertEqual(sb["links"]["세미솔루션"], "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=2&no=3573")
        self.assertTrue(all(kr.detail_kind(u) == "ipo" for u in sb["links"].values()))
        self.assertEqual(kr.parse_sidebar("", TODAY), {"filed": [], "approved": [], "links": {}})
        # MM/DD far ahead of today belongs to last year
        self.assertEqual(kr._md_date(12, 20, "2026-01-05"), "2025-12-20")
        self.assertEqual(kr._md_date(10, 8, TODAY), "2026-10-08")


class JoinedRows(unittest.TestCase):
    """A normal night: k, r1 and otc from the network, nw from the copy saved 20 h ago, KIND by POST."""

    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        cls._prev = ic.IPO_DIR
        ic.set_data_dir(cls._td.name)
        _seed_raw("nw", "kr_38_nw.html", 20)
        cls.http = FakeHttp()
        cls.rows = kr.fetch(cls.http, TODAY)
        cls.last_run = dict(kr.LAST_RUN)

    @classmethod
    def tearDownClass(cls):
        ic.set_data_dir(cls._prev)
        cls._td.cleanup()

    def test_every_row_meets_the_contract(self):
        self.assertEqual(len(self.rows), 55)
        for r in self.rows:
            self.assertEqual(ic.validate_row(r), [], r["name"])
            self.assertEqual((r["market"], r["cc"], r["exchange"], r["currency"]), ("Korea", "KR", "KRX", "KRW"))
            self.assertEqual(r["sector"], "Other")
            self.assertEqual(r["sources"][0], "kr38")
            self.assertTrue(r["id"].startswith("kr:"))
        self.assertEqual(len({r["id"] for r in self.rows}), len(self.rows))
        self.assertEqual(self.last_run["skipped"], {})
        self.assertEqual(self.last_run["n_kind"], 15)

    def test_three_tables_and_kind_join_on_one_row(self):
        r = _by_name(self.rows, "디티에스")
        self.assertEqual(r["id"], "kr:n2326")
        self.assertEqual(r["sources"], ["kr38", "kind"])
        self.assertEqual(r["board"], "kosdaq")
        self.assertEqual(r["status"], "open")                        # 청약 2026-10-13~14, today = 10-13
        self.assertEqual(r["status_native"], "청약중")
        self.assertEqual(r["date_precision"], "day")
        self.assertEqual(r["dates"]["filed"], "2026-09-11")           # KIND
        self.assertEqual((r["dates"]["open"], r["dates"]["close"]), ("2026-10-13", "2026-10-14"))
        self.assertEqual(r["dates"]["allot"], "2026-10-16")           # KIND 납입일
        self.assertEqual(r["dates"]["list"], "2026-10-23")            # KIND / nw agree
        self.assertEqual((r["price_lo"], r["price_hi"], r["issue_price"]), (17000.0, 18500.0, 18500.0))
        self.assertEqual(r["deal_size_lc"], 41_235_000_000)           # official KIND beats 38's 41,234
        self.assertEqual(r["demand"]["inst_competition_x"], 983.98)
        self.assertEqual(r["demand"]["lockup_commit_pct"], 13.31)
        self.assertIsNone(r["demand"]["public_competition_x"])        # subscription still running
        self.assertEqual(r["demand"]["source"], "38.co.kr")
        self.assertEqual(r["lead_managers"], ["대신증권", "유진증권"])
        self.assertEqual(r["urls"]["tracker"], "https://www.38.co.kr/html/fund/?o=v&no=2326")
        self.assertEqual(r["urls"]["official"], kr.URL_KIND_PAGE)
        self.assertEqual(r["next_event"], {"what": "open", "date": "2026-10-13"})
        self.assertTrue(r["is_spac"] is False)

    def test_public_competition_joins_from_the_schedule_table(self):
        r = _by_name(self.rows, "엘리스그룹")
        self.assertEqual(r["status"], "allotted")                      # 납입일 2026-10-13 reached
        self.assertEqual(r["status_native"], "납입완료")
        self.assertEqual(r["demand"]["public_competition_x"], 408.0)
        self.assertEqual(r["demand"]["inst_competition_x"], 388.84)
        self.assertEqual(r["demand"]["lockup_commit_pct"], 13.7)

    def test_spac_names_join_across_38_and_kind(self):
        kb = _by_name(self.rows, "KB스팩34호")
        self.assertIn("kind", kb["sources"])
        self.assertTrue(kb["is_spac"])
        self.assertEqual(kb["dates"]["filed"], "2026-08-13")
        nh = _by_name(self.rows, "NH스팩34호")
        self.assertIn("kind", nh["sources"])
        self.assertEqual(sum("kind" in r["sources"] for r in self.rows), 15)

    def test_listed_rows_carry_no_tracker_prices(self):
        listed = [r for r in self.rows if r["status"] == "listed"]
        self.assertEqual(len(listed), 15)
        for r in listed:
            self.assertIsNone(r["listing"])
            self.assertIsNone(r["tv_symbol"])                         # build_ipo derives it from the ticker
            self.assertEqual(kr.krx_code(r["ticker"]), r["ticker"])    # the KRX code of the nw chart link
            self.assertEqual(ic.tv_symbol("KRX", r["ticker"]), "KRX:" + r["ticker"])
            self.assertEqual(r["status_native"], "신규상장")
        self.assertEqual(_by_name(self.rows, "케이앤에스아이앤씨")["ticker"], "487400")
        self.assertEqual(_by_name(self.rows, "디티에스")["ticker"], "0015M0")     # lists 10-23: code already there
        self.assertEqual(sum(1 for r in self.rows if r["ticker"]), 20)
        self.assertEqual(len({r["ticker"] for r in self.rows if r["ticker"]}), 20)
        b = _by_name(self.rows, "브릴스")
        self.assertEqual(b["dates"]["list"], "2026-10-01")
        self.assertEqual(b["issue_price"], 19500.0)

    def test_demand_only_row_is_approved_not_filed(self):
        r = _by_name(self.rows, "딜리셔스")
        self.assertEqual(r["status"], "approved")
        self.assertEqual(r["status_native"], "수요예측완료")
        self.assertEqual(r["date_precision"], "tbd")

    def test_sidebar_and_otc_pipeline_rows(self):
        f = _by_name(self.rows, "세미솔루션")
        self.assertEqual((f["status"], f["status_native"], f["dates"]["filed"]), ("filed", "청구", "2026-10-08"))
        a = _by_name(self.rows, "씨앤엠")
        self.assertEqual((a["status"], a["status_native"], a["dates"]["approved"]), ("approved", "승인", "2026-10-08"))
        # a sidebar-only row links to the filing's own page (was the generic list page)
        self.assertEqual(f["urls"]["tracker"], "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=2&no=3573")
        self.assertEqual(kr.detail_kind(a["urls"]["tracker"]), "ipo")
        # the sidebar approval date attached to a row the schedule table already had
        self.assertEqual(_by_name(self.rows, "엔키화이트햇")["dates"]["approved"], "2026-10-07")
        m = _by_name(self.rows, "무신사")
        self.assertEqual(m["status"], "filed")
        self.assertEqual(m["pre_price"]["value"], 25000.0)
        self.assertIsNone(m["pre_price"]["prem_pct"])                 # no offer price yet
        self.assertEqual(m["pre_price"]["asof"], "2026-10-12T15:30:00+09:00")
        self.assertEqual(m["pre_price"]["source"], "38.co.kr")
        # OTC names without an IPO flag never create rows
        self.assertFalse(any("현대카드" in r["name"] for r in self.rows))

    def test_request_pattern(self):
        gets = [c for c in self.http.calls if c["m"] == "GET"]
        posts = [c for c in self.http.calls if c["m"] == "POST"]
        self.assertEqual(self.http.gets(), ["k", "r1", "price.php"])  # 3 pages on 38.co.kr, never 4
        self.assertEqual(self.http.details(), [])                     # company pages are off in this class
        self.assertEqual(len(posts), 1)
        self.assertTrue(all(c["encoding"] == "euc-kr" for c in gets))
        self.assertTrue(all("38.co.kr" in c["url"] for c in gets))
        self.assertTrue(all(c["cache"][0] == "kr38" for c in gets))
        self.assertTrue(self.last_run["pages"]["nw"].startswith("raw copy 20"))   # the slow page was reused
        self.assertEqual(self.last_run["pages_38_network"], 3)
        self.assertGreater(self.last_run["n_new_listings"], 10)
        self.assertIn("method=searchPubofrProgComSub", posts[0]["fields"])
        self.assertEqual(posts[0]["url"], kr.URL_KIND)

    def test_no_forbidden_fields(self):
        for r in self.rows:
            for bad in ("fair_value", "upside", "consensus", "rating", "target"):
                self.assertNotIn(bad, r)
            self.assertIsNone(r["name_en"])          # v1.1 key; no list page carries a Latin name


class DetailPage(unittest.TestCase):
    def test_deal_page_listed(self):
        d = kr.parse_detail(_text("kr_38_fund_2299.html"))
        self.assertEqual(d, {"name": "케이앤에스아이앤씨", "code": "487400", "industry": "기타 무선 통신장비 제조업",
                             "name_en": None, "board": "kosdaq"})

    def test_deal_page_before_listing_already_has_the_code(self):
        d = kr.parse_detail(_text("kr_38_fund_2340.html"))
        self.assertEqual((d["name"], d["code"], d["industry"], d["board"]),
                         ("케이엠에프", "0103V0", "기타 식품 제조업", "kosdaq"))

    def test_filing_page_has_the_english_name_and_no_ticker(self):
        d = kr.parse_detail(_text("kr_38_ipo_3558.html"))
        self.assertEqual(d["name"], "마더스제약")
        self.assertEqual(d["name_en"], "MOTHER'S PHARMACEUTICA Co., Ltd.")
        self.assertEqual(d["industry"], "완제 의약품 제조업")
        self.assertEqual(d["board"], "kosdaq")
        self.assertIsNone(d["code"])                     # 기업코드 363170 is 38's own id, not a 종목코드

    def test_heading_image_is_not_the_table(self):
        # both layouts print <img alt="기업개요"> in a heading table right above the real one
        for f in ("kr_38_fund_2299.html", "kr_38_ipo_3558.html"):
            t = _text(f)
            self.assertLess(t.find("기업개요"), kr._SUMMARY_RE.search(t).start())
            self.assertTrue(kr.parse_detail(t)["industry"])

    def test_pages_without_the_table_give_nothing(self):
        blank = {"name": None, "code": None, "industry": None, "name_en": None, "board": None}
        for junk in ("", None, "<html>점검중</html>", "<img alt='기업개요'><table><tr><td>업종</td><td>x</td></tr></table>"):
            self.assertEqual(kr.parse_detail(junk), blank)
        odd = ('<table summary="기업개요"><tr><td>업종</td><td> - </td><td>종목코드</td><td>380060x</td></tr>'
               '<tr><td>영문표기</td><td>한글만</td><td>시장구분</td><td>코넥스</td></tr></table>')
        self.assertEqual(kr.parse_detail(odd), blank)    # "-" is no industry, a non-code no code, KONEX no board

    def test_detail_kind(self):
        self.assertEqual(kr.detail_kind("https://www.38.co.kr/html/fund/?o=v&no=2340"), "fund")
        self.assertEqual(kr.detail_kind("https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=2&no=3573"), "ipo")
        for u in (kr.URL_K, kr.URL_OTC, kr.URL_NW, None, "", "https://evil.example/html/fund/?o=v&no=1",
                  "https://www.38.co.kr/html/fund/?o=v&no=2340&x=1"):
            self.assertIsNone(kr.detail_kind(u), u)


class SectorMap(unittest.TestCase):
    CASES = {
        # the eleven read off live company pages on 2026-10-13
        "기타 무선 통신장비 제조업": "Information Technology",
        "기타 식품 제조업": "Consumer Staples",
        "완제 의약품 제조업": "Health Care",
        "응용 소프트웨어 개발 및 공급업": "Information Technology",
        "그 외 기타 의료용 기기 제조업": "Health Care",
        "증류기,열교환기 및 가스발생기 제조업": "Industrials",
        "전동기, 발전기 및 전기 변환장치 제조업": "Industrials",
        "그외 기타 분류안된 비금속 광물제품 제조업": "Materials",
        "의학 및 약학 연구개발업": "Health Care",
        # order traps
        "석유화학계 기초 화학물질 제조업": "Materials",           # a chemical before it is oil
        "기초 화학물질 제조업": "Materials",
        "합성고무 및 플라스틱 물질 제조업": "Materials",
        "타이어 및 튜브 제조업": "Consumer Discretionary",
        "탄소섬유 제조업": "Materials",                           # a material, not clothing
        "섬유제품 제조업; 의복 제외": "Consumer Discretionary",
        "직물 직조 및 직물제품 제조업": "Consumer Discretionary",
        "연료전지 제조업": "Industrials",                         # electrical equipment before it is a fuel
        "핵연료 가공업": "Energy",
        "전기회로 개폐, 보호 및 접속 장치 제조업": "Industrials",
        "화장품 및 화장용품 도매업": "Consumer Staples",
        "그 외 기타 특수목적용 기계 제조업": "Industrials",
        "일반 화물자동차 운송업": "Industrials",                  # transport before 자동차
        "항공 여객 운송업": "Industrials",
        "비알코올 음료점업": "Consumer Discretionary",            # a café before 음료
        "한식 음식점업": "Consumer Discretionary",
        "증기, 냉ㆍ온수 및 공기조절 공급업": "Utilities",
        "핵반응기 및 증기발생기 제조업": "Industrials",             # 증기발생기 is not a steam utility
        "부동산 투자 자문업": "Real Estate",
        "통신 공사업": "Industrials",
        "포털 및 기타 인터넷 정보 매개 서비스업": "Communication Services",
        "알루미늄 압연, 압출 및 연신제품 제조업": "Materials",
        "전자 감지장치 제조업": "Information Technology",
        # KSIC class names the KOSDAQ pipeline is made of
        "반도체 제조업": "Information Technology",
        "반도체 제조용 기계 제조업": "Information Technology",
        "소프트웨어 개발 및 공급업": "Information Technology",
        "컴퓨터 프로그래밍, 시스템 통합 및 관리업": "Information Technology",
        "통신 및 방송 장비 제조업": "Information Technology",
        "전자부품 제조업": "Information Technology",
        "측정, 시험, 항해, 제어 및 기타 정밀기기 제조업": "Information Technology",
        "호스팅 및 관련 서비스업": "Information Technology",
        "게임 소프트웨어 개발 및 공급업": "Communication Services",
        "영화, 비디오물, 방송프로그램 제작 및 배급업": "Communication Services",
        "전기 통신업": "Communication Services",
        "광고업": "Communication Services",
        "의료용 기기 제조업": "Health Care",
        "기초 의약물질 및 생물학적 제제 제조업": "Health Care",
        "의약품 도매업": "Health Care",                           # a wholesaler follows its product
        "금융 지원 서비스업": "Financials",
        "기타 금융업": "Financials",
        "부동산 임대 및 공급업": "Real Estate",
        "플라스틱제품 제조업": "Materials",
        "1차 철강 제조업": "Materials",
        "특수 목적용 기계 제조업": "Industrials",
        "일차전지 및 축전지 제조업": "Industrials",
        "전동기, 발전기 및 전기 변환 · 공급 · 제어 장치 제조업": "Industrials",
        "항공기, 우주선 및 부품 제조업": "Industrials",
        "기타 금속 가공제품 제조업": "Industrials",
        "상품 종합 도매업": "Industrials",                        # the general trading houses
        "기계장비 및 관련 물품 도매업": "Industrials",
        "해상 운송업": "Industrials",
        "자동차 신품 부품 제조업": "Consumer Discretionary",
        "봉제의복 제조업": "Consumer Discretionary",
        "전자상거래 소매업": "Consumer Discretionary",
        "통신 판매업": "Consumer Discretionary",
        "교육 서비스업": "Consumer Discretionary",
        "기타 화장품 제조업": "Consumer Staples",
        "음·식료품 및 담배 도매업": "Consumer Staples",
        "태양력 발전업": "Utilities",
        "연료용 가스 제조 및 배관공급업": "Utilities",
        "석유 정제품 제조업": "Energy",
    }

    def test_keyword_map(self):
        for text, want in self.CASES.items():
            self.assertEqual(kr.kr_sector(text), want, text)

    def test_unknown_is_other_never_a_guess(self):
        for text in ("그외 기타 제품 제조업", "", None, "-", "   ", "Unclassified"):
            self.assertEqual(kr.kr_sector(text), "Other", repr(text))

    # KSIC classes that hold companies of more than one GICS sector: declined, whatever keyword they
    # carry (verification pass 2026-10-13 — 진코스텍, a mask-pack maker filed under 기타 화학제품 제조업,
    # read "Materials" on the first night)
    DECLINED = (
        "기타 화학제품 제조업",                                   # cosmetics, detergents, adhesives
        "그 외 기타 분류 안된 화학제품 제조업",
        "물리, 화학 및 생물학 연구개발업",                         # R&D classes other than 의학 / 약학
        "자연과학 및 공학 연구개발업",
        "전기ㆍ전자공학 연구개발업",
        "기타 공학 연구개발업",
        "회사 본부 및 경영 컨설팅 서비스업",                       # holding companies of any trade
        "지주회사",
        "자료처리, 호스팅, 포털 및 기타 인터넷 정보매개 서비스업",    # hosting (IT) + portals (Comm. Services)
        "기타 정보 서비스업",
        "데이터베이스 및 온라인 정보 제공업",
        "종합 소매업",
        "화학섬유 제조업",
        "고무제품 제조업",
        "전문, 과학 및 기술 서비스업",
        "그 외 기타 분류 안된 전문, 과학 및 기술 서비스업",
        "그 외 기타 분류 안된 사업 지원 서비스업",               # the catch-all platform start-ups file under
        "의료, 정밀, 광학 기기 및 시계 제조업",                   # a whole KSIC division
        "기타 전문 도매업",                                      # a wholesale class that names no product
        "생활용품 도매업",
        "상품 중개업",
    )

    def test_classes_of_several_sectors_are_declined(self):
        for text in self.DECLINED:
            self.assertEqual(kr.kr_sector(text), "Other", text)
        self.assertEqual(set(self.DECLINED) & set(self.CASES), set())

    def test_a_declined_class_leaves_the_row_sector_alone(self):
        row = {"sector": "Other", "industry": None, "ticker": None, "name_en": None, "board": None}
        ent = {"fetched": "2026-10-13", "industry": "기타 화학제품 제조업", "code": "250030"}
        self.assertTrue(kr.apply_registry(row, ent))
        self.assertEqual((row["sector"], row["industry"], row["ticker"]),
                         ("Other", "기타 화학제품 제조업", "250030"))     # the 업종 text is still shown

    def test_every_rule_names_a_cockpit_sector(self):
        self.assertTrue(all(sec in ic.GICS11 for sec, _ in kr._KR_SECTOR_RULES))
        self.assertEqual({sec for sec, _ in kr._KR_SECTOR_RULES}, set(ic.GICS11))
        self.assertEqual(set(self.CASES.values()), set(ic.GICS11))


class CompanyPages(_RawDir):
    """The company-page layer: once ever per company, 8 pages a run, nearest deals first."""

    def setUp(self):
        super().setUp()
        self._cap = kr.MAX_DETAIL_PAGES
        kr.MAX_DETAIL_PAGES = _REAL_MAX_DETAIL

    def tearDown(self):
        kr.MAX_DETAIL_PAGES = self._cap
        super().tearDown()

    @staticmethod
    def _row(key, name, url, **kw):
        dates = kw.pop("dates", {})
        return ic.new_row(id="kr:" + key, name=name, market="Korea", cc="KR", exchange="KRX", currency="KRW",
                          status=kw.pop("status", "approved"), dates=dates, date_precision="day" if dates else "tbd",
                          urls={"tracker": url}, sources=["kr38"], **kw)

    def _three(self):
        return [self._row("n2299", "케이앤에스아이앤씨", "https://www.38.co.kr/html/fund/?o=v&no=2299",
                          status="listed", dates={"list": "2026-08-13"}, ticker="487400"),
                self._row("n2340", "케이엠에프", "https://www.38.co.kr/html/fund/?o=v&no=2340",
                          dates={"open": "2026-11-24", "close": "2026-11-25"}),
                self._row("name-마더스제약", "마더스제약", "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=1&no=3558",
                          dates={"approved": "2026-10-07"})]

    def test_default_cap(self):
        self.assertEqual((_REAL_MAX_DETAIL, kr.DETAIL_MAX_TRIES, kr.MAX_38_PAGES), (8, 3, 3))

    def test_pages_fill_sector_industry_code_and_english_name(self):
        rows, http, stats = self._three(), FakeHttp(), {}
        reg = kr.enrich(rows, http, TODAY, stats)
        a, b, c = rows
        self.assertEqual((a["sector"], a["industry"], a["ticker"], a["board"]),
                         ("Information Technology", "기타 무선 통신장비 제조업", "487400", "kosdaq"))
        self.assertEqual((b["sector"], b["industry"], b["ticker"], b["name_en"]),
                         ("Consumer Staples", "기타 식품 제조업", "0103V0", None))
        self.assertEqual((c["sector"], c["industry"], c["ticker"], c["name_en"]),
                         ("Health Care", "완제 의약품 제조업", None, "MOTHER'S PHARMACEUTICA Co., Ltd."))
        self.assertTrue(all(ic.validate_row(r) == [] for r in rows))
        self.assertEqual((stats["detail_read"], stats["detail_failed"], stats["detail_hits"], stats["detail_backlog"]),
                         (3, 0, 3, 0))
        # nearest deal first: approved 6 days ago, then the one opening in 42 days, then the August listing
        self.assertEqual([u.rsplit("no=", 1)[1] for u in http.details()], ["3558", "2340", "2299"])
        self.assertTrue(all(c_["cache"] is None and c_["encoding"] == "euc-kr" for c_ in http.calls))   # no raw copy
        saved = ic._read_json(kr._registry_path())
        self.assertEqual(saved, reg)
        self.assertEqual(saved["마더스제약"], {"name": "마더스제약", "industry": "완제 의약품 제조업", "code": None,
                                          "name_en": "MOTHER'S PHARMACEUTICA Co., Ltd.", "board": "kosdaq",
                                          "url": "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=1&no=3558",
                                          "page": "ipo", "fetched": TODAY})

    def test_each_company_is_read_once_ever(self):
        kr.enrich(self._three(), FakeHttp(), TODAY, {})
        again, rows, stats = FakeHttp(), self._three(), {}
        kr.enrich(rows, again, "2026-11-30", stats)                    # weeks later: the registry answers
        self.assertEqual(again.calls, [])
        self.assertEqual((stats["detail_read"], stats["detail_hits"], stats["detail_backlog"]), (0, 3, 0))
        self.assertEqual([r["sector"] for r in rows], ["Information Technology", "Consumer Staples", "Health Care"])
        # a sidebar name that later gets a fund id is the same company: no second page
        later = self._row("n2399", "마더스제약", "https://www.38.co.kr/html/fund/?o=v&no=2399",
                          dates={"open": "2026-12-01"})
        kr.enrich([later], again, "2026-11-30", {})
        self.assertEqual(again.calls, [])
        self.assertEqual((later["sector"], later["name_en"]), ("Health Care", "MOTHER'S PHARMACEUTICA Co., Ltd."))

    def test_cap_of_eight_nearest_first_and_spacs_never(self):
        rows = [self._row(f"n{3000 + i}", f"회사{i}", f"https://www.38.co.kr/html/fund/?o=v&no={3000 + i}",
                          dates={"open": (dt.date(2026, 10, 13) + dt.timedelta(days=i)).isoformat()})
                for i in range(12)]
        rows.append(self._row("n3100", "KB스팩35호", "https://www.38.co.kr/html/fund/?o=v&no=3100",
                              dates={"open": TODAY}, is_spac=True))
        rows.append(self._row("otc-170190", "노바셀테크놀로지", kr.URL_OTC, status="filed"))      # no company page
        rows.append(self._row("name-무날짜", "무날짜", "https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=2&no=9",
                              status="filed"))
        http, stats = FakeHttp(), {}
        kr.enrich(rows, http, TODAY, stats)
        self.assertEqual([u.rsplit("no=", 1)[1] for u in http.details()], [str(3000 + i) for i in range(8)])
        self.assertEqual((stats["detail_read"], stats["detail_failed"]), (0, 8))         # the fake has no such pages
        self.assertEqual(stats["detail_backlog"], 13)                                   # 12 + the undated filing
        q = kr.detail_queue(rows, {}, TODAY)
        self.assertEqual(len(q), 13)
        self.assertEqual(q[-1]["name"], "무날짜")                                        # no date: last
        self.assertNotIn("KB스팩35호", [r["name"] for r in q])
        self.assertNotIn("노바셀테크놀로지", [r["name"] for r in q])

    def test_unreadable_page_is_retried_three_runs_then_left(self):
        row = lambda: [self._row("n3001", "없는회사", "https://www.38.co.kr/html/fund/?o=v&no=3001",   # noqa: E731
                                 dates={"open": TODAY})]
        for n, day in ((1, "2026-10-13"), (2, "2026-10-14"), (3, "2026-10-15")):
            http = FakeHttp()
            reg = kr.enrich(row(), http, day, {})
            self.assertEqual(len(http.details()), 1)
            self.assertEqual((reg["없는회사"]["tries"], reg["없는회사"]["error"], reg["없는회사"]["last_try"]),
                             (n, "http 404", day))
            self.assertNotIn("fetched", reg["없는회사"])
            same_day = FakeHttp()                                         # a second run that day leaves it alone
            kr.enrich(row(), same_day, day, {})
            self.assertEqual(same_day.details(), [])
        http, rows = FakeHttp(), row()
        kr.enrich(rows, http, "2026-10-16", {})
        self.assertEqual(http.details(), [])                              # given up after three days
        self.assertEqual(rows[0]["sector"], "Other")

    def test_allowance_stops_the_layer_without_a_refusal(self):
        http = FakeHttp()
        http.max_requests, http.n_requests = 5, 4                         # one request left in the run's budget
        stats = {}
        kr.enrich(self._three(), http, TODAY, stats)
        self.assertEqual(len(http.details()), 1)
        self.assertEqual(stats["detail_stopped"], "request allowance used up")
        self.assertEqual((stats["detail_read"], stats["detail_backlog"]), (1, 2))

        class Refusing(FakeHttp):
            def get(self, url, **kw):
                raise ic.IpoFetchError("request budget of 4 exhausted (GET x)")

        reg = kr.enrich(self._three(), Refusing(), TODAY, {}, reg={})
        self.assertEqual(reg, {})                                         # nothing sent: not a try, nothing saved

    def test_offline_reads_the_registry_only(self):
        kr.enrich(self._three(), FakeHttp(), TODAY, {})
        off, rows, stats = FakeHttp(offline=True), self._three(), {}
        rows.append(self._row("n3002", "새회사", "https://www.38.co.kr/html/fund/?o=v&no=3002", dates={"open": TODAY}))
        kr.enrich(rows, off, TODAY, stats)
        self.assertEqual(off.calls, [])
        self.assertEqual((stats["detail_read"], stats["detail_hits"], stats["detail_backlog"]), (0, 3, 1))
        kr.enrich(rows, None, TODAY, {})                                  # no fetcher at all: same thing

    def test_registry_never_overwrites_what_the_row_already_has(self):
        row = self._row("n2299", "케이앤에스아이앤씨", "https://www.38.co.kr/html/fund/?o=v&no=2299",
                        status="listed", dates={"list": "2026-08-13"}, ticker="999990", board="kospi",
                        name_en="KNS I&C")
        ent = {"fetched": TODAY, "industry": "기타 무선 통신장비 제조업", "code": "487400", "name_en": "Other Name",
               "board": "kosdaq"}
        self.assertTrue(kr.apply_registry(row, ent))
        self.assertEqual((row["ticker"], row["board"], row["name_en"]), ("999990", "kospi", "KNS I&C"))
        self.assertEqual(row["sector"], "Information Technology")
        self.assertFalse(kr.apply_registry(row, {"tries": 2}))            # never read: nothing to say
        self.assertFalse(kr.apply_registry(row, None))
        odd = self._row("n1", "기타회사", "https://www.38.co.kr/html/fund/?o=v&no=1")
        kr.apply_registry(odd, {"fetched": TODAY, "industry": "그외 기타 제품 제조업", "code": "bad", "board": "konex"})
        self.assertEqual((odd["sector"], odd["industry"], odd["ticker"], odd["board"]),
                         ("Other", "그외 기타 제품 제조업", None, None))
        self.assertEqual(ic.validate_row(odd), [])

    def test_fetch_reads_company_pages_after_the_list_pages(self):
        _seed_raw("nw", "kr_38_nw.html", 20)
        http = FakeHttp()
        rows = kr.fetch(http, TODAY)
        self.assertEqual(http.gets(), ["k", "r1", "price.php"])           # the list-page cap is untouched
        self.assertEqual(len(http.details()), 8)
        self.assertEqual(http.n_requests, 3 + 1 + 8)
        self.assertEqual(len(rows), 55)
        self.assertTrue(all(ic.validate_row(r) == [] for r in rows))
        self.assertEqual(kr.LAST_RUN["detail_read"] + kr.LAST_RUN["detail_failed"], 8)
        self.assertIn("company pages", kr.LAST_RUN["kr38"]["note"])
        queued = {r["urls"]["tracker"] for r in rows if kr.detail_kind(r["urls"]["tracker"]) and not r["is_spac"]}
        self.assertTrue(set(http.details()) <= queued)                    # never a SPAC, never a list page
        # the next run of the day does not ask for the same eight again: it takes the next eight
        http2 = FakeHttp()
        kr.fetch(http2, TODAY)
        self.assertEqual(len(http2.details()), 8)
        self.assertFalse(set(http.details()) & set(http2.details()))

    def test_fetch_offline_and_page_failures_cost_nothing(self):
        _seed_raw("nw", "kr_38_nw.html", 20)
        http = FakeHttp(offline=True)
        rows = kr.fetch(http, TODAY)
        self.assertEqual(http.details(), [])
        self.assertEqual(len(rows), 55)
        down = FakeHttp(fail={"detail"})
        rows = kr.fetch(down, TODAY)
        self.assertEqual(len(rows), 55)                                   # the layer is optional
        self.assertEqual(kr.LAST_RUN["detail_read"], 0)
        self.assertTrue(all(r["sector"] == "Other" for r in rows))


class StatusByDates(unittest.TestCase):
    def _row(self, open_, close, today, list_=None, pay=None):
        sched = [{"no": "1", "name": "테스트", "open": open_, "close": close, "issue_price": 10000.0,
                  "price_lo": 9000.0, "price_hi": 10000.0, "public_competition_x": None,
                  "lead_managers": [], "url": "u"}]
        newl = [{"no": "1", "name": "테스트", "list": list_, "issue_price": 10000.0, "pending": False, "url": "u"}] if list_ else []
        kind = [{"kind_id": "k1", "name": "테스트", "board": "kospi", "filed": None, "open": open_, "close": close,
                 "pay": pay, "issue_price": 10000.0, "deal_size_lc": None, "list": list_, "lead_managers": []}] if pay else []
        rows = kr.build_rows(sched, [], newl, {"asof": None, "quotes": []}, kind, {"filed": [], "approved": []}, today)
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_ladder(self):
        self.assertEqual(self._row("2026-10-20", "2026-10-21", "2026-10-13")["status"], "approved")
        self.assertEqual(self._row("2026-10-20", "2026-10-21", "2026-10-13")["status_native"], "청약예정")
        self.assertEqual(self._row("2026-10-13", "2026-10-14", "2026-10-13")["status"], "open")
        self.assertEqual(self._row("2026-10-13", "2026-10-14", "2026-10-14")["status"], "open")   # close day
        closed = self._row("2026-10-13", "2026-10-14", "2026-10-15")
        self.assertEqual((closed["status"], closed["status_native"]), ("closed", "청약마감"))
        allot = self._row("2026-10-13", "2026-10-14", "2026-10-17", list_="2026-10-23", pay="2026-10-16")
        self.assertEqual((allot["status"], allot["status_native"], allot["board"]), ("allotted", "납입완료", "kospi"))
        self.assertEqual(allot["next_event"], {"what": "list", "date": "2026-10-23"})
        listed = self._row("2026-10-13", "2026-10-14", "2026-10-23", list_="2026-10-23")
        self.assertEqual((listed["status"], listed["status_native"]), ("listed", "신규상장"))
        self.assertIsNone(listed["listing"])


class Premium(unittest.TestCase):
    def test_pre_price_vs_final_offer_price(self):
        sched = [{"no": "7", "name": "프리미엄(구.옛이름)", "open": "2026-10-20", "close": "2026-10-21",
                  "issue_price": 18500.0, "price_lo": 17000.0, "price_hi": 18500.0,
                  "public_competition_x": None, "lead_managers": ["대신증권"], "url": "u"}]
        otc = {"asof": "2026-10-12T15:30:00+09:00",
               "quotes": [{"code": "9", "name": "프리미엄", "price": 25000.0, "flag": "승인", "status": "approved"},
                          {"code": "10", "name": "무관한회사", "price": 1000.0, "flag": None, "status": None}]}
        rows = kr.build_rows(sched, [], [], otc, [], {"filed": [], "approved": []}, TODAY)
        self.assertEqual(len(rows), 1)                                # unflagged OTC name adds no row
        p = rows[0]["pre_price"]
        self.assertEqual(p["value"], 25000.0)
        self.assertEqual(p["prem_pct"], 35.14)                        # 25,000 / 18,500 − 1
        self.assertEqual(p["asof"], "2026-10-12T15:30:00+09:00")
        self.assertEqual((p["source"], p["url"]), ("38.co.kr", kr.URL_OTC))
        self.assertEqual(rows[0]["status"], "approved")               # the OTC flag never regresses a row

    def test_pre_price_vs_band_top_until_priced(self):
        sched = [{"no": "8", "name": "밴드만", "open": "2026-11-02", "close": "2026-11-03", "issue_price": None,
                  "price_lo": 16400.0, "price_hi": 20200.0, "public_competition_x": None, "lead_managers": [], "url": "u"}]
        otc = {"asof": None, "quotes": [{"code": "11", "name": "밴드만", "price": 20200.0, "flag": None, "status": None}]}
        rows = kr.build_rows(sched, [], [], otc, [], {"filed": [], "approved": []}, TODAY)
        self.assertEqual(rows[0]["pre_price"]["prem_pct"], 0.0)
        self.assertIsNone(rows[0]["pre_price"]["asof"])


class MalformedRows(unittest.TestCase):
    TABLE = """<table><tr><th>종목명</th><th>공모주일정</th><th>확정공모가</th><th>희망공모가</th>
    <th>청약경쟁률</th><th>주간사</th><th>분석</th></tr>
    <tr><td><a href="/html/fund/?o=v&amp;no=1">좋은회사</a></td><td>2026.10.20~10.21</td><td>-</td>
        <td>10,000~12,000</td><td></td><td>대신증권</td><td></td></tr>
    <tr><td></td><td>junk</td><td>-</td><td>-</td><td></td><td></td><td></td></tr>
    <tr><td>날짜없음</td><td>언제?</td><td>-</td><td>-</td><td></td><td>증권</td><td></td></tr>
    <tr><td>짧은행</td><td>2026.10.20~10.21</td></tr>
    </table>"""

    def test_bad_rows_are_skipped_and_counted(self):
        stats = {}
        rows = kr.parse_schedule(self.TABLE, stats)
        self.assertEqual([r["name"] for r in rows], ["좋은회사"])
        self.assertEqual(rows[0]["price_hi"], 12000.0)
        self.assertEqual(stats, {"k_skipped": 2})                     # the 2-cell row is structural, not counted

    def test_missing_tables_are_counted_not_raised(self):
        stats = {}
        self.assertEqual(kr.parse_schedule("<html>nothing</html>", stats), [])
        self.assertEqual(kr.parse_demand("", stats), [])
        self.assertEqual(kr.parse_new_listings("<table></table>", stats), [])
        self.assertEqual(kr.parse_kind("", stats), [])
        self.assertEqual(kr.parse_otc("", stats)["quotes"], [])
        self.assertEqual(stats, {"k_table_missing": 1, "r1_table_missing": 1, "nw_table_missing": 1,
                                 "kind_page_missing": 1, "otc_page_missing": 1})


class PageCap(_RawDir):
    """Never more than MAX_38_PAGES network pages on 38.co.kr in one run."""

    def test_cold_night_reads_new_listings_and_defers_the_otc_board(self):
        http = FakeHttp()
        rows = kr.fetch(http, TODAY)
        self.assertEqual(http.gets(), ["k", "r1", "nw"])
        self.assertTrue(kr.LAST_RUN["pages"]["otc"].startswith("deferred"))
        self.assertEqual(kr.LAST_RUN["pages_38_network"], 3)
        self.assertEqual(kr.LAST_RUN["n_otc_quotes"], 0)
        self.assertTrue(all(r["pre_price"] is None for r in rows))
        self.assertEqual(sum(r["status"] == "listed" for r in rows), 15)
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["name"])

    def test_nw_night_reuses_the_previous_otc_board_with_its_own_asof(self):
        _seed_raw("nw", "kr_38_nw.html", kr.NW_TTL_H + 10)            # too old -> due
        stamp = _seed_raw("otc", "kr_38_price.html", 24)
        http = FakeHttp()
        rows = kr.fetch(http, TODAY)
        self.assertEqual(http.gets(), ["k", "r1", "nw"])
        self.assertEqual(kr.LAST_RUN["pages"]["otc"], f"raw copy {stamp}")
        m = _by_name(rows, "무신사")
        self.assertEqual(m["pre_price"]["value"], 25000.0)
        self.assertEqual(m["pre_price"]["asof"], "2026-10-12T15:30:00+09:00")   # the board's stamp, not ours
        self.assertEqual(len(rows), 55)                                 # same rows as a normal night

    def test_fresh_nw_copy_gives_the_third_slot_to_the_otc_board(self):
        _seed_raw("nw", "kr_38_nw.html", 30)
        _seed_raw("otc", "kr_38_price.html", 24)                       # ignored: the live board is read
        http = FakeHttp()
        kr.fetch(http, TODAY)
        self.assertEqual(http.gets(), ["k", "r1", "price.php"])
        self.assertEqual(kr.LAST_RUN["pages"]["otc"], "200")

    def test_otc_copy_older_than_the_reuse_window_is_not_used(self):
        _seed_raw("otc", "kr_38_price.html", kr.OTC_REUSE_H + 5)
        http = FakeHttp()
        rows = kr.fetch(http, TODAY)
        self.assertEqual(http.gets(), ["k", "r1", "nw"])
        self.assertTrue(kr.LAST_RUN["pages"]["otc"].startswith("deferred"))
        self.assertTrue(all(r["pre_price"] is None for r in rows))

    def test_raw_copy_takes_the_newest_day_and_falls_back_to_mtime(self):
        self.assertIsNone(kr._raw_copy("nw", 60))                      # empty cache
        _seed_raw("nw", "kr_38_r1.html", 50)                           # older day: a different page
        stamp = _seed_raw("nw", "kr_38_nw.html", 2)
        text, at = kr._raw_copy("nw", 60)
        self.assertEqual(at, stamp)
        self.assertIn("신규상장일", text)                                # EUC-KR decoded, newest copy
        self.assertIsNone(kr._raw_copy("nw", 1))                       # newest is 2 h old
        _seed_raw("otc", "kr_38_price.html", 0, dated=False)           # no meta sidecar -> file mtime
        text, at = kr._raw_copy("otc", 1)
        self.assertIsNone(at)
        self.assertIn("기준가", text)

    def test_offline_run_asks_the_cache_for_all_four_pages(self):
        http = FakeHttp(offline=True)
        rows = kr.fetch(http, TODAY)
        self.assertEqual(http.gets(), ["k", "r1", "nw", "price.php"])
        self.assertEqual(len(rows), 55)

    def test_failed_pages_still_count_against_the_cap(self):
        http = FakeHttp(fail={"k", "r1", "nw"})
        rows = kr.fetch(http, TODAY)                                   # KIND alone still yields rows
        self.assertEqual(http.gets(), ["k", "r1", "nw"])
        self.assertEqual(len(rows), 15)
        self.assertTrue(all(r["sources"] == ["kind"] for r in rows))   # 38.co.kr gave nothing: it is not cited
        self.assertEqual((kr.LAST_RUN["kr38"]["status"], kr.LAST_RUN["kind"]["status"]), ("failed", "ok"))
        self.assertEqual((kr.LAST_RUN["kr38"]["rows"], kr.LAST_RUN["kind"]["rows"]), (0, 15))
        self.assertTrue(all(r["id"].startswith("kr:kind-2") for r in rows))   # KIND's own filing id


class Failures(_RawDir):
    def test_all_sources_down_raises_so_the_snapshot_is_kept(self):
        with self.assertRaises(ic.IpoFetchError):
            kr.fetch(FakeHttp(fail={"k", "r1", "kind", "nw", "otc"}), TODAY)
        self.assertEqual(kr.LAST_RUN["pages"]["k"], "500")

    def test_partial_failure_still_yields_rows(self):
        rows = kr.fetch(FakeHttp(fail={"k", "otc"}), TODAY)
        self.assertGreater(len(rows), 20)
        self.assertEqual(kr.LAST_RUN["n_schedule"], 0)
        self.assertEqual(kr.LAST_RUN["n_otc_quotes"], 0)
        self.assertTrue(all(r["pre_price"] is None for r in rows))
        for r in rows:
            self.assertEqual(ic.validate_row(r), [], r["name"])
        # KIND still gave the subscription window and the official size
        d = _by_name(rows, "디티에스")
        self.assertEqual(d["status"], "open")
        self.assertEqual(d["deal_size_lc"], 41_235_000_000)


class TlsSibling(unittest.TestCase):
    def test_legacy_context_still_verifies(self):
        ctx = kr._legacy_ctx()
        self.assertEqual(ctx.verify_mode, __import__("ssl").CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_tracker_http_is_a_sibling_with_the_same_politeness(self):
        base = ic.Http(min_gap_s=2.5, retries=1, max_requests=10)
        base.n_requests = 3
        sub = kr._tracker_http(base)
        self.assertIsNot(sub, base)
        self.assertEqual(sub.min_gap_s, 2.5)
        self.assertEqual(sub.max_requests, 7)
        self.assertIs(sub._urlopen, kr._legacy_urlopen)
        sub.n_requests = 4
        sub.log.append({"url": "x"})
        kr._book_back(base, sub)
        self.assertEqual(base.n_requests, 7)
        self.assertEqual(base.log[-1], {"url": "x"})
        # test doubles are used as they are
        fake = FakeHttp()
        self.assertIs(kr._tracker_http(fake), fake)


class SourceDescriptor(unittest.TestCase):
    def test_contract(self):
        for k in ("id", "name", "url", "kind", "markets"):
            self.assertIn(k, kr.SOURCE)
        self.assertEqual(kr.SOURCE["id"], "kr38")
        self.assertEqual(kr.SOURCE["markets"], ["Korea"])
        self.assertEqual(kr.SOURCE["kind"], "tracker")
        self.assertEqual(kr.KIND_SOURCE["kind"], "official")


class TestFeedProvenance(unittest.TestCase):
    """`sources` says who contributed: fetch_ipo keeps a failed feed's rows by it, build_ipo ranks by it."""

    KIND = [{"kind_id": "K1", "name": "킨드온리", "board": "kosdaq", "filed": "2026-09-01", "open": "2026-10-20",
             "close": "2026-10-21", "pay": "2026-10-23", "issue_price": None, "deal_size_lc": None,
             "list": "2026-10-28", "lead_managers": ["대신증권"]},
            {"kind_id": "K2", "name": "둘다있음", "board": "kosdaq", "filed": "2026-09-02", "open": "2026-10-14",
             "close": "2026-10-15", "pay": "2026-10-19", "issue_price": 18500.0, "deal_size_lc": 41_235_000_000,
             "list": "2026-10-23", "lead_managers": []}]
    SCHED = [{"no": "2306", "name": "둘다있음", "open": "2026-10-14", "close": "2026-10-15", "issue_price": 18500.0,
              "price_lo": 17000.0, "price_hi": 18500.0, "public_competition_x": None, "lead_managers": ["유진증권"],
              "url": "https://www.38.co.kr/html/fund/?o=v&no=2306"},
             {"no": "2310", "name": "삼팔온리", "open": "2026-10-22", "close": "2026-10-23", "issue_price": None,
              "price_lo": 9000.0, "price_hi": 11000.0, "public_competition_x": None, "lead_managers": [],
              "url": "https://www.38.co.kr/html/fund/?o=v&no=2310"}]

    def rows(self, sched=None, sidebar=None, otc=None):
        return {r["name"]: r for r in kr.build_rows(self.SCHED if sched is None else sched, [], [],
                                                     otc or {"asof": None, "quotes": []}, self.KIND,
                                                     sidebar or {"filed": [], "approved": []}, TODAY)}

    def test_each_row_cites_only_the_feeds_that_gave_it_something(self):
        r = self.rows()
        self.assertEqual(r["킨드온리"]["sources"], ["kind"])                 # was ["kr38", "kind"]
        self.assertEqual(r["둘다있음"]["sources"], ["kr38", "kind"])
        self.assertEqual(r["삼팔온리"]["sources"], ["kr38"])
        self.assertEqual(r["킨드온리"]["id"], "kr:kind-K1")
        self.assertTrue(all(ic.validate_row(x) == [] for x in r.values()))

    def test_a_kind_deal_the_tracker_also_names_cites_both(self):
        r = self.rows(sidebar={"filed": [("2026-09-01", "킨드온리")], "approved": []})
        self.assertEqual(r["킨드온리"]["sources"], ["kr38", "kind"])
        quote = {"asof": "2026-10-13T15:00:00+09:00",
                 "quotes": [{"code": "A1", "name": "킨드온리", "price": 21000.0, "flag": "승인", "status": "approved"}]}
        r = self.rows(otc=quote)
        self.assertEqual(r["킨드온리"]["sources"], ["kr38", "kind"])         # the pre-listing quote is 38.co.kr's
        self.assertEqual(r["킨드온리"]["pre_price"]["source"], "38.co.kr")

    def test_kind_alone_is_an_all_official_result(self):
        r = self.rows(sched=[])
        self.assertEqual({tuple(x["sources"]) for x in r.values()}, {("kind",)})


class TestBudgetBookkeeping(unittest.TestCase):
    def test_calls_the_sibling_http_was_refused_reach_the_runner(self):
        # fetch_ipo flags a module "budget-capped" from BudgetHttp.refused; 38.co.kr goes through a
        # sibling Http (legacy TLS), so its refusals have to be booked back like its requests are
        import fetch_ipo
        main = fetch_ipo.BudgetHttp(max_requests=2, sleep=lambda s: None, urlopen=lambda *a, **k: None)
        sub = ic.Http(max_requests=0, sleep=lambda s: None, urlopen=lambda *a, **k: None)
        for key in ("k", "r1"):
            with self.assertRaises(ic.IpoFetchError):
                sub.get(kr.URLS_38[key])
        self.assertEqual((sub.n_requests, sub.budget_refusals), (0, 2))
        kr._book_back(main, sub)
        self.assertEqual((main.n_requests, main.refused), (0, 2))
        kr._book_back(main, main)                                     # a test double is its own sibling: no-op
        self.assertEqual(main.refused, 2)


if __name__ == "__main__":
    unittest.main()
