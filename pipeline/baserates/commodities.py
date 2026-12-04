"""Commodities face: pre-registered base-rate rules + the weekly measurement.

Owner: face:commodities lane (macro insights engagement, 2026-09-25).
Rules were stated in macro_insights/DESIGN_commodities.md (PRESTATED_RULES M1-M6)
BEFORE results were seen; the critic review in GAP_ANALYSIS.md fixed the
statistics (95% CIs, n_eff/episode gate, BH across the basetable, Brent
adjusted-level trap). Nothing here is tuned on the output: every number a rule
uses sits in its `params`, and the rule hash in data/insights_rule_ledger.json
catches any later edit (-> post-hoc -> PROVISIONAL at best).

measure(ctx) -> {evidence_id: evidence} (for baserates.run_all) and, as a side
effect, writes data/insights_basetable_commodities.json:
  {schema, face, measured_at, evidence{id: ev (raw p_boot, q_bh None)},
   face_bh{id: {q, label}}  (BH inside this face only; the assembler re-does it
                             across all faces),
   transmission{baskets[...], owner[...private], owner_screen{...}}}

Data: data/xasset_history.parquet via insights_lib (TradingView only), stock
baskets and the owner's names from data/ohlcv.parquet (pyarrow filters, only the
tickers needed). No network, no IBKR.

Run: python3 pipeline/baserates/commodities.py   (~1-2 min)
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_PIPE = Path(__file__).resolve().parents[1]
if str(_PIPE) not in sys.path:
    sys.path.insert(0, str(_PIPE))

import insights_lib as L  # noqa: E402
import baserates as BR  # noqa: E402

ROOT = _PIPE.parent
DATA = ROOT / "data"
OUT = DATA / "insights_basetable_commodities.json"
OHLCV = DATA / "ohlcv.parquet"
FACE = "commodities"

# ------------------------------------------------------------------ inputs
FUT = {  # root -> (unadjusted continuous, back-adjusted continuous)
    "CL": ("NYMEX:CL1!", "NYMEX:CL1!@adj"), "BRN": ("ICEEUR:BRN1!", "ICEEUR:BRN1!@adj"),
    "NG": ("NYMEX:NG1!", "NYMEX:NG1!@adj"), "GC": ("COMEX:GC1!", "COMEX:GC1!@adj"),
    "SI": ("COMEX:SI1!", "COMEX:SI1!@adj"), "HG": ("COMEX:HG1!", "COMEX:HG1!@adj"),
    "ZC": ("CBOT:ZC1!", "CBOT:ZC1!@adj"), "ZS": ("CBOT:ZS1!", "CBOT:ZS1!@adj"),
    "ZW": ("CBOT:ZW1!", "CBOT:ZW1!@adj"), "KC": ("ICEUS:KC1!", "ICEUS:KC1!@adj"),
    "SB": ("ICEUS:SB1!", "ICEUS:SB1!@adj"), "CT": ("ICEUS:CT1!", "ICEUS:CT1!@adj"),
}
SECOND = {"CL": "NYMEX:CL2!", "NG": "NYMEX:NG2!", "GC": "COMEX:GC2!", "HG": "COMEX:HG2!",
          "ZC": "CBOT:ZC2!", "BRN": "ICEEUR:BRN2!"}
LEVELS = ["CBOE:OVX", "CBOE:GVZ", "AMEX:XLE", "AMEX:SPY", "NSE:NIFTY", "NSE:CNXENERGY", "NSE:CNXMETAL",
          "AMEX:XLB", "AMEX:GDX", "FX_IDC:USDINR", "TVC:US10Y", "COT2:088691_F_MMP_L",
          "COT2:088691_F_MMP_S", "COT:088691_F_OI"]
BASKETS = {  # basket id -> (ohlcv members, label)
    "OMC": (["BPCL.NS", "IOC.NS", "HINDPETRO.NS"], "OMCs (BPCL, IOC, HPCL)"),
    "UPSTREAM": (["ONGC.NS", "OIL.NS"], "ONGC + Oil India"),
    "PAINTS": (["ASIANPAINT.NS", "BERGEPAINT.NS"], "Paints (Asian, Berger)"),
    "FCX": (["FCX"], "Freeport-McMoRan (FCX)"),
}
MARKET_BY_SUFFIX = {".NS": "NSE:NIFTY", ".BO": "NSE:NIFTY", ".KS": "TVC:KOSPI", ".KQ": "TVC:KOSPI",
                    ".HK": "TVC:HSI", ".T": "TVC:NI225", ".TW": "TWSE:TAIEX", ".TWO": "TWSE:TAIEX",
                    ".SI": "TVC:STI"}
DRIVERS = {"BRN": "Brent", "HG": "Copper", "GC": "Gold"}


def roll_free(adj: pd.Series, unadj: pd.Series, floor: float = -0.5) -> pd.Series:
    """Roll-free daily return of a continuous future: diff(back-adjusted) divided
    by the SAME contract's previous close. With additive back-adjustment that
    close is unadj[t] - diff(adj)[t]; it equals unadj[t-1] on every non-roll day
    and is the NEW contract's prior close on a roll day (insights_lib's
    roll_free_returns divides by the old contract's close there; same rule as
    fetch_commodities.roll_free_changes after the fix lane). Never pct_change an
    adjusted level (BRN1!@adj went to -55)."""
    a, u = adj.dropna().align(unadj.dropna(), join="inner")
    d = a.diff()
    base = u - d
    r = d / base.where(base > 0)
    return r.clip(lower=floor).dropna()


def rf_index(r: pd.Series) -> pd.Series:
    return np.exp(np.log1p(r).cumsum())


def market_for(tk: str) -> str | None:
    for suf, m in MARKET_BY_SUFFIX.items():
        if tk.endswith(suf):
            return m
    if "." in tk.replace("BRK.B", "BRKB").replace("BF.B", "BFB"):
        return None
    return "AMEX:SPY"


def read_ohlcv(tickers, start="2015-06-01") -> pd.DataFrame:
    import pyarrow.parquet as pq
    tickers = sorted(set(tickers))
    if not tickers:
        return pd.DataFrame()
    t = pq.read_table(OHLCV, columns=["symbol", "date", "close"],
                      filters=[("symbol", "in", tickers), ("date", ">=", pd.Timestamp(start))]).to_pandas()
    if t.empty:
        return pd.DataFrame()
    t["date"] = pd.to_datetime(t["date"]).dt.normalize()
    return t.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()


def basket_level(px: pd.DataFrame, members) -> pd.Series:
    cols = [c for c in members if c in px.columns]
    if not cols:
        return pd.Series(dtype=float)
    r = pd.concat([px[c].dropna().pct_change() for c in cols], axis=1).mean(axis=1, skipna=True).dropna()
    return rf_index(np.log1p(r).pipe(np.expm1))


def load_inputs(start="1990-01-01") -> dict:
    """Everything the rules need, each series on its own calendar."""
    syms = [s for p in FUT.values() for s in p] + list(SECOND.values()) + LEVELS
    w = L.load(syms, start=start)
    ret, idx = {}, {}
    for root, (u, a) in FUT.items():
        r = roll_free(w[a], w[u])
        ret[root], idx[root] = r, rf_index(r)
    lv = {s: w[s].dropna() for s in LEVELS + list(SECOND.values())}
    lv.update({s: w[s].dropna() for root in FUT for s in FUT[root]})
    px = read_ohlcv([m for b in BASKETS.values() for m in b[0]])
    for k, (mem, _) in BASKETS.items():
        lv["B:" + k] = basket_level(px, mem)
    return {"ret": ret, "idx": idx, "lv": lv}


# ------------------------------------------------------------------ rules
R = BR.rule
TX = "Weekly (Fri-Fri) log return of the target regressed on the driver's roll-free log return AND the market's " \
     "log return; beta = extra % move of the target per 1% driver move beyond what the market explains. " \
     "Co-movement in the same week, not a forecast."
_TXP = {"freq": "W-FRI", "returns": "log", "driver_return": "roll-free (diff adj / same-contract prior close)",
        "block_weeks": 13, "n_boot": 2000}
RULES = [
    # ---- M1 transmission (context: co-movement weights for the read-through table)
    R("cm_tx_brn_xle", FACE, "Brent -> XLE after SPY. " + TX, _TXP | {"driver": "BRN", "target": "AMEX:XLE",
      "market": "AMEX:SPY", "start": "2010-01-01"}, "XLE weekly excess beta to Brent", 5, role="context"),
    R("cm_tx_brn_upstream", FACE, "Brent -> ONGC + Oil India (equal weight) after Nifty. " + TX,
      _TXP | {"driver": "BRN", "target": "B:UPSTREAM", "market": "NSE:NIFTY", "start": "2016-01-01"},
      "ONGC/OIL weekly excess beta to Brent", 5, role="context"),
    R("cm_tx_brn_omc", FACE, "Brent -> OMC basket (BPCL, IOC, HPCL equal weight) after Nifty. " + TX,
      _TXP | {"driver": "BRN", "target": "B:OMC", "market": "NSE:NIFTY", "start": "2016-01-01"},
      "OMC weekly excess beta to Brent", 5, role="context"),
    R("cm_tx_brn_paints", FACE, "Brent -> paints (Asian Paints, Berger equal weight) after Nifty. " + TX,
      _TXP | {"driver": "BRN", "target": "B:PAINTS", "market": "NSE:NIFTY", "start": "2016-01-01"},
      "Paints weekly excess beta to Brent", 5, role="context"),
    R("cm_tx_hg_metal", FACE, "Copper -> NSE Metal index after Nifty. " + TX,
      _TXP | {"driver": "HG", "target": "NSE:CNXMETAL", "market": "NSE:NIFTY", "start": "2011-08-01"},
      "NSE Metal weekly excess beta to copper", 5, role="context"),
    R("cm_tx_hg_fcx", FACE, "Copper -> FCX after SPY. " + TX,
      _TXP | {"driver": "HG", "target": "B:FCX", "market": "AMEX:SPY", "start": "2016-07-01"},
      "FCX weekly excess beta to copper", 5, role="context"),
    R("cm_tx_gc_gdx", FACE, "Gold -> GDX (gold miners ETF) after SPY. " + TX,
      _TXP | {"driver": "GC", "target": "AMEX:GDX", "market": "AMEX:SPY", "start": "2010-01-01"},
      "GDX weekly excess beta to gold", 5, role="context"),
    R("cm_tx_brn_usdinr", FACE, "Brent -> USD/INR (no market control). Tests the belief 'oil up = rupee down' "
      "as same-week co-movement. " + TX.split(";")[0] + ".",
      _TXP | {"driver": "BRN", "target": "FX_IDC:USDINR", "market": None, "start": "2010-01-01"},
      "USDINR weekly beta to Brent", 5, role="test"),
    # ---- M2 / M6 big oil month -> next quarter (forecast tests)
    R("cm_oilm_nsenergy", FACE, "When crude (CL, roll-free) has risen over 21 sessions by at least its trailing-5-year "
      "80th percentile, NSE Energy beats the Nifty over the next 63 NSE sessions (signal moved to the next NSE session).",
      {"driver": "CL", "lookback": 21, "pctl_window": 1260, "pctl_min": 756, "thr_pctl": 80, "align": "next",
       "target": "NSE:CNXENERGY-NSE:NIFTY", "start": "2008-01-01"}, "NSE Energy - Nifty, next 63 sessions", 63),
    R("cm_oilm_xle", FACE, "Big oil month (CL 21-session roll-free return >= trailing-5y 80th pct) -> XLE beats SPY "
      "over the next 63 sessions.", {"driver": "CL", "lookback": 21, "pctl_window": 1260, "pctl_min": 756,
      "thr_pctl": 80, "align": "same", "target": "AMEX:XLE-AMEX:SPY", "start": "2008-01-01"},
      "XLE - SPY, next 63 sessions", 63),
    R("cm_oilm_omc", FACE, "Big oil month (same rule) -> OMC basket lags the Nifty over the next 63 NSE sessions "
      "(the textbook 'OMCs suffer after oil spikes').", {"driver": "CL", "lookback": 21, "pctl_window": 1260,
      "pctl_min": 756, "thr_pctl": 80, "align": "next", "target": "B:OMC-NSE:NIFTY", "start": "2016-01-01"},
      "OMC basket - Nifty, next 63 sessions", 63),
    R("cm_oilm_usdinr", FACE, "Big oil month (same rule) -> USD/INR rises (rupee weakens) over the next 63 sessions.",
      {"driver": "CL", "lookback": 21, "pctl_window": 1260, "pctl_min": 756, "thr_pctl": 80, "align": "next",
       "target": "FX_IDC:USDINR", "start": "2008-01-01"}, "USDINR change, next 63 sessions", 63),
    R("cm_oilq_usdinr", FACE, "Big oil quarter (CL 63-session roll-free return >= trailing-5y 80th pct) -> USD/INR "
      "rises over the next 63 sessions (M6).", {"driver": "CL", "lookback": 63, "pctl_window": 1260, "pctl_min": 756,
      "thr_pctl": 80, "align": "next", "target": "FX_IDC:USDINR", "start": "2008-01-01"},
      "USDINR change, next 63 sessions", 63),
    # ---- M3 copper/gold
    R("cm_cuau_xlb", FACE, "Copper/gold ratio (roll-free) 63-session log change in its trailing-5y top tercile -> "
      "XLB (US materials) beats SPY over the next 63 sessions.", {"num": "HG", "den": "GC", "lookback": 63,
      "pctl_window": 1260, "pctl_min": 756, "thr_pctl": 66.7, "align": "same", "target": "AMEX:XLB-AMEX:SPY",
      "start": "2008-01-01"}, "XLB - SPY, next 63 sessions", 63),
    R("cm_cuau_us10y", FACE, "Copper/gold ratio 63-session change in its trailing-5y top tercile -> the US 10-year "
      "yield rises over the next 63 sessions ('copper/gold leads yields').", {"num": "HG", "den": "GC",
      "lookback": 63, "pctl_window": 1260, "pctl_min": 756, "thr_pctl": 66.7, "align": "same",
      "target": "TVC:US10Y change (pct points)", "start": "2008-01-01"}, "US10Y change, next 63 sessions", 63),
    # ---- M4 oil implied vol -> dip odds
    R("cm_ovx_xle", FACE, "OVX (CBOE crude-oil implied vol) at or above its trailing-3y 80th percentile -> higher "
      "odds that XLE closes >= 7% below today's close within 21 sessions (signal moved to the next session: OVX "
      "closes 16:15 ET, after the 16:00 equity close).", {"signal": "CBOE:OVX",
      "pctl_window": 756, "pctl_min": 504, "thr_pctl": 80, "dip": 0.07, "align": "next", "target": "AMEX:XLE",
      "start": "2010-01-01"}, "XLE >=7% dip within 21 sessions", 21, metric="rate_diff"),
    R("cm_ovx_omc", FACE, "OVX >= trailing-3y 80th pct -> higher odds of a >= 7% dip in the OMC basket within 21 NSE "
      "sessions (signal moved to the next NSE session).", {"signal": "CBOE:OVX", "pctl_window": 756, "pctl_min": 504,
      "thr_pctl": 80, "dip": 0.07, "align": "next", "target": "B:OMC", "start": "2016-01-01"},
      "OMC basket >=7% dip within 21 sessions", 21, metric="rate_diff"),
    R("cm_ovx_nifty", FACE, "OVX >= trailing-3y 80th pct -> higher odds of a >= 7% Nifty dip within 21 NSE sessions.",
      {"signal": "CBOE:OVX", "pctl_window": 756, "pctl_min": 504, "thr_pctl": 80, "dip": 0.07, "align": "next",
       "target": "NSE:NIFTY", "start": "2010-01-01"}, "Nifty >=7% dip within 21 sessions", 21, metric="rate_diff"),
    R("cm_ovx_spy", FACE, "OVX >= trailing-3y 80th pct -> higher odds of a >= 7% SPY dip within 21 sessions "
      "(signal moved to the next session).",
      {"signal": "CBOE:OVX", "pctl_window": 756, "pctl_min": 504, "thr_pctl": 80, "dip": 0.07, "align": "next",
       "target": "AMEX:SPY", "start": "2010-01-01"}, "SPY >=7% dip within 21 sessions", 21, metric="rate_diff",
      role="context"),
    R("cm_ovx_nsenergy", FACE, "OVX >= trailing-3y 80th pct -> higher odds of a >= 7% NSE Energy dip within 21 NSE "
      "sessions.", {"signal": "CBOE:OVX", "pctl_window": 756, "pctl_min": 504, "thr_pctl": 80, "dip": 0.07,
      "align": "next", "target": "NSE:CNXENERGY", "start": "2010-01-01"}, "NSE Energy >=7% dip within 21 sessions",
      21, metric="rate_diff", role="context"),
    # incremental versions (critic item 3: does OVX add anything beyond the target's own trailing vol?)
    R("cm_ovx_xle_vm", FACE, "Incremental: OVX >= trailing-3y 80th pct vs a VOL-MATCHED day (same tercile of XLE's own "
      "trailing 21-session realised vol, expanding cut points) -> XLE >= 7% dip odds within 21 sessions (signal "
      "moved to the next session).",
      {"signal": "CBOE:OVX", "pctl_window": 756, "pctl_min": 504, "thr_pctl": 80, "dip": 0.07, "align": "next",
       "target": "AMEX:XLE", "strata": "vol_terciles(trailing_rv(XLE,21))", "start": "2010-01-01"},
      "XLE >=7% dip within 21 sessions, vol-matched", 21, metric="rate_diff", role="context"),
    R("cm_ovx_nifty_vm", FACE, "Incremental: OVX >= trailing-3y 80th pct vs a vol-matched Nifty day (tercile of the "
      "Nifty's trailing 21-session realised vol) -> Nifty >= 7% dip odds within 21 sessions.",
      {"signal": "CBOE:OVX", "pctl_window": 756, "pctl_min": 504, "thr_pctl": 80, "dip": 0.07, "align": "next",
       "target": "NSE:NIFTY", "strata": "vol_terciles(trailing_rv(NIFTY,21))", "start": "2010-01-01"},
      "Nifty >=7% dip within 21 sessions, vol-matched", 21, metric="rate_diff", role="context"),
    # ---- M5 OVX band calibration (pricing fact)
    R("cm_ovx_band", FACE, "Share of days on which crude's next-21-session roll-free move stayed inside the 1-sigma "
      "band implied by OVX (OVX/sqrt(12)), minus the 68.27% a fairly priced normal band would hold. Mar 15 - "
      "May 15 2020 excluded (negative-price episode).", {"signal": "CBOE:OVX", "driver": "CL", "horizon": 21,
      "fair": 0.6827, "exclude": ["2020-03-15", "2020-05-15"], "start": "2008-01-01"},
      "CL 21-session move inside the OVX 1-sigma band (share minus 68.27%)", 21, role="context"),
    # ---- tested-null family (GAP section 6)
    R("cm_curve_xle", FACE, "WTI curve in backwardation (CL2! below CL1!, same session, unadjusted) -> XLE beats SPY "
      "over the next 63 sessions.", {"front": "NYMEX:CL1!", "second": "NYMEX:CL2!", "align": "same",
      "target": "AMEX:XLE-AMEX:SPY", "start": "2008-01-01"}, "XLE - SPY, next 63 sessions", 63),
    R("cm_cot_gold_gdx", FACE, "Gold 'crowded long': managed-money net long (CFTC disaggregated, long - short) as a "
      "share of futures open interest at or above its trailing-156-week 80th percentile, known 3 business days "
      "after the Tuesday as-of date -> GDX beats SPY over the next 63 sessions.",
      {"long": "COT2:088691_F_MMP_L", "short": "COT2:088691_F_MMP_S", "oi": "COT:088691_F_OI",
       "pctl_window": 156, "pctl_min": 104, "thr_pctl": 80, "lag_bdays": 3, "align": "next",
       "target": "AMEX:GDX-AMEX:SPY", "start": "2009-06-01"}, "GDX - SPY, next 63 sessions", 63),
    R("cm_xs_mom", FACE, "Cross-sectional commodity momentum: each month-end rank 12 roots (CL BRN NG GC SI HG ZC ZS "
      "ZW KC SB CT) by roll-free return over months t-11..t-1 (skip the latest month); next-month return of the top "
      "third minus the bottom third (equal weight) is above zero.",
      {"roots": ["CL", "BRN", "NG", "GC", "SI", "HG", "ZC", "ZS", "ZW", "KC", "SB", "CT"], "formation": "t-11..t-1",
       "min_roots": 6, "legs": "top third - bottom third", "block_months": 3, "start": "1995-01-01"},
      "Long-short next-month return", 21),
    R("cm_xs_carry", FACE, "Cross-sectional commodity carry: each month-end rank the roots with a listed second month "
      "(CL BRN NG GC HG ZC) by ln(front/second) (+ = backwardation); next-month roll-free return of the top third "
      "minus the bottom third is above zero.",
      {"roots": ["CL", "BRN", "NG", "GC", "HG", "ZC"], "signal": "ln(1!/2!) unadjusted", "min_roots": 5,
       "legs": "top third - bottom third", "block_months": 3, "start": "1995-01-01"},
      "Long-short next-month return", 21),
]
RULE = {r["id"]: r for r in RULES}


# -------------------------------------------------------------- statistics
def _weekly_log(level: pd.Series) -> pd.Series:
    w = level.dropna().resample("W-FRI").last()
    return np.log(w).diff()


def _boot_idx(n: int, block: int, n_boot: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    nb = n // block + 1
    ar = np.arange(block)
    st = rng.integers(0, n, (n_boot, nb))
    return ((st[:, :, None] + ar).reshape(n_boot, -1)[:, :n]) % n


def _betas(Y, D, M=None):
    """OLS slope on D (controlling for M) along the last axis; vectorised."""
    Yc = Y - Y.mean(-1, keepdims=True)
    Dc = D - D.mean(-1, keepdims=True)
    Syd, Sdd = (Yc * Dc).sum(-1), (Dc * Dc).sum(-1)
    if M is None:
        return Syd / Sdd
    Mc = M - M.mean(-1, keepdims=True)
    Smm, Sdm, Sym = (Mc * Mc).sum(-1), (Dc * Mc).sum(-1), (Yc * Mc).sum(-1)
    return (Syd * Smm - Sym * Sdm) / (Sdd * Smm - Sdm ** 2)


def _beta_m(Y, D, M):
    Yc, Dc, Mc = Y - Y.mean(), D - D.mean(), M - M.mean()
    Sdd, Smm, Sdm = (Dc * Dc).sum(), (Mc * Mc).sum(), (Dc * Mc).sum()
    return ((Yc * Mc).sum() * Sdd - (Yc * Dc).sum() * Sdm) / (Sdd * Smm - Sdm ** 2)


def beta_stats(y: pd.Series, d: pd.Series, m: pd.Series | None, block=13, n_boot=L.N_BOOT, seed=L.SEED) -> dict | None:
    Z = pd.concat([y.rename("y"), d.rename("d")] + ([m.rename("m")] if m is not None else []), axis=1).dropna()
    n = len(Z)
    if n < 60:
        return None
    Y, D = Z.y.to_numpy(float), Z.d.to_numpy(float)
    M = Z.m.to_numpy(float) if m is not None else None
    b = float(_betas(Y, D, M))
    ii = _boot_idx(n, block, n_boot, seed)
    bs = _betas(Y[ii], D[ii], None if M is None else M[ii])
    bs = bs[np.isfinite(bs)]
    lo, hi = np.quantile(bs, [0.025, 0.975])
    lo9, hi9 = np.quantile(bs, [0.05, 0.95])
    p = max(2 * min((bs <= 0).mean(), (bs >= 0).mean()), 1.0 / len(bs))
    h = n // 2
    h1 = float(_betas(Y[:h], D[:h], None if M is None else M[:h]))
    h2 = float(_betas(Y[h:], D[h:], None if M is None else M[h:]))
    bm = float(_beta_m(Y, D, M)) if M is not None else 0.0
    resid_sd = float(np.std(Y - (bm * M if M is not None else 0), ddof=1))  # target after market
    sd_d = float(np.std(D, ddof=1))
    return {"beta": b, "ci": [float(lo), float(hi)], "ci90": [float(lo9), float(hi9)], "p": float(min(1, p)),
            "h1": h1, "h2": h2, "n": n, "beta_m": bm, "sd_d": sd_d, "sd_y": resid_sd,
            "corr": float(np.corrcoef(Y, D)[0, 1]), "hit": float(np.mean(np.sign(Y) == np.sign(D))),
            "span": [str(Z.index[0].date()), str(Z.index[-1].date())]}


def beta_evidence(r: dict, st: dict, measured_at: str) -> dict:
    ledger = BR.check_rule(r)
    eff = st["beta"] * st["sd_d"]
    ev = {"rule": r["text"], "rule_id": r["id"], "rule_hash": BR.hash_rule(r), "target": r["target"],
          "horizon": 5, "n": st["n"], "n_eff": st["n"], "n_episodes": st["n"], "hit": L._f(st["hit"]),
          "median": None, "mean": None, "base": 0.0, "diff": L._f(st["beta"]), "ci": [L._f(x) for x in st["ci"]],
          "ci_level": L.CI_LEVEL, "ci90": [L._f(x) for x in st["ci90"]], "ci_nonoverlap": [L._f(x) for x in st["ci"]],
          "method": f"OLS beta, circular moving-block bootstrap ({r['params']['block_weeks']}-week blocks, "
                    f"{L.N_BOOT} draws, seed {L.SEED}); weekly windows do not overlap, so n_eff = n = episodes",
          "metric": "beta", "p_boot": L._f(st["p"]), "split_half": [L._f(st["h1"]), L._f(st["h2"])], "q_bh": None,
          "span": st["span"], "sigma_target": L._f(st["sd_y"]), "effect_1sd": L._f(eff),
          "material": L.materiality(eff, st["sd_y"]), "role": r["role"], "post_hoc": ledger == "changed",
          "measured_at": measured_at, "face": FACE, "ledger": ledger, "beta_market": L._f(st["beta_m"]),
          "corr": L._f(st["corr"]), "sd_driver_w": L._f(st["sd_d"])}
    ev["label"], ev["reasons"] = L.label(ev, None, with_reasons=True)
    return ev


def mean_evidence(r: dict, y: pd.Series, ref_value: float, block: int, horizon_rows: int, measured_at: str,
                  target_units="fraction") -> dict:
    """Mean of y minus a fixed reference (0 for long-short returns, 0.6827 for
    the band), circular moving-block bootstrap. Same keys as make_evidence."""
    ledger = BR.check_rule(r)
    y = y.dropna()
    v = y.to_numpy(float) - ref_value
    n = len(v)
    ii = _boot_idx(n, block, L.N_BOOT, L.SEED)
    bs = v[ii].mean(1)
    diff = float(v.mean())
    lo, hi = np.quantile(bs, [0.025, 0.975])
    lo9, hi9 = np.quantile(bs, [0.05, 0.95])
    p = max(2 * min((bs <= 0).mean(), (bs >= 0).mean()), 1.0 / len(bs))
    h = n // 2
    cond = pd.Series(True, y.index)
    nidx = L.nonoverlap_index(cond, horizon_rows)
    vn = (y.reindex(nidx) - ref_value).to_numpy(float)
    if len(vn) >= 5:
        rng = np.random.default_rng(L.SEED + 1)
        dn = vn[rng.integers(0, len(vn), (L.N_BOOT, len(vn)))].mean(1)
        ci_no = [L._f(x) for x in np.quantile(dn, [0.025, 0.975])]
    else:
        ci_no = None
    sd = float(np.std(y.to_numpy(float), ddof=1))
    ev = {"rule": r["text"], "rule_id": r["id"], "rule_hash": BR.hash_rule(r), "target": r["target"],
          "horizon": int(r["horizon"]), "n": n, "n_eff": int(len(nidx)), "n_episodes": int(len(nidx)),
          "hit": L._f((y > ref_value).mean()), "median": L._f(y.median()), "mean": L._f(y.mean()),
          "base": L._f(ref_value), "diff": L._f(diff), "ci": [L._f(lo), L._f(hi)], "ci_level": L.CI_LEVEL,
          "ci90": [L._f(lo9), L._f(hi9)], "ci_nonoverlap": ci_no,
          "method": f"mean minus a fixed reference ({ref_value}), circular moving-block bootstrap (block {block} rows, "
                    f"{L.N_BOOT} draws, seed {L.SEED}); n_eff = non-overlapping windows",
          "metric": "mean_diff", "p_boot": L._f(min(1.0, p)),
          "split_half": [L._f(v[:h].mean()), L._f(v[h:].mean())], "q_bh": None,
          "span": [str(y.index[0].date()), str(y.index[-1].date())], "sigma_target": L._f(sd),
          "material": L.materiality(diff, sd), "role": r["role"], "post_hoc": ledger == "changed",
          "measured_at": measured_at, "face": FACE, "ledger": ledger, "units": target_units}
    ev["label"], ev["reasons"] = L.label(ev, None, with_reasons=True)
    return ev


# ------------------------------------------------------------- signals
def oil_move_flag(inp, lookback, window, min_p, thr):
    cl = inp["idx"]["CL"]
    mv = cl / cl.shift(lookback) - 1
    p = L.rolling_pctl(mv, window, min_p)
    return (p >= thr), mv, p


def cuau_flag(inp, lookback, window, min_p, thr):
    ratio = (inp["idx"]["HG"] / inp["idx"]["GC"]).dropna()
    ch = np.log(ratio / ratio.shift(lookback))
    p = L.rolling_pctl(ch, window, min_p)
    return (p >= thr), ch, p


def ovx_flag(inp, window, min_p, thr):
    ovx = inp["lv"]["CBOE:OVX"]
    p = L.rolling_pctl(ovx, window, min_p)
    return (p >= thr), p


def fwd_excess(lv, a, b, h):
    x, m = lv[a], lv[b]
    j = pd.concat([x, m], axis=1, keys=["x", "m"]).dropna()
    return L.fwd_return(j.x, h) - L.fwd_return(j.m, h)


def _on(flag: pd.Series, target_index, mode):
    f = flag.dropna().astype(float)
    return L.align_signal(f, target_index, 0, mode=mode, ffill_limit=3) >= 0.5


# ------------------------------------------------------------------ measure
def measure_events(inp, measured_at) -> dict:
    lv, out = inp["lv"], {}

    def run(rid, y, cond, **kw):
        r = RULE[rid]
        out[rid] = BR.measure_rule(r, y, cond, start=r["params"].get("start"), measured_at=measured_at, **kw)
        out[rid]["face"] = FACE

    # M2 / M6
    p = RULE["cm_oilm_nsenergy"]["params"]
    f21, _, _ = oil_move_flag(inp, p["lookback"], p["pctl_window"], p["pctl_min"], p["thr_pctl"])
    y = fwd_excess(lv, "NSE:CNXENERGY", "NSE:NIFTY", 63)
    run("cm_oilm_nsenergy", y, _on(f21, y.index, "next"))
    y = fwd_excess(lv, "AMEX:XLE", "AMEX:SPY", 63)
    run("cm_oilm_xle", y, _on(f21, y.index, "same"))
    y = fwd_excess(lv, "B:OMC", "NSE:NIFTY", 63)
    run("cm_oilm_omc", y, _on(f21, y.index, "next"))
    inr = lv["FX_IDC:USDINR"]
    y = L.fwd_return(inr, 63)
    run("cm_oilm_usdinr", y, _on(f21, y.index, "next"))
    p = RULE["cm_oilq_usdinr"]["params"]
    f63, _, _ = oil_move_flag(inp, p["lookback"], p["pctl_window"], p["pctl_min"], p["thr_pctl"])
    run("cm_oilq_usdinr", y, _on(f63, y.index, "next"))
    # M3
    p = RULE["cm_cuau_xlb"]["params"]
    fcu, _, _ = cuau_flag(inp, p["lookback"], p["pctl_window"], p["pctl_min"], p["thr_pctl"])
    y = fwd_excess(lv, "AMEX:XLB", "AMEX:SPY", 63)
    run("cm_cuau_xlb", y, _on(fcu, y.index, "same"))
    us = lv["TVC:US10Y"]
    y = us.shift(-63) - us
    run("cm_cuau_us10y", y, _on(fcu, y.index, "same"))
    # M4
    p = RULE["cm_ovx_xle"]["params"]
    fov, _ = ovx_flag(inp, p["pctl_window"], p["pctl_min"], p["thr_pctl"])
    for rid, sym in [("cm_ovx_xle", "AMEX:XLE"), ("cm_ovx_omc", "B:OMC"), ("cm_ovx_nifty", "NSE:NIFTY"),
                     ("cm_ovx_spy", "AMEX:SPY"), ("cm_ovx_nsenergy", "NSE:CNXENERGY")]:
        s = lv[sym]
        y = L.dip_event(s, 21, RULE[rid]["params"]["dip"])
        run(rid, y, _on(fov, y.index, RULE[rid]["params"]["align"]))
    for rid, sym in [("cm_ovx_xle_vm", "AMEX:XLE"), ("cm_ovx_nifty_vm", "NSE:NIFTY")]:
        s = lv[sym]
        y = L.dip_event(s, 21, RULE[rid]["params"]["dip"])
        run(rid, y, _on(fov, y.index, RULE[rid]["params"]["align"]), strata=L.vol_terciles(L.trailing_rv(s, 21)))
    # curve
    cl1, cl2 = lv["NYMEX:CL1!"], lv["NYMEX:CL2!"]
    j = pd.concat([cl1, cl2], axis=1, keys=["a", "b"]).dropna()
    back = (j.b < j.a)
    y = fwd_excess(lv, "AMEX:XLE", "AMEX:SPY", 63)
    run("cm_curve_xle", y, _on(back, y.index, "same"))
    # COT gold crowding
    p = RULE["cm_cot_gold_gdx"]["params"]
    net = (lv[p["long"]] - lv[p["short"]]).dropna()
    pct = (net / lv[p["oi"]].reindex(net.index)).dropna()
    pp = L.rolling_pctl(pct, p["pctl_window"], p["pctl_min"])
    y = fwd_excess(lv, "AMEX:GDX", "AMEX:SPY", 63)
    cond = L.align_signal((pp >= p["thr_pctl"]).astype(float), y.index, p["lag_bdays"], mode="next",
                          ffill_limit=5) >= 0.5
    run("cm_cot_gold_gdx", y, cond)
    return out


def measure_band(inp, measured_at) -> dict:
    r = RULE["cm_ovx_band"]
    p = r["params"]
    ovx = inp["lv"]["CBOE:OVX"]
    cl = inp["idx"]["CL"]
    fr = L.fwd_return(cl, 21)
    Z = pd.concat([ovx.rename("ovx"), fr.rename("r")], axis=1).dropna()
    Z = Z[Z.index >= p["start"]]
    ex = (Z.index >= p["exclude"][0]) & (Z.index <= p["exclude"][1])
    Z = Z[~ex]
    inside = (Z.r.abs() < Z.ovx / 100 / math.sqrt(12)).astype(float)
    ev = mean_evidence(r, inside, p["fair"], 21, 21, measured_at, "share")
    ev["realised_over_implied_median"] = L._f((Z.r.abs() / (Z.ovx / 100 / math.sqrt(12))).median())
    ev["inside_share"] = L._f(inside.mean())
    return {r["id"]: ev}


def measure_xs(inp, measured_at) -> dict:
    out = {}
    M = {}
    for root, r in inp["ret"].items():
        g = np.log1p(r).groupby(r.index.to_period("M"))
        m = np.expm1(g.sum()).where(g.count() >= 10)
        M[root] = m
    M = pd.DataFrame(M).sort_index()
    # momentum
    r = RULE["cm_xs_mom"]
    p = r["params"]
    Mm = M[p["roots"]]
    form = np.expm1(np.log1p(Mm).rolling(11, min_periods=11).sum().shift(1))  # months t-11..t-1
    fwd = Mm.shift(-1)
    ls = _ls(form, fwd, p["min_roots"])
    ls = ls[ls.index >= pd.Period(p["start"][:7], "M")]
    ls.index = ls.index.to_timestamp("M")
    out[r["id"]] = mean_evidence(r, ls, 0.0, p["block_months"], 1, measured_at, "monthly return")
    # carry
    r = RULE["cm_xs_carry"]
    p = r["params"]
    C = {}
    for root in p["roots"]:
        u1, u2 = inp["lv"][FUT[root][0]], inp["lv"][SECOND[root]]
        j = pd.concat([u1, u2], axis=1, keys=["a", "b"]).dropna()
        j = j[(j.a > 0) & (j.b > 0)]
        c = np.log(j.a / j.b)
        C[root] = c.groupby(c.index.to_period("M")).last()
    C = pd.DataFrame(C).sort_index()
    ls = _ls(C, M[p["roots"]].shift(-1).reindex(C.index), p["min_roots"])
    ls = ls[ls.index >= pd.Period(p["start"][:7], "M")]
    ls.index = ls.index.to_timestamp("M")
    out[r["id"]] = mean_evidence(r, ls, 0.0, p["block_months"], 1, measured_at, "monthly return")
    return out


def _ls(sig: pd.DataFrame, fwd: pd.DataFrame, min_roots: int) -> pd.Series:
    res = {}
    for t in sig.index:
        s, f = sig.loc[t], fwd.loc[t] if t in fwd.index else None
        if f is None:
            continue
        ok = s.notna() & f.notna()
        if ok.sum() < min_roots:
            continue
        s, f = s[ok], f[ok]
        k = max(1, int(len(s) // 3))
        o = s.sort_values()
        res[t] = f[o.index[-k:]].mean() - f[o.index[:k]].mean()
    return pd.Series(res, dtype=float).sort_index()


def _weekly_driver(inp, root):
    return _weekly_log(inp["idx"][root])


def measure_transmission(inp, measured_at, today) -> tuple[dict, list]:
    """Full-sample evidence per basket + trailing-3y rows for the read-through table."""
    ev, rows = {}, []
    lv = inp["lv"]
    for rid in [k for k in RULE if k.startswith("cm_tx_")]:
        r = RULE[rid]
        p = r["params"]
        y = _weekly_log(lv[p["target"]])
        d = _weekly_driver(inp, p["driver"])
        m = _weekly_log(lv[p["market"]]) if p["market"] else None
        st = beta_stats(y[(y.index >= p["start"]) & (y.index <= today)], d, m)
        if st is None:
            continue
        ev[rid] = beta_evidence(r, st, measured_at)
        if p["market"] is None:
            continue
        s3 = trailing_beta(y, d, m, today)
        if s3:
            rows.append({"ticker": p["target"], "label": _target_label(p["target"]), "driver": p["driver"],
                         "market": p["market"], "evidence_id": rid, **s3,
                         "stable": bool(L.halves_agree([st["h1"], st["h2"]], s3["beta"])
                                        and np.sign(st["beta"]) == np.sign(s3["beta"]))})
    return ev, rows


def _target_label(t):
    if t.startswith("B:"):
        return BASKETS[t[2:]][1]
    return {"AMEX:XLE": "XLE (US energy ETF)", "AMEX:GDX": "GDX (gold miners ETF)",
            "NSE:CNXMETAL": "NSE Metal index"}.get(t, t)


def trailing_beta(y, d, m, today, weeks=156, n_boot=L.N_BOOT):
    end = pd.Timestamp(today)
    Z = pd.concat([y.rename("y"), d.rename("d")] + ([m.rename("m")] if m is not None else []), axis=1)
    Z = Z[Z.index <= end].dropna().iloc[-weeks:]
    if len(Z) < int(weeks * 0.8):
        return None
    st = beta_stats(Z.y, Z.d, Z.m if m is not None else None, n_boot=n_boot)
    if st is None:
        return None
    return {"beta": st["beta"], "ci": st["ci"], "p": st["p"], "beta_m": st["beta_m"], "n_weeks": st["n"],
            "sd_d": st["sd_d"], "sd_y": st["sd_y"], "h1_3y": st["h1"], "h2_3y": st["h2"],
            "material": bool(L.materiality(st["beta"] * st["sd_d"], st["sd_y"])), "window": st["span"]}


def last_full_week(today) -> pd.Timestamp:
    """Last Friday whose week is complete on every calendar: the Friday strictly
    before `today` (today's own bar is not final when the job runs)."""
    end = pd.Timestamp(today).normalize() - pd.Timedelta(days=1)
    return end - pd.Timedelta(days=(end.weekday() - 4) % 7)


def owner_universe() -> dict:
    """{ticker: sources} from web/data/watchlists.json (all lists incl. the value
    watchlists WL_15 = Value_Core_BuyReady, WL_16 = Value_Watch_CrashList) and
    the current picks in web/data/picks.json."""
    out = {}
    try:
        w = json.loads((ROOT / "web/data/watchlists.json").read_text())
        for name, tks in (w.get("lists") or {}).items():
            for t in tks:
                out.setdefault(t, set()).add(name)
    except Exception:
        pass
    try:
        p = json.loads((ROOT / "web/data/picks.json").read_text())
        for r in p.get("rows") or []:
            if r.get("symbol") and not r.get("window_closed"):  # current picks only
                out.setdefault(r["symbol"], set()).add("picks")
    except Exception:
        pass
    return {k: sorted(v) for k, v in out.items()}


def measure_owner(inp, today) -> tuple[list, dict]:
    uni = owner_universe()
    mk = {t: market_for(t) for t in uni}
    tick = [t for t, m in mk.items() if m]
    px = read_ohlcv(tick, start="2015-06-01")
    mkts = {m: _weekly_log(inp["lv"][m] if m in inp["lv"] else L.series(m)) for m in set(mk.values()) if m}
    drv = {k: _weekly_driver(inp, k) for k in DRIVERS}
    rows, tested = [], 0
    cutoff = pd.Timestamp(today) - pd.Timedelta(days=400)
    for t in tick:
        if t not in px.columns:
            continue
        s = px[t].dropna()
        if len(s) < 800 or s.index[-1] < cutoff:
            continue
        y = _weekly_log(s)
        m = mkts.get(mk[t])
        if m is None or m.dropna().empty:
            continue
        for k, d in drv.items():
            s3 = trailing_beta(y, d, m, today)
            if not s3:
                continue
            tested += 1
            full = beta_stats(y, d, m, n_boot=200)  # halves only; CI from the 3y bootstrap
            rows.append({"ticker": t, "market": mk[t], "driver": k, "sources": uni[t], **s3,
                         "h1": full["h1"] if full else None, "h2": full["h2"] if full else None,
                         "span_full": full["span"] if full else None})
    q = L.bh_qvalues([r["p"] for r in rows]) if rows else []
    keep = []
    for r, qq in zip(rows, q):
        r["q"] = float(qq)
        ci = r["ci"]
        r["stable"] = bool(r["h1"] is not None and L.halves_agree([r["h1"], r["h2"]], r["beta"]))
        r["pass"] = bool((ci[0] > 0 or ci[1] < 0) and r["stable"] and r["material"] and r["q"] <= L.Q_MAX)
        if r["pass"]:
            keep.append(r)
    # one driver per ticker: the largest standardised exposure
    best = {}
    for r in keep:
        z = abs(r["beta"]) * r["sd_d"] / r["sd_y"]
        if r["ticker"] not in best or z > best[r["ticker"]][0]:
            best[r["ticker"]] = (z, r)
    out = [dict(r, private=True) for _, r in sorted(best.values(), key=lambda x: -x[0])]
    screen = {"universe": len(uni), "with_history": len({r["ticker"] for r in rows}), "tests": tested,
              "passed": len(keep), "tickers_kept": len(out),
              "rule": "trailing 156-week beta after the ticker's own market; kept only if the 95% block-bootstrap CI "
                      "excludes 0, the two halves of its full 2016+ history share the sign, a 1-sigma driver week "
                      "moves it by >= 0.25 sigma of its after-market weekly return (materiality), and BH q <= 0.10 "
                      "across every ticker x driver screened; one driver per ticker (largest standardised beta)",
              "skipped_markets": sorted({t for t, m in mk.items() if not m})[:40]}
    return out, screen


def measure(ctx: dict | None = None) -> dict:
    ctx = dict(ctx or {})
    measured_at = ctx.get("measured_at") or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    today = pd.Timestamp(ctx.get("today") or _dt.date.today())
    inp = load_inputs()
    ev = {}
    wk_end = last_full_week(today)  # drop the week still in progress (partial Fri-Fri bar)
    tx_ev, basket_rows = measure_transmission(inp, measured_at, wk_end)
    ev.update(tx_ev)
    ev.update(measure_events(inp, measured_at))
    ev.update(measure_band(inp, measured_at))
    ev.update(measure_xs(inp, measured_at))
    owner_rows, screen = measure_owner(inp, wk_end)
    ev = {k: L.public_evidence(v) for k, v in ev.items()}
    local = {k: dict(v) for k, v in ev.items()}
    L.apply_bh(local)
    table = {"schema": 1, "face": FACE, "measured_at": measured_at, "n_rules": len(RULES), "week_end": str(wk_end.date()),
             "evidence": ev,
             "face_bh": {k: {"q": v.get("q_bh"), "label": v["label"], "reasons": v.get("reasons")}
                         for k, v in local.items()},
             "transmission": {"baskets": basket_rows, "owner": owner_rows, "owner_screen": screen}}
    tmp = OUT.with_name(OUT.name + ".tmp")
    tmp.write_text(json.dumps(table, indent=1, default=_json_default))
    os.replace(tmp, OUT)
    return ev


def _json_default(o):
    if isinstance(o, (np.floating,)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (pd.Timestamp, _dt.date)):
        return str(o)[:10]
    return str(o)


if __name__ == "__main__":
    import time
    t0 = time.time()
    e = measure({})
    print(f"measured {len(e)} evidence rows in {time.time() - t0:.1f}s -> {OUT}")
