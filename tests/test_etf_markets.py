"""ETFs tab phase 2 -- the five Asian markets (brief state/briefs/etf-asia.md, 2026-11-06).

REAL FUNCTIONS UNDER TEST
  etf_common: market_of, fund_key, fx_rate, to_usd.
  fetch_etf_scan: pick_market (primary lines + ONE local line per US ISIN, own currency first),
    fetch_fx (live / carried / too old, scanner mocked), as_of_from with an exchange zone.
  build_etf: build_row for KR / HK / JP rows (USD money columns, local prices, xl cross-listings),
    flow_implausible, is_main, own_aum, trend_size, add_relative with a market benchmark,
    check_markets / check_payload per market, build(write=False) end to end on a US + KR + JP
    universe in a temp dir (within-market leveraged matching, markets list, per-file payloads).
  etf_metrics: compute(only=, cash=<number>), check_cash, run() per market on a temp store (each
    market's own calendar, as_of, benchmark and cash rule).
  fetch_etf_bars: one_step, splice 'stepped', final_cutoffs per exchange zone, filter_markets,
    stale_funds per market.
NO NETWORK; nothing under data/ or web/ is read or written.

Hand computation ---------------------------------------------------------------------------------
  KR 069500: aum 22,169,141,124,000 KRW / 1355 KRW per US$ = $16,360,989,759; 30-day volume
    27,551,238.63 x close 79,005 KRW = 2,176,690,608,337 KRW / 1355 = $1,606,413,733 a day;
    flows 1M 1,510,602,325,500 KRW -> $1,114,835,664; f1mp = 1.5106T / (22.169T - 1.5106T) = 7.312%.
  HK 2821 trades in USD but its AUM is in HKD (fundamental currency): aum 30,888,079,722 / 7.84 =
    $3,939,806,087; dv30 1,000,000 x 120.0 USD = $120,000,000 (no conversion).
  TSE:1557 shares SPY's ISIN -> xl "SPY", aum = SPY's $690B, flows null, closure flag 0.
  flow_implausible: 2.52T JPY flow on 51.7B JPY AUM (48.8x) -> True; 6x -> False.
  one_step([1, 1, 1, 1.003, 1.003]) = 3 (step at the 4th overlap bar); two steps / under 3 = None.
  final_cutoffs at 2026-11-06 07:30 UTC: Tokyo / Seoul 16:30 (close 15:30 + 15 + 15 min) and Taipei
    15:30 (14:30 + 30 min) are final -> 11-06; HK 15:30 (< 16:40) and India 13:00 -> 11-05; NY 02:30 -> 11-05.
"""
import contextlib
import datetime as dt
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import etf_common as ec  # noqa: E402
import build_etf as b  # noqa: E402
import etf_metrics as em  # noqa: E402
import fetch_etf_bars as fb  # noqa: E402
import fetch_etf_scan as fs  # noqa: E402

FX = {"as_of": "2026-11-06", "how": "live", "rates": {"KRW": 1355.0, "HKD": 7.84, "JPY": 157.81,
                                                     "INR": 93.89, "TWD": 32.8, "CNY": 6.67}}
AS_OF = dt.date(2026, 11, 6)
SPY_ISIN = "US78462F1030"


def rec(**kw):
    r = {k: None for k in b.COLS}
    r.update(lev=1, single=0, oi=0, buf=0, clos=0, new=0, dq=0, rb=1)
    r.update(kw)
    return r


@contextlib.contextmanager
def redirected(tmp_root):
    real = ec.ROOT
    with contextlib.ExitStack() as st:
        for mod in (ec, b):
            for name, val in list(vars(mod).items()):
                if isinstance(val, Path) and (val == real or real in val.parents):
                    st.enter_context(mock.patch.object(mod, name, Path(tmp_root) / val.relative_to(real)))
        yield


# --------------------------------------------------------------------------- etf_common
class Keys(unittest.TestCase):
    def test_market_of(self):
        self.assertEqual([ec.market_of(s) for s in ("AMEX:SPY", "NASDAQ:QQQ", "CBOE:ZCSH", "KRX:069500",
                                                    "TWSE:0050", "TPEX:00679B", "HKEX:2800", "TSE:1306",
                                                    "NAG:1306", "NSE:NIFTYBEES", "BSE:SENSEXBETA")],
                         ["US", "US", "US", "KR", "TW", "TW", "HK", "JP", "JP", "IN", "IN"])
        self.assertEqual(ec.market_of("AMEX:SPY", {"mk": "JP"}), "JP")      # the scan row wins
        self.assertEqual(ec.market_of("KRX:1", {"mk": "XX"}), "KR")         # unknown id -> exchange

    def test_fund_key(self):
        self.assertEqual(ec.fund_key("AMEX:SPY"), "SPY")
        self.assertEqual(ec.fund_key("KRX:069500"), "069500.KR")
        self.assertEqual(ec.fund_key("NSE:NIFTYBEES"), "NIFTYBEES.IN")
        self.assertEqual(ec.fund_key("TSE:1306", "JP"), "1306.JP")
        self.assertNotEqual(ec.fund_key("HKEX:2840"), ec.fund_key("TSE:2840"))   # same plain, no collision

    def test_fx(self):
        self.assertEqual(ec.fx_rate(FX, "usd"), 1.0)
        self.assertEqual(ec.fx_rate(FX, "KRW"), 1355.0)
        self.assertIsNone(ec.fx_rate(FX, "EUR"))
        self.assertIsNone(ec.fx_rate({"rates": {"KRW": 0}}, "KRW"))
        self.assertIsNone(ec.fx_rate(FX, None))
        self.assertAlmostEqual(ec.to_usd(1355.0, "KRW", FX), 1.0)
        self.assertIsNone(ec.to_usd(5.0, "EUR", FX))
        self.assertIsNone(ec.to_usd(None, "KRW", FX))

    def test_market_table(self):
        self.assertEqual(ec.MARKET_IDS, ["US", "JP", "KR", "TW", "HK", "IN"])
        self.assertEqual({m["id"]: m["bench"] for m in ec.MARKETS},
                         {"US": "AMEX:SPY", "JP": "TSE:1306", "KR": "KRX:069500", "TW": "TWSE:0050",
                          "HK": "HKEX:2800", "IN": "NSE:NIFTYBEES"})


# --------------------------------------------------------------------------- fetch_etf_scan
class PickMarket(unittest.TestCase):
    LINES = {
        "HKEX:2800": {"is_primary": True, "isin": "HK2800008867", "currency": "HKD"},
        "HKEX:82800": {"is_primary": False, "isin": "HK2800008867", "currency": "CNY"},   # a counter
        "HKEX:2840": {"is_primary": False, "isin": "US78463V1070", "currency": "HKD", "Value.Traded": 1e6},
        "HKEX:82840": {"is_primary": False, "isin": "US78463V1070", "currency": "CNY", "Value.Traded": 9e9},
        "HKEX:3455": {"is_primary": False, "isin": "US46090E1038", "currency": "USD", "Value.Traded": 1e3},
        "HKEX:9455": {"is_primary": False, "isin": "US46090E1038", "currency": "USD", "Value.Traded": 5e3},
        "HKEX:2848": {"is_primary": False, "isin": "LU0292100046", "currency": "HKD"},    # UCITS: out
    }

    def test_primary_plus_one_line_per_us_isin(self):
        out, cnt = fs.pick_market(self.LINES, "HK", {"US78463V1070", "US46090E1038"})
        self.assertEqual(sorted(out), ["HKEX:2800", "HKEX:2840", "HKEX:9455"])
        self.assertEqual({s: r["mk"] for s, r in out.items()}, dict.fromkeys(out, "HK"))
        self.assertEqual((out["HKEX:2840"].get("xlc"), out["HKEX:2800"].get("xlc")), (1, None))
        self.assertEqual(cnt, {"lines": 7, "primary": 1, "us_crosslist_lines": 2})

    def test_us_isin_already_primary_adds_nothing(self):
        lines = {"TSE:1557": {"is_primary": True, "isin": SPY_ISIN, "currency": "JPY"},
                 "TSE:9999": {"is_primary": False, "isin": SPY_ISIN, "currency": "JPY"}}
        out, cnt = fs.pick_market(lines, "JP", {SPY_ISIN})
        self.assertEqual(list(out), ["TSE:1557"])


