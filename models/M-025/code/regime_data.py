"""M-025 regime model — point-in-time panel: features and labels on the SPY session calendar.

Everything here is pure pandas on series that come from data/xasset_history.parquet (TradingView bars,
final only) through pipeline/insights_lib.load(). No network. The label definition is SPEC.md's, verbatim:

  y(t) = 1 if SPY_close(t+21)/SPY_close(t) - 1 < -0.05
              OR VIX_close(t+21) > Q0.80 of the 252 VIX closes ending at (and including) session t+21

Timing (decision at/after the US close of t):
  * SPY, VIX, USI:ADD: same session t (US closes).
  * FRED series (HY OAS, 10y-3m): value dated d is published the next business morning -> used from d+1
    (insights_lib.align_signal lag 1, mode 'same'), exactly as pipeline/baserates/gauges.py does.
  * FX (AUDJPY), DXY, COMEX futures: their bar dated d closes ~17:00 ET, after the cash close, so it enters
    at the first SPY session strictly after d (mode 'next').
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]          # .../sp500-dashboard
PIPE = ROOT / "pipeline"
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

H = 21
DROP = -0.05
VIX_Q = 0.80
VIX_WIN = 252
PANEL_START = "2000-01-03"

SYM = {
    "spy": "AMEX:SPY",
    "vix": "CBOE:VIX",
    "add": "USI:ADD",
    "hy_oas": "FRED:BAMLH0A0HYM2",
    "t10y3m": "FRED:T10Y3M",
    "audjpy": "FX:AUDJPY",
    "dxy": "TVC:DXY",
    "hg_adj": "COMEX:HG1!@adj",
    "hg": "COMEX:HG1!",
    "gc_adj": "COMEX:GC1!@adj",
    "gc": "COMEX:GC1!",
}

# candidate features in SPEC priority order (s5th replaced by breadth_add21, experiments.log E001)
CANDIDATES = [
    "vix_log", "vix_pct1y", "spy_ret21", "spy_vs200", "rv21_log", "breadth_add21", "hy_oas",
    "hy_oas_chg21", "curve_10y3m", "curve_chg63", "audjpy_ret21", "dxy_ret21", "cuau_ret63",
]
PERSISTENCE = ["vix_pct1y", "spy_ret21"]          # B1: the label's own inputs, today

FEATURE_DOC = {
    # name: (definition, source, availability, expected sign vs risk-off, where else used)
    "vix_log": ("ln VIX close", "CBOE:VIX", "same session", "+", "label VIX leg (at t+21)"),
    "vix_pct1y": ("share of the trailing 252 VIX closes (incl. t) at or below VIX_t", "CBOE:VIX",
                  "same session", "+", "label VIX leg (same rule at t: persistence term)"),
    "spy_ret21": ("SPY_t / SPY_t-21 - 1", "AMEX:SPY", "same session", "-", "label SPY leg (trailing: persistence)"),
    "spy_vs200": ("ln(SPY_t / SMA200)", "AMEX:SPY", "same session", "-", "six-flag 'trend' (on SPX)"),
    "rv21_log": ("ln annualised s.d. of 21 daily SPY log returns", "AMEX:SPY", "same session", "+", "-"),
    "breadth_add21": ("mean NYSE net advances over 21 sessions / s.d. of daily net advances over 252",
                      "USI:ADD", "same session", "-", "-"),
    "hy_oas": ("ICE BofA US HY OAS, pt", "FRED:BAMLH0A0HYM2", "lag 1 business day", "+", "six-flag 'credit' (change)"),
    "hy_oas_chg21": ("HY OAS change over 21 FRED observations, pt", "FRED:BAMLH0A0HYM2", "lag 1 business day",
                     "+", "six-flag 'credit' (>= 0.30)"),
    "curve_10y3m": ("10y minus 3m Treasury, pt", "FRED:T10Y3M", "lag 1 business day", "?", "-"),
    "curve_chg63": ("10y-3m change over 63 observations, pt", "FRED:T10Y3M", "lag 1 business day", "?", "-"),
    "audjpy_ret21": ("ln AUDJPY change over 21 FX sessions", "FX:AUDJPY", "next SPY session", "-", "-"),
    "dxy_ret21": ("ln DXY change over 21 sessions", "TVC:DXY", "next SPY session", "+", "-"),
    "cuau_ret63": ("63-session sum of roll-free log returns, copper minus gold", "COMEX:HG1!@adj, COMEX:GC1!@adj",
                   "next SPY session", "-", "-"),
}


# ------------------------------------------------------------------ loading
def load_raw(start: str = "1990-01-01", end=None) -> dict:
    """Series dict keyed like SYM, each on its own calendar (final bars only)."""
    import insights_lib as L
    w = L.load(list(SYM.values()), start=start, end=end)
    return {k: w[v].dropna() for k, v in SYM.items() if v in w.columns and w[v].notna().any()}


def _align(sig: pd.Series, cal: pd.DatetimeIndex, lag: int, mode: str, ffill_limit: int = 5) -> pd.Series:
    """insights_lib.align_signal, re-implemented locally so the module also runs without the pipeline
    (tests). Same semantics: publication lag in business days, then the first target session on/after
    (mode 'same') or strictly after (mode 'next') the lagged date; latest wins; ffill <= ffill_limit."""
    s = sig.dropna()
    if s.empty:
        return pd.Series(np.nan, index=cal)
    d = s.index.values.astype("datetime64[D]")
    if lag:
        d = np.busday_offset(d, lag, roll="forward")
    tidx = pd.DatetimeIndex(cal)
    pos = tidx.searchsorted(pd.DatetimeIndex(d), side="right" if mode == "next" else "left")
    ok = pos < len(tidx)
    out = pd.Series(s.values[ok], index=tidx[pos[ok]])
    out = out[~out.index.duplicated(keep="last")].reindex(tidx)
    return out.ffill(limit=ffill_limit) if ffill_limit else out


def _pct_rank_trailing(s: pd.Series, n: int) -> pd.Series:
    """share of the trailing n values (incl. today) that are <= today's value; NaN until n values."""
    a = s.to_numpy(float)
    out = np.full(len(a), np.nan)
    if len(a) >= n:
        from numpy.lib.stride_tricks import sliding_window_view
        win = sliding_window_view(a, n)
        out[n - 1:] = (win <= win[:, -1:]).mean(axis=1)
    return pd.Series(out, s.index)


