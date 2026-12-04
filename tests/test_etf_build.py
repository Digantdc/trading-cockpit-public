"""Locks down pipeline/build_etf.py and pipeline/etf_common.py -- the ETFs tab build (2026-11-03).

REAL FUNCTIONS UNDER TEST
  etf_common: classify (VIX direction, coin trusts TradingView files under Currency, the single-stock /
    option-income / buffer flags, a plain index fund, T-bills), plain, num, epoch_to_date, bucket
    (pinned: web/etf.js recomputes crc32(s) % 64 when a row has no pb), page_url, profile_path,
    labels_for, _region, write_json_atomic / read_json.
  build_etf: rnd, sig, pct, med, parse_date, years_between, norm_index, lev_factor, finish_row,
    build_row (both return bases), encode, meta, check_payload, is_plain, node_rows, build_summary (six
    numbers, verdict, strongest trends), shard_record, build_holders, and build(write=False) end to
    end on a 6-fund universe in a temp dir (every etf_common Path under the repo root is redirected;
    nothing is written; the build's log lines are swallowed).
  NOT add_relative() nor the leveraged-underlying columns (und/uk/un/utv/ur*/dec*): the main session
  owns those tests. Column lists come from build_etf.COLS / meta() at test time, so new columns do not
  break the payload tests. NO NETWORK; no reads of data/etf or web/data. Labels in the classify cases
  are the real TradingView ones for SPY, BIL, JEPI, BUFR, UVXY, SVXY, ZCSH, HYPG, TSLL (2026-11-03).

Hand computation ------------------------------------------------------------------------------
  norm_index: "S&P 500(R) Index", "S&P 500 Total Return Index", "The S&P 500 Index (USD)", "S&P 500
    Net TR", "S&P 500 Gross Total Return USD Index" -> "s&p 500"; "NASDAQ-100 Index(R)" = "Nasdaq 100
    Total Return Index" -> "nasdaq 100"; "Technology Select Sector Index - USD" = "S&P Technology
    Select Sector Index" -> "technology select sector"; "No Underlying Index" -> None.
  lev_factor: Leveraged "3x" -> 3; Leveraged "Variable" / no ratio -> 2 (default); Inverse "2x" -> -2;
    Inverse "Other" -> -1; Non-leveraged "2x" -> 1 (a ratio without the flag is ignored).
  build_row (TV basis): close 680.5, close[1] 675 -> p1d = 0.8148%; NAV TR 3Y 70% -> a3y =
    1.7^(1/3) - 1; 30d volume 70M x 680.5 = $47,635,000,000/day; flows 1M $12B on AUM $690B ->
    f1mp = 12 / (690 - 12) = 1.77%; expense 0.0945% -> 0.000945.
  node_rows (US large cap: plain 1M 2% / 4% / 3%, 1Y 10% / 30% / 90%, AUM $1000M / $200M / $40M; plus a
    3x and a single-stock fund): n 3, n_lev 2, aum $1,240M, r1m median 3%, r1y median 30%; best / worst
    rank plain funds with AUM >= $50M -> best E2 30%, worst E1 10% (E3's 90% is too small to rank).
  six: equity above 200-day = SPY yes, QQQ no (TINY < $100M, TQQQ/SQQQ leveraged) -> 50% of 2;
    equity vs bond median 1M = median(2%, 4%) = 3% vs median(0.5%, -1%) = -0.25%;
    leveraged-long minus inverse 1M flows = $3B - $1B = $2B.
  trends: score = 6M TR / max(1Y vol, 10%): C 25%/12% = 2.083, B 30%/20% = 1.5, A 20%/15% = 1.333
    (A, B, C share a theme: 2 per theme -> A dropped), K 20% / (1% x sqrt 252 = 15.87%) = 1.260 (the
    TradingView 1M-vol fallback, vb "tv1m"), D 5% / max(2%, 10%) = 0.5. T-bills, leveraged, single-
    stock, AUM < $500M, < $10M a day, no 6M or no vol at all -> left out.
  shard_record: weight 7.912% -> 0.0791, 1M share change -0.5% -> -0.005, $55,123,456,789.6 ->
    55123456790; holding_report_date 1761912000 (2025-10-31 12:00 UTC) -> "2025-10-31".
"""
import calendar
import contextlib
import datetime as dt
import io
import json
import math
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import etf_common as ec  # noqa: E402
import build_etf as b  # noqa: E402

AS_OF = dt.date(2026, 11, 2)
TS_1031 = 1761912000                       # 2025-10-31 12:00:00 UTC


def epoch(y, m, d):
    return calendar.timegm((y, m, d, 0, 0, 0))


def rec(**kw):
    """A build row with every COLS key (read at test time): a plain fund unless overridden."""
    r = {c: None for c in b.COLS}
    r.update(lev=1, single=0, oi=0, buf=0, clos=0, new=0, dq=0)
    r.update(kw)
    return r


def classify(name, labels=None, index=None, lev=1.0):
    return ec.classify(name=name, labels=labels or {}, index=index, lev=lev)


def tree(c):
    return c["ac"], c["seg"], c["th"]


# real TradingView labels (labels.json decode of the scanner codes, 2026-11-03)
SPY_L = {"Asset Class": "Equity", "Category": "Size and style", "Focus": "Large cap", "Niche": "Broad-based",
         "Strategy": "Vanilla", "Geography": "U.S.", "Weighting scheme": "Market cap", "Selection criteria": "Committee"}
VIX_L = {"Asset Class": "Alternatives", "Category": "Tactical tools", "Focus": "Volatility",
         "Niche": "S&P 500 short-term", "Strategy": "Vanilla", "Geography": "U.S.",
         "Weighting scheme": "Single asset", "Selection criteria": "Single asset"}
COIN_L = {"Asset Class": "Currency", "Category": "Pair", "Niche": "In specie", "Strategy": "Vanilla",
          "Geography": "Global", "Weighting scheme": "Single asset", "Selection criteria": "Single asset"}
TSLL_L = {"Asset Class": "Equity", "Category": "Sector", "Focus": "Consumer discretionary",
          "Niche": "Automobile manufacturers", "Strategy": "Vanilla", "Geography": "U.S.",
          "Weighting scheme": "Single asset", "Selection criteria": "Single asset"}
BIL_L = {"Asset Class": "Fixed income", "Category": "Government, treasury", "Focus": "Investment grade",
         "Niche": "Ultra-short term", "Strategy": "Vanilla", "Geography": "U.S.", "Weighting scheme": "Market value"}
JEPI_L = {"Asset Class": "Equity", "Category": "Size and style", "Focus": "Large cap", "Niche": "Broad-based",
          "Strategy": "Active", "Geography": "U.S.", "Weighting scheme": "Proprietary"}
BUFR_L = {"Asset Class": "Alternatives", "Niche": "S&P 500", "Strategy": "Equal", "Geography": "U.S.",
          "Weighting scheme": "Equal", "Selection criteria": "Fixed"}


