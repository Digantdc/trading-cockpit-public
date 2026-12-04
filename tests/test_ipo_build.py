"""Locks down pipeline/fetch_ipo.py and pipeline/build_ipo.py (spec: state/briefs/ipo-monitor.md §5, §7).

REAL FUNCTIONS UNDER TEST
  build_ipo: norm_name, merge_rows (precedence official > exchange_calendar > tracker), coerce_row,
  derive_row (deal size, USD, bucket, status, next_event, range_pos, GMP %, premium, lot cost, TV
  symbol), tv_gics, _bar_day, day1_from_bar, tv_pass (prices, sector, flip, day-1 capture, scan
  fallbacks, chunking), carry_from_prev, pace, window_word, compute_stats, load_sources (stale /
  failed / missing snapshots), row_problems / validate_envelope, _fit_size, write_output (refuses a
  small file), build() end to end, main() exit codes.
  fetch_ipo: run_source (ok / exception / missing module / 0 rows / pre-IPO payload / offline miss),
  feed_health, allowance_for, select, run (always completes), main (always exits 0).

NO NETWORK. tv_source.scan is replaced by a stub that serves tests/fixtures/ipo/build_tv_scan.json — a
real scanner reply saved 2026-10-13 15:15 SGT (16 symbols, the build's own column list). The snapshot
fixtures (build_snapshots.json, build_snap_preipo.json) are rows the source modules produced that
afternoon, a handful per market. FX is forced onto the static table (ipo_common.FX_FALLBACK).
"""
import copy
import datetime as dt
import io
import json
import shutil
import signal
import sys
import tempfile
import threading
import time
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402

ic.FX_LIVE = False          # never hit TradingView from the tests

import build_ipo as b  # noqa: E402
import fetch_ipo as f  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ipo"
TODAY = "2026-10-13"
INR_TABLE = ic.FX_FALLBACK["INR"]     # the static-table rate (tests never read a live cross)
NOW = dt.datetime(2026, 10, 13, 7, 15, tzinfo=dt.timezone.utc)       # 15:15 SGT — when the fixtures were taken
TV = json.loads((FIX / "build_tv_scan.json").read_text("utf-8"))
SNAPS = json.loads((FIX / "build_snapshots.json").read_text("utf-8"))
SNAPS["preipo"] = json.loads((FIX / "build_snap_preipo.json").read_text("utf-8"))


def no_sleep(_s):
    return None


def scan_fixture(tickers, columns):
    """Stub for tv_source.scan: the saved reply, only the symbols and columns asked for."""
    return {t: {c: TV[t].get(c) for c in columns} for t in tickers if t in TV}


def R(**kw):
    """A §5 row with US defaults (ipo_common.new_row checks the key names)."""
    base = dict(id="us:ABC", name="Acme Robotics, Inc.", ticker="ABC", market="United States", cc="US",
                exchange="NASDAQ", currency="USD", sources=["nasdaq"])
    base.update(kw)
    return ic.new_row(**base)


def tag(row, rank, snap):
    row["_rank"], row["_snap"] = rank, snap
    return row


def ready(today=TODAY, **kw):
    """Row as the TradingView pass sees it: coerced + derived."""
    return b.derive_row(b.coerce_row(R(**kw)), today, b.Fx())


def fake_modules():
    """Stand-ins for ipo_src_*: same SOURCE / SUB_SOURCES ids as the fixture snapshots' feeds."""
    mods = {}
    for sid, snap in SNAPS.items():
        feeds = [{k: fd.get(k) for k in ("id", "name", "url", "kind", "markets", "note")} for fd in snap["feeds"]]
        m = types.SimpleNamespace(SOURCE=feeds[0])
        if len(feeds) > 1:
            m.SUB_SOURCES = tuple(feeds[1:]) if snap["feeds"][0].get("umbrella") else tuple(feeds)
        mods[f"ipo_src_{snap['module']}"] = m
    return mods


def importer_for(mods):
    def imp(name):
        if name not in mods:
            raise ImportError(f"No module named {name!r}")
        return mods[name]
    return imp


class TmpData(unittest.TestCase):
    """Every test gets its own data/ipo directory and a clean FX cache."""

    def setUp(self):
        self._old_dir = ic.IPO_DIR
        self.tmp = Path(tempfile.mkdtemp(prefix="ipo_build_"))
        ic.set_data_dir(self.tmp / "ipo")
        ic.IPO_DIR.mkdir(parents=True)
        ic.FX_LIVE = False
        ic.reset_fx_cache()
        self.out = self.tmp / "web" / "ipo.json"

    def tearDown(self):
        ic.set_data_dir(self._old_dir)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def install(self, sid, snap=None, fetched_at=None, **over):
        snap = copy.deepcopy(snap if snap is not None else SNAPS[sid])
        payload = {"src": sid, "fetched_at": fetched_at or NOW.astimezone().isoformat(timespec="seconds"),
                   "status": "ok", "error": None, "n": len(snap.get("rows", [])), **snap, **over}
        ic.atomic_write_json(ic.snapshot_path(sid), payload)

    def install_all(self, **over):
        for sid in SNAPS:
            self.install(sid, **over)

    def build(self, **kw):
        kw.setdefault("today", TODAY)
        kw.setdefault("now", NOW)
        kw.setdefault("scan", scan_fixture)
        kw.setdefault("sleep", no_sleep)
        kw.setdefault("out_path", self.out)
        kw.setdefault("importer", importer_for(fake_modules()))
        return b.build(**kw)


# =========================================================================== merge
class TestNormName(unittest.TestCase):
    def test_suffixes_and_punctuation(self):
        self.assertEqual(b.norm_name("Acme Robotics, Inc."), b.norm_name("ACME ROBOTICS INC"))
        self.assertEqual(b.norm_name("HD Fire Protect Limited"), "hd fire protect")
        self.assertEqual(b.norm_name("Tonbo Imaging Ltd. IPO"), "tonbo imaging")
        self.assertEqual(b.norm_name("주식회사 디티에스"), "디티에스")
        self.assertEqual(b.norm_name("稜研科技股份有限公司"), "稜研科技")

    def test_holdings_and_group_are_kept(self):
        self.assertNotEqual(b.norm_name("Acme Holdings Inc"), b.norm_name("Acme Inc"))
        self.assertNotEqual(b.norm_name("Rise Smart Group Holdings Ltd"), b.norm_name("Rise Smart Ltd"))


class TestMerge(unittest.TestCase):
    def three(self):
        official = tag(R(id="us:ABC", sources=["sec"], issue_price=20.0, status="closed",
                         dates={"priced": "2026-10-12"}, urls={"official": "https://sec.example/abc"}), 0, "sec")
        calendar = tag(R(id="us:ABC-cal", sources=["nasdaq"], issue_price=21.0, price_lo=18.0, price_hi=20.0,
                         sector="Health Care", status="approved", lead_managers=["GS"],
                         dates={"filed": "2026-09-01", "priced": "2026-10-11"}, shares_offered=5_000_000,
                         shares_incl_shoe=True), 1, "nasdaq")
        tracker = tag(R(id="us:abc-trk", sources=["trk"], issue_price=22.0, lot_size=100, sector="Financials",
                        lead_managers=["GS", "MS"], urls={"tracker": "https://trk.example/abc"},
                        demand={"oversub_x": 12.0, "source": "trk"}), 2, "trk")
        return official, calendar, tracker

    def test_precedence_official_calendar_tracker(self):
        o, c, t = self.three()
        out = b.merge_rows([t, c, o])                       # worst source first: order must not matter
        self.assertEqual(len(out), 1)
        m = out[0]
        self.assertEqual(m["id"], "us:ABC")                 # the official row is the base
        self.assertEqual(m["issue_price"], 20.0)            # official 20 beats calendar 21 and tracker 22
        self.assertEqual(m["status"], "closed")
        self.assertEqual((m["price_lo"], m["price_hi"]), (18.0, 20.0))      # blank filled by the calendar
        self.assertEqual(m["sector"], "Health Care")        # "Other" is a blank; calendar beats tracker
        self.assertEqual(m["lot_size"], 100)                # only the tracker had it
        self.assertEqual(m["shares_offered"], 5_000_000)
        self.assertTrue(m["shares_incl_shoe"])              # the flag travels with the share count
        self.assertEqual(m["dates"]["priced"], "2026-10-12")    # official date kept
        self.assertEqual(m["dates"]["filed"], "2026-09-01")     # union of the dates ladder
        self.assertEqual(m["urls"], {"official": "https://sec.example/abc", "tracker": "https://trk.example/abc"})
        self.assertEqual(m["lead_managers"], ["GS", "MS"])
        self.assertEqual(m["sources"], ["sec", "nasdaq", "trk"])
        self.assertEqual(m["demand"]["oversub_x"], 12.0)

    def test_nested_objects_fill_per_key(self):
        a = tag(R(id="in:X", market="India", cc="IN", ticker="X", sources=["nse"],
                  sub={"total": 48.6, "qib": None, "source": "NSE"}), 0, "nse")
        t = tag(R(id="in:x2", market="India", cc="IN", ticker="X", sources=["ig"],
                  sub={"total": 50.0, "qib": 72.1, "retail": 18.9, "source": "InvestorGain"},
                  gmp={"value": 85.0, "source": "InvestorGain"}), 2, "ig")
        m = b.merge_rows([t, a])[0]
        self.assertEqual(m["sub"]["total"], 48.6)           # official subscription wins
        self.assertEqual(m["sub"]["source"], "NSE")
        self.assertEqual(m["sub"]["qib"], 72.1)             # its blank is filled
        self.assertEqual(m["gmp"]["value"], 85.0)

    def test_keys(self):
        a = lambda **kw: tag(R(**kw), 1, "A")               # noqa: E731
        z = lambda **kw: tag(R(**kw), 2, "Z")               # noqa: E731
        # (market, ticker) across snapshots, names differ
        self.assertEqual(len(b.merge_rows([a(id="1", name="Acme Robotics"), z(id="2", name="ACME ROBOT CO")])), 1)
        # (market, normalised name) when one side has no ticker
        self.assertEqual(len(b.merge_rows([a(id="1"), z(id="2", ticker=None, name="ACME ROBOTICS INC")])), 1)
        # same name, two different tickers = two deals
        self.assertEqual(len(b.merge_rows([a(id="1", ticker="ABC"), z(id="2", ticker="ABCU")])), 2)
        # same ticker in another market = another deal
        self.assertEqual(len(b.merge_rows([a(id="1"), z(id="2", market="India", cc="IN")])), 2)
        # inside ONE snapshot the module has already deduplicated: same name stays two rows...
        self.assertEqual(len(b.merge_rows([a(id="1", ticker=None), a(id="2", ticker=None)])), 2)
        # ...but one id is one row, always
        self.assertEqual(len(b.merge_rows([a(id="1", ticker=None), a(id="1", ticker=None, lot_size=5)])), 1)

    def test_same_rank_keeps_input_order(self):
        first = tag(R(id="1", issue_price=10.0), 1, "A")
        second = tag(R(id="2", issue_price=11.0), 1, "B")
        self.assertEqual(b.merge_rows([first, second])[0]["issue_price"], 10.0)


# =========================================================================== derive
class TestDerive(unittest.TestCase):
    def setUp(self):
        ic.FX_LIVE = False
        ic.reset_fx_cache()

    def test_deal_size_issue_price_and_usd(self):
        r = ready(id="in:X", market="India", cc="IN", exchange="NSE", currency="INR", ticker="X",
                  shares_offered=1_000_000, issue_price=289.0, price_lo=275.0, price_hi=289.0)
        self.assertEqual(r["deal_size_lc"], 289_000_000.0)                  # shares x ISSUE price
        self.assertAlmostEqual(r["deal_size_usd"], 289_000_000 / INR_TABLE, places=2)   # table FX
        self.assertEqual(r["size_bucket"], "micro")                          # $3.4M

    def test_deal_size_band_midpoint_until_priced(self):
        r = ready(shares_offered=10_000_000, price_lo=17.0, price_hi=19.0)
        self.assertEqual(r["deal_size_lc"], 180_000_000.0)                  # 10M x (17+19)/2
        self.assertEqual(r["deal_size_usd"], 180_000_000.0)
        self.assertEqual(r["size_bucket"], "small")
        self.assertEqual(ready(shares_offered=10, price_hi=19.0)["deal_size_lc"], 190.0)   # one end only

    def test_source_figures_are_kept(self):
        r = ready(shares_offered=10_000_000, issue_price=10.0, deal_size_lc=250_000_000.0, deal_size_usd=1.2e9)
        self.assertEqual((r["deal_size_lc"], r["deal_size_usd"], r["size_bucket"]), (250_000_000.0, 1.2e9, "large"))
        r = ready(id="hk:1", market="Hong Kong", cc="HK", exchange="HKEX", currency="HKD", ticker="1",
                  deal_size_usd=1_000_000.0)
        self.assertAlmostEqual(r["deal_size_lc"], 7_800_000.0)              # USD given, local derived

    def test_size_buckets(self):
        for usd, want in ((49e6, "micro"), (50e6, "small"), (250e6, "mid"), (1e9, "large"), (5e9, "mega")):
            self.assertEqual(ready(deal_size_usd=usd, deal_size_lc=usd)["size_bucket"], want)
        self.assertIsNone(ready()["size_bucket"])

    def test_status_from_dates_when_missing(self):
        d = {"open": "2026-10-10", "close": "2026-10-14", "allot": "2026-10-16", "list": "2026-10-20"}
        self.assertEqual(ready(dates=d)["status"], "open")
        self.assertEqual(ready(dates=d, today="2026-10-15")["status"], "closed")
        self.assertEqual(ready(dates=d, today="2026-10-21")["status"], "listed")
        self.assertEqual(ready()["status"], "filed")                          # nothing known
        self.assertEqual(ready(status="approved", dates=d)["status"], "open")   # dates advance a stale status
        self.assertEqual(ready(status="withdrawn", dates=d)["status"], "withdrawn")  # terminal kept

    def test_next_event_is_the_nearest_future_date(self):
        d = {"open": "2026-10-10", "close": "2026-10-14", "allot": "2026-10-16", "list": "2026-10-20",
             "lockup": "2027-04-18"}
        self.assertEqual(ready(dates=d)["next_event"], {"what": "close", "date": "2026-10-14"})
        self.assertEqual(ready(dates=d, today="2026-10-15")["next_event"], {"what": "allot", "date": "2026-10-16"})
        self.assertEqual(ready(dates=d, today="2026-10-21")["next_event"], {"what": "lockup", "date": "2027-04-18"})
        self.assertEqual(ready(dates={"priced": "2026-10-14"})["next_event"], {"what": "price", "date": "2026-10-14"})
        self.assertIsNone(ready(dates={"list": "2026-10-01"})["next_event"])
        self.assertIsNone(ready(status="withdrawn", dates=d)["next_event"])
        stale = R(dates=d, next_event={"what": "open", "date": "2026-10-10"})     # a source's own, now past
        self.assertEqual(b.derive_row(b.coerce_row(stale), TODAY, b.Fx())["next_event"]["what"], "close")

    def test_range_pos(self):
        band = dict(price_lo=17.0, price_hi=19.0)
        self.assertEqual(ready(issue_price=20.0, **band)["range_pos"], "above")
        self.assertEqual(ready(issue_price=19.0, **band)["range_pos"], "within")
        self.assertEqual(ready(issue_price=16.5, **band)["range_pos"], "below")
        self.assertIsNone(ready(**band)["range_pos"])                               # not priced
        self.assertIsNone(ready(issue_price=10.0, price_lo=10.0, price_hi=10.0)["range_pos"])   # fixed price
        self.assertEqual(ready(issue_price=20.0, range_pos="within", **band)["range_pos"], "within")  # source kept

    def test_gmp_pct_and_estimated_listing_price(self):
        r = ready(id="in:HD", market="India", cc="IN", currency="INR", exchange="NSE", ticker="HD",
                  price_lo=275.0, price_hi=289.0, gmp={"value": 85.0, "source": "InvestorGain", "asof": "x"})
        self.assertEqual(r["gmp"]["pct"], 29.41)            # 85 / 289 x 100
        self.assertEqual(r["gmp"]["est_list_price"], 374.0)
        self.assertEqual(r["gmp"]["trend"], [])             # contract key always present
        kept = ready(price_hi=289.0, gmp={"value": 85.0, "pct": 31.0, "est_list_price": 370.0})
        self.assertEqual((kept["gmp"]["pct"], kept["gmp"]["est_list_price"]), (31.0, 370.0))

    def test_pre_listing_premium_and_lot_cost(self):
        r = ready(id="tw:7812", market="Taiwan", cc="TW", currency="TWD", exchange="TWSE", ticker="7812",
                  issue_price=60.0, lot_size=1000, pre_price={"value": 97.5, "source": "TPEx ESB"})
        self.assertEqual(r["pre_price"]["prem_pct"], 62.5)
        self.assertEqual(r["lot_cost_lc"], 60_000.0)
        self.assertEqual(ready(lot_size=51, price_lo=275.0, price_hi=289.0)["lot_cost_lc"], 14_739.0)  # top of band
        self.assertIsNone(ready(pre_price={"value": 97.5})["pre_price"]["prem_pct"])      # no offer price yet

    def test_next_event_skips_the_steps_the_status_has_passed(self):
        d = {"open": TODAY, "close": "2026-10-15", "allot": "2026-10-16", "list": "2026-10-21"}
        r = ready(id="in:HDFIRE", market="India", cc="IN", currency="INR", exchange="NSE", status="open", dates=d)
        self.assertEqual(r["next_event"], {"what": "close", "date": "2026-10-15"})        # not "open · today"
        ahead = ready(status="approved", dates={"open": "2026-10-14", "close": "2026-10-16"})
        self.assertEqual(ahead["next_event"], {"what": "open", "date": "2026-10-14"})
        paid = ready(id="kr:n1", market="Korea", cc="KR", currency="KRW", exchange="KRX", status="allotted",
                     dates={"open": "2026-10-07", "close": "2026-10-08", "allot": TODAY, "list": "2026-10-20"})
        self.assertEqual(paid["next_event"], {"what": "list", "date": "2026-10-20"})
        lottery = ready(id="cn:301718", market="China", cc="CN", currency="CNY", exchange="SZSE", ticker="301718",
                        status="allotted", dates={"open": "2026-10-09", "close": "2026-10-09", "allot": TODAY})
        self.assertEqual(lottery["next_event"], {"what": "allot", "date": TODAY})         # nothing later known: kept
        last_day = ready(status="open", dates={"open": "2026-10-12", "close": TODAY, "list": "2026-10-22"})
        self.assertEqual(last_day["next_event"], {"what": "close", "date": TODAY})        # closing today IS the event
        self.assertIsNone(ready(status="withdrawn", dates={"filed": "2026-08-01", "list": "2026-10-20"})["next_event"])

    def test_tv_symbol(self):
        hk = ready(id="hk:02636", market="Hong Kong", cc="HK", currency="HKD", exchange="HKEX", ticker="02636")
        self.assertEqual(hk["tv_symbol"], "HKEX:2636")
        self.assertEqual(ready(id="jp:660A", market="Japan", cc="JP", exchange="TSE", ticker="660A")["tv_symbol"],
                         "TSE:660A")
        self.assertEqual(ready()["tv_symbol"], "NASDAQ:ABC")
        self.assertEqual(ready(tv_symbol="NYSE:XYZ")["tv_symbol"], "NYSE:XYZ")            # source's own kept
        self.assertEqual(ready(market="India", cc="IN", exchange="BSE", ticker="SMECO")["tv_symbol"], "BSE:SMECO")
        # Eastmoney writes the Beijing exchange as "BSE" — TradingView's BSE is Bombay
        self.assertIsNone(ready(id="cn:920296", market="China", cc="CN", exchange="BSE", ticker="920296")["tv_symbol"])
        # ...and ipo_src_cn writes it as "BJSE", which has no TradingView prefix at all
        self.assertIsNone(ready(id="cn:920296", market="China", cc="CN", exchange="BJSE", ticker="920296")["tv_symbol"])
        self.assertIsNone(ready(ticker=None)["tv_symbol"])
        # NYSE SPAC units carry a dot on TradingView; Nasdaq units and ordinary NYSE tickers do not
        spac = dict(name="Haymaker Acquisition Corp", is_spac=True)
        self.assertEqual(ready(ticker="HYACU", exchange="NYSE", tv_symbol="NYSE:HYACU", **spac)["tv_symbol"], "NYSE:HYAC.U")
        self.assertEqual(ready(ticker="PAXGU", exchange="NASDAQ", **spac)["tv_symbol"], "NASDAQ:PAXGU")
        self.assertEqual(ready(ticker="CCU", exchange="NYSE", name="Compania Cervecerias")["tv_symbol"], "NYSE:CCU")

    def test_market_currency_spac_and_id_defaults(self):
        r = b.derive_row(b.coerce_row(ic.new_row(name="Pine Tree Acquisition Corp.", cc="US", ticker="PAXGU",
                                                 sources=["nasdaq"])), TODAY, b.Fx())
        self.assertEqual((r["market"], r["currency"], r["id"]), ("United States", "USD", "us:PAXGU"))
        self.assertTrue(r["is_spac"])
        self.assertEqual(r["sector"], "Financials")
        self.assertEqual(r["date_precision"], "tbd")

    def test_coerce_repairs_types_and_drops_forbidden_keys(self):
        raw = R(shares_offered=5_000_000.0, lot_size="100", price_hi="289", issue_price=float("nan"),
                sector="Biotech", range_pos="Above", lead_managers="Goldman", is_spac=1,
                gmp={"value": "85", "source": "InvestorGain", "asof": "2026-10-13T09:02:00+05:30",
                     "fair_value": 400, "analyst_rating": "buy", "operating_note": "kept"})
        raw["_cik"] = "0001"                                # a private working key
        raw["upside"] = 30
        notes = []
        r = b.coerce_row(raw, notes)
        self.assertEqual(set(r), set(ic.ROW_KEYS))
        self.assertEqual((r["shares_offered"], r["lot_size"], r["price_hi"], r["issue_price"]),
                         (5_000_000, 100, 289.0, None))
        self.assertIsInstance(r["shares_offered"], int)
        self.assertEqual((r["sector"], r["range_pos"], r["lead_managers"], r["is_spac"]),
                         ("Other", None, ["Goldman"], True))
        self.assertEqual(r["gmp"]["value"], 85.0)
        self.assertNotIn("fair_value", r["gmp"])
        self.assertNotIn("analyst_rating", r["gmp"])
        self.assertIn("operating_note", r["gmp"])           # "operating" is not "rating"
        self.assertTrue(notes)
        self.assertEqual(b.row_problems(b.derive_row(r, TODAY, b.Fx())), [])

    def test_coerce_and_merge_carry_the_english_name(self):
        v1 = R(id="tw:7812", name="稜研科技*-創")
        del v1["name_en"]                                   # a snapshot row saved before the key existed
        self.assertIsNone(b.coerce_row(v1)["name_en"])
        self.assertEqual(list(b.coerce_row(v1)), list(ic.ROW_KEYS))
        self.assertIsNone(b.coerce_row(R(name_en="   "))["name_en"])
        self.assertEqual(b.coerce_row(R(name_en="TMYTEK"))["name_en"], "TMYTEK")
        self.assertIsNone(b.coerce_row(R(name_en=7812))["name_en"])      # a number is a ticker, not a name

    def test_name_en_is_a_company_name_or_nothing(self):
        """Verification pass: whatever a source writes into name_en, the file only ever carries a
        display name — never a placeholder, a bare code, the exchange, or str() of a non-string."""
        row = R(id="kr:n1", name="엠에스바이오", ticker="0013Y0", market="Korea", cc="KR", exchange="KRX",
                currency="KRW")
        for junk in ("N/A", "n/a", "NA", "-", "\u2014", "\uff0d", "none", "NULL", "TBD", "unknown", "?", "   ",
                     "", "7812", "0013Y0", "0013y0", "KRX:0013Y0", "KRX", "엠에스바이오", "한글만", 7812, 0, True,
                     ["MS Bio"], {"en": "MS Bio"}, 12.5):
            self.assertIsNone(b.coerce_row(dict(row, name_en=junk))["name_en"], repr(junk))
            self.assertIsNone(b.clean_name_en(junk, row), repr(junk))
        for good, want in (("MS BIO Co., Ltd.", "MS BIO Co., Ltd."), ("  KNS,   Inc. ", "KNS, Inc."),
                           ("GS", "GS"), ("L\u2019Or\u00e9al", "L\u2019Or\u00e9al"), ("H2U", "H2U")):
            self.assertEqual(b.coerce_row(dict(row, name_en=good))["name_en"], want, good)
        self.assertEqual(len(b.clean_name_en("Very Long Name " * 20)), 79)
        same = R(id="tw:7689", name="CLIMAX", name_en="CLIMAX", ticker="7689", market="Taiwan", cc="TW")
        self.assertIsNone(b.coerce_row(same)["name_en"])                 # the same text twice adds nothing
        self.assertEqual(b.row_problems(b.derive_row(b.coerce_row(dict(row, name_en="N/A")), TODAY, b.Fx())), [])
        # merge: the better source keeps its own name_en, a blank is filled from the other one
        off = tag(R(id="kr:n1", name="마더스제약", market="Korea", cc="KR", sources=["kind"]), 0, "kind")
        trk = tag(R(id="kr:n1", name="마더스제약", name_en="MOTHER'S PHARMACEUTICA Co., Ltd.", market="Korea", cc="KR",
                    sources=["kr38"]), 2, "kr38")
        self.assertEqual(b.merge_rows([trk, off])[0]["name_en"], "MOTHER'S PHARMACEUTICA Co., Ltd.")
        off2 = tag(R(id="kr:n1", name="마더스제약", name_en="Official Name", market="Korea", cc="KR", sources=["kind"]),
                   0, "kind")
        self.assertEqual(b.merge_rows([trk, off2])[0]["name_en"], "Official Name")


