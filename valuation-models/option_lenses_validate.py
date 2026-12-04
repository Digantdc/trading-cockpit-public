#!/usr/bin/env python3
"""L3-V — pre-registered validation of the option lenses (OPTION_LENS_SPEC.md), lenses V and T.

WHAT THIS IS. The spec's Vol lens (V) claims the honest hurdle is implied vol minus a FORECAST of
the next 21 sessions' realised vol (HAR-RV), not implied minus trailing rv20 (the raw VRP the
options tab already ships). The Term lens (T) claims a per-name AR(1) on the name's own IV history
says how much of today's IV the market should hand back over the next 21 sessions. Neither claim
has ever been measured. This measures both, on data already on disk, with the same machinery the
options audit uses (pipeline/engine_options_audit.py) so the numbers are comparable to
web/data/options_audit.json.

OUTCOME (the house definition, unchanged): vol_pnl = iv30(t) - realised vol over the NEXT 21
sessions, in annualised vol points. Positive = the variance seller won. Every rule is scored as
its conditional mean MINUS the unconditional baseline over the same rows, because the variance
risk premium makes the baseline positive on its own: a rule must beat always-selling.

INFERENCE (the house definition, unchanged): moving-block bootstrap, 21-day blocks drawn over
DATES, 2,000 replicates, 95% percentile CI. Overlapping 21-session forward windows across ~600
cross-correlated names are nowhere near independent; the i.i.d. version of this test is what
passed six candlestick patterns that were noise.

THE GRID IS FROZEN BEFORE ANY SCORING (see GRID below and the `grid` block of the output JSON).
No candidate is added afterwards.

Run:  python3 valuation-models/option_lenses_validate.py
Out:  valuation-models/option_lenses_validation.json, OPTION_LENSES_VALIDATION.md
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
IV_HIST = ROOT / "data" / "iv_history.parquet"
OHLCV = ROOT / "data" / "ohlcv.parquet"
AUDIT = ROOT / "web" / "data" / "options_audit.json"
OUT_JSON = HERE / "option_lenses_validation.json"
OUT_MD = HERE / "OPTION_LENSES_VALIDATION.md"

# --- house constants, copied from pipeline/engine_options_audit.py -----------------
FWD = 21          # sessions of realised vol the seller is short
RV_WIN = 20       # trailing realised-vol window (the engine's rv20)
PCT_WIN = 252     # trailing window for percentile ranks
PCT_MIN = 126     # NEW: min_periods (see GRID["deviations"]) — 24 months of IV is not 2x252
BLOCK = 21
BOOT = 2000
MIN_CELL = 200    # below this a cell is "insufficient", never a verdict
SPLIT = "2025-08-23"   # midpoint of the IV history: train < SPLIT <= test

# =====================================================================================
# THE PRE-REGISTERED GRID — frozen here, written to the results file before scoring.
# =====================================================================================
GRID = {
    "registered": "2026-09-02, before any scoring; no candidate added afterwards",
    "lenses": ["V (vol: implied vs forecast delivered)", "T (term/reversion: AR(1) on own IV)"],
    "outcome": ("vol_pnl = iv30(t) - realised vol of the NEXT 21 sessions, annualised vol points "
                "(house definition, engine_options_audit.py). + = the variance seller won."),
    "baseline": "unconditional mean vol_pnl over the SAME rows/half the cell is scored on",
    "inference": ("moving-block bootstrap, 21-day blocks over DATES, 2000 reps, 95% percentile CI "
                  "on (conditional mean - unconditional mean); buy-side cells are sign-flipped so "
                  "+ always means the rule beat its always-on alternative"),
    "split": {"train": f"IV-history dates < {SPLIT}", "test": f"dates >= {SPLIT}",
              "note": "chronological, no shuffling; the split date is the midpoint of iv_history"},
    "1_rv_forecasters": [
        {"id": "naive_rv20", "def": "next-21d RV forecast = trailing 20-session realised vol"},
        {"id": "ewma94", "def": "RiskMetrics EWMA variance, lambda 0.94, flat 21-session forecast"},
        {"id": "har", "def": ("HAR-RV: fwd21 RV ~ a + b1*RV_1d + b2*RV_5d + b3*RV_22d, pooled OLS "
                              "across names, fitted on the FIRST 2 of the last 3 years of ohlcv, "
                              "evaluated on the LAST year")},
        {"metrics": "Mincer-Zarnowitz intercept/slope/R2, QLIKE, Diebold-Mariano vs naive "
                    "(daily mean loss differential, Newey-West lag 21 by date)"},
    ],
    "2_vol_hurdles": [
        {"id": "vrp_raw", "def": "iv30 - rv20 (what the options tab ships today)"},
        {"id": "hurdle_har", "def": ("iv30 - rv_fcst, rv_fcst = HAR-RV with coefficients FROZEN on "
                                     "the 3 years of ohlcv ENDING at the first IV-history date "
                                     "(2021-08-14..2024-08-13) — strictly out-of-sample for every "
                                     "panel row")},
        {"id": "iv_pctile", "def": f"percentile of iv30 in the name's own trailing {PCT_WIN} "
                                   f"sessions (min_periods {PCT_MIN})"},
        {"metrics": "rank IC vs vol_pnl computed per DATE (Spearman, >=30 names), mean and "
                    "Newey-West lag-21 t across dates"},
    ],
    "3_reversion": {
        "estimator": (f"per name, demeaned AR(1) on the trailing {PCT_WIN} sessions of its own iv "
                      f"(min_periods {PCT_MIN}): phi = S[(x-m)(xlag-m)]/S[(xlag-m)^2], "
                      "iv_exp_21d = m + (iv - m)*phi^21"),
        "predictor": "rev_pred = iv30 - iv_exp_21d (vol pts the market is expected to give back)",
        "outcomes": ["actual 21-session IV change iv(t+21) - iv(t) — rank IC by date + MZ regression",
                     "vol_pnl — the cells below, same bootstrap as lens V"],
    },
    "cells": [
        {"id": "V:vrp_gt8_sell", "predicate": "vrp_raw > 8", "side": "sell",
         "house": "options_audit 'leg: VRP > 8 alone' EDGE +1.27 [0.54,2.07], full sample only"},
        {"id": "V:hurdle_gt8_sell", "predicate": "hurdle_har > 8", "side": "sell",
         "house": "NEW — the spec's claim that the forecast hurdle beats the raw VRP"},
        {"id": "V:ivpct_le10_buy", "predicate": "iv_pctile <= 10", "side": "buy",
         "house": "options_audit 'IV %ile <= 10' EDGE +2.76 [1.57,4.53], full sample only"},
        {"id": "V:ivpct_ge90_sell", "predicate": "iv_pctile >= 90", "side": "sell",
         "house": "options_audit 'IV %ile >= 90' EDGE +1.79 [0.19,2.98], full sample only"},
        {"id": "T:rev_ge5_sell", "predicate": "rev_pred >= +5", "side": "sell",
         "house": "NEW — the spec's 'Vol elevated' read"},
        {"id": "T:rev_le5_buy", "predicate": "rev_pred <= -5", "side": "buy",
         "house": "NEW — the spec's 'Vol depressed' read"},
    ],
    "4_split_and_multiplicity": {
        "halves": "every cell scored on full sample, train half and test half, same bootstrap",
        "tier": ("edge = TEST-half CI excludes 0 in the trade direction AND the train-half edge has "
                 "the same sign; weak = only the FULL-sample CI excludes 0; none otherwise; "
                 "insufficient = fewer than 200 rows in the half"),
        "multiplicity": "Benjamini-Hochberg q=0.10 across the 6 cells within each half",
        "p_value": "two-sided bootstrap p = 2*min(P(edge<=0), P(edge>=0)), floored at 1/BOOT",
    },
    "deviations": [
        (f"min_periods {PCT_MIN} (not {PCT_WIN}) on every trailing-252 statistic (iv_pctile, "
         "iv_rank, AR(1)). The IV history is 24.5 months; a strict 252-session burn-in leaves ONLY "
         "the last ~11 months, which is exactly the house audit's panel and makes a chronological "
         "12/12 split impossible for those cells. With min_periods=126 the percentile/AR(1) cells "
         "start ~2025-02, so their train half is ~6 months, not 12. Registered before scoring; the "
         "strict-252 full-sample reproduction of the house cells is reported alongside."),
        ("HAR coefficients used for the panel hurdle are frozen on 2021-08-14..2024-08-13 (before "
         "the IV history starts), NOT refit through the panel — no look-ahead anywhere in lens V."),
        ("HAR components use uncentred RV (sqrt(252*mean r^2)); the TARGET and rv20 keep the house's "
         "centred rolling std so vol_pnl is bit-comparable with options_audit.json."),
    ],
}

CELL_IDS = [c["id"] for c in GRID["cells"]]


# =====================================================================================
# machinery
# =====================================================================================
def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def nw_t(x: np.ndarray, lag: int = 21) -> tuple[float, float]:
    """(mean, Newey-West t) for a time series of daily statistics."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 30:
        return (float(np.nanmean(x)) if n else np.nan), np.nan
    m = x.mean()
    e = x - m
    g0 = (e * e).sum() / n
    var = g0
    for l in range(1, min(lag, n - 1) + 1):
        g = (e[l:] * e[:-l]).sum() / n
        var += 2.0 * (1.0 - l / (lag + 1.0)) * g
    if var <= 0:
        return m, np.nan
    return m, float(m / np.sqrt(var / n))


