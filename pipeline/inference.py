"""pipeline/inference.py — date-clustered inference for scoreboards and pools.

WHY THIS MODULE EXISTS
Every forward scoreboard and scanner base-rate table on this platform draws
its "hits" from overlapping forward windows (5 to 20 trading sessions) across
thousands of symbols that all update on the same calendar dates. Observations
on the same date are NOT independent: one index-wide move on a given day
pushes hundreds of "up10" flags the same direction at once. Treating each
row as an independent Bernoulli/Gaussian draw — the textbook formula every
scoreboard on this platform used before this module existed — understates
the true sampling error. The candle-pattern audit measured the size of this
effect directly on this platform's own data: date-clustering inflated
standard errors by roughly 1.7x, so a nominal n=25,485 candle events behaved
like roughly n=6,200 independent ones, and six patterns that cleared a naive
95% test did not survive the clustered one (SIGNALS_ASSESSMENT.md Sec.1/Sec.3).

This module is the fix: every estimator below clusters its variance on the
OBSERVATION DATE (the date the signal/outcome is dated to, not the date the
report is run), reports the naive interval alongside so the inflation is
visible, and surfaces the clustering-implied effective sample size so a
reader sees "n=25,485 behaves like ~6,200" as a single number, not a caveat
buried in prose.

WHAT "CLUSTERING BY DATE" MEANS HERE, PRECISELY
Group all rows by their observation date into clusters g=1..G (G = number of
unique dates = `n_dates` in every return dict below). Two estimators are used:

  1. `_cluster_robust_var` — a closed-form sandwich ("CR1", the standard
     Stata-style clustered-SE formula for a model with only an intercept,
     i.e. a plain mean/proportion) with the usual G/(G-1) * (N-1)/(N-2)
     finite-sample correction. Exact for a MEAN, free of simulation noise,
     cheap enough to call from a nightly engine thousands of times. This is
     the workhorse behind `prop_ci` and `mean_ci`.
  2. A cluster bootstrap ON THE DATE AXIS (inside `median_ci` and the median
     branch of `diff_ci`) — resample the G unique dates WITH REPLACEMENT
     (same count G), keep EVERY row on each drawn date (a date drawn twice
     contributes its rows twice, preserving the within-date correlation the
     sandwich targets), recompute the statistic, repeat `n_boot` times, and
     read off percentiles. This is the only engine available for a
     statistic with no closed-form variance, i.e. the MEDIAN — the figure
     this platform actually headlines most often ("median alpha").

Both estimators treat DATES, not rows, as the unit of resampling/clustering,
so the effective sample size they imply (`n_eff`, a Kish design-effect
figure: n * naive_var / clustered_var) can be far below the row count.

WHEN THIS IS WRONG (read before trusting an interval from this module)
- If rows are genuinely date-independent (one row per company per YEAR, no
  shared macro shock), clustering is unnecessary — it merely widens the
  interval a little (conservative, not wrong; `simulate_coverage(tau=0)`
  below shows both methods agree when there is truly nothing to correct).
- If G is small (rule of thumb: under ~20 dates) NEITHER estimator is
  trustworthy — the sandwich has too few clusters for its asymptotics, the
  bootstrap has too few blocks to resample from. Every function here folds
  this into `n_eff` and sets `wide=True` well before G gets that low, but a
  caller computing its own floor should not trust a single-digit `n_dates`.
- This module ONLY EVER clusters on date. If the true correlation is on a
  different axis (e.g. symbol-level, such as one company's own overlapping
  windows correlating with each other more than with the market) or on BOTH
  axes at once, this correction is incomplete — it fixes the axis this
  platform's own audits have actually measured, not every possible one.
- Proportions near 0 or 1: the Wald interval is symmetric and can cross
  [0, 1]; `prop_ci` clips rather than using a logit/Wilson-style transform,
  which understates asymmetry at the extremes.
- BH (`benjamini_hochberg`) assumes independence or positive dependence
  across the family of tests, which holds for same-direction scoreboard
  cells sharing dates but is not checked for arbitrary inputs.

CONTRACT FOR CALL SITES (see state/LANE_W4_K.md for the adoption list)
Every estimator returns stats as a dict of SIBLING keys — nothing here
mutates or replaces a scalar a renderer already reads, so adoption is
additive: read `v` where the old code read its own point estimate, and add
a badge/range using `lo`/`hi`/`wide` alongside it.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
import pandas as pd

Z95 = 1.959963984540054  # exact two-sided 95% normal quantile ("2 s.e.")


def _norm_cdf(z: float) -> float:
    """Standard normal CDF via math.erf (no scipy dependency, matches the
    rest of pipeline/ which imports only numpy + pandas)."""
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


@lru_cache(maxsize=64)
def _norm_ppf(q: float) -> float:
    """Inverse standard normal CDF (bisection + Newton polish). Cached since
    a whole scoreboard typically calls this with the same `conf` repeatedly."""
    if not (0.0 < q < 1.0):
        raise ValueError("q must be in (0,1)")
    lo, hi = -10.0, 10.0
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if _norm_cdf(mid) < q:
            lo = mid
        else:
            hi = mid
    z = (lo + hi) / 2.0
    for _ in range(5):
        pdf = math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)
        if pdf < 1e-300:
            break
        z -= (_norm_cdf(z) - q) / pdf
    return z


def _z_for(conf: float) -> float:
    return Z95 if conf == 0.95 else _norm_ppf(1.0 - (1.0 - conf) / 2.0)


def _to_cluster_ids(dates):
    """array-like of dates -> (cluster code per row, number of clusters G).
    Clusters are the DISTINCT VALUES of `dates` (calendar date, or any other
    hashable label the caller passes as the clustering axis)."""
    codes, uniques = pd.factorize(pd.Index(dates))
    return codes, len(uniques)


def _cluster_robust_var(y: np.ndarray, codes: np.ndarray, g: int) -> float:
    """CR1 sandwich variance of the sample MEAN of y, clustering on `codes`.

    U_g = sum of (y_i - ybar) for rows in cluster g (the cluster's
    contribution to the score of an intercept-only model); Var = c *
    sum(U_g^2) / N^2, with the small-sample correction c = G/(G-1) *
    (N-1)/(N-2) (Stata's default cluster-robust correction for one fitted
    parameter). Degenerates toward the ordinary iid variance as G -> N
    (every cluster size 1)."""
    n = len(y)
    ybar = y.mean()
    resid = y - ybar
    u_g = np.bincount(codes, weights=resid, minlength=g)
    c = (g / (g - 1)) * ((n - 1) / (n - 2)) if (g > 1 and n > 2) else 1.0
    return max(c * float(np.sum(u_g ** 2)) / (n ** 2), 0.0)


def _naive_var(y: np.ndarray) -> float:
    """Ordinary (independent-sample) variance of the mean: s^2/n. This is
    the formula every scoreboard on this platform used before this module —
    the one `inflation` and the coverage simulation measure against."""
    n = len(y)
    return float(np.var(y, ddof=1)) / n if n >= 2 else float("nan")


def _r(x, nd=6):
    """Round to nd decimals; None/NaN/inf -> None (JSON-safe, common.rnd's
    convention at higher precision — call sites round again for display)."""
    if x is None:
        return None
    f = float(x)
    return round(f, nd) if np.isfinite(f) else None


def _clustered_mean(values, dates, floor=30, conf=0.95, clip01=False):
    """Shared engine behind `prop_ci` and `mean_ci` — a proportion IS just
    the mean of a 0/1 variable, so both are the same estimator; `clip01`
    only changes whether the interval is clamped to [0, 1] at the end."""
    y = np.asarray(values, dtype=float)
    n = len(y)
    if n == 0:
        return dict(v=None, lo=None, hi=None, lo_naive=None, hi_naive=None,
                    se=None, se_naive=None, inflation=None,
                    n=0, n_dates=0, n_eff=0.0, wide=True, conf=conf)
    z = _z_for(conf)
    codes, g = _to_cluster_ids(dates)
    v = float(y.mean())
    v_c = _cluster_robust_var(y, codes, g)
    v_n = _naive_var(y)
    se_c = math.sqrt(v_c)
    se_n = math.sqrt(v_n) if np.isfinite(v_n) else float("nan")
    lo, hi = v - z * se_c, v + z * se_c
    lo_n, hi_n = (v - z * se_n, v + z * se_n) if np.isfinite(se_n) else (None, None)
    if clip01:
        lo, hi = max(0.0, lo), min(1.0, hi)
        if lo_n is not None:
            lo_n, hi_n = max(0.0, lo_n), min(1.0, hi_n)
    inflation = (se_c / se_n) if (se_n and np.isfinite(se_n) and se_n > 0) else None
    n_eff = min(n * (v_n / v_c), float(n)) if v_c > 0 else float(n)
    return dict(v=_r(v), lo=_r(lo), hi=_r(hi),
                lo_naive=_r(lo_n), hi_naive=_r(hi_n),
                se=_r(se_c), se_naive=_r(se_n), inflation=_r(inflation, 3),
                n=int(n), n_dates=int(g), n_eff=_r(n_eff, 1),
                wide=bool(n_eff < floor), conf=conf)


def prop_ci(hits, dates, floor=30, conf=0.95):
    """Clustered confidence interval for a proportion (hit rate), CLUSTERING
    ON THE OBSERVATION DATE.

    ASSUMES: `hits` are 0/1 (or fractional-in-[0,1]) outcomes, one row each;
    `dates` is the same-length array of the date each outcome is dated to
    (the signal/event date this platform's forward windows overlap on — not
    the report's as_of date). See the module docstring for the full "when
    this is wrong" list (small G, wrong clustering axis, extreme p).

    Returns a dict — v (point estimate), lo/hi (clustered CI), lo_naive/
    hi_naive (textbook iid CI, for comparison), se/se_naive, inflation
    (se/se_naive — the audit's "~1.7x" figure), n, n_dates (=G), n_eff
    (Kish effective n — the "behaves like ~6,200" figure), wide (n_eff <
    floor: render the interval, not the point), conf.

    >>> dates = ['2024-01-02', '2024-01-02', '2024-01-03', '2024-01-03',
    ...          '2024-01-04', '2024-01-04', '2024-01-05', '2024-01-05']
    >>> hits  = [1, 1, 0, 0, 1, 1, 0, 0]          # verified by hand below
    >>> r = prop_ci(hits, dates)
    >>> r['v'], r['n'], r['n_dates']
    (0.5, 8, 4)

    Hand check: ybar=0.5, per-cluster residual sums U_g = [+1,-1,+1,-1] (each
    cluster is a perfectly duplicated pair), sum(U_g^2)=4; c=(4/3)*(7/6)=14/9;
    clustered var = (14/9)*4/64 = 0.09722 -> se=0.3118. Naive var = s^2/n with
    s^2=2/7=0.28571 -> naive var=0.035714 -> se=0.18904.
    >>> r['inflation']            # 0.3118 / 0.18904
    1.65
    >>> r['n_eff']                # 8 * (0.035714 / 0.09722)
    2.9
    >>> r['wide']                 # n_eff(2.9) < floor(30)
    True
    >>> round(r['hi'] - r['lo'], 3) > round(r['hi_naive'] - r['lo_naive'], 3)
    True
    """
    return _clustered_mean(hits, dates, floor=floor, conf=conf, clip01=True)


def mean_ci(values, dates, floor=30, conf=0.95):
    """Clustered CI for a MEAN (e.g. mean alpha, mean forward return) —
    identical machinery to `prop_ci` (see its docstring), just without the
    [0, 1] clip, since a return or alpha is unbounded.

    >>> dates = ['d1','d1','d1','d2','d2','d2','d3','d3','d3']
    >>> vals  = [1.0, 1.2, 0.8, -0.5, -0.3, -0.7, 2.0, 2.4, 1.6]
    >>> r = mean_ci(vals, dates, floor=1)
    >>> r['v']                    # (1.0+1.2+0.8-0.5-0.3-0.7+2.0+2.4+1.6)/9
    0.833333
    >>> r['n'], r['n_dates']
    (9, 3)
    >>> r['inflation'] > 1        # 3 clusters of 3 near-identical values each
    True
    """
    return _clustered_mean(values, dates, floor=floor, conf=conf, clip01=False)


def _cluster_bootstrap_stat(y, d_index, uniq, g, n_boot, seed, stat_fn):
    """Shared resampler: draw G dates with replacement, pool every row on
    each drawn date, apply `stat_fn` to the pooled values. Returns the
    n_boot-length array of bootstrap statistics."""
    by_date = {dt: np.where(d_index.values == dt)[0] for dt in uniq}
    rng = np.random.default_rng(seed)
    boot = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        draw = rng.choice(uniq, size=g, replace=True)
        idx = np.concatenate([by_date[dt] for dt in draw])
        boot[b] = stat_fn(y[idx])
    return boot


def median_ci(values, dates, floor=30, conf=0.95, n_boot=2000, seed=0):
    """Clustered CI for a MEDIAN via a cluster bootstrap on the date axis
    (see the module docstring, estimator 2). No closed-form sandwich
    variance exists for a median, so this is the only engine available for
    it; the naive reference is an ORDINARY row-level bootstrap (resample
    rows, not dates), the bootstrap analogue of `prop_ci`'s naive iid SE.

    ASSUMES / WRONG WHEN: same as `prop_ci`, plus this is a plain percentile
    bootstrap (not bias-corrected/accelerated) — adequate for a badge-width
    decision, not a precise published coverage claim (`simulate_coverage`
    validates the MEAN interval's coverage, not this one's).

    >>> dates = ['d1','d1','d2','d2','d3','d3','d4','d4','d5','d5']
    >>> vals  = [1,2, 3,4, 5,6, 7,8, 9,10]
    >>> r = median_ci(vals, dates, floor=1, n_boot=500, seed=0)
    >>> r['v']                    # median of 1..10
    5.5
    >>> r['n'], r['n_dates']
    (10, 5)
    >>> r['lo'] <= r['v'] <= r['hi']
    True
    """
    y = np.asarray(values, dtype=float)
    d = pd.Index(dates)
    n = len(y)
    if n == 0:
        return dict(v=None, lo=None, hi=None, lo_naive=None, hi_naive=None,
                    se=None, se_naive=None, inflation=None,
                    n=0, n_dates=0, n_eff=0.0, wide=True, conf=conf)
    uniq = pd.unique(d)
    g = len(uniq)
    v = float(np.median(y))
    boot = _cluster_bootstrap_stat(y, d, uniq, g, n_boot, seed, np.median)
    lo_pct, hi_pct = (1 - conf) / 2 * 100, (1 + conf) / 2 * 100
    lo_c, hi_c = np.percentile(boot, [lo_pct, hi_pct])
    se_c = float(np.std(boot, ddof=1))
    rng = np.random.default_rng(seed)
    boot_n = np.array([np.median(y[rng.integers(0, n, size=n)]) for _ in range(n_boot)])
    lo_n, hi_n = np.percentile(boot_n, [lo_pct, hi_pct])
    se_n = float(np.std(boot_n, ddof=1))
    inflation = (se_c / se_n) if se_n > 0 else None
    v_c, v_n = se_c ** 2, se_n ** 2
    n_eff = min(n * (v_n / v_c), float(n)) if v_c > 0 else float(n)
    return dict(v=_r(v), lo=_r(lo_c), hi=_r(hi_c),
                lo_naive=_r(lo_n), hi_naive=_r(hi_n),
                se=_r(se_c), se_naive=_r(se_n), inflation=_r(inflation, 3),
                n=int(n), n_dates=int(g), n_eff=_r(n_eff, 1),
                wide=bool(n_eff < floor), conf=conf)


def diff_ci(values, dates, ref=0.0, stat="mean", floor=30, conf=0.95,
            n_boot=2000, seed=0):
    """Clustered estimate of `stat` ('mean', 'median' or 'prop') of `values`,
    PLUS its difference from a reference value `ref` (default 0 — "is median
    alpha different from zero", or pass a base rate to test a hit rate
    against it) and a two-sided p-value, using the SAME date-clustered
    treatment as `prop_ci`/`mean_ci`/`median_ci`.

    stat in {'mean','prop'}  closed-form sandwich SE -> normal-approximation
                              p-value: p = 2*(1 - Phi(|diff|/se)).
    stat == 'median'         cluster bootstrap -> percentile bootstrap
                              p-value: p = 2*min(P(boot<=ref),P(boot>=ref)),
                              capped at 1.

    Adds to the base estimate dict: `ref`, `diff` (v - ref), `p`, and
    `diff_significant` (True iff `ref` falls outside [lo, hi] — equivalent,
    for the normal case, to p < 1-conf).

    >>> dates = ['d1','d1','d1','d2','d2','d2','d3','d3','d3','d4','d4','d4']
    >>> vals  = [1.0,1.2,0.8, 1.5,1.3,1.7, 0.9,1.1,1.0, 1.4,1.6,1.2]
    >>> r = diff_ci(vals, dates, ref=0.0, stat='mean', floor=1)
    >>> r['diff'], r['diff_significant']     # mean=1.225, clearly away from 0
    (1.225, True)
    """
    if stat == "mean":
        base = mean_ci(values, dates, floor=floor, conf=conf)
    elif stat == "median":
        base = median_ci(values, dates, floor=floor, conf=conf, n_boot=n_boot, seed=seed)
    elif stat == "prop":
        base = prop_ci(values, dates, floor=floor, conf=conf)
    else:
        raise ValueError("stat must be 'mean', 'median' or 'prop'")
    if base["v"] is None:
        base.update(ref=ref, diff=None, p=None, diff_significant=False)
        return base
    diff = base["v"] - ref
    if stat == "median":
        y = np.asarray(values, dtype=float)
        d = pd.Index(dates)
        uniq = pd.unique(d)
        boot = _cluster_bootstrap_stat(y, d, uniq, len(uniq), n_boot, seed, np.median)
        p = min(2 * min((boot <= ref).mean(), (boot >= ref).mean()), 1.0)
    else:
        se = base["se"]
        p = 2 * (1 - _norm_cdf(abs(diff) / se)) if se and se > 0 else None
    base.update(ref=_r(ref), diff=_r(diff), p=_r(p, 6),
                diff_significant=bool(base["lo"] is not None and
                                       (base["lo"] > ref or base["hi"] < ref)))
    return base


def verdict_vs_base(values, dates, base_rate, stat="prop", floor=30, conf=0.95,
                     n_boot=2000, seed=0):
    """The one question the UI actually asks: is this rate/mean distinguishable
    from `base_rate` at (about) two clustered standard errors — yes or no —
    returning the verdict AND the band, so a caller never re-derives the
    yes/no from lo/hi by hand (and never accidentally compares to the naive
    band instead).

    Returns `diff_ci`'s dict plus `verdict` in {'above', 'below',
    'indistinguishable'} and `distinguishable` (bool). A `wide` estimate
    (n_eff < floor) still gets a verdict — usually 'indistinguishable',
    since a wide band rarely excludes the base rate — rather than a
    separate "unknown" state, matching how the platform's badges already
    fold "too few observations" into "not proven different".

    >>> dates = ['d%d' % (i % 40) for i in range(400)]
    >>> hits  = [1]*260 + [0]*140                 # 65% hit rate, 400 rows
    >>> r = verdict_vs_base(hits, dates, base_rate=0.50, stat='prop')
    >>> r['verdict']
    'above'
    >>> r['distinguishable']
    True
    """
    d = diff_ci(values, dates, ref=base_rate, stat=stat, floor=floor,
                conf=conf, n_boot=n_boot, seed=seed)
    if d["diff"] is None or not d["diff_significant"]:
        verdict = "indistinguishable"
    else:
        verdict = "above" if d["diff"] > 0 else "below"
    d["verdict"] = verdict
    d["distinguishable"] = d["diff_significant"]
    d["base_rate"] = _r(base_rate)
    return d


def benjamini_hochberg(pvalues, alpha=0.10):
    """Benjamini-Hochberg step-up FDR control across a FAMILY of tests read
    together (every cell in one scoreboard, every pattern in one audit —
    NOT the whole platform at once; a "family" is whatever set of tests a
    reader sees side by side and might otherwise cherry-pick the best cell
    from).

    ASSUMES independence or positive dependence among the tests (the
    standard BH condition). Scoreboard cells sharing observation dates are
    positively dependent in exactly the way BH tolerates, so this is safe to
    run on p-values produced by `diff_ci`/`verdict_vs_base` on the same
    platform. WRONG WHEN tests are negatively correlated (e.g. deliberately
    opposed long/short cells) — not guarded against.

    Returns (reject, qvalues), both numpy arrays in the ORIGINAL input
    order. `reject[i]` is True iff test i survives at FDR `alpha`;
    `qvalues[i]` is the BH-adjusted p-value (the smallest alpha at which
    test i would reject) — `reject == (qvalues <= alpha)` always, which the
    doctest below cross-checks rather than assumes.

    Hand check: m=10, alpha=0.10, thresholds i/10*0.10 = 0.01,0.02,...,0.10.
    Ranks 1-3 (0.001,0.002,0.003) sit under 0.01/0.02/0.03; rank 4 (0.20)
    already exceeds 0.04 and every later rank exceeds its own threshold too,
    so k=3 rejects the first three, none of the rest.

    >>> reject, q = benjamini_hochberg(
    ...     [0.001, 0.002, 0.003, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50],
    ...     alpha=0.10)
    >>> reject.tolist()
    [True, True, True, False, False, False, False, False, False, False]
    >>> bool(np.array_equal(reject, q <= 0.10))
    True
    """
    p = np.asarray(pvalues, dtype=float)
    m = len(p)
    if m == 0:
        return np.array([], dtype=bool), np.array([], dtype=float)
    order = np.argsort(p, kind="mergesort")
    ranked = p[order]
    ranks = np.arange(1, m + 1)
    passed = ranked <= (ranks / m * alpha)
    k_max = np.max(np.where(passed)[0]) if passed.any() else -1
    reject_sorted = np.zeros(m, dtype=bool)
    reject_sorted[: k_max + 1] = True
    raw_q = ranked * m / ranks
    q_sorted = np.clip(np.minimum.accumulate(raw_q[::-1])[::-1], 0.0, 1.0)
    reject, qvalues = np.empty(m, dtype=bool), np.empty(m, dtype=float)
    reject[order], qvalues[order] = reject_sorted, q_sorted
    return reject, qvalues


# --------------------------------------------------------------- validation

def simulate_coverage(n_reps=3000, n_dates=60, n_per_date=50, p0=0.55,
                       tau=0.15, conf=0.95, floor=1, seed=12345):
    """THE PROOF this module is worth adopting over the naive formula every
    scoreboard used before it existed.

    Generates synthetic date-clustered binary data with a KNOWN true
    proportion `p0`: each of `n_dates` dates draws its OWN probability
    p_g ~ clip(Normal(p0, tau), 0.02, 0.98), then `n_per_date` Bernoulli(p_g)
    draws share that ONE probability — by construction same-day rows are
    correlated (they share p_g, a random-intercept / beta-binomial-like
    design) and cross-day rows are independent. This is the same qualitative
    shape as "a market-wide move nudges every name's odds on that date."

    For each of `n_reps` independent replications this computes BOTH the
    clustered CI (`prop_ci`) and the naive one carried alongside it
    (`lo_naive`/`hi_naive`), and records whether each interval contains the
    TRUE `p0`. A nominal `conf` interval's realised coverage should sit
    close to `conf` if the method is honest, and BELOW `conf` if it
    understates uncertainty.

    Returns {'clustered_coverage','naive_coverage','n_reps','n_total',
    'mean_inflation','mean_n_eff','p0','conf'}.

    Not a doctest — stochastic and takes a few seconds at the defaults. Run
    directly, or `python3 pipeline/inference.py` runs it with these defaults
    after the doctests.
    """
    rng = np.random.default_rng(seed)
    dates = np.array([f"d{i:03d}" for i in range(n_dates)])
    cov_c = cov_n = 0
    inflations, n_effs = [], []
    for _ in range(n_reps):
        p_g = np.clip(rng.normal(p0, tau, size=n_dates), 0.02, 0.98)
        hits = rng.binomial(1, np.repeat(p_g, n_per_date))
        rep_dates = np.repeat(dates, n_per_date)
        r = prop_ci(hits, rep_dates, floor=floor, conf=conf)
        cov_c += r["lo"] <= p0 <= r["hi"]
        cov_n += r["lo_naive"] <= p0 <= r["hi_naive"]
        if r["inflation"] is not None:
            inflations.append(r["inflation"])
        n_effs.append(r["n_eff"])
    return {
        "clustered_coverage": round(cov_c / n_reps, 4),
        "naive_coverage": round(cov_n / n_reps, 4),
        "n_reps": n_reps,
        "n_total": n_dates * n_per_date,
        "mean_inflation": round(float(np.mean(inflations)), 3),
        "mean_n_eff": round(float(np.mean(n_effs)), 1),
        "p0": p0,
        "conf": conf,
    }


if __name__ == "__main__":
    import doctest
    fail, total = doctest.testmod(verbose=False)
    print(f"doctests: {total - fail}/{total} passed")
    for tau in (0.0, 0.05, 0.15, 0.25):
        res = simulate_coverage(tau=tau)
        print(f"tau={tau:5.2f}  clustered_coverage={res['clustered_coverage']:.3f}"
              f"  naive_coverage={res['naive_coverage']:.3f}"
              f"  mean_inflation={res['mean_inflation']:.2f}"
              f"  mean_n_eff={res['mean_n_eff']:.0f}/{res['n_total']}")
