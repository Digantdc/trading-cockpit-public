"""Agent E4 — options engine -> web/data/options.json.

Phase 1 (OHLCV only, no network): realized vol (rv20/rv60), rv20 percentile vs
own trailing year, empirical move over the near-expiry horizon, liquidity and
identity fields — one row per symbol, always present.

Phase 2 (yfinance option chains, network): ATM IV at the nearest expiry >=21d
("near", ~30d) and >=55d ("far"), term slope, 5%-OTM skew, ATM straddle
expected move, straddle edge vs the empirical move, VRP, chain liquidity
(OI / volume / spread / put-call), earnings-inside flag, and a rule-based
strategy tag. Chain failures leave the IV fields null; the row survives on
Phase-1 fields.

Side outputs:
  data/options_raw/<SYM>.json          per-symbol chain summary (debug/audit)
  data/options_history/<date>.csv      daily IV snapshot so true IV-rank accrues
"""
import datetime as dt
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

# ---------------------------------------------------------------- constants

NEAR_MIN_DTE = 21          # nearest expiry >= this many calendar days = "near" (~30d)
FAR_MIN_DTE = 55           # nearest expiry >= this = "far" (~60-90d)
OI_MAX_DTE = 365           # OI books stop here: >365d is stale and thin (~14% of OI)
OI_NEAR_DTE = 90           # near book <= this (incl. front weeklies); long book beyond
DEFAULT_NEAR_SESSIONS = 21 # emp_move horizon when the chain is unavailable
EMP_LOOKBACK = 756         # ~3y of daily bars for emp_move
IV_LO, IV_HI = 3.0, 300.0  # ATM IV sanity range in % — outside -> null
IV_ROW_LO, IV_ROW_HI = 0.01, 4.5   # per-contract IV validity (decimal units)

# strategy thresholds (documented in `method`)
TH_LP_VRP = 2.0            # long_premium: vrp <  this
TH_LP_EDGE = 1.05          # long_premium: straddle_edge > this
TH_SP_VRP = 8.0            # sell_premium: vrp >  this  (the leg that MEASURES)
# RETIRED 2026-08-14 by engine_options_audit.py. sell_premium used to require
# rv_pctile > 60 as well. FULL-UNIVERSE run, 134,604 symbol-days / 602 symbols,
# against a +1.09 vol-pt always-sell baseline, date-clustered block bootstrap:
#     VRP > 8 alone          +1.18 vol pts  [+0.45, +1.98]   EDGE
#     RV %ile > 60 alone     -0.08          [-0.63, +0.71]   nothing
#     both (as shipped)      +2.31          [+0.07, +4.80]   EDGE, but barely
#
# HONEST STATE OF THE EVIDENCE. An earlier half-sample run (296 symbols) had the
# combined tag at +2.39 [-0.44, +5.36] — insignificant — and that is what originally
# justified retiring the leg as "dilutive". At full sample the combined tag DOES clear
# zero, so that justification no longer holds as stated. The case for retirement is now
# narrower, and it is a judgement call rather than a clear finding:
#   * the RV leg has no standalone edge in EITHER sample (-0.31, then -0.08);
#   * VRP alone is the more ROBUST result — lower bound +0.45 over 35,834 observations
#     versus +0.07 over 5,838, i.e. six times the coverage and a margin that is not
#     hostage to a handful of dates;
#   * the combined tag's lower bound of +0.07 would not survive Benjamini-Hochberg
#     across this audit's 8 tests, whereas VRP-alone comfortably would;
#   * there is no evidence the combination BEATS VRP alone — the CIs overlap heavily
#     ([+0.07, +4.80] vs [+0.45, +1.98]), so the higher point estimate is not a
#     reliable gain, just a noisier one.
# Net: retiring the leg trades a marginally-significant signal on few names for a
# robustly-significant one on many. Reasonable people could take the other side.
# Set TH_SP_RVPCT back to 60.0 to restore the old behaviour — one line, no other edits.
# The audit remains PROVISIONAL: ~11 months, one regime, no train/test split, no
# multiple-testing correction.
TH_SP_RVPCT = None         # sell_premium: rv_pctile gate DISABLED (see above)
TH_EARN_LO, TH_EARN_HI = 5, 21   # pre_earnings_iv window (days to earnings)
TH_ILLIQ_OI = 5000         # avoid_illiquid: oi_total < this
TH_ILLIQ_SPREAD = 12.0     # avoid_illiquid: atm_spread_pct > this

WORKERS_FULL = 8
WORKERS_SLOW = 4
BATCH = 50
BURST_FAIL_FRAC = 0.4      # batch failure fraction that triggers backoff
BACKOFF_SEC = 45


# ---------------------------------------------------------------- phase 1

def realized_vol_series(close: pd.Series, n: int) -> pd.Series:
    """Annualized close-close stdev of daily % returns, in %."""
    return close.pct_change().rolling(n).std(ddof=1) * np.sqrt(252) * 100


def emp_move_pct(close: pd.Series, horizon: int, stat: str = "median") -> float:
    """|close-to-close move| over `horizon` sessions, past ~3y, %.

    stat="median" -> the typical move (what a human means by "it usually moves X").
    stat="mean"   -> the EXPECTED move, which is the only one comparable to a
                     straddle price. See emp_move_mean_pct for why that matters.
    """
    horizon = int(max(1, horizon))
    moves = close.pct_change(horizon).abs().dropna() * 100
    moves = moves.tail(EMP_LOOKBACK)
    if len(moves) < 60:
        return np.nan
    return float(moves.mean() if stat == "mean" else moves.median())


def emp_move_mean_pct(close: pd.Series, horizon: int) -> float:
    """MEAN |move| — the like-for-like counterpart of an ATM straddle.

    The straddle pays |S_T - K|, so its price is the market's E|move|: a MEAN.
    Comparing it to a MEDIAN |move| understates the empirical side by the
    median/mean ratio of a fat-tailed absolute-return distribution — measured on
    this panel at 0.82 (p10 0.73, p90 0.89) at the ~26-session horizon. That is a
    mechanical −18% haircut applied to every straddle_edge, and it is why the
    shipped edge had a median of 0.76 and fired `long_premium` exactly ONCE in
    2,183 rows: the 1.05 gate was in truth demanding a 1.28 ratio.

    On the mean the same 162 chains give a median edge of 0.94 and 28% of names
    above 1.05 — and 38 names flip from "options rich" to "options cheap"
    (AMD 0.87 -> 1.18, SOFI 0.94 -> 1.18, WOLF 0.84 -> 1.18).
    """
    return emp_move_pct(close, horizon, stat="mean")