# =========================================================================== TradingView
class TestTvSector(unittest.TestCase):
    def test_all_twenty_tv_sectors_map(self):
        names = ["Technology Services", "Electronic Technology", "Health Technology", "Finance", "Consumer Durables",
                 "Retail Trade", "Utilities", "Energy Minerals", "Non-Energy Minerals", "Process Industries",
                 "Producer Manufacturing", "Transportation", "Communications", "Commercial Services",
                 "Industrial Services", "Distribution Services", "Consumer Services", "Consumer Non-Durables",
                 "Health Services", "Miscellaneous"]
        for n in names:
            self.assertIn(b.tv_gics(n), ic.SECTORS, n)
        self.assertEqual({b.tv_gics(n) for n in names} - {"Other"}, set(ic.GICS11) - {"Real Estate"})
        self.assertEqual(b.tv_gics("Miscellaneous"), "Other")
        self.assertEqual(b.tv_gics(None), "Other")
        self.assertEqual(b.tv_gics("Not A Sector"), "Other")

    def test_industry_exceptions(self):
        self.assertEqual(b.tv_gics("Finance", "Real Estate Investment Trusts"), "Real Estate")
        self.assertEqual(b.tv_gics("Finance", "Regional Banks"), "Financials")
        self.assertEqual(b.tv_gics("Electronic Technology", "Aerospace & Defense"), "Industrials")
        self.assertEqual(b.tv_gics("Industrial Services", "Oilfield Services/Equipment"), "Energy")
        self.assertEqual(b.tv_gics("Retail Trade", "Food Retail"), "Consumer Staples")
        self.assertEqual(b.tv_gics("Consumer Services", "Movies/Entertainment"), "Communication Services")
        self.assertEqual(b.tv_gics("Consumer Non-Durables", "Apparel/Footwear"), "Consumer Discretionary")

    def test_real_scanner_rows(self):
        want = {"NASDAQ:RTSN": "Health Care", "NASDAQ:PAXGU": "Financials", "NASDAQ:CHWM": "Materials",
                "NSE:RKFAL": "Consumer Discretionary", "NSE:EVENTIONS": "Industrials",
                "HKEX:1256": "Information Technology", "TSE:646A": "Materials",
                "TSE:634A": "Information Technology", "TWSE:2237": "Consumer Discretionary"}
        for sym, sec in want.items():
            self.assertEqual(b.tv_gics(TV[sym]["sector"], TV[sym]["industry"]), sec, sym)


class TestBarDay(unittest.TestCase):
    def test_real_rows_at_capture_time(self):
        # 15:15 SGT: New York asleep (Monday's bar), Tokyo/Seoul/Taipei closed, HK/China/India trading
        self.assertEqual(b._bar_day("NASDAQ:RTSN", TV["NASDAQ:RTSN"], NOW), ("2026-10-12", True))
        self.assertEqual(b._bar_day("TSE:646A", TV["TSE:646A"], NOW), ("2026-10-13", True))
        self.assertEqual(b._bar_day("KRX:005930", TV["KRX:005930"], NOW), ("2026-10-13", True))
        self.assertEqual(b._bar_day("TWSE:7812", TV["TWSE:7812"], NOW), ("2026-10-13", True))
        self.assertEqual(b._bar_day("SZSE:301660", TV["SZSE:301660"], NOW), ("2026-10-13", False))
        self.assertEqual(b._bar_day("HKEX:1256", TV["HKEX:1256"], NOW), ("2026-10-13", False))
        self.assertEqual(b._bar_day("NSE:RKFAL", TV["NSE:RKFAL"], NOW), ("2026-10-13", False))

    def test_lunch_break_and_feed_delay_are_not_final(self):
        tokyo = dict(TV["TSE:646A"])                        # out_of_session, delayed_streaming_1200
        lunch = dt.datetime(2026, 10, 13, 3, 0, tzinfo=dt.timezone.utc)         # 12:00 JST
        self.assertEqual(b._bar_day("TSE:646A", tokyo, lunch), ("2026-10-13", False))
        just_closed = dt.datetime(2026, 10, 13, 6, 55, tzinfo=dt.timezone.utc)  # 15:55 JST < 15:30 + 20 + 15 min
        self.assertEqual(b._bar_day("TSE:646A", tokyo, just_closed), ("2026-10-13", False))
        settled = dt.datetime(2026, 10, 13, 7, 6, tzinfo=dt.timezone.utc)       # 16:06 JST
        self.assertEqual(b._bar_day("TSE:646A", tokyo, settled), ("2026-10-13", True))

    def test_next_morning_and_fallbacks(self):
        morning = dt.datetime(2026, 10, 13, 22, 30, tzinfo=dt.timezone.utc)     # 06:30 SGT on the 14th
        self.assertEqual(b._bar_day("SZSE:301660", TV["SZSE:301660"], morning), ("2026-10-13", True))
        no_tz = {k: v for k, v in TV["TSE:646A"].items() if k != "timezone"}     # zone from the exchange prefix
        self.assertEqual(b._bar_day("TSE:646A", no_tz, NOW), ("2026-10-13", True))
        self.assertEqual(b._bar_day("TSE:646A", {"close": 207}, NOW), (None, False))
        self.assertEqual(b._bar_day("TSE:646A", {"time": None, "close": 207}, NOW), (None, False))


class TestDay1Rule(unittest.TestCase):
    def test_listing_day_bar_must_be_final(self):
        d = {"close": 41.5, "open": 45.0, "change_abs": None}
        self.assertEqual(b.day1_from_bar("2026-10-13", "2026-10-13", True, d)["close"], 41.5)
        self.assertEqual(b.day1_from_bar("2026-10-13", "2026-10-13", True, d)["open"], 45.0)
        self.assertIsNone(b.day1_from_bar("2026-10-13", "2026-10-13", False, d))    # part-day print: never

    def test_next_session_gives_the_previous_close(self):
        # real row: RTSN listed Fri 9 Oct; Monday's bar 11.32, change +0.79 -> Friday closed at 10.53
        got = b.day1_from_bar("2026-10-09", "2026-10-12", True, TV["NASDAQ:RTSN"])
        self.assertEqual((got["close"], got["open"], got["how"]), (10.53, None, "previous close"))
        # also while that next session is still trading (Tokyo has reopened before the nightly run)
        live = {"close": 2700.0, "change_abs": -100.0}
        self.assertEqual(b.day1_from_bar("2026-10-13", "2026-10-14", False, live)["close"], 2800.0)

    def test_no_capture_once_a_session_may_lie_between(self):
        d = {"close": 5.185, "change_abs": -0.015}
        self.assertIsNone(b.day1_from_bar("2026-10-01", "2026-10-12", True, d))      # days later
        self.assertIsNone(b.day1_from_bar("2026-10-08", "2026-10-12", True, d))      # Thu -> Mon: Friday between
        self.assertIsNone(b.day1_from_bar("2026-10-13", "2026-10-12", True, d))      # bar before the listing
        self.assertIsNone(b.day1_from_bar(None, "2026-10-12", True, d))
        self.assertIsNone(b.day1_from_bar("2026-10-12", None, False, d))
        self.assertIsNone(b.day1_from_bar("2026-10-12", "2026-10-12", True, {"close": None}))

    def test_first_bar_when_the_source_date_is_a_day_off(self):
        first = {"close": 39.0, "open": 45.0, "change_abs": None}                  # null change = first bar ever
        self.assertEqual(b.day1_from_bar("2026-10-12", "2026-10-13", True, first)["how"], "first bar")
        self.assertIsNone(b.day1_from_bar("2026-10-12", "2026-10-13", False, first))
        self.assertIsNone(b.day1_from_bar("2026-10-01", "2026-10-13", True, first))  # too far from the date
        self.assertIsNone(b.day1_from_bar("2026-10-12", "2026-10-13", True, {"close": 39.0}))  # column not served


