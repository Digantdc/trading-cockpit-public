"""pipeline/ipo_hist_common.py — IPO history shared helpers (no network).

REAL FUNCTIONS UNDER TEST: new_row / validate_row / make_id / hk_code5 (the contract's id rule), is_spac
(name + US $10 unit rule), is_reit, month_list / months_back / weekdays_apart, dedupe_listings (one
deal printed twice merges; a recycled code years apart stays two rows, the older one '@'-suffixed with
its TradingView symbol cleared), merge_rows (new non-blank wins, old fills blanks), the checkpoint
round trip, cached_get (archive served, offline refusal, only 2xx archived), FxHistory (listing-month
average -> current live-feed FX -> table), day1_and_since (the contract's split guard and since-offer
formula), columnar / rows_from_columnar / stats_by_year.
"""
import datetime as dt
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402

ic.FX_LIVE = False


def _row(**kw):
    base = dict(id="us:ABC", ticker="ABC", tv_symbol="NASDAQ:ABC", name="Abc Inc.", market="United States",
                cc="US", exchange="NASDAQ", board="global", list_date="2024-05-01", currency="USD",
                issue_price=10.0, deal_size_lc=1e8, deal_size_usd=1e8)
    base.update(kw)
    return hc.new_row(**base)


class TestRows(unittest.TestCase):
    def test_new_row_has_every_contract_column_and_defaults(self):
        r = hc.new_row(id="jp:480A", cc="JP", name="LiB", list_date="2025-12-25")
        self.assertEqual(list(r)[:len(hc.COLS)], hc.COLS)
        self.assertEqual(r["market"], "Japan")
        self.assertEqual(r["sector"], "Other")
        self.assertEqual(r["lead_managers"], [])
        self.assertIs(r["is_spac"], False)
        self.assertEqual(hc.validate_row(r), [])

    def test_unknown_key_raises_but_private_key_is_allowed(self):
        with self.assertRaises(TypeError):
            hc.new_row(id="us:X", status="listed")
        r = hc.new_row(id="us:X", cc="US", name="X", list_date="2021-01-04", _deal_id="1-2")
        self.assertEqual(r["_deal_id"], "1-2")
        self.assertEqual(hc.validate_row(r), [])

    def test_contract_columns_are_exactly_the_brief_list(self):
        self.assertEqual(hc.COLS, ["id", "ticker", "tv_symbol", "name", "name_en", "market", "cc", "exchange",
                                   "board", "sector", "industry", "list_date", "currency", "issue_price",
                                   "deal_size_lc", "deal_size_usd", "mcap_usd", "is_spac", "is_reit",
                                   "lead_managers", "day1_ret", "day1_src", "last", "last_asof", "since_ret",
                                   "trading", "is_direct", "kind"])

    def test_id_rule_matches_the_live_feed(self):
        self.assertEqual(hc.make_id("HK", "02636"), "hk:02636")
        self.assertEqual(hc.make_id("US", "CTY"), "us:CTY")
        self.assertIsNone(hc.make_id("US", None))
        self.assertIsNone(hc.make_id("US", "A B"))
        self.assertEqual(hc.hk_code5(9600), "09600")
        self.assertEqual(hc.hk_code5("06082"), "06082")
        self.assertEqual(hc.hk_code5("8529.0"), "08529")
        self.assertIsNone(hc.hk_code5("0"))
        self.assertIsNone(hc.hk_code5("ABC"))

    def test_validate_catches_each_contract_breach(self):
        cases = {
            "id": dict(id="US:ABC"), "cc": dict(id="hk:ABC"), "market": dict(market="USA"),
            "list_date": dict(list_date="2024-02-30"), "tv_symbol": dict(tv_symbol="nasdaq abc"),
            "sector": dict(sector="Tech"), "issue_price": dict(issue_price=-1.0), "day1_src": dict(day1_src="yahoo"),
            "day1_ret": dict(day1_ret=-1.5, day1_src="tv"), "lead": dict(lead_managers="GS"),
            "spac": dict(is_spac=None), "trading": dict(trading="yes"), "currency": dict(currency="usd"),
        }
        for what, kw in cases.items():
            with self.subTest(what):
                self.assertTrue(hc.validate_row(_row(**kw)), what)
        self.assertEqual(hc.validate_row(_row()), [])

    def test_day1_without_source_is_invalid(self):
        self.assertIn("day1_ret without day1_src", hc.validate_row(_row(day1_ret=0.1)))

    def test_forbidden_key_is_reported(self):
        r = _row()
        r["fair_value"] = 1
        self.assertTrue(any("forbidden" in p or "unknown" in p for p in hc.validate_row(r)))