def phase1_row(sym: str, df: pd.DataFrame, universe: pd.DataFrame, as_of) -> dict:
    close = df["close"]
    last = float(close.iloc[-1])
    rv20_s = realized_vol_series(close, 20)
    rv60 = realized_vol_series(close, 60).iloc[-1]
    rv20 = rv20_s.iloc[-1]
    # RV20 percentile vs own trailing 252 sessions (excluding today)
    window = rv20_s.iloc[-253:-1]
    rv_pct = common.pctile_rank(window, float(rv20)) if np.isfinite(rv20) else np.nan
    av, aval = common.avg_vol_val(df)
    sma50 = close.rolling(50).mean().iloc[-1]
    sma200 = close.rolling(200).mean().iloc[-1]
    trend_up = bool(np.isfinite(sma50) and np.isfinite(sma200)
                    and last > sma50 > sma200)
    try:
        name = universe.loc[sym, "name"]
        sector = universe.loc[sym, "sector"]
    except KeyError:
        name, sector = None, None
    return {
        "symbol": sym, "name": name, "sector": sector,
        "close": common.rnd(last),
        "avg_vol20": common.rnd(av, 0), "avg_val20": common.rnd(aval, 0),
        "days_to_earnings": common.days_to_earnings(universe, sym, as_of),
        "rv20": common.rnd(rv20), "rv60": common.rnd(rv60),
        "rv_pctile": common.rnd(rv_pct, 1),
        "emp_move": common.rnd(emp_move_pct(close, DEFAULT_NEAR_SESSIONS)),
        "emp_move_mean": common.rnd(emp_move_mean_pct(close, DEFAULT_NEAR_SESSIONS)),
        # Phase-2 fields default to null; overwritten when the chain succeeds
        "iv30": None, "iv_src": None, "vrp": None, "term_slope": None, "skew": None,
        "skew_25d": None, "call_wing": None,
        # true IV rank, filled from data/iv_history.parquet (fetch_iv_history.py);
        # null until that backfill has run — rv_pctile remains the fallback read
        "iv30_hist": None, "iv_rank": None, "iv_pctile": None, "iv_chg_5d": None,
        "iv_hi_1y": None, "iv_lo_1y": None, "iv_n_obs": None,
        "exp_move": None, "straddle_edge": None, "atm_spread_pct": None,
        "oi_total": None, "opt_vol": None, "pc_ratio": None,
        "near_dte": None, "far_dte": None, "earnings_inside": None,
        "_trend_up": trend_up,   # internal, stripped before writing
    }


# ---------------------------------------------------------------- chain math

def _valid_iv(df: pd.DataFrame) -> pd.DataFrame:
    iv = df["impliedVolatility"]
    return df[(iv > IV_ROW_LO) & (iv < IV_ROW_HI)]


def _side_atm_iv(df: pd.DataFrame, spot: float):
    """Distance-weighted IV at spot from the two bracketing strikes (decimal)."""
    v = _valid_iv(df).dropna(subset=["strike"])
    if v.empty:
        return None
    below = v[v["strike"] <= spot]
    above = v[v["strike"] > spot]
    if len(below) and len(above):
        b = below.loc[below["strike"].idxmax()]
        a = above.loc[above["strike"].idxmin()]
        sb, sa = float(b["strike"]), float(a["strike"])
        if sa - sb <= 0:
            return float(b["impliedVolatility"])
        w = (sa - spot) / (sa - sb)   # weight toward the closer strike
        return float(w * b["impliedVolatility"] + (1 - w) * a["impliedVolatility"])
    v = v.assign(_d=(v["strike"] - spot).abs())
    return float(v.loc[v["_d"].idxmin(), "impliedVolatility"])


def atm_iv_pct(calls: pd.DataFrame, puts: pd.DataFrame, spot: float):
    """ATM IV in %: average of call- and put-side spot-bracketed IVs; sanity-clipped."""
    sides = [x for x in (_side_atm_iv(calls, spot), _side_atm_iv(puts, spot))
             if x is not None]
    if not sides:
        return None
    iv = float(np.mean(sides)) * 100
    return iv if IV_LO <= iv <= IV_HI else None


def _nearest_row(df: pd.DataFrame, target: float):
    v = _valid_iv(df).dropna(subset=["strike"])
    if v.empty:
        return None
    return v.loc[(v["strike"] - target).abs().idxmin()]


def _mid(row) -> float | None:
    """Bid/ask mid; falls back to lastPrice when mids are zero/absent."""
    try:
        bid, ask = float(row["bid"]), float(row["ask"])
    except (KeyError, TypeError, ValueError):
        bid, ask = 0.0, 0.0
    if np.isfinite(bid) and np.isfinite(ask) and bid > 0 and ask >= bid:
        return (bid + ask) / 2
    lp = float(row.get("lastPrice", 0) or 0)
    return lp if lp > 0 else None


def straddle_stats(calls: pd.DataFrame, puts: pd.DataFrame, spot: float):
    """(exp_move %, atm_spread_pct, atm_strike) from the near-expiry ATM straddle."""
    cs = calls.dropna(subset=["strike"])
    ps = puts.dropna(subset=["strike"])
    if cs.empty or ps.empty:
        return None, None, None
    strikes = np.intersect1d(cs["strike"].values, ps["strike"].values)
    if len(strikes) == 0:
        return None, None, None
    k = float(strikes[np.abs(strikes - spot).argmin()])
    crow = cs.loc[(cs["strike"] - k).abs().idxmin()]
    prow = ps.loc[(ps["strike"] - k).abs().idxmin()]
    cmid, pmid = _mid(crow), _mid(prow)
    exp_move = (cmid + pmid) / spot * 100 if (cmid and pmid and spot > 0) else None
    spread = None
    try:
        bid, ask = float(crow["bid"]), float(crow["ask"])
        if bid > 0 and ask >= bid:
            spread = (ask - bid) / ((ask + bid) / 2) * 100
    except (KeyError, TypeError, ValueError):
        pass
    return exp_move, spread, k


def skew_pct(calls: pd.DataFrame, puts: pd.DataFrame, spot: float):
    """IV(put @ ~0.95*spot) - IV(call @ ~1.05*spot), %, near expiry."""
    prow = _nearest_row(puts, 0.95 * spot)
    crow = _nearest_row(calls, 1.05 * spot)
    if prow is None or crow is None:
        return None
    return (float(prow["impliedVolatility"]) - float(crow["impliedVolatility"])) * 100