def vix_state(vix: pd.Series) -> pd.DataFrame:
    """On VIX's own calendar: q80 of the trailing 252 closes (incl. today; pandas linear interpolation)
    and the state VIX > q80."""
    v = vix.dropna().astype(float)
    q = v.rolling(VIX_WIN, min_periods=VIX_WIN).quantile(VIX_Q)
    st = (v > q).astype(float).where(q.notna())
    return pd.DataFrame({"vix": v, "q80": q, "state": st})


# ------------------------------------------------------------------ labels
def build_labels(spy: pd.Series, vix: pd.Series, h: int = H) -> pd.DataFrame:
    """Labels on the SPY calendar. y, y_spy, y_vix (terminal, SPEC), y_s1 (path sensitivity), r21."""
    spy = spy.dropna().astype(float)
    cal = spy.index
    vs = vix_state(vix)
    # VIX on the SPY calendar: latest VIX close at or before the SPY session (<= 3 sessions stale)
    vst = vs["state"].reindex(cal, method="ffill", limit=3)
    vix_on = vs["vix"].reindex(cal, method="ffill", limit=3)
    q_on = vs["q80"].reindex(cal, method="ffill", limit=3)
    r21 = spy.shift(-h) / spy - 1.0
    y_spy = (r21 < DROP).astype(float).where(r21.notna())
    y_vix = vst.shift(-h)
    y = ((y_spy == 1) | (y_vix == 1)).astype(float).where(y_spy.notna() & y_vix.notna())
    # path sensitivity S1: any VIX state in t+1..t+h
    a = vst.to_numpy(float)
    anyv = np.full(len(a), np.nan)
    if len(a) > h:
        from numpy.lib.stride_tricks import sliding_window_view
        win = sliding_window_view(a[1:], h)          # win[i] = a[i+1 : i+1+h]
        has_nan = np.isnan(win).any(axis=1)
        mx = np.nanmax(np.where(np.isnan(win), -1, win), axis=1)
        anyv[: len(mx)] = np.where(has_nan, np.nan, (mx >= 1).astype(float))
    y_vix_any = pd.Series(anyv, cal)
    y_s1 = ((y_spy == 1) | (y_vix_any == 1)).astype(float).where(y_spy.notna() & y_vix_any.notna())
    # the label's state TODAY (persistence reference, descriptive)
    r21_back = spy / spy.shift(h) - 1.0
    y_now = ((r21_back < DROP) | (vst == 1)).astype(float).where(r21_back.notna() & vst.notna())
    return pd.DataFrame({"y": y, "y_spy": y_spy, "y_vix": y_vix, "y_s1": y_s1, "r21": r21,
                         "y_now": y_now, "vix": vix_on, "vix_q80": q_on}, index=cal)