class TestTvPass(TmpData):
    def rows(self):
        us = dict(dates={"priced": "2026-10-08", "list": "2026-10-09"}, status="listed", shares_offered=2_500_000)
        return [
            ready(id="us:RTSN", name="Retension Pharmaceuticals", ticker="RTSN", issue_price=12.0, **us),
            ready(id="us:PAXGU", name="Pine Tree Acquisition Corp.", ticker="PAXGU", issue_price=10.0, is_spac=True,
                  sector="Financials", dates={"list": "2026-10-06"}, status="listed"),
            ready(id="us:CHWM", name="Chilwa Minerals", ticker="CHWM", issue_price=5.6,
                  dates={"list": "2026-10-01"}, status="listed", industry="Mining (source text)"),
            ready(id="cn:301660", name="CanSemi", ticker="301660", market="China", cc="CN", exchange="SZSE",
                  currency="CNY", issue_price=12.01, dates={"open": "2026-09-29", "list": "2026-10-13"}),
            ready(id="us:ZZZZQQ", name="Not On TradingView Yet", ticker="ZZZZQQ", issue_price=8.0,
                  dates={"list": "2026-10-12"}, status="listed"),
            ready(id="us:SOON", name="Lists Next Week", ticker="TRXB", price_lo=13.0, price_hi=15.0,
                  dates={"list": "2026-10-20"}, status="approved"),
        ]

    def test_prices_returns_sector_and_cap(self):
        rows, day1 = self.rows(), {}
        info = b.tv_pass(rows, TODAY, b.Fx(), scan=scan_fixture, now=NOW, day1=day1, sleep=no_sleep)
        r = {x["id"]: x for x in rows}
        L = r["us:RTSN"]["listing"]
        self.assertEqual((L["last"], L["last_asof"]), (11.32, "2026-10-12"))        # the bar's own session date
        self.assertEqual(L["since_ret"], -5.67)                                     # (11.32 / 12 - 1) x 100, percent
        self.assertEqual(set(L), set(b.NESTED["listing"]))
        self.assertEqual((r["us:RTSN"]["sector"], r["us:RTSN"]["industry"]), ("Health Care", "Pharmaceuticals: Major"))
        # market cap restated at the issue price: scanner cap (USD) x 12 / 11.32
        self.assertAlmostEqual(r["us:RTSN"]["mcap_usd"], 89219698.024691 * 12.0 / 11.32, places=0)
        self.assertEqual(r["us:PAXGU"]["sector"], "Financials")                     # a SPAC stays a SPAC
        self.assertEqual(r["us:PAXGU"]["listing"]["since_ret"], 0.0)
        self.assertEqual(r["us:CHWM"]["sector"], "Materials")
        self.assertEqual(r["us:CHWM"]["industry"], "Mining (source text)")          # source industry kept
        self.assertEqual(r["cn:301660"]["status"], "listed")                        # list date is today
        self.assertEqual(r["cn:301660"]["listing"]["last_asof"], "2026-10-13")
        self.assertEqual(r["cn:301660"]["listing"]["since_ret"], round((39 / 12.01 - 1) * 100, 2))
        self.assertIsNone(r["cn:301660"]["mcap_usd"])                               # scanner had no cap yet
        self.assertIsNone(r["us:ZZZZQQ"]["listing"])                                # unknown symbol: no price, no error
        self.assertIsNone(r["us:SOON"]["listing"])                                  # not listed: never asked
        self.assertEqual((info["asked"], info["priced"], info["implausible"]), (5, 4, 0))
        # day-1: RTSN via Monday's previous close; the China deal is mid-session on its first day -> nothing
        self.assertEqual(day1["us:RTSN"]["close"], 10.53)
        self.assertNotIn("cn:301660", day1)
        self.assertNotIn("us:CHWM", day1)
        self.assertNotIn("us:PAXGU", day1)                                          # Tue -> Mon: sessions between
        self.assertEqual(info["captured"], 1)

    def test_cap_guard_and_implausible_return(self):
        big = ready(id="us:RTSN", ticker="RTSN", issue_price=12.0, dates={"list": "2026-10-09"}, status="listed",
                    deal_size_usd=500e6, deal_size_lc=500e6)       # deal larger than the cap -> cap is not ours
        bad = ready(id="us:TRXB", ticker="TRXB", issue_price=0.01, dates={"list": "2026-10-09"}, status="listed")
        info = b.tv_pass([big, bad], TODAY, b.Fx(), scan=scan_fixture, now=NOW, day1={}, sleep=no_sleep)
        self.assertIsNone(big["mcap_usd"])
        self.assertEqual(big["listing"]["last"], 11.32)
        self.assertIsNone(bad["listing"])                          # +140,200% = wrong symbol or unit: show nothing
        self.assertEqual(info["implausible"], 1)

    # ---- v1.1: English display names
    def _named(self, **kw):
        base = dict(market="China", cc="CN", exchange="SZSE", currency="CNY", issue_price=12.01,
                    dates={"list": "2026-10-13"}, status="listed", sources=["eastmoney"])
        base.update(kw)
        return ready(**base)

    def test_english_name_from_the_scanner_description(self):
        rows = [
            self._named(id="cn:301660", name="粤芯半导体", ticker="301660"),
            self._named(id="tw:7812", name="稜研科技*-創", name_en="TMYTEK", ticker="7812", market="Taiwan", cc="TW",
                        exchange="TWSE", currency="TWD", issue_price=60.0, dates={"list": "2026-09-22"},
                        sources=["twse"]),
            self._named(id="tw:2237", name="華德動能-創", ticker="2237", market="Taiwan", cc="TW", exchange="TWSE",
                        currency="TWD", issue_price=30.0, dates={"list": "2026-09-22"}, sources=["twse"]),
            self._named(id="kr:n1", name="삼성전자", ticker="005930", market="Korea", cc="KR", exchange="KRX",
                        currency="KRW", issue_price=200000.0, dates={"list": "2026-10-01"}, sources=["kr38"]),
            ready(id="us:RTSN", name="Retension Pharmaceuticals", ticker="RTSN", issue_price=12.0,
                  dates={"list": "2026-10-09"}, status="listed"),
            self._named(id="cn:001246", name="力勤资源 Lygend", ticker="001246", issue_price=20.0),     # has Latin
            self._named(id="cn:688001", name="华兴源创", ticker="688001", exchange="SSE", issue_price=24.0,
                        dates={"list": "2026-10-20"}, status="approved"),                              # not listed
        ]
        info = b.tv_pass(rows, TODAY, b.Fx(), scan=scan_fixture, now=NOW, day1={}, sleep=no_sleep)
        r = {x["id"]: x for x in rows}
        self.assertEqual(r["cn:301660"]["name_en"], "CANSEMI TECHNOLOGY INC")
        self.assertEqual(r["cn:301660"]["name"], "粤芯半导体")                    # the native name stays the name
        self.assertEqual(r["tw:7812"]["name_en"], "TMYTEK")                         # a source's name is never replaced
        self.assertEqual(r["tw:2237"]["name_en"], "RAC Electric Vehicles Inc")
        self.assertEqual(r["kr:n1"]["name_en"], "Samsung Electronics Co., Ltd.")
        self.assertEqual(r["kr:n1"]["tv_symbol"], "KRX:005930")
        self.assertIsNone(r["us:RTSN"]["name_en"])                                  # already Latin: nothing to add
        # a mixed name is still not readable: it takes the English name too (verification pass)
        self.assertEqual(r["cn:001246"]["name_en"], "LYGEND RESOURCES & TECHNOLOGY CO")
        self.assertEqual(r["cn:001246"]["name"], "力勤资源 Lygend")
        self.assertIsNone(r["cn:688001"]["name_en"])                                # not listed: never asked
        self.assertEqual(info["named"], 4)
        self.assertTrue(all(b.row_problems(x) == [] for x in rows))

    def test_english_name_needs_latin_text_and_a_priced_bar(self):
        def scan(tickers, columns):
            out = scan_fixture(tickers, columns)
            for t, desc in (("SZSE:301660", "粤芯半导体技术股份有限公司"), ("SZSE:001246", "  ")):
                if t in out and "description" in columns:
                    out[t]["description"] = desc
            return out
        native = self._named(id="cn:301660", name="粤芯半导体", ticker="301660")
        blank = self._named(id="cn:001246", name="力勤资源", ticker="001246", issue_price=20.0)
        wrong = self._named(id="cn:688001", name="华兴源创", ticker="688001", exchange="SSE", issue_price=0.01)
        # lists today in New York, which has not opened: the scanner still shows Monday's bar
        early = ready(id="us:TRXB", name="测试公司", ticker="TRXB", issue_price=14.0, dates={"list": "2026-10-13"})
        info = b.tv_pass([native, blank, wrong, early], TODAY, b.Fx(), scan=scan, now=NOW, day1={}, sleep=no_sleep)
        self.assertEqual([x["name_en"] for x in (native, blank, wrong, early)], [None, None, None, None])
        self.assertIsNotNone(native["listing"])                     # priced, just not named
        self.assertEqual(info["implausible"], 1)                    # a symbol mismatch names nothing either
        self.assertEqual(info["prelisting"], 1)                     # nor does a bar from before the listing
        self.assertEqual(info.get("named", 0), 0)

    def test_latin_name(self):
        ok = {"Kweichow Moutai Co., Ltd.": "Kweichow Moutai Co., Ltd.", "  CANSEMI   TECHNOLOGY INC ": "CANSEMI TECHNOLOGY INC",
              "Société Générale S.A.": "Société Générale S.A.", "H2U Corp. Class A": "H2U Corp.",
              "L’Oréal — ADR": "L’Oréal — ADR",
              # the scanner names the share line: the class tag is not part of the company's name
              "HKC Corporation Limited Class A": "HKC Corporation Limited",
              "Beijing ESWIN Computing Technology Co., Ltd. Class H": "Beijing ESWIN Computing Technology Co., Ltd.",
              "First Class Travel Co": "First Class Travel Co", "Class Acts Ltd": "Class Acts Ltd"}
        for raw, want in ok.items():
            self.assertEqual(b.latin_name(raw), want, raw)
        for raw in (None, "", "   ", "삼성전자", "貴州茅台 Moutai", "ООО Ромашка Co", "7812", "A", "株式会社 ABC", 12.5):
            self.assertIsNone(b.latin_name(raw), repr(raw))
        self.assertEqual(len(b.latin_name("Very Long Name " * 20)), 79)       # capped at 80, no trailing space
        self.assertTrue(b.has_latin("KB스팩34호") and b.has_latin("大鵬科CLMX"))
        self.assertFalse(b.has_latin("文峰光电") or b.has_latin(None) or b.has_latin("7812"))

    def test_needs_english_is_about_the_script_not_about_a_latin_letter(self):
        for name in ("文峰光电", "엠에스바이오", "NH스팩34호", "KB스팩34호", "SK증권스팩14호", "大鵬科CLMX", "力勤资源 Lygend",
                     "株式会社 ABC", "ООО Ромашка"):
            self.assertTrue(b.needs_english(name), name)
        for name in ("KTE", "Acme Robotics, Inc.", "Soci\u00e9t\u00e9 G\u00e9n\u00e9rale S.A.", "L\u2019Or\u00e9al", "7812", "", None,
                     "GO Inc.", "H2U"):
            self.assertFalse(b.needs_english(name), repr(name))

    def test_a_korean_name_with_a_latin_prefix_takes_the_english_name(self):
        def scan(tickers, columns):
            return {t: {"close": 1903.0, "description": "NH Special Purpose Acquisition 34 Company",
                        "sector": "Finance", "industry": "Financial Conglomerates"} for t in tickers}
        spac = self._named(id="kr:n2312", name="NH스팩34호", ticker="0197V0", market="Korea", cc="KR", exchange="KRX",
                           currency="KRW", issue_price=2000.0, dates={"list": "2026-09-30"}, is_spac=True,
                           sources=["kr38"])
        latin = self._named(id="kr:name-kte", name="KTE", ticker="123450", market="Korea", cc="KR", exchange="KRX",
                            currency="KRW", issue_price=2000.0, dates={"list": "2026-09-30"}, sources=["kr38"])
        b.tv_pass([spac, latin], TODAY, b.Fx(), scan=scan, now=NOW, day1={}, sleep=no_sleep)
        self.assertEqual((spac["name_en"], spac["name"]), ("NH Special Purpose Acquisition 34 Company", "NH스팩34호"))
        self.assertIsNone(latin["name_en"])                                         # readable as it stands

    # ---- verification pass: names for rows TradingView knows before they list
    def _early(self, **kw):
        base = dict(market="Taiwan", cc="TW", exchange="TPEX", currency="TWD", status="approved",
                    dates={"approved": "2026-09-01"}, sources=["twse"])
        base.update(kw)
        return ready(**base)

    def test_names_for_rows_that_have_not_listed_yet(self):
        calls = []
        book = {"TPEX:7872": {"name": "7872", "description": "Green Solution Technology Co", "close": 45.0},
                "TPEX:7729": {"name": "7729", "description": "Steminent Biotherapeutics, Inc.", "close": 184.5},
                "KRX:0015M0": {"name": "0015M0", "description": "DTS Inc. (Korea)", "close": None},
                "TPEX:6467": {"name": "6467", "description": "TAHO Pharmaceuticals Ltd", "close": 228.0},
                "SZSE:301718": {"name": "301718", "description": "通则康威股份有限公司"},
                "NASDAQ:ABC": {"name": "ABC", "description": "Acme Robotics, Inc."}}

        def scan(tickers, columns):
            calls.append((list(tickers), list(columns)))
            return {t: {c: book[t].get(c) for c in columns} for t in tickers if t in book}
        rows = [
            self._early(id="tw:7872", name="登豐", ticker="7872"),                               # 興櫃, TPEx applicant
            self._early(id="tw:7729", name="仲恩生醫", ticker="7729", exchange="TWSE"),           # TWSE applicant: TV has
            self._early(id="tw:6467", name="泰合", ticker="6467", name_en="TAHO Pharma"),         # it under TPEX
            self._early(id="kr:n2326", name="디티에스(구.동양티에스)", ticker="0015M0", market="Korea", cc="KR",
                        exchange="KRX", currency="KRW", sources=["kr38"]),
            self._early(id="kr:n2345", name="아델", ticker="0181E0", market="Korea", cc="KR", exchange="KRX",
                        currency="KRW", sources=["kr38"]),                                      # TV does not know it
            self._early(id="cn:301718", name="通则康威", ticker="301718", market="China", cc="CN", exchange="SZSE",
                        currency="CNY", sources=["eastmoney"]),                                 # a non-Latin description
            self._early(id="cn:920296", name="文峰光电", ticker="920296", market="China", cc="CN", exchange="BJSE",
                        currency="CNY", sources=["eastmoney"]),                                 # no TradingView symbol
            ready(id="us:ABC", name="Acme Robotics, Inc.", ticker="ABC", status="approved"),    # readable as it is
        ]
        before = [{k: v for k, v in r.items() if k != "name_en"} for r in rows]
        notes = []
        self.assertEqual(b.tv_name_pass(rows, scan=scan, sleep=no_sleep, notes=notes), 3)
        r = {x["id"]: x for x in rows}
        self.assertEqual(r["tw:7872"]["name_en"], "Green Solution Technology Co")
        self.assertEqual(r["tw:7729"]["name_en"], "Steminent Biotherapeutics, Inc.")             # via the TPEX alias
        self.assertEqual(r["tw:7729"]["tv_symbol"], "TWSE:7729")                                 # the row's own symbol stays
        self.assertEqual(r["kr:n2326"]["name_en"], "DTS Inc. (Korea)")
        self.assertEqual(r["tw:6467"]["name_en"], "TAHO Pharma")                                 # a source's name is never replaced
        self.assertEqual([r[i]["name_en"] for i in ("kr:n2345", "cn:301718", "cn:920296", "us:ABC")], [None] * 4)
        # one call, the description alone, only for rows that need a name — and nothing else on a row moves:
        # no price, no listing block, no status, no sector from a pre-listing quote
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], ["name", "description"])
        self.assertEqual(calls[0][0], sorted(["TPEX:7872", "TWSE:7872", "TWSE:7729", "TPEX:7729", "KRX:0015M0",
                                              "KRX:0181E0", "SZSE:301718"]))
        self.assertEqual([{k: v for k, v in x.items() if k != "name_en"} for x in rows], before)
        self.assertTrue(all(x["listing"] is None and x["status"] == "approved" for x in rows))
        self.assertTrue(all(b.row_problems(x) == [] for x in rows))
        self.assertEqual(notes, [])
        # a LISTED row is tv_pass's to name (it needs a plausible post-listing bar: a reused ticker
        # would name another company) — this call never asks for it
        calls.clear()
        listed = self._early(id="tw:7872", name="登豐", ticker="7872", status="listed", dates={"list": "2026-10-09"})
        self.assertEqual(b.tv_name_pass([listed], scan=scan, sleep=no_sleep), 0)
        self.assertEqual((calls, listed["name_en"]), ([], None))
        # nothing to name: no call at all; a scanner error: no name, a note, no raise
        self.assertEqual(b.tv_name_pass([r["tw:6467"], r["us:ABC"], r["cn:920296"]], scan=scan, sleep=no_sleep), 0)
        self.assertEqual(calls, [])

        def down(tickers, columns):
            raise OSError("scanner down")
        fresh = self._early(id="tw:7872", name="登豐", ticker="7872")
        self.assertEqual(b.tv_name_pass([fresh], scan=down, sleep=no_sleep, notes=notes), 0)
        self.assertIsNone(fresh["name_en"])
        self.assertIn("name scan error", notes[0])

    def test_tradingview_parking_industry_does_not_replace_a_named_sector(self):
        """华润新能源 (a wind and solar generator, source industry "Electricity & heat supply" ->
        Utilities) read "Financials": TradingView files shells and listings it has not classified yet
        under Finance / Financial Conglomerates."""
        def scan(tickers, columns):
            return {t: {"close": 11.39, "description": "China Resources New Energy Holdings Co., Ltd. Class A",
                        "sector": "Finance", "industry": "Financial Conglomerates"} for t in tickers}
        named = self._named(id="cn:001248", name="华润新能源", ticker="001248", sector="Utilities",
                            industry="Electricity & heat supply", issue_price=10.0)
        blank = self._named(id="cn:001249", name="某某控股", ticker="001249", issue_price=10.0)       # no source sector
        fin = self._named(id="cn:001250", name="某某金融", ticker="001250", sector="Financials", issue_price=10.0)
        b.tv_pass([named, blank, fin], TODAY, b.Fx(), scan=scan, now=NOW, day1={}, sleep=no_sleep)
        self.assertEqual((named["sector"], named["industry"]), ("Utilities", "Electricity & heat supply"))
        self.assertEqual(named["listing"]["last"], 11.39)                           # priced all the same
        self.assertEqual(named["name_en"], "China Resources New Energy Holdings Co., Ltd.")
        self.assertEqual(blank["sector"], "Financials")                             # nothing better is known
        self.assertEqual(fin["sector"], "Financials")
        # any other TradingView industry still wins over the source's keyword guess, as before

        def scan2(tickers, columns):
            return {t: {"close": 11.39, "sector": "Producer Manufacturing", "industry": "Industrial Machinery"}
                    for t in tickers}
        other = self._named(id="cn:001251", name="某某机械", ticker="001251", sector="Utilities", issue_price=10.0)
        b.tv_pass([other], TODAY, b.Fx(), scan=scan2, now=NOW, day1={}, sleep=no_sleep)
        self.assertEqual(other["sector"], "Industrials")

    def test_bar_from_before_the_listing_is_not_a_post_listing_price(self):
        # lists today (so the dates call it listed) but New York has not opened: the scanner still
        # shows Monday's bar of whatever traded under that ticker
        today_lister = ready(id="us:TRXB", ticker="TRXB", issue_price=14.0, dates={"list": "2026-10-13"})
        info = b.tv_pass([today_lister], TODAY, b.Fx(), scan=scan_fixture, now=NOW, day1={}, sleep=no_sleep)
        self.assertEqual(today_lister["status"], "listed")
        self.assertIsNone(today_lister["listing"])
        self.assertEqual((info["priced"], info["prelisting"]), (0, 1))

    def test_flip_closed_to_listed_needs_a_bar_on_or_after_pricing(self):
        priced = ready(id="us:TRXB", ticker="TRXB", issue_price=14.0, status="closed", dates={"priced": "2026-10-12"})
        early = ready(id="us:RTSN", ticker="RTSN", issue_price=12.0, status="closed", dates={"priced": "2026-10-13"})
        info = b.tv_pass([priced, early], TODAY, b.Fx(), scan=scan_fixture, now=NOW, day1={}, sleep=no_sleep)
        self.assertEqual((priced["status"], priced["dates"]["list"], priced["date_precision"]),
                         ("listed", "2026-10-12", "day"))
        self.assertEqual(priced["listing"]["since_ret"], 0.21)
        self.assertEqual((early["status"], early["listing"]), ("allotted", None))    # bar is older than the pricing
        self.assertEqual(info["flipped"], 1)

    def test_capture_persist_backfill_and_never_overwrite(self):
        self.install("eastmoney")
        mods = importer_for({"ipo_src_cn": fake_modules()["ipo_src_cn"]})
        day_one = self.build(importer=mods)                                         # 15:15 SGT, first day, trading
        r = next(x for x in day_one["env"]["rows"] if x["id"] == "cn:301660")
        self.assertEqual(r["listing"]["last"], 39)
        self.assertIsNone(r["listing"]["day1_close"])
        self.assertFalse((ic.IPO_DIR / "day1.json").exists())

        def closed(tickers, columns):                                               # the nightly run after the close
            out = scan_fixture(tickers, columns)
            if "SZSE:301660" in out:
                out["SZSE:301660"].update(close=41.5, open=45.0, current_session="out_of_session")
            return out
        night = dt.datetime(2026, 10, 13, 22, 30, tzinfo=dt.timezone.utc)
        res = self.build(importer=mods, scan=closed, now=night, today="2026-10-14")
        r = next(x for x in res["env"]["rows"] if x["id"] == "cn:301660")
        self.assertEqual((r["listing"]["day1_close"], r["listing"]["open"]), (41.5, 45))
        self.assertEqual(r["listing"]["day1_ret"], round((41.5 / 12.01 - 1) * 100, 2))
        saved = json.loads((ic.IPO_DIR / "day1.json").read_text())
        self.assertEqual(saved["cn:301660"]["close"], 41.5)
        self.assertEqual(saved["cn:301660"]["date"], "2026-10-13")

        def later(tickers, columns):                                                # two days on: other prices
            out = scan_fixture(tickers, columns)
            if "SZSE:301660" in out:
                out["SZSE:301660"].update(close=30.0, open=31.0, change_abs=-2.0, time=1791855000 + 2 * 86400,
                                          current_session="out_of_session")
            return out
        res = self.build(importer=mods, scan=later, now=night + dt.timedelta(days=2), today="2026-10-16")
        r = next(x for x in res["env"]["rows"] if x["id"] == "cn:301660")
        self.assertEqual((r["listing"]["last"], r["listing"]["day1_close"]), (30, 41.5))     # capture untouched
        self.assertEqual(json.loads((ic.IPO_DIR / "day1.json").read_text())["cn:301660"]["close"], 41.5)

        res = self.build(importer=mods, use_tv=False, today="2026-10-16")           # no TradingView: file back-fills
        r = next(x for x in res["env"]["rows"] if x["id"] == "cn:301660")
        self.assertEqual(r["listing"]["day1_close"], 41.5)

    def test_day1_file_accepts_the_flat_form(self):
        ic.atomic_write_json(ic.IPO_DIR / "day1.json", {"us:RTSN": 10.53, "us:BAD": None, "us:X": {"close": 5.0}})
        self.assertEqual(b.load_day1(), {"us:RTSN": {"close": 10.53}, "us:X": {"close": 5.0}})
        row = ready(id="us:RTSN", ticker="RTSN", issue_price=12.0, dates={"list": "2026-10-09"}, status="listed")
        b.apply_day1([row], b.load_day1())
        self.assertEqual((row["listing"]["day1_close"], row["listing"]["day1_ret"]), (10.53, -12.25))

    def test_scan_error_falls_back_to_base_columns(self):
        calls = []

        def flaky(tickers, columns):
            calls.append(list(columns))
            if "time" in columns:
                raise OSError("HTTP Error 400: unknown field")
            return scan_fixture(tickers, columns)
        rows, day1 = self.rows(), {}
        info = b.tv_pass(rows, TODAY, b.Fx(), scan=flaky, now=NOW, day1=day1, sleep=no_sleep)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], b.TV_COLS)
        self.assertEqual(rows[0]["listing"]["last"], 11.32)
        self.assertEqual(rows[0]["listing"]["last_asof"], TODAY)       # no bar date without the session columns
        self.assertEqual(day1, {})                                      # and no day-1 claim either
        self.assertTrue(any("scan error" in n for n in info["notes"]))

    def test_scan_down_never_raises(self):
        def dead(tickers, columns):
            raise TimeoutError("timed out")
        rows = self.rows()
        info = b.tv_pass(rows, TODAY, b.Fx(), scan=dead, now=NOW, day1={}, sleep=no_sleep)
        self.assertEqual(info["priced"], 0)
        self.assertIsNone(rows[0]["listing"])

    def test_empty_reply_is_retried_and_chunks_stay_under_200(self):
        calls = []

        def throttled(tickers, columns):
            calls.append(len(tickers))
            return {} if len(calls) == 1 else {t: {"close": 1.0} for t in tickers}
        syms = [f"NASDAQ:S{i:03d}" for i in range(450)]
        notes = []
        got = b.tv_scan_all(syms, scan=throttled, sleep=no_sleep, notes=notes)
        self.assertEqual(calls, [200, 200, 200, 50])                    # first chunk asked twice
        self.assertEqual(len(got), 450)
        self.assertTrue(any("empty reply" in n for n in notes))