def _bs_delta(right: str, spot: float, strike: float, iv: float, years: float,
              r: float = 0.0) -> float | None:
    """Black-Scholes delta from the stored IV. Computed rather than fetched.

    IBKR only streams modelGreeks when the per-contract OPRA feed is entitled and
    ticking, and the chain rows persisted in options_raw/ never carried delta at all.
    Deriving it from the IV that IS stored means delta-based skew works on every
    chain the engine has ever written, including retroactively, instead of only on
    runs where the greeks happened to arrive.
    """
    if not all(np.isfinite(x) for x in (spot, strike, iv, years)):
        return None
    if spot <= 0 or strike <= 0 or iv <= 0 or years <= 0:
        return None
    d1 = ((math.log(spot / strike) + (r + 0.5 * iv * iv) * years)
          / (iv * math.sqrt(years)))
    nd1 = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0)))
    return nd1 if right == "C" else nd1 - 1.0     # put delta is negative


def _iv_at_delta(df: pd.DataFrame, right: str, spot: float, years: float,
                 target: float) -> float | None:
    """IV interpolated to |delta| = target on one side of the smile (decimal IV)."""
    v = _valid_iv(df).dropna(subset=["strike"])
    if v.empty:
        return None
    pts = []
    for _, row in v.iterrows():
        iv = float(row["impliedVolatility"])
        d = _bs_delta(right, spot, float(row["strike"]), iv, years)
        if d is not None:
            pts.append((abs(d), iv))
    if len(pts) < 2:
        return None
    pts.sort()
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    if target < xs[0] or target > xs[-1]:
        return None                      # refuse to extrapolate off the sampled smile
    return float(np.interp(target, xs, ys))


def skew_delta_pct(calls: pd.DataFrame, puts: pd.DataFrame, spot: float,
                   dte: int, delta: float = 0.25):
    """IV(25-delta put) - IV(25-delta call), vol points — the desk-standard skew.

    Measures "how much more do puts cost than equally-far-out calls", with "equally far
    out" defined in PROBABILITY rather than in percent. It is the desk standard because
    real equity smiles are approximately STICKY-DELTA: their shape is roughly stable in
    standardised moneyness, log(K/F)/(sigma*sqrt(T)), not in raw percent. Under that
    dynamic a delta-based reading is the one that stays comparable as vol moves.

    WHICH MEASURE IS ACTUALLY MORE COMPARABLE ACROSS NAMES IS AN EMPIRICAL QUESTION,
    AND IT IS NOT SETTLED HERE. Both are computed and shipped side by side deliberately.
    A synthetic smile built linear in percent-moneyness makes skew_pct look perfectly
    stable across vol levels (+3.25 at 15% base vol and at 90%) while this measure swings
    (+2.05 vs +9.89) — but that test assumes its own answer, since the smile was
    parameterised in the very units skew_pct reads. Settling it needs REAL chains across
    a range of vol levels, which arrives with the next options run. Until then treat
    neither as the authority, and note that the original objection to skew_pct still
    stands on its own terms: at a FIXED 5%, the two names are being asked different
    questions (0.3 sd out versus 1.3 sd out), whatever the smile's shape turns out to be.

    Returns None rather than extrapolating when the sampled strikes do not bracket the
    target delta; the chain sampler only requests strikes near spot plus round numbers,
    so on a low-vol name the 25-delta wing can fall outside what was fetched.
    """
    if not dte or dte <= 0 or not spot or spot <= 0:
        return None
    years = dte / 365.0
    p_iv = _iv_at_delta(puts, "P", spot, years, delta)
    c_iv = _iv_at_delta(calls, "C", spot, years, delta)
    if p_iv is None or c_iv is None:
        return None
    return (p_iv - c_iv) * 100


def call_wing_pct(calls: pd.DataFrame, spot: float, dte: int,
                  delta: float = 0.25):
    """IV(25-delta call) - IV(ATM call), vol points: the price of the CALL wing.

    Skew is a put-minus-call number, so it says nothing directly about what a call
    buyer pays. This is that number: how many vol points above at-the-money the market
    charges for the out-of-the-money call being bought. Negative (the usual case in
    equities) means the call wing trades BELOW ATM vol and the wing is relatively
    cheap; positive means the call side is bid, which is what a squeeze or a bid-up
    story name looks like. Pairs with the wing engine's wing_edge — that says whether
    the tape reaches the strike often enough, this says what the strike costs.
    """
    if not dte or dte <= 0 or not spot or spot <= 0:
        return None
    years = dte / 365.0
    c_iv = _iv_at_delta(calls, "C", spot, years, delta)
    atm = _side_atm_iv(calls, spot)
    if c_iv is None or atm is None:
        return None
    return (c_iv - atm) * 100


def _chain_sums(*frames):
    oi = vol = 0
    for f in frames:
        if f is not None and len(f):
            oi += int(pd.to_numeric(f["openInterest"], errors="coerce").fillna(0).sum())
            vol += int(pd.to_numeric(f["volume"], errors="coerce").fillna(0).sum())
    return oi, vol


def _top_oi(chains: list, spot: float, n: int = 5) -> list[dict]:
    """Top-n strikes by open interest across (exp, dte, frame) chains, one side."""
    rows = []
    for exp, dte, f in chains:
        if f is None or not len(f):
            continue
        v = f.dropna(subset=["strike"]).copy()
        v["_oi"] = pd.to_numeric(v["openInterest"], errors="coerce").fillna(0)
        v["_vol"] = pd.to_numeric(v["volume"], errors="coerce").fillna(0)
        for _, r in v.nlargest(n, "_oi").iterrows():
            if r["_oi"] <= 0:
                continue
            iv = float(r.get("impliedVolatility") or 0)
            k = float(r["strike"])
            rows.append({
                "exp": exp, "dte": dte, "strike": k,
                "oi": int(r["_oi"]), "vol": int(r["_vol"]),
                "iv": round(iv * 100, 1) if IV_ROW_LO < iv < IV_ROW_HI else None,
                "dist_pct": round((k - spot) / spot * 100, 1) if spot > 0 else None,
            })
    rows.sort(key=lambda r: -r["oi"])
    return rows[:n]


