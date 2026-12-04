"""engine_options_tv_us — the TradingView fallback for the US options feeds.

No network: every HTTP / scanner call is a stub, and the chain fixtures are real
TradingView responses recorded 2026-10-13 (tests/fixtures/tv_us_options/).

    python3 -m pytest -q tests/test_engine_options_tv_us.py
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import engine_options_india as IN          # noqa: E402
import engine_options_tv_us as T           # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "tv_us_options"
AS_OF = dt.date(2026, 10, 12)              # the price panel's session
QUOTE = dt.date(2026, 10, 13)              # the session the quotes were struck in

# the 36 columns of a live options.json row (web/data/options.json, 2026-09-15)
LIVE_COLS = {
    "symbol", "name", "sector", "close", "avg_vol20", "avg_val20", "days_to_earnings",
    "rv20", "rv60", "rv_pctile", "emp_move", "emp_move_mean", "iv30", "iv_src", "vrp",
    "term_slope", "skew", "skew_25d", "call_wing", "iv30_hist", "iv_rank", "iv_pctile",
    "iv_chg_5d", "iv_hi_1y", "iv_lo_1y", "iv_n_obs", "exp_move", "straddle_edge",
    "atm_spread_pct", "oi_total", "opt_vol", "pc_ratio", "near_dte", "far_dte",
    "earnings_inside", "strategy"}


def load_chain():
    """The recorded scan2 payload as the frame pull_chains returns."""
    raw = json.loads((FIX / "scan2_aapl_adtn.json").read_text())
    df = pd.DataFrame([dict(zip(raw["fields"], r["f"]), contract=r["s"])
                       for r in raw["symbols"]])
    df["symbol"] = df["root"]
    for c in ("strike", "expiration", "bid", "ask", "iv", "bid_iv", "ask_iv",
              "delta", "theoPrice"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["expiration"] = df["expiration"].astype(int)
    return df, raw["spots"]


def phase1(sym, close=100.0, **kw):
    """A phase-1 row with the keys engine_options.phase1_row emits."""
    row = {"symbol": sym, "name": sym + " Inc", "sector": "Tech", "close": close,
           "avg_vol20": 1e6, "avg_val20": 1e8, "days_to_earnings": None,
           "rv20": 20.0, "rv60": 22.0, "rv_pctile": 40.0, "emp_move": 4.0,
           "emp_move_mean": 5.0, "iv30": None, "iv_src": None, "vrp": None,
           "term_slope": None, "skew": None, "skew_25d": None, "call_wing": None,
           "iv30_hist": None, "iv_rank": None, "iv_pctile": None, "iv_chg_5d": None,
           "iv_hi_1y": None, "iv_lo_1y": None, "iv_n_obs": None, "exp_move": None,
           "straddle_edge": None, "atm_spread_pct": None, "oi_total": None,
           "opt_vol": None, "pc_ratio": None, "near_dte": None, "far_dte": None,
           "earnings_inside": None, "_trend_up": False}
    row.update(kw)
    return row


def closes(n=400, start=100.0):
    rng = np.random.default_rng(7)
    return pd.Series(start * np.exp(np.cumsum(rng.normal(0, 0.015, n))),
                     index=pd.bdate_range("2025-01-01", periods=n))


UNIVERSE = pd.DataFrame(
    {"name": ["Apple", "Adtran"], "sector": ["IT", "IT"],
     "earnings_date": ["2026-11-02", "bad-date"]},
    index=pd.Index(["AAPL", "ADTN"], name="symbol"))


class Meta(unittest.TestCase):
    HTML = (FIX / "optionsinfo_nvda.html").read_text()

    def test_parse_meta_reads_recorded_page(self):
        e = T.parse_meta(self.HTML, "NASDAQ:NVDA", AS_OF)
        self.assertTrue(e["opt"])
        self.assertEqual((e["tv"], e["root"], e["exercise"]),
                         ("NASDAQ:NVDA", "NVDA", "american"))
        self.assertEqual(e["exps"], sorted(e["exps"]))
        self.assertTrue(all(0 <= IN._dte(x, AS_OF) <= T.META_MAX_DTE for x in e["exps"]))
        self.assertIn(20261106, e["exps"])

    def test_parse_meta_none_without_options_info(self):
        self.assertIsNone(T.parse_meta("<html>nothing</html>", "NASDAQ:NVDA", AS_OF))

    def test_404_on_every_venue_is_no_options(self):
        calls = []
        get = lambda url: (calls.append(url), (404, None))[1]
        e = T.fetch_meta_us("ZZZ", ["NASDAQ:ZZZ", "NYSE:ZZZ"], AS_OF, get=get,
                            backoff=(0, 0))
        self.assertIs(e["opt"], False)
        self.assertEqual(len(calls), 2)
        self.assertIn("/symbols/NYSE-ZZZ/options-chain/", calls[1])

    def test_throttle_is_retried_then_succeeds(self):
        answers = [(429, None), (0, None), (200, self.HTML)]
        pacer = T.Pacer(sleep=lambda s: None)
        e = T.fetch_meta_us("NVDA", ["NASDAQ:NVDA"], AS_OF,
                            get=lambda url: answers.pop(0), pacer=pacer, backoff=(0, 0, 0))
        self.assertTrue(e["opt"])
        self.assertEqual(pacer.throttled, 2)
        self.assertFalse(pacer.tripped)

    def test_persistent_throttle_is_unknown_not_no_options(self):
        e = T.fetch_meta_us("NVDA", ["NASDAQ:NVDA"], AS_OF, get=lambda url: (429, None),
                            pacer=T.Pacer(sleep=lambda s: None), backoff=(0, 0))
        self.assertIsNone(e["opt"])
        self.assertIn("429", e["why"])

    def test_200_without_options_info_is_treated_as_throttle(self):
        e = T.fetch_meta_us("NVDA", ["NASDAQ:NVDA"], AS_OF,
                            get=lambda url: (200, "<html>please wait</html>"),
                            pacer=T.Pacer(sleep=lambda s: None), backoff=(0,))
        self.assertIsNone(e["opt"])

    def test_breaker_stops_asking(self):
        pacer, calls = T.Pacer(sleep=lambda s: None), []
        for _ in range(T.META_BREAKER):
            pacer.backoff(0)
        self.assertTrue(pacer.tripped)
        e = T.fetch_meta_us("NVDA", ["NASDAQ:NVDA"], AS_OF,
                            get=lambda url: calls.append(url) or (200, self.HTML),
                            pacer=pacer, backoff=(0,))
        self.assertIsNone(e["opt"])
        self.assertEqual(calls, [])

    def test_refresh_keeps_last_good_entry_when_throttled(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "meta.json"
            meta = {"symbols": {"NVDA": {"opt": True, "tv": "NASDAQ:NVDA", "root": "NVDA",
                                         "exps": [20261106], "checked": "2026-09-01"}}}
            stats = T.refresh_meta(["NVDA", "ZZZ"], {"NVDA": "NASDAQ:NVDA",
                                                     "ZZZ": "NYSE:ZZZ"}, AS_OF, meta,
                                   get=lambda url: (404, None) if "ZZZ" in url else (429, None),
                                   path=path, backoff=(0,))
            self.assertEqual(stats["asked"], 2)
            self.assertTrue(meta["symbols"]["NVDA"]["opt"])            # kept
            self.assertEqual(meta["symbols"]["NVDA"]["checked"], "2026-09-01")
            self.assertIs(meta["symbols"]["ZZZ"]["opt"], False)
            self.assertEqual(json.loads(path.read_text())["symbols"]["ZZZ"]["checked"],
                             AS_OF.isoformat())

    def test_meta_stale_rules(self):
        ok = {"opt": True, "exps": [20261106], "checked": "2026-10-10"}
        self.assertFalse(T.meta_stale(ok, AS_OF))
        self.assertTrue(T.meta_stale(dict(ok, checked="2026-10-01"), AS_OF))   # > 6 days
        self.assertTrue(T.meta_stale(dict(ok, exps=[20261016]), AS_OF))       # no >=21d leg
        self.assertTrue(T.meta_stale({"opt": None, "checked": "2026-10-12"}, AS_OF))
        self.assertFalse(T.meta_stale({"opt": False, "checked": "2026-09-20"}, AS_OF))
        self.assertTrue(T.meta_stale({"opt": False, "checked": "2026-08-20"}, AS_OF))
        self.assertTrue(T.meta_stale(None, AS_OF))

    def test_tv_candidates_prefers_platform_map(self):
        self.assertEqual(T.tv_candidates("BRK-B", {"BRK-B": "NYSE:BRK.B"}), ["NYSE:BRK.B"])
        self.assertEqual(T.tv_candidates("BRK-B", {})[0].split(":")[1], "BRK.B")


class Plan(unittest.TestCase):
    def test_us_legs_and_30d_bracket(self):
        exps = [20261014, 20261016, 20261023, 20261030, 20261106, 20261113, 20261120,
                20261218, 20270115, 20270319, 20271217]
        p = T.plan_expiries(exps, AS_OF)
        self.assertEqual((p["near"], p["near_dte"]), (20261106, 25))    # first >= 21d
        self.assertEqual((p["far"], p["far_dte"]), (20261218, 67))      # first >= 55d
        self.assertEqual(p["cm"], [20261106, 20261113])                 # 25d and 32d
        self.assertEqual(p["pull"], [20261106, 20261218, 20261113])
        b = T.plan_expiries(exps, AS_OF, buckets=True)
        self.assertEqual(b["pull"][-2:], [20270319, 20271217])          # >=120d, >=300d

    def test_monthly_only_never_brackets_with_expiry_week(self):
        p = T.plan_expiries([20261016, 20261120, 20270115], AS_OF)
        self.assertEqual(p["near"], 20261120)
        self.assertEqual(p["cm"], [20261120])       # the 4-day leg is not a 30d bracket
        self.assertEqual(p["far"], 20270115)

    def test_all_expired(self):
        self.assertIsNone(T.plan_expiries([20260918], AS_OF))

    def test_single_expiry_has_no_far_leg(self):
        p = T.plan_expiries([20270115], AS_OF)
        self.assertEqual(p["near"], 20270115)
        self.assertIsNone(p["far"])


class Pull(unittest.TestCase):
    PLAN = {"AAPL": {"tv": "NASDAQ:AAPL", "root": "AAPL", "pull": [20261106, 20261218]},
            "ADTN": {"tv": "NASDAQ:ADTN", "root": "ADTN", "pull": [20261120]}}

    def test_empty_answer_is_retried_and_rows_are_mapped_to_symbols(self):
        chain, _ = load_chain()
        seen, naps = [], []

        def scan(und, pairs):
            seen.append((list(und), list(pairs)))
            if len(seen) == 1:
                return pd.DataFrame()                    # first POST: throttled / empty
            roots = {r for r, _e in pairs}
            return chain[chain["root"].isin(roots)].drop(columns=["symbol"])

        out = T.pull_chains(self.PLAN, scan=scan, chunk=8, pause=0, sleep=naps.append)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0][0], ["NASDAQ:AAPL", "NASDAQ:ADTN"])
        self.assertIn(("AAPL", 20261218), seen[0][1])
        self.assertEqual(set(out["symbol"]), {"AAPL", "ADTN"})
        self.assertTrue(naps and naps[0] == T.SCAN_RETRY_PAUSE)

    def test_name_missing_from_a_chunk_is_reasked_alone(self):
        chain, _ = load_chain()
        seen = []

        def scan(und, pairs):
            seen.append(list(und))
            roots = {r for r, _e in pairs}
            if len(roots) > 1:
                roots.discard("ADTN")                    # chunk answer drops one name
            return chain[chain["root"].isin(roots)].drop(columns=["symbol"])

        out = T.pull_chains(self.PLAN, scan=scan, pause=0, sleep=lambda s: None)
        self.assertEqual(seen[-1], ["NASDAQ:ADTN"])
        self.assertEqual(set(out["symbol"]), {"AAPL", "ADTN"})

    def test_no_rows_at_all(self):
        out = T.pull_chains(self.PLAN, scan=lambda u, p: pd.DataFrame(), pause=0,
                            sleep=lambda s: None)
        self.assertTrue(out.empty)

    def test_band_filter_drops_far_strikes_and_adds_spot(self):
        chain, spots = load_chain()
        out = T.band_filter(chain, spots, band=(0.9, 1.1))
        a = out[out["symbol"] == "AAPL"]
        self.assertTrue(a["strike"].between(0.9 * spots["AAPL"], 1.1 * spots["AAPL"]).all())
        self.assertEqual(float(a["spot"].iloc[0]), spots["AAPL"])
        self.assertLess(len(out), len(chain))

    def test_fetch_spots_survives_scanner_failure(self):
        def boom(tickers, columns):
            raise OSError("dns")
        self.assertEqual(T.fetch_spots({"AAPL": "NASDAQ:AAPL"}, scan=boom), {})
        ok = lambda tickers, columns: {"NASDAQ:AAPL": {"close": 346.4}, "X:Y": {"close": None}}
        self.assertEqual(T.fetch_spots({"AAPL": "NASDAQ:AAPL", "Y": "X:Y"}, scan=ok),
                         {"AAPL": 346.4})


class ChainMath(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chain, cls.spots = load_chain()
        cls.aapl = cls.chain[cls.chain["symbol"] == "AAPL"]
        cls.spot = cls.spots["AAPL"]
        cls.sum = T.chain_summary("AAPL", cls.spot, cls.aapl, AS_OF, QUOTE)

    def test_forward_is_parity_consistent(self):
        near = self.aapl[self.aapl["expiration"] == 20261106]
        fwd = T.implied_forward(near, self.spot)
        self.assertLess(abs(fwd / self.spot - 1), 0.01)
        calls, puts, info = T.yf_frames(near, self.spot, 24 / 365)
        self.assertEqual(info["basis"], "parity")
        m = calls.merge(puts, on="strike", suffixes=("_c", "_p")).dropna(
            subset=["impliedVolatility_c", "impliedVolatility_p"])
        m = m[(m["strike"] / self.spot - 1).abs() <= 0.05]
        self.assertGreaterEqual(len(m), 5)
        # the whole point: a call and a put at one strike carry one vol
        gap = (m["impliedVolatility_c"] - m["impliedVolatility_p"]).abs().max()
        self.assertLess(gap, 0.01)

    def test_vol_market_gate(self):
        ok = {"bid": 8.1, "ask": 8.2, "iv": 0.31, "bid_iv": 0.30, "ask_iv": 0.32}
        self.assertTrue(T._vol_market(ok))
        self.assertAlmostEqual(T._gated_iv(ok), 0.31)
        # the MARS case: a bid is shown but TradingView cannot solve a vol for it
        self.assertFalse(T._vol_market(dict(ok, bid_iv=None)))
        self.assertFalse(T._vol_market(dict(ok, bid_iv=float("nan"))))
        self.assertIsNone(T._gated_iv(dict(ok, bid_iv=None)))
        # 5 -> 81 vol points wide: a placeholder market
        self.assertFalse(T._vol_market(dict(ok, iv=0.87, bid_iv=0.05, ask_iv=0.81)))
        # a 100-vol name may be 24 points wide (25% of its IV), a 30-vol name may not
        self.assertTrue(T._vol_market(dict(ok, iv=1.00, bid_iv=0.90, ask_iv=1.14)))
        self.assertFalse(T._vol_market(dict(ok, iv=0.30, bid_iv=0.20, ask_iv=0.44)))
        # vol market fine but no live bid: still nothing
        self.assertIsNone(T._gated_iv(dict(ok, bid=0.0)))

    def test_tradingview_ivs_alone_disagree_across_sides(self):
        """The recorded reason for the parity solve: TV's own per-side IVs are
        ~2 vol points apart at the money."""
        near = self.aapl[(self.aapl["expiration"] == 20261106)
                         & (self.aapl["strike"] == 345.0)]
        iv = {r["option-type"]: (r["bid_iv"] + r["ask_iv"]) / 2
              for r in near.to_dict("records")}
        self.assertGreater(iv["call"] - iv["put"], 0.015)

    def test_frames_never_claim_open_interest(self):
        calls, puts, _ = T.yf_frames(self.aapl[self.aapl["expiration"] == 20261106],
                                     self.spot, 24 / 365)
        for f in (calls, puts):
            self.assertEqual(list(f.columns), T._YF_COLS)
            for c in ("openInterest", "volume", "lastPrice"):
                self.assertTrue(f[c].isna().all(), c)

    def test_summary_matches_the_ibkr_summary_contract(self):
        s = self.sum
        self.assertFalse(s["no_chain"])
        self.assertEqual((s["near_exp"], s["near_dte"]), ("2026-11-06", 25))
        self.assertEqual((s["far_exp"], s["far_dte"]), ("2026-12-18", 67))
        self.assertEqual((s["source"], s["near_iv_src"], s["iv_basis"]),
                         ("tv", "tv", "parity"))
        for k in ("spot", "near_iv", "far_iv", "exp_move", "atm_spread_pct", "atm_strike",
                  "skew", "skew_25d", "call_wing", "book", "top_calls", "max_pain"):
            self.assertIn(k, s)
        self.assertTrue(20 < s["near_iv"] < 36, s["near_iv"])
        self.assertTrue(20 < s["far_iv"] < 36, s["far_iv"])
        self.assertTrue(20 < s["iv30_cm"] < 36, s["iv30_cm"])
        self.assertTrue(3 < s["exp_move"] < 9, s["exp_move"])
        self.assertGreater(s["skew_25d"], 0)          # puts bid over calls, as on any index name
        self.assertGreater(s["skew"], 0)
        self.assertLess(s["call_wing"], 0)

    def test_positioning_is_null_never_estimated(self):
        s = self.sum
        self.assertIsNone(s["oi_total"])
        self.assertIsNone(s["opt_vol"])
        self.assertIsNone(s["pc_ratio"])
        self.assertIsNone(s["max_pain"])
        self.assertEqual(s["top_calls"], [])
        for side in ("calls", "puts"):
            for row in s["book"]["near"][side]:
                self.assertIsNone(row["oi"])
                self.assertIsNone(row["vol"])

    def test_book_is_the_shape_picks_and_model_lab_read(self):
        near = self.sum["book"]["near"]
        self.assertEqual((near["exp"], near["dte"]), ("2026-11-06", 25))
        ks = [r["k"] for r in near["calls"]]
        self.assertEqual(ks, sorted(ks))
        atm = min(near["calls"], key=lambda r: abs(r["k"] - self.spot))
        self.assertTrue(atm["bid"] and atm["ask"] and atm["ask"] >= atm["bid"])
        self.assertTrue(20 < atm["iv"] < 36)
        self.assertIn("far", self.sum["book"])

    def test_no_forward_withholds_put_minus_call_columns(self):
        one_sided = self.aapl.copy()
        one_sided.loc[one_sided["option-type"] == "put", "bid"] = np.nan   # no put bids
        s = T.chain_summary("AAPL", self.spot, one_sided, AS_OF, QUOTE)
        self.assertEqual(s["iv_basis"], "tv")
        self.assertIsNone(s["skew"])
        self.assertIsNone(s["skew_25d"])
        self.assertIsNotNone(s["near_iv"])            # two-sided calls still give an ATM IV
        self.assertIsNotNone(s["call_wing"])
        self.assertIsNone(s["exp_move"])              # no two-sided straddle: no model mark
        self.assertIsNotNone(s["far_iv"])             # calls still quote two-sided
        one_sided["bid"] = np.nan                     # only offers left anywhere
        s = T.chain_summary("AAPL", self.spot, one_sided, AS_OF, QUOTE)
        for k in ("near_iv", "far_iv", "iv30_cm", "skew", "skew_25d", "call_wing", "exp_move"):
            self.assertIsNone(s[k], k)                # an offer alone is not an IV

    def test_straddle_needs_a_strike_at_the_money(self):
        far = self.aapl[(self.aapl["strike"] / self.spot - 1).abs() > 0.16]
        s = T.chain_summary("AAPL", self.spot, far, AS_OF, QUOTE)
        self.assertIsNone(s["exp_move"])              # nearest strike is 16%+ away
        self.assertIsNone(s["near_iv"])               # and nothing inside the ATM band
        self.assertIsNone(s["call_wing"])

    def test_thin_chain_still_summarises(self):
        adtn = self.chain[self.chain["symbol"] == "ADTN"]
        s = T.chain_summary("ADTN", self.spots["ADTN"], adtn, AS_OF, QUOTE)
        self.assertEqual((s["near_exp"], s["near_dte"]), ("2026-11-20", 39))
        self.assertGreater(s["atm_spread_pct"], 12)   # the illiquidity the tag keys on

    def test_no_live_expiry(self):
        s = T.chain_summary("AAPL", self.spot, self.aapl, dt.date(2027, 6, 1))
        self.assertTrue(s["no_chain"])

    def test_store_frame_is_the_chain_store_shape(self):
        f = T.store_frame("AAPL", self.spot, self.aapl, AS_OF, QUOTE)
        for c in ("strike", "impliedVolatility", "bid", "ask", "lastPrice", "openInterest",
                  "volume", "expiry", "dte", "right", "symbol", "as_of", "spot"):
            self.assertIn(c, f.columns)
        self.assertEqual(set(f["right"]), {"C", "P"})
        self.assertEqual(set(f["expiry"]), {"20261106", "20261113", "20261218"})
        self.assertTrue(f["openInterest"].isna().all())
        self.assertEqual(set(f["src"]), {"tv"})


class Rows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        chain, spots = load_chain()
        cls.summaries = {
            s: T.chain_summary(s, spots[s], chain[chain["symbol"] == s], AS_OF, QUOTE)
            for s in ("AAPL", "ADTN")}
        cls.summaries["NOCH"] = {"no_chain": True, "why": "no listed options"}
        cls.phase1 = {"AAPL": phase1("AAPL", 340.97, _trend_up=True),
                      "ADTN": phase1("ADTN", 7.03), "NOCH": phase1("NOCH", 50.0)}
        cls.closes = {s: closes() for s in cls.phase1}
        cls.carry = {"AAPL": {"oi_total": 615669, "pc_ratio": 0.44},
                     "NOCH": {"oi_total": 9999, "pc_ratio": 1.0}}

    def build(self, carry=True):
        return {r["symbol"]: r for r in T.assemble_rows(
            self.phase1, self.summaries, self.closes, UNIVERSE, AS_OF,
            iv_stats={"AAPL": {"iv30_hist": 26.8, "iv_rank": 64.0, "iv_pctile": 66.7}},
            oi_carry=self.carry if carry else None,
            oi_as_of="2026-09-15" if carry else None)}

    def test_schema_is_options_json_plus_the_oi_date(self):
        rows = self.build()
        for r in rows.values():
            self.assertEqual(set(r), LIVE_COLS | {"oi_as_of"})
        for r in self.build(carry=False).values():
            self.assertEqual(set(r), LIVE_COLS)

    def test_rows_say_where_they_came_from(self):
        rows = self.build()
        self.assertEqual(rows["AAPL"]["iv_src"], "tv")
        self.assertIsNone(rows["NOCH"]["iv_src"])
        self.assertIsNone(rows["NOCH"]["iv30"])

    def test_a_market_too_wide_to_hold_a_vol_gets_no_iv(self):
        """ADTN, recorded: ATM call 0.40 x 0.95. A chain came back, the spread is
        reported (and tags the name illiquid), but no IV is claimed off it."""
        r = self.build()["ADTN"]
        self.assertIsNone(r["iv30"])
        self.assertIsNone(r["iv_src"])
        self.assertIsNone(r["vrp"])
        self.assertGreater(r["atm_spread_pct"], 50)
        self.assertEqual(r["near_dte"], 39)

    def test_chain_fields_and_derived_columns(self):
        a = self.build()["AAPL"]
        s = self.summaries["AAPL"]
        self.assertEqual(a["iv30"], round(s["near_iv"], 2))
        self.assertEqual(a["term_slope"], round(s["far_iv"] - s["near_iv"], 2))
        self.assertEqual(a["vrp"], round(a["iv30"] - a["rv20"], 2))
        self.assertEqual((a["near_dte"], a["far_dte"]), (25, 67))
        self.assertEqual(a["straddle_edge"], round(a["emp_move_mean"] / a["exp_move"], 2))
        self.assertIs(a["earnings_inside"], True)          # 2026-11-02 <= 2026-11-06
        self.assertEqual(a["iv_rank"], 64.0)               # IBKR IV history passes through
        self.assertIs(self.build()["ADTN"]["earnings_inside"], False)   # unparseable date

    def test_oi_carried_with_its_own_date_and_volume_never(self):
        rows = self.build()
        a = rows["AAPL"]
        self.assertEqual((a["oi_total"], a["pc_ratio"], a["oi_as_of"]),
                         (615669, 0.44, "2026-09-15"))
        self.assertIsNone(a["opt_vol"])
        self.assertIsNone(rows["ADTN"]["oi_total"])        # not in the snapshot
        self.assertIsNone(rows["ADTN"]["oi_as_of"])
        self.assertIsNone(rows["NOCH"]["oi_total"])        # no chain today: nothing carried
        for r in self.build(carry=False).values():
            self.assertIsNone(r["oi_total"])
            self.assertIsNone(r["pc_ratio"])
            self.assertIsNone(r["opt_vol"])

    def test_strategy_tags_use_the_us_rules(self):
        rows = self.build()
        self.assertEqual(rows["ADTN"]["strategy"], "avoid_illiquid")     # 81% ATM spread
        self.assertIn(rows["AAPL"]["strategy"],
                      {"neutral", "sell_premium", "long_premium", "pre_earnings_iv"})
        self.assertNotIn("_trend_up", rows["AAPL"])

    def test_rows_serialise_without_nan(self):
        json.dumps(T.common._clean(list(self.build().values())), allow_nan=False)

    def test_iv_sanity_numbers(self):
        rows = list(self.build().values())
        last = {"AAPL": (QUOTE, 26.83), "ADTN": (dt.date(2026, 9, 15), 75.4)}
        s = T.iv_sanity(rows, self.summaries, last, min_date=AS_OF)
        self.assertEqual(s["n"], 1)                        # ADTN's bar is too old
        cm = self.summaries["AAPL"]["iv30_cm"]
        self.assertAlmostEqual(s["median_abs_diff_cm"], abs(round(cm - 26.83, 2)), places=2)
        self.assertEqual(s["worst5_cm"][0]["symbol"], "AAPL")
        self.assertEqual(T.iv_sanity(rows, self.summaries, {}, AS_OF), {"n": 0})

    def test_candidate_qa(self):
        rows = list(self.build().values())
        ok, _ = T.candidate_qa(rows, self.summaries, partial=True)
        self.assertTrue(ok)
        ok, checks = T.candidate_qa(rows, self.summaries, partial=False)   # 2 < floor
        self.assertFalse(ok)
        self.assertFalse(checks[0]["ok"])
        bad = [dict(rows[0], iv30=900.0)] + rows[1:]
        self.assertFalse(T.candidate_qa(bad, self.summaries, partial=True)[0])


class Carried(unittest.TestCase):
    def test_oi_snapshot_reader(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "oi_snapshot.json"
            p.write_text(json.dumps({"as_of": "2026-09-15", "symbols": {
                "A": {"oi_total": 20231, "opt_vol": 74, "pc_ratio": 0.95, "max_pain": 140},
                "B": {"oi_total": None}}}))
            as_of, carry = T.load_oi_carry(p)
            self.assertEqual(as_of, "2026-09-15")
            self.assertEqual(carry, {"A": {"oi_total": 20231, "pc_ratio": 0.95}})
            self.assertEqual(T.load_oi_carry(Path(d) / "missing.json"), (None, {}))

    def test_iv_rank_withheld_when_history_is_stale(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "iv.parquet"
            days = pd.bdate_range(end="2026-10-12", periods=120)
            old = pd.bdate_range(end="2026-09-15", periods=120)
            pd.concat([
                pd.DataFrame({"symbol": "FRESH", "date": days,
                              "iv": np.linspace(20, 30, 120), "hv": 20.0}),
                pd.DataFrame({"symbol": "STALE", "date": old,
                              "iv": np.linspace(20, 30, 120), "hv": 20.0}),
            ]).to_parquet(p, index=False)
            stats, last = T.load_iv_hist(AS_OF, path=p)
            self.assertIn("FRESH", stats)
            self.assertEqual(stats["FRESH"]["iv30_hist"], 30.0)
            self.assertNotIn("STALE", stats)               # a month-old rank is not a rank
            self.assertEqual(last["STALE"][0], dt.date(2026, 9, 15))
            self.assertEqual(T.load_iv_hist(AS_OF, path=Path(d) / "none.parquet"), ({}, {}))


class Clock(unittest.TestCase):
    def q(self, stamp):
        return T.quote_clock(pd.Timestamp(stamp, tz="America/New_York"))

    def test_in_session_is_intraday(self):
        c = self.q("2026-10-13 10:45")
        self.assertEqual((c["quote_session"], c["quote_state"], c["settled_session"]),
                         ("2026-10-13", "intraday", "2026-10-12"))

    def test_after_the_close_is_settled(self):
        c = self.q("2026-10-13 18:15")
        self.assertEqual((c["quote_session"], c["quote_state"]), ("2026-10-13", "settled"))

    def test_pre_open_and_weekend_read_the_last_session(self):
        self.assertEqual(self.q("2026-10-13 08:00")["quote_session"], "2026-10-12")
        c = self.q("2026-10-17 12:00")                     # Saturday
        self.assertEqual((c["quote_session"], c["quote_state"]), ("2026-10-16", "settled"))


class Merge(unittest.TestCase):
    NOW = pd.Timestamp("2026-10-13 18:30", tz="America/New_York")    # settled = 10-13

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.live, self.cand = d / "web" / "options.json", d / "cand.json"
        self.state, self.lock, self.bak = d / "run_state", d / "run_state" / "options.lock", d / "bak"
        self.live.parent.mkdir()
        self.state.mkdir()
        self.live_rows = [
            {"symbol": "AAPL", "iv30": 25.0, "iv_src": "chain", "close": 300.0},
            {"symbol": "GONE", "iv30": 40.0, "iv_src": "close", "close": 10.0},
            {"symbol": "MSFT", "iv30": 22.0, "iv_src": "chain", "close": 500.0},
            {"symbol": "RELIANCE.NS", "iv30": None, "rv20": 18.5, "close": 1400.0},
            {"symbol": "000660.KS", "iv30": None, "rv20": 44.0, "close": 250000.0}]
        self.write_live()
        self.write_cand()

    def tearDown(self):
        self.tmp.cleanup()

    def write_live(self, as_of="2026-09-15"):
        self.live.write_text(json.dumps(
            {"as_of": as_of, "method": "IBKR method", "rows": self.live_rows}))

    def write_cand(self, **over):
        rows = [{"symbol": "AAPL", "iv30": 28.0, "iv_src": "tv", "close": 340.97,
                 "oi_total": 615669, "oi_as_of": "2026-09-15", "opt_vol": None},
                {"symbol": "MSFT", "iv30": 21.0, "iv_src": "tv", "close": 520.0},
                {"symbol": "NEWCO", "iv30": 55.0, "iv_src": "tv", "close": 12.0},
                {"symbol": "THIN", "iv30": None, "iv_src": None, "close": 5.0}]
        cand = {"as_of": "2026-10-12", "method": "TV method.", "rows": rows,
                "source": "tradingview", "partial": False, "qa_ok": True,
                "quote_session": "2026-10-13", "quote_state": "settled",
                "quote_time_utc": "2026-10-13T22:20:00Z", "oi_as_of": "2026-09-15"}
        cand.update(over)
        self.cand.write_text(json.dumps(cand))

    def merge(self, **kw):
        args = dict(now=self.NOW, state_dir=self.state, lock_dir=self.lock,
                    backup_dir=self.bak, floor=2, min_pct=80)
        args.update(kw)
        return T.merge_live(self.cand, self.live, **args)

    def assert_refused(self, guard, **kw):
        before = self.live.read_bytes()
        res = self.merge(**kw)
        self.assertFalse(res["merged"], res)
        self.assertEqual(res["guard"], guard, res)
        self.assertEqual(self.live.read_bytes(), before)       # byte-for-byte untouched
        self.assertFalse(self.bak.exists())
        return res

    def test_merge_replaces_us_rows_and_keeps_non_us_untouched(self):
        original = self.live.read_bytes()
        res = self.merge()
        self.assertTrue(res["merged"], res)
        out = json.loads(self.live.read_text())
        by = {r["symbol"]: r for r in out["rows"]}
        self.assertEqual(out["as_of"], "2026-10-12")
        self.assertEqual((out["us_source"], out["us_as_of"], out["non_us_as_of"]),
                         ("tradingview", "2026-10-12", "2026-09-15"))
        self.assertEqual(out["quote_session"], "2026-10-13")
        self.assertTrue(out["method"].startswith("TV method."))
        self.assertIn("2026-09-15 IBKR file", out["method"])
        self.assertEqual(by["RELIANCE.NS"], self.live_rows[3])      # India: untouched
        self.assertEqual(by["000660.KS"], self.live_rows[4])
        self.assertEqual(by["AAPL"]["iv_src"], "tv")
        self.assertEqual(by["AAPL"]["oi_as_of"], "2026-09-15")
        self.assertIn("NEWCO", by)
        self.assertNotIn("GONE", by)                                # left the universe
        self.assertEqual(res["dropped_us"], ["GONE"])
        self.assertEqual([r["symbol"] for r in out["rows"]],
                         sorted(r["symbol"] for r in out["rows"]))
        self.assertEqual(Path(res["backup"]).read_bytes(), original)
        self.assertEqual([p.name for p in self.live.parent.iterdir()], ["options.json"])

    def test_g2_live_already_at_the_settled_session(self):
        self.write_live(as_of="2026-10-13")
        self.assert_refused("G2")

    def test_g2_uses_the_settled_session_not_the_calendar_day(self):
        self.write_live(as_of="2026-10-12")
        self.write_cand(as_of="2026-10-13")
        # 10:30 ET on 10-13: the settled session is still 10-12 -> live is current
        self.assert_refused("G2", now=pd.Timestamp("2026-10-13 10:30", tz="America/New_York"))

    def test_g3_candidate_not_newer_than_live(self):
        self.write_live(as_of="2026-10-12")
        self.assert_refused("G3")

    def test_g4_ibkr_already_refreshed_that_session(self):
        (self.state / "options_US_2026-10-13.done").write_text("chain + picks rebuilt")
        res = self.assert_refused("G4")
        self.assertIn("2026-10-13", res["why"])

    def test_g4_old_or_renamed_markers_do_not_block(self):
        (self.state / "options_US_2026-09-15.done.superseded-1140").write_text("x")
        (self.state / "options_US_2026-10-12.done").write_text("x")
        self.assertTrue(self.merge()["merged"])

    def test_g5_thin_candidate(self):
        res = self.assert_refused("G5", floor=250)
        self.assertEqual((res["tv_rows"], res["need"]), (3, 250))
        self.live_rows += [{"symbol": f"S{i}", "iv30": 30.0} for i in range(10)]
        self.write_live()
        self.assert_refused("G5", floor=2)             # 3 TV rows < 80% of 13 live IV rows

    def test_g1_partial_unverified_or_foreign_candidates(self):
        for over in ({"partial": True}, {"qa_ok": False}, {"source": "ibkr"}, {"rows": []}):
            self.write_cand(**over)
            self.assert_refused("G1")
        self.cand.write_text("{not json")
        self.assert_refused("G1")

    def test_g6_stale_candidate(self):
        self.write_cand(quote_time_utc="2026-10-10T20:00:00Z")
        self.assert_refused("G6")

    def test_g7_another_run_holds_the_lock(self):
        self.lock.mkdir()
        (self.lock / "pid").write_text(str(os.getpid()))    # alive, and not our parent
        self.assert_refused("G7")
        self.assertTrue(self.merge(ignore_lock=True)["merged"])

    def test_g7_parent_or_dead_lock_holder_is_fine(self):
        self.lock.mkdir()
        (self.lock / "pid").write_text(str(os.getppid()))   # wired inside run_options.sh
        self.assertTrue(self.merge()["merged"])

    def test_dead_lock_pid_is_ignored(self):
        self.lock.mkdir()
        (self.lock / "pid").write_text("999999")
        self.assertIsNone(T._lock_holder(self.lock))

    def test_dry_run_writes_nothing(self):
        before = self.live.read_bytes()
        res = self.merge(dry_run=True)
        self.assertTrue(res["dry_run"])
        self.assertFalse(res["merged"])
        self.assertEqual(self.live.read_bytes(), before)
        self.assertFalse(self.bak.exists())

    def test_second_merge_same_day_is_refused(self):
        self.assertTrue(self.merge()["merged"])
        once = self.live.read_bytes()
        self.bak = self.bak.with_name("bak2")
        res = self.assert_refused("G3")                    # same candidate: nothing newer
        self.assertEqual(self.live.read_bytes(), once)

    def test_later_tradingview_pull_refreshes_a_tradingview_board(self):
        self.assertTrue(self.merge()["merged"])
        self.write_cand(quote_time_utc="2026-10-13T22:25:00Z")     # same as_of, later pull
        self.assertTrue(self.merge()["merged"])
        self.assertEqual(json.loads(self.live.read_text())["quote_time_utc"],
                         "2026-10-13T22:25:00Z")

    def test_same_as_of_never_replaces_an_ibkr_board(self):
        self.write_live(as_of="2026-10-12")                        # IBKR file, no us_source
        self.write_cand(quote_time_utc="2026-10-13T22:25:00Z")
        self.assert_refused("G3")

    def test_columnar_or_missing_live_file_is_refused(self):
        self.live.write_text(json.dumps({"as_of": "2026-09-15", "cols": ["symbol"],
                                         "rows": [["AAPL"]]}))
        self.assert_refused("G1")
        self.live.unlink()
        res = self.merge()
        self.assertEqual(res["guard"], "G1")
        self.assertFalse(self.live.exists())               # never created from a fallback

    def test_promote_raw_copies_only_named_symbols(self):
        src, dst = Path(self.tmp.name) / "src", Path(self.tmp.name) / "dst"
        src.mkdir()
        for s in ("AAPL", "MSFT", "OTHER"):
            (src / f"{s}.json").write_text(json.dumps({"symbol": s, "source": "tv"}))
        dst.mkdir()
        (dst / "KEEP.json").write_text("{}")
        self.assertEqual(T.promote_raw(["AAPL", "MSFT", "MISSING"], src, dst), 2)
        self.assertEqual(sorted(p.name for p in dst.iterdir()),
                         ["AAPL.json", "KEEP.json", "MSFT.json"])
        self.assertEqual(json.loads((dst / "AAPL.json").read_text())["source"], "tv")


if __name__ == "__main__":
    unittest.main()