# =========================================================================== etf_common.classify
class ClassifyVolatility(unittest.TestCase):
    def test_uvxy_short_term_futures_is_long_vix(self):
        for name in ("ProShares Ultra VIX Short-Term Futures ETF", "ProShares Ultra VIX Short Term Futures ETF"):
            c = classify(name, VIX_L, index="S&P 500 VIX Short-Term Futures Index", lev=1.5)
            self.assertEqual(tree(c), ("Multi-asset & alternatives", "Volatility", "Long VIX"), name)
            self.assertEqual((c["oi"], c["buf"], c["single"]), (0, 0, 0))
        self.assertEqual(classify("VIX Short-Term Futures ETF", VIX_L)["th"], "Long VIX")

    def test_inverse_vix_is_short_vix(self):
        for name, lev in (("ProShares Short VIX Short Term Futures ETF", -1.0),   # SVXY: name and flag
                          ("ProShares Short VIX Short Term Futures ETF", 1.0),    # the name alone
                          ("-1x Short VIX Futures ETF", -1.0),                    # SVIX
                          ("Volatility Shares VIX Futures ETF", -1.0),            # the inverse flag alone
                          ("Inverse VIX Short-Term Futures ETN", 1.0)):
            c = classify(name, VIX_L, lev=lev)
            self.assertEqual(tree(c), ("Multi-asset & alternatives", "Volatility", "Short VIX"), name)


class ClassifyCrypto(unittest.TestCase):
    def test_coin_trusts_filed_under_currency_are_crypto(self):
        for name, labels in (("The Zcash ETF Shares", COIN_L),
                             ("Grayscale Hyperliquid Staking ETF", dict(COIN_L, **{"Weighting scheme": "Fixed"}))):
            c = classify(name, labels)
            self.assertEqual(tree(c), ("Crypto", "Basket & other coins", "Other coins"), name)
            self.assertEqual(c["single"], 0)
        self.assertEqual(tree(classify("iShares Bitcoin Trust ETF", {"Asset Class": "Currency", "Category": "Pair"})),
                         ("Crypto", "Bitcoin", "Bitcoin spot"))

    def test_real_currency_and_crypto_equity_stay_put(self):
        self.assertEqual(tree(classify("Invesco CurrencyShares Euro Trust", {"Asset Class": "Currency"})),
                         ("Currency", "Currency", "Single currency"))
        self.assertEqual(classify("Valkyrie Bitcoin Miners ETF", {"Asset Class": "Equity"})["ac"], "Equity")
        self.assertEqual(classify("Valkyrie Bitcoin Miners ETF", {})["ac"], "Equity")   # undecoded: miner

    def test_digital_economy_niche_splits_crypto_from_internet(self):
        # 2026-11-03: TradingView files crypto-industry stock funds and internet funds under one niche,
        # "Digital economy"; the fund's own name or index decides (labels as TradingView serves them)
        de = {"Asset Class": "Equity", "Category": "Sector", "Focus": "Theme", "Niche": "Digital economy",
              "Strategy": "Vanilla", "Geography": "Global"}
        crypto = ("Equity", "Theme", "Fintech & crypto equities")
        self.assertEqual(tree(classify("Bitwise Crypto Industry Innovators ETF", de, "Bitwise Crypto Innovators 30 Index")), crypto)
        self.assertEqual(tree(classify("First Trust SkyBridge Crypto Industry and Digital Economy ETF", de, "No Underlying Index")), crypto)
        self.assertEqual(tree(classify("CoinShares Bitcoin Mining and Digital Power ETF", de)), crypto)
        self.assertEqual(tree(classify("VanEck Digital Transformation ETF", de, "MVIS Global Digital Assets Equity Index")), crypto)
        self.assertEqual(tree(classify("VanEck Onchain Economy ETF", de)), crypto)
        internet = ("Equity", "Theme", "Internet")
        self.assertEqual(tree(classify("Global X Social Media ETF", de, "Solactive Social Media Index")), internet)
        self.assertEqual(tree(classify("Franklin Disruptive Commerce ETF", dict(de, Strategy="Active"))), internet)
        self.assertEqual(tree(classify("VanEck Digital India ETF", de, "MVIS Digital India Index")), internet)


class ClassifyFlags(unittest.TestCase):
    def test_plain_sp500_fund(self):
        self.assertEqual(classify("SPDR S&P 500 ETF TRUST", SPY_L, index="S&P 500"),
                         {"oi": 0, "buf": 0, "single": 0, "ac": "Equity", "seg": "Broad market", "th": "US large cap"})

    def test_single_stock_leveraged(self):
        c = classify("Direxion Daily TSLA Bull 2X ETF", TSLL_L, index="Tesla, Inc.", lev=2.0)
        self.assertEqual((c["single"], c["oi"], c["buf"]), (1, 0, 0))
        self.assertEqual(tree(c), ("Equity", "Sector", "Consumer discretionary"))
        self.assertEqual(classify("Direxion Daily TSLA Bull 2X Shares", {"Asset Class": "Equity"}, lev=2.0)["single"], 1)
        self.assertEqual(classify("MSFT Supplier Leaders ETF", {"Asset Class": "Equity"}, lev=1.0)["single"], 0)
        c = classify("Some Bitcoin Fund", {"Weighting scheme": "Single asset", "Focus": "Bitcoin"})
        self.assertEqual((c["single"], c["ac"]), (0, "Crypto"))      # a coin is not a single STOCK

    def test_buffer_fund(self):
        c = classify("FT Vest Laddered Buffer ETF", BUFR_L)
        self.assertEqual((c["buf"], c["oi"], c["single"]), (1, 0, 0))
        self.assertEqual(tree(c), ("Equity", "Income & options", "Buffer / defined outcome"))
        c = classify("Innovator Premium Income 15 Buffer ETF - April", {"Asset Class": "Alternatives"})
        self.assertEqual((c["buf"], c["oi"]), (1, 0))                 # buffer wins over the income words

    def test_covered_call_and_option_income(self):
        c = classify("JPMorgan Equity Premium Income ETF", JEPI_L)
        self.assertEqual((c["oi"], c["buf"], c["single"]), (1, 0, 0))
        self.assertEqual(tree(c), ("Equity", "Income & options", "Covered call & option income"))
        self.assertEqual(classify("Acme US Large Cap Fund", {"Asset Class": "Equity", "Strategy": "Buy-write"})["oi"], 1)
        c = classify("YieldMax TSLA Option Income Strategy ETF", {"Asset Class": "Equity"})
        self.assertEqual((c["oi"], c["single"], c["th"]), (1, 1, "Single-stock option income"))
        self.assertEqual(classify("Acme WeeklyPay High Income ETF", {"Asset Class": "Equity"})["oi"], 0)

    def test_t_bill_fund(self):
        self.assertEqual(tree(classify("State Street SPDR Bloomberg 1-3 Month T-Bill ETF", BIL_L)),
                         ("Bonds", "T-bills & cash", "T-bills"))