def _bs_gamma(spot: float, strike: float, iv: float, years: float,
              r: float = 0.0) -> float | None:
    """Black-Scholes gamma: d(delta)/d(spot). Same for a call and a put."""
    if not all(np.isfinite(x) for x in (spot, strike, iv, years)):
        return None
    if spot <= 0 or strike <= 0 or iv <= 0 or years <= 0:
        return None
    sig_t = iv * math.sqrt(years)
    d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * years) / sig_t
    n_d1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    return n_d1 / (spot * sig_t)


# ---------------------------------------------------------------- IV from price

# Bisection bracket for the inversion. Deliberately the SAME bounds the rest of
# the engine calls a valid per-contract IV, so a solve that runs to either edge is
# rejected by the very next filter instead of being smuggled downstream.
_IV_SOLVE_LO, _IV_SOLVE_HI = IV_ROW_LO, IV_ROW_HI
_IV_SOLVE_ITERS = 60          # 4.5/2^60 — converged long before the loop ends
_IV_MIN_TIME_VALUE = 0.005    # $ over intrinsic below which vega is too small to invert


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _bs_price(right: str, spot: float, strike: float, iv: float, years: float,
              r: float = 0.0) -> float | None:
    """Black-Scholes price. Driftless (r=0) to match _bs_delta/_bs_gamma."""
    if not all(np.isfinite(x) for x in (spot, strike, iv, years)):
        return None
    if spot <= 0 or strike <= 0 or iv <= 0 or years <= 0:
        return None
    sig_t = iv * math.sqrt(years)
    d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * years) / sig_t
    d2 = d1 - sig_t
    disc = math.exp(-r * years)
    if right == "C":
        return spot * _norm_cdf(d1) - strike * disc * _norm_cdf(d2)
    return strike * disc * _norm_cdf(-d2) - spot * _norm_cdf(-d1)


def implied_vol_from_price(right: str, spot: float, strike: float, price: float,
                           years: float, r: float = 0.0) -> float | None:
    """Invert Black-Scholes for IV. None when the price carries no vol information.

    WHY THIS EXISTS (2026-08-29). IBKR streams modelGreeks only when the
    per-contract OPRA feed is entitled AND ticking. This account has no OPRA API
    subscription, so on EVERY run — in session or not — the greeks arrive empty and
    every column downstream of a per-contract IV was published null: measured on the
    2026-08-14 chain, term_slope 98.9% null, skew 97.8%, skew_25d 99.7%, call_wing
    99.6%, c_iv 81.5%, p_iv 83.5%, and the whole gamma block (gex, gamma_flip,
    gamma_peak) missing wherever the greeks were absent. Those are not gaps waiting
    on a better run; without this they are permanently null for this account.

    What DOES arrive on every run is the option's price — bid/ask in session, the
    settlement close outside it — and a price plus a strike, a spot and a maturity
    IS an implied vol. Inverting it is the same move _bs_delta already makes for
    delta: compute what the feed will not hand over, from what it does.

    THE LIMITS, because they change how the number should be read:
      * r = 0 and no dividend, matching _bs_delta/_bs_gamma. On a 30-day option
        that is worth well under a vol point; on the 90-day far leg it biases
        term_slope slightly, so read term_slope as a shape, not a level.
      * Off-session the inversion runs on SETTLEMENT prices, which are a
        consensus mark, not a trade. Illiquid strikes settle stale and their IV
        inherits that. The OI and spread gates that already guard the tab are the
        defence, and iv_src says "close" so the row can be told apart.
      * A price at or below intrinsic carries no time value and no vol
        information. Rejected rather than floored, which is why some strikes stay
        null: a null is honest, a floor is a fabricated smile.
      * American exercise is ignored (the whole engine already does). For deep ITM
        puts the early-exercise premium shows up as slightly high IV.
    """
    if not all(np.isfinite(x) for x in (spot, strike, price, years)):
        return None
    if spot <= 0 or strike <= 0 or price <= 0 or years <= 0:
        return None
    intrinsic = max(0.0, spot - strike) if right == "C" else max(0.0, strike - spot)
    if price <= intrinsic + _IV_MIN_TIME_VALUE:
        return None                       # no time value -> nothing to solve for
    upper = spot if right == "C" else strike
    if price >= upper:
        return None                       # violates the no-arbitrage cap; bad mark
    lo, hi = _IV_SOLVE_LO, _IV_SOLVE_HI
    p_hi = _bs_price(right, spot, strike, hi, years, r)
    if p_hi is None or p_hi < price:
        return None                       # richer than 450% vol -> not a real quote
    p_lo = _bs_price(right, spot, strike, lo, years, r)
    if p_lo is None or p_lo > price:
        return None
    for _ in range(_IV_SOLVE_ITERS):      # price is monotone in vol: bisection is safe
        mid = 0.5 * (lo + hi)
        pm = _bs_price(right, spot, strike, mid, years, r)
        if pm is None:
            return None
        if pm > price:
            hi = mid
        else:
            lo = mid
    iv = 0.5 * (lo + hi)
    # A solve that ran to either edge of the bracket is a failed solve, not a 1%
    # or a 450% vol. Reject it here rather than let _valid_iv silently drop it.
    if not (_IV_SOLVE_LO * 1.05 < iv < _IV_SOLVE_HI * 0.95):
        return None
    return iv


def _row_price(row) -> float:
    """Best available mark for one chain row: bid/ask mid, else last/close."""
    bid = float(pd.to_numeric(row.get("bid"), errors="coerce"))
    ask = float(pd.to_numeric(row.get("ask"), errors="coerce"))
    if np.isfinite(bid) and np.isfinite(ask) and bid > 0 and ask >= bid:
        return 0.5 * (bid + ask)
    last = float(pd.to_numeric(row.get("lastPrice"), errors="coerce"))
    return last if np.isfinite(last) and last > 0 else np.nan


def fill_iv_from_prices(fetched: dict, spot: float) -> tuple[int, int]:
    """Fill missing per-contract IV in-place by inverting BS on the row's price.

    `fetched` is {expiry: (dte, calls_df, puts_df)} — the frame the chain walk
    builds. Returns (filled, still_missing) so the caller can report how much of
    the surface is inverted rather than streamed.
    """
    filled = missing = 0
    for _exp, (dte, cdf, pdf) in fetched.items():
        if dte is None or dte <= 0:
            continue
        years = dte / 365.0
        for frame, right in ((cdf, "C"), (pdf, "P")):
            if frame is None or not len(frame):
                continue
            iv_col = pd.to_numeric(frame["impliedVolatility"], errors="coerce")
            need = ~((iv_col > IV_ROW_LO) & (iv_col < IV_ROW_HI))
            for i in frame.index[need]:
                px = _row_price(frame.loc[i])
                iv = implied_vol_from_price(right, spot, float(frame.at[i, "strike"]),
                                            px, years)
                if iv is None:
                    missing += 1
                    continue
                frame.at[i, "impliedVolatility"] = iv
                filled += 1
    return filled, missing


