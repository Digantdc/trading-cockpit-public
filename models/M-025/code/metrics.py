"""Scoring and inference for M-025 (pure numpy/scipy; no I/O).

Inference is date-clustered: one prediction per session, overlapping 21-session labels, persistent regimes.
Primary: circular moving-block bootstrap of the paired daily loss differential (block 63, 2000 draws).
Cross-checks: Newey-West HAC (lag 42) and calendar-month clusters. The most conservative p is reported.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.stats import norm, rankdata

SEED = 20261016
BLOCK = 63
N_BOOT = 2000
NW_LAG = 42


def brier(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def auc(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    n1 = y.sum()
    n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = rankdata(p)
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def logloss(p, y, eps=1e-6):
    p = np.clip(np.asarray(p, float), eps, 1 - eps)
    y = np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return (c - h, c + h)


def reliability(p, y, bins=10):
    """Fixed-width bins on [0, 1]: n, mean p, observed rate, Wilson 95 % (naive: rows overlap)."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    edges = np.linspace(0, 1, bins + 1)
    k = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    rows, ece = [], 0.0
    for b in range(bins):
        m = k == b
        n = int(m.sum())
        if n == 0:
            rows.append({"bin": f"{edges[b]:.1f}-{edges[b + 1]:.1f}", "n": 0, "p_mean": None, "obs": None,
                         "lo": None, "hi": None})
            continue
        pm, ob = float(p[m].mean()), float(y[m].mean())
        lo, hi = wilson(y[m].sum(), n)
        ece += n / len(p) * abs(ob - pm)
        rows.append({"bin": f"{edges[b]:.1f}-{edges[b + 1]:.1f}", "n": n, "p_mean": round(pm, 4),
                     "obs": round(ob, 4), "lo": round(lo, 4), "hi": round(hi, 4)})
    return rows, float(ece)


def decile_table(p, y):
    """Reliability by prediction decile (equal-count bins), incl. the top decile."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    q = pd.qcut(pd.Series(p).rank(method="first"), 10, labels=False).to_numpy()
    out = []
    for d in range(10):
        m = q == d
        lo, hi = wilson(y[m].sum(), int(m.sum()))
        out.append({"decile": d + 1, "n": int(m.sum()), "p_mean": round(float(p[m].mean()), 4),
                    "obs": round(float(y[m].mean()), 4), "lo": round(lo, 4), "hi": round(hi, 4)})
    return out


def calib_slope(p, y, eps=1e-6):
    """Logistic recalibration y ~ a + b * logit(p): (intercept a, slope b). Ideal (0, 1)."""
    import statsmodels.api as sm
    p = np.clip(np.asarray(p, float), eps, 1 - eps)
    x = np.log(p / (1 - p))
    try:
        r = sm.GLM(np.asarray(y, float), sm.add_constant(x), family=sm.families.Binomial()).fit()
        return float(r.params[0]), float(r.params[1])
    except Exception:
        return float("nan"), float("nan")


# ------------------------------------------------------------------ dependence-robust inference
def _block_indices(n, block, rng):
    nb = int(math.ceil(n / block))
    starts = rng.integers(0, n, nb)
    idx = (starts[:, None] + np.arange(block)[None, :]) % n
    return idx.ravel()[:n]


def block_boot_mean(d, block=BLOCK, n_boot=N_BOOT, seed=SEED):
    """Circular moving-block bootstrap of mean(d): (mean, se, p two-sided vs 0, ci95)."""
    d = np.asarray(d, float)
    n = len(d)
    rng = np.random.default_rng(seed)
    bs = np.empty(n_boot)
    for b in range(n_boot):
        bs[b] = d[_block_indices(n, block, rng)].mean()
    m = float(d.mean())
    se = float(bs.std(ddof=1))
    p = float(np.mean(np.abs(bs - bs.mean()) >= abs(m)))
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return m, se, max(p, 1.0 / n_boot), (float(lo), float(hi))


def nw_se(d, lag=NW_LAG):
    d = np.asarray(d, float)
    n = len(d)
    e = d - d.mean()
    v = e @ e / n
    for L in range(1, min(lag, n - 1) + 1):
        w = 1 - L / (lag + 1)
        v += 2 * w * (e[L:] @ e[:-L]) / n
    return math.sqrt(max(v, 0) / n)


def cluster_se(d, groups):
    d = np.asarray(d, float)
    g = pd.Series(d - d.mean()).groupby(np.asarray(groups)).sum().to_numpy()
    G = len(g)
    n = len(d)
    if G < 2:
        return float("nan")
    return math.sqrt(G / (G - 1) * (g @ g)) / n


def paired_test(loss_a, loss_b, dates, block=BLOCK, n_boot=N_BOOT, seed=SEED):
    """d = loss_a - loss_b (negative = A better). Returns dict with all three p-values; p = max."""
    d = np.asarray(loss_a, float) - np.asarray(loss_b, float)
    m, se_b, p_b, ci = block_boot_mean(d, block, n_boot, seed)
    se_nw = nw_se(d)
    months = pd.DatetimeIndex(dates).to_period("M").astype(str)
    se_cl = cluster_se(d, months)
    p_nw = float(2 * norm.sf(abs(m) / se_nw)) if se_nw > 0 else float("nan")
    p_cl = float(2 * norm.sf(abs(m) / se_cl)) if se_cl > 0 else float("nan")
    p = float(np.nanmax([p_b, p_nw, p_cl]))
    return {"mean_diff": m, "ci95_boot": ci, "se_boot": se_b, "se_nw": se_nw, "se_month": se_cl,
            "p_boot": p_b, "p_nw": p_nw, "p_month": p_cl, "p": p, "n": int(len(d))}


def boot_auc(p_dict, y, block=BLOCK, n_boot=N_BOOT, seed=SEED):
    """Block-bootstrap distribution of AUC for several score vectors on the same rows."""
    y = np.asarray(y, float)
    n = len(y)
    rng = np.random.default_rng(seed + 1)
    out = {k: np.empty(n_boot) for k in p_dict}
    for b in range(n_boot):
        ix = _block_indices(n, block, rng)
        yy = y[ix]
        for k, p in p_dict.items():
            out[k][b] = auc(np.asarray(p, float)[ix], yy)
    return out


def boot_ci(bs):
    bs = bs[~np.isnan(bs)]
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return float(lo), float(hi)


def boot_diff_p(bs_a, bs_b, point_diff):
    d = bs_a - bs_b
    d = d[~np.isnan(d)]
    return max(float(np.mean(np.abs(d - d.mean()) >= abs(point_diff))), 1.0 / max(len(d), 1))


def bh(pvals):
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


def episodes(y, gap=21):
    """Runs of y == 1 separated by more than `gap` sessions."""
    y = np.asarray(y, float)
    on = np.where(y == 1)[0]
    if len(on) == 0:
        return 0
    return int(1 + (np.diff(on) > gap).sum())