class FetchFx(unittest.TestCase):
    def payload(self, rates):
        return {"data": [{"s": f"FX_IDC:USD{c}", "d": [v, 0]} for c, v in rates.items()]}

    def run_fx(self, side_effect, prev=None, today="2026-11-06"):
        with mock.patch.object(ec, "scanner_post", side_effect=side_effect), \
                contextlib.redirect_stdout(io.StringIO()):
            return fs.fetch_fx(prev, today)

    def test_live(self):
        rates = {"CNY": 6.67, "HKD": 7.84, "INR": 93.9, "JPY": 157.8, "KRW": 1355.0, "TWD": 32.8}
        out = self.run_fx(lambda *a, **k: self.payload(rates))
        self.assertEqual((out["how"], out["as_of"], out["rates"]), ("live", "2026-11-06", rates))

    def test_failure_carries_a_recent_read_only(self):
        def boom(*a, **k):
            raise RuntimeError("scanner failed")
        prev = {"as_of": "2026-11-03", "rates": {"KRW": 1350.0, "JPY": 150.0}}
        out = self.run_fx(boom, prev)
        self.assertEqual((out["how"], out["as_of"], out["rates"]), ("carried", "2026-11-03", prev["rates"]))
        self.assertEqual(out["carried"], ["JPY", "KRW"])
        old = self.run_fx(boom, dict(prev, as_of="2026-10-01"))
        self.assertEqual((old["how"], old["rates"]), ("missing", {}))


class AsOfZone(unittest.TestCase):
    def test_exchange_zone_dates_the_bar(self):
        t = dt.datetime(2026, 11, 5, 23, 30, tzinfo=dt.timezone.utc).timestamp()   # 08:30 Tokyo 11-06
        rows = {"TSE:1306": {"daily-bar.time": t, "aum_usd": 2e11}}
        self.assertEqual(fs.as_of_from(rows, "Asia/Tokyo"), "2026-11-06")
        self.assertEqual(fs.as_of_from(rows), "2026-11-05")


# --------------------------------------------------------------------------- build_etf rows
KR_ROW = {"description": "Samsung KODEX 200 ETF", "exchange": "KRX", "currency": "KRW",
          "fundamental_currency_code": "KRW", "close": 79005.0, "aum": 22169141124000.0,
          "average_volume_30d_calc": 27551238.633333333, "fund_flows.1M": 1510602325500.0,
          "aum_perf.1M": 5.0, "isin": "KR7069500007", "mk": "KR", "nav_total_return.1Y": 55.34}
SPY_US = {"description": "SPDR S&P 500 ETF TRUST", "exchange": "AMEX", "currency": "USD", "close": 680.5,
          "aum": 690e9, "average_volume_30d_calc": 70e6, "fund_flows.1M": 12e9, "isin": SPY_ISIN,
          "mk": "US", "nav_total_return.1Y": 18.0, "launch_date": 727660800}


class BuildRowMarkets(unittest.TestCase):
    def row(self, tv, r, us_isin=None):
        return b.build_row(tv, r, {}, {}, None, AS_OF, fx=FX, us_isin=us_isin)

    def test_korea_usd_money_local_price(self):
        r = self.row("KRX:069500", KR_ROW)
        self.assertEqual((r["s"], r["mk"], r["cur"], r["px"], r["xl"], r["pb"]),
                         ("069500.KR", "KR", "KRW", 79005.0, None, ec.bucket("069500.KR")))
        self.assertEqual(r["aum"], round(22169141124000.0 / 1355.0))
        self.assertEqual(r["dv30"], round(27551238.633333333 * 79005.0 / 1355.0))
        self.assertEqual(r["f1m"], round(1510602325500.0 / 1355.0))
        self.assertAlmostEqual(r["f1mp"], 1510602325500.0 / (22169141124000.0 - 1510602325500.0), places=4)
        self.assertAlmostEqual(r["r1y"], 0.5534)                       # TV basis, trading currency

    def test_hk_usd_counter_with_hkd_aum(self):
        r = self.row("HKEX:2821", {"exchange": "HKEX", "currency": "USD", "fundamental_currency_code": "HKD",
                                   "close": 120.0, "aum": 30888079722.0, "average_volume_30d_calc": 1e6})
        self.assertEqual((r["s"], r["cur"], r["aum"], r["dv30"]),
                         ("2821.HK", "USD", round(30888079722.0 / 7.84), 120000000))

    def test_unknown_fx_leaves_money_blank(self):
        r = b.build_row("KRX:069500", KR_ROW, {}, {}, None, AS_OF, fx={"rates": {}})
        self.assertEqual((r["aum"], r["dv30"], r["f1m"], r["f1mp"], r["clos"]), (None, None, None, None, 0))
        self.assertEqual(r["px"], 79005.0)

    def test_cross_listing_takes_the_us_fund(self):
        spy = b.build_row("AMEX:SPY", SPY_US, {}, {}, None, AS_OF, fx=FX)
        jp = {"exchange": "TSE", "currency": "JPY", "close": 1000.0, "aum": 127703868093421.4, "isin": SPY_ISIN,
              "fund_flows.1M": 831211367002.89, "average_volume_30d_calc": 100.0, "mk": "JP",
              "launch_date": 1104537600}
        r = self.row("TSE:1557", jp, {SPY_ISIN: spy})
        self.assertEqual((r["s"], r["xl"], r["aum"], r["f1m"], r["f1mp"], r["clos"]),
                         ("1557.JP", "SPY", 690e9, None, None, 0))
        self.assertEqual(r["dv30"], round(100 * 1000.0 / 157.81))
        self.assertIsNone(b.own_aum(r))
        self.assertFalse(b.is_main(r))                                  # $634 a day

    def test_us_row_unchanged(self):
        r = b.build_row("AMEX:SPY", SPY_US, {}, {}, None, AS_OF)          # no fx needed in the US
        self.assertEqual((r["s"], r["mk"], r["aum"], r["dv30"], r["f1m"]), ("SPY", "US", 690e9, 47635000000, 12e9))

    def test_flow_glitch_blank(self):
        jp = {"exchange": "TSE", "currency": "JPY", "aum": 51742238289.0, "fund_flows.1M": 2523505769513.5,
              "aum_perf.1M": -5.5, "fund_flows.1Y": 6 * 51742238289.0, "close": 10.0}
        self.assertTrue(b.flow_implausible(jp, "1M"))
        self.assertFalse(b.flow_implausible(jp, "1Y"))
        self.assertFalse(b.flow_implausible({"fund_flows.1M": 5.0}, "1M"))         # no AUM: kept
        r = self.row("TSE:1328", jp)
        self.assertEqual((r["f1m"], r["f1y"]), (None, round(6 * 51742238289.0 / 157.81)))