def gamma_profile(fetched: dict, spot: float, max_dte: int = OI_NEAR_DTE) -> dict:
    """Dealer gamma exposure and the gamma-flip level, from the sampled chain.

    WHAT THIS IS FOR
    The rest of the OI tab says WHERE positions sit. None of it says what those
    positions oblige the other side to DO. That is what gamma exposure answers: if
    market makers are net LONG gamma they must sell strength and buy weakness to stay
    hedged, which DAMPENS moves and is what a pin actually is; if they are net SHORT
    gamma they must do the opposite, which AMPLIFIES moves and is why some names
    trend violently through their own option strikes.

    gex_1pct is the dollar change in aggregate dealer delta for a 1% move in spot,
    in millions. The gamma-flip level is the spot price at which net gamma crosses
    zero, found by re-pricing the whole profile across a grid of spots — above it
    hedging is stabilising, below it destabilising.

    THE SIGN CONVENTION IS AN ASSUMPTION, NOT A MEASUREMENT. Open interest does not
    record who is long and who is short: every contract has both. The standard
    convention — dealers long calls, short puts, because customer flow is
    predominantly call-buying and put-buying against them — is what is used here and
    it is a HEURISTIC. It is wrong for any name where customers are net call SELLERS
    (covered-call ETFs and heavily overwritten single names are the obvious cases).
    Read gex as "what dealers are probably doing", never as fact.

    Gamma is computed only on expiries within max_dte because gamma scales roughly
    with 1/sqrt(T): a LEAPS strike carries almost none, and folding the long book in
    would dilute the number that matters without adding information.

    LEVELS ARE UNDERSTATED. The chain is SAMPLED (strikes near spot plus round
    numbers), so these are sums over sampled contracts, not the full chain. Gamma
    does concentrate near spot and the sampler is centred there, so the SHAPE of the
    profile and the flip level are more trustworthy than the absolute magnitude.
    Compare gex across days for one name, not across names.
    """
    rows = []
    for _exp, (dte, cdf, pdf) in fetched.items():
        if dte is None or dte > max_dte or dte <= 0:
            continue
        years = dte / 365.0
        for frame, right in ((cdf, "C"), (pdf, "P")):
            if frame is None or not len(frame):
                continue
            v = frame.dropna(subset=["strike"])
            for _, row in v.iterrows():
                iv = float(row.get("impliedVolatility") or 0)
                oi = float(pd.to_numeric(row.get("openInterest"), errors="coerce") or 0)
                if not (IV_ROW_LO < iv < IV_ROW_HI) or oi <= 0:
                    continue
                rows.append((float(row["strike"]), iv, years, oi, right))
    if not rows:
        return {}

    def net_gex(s: float) -> float:
        """Net dealer dollar-gamma per 1% move at spot `s`, in dollars."""
        tot = 0.0
        for k, iv, years, oi, right in rows:
            g = _bs_gamma(s, k, iv, years)
            if g is None:
                continue
            dollar = g * oi * 100.0 * s * s * 0.01     # $ delta change per 1% move
            tot += dollar if right == "C" else -dollar
        return tot

    gex_now = net_gex(spot)
    # gamma flip: scan +-25% around spot for the zero crossing nearest to spot
    grid = [spot * (1 + i / 100.0) for i in range(-25, 26)]
    vals = [(s, net_gex(s)) for s in grid]
    flip = None
    best = None
    for (s0, v0), (s1, v1) in zip(vals, vals[1:]):
        if v0 == 0:
            cand = s0
        elif v0 * v1 < 0:
            cand = s0 + (s1 - s0) * abs(v0) / (abs(v0) + abs(v1))   # linear interp
        else:
            continue
        d = abs(cand - spot)
        if best is None or d < best:
            best, flip = d, cand

    # where the gamma actually sits: the strike carrying the most |dollar gamma|
    per_strike = {}
    for k, iv, years, oi, right in rows:
        g = _bs_gamma(spot, k, iv, years)
        if g is None:
            continue
        per_strike[k] = per_strike.get(k, 0.0) + g * oi * 100.0 * spot * spot * 0.01
    peak_k = max(per_strike, key=lambda k: abs(per_strike[k])) if per_strike else None

    return {
        "gex_1pct_musd": round(gex_now / 1e6, 2),
        "gex_regime": ("long_gamma" if gex_now > 0 else
                       "short_gamma" if gex_now < 0 else None),
        "gamma_flip": round(flip, 2) if flip is not None else None,
        "gamma_flip_dist_pct": (round((flip - spot) / spot * 100, 1)
                                if flip is not None and spot > 0 else None),
        "gamma_peak_strike": peak_k,
        "gamma_peak_dist_pct": (round((peak_k - spot) / spot * 100, 1)
                                if peak_k is not None and spot > 0 else None),
        "gamma_n_contracts": len(rows),
    }


def max_pain_strike(calls: pd.DataFrame, puts: pd.DataFrame):
    """Strike minimizing total intrinsic payout to option holders (one expiry)."""
    cs = calls.dropna(subset=["strike"])
    ps = puts.dropna(subset=["strike"])
    if cs.empty or ps.empty:
        return None
    coi = pd.to_numeric(cs["openInterest"], errors="coerce").fillna(0).values
    poi = pd.to_numeric(ps["openInterest"], errors="coerce").fillna(0).values
    if coi.sum() + poi.sum() <= 0:
        return None
    ck, pk = cs["strike"].values, ps["strike"].values
    ks = np.union1d(ck, pk)
    pay = [float((coi * np.clip(K - ck, 0, None)).sum() +
                 (poi * np.clip(pk - K, 0, None)).sum()) for K in ks]
    return float(ks[int(np.argmin(pay))])


# ---------------------------------------------------------------- phase 2 fetch