class TestClassification(unittest.TestCase):
    def test_spac_by_name_and_by_us_unit_shape(self):
        self.assertTrue(hc.is_spac("Nocturne Acquisition Corp"))
        self.assertTrue(hc.is_spac("Some Acquisition II Corp."))
        self.assertTrue(hc.is_spac("NH스팩34호"))
        # Nasdaq rewrites a de-SPAC'd unit's name ('eFFECTOR Therapeutics' for LWACU): the $10 unit rule
        self.assertTrue(hc.is_spac("eFFECTOR Therapeutics, Inc.", ticker="LWACU", price=10.0, cc="US"))
        self.assertFalse(hc.is_spac("eFFECTOR Therapeutics, Inc.", ticker="LWACU", price=10.0, cc="HK"))
        self.assertFalse(hc.is_spac("Coursera, Inc.", ticker="COUR", price=33.0, cc="US"))
        self.assertFalse(hc.is_spac("SpaceX"))

    def test_reit(self):
        self.assertTrue(hc.is_reit("Sankei Real Estate Investment Corporation"))
        self.assertTrue(hc.is_reit("Brookfield India REIT"))
        self.assertFalse(hc.is_reit("Realty Income"))


class TestDates(unittest.TestCase):
    def test_month_list_and_months_back(self):
        self.assertEqual(hc.month_list("2021-11-15", "2022-02-01"), ["2021-11", "2021-12", "2022-01", "2022-02"])
        self.assertEqual(hc.months_back(1, "2026-10-16"), "2026-10-01")
        self.assertEqual(hc.months_back(2, "2026-10-16"), "2026-09-01")
        self.assertEqual(hc.months_back(3, "2026-01-05"), "2025-11-01")

    def test_weekdays_apart(self):
        self.assertEqual(hc.weekdays_apart("2026-10-16", "2026-10-16"), 0)
        self.assertEqual(hc.weekdays_apart("2026-10-16", "2026-10-19"), 1)      # Fri -> Mon
        self.assertEqual(hc.weekdays_apart("2026-10-19", "2026-10-16"), 1)      # absolute
        self.assertEqual(hc.weekdays_apart("2026-10-12", "2026-10-16"), 4)
        self.assertIsNone(hc.weekdays_apart("x", "2026-10-16"))