# =========================================================================== etf_common helpers
class CommonHelpers(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(ec.plain("AMEX:SPY"), "SPY")
        self.assertEqual(ec.plain("SPY"), "SPY")
        self.assertEqual(ec.plain("NYSE:BRK.B"), "BRK.B")

    def test_num(self):
        for bad in (True, False, None, float("nan"), float("inf"), float("-inf"), "1.5", [1]):
            self.assertIsNone(ec.num(bad), repr(bad))
        self.assertEqual(ec.num(3), 3.0)
        self.assertIsInstance(ec.num(3), float)
        self.assertEqual(ec.num(-2.5), -2.5)
        self.assertEqual(ec.num(0), 0.0)

    def test_epoch_to_date(self):
        self.assertEqual(ec.epoch_to_date(0), "1970-01-01")
        self.assertEqual(ec.epoch_to_date(TS_1031), "2025-10-31")
        self.assertEqual(ec.epoch_to_date(TS_1031 + 43199), "2025-10-31")    # 23:59:59 UTC, same day
        self.assertEqual(ec.epoch_to_date(str(TS_1031)), "2025-10-31")
        for bad in (None, "x", float("nan"), 1e30):
            self.assertIsNone(ec.epoch_to_date(bad), repr(bad))

    def test_bucket_is_crc32_of_the_plain_ticker(self):
        # web/etf.js falls back to crc32(s) % 64 -- these values pin that both sides agree
        self.assertEqual(ec.bucket("SPY"), 63)
        self.assertEqual(ec.bucket("QQQ"), 34)
        self.assertEqual(ec.bucket("BRK.B"), 44)
        self.assertNotEqual(ec.bucket("AMEX:SPY"), ec.bucket("SPY"))   # always pass the PLAIN ticker
        for s in ("A", "TQQQ", "IBIT", "ZCSH"):
            self.assertEqual(ec.bucket(s), zlib.crc32(s.encode()) % ec.N_BUCKETS)
            self.assertTrue(0 <= ec.bucket(s) < 64)

    def test_page_url_and_profile_path(self):
        self.assertEqual(ec.page_url("AMEX:SPY"), "https://www.tradingview.com/symbols/AMEX-SPY/")
        self.assertEqual(ec.page_url("NYSE:BRK/B", "holdings/"),
                         "https://www.tradingview.com/symbols/NYSE-BRK.B/holdings/")
        self.assertEqual(ec.profile_path("NYSE:BRK/B"), ec.PROFILE_FILES / "NYSE-BRK.B.json")

    def test_labels_for(self):
        maps = {"asset_class": {"h1": "Equity"}, "category": {"7": "Sector"}, "focus": {"6": "Volatility"}}
        got = ec.labels_for({"asset_class": "h1", "category": 7}, {"cls": {"Category": "Size and style"}, "focus": "6"}, maps)
        self.assertEqual(got, {"Category": "Size and style", "Asset Class": "Equity", "Focus": "Volatility"})
        got = ec.labels_for({"asset_class": "zz", "focus": ""}, {"focus": "6"}, maps)   # unknown code, empty code
        self.assertEqual(got, {})
        self.assertEqual(ec.labels_for(None, None, None), {})

    def test_region(self):
        for geo, want in (("", "Global (incl. US)"), ("Global", "Global (incl. US)"),
                          ("Global ex-U.S.", "International (ex-US)"), ("Emerging markets", "Emerging markets"),
                          ("Developed Europe", "Europe"), ("Asia-Pacific", "Asia-Pacific"), ("Japan", "Japan"),
                          ("Hong Kong", "China"), ("North America", "North America"), ("U.S.", None),
                          ("Middle East", "Other single country")):
            self.assertEqual(ec._region(geo), want, geo)

    def test_json_atomic_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sub" / "x.json"
            ec.write_json_atomic(p, {"a": [1, 2.5, None], "b": "é"})
            self.assertEqual(ec.read_json(p), {"a": [1, 2.5, None], "b": "é"})
            self.assertIn('"é"', p.read_text(encoding="utf-8"))           # ensure_ascii=False
            with self.assertRaises(ValueError):
                ec.write_json_atomic(p, {"a": float("nan")})               # allow_nan=False
            self.assertEqual(sorted(x.name for x in p.parent.iterdir()), ["x.json"])   # no tmp left over
            self.assertEqual(ec.read_json(p), {"a": [1, 2.5, None], "b": "é"})      # old file intact
            self.assertEqual(ec.read_json(Path(d) / "missing.json", 7), 7)
            (Path(d) / "bad.json").write_text("{nope", encoding="utf-8")
            self.assertIsNone(ec.read_json(Path(d) / "bad.json"))


# =========================================================================== build_etf small helpers
class BuildHelpers(unittest.TestCase):
    def test_rnd(self):
        self.assertEqual(b.rnd(1.23456, 2), 1.23)
        self.assertEqual(b.rnd(2.6, 0), 3)
        self.assertIsInstance(b.rnd(2.6, 0), int)
        z = b.rnd(-0.00001, 4)
        self.assertEqual((z, math.copysign(1, z)), (0.0, 1.0))           # never "-0.0"
        for bad in (None, True, float("nan"), "1"):
            self.assertIsNone(b.rnd(bad, 2))

    def test_sig(self):
        self.assertEqual(b.sig(123.456), 123.5)
        self.assertEqual(b.sig(0.0123456), 0.01235)
        self.assertEqual(b.sig(-2.34567), -2.346)
        self.assertEqual(b.sig(9999.6), 10000)
        self.assertEqual(b.sig(12345.6), 12346)                          # integers keep every digit
        self.assertIsInstance(b.sig(12345.6), int)
        self.assertEqual(b.sig(0), 0)
        self.assertIsNone(b.sig(None))

    def test_pct_med_dates(self):
        self.assertEqual(b.pct(5), 0.05)
        self.assertIsNone(b.pct("5"))
        self.assertEqual(b.med([None, 3, 1, 2]), 2)
        self.assertEqual(b.med([1, 2, 3, 4]), 2.5)
        self.assertIsNone(b.med([None]))
        self.assertIsNone(b.med([]))
        self.assertEqual(b.parse_date("2026-11-02T10:00:00+08:00"), AS_OF)
        self.assertIsNone(b.parse_date(None))
        self.assertIsNone(b.parse_date("bad"))
        self.assertAlmostEqual(b.years_between(dt.date(2025, 11, 2), AS_OF), 365 / 365.25)


class NormIndex(unittest.TestCase):
    def test_equivalent_spellings_normalise_equal(self):
        for raw in ("S&P 500", "S&P 500®", "S&P 500 Index", "S&P 500® Index", "S&P 500 Total Return Index",
                    "The S&P 500 Index (USD)", "S&P 500 Net TR", "S&P 500 Gross Total Return USD Index"):
            self.assertEqual(b.norm_index(raw), "s&p 500", raw)
        for raw in ("NASDAQ-100 Index®", "Nasdaq 100 Total Return Index", "NASDAQ-100™ Index"):
            self.assertEqual(b.norm_index(raw), "nasdaq 100", raw)

    def test_select_sector_family(self):
        self.assertEqual(b.norm_index("Technology Select Sector Index - USD"), "technology select sector")
        self.assertEqual(b.norm_index("S&P Technology Select Sector Index"), "technology select sector")
        self.assertEqual(b.norm_index("S&P Industrials Select Sector Index"), "industrial select sector")
        self.assertEqual(b.norm_index("Industrial Select Sector Index"), "industrial select sector")

    def test_no_index_is_none(self):
        for raw in ("No Underlying Index", "no underlying index", "", None, "Index", "The Index"):
            self.assertIsNone(b.norm_index(raw), repr(raw))

    def test_different_indexes_stay_different(self):
        self.assertNotEqual(b.norm_index("S&P 500 Equal Weight Index"), b.norm_index("S&P 500 Index"))
        self.assertEqual(b.norm_index("ICE US Treasury 20+ Year Index"), "ice us treasury 20+ year")   # "tr" inside a word stays


class LevFactor(unittest.TestCase):
    def test_branches(self):
        for row, want in (({}, 1.0), ({"leveraged_flag": None}, 1.0),
                          ({"leveraged_flag": "Non-leveraged"}, 1.0),
                          ({"leveraged_flag": "Non-leveraged", "leverage_ratio": "2x"}, 1.0),
                          ({"leveraged_flag": "Leveraged", "leverage_ratio": "3x"}, 3.0),
                          ({"leveraged_flag": "Leveraged", "leverage_ratio": "1.5x"}, 1.5),
                          ({"leveraged_flag": "Leveraged", "leverage_ratio": "Variable"}, 2.0),
                          ({"leveraged_flag": "Leveraged"}, 2.0),
                          ({"leveraged_flag": "Inverse", "leverage_ratio": "2x"}, -2.0),
                          ({"leveraged_flag": "Inverse", "leverage_ratio": "-3x"}, -3.0),
                          ({"leveraged_flag": "Inverse", "leverage_ratio": "Other"}, -1.0),
                          ({"leveraged_flag": "Inverse"}, -1.0),
                          ({"inverse_flag": True}, -1.0),
                          ({"inverse_flag": "1", "leverage_ratio": "2x"}, -2.0)):
            self.assertEqual(b.lev_factor(row), want, row)


# =========================================================================== rows
SPY_ROW = {"description": "SPDR S&P 500 ETF TRUST", "exchange": "AMEX", "issuer": "State Street", "brand": "SPDR",
           "launch_date": epoch(1993, 1, 22), "close": 680.5, "close[1]": 675.0, "aum": 690e9,
           "average_volume_30d_calc": 70e6, "nav_discount_premium": 0.01, "etf_holdings_count": 503,
           "expense_ratio": 0.0945, "dividends_yield": 1.1, "dividends_frequency": "Quarterly",
           "fund_flows.1M": 12e9, "fund_flows.1Y": 50e9, "nav_total_return.1M": 2.5, "nav_total_return.3Y": 70.0,
           "Perf.1M": 2.4, "Perf.W": 0.5, "beta_1_year": 1.0, "RSI": 61.2, "SMA50": 670.0, "SMA200": 600.0,
           "price_52_week_high": 690.0, "price_52_week_low": 480.0, "High.All": 690.0,
           "leveraged_flag": "Non-leveraged", "actively_managed": "0", "currency": "USD", "country_code_fund": "US"}


class BuildRow(unittest.TestCase):
    def test_tradingview_basis_when_no_metrics(self):
        r = b.build_row("AMEX:SPY", SPY_ROW, {}, {}, None, AS_OF)
        self.assertEqual((r["s"], r["x"], r["tv"], r["pb"]), ("SPY", "AMEX", "AMEX:SPY", 63))
        self.assertEqual((r["ac"], r["seg"], r["th"]), ("Equity", "Broad market", "US large cap"))
        self.assertEqual(r["rb"], 1)
        self.assertEqual((r["r1m"], r["p1m"], r["p1w"]), (0.025, 0.024, 0.005))
        self.assertAlmostEqual(r["p1d"], 680.5 / 675 - 1)
        self.assertAlmostEqual(r["a3y"], 1.7 ** (1 / 3) - 1)
        self.assertEqual((r["beta1y"], r["rsi"]), (1.0, 61.2))
        for k, ref in (("ma50", 670), ("ma200", 600), ("h52", 690), ("l52", 480), ("cdd", 690)):
            self.assertAlmostEqual(r[k], 680.5 / ref - 1, msg=k)
        self.assertEqual(r["dv30"], 47_635_000_000)
        self.assertEqual((r["pd"], r["er"], r["yld"], r["px"], r["aum"]), (0.0001, 0.000945, 0.011, 680.5, 690_000_000_000))
        self.assertEqual(r["f1mp"], round(12 / 678, 4))
        self.assertEqual((r["lev"], r["kind"], r["act"], r["ln"]), (1, "ETF", 0, "1993-01-22"))
        self.assertIsInstance(r["lev"], int)
        self.assertEqual(r["age"], round((AS_OF - dt.date(1993, 1, 22)).days / 365.25, 2))
        self.assertEqual((r["clos"], r["new"], r["oi"], r["single"], r["buf"]), (0, 0, 0, 0, 0))

    def test_metrics_basis_wins_and_scanner_only_fills_gaps(self):
        met = {"r1m": 0.02, "r1y": 0.15, "rsi": 55.0, "vol1y": 0.18}
        r = b.build_row("AMEX:SPY", SPY_ROW, {}, {}, met, AS_OF)
        self.assertEqual(r["rb"], 0)
        self.assertEqual((r["r1m"], r["r1y"], r["rsi"], r["vol1y"]), (0.02, 0.15, 55.0, 0.18))
        self.assertAlmostEqual(r["ma50"], 680.5 / 670 - 1)                 # not in metrics: scanner fills it
        for k in ("p1m", "p1d", "a3y", "beta1y", "cdd"):                  # no TradingView fallback on basis 0
            self.assertIsNone(r[k], k)

    def test_flags_kind_leverage_and_top10(self):
        tq = {"description": "ProShares UltraPro QQQ", "close": 9.87654, "aum": 20e6, "launch_date": epoch(2010, 2, 9),
              "leveraged_flag": "Leveraged", "leverage_ratio": "3x"}
        r = b.build_row("NASDAQ:TQQQ", tq, {}, {}, None, AS_OF)
        self.assertEqual((r["lev"], r["clos"], r["px"]), (3, 1, 9.8765))   # < $25M after a year; 4 dp under $10
        r = b.build_row("AMEX:XYZ", {"description": "Acme 1.5x Fund", "leveraged_flag": "Leveraged",
                                     "leverage_ratio": "1.5x", "launch_date": epoch(2026, 10, 3)}, {}, {}, None, AS_OF)
        self.assertEqual((r["lev"], r["new"], r["clos"]), (1.5, 1, 0))
        r = b.build_row("AMEX:VXX", {"description": "iPath Series B S&P 500 VIX Short-Term Futures ETN"}, {}, {}, None, AS_OF)
        self.assertEqual(r["kind"], "ETN")
        prof = {"legal_structure_tr": "Exchange-traded note", "index_tracked": "No Underlying Index",
                "top_holdings": [{"weight": 7.9}, {"weight": 6.5}, {"weight": None}]}
        r = b.build_row("AMEX:ABC", {"description": "Acme Fund"}, prof, {}, None, AS_OF)
        self.assertEqual((r["kind"], r["idx"], r["t10"]), ("ETN", None, 0.144))

    def test_finish_row_rounding(self):
        r = rec(r1m=0.123456, beta1y=1.23456, rsi=55.56, hc=503.0, mdd1y=-0.00001, yld=0.0123456)
        b.finish_row(r)
        self.assertEqual((r["r1m"], r["beta1y"], r["rsi"], r["hc"], r["yld"]), (0.1235, 1.235, 55.6, 503, 0.0123))
        self.assertIsInstance(r["hc"], int)
        self.assertEqual(math.copysign(1, r["mdd1y"]), 1.0)               # -0.00001 -> 0.0, not -0.0


# =========================================================================== encode + contract
def payload(tickers=("SPY", "QQQ")):
    """A minimal valid etf.json built with the real encode(); columns and meta read at test time."""
    recs = [rec(s=s, tv="AMEX:" + s, n=s + " fund", x="AMEX", ac="Equity", seg="Broad market",
                th="US large cap", pb=ec.bucket(s), aum=1e9, r1m=0.01) for s in tickers]
    dicts, rows = b.encode(recs)
    mt = b.meta()
    for c in b.COLS:          # robust to columns added mid-edit; MetaCoverage checks meta() itself
        mt.setdefault(c, {"label": c, "unit": "n", "tip": c, "group": "test"})
    summary = {k: {} for k in ("verdict", "heat", "rot", "flows", "trends", "launches")}
    summary["six"] = [{}] * 6
    return {"v": b.V, "as_of": "2026-11-02", "generated": "2026-11-02T10:00:00+0800", "n": len(rows),
            "cols": list(b.COLS), "dict": dicts, "rows": rows, "taxonomy": [{"lvl": "ac", "ac": "Equity", "n": 2}],
            "summary": summary, "bench": {"SPY": {}}, "meta": mt}


def put(d, j, col, v):
    d["rows"][j][d["cols"].index(col)] = v


class Encode(unittest.TestCase):
    RECS = [rec(s="SPY", x="AMEX", ac="Equity", seg="Broad market", th="US large cap", dfreq="Quarterly",
                aum=690e9, r1m=0.02, n="SPDR S&P 500"),
            rec(s="TLT", x="NASDAQ", ac="Bonds", seg="Treasuries", th="Long (10y+)", dfreq="Monthly",
                aum=50e9, r1m=-0.01, n="iShares 20+ Year"),
            rec(s="QQQ", x="NASDAQ", ac="Equity", seg="Broad market", th="US large cap", dfreq="",
                aum=380e9, r1m=0.03, n="Invesco QQQ")]

    def test_sorted_dictionaries(self):
        dicts, rows = b.encode(self.RECS)
        self.assertEqual(set(dicts), set(b.DICT_COLS))
        self.assertEqual(dicts["ac"], ["Bonds", "Equity"])
        self.assertEqual(dicts["x"], ["AMEX", "NASDAQ"])
        self.assertEqual(dicts["dfreq"], ["Monthly", "Quarterly"])          # "" is not a value
        self.assertEqual(dicts["iss"], [])
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(len(r) == len(b.COLS) for r in rows))
        self.assertEqual(rows[0][b.COLS.index("ac")], 1)

    def test_round_trip(self):
        dicts, rows = b.encode(self.RECS)
        for r, row in zip(self.RECS, rows):
            for c, v in zip(b.COLS, row):
                if c in dicts:
                    want = None if r[c] in (None, "") else r[c]
                    got = None if v is None else dicts[c][v]
                else:
                    want, got = r[c], v
                self.assertEqual(got, want, f"{r['s']}.{c}")

    def test_dictionaries_do_not_depend_on_row_order(self):
        self.assertEqual(b.encode(self.RECS)[0], b.encode(self.RECS[::-1])[0])