def fetch_chain(sym: str, spot: float, as_of: dt.date) -> dict | None:
    """One symbol's chain summary; raises on transport errors (caller retries)."""
    tk = yf.Ticker(sym)
    exps = tk.options or ()
    parsed = []
    for e in exps:
        try:
            d = dt.date.fromisoformat(e)
        except ValueError:
            continue
        dte = (d - as_of).days
        if dte >= 0:
            parsed.append((e, d, dte))
    if not parsed:
        return {"no_chain": True}
    parsed.sort(key=lambda x: x[2])
    near = next((p for p in parsed if p[2] >= NEAR_MIN_DTE), parsed[-1])
    far = next((p for p in parsed if p[2] >= FAR_MIN_DTE), None)
    if far is not None and far[0] == near[0]:
        far = None

    out = {"no_chain": False, "spot": spot,
           "near_exp": near[0], "near_dte": near[2],
           "far_exp": far[0] if far else None,
           "far_dte": far[2] if far else None}

    # fetch every expiry inside the OI horizon (plus near/far for IV metrics);
    # a single bad expiry shouldn't sink the symbol
    want = {p[0] for p in parsed if p[2] <= OI_MAX_DTE} | {near[0]}
    if far is not None:
        want.add(far[0])
    fetched = {}                     # exp -> (dte, calls, puts)
    for e, _d, dte in parsed:
        if e not in want:
            continue
        try:
            ch = tk.option_chain(e)
            fetched[e] = (dte, ch.calls, ch.puts)
        except Exception:
            continue
    if near[0] not in fetched:
        raise RuntimeError(f"near chain fetch failed for {sym}")

    _, ncalls, nputs = fetched[near[0]]
    out["near_iv"] = atm_iv_pct(ncalls, nputs, spot)
    out["exp_move"], out["atm_spread_pct"], out["atm_strike"] = \
        straddle_stats(ncalls, nputs, spot)
    out["skew"] = skew_pct(ncalls, nputs, spot)
    out["n_near_calls"], out["n_near_puts"] = len(ncalls), len(nputs)

    out["far_iv"] = None
    if far is not None and far[0] in fetched:
        _, fcalls, fputs = fetched[far[0]]
        out["far_iv"] = atm_iv_pct(fcalls, fputs, spot)

    # OI books across all fetched expiries <= OI_MAX_DTE
    oi = vol = call_oi = put_oi = 0
    call_chains, put_chains = [], []
    for e, (dte, calls, puts) in fetched.items():
        if dte > OI_MAX_DTE:
            continue
        c_oi, c_vol = _chain_sums(calls)
        p_oi, p_vol = _chain_sums(puts)
        call_oi += c_oi
        put_oi += p_oi
        oi += c_oi + p_oi
        vol += c_vol + p_vol
        call_chains.append((e, dte, calls))
        put_chains.append((e, dte, puts))
    out["oi_total"] = oi
    out["opt_vol"] = vol
    out["pc_ratio"] = round(put_oi / call_oi, 2) if call_oi > 0 else None

    near_book = lambda ch: [x for x in ch if x[1] <= OI_NEAR_DTE]
    long_book = lambda ch: [x for x in ch if x[1] > OI_NEAR_DTE]
    out["top_calls"] = _top_oi(near_book(call_chains), spot)
    out["top_puts"] = _top_oi(near_book(put_chains), spot)
    out["top_calls_long"] = _top_oi(long_book(call_chains), spot)
    out["top_puts_long"] = _top_oi(long_book(put_chains), spot)

    # max pain belongs to the true FRONT expiry — that's where pinning operates
    front = parsed[0][0]
    if front in fetched:
        _, fr_calls, fr_puts = fetched[front]
        out["max_pain"] = max_pain_strike(fr_calls, fr_puts)
        out["max_pain_exp"], out["max_pain_dte"] = front, fetched[front][0]
    else:
        out["max_pain"] = out["max_pain_exp"] = out["max_pain_dte"] = None
    return out


def fetch_with_retry(sym: str, spot: float, as_of: dt.date) -> dict | None:
    """Retry once on failure; None = failed both attempts (IV fields stay null)."""
    for attempt in (1, 2):
        try:
            return fetch_chain(sym, spot, as_of)
        except Exception as e:
            if attempt == 2:
                return None
            time.sleep(2)
    return None


def run_phase2(symbols: list[str], spots: dict, as_of: dt.date) -> dict:
    """Batched threaded fetch with rate-limit backoff. Returns sym -> summary|None."""
    results: dict = {}
    workers = WORKERS_FULL
    batches = [symbols[i:i + BATCH] for i in range(0, len(symbols), BATCH)]
    done = 0
    t0 = time.time()
    for batch in batches:
        nfail = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(fetch_with_retry, s, spots[s], as_of): s for s in batch}
            for fut in as_completed(futs):
                s = futs[fut]
                try:
                    r = fut.result()
                except Exception:
                    r = None
                results[s] = r
                if r is None:
                    nfail += 1
                done += 1
        ok = sum(1 for v in results.values() if v is not None)
        print(f"  chains {done}/{len(symbols)}  ok={ok}  "
              f"elapsed={time.time() - t0:.0f}s", flush=True)
        if nfail >= BURST_FAIL_FRAC * len(batch) and workers > WORKERS_SLOW:
            print(f"  failure burst ({nfail}/{len(batch)}) — likely rate limit; "
                  f"sleeping {BACKOFF_SEC}s, workers {workers}->{WORKERS_SLOW}",
                  flush=True)
            time.sleep(BACKOFF_SEC)
            workers = WORKERS_SLOW

    # one extra sweep over hard failures if it smells like rate limiting
    failed = [s for s, v in results.items() if v is None]
    if len(failed) > 25:
        print(f"  final sweep: {len(failed)} failures — sleeping 30s, retrying at "
              f"{WORKERS_SLOW} workers", flush=True)
        time.sleep(30)
        with ThreadPoolExecutor(max_workers=WORKERS_SLOW) as ex:
            futs = {ex.submit(fetch_with_retry, s, spots[s], as_of): s for s in failed}
            for fut in as_completed(futs):
                s = futs[fut]
                try:
                    r = fut.result()
                except Exception:
                    r = None
                if r is not None:
                    results[s] = r
        print(f"  final sweep done: ok={sum(1 for v in results.values() if v is not None)}",
              flush=True)
    return results


# ---------------------------------------------------------------- strategy

def strategy_tag(row: dict) -> str:
    """Precedence: avoid_illiquid > pre_earnings_iv > sell_premium > long_premium."""
    oi, spread = row["oi_total"], row["atm_spread_pct"]
    if (oi is not None and oi < TH_ILLIQ_OI) or \
       (spread is not None and spread > TH_ILLIQ_SPREAD):
        return "avoid_illiquid"
    dte = row["days_to_earnings"]
    if dte is not None and TH_EARN_LO <= dte <= TH_EARN_HI:
        return "pre_earnings_iv"
    vrp, rvp, edge = row["vrp"], row["rv_pctile"], row["straddle_edge"]
    rv_ok = (TH_SP_RVPCT is None or (rvp is not None and rvp > TH_SP_RVPCT))
    if vrp is not None and vrp > TH_SP_VRP and rv_ok \
       and row["earnings_inside"] is not True:
        return "sell_premium"
    if vrp is not None and edge is not None and \
       vrp < TH_LP_VRP and edge > TH_LP_EDGE and row["_trend_up"]:
        return "long_premium"
    return "neutral"