# =========================================================================== stats
class TestWindowWord(unittest.TestCase):
    def test_thresholds(self):
        w = b.window_word
        self.assertEqual(w(None, None, None), "n/a")
        self.assertEqual(w(4, 2.0, 70), "Quiet")            # 4/4wk = 1.0/wk vs 2.0 = 0.5x
        self.assertEqual(w(8, 2.0, 39.9), "Quiet")          # pace fine, <40% above offer
        self.assertEqual(w(12, 2.0, 61), "Busy")            # 1.5x and >60%
        self.assertEqual(w(12, 2.0, 60), "Steady")          # needs MORE than 60%
        self.assertEqual(w(11.2, 2.0, 90), "Steady")        # exactly 1.4x is not busy
        self.assertEqual(w(4.8, 2.0, 50), "Steady")         # exactly 0.6x is not quiet
        self.assertEqual(w(12, 2.0, None), "Steady")        # busy needs the debut read too
        self.assertEqual(w(None, None, 30), "Quiet")
        self.assertEqual(w(None, None, 55), "Steady")
        self.assertEqual(w(5, 0, None), "n/a")              # no average: no ratio


class TestPace(unittest.TestCase):
    def days_ago(self, *offs, mkt="Japan"):
        t = dt.date.fromisoformat(TODAY)
        return [(mkt, (t - dt.timedelta(days=o)).isoformat()) for o in offs]

    def test_full_history_is_listings_over_26(self):
        ls = self.days_ago(*range(0, 176, 7), 181)                  # 26 weekly + one 181 days back = 27
        self.assertEqual(b.pace(ls, TODAY), (4, round(27 / 26, 2), 26.0))
        self.assertEqual(b.pace(ls + self.days_ago(182, 400), TODAY)[1], round(27 / 26, 2))   # outside the window

    def test_short_history_uses_the_weeks_on_file(self):
        self.assertEqual(b.pace(self.days_ago(0, 2, 5, 9, 12, 14), TODAY), (6, 1.5, 4.0))     # floor: 4 weeks
        p4, avg, weeks = b.pace(self.days_ago(1, 20, 40, 55), TODAY)                           # 56 days = 8 weeks
        self.assertEqual((p4, avg, weeks), (2, 0.5, 8.0))

    def test_markets_are_averaged_on_their_own_coverage(self):
        ls = self.days_ago(1, 20, 40, 55, mkt="United States") + self.days_ago(*range(0, 176, 7), 181)
        self.assertEqual(b.pace(ls, TODAY), (6, round(0.5 + 27 / 26, 2), 26.0))
        self.assertEqual(b.pace([], TODAY), (0, None, 0.0))
        self.assertEqual(b.pace([("Japan", "2027-01-01"), ("Japan", None)], TODAY), (0, None, 0.0))


class TestStats(unittest.TestCase):
    def rows(self):
        t = dt.date.fromisoformat(TODAY)
        day = lambda n: (t + dt.timedelta(days=n)).isoformat()      # noqa: E731
        india = dict(market="India", cc="IN", exchange="NSE", currency="INR")
        rows = [
            ready(id="in:A", ticker="A", name="A", status="open", deal_size_usd=10e6, deal_size_lc=84e7,
                  sector="Industrials", dates={"open": day(-2), "close": day(1)}, price_hi=100.0,
                  gmp={"value": 20.0}, **india),
            ready(id="in:B", ticker="B", name="B", status="approved", deal_size_usd=5e6, deal_size_lc=42e7,
                  sector="Industrials", dates={"open": day(3), "close": day(6)}, price_hi=100.0,
                  gmp={"value": -5.0}, **india),
            ready(id="in:L", ticker="L", name="L", status="listed", dates={"list": day(-9)}, price_hi=100.0,
                  gmp={"value": 90.0}, **india),               # listed: its GMP no longer counts
            ready(id="us:D", ticker="D", name="D", status="withdrawn", deal_size_usd=1e9, deal_size_lc=1e9),
            ready(id="hk:E", ticker="5", name="E", status="closed", market="Hong Kong", cc="HK", exchange="HKEX",
                  currency="HKD", dates={"close": day(-1), "list": day(9)}, deal_size_usd=200e6, deal_size_lc=1.56e9),
            ready(id="us:F", ticker="FU", name="F Acquisition Corp", status="approved", deal_size_usd=100e6,
                  deal_size_lc=100e6, dates={"priced": day(2)}),
            ready(id="us:P", ticker="P", name="P", status="postponed", dates={"priced": day(2)}),
        ]
        for i, ret in enumerate([10.0, -5.0, 20.0, 3.0, -1.0, 7.0]):
            r = ready(id=f"us:G{i}", ticker=f"G{i}", name=f"G{i}", status="listed", issue_price=10.0,
                      sector="Health Care", deal_size_usd=50e6, deal_size_lc=50e6, dates={"list": day(-3 - i)})
            r["listing"] = {**{k: None for k in b.NESTED["listing"]}, "last": 10 * (1 + ret / 100), "since_ret": ret}
            rows.append(r)
        return rows

    def test_counts_week_open_gmp_debuts_matrix(self):
        s = b.compute_stats(self.rows(), TODAY)
        self.assertEqual(s["counts_by_status"], {"open": 1, "closed": 1, "approved": 2, "listed": 7,
                                                 "postponed": 1, "withdrawn": 1})
        self.assertEqual(s["counts_by_market"], {"United States": 9, "India": 3, "Hong Kong": 1})
        self.assertEqual(s["open_size_usd"], 10_000_000)
        self.assertEqual((s["week_count"], s["week_size_usd"]), (2, 15_000_000))    # A closes +1d, B opens +3d
        self.assertEqual(s["spacs_excluded"], 1)                # the SPAC pricing in 2 days is not in the week
        self.assertEqual((s["gmp_breadth_pct"], s["gmp_n"]), (50.0, 2))            # A +20%, B -5%; listed L out
        self.assertEqual(s["gmp_top"], {"name": "A", "pct": 20})
        self.assertEqual((s["debut_n"], s["debut_above_offer_pct"], s["debut_median_since_pct"]), (6, 66.7, 5.0))
        self.assertEqual(s["pace_4w"], 7)                       # six G debuts + India's L, all in the last 28 days
        self.assertEqual(s["pace_26w_avg"], 1.75)               # 6 / 4 wk (US) + 1 / 4 wk (India)
        self.assertEqual(s["window_word"], "Steady")            # 1.0x pace, 66.7% above offer
        cells = {(m["market"], m["sector"]): m for m in s["matrix"]}
        self.assertEqual(cells[("United States", "Health Care")], {"market": "United States", "sector": "Health Care",
                                                                   "n": 6, "usd": 300_000_000})
        self.assertEqual(cells[("India", "Industrials")]["n"], 2)
        self.assertEqual(cells[("United States", "Financials")]["usd"], 100_000_000)  # SPACs are in the matrix
        self.assertEqual(sum(m["n"] for m in s["matrix"]), 12)  # 13 rows less the withdrawn one
        self.assertEqual(s["matrix"][0]["usd"], max(m["usd"] for m in s["matrix"]))
        for k in ("counts_by_status", "counts_by_market", "open_size_usd", "week_count", "week_size_usd", "pace_4w",
                  "pace_26w_avg", "debut_above_offer_pct", "debut_median_since_pct", "gmp_breadth_pct", "gmp_top",
                  "window_word", "matrix"):
            self.assertIn(k, s)

    def test_debut_read_needs_five_and_takes_the_last_twenty(self):
        rows = [r for r in self.rows() if r["id"] not in ("us:G4", "us:G5")]
        s = b.compute_stats(rows, TODAY)
        self.assertEqual((s["debut_n"], s["debut_above_offer_pct"], s["debut_median_since_pct"]), (4, None, None))
        many = []
        for i in range(30):                                     # newest 20 are all up, the older 10 all down
            r = ready(id=f"us:M{i}", ticker=f"M{i}", name=f"M{i}", status="listed", issue_price=10.0,
                      dates={"list": (dt.date.fromisoformat(TODAY) - dt.timedelta(days=i + 1)).isoformat()})
            r["listing"] = {**{k: None for k in b.NESTED["listing"]}, "since_ret": 5.0 if i < 20 else -50.0}
            many.append(r)
        s = b.compute_stats(many, TODAY)
        self.assertEqual((s["debut_n"], s["debut_above_offer_pct"], s["debut_median_since_pct"]), (20, 100.0, 5.0))

    def test_debut_read_leaves_out_sme_gem_and_micro_deals(self):
        """2026-10-13: the read covers main-board deals of $50M and up; a deal with no published size counts."""
        def deb(i, ret, **kw):
            r = ready(id=f"in:D{i}", ticker=f"D{i}", name=f"D{i}", status="listed", issue_price=10.0, market="India",
                      cc="IN", currency="INR", exchange="NSE",
                      dates={"list": (dt.date.fromisoformat(TODAY) - dt.timedelta(days=i + 1)).isoformat()}, **kw)
            r["listing"] = {**{k: None for k in b.NESTED["listing"]}, "since_ret": ret}
            return r
        rows = [deb(i, -20.0, board="sme", deal_size_usd=4e6) for i in range(6)]            # newest: six SME losers
        rows += [deb(6 + i, -20.0, board="main", deal_size_usd=20e6) for i in range(3)]      # main board but micro
        rows += [deb(9, -20.0, board="gem", deal_size_usd=80e6)]                             # GEM, however large
        rows += [deb(10 + i, 8.0, board="main", deal_size_usd=50e6) for i in range(4)]       # exactly $50M counts
        rows += [deb(14 + i, 8.0, board="main", deal_size_usd=None) for i in range(2)]       # size not published counts
        s = b.compute_stats(rows, TODAY)
        self.assertEqual((s["debut_n"], s["debut_above_offer_pct"], s["debut_median_since_pct"]), (6, 100.0, 8.0))
        self.assertEqual(s["debut_basis"], b.DEBUT_BASIS)
        self.assertIn("$50M", b.DEBUT_BASIS)

    def test_empty(self):
        s = b.compute_stats([], TODAY)
        self.assertEqual((s["week_count"], s["pace_4w"], s["pace_26w_avg"], s["window_word"], s["matrix"]),
                         (0, 0, None, "n/a", []))
        self.assertIsNone(s["gmp_top"])


# =========================================================================== load
class TestLoad(TmpData):
    def load(self, mods=None):
        return b.load_sources(now=NOW.astimezone(), importer=importer_for(mods if mods is not None else fake_modules()))

    def feed(self, feeds, sid):
        return next(x for x in feeds if x["id"] == sid)

    def test_fresh_snapshots(self):
        self.install_all()
        rows, pre, feeds = self.load()
        self.assertEqual(len(rows), sum(len(s["rows"]) for k, s in SNAPS.items() if k != "preipo"))
        self.assertEqual([p["company"] for p in pre][:2], ["Anthropic", "OpenAI"])
        self.assertEqual({x["status"] for x in feeds}, {"ok"})
        ids = [x["id"] for x in feeds]
        self.assertIn("nyse", ids)                              # sub-feeds are listed on their own
        self.assertIn("kalshi", ids)
        self.assertNotIn("preipo", ids)                         # the container entry is not a feed
        us = next(r for r in rows if r["id"] == "us:RTSN")
        self.assertEqual(us["_rank"], 0)                        # cites sec (official) -> best rank in the row
        self.assertEqual(next(r for r in rows if r["market"] == "China")["_rank"], 2)   # tracker

    def test_older_than_three_days_is_stale_and_dropped(self):
        self.install_all()
        self.install("jpx", fetched_at=(NOW - dt.timedelta(days=3, hours=1)).isoformat())
        self.install("twse", fetched_at=(NOW - dt.timedelta(days=2, hours=23)).isoformat())
        rows, _, feeds = self.load()
        self.assertFalse([r for r in rows if r["market"] == "Japan"])
        self.assertTrue([r for r in rows if r["market"] == "Taiwan"])      # 2 d 23 h: still served
        j = self.feed(feeds, "jpx")
        self.assertEqual(j["status"], "stale")
        self.assertIn("older than 3 days", j["why"])
        self.assertEqual(self.feed(feeds, "twse")["status"], "ok")

    def test_failed_fetch_serves_the_kept_rows(self):
        self.install_all()
        self.install("eastmoney", status="failed", error="HTTPError 503",
                     fetched_at=(NOW - dt.timedelta(days=1)).isoformat())
        rows, _, feeds = self.load()
        self.assertEqual(len([r for r in rows if r["market"] == "China"]), len(SNAPS["eastmoney"]["rows"]))
        e = self.feed(feeds, "eastmoney")
        self.assertEqual(e["status"], "failed")
        self.assertIn("HTTPError 503", e["why"])
        self.assertIn("serving the 2026-10-12 snapshot", e["why"])

    def test_missing_snapshot_and_missing_module(self):
        self.install("jpx")
        rows, pre, feeds = self.load()
        self.assertEqual({r["market"] for r in rows}, {"Japan"})
        self.assertEqual(pre, [])
        n = self.feed(feeds, "nasdaq")
        self.assertEqual((n["status"], n["fetched_at"]), ("failed", None))
        self.assertIn("never fetched", n["why"])
        # module file gone: the snapshot's own stamp still names its feeds
        self.install("kr38")
        mods = {k: v for k, v in fake_modules().items() if k != "ipo_src_kr"}
        rows, _, feeds = self.load(mods)
        self.assertTrue([r for r in rows if r["market"] == "Korea"])
        self.assertEqual(self.feed(feeds, "kind")["kind"], "official")

    def test_one_feed_down_inside_a_good_snapshot(self):
        snap = copy.deepcopy(SNAPS["nasdaq"])
        for fd in snap["feeds"]:
            if fd["id"] == "nyse":
                fd.update(status="failed", run_note="HTTP 403")
        self.install("nasdaq", snap)
        _, _, feeds = self.load()
        self.assertEqual(self.feed(feeds, "nyse")["status"], "failed")
        self.assertIn("HTTP 403", self.feed(feeds, "nyse")["why"])
        self.assertEqual(self.feed(feeds, "nasdaq")["status"], "ok")


# =========================================================================== contract
class TestContract(unittest.TestCase):
    def test_good_row(self):
        self.assertEqual(b.row_problems(ready()), [])

    def test_problems_are_named(self):
        r = ready()
        del r["lot_size"]
        self.assertTrue(any("missing keys" in p for p in b.row_problems(r)))
        self.assertTrue(any("status" in p for p in b.row_problems({**ready(), "status": "priced"})))
        self.assertTrue(any("shares_offered" in p for p in b.row_problems({**ready(), "shares_offered": 5.5})))
        self.assertTrue(any("issue_price" in p for p in b.row_problems({**ready(), "issue_price": "12"})))
        self.assertTrue(any("tv_symbol" in p for p in b.row_problems({**ready(), "tv_symbol": "nasdaq abc"})))
        self.assertTrue(any("sources empty" in p for p in b.row_problems({**ready(), "sources": []})))
        self.assertTrue(any("market" in p for p in b.row_problems({**ready(), "market": "Mars"})))
        self.assertTrue(any("dates.list" in p for p in b.row_problems(
            {**ready(), "dates": {**ready()["dates"], "list": "13 Oct"}})))

    def test_nested_objects(self):
        r = ready()
        r["listing"] = {"last": 11.0}
        self.assertTrue(any("listing.since_ret missing" in p for p in b.row_problems(r)))
        r["listing"] = {**{k: None for k in b.NESTED["listing"]}, "last": "11"}
        self.assertTrue(any("listing.last" in p for p in b.row_problems(r)))
        r["listing"] = {**{k: None for k in b.NESTED["listing"]}, "last": 11.0, "upside": 40}
        self.assertTrue(any("forbidden" in p for p in b.row_problems(r)))

    def test_duplicate_ids(self):
        self.assertTrue(any("duplicate id" in p for p in b.validate_rows([ready(), ready()])))
        self.assertEqual(b.validate_rows([ready(), ready(id="us:XYZ", ticker="XYZ")]), [])


