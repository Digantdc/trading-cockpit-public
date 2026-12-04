"""tests/test_build_options_desk.py — the Options Desk feed (pipeline/build_options_desk.py, lane P 2026-10-23).

No network and no real feeds: a tiny synthetic chain (one name, a put-skewed smile with a term structure,
priced with options_structures.bs_greeks) and hand-built JSON boards in a temp dir. Locks down the expiries
block (ATM, straddle, 25-delta picks, vol points), the surface rule (OTM only, nearest quote within +-2.5%,
never interpolated, outliers and thin expiries dropped), the chain union, the verdict rules and the score,
and the written schema (the §4 contract keys of state/OPTIONS_DESK_STATE.md).

    python3 -m pytest -q tests/test_build_options_desk.py
"""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import build_options_desk as bod  # noqa: E402
from options_structures import bs_greeks  # noqa: E402

S0, R, DAY = 100.0, 4.0, "2026-10-22"

# The contract, typed out independently of the module so a rename on either side fails here.
INDEX_KEYS = {"as_of", "built_at", "chain_date", "r", "n_names", "tiers", "method", "names"}
ROW_KEYS = {"sym", "name", "sector", "tier", "spot", "iv30", "iv_src", "iv_rank", "iv_pctile", "iv_chg_5d", "rv20",
            "rv60", "vrp", "term_slope", "skew_25d", "call_wing", "exp_move", "near_dte", "near_expiry",
            "emp_move_mean", "straddle_edge", "days_to_earnings", "earnings_inside", "report_date", "earn_move_q50",
            "earn_implied", "gex_regime", "gex_1pct_musd", "gamma_flip", "gamma_flip_dist_pct", "gamma_peak_strike",
            "pc_ratio", "oi_total", "opt_vol", "atm_spread_pct", "liquidity", "n_exp", "n_quotes", "surface_ok",
            "vol_state", "term_state", "score", "reasons", "best"}
BEST_KEYS = {"open_alt", "fit", "structure", "direction", "bucket", "dte", "expiry", "credit", "net_cost", "max_loss", "max_profit",
             "p_emp", "p_model", "edge_pp", "ev_on_risk", "evidenced", "tradeable"}
NAME_KEYS = {"sym", "name", "sector", "tier", "as_of", "chain_date", "spot", "r", "head", "expiries", "chain",
             "surface", "iv_hist", "rv_cone", "px_hist", "earnings", "gamma", "oi_by_strike", "structures", "picks"}
EXP_KEYS = {"expiry", "dte", "atm_strike", "atm_iv", "straddle_px", "exp_move_pct", "put25_iv", "call25_iv",
            "skew_25d", "n_quotes", "c_oi", "p_oi", "c_vol", "p_vol"}
EARN_KEYS = {"days_to", "report_date", "exp_move_q50", "band_q25", "band_q75", "implied_event_move_pct",
             "crush_ratio_expected", "n_events"}
GAMMA_KEYS = {"gex_1pct_musd", "gex_regime", "gamma_flip", "gamma_flip_dist_pct", "gamma_peak_strike",
              "gamma_peak_dist_pct", "max_pain", "oi_bias", "pc_ratio", "oi_total", "opt_vol", "c_strike", "p_strike",
              "c_oi", "p_oi"}


def smile(k, dte):
    """IV as a fraction: put skew + a mildly inverted term structure."""
    x = math.log(k / S0)
    return 0.30 + 0.02 * math.sqrt(30 / dte) - 0.25 * x + 0.6 * x * x


def chain_df(sym="TST", dtes=(10, 40, 90), strikes=range(70, 135, 5), drop=(), override=None):
    rows = []
    for dte in dtes:
        exp = (pd.Timestamp(DAY) + pd.Timedelta(days=dte)).strftime("%Y-%m-%d")
        for k in strikes:
            for rt in ("C", "P"):
                if (dte, k) in drop:
                    continue
                iv = (override or {}).get((dte, k, rt), smile(k, dte))
                px = bs_greeks(rt, S0, float(k), smile(k, dte), dte / 365.0, R / 100)["price"]
                rows.append(dict(date=DAY, symbol=sym, expiry=exp, dte=dte, strike=float(k), right=rt, bid=np.nan,
                                 ask=np.nan, mid=np.nan, last=round(px, 2), iv=iv, oi=100.0 + k, volume=10.0,
                                 delta=np.nan, spot=S0, iv_src="chain"))
    return pd.DataFrame(rows)


def prepped(**kw):
    return bod.prep_symbol(bod.norm_chain(chain_df(**kw), "chain_history"), S0, R)