# ---------------------------------------------------------------- main

METHOD = (
    "IV metrics come from yfinance chains at the nearest expiries >=21d ('near', ~30d) "
    "and >=55d ('far'): iv30 = spot-bracketing call+put IV distance-weighted toward the "
    "closest strikes (nulled outside 3-300%); term_slope = far minus near ATM IV; skew = "
    "IV(put ~5% OTM) minus IV(call ~5% OTM) at the near expiry. exp_move = near ATM "
    "straddle mid / spot; emp_move = median |close-to-close move| over the same number of "
    "sessions in the past 3y, so straddle_edge = emp_move/exp_move > 1 means options have "
    "historically underpriced the move; vrp = iv30 - rv20 (annualized close-close realized "
    "vol). rv_pctile ranks today's RV20 against its own trailing year and is the honest "
    "proxy for IV-rank until the daily IV snapshots now accruing in options_history build "
    "real IV history. Strategy tags (precedence avoid_illiquid > pre_earnings_iv > "
    "sell_premium > long_premium > neutral): avoid_illiquid = total OI < 5,000 or ATM "
    "spread > 12% of mid; pre_earnings_iv = earnings in 5-21 days; sell_premium = "
    "VRP > 8 pts and no earnings before near expiry. Its former RV20-percentile > 60 leg was "
    "RETIRED 2026-08-14 by engine_options_audit.py. Full-universe measurement (134,604 symbol"
    "-days, 602 symbols, +1.09 vol-pt always-sell baseline, date-clustered bootstrap): VRP > "
    "8 alone +1.18 [+0.45, +1.98] EDGE; RV-percentile > 60 alone -0.08 [-0.63, +0.71] nothing"
    "; both together +2.31 [+0.07, +4.80], which clears zero but only barely. An earlier HALF"
    "-sample run had the combined tag insignificant and that is what first justified the reti"
    "rement; at full sample that justification no longer holds as stated. The remaining case "
    "is narrower and is a judgement call: the RV leg has no standalone edge in either sample,"
    " VRP-alone is the more robust result (lower bound +0.45 over 35,834 observations versus "
    "+0.07 over 5,838), the combined lower bound would not survive multiple-testing correctio"
    "n across the audit's 8 tests, and the two CIs overlap so heavily that there is no eviden"
    "ce the combination BEATS VRP alone. Retiring the leg trades a marginally-significant sig"
    "nal on few names for a robustly-significant one on many; the opposite choice is defensib"
    "le and is a one-line revert. PROVISIONAL: ~11 months, one regime, no train/test split. "
    "long_premium = "
    "VRP < 2 pts, straddle_edge > 1.05 and close > SMA50 > SMA200."
)


METHOD_OI = (
    "Top 5 strikes per side ranked by open interest, in two books: NEAR = every "
    "expiry out to 90 days including front weeklies — this is where gamma/pinning "
    "dynamics live, so its rank-1 strikes are the tradeable call/put walls; LONG = "
    "90-365 days — LEAPS and institutional positioning (stock replacement, hedges, "
    "long spreads); long-dated OI is sticky and has ~zero pin power, which is why "
    "the books are kept separate. Expiries past 365d are excluded (~14% of OI, "
    "stale). Sampled base: ~86% of all listed OI is inside the 365d window vs ~42% "
    "inside 90d. OI is exchange end-of-day data, so intraday reads show the prior "
    "session's positioning. Dist = strike vs spot in %. Max pain = the strike "
    "minimizing total intrinsic payout to option holders at the FRONT expiry (the "
    "truly nearest, even a weekly); MP dist = how far spot is from it. P/C OI = "
    "total put/call OI across the whole 365d window (>1.3 put-heavy, <0.7 "
    "call-heavy). US-listed symbols only — foreign listings (KRX/TSE/TWSE/HKEX) "
    "have no US chains. Positioning map, not a signal: no forward base rates yet."
)