class TestDedupe(unittest.TestCase):
    def test_same_deal_twice_merges_and_keeps_fields(self):
        a = _row(deal_size_lc=None, deal_size_usd=None, board=None)
        b = _row(list_date="2024-05-02", issue_price=None, board="global")
        out = hc.dedupe_listings([a, b])
        self.assertEqual(len(out), 1)
        r = out[0]
        self.assertEqual(r["id"], "us:ABC")
        self.assertEqual(r["list_date"], "2024-05-01")       # the earlier day
        self.assertEqual(r["issue_price"], 10.0)             # old fills a new blank
        self.assertEqual(r["board"], "global")
        self.assertEqual(r["deal_size_lc"], 1e8)

    def test_recycled_code_years_apart_stays_two_listings(self):
        old = _row(id="hk:06600", cc="HK", market="Hong Kong", tv_symbol="HKEX:6600", name="SciClone",
                   list_date="2021-03-03", currency="HKD")
        new = _row(id="hk:06600", cc="HK", market="Hong Kong", tv_symbol="HKEX:6600", name="NewCo",
                   list_date="2026-05-01", currency="HKD")
        out = {r["id"]: r for r in hc.dedupe_listings([new, old])}
        self.assertEqual(set(out), {"hk:06600", "hk:06600@2021-03-03"})
        self.assertEqual(out["hk:06600"]["name"], "NewCo")
        self.assertIsNone(out["hk:06600@2021-03-03"]["tv_symbol"])
        self.assertEqual(out["hk:06600"]["tv_symbol"], "HKEX:6600")
        # idempotent: running it again on its own output changes nothing
        again = {r["id"]: r for r in hc.dedupe_listings(list(out.values()))}
        self.assertEqual(set(again), set(out))

    def test_later_input_wins_on_a_conflict(self):
        a = _row(name="Old Name")
        b = _row(name="New Name")
        self.assertEqual(hc.dedupe_listings([a, b])[0]["name"], "New Name")

    def test_merge_rows_never_loses_a_field_or_a_row(self):
        old = [_row(industry="Biotech"), _row(id="us:ZZZ", ticker="ZZZ")]
        new = [_row(industry=None, sector="Health Care")]
        out = {r["id"]: r for r in hc.merge_rows(old, new)}
        self.assertEqual(set(out), {"us:ABC", "us:ZZZ"})
        self.assertEqual(out["us:ABC"]["industry"], "Biotech")
        self.assertEqual(out["us:ABC"]["sector"], "Health Care")


class _FakeHttp:
    def __init__(self, status=200, data=b"{}"):
        self.calls = []
        self.status, self.data = status, data

    def get(self, url, headers=None, params=None, encoding=None, **kw):
        self.calls.append((url, params))
        return ic.Resp(self.status, self.data, url, {"Content-Type": "application/json"})


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._old = (hc.HIST_DIR, hc.OUT_PATH, hc.LIVE_PATH, hc.FX_PARQUET, hc.OFFLINE)
        hc.set_dirs(self.tmp / "hist", self.tmp / "out.json", self.tmp / "live.json", self.tmp / "fx.parquet")

    def tearDown(self):
        hc.HIST_DIR, hc.OUT_PATH, hc.LIVE_PATH, hc.FX_PARQUET, hc.OFFLINE = self._old
        hc.RAW_DIR = hc.HIST_DIR / "raw"
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_checkpoint_round_trip(self):
        src = {"id": "x", "label": "X", "url": None, "market": "Japan", "ok": True}
        hc.write_checkpoint("JP", [hc.new_row(id="jp:480A", cc="JP", name="LiB", list_date="2025-12-25")], src,
                            until="2026-10-16")
        ck = hc.read_checkpoint("jp")
        self.assertEqual(ck["cc"], "JP")
        self.assertEqual(ck["market"], "Japan")
        self.assertEqual(ck["n"], 1)
        self.assertEqual(ck["rows"][0]["id"], "jp:480A")
        self.assertEqual(ck["source"]["id"], "x")
        self.assertIsNone(hc.read_checkpoint("kr"))

    def test_cached_get_archives_once_and_serves_offline(self):
        http = _FakeHttp(data=b'{"a":1}')
        r1 = hc.cached_get(http, "https://x.test/a", "src", "k1", "json")
        r2 = hc.cached_get(http, "https://x.test/a", "src", "k1", "json")
        self.assertEqual(len(http.calls), 1)
        self.assertFalse(r1.from_cache)
        self.assertTrue(r2.from_cache)
        self.assertEqual(r2.json(), {"a": 1})
        hc.OFFLINE = True
        self.assertTrue(hc.cached_get(http, "https://x.test/a", "src", "k1", "json").from_cache)
        with self.assertRaises(ic.IpoFetchError):
            hc.cached_get(http, "https://x.test/b", "src", "k2", "json")
        self.assertEqual(len(http.calls), 1)

    def test_cached_get_refetches_a_stale_copy_and_never_archives_an_error(self):
        http = _FakeHttp(data=b"x")
        hc.cached_get(http, "https://x.test/a", "src", "k", "html", max_age_h=0)
        hc.cached_get(http, "https://x.test/a", "src", "k", "html", max_age_h=0)
        self.assertEqual(len(http.calls), 2)
        bad = _FakeHttp(status=503, data=b"down")
        r = hc.cached_get(bad, "https://x.test/z", "src", "z", "html")
        self.assertEqual(r.status, 503)
        self.assertFalse(hc.raw_paths("src", "z", "html")[0].exists())