def expected_25(dte, right):
    """IV (vol points) of the OTM quote whose bs_greeks |delta| is nearest 0.25 inside 0.15-0.35."""
    best = None
    for k in range(70, 135, 5):
        if (right == "P" and k >= S0) or (right == "C" and k <= S0):
            continue
        d = abs(bs_greeks(right, S0, float(k), smile(k, dte), dte / 365.0, R / 100)["delta"])
        if 0.15 <= d <= 0.35 and (best is None or abs(d - 0.25) < best[0]):
            best = (abs(d - 0.25), k)
    return round(smile(best[1], dte) * 100, 1) if best else None


class ExpiriesBlock(unittest.TestCase):
    def setUp(self):
        g = prepped()
        self.exps = {e["dte"]: e for e in (bod.expiry_block(ge, S0) for _, ge in g.groupby("expiry"))}

    def test_keys_and_atm_straddle(self):
        e = self.exps[40]
        self.assertEqual(set(e), EXP_KEYS)
        self.assertEqual(e["atm_strike"], 100.0)
        self.assertAlmostEqual(e["atm_iv"], round(smile(100, 40) * 100, 1), places=6)   # vol points, not 0.3
        c = round(bs_greeks("C", S0, 100.0, smile(100, 40), 40 / 365, R / 100)["price"], 2)
        p = round(bs_greeks("P", S0, 100.0, smile(100, 40), 40 / 365, R / 100)["price"], 2)
        self.assertAlmostEqual(e["straddle_px"], round(c + p, 2), places=6)        # mid absent -> last
        self.assertAlmostEqual(e["exp_move_pct"], round((c + p) / S0 * 100, 1), places=6)

    def test_25_delta_picks_use_bs_deltas(self):
        for dte in (10, 40, 90):
            e = self.exps[dte]
            self.assertEqual(e["put25_iv"], expected_25(dte, "P"), dte)
            self.assertEqual(e["call25_iv"], expected_25(dte, "C"), dte)
            self.assertAlmostEqual(e["skew_25d"], round(e["put25_iv"] - e["call25_iv"], 1), places=6)
            self.assertGreater(e["skew_25d"], 0)                                     # put skew

    def test_counts(self):
        e = self.exps[40]
        self.assertEqual(e["n_quotes"], 26)
        self.assertEqual(e["c_oi"], sum(100 + k for k in range(70, 135, 5)))
        self.assertEqual((e["c_vol"], e["p_vol"]), (130, 130))

    def test_25_delta_null_when_nothing_in_band(self):
        g = prepped(strikes=(70, 100, 130))
        e = [bod.expiry_block(ge, S0) for _, ge in g.groupby("expiry")]
        self.assertTrue(all(x["put25_iv"] is None and x["call25_iv"] is None and x["skew_25d"] is None
                            for x in e))


class ChainAndUnion(unittest.TestCase):
    def test_chain_rows_vol_points_and_computed_delta(self):
        blk = {b["dte"]: b for b in bod.chain_block(prepped())}
        row = next(r for r in blk[40]["rows"] if r[0] == 100.0 and r[1] == "C")
        self.assertEqual(len(row), 10)
        self.assertEqual(row[6], round(smile(100, 40) * 100, 1))
        self.assertEqual(row[9], round(bs_greeks("C", S0, 100.0, smile(100, 40), 40 / 365, R / 100)["delta"], 2))
        self.assertIsNone(row[2])                                                    # no bid in the banked chain
        self.assertIsNone(row[4])

    def test_union_prefers_finite_iv_and_mid_then_chain_history(self):
        base = bod.norm_chain(chain_df(dtes=(40,), strikes=(95, 100)), "chain_history")
        extra = bod.norm_chain(chain_df(dtes=(40,), strikes=(95, 100, 105)), "surface_chains")
        base.loc[(base.strike == 95) & (base.right == "C"), "iv"] = np.nan          # extra must win here
        extra.loc[(extra.strike == 95) & (extra.right == "C"), ["iv", "mid"]] = [0.35, 2.0]
        extra.loc[(extra.strike == 100) & (extra.right == "C"), "iv"] = 0.99        # tie -> chain_history row
        u = bod.union_chains(base, extra)
        self.assertEqual(len(u), 6)
        pick = lambda k, rt: u[(u.strike == k) & (u.right == rt)].iloc[0]           # noqa: E731
        self.assertEqual(pick(95, "C")["src"], "surface_chains")
        self.assertAlmostEqual(pick(95, "C")["iv"], 0.35)
        self.assertEqual(pick(100, "C")["src"], "chain_history")
        self.assertEqual(pick(105, "P")["src"], "surface_chains")                    # only in extra -> added