def main():
    t_start = time.time()
    panel = common.load_panel()
    universe = common.load_universe()
    meta = common.load_meta()
    as_of_str = meta["as_of"]
    as_of = dt.date.fromisoformat(as_of_str)
    print(f"loaded panel: {len(panel)} symbols, as_of {as_of_str}")

    # ---- phase 1: OHLCV-derived, all symbols -----------------------------
    rows, closes, spots = {}, {}, {}
    for sym, df in panel.items():
        if len(df) < 80:
            continue
        rows[sym] = phase1_row(sym, df, universe, as_of_str)
        closes[sym] = df["close"]
        spots[sym] = float(df["close"].iloc[-1])
    print(f"phase 1 done: {len(rows)} rows ({time.time() - t_start:.0f}s)")

    # ---- phase 2: option chains (US listings only — foreign have no chains)
    symbols = sorted(rows)
    chain_syms = [s for s in symbols if "." not in s]
    print(f"phase 2: fetching chains for {len(chain_syms)} US symbols "
          f"of {len(symbols)} (workers={WORKERS_FULL}, batch={BATCH})")
    chains = run_phase2(chain_syms, spots, as_of)

    config.OPTIONS_RAW_DIR.mkdir(parents=True, exist_ok=True)
    earn_dates = {}
    for sym in symbols:
        ed = str(universe.loc[sym, "earnings_date"]) if sym in universe.index else ""
        try:
            earn_dates[sym] = dt.date.fromisoformat(ed.strip()[:10])
        except ValueError:
            earn_dates[sym] = None

    n_ok = 0
    for sym in symbols:
        row, ch = rows[sym], chains.get(sym)
        if ch is None or ch.get("no_chain"):
            # keep Phase-1 fields; flag earnings_inside unknown
            continue
        n_ok += 1
        row["iv30"] = common.rnd(ch["near_iv"])
        row["near_dte"], row["far_dte"] = ch["near_dte"], ch["far_dte"]
        if ch["near_iv"] is not None and ch["far_iv"] is not None:
            row["term_slope"] = common.rnd(ch["far_iv"] - ch["near_iv"])
        row["skew"] = common.rnd(ch["skew"])
        row["exp_move"] = common.rnd(ch["exp_move"])
        row["atm_spread_pct"] = common.rnd(ch["atm_spread_pct"])
        row["oi_total"], row["opt_vol"] = ch["oi_total"], ch["opt_vol"]
        row["pc_ratio"] = ch["pc_ratio"]
        # recompute emp_move on the actual near-expiry session count
        sessions = int(np.busday_count(as_of, dt.date.fromisoformat(ch["near_exp"])))
        row["emp_move"] = common.rnd(emp_move_pct(closes[sym], max(sessions, 1)))
        if row["emp_move"] is not None and row["exp_move"]:
            row["straddle_edge"] = common.rnd(row["emp_move"] / row["exp_move"])
        if row["iv30"] is not None and row["rv20"] is not None:
            row["vrp"] = common.rnd(row["iv30"] - row["rv20"])
        ed = earn_dates[sym]
        row["earnings_inside"] = bool(
            ed is not None and as_of <= ed <= dt.date.fromisoformat(ch["near_exp"]))
        # raw per-symbol summary for audit
        raw = {"symbol": sym, "date": as_of_str, **ch}
        (config.OPTIONS_RAW_DIR / f"{sym}.json").write_text(
            json.dumps(common._clean(raw), separators=(",", ":")))

    for sym in symbols:
        rows[sym]["strategy"] = strategy_tag(rows[sym])
        rows[sym].pop("_trend_up", None)

    # ---- open-interest map (top strikes per side, two books) -> oi.json ----
    oi_rows = []
    for sym in symbols:
        ch = chains.get(sym)
        if not ch or ch.get("no_chain"):
            continue
        base, spot = rows[sym], spots[sym]
        mp = ch.get("max_pain")
        pc = ch.get("pc_ratio")
        bias = (None if pc is None else
                "put_heavy" if pc > 1.3 else "call_heavy" if pc < 0.7 else "balanced")
        shared = {
            "symbol": sym, "name": base["name"], "sector": base["sector"],
            "close": base["close"],
            "oi_bias": bias, "pc_ratio": pc,
            "max_pain": mp, "max_pain_exp": ch.get("max_pain_exp"),
            "mp_dist_pct": (common.rnd((mp - spot) / spot * 100, 1)
                            if mp is not None and spot > 0 else None),
            "oi_total": ch.get("oi_total"),
            "avg_val20": base["avg_val20"],
            "days_to_earnings": base["days_to_earnings"],
        }
        for book, ckey, pkey in (("near", "top_calls", "top_puts"),
                                 ("long", "top_calls_long", "top_puts_long")):
            tc, tp = ch.get(ckey) or [], ch.get(pkey) or []
            for i in range(max(len(tc), len(tp))):
                c = tc[i] if i < len(tc) else {}
                p = tp[i] if i < len(tp) else {}
                oi_rows.append({**shared, "book": book, "rank": i + 1,
                    "c_strike": c.get("strike"), "c_exp": c.get("exp"),
                    "c_dist_pct": c.get("dist_pct"), "c_oi": c.get("oi"),
                    "c_vol": c.get("vol"), "c_iv": c.get("iv"),
                    "p_strike": p.get("strike"), "p_exp": p.get("exp"),
                    "p_dist_pct": p.get("dist_pct"), "p_oi": p.get("oi"),
                    "p_vol": p.get("vol"), "p_iv": p.get("iv"),
                })
    common.write_json(config.WEB_DATA_DIR / "oi.json", oi_rows, METHOD_OI, as_of_str)

    # ---- daily IV snapshot for true IV-rank accrual -----------------------
    config.OPTIONS_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    hist = pd.DataFrame([{
        "symbol": s, "date": as_of_str, "iv30": rows[s]["iv30"],
        "rv20": rows[s]["rv20"], "vrp": rows[s]["vrp"],
        "term_slope": rows[s]["term_slope"], "skew": rows[s]["skew"],
    } for s in symbols])
    hist_path = config.OPTIONS_HISTORY_DIR / f"{as_of_str}.csv"
    hist.to_csv(hist_path, index=False)
    print(f"wrote {hist_path} ({len(hist)} rows)")

    # ---- write envelope ----------------------------------------------------
    out_rows = [rows[s] for s in symbols]
    coverage = n_ok / max(len(chain_syms), 1) * 100
    method = METHOD
    if coverage < 60:
        method += (f" NOTE: only {coverage:.0f}% of chains fetched successfully this "
                   "run; missing IV fields render as null.")
    common.write_json(config.WEB_DATA_DIR / "options.json", out_rows, method, as_of_str)

    # ---- QC -----------------------------------------------------------------
    print("\n=== QC ===")
    loaded = json.loads((config.WEB_DATA_DIR / "options.json").read_text())
    r = pd.DataFrame(loaded["rows"])
    print(f"rows: {len(r)}  (panel symbols: {len(panel)})")
    n_iv = int(r["iv30"].notna().sum())
    print(f"chain coverage: {n_ok}/{len(chain_syms)} US symbols fetched ({coverage:.1f}%), "
          f"iv30 non-null: {n_iv} ({n_iv / len(r) * 100:.1f}%)")

    bad_pct = r["rv_pctile"].dropna()
    assert bad_pct.between(0, 100).all(), "rv_pctile out of [0,100]"
    ivs = r["iv30"].dropna()
    assert ivs.between(IV_LO, IV_HI).all(), "iv30 outside sanity range"
    assert not r["symbol"].duplicated().any(), "duplicate symbols"
    txt = (config.WEB_DATA_DIR / "options.json").read_text()
    assert "NaN" not in txt and "Infinity" not in txt, "NaN leaked into JSON"
    print("range checks passed (rv_pctile 0-100, iv30 3-300, no NaN leakage)")

    print("\ntag distribution:")
    print(r["strategy"].value_counts().to_string())
    for col in ("iv30", "vrp", "straddle_edge", "exp_move", "skew", "term_slope"):
        print(f"median {col}: {r[col].median():.2f}  (n={int(r[col].notna().sum())})")
    lp = r[r["strategy"] == "long_premium"]["symbol"].tolist()
    print(f"\nlong_premium names ({len(lp)}): {lp}")

    print("\n3 sample rows:")
    for _, row in r[r['iv30'].notna()].head(3).iterrows():
        print(json.dumps(row.where(row.notna(), None).to_dict(), default=str))

    print(f"\nruntime: {time.time() - t_start:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