class MainScope(unittest.TestCase):
    def test_rule(self):
        self.assertTrue(b.is_main(rec(aum=150e6, dv30=0)))
        self.assertFalse(b.is_main(rec(aum=50e6, dv30=50e6)))          # AUM known: AUM decides
        self.assertTrue(b.is_main(rec(aum=None, dv30=2e6)))            # India: no AUM served
        self.assertFalse(b.is_main(rec(aum=None, dv30=0.5e6)))
        self.assertTrue(b.is_main(rec(aum=1e12, xl="SPY", dv30=1.5e6)))
        self.assertFalse(b.is_main(rec(aum=1e12, xl="SPY", dv30=0.5e6)))

    def test_trend_size(self):
        self.assertTrue(b.trend_size(rec(aum=600e6, dv30=11e6), "US"))
        self.assertFalse(b.trend_size(rec(aum=200e6, dv30=11e6), "US"))
        self.assertTrue(b.trend_size(rec(aum=200e6, dv30=2e6), "KR"))
        self.assertTrue(b.trend_size(rec(aum=None, dv30=2e6), "IN"))
        self.assertFalse(b.trend_size(rec(aum=50e6, dv30=20e6), "JP"))
        self.assertFalse(b.trend_size(rec(aum=None, dv30=0.9e6), "IN"))


class RelativeMarket(unittest.TestCase):
    def test_rs_vs_market_bench_and_own_market_underlying(self):
        kodex = rec(s="069500.KR", tv="KRX:069500", r1m=0.10, r3m=0.21, idx="KOSPI 200 Index", aum=16e9, rb=1)
        tiger = rec(s="102110.KR", tv="KRX:102110", r1m=0.12, r3m=0.10, idx="KOSPI 200", aum=5e9, rb=1)
        lev = rec(s="122630.KR", tv="KRX:122630", r1m=0.2, r3m=0.4, lev=2, idx="KOSPI 200", aum=3e9, rb=1)
        rows = {r["s"]: r for r in (kodex, tiger, lev)}
        b.add_relative(rows, AS_OF, bench_s="069500.KR")
        self.assertAlmostEqual(tiger["rs1m"], 1.12 / 1.10 - 1)
        self.assertEqual((kodex["rs1m"], kodex["rs3m"]), (0.0, 0.0))
        self.assertEqual((lev["und"], lev["uk"]), ("069500.KR", "f"))
        self.assertIsNone(lev["dec1m"])                                  # TV basis: no decay


class NormIndexLocal(unittest.TestCase):
    """Outside the US a leveraged fund names the leveraged index; currency / benchmark tails differ."""

    def test_local_variants_meet(self):
        n = lambda x: b.norm_index(x, local=True)   # noqa: E731
        self.assertEqual(n("Taiwan 50 Index - TWD - Benchmark TR Net"), "taiwan 50")
        self.assertEqual(n("Nikkei 225 Leveraged Index - JPY"), n("Japan Nikkei 225"))
        self.assertEqual(n("KOSPI 200 Futures Inverse 2X Index"), n("KOSPI 200 Index"))
        self.assertEqual(n("TOPIX"), "topix")
        self.assertIsNone(n("No Underlying Index"))

    def test_us_unchanged(self):
        self.assertEqual(b.norm_index("Nikkei 225 Leveraged Index - JPY"), "nikkei 225 leveraged jpy")
        self.assertEqual(b.norm_index("S&P 500 Total Return Index"), "s&p 500")


# --------------------------------------------------------------------------- payload checks
def entry(mk, **kw):
    e = {"id": mk, "name": mk, "short": mk, "flag": "", "n": 1, "n_main": 1, "aum_usd": 1, "as_of": "2026-11-06",
         "cur": "USD", "fx_usd": 1, "bench": {"s": "SPY", "tv": "AMEX:SPY"}, "rf": {"tv": None},
         "file": None if mk == "US" else f"etf/m/{mk}.json"}
    e.update(kw)
    return e


class CheckMarkets(unittest.TestCase):
    def test_valid_and_broken(self):
        self.assertEqual(b.check_markets([entry("US"), entry("KR")]), [])
        self.assertIn("markets lacks US", b.check_markets([entry("KR")]))
        self.assertIn("markets[KR].file 'kr.json' != 'etf/m/KR.json'",
                      b.check_markets([entry("US"), entry("KR", file="kr.json")]))
        errs = b.check_markets([entry("US"), entry("JP", n=1, n_main=2, fx_usd=-1)])
        self.assertIn("markets[JP] n_main 2 > n 1", errs)
        self.assertIn("markets[JP].fx_usd -1", errs)
        self.assertEqual(b.check_markets([]), ["markets is not a non-empty list"])


# --------------------------------------------------------------------------- build end to end
def write_markets_universe(root):
    data = root / "data" / "etf"
    (data / "profiles" / "f").mkdir(parents=True)
    rows = {
        "AMEX:SPY": dict(SPY_US, asset_class="eq", **{"nav_total_return.1M": 2.0}),
        "AMEX:SSO": dict(asset_class="eq", description="ProShares Ultra S&P500", exchange="AMEX", currency="USD",
                         close=100.0, aum=6e9, leveraged_flag="Leveraged", leverage_ratio="2x", mk="US",
                         isin="US74347B3006", **{"nav_total_return.1M": 4.0}),
        "AMEX:BIL": dict(description="SPDR Bloomberg 1-3 Month T-Bill ETF", exchange="AMEX", currency="USD",
                         close=91.5, aum=35e9, asset_class="fi", mk="US"),
        "KRX:069500": dict(KR_ROW, asset_class="eq", **{"nav_total_return.1M": 1.0}),
        "KRX:360750": dict(asset_class="eq", description="TIGER S&P500 ETF", exchange="KRX", currency="KRW",
                           fundamental_currency_code="KRW", close=20000.0, aum=20.8e12, mk="KR",
                           average_volume_30d_calc=1e6, isin="KR7360750004", **{"nav_total_return.1M": 3.0}),
        "KRX:225040": dict(asset_class="eq", description="TIGER S&P500 Leverage", exchange="KRX", currency="KRW",
                           fundamental_currency_code="KRW", close=30000.0, aum=0.2e12, mk="KR",
                           leveraged_flag="Leveraged", leverage_ratio="2x", average_volume_30d_calc=1e5,
                           **{"nav_total_return.1M": 6.0}),
        "TSE:1306": dict(asset_class="eq", description="NEXT FUNDS TOPIX ETF", exchange="TSE", currency="JPY",
                         fundamental_currency_code="JPY", close=388.6, aum=33.5e12, mk="JP",
                         average_volume_30d_calc=17.8e6, isin="JP3027630007"),
        "TSE:1557": dict(asset_class="eq", description="SPDR S&P 500 ETF", exchange="TSE", currency="JPY",
                         fundamental_currency_code="JPY", close=100000.0, aum=127.7e12, mk="JP", xlc=1,
                         average_volume_30d_calc=1000.0, isin=SPY_ISIN, **{"fund_flows.1M": 8.3e11}),
    }
    scan = {"as_of": "2026-11-05", "rows": rows, "fx": FX,
            "markets": {"US": {"as_of": "2026-11-05"}, "KR": {"as_of": "2026-11-06"},
                        "JP": {"as_of": "2026-11-06"}}}
    (data / "scan.json").write_text(json.dumps(scan), encoding="utf-8")
    (data / "labels.json").write_text(json.dumps({"maps": {"asset_class": {"eq": "Equity", "fi": "Fixed income"}}}),
                                      encoding="utf-8")
    met = {"as_of": "2026-11-05", "m": {}, "markets": {
        "US": {"as_of": "2026-11-05", "cash": {"sym": "AMEX:BIL", "ok": True}},
        "KR": {"as_of": "2026-11-05", "cash": {"sym": "KRX:153130", "ok": True, "a3y": 0.028, "note": "cash ok"}}}}
    (data / "metrics.json").write_text(json.dumps(met), encoding="utf-8")
    for tv, idx in (("AMEX:SPY", "S&P 500 Index"), ("AMEX:SSO", "S&P 500"), ("KRX:360750", "S&P 500 Index"),
                    ("KRX:225040", "S&P 500"), ("KRX:069500", "KOSPI 200 Index")):
        (data / "profiles" / "f" / (tv.replace(":", "-") + ".json")).write_text(
            json.dumps({"tv": tv, "index_tracked": idx}), encoding="utf-8")


class BuildMarketsEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        write_markets_universe(root)
        with redirected(root), contextlib.redirect_stdout(io.StringIO()):
            cls.out, cls.stats, cls.recs = b.build(write=False)
        cls.pl = cls.stats["_payloads"]
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cell(self, mk, s, col):
        d = self.pl[mk]
        row = next(r for r in d["rows"] if r[d["cols"].index("s")] == s)
        v = row[d["cols"].index(col)]
        return d["dict"][col][v] if (col in d["dict"] and v is not None) else v

    def test_every_file_passes_its_contract(self):
        self.assertEqual(set(self.pl), set(ec.MARKET_IDS))
        for mk, d in self.pl.items():
            self.assertEqual(b.check_payload(d, size=self.stats["markets"][mk]["bytes"], mk=mk), [], mk)
            self.assertEqual(d["mk"], mk)
            json.dumps(d, allow_nan=False)
        self.assertIs(self.out, self.pl["US"])
        self.assertFalse((self.root / "web").exists())

    def test_split_and_keys(self):
        keys = {mk: [r[d["cols"].index("s")] for r in d["rows"]] for mk, d in self.pl.items()}
        self.assertEqual(keys["US"], ["SPY", "BIL", "SSO"])
        self.assertEqual(keys["KR"], ["069500.KR", "360750.KR", "225040.KR"])     # by own US$ AUM
        self.assertEqual(keys["JP"], ["1306.JP", "1557.JP"])                    # xl has no own AUM
        self.assertEqual((keys["TW"], keys["HK"], keys["IN"]), ([], [], []))

    def test_within_market_underlying(self):
        self.assertEqual(self.cell("US", "SSO", "und"), "SPY")
        self.assertEqual(self.cell("KR", "225040.KR", "und"), "360750.KR")   # never the US SPY
        self.assertAlmostEqual(self.cell("KR", "360750.KR", "rs1m"), 1.03 / 1.01 - 1, places=4)

    def test_markets_list(self):
        m = {e["id"]: e for e in self.out["markets"]}
        self.assertEqual([e["id"] for e in self.out["markets"]], ec.MARKET_IDS)
        for mk in ec.MARKET_IDS:
            self.assertEqual(self.pl[mk]["markets"], self.out["markets"])
        jp, kr, us = m["JP"], m["KR"], m["US"]
        self.assertEqual((jp["n"], jp["n_xl"], jp["aum_usd"]), (2, 1, int(round(33.5e12 / 157.81))))
        self.assertEqual((jp["file"], jp["cur"], jp["bench"]),
                         ("etf/m/JP.json", "JPY", {"s": "1306.JP", "tv": "TSE:1306", "n": "NEXT FUNDS TOPIX ETF"}))
        self.assertAlmostEqual(jp["fx_usd"], 1 / 157.81, places=9)
        self.assertEqual(jp["rf"]["tv"], None)
        self.assertEqual(kr["rf"], {"tv": "KRX:153130", "a3y": 0.028, "note": "cash ok"})
        self.assertEqual((kr["as_of"], jp["as_of"], us["as_of"]), ("2026-11-05", "2026-11-06", "2026-11-05"))
        self.assertEqual((us["file"], us["fx_usd"], us["rf"]), (None, 1, {"tv": "AMEX:BIL"}))
        self.assertEqual(self.pl["KR"]["as_of"], "2026-11-05")
        self.assertEqual(set(self.pl["KR"]["bench"]), {"069500.KR"})          # no 153130 row here

    def test_cross_listing_row(self):
        self.assertEqual((self.cell("JP", "1557.JP", "xl"), self.cell("JP", "1557.JP", "aum"),
                          self.cell("JP", "1557.JP", "f1m")), ("SPY", 690e9, None))

    def test_shards_cover_every_market(self):
        # a shard record for every fund with an ISIN (scanner fallback) or a profile: all but BIL
        self.assertEqual((self.stats["shard_funds"], self.stats["funds"]), (7, 8))

    def test_wrong_market_row_flagged(self):
        d = json.loads(json.dumps(self.pl["KR"]))
        errs = b.check_payload(d, mk="JP")
        self.assertTrue(any("mk 'KR' in the JP file" in e for e in errs), errs)


# --------------------------------------------------------------------------- etf_metrics per market
CAL_US = pd.bdate_range("2022-06-01", "2026-11-05")
CAL_KR = CAL_US[~CAL_US.isin(pd.DatetimeIndex(["2026-10-09", "2026-09-17"]))].append(
    pd.DatetimeIndex(["2026-11-06"]))                     # KR: two local holidays, one session later


def fund(sym, dates, tr, px=None):
    tr = np.asarray(tr, dtype=float)
    return pd.DataFrame({"sym": sym, "date": pd.DatetimeIndex(dates), "tr": tr,
                         "px": tr.copy() if px is None else np.asarray(px, dtype=float)})


def store():
    i_us = np.arange(len(CAL_US), dtype=float)
    i_kr = np.arange(len(CAL_KR), dtype=float)
    spy = 400 * np.cumprod(1 + 0.0004 + 0.006 * np.sin(i_us / 7))
    kr_b = 30000 * np.cumprod(1 + 0.0006 + 0.008 * np.cos(i_kr / 5))
    parts = [fund("AMEX:SPY", CAL_US, spy), fund("AMEX:BIL", CAL_US, 100 * 1.00017 ** i_us),
             fund("AMEX:XUS", CAL_US, spy * 1.0001 ** i_us),
             fund("KRX:069500", CAL_KR, kr_b), fund("KRX:153130", CAL_KR, 100 * 1.00011 ** i_kr),
             fund("KRX:111111", CAL_KR, kr_b * 2), fund("TSE:1306", CAL_US[-100:], np.full(100, 300.0))]
    return pd.concat(parts, ignore_index=True)