class TestFx(unittest.TestCase):
    def _frame(self):
        import pandas as pd
        return pd.DataFrame({"symbol": ["JPY", "JPY", "JPY", "HKD"],
                             "date": pd.to_datetime(["2021-01-04", "2021-01-29", "2021-02-01", "2021-01-04"]),
                             "value": [103.0, 105.0, 104.5, 7.75]})

    def test_listing_month_average_first(self):
        fx = hc.FxHistory(frame=self._frame(), current={"JPY": 150.0})
        self.assertEqual(fx.per_usd("JPY", "2021-01-15"), (104.0, "month"))
        self.assertAlmostEqual(fx.to_usd(1040.0, "JPY", "2021-01-15"), 10.0)
        self.assertEqual(fx.per_usd("USD", "2021-01-15"), (1.0, "usd"))

    def test_gap_month_uses_the_last_month_before_it(self):
        fx = hc.FxHistory(frame=self._frame(), current={"HKD": 7.8})
        self.assertEqual(fx.per_usd("HKD", "2021-01-31"), (7.75, "month"))

    def test_fallback_to_current_live_rate_then_table(self):
        fx = hc.FxHistory(frame=self._frame(), current={"KRW": 1340.0})
        self.assertEqual(fx.per_usd("KRW", "2021-01-15"), (1340.0, "current"))
        # a month after the series ends is not guessed from the last month: current rate, else the table
        self.assertEqual(fx.per_usd("JPY", "2026-11-01"), (ic.FX_FALLBACK["JPY"], "table"))
        fx2 = hc.FxHistory(frame=self._frame(), current={})
        self.assertEqual(fx2.per_usd("TWD", "2021-01-15"), (ic.FX_FALLBACK["TWD"], "table"))
        self.assertEqual(fx2.per_usd("XYZ", "2021-01-15"), (None, "missing"))
        self.assertIsNone(fx2.to_usd(100, "XYZ"))

    def test_current_rate_read_from_the_live_feed_file(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "ipo.json").write_text('{"fx_per_usd": {"INR": 95.0}}')
            import pandas as pd
            fx = hc.FxHistory(frame=pd.DataFrame({"symbol": [], "date": [], "value": []}), live_path=tmp / "ipo.json")
            self.assertEqual(fx.per_usd("INR", "2021-06-01"), (95.0, "current"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestDay1AndSince(unittest.TestCase):
    BARS = [["2021-04-14", 381.0, 429.5, 310.0, 328.28], ["2021-04-15", 348.9, 349.2, 317.3, 322.75]]

    def test_tv_only_day1_and_since(self):
        r = hc.day1_and_since(250.0, "2021-04-14", self.BARS, 183.81)
        self.assertEqual(r["day1_src"], "tv")
        self.assertAlmostEqual(r["day1_ret"], 328.28 / 250.0 - 1, places=4)
        # (1 + day1) × last ÷ day-1 close − 1 == last ÷ issue − 1 when day 1 is TradingView's own
        self.assertAlmostEqual(r["since_ret"], 183.81 / 250.0 - 1, places=4)

    def test_source_day1_is_split_proof(self):
        # a 4:1 split since listing: TradingView's adjusted day-1 close is 25, last 30; the exchange printed +25%
        bars = [["2022-01-10", 24.0, 26.0, 23.0, 25.0]]
        r = hc.day1_and_since(80.0, "2022-01-10", bars, 30.0, src_day1=0.25)
        self.assertEqual(r["day1_src"], "exchange")
        self.assertEqual(r["day1_ret"], 0.25)
        self.assertAlmostEqual(r["since_ret"], 1.25 * 30.0 / 25.0 - 1, places=4)   # +50%, not 30/80-1

    def test_split_since_listing_blanks_tv_only_day1(self):
        bars = [["2022-01-10", 24.0, 26.0, 23.0, 25.0]]                    # adjusted 4:1, issue 80
        r = hc.day1_and_since(80.0, "2022-01-10", bars, 30.0)
        self.assertIsNone(r["day1_ret"])
        self.assertIsNone(r["since_ret"])
        self.assertIn("split", r["why"])

    def test_reverse_split_blanks_too(self):
        bars = [["2022-01-10", 400.0, 420.0, 380.0, 410.0]]                # 1:40 reverse, issue 10
        self.assertIsNone(hc.day1_and_since(10.0, "2022-01-10", bars, 5.0)["day1_ret"])

    def test_first_bar_must_be_within_three_trading_days(self):
        ok = [["2021-01-11", 10.0, 11.0, 9.0, 10.5]]                        # Wed listing -> Mon = 3 weekdays
        self.assertEqual(hc.day1_and_since(10.0, "2021-01-06", ok, 12.0)["day1_src"], "tv")
        far = [["2021-01-12", 10.0, 11.0, 9.0, 10.5]]                       # 4 weekdays
        r = hc.day1_and_since(10.0, "2021-01-06", far, 12.0)
        self.assertIsNone(r["day1_ret"])
        self.assertIn("trading days", r["why"])
        r = hc.day1_and_since(10.0, "2021-01-06", far, 12.0, src_day1=0.05)  # source day1 stays, since blank
        self.assertEqual(r["day1_ret"], 0.05)
        self.assertIsNone(r["since_ret"])

    def test_missing_inputs(self):
        self.assertEqual(hc.day1_and_since(10.0, "2021-01-06", [], 12.0)["why"], "no TradingView bars")
        self.assertEqual(hc.day1_and_since(None, "2021-01-06", self.BARS[:1], 12.0)["why"],
                         "first TradingView bar 2021-04-14 is more than 3 trading days from 2021-01-06")
        r = hc.day1_and_since(None, "2021-04-14", self.BARS, 12.0)
        self.assertEqual(r["why"], "no issue price")
        r = hc.day1_and_since(250.0, "2021-04-14", self.BARS, None)        # delisted: day1 yes, since no
        self.assertEqual(r["day1_src"], "tv")
        self.assertIsNone(r["since_ret"])

    def test_bounds(self):
        bars = [["2021-01-06", 10.0, 11.0, 9.0, 10.0]]
        self.assertIsNone(hc.day1_and_since(10.0, "2021-01-06", bars, 900.0)["since_ret"])   # +8900%
        self.assertIsNotNone(hc.day1_and_since(10.0, "2021-01-06", bars, 0.02)["since_ret"])  # -99.8% is real


class TestOutput(unittest.TestCase):
    def test_columnar_round_trip_and_stats(self):
        rows = [_row(), _row(id="us:SPC", ticker="SPC", is_spac=True, list_date="2021-03-01", deal_size_usd=2e8),
                _row(id="us:NOD", ticker="NOD", list_date="2021-05-01", deal_size_usd=None)]
        col = hc.columnar(rows)
        self.assertEqual(col["cols"], hc.COLS)
        self.assertEqual(len(col["rows"]), 3)
        self.assertTrue(all(len(v) == len(hc.COLS) for v in col["rows"]))
        back = hc.rows_from_columnar(col)
        self.assertEqual(back[1]["id"], "us:SPC")
        st = hc.stats_by_year(rows)
        self.assertEqual(st["2021"], {"n": 2, "usd": 200000000, "n_spac": 1})
        self.assertEqual(st["2024"]["n"], 1)
        self.assertEqual(list(st), ["2021", "2024"])
        self.assertEqual(hc.year_table(rows), {"US": {"2024": 1, "2021": 2}})


if __name__ == "__main__":
    unittest.main()