# =========================================================================== build, write
class TestBuild(TmpData):
    def test_end_to_end_contract(self):
        self.install_all()
        res = self.build()
        env, info = res["env"], res["info"]
        self.assertEqual(res["problems"], [])
        self.assertEqual(b.validate_envelope(env), [])
        self.assertEqual(env["as_of"], TODAY)
        self.assertEqual(len(env["rows"]), 35)
        self.assertEqual(len(env["stats"]["counts_by_market"]), 7)
        for r in env["rows"]:
            self.assertEqual(list(r), list(ic.ROW_KEYS))            # every §5 key, no private keys
            self.assertEqual(set(r["dates"]), set(ic.DATE_KEYS))
        self.assertEqual(len({r["id"] for r in env["rows"]}), 35)
        self.assertEqual([p["company"] for p in env["pre_ipo"]], ["Anthropic", "OpenAI", "Oura", "Stripe"])
        for p in env["pre_ipo"]:
            self.assertEqual({"company", "anchor", "venues", "odds", "brackets"} - set(p), set())
            self.assertIn("filed_status", p["anchor"])
        self.assertEqual(set(env["fx_per_usd"]), {"INR", "HKD", "JPY", "TWD", "KRW", "CNY", "USD"})
        self.assertEqual((env["fx_per_usd"]["USD"], env["fx_per_usd"]["INR"]), (1, INR_TABLE))
        self.assertEqual({s["id"] for s in env["sources"]},
                         {"nasdaq", "nyse", "sec", "nse", "investorgain", "aastocks", "hkexnews", "jpx", "twse",
                          "kr38", "kind", "eastmoney", "hyperliquid", "polymarket", "kalshi"})
        for s in env["sources"]:
            self.assertEqual(list(s), ["id", "name", "url", "kind", "markets", "fetched_at", "status", "rows", "note"])
            self.assertEqual(s["status"], "ok")
        self.assertEqual(next(s for s in env["sources"] if s["id"] == "jpx")["rows"], 4)
        self.assertEqual([s["id"] for s in env["sources"]][:5], ["nasdaq", "nyse", "sec", "nse", "investorgain"])
        self.assertEqual([s["id"] for s in env["sources"]][-3:], ["hyperliquid", "polymarket", "kalshi"])
        self.assertNotIn("sample", env["method"].lower())           # the tab shows a SAMPLE pill on that word
        text = json.dumps(env, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        self.assertLess(len(text.encode("utf-8")), b.SIZE_TARGET)
        self.assertEqual(info["bytes"], len(text.encode("utf-8")))
        for word in ('"fair_value"', '"upside"', '"consensus"', '"rating"'):
            self.assertNotIn(word, text)

    def test_tradingview_layer_on_real_rows(self):
        self.install_all()
        env = self.build()["env"]
        r = {x["id"]: x for x in env["rows"]}
        self.assertEqual(r["us:RTSN"]["listing"]["last"], 11.32)
        self.assertEqual(r["us:RTSN"]["listing"]["since_ret"], round((11.32 / r["us:RTSN"]["issue_price"] - 1) * 100, 2))
        self.assertEqual(r["us:RTSN"]["listing"]["day1_close"], 10.53)
        self.assertEqual(r["us:RTSN"]["sector"], "Health Care")
        self.assertEqual(r["jp:634A"]["sector"], "Information Technology")      # JPX gives no sector: TradingView's
        self.assertEqual(r["jp:634A"]["listing"]["last_asof"], "2026-10-13")
        self.assertEqual(r["tw:7812"]["tv_symbol"], "TWSE:7812")                # derived here, then priced
        self.assertEqual(r["tw:7812"]["listing"]["last"], 63.9)
        self.assertIsNone(r["cn:920296"]["tv_symbol"])                          # Beijing exchange: no symbol guess
        self.assertTrue(all(x["listing"] is None for x in env["rows"] if x["status"] != "listed"))
        kr = [x for x in env["rows"] if x["market"] == "Korea"]
        self.assertTrue(all(x["tv_symbol"] is None and x["listing"] is None for x in kr))   # no KRX codes yet
        self.assertIn("TradingView priced", env["method"])
        india_usd = r["in:HDFIRE"]["deal_size_usd"]
        self.assertEqual(india_usd, round(r["in:HDFIRE"]["deal_size_lc"] / INR_TABLE))

    def test_no_tv_carries_last_prices_and_fx(self):
        self.install_all()
        first = self.build()
        first["env"]["fx_per_usd"]["INR"] = 95.76                   # pretend the first build read FX live
        first["env"]["fx_asof"] = TODAY
        self.assertTrue(b.write_output(first["env"], self.out)[0])
        res = self.build(use_tv=False, scan=lambda *a: self.fail("TradingView called in --no-tv"))
        env = res["env"]
        r = {x["id"]: x for x in env["rows"]}
        self.assertEqual((r["us:RTSN"]["listing"]["last"], r["us:RTSN"]["listing"]["last_asof"]), (11.32, "2026-10-12"))
        self.assertEqual(r["jp:634A"]["sector"], "Information Technology")
        self.assertEqual(env["fx_per_usd"]["INR"], 95.76)           # last live rate, not the table's
        self.assertEqual(env["fx_asof"], TODAY)
        self.assertEqual(r["in:HDFIRE"]["deal_size_usd"], round(r["in:HDFIRE"]["deal_size_lc"] / 95.76))
        self.assertGreater(res["info"]["carried"], 5)
        self.assertIn("was not called", env["method"])
        # the English name TradingView gave on the first build is kept when it is not asked tonight
        named = {x["id"]: x["name_en"] for x in first["env"]["rows"] if x["name_en"]}
        self.assertTrue(named)
        self.assertEqual({x["id"]: x["name_en"] for x in env["rows"] if x["name_en"]}, named)
        # a week later the old price is too old to show
        late = self.build(use_tv=False, today="2026-10-21", now=NOW + dt.timedelta(days=1))
        L = next(x for x in late["env"]["rows"] if x["id"] == "us:RTSN")["listing"]
        self.assertEqual((L["last"], L["since_ret"], L["day1_close"]), (None, None, 10.53))   # day-1 is a fact
        self.assertEqual(late["env"]["fx_per_usd"]["INR"], INR_TABLE)

    def test_live_fx_is_one_scanner_call_and_sizes_use_it(self):
        self.install_all()
        calls = []

        def scan(tickers, columns):
            calls.append((tickers[0].split(":")[0], len(tickers), list(columns)))
            if tickers[0].startswith("FX_IDC:"):
                return {"FX_IDC:USDINR": {"close": 95.76}, "FX_IDC:USDHKD": {"close": 7.84732},
                        "FX_IDC:USDJPY": {"close": 1.0},            # ~150x off the table: a bad print, ignored
                        "FX_IDC:USDKRW": {"close": None}}
            return scan_fixture(tickers, columns)
        env = self.build(scan=scan)["env"]
        fx_calls = [c for c in calls if c[0] == "FX_IDC"]
        self.assertEqual(len(fx_calls), 1)                          # every cross in one request
        self.assertEqual(fx_calls[0][2], ["close"])
        # + one price scan for 35 rows + one description-only call for rows that have not listed yet
        self.assertEqual([c[2] for c in calls[2:]], [b.TV_NAME_COLS])
        self.assertEqual(len(calls), 3)
        self.assertEqual((env["fx_per_usd"]["INR"], env["fx_per_usd"]["HKD"]), (95.76, 7.84732))
        self.assertEqual((env["fx_per_usd"]["JPY"], env["fx_per_usd"]["KRW"]),
                         (ic.FX_FALLBACK["JPY"], ic.FX_FALLBACK["KRW"]))                       # table
        self.assertIsNone(env["fx_asof"])                           # not every rate was live
        r = next(x for x in env["rows"] if x["id"] == "in:HDFIRE")
        self.assertEqual(r["deal_size_usd"], round(r["deal_size_lc"] / 95.76))
        self.assertIn("HKD, INR live TradingView FX_IDC crosses", env["method"])

    def test_fx_scan_down_falls_back_without_more_calls(self):
        self.install_all()
        calls = []

        def scan(tickers, columns):
            calls.append(tickers[0])
            if tickers[0].startswith("FX_IDC:"):
                raise TimeoutError("timed out")
            return scan_fixture(tickers, columns)
        res = self.build(scan=scan)
        self.assertEqual(sum(1 for c in calls if c.startswith("FX_IDC:")), 1)
        self.assertEqual(res["env"]["fx_per_usd"]["INR"], INR_TABLE)
        self.assertTrue(any("FX scan error" in n for n in res["info"]["tv"]["notes"]))
        rtsn = next(x for x in res["env"]["rows"] if x["id"] == "us:RTSN")
        self.assertEqual(rtsn["listing"]["last"], 11.32)            # the price scan still ran

    def test_table_fx_is_never_carried_as_if_it_had_been_live(self):
        self.install_all()
        first = self.build(use_tv=False)["env"]
        self.assertIsNone(first["fx_asof"])                         # static table: no live date to claim
        b.write_output(first, self.out)
        again = self.build(use_tv=False, today="2026-10-14", now=NOW + dt.timedelta(days=1))["env"]
        self.assertIsNone(again["fx_asof"])
        self.assertIn("static fallback table", again["method"])
        self.assertNotIn("carried from", again["method"])

    def test_sample_file_is_never_a_carry_source(self):
        self.install_all()
        self.out.parent.mkdir(parents=True)
        self.out.write_text(json.dumps({"as_of": TODAY, "method": "SAMPLE FIXTURE — not live data",
                                        "fx_per_usd": {"INR": 1.0},
                                        "rows": [{"id": "us:RTSN", "sector": "Utilities",
                                                  "listing": {"last": 999.0, "last_asof": TODAY}}]}))
        env = self.build(use_tv=False)["env"]
        r = next(x for x in env["rows"] if x["id"] == "us:RTSN")
        self.assertIsNone(r["listing"])
        self.assertEqual(env["fx_per_usd"]["INR"], INR_TABLE)

    def test_retention(self):
        snap = copy.deepcopy(SNAPS["jpx"])
        old, recent = copy.deepcopy(snap["rows"][0]), copy.deepcopy(snap["rows"][0])
        old.update(id="jp:OLD1", ticker="111A", tv_symbol=None, status="listed")
        old["dates"]["list"] = "2026-06-14"                         # 121 days
        recent.update(id="jp:NEW1", ticker="222A", tv_symbol=None, status="listed")
        recent["dates"]["list"] = "2026-06-15"                      # 120 days
        gone, kept = (R(id="us:w1", ticker=None, name="Pulled Long Ago", status="withdrawn",
                        status_native="Withdrawn 2026-08-13", dates={"filed": "2026-09-30"}),
                      R(id="us:w2", ticker=None, name="Pulled Recently", status="withdrawn",
                        status_native="Withdrawn 2026-08-14", dates={"filed": "2024-01-05"}))
        undated = R(id="us:w3", ticker=None, name="Pulled Sometime", status="withdrawn", dates={"filed": "2021-01-05"})
        snap["rows"] += [old, recent, gone, kept, undated]
        self.install("jpx", snap)
        res = self.build(importer=importer_for({"ipo_src_jp": fake_modules()["ipo_src_jp"]}))
        ids = {r["id"] for r in res["env"]["rows"]}
        self.assertNotIn("jp:OLD1", ids)
        self.assertIn("jp:NEW1", ids)
        self.assertNotIn("us:w1", ids)                              # withdrawn 61 days ago
        self.assertIn("us:w2", ids)                                 # 60 days ago; an old FILING date is no reason
        self.assertIn("us:w3", ids)                                 # no withdrawal date known: kept
        self.assertEqual(res["info"]["cut"], {"listed_old": 1, "withdrawn_old": 1})

    def test_invalid_row_is_left_out_and_reported(self):
        snap = copy.deepcopy(SNAPS["jpx"])
        snap["rows"].append({**R(id="jp:BAD", name="Bad Market", market="Atlantis", cc="AT", ticker=None)})
        self.install("jpx", snap)
        res = self.build(importer=importer_for({"ipo_src_jp": fake_modules()["ipo_src_jp"]}))
        self.assertNotIn("jp:BAD", {r["id"] for r in res["env"]["rows"]})
        self.assertEqual(res["info"]["dropped_invalid"], 1)
        self.assertTrue(any(p.startswith("jp:BAD") and "Atlantis" in p for p in res["problems"]))

    def test_size_budget_drops_old_undated_filings_spacs_first(self):
        rows = [ready(id=f"us:F{i}", ticker=None, name=f"Filer {i} Acquisition Corp" if i % 2 else f"Filer {i} Inc",
                      status="filed", dates={"filed": f"2026-0{1 + i % 9}-10"}) for i in range(40)]
        rows.append(ready(id="us:KEEP", ticker="KEEP", name="Keep Inc", status="approved", dates={"priced": "2026-10-15"}))
        env = {"rows": rows, "pre_ipo": [], "stats": {}, "sources": [], "method": ""}
        full = b._size(env)
        dropped = b._fit_size(env, target=full - 3000)
        left = {r["id"] for r in env["rows"]}
        self.assertGreaterEqual(dropped, 3)
        self.assertLessEqual(b._size(env), full - 3000)
        self.assertIn("us:KEEP", left)
        gone = [r for r in rows if r["id"] not in left]
        self.assertTrue(all(r["is_spac"] for r in gone))            # SPAC filings go first
        self.assertEqual(b._fit_size(env, target=10 ** 9), 0)
        # among operating companies, a filing that carries a pre-listing quote outlasts older and newer bare ones
        quoted = ready(id="tw:7861", market="Taiwan", cc="TW", currency="TWD", exchange="TWSE", ticker="7861",
                       name="Quoted Co", status="filed", dates={"filed": "2026-05-26"},
                       pre_price={"value": 990.86, "source": "TPEx ESB"})
        bare = [ready(id=f"us:B{i}", ticker=None, name=f"Bare {i} Inc", status="filed",
                      dates={"filed": f"2026-09-{10 + i}"}) for i in range(6)]
        env = {"rows": [quoted] + bare, "pre_ipo": [], "stats": {}, "sources": [], "method": ""}
        b._fit_size(env, target=b._size(env) - 600)
        left = [r["id"] for r in env["rows"]]
        self.assertIn("tw:7861", left)
        self.assertNotIn("us:B0", left)                             # the oldest bare filing went first
        # ...and a large filing outlasts small ones however old it is (Oura's S-1 was the first to go on 2026-10-13)
        big = ready(id="us:OURA", ticker="OURA", name="Oura Inc.", status="filed", dates={"filed": "2026-09-03"},
                    deal_size_lc=2.53e9)
        small = [ready(id=f"us:S{i}", ticker=None, name=f"Small {i} Inc", status="filed", deal_size_lc=3e7,
                       dates={"filed": f"2026-10-0{1 + i}"}) for i in range(5)]
        self.assertEqual((big["size_bucket"], small[0]["size_bucket"]), ("large", "micro"))
        env = {"rows": [big] + small, "pre_ipo": [], "stats": {}, "sources": [], "method": ""}
        b._fit_size(env, target=b._size(env) - 600)
        left = [r["id"] for r in env["rows"]]
        self.assertIn("us:OURA", left)
        self.assertNotIn("us:S0", left)

    def test_size_cap_is_700_kb_and_the_trimming_still_guards_it(self):
        """v1.1: the cap went from the spec's 400 kB to 700 kB (30 undated US filings were left out on
        the first live night). A file between the two is no longer cut; one above 700 kB still is."""
        self.assertEqual(b.SIZE_TARGET, 700_000)
        self.assertEqual(b._fit_size.__defaults__[0], 700_000)       # the default target follows the constant
        pad = "x" * 900                                               # ~1.9 kB a row
        mk = lambda n: [ready(id=f"us:F{i}", ticker=None, name=f"Filer {i} Inc", status="filed",   # noqa: E731
                              status_native=pad, dates={"filed": f"2026-0{1 + i % 9}-1{i % 9}"}) for i in range(n)]
        keep = ready(id="us:KEEP", ticker="KEEP", name="Keep Inc", status="approved", dates={"priced": "2026-10-15"})
        env = {"rows": mk(250) + [keep], "pre_ipo": [], "stats": {}, "sources": [], "method": ""}
        self.assertTrue(400_000 < b._size(env) < 700_000)            # would have been trimmed under the old cap
        self.assertEqual(b._fit_size(env), 0)
        self.assertEqual(len(env["rows"]), 251)
        big = {"rows": mk(420) + [keep], "pre_ipo": [], "stats": {}, "sources": [], "method": ""}
        self.assertGreater(b._size(big), 700_000)
        cut = {}
        dropped = b._fit_size(big, cut=cut)
        self.assertGreater(dropped, 0)
        self.assertLessEqual(b._size(big), 700_000 - b.SIZE_HEADROOM)
        self.assertEqual(len(big["rows"]), 421 - dropped)
        self.assertIn("us:KEEP", {r["id"] for r in big["rows"]})     # a live deal is never the one to go
        self.assertEqual(cut["size_listed"], 0)                      # undated filings were enough
        # the oldest filings went first
        gone = {f"us:F{i}" for i in range(420)} - {r["id"] for r in big["rows"]}
        oldest_left = min(r["dates"]["filed"] for r in big["rows"] if r["status"] == "filed")
        self.assertTrue(all(r["dates"]["filed"] <= oldest_left for r in mk(420) if r["id"] in gone))

    def test_size_budget_second_stage_drops_old_unpriced_listings_never_live_deals(self):
        px = {"open": None, "day1_close": None, "day1_ret": None, "last": 12.0, "last_asof": TODAY, "since_ret": 20.0,
              "bench_ret": None, "bench": None}
        rows = [ready(id=f"us:F{i}", ticker=None, name=f"Filer {i} Inc", status="filed",
                      dates={"filed": "2026-09-10"}) for i in range(3)]
        rows += [ready(id=f"cn:9202{i:02d}", ticker=None, name=f"Beijing {i}", market="China", cc="CN", currency="CNY",
                       exchange="BJSE", status="listed", dates={"list": f"2026-07-{10 + i:02d}"}) for i in range(6)]
        rows += [ready(id=f"us:L{i}", ticker=f"L{i}", name=f"Listed {i} Inc", status="listed", issue_price=10.0,
                       dates={"list": f"2026-06-{20 + i:02d}"}) for i in range(4)]
        for r in rows[-4:]:
            r["listing"] = dict(px)             # as tv_pass leaves it (a source's own block never survives)
        rows.append(ready(id="us:LIVE", ticker="LIVE", name="Live Inc", status="approved", dates={"priced": "2026-10-15"}))
        rows.append(ready(id="us:GONE", ticker=None, name="Gone Inc", status="withdrawn", status_native="Withdrawn 2026-10-01"))
        env = {"rows": rows, "pre_ipo": [], "stats": {}, "sources": [], "method": ""}
        one = len(json.dumps(rows[4], separators=(",", ":"), default=str))
        cut = {}
        dropped = b._fit_size(env, target=b._size(env) - 3 * one - 2 * one, cut=cut)      # 3 filings are not enough
        left = [r["id"] for r in env["rows"]]
        self.assertEqual(cut["size_listed"], dropped - 3)
        self.assertGreaterEqual(cut["size_listed"], 2)
        self.assertFalse([i for i in left if i.startswith("us:F")])                 # stage 1: every undated filing
        gone = sorted(r["id"] for r in rows if r["id"] not in left and r["status"] == "listed")
        self.assertEqual(gone, [f"cn:9202{i:02d}" for i in range(len(gone))])       # stage 2: unpriced, oldest first
        self.assertTrue({"us:LIVE", "us:GONE", "us:L0", "us:L3"} <= set(left))      # priced listings outlast them
        everything = b._fit_size(env, target=0, cut=cut)                            # an impossible budget
        self.assertEqual({r["id"] for r in env["rows"]}, {"us:LIVE", "us:GONE"})    # live deals are never dropped
        self.assertEqual(cut["size_listed"], everything)

    def test_refuses_to_overwrite_with_fewer_than_five_rows(self):
        self.out.parent.mkdir(parents=True)
        self.out.write_text('{"keep":"me"}')
        self.install("aastocks")                                    # 3 rows only
        res = self.build(importer=importer_for({"ipo_src_hk": fake_modules()["ipo_src_hk"]}))
        self.assertEqual(len(res["env"]["rows"]), 3)
        ok, msg = b.write_output(res["env"], self.out)
        self.assertFalse(ok)
        self.assertIn("only 3 rows", msg)
        self.assertEqual(self.out.read_text(), '{"keep":"me"}')     # the old file is untouched
        self.install("jpx")                                         # +4 rows -> 7
        res = self.build(importer=importer_for({k: v for k, v in fake_modules().items()
                                                if k in ("ipo_src_hk", "ipo_src_jp")}))
        ok, msg = b.write_output(res["env"], self.out)
        self.assertTrue(ok)
        written = json.loads(self.out.read_text("utf-8"))
        self.assertEqual(len(written["rows"]), 7)
        self.assertTrue(self.out.read_text("utf-8").startswith('{"as_of":"2026-10-13","built_at":"'))   # compact
        self.assertEqual([p.name for p in self.out.parent.iterdir()], ["ipo.json"])     # no temp file left

    def test_main_exit_codes(self):
        old = f.load_module
        mods = fake_modules()
        f.load_module = lambda key, importer=None: (mods.get(f"ipo_src_{key}"), None)
        try:
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(buf):
                rc = b.main(["--no-tv", "--check", "--out", str(self.out), "--today", TODAY])
            self.assertEqual(rc, 2)                                 # no snapshots at all: refuse, exit 2
            self.assertIn("refusing to write", buf.getvalue())
            self.assertFalse(self.out.exists())
            for sid in SNAPS:                                       # main() uses the real clock for snapshot age
                self.install(sid, fetched_at=ic._now_iso())
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(buf):
                rc = b.main(["--no-tv", "--check", "--out", str(self.out), "--today", TODAY])
            text = buf.getvalue()
            self.assertEqual(rc, 0, text)
            self.assertIn("35 rows", text)
            self.assertIn("United States", text)
            self.assertIn("contract: every row has every §5 key", text)
            self.assertEqual(len(json.loads(self.out.read_text("utf-8"))["rows"]), 35)
            before = self.out.read_text("utf-8")
            with redirect_stdout(io.StringIO()):
                rc = b.main(["--no-tv", "--dry-run", "--out", str(self.out), "--today", "2026-10-14"])
            self.assertEqual(rc, 0)
            self.assertEqual(self.out.read_text("utf-8"), before)   # --dry-run writes nothing
        finally:
            f.load_module = old


# =========================================================================== fetch runner
class FakeHttp:
    def __init__(self, min_gap_s=1.5, max_requests=None, offline=False, verbose=False):
        self.max_requests, self.offline, self.n_requests, self.refused = max_requests, offline, 0, 0

    def hit(self, n=1):
        for _ in range(n):
            if self.max_requests is not None and self.n_requests >= self.max_requests:
                self.refused += 1
                raise ic.IpoFetchError(f"request budget of {self.max_requests} exhausted")
            self.n_requests += 1


def src_module(sid, rows=None, exc=None, hits=1, kind="official", **attrs):
    def fetch(http, today):
        http.hit(hits)
        if exc is not None:
            raise exc
        return rows() if callable(rows) else rows
    m = types.SimpleNamespace(SOURCE={"id": sid, "name": sid.upper(), "url": f"https://{sid}.example/", "kind": kind,
                                      "markets": ["Japan"]}, fetch=fetch)
    for k, v in attrs.items():
        setattr(m, k, v)
    return m


def jp_rows(n=3):
    return [ic.new_row(id=f"jp:{600 + i}A", name=f"Co {i}", ticker=f"{600 + i}A", market="Japan", cc="JP",
                       exchange="TSE", currency="JPY", status="approved", sources=["jpx"]) for i in range(n)]


class TestFetchRunner(TmpData):
    def run_one(self, key, mods, **kw):
        kw.setdefault("http_factory", FakeHttp)
        return f.run_source(key, TODAY, importer=importer_for(mods), **kw)

    def test_ok_writes_a_stamped_snapshot(self):
        r = self.run_one("jp", {"ipo_src_jp": src_module("jpx", jp_rows())}, allowance=5)
        self.assertEqual((r["status"], r["rows"], r["requests"], r["id"], r["capped"]), ("ok", 3, 1, "jpx", False))
        snap = ic.read_snapshot("jpx")
        self.assertEqual((snap["status"], len(snap["rows"]), snap["module"], snap["payload"]), ("ok", 3, "jp", "rows"))
        self.assertEqual([(x["id"], x["status"], x["rows"]) for x in snap["feeds"]], [("jpx", "ok", 3)])

    def test_exception_keeps_the_previous_snapshot(self):
        self.run_one("jp", {"ipo_src_jp": src_module("jpx", jp_rows())})
        good_at = ic.read_snapshot("jpx")["fetched_at"]
        r = self.run_one("jp", {"ipo_src_jp": src_module("jpx", exc=ValueError("HTML drift"))})
        self.assertEqual((r["status"], r["rows"], r["kept_rows"]), ("failed", 0, 3))
        self.assertIn("ValueError: HTML drift", r["error"])
        snap = ic.read_snapshot("jpx")
        self.assertEqual((snap["status"], len(snap["rows"]), snap["fetched_at"]), ("failed", 3, good_at))
        self.assertIn("HTML drift", snap["error"])
        self.assertEqual(snap["feeds"][0]["status"], "failed")

    def test_zero_rows_wrong_type_and_sys_exit_are_failures(self):
        self.run_one("jp", {"ipo_src_jp": src_module("jpx", jp_rows())})
        for mod, needle in ((src_module("jpx", []), "0 rows"), (src_module("jpx", "oops"), "returned str"),
                            (src_module("jpx", {"x": 1}), "without 'pre_ipo'"),
                            (src_module("jpx", exc=SystemExit(1)), "SystemExit"),
                            (src_module("jpx", exc=f.SourceTimeout("no result after 300s")), "SourceTimeout")):
            r = self.run_one("jp", {"ipo_src_jp": mod})
            self.assertEqual(r["status"], "failed", needle)
            self.assertIn(needle, r["error"])
            self.assertEqual(len(ic.read_snapshot("jpx")["rows"]), 3)       # never emptied

    def test_missing_module_is_a_failed_source(self):
        r = self.run_one("cn", {})
        self.assertEqual((r["status"], r["id"]), ("failed", "eastmoney"))
        self.assertIn("import ipo_src_cn", r["error"])
        raw = json.loads(ic.snapshot_path("eastmoney").read_text())
        self.assertEqual((raw["status"], raw["rows"]), ("failed", []))

    def test_pre_ipo_payload_and_its_own_feed_health(self):
        pre = {"pre_ipo": [{"company": "Anthropic", "venues": [], "odds": []}],
               "sources": [{"id": "hyperliquid", "status": "ok", "rows": 3},
                           {"id": "kalshi", "status": "failed", "rows": 0, "error": "HTTP 429"}]}
        mod = src_module("preipo", pre, kind="market_implied",
                         SUB_SOURCES=({"id": "hyperliquid", "name": "HL", "kind": "market_implied"},
                                      {"id": "kalshi", "name": "Kalshi", "kind": "market_implied"}))
        r = self.run_one("preipo", {"ipo_src_preipo": mod})
        self.assertEqual((r["status"], r["rows"], r["payload"]), ("ok", 1, "pre_ipo"))
        feeds = {x["id"]: x for x in ic.read_snapshot("preipo")["feeds"]}
        self.assertTrue(feeds["preipo"]["umbrella"])
        self.assertEqual((feeds["hyperliquid"]["status"], feeds["hyperliquid"]["rows"]), ("ok", 3))
        self.assertEqual((feeds["kalshi"]["status"], feeds["kalshi"]["run_note"]), ("failed", "HTTP 429"))

    def test_feed_health_conventions(self):
        rows = [ic.new_row(id="us:A", name="A", sources=["nasdaq", "sec"]), ic.new_row(id="us:B", name="B", sources=["nasdaq"])]
        us = types.SimpleNamespace(
            SOURCE={"id": "nasdaq", "kind": "exchange_calendar"},
            SUB_SOURCES=[{"id": "nasdaq", "kind": "exchange_calendar"}, {"id": "nyse", "kind": "exchange_calendar"},
                         {"id": "sec", "kind": "official"}],
            source_status=lambda: [{"id": "nasdaq", "status": "ok", "rows": 9, "run_note": "2/2 months"},
                                   {"id": "nyse", "status": "failed", "rows": None, "run_note": "HTTP 403"},
                                   {"id": "sec", "status": "ok", "rows": 4, "run_note": "5 idx days"}])
        got = {x["id"]: x for x in f.feed_health(us, f.describe(us, "us"), rows, rows)}
        self.assertEqual((got["nasdaq"]["status"], got["nasdaq"]["rows"]), ("ok", 2))   # rows that cite the feed
        self.assertEqual((got["nyse"]["status"], got["nyse"]["run_note"]), ("failed", "HTTP 403"))
        self.assertEqual(got["sec"]["rows"], 1)
        hk = types.SimpleNamespace(
            SOURCE={"id": "aastocks", "kind": "tracker"}, SOURCES=[{"id": "aastocks"}, {"id": "hkexnews", "kind": "official"}],
            last_run={"feeds": {"aastocks_upcoming": {"status": "ok", "rows": 2},
                                "aastocks_listed": {"status": "failed", "error": "HTTP 500", "rows": 0},
                                "hkexnews_main": {"status": "failed", "error": "timeout", "rows": 0}}})
        got = {x["id"]: x for x in f.feed_health(hk, f.describe(hk, "hk"), [], [])}
        self.assertEqual(got["aastocks"]["status"], "ok")
        self.assertIn("1/2 pages", got["aastocks"]["run_note"])
        self.assertEqual(got["hkexnews"]["status"], "failed")
        india = types.SimpleNamespace(SOURCE={"id": "nse", "kind": "official"},
                                      SUB_SOURCES=({"id": "nse", "kind": "official"}, {"id": "investorgain"}),
                                      LAST_RUN={"nse": {"status": "failed", "rows": 0, "errors": ["upcoming: HTTP 403"]},
                                                "investorgain": {"status": "ok", "rows": 50}})
        got = {x["id"]: x for x in f.feed_health(india, f.describe(india, "in"), [], [])}
        self.assertEqual((got["nse"]["status"], got["investorgain"]["status"]), ("failed", "ok"))
        self.assertIn("HTTP 403", got["nse"]["run_note"])
        kr = types.SimpleNamespace(SOURCE={"id": "kr38"}, EXTRA_SOURCES=({"id": "kind", "kind": "official"},))
        got = {x["id"]: x for x in f.feed_health(kr, f.describe(kr, "kr"), [], [ic.new_row(id="kr:1", name="x", sources=["kr38"])])}
        self.assertEqual((got["kr38"]["status"], got["kind"]["status"]), ("ok", "failed"))   # nothing cites KIND

    def test_every_feed_down_fails_the_source(self):
        self.run_one("in", {"ipo_src_in": src_module("nse", jp_rows())})
        registry_only = src_module("nse", jp_rows(1), LAST_RUN={"nse": {"status": "failed", "rows": 0}})
        r = self.run_one("in", {"ipo_src_in": registry_only})
        self.assertEqual(r["status"], "failed")
        self.assertIn("every feed", r["error"])
        self.assertEqual(len(ic.read_snapshot("nse")["rows"]), 3)       # the thin result did not replace the good one

    def test_offline_miss_leaves_a_good_snapshot_alone(self):
        self.run_one("jp", {"ipo_src_jp": src_module("jpx", jp_rows())})
        before = ic.snapshot_path("jpx").read_text()
        r = self.run_one("jp", {"ipo_src_jp": src_module("jpx", exc=ic.IpoFetchError("offline: no cached copy"))},
                         offline=True)
        self.assertEqual((r["status"], r["written"]), ("failed", False))
        self.assertEqual(ic.snapshot_path("jpx").read_text(), before)
        ok = self.run_one("jp", {"ipo_src_jp": src_module("jpx", jp_rows(2))}, offline=True)
        snap = ic.read_snapshot("jpx")
        self.assertEqual((ok["status"], len(snap["rows"]), snap["offline"]), ("ok", 2, True))
        self.assertEqual(snap["fetched_at"], json.loads(before)["fetched_at"])   # nothing was fetched: time kept

    def test_a_live_run_served_from_raw_copies_keeps_their_time(self):
        raw = ic.RAW_DIR / "jpx" / "20261013"
        raw.mkdir(parents=True)
        (raw / "new_index.html.meta.json").write_text(json.dumps({"fetched_at": "2026-10-13T06:15:02+08:00"}))
        r = self.run_one("jp", {"ipo_src_jp": src_module("jpx", jp_rows(), hits=0)})      # nothing sent
        self.assertEqual((r["status"], r["requests"]), ("ok", 0))
        at = lambda: json.loads(ic.snapshot_path("jpx").read_text("utf-8"))["fetched_at"]   # noqa: E731 (no age filter)
        self.assertEqual(at(), "2026-10-13T06:15:02+08:00")
        r = self.run_one("jp", {"ipo_src_jp": src_module("jpx", jp_rows(), hits=1)})      # a real fetch: now
        self.assertNotEqual(at(), "2026-10-13T06:15:02+08:00")

    def test_budget_allowances(self):
        order = list(f.MODULES)
        self.assertEqual(sum(f.RESERVE[k] for k in order), f.BUDGET_TOTAL)
        used, allow = 0, {}
        for n, k in enumerate(order):                       # every module spends exactly its reserve
            allow[k] = f.allowance_for(k, order[n + 1:], used)
            used += f.RESERVE[k]
        self.assertEqual(allow, f.RESERVE)
        self.assertEqual(f.allowance_for("us", [], 20), 20)                 # last module takes all the slack
        self.assertEqual(f.allowance_for("jp", order[1:], 0), 1)            # first cannot touch later reserves
        self.assertEqual(f.allowance_for("in", ["us"], 14), 26 - f.RESERVE["us"])   # 26 left, us's reserve held back
        self.assertEqual(f.RESERVE["preipo"], 4 + 1 + 6)                    # Hyperliquid + Polymarket + every Kalshi series
        self.assertEqual(f.allowance_for("us", [], 40), 0)
        self.assertEqual(f.allowance_for("us", [], 55), 0)
        self.assertEqual(f.allowance_for("us", [], 0, total=100), 100)

    def test_run_is_capped_ordered_and_never_stops(self):
        mods = {"ipo_src_jp": src_module("jpx", jp_rows(), hits=1),
                "ipo_src_tw": src_module("twse", exc=RuntimeError("boom"), hits=2),
                "ipo_src_in": src_module("nse", jp_rows(2), hits=9),
                "ipo_src_us": src_module("nasdaq", jp_rows(4), hits=99)}        # greedy: stopped by its allowance
        lines = []
        res = f.run(importer=importer_for(mods), http_factory=FakeHttp, today=TODAY, out=lines.append)
        by = {r["module"]: r for r in res}
        self.assertEqual([r["module"] for r in res], list(f.MODULES))
        self.assertEqual((by["jp"]["status"], by["tw"]["status"], by["in"]["status"]), ("ok", "failed", "ok"))
        self.assertEqual(by["kr"]["status"], "failed")                          # module missing
        self.assertEqual(by["us"]["status"], "failed")
        self.assertIn("budget", by["us"]["error"])
        self.assertTrue(by["us"]["capped"])
        # 1 + 2 + 9 + the 24 left for the US: Korea (its module is missing here) runs last since v1.1 and
        # its reserve of 4 is held back from the greedy module before it
        self.assertEqual(sum(r["requests"] for r in res), f.BUDGET_TOTAL - f.RESERVE["kr"])
        self.assertEqual(f.MODULES[-3:], ("in", "us", "kr"))                    # optional layers last, Korea's last
        self.assertEqual(f.allowance_for("kr", [], 44, total=48), 4)            # a full night: reserve only
        self.assertEqual(f.allowance_for("kr", [], 18, total=30), 12)           # room: list pages + 8 company pages
        self.assertEqual(len(lines), len(f.MODULES) + 1)
        self.assertIn("2/8 sources ok", lines[-1])
        self.assertFalse(by["jp"]["capped"])                    # used its whole allowance, wanted no more
        self.assertIn("budget-capped: us", lines[-1])
        self.assertTrue(all(line.startswith("ipo fetch") for line in lines))

    def test_only_accepts_module_keys_and_feed_ids(self):
        mods = {"ipo_src_us": src_module("nasdaq", jp_rows(), SUB_SOURCES=[{"id": "nasdaq"}, {"id": "nyse"}]),
                "ipo_src_jp": src_module("jpx", jp_rows())}
        imp = importer_for(mods)
        self.assertEqual(f.select(None, imp), (list(f.MODULES), []))
        self.assertEqual(f.select("us,jp", imp), (["jp", "us"], []))            # run order, not argument order
        self.assertEqual(f.select("jpx", imp), (["jp"], []))
        self.assertEqual(f.select("nyse, twse", imp), (["tw", "us"], []))
        self.assertEqual(f.select("nope,jp", imp), (["jp"], ["nope"]))
        lines = []
        res = f.run(only="nyse", importer=imp, http_factory=FakeHttp, today=TODAY, out=lines.append)
        self.assertEqual([r["module"] for r in res], ["us"])
        self.assertEqual(res[0]["requests"], 1)

    def test_main_always_exits_zero(self):
        old = f.run
        try:
            f.run = lambda **kw: (_ for _ in ()).throw(RuntimeError("runner bug"))
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(f.main([]), 0)
            self.assertIn("runner bug", err.getvalue())
            with redirect_stderr(io.StringIO()):
                self.assertEqual(f.main(["--no-such-flag"]), 0)
        finally:
            f.run = old

    def test_timeout_is_not_an_ordinary_exception(self):
        self.assertFalse(issubclass(f.SourceTimeout, Exception))    # `except Exception` in a module cannot eat it

    @unittest.skipUnless(hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread(),
                         "needs SIGALRM on the main thread")
    def test_wall_clock_guard_stops_a_hung_module(self):
        def hung(http, today):
            try:
                time.sleep(5)               # a socket that never answers
            except Exception:               # noqa: BLE001 — the modules guard optional calls like this
                pass
            return jp_rows()
        mod = src_module("jpx")
        mod.fetch = hung
        before = signal.getsignal(signal.SIGALRM)
        t0 = time.monotonic()
        r = self.run_one("jp", {"ipo_src_jp": mod}, timeout_s=1)
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertEqual(r["status"], "failed")
        self.assertIn("SourceTimeout", r["error"])
        self.assertEqual(signal.getsignal(signal.SIGALRM), before)      # handler restored, alarm cleared


# =========================================================================== review hardening (2026-10-13)
def jp_row(**kw):
    base = dict(id="jp:646A", name="Window KK", ticker="646A", market="Japan", cc="JP", exchange="TSE",
                currency="JPY", sources=["jpx"], issue_price=210.0)
    base.update(kw)
    return base


class TestStatusAroundToday(unittest.TestCase):
    """An EXPECTED date is not an event: it never prices or lists a deal by passing."""

    def test_us_expected_pricing_date_never_advances_the_status(self):
        d = {"priced": "2026-10-13"}
        on = ready(status="approved", dates=d)                                   # pricing tonight
        self.assertEqual((on["status"], on["next_event"]), ("approved", {"what": "price", "date": "2026-10-13"}))
        late = ready(status="approved", dates=d, today="2026-10-14")             # slipped, or the calendar lags
        self.assertEqual((late["status"], late["next_event"]), ("approved", None))   # was "allotted"
        much = ready(status="approved", dates=d, today="2026-11-20")
        self.assertEqual(much["status"], "approved")
        listed = ready(status="approved", dates={"list": "2026-10-10"})          # an expected listing date
        self.assertEqual(listed["status"], "approved")                           # was "listed", with no price
        self.assertEqual(ready(status="filed", dates=d, today="2026-10-20")["status"], "approved")   # terms set

    def test_us_rows_the_sources_called_priced_still_follow_the_ladder(self):
        sec = ready(status="closed", dates={"priced": "2026-10-12"})             # 424B4 on file
        self.assertEqual(sec["status"], "allotted")
        self.assertEqual(ready(status="listed", dates={"list": "2026-10-09"})["status"], "listed")
        self.assertEqual(ready(dates={"list": "2026-10-13"})["status"], "listed")   # no source status: dates decide

    def test_other_markets_keep_their_fixed_timetables(self):
        india = dict(id="in:X", market="India", cc="IN", exchange="NSE", currency="INR", ticker="X")
        d = {"open": "2026-10-13", "close": "2026-10-15", "allot": "2026-10-16", "list": "2026-10-21"}
        self.assertEqual(ready(status="approved", dates=d, **india)["status"], "open")
        self.assertEqual(ready(status="approved", dates=d, today="2026-10-16", **india)["status"], "allotted")
        self.assertEqual(ready(status="approved", dates=d, today="2026-10-21", **india)["status"], "listed")

    def test_week_precision_is_a_window_not_a_day(self):
        us = dict(status="approved", date_precision="week", dates={"priced": "2026-10-12"})    # "w/k of 10/12"
        for day in ("2026-10-12", "2026-10-13", "2026-10-16", "2026-10-18"):
            r = ready(today=day, **us)
            self.assertEqual((r["status"], r["next_event"]), ("approved", {"what": "price", "date": "2026-10-12"}), day)
        over = ready(today="2026-10-19", **us)
        self.assertEqual((over["status"], over["next_event"]), ("approved", None))
        jp = jp_row(status="closed", date_precision="week", dates={"approved": "2026-09-08", "list": "2026-10-12"})
        mid = ready(today="2026-10-14", **jp)                                    # inside JPX's listing window
        self.assertEqual((mid["status"], mid["next_event"]), ("closed", {"what": "list", "date": "2026-10-12"}))
        self.assertEqual(ready(today="2026-10-17", **jp)["status"], "closed")
        self.assertEqual(ready(today="2026-10-18", **jp)["status"], "listed")    # the window's last day: it has listed
        day = ready(today="2026-10-12", **dict(jp, date_precision="day"))
        self.assertEqual(day["status"], "listed")                                # a firm day still lists on the day

    def test_next_event_of_a_dated_deal_is_unchanged(self):
        d = {"open": "2026-10-10", "close": "2026-10-14", "allot": "2026-10-16", "list": "2026-10-20"}
        india = dict(id="in:X", market="India", cc="IN", exchange="NSE", currency="INR", ticker="X")
        self.assertEqual(ready(dates=d, **india)["next_event"], {"what": "close", "date": "2026-10-14"})
        self.assertEqual(ready(dates=d, today="2026-10-14", **india)["next_event"], {"what": "close", "date": "2026-10-14"})
        self.assertEqual(ready(dates=d, today="2026-10-16", **india)["next_event"], {"what": "list", "date": "2026-10-20"})
        self.assertIsNone(ready(dates=d, today="2026-10-21", **india)["next_event"])


class TestTvEvidence(TmpData):
    """TradingView is the only thing that may turn an expected US deal — or a window — into a listing."""

    def tv(self, rows, bars, today=TODAY):
        def scan(tickers, columns):
            return {s: {c: bars[s].get(c) for c in columns} for s in tickers if s in bars}
        return b.tv_pass(rows, today, b.Fx(), scan=scan, now=NOW, day1={}, sleep=no_sleep)

    def test_expected_us_deal_flips_only_on_a_bar_at_or_after_its_date(self):
        first = dict(TV["NASDAQ:TRXB"], change_abs=None)                         # Monday 12 Oct, first bar ever
        r = ready(id="us:TRXB", ticker="TRXB", status="approved", price_lo=13.0, price_hi=15.0,
                  dates={"priced": "2026-10-12"})
        self.assertEqual(r["status"], "approved")                                # the date alone did nothing
        info = self.tv([r], {"NASDAQ:TRXB": first})
        self.assertEqual((r["status"], r["dates"]["list"], r["date_precision"]), ("listed", "2026-10-12", "day"))
        self.assertEqual((r["listing"]["last"], r["listing"]["last_asof"], info["flipped"]), (14.03, "2026-10-12", 1))
        early = ready(id="us:RTSN", ticker="RTSN", status="approved", dates={"priced": "2026-10-13"})
        self.tv([early], {"NASDAQ:RTSN": TV["NASDAQ:RTSN"]})                     # bar is from before the date
        self.assertEqual((early["status"], early["listing"]), ("approved", None))
        ahead = ready(id="us:TRXB", ticker="TRXB", status="approved", dates={"priced": "2026-10-15"})
        self.assertEqual(self.tv([ahead], {"NASDAQ:TRXB": first})["asked"], 0)   # not due: never asked

    def test_a_later_bar_proves_trading_but_not_the_day(self):
        r = ready(id="us:TRXB", ticker="TRXB", status="approved", date_precision="week",
                  dates={"priced": "2026-10-05"}, today=TODAY)                  # "w/k of 10/05", calendar stale
        self.tv([r], {"NASDAQ:TRXB": TV["NASDAQ:TRXB"]})                         # change_abs 0.03: not its first bar
        self.assertEqual((r["status"], r["dates"]["list"], r["date_precision"]), ("listed", "2026-10-05", "week"))
        self.assertEqual(r["listing"]["last"], 14.03)

    def test_a_window_becomes_a_day_on_the_first_bar(self):
        bars = {"TSE:646A": dict(TV["TSE:646A"], change_abs=None)}               # Tuesday 13 Oct in Tokyo
        r = ready(**jp_row(status="closed", date_precision="week", dates={"list": "2026-10-12"}))
        self.assertEqual(r["status"], "closed")
        self.tv([r], bars)
        self.assertEqual((r["status"], r["dates"]["list"], r["date_precision"]), ("listed", "2026-10-13", "day"))
        later = ready(**jp_row(status="closed", date_precision="week", dates={"list": "2026-10-12"}))
        self.tv([later], {"TSE:646A": TV["TSE:646A"]})                           # a later bar: the day stays unknown
        self.assertEqual((later["status"], later["dates"]["list"], later["date_precision"]),
                         ("listed", "2026-10-12", "week"))

    def test_listing_day_bar_with_a_previous_close_is_not_a_day_one_capture(self):
        late = {"close": 41.5, "open": 45.0, "change_abs": -1.2}                 # the source's date is a day late
        self.assertIsNone(b.day1_from_bar("2026-10-13", "2026-10-13", True, late))
        self.assertEqual(b.day1_from_bar("2026-10-13", "2026-10-13", True, dict(late, change_abs=None))["close"], 41.5)
        self.assertEqual(b.day1_from_bar("2026-10-13", "2026-10-13", True, {"close": 41.5})["close"], 41.5)  # column absent


class TestMarketDataRule(TmpData):
    """Post-listing prices are TradingView's or nothing."""

    TRACKER_PRICES = {"open": 45.0, "day1_close": 44.1, "day1_ret": 13.6, "last": 39.82, "last_asof": "2026-10-13",
                      "since_ret": -9.5, "bench_ret": None, "bench": None}

    def test_a_source_listing_block_never_survives_coerce(self):
        notes = []
        r = b.coerce_row(R(status="listed", dates={"list": "2026-10-09"}, listing=dict(self.TRACKER_PRICES)), notes)
        self.assertIsNone(r["listing"])
        self.assertTrue(any("TradingView only" in n for n in notes))
        quiet = []
        self.assertIsNone(b.coerce_row(R(listing={k: None for k in self.TRACKER_PRICES}), quiet)["listing"])
        self.assertEqual(quiet, [])                                              # an all-null block is not news

    def test_tracker_prices_in_a_snapshot_do_not_reach_the_file(self):
        snap = copy.deepcopy(SNAPS["aastocks"])
        for row in snap["rows"]:
            row["listing"] = dict(self.TRACKER_PRICES)                           # as if AAStocks' "Last" were read
        self.install("aastocks", snap)
        self.install("jpx")
        mods = importer_for({k: v for k, v in fake_modules().items() if k in ("ipo_src_hk", "ipo_src_jp")})
        res = self.build(use_tv=False, importer=mods)
        hk = [r for r in res["env"]["rows"] if r["market"] == "Hong Kong"]
        self.assertEqual(len(hk), 3)
        self.assertTrue(all(r["listing"] is None for r in hk))
        self.assertNotIn("39.82", json.dumps(res["env"]))
        self.assertEqual(res["problems"], [])

    def test_contract_names_a_price_with_no_tradingview_provenance(self):
        px = dict(self.TRACKER_PRICES)
        no_sym = ready(id="kr:n1", market="Korea", cc="KR", currency="KRW", exchange="KRX", ticker=None,
                       status="listed", dates={"list": "2026-10-09"})
        no_sym["listing"] = dict(px)
        self.assertTrue(any("no TradingView symbol" in p for p in b.row_problems(no_sym)))
        live = ready(status="approved", dates={"priced": "2026-10-20"})
        live["listing"] = dict(px)
        self.assertTrue(any("listing prices on a approved row" in p for p in b.row_problems(live)))
        undated = ready(status="listed", dates={"list": "2026-10-09"})
        undated["listing"] = dict(px, last_asof=None)
        self.assertTrue(any("without its session date" in p for p in b.row_problems(undated)))
        ok = ready(status="listed", dates={"list": "2026-10-09"})
        ok["listing"] = dict(px)
        self.assertEqual(b.row_problems(ok), [])

    def test_demand_figures_need_their_source(self):
        india = dict(id="in:X", market="India", cc="IN", exchange="NSE", currency="INR", ticker="X", price_hi=289.0)
        bare = ready(gmp={"value": 85.0}, **india)
        self.assertTrue(any("gmp without source/asof" in p for p in b.row_problems(bare)))
        cited = ready(gmp={"value": 85.0, "source": "InvestorGain", "asof": "2026-10-13T09:02:00+05:30"}, **india)
        self.assertEqual(b.row_problems(cited), [])
        self.assertEqual(cited["gmp"]["pct"], 29.41)
        self.assertTrue(any("sub without a source" in p for p in b.row_problems(ready(sub={"total": 2.26}, **india))))
        self.assertTrue(any("demand without a source" in p
                            for p in b.row_problems(ready(demand={"oversub_x": 8.1}, **india))))
        self.assertTrue(any("pre_price without a source" in p
                            for p in b.row_problems(ready(pre_price={"value": 66.0}, **india))))

    def test_required_fields_and_unknown_boards(self):
        notes = []
        r = b.coerce_row(R(board="BSE"), notes)                                  # the Beijing rows' first spelling
        self.assertIsNone(r["board"])
        self.assertTrue(any("board 'bse'" in n for n in notes))
        self.assertEqual(b.coerce_row(R(board=" Main "))["board"], "main")
        no_ccy = ready()
        no_ccy["currency"] = None
        self.assertIn("currency empty", b.row_problems(no_ccy))
        self.assertIn("cc empty", b.row_problems({**ready(), "cc": None}))

    def test_a_row_without_a_currency_is_not_sized_in_dollars(self):
        fx = b.Fx()
        self.assertIsNone(fx.rate(None))                                         # was 1.0: read as USD
        self.assertIsNone(fx.rate(""))
        self.assertIsNone(fx.to_usd(1_000_000, None))
        self.assertEqual(fx.to_usd(1_000_000, "usd"), 1_000_000)
        self.assertEqual(fx.rate(" inr "), INR_TABLE)
        row = b.coerce_row(ic.new_row(id="zz:1", name="Nowhere plc", shares_offered=1_000_000, issue_price=10.0,
                                      sources=["x"]))
        b.derive_row(row, TODAY, fx)                                             # no market, no cc, no currency
        self.assertEqual((row["deal_size_lc"], row["deal_size_usd"], row["size_bucket"]), (10_000_000.0, None, None))

    def test_scrub_catches_camel_case(self):
        dropped = []
        obj = {"gmp": {"value": 1, "fairValue": 2, "upsidePct": 3, "operatingNote": "kept"}, "TargetPrice": 9}
        b._scrub(obj, "x", dropped)
        self.assertEqual(obj, {"gmp": {"value": 1, "operatingNote": "kept"}})
        self.assertEqual(sorted(dropped), ["x.TargetPrice", "x.gmp.fairValue", "x.gmp.upsidePct"])


class TestPreIpoContract(unittest.TestCase):
    def entry(self, **kw):
        e = {"company": "Anthropic", "anchor": {"round_date": "2026-05-28", "round_val_usd_bn": 965.0,
                                                "filed_status": "private"},
             "venues": [{"venue": "HL-io", "coin": "io:ANTH", "unit": "val_usd_bn", "value": 1210.5, "oracle": 1208.0,
                         "oi_usd": 4.1e7, "vol24_usd": 9.9e6, "funding_1h": 1e-5, "asof": "2026-10-13T15:58:00+08:00",
                         "quality": "A", "url": "https://app.hyperliquid.xyz"}],
             "odds": [{"venue": "PM", "question": "Anthropic IPO by December 31?", "prob": 0.12, "vol_usd": 5e5,
                       "end": "2026-12-31", "rule": "first trade", "url": "https://polymarket.com"}],
             "brackets": [{"label": "<1.25T", "prob": 0.02}]}
        e.update(kw)
        return e

    def test_real_shape_passes(self):
        self.assertEqual(b.pre_ipo_problems(b.clean_pre_ipo([self.entry()])), [])
        fixture = json.loads((FIX / "build_snap_preipo.json").read_text("utf-8"))["rows"]
        self.assertEqual(b.pre_ipo_problems(b.clean_pre_ipo(fixture)), [])

    def test_bad_values_are_named(self):
        bad = self.entry()
        bad["venues"][0].update(unit="usd", value=0)
        bad["odds"][0]["prob"] = 70                                              # a percentage, not a probability
        bad["brackets"][0]["prob"] = None
        bad["anchor"]["filed_status"] = "soon"
        text = " ".join(b.pre_ipo_problems([bad]))
        for frag in ("venue 'io:ANTH'", "odds 'Anthropic IPO by", "filed_status 'soon'", "bracket '<1.25T'"):
            self.assertIn(frag, text)
        self.assertIn("bracket", " ".join(b.pre_ipo_problems([self.entry(brackets=[{"label": "x", "prob": 1.5}])])))
        self.assertIn("odds end", " ".join(b.pre_ipo_problems(
            [self.entry(odds=[dict(self.entry()["odds"][0], end="Dec 31")])])))
        self.assertIn("company missing", b.pre_ipo_problems([{"venues": []}])[0])
        leak = self.entry()
        leak["venues"][0]["fair_value"] = 1300
        self.assertIn("forbidden key", " ".join(b.pre_ipo_problems([leak])))
        self.assertEqual(b.pre_ipo_problems(b.clean_pre_ipo([leak])), [])        # the build scrubs it first

    def test_a_topic_has_no_filing_stage(self):
        """v1.1: "Largest IPO of 2026" is a market question, not a company — kind "topic", stage null."""
        topic = {"company": "Largest IPO of 2026", "kind": "topic",
                 "anchor": {"round_date": None, "round_val_usd_bn": None, "filed_status": None}, "venues": [],
                 "odds": [{"venue": "PM", "question": "Will Anthropic have the highest IPO Market Cap 2026?",
                           "prob": 0.523, "vol_usd": 1e5, "end": "2027-01-01", "rule": "first trade", "url": "u"}],
                 "brackets": []}
        out = b.clean_pre_ipo([topic, self.entry()])
        self.assertEqual(b.pre_ipo_problems(out), [])
        self.assertEqual((out[0]["kind"], out[0]["anchor"]["filed_status"]), ("topic", None))    # not "private"
        self.assertEqual(list(out[0])[:5], ["company", "anchor", "venues", "odds", "brackets"])
        self.assertNotIn("kind", out[1])
        self.assertEqual(out[1]["anchor"]["filed_status"], "private")
        # a company still always has a stage: a missing one is defaulted, a null one in the file is named
        blank = self.entry()
        blank["anchor"]["filed_status"] = None
        self.assertEqual(b.clean_pre_ipo([blank])[0]["anchor"]["filed_status"], "private")
        self.assertIn("anchor.filed_status None", " ".join(b.pre_ipo_problems([blank])))
        # the old shape of the same entry (no kind) keeps the old default until the source is re-fetched
        old = {k: v for k, v in topic.items() if k != "kind"}
        self.assertEqual(b.clean_pre_ipo([old])[0]["anchor"]["filed_status"], "private")
        # a topic may not carry a stage, and kind is a closed vocabulary
        self.assertIn("a topic with anchor.filed_status 'private'",
                      " ".join(b.pre_ipo_problems([dict(topic, anchor=dict(topic["anchor"], filed_status="private"))])))
        self.assertIn("kind 'theme'", " ".join(b.pre_ipo_problems([self.entry(kind="theme")])))
        self.assertEqual(b.pre_ipo_problems([self.entry(kind="company")]), [])
        # the offer-valuation rule is called "pricing" since v1.1; the checker has no rule vocabulary to trip on
        priced = self.entry(odds=[dict(self.entry()["odds"][0], rule="pricing")])
        self.assertEqual(b.pre_ipo_problems(b.clean_pre_ipo([priced])), [])

    def test_a_market_that_pays_on_no_ipo_never_reaches_the_file(self):
        """Verification pass: the source leaves "Will X NOT IPO by …" out; the build drops any that still
        arrives (an older snapshot, a wording the source does not know) and the checker names one."""
        base = self.entry()["odds"][0]
        nots = [dict(base, question=q) for q in (
            "Will Anthropic not IPO by December 31, 2026?", "No IPO by December 31, 2027",
            "Will Anthropic remain private through 2026?", "Anthropic does not confirm an IPO before Jan 1, 2027?")]
        e = self.entry(odds=[base] + nots)
        text = " ".join(b.pre_ipo_problems([e]))
        self.assertEqual(text.count("pays on NO IPO"), 4)
        out = b.clean_pre_ipo([e])
        self.assertEqual([o["question"] for o in out[0]["odds"]], ["Anthropic IPO by December 31?"])
        self.assertEqual(b.pre_ipo_problems(out), [])
        fixture = json.loads((FIX / "build_snap_preipo.json").read_text("utf-8"))["rows"]
        kept = b.clean_pre_ipo(fixture)
        self.assertFalse([o["question"] for x in kept for o in x["odds"] if ic.negated_ipo_question(o["question"])])

    def test_envelope_check_covers_the_pre_ipo_block(self):
        env = {"as_of": TODAY, "built_at": "x", "method": "m", "sources": [], "fx_per_usd": {}, "rows": [],
               "stats": {k: None for k in ("counts_by_status", "counts_by_market", "open_size_usd", "week_count",
                                           "week_size_usd", "pace_4w", "pace_26w_avg", "debut_above_offer_pct",
                                           "debut_median_since_pct", "gmp_breadth_pct", "gmp_top", "window_word",
                                           "matrix")},
               "pre_ipo": [self.entry(odds=[{"venue": "KAL", "question": "q", "prob": -0.1}])]}
        self.assertTrue(any("pre_ipo Anthropic" in p for p in b.validate_envelope(env)))


def two_feed_module(rows, failed=(), **attrs):
    """A US-shaped module: three feeds, source_status() says which of them failed tonight."""
    subs = [{"id": "nasdaq", "kind": "exchange_calendar"}, {"id": "nyse", "kind": "exchange_calendar"},
            {"id": "sec", "kind": "official"}]
    m = src_module("nasdaq", rows, kind="exchange_calendar", SUB_SOURCES=subs,
                   source_status=lambda: [{"id": s["id"], "status": "failed" if s["id"] in failed else "ok",
                                           "run_note": "HTTP 403" if s["id"] in failed else None} for s in subs],
                   **attrs)
    m.SOURCE["markets"] = ["United States"]
    return m


def us_rows(*specs):
    return [ic.new_row(id=i, name=n, ticker=i.split(":")[1] if not i.startswith("us:_") else None,
                       market="United States", cc="US", currency="USD", status="approved", sources=list(s))
            for i, n, s in specs]


class TestFeedLevelStaleRule(TmpData):
    """Spec §3 one level down: a feed that fails keeps ITS rows for three days, like a whole source does."""

    LAST_NIGHT = [("us:CTY", "City Therapeutics, Inc.", ("nasdaq", "nyse", "sec")),
                  ("us:IAM", "Iam Robotics Corp", ("nasdaq",)),
                  ("us:_yhte_holdings", "YHTE Holdings Ltd", ("nasdaq",)),
                  ("us:BIAI", "Biai Inc", ("nyse",)),
                  ("us:_filer", "Filer Only Inc", ("sec",))]

    def run_one(self, mod, **kw):
        kw.setdefault("http_factory", FakeHttp)
        return f.run_source("us", TODAY, importer=importer_for({"ipo_src_us": mod}), **kw)

    def test_rows_of_the_failed_feed_are_kept_and_say_when_they_were_seen(self):
        self.run_one(two_feed_module(us_rows(*self.LAST_NIGHT)))
        seen = ic.read_snapshot("nasdaq")["fetched_at"]
        # tonight Nasdaq is down: NYSE still has CTY and BIAI, and now gives YHTE its ticker
        tonight = us_rows(("us:CTY", "City Therapeutics, Inc.", ("nyse", "sec")), ("us:BIAI", "Biai Inc", ("nyse",)),
                          ("us:YHTE", "YHTE Holdings Ltd", ("nyse",)), ("us:_filer", "Filer Only Inc", ("sec",)))
        r = self.run_one(two_feed_module(tonight, failed=("nasdaq",)))
        self.assertEqual((r["status"], r["rows"], r["carried"]), ("ok", 5, 1))
        snap = ic.read_snapshot("nasdaq")
        by = {x["id"]: x for x in snap["rows"]}
        self.assertEqual(set(by), {"us:CTY", "us:BIAI", "us:YHTE", "us:_filer", "us:IAM"})
        self.assertEqual(by["us:IAM"]["_seen_at"], seen)                         # only Nasdaq knew it: kept
        self.assertNotIn("_seen_at", by["us:CTY"])                               # tonight's own row
        self.assertNotIn("us:_yhte_holdings", by)                                # same deal under a new id: no twin
        feed = {x["id"]: x for x in snap["feeds"]}["nasdaq"]
        self.assertEqual((feed["status"], feed["rows"]), ("failed", 1))
        self.assertIn("1 rows kept from the last good fetch", feed["run_note"])
        self.assertIn("kept from a failed feed", f.summary_line(r))

    def test_kept_rows_age_from_the_fetch_that_saw_them_and_then_drop(self):
        old = us_rows(*self.LAST_NIGHT)
        tonight = us_rows(("us:BIAI", "Biai Inc", ("nyse",)))
        prev = {"fetched_at": "2026-10-10T06:15:00+08:00", "payload": "rows", "rows": old}
        feeds = [{"id": "nasdaq", "status": "failed"}, {"id": "nyse", "status": "ok"}, {"id": "sec", "status": "ok"}]
        at = lambda d: dt.datetime.fromisoformat(f"2026-10-{d}T06:15:00+08:00")      # noqa: E731
        kept, per = f.carry_failed_feeds(None, prev, tonight, feeds, now=at(12))
        self.assertEqual(({r["id"] for r in kept}, per), ({"us:CTY", "us:IAM", "us:_yhte_holdings"}, {"nasdaq": 3}))
        self.assertEqual({r["_seen_at"] for r in kept}, {"2026-10-10T06:15:00+08:00"})
        # the next night's snapshot holds those kept rows: their clock is still the 10th, not last night
        prev2 = {"fetched_at": "2026-10-12T06:15:00+08:00", "payload": "rows", "rows": tonight + kept}
        self.assertEqual(len(f.carry_failed_feeds(None, prev2, tonight, feeds, now=at(13))[0]), 3)
        self.assertEqual(f.carry_failed_feeds(None, prev2, tonight, feeds, now=at(14))[0], [])   # past 3 days

    def test_nothing_is_kept_when_it_should_not_be(self):
        prev = {"fetched_at": "2026-10-13T06:15:00+08:00", "payload": "rows", "rows": us_rows(*self.LAST_NIGHT)}
        tonight = us_rows(("us:BIAI", "Biai Inc", ("nyse",)))
        now = dt.datetime.fromisoformat("2026-10-14T06:15:00+08:00")
        all_ok = [{"id": s, "status": "ok"} for s in ("nasdaq", "nyse", "sec")]
        self.assertEqual(f.carry_failed_feeds(None, prev, tonight, all_ok, now=now), ([], {}))    # a deal just left
        all_bad = [{"id": s, "status": "failed"} for s in ("nasdaq", "nyse", "sec")]
        self.assertEqual(f.carry_failed_feeds(None, prev, tonight, all_bad, now=now), ([], {}))   # whole-source rule
        pre = dict(prev, payload="pre_ipo")
        one_bad = [{"id": "nasdaq", "status": "failed"}, {"id": "nyse", "status": "ok"}]
        self.assertEqual(f.carry_failed_feeds(None, pre, tonight, one_bad, now=now), ([], {}))
        self.assertEqual(f.carry_failed_feeds(None, {}, tonight, one_bad, now=now), ([], {}))
        # the module's own norm_name decides what "the same deal" is
        mod = types.SimpleNamespace(norm_name=lambda s: str(s).lower().replace(", inc.", "").replace(" inc", ""))
        renamed = us_rows(("us:IAMR", "IAM ROBOTICS CORP", ("nyse",)))
        kept, _ = f.carry_failed_feeds(mod, prev, renamed, one_bad, now=now)
        self.assertNotIn("us:IAM", {r["id"] for r in kept})

    def test_offline_replay_keeps_nothing_and_makes_no_fx_call(self):
        self.run_one(two_feed_module(us_rows(*self.LAST_NIGHT)))
        r = self.run_one(two_feed_module(us_rows(("us:BIAI", "Biai Inc", ("nyse",))), failed=("nasdaq",)), offline=True)
        self.assertEqual((r["rows"], r["carried"]), (1, 0))                      # a cache miss is not an outage
        seen = []

        def fetch(http, today):
            seen.append(ic.FX_LIVE)
            return jp_rows()
        mod = types.SimpleNamespace(SOURCE={"id": "jpx", "kind": "official", "markets": ["Japan"]}, fetch=fetch)
        ic.FX_LIVE = True
        try:
            f.run(only="jp", offline=True, importer=importer_for({"ipo_src_jp": mod}), http_factory=FakeHttp,
                  out=lambda s: None)
            self.assertEqual((seen, ic.FX_LIVE), ([False], True))                # off inside the run, restored after
        finally:
            ic.FX_LIVE = False

    def test_build_ignores_the_bookkeeping_key(self):
        row = us_rows(("us:IAM", "Iam Robotics Corp", ("nasdaq",)))[0]
        row["_seen_at"] = "2026-10-12T06:15:00+08:00"
        out = b.derive_row(b.coerce_row(row), TODAY, b.Fx())
        self.assertEqual(list(out), list(ic.ROW_KEYS))
        self.assertEqual(b.row_problems(out), [])


class TestLedger(TmpData):
    """The pace average counts listings, not ids."""

    def kr(self, rid, name="디티에스", day="2026-10-06", status="listed"):
        return ready(id=rid, name=name, market="Korea", cc="KR", currency="KRW", exchange="KRX", ticker=None,
                     status=status, dates={"list": day}, sources=["kr38"])

    def test_a_deal_whose_id_changed_is_counted_once(self):
        self.assertEqual(b.update_ledger([self.kr("kr:n2306")], TODAY), [("Korea", "2026-10-06")])
        # the tracker is down the next night: the same listing arrives under KIND's id
        got = b.update_ledger([self.kr("kr:kind-20250929000071", name="디티에스(주)")], TODAY)
        self.assertEqual(got, [("Korea", "2026-10-06")])
        led = json.loads((ic.IPO_DIR / "listed_ledger.json").read_text("utf-8"))
        self.assertEqual(list(led["ids"]), ["kr:kind-20250929000071"])
        back = b.update_ledger([self.kr("kr:n2306")], TODAY)                    # and back again: still one
        self.assertEqual(back, [("Korea", "2026-10-06")])

    def test_two_deals_stay_two_and_old_entries_are_kept_past_the_sources_window(self):
        a, c = self.kr("kr:n1", name="에이"), self.kr("kr:n2", name="씨", day="2026-10-07")
        self.assertEqual(len(b.update_ledger([a, c], TODAY)), 2)
        self.assertEqual(len(b.update_ledger([c], TODAY)), 2)                   # a row the source dropped stays
        same_name_other_market = ready(id="jp:646A", name="에이", market="Japan", cc="JP", currency="JPY",
                                       exchange="TSE", ticker="646A", status="listed", dates={"list": "2026-10-06"})
        self.assertEqual(len(b.update_ledger([c, same_name_other_market], TODAY)), 3)
        self.assertEqual(len(b.update_ledger([], "2027-04-01")), 3)             # outlives the sources' 120 days
        self.assertEqual(len(b.update_ledger([], "2027-05-01")), 0)             # 200 days on: forgotten

    def test_the_first_ledger_shape_is_still_read(self):
        (ic.IPO_DIR / "listed_ledger.json").write_text(json.dumps(
            {"since": "2026-10-13", "ids": {"us:OLD": ["United States", "2026-09-01"], "bad": "x"}}))
        got = b.update_ledger([self.kr("kr:n1")], TODAY)
        self.assertEqual(sorted(got), [("Korea", "2026-10-06"), ("United States", "2026-09-01")])

    def test_a_listing_that_is_no_longer_one_leaves_the_ledger(self):
        b.update_ledger([self.kr("kr:n1")], TODAY)
        postponed = self.kr("kr:n1", status="approved", day="2026-10-27")        # the source moved the listing out
        self.assertEqual(postponed["status"], "approved")
        self.assertEqual(b.update_ledger([postponed], TODAY), [])


class TestCarryFromLastBuild(unittest.TestCase):
    """A night without TradingView reuses the last build's TradingView facts — and only those."""

    def prev(self, **kw):
        row = ready(id="cn:603448", name="某科技", ticker="603448", market="China", cc="CN", exchange="SSE",
                    currency="CNY", issue_price=10.0, status="listed", dates={"list": "2026-10-09"},
                    sector="Industrials", sources=["eastmoney"])
        row["listing"] = {**{k: None for k in b.NESTED["listing"]}, "last": 12.5, "last_asof": "2026-10-12",
                          "since_ret": 25.0}
        row.update(kw)
        return row

    def tonight(self, **kw):
        base = dict(id="cn:603448", name="某科技", ticker="603448", market="China", cc="CN", exchange="SSE",
                    currency="CNY", issue_price=10.0, status="listed", dates={"list": "2026-10-09"},
                    sector="Consumer Discretionary", sources=["eastmoney"])     # the source's own keyword guess
        base.update(kw)
        return ready(**base)

    def test_price_date_and_tradingview_sector_are_kept(self):
        r = self.tonight()
        self.assertEqual(b.carry_from_prev([r], [self.prev()], TODAY), 1)
        self.assertEqual((r["listing"]["last"], r["listing"]["last_asof"], r["listing"]["since_ret"]),
                         (12.5, "2026-10-12", 25.0))
        self.assertEqual(r["sector"], "Industrials")                # was the source's guess again for one night
        self.assertEqual(b.row_problems(r), [])

    def test_too_old_or_unpriced_last_time_carries_nothing(self):
        old = self.tonight()
        self.assertEqual(b.carry_from_prev([old], [self.prev()], "2026-10-20"), 0)       # 8 days: past the limit
        self.assertIsNone(old["listing"])
        self.assertEqual(old["sector"], "Consumer Discretionary")
        never = self.tonight()
        self.assertEqual(b.carry_from_prev([never], [self.prev(listing=None)], TODAY), 0)
        self.assertEqual(never["sector"], "Consumer Discretionary")                      # no TradingView read to trust
        blank = self.tonight(sector="Other")
        b.carry_from_prev([blank], [self.prev(listing=None)], TODAY)
        self.assertEqual(blank["sector"], "Industrials")                                 # an empty sector still fills

    def test_a_sector_the_source_declined_is_not_brought_back(self):
        """Verification pass: 진코스텍 (a mask-pack maker, 업종 기타 화학제품 제조업) read "Materials" on the
        first night. The table now declines that class — and the last build's "Materials" must not come
        back through the carry, or a withdrawn guess would stay in the file for good."""
        kw = dict(id="kr:n2320", name="진코스텍", ticker="250030", market="Korea", cc="KR", exchange="KRX",
                  currency="KRW", status="listed", dates={"list": "2026-10-09"}, sources=["kr38"])
        prev = ready(sector="Materials", industry="기타 화학제품 제조업", **kw)
        declined = ready(sector="Other", industry="기타 화학제품 제조업", **kw)
        b.carry_from_prev([declined], [prev], TODAY)
        self.assertEqual((declined["sector"], declined["industry"]), ("Other", "기타 화학제품 제조업"))
        # a row whose sector layer is simply missing tonight (no industry text either) still fills
        missing = ready(**kw)
        b.carry_from_prev([missing], [prev], TODAY)
        self.assertEqual((missing["sector"], missing["industry"]), ("Materials", "기타 화학제품 제조업"))
        # a row that is not listed never took anything from the last build, and still does not
        early = ready(**dict(kw, status="allotted", dates={}))
        b.carry_from_prev([early], [prev], TODAY)
        self.assertEqual((early["sector"], early["industry"]), ("Other", None))

    def test_an_english_name_is_kept_for_a_row_that_has_not_listed(self):
        kw = dict(id="tw:7872", name="登豐", ticker="7872", market="Taiwan", cc="TW", exchange="TPEX",
                  currency="TWD", status="approved", dates={"approved": "2026-09-01"}, sources=["twse"])
        prev = ready(name_en="Green Solution Technology Co", **kw)
        tonight = ready(**kw)                                       # TradingView gave nothing tonight
        self.assertEqual(b.carry_from_prev([tonight], [prev], TODAY), 0)       # the count is prices carried
        self.assertEqual(tonight["name_en"], "Green Solution Technology Co")
        self.assertIsNone(tonight["listing"])
        # the 2-4 letter symbol the first night wrote as a name is not brought back
        sym = ready(**kw)
        b.carry_from_prev([sym], [ready(name_en="GS", **kw)], TODAY)
        self.assertIsNone(sym["name_en"])
        # a name the source gives tonight is never replaced, and a readable name takes none
        own = ready(name_en="Source Name Co", **kw)
        b.carry_from_prev([own], [prev], TODAY)
        self.assertEqual(own["name_en"], "Source Name Co")
        latin = ready(**dict(kw, name="Green Solution"))
        b.carry_from_prev([latin], [prev], TODAY)
        self.assertIsNone(latin["name_en"])

    def test_a_row_that_lost_its_symbol_takes_no_price(self):
        r = self.tonight(exchange="BJSE")                           # no TradingView prefix: nothing can vouch for it
        self.assertIsNone(r["tv_symbol"])
        self.assertEqual(b.carry_from_prev([r], [self.prev()], TODAY), 0)
        self.assertIsNone(r["listing"])
        self.assertEqual(b.row_problems(r), [])

    def test_a_spac_stays_financials(self):
        r = self.tonight(id="us:PAXGU", name="Pine Tree Acquisition Corp.", ticker="PAXGU", market="United States",
                         cc="US", exchange="NASDAQ", currency="USD", is_spac=True, sector="Financials")
        b.carry_from_prev([r], [self.prev(id="us:PAXGU", sector="Health Care")], TODAY)
        self.assertEqual((r["sector"], r["listing"]["last"]), ("Financials", 12.5))


if __name__ == "__main__":
    unittest.main()