class MetricsMarkets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        store().to_parquet(root / "bars.parquet", index=False)
        with contextlib.redirect_stdout(io.StringIO()):
            cls.payload, cls.info = em.run(root)
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_per_market_as_of_and_bench(self):
        mk = self.payload["markets"]
        self.assertEqual((mk["US"]["as_of"], mk["KR"]["as_of"]), ("2026-11-05", "2026-11-06"))
        self.assertEqual((mk["US"]["bench"], mk["KR"]["bench"]), ("AMEX:SPY", "KRX:069500"))
        self.assertEqual(mk["KR"]["sessions"], len(CAL_KR))
        self.assertEqual(self.payload["as_of"], "2026-11-05")                    # top level = US
        m = self.payload["m"]
        self.assertAlmostEqual(m["KRX:069500"]["beta1y"], 1.0, places=6)
        self.assertAlmostEqual(m["KRX:111111"]["beta1y"], 1.0, places=6)         # 2x the price, same moves
        self.assertAlmostEqual(m["KRX:111111"]["rs1m"], 0.0, places=6)
        self.assertAlmostEqual(m["AMEX:SPY"]["beta1y"], 1.0, places=6)
        # JP: its benchmark has 100 sessions -> computed on its own calendar; no 1Y window yet
        self.assertEqual((mk["JP"]["as_of"], mk["JP"]["n"], m["TSE:1306"]["r1y"]), ("2026-11-05", 1, None))
        self.assertFalse(mk["JP"]["cash"]["ok"])
        self.assertIn("cash rate of 0", mk["JP"]["cash"]["note"])
        self.assertEqual(set(mk), {"US", "KR", "JP"})

    def test_cash_rule(self):
        kr = self.payload["markets"]["KR"]["cash"]
        self.assertTrue(kr["ok"], kr)
        self.assertAlmostEqual(kr["a3y"], 1.00011 ** 252 - 1, delta=0.002)
        f = self.payload["m"]["KRX:111111"]
        self.assertIsNotNone(f["shp3y"])
        self.assertTrue(self.payload["markets"]["US"]["cash"]["ok"])

    def test_weekly_has_both_markets(self):
        w = pd.read_parquet(self.root / "weekly.parquet")
        self.assertTrue({"AMEX:SPY", "KRX:069500"} <= set(w["sym"].astype(str)))

    def test_only_and_fixed_cash(self):
        df = store()
        kr = df[df["sym"].str.startswith("KRX:")]
        with contextlib.redirect_stdout(io.StringIO()):
            m1, i1, _ = em.compute(df, bench="KRX:069500", cash=0.0,
                                   only={"KRX:069500", "KRX:153130", "KRX:111111"})
            m2, i2, _ = em.compute(kr, bench="KRX:069500", cash=0.0)
        self.assertEqual(m1, m2)
        self.assertEqual((i1["cash"], i1["as_of"]), ({"sym": None, "a3y": 0.0}, "2026-11-06"))
        with contextlib.redirect_stdout(io.StringIO()):
            m3, _, _ = em.compute(kr, bench="KRX:069500", cash=0.05)
        f, g = m1["KRX:111111"], m3["KRX:111111"]
        self.assertAlmostEqual(f["shp3y"] - g["shp3y"], 0.05 / (f["a3y"] / f["shp3y"]), places=3)

    def test_check_cash_rejects_a_risky_fund(self):
        df = store()
        out = em.check_cash(df, "KRX:111111", "KRX:069500")
        self.assertFalse(out["ok"])
        self.assertIn("rejected", out["note"])
        self.assertEqual(em.check_cash(df, None, "KRX:069500")["ok"], False)
        self.assertIn("no daily bars", em.check_cash(df, "KRX:999999", "KRX:069500")["note"])


# --------------------------------------------------------------------------- fetch_etf_bars
class Splice(unittest.TestCase):
    def frames(self, step_at=20, factor=0.99, two=False):
        d = pd.bdate_range("2026-01-01", periods=40)
        st = pd.DataFrame({"date": d[:35], "tr": np.linspace(100, 110, 35), "px": np.linspace(100, 110, 35),
                           "volume": 1.0})
        fr = pd.concat([st[st.date >= d[10]],
                        pd.DataFrame({"date": d[35:], "tr": 111.0, "px": 111.0, "volume": 1.0})]).reset_index(drop=True)
        fr.loc[fr.date < d[step_at], "tr"] *= factor
        if two:
            fr.loc[fr.date < d[step_at + 5], "tr"] *= factor
        return st, fr, d

    def test_one_step(self):
        self.assertEqual(fb.one_step([1, 1, 1, 1.003, 1.003]), 3)
        self.assertIsNone(fb.one_step([1, 1, 1.003, 1.003]))               # < 3 bars before the step
        self.assertIsNone(fb.one_step([1, 1, 1, 1.003, 1.006]))            # two steps
        self.assertIsNone(fb.one_step([1, 1, 1, 1, 1]))                    # no step at all

    def test_stepped_splice(self):
        st, fr, d = self.frames()
        out, status, info = fb.splice(st, fr)
        self.assertEqual(status, "stepped")
        self.assertEqual(info["step_at"], {"tr": str(d[20].date())})
        self.assertAlmostEqual(info["ratio_tr"], 0.99)
        self.assertEqual(len(out), 40)
        self.assertAlmostEqual(out["tr"].iloc[0], 99.0)                    # older history re-based
        o = out.set_index("date")
        self.assertAlmostEqual(o.loc[d[20], "tr"], fr.set_index("date").loc[d[20], "tr"])
        self.assertAlmostEqual(o.loc[d[5], "px"], st.set_index("date").loc[d[5], "px"])

    def test_two_steps_repull_and_plain_cases(self):
        st, fr, _ = self.frames(two=True)
        self.assertEqual(fb.splice(st, fr)[1], "repull")
        st, fr, _ = self.frames(factor=1.0)
        self.assertEqual(fb.splice(st, fr)[1], "spliced")


class Cutoffs(unittest.TestCase):
    def test_each_market_in_its_zone(self):
        now = dt.datetime(2026, 11, 6, 7, 30, tzinfo=dt.timezone.utc)
        c = fb.final_cutoffs(now)
        d6, d5 = dt.date(2026, 11, 6), dt.date(2026, 11, 5)
        self.assertEqual(c, {"US": d5, "JP": d6, "KR": d6, "TW": d6, "HK": d5, "IN": d5})
        f = fb.cutoff_for(c)
        self.assertEqual((f("TSE:1306"), f("HKEX:2800"), f("AMEX:SPY")), (d6, d5, d5))

    def test_filter_markets(self):
        uni = [("AMEX:SPY", 1.0), ("KRX:069500", 0.5), ("TSE:1306", 0.4)]
        self.assertEqual(fb.filter_markets(uni, "kr,JP"), [("KRX:069500", 0.5), ("TSE:1306", 0.4)])
        self.assertEqual(fb.filter_markets(uni, None), uni)

    def test_stale_per_market_calendar(self):
        us = pd.bdate_range("2026-09-01", "2026-11-05")
        kr = us[us <= "2026-10-20"]
        df = pd.concat([pd.DataFrame({"sym": "AMEX:SPY", "date": us}),
                        pd.DataFrame({"sym": "KRX:069500", "date": us}),
                        pd.DataFrame({"sym": "KRX:111111", "date": kr}),
                        pd.DataFrame({"sym": "AMEX:XUS", "date": us[:-2]})], ignore_index=True)
        stale, as_of = fb.stale_funds(df)
        self.assertEqual((stale, as_of), ({"KRX:111111": "2026-10-20"}, "2026-11-05"))


# --------------------------------------------------------------------------- lane D2 (2026-11-06 evening)
# Taxonomy outside the US, within-market leveraged underlyings, premium-driven prices. Hand-checked:
#   KODEX Leverage r1y 0.2772 on KODEX 200 r1y 0.3991 -> decay 0.2772 - 2 x 0.3991 = -0.5210.
#   KODEX Inverse r1y -0.4882 -> decay -0.4882 - (-1 x 0.3991) = -0.0891.
GENERIC = {"Asset Class": "Equity", "Category": "Size and style", "Focus": "Total market",
           "Niche": "Broad-based", "Strategy": "Vanilla", "Weighting scheme": "Market cap"}


