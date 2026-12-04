"""M-026 shared constants and pure functions: implied-move formulas, losses, clustered inference, BH.

No I/O here beyond path constants, so every function is unit-testable without data (tests/test_model_earnings_move.py).
Units: moves are in PERCENT (3.9 = 3.9 %), IV30 in vol points (32.5 = 32.5 % annualised), as in iv_history.parquet.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]          # .../sp500-dashboard
MDIR = ROOT / "models" / "M-026"
ART = MDIR / "artifacts"
FOLDS = ART / "folds"
FWD = MDIR / "forward"
DATA = ROOT / "data"
WEB = ROOT / "web" / "data"
LEDGER = DATA / "earnings_ledger.parquet"
OHLCV = DATA / "ohlcv.parquet"
BENCH = DATA / "benchmarks.parquet"
IVH = DATA / "iv_history.parquet"
UNIVERSE = DATA / "universe.csv"
FUNDAMENTALS = WEB / "fundamentals.json"
ROTATION = WEB / "rotation.json"
OPTIONS = WEB / "options.json"
CALENDAR = WEB / "earnings_calendar.json"
OUT_JSON = WEB / "earnings_moves.json"
PANEL = ART / "panel.parquet"
PANEL_META = ART / "panel_meta.json"
RESULTS = ART / "results.json"
FIT_FINAL = ART / "fit_final.joblib"
ISSUED = FWD / "issued.parquet"
SCOREBOARD = FWD / "scoreboard.json"

# ---- frozen by SPEC.md -------------------------------------------------------------------------------------------
SIZE_EDGES = ((200e9, "mega"), (10e9, "large"), (2e9, "mid"), (0.0, "small"))   # == build_earnings_ledger.SIZE_EDGES
START = "2016-10-03"           # first reaction date in the panel (bars start 2016-07; features need ~63 sessions)
MIN_PRICE = 5.0                # C(T-1) floor, $
MIN_ADV = 2e6                  # median 63-session dollar volume floor, $
MAX_ABS_RET = 1.5              # E2's data-error guard on the reaction-day return
LOG_EPS = 0.1                  # target transform log(y + 0.1), y in percent
IV_PRE_LAG = 25                # sessions before R: the last IV30 whose 30-day window excludes the event
IV_PCT_WIN, IV_PCT_MIN = 252, 40
HIST_K, HIST_MIN_B2 = 8, 4     # trailing events kept / needed for the B2 baseline
EMBARGO_DAYS = 7
QS = (0.25, 0.5, 0.75)
SQRT_2_PI = math.sqrt(2.0 / math.pi)
HALFNORM_Z = {0.25: 0.31863936396437514, 0.5: 0.6744897501960817, 0.75: 1.1503493803760079}  # Phi^-1((1+p)/2)
SEED = 26
# NYSE full-day closures AFTER the bar store's last session (inside the store the SPY bar dates are the calendar)
NYSE_CLOSED = ("2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
               "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24")


def size_bucket(mcap):
    """build_earnings_ledger.size_bucket, verbatim semantics (None for missing / non-positive)."""
    try:
        m = float(mcap)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(m) or m <= 0:
        return None
    for edge, name in SIZE_EDGES:
        if m >= edge:
            return name
    return None


# ---- implied moves -------------------------------------------------------------------------------------------------
def implied_move_brief(iv, dte):
    """B1, the brief's formula: sqrt(2/pi) * IV30 * sqrt(dte/365). iv in vol points -> percent. Vectorised."""
    iv = np.asarray(iv, dtype=float)
    dte = np.maximum(np.asarray(dte, dtype=float), 1.0)
    return SQRT_2_PI * iv * np.sqrt(dte / 365.0)


def implied_move_excess(iv, iv_pre, dte):
    """B1x: the event variance carried by IV30 at T-1 over its level before the event entered the window.
    total variance over the 30-day window = iv^2*30/365 (vol-pt^2); ex-event variance = iv_pre^2*29/365; the rest is
    the event. Floored at the diffusion move over dte days (a negative excess would mean the market prices no event
    premium at all). Returns E|move| in percent under a normal event distribution."""
    iv = np.asarray(iv, dtype=float)
    iv_pre = np.asarray(iv_pre, dtype=float)
    dte = np.maximum(np.asarray(dte, dtype=float), 1.0)
    ev = np.maximum(iv ** 2 * 30.0 - iv_pre ** 2 * 29.0, iv ** 2 * dte) / 365.0
    return SQRT_2_PI * np.sqrt(ev)


def halfnormal_q(point, q):
    """Quantile q of |N(0, s^2)| where the point forecast is the mean |move| (s = point / sqrt(2/pi))."""
    return np.asarray(point, dtype=float) / SQRT_2_PI * HALFNORM_Z[q]


def mae_optimal_scale(y, x):
    """argmin_k sum |y - k x| over x > 0: the x-weighted median of y/x."""
    y, x = np.asarray(y, float), np.asarray(x, float)
    ok = np.isfinite(y) & np.isfinite(x) & (x > 0)
    if ok.sum() == 0:
        return float("nan")
    r, w = y[ok] / x[ok], x[ok]
    o = np.argsort(r)
    cw = np.cumsum(w[o])
    return float(r[o][np.searchsorted(cw, 0.5 * cw[-1])])


