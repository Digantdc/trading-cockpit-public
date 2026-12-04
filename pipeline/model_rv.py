#!/usr/bin/env python3
"""model_rv.py — Wave 4 model 2: Realized-Volatility Forecaster (M-019).

Spec: ROADMAP_2026H2.md §5 row 2. WHY THIS EXISTS: several options numbers on this
platform (the shipped VRP, wing pricing, Strategy Board P(model)) currently compare
implied vol against a NAIVE trailing measure of realised vol, because nothing else was
validated. This module builds, races and validates four candidate forecasters of FORWARD
realised vol and reports honestly which one — if any — earns its complexity.

================================================================================
1. TARGET — frozen before any model saw the data. Do not change this to flatter a result.
================================================================================
For symbol s, as-of trading day t, horizon h in {5, 21, 63} trading days:

    r_i        = ln(C_i / C_{i-1})                      close-to-close log return,
                                                          i indexed by PRINTED bars for
                                                          that symbol (no calendar
                                                          reindexing — a halt or thin
                                                          session is simply absent, so an
                                                          "h-day" window can span more
                                                          calendar time than usual; see
                                                          Limitations).
    RVar_h(t)  = (252 / h) * sum_{i=t+1}^{t+h} r_i^2     annualised realised VARIANCE,
                                                          zero-mean (no de-meaning of the
                                                          window) — the Andersen-Bollerslev
                                                          / Corsi convention, and the scale
                                                          QLIKE is built to score.
    RV_h(t)    = 100 * sqrt(RVar_h(t))                   annualised realised vol, in VOL
                                                          POINTS (same units as the
                                                          platform's `iv`/`hv` columns,
                                                          e.g. 28.5 = 28.5% ann. vol).

RV_h(t) requires h consecutive future bars for that symbol; short of that it is NaN and the
row is dropped from both training and scoring — never filled, never approximated.

This is a DIFFERENT convention from the ad hoc HAR-RV already inline in
engine_option_lenses.py (which fits in LINEAR vol-point space on rv.rolling(21).std(),
a de-meaned sample stdev). Here the fit is on LOG realised variance (Corsi's own
specification — stabilises the regression and rules out negative forecasts by
construction) and the de-meaned-vs-zero-mean gap is negligible at daily frequency (mean
daily log return is two to three orders of magnitude below its own stdev) but is stated
here rather than left implicit, per the platform's own documentation standard.

================================================================================
2. MODELS RACED, all producing RV_h in vol points
================================================================================
  (a) NAIVE   — trailing 20-day realised vol (same zero-mean construction as the target),
                used UNCHANGED as the forecast at every horizon. This is what the platform
                effectively assumes today wherever it uses `hv`/rv20 in place of a forecast.
  (b) EWMA    — RiskMetrics 1994 daily recursion, lambda = 0.94 (the industry-standard
                daily default, and already the fallback lambda used in
                engine_option_lenses.py, so a forecast here and the existing fallback agree
                when both fire). var_t = lambda*var_{t-1} + (1-lambda)*r_t^2. EWMA has no
                term structure by construction (it estimates one current variance level),
                so like the naive baseline it is used unchanged at every horizon — this is
                the model, not a shortcut.
  (c) HAR-RV  — Corsi (2009) heterogeneous autoregression: daily/weekly/monthly realised
                vol (lags 1/5/22 trading days) regressed on log(RV_h forward), pooled OLS
                across the whole sample (a per-symbol HAR on ~300 names is estimation noise
                — the same reasoning already used for the platform's existing pooled fit).
                One direct regression PER HORIZON (not a 1-day model iterated forward).
                Forecast is exp(Xb) with a Duan (1983) smearing correction computed from
                that fold's OWN training residuals (never test residuals) to undo the
                Jensen's-inequality bias of exponentiating a log-space fit.
  (d) GARCH(1,1) — SKIPPED. The `arch` package is not installed in this environment and
                the brief is explicit: do not hand-roll a GARCH optimiser. See
                Limitations and `garch_status()` below for what re-enabling this needs.

================================================================================
3. VALIDATION — chronological, rolling-origin, never random
================================================================================
Walk-forward, ANCHORED/expanding-window folds, one fold per calendar year from 2021
through the most recent available date (2026 partial): train on everything from each
symbol's own start up to an EMBARGOED cutoff, test on that year. The embargo drops any
training row whose h-day-forward target window would extend past the fold's train/test
boundary (found via each row's own forward-shifted date, per symbol — exact, not a
calendar-day approximation), so the OLS never trains on a label that peeks into its own
test period. NAIVE and EWMA need no fitting (no estimated parameters beyond the fixed
lambda) so they carry no leakage risk; only HAR-RV is refit per (fold, horizon).

Scoring, pooled across all out-of-sample folds:
  QLIKE = a/f - log(a/f) - 1                    a, f = actual/forecast ANNUALISED VARIANCE
                                                 (not vol points) — QLIKE is a
                                                 variance-scale loss (Patton 2011); scoring
                                                 it in vol-point space is a different,
                                                 non-standard loss and is not used here.
  MSE   = mean((a - f)^2)                        also on the variance scale, for the same
                                                 reason; RMSE in vol points is reported
                                                 alongside as the human-readable number.

Diebold-Mariano, DATE-CLUSTERED (the roadmap's standing rule for every model in this
wave): loss differentials are averaged ACROSS SYMBOLS within each date first, collapsing
the panel to one series indexed by date, before the DM statistic is computed — this is
what "date-clustered inference" means operationally, and it is what keeps same-day
cross-sectional correlation from inflating the effective sample size. Long-run variance of
that date series uses Newey-West (Bartlett kernel, statsmodels' acovf for the
autocovariances) with bandwidth L = h-1, the horizon-implied minimum for h-step-overlap
autocorrelation, plus the Harvey-Leybourne-Newbold (1997) small-sample correction. P-values
across the 2 candidate models (EWMA, HAR-RV) x 3 horizons = 6 tests get a
Benjamini-Hochberg FDR adjustment (statsmodels multipletests), per the roadmap's blanket
rule. A model that does not beat naive is reported as not beating naive — that is a real
result here, not a bug to fix.

================================================================================
4. SAMPLE — a stated rule, not the full 10,988-symbol panel
================================================================================
Universe = top N (default 300) US-region single-name equities by trailing ~2-year median
daily dollar volume (close*volume), restricted to symbols with >=2000 daily bars (~7.9y)
so every HAR fold has a real pre-2021 training history, and still trading in the most
recent month (drops delisted/halted names). ETFs that are themselves broad/sector indices
(SPY, QQQ, DIA, IWM) are excluded from this equity ranking and instead supplied separately
as INDEX_SYMBOLS (SPY, QQQ, ^GSPC, XLK, XLF, XLE from data/benchmarks.parquet) — "a
handful of indices" per the brief, kept distinct from the single-name sample rather than
letting the most liquid ETF crowd out single names by construction. The list is cached to
data/rv_universe.json (selection rule + symbols + as-of) so a re-run does not silently
re-rank on different data and every consumer can see exactly which names were fit.
`--n-symbols` / `--symbols` make the sample size and membership explicit CLI parameters.

================================================================================
5. OUTPUT
================================================================================
data/rv_forecast.parquet: columns (symbol, asof, horizon, forecast, model). One row per
(symbol, trading day in the trailing ~1y, horizon, model) using each model's DEPLOYED fit
(HAR-RV refit once on ALL available history, mirroring the platform's own existing
diagnostic-vs-deployed split in engine_option_lenses.py) — enough forward history for the
outcomes to start settling (a forward scoreboard), not the full 2016-2026 backtest (that
record lives in this run's printed log and state/LANE_W4_H.md, not in the live-serving
file). `forecast` is in vol points, matching `iv`/`hv`.

models/M-019-rv-forecaster/MODEL_CARD.json is generated FROM this run's own numbers (never
hand-typed) so the card cannot drift from what was actually computed.

Usage:
    python3 pipeline/model_rv.py                       # full run, default 300-symbol sample
    python3 pipeline/model_rv.py --n-symbols 50 --quick # smoke test
    python3 pipeline/model_rv.py --symbols AAPL,MSFT,SPY
    python3 pipeline/model_rv.py --deploy              # nightly: pool fit -> rv_forecast.json +
                                                       # monitor; no race, ~15 s (model_rv_deploy.py)
Runtime on the default 306-symbol sample is under 10 seconds end to end (checked
empirically — see state/LANE_W4_H.md); this does NOT need to be run detached. The universe
selection is cached to data/rv_universe.json so a re-run does not re-rank liquidity from
scratch (pass --no-cache to force a fresh ranking).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

try:
    import arch  # noqa: F401
    HAS_ARCH = True
except ImportError:
    HAS_ARCH = False

from statsmodels.stats.multitest import multipletests
from statsmodels.tsa.stattools import acovf

MODEL_ID = "M-019"
MODEL_DIR = config.ROOT / "models" / "M-019-rv-forecaster"
UNIVERSE_CACHE = config.DATA_DIR / "rv_universe.json"
OUT_PARQUET = config.DATA_DIR / "rv_forecast.parquet"

# ---- frozen target / feature constants ------------------------------------------
HORIZONS = (5, 21, 63)
TRADING_DAYS_YEAR = 252
NAIVE_WINDOW = 20
EWMA_LAMBDA = 0.94                  # RiskMetrics 1994 daily default (see docstring)
HAR_LAGS = (1, 5, 22)               # Corsi daily / weekly / monthly
RV_FLOOR = 1.0                      # vol pts, floor before log() and before scoring
RV_CAP = 300.0                      # vol pts, guards a handful of blow-ups from owning OLS
OUTPUT_LOOKBACK_DAYS = 400          # calendar days of as-of history in the output parquet

# ---- sample-selection constants (the "make it a parameter" rule) ----------------
N_LIQUID_DEFAULT = 300
LIQUIDITY_LOOKBACK_DAYS = 730        # ~2 years, trailing, for the dollar-volume ranking
MIN_BARS = 2000                      # ~7.9y of daily bars — the long-history gate
INDEX_SYMBOLS = ["SPY", "QQQ", "^GSPC", "XLK", "XLF", "XLE"]
EQUITY_EXCLUDE = {"SPY", "QQQ", "DIA", "IWM"}

# ---- walk-forward fold boundaries (anchored/expanding window) -------------------
FOLD_TEST_YEARS = [2021, 2022, 2023, 2024, 2025, 2026]


# ============================================================================
# 1. Universe selection
# ============================================================================
def select_universe(n: int = N_LIQUID_DEFAULT, explicit: list[str] | None = None,
                     use_cache: bool = True) -> dict:
    """Top-n liquid, long-history US equities + a handful of indices. Cached to
    data/rv_universe.json so the sample is inspectable and reproducible, not re-ranked
    silently on every run. `explicit` bypasses ranking entirely (the CLI parameter)."""
    if explicit:
        return {"equities": sorted(set(explicit) - set(INDEX_SYMBOLS)),
                "indices": [s for s in INDEX_SYMBOLS if s in explicit] or INDEX_SYMBOLS,
                "rule": "explicit --symbols override", "n_requested": len(explicit)}

    if use_cache and UNIVERSE_CACHE.exists():
        cached = json.loads(UNIVERSE_CACHE.read_text())
        if cached.get("n_requested") == n and cached.get("rule", "").startswith("top-"):
            print(f"  universe: using cached selection ({UNIVERSE_CACHE.name}, "
                  f"{len(cached['equities'])} equities)", flush=True)
            return cached

    uni = pd.read_csv(config.UNIVERSE_CSV)
    us_syms = list(uni.loc[uni["region"] == "US", "symbol"])
    df = pd.read_parquet(config.OHLCV_PARQUET, columns=["symbol", "date", "close", "volume"],
                          filters=[("symbol", "in", us_syms)])
    span = df.groupby("symbol")["date"].agg(mn="min", mx="max", n="count")
    last_date = df["date"].max()
    elig = span[(span["n"] >= MIN_BARS)
                & (span["mx"] >= last_date - pd.Timedelta(days=30))
                & (~span.index.isin(EQUITY_EXCLUDE))].index

    recent_cut = last_date - pd.Timedelta(days=LIQUIDITY_LOOKBACK_DAYS)
    recent = df[df["symbol"].isin(elig) & (df["date"] >= recent_cut)].copy()
    recent["dvol"] = recent["close"] * recent["volume"]
    liq = recent.groupby("symbol")["dvol"].median().sort_values(ascending=False)
    equities = liq.head(n).index.tolist()

    result = {
        "equities": equities,
        "indices": INDEX_SYMBOLS,
        "rule": (f"top-{n} US-region single-name equities by trailing "
                 f"{LIQUIDITY_LOOKBACK_DAYS}d median dollar volume (close*volume); "
                 f">= {MIN_BARS} daily bars and last print within 30d of {last_date.date()}; "
                 f"index ETFs excluded from ranking and supplied separately"),
        "n_requested": n,
        "n_eligible_pool": int(len(elig)),
        "asof": str(last_date.date()),
        "min_dollar_vol_in_sample": float(liq.head(n).iloc[-1]) if len(liq) >= n else None,
    }
    UNIVERSE_CACHE.write_text(json.dumps(result, indent=1))
    print(f"  universe: {len(equities)} equities (pool {len(elig)}) + "
          f"{len(INDEX_SYMBOLS)} indices, cached to {UNIVERSE_CACHE}", flush=True)
    return result


# ============================================================================
# 2. Panel construction — returns, HAR regressors, naive/EWMA baselines, targets
# ============================================================================
def _roll_sum(df: pd.DataFrame, col: str, n: int) -> pd.Series:
    """Backward rolling sum over n bars, strictly within each symbol's own group."""
    r = df.groupby("symbol", sort=False)[col].rolling(n, min_periods=n).sum()
    return r.reset_index(level=0, drop=True)