class MetaCoverage(unittest.TestCase):
    def test_every_column_has_label_unit_tip_group(self):
        mt = b.meta()
        for c in b.COLS:
            self.assertIn(c, mt, c)
            for f in ("label", "unit", "tip", "group"):
                self.assertTrue(mt[c].get(f), f"meta[{c}].{f} empty")

    def test_column_lists_are_consistent(self):
        self.assertEqual(len(set(b.COLS)), len(b.COLS))
        self.assertLessEqual(set(b.DICT_COLS), set(b.COLS))
        self.assertLessEqual(set(b.CONTRACT_COLS), set(b.COLS))
        self.assertLessEqual(set(b.METRIC_KEYS), set(b.COLS))

    def test_every_metrics_key_reaches_a_column(self):
        import etf_metrics as em          # the producer of metrics.json; build copies only METRIC_KEYS
        self.assertEqual(set(em.KEYS), set(b.METRIC_KEYS))


class CheckPayload(unittest.TestCase):
    def test_minimal_payload_is_valid(self):
        self.assertEqual(b.check_payload(payload()), [])

    def test_missing_top_level_key_stops_early(self):
        d = payload()
        del d["bench"]
        self.assertEqual(b.check_payload(d), ["missing top-level key bench"])

    def test_version_and_as_of(self):
        d = payload()
        d["v"], d["as_of"] = 2, "2026-11"
        errs = b.check_payload(d)
        self.assertIn("v=2", errs)
        self.assertIn("as_of '2026-11'", errs)

    def test_unknown_column_key_fails(self):
        d = payload()
        d["cols"] = d["cols"] + ["zzz"]
        for row in d["rows"]:
            row.append(None)
        self.assertEqual(b.check_payload(d), ["meta missing zzz"])

    def test_row_shape_count_and_duplicate_columns(self):
        d = payload()
        d["rows"][0].append(1)
        self.assertIn(f"row 0 has {len(d['cols']) + 1} cells, cols {len(d['cols'])}", b.check_payload(d))
        d = payload()
        d["n"] = 3
        self.assertIn("n=3 but 2 rows", b.check_payload(d))
        d = payload()
        d["cols"] = d["cols"] + ["s"]
        for row in d["rows"]:
            row.append(row[d["cols"].index("s")])
        self.assertIn("duplicate cols", b.check_payload(d))

    def test_wrong_types(self):
        d = payload()
        put(d, 0, "r1m", "0.1")
        put(d, 1, "aum", True)
        put(d, 1, "vol1y", [0.2])
        errs = b.check_payload(d)
        self.assertIn("SPY: r1m not numeric ('0.1')", errs)
        self.assertIn("QQQ: aum not numeric (True)", errs)
        self.assertIn("QQQ: vol1y not numeric ([0.2])", errs)

    def test_bad_flags_and_dq_count(self):
        d = payload()
        put(d, 0, "oi", 2)
        put(d, 0, "buf", None)
        put(d, 1, "dq", -1)
        errs = b.check_payload(d)
        self.assertIn("SPY: flag oi=2", errs)
        self.assertIn("SPY: flag buf=None", errs)
        self.assertIn("QQQ: dq=-1", errs)
        for bad in (1.5, "2", None):
            d = payload()
            put(d, 0, "dq", bad)
            self.assertEqual(b.check_payload(d), [f"SPY: dq={bad!r}"], repr(bad))
        d = payload()
        put(d, 0, "dq", 3)                    # a count, not a 0/1 flag
        self.assertEqual(b.check_payload(d), [])

    def test_dict_index_pb_and_tickers(self):
        d = payload()
        put(d, 0, "ac", 9)
        put(d, 1, "ac", "Equity")
        errs = b.check_payload(d)
        self.assertIn("SPY: ac index 9 out of range", errs)
        self.assertIn("QQQ: ac index 'Equity' out of range", errs)
        d = payload()
        put(d, 0, "pb", 0)
        self.assertEqual(b.check_payload(d), ["SPY: pb 0 != bucket 63"])
        d = payload()
        put(d, 1, "s", "SPY")
        put(d, 1, "pb", ec.bucket("SPY"))
        self.assertEqual(b.check_payload(d), ["row 1: bad/duplicate ticker 'SPY'"])

    def test_stops_after_30_errors(self):
        d = payload(tuple(f"T{i}" for i in range(40)))
        for j in range(40):
            put(d, j, "oi", 2)
        errs = b.check_payload(d)
        self.assertEqual(len(errs), 32)
        self.assertEqual(errs[-1], "... (stopped after 30)")

    def test_meta_summary_bench_taxonomy_size(self):
        d = payload()
        d["meta"]["aum"] = dict(d["meta"]["aum"], tip="")
        del d["summary"]["rot"]
        d["summary"]["six"] = [{}] * 5
        d["bench"] = {"QQQ": {}}
        d["taxonomy"] = [{"lvl": "x", "n": 1}]
        errs = b.check_payload(d, size=b.MAX_BYTES + 1)
        for want in ("meta[aum].tip empty", "summary missing rot", "summary.six must have 6 numbers",
                     "bench lacks SPY"):
            self.assertIn(want, errs)
        self.assertTrue(any(e.startswith("bad taxonomy row") for e in errs), errs)
        self.assertTrue(any(e.startswith("etf.json ") and "MB >" in e for e in errs), errs)

    def test_shards(self):
        good = b.shard_record(PROFILE, {"t0": "2016-11-04", "step": "W", "tr": [1, 2], "px": [1, 2]})
        good["dq"] = [["2026-09-15", 1.0, -0.5]]
        self.assertEqual(b.check_payload(payload(), shards={63: {"SPY": good}}), [])
        errs = b.check_payload(payload(), shards={
            5: {"SPY": {"d": "x"}},                                       # SPY lives in shard 63
            34: {"QQQ": {"zz": 1, "top": [["A", "a", 0.1, None]], "ser": {"step": "D", "t0": "2016-11-04"}}}})
        self.assertIn("shard 05 holds SPY (bucket 63)", errs)
        self.assertIn("shard 34 QQQ: unknown keys ['zz']", errs)
        self.assertIn("QQQ: top row ['A', 'a', 0.1, None] not [tvsym,name,w,shchg1m,mv]", errs)
        self.assertIn("QQQ: bad ser header", errs)

    def test_holders(self):
        rows_by_s = {"SPY": rec(s="SPY", tv="AMEX:SPY")}
        good = b.build_holders(rows_by_s, {"AMEX:SPY": PROFILE}, "2026-11-02")
        self.assertEqual(b.check_payload(payload(), holders=good), [])
        errs = b.check_payload(payload(), holders={"v": 1, "as_of": "2026-11-02", "h": {"NVDA": [["SPY"]]}})
        self.assertIn("holders missing names", errs)
        self.assertIn("holders[NVDA] malformed", errs)

    # 2026-11-03: found by this suite -- `--check` on an etf.json without the dq column crashed with KeyError: 'dq'
    def test_missing_contract_column_is_reported_not_raised(self):
        d = payload()
        i = d["cols"].index("dq")
        d["cols"] = d["cols"][:i] + d["cols"][i + 1:]
        for row in d["rows"]:
            del row[i]
        errs = b.check_payload(d)
        self.assertTrue(any(e.startswith("cols missing") and "'dq'" in e for e in errs), errs)

    def test_dict_key_without_column_is_reported_not_raised(self):
        d = payload()
        d["dict"]["zzz"] = ["a"]
        self.assertIn("dict keys without a column ['zzz']", b.check_payload(d))

    def test_dq_count_rejects_bool(self):
        d = payload()
        d["rows"][0][d["cols"].index("dq")] = True       # bool is an int in Python; not a count
        self.assertTrue(any(e.endswith("dq=True") for e in b.check_payload(d)), b.check_payload(d))