def generic(geo, **kw):
    d = dict(GENERIC, Geography=geo)
    d.update(kw)
    return d


class HomeTaxonomy(unittest.TestCase):
    """Brief item 1: a market's own broad funds read as that market; cash goes to T-bills & cash."""

    def test_home_broad_funds_are_their_own_market(self):
        for name, mk, geo, focus, th in [
                ("Samsung KODEX 200 ETF", "KR", "South Korea", "Large cap", "Korea large cap"),
                ("NEXT FUNDS TOPIX ETF", "JP", "Japan", "Total market", "Japan total market"),
                ("Yuanta/P-shares Taiwan Top 50 ETF", "TW", "Taiwan", "Large cap", "Taiwan large cap"),
                ("Tracker Fund of Hong Kong", "HK", "Hong Kong", "Large cap", "Hong Kong large cap"),
                ("Nippon India ETF Nifty 50 BeES", "IN", "India", "Large cap", "India large cap")]:
            t = ec.classify(name, generic(geo, Focus=focus), home=mk)
            self.assertEqual((t["ac"], t["seg"], t["th"]), ("Equity", "Broad market", th), name)

    def test_us_classify_unchanged_without_home(self):
        t = ec.classify("Samsung KODEX 200 ETF", generic("South Korea", Focus="Large cap"))
        self.assertEqual((t["seg"], t["th"]), ("Country & region", "South Korea"))

    def test_page_geography_loses_to_the_name(self):
        """The fund page's own Geography reads China for a TAIEX fund (TradingView's Asian hash)."""
        lab = generic("China")
        prof = {"cls": lab}
        txt = "Fubon TAIEX Daily 2X Leveraged ETF | TAIEX Leveraged 2X Index - TWD - Benchmark TR Gross"
        out = b.local_geography(lab, {}, prof, txt, "TW")
        self.assertEqual(out["Geography"], "Taiwan")
        t = ec.classify("Fubon TAIEX Daily 2X Leveraged ETF", out, lev=2, home="TW")
        self.assertEqual((t["seg"], t["th"]), ("Broad market", "Taiwan total market"))
        dj = b.local_geography(lab, {}, prof, "Cathay Dow Jones Industrial Average Daily Inversed ETF", "TW")
        self.assertEqual(dj["Geography"], "U.S.")
        hk = b.local_geography(lab, {}, prof, "CSOP FTSE Hong Kong Equity ETF | FTSE MPF Hong Kong", "HK")
        self.assertEqual(hk["Geography"], "Hong Kong")

    def test_page_geography_kept_when_the_name_agrees_or_for_commodities(self):
        jp = generic("Japan")
        self.assertEqual(b.local_geography(jp, {}, {"cls": jp}, "Fuh Hwa Japan Global Moat Leaders ETF",
                                           "TW")["Geography"], "Japan")
        gold = {"Asset Class": "Commodities", "Geography": "Global"}
        self.assertEqual(b.local_geography(gold, {}, {"cls": gold}, "Hang Seng Gold ETF", "HK")["Geography"],
                         "Global")
        us = generic("U.S.")                     # a non-Asian page label is never second-guessed
        self.assertEqual(b.local_geography(us, {}, {"cls": us}, "Fubon Taiwan Tech", "TW")["Geography"], "U.S.")

    def test_geo_hits(self):
        self.assertEqual(ec.geo_hits("W.I.S.E. CSI HK100 Tracker"), ["Hong Kong"])
        self.assertEqual(ec.geo_hits("Hang Seng China Enterprises Index ETF"), ["China"])
        self.assertEqual(ec.geo_hits("Cathay BBB Corporate bond ex China Coupon 4.5% 10Yr+"), [])
        self.assertEqual(ec.geo_from_name("W.I.S.E. Polaris CSI 300 ETF | Biaozhi CSI 300 China Index Fund - "
                                          "TWD - Taiwan Dollar"), "China")
        self.assertEqual(ec.geo_from_name("Nippon India ETF Hang Seng BeES"), "Hong Kong")
        self.assertEqual(ec.geo_from_name("ChinaAMC MSCI India ETF"), "India")
        self.assertEqual(ec.geo_from_name("Yuanta/P-shares SSE50 ETF"), "China")

    def test_cash_and_money_market(self):
        fi = {"Asset Class": "Fixed income", "Category": "Broad market, broad-based", "Focus": "Broad credit",
              "Niche": "Ultra-short term", "Geography": "Global"}
        aa = {"Asset Class": "Asset allocation", "Category": "Asset allocation", "Focus": "Target outcome",
              "Geography": "South Korea"}
        for name, lab, mk in [("SAMSUNG KODEX Money Market Active ETF", fi, "KR"),
                              ("SAMSUNG KODEX 1Y CD Rate Plus Active ETF(SYNTH)", aa, "KR"),
                              ("Nippon India ETF Nifty 1D Rate Liquid BeES", fi, "IN"),
                              ("Mirae Asset Nifty 1D Rate Liquid ETF - Growth Units -Growth", fi, "IN")]:
            t = ec.classify(name, lab, home=mk)
            self.assertEqual((t["ac"], t["seg"], t["th"]), ("Bonds", "T-bills & cash", "Money market"), name)
            self.assertEqual(b.home_geo(t, lab, name, {}, mk), ec.HOME_GEO[mk], name)
        self.assertEqual(ec.classify("TIGER US T-Bill ETF", fi, home="KR")["th"], "T-bills")
        for name, lab in [("Cathay BB US Corporate A- & Above 10+ Years Liquid ETF", fi),
                          ("Cathay High Yield ex China Cash pay 1-5 Year 2% Issuer Capped Bond ETF", fi),
                          ("Hanwha PLUS SP500 US T-Bill 50/50 Blend Active ETF", aa),
                          ("TIGER US Cash Cow 100 ETF", generic("U.S."))]:
            self.assertNotEqual(ec.classify(name, lab, home="TW")["seg"], "T-bills & cash", name)

    def test_cash_funds_leave_strongest_trends(self):
        eq = dict(ac="Equity", seg="Broad market", th="Korea large cap", mk="KR")
        recs = [rec(s="069500.KR", aum=16e9, dv30=1.6e9, r6m=0.10, vol1y=0.20, **eq),
                rec(s="488770.KR", ac="Bonds", seg="T-bills & cash", th="Money market", mk="KR",
                    aum=9e9, dv30=50e6, r6m=0.02, vol1y=0.001)]
        s = b.build_summary(recs, {r["s"]: r for r in recs}, b.node_rows(recs), "2026-11-06", {"text": "t"}, mk="KR")
        self.assertEqual([t["s"] for t in s["trends"]["rows"]], ["069500.KR"])

    def test_generic_labels_read_the_name(self):
        cases = [("Yuanta/P-shares MSCI Taiwan Financials ETF", "TW", ("Sector", "Financials")),
                 ("SinoPac Taiwan Electric Vehicle Supply Chain ETF", "TW", ("Theme", "Clean energy & EV")),
                 ("Cathay Taiwan High Dividend Momentum Active ETF", "TW", ("Factor & style", "Dividend")),
                 ("KB RISE Semiconductor Materials&Equipment Active ETF", "KR", ("Theme", "Semiconductors")),
                 ("Mega Taiwan Blue Chip 30 ETF", "TW", ("Broad market", "Taiwan broad market")),
                 ("iFreeETF TOPIX (Yearly Dividend Type)", "JP", ("Broad market", "Japan total market")),
                 ("MAXIS TOPIX ex-Financials ETF", "JP", ("Broad market", "Japan total market")),
                 ("Aditya Birla Sun Life BSE Sensex ETF - Growth Units", "IN", ("Broad market", "India total market"))]
        geo = {"TW": "Taiwan", "KR": "South Korea", "JP": "Japan", "IN": "India"}
        for name, mk, want in cases:
            focus = "Large cap" if "Blue Chip" in name else "Total market"
            lab = generic(geo[mk], Focus=focus) if "Blue" not in name else generic(geo[mk], Focus=None)
            t = ec.classify(name, lab, home=mk)
            self.assertEqual((t["seg"], t["th"]), want, name)
        q = ec.classify("Quantum Nifty 50 ETF", generic("India", Focus="Large cap"), home="IN",
                        issuer="Quantum Asset Management Company Private Limited")
        self.assertEqual(q["th"], "India large cap")                  # the issuer's name is not a theme
        dj = ec.classify("Cathay Dow Jones Industrial Average ETF", generic("U.S."), home="TW")
        self.assertNotEqual(dj["seg"], "Sector")                        # "Industrial Average" is no sector

    def test_name_rules_for_currency_preferreds_single_stock(self):
        t = ec.classify("Yuanta S&P US Dollar ER Futures ETF", generic("U.S."), home="TW")
        self.assertEqual((t["ac"], t["th"]), ("Currency", "US dollar"))
        t = ec.classify("Fubon S&P US Preferred Stock ETF", generic("U.S."), home="TW")
        self.assertEqual((t["ac"], t["seg"]), ("Bonds", "Preferreds"))
        t = ec.classify("CTBC Taiwan Preferred Growth High Dividend ETF", generic("Taiwan"), home="TW")
        self.assertEqual(t["ac"], "Equity")
        t = ec.classify("SAMSUNG KODEX SK Hynix Single Stock Leverage ETF", generic("South Korea"), lev=2, home="KR")
        self.assertEqual(t["single"], 1)

    def test_low_volatility_is_a_factor_not_vix(self):
        """Shared rule (US too): 'S&P 500 Low Volatility ETF' matched 'volatility etf' -> Long VIX."""
        eq = {"Asset Class": "Equity", "Category": "Size and style", "Strategy": "Low volatility",
              "Geography": "U.S."}
        self.assertEqual(ec.classify("Invesco S&P 500 Low Volatility ETF", eq)["th"], "Low volatility")
        self.assertEqual(ec.classify("Yuanta Taiwan High Dividend Low Volatility ETF", generic("Taiwan"),
                                     home="TW")["seg"], "Factor & style")
        v = ec.classify("iPath Series B S&P 500 VIX Short-Term Futures ETN", {"Asset Class": "Alternatives"})
        self.assertEqual((v["seg"], v["th"]), ("Volatility", "Long VIX"))