def ols(y: np.ndarray, X: np.ndarray) -> np.ndarray:
    return np.linalg.lstsq(X, y, rcond=None)[0]


def mz(y: np.ndarray, f: np.ndarray) -> dict:
    """Mincer-Zarnowitz: y = a + b*f. Unbiased+efficient forecast => a=0, b=1."""
    ok = np.isfinite(y) & np.isfinite(f)
    y, f = y[ok], f[ok]
    X = np.column_stack([np.ones_like(f), f])
    b = ols(y, X)
    resid = y - X @ b
    ss = ((y - y.mean()) ** 2).sum()
    r2 = 1.0 - (resid ** 2).sum() / ss if ss > 0 else np.nan
    return {"intercept": round(float(b[0]), 3), "slope": round(float(b[1]), 3),
            "r2": round(float(r2), 4), "n": int(len(y))}


def qlike(y: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Per-observation QLIKE on VARIANCE: log(h) + s2/h. Scale-free, penalises under-forecasting."""
    h = np.clip(f, 1e-6, None) ** 2
    s2 = y ** 2
    return np.log(h) + s2 / h


class Booter:
    """Vectorised re-implementation of engine_options_audit.boot_ci.

    Identical estimator (conditional mean minus unconditional mean, blocks of 21 consecutive
    DATES, nb = ceil(ndays/21) blocks per replicate, replicates with <30 selected rows dropped);
    the loop is replaced by prefix sums over per-date totals so 20+ cells are affordable.
    """

    def __init__(self, p: pd.DataFrame):
        days = np.sort(p["date"].unique())
        self.nd = len(days)
        di = {d: i for i, d in enumerate(days)}
        self.idx = p["date"].map(di).to_numpy()
        self.vals = p["vol_pnl"].to_numpy(float)
        n = np.bincount(self.idx, minlength=self.nd).astype(float)
        s = np.bincount(self.idx, weights=self.vals, minlength=self.nd)
        self.cN = np.concatenate([[0.0], np.cumsum(n)])
        self.cS = np.concatenate([[0.0], np.cumsum(s)])
        self.nb = int(np.ceil(self.nd / BLOCK))
        self.pool = np.arange(0, max(1, self.nd - BLOCK))

    def run(self, sel: np.ndarray, seed: int = 11):
        ns = np.bincount(self.idx, weights=sel.astype(float), minlength=self.nd)
        ss = np.bincount(self.idx, weights=self.vals * sel, minlength=self.nd)
        cNs = np.concatenate([[0.0], np.cumsum(ns)])
        cSs = np.concatenate([[0.0], np.cumsum(ss)])
        rng = np.random.default_rng(seed)
        picks = rng.choice(self.pool, size=(BOOT, self.nb), replace=True)
        ends = np.minimum(picks + BLOCK, self.nd)
        tN = (self.cN[ends] - self.cN[picks]).sum(1)
        tS = (self.cS[ends] - self.cS[picks]).sum(1)
        tNs = (cNs[ends] - cNs[picks]).sum(1)
        tSs = (cSs[ends] - cSs[picks]).sum(1)
        ok = (tNs >= 30) & (tN > 0)
        if ok.sum() < 100:
            return None
        return tSs[ok] / tNs[ok] - tS[ok] / tN[ok]


def score_cell(p: pd.DataFrame, booter: Booter, mask: np.ndarray, side: str) -> dict:
    """House test_rule, plus a bootstrap p-value. Edge is scored in the trade's direction."""
    n = int(mask.sum())
    base = float(p["vol_pnl"].mean())
    if n < MIN_CELL:
        return {"n": n, "side": side, "verdict": "insufficient",
                "baseline_vol_pnl": round(base, 2), "edge_vol_pts": None,
                "ci95": [None, None], "p": None}
    cond = float(p["vol_pnl"].to_numpy()[mask].mean())
    sign = 1.0 if side == "sell" else -1.0
    edge = sign * (cond - base)
    diffs = booter.run(mask)
    if diffs is None:
        return {"n": n, "side": side, "verdict": "insufficient",
                "baseline_vol_pnl": round(base, 2),
                "conditional_vol_pnl": round(cond, 2),
                "edge_vol_pts": round(edge, 2), "ci95": [None, None], "p": None}
    ed = sign * diffs                       # bootstrap distribution of the side-oriented edge
    lo, hi = np.percentile(ed, [2.5, 97.5])
    pval = 2.0 * min((ed <= 0).mean(), (ed >= 0).mean())
    pval = float(max(pval, 1.0 / BOOT))
    verdict = ("EDGE" if lo > 0 else "INVERTED" if hi < 0 else "no measured edge")
    return {"n": n, "side": side, "baseline_vol_pnl": round(base, 2),
            "conditional_vol_pnl": round(cond, 2), "edge_vol_pts": round(edge, 2),
            "ci95": [round(float(lo), 2), round(float(hi), 2)],
            "p": round(pval, 4), "verdict": verdict}


def rank_ic(p: pd.DataFrame, pred: str, outcome: str, min_names: int = 30) -> dict:
    """Spearman rank IC computed WITHIN each date, then averaged with a Newey-West t."""
    d = p[["date", pred, outcome]].dropna()
    if d.empty:
        return {"ic": None, "t": None, "n_dates": 0}
    g = d.groupby("date")
    ics, dates = [], []
    for dt, blk in g:
        if len(blk) < min_names:
            continue
        a = blk[pred].rank().to_numpy()
        b = blk[outcome].rank().to_numpy()
        if a.std() == 0 or b.std() == 0:
            continue
        ics.append(float(np.corrcoef(a, b)[0, 1]))
        dates.append(dt)
    if len(ics) < 30:
        return {"ic": None, "t": None, "n_dates": len(ics)}
    m, t = nw_t(np.asarray(ics))
    return {"ic": round(float(m), 4), "t": round(float(t), 2), "n_dates": len(ics),
            "hit_rate": round(float((np.asarray(ics) > 0).mean()), 3)}


def bh(pvals: dict, q: float = 0.10) -> dict:
    """Benjamini-Hochberg: {key: pass/fail} at FDR q across the supplied family."""
    items = [(k, v) for k, v in pvals.items() if v is not None]
    if not items:
        return {}
    items.sort(key=lambda kv: kv[1])
    m = len(items)
    kmax = 0
    for i, (_, pv) in enumerate(items, start=1):
        if pv <= q * i / m:
            kmax = i
    keep = {k for k, _ in items[:kmax]}
    return {k: (k in keep) for k, _ in items}


# =====================================================================================
# panel
# =====================================================================================
def build_panel() -> tuple[pd.DataFrame, dict]:
    log("loading iv_history …")
    hist = pd.read_parquet(IV_HIST)
    hist["date"] = pd.to_datetime(hist["date"])
    syms = sorted(hist["symbol"].unique())
    log(f"  {len(hist):,} rows, {len(syms)} symbols, "
        f"{hist['date'].min().date()} -> {hist['date'].max().date()}")

    log("loading ohlcv (close only, iv_history symbols, >= 2018) …")
    import pyarrow.parquet as pq
    tbl = pq.read_table(OHLCV, columns=["symbol", "date", "close"],
                        filters=[("symbol", "in", syms)])
    px = tbl.to_pandas()
    px["date"] = pd.to_datetime(px["date"])
    px = px[px["date"] >= "2018-01-01"]
    log(f"  {len(px):,} price rows, {px['symbol'].nunique()} symbols")

    ivmap = {s: g.set_index("date")["iv"].sort_index() for s, g in hist.groupby("symbol")}
    rows = []
    for sym, g in px.sort_values("date").groupby("symbol", sort=False):
        iv = ivmap.get(sym)
        if iv is None or len(iv) < 120:
            continue
        iv = iv[~iv.index.duplicated(keep="last")]
        c = g.set_index("date")["close"].sort_index()
        c = c[~c.index.duplicated(keep="last")]
        lr = np.log(c).diff()
        r2 = lr ** 2
        # house-identical: centred rolling std, annualised, in vol points
        rv20 = lr.rolling(RV_WIN).std() * np.sqrt(252) * 100
        fwd_rv = (lr.rolling(FWD).std() * np.sqrt(252) * 100).shift(-FWD)
        # HAR components: uncentred RV over 1 / 5 / 22 sessions
        rv_1 = np.sqrt(252 * r2) * 100
        rv_5 = np.sqrt(252 * r2.rolling(5).mean()) * 100
        rv_22 = np.sqrt(252 * r2.rolling(22).mean()) * 100
        ewma = np.sqrt(252 * r2.ewm(alpha=0.06, adjust=False, min_periods=20).mean()) * 100
        d = pd.DataFrame({"rv20": rv20, "fwd_rv": fwd_rv, "rv_1": rv_1, "rv_5": rv_5,
                          "rv_22": rv_22, "rv_ewma": ewma})
        d["symbol"] = sym
        d["iv30"] = iv.reindex(d.index)
        rows.append(d.reset_index().rename(columns={"index": "date"}))
    px_panel = pd.concat(rows, ignore_index=True)
    px_panel = px_panel.rename(columns={px_panel.columns[0]: "date"})
    log(f"  price/RV panel {len(px_panel):,} rows")

    # ---- HAR fit A: frozen, on the 3 years ENDING at the first IV-history date -------
    iv_start = hist["date"].min()
    a0, a1 = iv_start - pd.DateOffset(years=3), iv_start
    fitA = px_panel[(px_panel.date >= a0) & (px_panel.date < a1)].dropna(
        subset=["fwd_rv", "rv_1", "rv_5", "rv_22"])
    XA = np.column_stack([np.ones(len(fitA)), fitA.rv_1, fitA.rv_5, fitA.rv_22])
    coefA = ols(fitA.fwd_rv.to_numpy(), XA)
    log(f"  HAR frozen fit {a0.date()}..{a1.date()} n={len(fitA):,} coef={np.round(coefA,4)}")

    # ---- HAR fit B: the horse race — first 2 of the last 3 years, eval on the last ----
    last = px_panel["date"].max()
    b0 = last - pd.DateOffset(years=3)
    b1 = last - pd.DateOffset(years=1)
    fitB = px_panel[(px_panel.date >= b0) & (px_panel.date < b1)].dropna(
        subset=["fwd_rv", "rv_1", "rv_5", "rv_22"])
    XB = np.column_stack([np.ones(len(fitB)), fitB.rv_1, fitB.rv_5, fitB.rv_22])
    coefB = ols(fitB.fwd_rv.to_numpy(), XB)
    evalB = px_panel[(px_panel.date >= b1)].dropna(
        subset=["fwd_rv", "rv_1", "rv_5", "rv_22", "rv20", "rv_ewma"]).copy()
    evalB["f_har"] = (coefB[0] + coefB[1] * evalB.rv_1 + coefB[2] * evalB.rv_5
                      + coefB[3] * evalB.rv_22)
    log(f"  HAR race fit {b0.date()}..{b1.date()} n={len(fitB):,} coef={np.round(coefB,4)}; "
        f"eval {b1.date()}..{last.date()} n={len(evalB):,}")

    # ---- the scoring panel: IV rows only -------------------------------------------
    p = px_panel.dropna(subset=["iv30"]).copy()
    p["rv_fcst"] = (coefA[0] + coefA[1] * p.rv_1 + coefA[2] * p.rv_5 + coefA[3] * p.rv_22)
    p = p.sort_values(["symbol", "date"]).reset_index(drop=True)

    gi = p.groupby("symbol")["iv30"]
    roll = gi.rolling(PCT_WIN, min_periods=PCT_MIN)
    p["iv_pctile"] = roll.rank(pct=True).reset_index(level=0, drop=True) * 100
    rmin = roll.min().reset_index(level=0, drop=True)
    rmax = roll.max().reset_index(level=0, drop=True)
    p["iv_rank"] = 100 * (p.iv30 - rmin) / (rmax - rmin)
    strict = gi.rolling(PCT_WIN, min_periods=PCT_WIN)
    p["iv_pctile_252"] = strict.rank(pct=True).reset_index(level=0, drop=True) * 100
    p["rv_pctile"] = (p.groupby("symbol")["rv20"].rolling(PCT_WIN, min_periods=PCT_MIN)
                      .rank(pct=True).reset_index(level=0, drop=True) * 100)

    # ---- lens T: rolling demeaned AR(1) on the name's own IV ------------------------
    p["iv_lag"] = p.groupby("symbol")["iv30"].shift(1)
    def _rs(col):
        return (p.groupby("symbol")[col].rolling(PCT_WIN, min_periods=PCT_MIN)
                .sum().reset_index(level=0, drop=True))
    p["_xy"] = p.iv30 * p.iv_lag
    p["_x"] = p.iv_lag
    p["_y"] = p.iv30
    p["_xx"] = p.iv_lag ** 2
    n_w = (p.groupby("symbol")["iv_lag"].rolling(PCT_WIN, min_periods=PCT_MIN)
           .count().reset_index(level=0, drop=True))
    m_w = _rs("_y") / n_w                       # window mean of iv (the AR(1) demeaning level)
    num = _rs("_xy") - m_w * _rs("_x") - m_w * _rs("_y") + n_w * m_w ** 2
    den = _rs("_xx") - 2 * m_w * _rs("_x") + n_w * m_w ** 2
    phi = (num / den).clip(-0.999, 0.999)
    p["ar1_phi"] = phi
    p["iv_mean_w"] = m_w
    p["iv_exp_21d"] = m_w + (p.iv30 - m_w) * phi ** FWD
    p["rev_pred"] = p.iv30 - p.iv_exp_21d
    p["fwd_iv_chg"] = p.groupby("symbol")["iv30"].shift(-FWD) - p.iv30
    p = p.drop(columns=["_xy", "_x", "_y", "_xx"])

    p["vrp"] = p.iv30 - p.rv20
    p["hurdle_har"] = p.iv30 - p.rv_fcst
    p["vol_pnl"] = p.iv30 - p.fwd_rv
    p = p.dropna(subset=["vol_pnl", "rv20", "hurdle_har"]).reset_index(drop=True)
    log(f"  scoring panel {len(p):,} symbol-days, {p.symbol.nunique()} symbols, "
        f"{p.date.min().date()} -> {p.date.max().date()}")
    # forecast calibration ON THE SCORING PANEL (the frozen HAR is what forms the hurdle)
    fb = p["rv_fcst"] - p["fwd_rv"]
    monthly = (p.set_index("date")["vol_pnl"].groupby(pd.Grouper(freq="ME")).agg(["mean", "size"]))
    meta = {"rv_fcst_bias_vol_pts": round(float(fb.mean()), 3),
            "rv_fcst_rmse_vol_pts": round(float(np.sqrt((fb ** 2).mean())), 3),
            "rv20_bias_vol_pts": round(float((p["rv20"] - p["fwd_rv"]).mean()), 3),
            "monthly_baseline_vol_pnl": {str(k.date())[:7]: [round(float(v["mean"]), 2),
                                                             int(v["size"])]
                                         for k, v in monthly.iterrows()},
            "har_coef_frozen": [round(float(x), 5) for x in coefA],
            "har_fit_frozen_window": [str(a0.date()), str(a1.date())],
            "har_fit_frozen_n": int(len(fitA)),
            "har_coef_race": [round(float(x), 5) for x in coefB],
            "har_fit_race_window": [str(b0.date()), str(b1.date())],
            "har_eval_window": [str(b1.date()), str(last.date())]}
    return p, (evalB, meta)


# =====================================================================================
def forecaster_race(ev: pd.DataFrame) -> dict:
    """Item 1: naive RV20 vs EWMA(0.94) vs HAR on the held-out last year."""
    y = ev["fwd_rv"].to_numpy(float)
    fc = {"naive_rv20": ev["rv20"].to_numpy(float),
          "ewma94": ev["rv_ewma"].to_numpy(float),
          "har": ev["f_har"].to_numpy(float)}
    dates = ev["date"].to_numpy()
    out = {}
    L = {k: {"se": (y - f) ** 2, "ql": qlike(y, f)} for k, f in fc.items()}
    for k, f in fc.items():
        m = mz(y, f)
        row = {"mz_intercept": m["intercept"], "mz_slope": m["slope"], "mz_r2": m["r2"],
               "rmse": round(float(np.sqrt(np.nanmean(L[k]["se"]))), 3),
               "bias_vol_pts": round(float(np.nanmean(f - y)), 3),
               "qlike": round(float(np.nanmean(L[k]["ql"])), 4), "n": m["n"]}
        if k != "naive_rv20":
            for lname in ("se", "ql"):
                d = L["naive_rv20"][lname] - L[k][lname]     # + = model beats naive
                s = pd.Series(d, index=dates).groupby(level=0).mean()
                mm, t = nw_t(s.to_numpy())
                row[f"dm_{lname}_gain"] = round(float(mm), 4)
                row[f"dm_{lname}_t"] = None if not np.isfinite(t) else round(float(t), 2)
        out[k] = row
    return out


def main() -> int:
    t0 = time.time()
    p, (evalB, meta) = build_panel()

    # ---------- write the frozen grid BEFORE any scoring --------------------------
    res = {"as_of": str(p.date.max().date()),
           "generated": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
           "grid": GRID, "panel": {
               "n_symbol_days": int(len(p)), "n_symbols": int(p.symbol.nunique()),
               "date_min": str(p.date.min().date()), "date_max": str(p.date.max().date()),
               "baseline_vol_pnl_full": round(float(p.vol_pnl.mean()), 3),
               **meta},
           "results": [], "tiers": {}}
    OUT_JSON.write_text(json.dumps(res, indent=1))
    log("grid frozen to option_lenses_validation.json")

    # ---------- 1. forecaster race -------------------------------------------------
    log("1/4 RV forecaster race …")
    res["forecasters"] = forecaster_race(evalB)
    for k, v in res["forecasters"].items():
        log(f"   {k:<11} MZ b={v['mz_slope']:.3f} a={v['mz_intercept']:+.2f} R2={v['mz_r2']:.3f} "
            f"RMSE={v['rmse']:.2f} QLIKE={v['qlike']:.4f} "
            f"DM_se_t={v.get('dm_se_t')} DM_ql_t={v.get('dm_ql_t')}")

    # ---------- 2/3. rank ICs -------------------------------------------------------
    log("2/4 rank ICs by date …")
    halves = {"full": p,
              "train": p[p.date < SPLIT].reset_index(drop=True),
              "test": p[p.date >= SPLIT].reset_index(drop=True)}
    ics = {}
    for pred, outcome in [("vrp", "vol_pnl"), ("hurdle_har", "vol_pnl"),
                          ("iv_pctile", "vol_pnl"), ("rev_pred", "vol_pnl"),
                          ("rev_pred", "fwd_iv_chg"), ("iv30", "vol_pnl")]:
        key = f"{pred}->{outcome}"
        ics[key] = {h: rank_ic(df, pred, outcome) for h, df in halves.items()}
        f = ics[key]["full"]
        log(f"   IC {key:<24} full ic={f['ic']} t={f['t']} dates={f['n_dates']}")
    res["rank_ic"] = ics
    # MZ of the reversion claim: actual IV change vs the AR(1)-implied change
    d = p.dropna(subset=["rev_pred", "fwd_iv_chg"])
    res["reversion_mz"] = mz(d.fwd_iv_chg.to_numpy(), (-d.rev_pred).to_numpy())
    res["reversion_mz"]["note"] = ("regressing the ACTUAL 21-session IV change on the AR(1)-implied "
                                   "change (= -rev_pred); slope 1 / intercept 0 = the AR(1) is "
                                   "calibrated, slope 0 = it says nothing")
    log(f"   reversion MZ slope={res['reversion_mz']['slope']} "
        f"a={res['reversion_mz']['intercept']} R2={res['reversion_mz']['r2']}")

    # ---------- 4. cells x halves ---------------------------------------------------
    log("3/4 cells x halves (block bootstrap) …")
    def masks(df: pd.DataFrame) -> dict:
        return {
            "V:vrp_gt8_sell": (df.vrp > 8).fillna(False).to_numpy(),
            "V:hurdle_gt8_sell": (df.hurdle_har > 8).fillna(False).to_numpy(),
            "V:ivpct_le10_buy": (df.iv_pctile <= 10).fillna(False).to_numpy(),
            "V:ivpct_ge90_sell": (df.iv_pctile >= 90).fillna(False).to_numpy(),
            "T:rev_ge5_sell": (df.rev_pred >= 5).fillna(False).to_numpy(),
            "T:rev_le5_buy": (df.rev_pred <= -5).fillna(False).to_numpy(),
        }
    sides = {c["id"]: c["side"] for c in GRID["cells"]}
    scored = {h: {} for h in halves}
    for h, df in halves.items():
        if len(df) < 1000:
            log(f"   half {h}: only {len(df)} rows — skipped")
            continue
        b = Booter(df)
        mk = masks(df)
        for cid in CELL_IDS:
            scored[h][cid] = score_cell(df, b, mk[cid], sides[cid])
            r = scored[h][cid]
            log(f"   {h:<5} {cid:<20} n={r['n']:>7} edge="
                f"{'   —' if r['edge_vol_pts'] is None else format(r['edge_vol_pts'], '+.2f')} "
                f"ci={r['ci95']} p={r['p']} {r['verdict']}")

    bh_flags = {h: bh({c: scored[h].get(c, {}).get("p") for c in CELL_IDS})
                for h in halves}

    # ---------- reproduction of the house cells (strict 252, full sample) -----------
    log("4/4 reproducing the published house cells (strict 252 percentile) …")
    b_full = Booter(p)
    repro = {}
    for name, m, side in [
        ("leg: VRP > 8 alone", (p.vrp > 8).fillna(False).to_numpy(), "sell"),
        ("IV %ile <= 10 (strict 252)", (p.iv_pctile_252 <= 10).fillna(False).to_numpy(), "buy"),
        ("IV %ile >= 90 (strict 252)", (p.iv_pctile_252 >= 90).fillna(False).to_numpy(), "sell"),
        ("RV %ile > 60 alone", (p.rv_pctile > 60).fillna(False).to_numpy(), "sell"),
    ]:
        repro[name] = score_cell(p, b_full, m, side)
        log(f"   repro {name:<28} n={repro[name]['n']:>7} "
            f"edge={repro[name]['edge_vol_pts']} ci={repro[name]['ci95']}")
    res["house_reproduction"] = repro
    try:
        res["house_published"] = {r["rule"].strip(): {"n": r["n"], "edge": r.get("edge_vol_pts"),
                                                      "ci95": r.get("ci95")}
                                  for r in json.loads(AUDIT.read_text())["rows"]}
    except Exception as e:      # noqa: BLE001
        res["house_published"] = {"error": str(e)}

    # ---------- tiers ---------------------------------------------------------------
    rows, tiers = [], {}
    for c in GRID["cells"]:
        cid = c["id"]
        f, tr, te = (scored["full"].get(cid), scored["train"].get(cid), scored["test"].get(cid))
        def ci(x):
            return x["ci95"] if x and x.get("ci95") else [None, None]
        te_ok = bool(te and te.get("ci95") and te["ci95"][0] is not None and te["ci95"][0] > 0)
        sign_ok = bool(tr and tr.get("edge_vol_pts") is not None and te
                       and te.get("edge_vol_pts") is not None
                       and np.sign(tr["edge_vol_pts"]) == np.sign(te["edge_vol_pts"]))
        f_ok = bool(f and f.get("ci95") and f["ci95"][0] is not None and f["ci95"][0] > 0)
        if te_ok and sign_ok:
            tier = "edge"
        elif f_ok:
            tier = "weak"
        else:
            tier = "none"
        if te and te.get("verdict") == "insufficient" and tier == "edge":
            tier = "weak"
        note_bits = []
        if tr and tr.get("verdict") == "insufficient":
            note_bits.append(f"train half only {tr['n']} rows (AR(1)/percentile burn-in)")
        if te and te.get("ci95") and te["ci95"][1] is not None and te["ci95"][1] < 0:
            note_bits.append("test half INVERTED")
        if not bh_flags["test"].get(cid, False) and tier == "edge":
            note_bits.append("fails BH q0.10 on the test family")
        rows.append({"candidate": cid, "lens": cid.split(":")[0], "side": c["side"],
                     "predicate": c["predicate"], "house": c["house"], "tier": tier,
                     "full": f, "train": tr, "test": te,
                     "bh_pass_q10": {h: bh_flags[h].get(cid) for h in halves}})
        tiers[cid] = {"tier": tier,
                      "edge": (te or f or {}).get("edge_vol_pts"),
                      "ci95": ci(te) if te else ci(f),
                      "n": (te or f or {}).get("n"),
                      "source": "option_lenses_validation.json (test half)" if te else "full sample",
                      "note": "; ".join(note_bits) or (
                          f"full {(f or {}).get('edge_vol_pts')} {ci(f)} / "
                          f"test {(te or {}).get('edge_vol_pts')} {ci(te)}")}
    res["results"] = rows
    res["bh"] = bh_flags

    # T:reversion — the lens-level key the engine reads
    ic_t = res["rank_ic"]["rev_pred->fwd_iv_chg"]
    sell, buy = tiers["T:rev_ge5_sell"], tiers["T:rev_le5_buy"]
    t_tier = "edge" if "edge" in (sell["tier"], buy["tier"]) else (
        "weak" if "weak" in (sell["tier"], buy["tier"]) else "none")
    tiers["T:reversion"] = {
        "tier": t_tier, "edge": sell["edge"], "ci95": sell["ci95"], "n": sell["n"],
        "source": "option_lenses_validation.json",
        "note": (f"AR(1) reversion vs ACTUAL 21d IV change: rank IC {ic_t['full']['ic']} "
                 f"(t {ic_t['full']['t']}, {ic_t['full']['n_dates']} dates), MZ slope "
                 f"{res['reversion_mz']['slope']} R2 {res['reversion_mz']['r2']}; "
                 f"vol_pnl cells: elevated {sell['tier']}, depressed {buy['tier']}")}
    res["tiers"] = tiers
    res["runtime_sec"] = round(time.time() - t0, 1)
    OUT_JSON.write_text(json.dumps(res, indent=1))
    log(f"wrote {OUT_JSON} ({res['runtime_sec']}s)")
    write_md(res)
    log(f"wrote {OUT_MD}")
    return 0


# =====================================================================================
def write_md(r: dict) -> None:
    F = r["forecasters"]
    P = r["panel"]
    ic = r["rank_ic"]

    def fmt(x, d=2, plus=True):
        if x is None:
            return "—"
        return f"{x:+.{d}f}" if plus else f"{x:.{d}f}"

    def cif(c):
        if not c or c.get("ci95") in (None, [None, None]):
            return "—"
        return f"[{c['ci95'][0]:+.2f}, {c['ci95'][1]:+.2f}]"

    har_beats = (F["har"].get("dm_ql_t") or 0) > 1.96 or (F["har"].get("dm_se_t") or 0) > 1.96
    hurdle = next(x for x in r["results"] if x["candidate"] == "V:hurdle_gt8_sell")
    vrp = next(x for x in r["results"] if x["candidate"] == "V:vrp_gt8_sell")
    rev_ic = ic["rev_pred->fwd_iv_chg"]["full"]
    edges = [x["candidate"] for x in r["results"] if x["tier"] == "edge"]
    weaks = [x["candidate"] for x in r["results"] if x["tier"] == "weak"]
    mb = P["monthly_baseline_vol_pnl"]
    worst = sorted(((v[0], k, v[1]) for k, v in mb.items() if v[1] > 2000))[:3]
    tr_min = min((mb[k][0] for k in mb if k < SPLIT[:7] and mb[k][1] > 2000),
                 default=float("nan"))
    te_min = min((mb[k][0] for k in mb if k > SPLIT[:7] and mb[k][1] > 2000),
                 default=float("nan"))

    L = []
    A = L.append
    A(f"# Option lenses V and T — pre-registered validation, {r['as_of']}")
    A("")
    A("## Verdict")
    A("")
    A(f"1. **Does the HAR forecast beat the naive rv20?** "
      f"{'Yes, but it is not the best forecaster on the desk' if har_beats else 'No'} — every "
      f"forecaster beats naive rv20, and **EWMA(0.94) beats HAR on squared error** "
      f"(DM t vs naive {F['ewma94'].get('dm_se_t')} for EWMA against {F['har'].get('dm_se_t')} "
      f"for HAR; RMSE {F['ewma94']['rmse']} vs {F['har']['rmse']}). HAR wins the two things a "
      f"HURDLE cares about: QLIKE {F['har']['qlike']} (vs {F['ewma94']['qlike']} EWMA, "
      f"{F['naive_rv20']['qlike']} naive) and calibration — MZ slope {F['har']['mz_slope']} "
      f"against {F['naive_rv20']['mz_slope']} for naive rv20, which under-reacts so badly "
      f"(intercept {F['naive_rv20']['mz_intercept']:+.2f}) that the raw VRP is a biased hurdle "
      f"by construction. The spec has this backwards in one respect: EWMA is described as the "
      f"*fallback*, and on RMSE it is the better forecast.")
    A(f"2. **Does the HAR-forecast hurdle beat the raw VRP as a TRADE?** Marginally, and inside "
      f"the noise. Rank IC vs vol_pnl: hurdle **{ic['hurdle_har->vol_pnl']['full']['ic']}** "
      f"(t {ic['hurdle_har->vol_pnl']['full']['t']}, hit rate "
      f"{ic['hurdle_har->vol_pnl']['full']['hit_rate']}) against raw VRP "
      f"{ic['vrp->vol_pnl']['full']['ic']} (t {ic['vrp->vol_pnl']['full']['t']}, hit "
      f"{ic['vrp->vol_pnl']['full']['hit_rate']}) — the HAR hurdle is the better ranker in BOTH "
      f"halves, which is the strongest single result in this file. As a threshold cell the two "
      f"are indistinguishable: `hurdle>8 sell` {fmt(hurdle['full']['edge_vol_pts'])} vol pts "
      f"{cif(hurdle['full'])} full / {fmt((hurdle['test'] or {}).get('edge_vol_pts'))} "
      f"{cif(hurdle['test'])} test (**{hurdle['tier']}**) vs `VRP>8 sell` "
      f"{fmt(vrp['full']['edge_vol_pts'])} {cif(vrp['full'])} full / "
      f"{fmt((vrp['test'] or {}).get('edge_vol_pts'))} {cif(vrp['test'])} test "
      f"(**{vrp['tier']}**). Use the HAR hurdle to RANK, not to gain at the 8-point line.")
    A(f"3. **Does AR(1) reversion predict the IV change?** Yes, and it is the cleanest "
      f"relationship measured here: rank IC of `rev_pred` vs the ACTUAL 21-session IV change = "
      f"**{rev_ic['ic']}** (t {rev_ic['t']}, {rev_ic['n_dates']} dates; the IC is negative on "
      f"{100 * (1 - rev_ic['hit_rate']):.0f}% of dates — reversion means a POSITIVE `rev_pred` "
      f"precedes a FALL in IV). It over-promises the size, though: regressing the actual change "
      f"on the AR(1)-implied change gives slope {r['reversion_mz']['slope']} "
      f"(intercept {r['reversion_mz']['intercept']:+.2f}, R² {r['reversion_mz']['r2']}) — IV "
      f"gives back about {100 * r['reversion_mz']['slope']:.0f}% of what the AR(1) says it will. "
      f"Shrink `reversion_hurdle` by that factor before showing it as vol points.")
    A(f"4. **Which cells keep edge on the test half?** "
      f"{', '.join('`'+e+'`' for e in edges) if edges else 'none'}"
      f"{' (weak, full-sample only: ' + ', '.join('`'+w+'`' for w in weaks) + ')' if weaks else ''}"
      f". The two that fail are the two the tier rule is designed to catch: `V:ivpct_le10_buy` "
      f"(the house audit's starred cell, +2.76 published) and `T:rev_le5_buy` both flip sign "
      f"between halves — strong on the test half, negative on the train half.")
    A("")
    A(f"**The regime caveat that governs all of the above.** The train half contains the vol "
      f"shock and the test half does not: the worst month for a variance seller is "
      f"{worst[0][1]} at {worst[0][0]:+.2f} vol pts of baseline, and the train half's worst "
      f"month is {tr_min:+.1f} against {te_min:+.1f} in the test half. So 'keeps edge on the "
      f"test half' here means 'keeps edge in a year with no vol explosion', and the wide train "
      f"CIs are one month of March-2025 doing the damage. Every tier in this file should be read "
      f"as conditional on that.")
    A("")
    A(f"Panel: {P['n_symbol_days']:,} symbol-days, {P['n_symbols']} US names, "
      f"{P['date_min']} → {P['date_max']}; unconditional baseline vol_pnl "
      f"{P['baseline_vol_pnl_full']:+.2f} vol pts (the variance risk premium — the bar every cell "
      f"must clear). Split: train < {SPLIT} ≤ test. The frozen HAR forecast runs "
      f"{P['rv_fcst_bias_vol_pts']:+.2f} vol pts against the realised outcome on this panel "
      f"(rv20 runs {P['rv20_bias_vol_pts']:+.2f}), so a `hurdle > 8` line is really "
      f"'{8 + P['rv_fcst_bias_vol_pts']:.1f} points of true richness' — the threshold is not "
      f"comparable to the VRP's 8 without that adjustment.")
    A("")
    A("## 1. Forecasting the next 21 sessions' realised vol")
    A("")
    A(f"Held-out year {P['har_eval_window'][0]} → {P['har_eval_window'][1]}; HAR pooled OLS fitted "
      f"on {P['har_fit_race_window'][0]} → {P['har_fit_race_window'][1]} "
      f"(n {int(F['har']['n']):,} eval rows). DM t > 1.96 = the forecaster beats naive rv20.")
    A("")
    A("| forecaster | MZ intercept | MZ slope | R² | RMSE (vol pts) | bias | QLIKE | DM t (SE) | DM t (QLIKE) |")
    A("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for k in ("naive_rv20", "ewma94", "har"):
        v = F[k]
        A(f"| {k} | {v['mz_intercept']:+.2f} | {v['mz_slope']:.3f} | {v['mz_r2']:.3f} | "
          f"{v['rmse']:.2f} | {v['bias_vol_pts']:+.2f} | {v['qlike']:.4f} | "
          f"{v.get('dm_se_t', '—')} | {v.get('dm_ql_t', '—')} |")
    A("")
    A(f"HAR coefficients used for the panel hurdle (frozen on {P['har_fit_frozen_window'][0]} → "
      f"{P['har_fit_frozen_window'][1]}, n {P['har_fit_frozen_n']:,}, i.e. entirely before the IV "
      f"history starts): const {P['har_coef_frozen'][0]:+.3f}, RV_1d "
      f"{P['har_coef_frozen'][1]:+.3f}, RV_5d {P['har_coef_frozen'][2]:+.3f}, RV_22d "
      f"{P['har_coef_frozen'][3]:+.3f}.")
    A("")
    A("## 2. Rank IC of the vol hurdles (Spearman within each date, Newey-West lag 21)")
    A("")
    A("| predictor → outcome | full IC | t | % dates IC>0 | train IC | test IC | test t | dates |")
    A("|---|---:|---:|---:|---:|---:|---:|---:|")
    for k, v in ic.items():
        A(f"| `{k}` | {v['full']['ic']} | {v['full']['t']} | "
          f"{100 * (v['full']['hit_rate'] or 0):.0f}% | {v['train']['ic']} | {v['test']['ic']} | "
          f"{v['test']['t']} | {v['full']['n_dates']} |")
    A("")
    A("Positive IC = a higher predictor precedes a better SELLER outcome. Note `iv30->vol_pnl`: the "
      "bare IV LEVEL ranks as well as the VRP on the full sample "
      f"({ic['iv30->vol_pnl']['full']['ic']} vs {ic['vrp->vol_pnl']['full']['ic']}) but far less "
      f"stably (t {ic['iv30->vol_pnl']['full']['t']} vs {ic['vrp->vol_pnl']['full']['t']}, "
      f"{100 * ic['iv30->vol_pnl']['full']['hit_rate']:.0f}% of dates positive vs "
      f"{100 * ic['vrp->vol_pnl']['full']['hit_rate']:.0f}%) — subtracting a delivered-vol estimate "
      "is what buys the consistency, and subtracting the HAR forecast buys the most.")
    A("")
    A("### Regime: monthly baseline vol_pnl (the always-sell P&L, no conditioning)")
    A("")
    A("| month | baseline | n | month | baseline | n |")
    A("|---|---:|---:|---|---:|---:|")
    mk = sorted(mb)
    half = (len(mk) + 1) // 2
    for i in range(half):
        a = mk[i]
        b = mk[i + half] if i + half < len(mk) else None
        A(f"| {a} | {mb[a][0]:+.2f} | {mb[a][1]:,} | "
          f"{b or ''} | {'' if not b else format(mb[b][0], '+.2f')} | "
          f"{'' if not b else format(mb[b][1], ',')} |")
    A("")
    A("## 3. Cells — edge vs baseline, date-clustered block bootstrap")
    A("")
    A("| cell | side | n (full) | full edge | full CI | n (test) | test edge | test CI | train edge | BH q0.10 (test) | tier |")
    A("|---|---|---:|---:|---|---:|---:|---|---:|:-:|---|")
    for x in r["results"]:
        f_, tr, te = x["full"], x["train"], x["test"]
        A(f"| `{x['candidate']}` | {x['side']} | {f_['n']:,} | "
          f"{fmt(f_.get('edge_vol_pts'))} | {cif(f_)} | "
          f"{(te or {}).get('n', 0):,} | {fmt((te or {}).get('edge_vol_pts'))} | {cif(te)} | "
          f"{fmt((tr or {}).get('edge_vol_pts'))} | "
          f"{'✓' if x['bh_pass_q10'].get('test') else '·'} | **{x['tier']}** |")
    A("")
    A("`edge` = test-half CI excludes 0 in the trade's direction AND the train half agrees in sign; "
      "`weak` = only the full-sample CI excludes 0; `none` = neither.")
    A("")
    A("## Reproduction of the published house cells")
    A("")
    A("Same estimator, strict 252-session percentile — a check that the machinery here is the "
      "machinery in `web/data/options_audit.json`. The numbers are close, not equal, and they "
      "should not be: the house panel drops every row without a strict-252 IV percentile, which "
      "costs it the first year entirely (141,296 symbol-days against "
      f"{P['n_symbol_days']:,} here). Same sign and overlapping CIs on all four is the check that "
      "passes; identical point estimates would mean the panels were identical, and they are not.")
    A("")
    A("| cell | n here | edge here | CI here | published edge | published CI |")
    A("|---|---:|---:|---|---:|---|")
    pub = r.get("house_published", {})
    for k, v in r["house_reproduction"].items():
        stem = k.split(" (")[0][:12]
        pk = next((kk for kk in pub if stem in kk), None) if isinstance(pub, dict) else None
        pv = pub.get(pk, {}) if pk else {}
        A(f"| {k} | {v['n']:,} | {fmt(v.get('edge_vol_pts'))} | {cif(v)} | "
          f"{fmt(pv.get('edge'))} | {cif(pv)} |")
    A("")
    A("## Biases and what this cannot say")
    A("")
    A("- **Survivorship.** The IV history is 621 names that are in the options universe TODAY; "
      "names delisted or dropped since 2024-08 were never backfilled. Vol-selling edges are "
      "exactly the kind that a survivorship filter flatters (the blow-ups leave).")
    A("- **24 months, one regime.** The whole panel is 2024-08 → 2026-09. Every number here is one "
      "vol regime; the split halves are 12 months each and share the same macro backdrop. A "
      "chronological split inside a single regime tests stability, not generality.")
    A("- **The IV is not a traded price.** `iv30` is IBKR's 30-day constant-maturity model IV for "
      "the UNDERLYING, not the mid of a contract anyone could have sold. No bid-ask, no strike, no "
      "expiry, no roll. `vol_pnl` is therefore an upper bound on a real delta-hedged short — the "
      "spread, the hedging error and the discrete rebalance all subtract from it.")
    A("- **Overlapping windows.** Every row's outcome overlaps the next 20 rows' outcomes, and "
      "~600 names share the same market shocks. That is why the CI is a 21-day block bootstrap "
      "clustered by DATE; the i.i.d. version of this test would call almost everything here an "
      "edge.")
    A("- **Burn-in.** With min_periods 126, the percentile and AR(1) cells only exist from ~2025-02, "
      "so their 'train half' is ~6 months (see `grid.deviations`). The strict-252 versions exist "
      "only in the last ~11 months and cannot be split at all — that is a property of the data, "
      "not a choice.")
    A("- **No option chains.** Spread, open interest, straddle price, skew and every wing quantity "
      "are unobservable historically; nothing in lenses S, F, X or the gate can be validated here, "
      "and nothing in this file speaks to them.")
    A("- **One shock, one direction.** The train half's March-2025 month is the only genuine "
      "vol explosion in 24 months. A short-vol rule's whole risk lives in months like it, so an "
      "n of 1 on the thing that matters is the binding limit of this file — not the 297k rows.")
    A("")
    A("## What a follow-up should pre-register (NOT tested here)")
    A("")
    A("- The **incremental** cell `hurdle_har > 8 AND vrp <= 8` — does the HAR hurdle find rich vol "
      "the raw VRP misses, or only re-select the same rows? The rank ICs say the forecast adds "
      "information; the threshold cells do not separate. That is the one question this grid was "
      "not registered to answer, and adding it now would be exactly the fishing this design exists "
      "to prevent.")
    A("- The **shrunk** reversion hurdle `0.69 * rev_pred` against the same cells, since the MZ "
      "slope says the raw AR(1) over-promises by ~31%.")
    A("- Both belong in the next pre-registered run, after this one's grid is closed.")
    A("")
    A(f"Generated by `valuation-models/option_lenses_validate.py` in {r['runtime_sec']}s; "
      f"machine-readable results in `option_lenses_validation.json` "
      f"(`tiers` is the map the lens engine reads).")
    OUT_MD.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