# =========================================================================== taxonomy + summary
class Taxonomy(unittest.TestCase):
    def test_is_plain(self):
        self.assertTrue(b.is_plain(rec()))
        self.assertTrue(b.is_plain(rec(lev=1.0)))
        for kw in ({"lev": 2}, {"lev": -1}, {"lev": 1.5}, {"single": 1}):
            self.assertFalse(b.is_plain(rec(**kw)), kw)

    def test_node_rows_medians_over_plain_funds_only(self):
        lc = dict(ac="Equity", seg="Broad market", th="US large cap")
        recs = [rec(s="E1", aum=1000e6, f1m=5e6, r1m=0.02, r1y=0.10, **lc),
                rec(s="E2", aum=200e6, f1m=1e6, r1m=0.04, r1y=0.30, **lc),
                rec(s="E3", aum=40e6, f1m=0, r1m=0.03, r1y=0.90, **lc),
                rec(s="L1", aum=900e6, f1m=50e6, r1m=0.50, r1y=2.0, lev=3, **lc),
                rec(s="S1", aum=800e6, f1m=40e6, r1m=0.60, r1y=3.0, single=1, **lc),
                rec(s="T1", ac="Equity", seg="Theme", th="Semiconductors", aum=300e6, f1m=2e6, r1m=-0.01, r1y=0.5),
                rec(s="B1", ac="Bonds", seg="Treasuries", th="Long (10y+)", aum=500e6, f1m=-3e6, r1m=0.005, r1y=-0.02)]
        t = b.node_rows(recs)
        self.assertEqual([(r["lvl"], r["ac"], r["seg"], r["th"]) for r in t], [
            ("ac", "Equity", None, None), ("seg", "Equity", "Broad market", None),
            ("th", "Equity", "Broad market", "US large cap"), ("seg", "Equity", "Theme", None),
            ("th", "Equity", "Theme", "Semiconductors"), ("ac", "Bonds", None, None),
            ("seg", "Bonds", "Treasuries", None), ("th", "Bonds", "Treasuries", "Long (10y+)")])
        n = t[2]
        self.assertEqual((n["n"], n["n_lev"], n["aum"], n["f1m"]), (3, 2, 1_240_000_000, 6_000_000))
        self.assertEqual((n["r1m"], n["r1y"], n["r1w"]), (0.03, 0.3, None))
        self.assertEqual((n["best"], n["worst"]), (["E2", 0.3], ["E1", 0.1]))
        self.assertEqual((t[0]["n"], t[0]["n_lev"], t[0]["aum"], t[0]["r1m"]), (4, 2, 1_540_000_000, 0.025))

    def test_node_with_only_leveraged_funds(self):
        t = b.node_rows([rec(s="L", ac="Equity", seg="Broad market", th="US large cap", lev=-1, aum=1e9, r1m=0.1, r1y=0.2)])
        self.assertEqual((t[-1]["n"], t[-1]["n_lev"], t[-1]["aum"], t[-1]["r1m"]), (0, 1, 0, None))
        self.assertNotIn("best", t[-1])