# ------------------------------------------------------------------ features
def build_features(raw: dict) -> pd.DataFrame:
    """All candidate features on the SPY calendar (NaN where an input is missing or warming up)."""
    spy = raw["spy"].dropna().astype(float)
    cal = spy.index
    f = pd.DataFrame(index=cal)
    vix = raw["vix"].dropna().astype(float)
    f["vix_log"] = np.log(vix).reindex(cal, method="ffill", limit=3)
    f["vix_pct1y"] = _pct_rank_trailing(vix, VIX_WIN).reindex(cal, method="ffill", limit=3)
    f["spy_ret21"] = spy / spy.shift(H) - 1.0
    f["spy_vs200"] = np.log(spy / spy.rolling(200, min_periods=200).mean())
    lr = np.log(spy).diff()
    f["rv21_log"] = np.log(lr.rolling(21, min_periods=21).std() * np.sqrt(252))
    if "add" in raw:
        add = raw["add"].dropna().astype(float)
        br = add.rolling(21, min_periods=21).mean() / add.rolling(252, min_periods=252).std()
        f["breadth_add21"] = _align(br, cal, 0, "same")
    if "hy_oas" in raw:
        oas = raw["hy_oas"].dropna().astype(float)
        f["hy_oas"] = _align(oas, cal, 1, "same")
        f["hy_oas_chg21"] = _align(oas - oas.shift(H), cal, 1, "same")
    if "t10y3m" in raw:
        c = raw["t10y3m"].dropna().astype(float)
        f["curve_10y3m"] = _align(c, cal, 1, "same")
        f["curve_chg63"] = _align(c - c.shift(63), cal, 1, "same")
    if "audjpy" in raw:
        a = raw["audjpy"].dropna().astype(float)
        f["audjpy_ret21"] = _align(np.log(a / a.shift(H)), cal, 0, "next")
    if "dxy" in raw:
        d = raw["dxy"].dropna().astype(float)
        f["dxy_ret21"] = _align(np.log(d / d.shift(H)), cal, 0, "next")
    if all(k in raw for k in ("hg_adj", "hg", "gc_adj", "gc")):
        rc = _roll_free(raw["hg_adj"], raw["hg"])
        rg = _roll_free(raw["gc_adj"], raw["gc"])
        both = pd.concat([np.log1p(rc), np.log1p(rg)], axis=1, keys=["c", "g"]).dropna()
        cuau = (both.c - both.g).rolling(63, min_periods=63).sum()
        f["cuau_ret63"] = _align(cuau, cal, 0, "next")
    return f[[c for c in CANDIDATES if c in f.columns]]


def _roll_free(adj: pd.Series, unadj: pd.Series, floor: float = -0.5) -> pd.Series:
    """insights_lib.roll_free_returns: diff(back-adjusted) / previous UNADJUSTED close, floored."""
    a, u = adj.dropna().astype(float).align(unadj.dropna().astype(float), join="inner")
    return (a.diff() / u.shift(1)).clip(lower=floor)


def six_flag_count(cal: pd.DatetimeIndex) -> pd.Series:
    """B2 input: the six pre-registered Macro risk flags' count (pipeline/baserates/gauges.py
    risk_panel, imported read-only) on the SPY calendar; NaN where any flag input is missing."""
    try:
        from baserates import gauges as G
        p = G.risk_panel()
    except Exception as e:                                   # pragma: no cover - environment dependent
        print(f"WARN six_flag_count unavailable: {type(e).__name__}: {e}")
        return pd.Series(np.nan, index=cal)
    cnt = p["count"].where(p["valid"]) if "count" in p.columns else pd.Series(np.nan, index=p.index)
    return cnt.reindex(cal)


def build_panel(raw: dict | None = None, with_flags: bool = True) -> pd.DataFrame:
    """Features + labels (+ B2's flag count) on the SPY calendar from PANEL_START."""
    raw = raw if raw is not None else load_raw()
    feats = build_features(raw)
    labs = build_labels(raw["spy"], raw["vix"])
    panel = feats.join(labs, how="left")
    if with_flags:
        panel["flag_count"] = six_flag_count(panel.index)
    return panel.loc[panel.index >= pd.Timestamp(PANEL_START)]


def first_complete(panel: pd.DataFrame, cols) -> pd.Timestamp | None:
    ok = panel[list(cols)].notna().all(axis=1)
    return panel.index[ok.to_numpy()][0] if ok.any() else None