class Surface(unittest.TestCase):
    def test_nodes_otm_nearest_never_interpolated(self):
        g = prepped(dtes=(2, 10, 40, 90), drop=((40, 85),))
        surf = bod.surface_block(bod.clean_otm(g, S0), S0)
        self.assertEqual(surf["m"], [0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.15, 1.2, 1.25, 1.3])
        self.assertEqual(surf["dte"], [10, 40, 90])                                  # dte < 3 left out
        row = surf["iv"][surf["dte"].index(40)]
        self.assertIsNone(row[3])                                                    # 0.85: nearest quote 5% away
        self.assertEqual(row[2], round(smile(80, 40) * 100, 1))                      # OTM put
        self.assertEqual(row[6], round(smile(100, 40) * 100, 1))                     # put+call mean at spot
        self.assertEqual(row[10], round(smile(120, 40) * 100, 1))                    # OTM call
        p40 = [p for p in surf["pts"] if p[1] == 40]
        self.assertEqual(len(p40), 12)
        self.assertTrue(all(0.675 <= p[0] <= 1.325 and p[2] > 1 for p in surf["pts"]))
        self.assertTrue(bod.surface_ok(surf))

    def test_outlier_and_thin_expiry_dropped(self):
        g = bod.prep_symbol(bod.norm_chain(pd.concat([
            chain_df(dtes=(90,), override={(90, 110, "C"): 2.5}),
            chain_df(dtes=(60,), strikes=(95, 100, 105))]), "chain_history"), S0, R)
        surf = bod.surface_block(bod.clean_otm(g, S0), S0)
        self.assertEqual(surf["dte"], [90])                                          # 3 quotes -> dropped
        self.assertIsNone(surf["iv"][0][8])                                          # 1.10 outlier gone, no interp
        self.assertNotIn(250.0, [p[2] for p in surf["pts"]])
        self.assertFalse(bod.surface_ok(surf))                                       # < 3 expiries


class Rules(unittest.TestCase):
    def test_liquidity(self):
        cases = {(4999, None): "avoid", (5000, None): "thin", (19999, None): "thin", (20000, None): "ok",
                 (50000, 12.1): "avoid", (50000, 4.1): "thin", (50000, 4.0): "ok", (None, None): "thin"}
        for (oi, sp), want in cases.items():
            self.assertEqual(bod.liquidity(oi, sp), want, (oi, sp))

    def test_vol_and_term_state(self):
        for (vrp, pct), want in {(8, 50): "rich", (7.9, 50): "fair", (5, 10): "cheap", (-2, 50): "cheap",
                                 (-1.9, 11): "fair", (9, 5): "rich", (None, None): "fair"}.items():
            self.assertEqual(bod.vol_state(vrp, pct), want, (vrp, pct))
        for slope, want in {-3: "inverted", -2.9: "flat", 3: "steep", 2.9: "flat", None: "flat"}.items():
            self.assertEqual(bod.term_state(slope), want, slope)

    def test_pick_best(self):
        rows = [dict(sym_rank=1, rank=5, tradeable=False, structure="a"),
                dict(sym_rank=2, rank=9, tradeable=True, structure="b"),
                dict(sym_rank=3, rank=7, tradeable=True, structure="c")]
        b = bod.pick_best(rows)
        self.assertEqual(set(b), BEST_KEYS)
        self.assertEqual(b["structure"], "b")                                        # lowest sym_rank among tradeable
        self.assertIsNone(b["open_alt"]); self.assertTrue(b["fit"])
        rows[0]["tradeable"] = True
        self.assertEqual(bod.pick_best(rows)["structure"], "a")
        self.assertIsNone(bod.pick_best([dict(sym_rank=1, rank=1, tradeable=False)]))
        # an uncapped top row is never the headline: it rides along as open_alt; synthetics are skipped
        rows[0]["loss_unbounded"] = True
        rows[1]["structure"] = "synthetic_long"
        b2 = bod.pick_best(rows)
        self.assertEqual(b2["structure"], "c"); self.assertEqual(b2["open_alt"]["structure"], "a")
        # rich vol prefers a short-vol row when one is tradeable; fit says whether it found one
        rows[2]["vega_sign"] = "long_vol"; rows[1]["structure"] = "b"; rows[1]["vega_sign"] = "short_vol"
        b3 = bod.pick_best(rows, "rich")
        self.assertEqual(b3["structure"], "b"); self.assertTrue(b3["fit"])
        rows[1]["vega_sign"] = "long_vol"
        self.assertFalse(bod.pick_best(rows, "rich")["fit"])

    def test_score_additive_capped_reasons(self):
        row = dict(vol_state="rich", vrp=16.0, iv_pctile=60, term_state="inverted", term_slope=-4.0,
                   days_to_earnings=10, report_date="2026-11-01", liquidity="ok", oi_total=1e6, atm_spread_pct=None,
                   earnings_inside=True, best=dict(structure="short_straddle", dte=57, evidenced=True, edge_pp=6.0,
                                                   p_emp=64.6, p_model=58.0))
        score, reasons = bod.score_row(row, held=True)
        self.assertEqual(score, 25 + 10 + 30 + 10 + 10 - 15)                         # holdings never score (owner: never publish my books)
        self.assertEqual(len(reasons), 6)                                            # 6 drivers
        self.assertTrue(reasons[0].startswith("Best"))                               # largest first
        row.update(best=dict(evidenced=False, edge_pp=9.0), earnings_inside=False)
        self.assertEqual(bod.score_row(row, held=False)[0], 25 + 10 + 10 + 10)
        fair = dict(vol_state="fair", vrp=2.0, iv_pctile=40, term_state="flat", liquidity="avoid", oi_total=900,
                    best=None)
        s, r = bod.score_row(fair, held=False)
        self.assertEqual(s, 0)                                                       # -25 clamps to 0
        self.assertTrue(any(x.startswith("Avoid") for x in r) and any("no measured edge" in x for x in r))
        cheap = dict(vol_state="cheap", vrp=1.0, iv_pctile=4, term_state="steep", term_slope=3.5,
                     liquidity="thin", oi_total=15000, best=None)
        self.assertEqual(bod.score_row(cheap, held=False)[0], 25 + 10 + 10 - 10)

    def test_rv_cone(self):
        rng = np.random.default_rng(7)
        close = 100 * np.cumprod(1 + rng.normal(0, 0.015, 700))
        cone = bod.rv_cone(close)
        want20 = pd.Series(close).pct_change().rolling(20).std(ddof=1).iloc[-1] * math.sqrt(252) * 100
        self.assertEqual(cone["windows"], [10, 20, 30, 60, 90, 120])
        self.assertEqual(cone["now"][1], round(want20, 1))
        for i in range(6):
            self.assertTrue(cone["min"][i] <= cone["q25"][i] <= cone["med"][i] <= cone["q75"][i] <= cone["max"][i])
        short = bod.rv_cone(close[:25])
        self.assertIsNone(short["med"][1])                                           # < 20 windows: no distribution


