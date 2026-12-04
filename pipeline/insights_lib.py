"""Shared statistics for the Macro insight layer (FX, Gauges, Commodities, Crypto).

Implements the STATISTICS CONTRACT (macro_insights/GAP_ANALYSIS.md §4.3 as
amended by the critic) ONCE, so the four face engines and the weekly
basetable cannot drift apart. Every function is pure (no network, no writes)
except load()/load_long(), which read data/xasset_history.parquet through
pyarrow filters.

Conventions
  * A "series" is a pd.Series indexed by session_date (DatetimeIndex, sorted).
  * Forward targets at date t use closes t+1..t+h (the window starts the
    session AFTER t). Cross-market signals are first moved onto the target
    calendar with align_signal() (publication lag, then the first target
    session strictly after the signal date).
  * Effects are (conditional mean - base mean) of the target, in the target's
    own units (fractions for returns, 0/1 rates for dip events). Engines scale
    for display.
  * CI: 95% moving-block bootstrap (circular, block = horizon, 2000 resamples,
    seed SEED). Sign-odds rules also carry a Wilson interval.
  * n_eff = non-overlapping forward windows inside the condition;
    n_episodes = runs of the condition separated by > horizon sessions.
    Gate: n_eff >= 20 AND n_episodes >= 10.
  * Labels are assigned by label() only; VALIDATED also needs a
    Benjamini-Hochberg q <= 0.10 computed across the WHOLE basetable
    (apply_bh()).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
from typing import Iterable

import numpy as np
import pandas as pd

SEED = 20260925
N_BOOT = 2000
CI_LEVEL = 95
N_EFF_MIN = 20
N_EPISODES_MIN = 10
Q_MAX = 0.10
MATERIALITY_K = 0.25
LABELS = ("VALIDATED", "PROVISIONAL", "DESCRIPTIVE", "NULL", "FACT")


# =========================================================== data access
def load_long(symbols, start=None, end=None, columns=("open", "high", "low", "close"),
              final_only: bool = True) -> pd.DataFrame:
    """Long frame [symbol, session_date, <columns>, final] from the store."""
    import xasset_store as XS
    return XS.read(symbols, start=start, end=end, columns=list(columns), final_only=final_only)


def load(symbols, start=None, end=None, field: str = "close", final_only: bool = True) -> pd.DataFrame:
    """Wide frame: index session_date, one column per symbol (field = close by
    default). Each column keeps its own calendar (NaN where that market was shut);
    do NOT ffill across markets without align_signal()."""
    symbols = [symbols] if isinstance(symbols, str) else list(symbols)
    df = load_long(symbols, start=start, end=end, columns=(field,), final_only=final_only)
    if df.empty:
        return pd.DataFrame(columns=symbols, dtype=float)
    w = df.pivot_table(index="session_date", columns="symbol", values=field, aggfunc="last").sort_index()
    return w.reindex(columns=symbols)


def series(symbol: str, start=None, field: str = "close", final_only: bool = True) -> pd.Series:
    """One symbol as a Series on its own calendar (NaNs dropped)."""
    return load([symbol], start=start, field=field, final_only=final_only)[symbol].dropna()


# ============================================================ rule identity
def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def rule_hash(rule: dict) -> str:
    """sha1 of the rule's canonical JSON (id, text, params, target, horizon ...).
    Any change to text or params changes the hash, which is how post-hoc edits
    are detected against the rule ledger (baserates.check_rule)."""
    return hashlib.sha1(canonical_json(rule).encode()).hexdigest()


# ============================================================== transforms
def fwd_return(close: pd.Series, h: int) -> pd.Series:
    """close[t+h]/close[t] - 1 (NaN where t+h is beyond the data)."""
    return close.shift(-h) / close - 1.0


def roll_free_returns(adj_close: pd.Series, unadj_close: pd.Series, floor: float = -0.5) -> pd.Series:
    """Daily return of a continuous future without roll gaps:
    diff(back-adjusted level) / previous UNADJUSTED close, floored at -50%
    (the 2020-04-20 negative WTI print). Never pct_change an @adj level: it
    goes negative (BRN1!@adj min -55)."""
    a, u = adj_close.align(unadj_close, join="inner")
    return (a.diff() / u.shift(1)).clip(lower=floor)


def fwd_sum(r: pd.Series, h: int) -> pd.Series:
    """Compounded forward return over t+1..t+h from daily returns r."""
    lg = np.log1p(r)
    s = lg[::-1].rolling(h, min_periods=h).sum()[::-1].shift(-1)
    return np.expm1(s)


def fwd_max_drawdown(close: pd.Series, h: int, low: pd.Series | None = None) -> pd.Series:
    """min(close[t+1..t+h]) / close[t] - 1 (<= 0). Pass `low` to use intraday lows."""
    px = (low if low is not None else close).reindex(close.index)
    a = px.to_numpy(float)
    c = close.to_numpy(float)
    n = len(a)
    out = np.full(n, np.nan)
    if n > h:
        from numpy.lib.stride_tricks import sliding_window_view
        win = sliding_window_view(a[1:], h)          # win[i] = a[i+1 : i+1+h]
        mins = np.nanmin(win, axis=1)
        out[: len(mins)] = mins / c[: len(mins)] - 1.0
    return pd.Series(out, close.index)


def dip_event(close: pd.Series, h: int, thr: float, low: pd.Series | None = None) -> pd.Series:
    """1.0 if the close falls >= thr (e.g. 0.05) below close[t] within t+1..t+h,
    else 0.0; NaN where the forward window is incomplete."""
    dd = fwd_max_drawdown(close, h, low)
    return (dd <= -abs(thr)).astype(float).where(dd.notna())


def trailing_rv(close: pd.Series, n: int = 21, annualise: int = 252) -> pd.Series:
    """Trailing realised vol of log returns over t-n+1..t (annualised)."""
    return np.log(close).diff().rolling(n, min_periods=n).std() * math.sqrt(annualise)


def fwd_rv(close: pd.Series, h: int = 21, annualise: int = 252) -> pd.Series:
    """Forward realised vol over t+1..t+h (annualised)."""
    r = np.log(close).diff()
    return r[::-1].rolling(h, min_periods=h).std()[::-1].shift(-1) * math.sqrt(annualise)


def rolling_pctl(s: pd.Series, window: int | None = 756, min_periods: int = 252) -> pd.Series:
    """Percentile (0-100) of each value within its trailing window (inclusive),
    using only data up to that date (no look-ahead). window=None = expanding."""
    s = s.dropna()
    roll = s.expanding(min_periods=min_periods) if window is None else s.rolling(window, min_periods=min_periods)
    return roll.apply(lambda x: (x <= x[-1]).mean() * 100.0, raw=True)


def vol_terciles(trail_vol: pd.Series, expanding: bool = True, min_periods: int = 252) -> pd.Series:
    """Tercile bucket (0 low, 1 mid, 2 high) of trailing vol. expanding=True uses
    only past data for the cut points (no look-ahead)."""
    v = trail_vol.dropna()
    if expanding:
        lo = v.expanding(min_periods).quantile(1 / 3)
        hi = v.expanding(min_periods).quantile(2 / 3)
    else:
        lo = pd.Series(v.quantile(1 / 3), v.index)
        hi = pd.Series(v.quantile(2 / 3), v.index)
    b = pd.Series(np.where(v <= lo, 0, np.where(v <= hi, 1, 2)), v.index, dtype=float)
    return b.where(lo.notna())


# ============================================================ alignment
def align_signal(sig: pd.Series, target_index: pd.DatetimeIndex, lag_sessions: int = 0,
                 mode: str = "next", ffill_limit: int = 5) -> pd.Series:
    """Move a driver series onto the target calendar without look-ahead.

    1. Publication lag: the value dated d becomes public `lag_sessions`
       business days later (FRED daily 1, COT 3, weekly NFCI 5; see the
       registry's publish_lag_sessions).
    2. Mapping: mode='next' -> the first target session STRICTLY AFTER the
       (lagged) date: use it whenever the driver closes after, or at an
       unknown time relative to, the target close (BTC UTC close -> next US
       session; FX close -> next Asia session; US close -> next Asia session).
       mode='same' -> the first target session ON OR AFTER the date: only for
       a driver that closes before/with the target on the same calendar
       (SPX breadth -> SPX).
    Several driver dates landing on one target session keep the latest.
    Returns a Series on target_index, forward-filled up to ffill_limit sessions.
    """
    s = sig.dropna()
    if s.empty:
        return pd.Series(np.nan, index=target_index)
    d = s.index.values.astype("datetime64[D]")
    if lag_sessions:
        d = np.busday_offset(d, lag_sessions, roll="forward")
    tidx = pd.DatetimeIndex(target_index)
    pos = tidx.searchsorted(pd.DatetimeIndex(d), side="right" if mode == "next" else "left")
    ok = pos < len(tidx)
    out = pd.Series(s.values[ok], index=tidx[pos[ok]])
    out = out[~out.index.duplicated(keep="last")]
    out = out.reindex(tidx)
    if s.dtype == bool:
        out = out.astype(float)
    return out.ffill(limit=ffill_limit) if ffill_limit else out


# ====================================================== history percentile
def pct_vs_history(s: pd.Series, value: float | None = None, since=None) -> dict:
    """Where `value` (default: the latest) sits in the series' own history.
    Returns {value, pctl (0-100, share of history <= value), hist_from, n,
    hi1y, lo1y, as_of}."""
    s = s.dropna()
    if since is not None:
        s = s[s.index >= pd.Timestamp(since)]
    if s.empty:
        return {"value": None, "pctl": None, "hist_from": None, "n": 0, "hi1y": None, "lo1y": None, "as_of": None}
    v = float(s.iloc[-1]) if value is None else float(value)
    y1 = s[s.index > s.index[-1] - pd.Timedelta(days=365)]
    return {"value": v, "pctl": round(float((s <= v).mean() * 100.0), 1), "hist_from": str(s.index[0].date()),
            "n": int(len(s)), "hi1y": float(y1.max()), "lo1y": float(y1.min()), "as_of": str(s.index[-1].date())}


def chip(chip_id: str, label: str, s: pd.Series, since=None, nd: int = 4) -> dict:
    """Feed-contract chip {id,label,value,pctl,hist_from,hi1y,lo1y} (+as_of)."""
    p = pct_vs_history(s, since=since)
    r = (lambda x: None if x is None else round(x, nd))
    return {"id": chip_id, "label": label, "value": r(p["value"]), "pctl": p["pctl"], "hist_from": p["hist_from"],
            "hi1y": r(p["hi1y"]), "lo1y": r(p["lo1y"]), "as_of": p["as_of"]}


# ================================================== declustering / counts
def _mask(cond: pd.Series, valid: pd.Series | None = None) -> np.ndarray:
    c = cond.fillna(False).astype(bool)
    if valid is not None:
        c = c & valid.reindex(c.index).fillna(False).astype(bool)
    return c.to_numpy()


def episodes(cond: pd.Series, horizon: int, valid: pd.Series | None = None) -> int:
    """Runs of the condition separated by MORE than `horizon` sessions."""
    idx = np.flatnonzero(_mask(cond, valid))
    if idx.size == 0:
        return 0
    return int(1 + np.sum(np.diff(idx) > horizon))


def nonoverlap_index(cond: pd.Series, horizon: int, valid: pd.Series | None = None) -> pd.DatetimeIndex:
    """Greedy earliest-first dates whose forward windows t+1..t+h do not overlap
    (each chosen date is >= horizon sessions after the previous one)."""
    idx = np.flatnonzero(_mask(cond, valid))
    keep, last = [], -10 ** 12
    for i in idx:
        if i - last >= horizon:
            keep.append(i)
            last = i
    return cond.index[keep]


def nonoverlap_windows(cond: pd.Series, horizon: int, valid: pd.Series | None = None) -> int:
    """n_eff: number of non-overlapping forward windows inside the condition."""
    return int(len(nonoverlap_index(cond, horizon, valid)))


# ============================================================ intervals
def wilson(k: float, n: int, level: float = 0.95) -> tuple:
    """Wilson score interval for k successes in n trials."""
    if n <= 0:
        return (float("nan"), float("nan"))
    z = _z(level)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    hw = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (c - hw, c + hw)


def _z(level: float) -> float:
    from statistics import NormalDist
    return NormalDist().inv_cdf(0.5 + level / 2)


def _stat(y, c, r, strata):
    """(mean y|c) - (mean y|r); with strata: cond-count-weighted within-stratum diffs."""
    if strata is None:
        if c.sum() == 0 or r.sum() == 0:
            return np.nan
        return y[c].mean() - y[r].mean()
    tot, wsum = 0.0, 0
    for b in np.unique(strata[~np.isnan(strata)]):
        m = strata == b
        cc, rr = c & m, r & m
        if cc.sum() == 0 or rr.sum() == 0:
            continue
        tot += cc.sum() * (y[cc].mean() - y[rr].mean())
        wsum += cc.sum()
    return tot / wsum if wsum else np.nan


def block_bootstrap_diff(y: pd.Series, cond: pd.Series, ref: pd.Series | None = None, block: int = 21,
                         n_boot: int = N_BOOT, seed: int = SEED, level: float = 0.95,
                         strata: pd.Series | None = None, min_cond: int = 5) -> dict:
    """Circular moving-block bootstrap of (mean y | cond) - (mean y | ref).

    y, cond, ref (default: all valid days = the unconditional base) and the
    optional strata (e.g. vol_terciles(trailing_rv) for the incremental test)
    are aligned on y's index; rows with NaN y are dropped. Blocks of `block`
    consecutive sessions are resampled jointly, preserving overlap and
    autocorrelation. Returns {diff, lo, hi, level, p_boot, n_used, boot_sd}.
    p_boot = two-sided bootstrap p for 'diff = 0' (floored at 1/n_used)."""
    df = pd.DataFrame({"y": y})
    df["c"] = cond.reindex(df.index).fillna(False).astype(bool)
    df["r"] = True if ref is None else ref.reindex(df.index).fillna(False).astype(bool)
    if strata is not None:
        df["s"] = strata.reindex(df.index).astype(float)
    df = df[df.y.notna()]
    if strata is not None:
        df = df[df.s.notna()]
    yv, cv, rv = df.y.to_numpy(float), df.c.to_numpy(), df.r.to_numpy()
    sv = df.s.to_numpy(float) if strata is not None else None
    n = len(yv)
    point = _stat(yv, cv, rv, sv) if n else np.nan
    if n == 0 or cv.sum() < min_cond or np.isnan(point):
        return {"diff": _f(point), "lo": None, "hi": None, "level": level, "p_boot": None, "n_used": 0, "boot_sd": None}
    L = max(1, int(block))
    nb = n // L + 1
    rng = np.random.default_rng(seed)
    diffs = np.empty(n_boot)
    diffs[:] = np.nan
    ar = np.arange(L)
    for b in range(n_boot):
        idx = ((rng.integers(0, n, nb)[:, None] + ar).ravel()[:n]) % n
        cc = cv[idx]
        if cc.sum() < min_cond:
            continue
        diffs[b] = _stat(yv[idx], cc, rv[idx], None if sv is None else sv[idx])
    d = diffs[~np.isnan(diffs)]
    if d.size < 50:
        return {"diff": _f(point), "lo": None, "hi": None, "level": level, "p_boot": None, "n_used": int(d.size), "boot_sd": None}
    a = (1 - level) / 2
    lo, hi = np.quantile(d, [a, 1 - a])
    p = 2 * min((d <= 0).mean(), (d >= 0).mean())
    p = max(p, 1.0 / d.size)
    return {"diff": _f(point), "lo": _f(lo), "hi": _f(hi), "level": level, "p_boot": _f(min(1.0, p)),
            "n_used": int(d.size), "boot_sd": _f(d.std(ddof=1)), "_draws": d}


def ci_at(boot: dict, level: float) -> tuple:
    """Re-read a stored bootstrap at another level (e.g. 0.90 for PROVISIONAL)."""
    d = boot.get("_draws")
    if d is None or len(d) == 0:
        return (None, None)
    a = (1 - level) / 2
    lo, hi = np.quantile(d, [a, 1 - a])
    return (_f(lo), _f(hi))


def iid_bootstrap_diff(yc: np.ndarray, yb: np.ndarray, n_boot: int = N_BOOT, seed: int = SEED,
                       level: float = 0.95) -> tuple:
    """Plain bootstrap CI of mean(yc) - mean(yb) for independent samples (used on
    the NON-OVERLAPPING windows only)."""
    yc, yb = np.asarray(yc, float), np.asarray(yb, float)
    if len(yc) < 5 or len(yb) < 5:
        return (None, None)
    rng = np.random.default_rng(seed + 1)
    d = (yc[rng.integers(0, len(yc), (n_boot, len(yc)))].mean(1)
         - yb[rng.integers(0, len(yb), (n_boot, len(yb)))].mean(1))
    a = (1 - level) / 2
    lo, hi = np.quantile(d, [a, 1 - a])
    return (_f(lo), _f(hi))


# ============================================================ split-half
def split_half(y: pd.Series, cond: pd.Series, ref: pd.Series | None = None,
               strata: pd.Series | None = None, min_cond: int = 5) -> tuple:
    """(h1, h2): the effect in the first and second half of the valid sample by
    date (split at the middle observation). NaN when a half has < min_cond
    condition days."""
    df = pd.DataFrame({"y": y})
    df["c"] = cond.reindex(df.index).fillna(False).astype(bool)
    df["r"] = True if ref is None else ref.reindex(df.index).fillna(False).astype(bool)
    if strata is not None:
        df["s"] = strata.reindex(df.index).astype(float)
        df = df[df.s.notna()]
    df = df[df.y.notna()]
    if df.empty:
        return (float("nan"), float("nan"))
    mid = len(df) // 2
    out = []
    for part in (df.iloc[:mid], df.iloc[mid:]):
        if part.c.sum() < min_cond:
            out.append(float("nan"))
            continue
        out.append(_stat(part.y.to_numpy(float), part.c.to_numpy(), part.r.to_numpy(),
                         None if strata is None else part.s.to_numpy(float)))
    return (_f(out[0]), _f(out[1]))


def halves_agree(h: Iterable, diff: float) -> bool:
    h = list(h)
    if diff is None or any(x is None or (isinstance(x, float) and math.isnan(x)) for x in h):
        return False
    sg = np.sign(diff)
    return sg != 0 and all(np.sign(x) == sg for x in h)


# ======================================================= multiple testing
def bh_qvalues(pvals) -> np.ndarray:
    """Benjamini-Hochberg q-values (step-up, monotone, capped at 1). NaN in -> NaN out."""
    p = np.asarray(pvals, float)
    q = np.full(p.shape, np.nan)
    ok = ~np.isnan(p)
    m = int(ok.sum())
    if m == 0:
        return q
    po = p[ok]
    order = np.argsort(po)
    ranked = po[order] * m / np.arange(1, m + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    qq = np.empty(m)
    qq[order] = np.minimum(ranked, 1.0)
    q[ok] = qq
    return q


def apply_bh(evidence: dict) -> dict:
    """Compute BH q across EVERY evidence entry that carries p_boot (all faces
    in one call), store q_bh and relabel. Mutates and returns `evidence`."""
    ids = [k for k, e in evidence.items() if e.get("label") != "FACT" and e.get("p_boot") is not None]
    q = bh_qvalues([evidence[k]["p_boot"] for k in ids])
    for k, qq in zip(ids, q):
        evidence[k]["q_bh"] = _f(qq)
    for k, e in evidence.items():
        if e.get("label") != "FACT":
            e["label"], e["reasons"] = label(e, e.get("q_bh"), with_reasons=True)
    return evidence


# ================================================================ labels
def materiality(effect, sigma, k: float = MATERIALITY_K) -> bool:
    """A finding may change an action only if |effect| >= k * sigma of the
    target over the same horizon (k = 0.25). Otherwise it is context."""
    if effect is None or sigma is None or not np.isfinite(effect) or not np.isfinite(sigma) or sigma <= 0:
        return False
    return abs(effect) >= k * sigma


def _excl0(ci) -> bool:
    return ci is not None and ci[0] is not None and ci[1] is not None and (ci[0] > 0 or ci[1] < 0)


def label(ev: dict, q: float | None = None, with_reasons: bool = False):
    """Code-assigned label from an evidence dict (make_evidence output).

    FACT         method == 'arithmetic' (a translation identity, carries inputs).
    VALIDATED    95% CI excludes 0, both halves share the sign of diff,
                 n_eff >= 20, n_episodes >= 10, BH q <= 0.10, the CI on the
                 non-overlapping windows also excludes 0, the rule is not
                 post-hoc, and (sign-odds rules) the Wilson interval excludes
                 the reference rate.
    PROVISIONAL  95% CI excludes 0 but any other VALIDATED test fails, or only
                 the 90% CI excludes 0, or the target/metric was chosen post hoc.
    NULL         a pre-stated TEST whose 90% CI spans 0 (listed under
                 'Tested, no edge' with n and CI).
    DESCRIPTIVE  measured context (role 'context') whose CI spans 0, or a
                 rule too thin to bootstrap.
    """
    reasons = []
    if ev.get("method") == "arithmetic":
        return ("FACT", []) if with_reasons else "FACT"
    q = ev.get("q_bh") if q is None else q
    ci95 = ev.get("ci")
    ci90 = ev.get("ci90")
    test = ev.get("role", "test") == "test"
    if ci95 is None or ci95[0] is None:
        lab = "DESCRIPTIVE"
        reasons.append("too few condition days to bootstrap")
    elif _excl0(ci95):
        if not halves_agree(ev.get("split_half") or [], ev.get("diff")):
            reasons.append("halves disagree or a half is empty")
        if (ev.get("n_eff") or 0) < N_EFF_MIN:
            reasons.append(f"n_eff {ev.get('n_eff')} < {N_EFF_MIN}")
        if (ev.get("n_episodes") or 0) < N_EPISODES_MIN:
            reasons.append(f"episodes {ev.get('n_episodes')} < {N_EPISODES_MIN}")
        if q is None:
            reasons.append("BH q not computed")
        elif q > Q_MAX:
            reasons.append(f"BH q {q:.3f} > {Q_MAX}")
        if ev.get("ci_nonoverlap") is not None and not _excl0(ev.get("ci_nonoverlap")):
            reasons.append("non-overlapping windows alone span 0 (overlapping samples only)")
        if ev.get("post_hoc"):
            reasons.append("target/metric chosen after seeing results")
        w = ev.get("wilson")
        if w is not None and ev.get("wilson_ref") is not None and not (w[0] > ev["wilson_ref"] or w[1] < ev["wilson_ref"]):
            reasons.append("Wilson interval spans the reference rate")
        lab = "VALIDATED" if not reasons else "PROVISIONAL"
    elif _excl0(ci90):
        lab = "PROVISIONAL"
        reasons.append("passes at 90% only")
    else:
        lab = "NULL" if test else "DESCRIPTIVE"
        reasons.append("CI spans 0")
    return (lab, reasons) if with_reasons else lab


# ============================================================== freshness
def freshness(as_of, expected_lag: int, today, input: str | None = None, calendar: str = "bd") -> dict:
    """Feed-contract freshness row {input, as_of, expected_lag, age, ok}.
    age = business days (Mon-Fri; exchange holidays not modelled, so a holiday
    can add one) between as_of and today for calendar='bd', calendar days for
    'cal' (24/7 crypto series). ok = age <= expected_lag."""
    if as_of is None or (isinstance(as_of, float) and math.isnan(as_of)) or pd.isna(as_of):
        return {"input": input, "as_of": None, "expected_lag": int(expected_lag), "age": None, "ok": False}
    a = pd.Timestamp(as_of).date()
    t = pd.Timestamp(today).date()
    if calendar == "cal":
        age = (t - a).days
    else:
        age = int(np.busday_count(a, t))
    return {"input": input, "as_of": str(a), "expected_lag": int(expected_lag), "age": int(age),
            "ok": bool(age <= expected_lag)}


# ============================================================ evidence
def make_evidence(rule: dict, y: pd.Series, cond: pd.Series, horizon: int, ref: pd.Series | None = None,
                  target: str | None = None, metric: str = "mean_diff", strata: pd.Series | None = None,
                  start=None, role: str = "test", post_hoc: bool = False, sign_ref: float | None = None,
                  measured_at: str | None = None, block: int | None = None, n_boot: int = N_BOOT,
                  seed: int = SEED, keep_draws: bool = False) -> dict:
    """Measure one pre-registered rule and emit the feed-contract evidence dict.

    rule      {id, text, params, ...}; hashed as-is (rule_hash).
    y         forward target on the TARGET calendar (e.g. fwd_return, dip_event).
    cond      boolean condition on the same calendar (already aligned with
              align_signal and lagged for publication).
    ref       base sample (default: every valid day). For the Gauges
              incremental test pass strata=vol_terciles(trailing_rv(...)):
              the effect becomes a vol-matched difference.
    metric    'mean_diff' (returns / levels), 'rate_diff' (0/1 events, e.g.
              dip odds), 'sign_odds' (0/1 hit vs sign_ref, e.g. 0.5): the
              Wilson interval of the conditional hit rate is added.
    role      'test' (a signal claim: NULL when no edge) or 'context'
              (DESCRIPTIVE when no edge).
    Returned keys: rule, rule_hash, target, horizon, n, n_eff, n_episodes, hit,
    median, mean, base, diff, ci, ci_level, method, split_half, q_bh (None
    until apply_bh), span, label, measured_at, sigma_target, material, plus
    ci90, ci_nonoverlap, p_boot, role, post_hoc, reasons, wilson (sign odds).
    """
    y = y.copy()
    if start is not None:
        y = y[y.index >= pd.Timestamp(start)]
    c = cond.reindex(y.index).fillna(False).astype(bool)
    r = pd.Series(True, y.index) if ref is None else ref.reindex(y.index).fillna(False).astype(bool)
    valid = y.notna()
    if strata is not None:
        valid &= strata.reindex(y.index).notna()
    yc, yb = y[c & valid], y[r & valid]
    blk = int(block or horizon)
    boot = block_bootstrap_diff(y[valid], c, r, block=blk, n_boot=n_boot, seed=seed,
                                strata=strata if strata is not None else None)
    ci90 = ci_at(boot, 0.90)
    h1, h2 = split_half(y[valid], c, r, strata=strata)
    # non-overlapping windows (declustered) check
    nidx = nonoverlap_index(c, horizon, valid)
    bidx = nonoverlap_index(r, horizon, valid)
    ci_no = iid_bootstrap_diff(y.reindex(nidx).to_numpy(), y.reindex(bidx).to_numpy(), n_boot=n_boot, seed=seed)
    diff = boot["diff"]
    sigma = _f(yb.std(ddof=1)) if len(yb) > 1 else None
    hit = _f((yc > 0).mean()) if len(yc) else None
    ev = {
        "rule": rule.get("text", rule.get("id")),
        "rule_id": rule.get("id"),
        "rule_hash": rule_hash(rule),
        "target": target or rule.get("target"),
        "horizon": int(horizon),
        "n": int(len(yc)),
        "n_eff": int(len(nidx)),
        "n_episodes": episodes(c, horizon, valid),
        "hit": hit,
        "median": _f(yc.median()) if len(yc) else None,
        "mean": _f(yc.mean()) if len(yc) else None,
        "base": (_f(yc.mean() - diff) if (strata is not None and diff is not None and len(yc))
                 else (_f(yb.mean()) if len(yb) else None)),
        "base_raw": _f(yb.mean()) if len(yb) else None,
        "diff": diff,
        "ci": [boot["lo"], boot["hi"]] if boot["lo"] is not None else None,
        "ci_level": CI_LEVEL,
        "ci90": list(ci90) if ci90[0] is not None else None,
        "ci_nonoverlap": list(ci_no) if ci_no[0] is not None else None,
        "method": f"moving-block bootstrap (circular, block {blk}, {n_boot} draws, seed {seed})"
                  + ("; vol-matched strata (base = matched base, base_raw = all days)" if strata is not None else "")
                  + ("; ref = custom base" if ref is not None else "; ref = all days"),
        "metric": metric,
        "p_boot": boot["p_boot"],
        "split_half": [h1, h2],
        "q_bh": None,
        "span": [str(y[valid].index.min().date()), str(y[valid].index.max().date())] if valid.any() else None,
        "sigma_target": sigma,
        "material": materiality(diff, sigma),
        "role": role,
        "post_hoc": bool(post_hoc),
        "measured_at": measured_at or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if metric == "sign_odds":
        k = float((yc > 0).sum()) if not set(np.unique(yc.dropna())) <= {0.0, 1.0} else float(yc.sum())
        w = wilson(k, len(yc))
        ev["wilson"] = [_f(w[0]), _f(w[1])]
        ev["wilson_ref"] = 0.5 if sign_ref is None else float(sign_ref)
    ev["label"], ev["reasons"] = label(ev, None, with_reasons=True)
    if keep_draws:
        ev["_draws"] = boot.get("_draws")
    return ev


def make_fact(fact_id: str, text: str, value: float, inputs: dict, measured_at: str | None = None) -> dict:
    """Evidence entry for an ARITHMETIC fact (e.g. currency translation):
    label FACT, carries the inputs instead of a CI."""
    rule = {"id": fact_id, "text": text, "kind": "arithmetic"}
    return {"rule": text, "rule_id": fact_id, "rule_hash": rule_hash(rule), "target": None, "horizon": None,
            "n": None, "n_eff": None, "n_episodes": None, "hit": None, "median": None, "mean": None,
            "base": None, "diff": _f(value), "ci": None, "ci_level": None, "method": "arithmetic",
            "split_half": None, "q_bh": None, "span": None, "label": "FACT", "inputs": inputs,
            "measured_at": measured_at or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sigma_target": None, "material": None}


def translate_return(local_ret: float, fx_start: float, fx_end: float, quote: str = "local_per_base") -> float:
    """Return of a local-currency asset seen from the base currency.
    quote='local_per_base' (e.g. SGDINR = INR per SGD): (1+r)*fx_start/fx_end - 1.
    Worked: Nifty -11.7% local while SGD/INR goes 70.0 -> 74.99 gives
    0.883*70.0/74.99 - 1 = -17.6% in SGD."""
    if quote == "local_per_base":
        return (1 + local_ret) * fx_start / fx_end - 1
    return (1 + local_ret) * fx_end / fx_start - 1


def strip_private(obj):
    """Deep-copy a face block / feed without anything marked private:true
    (rows, tables, recs). Used by the public build."""
    if isinstance(obj, list):
        return [strip_private(x) for x in obj if not (isinstance(x, dict) and x.get("private") is True)]
    if isinstance(obj, dict):
        return {k: strip_private(v) for k, v in obj.items()}
    return obj


def public_evidence(ev: dict) -> dict:
    """Evidence dict without internal keys (bootstrap draws)."""
    return {k: v for k, v in ev.items() if not k.startswith("_")}


def _f(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if not np.isfinite(x) else round(x, 6)


# ====================================================== plain-English helpers
def split_half_note(h, diff, fmt=lambda x: f"{x * 100:+.2f} pt") -> str:
    """One plain sentence on the split-half check, saying so when a half is
    weak (under a third of the full effect) or missing."""
    h = list(h or [None, None])
    if diff is None or any(x is None for x in h):
        return "Split-half: one half has too few signal days to measure."
    if not halves_agree(h, diff):
        return f"Split-half: the halves disagree ({fmt(h[0])} then {fmt(h[1])}), so the effect is not stable."
    weak = [i for i, x in enumerate(h) if abs(x) < abs(diff) / 3]
    base = f"Split-half: {fmt(h[0])} in the first half, {fmt(h[1])} in the second"
    if weak:
        return base + f"; the {'first' if weak[0] == 0 else 'second'} half is weak (under a third of the full effect)."
    return base + "; both halves agree."


def evidence_chip_text(ev: dict, fmt=lambda x: f"{x * 100:+.2f}%") -> str:
    """'VALIDATED · n 29 · +0.91% [0.45, 1.36] · halves ✓' (FACT: 'FACT')."""
    if ev.get("label") == "FACT":
        return "FACT"
    parts = [ev.get("label", "?"), f"n {ev.get('n_eff') if ev.get('n_eff') is not None else ev.get('n')}"]
    if ev.get("diff") is not None:
        ci = ev.get("ci")
        ci_s = f" [{fmt(ci[0]).lstrip('+')}, {fmt(ci[1]).lstrip('+')}]" if ci and ci[0] is not None else ""
        parts.append(fmt(ev["diff"]) + ci_s)
    parts.append("halves ✓" if halves_agree(ev.get("split_half") or [], ev.get("diff")) else "halves ✗")
    return " · ".join(parts)


# ======================================================= feed-contract check
_TONES = ("neutral", "amber")
_FMTS = ("text", "int", "num1", "num2", "pct1", "pct2", "bp", "bool", "date")
_STATUS = ("ok", "stale", "failed")
_FACE_KEYS = ("face", "as_of", "built_at_utc", "status", "verdict", "findings", "recs", "tables", "chips",
              "tested_null", "evidence", "freshness", "stale")
_EV_KEYS = ("rule", "rule_hash", "target", "horizon", "n", "n_eff", "n_episodes", "hit", "median", "mean", "base",
            "diff", "ci", "ci_level", "method", "split_half", "q_bh", "span", "label", "measured_at",
            "sigma_target", "material")


def _num_or_none(x) -> bool:
    return x is None or (isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x))


def validate_face_block(b: dict, face: str | None = None) -> list:
    """Errors (empty list = valid) of one staged face block against
    macro_insights/FEED_SCHEMA.md."""
    e = []
    if not isinstance(b, dict):
        return ["block is not an object"]
    for k in _FACE_KEYS:
        if k not in b:
            e.append(f"missing key {k}")
    if e:
        return e
    if face and b["face"] != face:
        e.append(f"face {b['face']!r} != {face!r}")
    if b["face"] not in ("fx", "gauges", "commodities", "crypto"):
        e.append(f"unknown face {b['face']!r}")
    if b["status"] not in _STATUS:
        e.append(f"status {b['status']!r}")
    v = b["verdict"]
    if not isinstance(v, dict) or any(k not in v for k in ("label", "tone", "text", "equity_line", "terms")):
        e.append("verdict needs label, tone, text, equity_line, terms")
    else:
        if v["tone"] not in _TONES:
            e.append(f"verdict.tone {v['tone']!r} (label chips are never green/red)")
        for t in v["terms"]:
            if not all(k in t for k in ("id", "name", "value", "state", "input")):
                e.append(f"verdict term missing keys: {t}")
        ev = b["evidence"]
        if v["label"] is not None:
            val = [t for t in v["terms"] if ev.get(t.get("id"), {}).get("label") == "VALIDATED"]
            if not val:
                e.append("verdict.label set but no VALIDATED term: must be a neutral state line (label null)")
    ev = b["evidence"] if isinstance(b["evidence"], dict) else {}
    if len(b["findings"]) > 5:
        e.append("findings > 5")
    for f in b["findings"]:
        for k in ("id", "title", "plain", "implication", "evidence_id", "live", "today"):
            if k not in f:
                e.append(f"finding {f.get('id')} missing {k}")
        if f.get("evidence_id") not in ev:
            e.append(f"finding {f.get('id')} evidence_id {f.get('evidence_id')!r} not in evidence")
    if len(b["recs"]) > 4:
        e.append("recs > 4")
    fids = {f.get("id") for f in b["findings"]}
    for i, r in enumerate(b["recs"]):
        for k in ("rank", "text", "finding_ids", "applies_to", "private"):
            if k not in r:
                e.append(f"rec {i} missing {k}")
        for fid in r.get("finding_ids", []):
            if fid not in fids:
                e.append(f"rec {i} cites unknown finding {fid}")
    for t in b["tables"]:
        for k in ("id", "title", "columns", "rows", "note", "private"):
            if k not in t:
                e.append(f"table {t.get('id')} missing {k}")
        for c in t.get("columns", []):
            if not all(k in c for k in ("key", "label", "fmt", "tip")):
                e.append(f"table {t.get('id')} column missing keys: {c}")
            elif c["fmt"] not in _FMTS:
                e.append(f"table {t.get('id')} column {c['key']} fmt {c['fmt']!r} not in {_FMTS}")
    for c in b["chips"]:
        for k in ("id", "label", "value", "pctl", "hist_from", "hi1y", "lo1y"):
            if k not in c:
                e.append(f"chip {c.get('id')} missing {k}")
        if not _num_or_none(c.get("pctl")) or (c.get("pctl") is not None and not 0 <= c["pctl"] <= 100):
            e.append(f"chip {c.get('id')} pctl out of range")
    for tid in b["tested_null"]:
        if ev.get(tid, {}).get("label") != "NULL":
            e.append(f"tested_null {tid} is not a NULL evidence entry")
    for k, x in ev.items():
        miss = [m for m in _EV_KEYS if m not in x]
        if miss:
            e.append(f"evidence {k} missing {miss}")
            continue
        if x["label"] not in LABELS:
            e.append(f"evidence {k} label {x['label']!r}")
        if x["label"] == "FACT":
            if "inputs" not in x:
                e.append(f"evidence {k}: FACT needs inputs")
            continue
        if x["ci"] is not None and (len(x["ci"]) != 2 or not all(_num_or_none(c) for c in x["ci"])):
            e.append(f"evidence {k} ci malformed")
        for m in ("n", "n_eff", "n_episodes", "horizon"):
            if x[m] is not None and not isinstance(x[m], int):
                e.append(f"evidence {k} {m} not int")
        if x["label"] == "VALIDATED":
            if not _excl0(x["ci"]):
                e.append(f"evidence {k} VALIDATED but CI spans 0")
            if (x["q_bh"] is None) or x["q_bh"] > Q_MAX:
                e.append(f"evidence {k} VALIDATED but q_bh {x['q_bh']}")
            if (x["n_eff"] or 0) < N_EFF_MIN or (x["n_episodes"] or 0) < N_EPISODES_MIN:
                e.append(f"evidence {k} VALIDATED but below the n_eff/episode gate")
    for f in b["freshness"]:
        if not all(k in f for k in ("input", "as_of", "expected_lag", "age", "ok")):
            e.append(f"freshness row missing keys: {f}")
    return e


def validate_feed(feed: dict, max_bytes: int = 150 * 1024) -> list:
    """Errors of the assembled web/data/macro_insights.json."""
    e = []
    for k in ("schema", "built_at_utc", "backdrop", "faces", "changed"):
        if k not in feed:
            e.append(f"feed missing {k}")
    if e:
        return e
    if feed["schema"] != 1:
        e.append(f"schema {feed['schema']!r} != 1")
    for r in feed["backdrop"]:
        if not all(k in r for k in ("face", "label", "tone", "line")):
            e.append(f"backdrop row missing keys: {r}")
        elif r["tone"] not in _TONES:
            e.append(f"backdrop tone {r['tone']!r}")
    for f, b in feed["faces"].items():
        e += [f"{f}: {x}" for x in validate_face_block(b, f)]
    size = len(json.dumps(feed, separators=(",", ":"), ensure_ascii=False).encode())
    if size > max_bytes:
        e.append(f"feed {size} bytes > {max_bytes}")
    return e