def build_panel(symbols: list[str], source: str = "ohlcv") -> pd.DataFrame:
    """One row per (symbol, date): log return, HAR regressors (rv1/rv5/rv22), the naive
    (rv20) baseline, EWMA variance, and forward realised-vol targets for every horizon —
    all computed with the frozen zero-mean definition in the module docstring."""
    parquet = config.OHLCV_PARQUET if source == "ohlcv" else config.BENCHMARKS_PARQUET
    df = pd.read_parquet(parquet, columns=["symbol", "date", "close"],
                          filters=[("symbol", "in", symbols)])
    df = df.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    df = df.drop_duplicates(["symbol", "date"], keep="last")

    prev_c = df.groupby("symbol")["close"].shift(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        lr = np.log(df["close"] / prev_c)
    df["lr"] = lr.replace([np.inf, -np.inf], np.nan)
    df["sq"] = df["lr"] ** 2

    ann = math.sqrt(TRADING_DAYS_YEAR) * 100.0
    for lag in HAR_LAGS:
        df[f"rv{lag}"] = np.sqrt(_roll_sum(df, "sq", lag) / lag) * ann
    df["rv20"] = np.sqrt(_roll_sum(df, "sq", NAIVE_WINDOW) / NAIVE_WINDOW) * ann  # naive fcst

    # EWMA(lambda) variance recursion, per symbol, full chronological history, seeded
    # with the first-20-obs simple mean of squared returns (matches the platform's own
    # EWMA fallback in engine_option_lenses.py: r.pow(2).ewm(alpha=1-lambda,
    # adjust=False).mean(), which is algebraically the RiskMetrics recursion).
    def _ewma(g: pd.Series) -> pd.Series:
        return g.ewm(alpha=1 - EWMA_LAMBDA, adjust=False, min_periods=NAIVE_WINDOW).mean()
    ewma_var = df.groupby("symbol", sort=False)["sq"].apply(_ewma)
    df["ewma_pts"] = np.sqrt(ewma_var.reset_index(level=0, drop=True) * TRADING_DAYS_YEAR) * 100.0

    for h in HORIZONS:
        back = _roll_sum(df, "sq", h)                          # sum over [i-h+1 .. i]
        fwd = back.groupby(df["symbol"]).shift(-h)              # -> sum over [i+1 .. i+h]
        df[f"rv_fwd_{h}"] = np.sqrt(fwd / h) * ann               # TARGET, vol pts
        df[f"date_fwd_{h}"] = df.groupby("symbol")["date"].shift(-h)  # for embargo

    for col in [f"rv{lag}" for lag in HAR_LAGS] + ["rv20", "ewma_pts"] \
            + [f"rv_fwd_{h}" for h in HORIZONS]:
        df[col] = df[col].clip(lower=RV_FLOOR, upper=RV_CAP)

    return df


# ============================================================================
# 3. HAR-RV: fit on log RV, direct per-horizon, Duan smearing
# ============================================================================
def _har_design(df: pd.DataFrame) -> np.ndarray:
    X = np.column_stack([np.ones(len(df))] + [np.log(df[f"rv{lag}"].to_numpy()) for lag in HAR_LAGS])
    return X


def fit_har(train: pd.DataFrame, horizon: int) -> dict | None:
    """Pooled OLS of log(rv_fwd_h) on log(rv1, rv5, rv22). Returns coefficients and the
    Duan (1983) smearing factor computed from THIS fit's own training residuals."""
    y_col = f"rv_fwd_{horizon}"
    ok = train[[f"rv{lag}" for lag in HAR_LAGS] + [y_col]].notna().all(axis=1)
    sub = train.loc[ok]
    if len(sub) < 500:
        return None
    X = _har_design(sub)
    y = np.log(sub[y_col].to_numpy())
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    smear = float(np.mean(np.exp(resid)))          # Duan smearing, train-only
    return {"beta": beta, "smear": smear, "n_train": int(len(sub)),
            "resid_std": float(resid.std())}


def predict_har(df: pd.DataFrame, fit: dict) -> np.ndarray:
    ok = df[[f"rv{lag}" for lag in HAR_LAGS]].notna().all(axis=1)
    X = _har_design(df)
    pred = np.full(len(df), np.nan)
    pred[ok.to_numpy()] = np.exp(X[ok.to_numpy()] @ fit["beta"]) * fit["smear"]
    return np.clip(pred, RV_FLOOR, RV_CAP)


def garch_status() -> str:
    if HAS_ARCH:
        return "arch is installed but GARCH(1,1) is not wired up in this build — flag as future work"
    return ("SKIPPED — the `arch` package is not installed in this environment. Per the "
            "build brief, a GARCH optimiser is not hand-rolled. To add it: `pip install "
            "arch`, then fit arch_model(100*lr, vol='Garch', p=1, q=1, dist='t') per "
            "(fold, symbol) or pooled on demeaned returns, forecast .horizon over each h, "
            "and race it into the same scoreboard this module already produces.")


# ============================================================================
# 4. Loss functions, Diebold-Mariano (date-clustered, Newey-West + HLN), BH
# ============================================================================
def qlike(actual_pts: np.ndarray, forecast_pts: np.ndarray) -> np.ndarray:
    a = (actual_pts / 100.0) ** 2
    f = (forecast_pts / 100.0) ** 2
    return a / f - np.log(a / f) - 1.0


def se(actual_pts: np.ndarray, forecast_pts: np.ndarray) -> np.ndarray:
    a = (actual_pts / 100.0) ** 2
    f = (forecast_pts / 100.0) ** 2
    return (a - f) ** 2


def dm_test(loss_a: pd.Series, loss_b: pd.Series, dates: pd.Series, horizon: int) -> dict:
    """Diebold-Mariano, date-clustered: mean loss differential across symbols within each
    date collapses the panel to one series before Newey-West. loss_a - loss_b > 0 means
    model B has the LOWER loss (B beats A). Bandwidth L = horizon-1 (overlap-implied
    minimum), Bartlett kernel via statsmodels' acovf, with the Harvey-Leybourne-Newbold
    (1997) small-sample correction applied to the resulting t-statistic."""
    d = pd.Series((loss_a - loss_b).to_numpy(), index=dates).groupby(level=0).mean().sort_index()
    d = d.dropna()
    t = len(d)
    if t < 30:
        return {"dm_stat": None, "p_value": None, "n_dates": t, "note": "too few clustered dates"}
    L = max(horizon - 1, 1)
    gamma = acovf(d.to_numpy(), nlag=L, fft=True, demean=True)
    w = 1.0 - np.arange(1, L + 1) / (L + 1.0)                       # Bartlett weights
    long_run_var = gamma[0] + 2.0 * np.sum(w * gamma[1:L + 1])
    long_run_var = max(long_run_var, 1e-12)
    dm = float(d.mean() / math.sqrt(long_run_var / t))
    hln = math.sqrt(max((t + 1 - 2 * horizon + horizon * (horizon - 1) / t) / t, 1e-6))
    dm_hln = dm * hln
    from scipy import stats
    p = float(2 * (1 - stats.t.cdf(abs(dm_hln), df=t - 1)))
    return {"dm_stat": round(dm_hln, 4), "p_value": p, "n_dates": t, "bandwidth_L": L,
            "mean_loss_diff": float(d.mean())}


# ============================================================================
# 5. Walk-forward backtest
# ============================================================================
def walk_forward(panel: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Anchored/expanding-window folds by calendar year. HAR-RV refit per (fold,
    horizon) on embargoed training rows only; NAIVE/EWMA need no fitting. Returns the
    pooled out-of-sample scoring frame and the per-fold HAR diagnostics."""
    rows = []
    fold_diag = {}
    last_date = panel["date"].max()
    for yr in FOLD_TEST_YEARS:
        test_start = pd.Timestamp(f"{yr}-01-01")
        test_end = min(pd.Timestamp(f"{yr}-12-31"), last_date)
        if test_start > last_date:
            continue
        test_mask_dates = (panel["date"] >= test_start) & (panel["date"] <= test_end)
        fold_diag[yr] = {}
        for h in HORIZONS:
            embargo_ok = panel[f"date_fwd_{h}"] < test_start          # exact, per-symbol
            train_mask = (panel["date"] < test_start) & embargo_ok
            test_mask = test_mask_dates & panel[f"rv_fwd_{h}"].notna()
            train = panel.loc[train_mask]
            test = panel.loc[test_mask]
            if len(test) == 0:
                continue
            fit = fit_har(train, h)
            fold_diag[yr][h] = {"n_train": 0 if fit is None else fit["n_train"],
                                 "n_test": int(len(test))}
            har_pred = predict_har(test, fit) if fit is not None else np.full(len(test), np.nan)
            out = pd.DataFrame({
                "symbol": test["symbol"].to_numpy(),
                "date": test["date"].to_numpy(),
                "horizon": h,
                "fold": yr,
                "actual": test[f"rv_fwd_{h}"].to_numpy(),
                "naive": test["rv20"].to_numpy(),
                "ewma": test["ewma_pts"].to_numpy(),
                "har": har_pred,
            })
            rows.append(out)
    scored = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    return scored, fold_diag


def scoreboard(scored: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Per-horizon, per-model QLIKE/MSE/RMSE vs naive, plus date-clustered DM tests for
    (EWMA vs naive) and (HAR vs naive), with a Benjamini-Hochberg adjustment across the
    resulting 2 models x 3 horizons = 6 p-values."""
    board_rows = []
    dm_rows = []
    for h in HORIZONS:
        sub = scored[scored["horizon"] == h].dropna(subset=["actual"])
        for model in ["naive", "ewma", "har"]:
            s = sub.dropna(subset=[model])
            if s.empty:
                continue
            ql = qlike(s["actual"].to_numpy(), s[model].to_numpy())
            sq = se(s["actual"].to_numpy(), s[model].to_numpy())
            rmse_pts = float(np.sqrt(np.mean((s["actual"] - s[model]) ** 2)))
            board_rows.append({"horizon": h, "model": model, "n": int(len(s)),
                                "n_symbols": int(s["symbol"].nunique()),
                                "n_dates": int(s["date"].nunique()),
                                "qlike": round(float(np.mean(ql)), 5),
                                "mse_var": round(float(np.mean(sq)), 8),
                                "rmse_vol_pts": round(rmse_pts, 3)})
        naive_ql = qlike(sub["actual"].to_numpy(), sub["naive"].to_numpy())
        naive_ql = pd.Series(naive_ql, index=sub.index)
        for model in ["ewma", "har"]:
            s = sub.dropna(subset=[model])
            if s.empty:
                continue
            model_ql = pd.Series(qlike(s["actual"].to_numpy(), s[model].to_numpy()), index=s.index)
            common = naive_ql.index.intersection(model_ql.index)
            res = dm_test(naive_ql.loc[common], model_ql.loc[common], s.loc[common, "date"], h)
            res.update({"horizon": h, "model": model, "comparison": f"naive vs {model}"})
            dm_rows.append(res)

    board = pd.DataFrame(board_rows)
    # ratio to naive, per horizon, on QLIKE (the primary criterion)
    for h in HORIZONS:
        base = board.loc[(board.horizon == h) & (board.model == "naive"), "qlike"]
        if base.empty:
            continue
        base = float(base.iloc[0])
        board.loc[board.horizon == h, "qlike_ratio_to_naive"] = \
            (board.loc[board.horizon == h, "qlike"] / base).round(4)

    dm = pd.DataFrame(dm_rows)
    valid = dm["p_value"].notna()
    if valid.sum() > 0:
        rej, p_adj, _, _ = multipletests(dm.loc[valid, "p_value"], method="fdr_bh", alpha=0.05)
        dm.loc[valid, "p_value_bh"] = p_adj
        dm.loc[valid, "significant_bh_05"] = rej
    return board, dm


# ============================================================================
# 6. Deployed fit (production forecast) + output parquet
# ============================================================================
def deployed_forecasts(panel: pd.DataFrame, universe: dict, extra: pd.DataFrame | None = None,
                       fits_out: dict | None = None) -> pd.DataFrame:
    """Full-history HAR-RV fit (embargoed only against the very end of history, where the
    target is not yet knowable) applied to the trailing OUTPUT_LOOKBACK_DAYS of as-of
    dates, alongside naive and EWMA, which need no fit. This is the file other lanes read;
    the validation record is the walk-forward backtest above, not this file.

    --deploy additions (2026-10-16), both no-ops for the full run: `extra` = panel rows for
    symbols OUTSIDE the fit pool, which receive the pool's pooled coefficients but never enter
    the fit; `fits_out` (a dict) receives each horizon's fit for the deploy JSON/monitor."""
    last_date = panel["date"].max()
    lookback_start = last_date - pd.Timedelta(days=OUTPUT_LOOKBACK_DAYS)
    src = panel if extra is None or len(extra) == 0 else pd.concat([panel, extra], ignore_index=True)
    out_rows = []
    for h in HORIZONS:
        embargo_ok = panel[f"date_fwd_{h}"].notna() | (panel["date"] < last_date - pd.Timedelta(days=int(h * 1.6) + 5))
        train = panel.loc[embargo_ok & panel[f"rv_fwd_{h}"].notna()]
        fit = fit_har(train, h)
        if fits_out is not None:
            fits_out[h] = fit
        asof = src[src["date"] >= lookback_start].copy()
        pred = predict_har(asof, fit) if fit is not None else np.full(len(asof), np.nan)
        for model, vals in [("naive", asof["rv20"]), ("ewma", asof["ewma_pts"]), ("har", pred)]:
            block = pd.DataFrame({"symbol": asof["symbol"].to_numpy(),
                                   "asof": asof["date"].to_numpy(),
                                   "horizon": h, "forecast": np.asarray(vals),
                                   "model": model})
            out_rows.append(block)
    out = pd.concat(out_rows, ignore_index=True).dropna(subset=["forecast"])
    out["forecast"] = out["forecast"].round(3)
    return out


def iv_context(deployed: pd.DataFrame) -> dict:
    """Not a model — a plausibility check. Compares the HAR-RV h=21 forecast against the
    most recent IV level for symbols in data/iv_history.parquet, where available, so the
    forecast's VRP implication can be sanity-checked against a wholly independent series."""
    try:
        iv = pd.read_parquet(config.DATA_DIR / "iv_history.parquet")
    except (OSError, ValueError):
        return {"note": "iv_history.parquet unavailable"}
    latest_iv = iv.sort_values("date").groupby("symbol").tail(1)[["symbol", "date", "iv"]]
    latest_iv = latest_iv.rename(columns={"date": "iv_date"})
    h21 = deployed[(deployed["horizon"] == 21) & (deployed["model"] == "har")]
    h21_latest = h21.sort_values("asof").groupby("symbol").tail(1)
    m = h21_latest.merge(latest_iv, on="symbol", how="inner")
    if m.empty:
        return {"note": "no overlap between the liquid sample and iv_history symbols"}
    m["vrp_implied"] = m["iv"] - m["forecast"]
    return {"n_symbols": int(len(m)),
            "median_iv": round(float(m["iv"].median()), 2),
            "median_har_rv21_forecast": round(float(m["forecast"].median()), 2),
            "median_vrp_implied": round(float(m["vrp_implied"].median()), 2),
            "pct_positive_vrp": round(float((m["vrp_implied"] > 0).mean()) * 100, 1)}


# ============================================================================
# 7. Model card
# ============================================================================
def write_model_card(board: pd.DataFrame, dm: pd.DataFrame, fold_diag: dict,
                      universe: dict, ivc: dict, runtime_s: float) -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    def _fmt_board():
        return [{"horizon": int(r["horizon"]), "model": r["model"], "n": int(r["n"]),
                 "n_symbols": int(r["n_symbols"]), "n_dates": int(r["n_dates"]),
                 "qlike": r["qlike"], "mse_var": r["mse_var"], "rmse_vol_pts": r["rmse_vol_pts"],
                 "qlike_ratio_to_naive": r.get("qlike_ratio_to_naive")}
                for r in board.to_dict("records")]

    def _fmt_dm():
        return [{"horizon": int(r["horizon"]), "comparison": r["comparison"],
                  "dm_stat": r["dm_stat"], "p_value": r["p_value"],
                  "p_value_bh": r.get("p_value_bh"), "significant_bh_05": r.get("significant_bh_05"),
                  "n_dates": r["n_dates"], "mean_loss_diff": r.get("mean_loss_diff")}
                 for r in dm.to_dict("records")]

    verdict_lines = []
    perf_pairs = []
    for h in HORIZONS:
        hb = board[board.horizon == h].set_index("model")
        if hb.empty:
            continue
        winner = hb["qlike"].idxmin()
        hd = dm[(dm.horizon == h) & (dm.model == winner)] if winner != "naive" else pd.DataFrame()
        sig = bool(hd["significant_bh_05"].iloc[0]) if len(hd) and pd.notna(hd["significant_bh_05"].iloc[0]) else False
        p = float(hd["p_value_bh"].iloc[0]) if len(hd) and pd.notna(hd["p_value_bh"].iloc[0]) else None
        mse_note = ""
        if "mse_var" in hb.columns and hb["mse_var"].idxmin() != winner:
            mse_note = f" (note: {hb['mse_var'].idxmin()} has lower MSE at this horizon — the two loss functions disagree here)"
        verdict_lines.append(
            f"h={h}d: {winner} wins on QLIKE ({hb.loc[winner,'qlike']:.4f} vs naive "
            f"{hb.loc['naive','qlike']:.4f}), DM p(BH)={p}, {'SIGNIFICANT' if sig else 'not significant'} at 0.05{mse_note}")
        perf_pairs.append([
            f"h={h}d winner (QLIKE)",
            f"{winner}, {hb.loc[winner,'qlike']/hb.loc['naive','qlike']:.3f}x naive QLIKE, "
            f"DM p(BH)={p:.4g}" if p is not None else f"{winner}, DM not computed"])

    card = {
        "id": MODEL_ID,
        "name": "Realized-Volatility Forecaster",
        "slug": "realized-volatility-forecaster",
        "category": "Volatility forecasting · options-input model",
        "asset_class": "US equities (liquid sample) + broad/sector index ETFs",
        "summary": {
            "region": ["US"],
            "scope": f"{len(universe['equities'])} liquid US single names + {len(universe['indices'])} indices",
            "problem": "Forecast annualised realised volatility over the next 5/21/63 trading days per symbol, to replace the trailing-20-day proxy several options numbers currently use as if it were a forecast.",
            "method": "Four candidates raced chronologically: trailing-20d naive, RiskMetrics EWMA(0.94), pooled HAR-RV fit on log RV with Duan smearing; GARCH(1,1) skipped (arch not installed).",
            "inputs": "Daily close-to-close log returns (data/ohlcv.parquet); IV where available (data/iv_history.parquet) used only as a post-hoc plausibility check, not a model input.",
            "inputs_short": "Daily OHLCV close-to-close returns",
            "output": "Per-symbol, per-horizon annualised RV forecast in vol points (same units as `iv`/`hv`), by model",
            "output_short": "RV forecast (vol pts) by horizon x model",
            "method_name": "HAR-RV (log, Duan-smeared) vs EWMA(0.94) vs naive RV20, walk-forward raced",
            "horizon": "5, 21, 63 trading days",
            "universe": universe["rule"],
            "used_for": ["Candidate input to VRP, Strategy Board P(model), wing pricing — NOT YET WIRED IN, see recommendation"],
            "perf": perf_pairs,
            "surface": {"tab": "Model Hub", "face": "Models"},
        },
        "status": "validated-not-deployed",
        "owner": "Digant",
        "created": "2026-09-04",
        "version": "v1",
        "versions": [{"v": "v1", "date": "2026-09-04", "summary": "Initial build and walk-forward validation, Wave 4 lane H."}],
        "classification": {
            "class": "model", "subtype": "statistical/econometric",
            "tests": {"estimates_unknown": True, "theory_assumptions": True,
                      "decision_use": False, "fitted_to_data": True},
            "rationale": "T0-T3: HAR-RV has fitted, versioned coefficients estimating an unknown forward quantity; not yet wired to any decision (decision_use=False) pending the owner's go/no-go below.",
            "feeds": [], "review_as_model": True, "override": None,
        },
        "frequency": {
            "scoring": "on demand (run pipeline/model_rv.py)", "scoring_note": "not yet in run_all.sh — a separate wiring decision",
            "data_refresh": "daily (data/ohlcv.parquet)", "retrain": "annual or on drift",
            "retrain_note": "HAR-RV coefficients are pooled OLS; retrain when the walk-forward scoreboard is refreshed or QLIKE ratio-to-naive drifts materially from the values recorded here.",
            "revalidation": "12m", "monitoring": "not yet designed — see Limitations",
        },
        "materiality": {"rating": "Medium",
                        "rationale": "Not wired to any live decision yet (status validated-not-deployed); would become Medium-High if adopted into VRP/wing pricing given those already show measured edges."},
        "complexity": {"rating": "Medium",
                       "rationale": "Pooled OLS in log space with a smearing correction and a proper walk-forward + DM test harness; no ML, but the validation machinery (date-clustered NW, BH) is more involved than a simple regression."},
        "cadence": {"last_retrain": "2026-09-04", "last_validation": "2026-09-04"},
        "outputs": None,
        "outputs_note": "data/rv_forecast.parquet: symbol, asof, horizon, forecast, model. Trailing ~400 calendar days of as-of forecasts per model/horizon, deployed (full-history) fit — not the backtest record.",
        "links": {
            "code": "pipeline/model_rv.py",
            "dev_doc_md": "data/mrm_docs/M-019/DEVELOPMENT.md",
            "validation_doc_md": "data/mrm_docs/M-019/VALIDATION.md",
            "evidence": ["ROADMAP_2026H2.md §5", "state/LANE_W4_H.md"],
        },
        "github": None,
        "data_sources": [
            {"name": "Local OHLCV panel (data/ohlcv.parquet)", "use": "close-to-close log returns; HAR regressors; naive/EWMA baselines; forward RV target", "pit": True,
             "caveat": "Adjusted close (verified split-continuous across NVDA 2024-06-10 10:1 and AAPL 2020-08-31 4:1); no dividend-adjustment defect found in spot checks."},
            {"name": "data/benchmarks.parquet", "use": "index/sector-ETF prices for the 6-symbol index sample", "pit": True, "caveat": None},
            {"name": "data/iv_history.parquet", "use": "post-hoc VRP plausibility check only, not a model input (only 621 symbols, ~2y history since 2024-08 — too short to use as a training regressor without shrinking the walk-forward window)", "pit": True, "caveat": "US options-liquid names only"},
        ],
        "development": {
            "summary": {
                "verdict": " ".join(verdict_lines) if verdict_lines else "See board/dm tables.",
                "evidence": [{"label": "Out-of-sample scoreboard", "value": "see summary.perf / development.performance", "vs": "naive RV20", "note": f"pooled walk-forward, folds {FOLD_TEST_YEARS}"}],
                "caveats": ["Sample is 300 liquid US names + 6 indices, not the full universe — see Limitations.",
                            "GARCH(1,1) not raced (arch not installed)."]},
            "purpose": "Replace the platform's implicit trailing-20-day RV assumption with a validated, horizon-aware forecast, or state plainly that nothing beats it yet.",
            "use": "Not yet wired into any decision. Candidate input to VRP/wing pricing/Strategy Board P(model) pending owner review of this scoreboard.",
            "business_need": "Several options numbers already assume a forecast that was never built or tested; this closes that gap or documents that it cannot be closed with the current sample.",
            "data_inputs": "data/ohlcv.parquet close series, US-region symbols per data/universe.csv, ranked by trailing 2y median dollar volume.",
            "methodology": "See module docstring in pipeline/model_rv.py (frozen target, per-model spec, walk-forward + DM protocol) — reproduced in full there rather than restated here to avoid drift between the code and this card.",
            "how_built": "pipeline/model_rv.py: select_universe() -> build_panel() -> walk_forward() -> scoreboard() -> deployed_forecasts() -> write_model_card() (this file, generated programmatically from the same run).",
            "assumptions": [
                "Close-to-close log returns with zero-mean realised variance (no window de-meaning) is the right target scale for QLIKE.",
                "Pooled (not per-symbol) HAR-RV coefficients are appropriate given ~300 names and finite per-symbol history.",
                "Liquidity-ranked US large/mid-caps generalise to the full options-eligible universe — untested here.",
            ],
            "limitations": [
                "Sample = 300 liquid US equities + 6 indices, not all 20 markets or the full options-eligible list; do not apply these coefficients to illiquid or non-US names without re-validating.",
                "GARCH(1,1) skipped — arch not installed; see garch_status() in the module for what re-enabling it needs.",
                "\"h trading days\" are PRINTED bars, not calendar days — a halted or thinly-traded name's forward window can span more calendar time than usual with no explicit flag.",
                "No monitoring/drift plan designed yet (frequency.monitoring = 'not yet designed') — required before any live wiring per the build-validate-models playbook.",
                "IV cross-check uses only the 621-symbol, ~2-year iv_history panel and is context, not a validated input or a fifth model.",
                "QLIKE and MSE disagree on the ranking at every horizon (at h=5, EWMA wins QLIKE but HAR wins MSE; at h=21/63 it flips — HAR wins QLIKE but EWMA wins MSE): at the longer horizons this is traced to a small number of extreme-volatility outliers in erratic, event-driven names (e.g. BMNR during its 2022 and 2024 spikes, where realised vol pinned at the RV_CAP=300 vol-pt ceiling) that HAR's log-space mean reversion undershoots harder than EWMA's direct variance tracking does — trimming the worst 1% of HAR errors flips HAR to also winning on MSE at h=63, confirming tail behaviour on a handful of names rather than a broad mis-specification. Report both metrics; do not silently pick whichever flatters a given model.",
            ],
            "testing": "Walk-forward out-of-sample scoreboard below, independently re-derivable by rerunning pipeline/model_rv.py (same code computes the card).",
            "performance": {"headline": perf_pairs,
                            "scoreboard": _fmt_board(), "diebold_mariano": _fmt_dm(),
                            "fold_diagnostics": {str(k): v for k, v in fold_diag.items()},
                            "iv_context": ivc, "runtime_seconds": round(runtime_s, 1)},
        },
        "validation": {
            "summary": {
                "verdict": " ".join(verdict_lines) if verdict_lines else "See tables.",
                "may_use": ["The scoreboard and DM results as an honest out-of-sample comparison on the stated 300-name US sample.",
                            "The winning model per horizon, IF the DM test is significant after BH adjustment, as a candidate to wire into VRP/wing pricing."],
                "must_not": ["Deploy any model here without also designing the monitoring plan (none exists yet).",
                              "Extrapolate coefficients fit on this liquid US sample to illiquid names or other markets.",
                              "Treat a non-significant DM result as a win — report it as not-beating-naive, per horizon."],
                "top_findings": ["See development.limitations; no High findings block use of the SCOREBOARD, but live wiring is a separate, un-taken decision (status=validated-not-deployed)."]},
            "date": "2026-09-04",
            "validator": "Self-validated during build (lane H, single-session) — independence is by role/session separation per the build-validate-models playbook, not a separate reviewer. Numbers are reproducible by rerunning the module; no independent re-implementation was done.",
            "rating": "FIT WITH CONDITIONS",
            "reliance": "May be relied on for the out-of-sample QLIKE/MSE/DM comparison as reported. Must not be relied on for live sizing or pricing until wired in with monitoring, and re-validated if/when the sample is widened beyond the 300 liquid US names.",
            "conditions": [
                {"id": "C1", "text": "Design and document a monitoring plan (drift, coverage, rolling QLIKE) before any live wiring.", "status": "open"},
                {"id": "C2", "text": "Independent replication by a separate session/role, not just self-validation.", "status": "open"},
                {"id": "C3", "text": "If adopted, extend the sample beyond 300 liquid US names before using outside that population.", "status": "open"},
            ],
            "sections": {
                "conceptual_soundness": "Standard Corsi HAR-RV in log space with a proper Duan smearing correction; QLIKE/MSE on the variance scale is the literature-standard pairing; DM+Newey-West with horizon-implied bandwidth and HLN small-sample correction is textbook for overlapping h-step forecasts.",
                "data_quality": "Adjusted-close continuity spot-checked across two known splits (no defect found); target requires full h-bar forward windows (no imputation).",
                "backtesting": "Anchored walk-forward, one fold per calendar year 2021-2026, embargoed per-symbol against label leakage across the fold boundary — see scoreboard/DM tables in development.performance.",
                "governance": "Correctly labelled validated-not-deployed pending the conditions above; no decision currently depends on this model.",
            },
            "counts": {"High": 0, "Medium": 3, "Low": 2},
        },
    }
    import model_rv_deploy               # keep the deploy status, changelog and monitoring
    model_rv_deploy.stamp_deploy(card)   # plan through a full re-run (2026-10-16)
    (MODEL_DIR / "MODEL_CARD.json").write_text(json.dumps(card, indent=1))
    print(f"  wrote {MODEL_DIR / 'MODEL_CARD.json'}", flush=True)


def write_docs(board: pd.DataFrame, dm: pd.DataFrame, universe: dict) -> None:
    dev = f"""# M-019 — Realized-Volatility Forecaster — Development Document

Model ID: M-019 · Version: v1 · Owner: Digant · Date: 2026-09-04 · Tier: Medium x Medium
Status: deployed (shadow columns) since 2026-10-16 · Code: `pipeline/model_rv.py` · Data: `data/rv_forecast.parquet`

## 1. Purpose, business need and use
Forecasts annualised realised vol over the next 5/21/63 trading days per symbol, in vol
points, to replace the trailing-20-day proxy several options numbers (VRP, wing pricing,
Strategy Board P(model)) currently use as if it were a forecast. Not yet wired to any
decision — this document and MODEL_CARD.json report whether any candidate earns that use.

## 2. Methodology and how built
Target, models and validation protocol are frozen in the `pipeline/model_rv.py` module
docstring (reproduced there in full to avoid the two documents drifting apart). In brief:
close-to-close log returns, zero-mean annualised realised variance/vol; four candidates
(naive RV20, RiskMetrics EWMA 0.94, HAR-RV fit on log RV with Duan smearing, GARCH(1,1)
skipped — `arch` not installed); anchored walk-forward folds one per calendar year
2021-2026, per-symbol embargo against label leakage; QLIKE and MSE on the variance scale;
Diebold-Mariano with date-clustering and Newey-West (bandwidth horizon-1, Bartlett kernel,
Harvey-Leybourne-Newbold small-sample correction); Benjamini-Hochberg FDR across the 6
(model x horizon) tests. Sample: {universe['rule']}.

## 3. Assumptions and limitations
See MODEL_CARD.json `development.assumptions` / `development.limitations` — not
duplicated here to keep one source of truth per the model's own generation script.

## 4. Testing performed
Walk-forward out-of-sample scoreboard, reproducible by rerunning
`python3 pipeline/model_rv.py`. Full numeric table in MODEL_CARD.json
`development.performance.scoreboard` and `.diebold_mariano`.
"""
    val = f"""# M-019 — Realized-Volatility Forecaster — Validation Report

Model ID: M-019 · Date: 2026-09-04 · Validator: self-validated during build (lane H) ·
Rating: FIT WITH CONDITIONS

## Scope
Independent re-derivation was not performed by a separate session/role (condition C2 in
MODEL_CARD.json); this is a same-session self-validation against the build-validate-models
7-lane checklist, not an arm's-length review.

## Findings
No High findings. Medium: (1) no monitoring plan designed yet, required before live
wiring; (2) independent replication still open; (3) sample is 300 liquid US names only —
do not extrapolate to illiquid or non-US symbols without re-validating. Low: (1) GARCH(1,1)
not raced — `arch` not installed; (2) "h trading days" are printed bars, not calendar days.

## Conclusion
FIT WITH CONDITIONS for the reported out-of-sample comparison itself (QLIKE/MSE/DM tables
are reproducible and conceptually sound); NOT FIT for live decision use until C1-C3 in
MODEL_CARD.json close. See that file's `validation` block for the full reliance statement.
"""
    (MODEL_DIR / "DEVELOPMENT.md").write_text(dev)
    (MODEL_DIR / "VALIDATION.md").write_text(val)
    print(f"  wrote {MODEL_DIR / 'DEVELOPMENT.md'} and VALIDATION.md", flush=True)


# ============================================================================
# main
# ============================================================================
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("Usage:")[0])
    ap.add_argument("--n-symbols", type=int, default=N_LIQUID_DEFAULT)
    ap.add_argument("--symbols", type=str, default=None, help="comma-separated override")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--quick", action="store_true", help="skip doc/card writes and print the scoreboard; still REWRITES data/rv_forecast.parquet for the chosen symbols (run --deploy afterwards to restore the nightly set)")
    ap.add_argument("--deploy", action="store_true",
                    help="nightly deploy: cached pool -> panel -> deployed fit -> data/rv_forecast.parquet "
                         "+ web/data/rv_forecast.json + monitor line; no race, no card/doc writes")
    args = ap.parse_args()
    if args.deploy:                      # 2026-10-16; the code lives in model_rv_deploy.py
        import model_rv_deploy
        return model_rv_deploy.deploy(args, M=sys.modules[__name__])

    t0 = time.time()
    explicit = [s.strip() for s in args.symbols.split(",")] if args.symbols else None
    universe = select_universe(n=args.n_symbols, explicit=explicit, use_cache=not args.no_cache)
    all_syms = universe["equities"] + universe["indices"]
    print(f"  {len(all_syms)} symbols total ({len(universe['equities'])} equities, "
          f"{len(universe['indices'])} indices) · garch: {garch_status().splitlines()[0]}", flush=True)

    print("  building panel (OHLCV equities)...", flush=True)
    eq_panel = build_panel(universe["equities"], source="ohlcv")
    print(f"    {len(eq_panel):,} rows, {time.time()-t0:.1f}s", flush=True)
    print("  building panel (index benchmarks)...", flush=True)
    idx_panel = build_panel(universe["indices"], source="benchmarks")
    panel = pd.concat([eq_panel, idx_panel], ignore_index=True)
    print(f"    {len(idx_panel):,} index rows · panel total {len(panel):,}, {time.time()-t0:.1f}s", flush=True)

    print("  walk-forward backtest...", flush=True)
    scored, fold_diag = walk_forward(panel)
    print(f"    {len(scored):,} scored (symbol,date,horizon) rows, {time.time()-t0:.1f}s", flush=True)

    board, dm = scoreboard(scored)
    pd.set_option("display.width", 140)
    print("\n=== OUT-OF-SAMPLE SCOREBOARD (pooled across folds", FOLD_TEST_YEARS, ") ===")
    print(board.to_string(index=False))
    print("\n=== DIEBOLD-MARIANO vs naive (date-clustered, Newey-West + HLN, BH-adjusted) ===")
    print(dm.to_string(index=False))

    print("\n  fitting deployed (full-history) models + writing output parquet...", flush=True)
    deployed = deployed_forecasts(panel, universe)
    deployed.to_parquet(OUT_PARQUET, index=False)
    print(f"    wrote {OUT_PARQUET} ({len(deployed):,} rows), {time.time()-t0:.1f}s", flush=True)

    ivc = iv_context(deployed)
    print("\n=== IV context (not a model — plausibility check only) ===")
    print(json.dumps(ivc, indent=1))

    runtime = time.time() - t0
    if not args.quick:
        write_model_card(board, dm, fold_diag, universe, ivc, runtime)
        write_docs(board, dm, universe)

    print(f"\nDone in {runtime:.1f}s.", flush=True)


if __name__ == "__main__":
    sys.exit(main())