def summarise(recs):
    return b.build_summary(recs, {r["s"]: r for r in recs}, b.node_rows(recs), "2026-11-02", {"text": "test"})


class Summary(unittest.TestCase):
    def test_six_numbers_verdict_flows_launches(self):
        bm = dict(ac="Equity", seg="Broad market")
        recs = [rec(s="SPY", aum=600e9, f1m=10e9, ma200=0.08, r1m=0.02, **bm),
                rec(s="QQQ", aum=300e9, f1m=-2e9, ma200=-0.01, r1m=0.04, **bm),
                rec(s="TINY", aum=50e6, f1m=1e6, ma200=-0.2, r1m=0.5, **bm),
                rec(s="TQQQ", aum=25e9, f1m=3e9, lev=3, ma200=0.3, r1m=0.12, **bm),
                rec(s="SQQQ", aum=3e9, f1m=1e9, lev=-3, ma200=-0.3, r1m=-0.1, **bm),
                rec(s="AGG", ac="Bonds", seg="Aggregate", aum=120e9, f1m=1e9, r1m=0.005),
                rec(s="TLT", ac="Bonds", seg="Treasuries", aum=50e9, f1m=-1e9, r1m=-0.01),
                rec(s="NEWF", ac="Equity", seg="Theme", new=1, ln="2026-10-20"),
                rec(s="NEWG", ac="Equity", seg="Theme", new=1, ln="2026-09-01")]
        s = summarise(recs)
        six = {x["k"]: x for x in s["six"]}
        self.assertEqual(len(s["six"]), 6)
        self.assertEqual(six["funds"]["v"], 9)
        self.assertEqual(six["aum"]["v"], 1_098_050_000_000)
        self.assertEqual(six["f1m"]["v"], 12_001_000_000)
        self.assertEqual((six["above200"]["v"], six["above200"]["n"]), (0.5, 2))
        self.assertEqual(six["eqbd1m"]["v"], [0.03, -0.0025])
        self.assertEqual(six["levinv"]["v"], 2_000_000_000)
        v = s["verdict"]
        self.assertTrue(v.startswith("Over the last month the most money went into Equity › Broad market (+$12.0B)"), v)
        self.assertIn("the most left Bonds › Treasuries (−$1.0B)", v)
        self.assertTrue(v.endswith("50% of equity ETFs trade above their 200-day average."), v)
        self.assertEqual(s["flows"]["in"][0]["s"], "SPY")
        self.assertEqual(s["flows"]["out"][0]["s"], "QQQ")
        self.assertEqual([r["s"] for r in s["launches"]["rows"]], ["NEWF", "NEWG"])

    def test_strongest_trends_rule(self):
        base = dict(ac="Equity", aum=1e9, dv30=50e6)
        lc = dict(base, seg="Broad market", th="US large cap")
        recs = [rec(s="A", r6m=0.20, vol1y=0.15, **lc),
                rec(s="B", r6m=0.30, vol1y=0.20, **lc),
                rec(s="C", r6m=0.25, vol1y=0.12, ma200=0.04, **lc),
                rec(s="D", seg="Factor & style", th="Low volatility", r6m=0.05, vol1y=0.02, **base),
                rec(s="K", seg="Theme", th="Semiconductors", r6m=0.20, _vm=0.01, **base),
                rec(s="E", ac="Bonds", seg="T-bills & cash", th="T-bills", r6m=0.02, vol1y=0.001, aum=1e9, dv30=50e6),
                rec(s="F", seg="Broad market", th="Lev", r6m=0.9, vol1y=0.6, lev=3, **base),
                rec(s="G", seg="Theme", th="One stock", r6m=0.9, vol1y=0.5, single=1, **base),
                rec(s="H", seg="Theme", th="Small", r6m=0.5, vol1y=0.2, ac="Equity", aum=400e6, dv30=50e6),
                rec(s="I", seg="Theme", th="Thin", r6m=0.5, vol1y=0.2, ac="Equity", aum=1e9, dv30=5e6),
                rec(s="J", seg="Theme", th="No 6M", r6m=None, vol1y=0.2, **base),
                rec(s="L", seg="Theme", th="No vol", r6m=0.5, **base)]
        rows = summarise(recs)["trends"]["rows"]
        self.assertEqual([(r["s"], r["score"], r["vol"], r["vb"]) for r in rows],
                         [("C", 2.083, 0.12, "vol1y"), ("B", 1.5, 0.2, "vol1y"),
                          ("K", 1.26, 0.1587, "tv1m"), ("D", 0.5, 0.02, "vol1y")])
        self.assertEqual((rows[0]["r6m"], rows[0]["ma200"], rows[0]["th"]), (0.25, 0.04, "US large cap"))

    def test_at_most_15_trends(self):
        recs = [rec(s=f"T{i}", ac="Equity", seg="Theme", th=f"Theme {i}", aum=1e9, dv30=50e6, r6m=0.01 * i, vol1y=0.2)
                for i in range(1, 21)]
        rows = summarise(recs)["trends"]["rows"]
        self.assertEqual([r["s"] for r in rows], [f"T{i}" for i in range(20, 5, -1)])