# ---- losses ---------------------------------------------------------------------------------------------------------
def pinball(y, qhat, q):
    """Per-observation pinball (quantile) loss."""
    u = np.asarray(y, float) - np.asarray(qhat, float)
    return np.maximum(q * u, (q - 1.0) * u)


def pinball3(y, q25, q50, q75):
    """Mean of the q25/q50/q75 pinball losses, per observation."""
    return (pinball(y, q25, 0.25) + pinball(y, q50, 0.5) + pinball(y, q75, 0.75)) / 3.0


def coverage(y, lo, hi):
    y, lo, hi = (np.asarray(a, float) for a in (y, lo, hi))
    ok = np.isfinite(y) & np.isfinite(lo) & np.isfinite(hi)
    return float(np.mean((y[ok] >= lo[ok]) & (y[ok] <= hi[ok]))) if ok.any() else float("nan")


def to_log(y):
    return np.log(np.asarray(y, float) + LOG_EPS)


def from_log(z):
    return np.maximum(np.exp(np.asarray(z, float)) - LOG_EPS, 0.0)


# ---- inference ------------------------------------------------------------------------------------------------------
def cluster_mean_test(d, clusters):
    """Mean of d with a CR1 cluster-robust s.e. (regression of d on a constant), t with G-1 df, two-sided p.
    Events cluster in earnings season, so clusters are reaction weeks: same-week events share market shocks."""
    from scipy import stats
    d = np.asarray(d, float)
    cl = np.asarray(clusters)
    ok = np.isfinite(d)
    d, cl = d[ok], cl[ok]
    n = d.size
    if n < 3:
        return {"n": int(n), "G": 0, "mean": float("nan"), "se": float("nan"), "t": float("nan"), "p": float("nan")}
    m = d.mean()
    _, inv = np.unique(cl, return_inverse=True)
    G = int(inv.max() + 1)
    s = np.bincount(inv, weights=d - m)
    var = (s ** 2).sum() / n ** 2 * (G / (G - 1.0) if G > 1 else float("nan"))
    se = math.sqrt(var) if var > 0 else float("nan")
    t = m / se if se and np.isfinite(se) else float("nan")
    p = float(2 * stats.t.sf(abs(t), df=max(G - 1, 1))) if np.isfinite(t) else float("nan")
    return {"n": int(n), "G": G, "mean": float(m), "se": float(se), "t": float(t), "p": p}


def block_bootstrap_rel(l_model, l_base, clusters, n_draws=2000, seed=SEED):
    """95% CI of 1 - sum(l_model)/sum(l_base), resampling whole clusters (weeks) with replacement."""
    lm, lb = np.asarray(l_model, float), np.asarray(l_base, float)
    cl = np.asarray(clusters)
    ok = np.isfinite(lm) & np.isfinite(lb)
    lm, lb, cl = lm[ok], lb[ok], cl[ok]
    if lm.size < 3:
        return [float("nan"), float("nan")]
    _, inv = np.unique(cl, return_inverse=True)
    G = int(inv.max() + 1)
    sm, sb = np.bincount(inv, weights=lm, minlength=G), np.bincount(inv, weights=lb, minlength=G)
    rng = np.random.default_rng(seed)
    out = np.empty(n_draws)
    step = 250
    for i in range(0, n_draws, step):
        k = min(step, n_draws - i)
        w = rng.multinomial(G, np.full(G, 1.0 / G), size=k)
        out[i:i + k] = 1.0 - (w @ sm) / (w @ sb)
    return [float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))]


def bh_adjust(pvals):
    """Benjamini-Hochberg adjusted p-values (step-up, monotone); NaN stays NaN and does not count toward m."""
    p = np.asarray(pvals, float)
    out = np.full(p.shape, np.nan)
    ok = np.isfinite(p)
    m = int(ok.sum())
    if m == 0:
        return out
    idx = np.nonzero(ok)[0]
    o = np.argsort(p[idx])
    ranked = p[idx][o] * m / np.arange(1, m + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    out[idx[o]] = np.minimum(ranked, 1.0)
    return out


def spearman(x, y):
    from scipy import stats
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 10:
        return float("nan")
    return float(stats.spearmanr(x[ok], y[ok]).statistic)


def week_key(dates):
    """ISO year-week cluster key for an array of datetime64 dates."""
    import pandas as pd
    d = pd.to_datetime(pd.Series(np.asarray(dates)))
    iso = d.dt.isocalendar()
    return (iso["year"].astype(int) * 100 + iso["week"].astype(int)).to_numpy()


# ---- provenance -----------------------------------------------------------------------------------------------------
def md5_file(path, chunk=1 << 20):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def code_md5():
    """md5 over this model's code files (sorted), stamped onto every artefact."""
    h = hashlib.md5()
    for p in sorted((MDIR / "code").glob("*.py")):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def atomic_write_json(path, obj, **kw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w") as fh:
        json.dump(obj, fh, **kw)
    os.replace(tmp, path)


def atomic_write_parquet(df, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def jsonable(o):
    """Round floats, NaN -> None, numpy scalars -> python, recursively (for compact JSON)."""
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if not math.isfinite(f) else round(f, 6)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o
