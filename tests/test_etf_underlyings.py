"""Locks down: pipeline/etf_underlyings.py -- which stock a single-stock leveraged / inverse ETF
multiplies -- and pipeline/build_etf.add_relative + norm_index -- the decay it feeds (2026-11-03).

WHY. Decay = fund return - factor x underlying return. For a single-stock fund (NVDL, TSLL ...) the
underlying is the stock itself, and a wrong stock prints a confident, wrong decay. So the resolver
accepts a stock only when every clue it has agrees, and the build measures decay only when both
returns come from daily bars on the same start dates. No network: the scanner lookup is a fake.

Resolver cases (real fund names, 2026-11-03):
  "GraniteShares 2x Long NVDA Daily ETF"          ticker NVDA                      -> NASDAQ:NVDA
  "Direxion Daily TSLA Bull 2X ETF" + holding NASDAQ:TSLA + index "Tesla, Inc."
                                                  three clues agree                -> NASDAQ:TSLA
  "T-REX 2X Long SNDK Daily Target ETF"           "T-REX" is not AT&T (T)          -> NASDAQ:SNDK
  "Corgi BRKB 2x Daily ETF"                       BRKB -> BRK.B (share-class dot)  -> NYSE:BRK.B
  "Leverage Shares 2X Long ETN Daily ETF"         ETN = Eaton next to "Long"       -> NYSE:ETN
  "GraniteShares 2x Long SpaceX Daily ETF"        alias SpaceX = Space Exploration Technologies
                                                                                   -> NASDAQ:SPCX
  "Defiance Daily Target 2X Long DRAM ETF"        DRAM is an ETF                   -> CBOE:DRAM (fund)
  "Leverage Shares 100% TSLA AND 100% SPCX ..."   two stocks                       -> unresolved
  "GraniteShares 2x Long SK Hynix Daily ETF"      ticker SK (a fund) vs company SKHY -> unresolved
  "Direxion Daily SK Hynix Bull 2X ETF"           company only, and it is an ADR   -> unresolved
Decay, hand-computed:
  NVDL 2x: fund 1Y -21.50%, NVDA +0.03%  -> -0.2150 - 2 x 0.0003 = -0.2156
  TQQQ 3x: fund 1Y +2.65%, QQQ +8.78%     -> 0.0265 - 3 x 0.0878 = -0.2369
  a fund on TradingView's own figures (rb 1): underlying return shown, decay None (other dates)
  ROM "Technology Select Sector Index - USD" == XLK "S&P Technology Select Sector" -> und XLK
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import build_etf as b            # noqa: E402
import etf_underlyings as eu     # noqa: E402


def lrow(s, typ="stock", n="", primary=True):
    return {"s": s, "type": typ, "n": n, "primary": primary}


LOOKUP = {
    "NVDA": [lrow("NASDAQ:NVDA", n="NVIDIA Corporation")],
    "TSLA": [lrow("NASDAQ:TSLA", n="Tesla, Inc.")],
    "SNDK": [lrow("NASDAQ:SNDK", n="Sandisk Corporation")],
    "T": [lrow("NYSE:T", n="AT&T Inc")],
    "BRK.B": [lrow("NYSE:BRK.B", n="Berkshire Hathaway Inc. Class B", primary=False)],
    "ETN": [lrow("NYSE:ETN", n="Eaton Corp. Plc")],
    "SPCX": [lrow("NASDAQ:SPCX", n="Space Exploration Technologies Corp")],
    "SK": [lrow("CBOE:SK", typ="fund", n="Corgi SK hynix 2x Daily ETF")],
    "SKHY": [lrow("NASDAQ:SKHY", typ="dr", n="SK hynix Inc. Sponsored ADR", primary=False)],
    "DRAM": [lrow("CBOE:DRAM", typ="fund", n="Roundhill Memory ETF")],
    "ASML": [lrow("NASDAQ:ASML", typ="dr", n="ASML Holding NV Sponsored ADR", primary=False)],
}
NAME_MAP = {"nvidia": {"NASDAQ:NVDA"}, "tesla": {"NASDAQ:TSLA"}, "sandisk": {"NASDAQ:SNDK"},
            "space exploration technologies": {"NASDAQ:SPCX"},
            "sk hynix": {"NASDAQ:SKHY", "KRX:000660"}, "asml": {"NASDAQ:ASML", "EURONEXT:ASML"}}
CASH = {"symbol": None, "name": "U.S. Dollar", "weight": 100.0}


def fund(tv, name, brand=None, idx=None, top=()):
    return {"tv": tv, "name": name, "brand": brand, "idx": idx, "top": list(top)}


def resolve_one(f, etf_syms=frozenset()):
    u, unresolved, info = eu.resolve([f], LOOKUP, NAME_MAP, etf_syms)
    if f["tv"] in u:
        return u[f["tv"]]["s"], u[f["tv"]]["how"], info
    return None, unresolved[f["tv"]], info


class Helpers(unittest.TestCase):
    def test_norm_company(self):
        self.assertEqual(eu.norm_company("Micron Technology, Inc. - Benchmark Price Return"), "micron technology")
        self.assertEqual(eu.norm_company("Alphabet Inc. Class A"), "alphabet")
        self.assertEqual(eu.norm_company("SK hynix Inc. Sponsored ADR"), "sk hynix")
        self.assertEqual(eu.norm_company("SK hynix Inc - USD - Benchmark Price Return"), "sk hynix")
        self.assertEqual(eu.norm_company("SpaceX"), "space exploration technologies")
        self.assertIsNone(eu.norm_company(None))
        self.assertIsNone(eu.norm_company("AB Inc"))          # too short to be a company key

    def test_ticker_tokens_skip_brand_and_struct_words(self):
        self.assertEqual(eu.ticker_tokens("T-REX 2X Long SNDK Daily Target ETF"), (["SNDK"], []))
        self.assertEqual(eu.ticker_tokens("Direxion Daily TSLA Bull 2X ETF")[0], ["TSLA"])
        self.assertEqual(eu.ticker_tokens("Corgi ASML 2x Daily ETF", "Corgi")[0], ["ASML"])
        self.assertEqual(eu.ticker_tokens("Leverage Shares 2X Long ETN Daily ETF")[0], ["ETN"])
        self.assertEqual(eu.ticker_tokens("GraniteShares 2x Long SpaceX Daily ETF"), ([], []))

    def test_ticker_variants_add_share_class_dot(self):
        self.assertIn("BRK.B", eu.ticker_variants("BRKB"))
        self.assertEqual(eu.ticker_variants("MU"), ["MU"])

    def test_holding_symbols_drop_cash_and_collateral_etfs(self):
        top = [CASH, {"symbol": "AMEX:IQMM", "name": "ProShares GENIUS Money"},
               {"symbol": "AMEX:BIL", "name": "SPDR Bloomberg 1-3 Month T-Bill ETF"},
               {"symbol": "NASDAQ:TSLA", "name": "Tesla, Inc."}, {"symbol": "NASDAQ:TSLA", "name": "Tesla"}]
        self.assertEqual(eu.holding_symbols(top, frozenset({"AMEX:BIL"})), ["NASDAQ:TSLA"])

    def test_pick_listing_prefers_exchange_primary_stock(self):
        rows = [lrow("OTC:XYZ"), lrow("NYSE:XYZ", primary=False), lrow("NASDAQ:XYZ")]
        self.assertEqual(eu.pick_listing(rows)["s"], "NASDAQ:XYZ")
        self.assertIsNone(eu.pick_listing([lrow("NYSE:XYZ", typ="index")]))

    def test_decide(self):
        info = {"NASDAQ:A": {"type": "stock"}, "NASDAQ:B": {"type": "stock"}, "NASDAQ:C": {"type": "dr", "n": "C ADR"}}
        self.assertEqual(eu.decide({"ticker": set(), "holding": set(), "company": set()}, info)[0], None)
        self.assertTrue(eu.decide({"ticker": {"NASDAQ:A", "NASDAQ:B"}}, info)[1].startswith("names two or more"))
        self.assertTrue(eu.decide({"ticker": {"NASDAQ:A"}, "holding": {"NASDAQ:B"}}, info)[1].startswith("clues disagree"))
        self.assertTrue(eu.decide({"company": {"NASDAQ:A", "NASDAQ:B"}}, info)[1].startswith("ambiguous"))
        self.assertTrue(eu.decide({"company": {"NASDAQ:C"}}, info)[1].startswith("foreign company"))
        self.assertEqual(eu.decide({"ticker": {"NASDAQ:C"}}, info), ("NASDAQ:C", "ticker"))   # named ADR is fine
        self.assertEqual(eu.decide({"ticker": {"NASDAQ:A"}, "holding": {"NASDAQ:A"}, "company": set()}, info),
                         ("NASDAQ:A", "ticker+holding"))


class Resolve(unittest.TestCase):
    def test_ticker_only(self):
        s, how, _ = resolve_one(fund("NASDAQ:NVDL", "GraniteShares 2x Long NVDA Daily ETF", "GraniteShares", top=[CASH]))
        self.assertEqual((s, how), ("NASDAQ:NVDA", "ticker"))

    def test_three_clues_agree(self):
        f = fund("NASDAQ:TSLL", "Direxion Daily TSLA Bull 2X ETF", "Direxion", idx="Tesla, Inc.",
                 top=[CASH, {"symbol": "NASDAQ:TSLA", "name": "Tesla, Inc."}])
        self.assertEqual(resolve_one(f)[:2], ("NASDAQ:TSLA", "ticker+holding+company"))

    def test_trex_is_not_att(self):
        f = fund("CBOE:SNDU", "T-REX 2X Long SNDK Daily Target ETF", None, idx="Sandisk Corp. - USD - Benchmark Price Return")
        self.assertEqual(resolve_one(f)[:2], ("NASDAQ:SNDK", "ticker+company"))

    def test_share_class_and_word_like_tickers(self):
        self.assertEqual(resolve_one(fund("CBOE:BRKL", "Corgi BRKB 2x Daily ETF", "Corgi"))[0], "NYSE:BRK.B")
        self.assertEqual(resolve_one(fund("CBOE:ETNG", "Leverage Shares 2X Long ETN Daily ETF", "Leverage Shares"))[0], "NYSE:ETN")

    def test_alias_company(self):
        s, how, info = resolve_one(fund("CBOE:SPAL", "GraniteShares 2x Long SpaceX Daily ETF", "GraniteShares", top=[CASH]))
        self.assertEqual((s, how), ("NASDAQ:SPCX", "company"))
        self.assertEqual(info[s]["type"], "stock")

    def test_named_adr_beats_foreign_listing(self):
        s, how, _ = resolve_one(fund("CBOE:ASMZ", "Corgi ASML 2x Daily ETF", "Corgi"))
        self.assertEqual((s, how), ("NASDAQ:ASML", "ticker+company"))

    def test_etf_underlying(self):
        s, how, info = resolve_one(fund("CBOE:DRAL", "Defiance Daily Target 2X Long DRAM ETF", "Defiance"),
                                   etf_syms=frozenset({"CBOE:DRAM"}))
        self.assertEqual((s, info[s]["type"]), ("CBOE:DRAM", "fund"))

    def test_unresolved(self):
        self.assertTrue(resolve_one(fund("NASDAQ:ELOL", "Leverage Shares 100% TSLA AND 100% SPCX Daily ETF"))[1]
                        .startswith("names two or more stocks"))
        self.assertTrue(resolve_one(fund("NASDAQ:SKUU", "GraniteShares 2x Long SK Hynix Daily ETF", "GraniteShares"))[1]
                        .startswith("clues disagree"))
        self.assertTrue(resolve_one(fund("AMEX:SKHL", "Direxion Daily SK Hynix Bull 2X ETF", "Direxion"))[1]
                        .startswith("foreign company"))
        self.assertTrue(resolve_one(fund("CBOE:RAML", "Leverage Shares 2X Long Memory Daily ETF", "Leverage Shares"))[1]
                        .startswith("no clue"))


def rec(s, tv, lev=1, single=0, idx=None, aum=1e9, rb=0, r1m=None, r3m=None, r1y=None):
    r = {k: None for k in b.COLS}
    r.update(s=s, tv=tv, lev=lev, single=single, idx=idx, aum=aum, rb=rb, r1m=r1m, r3m=r3m, r1y=r1y)
    return r


class Decay(unittest.TestCase):
    def rows(self, *recs):
        return {r["s"]: r for r in recs}

    def test_index_fund_uses_largest_plain_fund(self):
        R = self.rows(rec("QQQ", "NASDAQ:QQQ", idx="Nasdaq-100 Index®", aum=4e11, r1y=0.0878, r1m=-0.0914, r3m=-0.009),
                      rec("QQQM", "NASDAQ:QQQM", idx="NASDAQ-100 Index", aum=6e10, r1y=0.0880),
                      rec("TQQQ", "NASDAQ:TQQQ", lev=3, idx="NASDAQ-100 Index", r1y=0.0265, r1m=-0.266, r3m=-0.05))
        b.add_relative(R, None)
        t = R["TQQQ"]
        self.assertEqual((t["und"], t["uk"], t["ur1y"]), ("QQQ", "f", 0.0878))
        self.assertAlmostEqual(t["dec1y"], 0.0265 - 3 * 0.0878, places=12)     # -0.2369
        self.assertAlmostEqual(t["dec1m"], -0.266 - 3 * -0.0914, places=12)
        self.assertIsNone(R["QQQ"]["und"])                                     # plain funds get no underlying

    def test_single_stock_uses_the_stock(self):
        R = self.rows(rec("NVDL", "NASDAQ:NVDL", lev=2, single=1, r1y=-0.215, r1m=-0.2665, r3m=-0.04))
        unds = {"NASDAQ:NVDL": {"s": "NASDAQ:NVDA", "n": "NVIDIA Corporation"}}
        ret = {"NASDAQ:NVDA": {"r1m": -0.1363, "r3m": 0.0077, "r1y": 0.0003}}
        b.add_relative(R, None, unds, ret)
        n = R["NVDL"]
        self.assertEqual((n["und"], n["uk"], n["un"], n["utv"]), ("NVDA", "s", "NVIDIA Corporation", "NASDAQ:NVDA"))
        self.assertAlmostEqual(n["dec1y"], -0.215 - 2 * 0.0003, places=12)    # -0.2156
        self.assertAlmostEqual(n["dec1m"], -0.2665 - 2 * -0.1363, places=12)  # +0.0061

    def test_inverse_single_stock(self):
        R = self.rows(rec("MSTZ", "NASDAQ:MSTZ", lev=-2, single=1, r1y=-0.5097))
        b.add_relative(R, None, {"NASDAQ:MSTZ": {"s": "NASDAQ:MSTR", "n": "Strategy Inc"}},
                       {"NASDAQ:MSTR": {"r1y": -0.5148}})
        self.assertAlmostEqual(R["MSTZ"]["dec1y"], -0.5097 - (-2) * -0.5148, places=12)   # -1.5393

    def test_no_decay_on_tradingview_figures(self):
        R = self.rows(rec("NEWL", "NASDAQ:NEWL", lev=2, single=1, rb=1, r1m=0.10))
        b.add_relative(R, None, {"NASDAQ:NEWL": {"s": "NASDAQ:NVDA", "n": "NVIDIA"}}, {"NASDAQ:NVDA": {"r1m": 0.04}})
        self.assertEqual((R["NEWL"]["und"], R["NEWL"]["ur1m"]), ("NVDA", 0.04))
        self.assertIsNone(R["NEWL"]["dec1m"])

    def test_stock_younger_than_window(self):
        R = self.rows(rec("SPAL", "CBOE:SPAL", lev=2, single=1, r1m=-0.2927, r1y=None))
        b.add_relative(R, None, {"CBOE:SPAL": {"s": "NASDAQ:SPCX", "n": "SpaceX"}},
                       {"NASDAQ:SPCX": {"r1m": -0.1421, "r1y": None}})
        s = R["SPAL"]
        self.assertAlmostEqual(s["dec1m"], -0.2927 - 2 * -0.1421, places=12)
        self.assertIsNone(s["ur1y"])
        self.assertIsNone(s["dec1y"])

    def test_named_etf_underlying_uses_the_fund_row(self):
        R = self.rows(rec("DRAM", "CBOE:DRAM", r1m=-0.2502),
                      rec("DRAL", "CBOE:DRAL", lev=2, single=1, r1m=-0.4683))
        b.add_relative(R, None, {"CBOE:DRAL": {"s": "CBOE:DRAM", "n": "Roundhill Memory ETF"}}, {})
        d = R["DRAL"]
        self.assertEqual((d["und"], d["uk"], d["ur1m"]), ("DRAM", "f", -0.2502))
        self.assertAlmostEqual(d["dec1m"], -0.4683 - 2 * -0.2502, places=12)

    def test_fund_underlying_on_tradingview_figures_gives_no_decay(self):
        R = self.rows(rec("XYZ", "AMEX:XYZ", idx="Some Index", rb=1, r1y=0.10),
                      rec("XYZU", "AMEX:XYZU", lev=2, idx="Some Index", r1y=0.15))
        b.add_relative(R, None)
        self.assertEqual(R["XYZU"]["und"], "XYZ")
        self.assertIsNone(R["XYZU"]["ur1y"])
        self.assertIsNone(R["XYZU"]["dec1y"])

    def test_resolver_entry_ignored_for_non_single_funds(self):
        R = self.rows(rec("BITX", "CBOE:BITX", lev=2, single=0, r1m=0.1))
        b.add_relative(R, None, {"CBOE:BITX": {"s": "NASDAQ:NVDA", "n": "x"}}, {"NASDAQ:NVDA": {"r1m": 0.0}})
        self.assertIsNone(R["BITX"]["und"])

    def test_select_sector_spellings_match(self):
        self.assertEqual(b.norm_index("Technology Select Sector Index - USD"), b.norm_index("S&P Technology Select Sector"))
        self.assertEqual(b.norm_index("Industrials Select Sector Index"), b.norm_index("S&P Industrial Select Sector"))
        self.assertEqual(b.norm_index("Real Estate Select Sector Index"), b.norm_index("S&P Real Estate Select Sector"))
        self.assertEqual(b.norm_index("S&P 500"), "s&p 500")                    # only the Select family loses "S&P"
        self.assertIsNone(b.norm_index("No Underlying Index"))


if __name__ == "__main__":
    unittest.main()