class LocalUnderlyings(unittest.TestCase):
    """Brief item 2: leveraged / inverse funds meet the plain fund on the same index, same market only."""

    def test_index_families(self):
        n = lambda x, mk=None: b.norm_index(x, True, mk)   # noqa: E731
        self.assertEqual(n("F-KOSPI 200 Index - KRW - Benchmark TR Gross"), "kospi 200")
        self.assertEqual(n("Korea Composite Stock Price Index 200 (Futures) Inverse Index - KRW - South Korean Won"),
                         "kospi 200")
        self.assertEqual(n("KOSDAQ 150 Futures TWAP Inverse Index - KRW - Benchmark TR Gross"), n("KOSDAQ 150 Index"))
        self.assertEqual(n("Nikkei 225 Stock Average Index"), "nikkei 225")
        self.assertEqual(n("Nikkei 225 Double Inverse Index - JPY"), "nikkei 225")
        self.assertEqual(n("China Shenzhen SE / CSI 300 Index"), "csi 300")
        self.assertEqual(n("DUPE - BI8545888 - NASDAQ 100 Index - Benchmark TR"), "nasdaq 100")
        self.assertEqual(n("TAIEX Leveraged 2X Index - TWD - Benchmark TR Gross"), "taiex")
        self.assertEqual(n("Taiwan 50 single-day positive 2x return index - TWD - Taiwan Dollar"), "taiwan 50")
        self.assertNotEqual(n("S&P 500 Top 50"), n("S&P 500"))
        self.assertNotEqual(n("KOSPI 200 Energy Index - KRW"), "kospi 200")
        self.assertNotEqual(n("Hang Seng China Enterprises Index"), n("Hang Seng Index"))

    def test_name_implies_the_index_when_the_page_is_not_crawled(self):
        self.assertEqual(b.name_index("Sinopac TAIEX ETF", "SinoPac", "SinoPac Securities Investment Trust", "TW"),
                         "taiex")
        self.assertEqual(b.name_index("SAMSUNG KODEX 200 Futures Inverse 2x ETF", "KODEX", "Samsung Asset Management",
                                      "KR"), "kospi 200")
        self.assertEqual(b.name_index("Fubon Hang Seng H-Share ETF", "Fubon", None, "TW"), "hang seng china enterprises")
        self.assertIsNone(b.name_index("Samsung KODEX 200 Value Low Volatility ETF", "KODEX", "Samsung", "KR"))
        self.assertIsNone(b.name_index("SAMSUNG KODEX Samsung Electronics Single Stock Leverage ETF", "KODEX",
                                       "Samsung", "KR"))

    def test_korea_leverage_and_inverse_meet_kodex_200(self):
        k = dict(mk="KR", rb=0)
        kodex = rec(s="069500.KR", tv="KRX:069500", n="Samsung KODEX 200 ETF", idx="KOSPI 200 Index",
                    aum=16e9, r1m=-0.271, r3m=-0.211, r1y=0.3991, **k)
        tiger = rec(s="102110.KR", tv="KRX:102110", n="Mirae Asset TIGER 200 ETF", idx=None, aum=5e9,
                    r1m=-0.27, r3m=-0.21, r1y=0.40, **k)
        lev = rec(s="122630.KR", tv="KRX:122630", n="Samsung KODEX Leverage ETF (EQUITY-DERIVATIVES)",
                  idx="KOSPI 200 Index", lev=2, aum=3.4e9, r1m=-0.49, r3m=-0.43, r1y=0.2772, **k)
        inv = rec(s="114800.KR", tv="KRX:114800", n="Samsung Kodex Inverse ETF",
                  idx="F-KOSPI 200 Index - KRW - Benchmark TR Gross", lev=-1, aum=0.55e9,
                  r1m=0.27, r3m=0.19, r1y=-0.4882, **k)
        inv2 = rec(s="252670.KR", tv="KRX:252670", n="SAMSUNG KODEX 200 Futures Inverse 2x ETF", br="KODEX",
                   iss="Samsung Asset Management", idx=None, lev=-2, aum=1e9, r1y=-0.7, **k)
        rows = {r["s"]: r for r in (kodex, tiger, lev, inv, inv2)}
        b.add_relative(rows, AS_OF, bench_s="069500.KR")
        self.assertEqual([r["und"] for r in (lev, inv, inv2)], ["069500.KR"] * 3)
        self.assertAlmostEqual(lev["dec1y"], 0.2772 - 2 * 0.3991)
        self.assertAlmostEqual(inv["dec1y"], -0.4882 + 0.3991)
        self.assertEqual(lev["ur1y"], 0.3991)

    def test_decay_needs_bars_on_both_sides(self):
        kodex = rec(s="069500.KR", tv="KRX:069500", n="KODEX 200", idx="KOSPI 200", aum=16e9, r1y=0.40, mk="KR", rb=1)
        lev = rec(s="122630.KR", tv="KRX:122630", n="KODEX Leverage", idx="KOSPI 200", lev=2, r1y=0.3, mk="KR", rb=0)
        b.add_relative({r["s"]: r for r in (kodex, lev)}, AS_OF, bench_s="069500.KR")
        self.assertEqual(lev["und"], "069500.KR")
        self.assertIsNone(lev["dec1y"])

    def test_taiwan_taiex_and_hedged_pairs(self):
        t = dict(mk="TW", rb=0)
        plain = rec(s="006204.TW", tv="TWSE:006204", n="Sinopac TAIEX ETF", br="SinoPac", idx=None, aum=1e8,
                    r1y=0.3, **t)
        lev = rec(s="00675L.TW", tv="TWSE:00675L", n="Fubon TAIEX Daily 2X Leveraged ETF",
                  idx="TAIEX Leveraged 2X Index - TWD - Benchmark TR Gross", lev=2, r1y=0.5, **t)
        b.add_relative({r["s"]: r for r in (plain, lev)}, AS_OF, bench_s="0050.TW")
        self.assertEqual(lev["und"], "006204.TW")
        k = dict(mk="KR", rb=0)
        q = rec(s="133690.KR", tv="KRX:133690", n="TIGER NASDAQ100 ETF", idx="NASDAQ 100 Index", aum=3e9, **k)
        qh = rec(s="448300.KR", tv="KRX:448300", n="TIGER NASDAQ100 ETF(H)", idx="NASDAQ 100 Index", aum=1e9, **k)
        lh = rec(s="409820.KR", tv="KRX:409820", n="KODEX US NASDAQ100 Leverage ETF(SYNTH H)", idx="NASDAQ 100 Index",
                 lev=2, **k)
        lu = rec(s="418660.KR", tv="KRX:418660", n="TIGER SYNTH-NASDAQ 100 LEVERAGE ETF", idx="NASDAQ 100 Index",
                 lev=2, **k)
        b.add_relative({r["s"]: r for r in (q, qh, lh, lu)}, AS_OF, bench_s="069500.KR")
        self.assertEqual((lh["und"], lu["und"]), ("448300.KR", "133690.KR"))   # FX-hedged meets hedged

    def test_no_cross_market_match(self):
        """A Japanese KOSPI 200 note is matched only within Japan's funds (none on KOSPI 200 there)."""
        jp = rec(s="2033.JP", tv="TSE:2033", n="NEXT NOTES KOSPI200 Leverage ETN", mk="JP", rb=0,
                 idx="KOSPI 200 Leveraged Index - KRW - Benchmark TR Net", lev=2)
        topix = rec(s="1306.JP", tv="TSE:1306", n="NEXT FUNDS TOPIX ETF", idx="TOPIX", mk="JP", rb=0, aum=2e11)
        b.add_relative({r["s"]: r for r in (jp, topix)}, AS_OF, bench_s="1306.JP")
        self.assertIsNone(jp["und"])

    def test_leverage_from_the_name(self):
        self.assertEqual(b.name_lev("Fuh Hwa Daily Hang Seng Inversed ETF"), -1.0)
        self.assertEqual(b.name_lev("KIS Inverse 2X Vietnam Futures ETN(H) B 130"), -2.0)
        self.assertEqual(b.name_lev("MERITZ 3X Leverage JGB 30Y ETN(H) 112"), 3.0)
        self.assertEqual(b.name_lev("Samsung KODEX Leverage ETF"), 2.0)
        for n in ("TRUE KOSPI Short Strangle ETN 19", "Global X Ultra Short-Term T-Bill ETF",
                  "iFreeETF US Dollar Bull (1x)", "Samsung KODEX 200 ETF"):
            self.assertEqual(b.name_lev(n), 1.0, n)
        r = b.build_row("TWSE:00651R", {"description": "Fuh Hwa Daily Hang Seng Inversed ETF", "exchange": "TWSE",
                                        "currency": "TWD", "close": 5.0, "leveraged_flag": "Non-leveraged",
                                        "mk": "TW"}, {}, {}, None, AS_OF, fx=FX)
        self.assertEqual(r["lev"], -1)
        us = b.build_row("AMEX:SH", {"description": "ProShares Short S&P500", "exchange": "AMEX", "close": 40.0},
                         {}, {}, None, AS_OF)
        self.assertEqual(us["lev"], 1)                                   # the US keeps TradingView's flag