# =========================================================================== shards + holders
PROFILE = {
    "tv": "AMEX:SPY", "description": "Tracks the S&P 500.", "index_tracked": "S&P 500",
    "legal_structure_tr": "Unit investment trust", "replication_method_tr": "Full", "tax_type_tr": None,
    "isin": "US78462F1030", "cusip": "", "holding_report_date": TS_1031, "fetched_at": "2026-11-02T10:00:00+08:00",
    "top_holdings": [
        {"symbol": "NASDAQ:NVDA", "name": "NVIDIA Corp", "weight": 7.912, "shares_change_1m_pct": -0.5,
         "market_value": 55123456789.6},
        {"symbol": "NASDAQ:MSFT", "name": "Microsoft Corp", "weight": 6.5, "shares_change_1m_pct": None,
         "market_value": None},
        {"symbol": None, "name": "Cash", "weight": 0.1},
        {"symbol": "NYSE:ZERO", "name": "Zero", "weight": 0},
    ],
    "etf_asset_type_exposure": [
        {"name": "Cash", "weight": 0.5},
        {"name": "Stock", "weight": 99.5, "subtypes": [{"name": "Finance", "weight": 13.2},
                                                       {"name": "Technology", "weight": 33.1}]}],
    "etf_region_exposure": [{"name": "Europe", "weight": 0.5}, {"name": "North America", "weight": 99.5}],
}


class Shards(unittest.TestCase):
    def test_shard_record_shape(self):
        ser = {"t0": "2016-11-04", "step": "W", "tr": [100, 101.5], "px": [100, 101]}
        got = b.shard_record(PROFILE, ser)
        self.assertEqual(got, {
            "d": "Tracks the S&P 500.", "idx": "S&P 500", "struct": "Unit investment trust", "repl": "Full",
            "isin": "US78462F1030", "hd": "2025-10-31", "fa": "2026-11-02",
            "top": [["NASDAQ:NVDA", "NVIDIA Corp", 0.0791, -0.005, 55123456790],
                    ["NASDAQ:MSFT", "Microsoft Corp", 0.065, None, None],
                    [None, "Cash", 0.001, None, None], ["NYSE:ZERO", "Zero", 0.0, None, None]],
            "sect": [["Technology", 0.331], ["Finance", 0.132]],
            "asset": [["Stock", 0.995], ["Cash", 0.005]],
            "reg": [["North America", 0.995], ["Europe", 0.005]],
            "ser": ser})
        self.assertLessEqual(set(got), b.SHARD_KEYS)

    def test_bonds_series_only_and_empty(self):
        bond = {"etf_asset_type_exposure": [{"name": "Bond", "weight": 98.0, "subtypes": [
            {"name": "Government", "weight": 60.0}, {"name": "Corporate", "weight": 38.0}]}]}
        got = b.shard_record(bond, None)
        self.assertEqual(got["bsect"], [["Government", 0.6], ["Corporate", 0.38]])
        self.assertNotIn("sect", got)                                   # empty lists are dropped
        ser = {"t0": "2016-11-04", "step": "W", "tr": [1]}
        self.assertEqual(b.shard_record(None, ser), {"ser": ser})
        self.assertEqual(b.shard_record({}, None), {})

    def test_build_holders(self):
        rows_by_s = {"SPY": rec(s="SPY", tv="AMEX:SPY"), "QQQ": rec(s="QQQ", tv="NASDAQ:QQQ"),
                     "NOPRO": rec(s="NOPRO", tv="AMEX:NOPRO")}
        profiles = {"AMEX:SPY": PROFILE,
                    "NASDAQ:QQQ": {"top_holdings": [{"symbol": "NASDAQ:NVDA", "name": "NVIDIA Corporation", "weight": 9.1}]}}
        self.assertEqual(b.build_holders(rows_by_s, profiles, "2026-11-02"), {
            "v": b.V, "as_of": "2026-11-02", "n": 2,
            "h": {"NASDAQ:MSFT": [["SPY", 0.065]], "NASDAQ:NVDA": [["QQQ", 0.091], ["SPY", 0.0791]]},
            "names": {"NASDAQ:MSFT": "Microsoft Corp", "NASDAQ:NVDA": "NVIDIA Corp"}})   # first name seen wins