class EndToEnd(unittest.TestCase):
    """A full build into a temp tree: the written files carry every contract key."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / "data" / "chain_history").mkdir(parents=True)
        (t / "web" / "data").mkdir(parents=True)
        chain_df().to_parquet(t / "data" / "chain_history" / f"{DAY}.parquet", index=False)
        dates = pd.bdate_range(end=DAY, periods=700)
        rng = np.random.default_rng(3)
        pd.DataFrame({"symbol": ["AAA"] * 700 + ["TST"] * 700, "date": list(dates) * 2,
                      "close": list(50 + rng.normal(0, 1, 700).cumsum() * 0.1) +
                               list(100 * np.cumprod(1 + rng.normal(0, 0.01, 700)))}
                     ).to_parquet(t / "data" / "ohlcv.parquet", index=False)
        pd.DataFrame({"symbol": "TST", "date": dates[-300:], "iv": 30.0 + rng.normal(0, 1, 300),
                      "hv": 25.0}).to_parquet(t / "data" / "iv_history.parquet", index=False)
        legs = json.dumps([{"right": "P", "strike": 90.0, "qty": -1, "price": 1.1}])
        boards = {
            "options.json": [{"symbol": "TST", "name": "Test Co", "sector": "Information Technology", "close": 100.1,
                              "iv30": 35.04, "iv_src": "chain", "iv_rank": 40.0, "iv_pctile": 50.0, "vrp": 9.27,
                              "term_slope": -1.0, "skew_25d": None, "exp_move": None, "near_dte": 40,
                              "oi_total": 50000, "days_to_earnings": 30, "earnings_inside": False}],
            "oi.json": [{"symbol": "TST", "book": "long", "rank": 1, "c_strike": 120.0, "gex_regime": "long_gamma"},
                        {"symbol": "TST", "book": "near", "rank": 1, "c_strike": 100.0, "gex_regime": "long_gamma",
                         "gex_1pct_musd": 1.2, "gamma_flip": 98.0, "max_pain": 100.0}],
            "options_strategies.json": [{"symbol": "TST", "structure": "short_put", "legs": legs, "sym_rank": 1,
                                         "rank": 3, "tradeable": True, "evidenced": True, "edge_pp": 3.0,
                                         "p_emp": 70.0, "p_model": 66.0, "dte": 40}],
            "options_picks.json": [{"symbol": "TST", "expired": False, "exp_date": "2026-11-20"},
                                   {"symbol": "TST", "expired": True, "exp_date": "2026-10-01"}],
            "earnings_moves.json": [{"symbol": "TST", "report_date": "2026-11-21", "days_to_report": 30,
                                     "exp_move_model_pct": 5.04, "band_q25": 3.0, "band_q75": 8.0,
                                     "implied_event_move_pct": 6.0, "crush_ratio_expected": 0.8, "n_events": 12}],
        }
        for name, rows in boards.items():
            (t / "web" / "data" / name).write_text(json.dumps({"as_of": DAY, "rows": rows}))
        (t / "focus.json").write_text(json.dumps({"ai_core": ["TST"], "positions": ["TST", "NOPE"], "other": []}))
        self.saved = (bod.DATA, bod.WEB, bod.OUT, bod.FOCUS)
        bod.DATA, bod.WEB, bod.OUT, bod.FOCUS = t / "data", t / "web" / "data", t / "web" / "data" / "odesk", \
            t / "focus.json"

    def tearDown(self):
        bod.DATA, bod.WEB, bod.OUT, bod.FOCUS = self.saved
        self.tmp.cleanup()

    def test_full_build_writes_the_contract(self):
        self.assertEqual(bod.build(), 0)
        idx = json.loads((bod.OUT / "index.json").read_text())
        self.assertTrue(INDEX_KEYS <= set(idx))
        self.assertEqual((idx["as_of"], idx["chain_date"], idx["r"], idx["n_names"]), (DAY, DAY, 4.0, 1))
        self.assertEqual(idx["tiers"], {"ai_core": ["TST"], "other": []})            # public tiers only; first tier wins
        self.assertEqual([(s["sym"], s["why"]) for s in idx["skipped"]], [("NOPE", f"no banked chain on {DAY}")])
        row = idx["names"][0]
        self.assertTrue(ROW_KEYS <= set(row))
        self.assertEqual(set(row["best"]), BEST_KEYS)
        self.assertNotIn("held", row)                                                # holdings never enter public files
        self.assertEqual(json.loads((bod.OUT / "_local.json").read_text())["held"], ["TST"])   # localhost-only file
        self.assertEqual((row["vol_state"], row["liquidity"], row["near_expiry"]), ("rich", "ok", "2026-12-01"))
        self.assertEqual((row["iv30"], row["vrp"], row["earn_move_q50"]), (35.0, 9.3, 5.0))
        self.assertIsNotNone(row["skew_25d"])                                        # filled from the desk's own
        self.assertIsNotNone(row["exp_move"])
        self.assertEqual(row["score"], 25 + 20)                                      # no holdings bonus
        doc = json.loads((bod.OUT / "TST.json").read_text())
        self.assertTrue(NAME_KEYS <= set(doc))
        self.assertEqual(doc["head"], row)
        self.assertEqual(set(doc["expiries"][0]), EXP_KEYS)
        self.assertEqual(set(doc["earnings"]), EARN_KEYS)
        self.assertEqual(set(doc["gamma"]), GAMMA_KEYS)
        self.assertEqual(doc["gamma"]["c_strike"], 100.0)                            # the near book's rank-1 row
        self.assertEqual(doc["structures"][0]["legs"], [{"right": "P", "strike": 90.0, "qty": -1, "price": 1.1}])
        self.assertEqual(len(doc["picks"]), 1)
        self.assertEqual(len(doc["iv_hist"]["dates"]), 252)
        self.assertEqual(len(doc["px_hist"]["close"]), 90)
        self.assertEqual(doc["surface"]["dte"], [10, 40, 90])
        self.assertTrue(all(v is None or v > 1 for r in doc["surface"]["iv"] for v in r))   # vol points
        self.assertEqual(len(doc["oi_by_strike"]), 13)
        self.assertLessEqual((bod.OUT / "TST.json").stat().st_size, bod.MAX_FILE)
        self.assertEqual(sorted(p.name for p in bod.OUT.iterdir()), ["TST.json", "_local.json", "index.json"])   # no tmp left

    def test_quick_and_dry_runs(self):
        self.assertEqual(bod.build(dry=True), 0)
        self.assertFalse(bod.OUT.exists())                                           # dry writes nothing
        self.assertEqual(bod.build(symbols=["TST"]), 0)
        self.assertEqual(sorted(p.name for p in bod.OUT.iterdir()), ["TST.json"])   # quick run: index untouched


if __name__ == "__main__":
    unittest.main()