class SuspiciousNumbers(unittest.TestCase):
    """Brief item 3: India's US-index ETFs trade ~21% above NAV; KODEX 200 rows use our bars."""

    def test_premium_driven(self):
        self.assertTrue(b.premium_driven(rec(pd=0.2189), "IN"))
        self.assertFalse(b.premium_driven(rec(pd=0.2189), "US"))       # the US keeps v1's rules
        self.assertFalse(b.premium_driven(rec(pd=-0.90), "JP"))        # NAV per 10 units: a feed mismatch
        self.assertFalse(b.premium_driven(rec(pd=6.9), "HK"))          # NAV in another currency
        self.assertFalse(b.premium_driven(rec(pd=None), "IN"))

    def test_premium_funds_leave_the_verdict_theme_and_trends(self):
        eq = dict(ac="Equity", mk="IN", dv30=3e6, vol1y=0.2, ma200=0.03)
        recs = [rec(s=f"US{i}.IN", seg="Broad market", th="US large cap", r3m=0.6, r6m=0.8, pd=0.21, **eq)
                for i in range(3)]
        recs += [rec(s=f"IT{i}.IN", seg="Sector", th="Technology", r3m=0.05, r6m=0.13, pd=0.001, **eq)
                 for i in range(3)]
        recs += [rec(s=f"MT{i}.IN", seg="Sector", th="Materials", r3m=-0.08, r6m=0.0, pd=0.0, **eq)
                 for i in range(3)]
        s = b.build_summary(recs, {r["s"]: r for r in recs}, b.node_rows(recs), "2026-11-05", {"text": "t"}, mk="IN")
        self.assertIn("strongest equity theme over 3 months is Technology", s["verdict"])
        self.assertNotIn("US large cap", " ".join(t["th"] for t in s["trends"]["rows"]))
        self.assertIn("3 funds priced 10% or more above their NAV left out", s["trends"]["note"])
        self.assertIn("100% of equity ETFs trade above their 200-day average (9 of 9 in the main scope)",
                      s["verdict"])

    def test_bar_metrics_win_over_the_scanner(self):
        """069500: TradingView's NAV return (+55% 1Y, as of an earlier NAV date) and SMA200 are not used
        when daily-bar metrics exist (rb 0): our 1Y is the bars' +39.9%, our ma200 the bars' -22.2%."""
        met = {"r1y": 0.3991, "r3m": -0.2, "ma200": -0.2216, "h52": -0.4675}
        r = b.build_row("KRX:069500", dict(KR_ROW, SMA200=101494.75, price_52_week_high=152455), {}, {}, met,
                        AS_OF, fx=FX)
        self.assertEqual((r["rb"], r["r1y"], r["ma200"], r["h52"]), (0, 0.3991, -0.2216, -0.4675))


if __name__ == "__main__":
    unittest.main()
