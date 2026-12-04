"""FX face: pre-registered base-rate rules + measure(ctx) (Macro insight layer).

Ported from the Phase-1 FX lane scripts (data/xasset_probe_import/fx/measure*.py),
with the critic's fixes (GAP_ANALYSIS.md "Critic review"):
  * one statistics contract (insights_lib): 95% circular moving-block bootstrap of
    (conditional - base), block = horizon, 2000 draws, seed 20260925; n_eff =
    non-overlapping windows inside the condition, n_episodes = runs separated by
    more than the horizon; split halves by date; BH across the whole basetable
    (applied by baserates.assemble, never here);
  * item 6: the USD cushion is reported as the MEDIAN across all 21 phases of the
    monthly grid, for 2004+ AND 2016+, with the hit-rate range across phases;
  * timing: FX_IDC closes at the NY close (after Asia and India) -> a forward
    target on an Asian market starts at the NEXT session of that market
    (insights_lib.align_signal mode='next', or _entry_after for baskets);
    COT (Tuesday positions, Friday release) lags 3 business days.
  * the old Trend-chip "fade, t -6.9" claim is not reproducible from any saved
    script; it is replaced by a pre-stated test on DXY (fx_trend_fade_dxy).

Every number a rule uses lives in its params (the rule hash covers them).
RULES are frozen as of 2026-09-25; a changed rule becomes post-hoc through the
rule ledger (baserates.check_rule). New ideas get NEW ids.

measure(ctx) -> {evidence_id: evidence} (the baserates package contract; run_all
merges faces and applies BH across all of them). `python3 pipeline/baserates/fx.py`
measures and writes data/insights_basetable_fx.json (raw p-values, q_bh left for
the cross-face BH step).

Data: data/xasset_history.parquet via insights_lib (TradingView only). No network.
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

FACE = "fx"
OUT = _PIPE.parent / "data" / "insights_basetable_fx.json"
HIST_START = "2003-01-01"     # load window (look-backs need ~1y of lead)
SAMPLE_START = "2004-01-01"   # measured span starts here (lane convention)

# ------------------------------------------------------------------ universe
SPY = "AMEX:SPY"
DXY = "TVC:DXY"
FX = {  # currency -> TV symbol quoting units of that currency per 1 USD
    "SGD": "FX_IDC:USDSGD", "INR": "FX_IDC:USDINR", "JPY": "FX_IDC:USDJPY", "KRW": "FX_IDC:USDKRW",
    "TWD": "FX_IDC:USDTWD", "CNH": "FX_IDC:USDCNH", "THB": "FX_IDC:USDTHB", "IDR": "FX_IDC:USDIDR",
    "MYR": "FX_IDC:USDMYR", "PHP": "FX_IDC:USDPHP",
}
# Asian markets (index, currency) used by the basket / pooled / rank rules
ASIA_EXJP = {"KRX:KOSPI": "KRW", "TWSE:IX0001": "TWD", "TVC:STI": "SGD", "NSE:NIFTY": "INR",
             "SET:SET": "THB", "IDX:COMPOSITE": "IDR"}
ASIA7 = dict(ASIA_EXJP, **{"TVC:NI225": "JPY"})
COT = {  # currency -> (TFF code, TV currency index)
    "JPY": ("097741", "TVC:JXY"), "EUR": ("099741", "TVC:EXY"), "AUD": ("232741", "TVC:AXY"),
}
CONE_CCYS = ("SGD", "INR", "JPY", "KRW", "CNH")
NORMAL_1S, NORMAL_2S = 0.682689, 0.954500


def _r(id, text, params, target, horizon, metric="mean_diff", role="test", post_hoc=False):
    return BR.rule(id, FACE, text, params, target, horizon, metric=metric, role=role,
                   registered="2026-09-25", post_hoc=post_hoc)


# =================================================================== RULES
RULES = [
    # --- USD cushion (contemporaneous hedge fact, not a forecast) ---------------------------------------
    _r("fx_cushion_sgd",
       "USD cushion vs SGD: in SPY's worst 10% of 21-session windows (decile set within the span), USD/SGD's change "
       "over the SAME 21 sessions is above its all-windows average (a same-window hedge fact, not a forecast).",
       {"equity": SPY, "fx": FX["SGD"], "window": 21, "decile": 0.10, "start": "2004-01-01", "phases": 21},
       "USD/SGD % change over the same 21 sessions", 21),
    _r("fx_cushion_inr",
       "USD cushion vs INR: in SPY's worst 10% of 21-session windows (decile set within the span), USD/INR's change "
       "over the SAME 21 sessions is above its all-windows average (a same-window hedge fact, not a forecast).",
       {"equity": SPY, "fx": FX["INR"], "window": 21, "decile": 0.10, "start": "2004-01-01", "phases": 21},
       "USD/INR % change over the same 21 sessions", 21),
    _r("fx_cushion_sgd_2016",
       "USD cushion vs SGD, recent regime: the same rule measured on 2016+ only (decile recomputed within 2016+).",
       {"equity": SPY, "fx": FX["SGD"], "window": 21, "decile": 0.10, "start": "2016-01-01", "phases": 21},
       "USD/SGD % change over the same 21 sessions", 21),
    _r("fx_cushion_inr_2016",
       "USD cushion vs INR, recent regime: the same rule measured on 2016+ only (decile recomputed within 2016+).",
       {"equity": SPY, "fx": FX["INR"], "window": 21, "decile": 0.10, "start": "2016-01-01", "phases": 21},
       "USD/INR % change over the same 21 sessions", 21),
    # --- dollar regime -> Asia ex-Japan ----------------------------------------------------------------
    _r("fx_strong_dollar_asia",
       "Strong-dollar rule: when the dollar index (DXY) is up 3% or more over 63 sessions, an equal-weight Asia ex-Japan "
       "basket (KOSPI, TAIEX, STI, Nifty, SET, JCI, each in USD) returns LESS than its all-days average over the next 63 "
       "sessions (entry at each market's first session after the NY close).",
       {"driver": DXY, "lookback": 63, "threshold": 0.03, "basket": sorted(ASIA_EXJP), "min_markets": 4,
        "entry": "next session of each market"},
       "Asia ex-JP basket USD return, next 63 sessions", 63),
    _r("fx_weak_dollar_asia",
       "Weak-dollar mirror (context): DXY down 3% or more over 63 sessions -> the same Asia ex-Japan basket in USD over "
       "the next 63 sessions, vs its all-days average.",
       {"driver": DXY, "lookback": 63, "threshold": -0.03, "basket": sorted(ASIA_EXJP), "min_markets": 4,
        "entry": "next session of each market"},
       "Asia ex-JP basket USD return, next 63 sessions", 63, role="context"),
    # --- single-currency shocks -> own market ----------------------------------------------------------
    _r("fx_inr_shock_nifty",
       "Rupee shock (context): USD/INR up 2% or more over 21 sessions -> Nifty 50 (in INR) over the next 21 Indian "
       "sessions vs its all-days average.",
       {"driver": FX["INR"], "lookback": 21, "threshold": 0.02, "target": "NSE:NIFTY", "entry": "next NSE session"},
       "Nifty 50 INR return, next 21 sessions", 21, role="context"),
    _r("fx_yen_spike_nikkei",
       "Yen-spike rule (carry unwind): USD/JPY down 3% or more over 10 sessions -> Nikkei 225 (in JPY) returns LESS "
       "than its all-days average over the next 21 Tokyo sessions.",
       {"driver": FX["JPY"], "lookback": 10, "threshold": -0.03, "target": "TVC:NI225", "entry": "next Tokyo session"},
       "Nikkei 225 JPY return, next 21 sessions", 21),
    _r("fx_krw_weak_kospi",
       "Won-weak rule: USD/KRW up 5% or more over 63 sessions -> KOSPI in USD over the next 63 Korean sessions differs "
       "from its all-days average (two-sided).",
       {"driver": FX["KRW"], "lookback": 63, "threshold": 0.05, "target": "KRX:KOSPI", "in": "USD",
        "entry": "next KRX session"},
       "KOSPI USD return, next 63 sessions", 63),
    _r("fx_twd_weak_taiex",
       "Taiwan-dollar-weak rule: USD/TWD up 3% or more over 63 sessions -> TAIEX in USD over the next 63 Taiwan "
       "sessions differs from its all-days average (two-sided).",
       {"driver": FX["TWD"], "lookback": 63, "threshold": 0.03, "target": "TWSE:IX0001", "in": "USD",
        "entry": "next TWSE session"},
       "TAIEX USD return, next 63 sessions", 63),
    _r("fx_krw_strong_kospi",
       "Won-strong (context): USD/KRW down 5% or more over 63 sessions -> KOSPI in USD over the next 63 Korean sessions "
       "vs its all-days average.",
       {"driver": FX["KRW"], "lookback": 63, "threshold": -0.05, "target": "KRX:KOSPI", "in": "USD",
        "entry": "next KRX session"},
       "KOSPI USD return, next 63 sessions", 63, role="context"),
    _r("fx_asia_ccy_strong_own",
       "Strong Asian currency -> own market (context, pooled): on days when any of KRW/TWD/SGD/INR/THB/IDR is up 5% or "
       "more vs USD over 63 sessions, the average USD return of those markets over their next 63 sessions, vs the "
       "equal-weight Asia ex-Japan basket's all-days average.",
       {"markets": ASIA_EXJP, "lookback": 63, "threshold": 0.05, "horizon": 63, "min_markets": 4,
        "entry": "next session of each market"},
       "Triggered markets' USD return, next 63 sessions (else the basket)", 63, role="context"),
    # --- currency-strength leaderboard as a tilt --------------------------------------------------------
    _r("fx_strength_rank_tilt",
       "Currency-strength tilt: each day, rank 7 Asian markets (KOSPI, TAIEX, STI, Nifty, SET, JCI, Nikkei) by their "
       "currency's 63-session change vs USD; the 3 strongest-currency markets minus the 3 weakest, equal weight, in USD "
       "over the next 21 sessions, is above zero.",
       {"markets": ASIA7, "lookback": 63, "top": 3, "bottom": 3, "horizon": 21, "min_markets": 6,
        "entry": "next session of each market", "null": 0.0},
       "Top-3 minus bottom-3 USD return spread, next 21 sessions", 21),
    # --- the board's Trend chip -------------------------------------------------------------------------
    _r("fx_trend_fade_dxy",
       "Trend-chip fade (replaces the unreproducible 't -6.9' claim): when DXY's trend chip reads 'up' (DXY above its "
       "50-session average, which is above its 200-session average), DXY's change over the next 21 sessions is BELOW "
       "its all-days average.",
       {"series": DXY, "sma_fast": 50, "sma_slow": 200, "state": "up", "horizon": 21},
       "DXY % change, next 21 sessions", 21),
]
# --- CFTC positioning extremes (leveraged funds, TFF) ---------------------------------------------------
for _c, (_code, _idx) in COT.items():
    for _side, _thr in (("long", 90.0), ("short", 10.0)):
        RULES.append(_r(
            f"fx_cot_{_c.lower()}_{_side}",
            f"COT crowding ({_c}, crowded {_side.upper()}): leveraged funds' net futures position as a share of open "
            f"interest at or {'above the 90th' if _side == 'long' else 'below the 10th'} percentile of its trailing "
            f"3 years -> the {_c} currency index ({_idx}) over the next 63 sessions "
            f"{'falls short of' if _side == 'long' else 'beats'} its all-days average (a contrarian read). Positions are "
            f"as of Tuesday and published Friday: lagged 3 business days, then the next index session.",
            {"cot_long": f"COT3:{_code}_F_LMP_L", "cot_short": f"COT3:{_code}_F_LMP_S", "cot_oi": f"COT3:{_code}_F_OI",
             "index": _idx, "pctl_window_weeks": 156, "pctl_min_weeks": 104, "threshold_pctl": _thr,
             "publish_lag_bd": 3, "horizon": 63},
            f"{_idx} % change, next 63 sessions", 63))
# --- realised-vol range cone calibration -----------------------------------------------------------------
for _c in CONE_CCYS:
    RULES.append(_r(
        f"fx_cone_{_c.lower()}",
        f"Range-cone calibration ({_c}): the +/-2 sigma one-month band, sigma = 20-session realised vol x sqrt(21/252), "
        f"contains the next 21-session USD/{_c} move a share of the time that differs from the normal-curve 95.45%. "
        f"(+/-1 sigma and the 63-session band are reported alongside.)",
        {"fx": FX[_c], "rv_window": 20, "horizon": 21, "k": 2.0, "nominal": NORMAL_2S,
         "also": {"k1_nominal": NORMAL_1S, "horizon_3m": 63}},
        f"share of 21-session USD/{_c} moves inside +/-2 sigma", 21, metric="sign_odds", role="context"))

RULE_BY_ID = {r["id"]: r for r in RULES}


# =================================================================== helpers
def _series(W: pd.DataFrame, sym: str) -> pd.Series:
    return W[sym].dropna() if sym in W.columns else pd.Series(dtype=float)


def _asof(x: pd.Series, idx: pd.DatetimeIndex, limit: int = 3) -> pd.Series:
    """x (own calendar) read on idx dates: the last print on or before each date,
    at most `limit` rows stale."""
    u = x.reindex(x.index.union(idx)).ffill(limit=limit)
    return u.reindex(idx)


def _chg(s: pd.Series, n: int) -> pd.Series:
    return s / s.shift(n) - 1.0


def _in_usd(W: pd.DataFrame, index_sym: str, ccy: str) -> pd.Series:
    p = _series(W, index_sym)
    x = _asof(_series(W, FX[ccy]), p.index)
    return (p / x).dropna()


def _entry_after(y_target: pd.Series, driver_idx: pd.DatetimeIndex) -> pd.Series:
    """For each driver date d, y_target at the first target session STRICTLY
    after d (the driver closes after the target: NY FX close -> next Asia
    session). NaN when there is none."""
    y = y_target
    pos = y.index.searchsorted(driver_idx, side="right")
    vals = np.full(len(driver_idx), np.nan)
    ok = pos < len(y)
    vals[ok] = y.to_numpy(float)[pos[ok]]
    return pd.Series(vals, driver_idx)


def _next_cond(cond_driver: pd.Series, target_idx: pd.DatetimeIndex, lag: int = 0, ffill: int = 5) -> pd.Series:
    a = L.align_signal(cond_driver.astype(float), target_idx, lag_sessions=lag, mode="next", ffill_limit=ffill)
    return a.fillna(0.0) >= 0.5


def _boot_mean(y: np.ndarray, block: int, n_boot: int = L.N_BOOT, seed: int = L.SEED) -> np.ndarray:
    """Circular moving-block bootstrap draws of mean(y) (same scheme as
    insights_lib.block_bootstrap_diff)."""
    n = len(y)
    Lb = max(1, int(block))
    nb = n // Lb + 1
    rng = np.random.default_rng(seed)
    ar = np.arange(Lb)
    out = np.empty(n_boot)
    for b in range(n_boot):
        idx = ((rng.integers(0, n, nb)[:, None] + ar).ravel()[:n]) % n
        out[b] = y[idx].mean()
    return out


def _const_evidence(r: dict, y: pd.Series, const: float, ctx: dict, start=None, sign_k=None, extra=None) -> dict:
    """Evidence for an ALWAYS-ON rule whose claim is 'mean of y differs from a
    constant' (the strength-rank spread vs 0; a band's hold-rate vs its normal
    coverage). Same bootstrap, split-half, non-overlap and label machinery as
    insights_lib.make_evidence; the condition is every day, so n_episodes is
    reported as the number of non-overlapping windows (always_on=True)."""
    ledger = ctx.get("ledger", BR.LEDGER)
    st = BR.check_rule(r, ledger)
    h = r["horizon"]
    y = y.dropna()
    if start is not None:
        y = y[y.index >= pd.Timestamp(start)]
    yv = y.to_numpy(float)
    n = len(yv)
    point = float(yv.mean() - const) if n else float("nan")
    draws = _boot_mean(yv, h) - const if n >= 2 * h else np.array([])
    ev_ci = ev_ci90 = None
    p = None
    if draws.size >= 50:
        lo, hi = np.quantile(draws, [0.025, 0.975])
        lo9, hi9 = np.quantile(draws, [0.05, 0.95])
        ev_ci, ev_ci90 = [L._f(lo), L._f(hi)], [L._f(lo9), L._f(hi9)]
        p = max(2 * min((draws <= 0).mean(), (draws >= 0).mean()), 1.0 / draws.size)
    mid = n // 2
    halves = [L._f(yv[:mid].mean() - const) if mid >= 5 else None, L._f(yv[mid:].mean() - const) if n - mid >= 5 else None]
    no = y.iloc[::h]
    rng = np.random.default_rng(L.SEED + 1)
    ci_no = None
    if len(no) >= 5:
        d = no.to_numpy(float)[rng.integers(0, len(no), (L.N_BOOT, len(no)))].mean(1) - const
        ci_no = [L._f(np.quantile(d, 0.025)), L._f(np.quantile(d, 0.975))]
    sigma = L._f(y.std(ddof=1)) if n > 1 else None
    ev = {
        "rule": r["text"], "rule_id": r["id"], "rule_hash": BR.hash_rule(r), "target": r["target"], "horizon": h,
        "n": int(n), "n_eff": int(len(no)), "n_episodes": int(len(no)), "always_on": True,
        "hit": L._f((yv > 0).mean()) if n else None,
        "median": L._f(np.median(yv)) if n else None, "mean": L._f(yv.mean()) if n else None,
        "base": L._f(const), "base_raw": L._f(const), "diff": L._f(point),
        "ci": ev_ci, "ci_level": L.CI_LEVEL, "ci90": ev_ci90, "ci_nonoverlap": ci_no,
        "method": f"moving-block bootstrap of mean(y) - {const:g} (circular, block {h}, {L.N_BOOT} draws, seed {L.SEED}); "
                  f"always-on rule: n_eff = n_episodes = non-overlapping {h}-session windows",
        "metric": r["metric"], "p_boot": L._f(min(1.0, p)) if p is not None else None,
        "split_half": halves, "q_bh": None,
        "span": [str(y.index.min().date()), str(y.index.max().date())] if n else None,
        "sigma_target": sigma, "material": L.materiality(point, sigma), "role": r["role"],
        "post_hoc": bool(r.get("post_hoc")) or st == "changed",
        "measured_at": ctx["measured_at"], "face": FACE, "ledger": st,
    }
    if sign_k is not None:  # hold-rate: Wilson on the non-overlapping windows vs the nominal coverage
        k = float(no.sum())  # y is the 0/1 inside-the-band indicator
        w = L.wilson(k, len(no))
        ev["wilson"] = [L._f(w[0]), L._f(w[1])]
        ev["wilson_ref"] = float(sign_k)
    if extra:
        ev.update(extra)
    ev["label"], ev["reasons"] = L.label(ev, None, with_reasons=True)
    return ev


def _measure(r: dict, y: pd.Series, cond: pd.Series, ctx: dict, **kw) -> dict:
    ev = BR.measure_rule(r, y, cond, ledger=ctx.get("ledger", BR.LEDGER), measured_at=ctx["measured_at"], **kw)
    ev.pop("_draws", None)
    return ev


# ============================================================ panel loading
def load_panel(end=None) -> pd.DataFrame:
    syms = sorted({SPY, DXY, *FX.values(), *ASIA7.keys()}
                  | {v[1] for v in COT.values()}
                  | {f"COT3:{v[0]}_F_{k}" for v in COT.values() for k in ("LMP_L", "LMP_S", "OI")})
    W = L.load(syms, start=HIST_START, end=end)
    return W


# ============================================================ rule measures
def cushion(W: pd.DataFrame, r: dict, ctx: dict) -> dict:
    p = r["params"]
    eq = _series(W, p["equity"])
    fx = _asof(_series(W, p["fx"]), eq.index)
    h = p["window"]
    eq_r = _chg(eq, h)
    fx_r = _chg(fx, h)
    start = pd.Timestamp(p["start"])
    span = eq_r.index >= start
    thr = eq_r[span].quantile(p["decile"])
    cond = (eq_r <= thr) & span
    ev = _measure(r, fx_r, cond, ctx, start=p["start"])
    # critic item 6: the 21 phases of the non-overlapping monthly grid
    eq_home = _chg(eq * fx, h)          # SPY in home currency (SGD or INR)
    rows = []
    d = pd.DataFrame({"eqr": eq_r, "fx": fx_r, "home": eq_home})[span].dropna()
    for ph in range(p["phases"]):
        g = d.iloc[ph::h]
        w = g[g.eqr <= g.eqr.quantile(p["decile"])]
        if len(w) < 5:
            continue
        rows.append({"n": len(w), "mean": w.fx.mean(), "diff": w.fx.mean() - g.fx.mean(), "hit": (w.fx > 0).mean(),
                     "ratio": w.home.mean() / w.eqr.mean() if w.eqr.mean() else np.nan,
                     "eq": w.eqr.mean(), "home": w.home.mean()})
    P = pd.DataFrame(rows)
    if len(P):
        ev["phases"] = {
            "k": int(len(P)), "n_per_phase": int(P["n"].median()),
            "median_mean": L._f(P["mean"].median()), "median_diff": L._f(P["diff"].median()),
            "min_mean": L._f(P["mean"].min()), "max_mean": L._f(P["mean"].max()),
            "median_hit": L._f(P["hit"].median()), "min_hit": L._f(P["hit"].min()), "max_hit": L._f(P["hit"].max()),
            "median_ratio": L._f(P["ratio"].median()), "median_eq": L._f(P["eq"].median()),
            "median_home": L._f(P["home"].median()),
            "note": "Worst-decile months on each of the 21 offsets of a non-overlapping 21-session grid; "
                    "ratio = SPY's worst-decile move in the home currency / in USD.",
        }
    ev["decile_threshold"] = L._f(thr)
    return ev


def _basket_entry(W: pd.DataFrame, markets: dict, h: int, driver_idx: pd.DatetimeIndex) -> pd.DataFrame:
    """Per market: USD forward h-session return entered at the first session of
    that market after each driver date (columns = markets, index = driver dates)."""
    out = {}
    for m, c in markets.items():
        u = _in_usd(W, m, c)
        out[m] = _entry_after(L.fwd_return(u, h), driver_idx)
    return pd.DataFrame(out)


def dollar_regime(W: pd.DataFrame, r: dict, ctx: dict) -> dict:
    p = r["params"]
    dxy = _series(W, p["driver"])
    h = r["horizon"]
    F = _basket_entry(W, ASIA_EXJP, h, dxy.index)
    y = F.mean(axis=1, skipna=True).where(F.notna().sum(axis=1) >= p["min_markets"])
    ch = _chg(dxy, p["lookback"])
    cond = ch >= p["threshold"] if p["threshold"] > 0 else ch <= p["threshold"]
    return _measure(r, y, cond, ctx, start=SAMPLE_START)


def single_shock(W: pd.DataFrame, r: dict, ctx: dict) -> dict:
    p = r["params"]
    drv = _series(W, p["driver"])
    ch = _chg(drv, p["lookback"])
    cond_d = ch >= p["threshold"] if p["threshold"] > 0 else ch <= p["threshold"]
    tgt = p["target"]
    if p.get("in") == "USD":
        px = _in_usd(W, tgt, ASIA7[tgt])
    else:
        px = _series(W, tgt)
    y = L.fwd_return(px, r["horizon"])
    cond = _next_cond(cond_d, px.index)
    return _measure(r, y, cond, ctx, start=SAMPLE_START)


def ccy_strong_pooled(W: pd.DataFrame, r: dict, ctx: dict) -> dict:
    p = r["params"]
    h = r["horizon"]
    drv_idx = _series(W, FX["SGD"]).index            # FX_IDC session calendar
    F = _basket_entry(W, ASIA_EXJP, h, drv_idx)
    trig = pd.DataFrame({m: (-_chg(_series(W, FX[c]), p["lookback"])).reindex(drv_idx) >= p["threshold"]
                         for m, c in ASIA_EXJP.items()})
    basket = F.mean(axis=1, skipna=True).where(F.notna().sum(axis=1) >= p["min_markets"])
    trig_ret = F.where(trig).mean(axis=1, skipna=True)
    anyt = trig.any(axis=1) & trig_ret.notna()
    y = basket.where(~anyt, trig_ret)
    ev = _measure(r, y, anyt, ctx, start=SAMPLE_START)
    ev["events_by_market"] = {m: int(L.episodes(trig[m] & F[m].notna(), h)) for m in ASIA_EXJP}
    return ev


def strength_rank(W: pd.DataFrame, r: dict, ctx: dict) -> dict:
    p = r["params"]
    h = r["horizon"]
    drv_idx = _series(W, FX["SGD"]).index
    F = _basket_entry(W, p["markets"], h, drv_idx)
    S = pd.DataFrame({m: (-_chg(_series(W, FX[c]), p["lookback"])).reindex(drv_idx) for m, c in p["markets"].items()})
    ok = S.notna() & F.notna()
    spread = pd.Series(np.nan, drv_idx)
    Sv, Fv, Ov = S.to_numpy(float), F.to_numpy(float), ok.to_numpy()
    for i in range(len(drv_idx)):
        k = np.flatnonzero(Ov[i])
        if len(k) < p["min_markets"]:
            continue
        order = k[np.argsort(Sv[i, k])]
        spread.iloc[i] = Fv[i, order[-p["top"]:]].mean() - Fv[i, order[:p["bottom"]]].mean()
    return _const_evidence(r, spread, p["null"], ctx, start=SAMPLE_START)


def trend_fade(W: pd.DataFrame, r: dict, ctx: dict) -> dict:
    p = r["params"]
    s = _series(W, p["series"])
    f, sl = s.rolling(p["sma_fast"]).mean(), s.rolling(p["sma_slow"]).mean()
    cond = (s > f) & (f > sl)
    y = L.fwd_return(s, r["horizon"])
    return _measure(r, y, cond, ctx, start=SAMPLE_START)


def cot_extreme(W: pd.DataFrame, r: dict, ctx: dict) -> dict:
    p = r["params"]
    lo, sh, oi = (_series(W, p[k]) for k in ("cot_long", "cot_short", "cot_oi"))
    net = ((lo - sh) / oi).dropna()
    pc = L.rolling_pctl(net, window=p["pctl_window_weeks"], min_periods=p["pctl_min_weeks"])
    ext = pc >= p["threshold_pctl"] if p["threshold_pctl"] >= 50 else pc <= p["threshold_pctl"]
    idx = _series(W, p["index"])
    cond = _next_cond(ext, idx.index, lag=p["publish_lag_bd"], ffill=5)
    y = L.fwd_return(idx, r["horizon"])
    ev = _measure(r, y, cond, ctx, start=SAMPLE_START)
    ev["today_pctl"] = L._f(pc.iloc[-1]) if len(pc) else None
    ev["today_week"] = str(pc.index[-1].date()) if len(pc) else None
    return ev


def cone(W: pd.DataFrame, r: dict, ctx: dict) -> dict:
    p = r["params"]
    s = _series(W, p["fx"])
    lr = np.log(s).diff()
    rv = lr.rolling(p["rv_window"]).std() * math.sqrt(252)
    out = {}
    for hh in (p["horizon"], p["also"]["horizon_3m"]):
        sig = rv * math.sqrt(hh / 252)
        mv = np.log(s.shift(-hh) / s)
        d = pd.DataFrame({"sig": sig, "mv": mv}).dropna()
        d = d[d.index >= pd.Timestamp(SAMPLE_START)]
        in1, in2 = (d.mv.abs() <= d.sig), (d.mv.abs() <= 2 * d.sig)
        no = d.iloc[::hh]
        for k, ins, nom in (("1s", in1, NORMAL_1S), ("2s", in2, NORMAL_2S)):
            kk = float((no.mv.abs() <= (1 if k == "1s" else 2) * no.sig).sum())
            w = L.wilson(kk, len(no))
            out[f"hold_{k}_{hh}"] = {"rate": L._f(ins.mean()), "n_nonoverlap": int(len(no)),
                                     "rate_nonoverlap": L._f(kk / len(no)) if len(no) else None,
                                     "wilson": [L._f(w[0]), L._f(w[1])], "nominal": nom}
        if hh == p["horizon"]:
            y = in2.astype(float)
    # y is the 0/1 'inside the band' indicator; the claim is its mean vs the nominal coverage
    ev = _const_evidence(r, y, p["nominal"], ctx, sign_k=p["nominal"], extra={"hold": out})
    # hit/median for a 0/1 indicator: report the hold-rate itself
    ev["hit"] = ev["mean"]
    ev["median"] = None
    return ev


DISPATCH = {
    "fx_cushion_sgd": cushion, "fx_cushion_inr": cushion, "fx_cushion_sgd_2016": cushion, "fx_cushion_inr_2016": cushion,
    "fx_strong_dollar_asia": dollar_regime, "fx_weak_dollar_asia": dollar_regime,
    "fx_inr_shock_nifty": single_shock, "fx_yen_spike_nikkei": single_shock, "fx_krw_weak_kospi": single_shock,
    "fx_twd_weak_taiex": single_shock, "fx_krw_strong_kospi": single_shock,
    "fx_asia_ccy_strong_own": ccy_strong_pooled, "fx_strength_rank_tilt": strength_rank,
    "fx_trend_fade_dxy": trend_fade,
}
for _r0 in RULES:
    if _r0["id"].startswith("fx_cot_"):
        DISPATCH[_r0["id"]] = cot_extreme
    elif _r0["id"].startswith("fx_cone_"):
        DISPATCH[_r0["id"]] = cone


def measure(ctx: dict | None = None) -> dict:
    """{evidence_id: evidence} for every FX rule. One failing rule is recorded
    as an error entry in ctx['errors'] and skipped; it never empties the face."""
    ctx = ctx if ctx is not None else {}
    ctx.setdefault("measured_at", _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    W = ctx.get("panel")
    if W is None:
        W = load_panel(ctx.get("end"))
    out, errs = {}, ctx.setdefault("errors", {})
    for r in RULES:
        try:
            ev = DISPATCH[r["id"]](W, r, ctx)
            ev.pop("_draws", None)
            out[r["id"]] = ev
        except Exception as e:  # pragma: no cover - reported, not raised
            errs[r["id"]] = f"{type(e).__name__}: {e}"[:300]
    return out


def write_part(evs: dict, path: Path = OUT, errors: dict | None = None) -> Path:
    """data/insights_basetable_fx.json: this face's rows with raw p-values
    (q_bh None; the assembler applies BH across every face)."""
    obj = {"schema": 1, "face": FACE, "measured_at": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "n_rules": len(RULES), "errors": errors or {},
           "evidence": {k: L.public_evidence(v) for k, v in sorted(evs.items())}}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, sort_keys=True, default=str))
    os.replace(tmp, path)
    return path


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", default=None, help="rule-ledger path (dry runs: a scratch file)")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    ctx = {}
    if a.ledger:
        ctx["ledger"] = Path(a.ledger)
    import time
    t = time.time()
    evs = measure(ctx)
    write_part(evs, Path(a.out), ctx.get("errors"))
    print(f"fx: {len(evs)} evidence rows in {time.time() - t:.1f}s -> {a.out}; errors: {ctx.get('errors')}")
    for k, e in evs.items():
        ci = e.get("ci") or [None, None]
        print(f"{k:26s} n={e['n']:5d} neff={e['n_eff']:4d} ep={e['n_episodes']:4d} diff={e['diff']} ci={ci} "
              f"halves={e['split_half']} {e['label']}")