# =========================================================================== build() end to end
@contextlib.contextmanager
def redirected_paths(tmp_root):
    """Point every pathlib.Path constant of etf_common / build_etf that lives under the repo ROOT at the same
    relative path under tmp_root -- new constants are covered without listing them."""
    real = ec.ROOT
    with contextlib.ExitStack() as st:
        for mod in (ec, b):
            for name, val in list(vars(mod).items()):
                if isinstance(val, Path) and (val == real or real in val.parents):
                    st.enter_context(mock.patch.object(mod, name, Path(tmp_root) / val.relative_to(real)))
        yield


def write_universe(root):
    data = root / "data" / "etf"
    (data / "profiles" / "f").mkdir(parents=True)
    eq = {"asset_class": "eq"}
    rows = {
        "AMEX:SPY": dict(SPY_ROW, **eq),
        "NASDAQ:QQQ": dict(eq, description="Invesco QQQ Trust", exchange="NASDAQ", close=600.0, aum=380e9,
                           **{"nav_total_return.1M": 3.0, "Perf.1M": 2.9, "fund_flows.1M": 2e9}),
        "NASDAQ:TQQQ": dict(eq, description="ProShares UltraPro QQQ", exchange="NASDAQ", close=90.0, aum=28e9,
                            leveraged_flag="Leveraged", leverage_ratio="3x", **{"nav_total_return.1M": 9.0}),
        "AMEX:BIL": {"description": "SPDR Bloomberg 1-3 Month T-Bill ETF", "exchange": "AMEX", "close": 91.5,
                     "aum": 35e9, "asset_class": "fi", "category": "gt", "niche": "us"},
        "CBOE:ZCSH": {"description": "The Zcash ETF Shares", "exchange": "CBOE", "close": 25.0, "aum": 30e6,
                      "asset_class": "cur"},
        "AMEX:NEWF": dict(eq, description="Acme AI Leaders ETF", exchange="AMEX", close=25.2, aum=5e6,
                          launch_date=epoch(2026, 10, 13)),
    }
    (data / "scan.json").write_text(json.dumps({"as_of": "2026-11-02", "rows": rows}), encoding="utf-8")
    maps = {"asset_class": {"eq": "Equity", "fi": "Fixed income", "cur": "Currency"},
            "category": {"gt": "Government, treasury"}, "niche": {"us": "Ultra-short term"}}
    (data / "labels.json").write_text(json.dumps({"maps": maps}), encoding="utf-8")
    met = {"as_of": "2026-10-30", "m": {"AMEX:SPY": {"r1m": 0.021, "r1y": 0.18, "vol1y": 0.15}},
           "dq": {"NASDAQ:QQQ": [["2026-03-02", 0.6, -0.37]]}}
    (data / "metrics.json").write_text(json.dumps(met), encoding="utf-8")
    prof = dict(PROFILE, top_holdings=PROFILE["top_holdings"][:2])
    (data / "profiles" / "f" / "AMEX-SPY.json").write_text(json.dumps(prof), encoding="utf-8")


class LoadWeekly(unittest.TestCase):
    """weekly.parquet -> {tv: {t0, step "W", tr, px}}: a W-FRI grid, holiday/missing weeks forward
    filled, 4 significant digits. 10-16 (Fri) 100, no bar in the week of 10-23, 10-30 102.3456,
    Mon 11-02 103 (its week ends Fri 11-06) -> tr [100, 100, 102.3, 103]."""

    def load(self, frame, syms=None):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            if frame is not None:
                p = root / "data" / "etf" / "weekly.parquet"
                p.parent.mkdir(parents=True)
                frame.to_parquet(p, index=False)
            with redirected_paths(root), contextlib.redirect_stdout(io.StringIO()):
                return b.load_weekly(syms)

    def test_grid_ffill_sig_and_filter(self):
        import pandas as pd
        df = pd.DataFrame({"sym": ["AMEX:SPY"] * 3 + ["AMEX:QQQ"],
                           "date": pd.to_datetime(["2026-10-16", "2026-10-30", "2026-11-02", "2026-10-30"]),
                           "tr": [100.0, 102.3456, 103.0, 50.0], "px": [100.0, 102.0, 103.0, 50.0]})
        self.assertEqual(self.load(df, {"AMEX:SPY"}),
                         {"AMEX:SPY": {"t0": "2026-10-16", "step": "W", "tr": [100.0, 100.0, 102.3, 103.0],
                                       "px": [100.0, 100.0, 102.0, 103.0]}})
        self.assertEqual(set(self.load(df)), {"AMEX:SPY", "AMEX:QQQ"})

    def test_missing_file_or_columns(self):
        import pandas as pd
        self.assertEqual(self.load(None), {})
        self.assertEqual(self.load(pd.DataFrame({"ticker": ["AMEX:SPY"], "tr": [1.0]})), {})


class BuildEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        write_universe(root)
        with redirected_paths(root), contextlib.redirect_stdout(io.StringIO()):
            cls.out, cls.stats, cls.recs = b.build(write=False)
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cell(self, s, col):
        d = self.out
        row = next(r for r in d["rows"] if r[d["cols"].index("s")] == s)
        v = row[d["cols"].index(col)]
        return d["dict"][col][v] if (col in d["dict"] and v is not None) else v

    def test_payload_passes_its_own_contract(self):
        self.assertEqual(b.check_payload(self.out, size=self.stats["bytes"]), [])
        json.dumps(self.out, allow_nan=False)

    def test_rows_columns_and_order(self):
        self.assertEqual((self.out["n"], self.out["as_of"], self.out["cols"]), (6, "2026-11-02", b.COLS))
        order = [r[self.out["cols"].index("s")] for r in self.out["rows"]]
        self.assertEqual(order, ["SPY", "QQQ", "BIL", "TQQQ", "ZCSH", "NEWF"])     # by AUM

    def test_row_values(self):
        self.assertEqual((self.cell("SPY", "rb"), self.cell("SPY", "r1m"), self.cell("SPY", "t10")),
                         (0, 0.021, 0.1441))                          # top 2: 7.912% + 6.5%
        self.assertEqual((self.cell("SPY", "ac"), self.cell("SPY", "th")), ("Equity", "US large cap"))
        self.assertEqual((self.cell("QQQ", "rb"), self.cell("QQQ", "r1m"), self.cell("QQQ", "dq")), (1, 0.03, 1))
        self.assertEqual(self.cell("SPY", "dq"), 0)
        self.assertEqual(self.cell("TQQQ", "lev"), 3)
        self.assertEqual((self.cell("BIL", "ac"), self.cell("BIL", "seg")), ("Bonds", "T-bills & cash"))
        self.assertEqual(self.cell("ZCSH", "ac"), "Crypto")
        self.assertEqual((self.cell("NEWF", "new"), self.cell("NEWF", "clos")), (1, 0))

    def test_stats_summary_and_nothing_written(self):
        st = self.stats
        self.assertEqual((st["funds"], st["profiles"], st["metrics"], st["weekly"]), (6, 1, 1, 0))
        self.assertEqual((st["shard_funds"], st["holders"]), (2, 2))            # SPY profile + QQQ dq
        self.assertEqual(self.out["summary"]["six"][0]["v"], 6)
        self.assertEqual(set(self.out["bench"]), {"SPY", "QQQ", "BIL"})
        self.assertNotIn(None, self.out["bench"]["SPY"].values())
        self.assertFalse((self.root / "web").exists())


if __name__ == "__main__":
    unittest.main()
